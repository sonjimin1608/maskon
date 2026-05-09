#!/usr/bin/env python3
"""Generate red_hair as source-GLB vertex landmark residual deformation."""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
ANDROID_ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
DEFAULT_SOURCE = ANDROID_ASSETS / "sample_masks" / "red_hair.glb"
RED_HAIR_ASSET_DIR = ANDROID_ASSETS / "mask_tryon" / "red_hair"
PROFILE = "mobile_local_landmark_delta"
MORPH_QUALITY = "red_hair_source_glb_landmark_residual_v1"
BASE_VERTEX_COUNT = 468
DEFAULT_RENDER_SIZE = 1024
FRONT_AXIS = "+X"

sys.path.insert(0, str(SCRIPTS))
from auto_rig_landmark_regions import (  # noqa: E402
    build_multiview_plan,
    detect_landmarks_hook,
    estimate_frontal_view,
    render_view_hook,
)
from rig_red_hair_hybrid_canonical_outer_v1 import normalize_source_if_needed  # noqa: E402
from verify_full_glb_morph_readiness import Glb  # noqa: E402
from write_mask_bundle_manifests import write_manifest  # noqa: E402


STALE_DEFAULT_FILES = (
    "_work",
    "canonical_face_patch.glb",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.parent_map.bin",
    "mask.uvs.bin",
    "mask.blendshapes.bin",
    "mask.source_texture.jpg",
    "source_unlit.filamat",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build red_hair source-GLB landmark residual rig.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=RED_HAIR_ASSET_DIR)
    parser.add_argument("--render-size", type=int, default=DEFAULT_RENDER_SIZE)
    parser.add_argument("--keep-work", action="store_true")
    args = parser.parse_args()

    source = args.source.resolve()
    if source != DEFAULT_SOURCE.resolve():
        raise ValueError(f"red_hair source vertex generator is scoped to {DEFAULT_SOURCE}")
    if args.render_size <= 0:
        raise ValueError("--render-size must be positive")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="red_hair_source_landmark_delta_"))
    try:
        normalized = normalize_source_if_needed(source, work_dir)
        print(f"[1/5] Normalized source: {normalized}")

        primitive = read_source_primitive(normalized)
        print(
            "[2/5] Source primitive "
            f"vertices={len(primitive.positions)} triangles={len(primitive.indices) // 3}"
        )

        source_map, match_report = build_unique_landmark_source_map(
            normalized,
            render_size=args.render_size,
            source_vertex_count=len(primitive.positions),
        )
        print(f"[3/5] Landmark source map matched={len(source_map)} unique={len(set(source_map))}")

        remove_stale_files(output_dir)
        shutil.copy2(normalized, output_dir / "mask.glb")
        write_source_sidecars(output_dir, primitive, source_map)

        rig = build_rig_metadata(
            source=source,
            normalized=normalized,
            primitive=primitive,
            source_map=source_map,
            match_report=match_report,
        )
        (output_dir / "mask.rig.json").write_text(
            json.dumps(rig, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        write_manifest("red_hair", PROFILE, MORPH_QUALITY)
        print("[4/5] Wrote source sidecars and manifest")
        print(f"[ok] profile={PROFILE}")
        print(f"[ok] morphQuality={MORPH_QUALITY}")
        print(f"[ok] sourceVertexCount={len(primitive.positions)}")
        return 0
    finally:
        if args.keep_work:
            print(f"[keep] work_dir={work_dir}")
        else:
            shutil.rmtree(work_dir, ignore_errors=True)


class SourcePrimitive:
    def __init__(
        self,
        positions: np.ndarray,
        normals: np.ndarray,
        uvs: np.ndarray,
        indices: np.ndarray,
        primitive_index: int,
    ) -> None:
        self.positions = positions
        self.normals = normals
        self.uvs = uvs
        self.indices = indices
        self.primitive_index = primitive_index


def read_source_primitive(path: Path) -> SourcePrimitive:
    glb = Glb(path)
    refs = glb.primitive_refs()
    if len(refs) != 1:
        raise ValueError(f"red_hair source vertex generator expects one primitive, got {len(refs)}")
    ref = refs[0]
    attributes = ref.primitive.get("attributes", {})
    position_accessor = attributes.get("POSITION")
    normal_accessor = attributes.get("NORMAL")
    uv_accessor = attributes.get("TEXCOORD_0")
    index_accessor = ref.primitive.get("indices")
    if not isinstance(position_accessor, int):
        raise ValueError("source primitive missing POSITION accessor")
    if not isinstance(normal_accessor, int):
        raise ValueError("source primitive missing NORMAL accessor")
    if not isinstance(uv_accessor, int):
        raise ValueError("source primitive missing TEXCOORD_0 accessor")
    if not isinstance(index_accessor, int):
        raise ValueError("source primitive must be indexed")

    positions = read_float_accessor(glb, position_accessor, "VEC3")
    normals = read_numeric_accessor(glb, normal_accessor, "VEC3")
    uvs = read_float_accessor(glb, uv_accessor, "VEC2")
    indices = read_indices(glb, index_accessor)
    if len(positions) != len(normals) or len(positions) != len(uvs):
        raise ValueError(
            "POSITION/NORMAL/UV count mismatch: "
            f"{len(positions)} != {len(normals)} != {len(uvs)}"
        )
    if len(indices) % 3 != 0:
        raise ValueError(f"source index count must be divisible by 3: {len(indices)}")
    return SourcePrimitive(
        positions=positions.astype(np.float32, copy=False),
        normals=normalize_rows(normals.astype(np.float32, copy=False)),
        uvs=uvs.astype(np.float32, copy=False),
        indices=indices.astype(np.uint32, copy=False),
        primitive_index=ref.primitive_index,
    )


def read_float_accessor(glb: Glb, accessor_index: int, expected_type: str) -> np.ndarray:
    accessor = glb.gltf["accessors"][accessor_index]
    if accessor.get("componentType") != 5126 or accessor.get("type") != expected_type:
        raise ValueError(f"accessor {accessor_index} must be FLOAT {expected_type}")
    components = {"VEC2": 2, "VEC3": 3}[expected_type]
    payload = glb.accessor_bytes(accessor_index)
    values = np.frombuffer(payload, dtype="<f4")
    count = int(accessor["count"])
    if values.size != count * components:
        raise ValueError(f"accessor {accessor_index} payload size mismatch")
    return values.reshape((count, components)).copy()


def read_numeric_accessor(glb: Glb, accessor_index: int, expected_type: str) -> np.ndarray:
    accessor = glb.gltf["accessors"][accessor_index]
    if accessor.get("type") != expected_type:
        raise ValueError(f"accessor {accessor_index} must be {expected_type}")
    components = {"VEC2": 2, "VEC3": 3, "VEC4": 4}[expected_type]
    dtype_by_component = {
        5120: np.dtype("<i1"),
        5121: np.dtype("<u1"),
        5122: np.dtype("<i2"),
        5123: np.dtype("<u2"),
        5125: np.dtype("<u4"),
        5126: np.dtype("<f4"),
    }
    component_type = accessor.get("componentType")
    dtype = dtype_by_component.get(component_type)
    if dtype is None:
        raise ValueError(f"accessor {accessor_index} has unsupported component type")
    payload = glb.accessor_bytes(accessor_index)
    values = np.frombuffer(payload, dtype=dtype)
    count = int(accessor["count"])
    if values.size != count * components:
        raise ValueError(f"accessor {accessor_index} payload size mismatch")
    out = values.reshape((count, components)).astype(np.float32, copy=True)
    if accessor.get("normalized") and component_type != 5126:
        if component_type == 5120:
            out = np.maximum(out / 127.0, -1.0)
        elif component_type == 5121:
            out = out / 255.0
        elif component_type == 5122:
            out = np.maximum(out / 32767.0, -1.0)
        elif component_type == 5123:
            out = out / 65535.0
        elif component_type == 5125:
            out = out / 4294967295.0
    return out


def read_indices(glb: Glb, accessor_index: int) -> np.ndarray:
    accessor = glb.gltf["accessors"][accessor_index]
    component_type = accessor.get("componentType")
    dtype_by_component = {
        5121: np.dtype("<u1"),
        5123: np.dtype("<u2"),
        5125: np.dtype("<u4"),
    }
    dtype = dtype_by_component.get(component_type)
    if dtype is None or accessor.get("type") != "SCALAR":
        raise ValueError(f"index accessor {accessor_index} has unsupported layout")
    payload = glb.accessor_bytes(accessor_index)
    values = np.frombuffer(payload, dtype=dtype)
    if values.size != int(accessor["count"]):
        raise ValueError(f"index accessor {accessor_index} payload size mismatch")
    return values.astype(np.uint32, copy=True)


def normalize_rows(values: np.ndarray) -> np.ndarray:
    lengths = np.linalg.norm(values, axis=1, keepdims=True)
    return np.divide(values, np.maximum(lengths, 1e-8)).astype(np.float32, copy=False)


def build_unique_landmark_source_map(
    glb_path: Path,
    render_size: int,
    source_vertex_count: int,
) -> tuple[list[int], dict[str, Any]]:
    from scipy.spatial import cKDTree

    warnings: list[str] = []
    frontal = estimate_frontal_view(glb_path, render_size, warnings)
    plan = build_multiview_plan(
        frontal.yaw_degrees,
        camera_direction=frontal.camera_direction,
        up_hint=frontal.up_hint,
    )
    candidate_by_landmark: list[list[tuple[float, float, float, int]]] = [
        [] for _ in range(BASE_VERTEX_COUNT)
    ]
    view_reports: list[dict[str, Any]] = []
    for view_plan in plan:
        yaw = float(view_plan["yawDegrees"])
        report: dict[str, Any] = {**view_plan, "status": "notRun", "matchedLandmarks": 0}
        try:
            rendered = render_view_hook(
                glb_path,
                render_size,
                yaw,
                camera_direction=frontal.camera_direction,
                up_hint=frontal.up_hint,
            )
            landmarks = detect_landmarks_hook(rendered)[:BASE_VERTEX_COUNT]
            valid_indices = np.flatnonzero(rendered.valid_vertex_mask)
            if len(valid_indices) == 0:
                raise RuntimeError("no visible vertices for landmark matching")

            tree = cKDTree(rendered.projected_pixels[valid_indices])
            landmark_pixels = np.array(
                [(lm[0] * render_size, lm[1] * render_size) for lm in landmarks],
                dtype=np.float64,
            )
            max_distance = max(10.0, render_size * 0.05)
            k = min(128, len(valid_indices))
            distances, nearest = tree.query(
                landmark_pixels,
                k=k,
                distance_upper_bound=max_distance,
            )
            if k == 1:
                distances = distances[:, None]
                nearest = nearest[:, None]
            matched = 0
            for landmark in range(BASE_VERTEX_COUNT):
                before = len(candidate_by_landmark[landmark])
                for distance, slot in zip(distances[landmark], nearest[landmark]):
                    if not np.isfinite(distance) or slot >= len(valid_indices):
                        continue
                    source_vertex = int(valid_indices[int(slot)])
                    if source_vertex < 0 or source_vertex >= source_vertex_count:
                        continue
                    depth = float(rendered.camera_depth[source_vertex])
                    candidate_by_landmark[landmark].append(
                        (float(distance), abs(yaw), depth, source_vertex)
                    )
                if len(candidate_by_landmark[landmark]) > before:
                    matched += 1
            report.update({"status": "ok", "matchedLandmarks": matched})
        except Exception as exc:  # noqa: BLE001 - generator reports failed views and keeps other views.
            report.update({"status": "fallback", "warning": str(exc)})
        view_reports.append(report)

    assignments = [-1] * BASE_VERTEX_COUNT
    used_vertices: set[int] = set()
    global_candidates: list[tuple[float, float, float, int, int]] = []
    for landmark, candidates in enumerate(candidate_by_landmark):
        candidates.sort()
        for distance, abs_yaw, depth, source_vertex in candidates:
            global_candidates.append((distance, abs_yaw, depth, landmark, source_vertex))
    global_candidates.sort()

    for _distance, _abs_yaw, _depth, landmark, source_vertex in global_candidates:
        if assignments[landmark] != -1 or source_vertex in used_vertices:
            continue
        assignments[landmark] = source_vertex
        used_vertices.add(source_vertex)

    missing = [index for index, source_vertex in enumerate(assignments) if source_vertex < 0]
    if missing:
        raise RuntimeError(
            "failed to assign unique source vertices for all 468 landmarks; "
            f"missing={missing[:20]} count={len(missing)}"
        )
    return assignments, {
        "frontal": {
            "cameraDirection": frontal.camera_direction,
            "upHint": frontal.up_hint,
            "yawDegrees": frontal.yaw_degrees,
            "matchedLandmarks": frontal.matched_landmarks,
            "score": frontal.score,
        },
        "views": view_reports,
        "warnings": warnings,
        "uniqueMatchedLandmarks": BASE_VERTEX_COUNT,
    }


def write_source_sidecars(
    output_dir: Path,
    primitive: SourcePrimitive,
    source_map: list[int],
) -> None:
    primitive.positions.astype("<f4", copy=False).tofile(str(output_dir / "mask.base_positions.bin"))
    primitive.uvs.astype("<f4", copy=False).tofile(str(output_dir / "mask.source_uvs.bin"))
    primitive.indices.astype("<u4", copy=False).tofile(str(output_dir / "mask.source_indices.bin"))
    build_filament_tangent_quaternions(primitive).astype("<i2", copy=False).tofile(
        str(output_dir / "mask.source_tangents.bin")
    )
    np.asarray(source_map, dtype="<u4").tofile(str(output_dir / "mask.landmark_source_map.bin"))

    weights = np.zeros(len(primitive.positions), dtype=np.float32)
    weights[np.asarray(source_map, dtype=np.int64)] = 1.0
    weights.astype("<f4", copy=False).tofile(str(output_dir / "mask.deform_weights.bin"))


def build_filament_tangent_quaternions(primitive: SourcePrimitive) -> np.ndarray:
    positions = primitive.positions
    normals = primitive.normals
    uvs = primitive.uvs
    indices = primitive.indices.reshape((-1, 3))
    tangent_acc = np.zeros_like(positions, dtype=np.float64)

    for i0, i1, i2 in indices:
        p0 = positions[i0].astype(np.float64)
        p1 = positions[i1].astype(np.float64)
        p2 = positions[i2].astype(np.float64)
        uv0 = uvs[i0].astype(np.float64)
        uv1 = uvs[i1].astype(np.float64)
        uv2 = uvs[i2].astype(np.float64)

        edge1 = p1 - p0
        edge2 = p2 - p0
        duv1 = uv1 - uv0
        duv2 = uv2 - uv0
        det = duv1[0] * duv2[1] - duv2[0] * duv1[1]
        if abs(det) < 1e-12:
            continue
        inv_det = 1.0 / det
        tangent = (edge1 * duv2[1] - edge2 * duv1[1]) * inv_det
        for vertex in (i0, i1, i2):
            tangent_acc[vertex] += tangent

    encoded = np.zeros((len(positions), 4), dtype=np.int16)
    for index, normal_value in enumerate(normals.astype(np.float64)):
        normal = normalize_vector(normal_value)
        if np.linalg.norm(normal) < 1e-8:
            normal = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        tangent = tangent_acc[index]
        tangent = tangent - normal * float(np.dot(normal, tangent))
        if np.linalg.norm(tangent) < 1e-8:
            tangent = fallback_tangent(normal)
        else:
            tangent = normalize_vector(tangent)
        bitangent = np.cross(normal, tangent)
        # Filament TANGENTS is a quaternion-encoded tangent frame. It must be a
        # proper right-handed rotation matrix; baking mirrored-UV handedness into
        # this quaternion produces a reflection matrix and corrupts the decoded
        # normal, which makes PBR materials render black.
        matrix = np.column_stack((tangent, bitangent, normal))
        quaternion = matrix_to_quaternion(matrix)
        encoded[index] = np.clip(np.rint(quaternion * 32767.0), -32767, 32767).astype(np.int16)
    return encoded


def normalize_vector(value: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(value))
    if length < 1e-8:
        return np.zeros_like(value, dtype=np.float64)
    return value / length


def fallback_tangent(normal: np.ndarray) -> np.ndarray:
    axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(normal, axis))) > 0.9:
        axis = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    tangent = axis - normal * float(np.dot(normal, axis))
    return normalize_vector(tangent)


def matrix_to_quaternion(matrix: np.ndarray) -> np.ndarray:
    trace = float(np.trace(matrix))
    if trace > 0.0:
        s = np.sqrt(trace + 1.0) * 2.0
        w = 0.25 * s
        x = (matrix[2, 1] - matrix[1, 2]) / s
        y = (matrix[0, 2] - matrix[2, 0]) / s
        z = (matrix[1, 0] - matrix[0, 1]) / s
    elif matrix[0, 0] > matrix[1, 1] and matrix[0, 0] > matrix[2, 2]:
        s = np.sqrt(1.0 + matrix[0, 0] - matrix[1, 1] - matrix[2, 2]) * 2.0
        w = (matrix[2, 1] - matrix[1, 2]) / s
        x = 0.25 * s
        y = (matrix[0, 1] + matrix[1, 0]) / s
        z = (matrix[0, 2] + matrix[2, 0]) / s
    elif matrix[1, 1] > matrix[2, 2]:
        s = np.sqrt(1.0 + matrix[1, 1] - matrix[0, 0] - matrix[2, 2]) * 2.0
        w = (matrix[0, 2] - matrix[2, 0]) / s
        x = (matrix[0, 1] + matrix[1, 0]) / s
        y = 0.25 * s
        z = (matrix[1, 2] + matrix[2, 1]) / s
    else:
        s = np.sqrt(1.0 + matrix[2, 2] - matrix[0, 0] - matrix[1, 1]) * 2.0
        w = (matrix[1, 0] - matrix[0, 1]) / s
        x = (matrix[0, 2] + matrix[2, 0]) / s
        y = (matrix[1, 2] + matrix[2, 1]) / s
        z = 0.25 * s
    quaternion = np.array([x, y, z, w], dtype=np.float64)
    return normalize_vector(quaternion)


def build_rig_metadata(
    source: Path,
    normalized: Path,
    primitive: SourcePrimitive,
    source_map: list[int],
    match_report: dict[str, Any],
) -> dict[str, Any]:
    previous = read_previous_rig()
    vertex_count = int(len(primitive.positions))
    triangle_count = int(len(primitive.indices) // 3)
    local_delta = {
        "schemaVersion": 2,
        "type": "source_glb_landmark_residual_468",
        "runtimeLandmarks": 478,
        "baseVertexCount": BASE_VERTEX_COUNT,
        "sourceVertexCount": vertex_count,
        "sourceTriangleCount": triangle_count,
        "directLandmarkVertexOverwrite": False,
        "geometryUpdateMode": "gltfio_set_geometry_at",
        "landmarkMapping": "mediapipe_first_468_to_source_glb_vertex",
        "sourceMapPolicy": "unique_nearest_projected_visible_vertex",
        "neutralBaseline": "runtime_first_stable_local_landmark_ema",
        "deformationFormula": (
            "baseSourcePos[sourceIndex] + "
            "(currentFaceLocal[landmark] - neutralFaceLocal[landmark]) * "
            "deformWeight[sourceIndex] * regionScale"
        ),
        "files": {
            "basePositions": "mask.base_positions.bin",
            "deformWeights": "mask.deform_weights.bin",
            "landmarkSourceMap": "mask.landmark_source_map.bin",
            "sourceIndices": "mask.source_indices.bin",
            "sourceTangents": "mask.source_tangents.bin",
            "sourceUvs": "mask.source_uvs.bin",
        },
        "sidecarStats": {
            "basePositionCount": vertex_count,
            "deformWeightCount": vertex_count,
            "sourceIndexCount": int(len(primitive.indices)),
            "sourceTangentCount": vertex_count,
            "sourceUvCount": vertex_count,
            "landmarkSourceMapCount": len(source_map),
            "movingSourceVertexCount": len(set(source_map)),
        },
        "matchReport": match_report,
    }
    return {
        "profile": PROFILE,
        "morphQuality": MORPH_QUALITY,
        "shapePreserving": True,
        "generatedBy": "scripts/rig_red_hair_landmark_delta_v1.py",
        "axisAlignment": "identityYUp",
        "frontAxis": FRONT_AXIS,
        "localScale": previous.get("localScale", 0.21528077439803076),
        "bindCalibration": previous.get("bindCalibration"),
        "sourceGlb": str(source),
        "normalizedSourceGlb": str(normalized),
        "sourceGlbSha256": sha256_file(source),
        "sourceGeometry": {
            "sourceVertexCount": vertex_count,
            "sourceFaceCount": triangle_count,
            "primitiveIndex": primitive.primitive_index,
            "geometryMode": "gltfio_set_geometry_at",
        },
        "localDeltaDeformation": local_delta,
        "morphTargetNames": [],
        "targetCount": 0,
    }


def read_previous_rig() -> dict[str, Any]:
    rig_path = RED_HAIR_ASSET_DIR / "mask.rig.json"
    if not rig_path.is_file():
        return {}
    try:
        value = json.loads(rig_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def remove_stale_files(output_dir: Path) -> None:
    for name in STALE_DEFAULT_FILES:
        path = output_dir / name
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()


def sha256_file(path: Path) -> str:
    digest = __import__("hashlib").sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())

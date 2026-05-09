#!/usr/bin/env python3
"""Generate red_hair as source-GLB sparse landmark deformation sidecars."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
ANDROID_ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
DEFAULT_SOURCE = ANDROID_ASSETS / "sample_masks" / "red_hair.glb"
RED_HAIR_ASSET_DIR = ANDROID_ASSETS / "mask_tryon" / "red_hair"
PROFILE = "mobile_source_landmark_sparse"
MORPH_QUALITY = "red_hair_source_landmark_sparse_v1"
BASE_VERTEX_COUNT = 468
DEFAULT_RENDER_SIZE = 1024
INFLUENCE_K = 4
FRONT_AXIS = "+X"
DEFORM_INNER_DISTANCE = 0.08
DEFORM_OUTER_DISTANCE = 0.20
DEFORM_WEIGHT_POLICY = "source_landmark_proximity_smooth_roi_v1"

sys.path.insert(0, str(SCRIPTS))
from rig_red_hair_hybrid_canonical_outer_v1 import normalize_source_if_needed  # noqa: E402
from rig_red_hair_landmark_delta_v1 import (  # noqa: E402
    build_filament_tangent_quaternions,
    build_unique_landmark_source_map,
    read_previous_rig,
    read_source_primitive,
    sha256_file,
)


REQUIRED_SIDECARS = (
    "mask.base_positions.bin",
    "mask.source_indices.bin",
    "mask.source_uvs.bin",
    "mask.source_tangents.bin",
    "mask.deform_weights.bin",
    "mask.sparse_vertex_offsets.bin",
    "mask.sparse_landmark_indices.bin",
    "mask.sparse_landmark_weights.bin",
)

STALE_DEFAULT_FILES = (
    "_work",
    "canonical_face_patch.glb",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.parent_map.bin",
    "mask.uvs.bin",
    "mask.blendshapes.bin",
    "mask.landmark_source_map.bin",
    "mask.source_texture.jpg",
    "source_unlit.filamat",
)


@dataclass(frozen=True)
class SparseInfluences:
    offsets: np.ndarray
    indices: np.ndarray
    weights: np.ndarray


@dataclass(frozen=True)
class DeformWeights:
    values: np.ndarray
    stats: dict[str, float | int | str]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build red_hair source landmark sparse rig.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=RED_HAIR_ASSET_DIR)
    parser.add_argument("--render-size", type=int, default=DEFAULT_RENDER_SIZE)
    parser.add_argument("--keep-work", action="store_true")
    args = parser.parse_args()

    source = args.source.resolve()
    if source != DEFAULT_SOURCE.resolve():
        raise ValueError(f"red_hair sparse generator is scoped to {DEFAULT_SOURCE}")
    if args.render_size <= 0:
        raise ValueError("--render-size must be positive")

    manifest_path = generate_sparse_bundle(
        source=source,
        output_dir=args.output_dir.resolve(),
        render_size=args.render_size,
        keep_work=args.keep_work,
    )
    if manifest_path is None:
        print("[manifest] skipped: write_mask_bundle_manifests.py does not support sparse profile yet")
    else:
        print(f"[manifest] wrote {manifest_path}")
    return 0


def generate_sparse_bundle(
    source: Path = DEFAULT_SOURCE,
    output_dir: Path = RED_HAIR_ASSET_DIR,
    render_size: int = DEFAULT_RENDER_SIZE,
    keep_work: bool = False,
) -> Path | None:
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="red_hair_source_landmark_sparse_"))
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
            render_size=render_size,
            source_vertex_count=len(primitive.positions),
        )
        print(f"[3/5] Landmark source map matched={len(source_map)} unique={len(set(source_map))}")

        deform_weights = build_deform_weights(primitive.positions, source_map)
        sparse = build_sparse_influences(primitive.positions, source_map, deform_weights.values)

        remove_stale_files(output_dir)
        shutil.copy2(normalized, output_dir / "mask.glb")
        write_sparse_sidecars(output_dir, primitive, deform_weights.values, sparse)

        rig = build_rig_metadata(
            source=source,
            normalized=normalized,
            primitive=primitive,
            source_map=source_map,
            deform_weights=deform_weights,
            sparse=sparse,
            match_report=match_report,
        )
        (output_dir / "mask.rig.json").write_text(
            json.dumps(rig, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print("[4/5] Wrote sparse sidecars and rig metadata")

        manifest_path = try_write_manifest(output_dir)
        print(f"[ok] profile={PROFILE}")
        print(f"[ok] morphQuality={MORPH_QUALITY}")
        print(f"[ok] sourceVertexCount={len(primitive.positions)}")
        print(f"[ok] sparseInfluenceCount={len(sparse.indices)}")
        print(
            "[ok] deformWeights "
            f"count={deform_weights.stats['count']} "
            f"min={deform_weights.stats['min']:.6f} "
            f"max={deform_weights.stats['max']:.6f} "
            f"zeros={deform_weights.stats['zeros']} "
            f"positive={deform_weights.stats['positive']} "
            f"mean={deform_weights.stats['mean']:.6f}"
        )
        return manifest_path
    finally:
        if keep_work:
            print(f"[keep] work_dir={work_dir}")
        else:
            shutil.rmtree(work_dir, ignore_errors=True)


def build_sparse_influences(
    positions: np.ndarray,
    source_map: list[int],
    deform_weights: np.ndarray,
    k: int = INFLUENCE_K,
) -> SparseInfluences:
    from scipy.spatial import cKDTree

    if len(source_map) != BASE_VERTEX_COUNT:
        raise ValueError(f"expected {BASE_VERTEX_COUNT} source landmarks, got {len(source_map)}")
    if len(deform_weights) != len(positions):
        raise ValueError("deform weight count must match source vertex count")

    landmark_vertices = np.asarray(source_map, dtype=np.int64)
    if np.any(landmark_vertices < 0) or np.any(landmark_vertices >= len(positions)):
        raise ValueError("source landmark map contains out-of-range vertices")

    landmark_positions = positions[landmark_vertices].astype(np.float64, copy=False)
    tree = cKDTree(landmark_positions)
    query_k = min(k, len(landmark_positions))

    offsets = np.zeros(len(positions) + 1, dtype=np.uint32)
    sparse_indices: list[int] = []
    sparse_weights: list[float] = []

    for vertex_index, position in enumerate(positions.astype(np.float64, copy=False)):
        if float(deform_weights[vertex_index]) <= 0.0:
            offsets[vertex_index + 1] = len(sparse_indices)
            continue

        distances, indices = tree.query(position, k=query_k)
        if query_k == 1:
            distances = np.asarray([distances], dtype=np.float64)
            indices = np.asarray([indices], dtype=np.int64)
        else:
            distances = np.asarray(distances, dtype=np.float64)
            indices = np.asarray(indices, dtype=np.int64)

        valid = np.isfinite(distances) & (indices >= 0) & (indices < len(landmark_positions))
        if not np.any(valid):
            offsets[vertex_index + 1] = len(sparse_indices)
            continue

        distances = distances[valid]
        indices = indices[valid]
        weights = 1.0 / np.maximum(distances, 1e-6)
        weights = weights / np.sum(weights)
        sparse_indices.extend(int(index) for index in indices)
        sparse_weights.extend(float(weight) for weight in weights)
        offsets[vertex_index + 1] = len(sparse_indices)

    return SparseInfluences(
        offsets=offsets,
        indices=np.asarray(sparse_indices, dtype=np.uint32),
        weights=np.asarray(sparse_weights, dtype=np.float32),
    )


def build_deform_weights(
    positions: np.ndarray,
    source_map: list[int],
) -> DeformWeights:
    from scipy.spatial import cKDTree

    if DEFORM_OUTER_DISTANCE <= DEFORM_INNER_DISTANCE:
        raise ValueError("deform outer distance must be greater than inner distance")
    landmark_vertices = np.asarray(source_map, dtype=np.int64)
    if np.any(landmark_vertices < 0) or np.any(landmark_vertices >= len(positions)):
        raise ValueError("source landmark map contains out-of-range vertices")

    landmark_positions = positions[landmark_vertices].astype(np.float64, copy=False)
    distances, _indices = cKDTree(landmark_positions).query(positions.astype(np.float64), k=1)
    distances = np.asarray(distances, dtype=np.float64)

    weights = np.zeros(len(positions), dtype=np.float32)
    inner_mask = distances <= DEFORM_INNER_DISTANCE
    fade_mask = (distances > DEFORM_INNER_DISTANCE) & (distances < DEFORM_OUTER_DISTANCE)
    weights[inner_mask] = 1.0
    t = (distances[fade_mask] - DEFORM_INNER_DISTANCE) / (
        DEFORM_OUTER_DISTANCE - DEFORM_INNER_DISTANCE
    )
    weights[fade_mask] = (1.0 - (t * t * (3.0 - 2.0 * t))).astype(np.float32)
    weights[landmark_vertices] = 1.0

    stats = {
        "policy": DEFORM_WEIGHT_POLICY,
        "innerDistance": DEFORM_INNER_DISTANCE,
        "outerDistance": DEFORM_OUTER_DISTANCE,
        "count": int(len(weights)),
        "min": float(np.min(weights)),
        "max": float(np.max(weights)),
        "zeros": int(np.count_nonzero(weights == 0.0)),
        "positive": int(np.count_nonzero(weights > 0.0)),
        "mean": float(np.mean(weights)),
        "anchorWeightOneCount": int(np.count_nonzero(weights[landmark_vertices] == 1.0)),
    }
    if stats["zeros"] <= 0:
        raise RuntimeError("deform weight ROI produced no zero-weight vertices")
    if stats["anchorWeightOneCount"] != len(source_map):
        raise RuntimeError("not all source landmark anchors have deform weight 1.0")
    return DeformWeights(values=weights, stats=stats)


def write_sparse_sidecars(
    output_dir: Path,
    primitive: Any,
    deform_weights: np.ndarray,
    sparse: SparseInfluences,
) -> None:
    primitive.positions.astype("<f4", copy=False).tofile(str(output_dir / "mask.base_positions.bin"))
    primitive.indices.astype("<u4", copy=False).tofile(str(output_dir / "mask.source_indices.bin"))
    primitive.uvs.astype("<f4", copy=False).tofile(str(output_dir / "mask.source_uvs.bin"))
    build_filament_tangent_quaternions(primitive).astype("<i2", copy=False).tofile(
        str(output_dir / "mask.source_tangents.bin")
    )
    deform_weights.astype("<f4", copy=False).tofile(str(output_dir / "mask.deform_weights.bin"))
    sparse.offsets.astype("<u4", copy=False).tofile(str(output_dir / "mask.sparse_vertex_offsets.bin"))
    sparse.indices.astype("<u4", copy=False).tofile(str(output_dir / "mask.sparse_landmark_indices.bin"))
    sparse.weights.astype("<f4", copy=False).tofile(str(output_dir / "mask.sparse_landmark_weights.bin"))


def build_rig_metadata(
    source: Path,
    normalized: Path,
    primitive: Any,
    source_map: list[int],
    deform_weights: DeformWeights,
    sparse: SparseInfluences,
    match_report: dict[str, Any],
) -> dict[str, Any]:
    previous = read_previous_rig()
    vertex_count = int(len(primitive.positions))
    triangle_count = int(len(primitive.indices) // 3)
    sparse_deformation = {
        "schemaVersion": 1,
        "type": "source_landmark_sparse_468",
        "runtimeLandmarks": 478,
        "baseVertexCount": BASE_VERTEX_COUNT,
        "sourceVertexCount": vertex_count,
        "sourceTriangleCount": triangle_count,
        "sourceLandmarkCount": len(source_map),
        "influenceK": INFLUENCE_K,
        "influenceEncoding": "csr",
        "weightPolicy": "inverse_distance_nearest_source_landmarks",
        "deformWeightPolicy": DEFORM_WEIGHT_POLICY,
        "deformWeightThresholds": {
            "innerDistance": DEFORM_INNER_DISTANCE,
            "outerDistance": DEFORM_OUTER_DISTANCE,
        },
        "geometryUpdateMode": "gltfio_set_geometry_at",
        "landmarkMapping": "mediapipe_first_468_sparse_source_landmarks",
        "sourceMapPolicy": "unique_nearest_projected_visible_vertex",
        "neutralBaseline": "runtime_first_stable_local_landmark_ema",
        "deformationFormula": (
            "baseSourcePos[v] + sum_i("
            "(currentFaceLocal[landmark_i] - neutralFaceLocal[landmark_i]) * "
            "sparseWeight_i) * deformWeight[v]"
        ),
        "files": {
            "basePositions": "mask.base_positions.bin",
            "deformWeights": "mask.deform_weights.bin",
            "sparseVertexOffsets": "mask.sparse_vertex_offsets.bin",
            "sparseLandmarkIndices": "mask.sparse_landmark_indices.bin",
            "sparseLandmarkWeights": "mask.sparse_landmark_weights.bin",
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
            "sparseVertexOffsetCount": int(len(sparse.offsets)),
            "sparseLandmarkIndexCount": int(len(sparse.indices)),
            "sparseLandmarkWeightCount": int(len(sparse.weights)),
            "enabledSourceVertexCount": int(np.count_nonzero(sparse.offsets[1:] > sparse.offsets[:-1])),
            "deformWeightZeroCount": deform_weights.stats["zeros"],
            "deformWeightPositiveCount": deform_weights.stats["positive"],
            "deformWeightMean": deform_weights.stats["mean"],
            "deformWeightAnchorOneCount": deform_weights.stats["anchorWeightOneCount"],
        },
        "matchReport": match_report,
    }
    return {
        "profile": PROFILE,
        "morphQuality": MORPH_QUALITY,
        "shapePreserving": True,
        "generatedBy": "scripts/rig_red_hair_source_landmark_sparse_v1.py",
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
        "sourceLandmarkSparseDeformation": sparse_deformation,
        "morphTargetNames": [],
        "targetCount": 0,
    }


def try_write_manifest(output_dir: Path) -> Path | None:
    try:
        import write_mask_bundle_manifests as manifests
    except ImportError:
        remove_stale_manifest(output_dir)
        return None

    profile_choices = getattr(manifests, "PROFILE_CHOICES", ())
    if PROFILE not in profile_choices:
        remove_stale_manifest(output_dir)
        return None

    manifest_path = manifests.write_manifest("red_hair", PROFILE, MORPH_QUALITY)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files", {})
    missing = [name for name in REQUIRED_SIDECARS if name not in files]
    if missing:
        manifest_path.unlink(missing_ok=True)
        print(f"[manifest] unsupported sparse file set; missing={missing}")
        return None
    return manifest_path


def remove_stale_files(output_dir: Path) -> None:
    for name in STALE_DEFAULT_FILES:
        path = output_dir / name
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()


def remove_stale_manifest(output_dir: Path) -> None:
    manifest = output_dir / "mask.bundle.json"
    if manifest.exists():
        manifest.unlink()


if __name__ == "__main__":
    raise SystemExit(main())

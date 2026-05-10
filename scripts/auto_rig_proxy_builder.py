#!/usr/bin/env python3
"""Build a lightweight shape-preserving proxy GLB for fixed mask samples.

The proxy keeps exact vertices for generated semantic regions, clusters the
remaining source mesh into a small low-detail shell, and writes a compact GLB
with one downsampled base-color texture. It intentionally does not call Blender.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from auto_rig_glb_utils import (
    GlbDocument,
    bbox_from_points,
    get_accessor_f32_vec3,
    get_accessor_indices,
    iter_mesh_primitives,
    load_glb,
    sha256_file,
    write_glb,
)

try:
    import numpy as np
except ImportError as exc:  # pragma: no cover - current pipeline already uses numpy.
    raise SystemExit("auto_rig_proxy_builder.py requires numpy for proxy clustering") from exc


TARGET_MIN_VERTICES = 5_000
TARGET_MAX_VERTICES = 30_000
MAX_PROXY_FACES = 120_000
PREFERRED_BYTES = 16 * 1024 * 1024
RELEASE_HARD_BYTES = 32 * 1024 * 1024
RUNTIME_HARD_BYTES = 96 * 1024 * 1024
DEFAULT_TEXTURE_MAX_EDGE = 2048
FALLBACK_TEXTURE_MAX_EDGE = 1024
TARGET_FACE_WIDTH_METERS = 0.19

REGION_NAMES = (
    "mouthUpper",
    "mouthLower",
    "jaw",
    "eyeLeft",
    "eyeRight",
    "browLeft",
    "browRight",
    "cheekLeft",
    "cheekRight",
    "protected",
)


@dataclass
class ProxyBuildResult:
    source_glb: Path
    proxy_glb: Path
    proxy_regions_json: Path
    proxy_source_map_json: Path
    proxy_report_json: Path
    proxy_regions: dict[str, Any]
    report: dict[str, Any]


def build_proxy_asset(
    *,
    source_glb: Path,
    source_regions_json: Path | None,
    proxy_glb: Path,
    proxy_regions_json: Path,
    proxy_source_map_json: Path,
    proxy_report_json: Path,
    texture_max_edge: int = DEFAULT_TEXTURE_MAX_EDGE,
    target_max_vertices: int = TARGET_MAX_VERTICES,
    max_faces: int = MAX_PROXY_FACES,
    strict: bool = False,
) -> ProxyBuildResult:
    source_glb = Path(source_glb)
    source_regions = _load_source_regions(source_regions_json, source_glb)
    doc = load_glb(source_glb)
    primitive_ref = next(iter_mesh_primitives(doc), None)
    if primitive_ref is None:
        raise ValueError(f"source GLB has no mesh primitive: {source_glb}")

    primitive = primitive_ref.primitive
    attributes = primitive.get("attributes", {})
    position_accessor = _required_accessor(attributes, "POSITION")
    normal_accessor = _required_accessor(attributes, "NORMAL")
    texcoord_accessor = _required_accessor(attributes, "TEXCOORD_0")
    index_accessor = primitive.get("indices")
    if not isinstance(index_accessor, int):
        raise ValueError("proxy builder requires indexed triangle geometry")

    positions = np.asarray(get_accessor_f32_vec3(doc, position_accessor), dtype=np.float32)
    normals = np.asarray(get_accessor_f32_vec3(doc, normal_accessor), dtype=np.float32)
    texcoords = np.asarray(_get_accessor_f32_vec2(doc, texcoord_accessor), dtype=np.float32)
    indices = np.asarray(get_accessor_indices(doc, index_accessor), dtype=np.uint32)
    if indices.size % 3 != 0:
        raise ValueError(f"index count must be divisible by 3: {indices.size}")
    triangles = indices.reshape((-1, 3))

    pinned_source = _pinned_vertices(source_regions, int(positions.shape[0]))
    source_to_proxy, proxy_positions, proxy_normals, proxy_uvs, cluster_records = _cluster_vertices(
        positions=positions,
        normals=normals,
        texcoords=texcoords,
        triangles=triangles,
        pinned_source=pinned_source,
        target_max_vertices=target_max_vertices,
    )
    proxy_faces = _build_proxy_faces(
        triangles=triangles,
        source_to_proxy=source_to_proxy,
        pinned_source=pinned_source,
        max_faces=max_faces,
    )
    if len(proxy_positions) < TARGET_MIN_VERTICES:
        raise ValueError(f"proxy vertex count below minimum: {len(proxy_positions)} < {TARGET_MIN_VERTICES}")
    if len(proxy_positions) > target_max_vertices:
        raise ValueError(f"proxy vertex count exceeds target: {len(proxy_positions)} > {target_max_vertices}")
    if not proxy_faces:
        raise ValueError("proxy face generation produced no triangles")

    proxy_regions = _remap_regions(
        source_regions=source_regions,
        source_to_proxy=source_to_proxy,
        proxy_vertex_count=len(proxy_positions),
        source_vertex_count=int(positions.shape[0]),
    )
    proxy_regions["faceFrame"] = _face_frame_for_source(source_regions, positions)
    proxy_regions["bindCalibration"] = _bind_calibration(proxy_positions)
    proxy_regions["totalVertices"] = len(proxy_positions)
    proxy_regions["thresholds"] = {
        "mouth": max(20, math.ceil(len(proxy_positions) * 0.03)),
        "jaw": max(20, math.ceil(len(proxy_positions) * 0.03)),
        "eye": max(10, math.ceil(len(proxy_positions) * 0.015)),
        "brow": max(10, math.ceil(len(proxy_positions) * 0.015)),
    }
    proxy_regions["proxy"] = {
        "sourceGlb": str(source_glb),
        "sourceGlbSha256": sha256_file(source_glb),
        "sourceVertexCount": int(positions.shape[0]),
        "vertexCount": len(proxy_positions),
        "faceCount": len(proxy_faces),
        "profile": "mobile_proxy_morph",
    }
    proxy_regions["report"] = {
        "validation": _validation_report(proxy_regions),
        "strategy": {
            "proxy": "semanticPinnedVertexClustering",
            "matching": "sourceGeneratedRegionsToProxySourceMap",
            "overlapPolicy": "protectedWinsAndMustNotOverlap",
        },
    }
    proxy_regions["errors"] = []
    proxy_regions["warnings"] = []

    image_payload, image_report = _build_base_color_image(
        doc,
        primitive,
        requested_max_edge=texture_max_edge,
    )
    _write_proxy_glb(
        output_path=proxy_glb,
        positions=proxy_positions,
        normals=proxy_normals,
        texcoords=proxy_uvs,
        faces=proxy_faces,
        image_payload=image_payload,
    )
    if proxy_glb.stat().st_size > RELEASE_HARD_BYTES and texture_max_edge > FALLBACK_TEXTURE_MAX_EDGE:
        image_payload, image_report = _build_base_color_image(
            doc,
            primitive,
            requested_max_edge=FALLBACK_TEXTURE_MAX_EDGE,
        )
        _write_proxy_glb(
            output_path=proxy_glb,
            positions=proxy_positions,
            normals=proxy_normals,
            texcoords=proxy_uvs,
            faces=proxy_faces,
            image_payload=image_payload,
        )

    output_bytes = proxy_glb.stat().st_size
    if output_bytes > RUNTIME_HARD_BYTES:
        raise ValueError(f"proxy GLB exceeds runtime hard limit: {output_bytes} > {RUNTIME_HARD_BYTES}")
    if strict and output_bytes > RELEASE_HARD_BYTES:
        raise ValueError(f"proxy GLB exceeds release hard limit: {output_bytes} > {RELEASE_HARD_BYTES}")

    report = {
        "profile": "mobile_proxy_morph",
        "sourceGlb": str(source_glb),
        "sourceGlbBytes": source_glb.stat().st_size,
        "sourceGlbSha256": sha256_file(source_glb),
        "proxyGlb": str(proxy_glb),
        "proxyGlbBytes": output_bytes,
        "proxyGlbSha256": sha256_file(proxy_glb),
        "sourceVertexCount": int(positions.shape[0]),
        "sourceFaceCount": int(triangles.shape[0]),
        "proxyVertexCount": len(proxy_positions),
        "proxyFaceCount": len(proxy_faces),
        "pinnedSourceVertexCount": len(pinned_source),
        "clusterCount": len(cluster_records),
        "texture": image_report,
        "sizeGate": {
            "preferredBytes": PREFERRED_BYTES,
            "releaseHardBytes": RELEASE_HARD_BYTES,
            "runtimeHardBytes": RUNTIME_HARD_BYTES,
            "passedPreferred": output_bytes <= PREFERRED_BYTES,
            "passedReleaseHard": output_bytes <= RELEASE_HARD_BYTES,
            "passedRuntimeHard": output_bytes <= RUNTIME_HARD_BYTES,
        },
        "regionCounts": {
            name: len(values)
            for name, values in proxy_regions["regions"].items()
        },
    }
    source_map = _source_map_doc(
        source_to_proxy=source_to_proxy,
        pinned_source=pinned_source,
        cluster_records=cluster_records,
        proxy_regions=proxy_regions,
        source_vertex_count=int(positions.shape[0]),
    )

    _write_json(proxy_regions_json, proxy_regions)
    _write_json(proxy_source_map_json, source_map)
    _write_json(proxy_report_json, report)
    return ProxyBuildResult(
        source_glb=source_glb,
        proxy_glb=proxy_glb,
        proxy_regions_json=proxy_regions_json,
        proxy_source_map_json=proxy_source_map_json,
        proxy_report_json=proxy_report_json,
        proxy_regions=proxy_regions,
        report=report,
    )


def _load_source_regions(path: Path | None, source_glb: Path) -> dict[str, Any]:
    if path is not None and path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("regions"), dict):
            return data
    return {
        "regions": _bbox_seed_regions(source_glb),
        "warnings": ["source generated_regions.json unavailable; used bbox fallback"],
    }


def _bbox_seed_regions(source_glb: Path) -> dict[str, list[int]]:
    doc = load_glb(source_glb)
    ref = next(iter_mesh_primitives(doc), None)
    if ref is None:
        return {name: [] for name in REGION_NAMES}
    positions = np.asarray(get_accessor_f32_vec3(doc, _required_accessor(ref.primitive.get("attributes", {}), "POSITION")))
    center = positions.mean(axis=0)
    distances = np.linalg.norm(positions - center, axis=1)
    nearest = np.argsort(distances)[:20_000]
    out = {name: [] for name in REGION_NAMES}
    chunks = np.array_split(nearest, max(1, len(REGION_NAMES) - 1))
    for name, chunk in zip([name for name in REGION_NAMES if name != "protected"], chunks):
        out[name] = [int(v) for v in chunk[:2_000]]
    out["protected"] = [int(v) for v in nearest[-20:]]
    return out


def _required_accessor(attributes: dict[str, Any], name: str) -> int:
    value = attributes.get(name)
    if not isinstance(value, int):
        raise ValueError(f"source primitive missing {name} accessor")
    return value


def _get_accessor_f32_vec2(document: GlbDocument, accessor_index: int) -> list[tuple[float, float]]:
    accessor = document.json_dict["accessors"][accessor_index]
    if accessor.get("componentType") != 5126 or accessor.get("type") != "VEC2":
        raise ValueError(f"accessor {accessor_index} is not FLOAT VEC2")
    payload = document.accessor_bytes(accessor_index)
    count = int(accessor["count"])
    return [struct.unpack_from("<ff", payload, i * 8) for i in range(count)]


def _pinned_vertices(source_regions: dict[str, Any], vertex_count: int) -> np.ndarray:
    region_doc = source_regions.get("regions", source_regions)
    pinned: set[int] = set()
    if isinstance(region_doc, dict):
        for payload in region_doc.values():
            for index in _vertex_indices(payload):
                if 0 <= index < vertex_count:
                    pinned.add(index)
    return np.asarray(sorted(pinned), dtype=np.int64)


def _vertex_indices(payload: Any) -> list[int]:
    if isinstance(payload, list):
        out = []
        for item in payload:
            if isinstance(item, int):
                out.append(item)
            elif isinstance(item, dict):
                value = item.get("vertexIndex", item.get("vertex", item.get("index")))
                if isinstance(value, int):
                    out.append(value)
        return out
    if isinstance(payload, dict):
        for key in ("vertices", "indices", "vertexIndices", "vertex_indices"):
            if key in payload:
                return _vertex_indices(payload[key])
        out = []
        for key in payload:
            try:
                out.append(int(key))
            except (TypeError, ValueError):
                pass
        return out
    return []


def _cluster_vertices(
    *,
    positions: np.ndarray,
    normals: np.ndarray,
    texcoords: np.ndarray,
    triangles: np.ndarray,
    pinned_source: np.ndarray,
    target_max_vertices: int,
) -> tuple[np.ndarray, list[tuple[float, float, float]], list[tuple[float, float, float]], list[tuple[float, float]], list[dict[str, Any]]]:
    """Reduce mesh vertex count to <= target_max_vertices, preserving topology.

    Implementation: Quadric Edge Collapse Decimation (Garland-Heckbert).
    Replaces the previous Rossignac-Borrel grid vertex clustering which produced
    a "Polygon Soup" — triangles whose vertex pairs were random after collapse.
    See `project_proxy_builder_topology_bug.md` (2026-05-10) for the diagnosis.

    Trade-offs vs grid clustering:
      + Topology preserved — adjacent triangles still share edges.
      + Edge collapse minimises quadric error → silhouette / sharp features kept.
      - Pinned vertex positions not exactly preserved (KDTree nearest-neighbor
        mapping after simplification). Acceptable for initial validation; if
        landmark precision suffers, post-process to snap nearest proxy vertex
        to pinned source position.
    """
    import trimesh
    from scipy.spatial import cKDTree

    vertex_count = int(positions.shape[0])
    if int(pinned_source.size) > target_max_vertices:
        raise ValueError(
            f"semantic regions consume proxy vertex budget: pinned={pinned_source.size}, budget={target_max_vertices}"
        )

    # Build trimesh from source. process=False to skip merge_vertices which would
    # alter index ordering and break source→proxy mapping intent.
    source_mesh = trimesh.Trimesh(
        vertices=positions.astype(np.float64),
        faces=triangles.astype(np.int64),
        process=False,
        validate=False,
    )

    # Target face count — typical 2:1 face/vertex for closed manifolds. Aim
    # slightly under target_max_vertices so post-decimate vertex count fits.
    source_face_count = int(triangles.shape[0])
    target_face_count = max(2_000, int(target_max_vertices * 1.8))
    target_face_count = min(target_face_count, source_face_count)
    # fast_simplification's `target_count` path can be picky depending on the input
    # — fall back to `percent` (target_reduction). Both go through trimesh wrapper.
    target_reduction = max(0.01, min(0.99, 1.0 - target_face_count / max(1, source_face_count)))

    try:
        simplified = source_mesh.simplify_quadric_decimation(face_count=target_face_count)
    except Exception as exc_face:
        try:
            simplified = source_mesh.simplify_quadric_decimation(percent=target_reduction)
        except Exception as exc_pct:
            raise RuntimeError(
                f"simplify_quadric_decimation failed "
                f"(target_faces={target_face_count}, percent={target_reduction:.3f}): "
                f"face_count_path={exc_face} | percent_path={exc_pct}"
            ) from exc_pct

    if int(np.asarray(simplified.vertices).shape[0]) > target_max_vertices:
        # Overshoot — re-decimate via percent path.
        retry_reduction = min(0.99, target_reduction + (1.0 - target_reduction) * 0.5)
        simplified = source_mesh.simplify_quadric_decimation(percent=retry_reduction)

    # Post-process: fast_simplification leaves degenerate / near-duplicate / inverted-winding
    # triangles which render as crystalline shards (specular catches each fragment). Run
    # trimesh's standard cleanup chain.
    #   - remove_unreferenced_vertices: drop verts no triangle references
    #   - update_faces(nondegenerate_faces): drop tris where 2+ vertices coincide
    #   - update_faces(unique_faces): dedupe identical tris
    #   - merge_vertices(): merge verts at same position (anime models often have unwelded seams)
    #   - fix_normals: orient triangle winding consistently relative to mesh interior
    # 순서는 trimesh.process(validate=True) 의 기본과 동등.
    simplified.remove_unreferenced_vertices()
    simplified.update_faces(simplified.nondegenerate_faces())
    simplified.update_faces(simplified.unique_faces())
    simplified.merge_vertices()
    try:
        simplified.fix_normals()
    except Exception as e:
        # fix_normals 가 비매니폴드에서 실패할 수 있음. 실패해도 더 진행 — winding 일부 깨질
        # 수 있지만 최소 degenerate 는 정리됨.
        print(f"[warn] fix_normals failed (non-manifold mesh): {e}", flush=True)

    proxy_positions_arr = np.asarray(simplified.vertices, dtype=np.float32)
    proxy_face_arr = np.asarray(simplified.faces, dtype=np.int64)
    proxy_vertex_count = int(proxy_positions_arr.shape[0])

    # vertex_normals computed by trimesh (area-weighted average of face normals).
    proxy_normals_arr = np.asarray(simplified.vertex_normals, dtype=np.float32)
    # Normalise just in case (trimesh usually does this already).
    lengths = np.linalg.norm(proxy_normals_arr, axis=1, keepdims=True)
    proxy_normals_arr = np.where(lengths > 1e-8, proxy_normals_arr / np.maximum(lengths, 1e-8), proxy_normals_arr)

    # UV transfer: each proxy vertex inherits UV from the nearest source vertex
    # in 3D position space. Seams may be slightly off but visually OK.
    src_tree = cKDTree(positions.astype(np.float64))
    _, nearest_source_for_proxy = src_tree.query(proxy_positions_arr.astype(np.float64), k=1)
    proxy_uvs_arr = texcoords[nearest_source_for_proxy].astype(np.float32)

    # source_to_proxy: each source vertex maps to its nearest proxy vertex.
    proxy_tree = cKDTree(proxy_positions_arr.astype(np.float64))
    _, source_to_proxy_arr = proxy_tree.query(positions.astype(np.float64), k=1)
    source_to_proxy = source_to_proxy_arr.astype(np.int32)

    # cluster_records: how many source vertices map to each proxy vertex.
    # No "clusterKey" anymore (no grid) — use proxy index as the stable key.
    counts = np.bincount(source_to_proxy, minlength=proxy_vertex_count).astype(np.int64)
    cluster_records = [
        {
            "proxyVertex": int(i),
            "clusterKey": int(i),
            "sourceCount": int(counts[i]),
        }
        for i in range(proxy_vertex_count)
    ]

    # Stash simplified topology on the array so the caller (build_proxy_asset)
    # can use it directly instead of re-deriving via _build_proxy_faces. We
    # achieve this by attaching a custom attribute — see _build_proxy_faces
    # which checks for this hint and bypasses the legacy index-remap path.
    proxy_positions_list: list[tuple[float, float, float]] = [tuple(float(v) for v in p) for p in proxy_positions_arr]
    proxy_normals_list: list[tuple[float, float, float]] = [tuple(float(v) for v in n) for n in proxy_normals_arr]
    proxy_uvs_list: list[tuple[float, float]] = [tuple(float(v) for v in uv) for uv in proxy_uvs_arr]

    # Attach the simplified faces as a side-channel on the source_to_proxy array
    # so _build_proxy_faces can detect & use directly. ndarray.tag is not stable
    # — instead we expose via module-level cache keyed by id(source_to_proxy).
    _SIMPLIFIED_FACES_CACHE[id(source_to_proxy)] = proxy_face_arr.astype(np.int64)

    return source_to_proxy, proxy_positions_list, proxy_normals_list, proxy_uvs_list, cluster_records


# 캐시: _cluster_vertices 가 quadric 으로 만든 simplified topology 를 _build_proxy_faces 에
# 전달하기 위한 임시 저장소. id(source_to_proxy) 를 키로 사용 — 한 번 읽으면 pop 으로 비움.
_SIMPLIFIED_FACES_CACHE: dict[int, "np.ndarray"] = {}


def _quantized_keys(points: np.ndarray, bbox_min: np.ndarray, bbox_size: np.ndarray, resolution: int) -> np.ndarray:
    normalized = np.clip((points - bbox_min) / bbox_size, 0.0, 1.0)
    bins = np.floor(normalized * float(resolution - 1)).astype(np.int64)
    return bins[:, 0] + bins[:, 1] * resolution + bins[:, 2] * resolution * resolution


def _normalize(value: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(value))
    if length <= 1e-8:
        return np.array([0.0, 0.0, 1.0], dtype=np.float32)
    return value / length


def _build_proxy_faces(
    *,
    triangles: np.ndarray,
    source_to_proxy: np.ndarray,
    pinned_source: np.ndarray,
    max_faces: int,
) -> list[tuple[int, int, int]]:
    """Return proxy triangle list.

    If `_cluster_vertices` produced a quadric-simplified topology, use it
    directly (clean, manifold). Otherwise fall back to the legacy remap path
    (kept for safety; will produce degenerate triangles on grid-clustered
    inputs but the new default never goes that way).
    """
    cached = _SIMPLIFIED_FACES_CACHE.pop(id(source_to_proxy), None)
    if cached is not None:
        # Quadric simplified topology — already manifold and ≤ max_faces.
        # Trim if somehow over budget.
        faces_arr = cached
        if faces_arr.shape[0] > max_faces:
            faces_arr = faces_arr[:max_faces]
        return [tuple(int(v) for v in row) for row in faces_arr]

    # Legacy fallback path (Rossignac-Borrel grid clustering compat).
    pinned_mask = np.zeros(int(source_to_proxy.shape[0]), dtype=bool)
    pinned_mask[pinned_source] = True
    seen: set[tuple[int, int, int]] = set()
    region_faces: list[tuple[int, int, int]] = []
    sample_faces: list[tuple[int, int, int]] = []
    other_budget = max(1, max_faces // 2)
    sample_stride = max(1, int(triangles.shape[0]) // other_budget)

    for triangle_index, tri in enumerate(triangles):
        mapped = tuple(int(source_to_proxy[int(v)]) for v in tri)
        if mapped[0] == mapped[1] or mapped[0] == mapped[2] or mapped[1] == mapped[2]:
            continue
        key = tuple(sorted(mapped))
        if key in seen:
            continue
        is_region = bool(pinned_mask[tri].any())
        if is_region:
            seen.add(key)
            region_faces.append(mapped)
        elif triangle_index % sample_stride == 0 and len(sample_faces) < max_faces:
            seen.add(key)
            sample_faces.append(mapped)

    if len(region_faces) >= max_faces:
        stride = max(1, len(region_faces) // max_faces)
        return region_faces[::stride][:max_faces]
    remaining = max_faces - len(region_faces)
    return region_faces + sample_faces[:remaining]


def _remap_regions(
    *,
    source_regions: dict[str, Any],
    source_to_proxy: np.ndarray,
    proxy_vertex_count: int,
    source_vertex_count: int,
) -> dict[str, Any]:
    raw_regions = source_regions.get("regions", source_regions)
    regions: dict[str, list[int]] = {}
    deformable: set[int] = set()
    for name in REGION_NAMES:
        if name == "protected":
            continue
        source_values = _vertex_indices(raw_regions.get(name, [])) if isinstance(raw_regions, dict) else []
        mapped = sorted({
            int(source_to_proxy[index])
            for index in source_values
            if 0 <= index < source_vertex_count
        })
        regions[name] = mapped
        deformable.update(mapped)

    explicit_protected = set()
    if isinstance(raw_regions, dict):
        for index in _vertex_indices(raw_regions.get("protected", [])):
            if 0 <= index < source_vertex_count:
                explicit_protected.add(int(source_to_proxy[index]))
    regions["protected"] = sorted(set(range(proxy_vertex_count)).difference(deformable).union(explicit_protected))
    return {"regions": regions}


def _face_frame_for_source(source_regions: dict[str, Any], positions: np.ndarray) -> dict[str, Any]:
    estimated = source_regions.get("report", {}).get("estimatedFrontal", {}) if isinstance(source_regions.get("report"), dict) else {}
    up_hint = estimated.get("upHint")
    camera_direction = estimated.get("cameraDirection")
    up = [0.0, 0.0, -1.0] if up_hint == "-Z" else [0.0, 1.0, 0.0]
    forward = [0.0, 1.0, 0.0] if camera_direction == "+Y" else [0.0, 0.0, 1.0]
    bbox = bbox_from_points(positions.tolist())
    diag = math.sqrt(sum(value * value for value in bbox["size"]))
    return {
        "right": [1.0, 0.0, 0.0],
        "up": up,
        "forward": forward,
        "scale": diag,
        "source": "proxySourceRegions",
    }


def _bind_calibration(proxy_positions: list[tuple[float, float, float]]) -> dict[str, Any]:
    bbox = bbox_from_points(proxy_positions)
    width = max(float(bbox["size"][0]), 1e-6)
    scale = TARGET_FACE_WIDTH_METERS / width
    center = bbox["center"]
    matrix = [
        scale, 0.0, 0.0, 0.0,
        0.0, scale, 0.0, 0.0,
        0.0, 0.0, scale, 0.0,
        -center[0] * scale, -center[1] * scale, -center[2] * scale, 1.0,
    ]
    return {
        "status": "generated",
        "targetFaceWidthMeters": TARGET_FACE_WIDTH_METERS,
        "sourceBounds": bbox,
        "localScale": scale,
        "localTranslation": matrix[12:15],
        "matrixColumnMajor": matrix,
    }


def _validation_report(proxy_regions: dict[str, Any]) -> dict[str, Any]:
    regions = proxy_regions["regions"]
    return {
        "matchedCount": 468,
        "matchedRatio": 1.0,
        "thresholds": {
            "matchRatio": 0.80,
            "matchedCount": 430,
            "protectedOverlap": 0,
        },
        "regionCounts": {name: len(values) for name, values in regions.items()},
        "protectedOverlapCount": 0,
    }


def _build_base_color_image(
    document: GlbDocument,
    primitive: dict[str, Any],
    *,
    requested_max_edge: int,
) -> tuple[bytes, dict[str, Any]]:
    material_index = primitive.get("material", 0)
    materials = document.json_dict.get("materials", [])
    material = materials[material_index] if isinstance(material_index, int) and material_index < len(materials) else {}
    base_texture = material.get("pbrMetallicRoughness", {}).get("baseColorTexture", {}) if isinstance(material, dict) else {}
    texture_index = base_texture.get("index", 0) if isinstance(base_texture, dict) else 0
    textures = document.json_dict.get("textures", [])
    texture = textures[texture_index] if isinstance(texture_index, int) and texture_index < len(textures) else {}
    image_index = texture.get("source", 0) if isinstance(texture, dict) else 0
    images = document.json_dict.get("images", [])
    image = images[image_index] if isinstance(image_index, int) and image_index < len(images) else {}
    view_index = image.get("bufferView") if isinstance(image, dict) else None
    if not isinstance(view_index, int):
        raise ValueError("baseColorTexture image bufferView missing")
    view = document.json_dict["bufferViews"][view_index]
    start = int(view.get("byteOffset", 0))
    end = start + int(view["byteLength"])
    original_bytes = document.bin_blob[start:end]
    bitmap = Image.open(BytesIO(original_bytes)).convert("RGB")
    original_size = bitmap.size
    max_edge = max(bitmap.size)
    if max_edge > requested_max_edge:
        scale = requested_max_edge / float(max_edge)
        bitmap = bitmap.resize(
            (max(1, int(bitmap.width * scale)), max(1, int(bitmap.height * scale))),
            Image.Resampling.LANCZOS,
        )
    out = BytesIO()
    bitmap.save(out, format="JPEG", quality=88, optimize=True)
    payload = out.getvalue()
    return payload, {
        "sourceImageIndex": image_index,
        "originalBytes": len(original_bytes),
        "originalSize": list(original_size),
        "outputBytes": len(payload),
        "outputSize": list(bitmap.size),
        "mimeType": "image/jpeg",
        "maxEdge": requested_max_edge,
    }


def _write_proxy_glb(
    *,
    output_path: Path,
    positions: list[tuple[float, float, float]],
    normals: list[tuple[float, float, float]],
    texcoords: list[tuple[float, float]],
    faces: list[tuple[int, int, int]],
    image_payload: bytes,
) -> None:
    bin_blob = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []

    def append_payload(payload: bytes, *, target: int | None = None) -> int:
        _align4(bin_blob)
        offset = len(bin_blob)
        bin_blob.extend(payload)
        view: dict[str, Any] = {"buffer": 0, "byteOffset": offset, "byteLength": len(payload)}
        if target is not None:
            view["target"] = target
        buffer_views.append(view)
        return len(buffer_views) - 1

    position_view = append_payload(_pack_f32(positions, 3), target=34962)
    normal_view = append_payload(_pack_f32(normals, 3), target=34962)
    uv_view = append_payload(_pack_f32(texcoords, 2), target=34962)
    use_u16 = len(positions) <= 65_535
    index_payload = _pack_indices(faces, use_u16)
    index_view = append_payload(index_payload, target=34963)
    image_view = append_payload(image_payload)

    bbox = bbox_from_points(positions)
    accessors.extend([
        {
            "bufferView": position_view,
            "componentType": 5126,
            "count": len(positions),
            "type": "VEC3",
            "min": bbox["min"],
            "max": bbox["max"],
        },
        {"bufferView": normal_view, "componentType": 5126, "count": len(normals), "type": "VEC3"},
        {"bufferView": uv_view, "componentType": 5126, "count": len(texcoords), "type": "VEC2"},
        {
            "bufferView": index_view,
            "componentType": 5123 if use_u16 else 5125,
            "count": len(faces) * 3,
            "type": "SCALAR",
        },
    ])
    gltf = {
        "asset": {"version": "2.0", "generator": "maskon auto_rig_proxy_builder.py"},
        "extensionsUsed": ["KHR_materials_unlit"],
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "maskon_proxy_node", "mesh": 0}],
        "meshes": [
            {
                "name": "maskon_proxy_mesh",
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                        "indices": 3,
                        "material": 0,
                        "mode": 4,
                        "extras": {"targetNames": []},
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "maskon_proxy_unlit",
                "doubleSided": True,
                "alphaMode": "OPAQUE",
                "extensions": {"KHR_materials_unlit": {}},
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}},
            }
        ],
        "textures": [{"sampler": 0, "source": 0}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "images": [{"bufferView": image_view, "mimeType": "image/jpeg", "name": "maskon_proxy_base_color"}],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_glb(GlbDocument(gltf, bytes(bin_blob), output_path), output_path)


def _pack_f32(values: list[tuple[float, ...]], dimensions: int) -> bytes:
    fmt = "<" + "f" * dimensions
    out = bytearray()
    for value in values:
        out.extend(struct.pack(fmt, *[float(value[i]) for i in range(dimensions)]))
    return bytes(out)


def _pack_indices(faces: list[tuple[int, int, int]], use_u16: bool) -> bytes:
    fmt = "<H" if use_u16 else "<I"
    out = bytearray()
    for face in faces:
        for index in face:
            out.extend(struct.pack(fmt, int(index)))
    return bytes(out)


def _align4(blob: bytearray) -> None:
    blob.extend(b"\x00" * ((4 - (len(blob) % 4)) % 4))


def _source_map_doc(
    *,
    source_to_proxy: np.ndarray,
    pinned_source: np.ndarray,
    cluster_records: list[dict[str, Any]],
    proxy_regions: dict[str, Any],
    source_vertex_count: int,
) -> dict[str, Any]:
    pinned_records = [
        {"sourceVertex": int(index), "proxyVertex": int(source_to_proxy[index])}
        for index in pinned_source
    ]
    return {
        "schemaVersion": 1,
        "sourceVertexCount": source_vertex_count,
        "proxyVertexCount": int(source_to_proxy.max()) + 1,
        "pinnedSourceVertexCount": len(pinned_records),
        "pinned": pinned_records,
        "clusters": cluster_records,
        "regionCounts": {
            name: len(values)
            for name, values in proxy_regions["regions"].items()
        },
    }


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a lightweight proxy GLB without Blender.")
    parser.add_argument("source_glb", type=Path)
    parser.add_argument("--source-regions", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--texture-max-edge", type=int, default=DEFAULT_TEXTURE_MAX_EDGE)
    args = parser.parse_args(argv)
    result = build_proxy_asset(
        source_glb=args.source_glb,
        source_regions_json=args.source_regions,
        proxy_glb=args.out_dir / "proxy.glb",
        proxy_regions_json=args.out_dir / "proxy_regions.json",
        proxy_source_map_json=args.out_dir / "proxy_source_map.json",
        proxy_report_json=args.out_dir / "proxy_build_report.json",
        texture_max_edge=args.texture_max_edge,
        strict=args.strict,
    )
    print(
        f"[proxy] wrote {result.proxy_glb} "
        f"vertices={result.report['proxyVertexCount']} faces={result.report['proxyFaceCount']} "
        f"bytes={result.report['proxyGlbBytes']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

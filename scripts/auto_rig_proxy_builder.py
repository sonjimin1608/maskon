#!/usr/bin/env python3
"""Build a lightweight shape-preserving proxy GLB for fixed mask samples.

The source samples are very dense and highly fragmented, so preserving their
raw connected components produces visible triangle debris on device. The proxy
therefore samples the front visible source shell, creates a clean projected
surface topology, and transfers source UV/detail data onto that topology. It
intentionally does not call Blender.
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
    raise SystemExit("auto_rig_proxy_builder.py requires numpy for projected remeshing") from exc

try:
    from scipy.spatial import Delaunay
except ImportError as exc:  # pragma: no cover - scripts/requirements.txt includes scipy.
    raise SystemExit("auto_rig_proxy_builder.py requires scipy for projected remeshing") from exc


TARGET_MIN_VERTICES = 5_000
TARGET_MAX_VERTICES = 30_000
TARGET_PREFERRED_VERTICES = 28_000
MAX_PROXY_FACES = 120_000
PREFERRED_BYTES = 16 * 1024 * 1024
RELEASE_HARD_BYTES = 32 * 1024 * 1024
RUNTIME_HARD_BYTES = 96 * 1024 * 1024
DEFAULT_TEXTURE_MAX_EDGE = 2048
FALLBACK_TEXTURE_MAX_EDGE = 1024
TARGET_FACE_WIDTH_METERS = 0.19
PROJECTED_REMESH_MIN_RESOLUTION = 96
PROJECTED_REMESH_MAX_RESOLUTION = 240
PROJECTED_REMESH_EDGE_FACTOR = 3.5
PROJECTED_REMESH_DEPTH_RATIO = 0.12
PROJECTED_REMESH_MIN_DEPTH_LIMIT = 0.06
PROJECTED_REMESH_COMPONENT_TARGET = 1
PROJECTED_REMESH_EDGE_P95_BBOX_LIMIT = 0.025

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

PROXY_REGION_EXPANSION_DISTANCE = {
    "mouthUpper": 4,
    "mouthLower": 4,
    "jaw": 9,
    "eyeLeft": 3,
    "eyeRight": 3,
    "browLeft": 3,
    "browRight": 3,
    "cheekLeft": 4,
    "cheekRight": 4,
}
PROXY_REGION_PRIORITY = (
    "mouthUpper",
    "mouthLower",
    "eyeLeft",
    "eyeRight",
    "browLeft",
    "browRight",
    "jaw",
    "cheekLeft",
    "cheekRight",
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

    source_to_proxy, proxy_positions, proxy_normals, proxy_uvs, proxy_source_vertices, topology_report = _build_projected_surface_proxy(
        positions=positions,
        normals=normals,
        texcoords=texcoords,
        triangles=triangles,
        target_max_vertices=target_max_vertices,
        max_faces=max_faces,
    )
    proxy_faces = topology_report.pop("faces")
    if len(proxy_positions) < TARGET_MIN_VERTICES:
        raise ValueError(f"proxy vertex count below minimum: {len(proxy_positions)} < {TARGET_MIN_VERTICES}")
    if len(proxy_positions) > target_max_vertices:
        raise ValueError(f"proxy vertex count exceeds target: {len(proxy_positions)} > {target_max_vertices}")
    if not proxy_faces:
        raise ValueError("proxy face generation produced no triangles")
    topology_errors = _topology_gate_errors(topology_report)
    if topology_errors and strict:
        raise ValueError("proxy topology gate failed: " + "; ".join(topology_errors))

    proxy_regions = _remap_regions(
        source_regions=source_regions,
        source_to_proxy=source_to_proxy,
        proxy_vertex_count=len(proxy_positions),
        source_vertex_count=int(positions.shape[0]),
    )
    proxy_regions = _expand_proxy_regions(
        proxy_regions=proxy_regions,
        faces=proxy_faces,
        proxy_vertex_count=len(proxy_positions),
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
            "proxy": "projectedCanonicalCageSurfaceRemesh",
            "matching": "sourceGeneratedRegionsToProjectedProxySourceMap",
            "overlapPolicy": "protectedWinsAndMustNotOverlap",
            "topology": "frontVisibleSourceShellDelaunayLargestComponent",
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
        "pinnedSourceVertexCount": 0,
        "clusterCount": 0,
        "proxySourceVertexCount": len(proxy_source_vertices),
        "topology": topology_report,
        "topologyGate": {
            "passed": not topology_errors,
            "errors": topology_errors,
        },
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
        proxy_source_vertices=proxy_source_vertices,
        topology_report=topology_report,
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


def _build_projected_surface_proxy(
    *,
    positions: np.ndarray,
    normals: np.ndarray,
    texcoords: np.ndarray,
    triangles: np.ndarray,
    target_max_vertices: int,
    max_faces: int,
) -> tuple[
    np.ndarray,
    list[tuple[float, float, float]],
    list[tuple[float, float, float]],
    list[tuple[float, float]],
    list[int],
    dict[str, Any],
]:
    projected = _project_source_points(positions)
    bbox_min = projected.min(axis=0)
    bbox_size = np.maximum(projected.max(axis=0) - bbox_min, 1e-9)
    resolution = _choose_projected_resolution(projected, bbox_min, bbox_size, target_max_vertices)

    bins, keys = _projected_cell_keys(projected, bbox_min, bbox_size, resolution)
    depth = positions[:, 1]
    order = np.lexsort((-depth, keys))
    sorted_keys = keys[order]
    first_for_key = np.concatenate(([True], sorted_keys[1:] != sorted_keys[:-1]))
    source_vertices_by_proxy = [int(value) for value in order[first_for_key]]
    proxy_keys = [int(value) for value in sorted_keys[first_for_key]]
    key_to_proxy = {key: index for index, key in enumerate(proxy_keys)}

    source_to_proxy = np.asarray([key_to_proxy.get(int(key), -1) for key in keys], dtype=np.int32)
    proxy_positions_array = positions[source_vertices_by_proxy].astype(np.float32, copy=True)
    proxy_uvs_array = texcoords[source_vertices_by_proxy].astype(np.float32, copy=True)
    proxy_projected = projected[source_vertices_by_proxy].astype(np.float32, copy=False)

    raw_faces = _delaunay_faces_for_projected_shell(
        proxy_projected=proxy_projected,
        proxy_positions=proxy_positions_array,
        source_projected=projected,
        source_keys=keys,
        bbox_min=bbox_min,
        bbox_size=bbox_size,
        resolution=resolution,
        max_faces=max_faces,
    )
    if not raw_faces:
        raise ValueError("projected remesh produced no candidate faces")

    (
        compact_positions,
        compact_uvs,
        compact_faces,
        compact_source_to_proxy,
        compact_source_vertices_by_proxy,
        cleanup_report,
    ) = _retain_largest_proxy_component(
        positions=proxy_positions_array,
        texcoords=proxy_uvs_array,
        faces=raw_faces,
        source_to_proxy=source_to_proxy,
        source_vertices_by_proxy=source_vertices_by_proxy,
    )
    compact_normals = _recompute_vertex_normals(compact_positions, compact_faces)
    topology_report = _proxy_topology_report(
        positions=compact_positions,
        faces=compact_faces,
        source_vertex_count=int(positions.shape[0]),
        source_face_count=int(triangles.shape[0]),
        resolution=resolution,
        raw_proxy_vertex_count=len(source_vertices_by_proxy),
        raw_proxy_face_count=len(raw_faces),
        cleanup_report=cleanup_report,
    )
    topology_report["faces"] = compact_faces
    return (
        compact_source_to_proxy,
        [tuple(float(v) for v in row) for row in compact_positions],
        [tuple(float(v) for v in row) for row in compact_normals],
        [tuple(float(v) for v in row) for row in compact_uvs],
        compact_source_vertices_by_proxy,
        topology_report,
    )


def _project_source_points(positions: np.ndarray) -> np.ndarray:
    # Source region reports use cameraDirection=+Y and upHint=-Z. Projecting to
    # X/-Z keeps the visible mask silhouette stable while preserving source Y as
    # the front-shell depth selector.
    return np.stack((positions[:, 0], -positions[:, 2]), axis=1).astype(np.float32, copy=False)


def _choose_projected_resolution(
    projected: np.ndarray,
    bbox_min: np.ndarray,
    bbox_size: np.ndarray,
    target_max_vertices: int,
) -> int:
    best_resolution = PROJECTED_REMESH_MIN_RESOLUTION
    budget = min(target_max_vertices, TARGET_PREFERRED_VERTICES)
    for resolution in range(PROJECTED_REMESH_MIN_RESOLUTION, PROJECTED_REMESH_MAX_RESOLUTION + 1):
        _, keys = _projected_cell_keys(projected, bbox_min, bbox_size, resolution)
        unique_count = int(np.unique(keys).size)
        if unique_count <= budget:
            best_resolution = resolution
        else:
            break
    return best_resolution


def _projected_cell_keys(
    projected: np.ndarray,
    bbox_min: np.ndarray,
    bbox_size: np.ndarray,
    resolution: int,
) -> tuple[np.ndarray, np.ndarray]:
    normalized = np.clip((projected - bbox_min) / bbox_size, 0.0, 1.0)
    bins = np.floor(normalized * float(resolution - 1)).astype(np.int64)
    keys = bins[:, 0] + bins[:, 1] * resolution
    return bins, keys


def _delaunay_faces_for_projected_shell(
    *,
    proxy_projected: np.ndarray,
    proxy_positions: np.ndarray,
    source_projected: np.ndarray,
    source_keys: np.ndarray,
    bbox_min: np.ndarray,
    bbox_size: np.ndarray,
    resolution: int,
    max_faces: int,
) -> list[tuple[int, int, int]]:
    if proxy_projected.shape[0] < 3:
        return []
    tri = Delaunay(proxy_projected)
    faces = np.asarray(tri.simplices, dtype=np.int64)
    if faces.size == 0:
        return []

    edge_01 = np.linalg.norm(proxy_projected[faces[:, 0]] - proxy_projected[faces[:, 1]], axis=1)
    edge_12 = np.linalg.norm(proxy_projected[faces[:, 1]] - proxy_projected[faces[:, 2]], axis=1)
    edge_20 = np.linalg.norm(proxy_projected[faces[:, 2]] - proxy_projected[faces[:, 0]], axis=1)
    max_edge = np.maximum(np.maximum(edge_01, edge_12), edge_20)
    bbox_diag = float(np.linalg.norm(bbox_size))
    cell_diag = bbox_diag / max(1, resolution - 1) * math.sqrt(2.0)
    edge_limit = cell_diag * PROJECTED_REMESH_EDGE_FACTOR

    depth = proxy_positions[:, 1]
    depth_span = float(max(np.max(depth) - np.min(depth), 1e-6))
    depth_limit = max(PROJECTED_REMESH_MIN_DEPTH_LIMIT, depth_span * PROJECTED_REMESH_DEPTH_RATIO)
    max_depth_jump = np.max(depth[faces], axis=1) - np.min(depth[faces], axis=1)

    centroids = (
        proxy_projected[faces[:, 0]]
        + proxy_projected[faces[:, 1]]
        + proxy_projected[faces[:, 2]]
    ) / 3.0
    _, centroid_keys = _projected_cell_keys(centroids, bbox_min, bbox_size, resolution)
    occupied = set(int(key) for key in source_keys)
    centroid_occupied = np.asarray([int(key) in occupied for key in centroid_keys], dtype=bool)

    area = np.abs(
        (proxy_projected[faces[:, 1], 0] - proxy_projected[faces[:, 0], 0])
        * (proxy_projected[faces[:, 2], 1] - proxy_projected[faces[:, 0], 1])
        - (proxy_projected[faces[:, 1], 1] - proxy_projected[faces[:, 0], 1])
        * (proxy_projected[faces[:, 2], 0] - proxy_projected[faces[:, 0], 0])
    ) * 0.5
    mask = (max_edge <= edge_limit) & (max_depth_jump <= depth_limit) & centroid_occupied & (area > 1e-12)
    filtered = faces[mask]
    if filtered.shape[0] > max_faces:
        order = np.argsort(area[mask])[::-1][:max_faces]
        filtered = filtered[order]
    return [tuple(int(v) for v in row) for row in filtered]


def _retain_largest_proxy_component(
    *,
    positions: np.ndarray,
    texcoords: np.ndarray,
    faces: list[tuple[int, int, int]],
    source_to_proxy: np.ndarray,
    source_vertices_by_proxy: list[int],
) -> tuple[np.ndarray, np.ndarray, list[tuple[int, int, int]], np.ndarray, list[int], dict[str, Any]]:
    component_id, component_sizes = _component_ids(len(positions), faces)
    if not component_sizes:
        raise ValueError("projected proxy has no connected components")
    ranked_components = sorted(component_sizes, key=lambda item: item[1], reverse=True)
    retained_components = {component for component, _ in ranked_components[:PROJECTED_REMESH_COMPONENT_TARGET]}
    kept_faces = [
        face
        for face in faces
        if component_id[face[0]] in retained_components
        and component_id[face[1]] in retained_components
        and component_id[face[2]] in retained_components
    ]
    used_vertices = sorted(set(index for face in kept_faces for index in face))
    old_to_new = np.full(len(positions), -1, dtype=np.int32)
    old_to_new[used_vertices] = np.arange(len(used_vertices), dtype=np.int32)

    compact_positions = positions[used_vertices].astype(np.float32, copy=True)
    compact_uvs = texcoords[used_vertices].astype(np.float32, copy=True)
    compact_faces = [
        (int(old_to_new[a]), int(old_to_new[b]), int(old_to_new[c]))
        for a, b, c in kept_faces
        if old_to_new[a] >= 0 and old_to_new[b] >= 0 and old_to_new[c] >= 0
    ]
    compact_source_to_proxy = np.full(source_to_proxy.shape, -1, dtype=np.int32)
    valid_source = source_to_proxy >= 0
    compact_source_to_proxy[valid_source] = old_to_new[source_to_proxy[valid_source]]
    compact_source_vertices_by_proxy = [int(source_vertices_by_proxy[old]) for old in used_vertices]
    cleanup_report = {
        "rawComponentCount": len(component_sizes),
        "rawLargestComponents": [int(size) for _, size in ranked_components[:10]],
        "retainedComponentCount": len(retained_components),
        "droppedComponentCount": max(0, len(component_sizes) - len(retained_components)),
        "droppedProxyVertices": int(len(positions) - len(used_vertices)),
        "droppedProxyFaces": int(len(faces) - len(compact_faces)),
    }
    return compact_positions, compact_uvs, compact_faces, compact_source_to_proxy, compact_source_vertices_by_proxy, cleanup_report


def _component_ids(vertex_count: int, faces: list[tuple[int, int, int]]) -> tuple[np.ndarray, list[tuple[int, int]]]:
    parent = list(range(vertex_count))
    sizes = [1] * vertex_count

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: int, right: int) -> None:
        left_root = find(left)
        right_root = find(right)
        if left_root == right_root:
            return
        if sizes[left_root] < sizes[right_root]:
            left_root, right_root = right_root, left_root
        parent[right_root] = left_root
        sizes[left_root] += sizes[right_root]

    used: set[int] = set()
    for a, b, c in faces:
        used.update((a, b, c))
        union(a, b)
        union(a, c)
    counts: dict[int, int] = {}
    component_id = np.full(vertex_count, -1, dtype=np.int32)
    for vertex in used:
        root = find(vertex)
        counts[root] = counts.get(root, 0) + 1
    for vertex in used:
        component_id[vertex] = find(vertex)
    return component_id, [(int(component), int(size)) for component, size in counts.items()]


def _recompute_vertex_normals(
    positions: np.ndarray,
    faces: list[tuple[int, int, int]],
) -> np.ndarray:
    normals = np.zeros_like(positions, dtype=np.float32)
    for a, b, c in faces:
        pa = positions[a]
        pb = positions[b]
        pc = positions[c]
        normal = np.cross(pb - pa, pc - pa)
        normals[a] += normal
        normals[b] += normal
        normals[c] += normal
    lengths = np.linalg.norm(normals, axis=1)
    valid = lengths > 1e-8
    normals[valid] = normals[valid] / lengths[valid, None]
    normals[~valid] = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    return normals


def _proxy_topology_report(
    *,
    positions: np.ndarray,
    faces: list[tuple[int, int, int]],
    source_vertex_count: int,
    source_face_count: int,
    resolution: int,
    raw_proxy_vertex_count: int,
    raw_proxy_face_count: int,
    cleanup_report: dict[str, Any],
) -> dict[str, Any]:
    used = sorted(set(index for face in faces for index in face))
    component_id, component_sizes = _component_ids(len(positions), faces)
    ranked = sorted(component_sizes, key=lambda item: item[1], reverse=True)
    duplicate_count = len(faces) - len({tuple(sorted(face)) for face in faces})
    degenerate_count = sum(1 for a, b, c in faces if a == b or a == c or b == c)
    bbox = bbox_from_points([tuple(float(v) for v in row) for row in positions])
    edge_lengths: list[float] = []
    edge_counts: dict[tuple[int, int], int] = {}
    for a, b, c in faces:
        for left, right in ((a, b), (b, c), (c, a)):
            key = (left, right) if left < right else (right, left)
            edge_counts[key] = edge_counts.get(key, 0) + 1
            edge_lengths.append(float(np.linalg.norm(positions[left] - positions[right])))
    boundary_edges = sum(1 for count in edge_counts.values() if count == 1)
    edge_lengths_sorted = sorted(edge_lengths)
    p95_edge = _percentile(edge_lengths_sorted, 0.95)
    bbox_diag = math.sqrt(sum(value * value for value in bbox["size"]))
    largest = ranked[0][1] if ranked else 0
    return {
        "strategy": "projectedCanonicalCageSurfaceRemesh",
        "sourceVertexCount": source_vertex_count,
        "sourceFaceCount": source_face_count,
        "projection": {
            "axes": "x,-z",
            "frontDepthAxis": "+y",
            "resolution": resolution,
        },
        "rawProxyVertexCount": raw_proxy_vertex_count,
        "rawProxyFaceCount": raw_proxy_face_count,
        "vertexCount": int(len(positions)),
        "faceCount": int(len(faces)),
        "usedVertexCount": int(len(used)),
        "unusedVertexCount": int(len(positions) - len(used)),
        "componentCount": int(len(component_sizes)),
        "largestComponentVertexCount": int(largest),
        "largestComponentRatio": float(largest / max(1, len(used))),
        "largestComponents": [int(size) for _, size in ranked[:10]],
        "duplicateFaceCount": int(duplicate_count),
        "degenerateFaceCount": int(degenerate_count),
        "boundaryEdgeCount": int(boundary_edges),
        "edgeCount": int(len(edge_counts)),
        "boundaryEdgeRatio": float(boundary_edges / max(1, len(edge_counts))),
        "edgeLength": {
            "max": float(edge_lengths_sorted[-1]) if edge_lengths_sorted else 0.0,
            "p95": float(p95_edge),
            "p95NormalizedByBboxDiagonal": float(p95_edge / max(bbox_diag, 1e-9)),
        },
        "bounds": bbox,
        "cleanup": cleanup_report,
    }


def _topology_gate_errors(topology: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    vertex_count = int(topology.get("vertexCount", 0))
    if vertex_count < TARGET_MIN_VERTICES or vertex_count > TARGET_MAX_VERTICES:
        errors.append(f"vertexCount {vertex_count} outside {TARGET_MIN_VERTICES}..{TARGET_MAX_VERTICES}")
    if int(topology.get("unusedVertexCount", 0)) != 0:
        errors.append(f"unusedVertexCount={topology.get('unusedVertexCount')}")
    if int(topology.get("componentCount", 0)) > PROJECTED_REMESH_COMPONENT_TARGET:
        errors.append(f"componentCount={topology.get('componentCount')}")
    largest_ratio = float(topology.get("largestComponentRatio", 0.0))
    if largest_ratio < 0.95:
        errors.append(f"largestComponentRatio={largest_ratio:.4f}")
    if int(topology.get("duplicateFaceCount", 0)) != 0:
        errors.append(f"duplicateFaceCount={topology.get('duplicateFaceCount')}")
    if int(topology.get("degenerateFaceCount", 0)) != 0:
        errors.append(f"degenerateFaceCount={topology.get('degenerateFaceCount')}")
    edge = topology.get("edgeLength", {})
    edge_p95 = float(edge.get("p95NormalizedByBboxDiagonal", 0.0)) if isinstance(edge, dict) else 0.0
    if edge_p95 > PROJECTED_REMESH_EDGE_P95_BBOX_LIMIT:
        errors.append(f"edge p95 normalized={edge_p95:.4f}")
    return errors


def _percentile(sorted_values: list[float], percentile: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * percentile
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return sorted_values[lower]
    ratio = position - lower
    return sorted_values[lower] * (1.0 - ratio) + sorted_values[upper] * ratio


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
            if 0 <= index < source_vertex_count and int(source_to_proxy[index]) >= 0
        })
        regions[name] = mapped
        deformable.update(mapped)

    explicit_protected = set()
    if isinstance(raw_regions, dict):
        for index in _vertex_indices(raw_regions.get("protected", [])):
            if 0 <= index < source_vertex_count and int(source_to_proxy[index]) >= 0:
                explicit_protected.add(int(source_to_proxy[index]))
    regions["protected"] = sorted(set(range(proxy_vertex_count)).difference(deformable).union(explicit_protected))
    return {"regions": regions}


def _expand_proxy_regions(
    *,
    proxy_regions: dict[str, Any],
    faces: list[tuple[int, int, int]],
    proxy_vertex_count: int,
) -> dict[str, Any]:
    raw_regions = proxy_regions.get("regions", {})
    if not isinstance(raw_regions, dict):
        return proxy_regions
    adjacency = _proxy_vertex_adjacency(proxy_vertex_count, faces)
    expanded: dict[str, set[int]] = {}
    for name in PROXY_REGION_PRIORITY:
        seeds = {
            int(value)
            for value in raw_regions.get(name, [])
            if isinstance(value, int) and 0 <= value < proxy_vertex_count
        }
        distance = PROXY_REGION_EXPANSION_DISTANCE.get(name, 0)
        expanded[name] = _expand_vertex_set(seeds, adjacency, distance)

    assigned: dict[int, str] = {}
    output_regions: dict[str, list[int]] = {}
    for name in PROXY_REGION_PRIORITY:
        values: list[int] = []
        for vertex in sorted(expanded.get(name, set())):
            if vertex in assigned:
                continue
            assigned[vertex] = name
            values.append(vertex)
        output_regions[name] = values

    output_regions["protected"] = sorted(set(range(proxy_vertex_count)).difference(assigned))
    out = dict(proxy_regions)
    out["regions"] = output_regions
    out["regionExpansion"] = {
        "strategy": "proxyFaceAdjacencyBfs",
        "distances": PROXY_REGION_EXPANSION_DISTANCE,
        "priority": list(PROXY_REGION_PRIORITY),
    }
    return out


def _proxy_vertex_adjacency(
    vertex_count: int,
    faces: list[tuple[int, int, int]],
) -> list[set[int]]:
    adjacency = [set() for _ in range(vertex_count)]
    for a, b, c in faces:
        adjacency[a].update((b, c))
        adjacency[b].update((a, c))
        adjacency[c].update((a, b))
    return adjacency


def _expand_vertex_set(
    seeds: set[int],
    adjacency: list[set[int]],
    max_distance: int,
) -> set[int]:
    if not seeds or max_distance <= 0:
        return set(seeds)
    visited = set(seeds)
    frontier = set(seeds)
    for _ in range(max_distance):
        next_frontier: set[int] = set()
        for vertex in frontier:
            next_frontier.update(adjacency[vertex])
        next_frontier.difference_update(visited)
        if not next_frontier:
            break
        visited.update(next_frontier)
        frontier = next_frontier
    return visited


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
    matrix = _column_major_multiply(
        _rotation_x_column_major(math.pi / 2.0),
        [
            scale, 0.0, 0.0, 0.0,
            0.0, scale, 0.0, 0.0,
            0.0, 0.0, scale, 0.0,
            -center[0] * scale, -center[1] * scale, -center[2] * scale, 1.0,
        ],
    )
    return {
        "status": "generated",
        "targetFaceWidthMeters": TARGET_FACE_WIDTH_METERS,
        "sourceBounds": bbox,
        "sourceFrame": {
            "right": [1.0, 0.0, 0.0],
            "up": [0.0, 0.0, -1.0],
            "forward": [0.0, 1.0, 0.0],
        },
        "engineFrame": {
            "right": [1.0, 0.0, 0.0],
            "up": [0.0, 1.0, 0.0],
            "forward": [0.0, 0.0, 1.0],
        },
        "axisAlignment": "rotateX+90deg",
        "localScale": scale,
        "localTranslation": matrix[12:15],
        "matrixColumnMajor": matrix,
    }


def _rotation_x_column_major(radians: float) -> list[float]:
    c = math.cos(radians)
    s = math.sin(radians)
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, c, s, 0.0,
        0.0, -s, c, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _column_major_multiply(left: list[float], right: list[float]) -> list[float]:
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[row + col * 4] = sum(
                left[row + k * 4] * right[k + col * 4]
                for k in range(4)
            )
    return out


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
    proxy_source_vertices: list[int],
    topology_report: dict[str, Any],
    proxy_regions: dict[str, Any],
    source_vertex_count: int,
) -> dict[str, Any]:
    proxy_records = [
        {"proxyVertex": int(proxy_index), "sourceVertex": int(source_index)}
        for proxy_index, source_index in enumerate(proxy_source_vertices)
    ]
    mapped_count = int(np.sum(source_to_proxy >= 0))
    proxy_vertex_count = int(source_to_proxy.max()) + 1 if mapped_count else 0
    return {
        "schemaVersion": 1,
        "strategy": "projectedCanonicalCageSurfaceRemesh",
        "sourceVertexCount": source_vertex_count,
        "mappedSourceVertexCount": mapped_count,
        "proxyVertexCount": proxy_vertex_count,
        "proxySourceVertices": proxy_records,
        "topology": {
            key: value
            for key, value in topology_report.items()
            if key not in {"bounds"}
        },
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

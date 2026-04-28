from __future__ import annotations

import copy
import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any


COMPONENT_SIZE = {
    5120: 1,
    5121: 1,
    5122: 2,
    5123: 2,
    5125: 4,
    5126: 4,
}
COMPONENT_FORMAT = {
    5120: "b",
    5121: "B",
    5122: "h",
    5123: "H",
    5125: "I",
    5126: "f",
}
TYPE_COMPONENTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}
TRIANGLES_MODE = 4
SUPPORTED_STATUS = "ok"
LOW_CONFIDENCE_STATUS = "low_confidence"
UNSUPPORTED_STATUS = "unsupported_topology"
CANONICAL_OUTLINE_HEIGHT = 2.0
CONFIDENCE_OK_THRESHOLD = 0.75
ANCHOR_CONFIDENCE_THRESHOLD = 0.55
FLOAT_EPSILON = 1e-9
FACE_LANDMARK_INDICES = {
    "forehead": 10,
    "noseBridge": 168,
    "chin": 152,
    "leftTemple": 127,
    "rightTemple": 356,
    "leftEyeOuter": 33,
    "rightEyeOuter": 263,
    "leftCheek": 234,
    "rightCheek": 454,
}
ANCHOR_TARGETS = {
    "forehead": ((0.0, 0.82, -0.10), (2.0, 3.0, 1.0)),
    "noseBridge": ((0.0, 0.00, 0.95), (1.5, 1.5, 4.5)),
    "chin": ((0.0, -0.95, -0.25), (2.0, 3.0, 1.0)),
    "leftTemple": ((-0.80, 0.45, 0.00), (3.5, 2.0, 1.0)),
    "rightTemple": ((0.80, 0.45, 0.00), (3.5, 2.0, 1.0)),
    "leftEyeOuter": ((-0.48, 0.24, 0.40), (3.0, 2.5, 2.5)),
    "rightEyeOuter": ((0.48, 0.24, 0.40), (3.0, 2.5, 2.5)),
    "leftCheek": ((-0.62, -0.02, 0.25), (3.0, 2.0, 2.0)),
    "rightCheek": ((0.62, -0.02, 0.25), (3.0, 2.0, 2.0)),
}
LEFT_RIGHT_PAIRS = [
    ("leftTemple", "rightTemple"),
    ("leftEyeOuter", "rightEyeOuter"),
    ("leftCheek", "rightCheek"),
]


Vec3 = tuple[float, float, float]
Vec4 = tuple[float, float, float, float]
Mat3 = tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]


@dataclass(frozen=True)
class CandidateVertex:
    primitive: int
    vertex: int
    position: Vec3
    normalizedPosition: Vec3
    score: float
    confidence: float
    normal: Vec3 | None = None


@dataclass(frozen=True)
class PrimitiveGeometry:
    primitive: int
    meshIndex: int
    meshPrimitiveIndex: int
    nodeIndex: int
    worldLinear: Mat3
    worldTranslation: Vec3
    positionAccessor: int
    normalAccessor: int | None
    tangentAccessor: int | None
    positions: list[Vec3]
    normals: list[Vec3] | None
    tangents: list[Vec4] | None


@dataclass(frozen=True)
class TransformCandidate:
    right: Vec3
    up: Vec3
    front: Vec3
    rotationRows: Mat3
    anchors: dict[str, CandidateVertex]
    outline: dict[str, CandidateVertex]
    boundsMin: Vec3
    boundsMax: Vec3
    score: float
    symmetryResidual: float
    noseFrontScore: float
    outlinePlausibility: float


@dataclass(frozen=True)
class PivotInfo:
    strategy: str
    position: Vec3
    confidence: float


@dataclass(frozen=True)
class ScaleInfo:
    strategy: str
    uniformScale: float
    confidence: float
    sourceHeight: float


@dataclass(frozen=True)
class AnalysisResult:
    candidate: TransformCandidate
    secondBestScore: float
    pivot: PivotInfo
    scale: ScaleInfo
    confidence: dict[str, float]
    warnings: list[str]
    status: str
    normalizationApplied: bool
    unsupportedReasons: list[str]
    sourceBoundsMin: Vec3
    sourceBoundsMax: Vec3
    sourceCentroid: Vec3
    sourcePrimitiveCount: int


def load_glb(path: Path) -> tuple[dict[str, Any], bytes]:
    data = path.read_bytes()
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise ValueError(f"{path} is not a valid GLB file")
    if version != 2:
        raise ValueError(f"Expected GLB version 2, got {version}")
    if length != len(data):
        raise ValueError("GLB length header does not match file size")

    json_chunk = None
    bin_chunk = b""
    offset = 12
    while offset < len(data):
        chunk_length, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk = data[offset : offset + chunk_length]
        offset += chunk_length
        if chunk_type == 0x4E4F534A:
            json_chunk = json.loads(chunk.decode("utf-8"))
        elif chunk_type == 0x004E4942:
            bin_chunk = chunk

    if json_chunk is None:
        raise ValueError("GLB is missing a JSON chunk")
    return json_chunk, bin_chunk


def write_glb(path: Path, gltf: dict[str, Any], blob: bytes) -> None:
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_padded = pad_bytes(json_bytes, b" ")
    bin_padded = pad_bytes(blob, b"\x00")
    total_length = 12 + 8 + len(json_padded) + 8 + len(bin_padded)
    path.write_bytes(
        struct.pack("<III", 0x46546C67, 2, total_length)
        + struct.pack("<II", len(json_padded), 0x4E4F534A)
        + json_padded
        + struct.pack("<II", len(bin_padded), 0x004E4942)
        + bin_padded,
    )


def read_accessor(gltf: dict[str, Any], blob: bytes, accessor_index: int) -> list[tuple[float, ...]]:
    accessor = gltf["accessors"][accessor_index]
    component_type = accessor["componentType"]
    component_count = TYPE_COMPONENTS[accessor["type"]]
    values = read_accessor_values(
        gltf=gltf,
        blob=blob,
        buffer_view_index=accessor.get("bufferView"),
        component_type=component_type,
        component_count=component_count,
        count=accessor["count"],
        byte_offset=accessor.get("byteOffset", 0),
        zero_fill=accessor.get("bufferView") is None,
    )
    sparse = accessor.get("sparse")
    if sparse:
        sparse_indices = read_accessor_values(
            gltf=gltf,
            blob=blob,
            buffer_view_index=sparse["indices"]["bufferView"],
            component_type=sparse["indices"]["componentType"],
            component_count=1,
            count=sparse["count"],
            byte_offset=sparse["indices"].get("byteOffset", 0),
        )
        sparse_values = read_accessor_values(
            gltf=gltf,
            blob=blob,
            buffer_view_index=sparse["values"]["bufferView"],
            component_type=component_type,
            component_count=component_count,
            count=sparse["count"],
            byte_offset=sparse["values"].get("byteOffset", 0),
        )
        for index_value, sparse_value in zip(sparse_indices, sparse_values):
            values[int(index_value[0])] = sparse_value
    return values


def read_accessor_values(
    gltf: dict[str, Any],
    blob: bytes,
    buffer_view_index: int | None,
    component_type: int,
    component_count: int,
    count: int,
    byte_offset: int = 0,
    zero_fill: bool = False,
) -> list[tuple[float, ...]]:
    if buffer_view_index is None:
        if not zero_fill:
            raise ValueError("Accessor is missing a bufferView")
        default_component = zero_component_value(component_type)
        return [tuple(default_component for _ in range(component_count)) for _ in range(count)]

    buffer_view = gltf["bufferViews"][buffer_view_index]
    fmt = "<" + (COMPONENT_FORMAT[component_type] * component_count)
    stride = buffer_view.get("byteStride", COMPONENT_SIZE[component_type] * component_count)
    offset = buffer_view.get("byteOffset", 0) + byte_offset

    values: list[tuple[float, ...]] = []
    for index in range(count):
        cursor = offset + (index * stride)
        values.append(struct.unpack_from(fmt, blob, cursor))
    return values


def zero_component_value(component_type: int) -> int | float:
    return 0.0 if component_type == 5126 else 0


def inspect_asset(path: Path) -> dict[str, Any]:
    gltf, blob = load_glb(path)
    analysis = analyze_asset(gltf, blob)
    metadata_hint = load_normalized_metadata(path)
    materials = gltf.get("materials", [])
    mesh_instances, _, _ = collect_mesh_instances(gltf, blob, gltf.get("scene", 0))
    candidate_axes = {
        "symmetryAxis": "x",
        "frontAxis": signed_axis_name(analysis.candidate.front),
        "upAxis": signed_axis_name(analysis.candidate.up),
        "rightAxis": signed_axis_name(analysis.candidate.right),
    }
    status = analysis.status
    confidence = analysis.confidence
    warnings = analysis.warnings

    if metadata_hint is not None and metadata_hint.get("normalizationApplied"):
        candidate_axes = {
            "symmetryAxis": metadata_hint.get("detectedSourceBasis", {}).get("symmetryAxis", "x"),
            "frontAxis": "+z",
            "upAxis": "+y",
            "rightAxis": "+x",
        }
        status = metadata_hint.get("status", status)
        confidence = metadata_hint.get("confidence", confidence)
        warnings = metadata_hint.get("warnings", warnings)

    return {
        "assetPath": str(path).replace("\\", "/"),
        "scene": gltf.get("scene", 0),
        "nodeCount": len(gltf.get("nodes", [])),
        "primitiveCount": analysis.sourcePrimitiveCount,
        "materials": [
            {
                "index": index,
                "name": material.get("name"),
                "doubleSided": material.get("doubleSided", False),
            }
            for index, material in enumerate(materials)
        ],
        "bounds": {
            "min": list(analysis.sourceBoundsMin),
            "max": list(analysis.sourceBoundsMax),
            "size": list(vec_sub(analysis.sourceBoundsMax, analysis.sourceBoundsMin)),
            "center": list(vec_scale(vec_add(analysis.sourceBoundsMin, analysis.sourceBoundsMax), 0.5)),
        },
        "centroid": list(analysis.sourceCentroid),
        "candidateAxes": candidate_axes,
        "status": status,
        "confidence": confidence,
        "warnings": warnings,
        "metadataHintUsed": metadata_hint is not None and metadata_hint.get("normalizationApplied", False),
        "primitives": [
            {
                "primitive": instance.primitive,
                "meshIndex": instance.meshIndex,
                "meshPrimitiveIndex": instance.meshPrimitiveIndex,
                "nodeIndex": instance.nodeIndex,
                "vertexCount": gltf["accessors"][instance.positionAccessor]["count"],
                "material": gltf["meshes"][instance.meshIndex]["primitives"][instance.meshPrimitiveIndex].get("material"),
                "bounds": {
                    "min": gltf["accessors"][instance.positionAccessor].get("min"),
                    "max": gltf["accessors"][instance.positionAccessor].get("max"),
                },
            }
            for instance in mesh_instances
        ],
        "fitAnchorCandidates": {
            name: candidate_vertex_to_json(name, candidate, include_landmark=True)
            for name, candidate in analysis.candidate.anchors.items()
        },
        "fitOutlineCandidates": {
            name: candidate_vertex_to_json(name, candidate, include_landmark=False)
            for name, candidate in analysis.candidate.outline.items()
        },
    }


def load_normalized_metadata(path: Path) -> dict[str, Any] | None:
    metadata_path = path.with_suffix(".meta.json")
    if not metadata_path.exists():
        return None
    return json.loads(metadata_path.read_text(encoding="utf-8"))


def normalize_asset(path: Path, out_dir: Path | None = None) -> dict[str, Any]:
    source_path = path.resolve()
    output_dir = (out_dir or source_path.parent).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    normalized_asset_path = output_dir / f"{source_path.stem}.normalized.glb"
    metadata_path = output_dir / f"{source_path.stem}.normalized.meta.json"

    gltf, blob = load_glb(source_path)
    analysis = analyze_asset(gltf, blob)

    if analysis.normalizationApplied:
        normalized_gltf, normalized_blob = rebuild_normalized_glb(gltf, blob, analysis)
        write_glb(normalized_asset_path, normalized_gltf, normalized_blob)
    else:
        normalized_asset_path.write_bytes(source_path.read_bytes())

    metadata = build_normalization_metadata(
        source_path=source_path,
        normalized_asset_path=normalized_asset_path,
        analysis=analysis,
    )
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return metadata


def analyze_asset(gltf: dict[str, Any], blob: bytes) -> AnalysisResult:
    scene_index = gltf.get("scene", 0)
    scenes = gltf.get("scenes", [])
    if scene_index >= len(scenes):
        raise ValueError("GLB scene index is out of range")

    mesh_instances, topology_warnings, unsupported_reasons = collect_mesh_instances(gltf, blob, scene_index)
    if not mesh_instances:
        raise ValueError("GLB does not contain any supported mesh primitive in the default scene")

    source_positions = [position for instance in mesh_instances for position in instance.positions]
    source_bounds_min, source_bounds_max = compute_bounds(source_positions)
    source_centroid = average_points(source_positions)
    candidate_results = evaluate_basis_candidates(mesh_instances)
    best_candidate = candidate_results[0]
    second_best_score = candidate_results[1].score if len(candidate_results) > 1 else best_candidate.score
    pivot = choose_pivot(best_candidate, source_bounds_min, source_bounds_max)
    scale_info = choose_uniform_scale(best_candidate)
    axis_selection_confidence = compute_axis_selection_confidence(best_candidate.score, second_best_score)
    anchor_fit = anchor_fit_confidence(best_candidate.anchors)
    overall_confidence = clamp01(
        (axis_selection_confidence * 0.35)
        + (anchor_fit * 0.35)
        + (pivot.confidence * 0.15)
        + (scale_info.confidence * 0.15),
    )
    status = SUPPORTED_STATUS
    normalization_applied = True
    warnings = list(topology_warnings)
    if unsupported_reasons:
        status = UNSUPPORTED_STATUS
        normalization_applied = False
        warnings.extend(unsupported_reasons)
    elif overall_confidence < CONFIDENCE_OK_THRESHOLD:
        status = LOW_CONFIDENCE_STATUS
        warnings.append(
            "Overall confidence is below the acceptance threshold; output is normalized with conservative fallback metadata.",
        )

    return AnalysisResult(
        candidate=best_candidate,
        secondBestScore=second_best_score,
        pivot=pivot,
        scale=scale_info,
        confidence={
            "overall": overall_confidence,
            "axisSelection": axis_selection_confidence,
            "anchorFit": anchor_fit,
            "origin": pivot.confidence,
            "scale": scale_info.confidence,
        },
        warnings=list(dict.fromkeys(warnings)),
        status=status,
        normalizationApplied=normalization_applied,
        unsupportedReasons=list(dict.fromkeys(unsupported_reasons)),
        sourceBoundsMin=source_bounds_min,
        sourceBoundsMax=source_bounds_max,
        sourceCentroid=source_centroid,
        sourcePrimitiveCount=len(mesh_instances),
    )


def rebuild_normalized_glb(
    gltf: dict[str, Any],
    blob: bytes,
    analysis: AnalysisResult,
) -> tuple[dict[str, Any], bytes]:
    normalized_gltf = copy.deepcopy(gltf)
    transformed_accessors = build_transformed_accessor_values(gltf, blob, analysis)

    scene_index = normalized_gltf.get("scene", 0)
    scene_nodes = normalized_gltf.get("scenes", [])[scene_index].get("nodes", [])
    reset_scene_node_transforms(normalized_gltf, scene_nodes)

    return repack_gltf_binary(
        gltf=normalized_gltf,
        blob=blob,
        accessor_replacements=transformed_accessors,
    )


def build_normalization_metadata(
    source_path: Path,
    normalized_asset_path: Path,
    analysis: AnalysisResult,
) -> dict[str, Any]:
    canonical_bounds_min, canonical_bounds_max = canonical_bounds(analysis)
    canonical_centroid = transform_and_normalize_point(
        analysis.sourceCentroid,
        analysis.candidate.rotationRows,
        analysis.pivot.position,
        analysis.scale.uniformScale,
    )
    return {
        "version": 1,
        "sourceAssetPath": str(source_path).replace("\\", "/"),
        "normalizedAssetPath": str(normalized_asset_path).replace("\\", "/"),
        "status": analysis.status,
        "normalizationApplied": analysis.normalizationApplied,
        "warnings": analysis.warnings,
        "confidence": analysis.confidence,
        "detectedSourceBasis": {
            "right": list(analysis.candidate.right),
            "up": list(analysis.candidate.up),
            "front": list(analysis.candidate.front),
            "symmetryAxis": "x",
        },
        "canonicalBasis": {
            "right": [1.0, 0.0, 0.0],
            "up": [0.0, 1.0, 0.0],
            "front": [0.0, 0.0, 1.0],
        },
        "normalizationTransform": {
            "rotationMatrix3x3": [list(row) for row in analysis.candidate.rotationRows],
            "translation": list(vec_scale(analysis.pivot.position, -1.0)),
            "uniformScale": analysis.scale.uniformScale,
        },
        "pivot": {
            "strategy": analysis.pivot.strategy,
            "position": list(analysis.pivot.position),
            "confidence": analysis.pivot.confidence,
        },
        "outline": {
            "scaleStrategy": analysis.scale.strategy,
            "canonicalHeight": CANONICAL_OUTLINE_HEIGHT,
            "sourceHeight": analysis.scale.sourceHeight,
            "top": candidate_vertex_to_json("top", analysis.candidate.outline["top"], include_landmark=False),
            "bottom": candidate_vertex_to_json("bottom", analysis.candidate.outline["bottom"], include_landmark=False),
            "left": candidate_vertex_to_json("left", analysis.candidate.outline["left"], include_landmark=False),
            "right": candidate_vertex_to_json("right", analysis.candidate.outline["right"], include_landmark=False),
        },
        "anchorCandidates": {
            name: candidate_vertex_to_json(name, candidate, include_landmark=True)
            for name, candidate in analysis.candidate.anchors.items()
        },
        "outlineCandidates": {
            name: candidate_vertex_to_json(name, candidate, include_landmark=False)
            for name, candidate in analysis.candidate.outline.items()
        },
        "assetMetrics": {
            "primitiveCount": analysis.sourcePrimitiveCount,
            "sourceBounds": {
                "min": list(analysis.sourceBoundsMin),
                "max": list(analysis.sourceBoundsMax),
            },
            "canonicalBounds": {
                "min": list(canonical_bounds_min),
                "max": list(canonical_bounds_max),
            },
            "centroid": {
                "source": list(analysis.sourceCentroid),
                "canonical": list(canonical_centroid),
            },
        },
    }


def candidate_vertex_to_json(name: str, candidate: CandidateVertex, include_landmark: bool) -> dict[str, Any]:
    output = {
        "primitive": candidate.primitive,
        "vertex": candidate.vertex,
        "position": list(candidate.position),
        "normalizedPosition": list(candidate.normalizedPosition),
        "confidence": candidate.confidence,
    }
    if candidate.normal is not None:
        output["normal"] = list(candidate.normal)
    if include_landmark:
        output["faceLandmarkIndex"] = FACE_LANDMARK_INDICES[name]
    return output


def build_transformed_accessor_values(
    gltf: dict[str, Any],
    blob: bytes,
    analysis: AnalysisResult,
) -> dict[int, list[tuple[float, ...]]]:
    mesh_instances, _, _ = collect_mesh_instances(gltf, blob, gltf.get("scene", 0))
    transformed: dict[int, list[tuple[float, ...]]] = {}
    rotation = analysis.candidate.rotationRows
    pivot = analysis.pivot.position
    scale = analysis.scale.uniformScale

    for instance in mesh_instances:
        transformed_positions = [
            tuple(vec_scale(vec_sub(apply_rotation(rotation, position), pivot), scale))
            for position in instance.positions
        ]
        transformed[instance.positionAccessor] = transformed_positions

        if instance.normals is not None and instance.normalAccessor is not None:
            transformed_normals = [
                tuple(normalize(apply_rotation(rotation, normal)))
                for normal in instance.normals
            ]
            transformed[instance.normalAccessor] = transformed_normals

        if instance.tangents is not None and instance.tangentAccessor is not None:
            transformed_tangents = []
            for tangent in instance.tangents:
                rotated = normalize(apply_rotation(rotation, tangent[:3]))
                transformed_tangents.append((rotated[0], rotated[1], rotated[2], tangent[3]))
            transformed[instance.tangentAccessor] = transformed_tangents

    return transformed


def repack_gltf_binary(
    gltf: dict[str, Any],
    blob: bytes,
    accessor_replacements: dict[int, list[tuple[float, ...]]],
) -> tuple[dict[str, Any], bytes]:
    rebuilt_gltf = copy.deepcopy(gltf)
    accessors = rebuilt_gltf.get("accessors", [])
    original_buffer_views = rebuilt_gltf.get("bufferViews", [])
    accessor_view_indices = {accessor["bufferView"] for accessor in accessors if "bufferView" in accessor}
    index_accessors, vertex_accessors = classify_accessor_usage(rebuilt_gltf)
    new_buffer_views: list[dict[str, Any]] = []
    buffer = bytearray()

    for accessor_index, accessor in enumerate(accessors):
        values = accessor_replacements.get(accessor_index)
        if values is None:
            values = read_accessor(gltf, blob, accessor_index)
        data = pack_accessor_values(accessor, values)
        align_buffer(buffer, 4)
        byte_offset = len(buffer)
        buffer.extend(data)
        buffer_view: dict[str, Any] = {
            "buffer": 0,
            "byteOffset": byte_offset,
            "byteLength": len(data),
        }
        if accessor_index in index_accessors:
            buffer_view["target"] = 34963
        elif accessor_index in vertex_accessors:
            buffer_view["target"] = 34962
        new_buffer_views.append(buffer_view)
        accessor["bufferView"] = len(new_buffer_views) - 1
        accessor["byteOffset"] = 0
        accessor.pop("sparse", None)

        if accessor_index in accessor_replacements and accessor["type"].startswith("VEC"):
            minimum, maximum = compute_component_bounds(values)
            if minimum is not None and maximum is not None:
                accessor["min"] = minimum
                accessor["max"] = maximum

    buffer_view_mapping: dict[int, int] = {}
    for old_view_index, buffer_view in enumerate(original_buffer_views):
        if old_view_index in accessor_view_indices:
            continue
        align_buffer(buffer, 4)
        view_bytes = extract_buffer_view_bytes(buffer_view, blob)
        new_view = copy.deepcopy(buffer_view)
        new_view["buffer"] = 0
        new_view["byteOffset"] = len(buffer)
        new_view["byteLength"] = len(view_bytes)
        buffer.extend(view_bytes)
        buffer_view_mapping[old_view_index] = len(new_buffer_views)
        new_buffer_views.append(new_view)

    rebuilt_gltf["bufferViews"] = new_buffer_views
    rebuilt_gltf["buffers"] = [{"byteLength": len(buffer)}]
    remap_non_accessor_buffer_views(rebuilt_gltf, buffer_view_mapping)
    return rebuilt_gltf, bytes(buffer)


def classify_accessor_usage(gltf: dict[str, Any]) -> tuple[set[int], set[int]]:
    index_accessors: set[int] = set()
    vertex_accessors: set[int] = set()
    for mesh in gltf.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            indices = primitive.get("indices")
            if indices is not None:
                index_accessors.add(indices)
            for accessor_index in primitive.get("attributes", {}).values():
                vertex_accessors.add(accessor_index)
    return index_accessors, vertex_accessors


def remap_non_accessor_buffer_views(gltf: dict[str, Any], mapping: dict[int, int]) -> None:
    def remap(obj: Any, *, inside_buffer_views: bool = False, inside_accessors: bool = False) -> None:
        if isinstance(obj, dict):
            for key, value in obj.items():
                if key == "bufferView" and not inside_buffer_views and not inside_accessors and isinstance(value, int):
                    obj[key] = mapping.get(value, value)
                else:
                    remap(
                        value,
                        inside_buffer_views=(key == "bufferViews"),
                        inside_accessors=(key == "accessors"),
                    )
        elif isinstance(obj, list):
            for item in obj:
                remap(item, inside_buffer_views=inside_buffer_views, inside_accessors=inside_accessors)

    remap(gltf)


def extract_buffer_view_bytes(buffer_view: dict[str, Any], blob: bytes) -> bytes:
    start = buffer_view.get("byteOffset", 0)
    end = start + buffer_view["byteLength"]
    return blob[start:end]


def pack_accessor_values(accessor: dict[str, Any], values: list[tuple[float, ...]]) -> bytes:
    component_count = TYPE_COMPONENTS[accessor["type"]]
    fmt = "<" + (COMPONENT_FORMAT[accessor["componentType"]] * component_count)
    packed = bytearray()
    for value in values:
        packed.extend(struct.pack(fmt, *value))
    return bytes(packed)


def compute_component_bounds(values: list[tuple[float, ...]]) -> tuple[list[float] | None, list[float] | None]:
    if not values:
        return None, None
    component_count = len(values[0])
    minimum = [math.inf] * component_count
    maximum = [-math.inf] * component_count
    for value in values:
        for axis in range(component_count):
            minimum[axis] = min(minimum[axis], float(value[axis]))
            maximum[axis] = max(maximum[axis], float(value[axis]))
    return minimum, maximum


def reset_scene_node_transforms(gltf: dict[str, Any], node_indices: list[int]) -> None:
    visited: set[int] = set()

    def visit(node_index: int) -> None:
        if node_index in visited:
            return
        visited.add(node_index)
        node = gltf["nodes"][node_index]
        node.pop("matrix", None)
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)
        for child_index in node.get("children", []):
            visit(child_index)

    for node_index in node_indices:
        visit(node_index)


def collect_mesh_instances(
    gltf: dict[str, Any],
    blob: bytes,
    scene_index: int,
) -> tuple[list[PrimitiveGeometry], list[str], list[str]]:
    warnings: list[str] = []
    unsupported: list[str] = []
    scene = gltf.get("scenes", [])[scene_index]
    nodes = gltf.get("nodes", [])
    mesh_usage: dict[int, int] = {}
    primitive_instances: list[PrimitiveGeometry] = []
    global_primitive_index = 0

    def walk(node_index: int, parent_linear: Mat3, parent_translation: Vec3) -> None:
        nonlocal global_primitive_index
        node = nodes[node_index]
        local_linear, local_translation, transform_warnings, transform_unsupported = node_local_transform(node)
        warnings.extend(transform_warnings)
        unsupported.extend(transform_unsupported)
        world_linear = mat3_mul(parent_linear, local_linear)
        world_translation = vec_add(apply_rotation(parent_linear, local_translation), parent_translation)

        mesh_index = node.get("mesh")
        if mesh_index is not None:
            mesh_usage[mesh_index] = mesh_usage.get(mesh_index, 0) + 1
            if node.get("skin") is not None:
                unsupported.append(f"Node {node_index} uses skinning and cannot be normalized in-place.")
            mesh = gltf["meshes"][mesh_index]
            for primitive_index, primitive in enumerate(mesh.get("primitives", [])):
                primitive_id = global_primitive_index
                global_primitive_index += 1
                if primitive.get("mode", TRIANGLES_MODE) != TRIANGLES_MODE:
                    unsupported.append(f"Primitive {primitive_index} in mesh {mesh_index} is not a triangle primitive.")
                if primitive.get("targets"):
                    unsupported.append(f"Primitive {primitive_index} in mesh {mesh_index} uses morph targets.")

                attributes = primitive.get("attributes", {})
                position_accessor = attributes.get("POSITION")
                if position_accessor is None:
                    continue

                linear_warnings, linear_unsupported = validate_linear_transform(world_linear, node_index=node_index)
                warnings.extend(linear_warnings)
                unsupported.extend(linear_unsupported)

                positions = [
                    transform_point(world_linear, world_translation, to_vec3(position))
                    for position in read_accessor(gltf, blob, position_accessor)
                ]
                normal_accessor = attributes.get("NORMAL")
                normals = None
                if normal_accessor is not None:
                    normals = [
                        normalize(apply_rotation(world_linear, to_vec3(normal)))
                        for normal in read_accessor(gltf, blob, normal_accessor)
                    ]
                tangent_accessor = attributes.get("TANGENT")
                tangents = None
                if tangent_accessor is not None:
                    tangents = [
                        (*normalize(apply_rotation(world_linear, tangent[:3])), float(tangent[3]))
                        for tangent in read_accessor(gltf, blob, tangent_accessor)
                    ]

                primitive_instances.append(
                    PrimitiveGeometry(
                        primitive=primitive_id,
                        meshIndex=mesh_index,
                        meshPrimitiveIndex=primitive_index,
                        nodeIndex=node_index,
                        worldLinear=world_linear,
                        worldTranslation=world_translation,
                        positionAccessor=position_accessor,
                        normalAccessor=normal_accessor,
                        tangentAccessor=tangent_accessor,
                        positions=positions,
                        normals=normals,
                        tangents=tangents,
                    ),
                )

        for child_index in node.get("children", []):
            walk(child_index, world_linear, world_translation)

    for root_node in scene.get("nodes", []):
        walk(root_node, identity_mat3(), (0.0, 0.0, 0.0))

    for mesh_index, usage_count in mesh_usage.items():
        if usage_count > 1:
            unsupported.append(f"Mesh {mesh_index} is instanced {usage_count} times in the default scene.")

    unsupported.extend(detect_conflicting_transformable_accessor_usage(primitive_instances))
    return primitive_instances, list(dict.fromkeys(warnings)), list(dict.fromkeys(unsupported))


def detect_conflicting_transformable_accessor_usage(mesh_instances: list[PrimitiveGeometry]) -> list[str]:
    unsupported: list[str] = []
    seen_position_accessors: dict[int, PrimitiveGeometry] = {}
    seen_direction_accessors: dict[tuple[str, int], PrimitiveGeometry] = {}

    for instance in mesh_instances:
        record_accessor_conflict(
            seen=seen_position_accessors,
            key=instance.positionAccessor,
            current=instance,
            semantic="POSITION",
            compare_translation=True,
            unsupported=unsupported,
        )
        if instance.normalAccessor is not None:
            record_accessor_conflict(
                seen=seen_direction_accessors,
                key=("NORMAL", instance.normalAccessor),
                current=instance,
                semantic="NORMAL",
                compare_translation=False,
                unsupported=unsupported,
            )
        if instance.tangentAccessor is not None:
            record_accessor_conflict(
                seen=seen_direction_accessors,
                key=("TANGENT", instance.tangentAccessor),
                current=instance,
                semantic="TANGENT",
                compare_translation=False,
                unsupported=unsupported,
            )

    return list(dict.fromkeys(unsupported))


def record_accessor_conflict(
    seen: dict[Any, PrimitiveGeometry],
    key: Any,
    current: PrimitiveGeometry,
    semantic: str,
    compare_translation: bool,
    unsupported: list[str],
) -> None:
    previous = seen.get(key)
    if previous is None:
        seen[key] = current
        return

    if accessor_transform_matches(previous, current, compare_translation=compare_translation):
        return

    unsupported.append(
        f"{semantic} accessor {key if isinstance(key, int) else key[1]} is reused across different baked transforms.",
    )


def accessor_transform_matches(
    left: PrimitiveGeometry,
    right: PrimitiveGeometry,
    *,
    compare_translation: bool,
) -> bool:
    linear_matches = mat3_almost_equal(left.worldLinear, right.worldLinear)
    if not compare_translation:
        linear_matches = mat3_almost_equal(
            normalized_linear_rows(left.worldLinear),
            normalized_linear_rows(right.worldLinear),
        )
    if not linear_matches:
        return False
    if not compare_translation:
        return True
    return vec3_almost_equal(left.worldTranslation, right.worldTranslation)


def normalized_linear_rows(linear: Mat3) -> Mat3:
    return tuple(normalize(row) for row in linear)  # type: ignore[return-value]


def mat3_almost_equal(left: Mat3, right: Mat3, epsilon: float = 1e-6) -> bool:
    for row in range(3):
        for column in range(3):
            if abs(left[row][column] - right[row][column]) > epsilon:
                return False
    return True


def vec3_almost_equal(left: Vec3, right: Vec3, epsilon: float = 1e-6) -> bool:
    return all(abs(left[index] - right[index]) <= epsilon for index in range(3))


def node_local_transform(node: dict[str, Any]) -> tuple[Mat3, Vec3, list[str], list[str]]:
    warnings: list[str] = []
    unsupported: list[str] = []
    if "matrix" in node:
        matrix = node["matrix"]
        linear = (
            (float(matrix[0]), float(matrix[4]), float(matrix[8])),
            (float(matrix[1]), float(matrix[5]), float(matrix[9])),
            (float(matrix[2]), float(matrix[6]), float(matrix[10])),
        )
        translation = (float(matrix[12]), float(matrix[13]), float(matrix[14]))
        return linear, translation, warnings, unsupported

    translation = tuple(float(value) for value in node.get("translation", [0.0, 0.0, 0.0]))
    rotation = tuple(float(value) for value in node.get("rotation", [0.0, 0.0, 0.0, 1.0]))
    scale = tuple(float(value) for value in node.get("scale", [1.0, 1.0, 1.0]))
    linear = mat3_from_quaternion(rotation)
    linear = scale_columns(linear, scale)
    return linear, translation, warnings, unsupported


def validate_linear_transform(linear: Mat3, node_index: int) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    unsupported: list[str] = []
    column0 = (linear[0][0], linear[1][0], linear[2][0])
    column1 = (linear[0][1], linear[1][1], linear[2][1])
    column2 = (linear[0][2], linear[1][2], linear[2][2])
    sx = vec_length(column0)
    sy = vec_length(column1)
    sz = vec_length(column2)
    if min(sx, sy, sz) <= FLOAT_EPSILON:
        unsupported.append(f"Node {node_index} has a degenerate transform.")
        return warnings, unsupported

    orthogonality = max(
        abs(vec_dot(column0, column1)),
        abs(vec_dot(column0, column2)),
        abs(vec_dot(column1, column2)),
    )
    if orthogonality > 1e-4:
        unsupported.append(f"Node {node_index} uses a skewed transform.")
    average_scale = (sx + sy + sz) / 3.0
    if max(abs(sx - average_scale), abs(sy - average_scale), abs(sz - average_scale)) > 1e-4:
        unsupported.append(f"Node {node_index} uses a non-uniform scale.")
    return warnings, unsupported


def evaluate_basis_candidates(mesh_instances: list[PrimitiveGeometry]) -> list[TransformCandidate]:
    all_vertices = [
        (
            primitive.primitive,
            index,
            position,
            primitive.normals[index] if primitive.normals is not None and index < len(primitive.normals) else None,
        )
        for primitive in mesh_instances
        for index, position in enumerate(primitive.positions)
    ]
    source_bounds_min, source_bounds_max = compute_bounds([position for _, _, position, _ in all_vertices])
    preferred_right, preferred_up, preferred_front = preferred_basis_from_bounds(source_bounds_min, source_bounds_max)
    candidates = []
    for right, up, front in generate_basis_candidates():
        transformed_positions = [
            (
                primitive_index,
                vertex_index,
                rotate_basis(position, right, up, front),
                rotate_basis(normal, right, up, front) if normal is not None else None,
            )
            for primitive_index, vertex_index, position, normal in all_vertices
        ]
        bounds_min, bounds_max = compute_bounds([position for _, _, position, _ in transformed_positions])
        anchors = find_anchor_candidates(transformed_positions, bounds_min, bounds_max)
        outline = find_outline_candidates(transformed_positions)
        anchor_residual = sum(candidate.score for candidate in anchors.values()) / max(len(anchors), 1)
        symmetry_residual = compute_symmetry_residual(anchors)
        nose_front_score = compute_nose_front_score(anchors)
        outline_plausibility = compute_outline_plausibility(outline)
        axis_prior_penalty = (
            axis_mismatch_penalty(right, preferred_right)
            + axis_mismatch_penalty(up, preferred_up)
            + axis_mismatch_penalty(front, preferred_front)
        )
        candidates.append(
            TransformCandidate(
                right=right,
                up=up,
                front=front,
                rotationRows=(right, up, front),
                anchors=anchors,
                outline=outline,
                boundsMin=bounds_min,
                boundsMax=bounds_max,
                score=anchor_residual + symmetry_residual + nose_front_score + outline_plausibility + axis_prior_penalty,
                symmetryResidual=symmetry_residual,
                noseFrontScore=nose_front_score,
                outlinePlausibility=outline_plausibility,
            ),
        )

    return sorted(candidates, key=lambda candidate: candidate.score)


def find_anchor_candidates(
    transformed_positions: list[tuple[int, int, Vec3, Vec3 | None]],
    bounds_min: Vec3,
    bounds_max: Vec3,
) -> dict[str, CandidateVertex]:
    results: dict[str, CandidateVertex] = {}
    for name, (target, weights) in ANCHOR_TARGETS.items():
        best_score = math.inf
        best_vertex = None
        for primitive_index, vertex_index, position, normal in transformed_positions:
            normalized = normalize_position(position, bounds_min, bounds_max)
            score = sum(
                abs(normalized[axis] - target[axis]) * weights[axis]
                for axis in range(3)
            )
            score += normal_penalty(name, normal)
            if score < best_score:
                best_score = score
                best_vertex = CandidateVertex(
                    primitive=primitive_index,
                    vertex=vertex_index,
                    position=position,
                    normalizedPosition=normalized,
                    score=score,
                    confidence=score_to_confidence(score),
                    normal=normal,
                )
        if best_vertex is not None:
            results[name] = best_vertex
    return results


def find_outline_candidates(
    transformed_positions: list[tuple[int, int, Vec3, Vec3 | None]],
) -> dict[str, CandidateVertex]:
    results = {}
    top = max(transformed_positions, key=lambda item: item[2][1])
    bottom = min(transformed_positions, key=lambda item: item[2][1])
    left = min(transformed_positions, key=lambda item: item[2][0])
    right = max(transformed_positions, key=lambda item: item[2][0])
    for name, item in {
        "top": top,
        "bottom": bottom,
        "left": left,
        "right": right,
    }.items():
        primitive, vertex, position, normal = item
        results[name] = CandidateVertex(
            primitive=primitive,
            vertex=vertex,
            position=position,
            normalizedPosition=position,
            score=0.0,
            confidence=1.0,
            normal=normal,
        )
    return results


def compute_symmetry_residual(anchors: dict[str, CandidateVertex]) -> float:
    residuals: list[float] = []
    for left_name, right_name in LEFT_RIGHT_PAIRS:
        left = anchors[left_name].position
        right = anchors[right_name].position
        residuals.append(abs(left[0] + right[0]))
        residuals.append(abs(left[1] - right[1]) * 0.5)
        residuals.append(abs(left[2] - right[2]) * 0.5)
    return sum(residuals) / max(len(residuals), 1)


def compute_nose_front_score(anchors: dict[str, CandidateVertex]) -> float:
    nose_bridge = anchors["noseBridge"].position
    left_eye = anchors["leftEyeOuter"].position
    right_eye = anchors["rightEyeOuter"].position
    cheek_average = vec_scale(vec_add(anchors["leftCheek"].position, anchors["rightCheek"].position), 0.5)
    eye_center = vec_scale(vec_add(left_eye, right_eye), 0.5)
    behind_eye_penalty = max(0.0, eye_center[2] - nose_bridge[2])
    behind_cheek_penalty = max(0.0, cheek_average[2] - nose_bridge[2])
    center_penalty = abs(nose_bridge[0]) * 0.25
    forehead = anchors["forehead"].position
    chin = anchors["chin"].position
    outline_plane = (forehead[2] + chin[2] + anchors["leftTemple"].position[2] + anchors["rightTemple"].position[2]) / 4.0
    protrusion = nose_bridge[2] - outline_plane
    protrusion_penalty = max(0.0, 0.05 - protrusion) * 5.0
    return behind_eye_penalty + behind_cheek_penalty + center_penalty + protrusion_penalty


def compute_outline_plausibility(outline: dict[str, CandidateVertex]) -> float:
    width = outline["right"].position[0] - outline["left"].position[0]
    height = outline["top"].position[1] - outline["bottom"].position[1]
    if width <= FLOAT_EPSILON or height <= FLOAT_EPSILON:
        return 1.0
    return abs((width / height) - 0.82) * 0.2


def normal_penalty(name: str, normal: Vec3 | None) -> float:
    if normal is None:
        return 0.0

    minimum_front = {
        "noseBridge": 0.55,
        "leftEyeOuter": 0.15,
        "rightEyeOuter": 0.15,
        "leftCheek": 0.10,
        "rightCheek": 0.10,
        "forehead": 0.05,
        "leftTemple": 0.0,
        "rightTemple": 0.0,
        "chin": 0.0,
    }.get(name, 0.0)
    weight = 1.6 if name == "noseBridge" else 0.6
    return max(0.0, minimum_front - normal[2]) * weight


def choose_pivot(candidate: TransformCandidate, bounds_min: Vec3, bounds_max: Vec3) -> PivotInfo:
    nose_bridge = candidate.anchors.get("noseBridge")
    left_eye = candidate.anchors.get("leftEyeOuter")
    right_eye = candidate.anchors.get("rightEyeOuter")
    if (
        nose_bridge is not None
        and nose_bridge.confidence >= ANCHOR_CONFIDENCE_THRESHOLD
        and left_eye is not None
        and right_eye is not None
        and left_eye.confidence >= ANCHOR_CONFIDENCE_THRESHOLD
        and right_eye.confidence >= ANCHOR_CONFIDENCE_THRESHOLD
    ):
        eye_center = vec_scale(vec_add(left_eye.position, right_eye.position), 0.5)
        position = vec_add(vec_scale(nose_bridge.position, 0.70), vec_scale(eye_center, 0.30))
        confidence = clamp01((nose_bridge.confidence * 0.7) + (min(left_eye.confidence, right_eye.confidence) * 0.3))
        return PivotInfo(strategy="mid_face_pivot", position=position, confidence=confidence)

    if nose_bridge is not None and nose_bridge.confidence >= ANCHOR_CONFIDENCE_THRESHOLD:
        return PivotInfo(strategy="nose_bridge", position=nose_bridge.position, confidence=nose_bridge.confidence * 0.85)

    if (
        left_eye is not None
        and right_eye is not None
        and left_eye.confidence >= ANCHOR_CONFIDENCE_THRESHOLD
        and right_eye.confidence >= ANCHOR_CONFIDENCE_THRESHOLD
    ):
        eye_center = vec_scale(vec_add(left_eye.position, right_eye.position), 0.5)
        return PivotInfo(
            strategy="eye_center",
            position=eye_center,
            confidence=min(left_eye.confidence, right_eye.confidence) * 0.80,
        )

    return PivotInfo(
        strategy="bounds_center",
        position=vec_scale(vec_add(bounds_min, bounds_max), 0.5),
        confidence=0.35,
    )


def choose_uniform_scale(candidate: TransformCandidate) -> ScaleInfo:
    top = candidate.outline["top"].position
    bottom = candidate.outline["bottom"].position
    left = candidate.outline["left"].position
    right = candidate.outline["right"].position
    height = top[1] - bottom[1]
    width = right[0] - left[0]
    if height > FLOAT_EPSILON:
        return ScaleInfo(
            strategy="outline_height",
            uniformScale=CANONICAL_OUTLINE_HEIGHT / height,
            confidence=0.95,
            sourceHeight=height,
        )
    if max(width, height) > FLOAT_EPSILON:
        dominant = max(width, height)
        return ScaleInfo(
            strategy="max_outline_span",
            uniformScale=CANONICAL_OUTLINE_HEIGHT / dominant,
            confidence=0.70,
            sourceHeight=dominant,
        )
    bounds_height = max(
        candidate.boundsMax[0] - candidate.boundsMin[0],
        candidate.boundsMax[1] - candidate.boundsMin[1],
        candidate.boundsMax[2] - candidate.boundsMin[2],
    )
    return ScaleInfo(
        strategy="bounds_max_extent",
        uniformScale=CANONICAL_OUTLINE_HEIGHT / max(bounds_height, FLOAT_EPSILON),
        confidence=0.45,
        sourceHeight=bounds_height,
    )


def canonical_bounds(analysis: AnalysisResult) -> tuple[Vec3, Vec3]:
    return (
        transform_and_normalize_point(
            analysis.candidate.boundsMin,
            identity_mat3(),
            analysis.pivot.position,
            analysis.scale.uniformScale,
        ),
        transform_and_normalize_point(
            analysis.candidate.boundsMax,
            identity_mat3(),
            analysis.pivot.position,
            analysis.scale.uniformScale,
        ),
    )


def transform_and_normalize_point(point: Vec3, rotation: Mat3, pivot: Vec3, scale: float) -> Vec3:
    return vec_scale(vec_sub(apply_rotation(rotation, point), pivot), scale)


def compute_axis_selection_confidence(best_score: float, second_best_score: float) -> float:
    margin = max(second_best_score - best_score, 0.0)
    return clamp01((margin / max(best_score + second_best_score, 0.1)) * 5.0)


def anchor_fit_confidence(anchors: dict[str, CandidateVertex]) -> float:
    if not anchors:
        return 0.0
    return clamp01(sum(candidate.confidence for candidate in anchors.values()) / len(anchors))


def score_to_confidence(score: float) -> float:
    return clamp01(math.exp(-score * 0.9))


def normalize_position(position: Vec3, minimum: Vec3, maximum: Vec3) -> Vec3:
    normalized = []
    for axis in range(3):
        size = max(maximum[axis] - minimum[axis], FLOAT_EPSILON)
        midpoint = (minimum[axis] + maximum[axis]) * 0.5
        normalized.append((position[axis] - midpoint) / (size * 0.5))
    return tuple(normalized)  # type: ignore[return-value]


def compute_bounds(points: list[Vec3]) -> tuple[Vec3, Vec3]:
    minimum = [math.inf, math.inf, math.inf]
    maximum = [-math.inf, -math.inf, -math.inf]
    for point in points:
        for axis in range(3):
            minimum[axis] = min(minimum[axis], point[axis])
            maximum[axis] = max(maximum[axis], point[axis])
    return tuple(minimum), tuple(maximum)  # type: ignore[return-value]


def average_points(points: list[Vec3]) -> Vec3:
    if not points:
        return (0.0, 0.0, 0.0)
    total = [0.0, 0.0, 0.0]
    for point in points:
        for axis in range(3):
            total[axis] += point[axis]
    count = float(len(points))
    return (total[0] / count, total[1] / count, total[2] / count)


def generate_basis_candidates() -> list[tuple[Vec3, Vec3, Vec3]]:
    axes = [
        (1.0, 0.0, 0.0),
        (-1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, -1.0, 0.0),
        (0.0, 0.0, 1.0),
        (0.0, 0.0, -1.0),
    ]
    candidates = []
    for right in axes:
        for up in axes:
            if vec_length(vec_cross(right, up)) <= FLOAT_EPSILON:
                continue
            front = vec_cross(right, up)
            if front not in axes:
                continue
            if determinant((right, up, front)) <= 0.0:
                continue
            candidates.append((right, up, front))
    return candidates


def preferred_basis_from_bounds(bounds_min: Vec3, bounds_max: Vec3) -> tuple[Vec3, Vec3, Vec3]:
    sizes = [bounds_max[axis] - bounds_min[axis] for axis in range(3)]
    largest_axis = max(range(3), key=lambda axis: sizes[axis])
    smallest_axis = min(range(3), key=lambda axis: sizes[axis])
    remaining_axis = ({0, 1, 2} - {largest_axis, smallest_axis}).pop()
    up = signed_axis_vector(largest_axis, bounds_min, bounds_max)
    front = signed_axis_vector(smallest_axis, bounds_min, bounds_max)
    right = signed_axis_vector(remaining_axis, bounds_min, bounds_max)
    if determinant((right, up, front)) <= 0.0:
        right = vec_scale(right, -1.0)
    return right, up, front


def signed_axis_vector(axis_index: int, bounds_min: Vec3, bounds_max: Vec3) -> Vec3:
    sign = 1.0 if bounds_max[axis_index] >= abs(bounds_min[axis_index]) else -1.0
    basis = [0.0, 0.0, 0.0]
    basis[axis_index] = sign
    return tuple(basis)  # type: ignore[return-value]


def axis_mismatch_penalty(actual: Vec3, preferred: Vec3) -> float:
    return 0.0 if actual == preferred else 0.20


def signed_axis_name(axis: Vec3) -> str:
    mapping = {
        (1.0, 0.0, 0.0): "+x",
        (-1.0, 0.0, 0.0): "-x",
        (0.0, 1.0, 0.0): "+y",
        (0.0, -1.0, 0.0): "-y",
        (0.0, 0.0, 1.0): "+z",
        (0.0, 0.0, -1.0): "-z",
    }
    return mapping.get(axis, "+x")


def rotate_basis(point: Vec3, right: Vec3, up: Vec3, front: Vec3) -> Vec3:
    return (
        vec_dot(point, right),
        vec_dot(point, up),
        vec_dot(point, front),
    )


def transform_point(linear: Mat3, translation: Vec3, point: Vec3) -> Vec3:
    return vec_add(apply_rotation(linear, point), translation)


def apply_rotation(rotation: Mat3, point: Vec3) -> Vec3:
    return (
        (rotation[0][0] * point[0]) + (rotation[0][1] * point[1]) + (rotation[0][2] * point[2]),
        (rotation[1][0] * point[0]) + (rotation[1][1] * point[1]) + (rotation[1][2] * point[2]),
        (rotation[2][0] * point[0]) + (rotation[2][1] * point[1]) + (rotation[2][2] * point[2]),
    )


def mat3_from_quaternion(rotation: tuple[float, float, float, float]) -> Mat3:
    x, y, z, w = rotation
    xx = x * x
    yy = y * y
    zz = z * z
    xy = x * y
    xz = x * z
    yz = y * z
    wx = w * x
    wy = w * y
    wz = w * z
    return (
        (1.0 - (2.0 * (yy + zz)), 2.0 * (xy - wz), 2.0 * (xz + wy)),
        (2.0 * (xy + wz), 1.0 - (2.0 * (xx + zz)), 2.0 * (yz - wx)),
        (2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - (2.0 * (xx + yy))),
    )


def scale_columns(matrix: Mat3, scale: tuple[float, float, float]) -> Mat3:
    return (
        (matrix[0][0] * scale[0], matrix[0][1] * scale[1], matrix[0][2] * scale[2]),
        (matrix[1][0] * scale[0], matrix[1][1] * scale[1], matrix[1][2] * scale[2]),
        (matrix[2][0] * scale[0], matrix[2][1] * scale[1], matrix[2][2] * scale[2]),
    )


def mat3_mul(left: Mat3, right: Mat3) -> Mat3:
    rows = []
    for row in range(3):
        rows.append(
            (
                sum(left[row][k] * right[k][0] for k in range(3)),
                sum(left[row][k] * right[k][1] for k in range(3)),
                sum(left[row][k] * right[k][2] for k in range(3)),
            ),
        )
    return tuple(rows)  # type: ignore[return-value]


def identity_mat3() -> Mat3:
    return (
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    )


def vec_add(left: Vec3, right: Vec3) -> Vec3:
    return (left[0] + right[0], left[1] + right[1], left[2] + right[2])


def vec_sub(left: Vec3, right: Vec3) -> Vec3:
    return (left[0] - right[0], left[1] - right[1], left[2] - right[2])


def vec_scale(point: Vec3, scale: float) -> Vec3:
    return (point[0] * scale, point[1] * scale, point[2] * scale)


def vec_dot(left: Vec3, right: Vec3) -> float:
    return (left[0] * right[0]) + (left[1] * right[1]) + (left[2] * right[2])


def vec_cross(left: Vec3, right: Vec3) -> Vec3:
    return (
        (left[1] * right[2]) - (left[2] * right[1]),
        (left[2] * right[0]) - (left[0] * right[2]),
        (left[0] * right[1]) - (left[1] * right[0]),
    )


def vec_length(point: Vec3) -> float:
    return math.sqrt(vec_dot(point, point))


def normalize(point: Vec3) -> Vec3:
    length = vec_length(point)
    if length <= FLOAT_EPSILON:
        return (0.0, 0.0, 0.0)
    return (point[0] / length, point[1] / length, point[2] / length)


def determinant(matrix: Mat3) -> float:
    return (
        matrix[0][0] * ((matrix[1][1] * matrix[2][2]) - (matrix[1][2] * matrix[2][1]))
        - matrix[0][1] * ((matrix[1][0] * matrix[2][2]) - (matrix[1][2] * matrix[2][0]))
        + matrix[0][2] * ((matrix[1][0] * matrix[2][1]) - (matrix[1][1] * matrix[2][0]))
    )


def clamp01(value: float) -> float:
    return min(1.0, max(0.0, value))


def to_vec3(value: tuple[float, ...]) -> Vec3:
    return (float(value[0]), float(value[1]), float(value[2]))


def align_buffer(buffer: bytearray, alignment: int) -> None:
    while len(buffer) % alignment != 0:
        buffer.append(0)


def pad_bytes(data: bytes, pad_byte: bytes) -> bytes:
    remainder = len(data) % 4
    if remainder == 0:
        return data
    return data + (pad_byte * (4 - remainder))

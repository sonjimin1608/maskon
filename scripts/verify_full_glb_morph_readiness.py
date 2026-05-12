#!/usr/bin/env python3
"""Verify mask GLB bundles are ready for stable morph-target rigging.

The verifier is intentionally stdlib-only. It checks a bundle directory that
contains mask.glb and, for the new Full GLB morph path, mask.rig.json.

Default mode reports old/non-morph assets as warnings so existing sample
bundles can still be scanned. --strict upgrades those readiness warnings into
failures for CI or release gates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


BASE_MESH_IDENTIFIER_KEYS = (
    "nodeName",
    "meshName",
    "primitiveIndex",
    "vertexCount",
    "meshHash",
)
MORPH_IDENTIFIER_KEYS = (
    "targetCount",
    "targetManifestHash",
)
BASE_IDENTIFIER_KEYS = BASE_MESH_IDENTIFIER_KEYS + MORPH_IDENTIFIER_KEYS
RED_HAIR_ACCEPTANCE_MASK_ID = "red_hair"
RED_HAIR_MV_DEBUG_MASK_ID = "red_hair_mv_debug"
RED_HAIR_ACCEPTANCE_PROFILE = "hybrid_canonical_overlay"
RED_HAIR_ACCEPTANCE_MORPH_QUALITY = "tripo_full_rigid_canonical_face_overlay_v1"
FACE_PATCH_ONLY_MORPH_QUALITY = "face_patch_only_glb_hidden"
FACE_PATCH_FRAME_SCHEMA_VERSION = 1
FACE_PATCH_FRAME_SOURCE = "mediapipe_468_face_oval_from_bake_landmarks"
FACE_PATCH_FRAME_TEXTURE = "mask.face.jpg"
FACE_PATCH_FRAME_UV_PATH = "mask.uvs.bin"
MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES = (
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
)
RED_HAIR_HYBRID_CANONICAL_PROFILES = (
    "hybrid_canonical_outer",
    RED_HAIR_ACCEPTANCE_PROFILE,
)
LEGACY_CANONICAL_PROFILES = (
    "legacy",
    "canonical_recovery",
    "legacy_canonical_only",
)
RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE = "mobile_local_delta_morph"
RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY = "red_hair_full_glb_local_delta_v1"
RED_HAIR_LOCAL_DELTA_REQUIRED_FILES = (
    "mask.glb",
    "mask.rig.json",
)
RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE = "mobile_local_landmark_delta"
RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY = "red_hair_source_glb_landmark_residual_v1"
RED_HAIR_LANDMARK_DELTA_REQUIRED_FILES = (
    "mask.glb",
    "mask.base_positions.bin",
    "mask.deform_weights.bin",
    "mask.landmark_source_map.bin",
    "mask.source_indices.bin",
    "mask.source_tangents.bin",
    "mask.source_uvs.bin",
    "mask.rig.json",
)
RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE = "mobile_source_landmark_sparse"
RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY = "red_hair_source_landmark_sparse_v1"
RED_HAIR_SOURCE_LANDMARK_SPARSE_REQUIRED_FILES = (
    "mask.glb",
    "mask.rig.json",
    "mask.base_positions.bin",
    "mask.source_indices.bin",
    "mask.source_uvs.bin",
    "mask.source_tangents.bin",
    "mask.deform_weights.bin",
    "mask.sparse_vertex_offsets.bin",
    "mask.sparse_landmark_indices.bin",
    "mask.sparse_landmark_weights.bin",
)
RED_HAIR_LANDMARK_DELTA_FORBIDDEN_FILES = (
    "canonical_face_patch.glb",
    "canonical_unlit.filamat",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.parent_map.bin",
    "mask.source_texture.jpg",
    "mask.uvs.bin",
    "source_unlit.filamat",
)
RED_HAIR_CANONICAL_RUNTIME_FILES = (
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
    "mask.face.jpg",
    "mask.rig.json",
    "canonical_unlit.filamat",
)
RED_HAIR_MV_DEBUG_RUNTIME_FILES = RED_HAIR_CANONICAL_RUNTIME_FILES
RED_HAIR_MV_DEBUG_FORBIDDEN_RUNTIME_FILES = (
    "mask.face.left30.jpg",
    "mask.face.right30.jpg",
    "mask.uvs.left30.bin",
    "mask.uvs.right30.bin",
)
RED_HAIR_MV_DEBUG_VIEW_FILES = {
    "front": ("mask.face.jpg", "mask.uvs.bin"),
}
FACE_PATCH_VIEW_ID_KEYS = ("id", "view", "viewId", "name")
FACE_PATCH_VIEW_TEXTURE_KEYS = ("texture", "texturePath")
FACE_PATCH_VIEW_UV_KEYS = ("uvPath", "uvsPath")
FACE_PATCH_VIEW_YAW_RANGE_KEYS = (
    ("yawMinDegrees", "yawMaxDegrees"),
    ("minYawDegrees", "maxYawDegrees"),
    ("yawMin", "yawMax"),
)
FACE_PATCH_VIEW_YAW_THRESHOLD_KEYS = (
    "yawThresholdDegrees",
    "yawSwitchThresholdDegrees",
    "switchYawDegrees",
)
CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE = "canonical_with_attached_extras"
CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY = "canonical_with_attached_extras_v1"
CANONICAL_WITH_ATTACHED_EXTRAS_REQUIRED_FILES = RED_HAIR_CANONICAL_RUNTIME_FILES + (
    "mask.glb",
    "mask.source_texture.jpg",
    "mask.source_uvs.bin",
    "mask.extra_rest_positions.bin",
    "mask.extra_uvs.bin",
    "mask.extra_modes.bin",
    "mask.extra_face_triangles.bin",
    "mask.extra_barycentric.bin",
    "mask.extra_rest_offsets.bin",
    "mask.extra_follow_weights.bin",
    "mask.extra_group_ids.bin",
    "mask.extra_indices.bin",
    "mask.extra_meta.json",
)
RED_HAIR_HYBRID_CANONICAL_FORBIDDEN_FILES = tuple(
    name for name in CANONICAL_WITH_ATTACHED_EXTRAS_REQUIRED_FILES
    if name not in RED_HAIR_CANONICAL_RUNTIME_FILES
)
LEGACY_CANONICAL_REQUIRED_FILES = tuple(
    name for name in RED_HAIR_CANONICAL_RUNTIME_FILES
    if name != "mask.rig.json"
)
CANONICAL_WITH_ATTACHED_EXTRAS_MODE_VALUES = {
    "FACE_ATTACHED": 0,
    "RIGID_GROUP": 1,
    "BLENDED": 2,
}
CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_TRIANGLES = 468
CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_SOURCE_RATIO = 0.10
CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TOUCH_TRIANGLES = 128
CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TOUCH_SOURCE_RATIO = 0.01
CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TEXTURE_FILL_RATIO = 3.0
CANONICAL_WITH_ATTACHED_EXTRAS_MIN_FACE_TEXTURE_VISIBLE_RATIO = 0.18
CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BAKED_LUMA_DELTA = 12.0
CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BAKED_LUMA_RATIO = 1.10
RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES = (
    "mask.blendshapes.bin",
    "mask.full_positions.bin",
    "mask.full_uvs.bin",
    "mask.full_indices.bin",
    "mask.landmark_map.bin",
    "mask.albedo.jpg",
    "auto_rig_report.json",
    "generated_regions.json",
    "source_regions.json",
    "qa_preview_stats.json",
    "proxy.glb",
    "proxy_regions.json",
    "proxy_build_report.json",
    "proxy_source_map.json",
)
FIT_ANCHOR_SOURCE_SURFACE_MARKER = "source_glb_face_surface"
FIT_ANCHOR_SOURCE_PROVENANCE_KEYS = (
    "coordinateSource",
    "sourceSpace",
    "sourcePointSource",
)
HYBRID_CANONICAL_REQUIRED_FIT_MODEL = "axis_scaled_similarity"
HYBRID_CANONICAL_FIT_MODEL_KEYS = (
    "fitModel",
    "fitMode",
    "fitType",
    "fitKind",
    "rootFitModel",
    "rootFitMode",
    "transformModel",
)
HYBRID_CANONICAL_FORBIDDEN_FIT_FRAGMENTS = ("affine", "shear")
HYBRID_CANONICAL_LOWER_FACE_ANCHOR_GROUPS = {
    "left_lower_face": {
        58, 61, 84, 91, 136, 146, 148, 150, 172, 176, 181,
    },
    "center_lower_face": {
        17, 18, 152, 175, 194, 199, 200,
    },
    "right_lower_face": {
        288, 291, 314, 321, 365, 375, 377, 379, 397, 400, 405,
    },
}
FIT_ANCHOR_SOURCE_TRIANGLE_INDEX_KEYS = (
    "sourceTriangleIndex",
    "sourceFaceIndex",
    "sourceFaceTriangleIndex",
    "triangleIndex",
)
FIT_ANCHOR_SOURCE_TRIANGLE_KEYS = (
    "sourceTriangle",
    "sourceFace",
    "sourceTriangleIndices",
    "sourceFaceIndices",
    "sourceVertexIndices",
)
FIT_ANCHOR_BARYCENTRIC_KEYS = (
    "sourceBarycentric",
    "sourceTriangleBarycentric",
    "barycentric",
    "barycentricWeights",
)
FIT_ANCHOR_POINT_EPSILON = 1e-4
CANONICAL_PROXY_PROVENANCE_MARKERS = (
    "canonical_proxy",
    "canonical proxy",
    "canonical face patch rest proxy",
    "canonical_overlay_rest_plane",
)
PROTECTED_REGIONS = ("silhouette", "decoration", "hair", "border")
POLICY_KEYS = {
    "morphDeltaLimitPolicy",
    "morph_delta_limit_policy",
    "deltaLimitPolicy",
    "delta_limit_policy",
    "deltaLimits",
    "delta_limits",
    "protectedRegionPolicies",
    "protected_region_policies",
}
LIMIT_KEYS = {
    "limit",
    "maxDelta",
    "max_delta",
    "maxMorphDelta",
    "max_morph_delta",
    "deltaLimit",
    "delta_limit",
}

COMPONENT_SIZE = {
    5120: 1,  # BYTE
    5121: 1,  # UNSIGNED_BYTE
    5122: 2,  # SHORT
    5123: 2,  # UNSIGNED_SHORT
    5125: 4,  # UNSIGNED_INT
    5126: 4,  # FLOAT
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


@dataclass
class Issue:
    level: str
    message: str


@dataclass
class Result:
    path: Path
    issues: list[Issue] = field(default_factory=list)

    def info(self, message: str) -> None:
        self.issues.append(Issue("info", message))

    def warn(self, message: str) -> None:
        self.issues.append(Issue("warn", message))

    def error(self, message: str) -> None:
        self.issues.append(Issue("error", message))


@dataclass(frozen=True)
class PrimitiveRef:
    node_index: int | None
    node_name: str | None
    mesh_index: int
    mesh_name: str | None
    primitive_index: int
    primitive: dict[str, Any]
    mesh: dict[str, Any]


@dataclass(frozen=True)
class PrimitiveSummary:
    node_name: str
    mesh_name: str
    primitive_index: int
    vertex_count: int
    triangle_count: int
    target_count: int
    target_names: list[str] | None
    mesh_hash: str
    target_manifest_hash: str


class Glb:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.gltf, self.bin_chunk = self._load(path)

    @staticmethod
    def _load(path: Path) -> tuple[dict[str, Any], bytes]:
        data = path.read_bytes()
        if len(data) < 20 or data[:4] != b"glTF":
            raise ValueError(f"not a GLB file: {path}")
        version, total_length = struct.unpack_from("<II", data, 4)
        if version != 2:
            raise ValueError(f"unsupported GLB version {version}: {path}")
        if total_length != len(data):
            raise ValueError(
                f"GLB length mismatch: header={total_length}, actual={len(data)}"
            )

        offset = 12
        json_chunk: bytes | None = None
        bin_chunk = b""
        while offset + 8 <= len(data):
            chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
            offset += 8
            chunk = data[offset : offset + chunk_len]
            offset += chunk_len
            if chunk_type == b"JSON":
                json_chunk = chunk
            elif chunk_type == b"BIN\x00":
                bin_chunk = chunk
        if json_chunk is None:
            raise ValueError(f"GLB JSON chunk missing: {path}")

        text = json_chunk.decode("utf-8").rstrip("\x00").rstrip()
        return json.loads(text), bin_chunk

    def primitive_refs(self) -> list[PrimitiveRef]:
        refs: list[PrimitiveRef] = []
        meshes = self.gltf.get("meshes", [])
        node_for_mesh: dict[int, tuple[int, str | None]] = {}
        for node_index, node in enumerate(self.gltf.get("nodes", [])):
            mesh_index = node.get("mesh")
            if isinstance(mesh_index, int) and mesh_index not in node_for_mesh:
                node_for_mesh[mesh_index] = (node_index, node.get("name"))

        for mesh_index, mesh in enumerate(meshes):
            node_index, node_name = node_for_mesh.get(mesh_index, (None, None))
            for primitive_index, primitive in enumerate(mesh.get("primitives", [])):
                refs.append(
                    PrimitiveRef(
                        node_index=node_index,
                        node_name=node_name,
                        mesh_index=mesh_index,
                        mesh_name=mesh.get("name"),
                        primitive_index=primitive_index,
                        primitive=primitive,
                        mesh=mesh,
                    )
                )
        return refs

    def accessor_count(self, accessor_index: int) -> int:
        accessor = self.gltf["accessors"][accessor_index]
        return int(accessor["count"])

    def accessor_digest(self, accessor_index: int) -> str:
        payload = self.accessor_bytes(accessor_index)
        return hashlib.sha256(payload).hexdigest()

    def accessor_bytes(self, accessor_index: int) -> bytes:
        accessor = self.gltf["accessors"][accessor_index]
        if "sparse" in accessor:
            raise ValueError(f"sparse accessor unsupported for hash: {accessor_index}")

        view_index = accessor.get("bufferView")
        if view_index is None:
            return b""
        view = self.gltf["bufferViews"][view_index]
        buffer_index = int(view.get("buffer", 0))
        compressed = self._meshopt_compressed_accessor_bytes(accessor_index, view, buffer_index)
        if compressed is not None:
            return compressed

        buffer_start = self._buffer_start(buffer_index, view)
        if buffer_start is None:
            raise ValueError(f"external buffer unsupported for accessor: {accessor_index}")

        component_size = COMPONENT_SIZE.get(accessor.get("componentType"))
        component_count = TYPE_COMPONENTS.get(accessor.get("type"))
        if component_size is None or component_count is None:
            raise ValueError(f"unsupported accessor layout: {accessor_index}")

        element_size = component_size * component_count
        count = int(accessor["count"])
        view_offset = buffer_start + int(view.get("byteOffset", 0))
        accessor_offset = int(accessor.get("byteOffset", 0))
        start = view_offset + accessor_offset
        stride = int(view.get("byteStride", element_size))
        if stride == element_size:
            end = start + element_size * count
            return self.bin_chunk[start:end]

        out = bytearray()
        for i in range(count):
            element_start = start + stride * i
            out.extend(self.bin_chunk[element_start : element_start + element_size])
        return bytes(out)

    def _buffer_start(self, buffer_index: int, view: dict[str, Any]) -> int | None:
        if buffer_index == 0:
            return 0
        buffers = self.gltf.get("buffers", [])
        if not isinstance(buffers, list) or buffer_index < 0 or buffer_index >= len(buffers):
            return None

        base = 0
        for prior in buffers[:buffer_index]:
            if not isinstance(prior, dict):
                return None
            base += int(prior.get("byteLength", 0))

        current = buffers[buffer_index]
        if not isinstance(current, dict):
            return None
        byte_length = int(current.get("byteLength", 0))
        if base + byte_length <= len(self.bin_chunk):
            return base
        if is_meshopt_fallback_buffer(current) and meshopt_extension(view) is not None:
            return None
        return None

    def _meshopt_compressed_accessor_bytes(
        self,
        accessor_index: int,
        view: dict[str, Any],
        buffer_index: int,
    ) -> bytes | None:
        buffers = self.gltf.get("buffers", [])
        fallback_buffer = (
            isinstance(buffers, list)
            and 0 <= buffer_index < len(buffers)
            and isinstance(buffers[buffer_index], dict)
            and is_meshopt_fallback_buffer(buffers[buffer_index])
        )
        if not fallback_buffer:
            return None
        if self._buffer_start(buffer_index, view) is not None:
            return None

        extension = meshopt_extension(view)
        if extension is None:
            return None
        compressed_buffer = int(extension.get("buffer", 0))
        if compressed_buffer != 0:
            return None
        start = int(extension.get("byteOffset", 0))
        size = int(extension.get("byteLength", 0))
        if start < 0 or size < 0 or start + size > len(self.bin_chunk):
            raise ValueError(
                f"accessor {accessor_index} reads outside BIN chunk: "
                f"offset={start}, size={size}, bin={len(self.bin_chunk)}"
            )
        return self.bin_chunk[start : start + size]


def sha256_json(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_meshopt_fallback_buffer(buffer: dict[str, Any]) -> bool:
    extensions = buffer.get("extensions")
    if not isinstance(extensions, dict):
        return False
    meshopt = extensions.get("EXT_meshopt_compression")
    return isinstance(meshopt, dict) and bool(meshopt.get("fallback"))


def meshopt_extension(view: dict[str, Any]) -> dict[str, Any] | None:
    extensions = view.get("extensions")
    if not isinstance(extensions, dict):
        return None
    meshopt = extensions.get("EXT_meshopt_compression")
    return meshopt if isinstance(meshopt, dict) else None


def normalize_hash(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().lower()
    if value.startswith("sha256:"):
        value = value[len("sha256:") :]
    return value


def normalize_path_text(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.replace("\\", "/").strip().lstrip("./").lower()


def points_to_package_mask_glb(value: Any) -> bool:
    normalized = normalize_path_text(value)
    if normalized is None:
        return False
    package_suffix = "package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.glb"
    return normalized == package_suffix or normalized.endswith("/" + package_suffix)


def read_float32_values(path: Path) -> tuple[float, ...]:
    data = path.read_bytes()
    if len(data) % 4 != 0:
        raise ValueError(f"{path.name}: byte length must be divisible by 4")
    return struct.unpack("<" + "f" * (len(data) // 4), data)


def read_uint32_values(path: Path) -> tuple[int, ...]:
    data = path.read_bytes()
    if len(data) % 4 != 0:
        raise ValueError(f"{path.name}: byte length must be divisible by 4")
    return struct.unpack("<" + "I" * (len(data) // 4), data)


def read_int16_values(path: Path) -> tuple[int, ...]:
    data = path.read_bytes()
    if len(data) % 2 != 0:
        raise ValueError(f"{path.name}: byte length must be divisible by 2")
    return struct.unpack("<" + "h" * (len(data) // 2), data)


def read_accessor_vectors(glb: Glb, accessor_index: int, expected_type: str) -> list[tuple[float, ...]]:
    accessor = glb.gltf["accessors"][accessor_index]
    if accessor.get("type") != expected_type:
        raise ValueError(f"accessor {accessor_index} must be {expected_type}")
    component_count = TYPE_COMPONENTS.get(expected_type)
    if component_count is None:
        raise ValueError(f"unsupported accessor type: {expected_type}")
    component_type = accessor.get("componentType")
    format_by_component = {
        5120: "b",
        5121: "B",
        5122: "h",
        5123: "H",
        5125: "I",
        5126: "f",
    }
    component_format = format_by_component.get(component_type)
    if component_format is None:
        raise ValueError(f"accessor {accessor_index} has unsupported component type")
    payload = glb.accessor_bytes(accessor_index)
    count = int(accessor["count"])
    expected_components = count * component_count
    if len(payload) != expected_components * COMPONENT_SIZE[component_type]:
        raise ValueError(f"accessor {accessor_index} payload size mismatch")
    raw = struct.unpack("<" + component_format * expected_components, payload)
    normalized = bool(accessor.get("normalized", False))
    values: list[float] = []
    for value in raw:
        if normalized and component_type == 5120:
            values.append(max(float(value) / 127.0, -1.0))
        elif normalized and component_type == 5121:
            values.append(float(value) / 255.0)
        elif normalized and component_type == 5122:
            values.append(max(float(value) / 32767.0, -1.0))
        elif normalized and component_type == 5123:
            values.append(float(value) / 65535.0)
        elif normalized and component_type == 5125:
            values.append(float(value) / 4294967295.0)
        else:
            values.append(float(value))
    return [
        tuple(values[index : index + component_count])
        for index in range(0, len(values), component_count)
    ]


def read_accessor_uints(glb: Glb, accessor_index: int) -> tuple[int, ...]:
    accessor = glb.gltf["accessors"][accessor_index]
    if accessor.get("type") != "SCALAR":
        raise ValueError(f"accessor {accessor_index} must be SCALAR")
    component_type = accessor.get("componentType")
    format_by_component = {
        5121: "B",
        5123: "H",
        5125: "I",
    }
    component_format = format_by_component.get(component_type)
    if component_format is None:
        raise ValueError(f"accessor {accessor_index} has unsupported unsigned component type")
    payload = glb.accessor_bytes(accessor_index)
    component_size = COMPONENT_SIZE[component_type]
    count = int(accessor["count"])
    if len(payload) != count * component_size:
        raise ValueError(f"accessor {accessor_index} payload size mismatch")
    return tuple(int(value) for value in struct.unpack("<" + component_format * count, payload))


def source_faces_for_primitive(
    glb: Glb,
    ref: PrimitiveRef,
    vertex_count: int,
) -> tuple[tuple[int, int, int], ...]:
    if isinstance(ref.primitive.get("indices"), int):
        indices = read_accessor_uints(glb, ref.primitive["indices"])
    else:
        indices = tuple(range(vertex_count))
    if len(indices) % 3 != 0:
        raise ValueError("source GLB index accessor is not divisible by 3")
    if any(index < 0 or index >= vertex_count for index in indices):
        raise ValueError("source GLB index accessor contains out-of-range vertex")
    return tuple(
        (int(indices[index]), int(indices[index + 1]), int(indices[index + 2]))
        for index in range(0, len(indices), 3)
    )


def extract_base_color_texture_payload(
    glb: Glb,
    ref: PrimitiveRef,
) -> dict[str, Any]:
    material_index = ref.primitive.get("material")
    if not isinstance(material_index, int):
        raise ValueError("source primitive has no material")
    materials = glb.gltf.get("materials", [])
    if material_index < 0 or material_index >= len(materials):
        raise ValueError("source primitive material index is out of range")
    material = materials[material_index]
    pbr = material.get("pbrMetallicRoughness", {}) if isinstance(material, dict) else {}
    base = pbr.get("baseColorTexture") if isinstance(pbr, dict) else None
    if not isinstance(base, dict) or not isinstance(base.get("index"), int):
        raise ValueError("source material has no baseColorTexture")
    texture_index = int(base["index"])
    tex_coord = int(base.get("texCoord", 0))
    textures = glb.gltf.get("textures", [])
    if texture_index < 0 or texture_index >= len(textures):
        raise ValueError("source texture index is out of range")
    texture = textures[texture_index]
    image_index = texture.get("source") if isinstance(texture, dict) else None
    if not isinstance(image_index, int):
        raise ValueError("source texture has no image source")
    images = glb.gltf.get("images", [])
    if image_index < 0 or image_index >= len(images):
        raise ValueError("source image index is out of range")
    image = images[image_index]
    if not isinstance(image, dict):
        raise ValueError("source image metadata must be an object")

    if isinstance(image.get("bufferView"), int):
        view = glb.gltf["bufferViews"][image["bufferView"]]
        if int(view.get("buffer", 0)) != 0:
            raise ValueError("external image buffers are unsupported")
        start = int(view.get("byteOffset", 0))
        length = int(view.get("byteLength", 0))
        payload = glb.bin_chunk[start : start + length]
    elif isinstance(image.get("uri"), str):
        uri = image["uri"]
        if uri.startswith("data:"):
            raise ValueError("data URI source image is unsupported")
        payload = (glb.path.parent / uri).read_bytes()
    else:
        raise ValueError("source image has neither bufferView nor uri")

    return {
        "payload": payload,
        "mimeType": str(image.get("mimeType", "")),
        "materialIndex": material_index,
        "textureIndex": texture_index,
        "imageIndex": image_index,
        "sourceTexCoord": tex_coord,
    }


def normalize3(value: tuple[float, float, float]) -> tuple[float, float, float]:
    length = math.sqrt(value[0] * value[0] + value[1] * value[1] + value[2] * value[2])
    if length < 1e-8:
        return (0.0, 0.0, 0.0)
    return (value[0] / length, value[1] / length, value[2] / length)


def qtangent_normal(qx: float, qy: float, qz: float, qw: float) -> tuple[float, float, float]:
    length = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if length < 1e-8:
        return (0.0, 0.0, 0.0)
    x = qx / length
    y = qy / length
    z = qz / length
    w = qw / length
    return (
        2.0 * (x * z + y * w),
        2.0 * (y * z - x * w),
        1.0 - 2.0 * (x * x + y * y),
    )


def verify_source_qtangent_normals(glb: Glb, ref: PrimitiveRef, source_tangents_path: Path) -> str | None:
    attributes = ref.primitive.get("attributes", {})
    if not isinstance(attributes, dict) or not isinstance(attributes.get("NORMAL"), int):
        return "red_hair landmark-delta source GLB primitive must include NORMAL"
    normals = [
        normalize3((float(value[0]), float(value[1]), float(value[2])))
        for value in read_accessor_vectors(glb, attributes["NORMAL"], "VEC3")
    ]
    tangent_values = read_int16_values(source_tangents_path)
    if len(tangent_values) != len(normals) * 4:
        return "red_hair landmark-delta mask.source_tangents.bin SHORT4 count mismatch"
    dots: list[float] = []
    for index, normal in enumerate(normals):
        q_offset = index * 4
        decoded = qtangent_normal(
            tangent_values[q_offset] / 32767.0,
            tangent_values[q_offset + 1] / 32767.0,
            tangent_values[q_offset + 2] / 32767.0,
            tangent_values[q_offset + 3] / 32767.0,
        )
        dots.append(
            decoded[0] * normal[0]
            + decoded[1] * normal[1]
            + decoded[2] * normal[2]
        )
    mean_dot = sum(dots) / len(dots) if dots else 0.0
    min_dot = min(dots) if dots else 0.0
    if mean_dot < 0.98 or min_dot < 0.85:
        return (
            "red_hair landmark-delta mask.source_tangents.bin qTangent normals "
            f"do not match source GLB normals: meanDot={mean_dot:.4f}, minDot={min_dot:.4f}"
        )
    return None


def accessor_manifest(glb: Glb, accessor_index: int) -> dict[str, Any]:
    accessor = glb.gltf["accessors"][accessor_index]
    return {
        "componentType": accessor.get("componentType"),
        "count": accessor.get("count"),
        "digest": glb.accessor_digest(accessor_index),
        "normalized": bool(accessor.get("normalized", False)),
        "type": accessor.get("type"),
    }


def target_names_for(ref: PrimitiveRef) -> list[str] | None:
    candidates = [
        ref.primitive.get("targetNames"),
        ref.primitive.get("extras", {}).get("targetNames")
        if isinstance(ref.primitive.get("extras"), dict)
        else None,
        ref.mesh.get("extras", {}).get("targetNames")
        if isinstance(ref.mesh.get("extras"), dict)
        else None,
    ]
    for candidate in candidates:
        if isinstance(candidate, list) and all(isinstance(item, str) for item in candidate):
            return list(candidate)
    return None


def summarize_primitive(glb: Glb, ref: PrimitiveRef) -> PrimitiveSummary:
    attributes = ref.primitive.get("attributes", {})
    position_accessor = attributes.get("POSITION")
    if not isinstance(position_accessor, int):
        raise ValueError("primitive has no POSITION accessor")

    vertex_count = glb.accessor_count(position_accessor)
    target_names = target_names_for(ref)
    targets = ref.primitive.get("targets", [])
    target_count = len(targets) if isinstance(targets, list) else 0
    triangle_count = 0

    mesh_payload: dict[str, Any] = {
        "attributes": {},
        "indices": None,
        "mode": ref.primitive.get("mode", 4),
    }
    for name in sorted(attributes):
        accessor_index = attributes[name]
        if isinstance(accessor_index, int):
            mesh_payload["attributes"][name] = accessor_manifest(glb, accessor_index)
    if isinstance(ref.primitive.get("indices"), int):
        index_accessor = ref.primitive["indices"]
        mesh_payload["indices"] = accessor_manifest(glb, index_accessor)
        if ref.primitive.get("mode", 4) == 4:
            triangle_count = glb.accessor_count(index_accessor) // 3

    target_manifest = []
    for index, target in enumerate(targets):
        if not isinstance(target, dict):
            continue
        target_payload = {
            "attributes": {},
            "name": target_names[index] if target_names and index < len(target_names) else None,
        }
        for name in sorted(target):
            accessor_index = target[name]
            if isinstance(accessor_index, int):
                target_payload["attributes"][name] = accessor_manifest(glb, accessor_index)
        target_manifest.append(target_payload)

    return PrimitiveSummary(
        node_name=ref.node_name or "",
        mesh_name=ref.mesh_name or "",
        primitive_index=ref.primitive_index,
        vertex_count=vertex_count,
        triangle_count=triangle_count,
        target_count=target_count,
        target_names=target_names,
        mesh_hash=sha256_json(mesh_payload),
        target_manifest_hash=sha256_json(target_manifest),
    )


def walk_dicts(value: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(value, dict):
        found.append(value)
        for child in value.values():
            found.extend(walk_dicts(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(walk_dicts(child))
    return found


def has_all_identifier_keys(value: dict[str, Any]) -> bool:
    return all(key in value for key in BASE_IDENTIFIER_KEYS)


def find_identifier_source(rig: dict[str, Any]) -> dict[str, Any] | None:
    if has_all_identifier_keys(rig):
        return rig

    exact: dict[str, Any] | None = None
    partial: dict[str, Any] | None = None
    for item in walk_dicts(rig):
        keys = set(item)
        if all(key in keys for key in BASE_IDENTIFIER_KEYS):
            exact = item
            break
        if partial is None and len(keys.intersection(BASE_IDENTIFIER_KEYS)) >= 3:
            partial = item
    return exact or partial


def manifest_file_path(bundle_dir: Path, name: str, raw_spec: dict[str, Any]) -> Path:
    asset = raw_spec.get("asset")
    if isinstance(asset, str) and asset:
        assets_root = bundle_dir.parents[1]
        return assets_root / asset
    return bundle_dir / name


def verify_bundle_manifest(result: Result, bundle_dir: Path, *, required: bool) -> dict[str, Any] | None:
    manifest_path = bundle_dir / "mask.bundle.json"
    if not manifest_path.is_file():
        message = "missing mask.bundle.json"
        result.error(message) if required else result.warn(message)
        return None

    try:
        manifest = load_rig(manifest_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result.error(f"failed to read mask.bundle.json: {exc}")
        return None

    files = manifest.get("files")
    if not isinstance(files, dict):
        result.error("mask.bundle.json files must be an object")
        return manifest

    for name, raw_spec in files.items():
        if not isinstance(raw_spec, dict):
            result.error(f"mask.bundle.json file spec for {name} must be an object")
            continue
        path = manifest_file_path(bundle_dir, str(name), raw_spec)
        if not path.is_file():
            result.error(f"manifest file missing {name}: {path}")
            continue
        expected_bytes = raw_spec.get("bytes")
        actual_bytes = path.stat().st_size
        if expected_bytes != actual_bytes:
            result.error(f"{name} bytes mismatch: manifest={expected_bytes}, actual={actual_bytes}")
        expected_sha = raw_spec.get("sha256")
        actual_sha = sha256_file(path)
        if expected_sha != actual_sha:
            result.error(f"{name} sha256 mismatch")
    result.info("mask.bundle.json hash/size entries verified")
    return manifest


def collect_morph_target_names(rig: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for item in walk_dicts(rig):
        value = item.get("morphTargetName")
        if isinstance(value, str):
            names.append(value)
        for list_key in ("morphTargetNames", "targetNames"):
            list_value = item.get(list_key)
            if isinstance(list_value, list):
                names.extend(name for name in list_value if isinstance(name, str))
    return names


def compare_field(
    result: Result,
    source: dict[str, Any],
    field_name: str,
    actual: Any,
    *,
    hash_field: bool = False,
) -> None:
    if field_name not in source:
        result.error(f"mask.rig.json missing stable identifier: {field_name}")
        return
    expected = source[field_name]
    if hash_field:
        if normalize_hash(expected) != actual:
            result.error(
                f"{field_name} mismatch: rig={expected!r}, glb=sha256:{actual}"
            )
        return
    if expected != actual:
        result.error(f"{field_name} mismatch: rig={expected!r}, glb={actual!r}")


def bundle_mask_id(path: Path, manifest: dict[str, Any] | None) -> str:
    bundle_name = path.parent.name if path.suffix.lower() == ".glb" else path.name
    if manifest is not None and isinstance(manifest.get("maskId"), str):
        return str(manifest["maskId"])
    return bundle_name


def is_red_hair_bundle(path: Path, manifest: dict[str, Any] | None) -> bool:
    return bundle_mask_id(path, manifest) == RED_HAIR_ACCEPTANCE_MASK_ID


def is_red_hair_mv_debug_bundle(path: Path, manifest: dict[str, Any] | None) -> bool:
    return bundle_mask_id(path, manifest) == RED_HAIR_MV_DEBUG_MASK_ID


def uses_red_hair_canonical_acceptance(
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> bool:
    return (
        is_red_hair_bundle(path, manifest)
        and (
            (rig is not None and rig.get("morphQuality") == RED_HAIR_ACCEPTANCE_MORPH_QUALITY)
            or (
                manifest is not None
                and manifest.get("morphQuality") == RED_HAIR_ACCEPTANCE_MORPH_QUALITY
            )
        )
    )


def is_red_hair_face_patch_only_bundle(path: Path, manifest: dict[str, Any] | None) -> bool:
    if not is_red_hair_bundle(path, manifest):
        return False
    files = manifest.get("files") if manifest is not None else None
    return isinstance(files, dict) and "mask.glb" not in files


def is_face_patch_only_bundle(path: Path, manifest: dict[str, Any] | None) -> bool:
    if not (
        is_red_hair_bundle(path, manifest)
        or is_red_hair_mv_debug_bundle(path, manifest)
    ):
        return False
    files = manifest.get("files") if manifest is not None else None
    return isinstance(files, dict) and "mask.glb" not in files


def uses_red_hair_local_delta_acceptance(
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> bool:
    del path
    return any(
        value in {
            RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE,
            RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def uses_red_hair_landmark_delta_acceptance(
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> bool:
    del path
    return any(
        value in {
            RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE,
            RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def uses_red_hair_source_landmark_sparse_acceptance(
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> bool:
    bundle_dir = path if path.is_dir() else path.parent
    if bundle_dir.name != RED_HAIR_ACCEPTANCE_MASK_ID:
        return False
    return any(
        value in {
            RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE,
            RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def uses_canonical_with_attached_extras_acceptance(
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> bool:
    del path
    return any(
        value in {
            CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE,
            CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def uses_legacy_canonical_acceptance(
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> bool:
    bundle_dir = path if path.is_dir() else path.parent
    if bundle_dir.name != RED_HAIR_ACCEPTANCE_MASK_ID:
        return False
    return any(
        source.get("profile") in LEGACY_CANONICAL_PROFILES
        for source in (rig, manifest)
        if source is not None
    )


def glb_has_unlit_material(glb: Glb) -> bool:
    materials = glb.gltf.get("materials", [])
    if not isinstance(materials, list):
        return False
    for material in materials:
        if not isinstance(material, dict):
            continue
        extensions = material.get("extensions", {})
        if isinstance(extensions, dict) and "KHR_materials_unlit" in extensions:
            return True
    return False


def canonical_direct_overwrite_active(rig: dict[str, Any]) -> bool:
    canonical_direct = rig.get("canonicalDirectRig")
    if isinstance(canonical_direct, dict):
        if canonical_direct.get("directLandmarkVertexOverwrite") is not False:
            return True
        if canonical_direct.get("type") == "mediapipe_468_direct_vertex_buffer":
            return True
    hybrid = rig.get("hybridCanonicalOuterRig")
    if isinstance(hybrid, dict) and hybrid.get("faceDeformation") == "mediapipe_468_direct_vertex_buffer":
        return True
    return any(
        item.get("directLandmarkVertexOverwrite") is True
        for item in walk_dicts(rig)
    )


def normalize_provenance_text(value: str) -> str:
    return "_".join(value.strip().lower().replace("-", " ").split())


def is_source_face_surface_provenance(value: Any) -> bool:
    return (
        isinstance(value, str)
        and FIT_ANCHOR_SOURCE_SURFACE_MARKER in normalize_provenance_text(value)
    )


def is_canonical_proxy_provenance(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    normalized = normalize_provenance_text(value)
    if any(normalize_provenance_text(marker) in normalized for marker in CANONICAL_PROXY_PROVENANCE_MARKERS):
        return True
    return "canonical" in normalized and "proxy" in normalized


def fit_anchor_source_provenance_fields(*values: Any) -> list[Any]:
    fields: list[Any] = []
    for value in values:
        if isinstance(value, dict):
            for key in FIT_ANCHOR_SOURCE_PROVENANCE_KEYS:
                fields.append(value.get(key))
    return fields


def fit_anchor_provenance_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        strings: list[str] = []
        for child in value.values():
            strings.extend(fit_anchor_provenance_strings(child))
        return strings
    if isinstance(value, list):
        strings = []
        for child in value:
            strings.extend(fit_anchor_provenance_strings(child))
        return strings
    return []


def hybrid_fit_model_values(value: dict[str, Any]) -> list[str]:
    values = [
        value.get(key)
        for key in HYBRID_CANONICAL_FIT_MODEL_KEYS
        if isinstance(value.get(key), str)
    ]
    for child_key in ("fit", "rootFit", "rootTransformFit", "fitAnchorProvenance"):
        child = value.get(child_key)
        if isinstance(child, dict):
            values.extend(
                child.get(key)
                for key in HYBRID_CANONICAL_FIT_MODEL_KEYS
                if isinstance(child.get(key), str)
            )
    return [item for item in values if isinstance(item, str)]


def validate_hybrid_fit_model(
    result: Result,
    value: dict[str, Any],
    prefix: str,
) -> None:
    model_values = hybrid_fit_model_values(value)
    normalized_models = [normalize_provenance_text(item) for item in model_values]
    if not any(
        item == HYBRID_CANONICAL_REQUIRED_FIT_MODEL
        or item.startswith(f"{HYBRID_CANONICAL_REQUIRED_FIT_MODEL}_")
        for item in normalized_models
    ):
        result.error(f"{prefix}: fit model must be {HYBRID_CANONICAL_REQUIRED_FIT_MODEL}")

    for text in fit_anchor_provenance_strings(value):
        normalized = normalize_provenance_text(text)
        for fragment in HYBRID_CANONICAL_FORBIDDEN_FIT_FRAGMENTS:
            if fragment in normalized:
                result.error(f"{prefix}: fit metadata must not reference {fragment} ({text!r})")


def validate_hybrid_lower_face_anchor_coverage(
    result: Result,
    value: Any,
    prefix: str,
) -> None:
    if not isinstance(value, list):
        result.error(f"{prefix}: fitAnchors must be a list for lower-face coverage")
        return

    landmarks: set[int] = set()
    for anchor in value:
        if not isinstance(anchor, dict):
            continue
        landmark_index = anchor.get("landmarkIndex", anchor.get("landmark"))
        if isinstance(landmark_index, int) and not isinstance(landmark_index, bool):
            landmarks.add(landmark_index)

    missing_groups = [
        name
        for name, group in HYBRID_CANONICAL_LOWER_FACE_ANCHOR_GROUPS.items()
        if landmarks.isdisjoint(group)
    ]
    if missing_groups:
        result.error(
            f"{prefix}: fitAnchors missing lower-face coverage groups "
            + ", ".join(missing_groups)
        )


def validate_hybrid_root_fit_contract(
    result: Result,
    value: dict[str, Any],
    prefix: str,
) -> None:
    validate_hybrid_fit_model(result, value, prefix)
    validate_hybrid_lower_face_anchor_coverage(
        result,
        value.get("fitAnchors"),
        prefix,
    )


def finite_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def parse_float3(value: Any) -> tuple[float, float, float] | None:
    if not isinstance(value, list) or len(value) != 3:
        return None
    if any(isinstance(component, bool) or not isinstance(component, (int, float)) for component in value):
        return None
    point = tuple(float(component) for component in value)
    return point if all(math.isfinite(component) for component in point) else None


def parse_float2(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, list) or len(value) != 2:
        return None
    if not all(finite_number(component) for component in value):
        return None
    return (float(value[0]), float(value[1]))


def uv_bounds_min_max(value: Any) -> tuple[tuple[float, float], tuple[float, float]] | None:
    if not isinstance(value, dict):
        return None
    min_uv = parse_float2(value.get("min"))
    max_uv = parse_float2(value.get("max"))
    if min_uv is not None and max_uv is not None:
        return min_uv, max_uv

    scalar_keys = (
        ("minU", "minV", "maxU", "maxV"),
        ("uMin", "vMin", "uMax", "vMax"),
    )
    for min_u_key, min_v_key, max_u_key, max_v_key in scalar_keys:
        values = (
            value.get(min_u_key),
            value.get(min_v_key),
            value.get(max_u_key),
            value.get(max_v_key),
        )
        if all(finite_number(component) for component in values):
            return (
                (float(values[0]), float(values[1])),
                (float(values[2]), float(values[3])),
            )
    return None


def validate_face_patch_frame(result: Result, value: Any, prefix: str) -> None:
    if not isinstance(value, dict):
        result.error(f"{prefix} must be an object")
        return

    schema_version = value.get("schemaVersion")
    if schema_version != FACE_PATCH_FRAME_SCHEMA_VERSION or isinstance(schema_version, bool):
        result.error(f"{prefix}.schemaVersion must be {FACE_PATCH_FRAME_SCHEMA_VERSION}")
    if value.get("source") != FACE_PATCH_FRAME_SOURCE:
        result.error(f"{prefix}.source must be {FACE_PATCH_FRAME_SOURCE!r}")
    if value.get("texture") != FACE_PATCH_FRAME_TEXTURE:
        result.error(f"{prefix}.texture must be {FACE_PATCH_FRAME_TEXTURE!r}")
    if value.get("uvPath") != FACE_PATCH_FRAME_UV_PATH:
        result.error(f"{prefix}.uvPath must be {FACE_PATCH_FRAME_UV_PATH!r}")

    texture_size = value.get("textureSize")
    if (
        not isinstance(texture_size, list)
        or len(texture_size) != 2
        or any(isinstance(component, bool) or not isinstance(component, int) or component <= 0 for component in texture_size)
    ):
        result.error(f"{prefix}.textureSize must be a positive integer pair")

    bounds_uv = value.get("boundsUv")
    if not isinstance(bounds_uv, dict):
        result.error(f"{prefix}.boundsUv must be an object")
    else:
        if bounds_uv.get("origin") != "bottom_left":
            result.error(f"{prefix}.boundsUv.origin must be 'bottom_left'")
        bounds = uv_bounds_min_max(bounds_uv)
        if bounds is None:
            result.error(f"{prefix}.boundsUv must contain finite min/max UV pairs")
        else:
            min_uv, max_uv = bounds
            if not (0.0 <= min_uv[0] < max_uv[0] <= 1.0 and 0.0 <= min_uv[1] < max_uv[1] <= 1.0):
                result.error(f"{prefix}.boundsUv must satisfy 0<=min<max<=1 for u and v")

    contour = value.get("outerContour")
    if not isinstance(contour, dict):
        result.error(f"{prefix}.outerContour must be an object")
        contour = {}

    indices = contour.get("landmarkIndices")
    if (
        not isinstance(indices, list)
        or any(isinstance(index, bool) or not isinstance(index, int) for index in indices)
        or tuple(indices) != MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES
    ):
        result.error(f"{prefix}.outerContour.landmarkIndices must exactly match MediaPipe face oval")

    points_uv = contour.get("pointsUv")
    if not isinstance(points_uv, list) or len(points_uv) != len(MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES):
        result.error(f"{prefix}.outerContour.pointsUv must match landmarkIndices length")
    else:
        for index, point in enumerate(points_uv):
            uv = parse_float2(point)
            if uv is None:
                result.error(f"{prefix}.outerContour.pointsUv[{index}] must be a finite UV pair")
                continue
            if not (0.0 <= uv[0] <= 1.0 and 0.0 <= uv[1] <= 1.0):
                result.error(f"{prefix}.outerContour.pointsUv[{index}] must be normalized in 0..1")

    source_points = value.get("outerContourSourceLocal")
    if not isinstance(source_points, list) or len(source_points) != len(MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES):
        result.error(f"{prefix}.outerContourSourceLocal must match landmarkIndices length")
    else:
        for index, item in enumerate(source_points):
            label = f"{prefix}.outerContourSourceLocal[{index}]"
            if not isinstance(item, dict):
                result.error(f"{label} must be an object")
                continue
            expected_landmark = MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES[index]
            landmark_index = item.get("landmarkIndex")
            if landmark_index != expected_landmark or isinstance(landmark_index, bool):
                result.error(f"{label}.landmarkIndex must be {expected_landmark}")
            if parse_float3(item.get("sourcePointLocal")) is None:
                result.error(f"{label}.sourcePointLocal must be a finite float3")

    source_bounds = value.get("sourceLocalBounds")
    if not isinstance(source_bounds, dict):
        result.error(f"{prefix}.sourceLocalBounds must be an object")
    else:
        min_point = parse_float3(source_bounds.get("min"))
        max_point = parse_float3(source_bounds.get("max"))
        if min_point is None or max_point is None:
            result.error(f"{prefix}.sourceLocalBounds min/max must be finite float3 values")
        else:
            ranges = tuple(max_point[axis] - min_point[axis] for axis in range(3))
            if ranges[0] <= 0.0 or ranges[1] <= 0.0 or ranges[2] < 0.0:
                result.error(
                    f"{prefix}.sourceLocalBounds must have positive x/y ranges and non-negative z range"
                )


def first_string_field(value: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        raw = value.get(key)
        if isinstance(raw, str) and raw:
            return raw
    return None


def face_patch_view_id(value: dict[str, Any]) -> str | None:
    return first_string_field(value, FACE_PATCH_VIEW_ID_KEYS)


def face_patch_views_by_id(value: Any) -> dict[str, dict[str, Any]] | None:
    if isinstance(value, dict):
        nested = value.get("views")
        if nested is not None:
            return face_patch_views_by_id(nested)
        views: dict[str, dict[str, Any]] = {}
        for key, raw_view in value.items():
            if isinstance(key, str) and isinstance(raw_view, dict):
                views[key] = raw_view
        return views

    if isinstance(value, list):
        views = {}
        for raw_view in value:
            if not isinstance(raw_view, dict):
                return None
            view_id = face_patch_view_id(raw_view)
            if view_id is None:
                return None
            views[view_id] = raw_view
        return views

    return None


def face_patch_view_has_yaw_threshold(value: dict[str, Any]) -> bool:
    yaw_range = value.get("yawRangeDegrees")
    if (
        isinstance(yaw_range, list)
        and len(yaw_range) == 2
        and finite_number(yaw_range[0])
        and finite_number(yaw_range[1])
        and float(yaw_range[0]) < float(yaw_range[1])
    ):
        return True

    for min_key, max_key in FACE_PATCH_VIEW_YAW_RANGE_KEYS:
        min_value = value.get(min_key)
        max_value = value.get(max_key)
        if finite_number(min_value) and finite_number(max_value) and float(min_value) < float(max_value):
            return True

    return any(finite_number(value.get(key)) for key in FACE_PATCH_VIEW_YAW_THRESHOLD_KEYS)


def validate_face_patch_views(result: Result, value: Any, prefix: str) -> None:
    if value is None:
        return
    views = face_patch_views_by_id(value)
    if views is None:
        result.error(f"{prefix} must be a list or object keyed by view id")
        return

    unexpected_views = sorted(set(views) - {"front"})
    if unexpected_views:
        result.error(
            f"{prefix} must be absent or front-only; found "
            + ", ".join(unexpected_views)
        )
    for view_id, (expected_texture, expected_uv_path) in RED_HAIR_MV_DEBUG_VIEW_FILES.items():
        view = views.get(view_id)
        if view is None:
            continue
        if not isinstance(view, dict):
            result.error(f"{prefix}.{view_id} must be an object")
            continue

        texture = first_string_field(view, FACE_PATCH_VIEW_TEXTURE_KEYS)
        if texture != expected_texture:
            result.error(f"{prefix}.{view_id}.texture must be {expected_texture!r}")

        uv_path = first_string_field(view, FACE_PATCH_VIEW_UV_KEYS)
        if uv_path != expected_uv_path:
            result.error(f"{prefix}.{view_id}.uvPath must be {expected_uv_path!r}")


def parse_int3(value: Any) -> tuple[int, int, int] | None:
    if not isinstance(value, list) or len(value) != 3:
        return None
    if any(isinstance(component, bool) or not isinstance(component, int) for component in value):
        return None
    return (int(value[0]), int(value[1]), int(value[2]))


def parse_barycentric(value: Any) -> tuple[float, float, float] | None:
    if isinstance(value, dict):
        if all(key in value for key in ("u", "v", "w")):
            value = [value["u"], value["v"], value["w"]]
        elif "weights" in value:
            value = value["weights"]
        else:
            return None
    if not isinstance(value, list) or len(value) != 3:
        return None
    if any(component is None or isinstance(component, bool) or not isinstance(component, (int, float)) for component in value):
        return None
    weights = tuple(float(component) for component in value)
    return weights if all(math.isfinite(component) for component in weights) else None


def anchor_source_triangle_index(anchor: dict[str, Any]) -> int | None:
    for key in FIT_ANCHOR_SOURCE_TRIANGLE_INDEX_KEYS:
        value = anchor.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    for key in ("sourceTriangle", "sourceFace"):
        value = anchor.get(key)
        if isinstance(value, dict):
            for child_key in FIT_ANCHOR_SOURCE_TRIANGLE_INDEX_KEYS:
                child = value.get(child_key)
                if isinstance(child, int) and not isinstance(child, bool):
                    return child
        elif isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def anchor_source_triangle_vertices(
    anchor: dict[str, Any],
    source_faces: tuple[tuple[int, int, int], ...],
) -> tuple[int, int, int] | None:
    for key in FIT_ANCHOR_SOURCE_TRIANGLE_KEYS:
        value = anchor.get(key)
        parsed = parse_int3(value)
        if parsed is not None:
            return parsed
        if isinstance(value, dict):
            for child_key in ("vertices", "vertexIndices", "sourceVertexIndices", "indices"):
                parsed = parse_int3(value.get(child_key))
                if parsed is not None:
                    return parsed
    triangle_index = anchor_source_triangle_index(anchor)
    if triangle_index is None:
        return None
    if triangle_index < 0 or triangle_index >= len(source_faces):
        return (-1, -1, -1)
    return source_faces[triangle_index]


def anchor_barycentric(anchor: dict[str, Any]) -> tuple[float, float, float] | None:
    for key in FIT_ANCHOR_BARYCENTRIC_KEYS:
        parsed = parse_barycentric(anchor.get(key))
        if parsed is not None:
            return parsed
    for key in ("sourceTriangle", "sourceFace"):
        value = anchor.get(key)
        if isinstance(value, dict):
            for child_key in FIT_ANCHOR_BARYCENTRIC_KEYS:
                parsed = parse_barycentric(value.get(child_key))
                if parsed is not None:
                    return parsed
    return None


def anchor_has_source_surface_metadata(anchor: dict[str, Any]) -> bool:
    if any(key in anchor for key in FIT_ANCHOR_SOURCE_TRIANGLE_KEYS):
        return True
    if any(key in anchor for key in FIT_ANCHOR_SOURCE_TRIANGLE_INDEX_KEYS):
        return True
    if any(key in anchor for key in FIT_ANCHOR_BARYCENTRIC_KEYS):
        return True
    return any(isinstance(anchor.get(key), dict) for key in ("sourceTriangle", "sourceFace"))


def source_positions_for_primitive(
    glb: Glb,
    ref: PrimitiveRef,
    vertex_count: int,
) -> list[tuple[float, ...]]:
    attributes = ref.primitive.get("attributes", {})
    if not isinstance(attributes, dict) or not isinstance(attributes.get("POSITION"), int):
        raise ValueError("source GLB primitive has no POSITION accessor")
    positions = read_accessor_vectors(glb, attributes["POSITION"], "VEC3")
    if len(positions) != vertex_count:
        raise ValueError(
            f"source GLB POSITION count mismatch: positions={len(positions)}, vertices={vertex_count}"
        )
    return positions


def validate_hybrid_fit_anchors(
    result: Result,
    value: Any,
    prefix: str,
    provenance: Any | None = None,
    glb: Glb | None = None,
    ref: PrimitiveRef | None = None,
    summary: PrimitiveSummary | None = None,
) -> None:
    if value is None:
        return
    if not isinstance(value, list):
        result.error(f"{prefix}: fitAnchors must be a list")
        return

    if provenance is not None and not isinstance(provenance, dict):
        result.error(f"{prefix}: fitAnchorProvenance must be an object")
    parent_source_surface = any(
        is_source_face_surface_provenance(field)
        for field in fit_anchor_source_provenance_fields(provenance)
    )
    for provenance_text in fit_anchor_provenance_strings(provenance):
        if is_canonical_proxy_provenance(provenance_text):
            result.error(
                f"{prefix}: fitAnchorProvenance must not reference canonical proxy provenance "
                f"({provenance_text!r})"
            )

    source_faces: tuple[tuple[int, int, int], ...] | None = None
    source_positions: list[tuple[float, ...]] | None = None

    if not value:
        result.error(f"{prefix}: fitAnchors must not be empty when present")
    for index, anchor in enumerate(value):
        label = f"{prefix}: fitAnchors[{index}]"
        if not isinstance(anchor, dict):
            result.error(f"{label} must be an object")
            continue

        anchor_provenance = anchor.get("provenance")
        anchor_source_surface = any(
            is_source_face_surface_provenance(field)
            for field in fit_anchor_source_provenance_fields(anchor, anchor_provenance)
        )
        if not parent_source_surface and not anchor_source_surface:
            result.error(f"{label} provenance must identify {FIT_ANCHOR_SOURCE_SURFACE_MARKER}")
        for provenance_text in fit_anchor_provenance_strings(anchor_provenance):
            if is_canonical_proxy_provenance(provenance_text):
                result.error(
                    f"{label}.provenance must not reference canonical proxy provenance "
                    f"({provenance_text!r})"
                )
        for provenance_text in fit_anchor_provenance_strings({
            key: anchor.get(key)
            for key in FIT_ANCHOR_SOURCE_PROVENANCE_KEYS
            if key in anchor
        }):
            if is_canonical_proxy_provenance(provenance_text):
                result.error(
                    f"{label} must not reference canonical proxy provenance "
                    f"({provenance_text!r})"
                )

        landmark_index = anchor.get("landmarkIndex", anchor.get("landmark"))
        if "landmarkIndex" in anchor and "landmark" in anchor and anchor["landmarkIndex"] != anchor["landmark"]:
            result.error(f"{label}.landmarkIndex must match landmark when both are present")
        if (
            isinstance(landmark_index, bool)
            or not isinstance(landmark_index, int)
            or landmark_index < 0
            or landmark_index >= 468
        ):
            result.error(f"{label}.landmarkIndex must be an integer in 0..467")

        if "weight" in anchor:
            weight = anchor.get("weight")
            if (
                isinstance(weight, bool)
                or not isinstance(weight, (int, float))
                or not math.isfinite(float(weight))
                or float(weight) < 0.0
                or float(weight) > 1.0
            ):
                result.error(f"{label}.weight must be a finite number in 0..1")

        point = anchor.get("sourcePointLocal")
        if not isinstance(point, list) or len(point) not in (2, 3):
            result.error(f"{label}.sourcePointLocal must be a finite float2 or float3")
            continue
        for component_index, component in enumerate(point):
            if (
                isinstance(component, bool)
                or not isinstance(component, (int, float))
                or not math.isfinite(float(component))
            ):
                result.error(
                    f"{label}.sourcePointLocal[{component_index}] must be finite"
                )

        if not anchor_has_source_surface_metadata(anchor):
            continue
        if glb is None or ref is None or summary is None:
            result.error(f"{label} source triangle/barycentric metadata cannot be verified without source GLB")
            continue
        if source_faces is None:
            try:
                source_faces = source_faces_for_primitive(glb, ref, summary.vertex_count)
                source_positions = source_positions_for_primitive(glb, ref, summary.vertex_count)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                result.error(f"{label} failed to inspect source GLB face surface: {exc}")
                continue

        triangle = anchor_source_triangle_vertices(anchor, source_faces)
        weights = anchor_barycentric(anchor)
        if triangle is None:
            result.error(f"{label} source triangle metadata is incomplete")
            continue
        if triangle == (-1, -1, -1):
            result.error(f"{label} source triangle index is out of range")
            continue
        if weights is None:
            result.error(f"{label} barycentric metadata is incomplete")
            continue
        if any(vertex < 0 or vertex >= summary.vertex_count for vertex in triangle):
            result.error(f"{label} source triangle vertex index is out of range")
            continue
        if any(weight < -FIT_ANCHOR_POINT_EPSILON or weight > 1.0 + FIT_ANCHOR_POINT_EPSILON for weight in weights):
            result.error(f"{label} barycentric weights must be in 0..1")
            continue
        if abs(sum(weights) - 1.0) > FIT_ANCHOR_POINT_EPSILON:
            result.error(f"{label} barycentric weights must sum to 1")
            continue
        point3 = parse_float3(point)
        if point3 is None:
            result.error(f"{label}.sourcePointLocal must be a finite float3 when source triangle metadata is present")
            continue
        if source_positions is None:
            result.error(f"{label} source GLB positions were not loaded")
            continue
        expected = tuple(
            sum(weights[corner] * source_positions[triangle[corner]][axis] for corner in range(3))
            for axis in range(3)
        )
        max_delta = max(abs(point3[axis] - expected[axis]) for axis in range(3))
        if max_delta > FIT_ANCHOR_POINT_EPSILON:
            result.error(
                f"{label}.sourcePointLocal does not match source GLB triangle interpolation: "
                f"maxDelta={max_delta:.8f}, epsilon={FIT_ANCHOR_POINT_EPSILON:.8f}"
            )


def verify_legacy_canonical_sidecars(
    result: Result,
    bundle_dir: Path,
    *,
    label: str = "red_hair",
) -> None:
    uvs_path = bundle_dir / "mask.uvs.bin"
    parent_map_path = bundle_dir / "mask.parent_map.bin"
    indices_path = bundle_dir / "mask.indices.bin"
    face_path = bundle_dir / "mask.face.jpg"

    for sidecar in (uvs_path, parent_map_path, indices_path, face_path):
        if not sidecar.is_file():
            result.error(f"{label} canonical sidecar missing: {sidecar.name}")
    if any(not sidecar.is_file() for sidecar in (uvs_path, parent_map_path, indices_path, face_path)):
        return

    uvs_size = uvs_path.stat().st_size
    if uvs_size % 8 != 0:
        result.error(f"{label} mask.uvs.bin size must be float2 records: {uvs_size}")
        return
    total_vertices = uvs_size // 8
    if total_vertices < 468:
        prefix = (
            "red_hair canonical vertex count too small: "
            if label == "red_hair"
            else f"{label} canonical vertex count too small: "
        )
        result.error(
            f"{prefix}vertices={total_vertices}, expected>=468"
        )

    expected_parent_bytes = max(total_vertices - 468, 0) * 8
    parent_size = parent_map_path.stat().st_size
    if parent_size != expected_parent_bytes:
        result.error(
            f"{label} mask.parent_map.bin size mismatch: "
            f"actual={parent_size}, expected={expected_parent_bytes}"
        )

    indices_size = indices_path.stat().st_size
    if indices_size == 0 or indices_size % 12 != 0:
        result.error(f"{label} mask.indices.bin must contain uint32 triangles: {indices_size}")
    if face_path.stat().st_size == 0:
        result.error(f"{label} mask.face.jpg is empty")


def verify_single_fused_face_patch_sidecars(result: Result, bundle_dir: Path) -> None:
    label = RED_HAIR_MV_DEBUG_MASK_ID
    verify_legacy_canonical_sidecars(result, bundle_dir, label=label)

    for forbidden in RED_HAIR_MV_DEBUG_FORBIDDEN_RUNTIME_FILES:
        if (bundle_dir / forbidden).exists():
            result.error(f"{label} side runtime file must not be packaged: {forbidden}")
    if (bundle_dir / "mask.glb").exists():
        result.error(f"{label} mask.glb must not be packaged")


def sample_rgb_bilinear(image: Any, u: float, v: float, *, flip_v: bool) -> tuple[float, float, float]:
    width, height = image.size
    u = u - math.floor(u)
    v = v - math.floor(v)
    if flip_v:
        v = 1.0 - v
    x = max(0.0, min(float(width - 1), u * float(width - 1)))
    y = max(0.0, min(float(height - 1), v * float(height - 1)))
    x0 = int(math.floor(x))
    y0 = int(math.floor(y))
    x1 = min(width - 1, x0 + 1)
    y1 = min(height - 1, y0 + 1)
    dx = x - x0
    dy = y - y0
    pixels = image.load()
    c00 = pixels[x0, y0]
    c10 = pixels[x1, y0]
    c01 = pixels[x0, y1]
    c11 = pixels[x1, y1]
    out: list[float] = []
    for channel in range(3):
        top = float(c00[channel]) * (1.0 - dx) + float(c10[channel]) * dx
        bottom = float(c01[channel]) * (1.0 - dx) + float(c11[channel]) * dx
        out.append(top * (1.0 - dy) + bottom * dy)
    return (out[0], out[1], out[2])


def verify_projected_face_texture_samples(
    result: Result,
    bundle_dir: Path,
    canonical_total: int,
) -> None:
    try:
        from PIL import Image
    except Exception as exc:
        result.error(f"canonical_with_attached_extras Pillow is required for projected face texture validation: {exc}")
        return

    canonical_uvs_path = bundle_dir / "mask.uvs.bin"
    source_uvs_path = bundle_dir / "mask.source_uvs.bin"
    face_path = bundle_dir / "mask.face.jpg"
    source_texture_path = bundle_dir / "mask.source_texture.jpg"
    try:
        canonical_uvs = read_float32_values(canonical_uvs_path)
        source_uvs = read_float32_values(source_uvs_path)
    except (OSError, ValueError, struct.error) as exc:
        result.error(f"canonical_with_attached_extras failed to read projected UV sidecars: {exc}")
        return

    if len(canonical_uvs) != canonical_total * 2:
        result.error(
            "canonical_with_attached_extras mask.uvs.bin count mismatch for projected texture validation: "
            f"actual={len(canonical_uvs) // 2}, expected={canonical_total}"
        )
        return
    if len(source_uvs) != canonical_total * 2:
        result.error(
            "canonical_with_attached_extras mask.source_uvs.bin count mismatch: "
            f"actual={len(source_uvs) // 2}, expected={canonical_total}"
        )
        return
    if not all(math.isfinite(value) for value in (*canonical_uvs, *source_uvs)):
        result.error("canonical_with_attached_extras projected UV sidecars must contain finite values")
        return

    try:
        with Image.open(face_path) as face_image_raw, Image.open(source_texture_path) as source_image_raw:
            face_image = face_image_raw.convert("RGB")
            source_image = source_image_raw.convert("RGB")
    except Exception as exc:
        result.error(f"canonical_with_attached_extras failed to decode projected/source textures: {exc}")
        return

    errors: list[float] = []
    face_lumas: list[float] = []
    source_lumas: list[float] = []
    for index in range(canonical_total):
        canonical_u = canonical_uvs[index * 2]
        canonical_v = canonical_uvs[index * 2 + 1]
        source_u = source_uvs[index * 2]
        source_v = source_uvs[index * 2 + 1]
        face_rgb = sample_rgb_bilinear(face_image, canonical_u, canonical_v, flip_v=True)
        source_rgb = sample_rgb_bilinear(source_image, source_u, source_v, flip_v=False)
        face_lumas.append((face_rgb[0] + face_rgb[1] + face_rgb[2]) / 3.0)
        source_lumas.append((source_rgb[0] + source_rgb[1] + source_rgb[2]) / 3.0)
        errors.append(
            (
                abs(face_rgb[0] - source_rgb[0])
                + abs(face_rgb[1] - source_rgb[1])
                + abs(face_rgb[2] - source_rgb[2])
            )
            / 3.0
        )

    if not errors:
        result.error("canonical_with_attached_extras projected texture validation has no samples")
        return
    ordered = sorted(errors)
    mean_error = sum(errors) / len(errors)
    median_error = ordered[len(ordered) // 2]
    p75_error = ordered[min(len(ordered) - 1, int(len(ordered) * 0.75))]
    mean_face_luma = sum(face_lumas) / len(face_lumas)
    mean_source_luma = sum(source_lumas) / len(source_lumas)
    luma_ratio = mean_face_luma / max(mean_source_luma, 1.0)
    if mean_error > 60.0 or median_error > 35.0 or p75_error > 70.0:
        result.error(
            "canonical_with_attached_extras mask.face.jpg does not match "
            "mask.source_uvs.bin sampled from mask.source_texture.jpg: "
            f"mean={mean_error:.2f}, median={median_error:.2f}, p75={p75_error:.2f}"
        )
        return
    if (
        mean_face_luma > mean_source_luma + CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BAKED_LUMA_DELTA
        or luma_ratio > CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BAKED_LUMA_RATIO
    ):
        result.error(
            "canonical_with_attached_extras mask.face.jpg appears artificially brightened "
            "relative to sampled source texture: "
            f"faceLuma={mean_face_luma:.2f}, sourceLuma={mean_source_luma:.2f}, ratio={luma_ratio:.3f}"
        )
        return
    result.info(
        "canonical_with_attached_extras projected face texels verified: "
        f"mean={mean_error:.2f}, median={median_error:.2f}, p75={p75_error:.2f}, "
        f"faceLuma={mean_face_luma:.2f}, sourceLuma={mean_source_luma:.2f}"
    )


def verify_projected_face_texture_coverage(
    result: Result,
    projected: dict[str, Any],
) -> None:
    output_size = projected.get("outputSize")
    visible_pixels = projected.get("visiblePixelCount")
    filled_pixels = projected.get("filledPixelCount")
    if (
        not isinstance(output_size, list)
        or len(output_size) != 2
        or not all(isinstance(value, int) and value > 0 for value in output_size)
        or not isinstance(visible_pixels, int)
        or visible_pixels <= 0
    ):
        result.error("canonical_with_attached_extras projected face texture coverage metadata is incomplete")
        return
    total_pixels = int(output_size[0]) * int(output_size[1])
    visible_ratio = visible_pixels / float(total_pixels)
    if visible_ratio < CANONICAL_WITH_ATTACHED_EXTRAS_MIN_FACE_TEXTURE_VISIBLE_RATIO:
        result.error(
            "canonical_with_attached_extras projected face texture uses too little direct source coverage: "
            f"visibleRatio={visible_ratio:.3f}, "
            f"min={CANONICAL_WITH_ATTACHED_EXTRAS_MIN_FACE_TEXTURE_VISIBLE_RATIO:.3f}"
        )
    if isinstance(filled_pixels, int) and filled_pixels > 0:
        fill_ratio = filled_pixels / float(visible_pixels)
        if fill_ratio > CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TEXTURE_FILL_RATIO:
            result.error(
                "canonical_with_attached_extras projected face texture is dominated by hole-filled pixels, "
                "which can pull hair/outer-mask regions into the canonical face patch: "
                f"filledToVisible={fill_ratio:.2f}, "
                f"max={CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TEXTURE_FILL_RATIO:.2f}"
            )


def verify_active_source_texture_and_uvs(
    result: Result,
    bundle_dir: Path,
    glb: Glb,
    ref: PrimitiveRef,
    summary: PrimitiveSummary,
    overlay: dict[str, Any],
) -> None:
    attributes = ref.primitive.get("attributes", {})
    if not isinstance(attributes, dict) or not isinstance(attributes.get("TEXCOORD_0"), int):
        result.error("canonical_with_attached_extras active mask.glb primitive must include TEXCOORD_0")
        return
    try:
        glb_uvs = read_accessor_vectors(glb, attributes["TEXCOORD_0"], "VEC2")
        extra_uvs = read_float32_values(bundle_dir / "mask.extra_uvs.bin")
    except (OSError, ValueError, struct.error) as exc:
        result.error(f"canonical_with_attached_extras failed to inspect active GLB UV accessors: {exc}")
        return

    if len(glb_uvs) != summary.vertex_count:
        result.error(
            "canonical_with_attached_extras active GLB TEXCOORD_0 count mismatch: "
            f"uvs={len(glb_uvs)}, vertices={summary.vertex_count}"
        )
    if len(extra_uvs) != summary.vertex_count * 2:
        result.error(
            "canonical_with_attached_extras mask.extra_uvs.bin must mirror active mask.glb TEXCOORD_0 count"
        )
    else:
        max_uv_error = 0.0
        for index, uv in enumerate(glb_uvs):
            max_uv_error = max(
                max_uv_error,
                abs(extra_uvs[index * 2] - float(uv[0])),
                abs(extra_uvs[index * 2 + 1] - float(uv[1])),
            )
        if max_uv_error > 1e-5:
            result.error(
                "canonical_with_attached_extras mask.extra_uvs.bin is stale against active mask.glb TEXCOORD_0: "
                f"maxError={max_uv_error:.8f}"
            )

    try:
        texture = extract_base_color_texture_payload(glb, ref)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result.error(f"canonical_with_attached_extras failed to inspect active GLB texture: {exc}")
        return

    texture_meta = overlay.get("texture")
    if not isinstance(texture_meta, dict):
        result.error("canonical_with_attached_extras canonicalOverlayUv.texture metadata must be recorded")
        texture_meta = {}
    for key in ("materialIndex", "textureIndex", "imageIndex", "sourceTexCoord"):
        if texture_meta.get(key) != texture.get(key):
            result.error(
                "canonical_with_attached_extras texture provenance mismatch: "
                f"{key} meta={texture_meta.get(key)!r}, glb={texture.get(key)!r}"
            )
    if texture_meta.get("mimeType") != texture.get("mimeType"):
        result.error(
            "canonical_with_attached_extras texture mimeType mismatch: "
            f"meta={texture_meta.get('mimeType')!r}, glb={texture.get('mimeType')!r}"
        )
    source_texture_path = bundle_dir / "mask.source_texture.jpg"
    if texture_meta.get("preservedOriginalBytes") is True:
        if sha256_file(source_texture_path) != hashlib.sha256(texture["payload"]).hexdigest():
            result.error(
                "canonical_with_attached_extras mask.source_texture.jpg must match "
                "the active mask.glb embedded base color texture"
            )


def verify_source_triangle_cull_policy(
    result: Result,
    bundle_dir: Path,
    glb: Glb,
    ref: PrimitiveRef,
    summary: PrimitiveSummary,
    canonical_total: int,
    meta: dict[str, Any],
    extra_indices: tuple[int, ...],
    barycentric: tuple[float, ...],
) -> None:
    try:
        source_faces = source_faces_for_primitive(glb, ref, summary.vertex_count)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result.error(f"canonical_with_attached_extras failed to inspect active GLB source faces: {exc}")
        return
    if len(source_faces) != summary.triangle_count:
        result.error(
            "canonical_with_attached_extras active GLB source face count mismatch: "
            f"faces={len(source_faces)}, summary={summary.triangle_count}"
        )
        return
    if len(extra_indices) < len(source_faces) * 3:
        result.error("canonical_with_attached_extras extra index buffer is missing source triangle slots")
        return
    if len(barycentric) != summary.vertex_count * 3:
        result.error("canonical_with_attached_extras barycentric count must match active mask.glb vertex count")
        return

    degenerate_count = 0
    outside_count = 0
    majority_inside_count = 0
    all_inside_count = 0
    nondegenerate_touching_count = 0
    invading_examples: list[int] = []
    touching_examples: list[int] = []
    slot_mismatches: list[int] = []
    for triangle_index, source_face in enumerate(source_faces):
        expected = tuple(canonical_total + source_index for source_index in source_face)
        actual = tuple(extra_indices[triangle_index * 3 : triangle_index * 3 + 3])
        degenerate = len(set(actual)) < 3
        if degenerate:
            degenerate_count += 1
            if actual != (expected[0], expected[0], expected[0]):
                slot_mismatches.append(triangle_index)
        else:
            outside_count += 1
            if actual != expected:
                slot_mismatches.append(triangle_index)

        inside_vertices = 0
        for source_index in source_face:
            weights = barycentric[source_index * 3 : source_index * 3 + 3]
            if all(weight >= -1e-5 for weight in weights):
                inside_vertices += 1
        if inside_vertices == 3:
            all_inside_count += 1
        if inside_vertices >= 2:
            majority_inside_count += 1
            if not degenerate and len(invading_examples) < 5:
                invading_examples.append(triangle_index)
        if inside_vertices >= 1 and not degenerate:
            nondegenerate_touching_count += 1
            if len(touching_examples) < 5:
                touching_examples.append(triangle_index)

    if slot_mismatches:
        result.error(
            "canonical_with_attached_extras source triangle slots must derive from active mask.glb indices; "
            f"firstMismatches={slot_mismatches[:5]}"
        )
    render_cull = meta.get("renderCullPolicy")
    if not isinstance(render_cull, dict):
        result.error("canonical_with_attached_extras renderCullPolicy metadata must be recorded")
        render_cull = {}
    if render_cull.get("degeneratedInteriorTriangleCount") != degenerate_count:
        result.error(
            "canonical_with_attached_extras degenerated source triangle count mismatch: "
            f"meta={render_cull.get('degeneratedInteriorTriangleCount')!r}, actual={degenerate_count}"
        )
    if render_cull.get("outsideRenderableTriangleCount") != outside_count:
        result.error(
            "canonical_with_attached_extras outside renderable source triangle count mismatch: "
            f"meta={render_cull.get('outsideRenderableTriangleCount')!r}, actual={outside_count}"
        )
    if "allVerticesInsideTriangleCount" in render_cull and render_cull.get("allVerticesInsideTriangleCount") != all_inside_count:
        result.error(
            "canonical_with_attached_extras all-inside source triangle count mismatch: "
            f"meta={render_cull.get('allVerticesInsideTriangleCount')!r}, actual={all_inside_count}"
        )
    if "majorityVerticesInsideTriangleCount" in render_cull and render_cull.get("majorityVerticesInsideTriangleCount") != majority_inside_count:
        result.error(
            "canonical_with_attached_extras majority-inside source triangle count mismatch: "
            f"meta={render_cull.get('majorityVerticesInsideTriangleCount')!r}, actual={majority_inside_count}"
        )
    if invading_examples:
        result.error(
            "canonical_with_attached_extras non-degenerate source triangles invade the canonical face patch: "
            f"examples={invading_examples}"
        )
    face_touch_limit = max(
        CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TOUCH_TRIANGLES,
        int(len(source_faces) * CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TOUCH_SOURCE_RATIO),
    )
    if nondegenerate_touching_count > face_touch_limit:
        result.error(
            "canonical_with_attached_extras too many non-degenerate source triangles still touch "
            "the canonical face patch, which can draw a duplicate static face over the dynamic face: "
            f"touching={nondegenerate_touching_count}, limit={face_touch_limit}, "
            f"examples={touching_examples}"
        )


def verify_extra_rest_triangle_geometry(
    result: Result,
    canonical_total: int,
    extra_triangle_count: int,
    extra_indices: tuple[int, ...],
    rest_positions: tuple[float, ...],
) -> None:
    if len(rest_positions) % 3 != 0:
        result.error("canonical_with_attached_extras extra rest positions must be float3 records")
        return
    points = [
        (
            rest_positions[index],
            rest_positions[index + 1],
            rest_positions[index + 2],
        )
        for index in range(0, len(rest_positions), 3)
    ]
    if not points:
        result.error("canonical_with_attached_extras extra rest positions are empty")
        return
    mins = [min(point[axis] for point in points) for axis in range(3)]
    maxs = [max(point[axis] for point in points) for axis in range(3)]
    diagonal = math.sqrt(sum((maxs[axis] - mins[axis]) ** 2 for axis in range(3)))
    if diagonal <= 0.0 or not math.isfinite(diagonal):
        result.error("canonical_with_attached_extras extra rest bbox is invalid")
        return

    edge_lengths: list[float] = []
    source_index_count = min(extra_triangle_count * 3, len(extra_indices))
    for offset in range(0, source_index_count, 3):
        triangle = extra_indices[offset : offset + 3]
        if len(set(triangle)) < 3 or any(index < canonical_total for index in triangle):
            continue
        local = [index - canonical_total for index in triangle]
        if any(index < 0 or index >= len(points) for index in local):
            continue
        tri_points = [points[index] for index in local]
        for a, b in ((0, 1), (1, 2), (2, 0)):
            edge_lengths.append(
                math.sqrt(
                    sum(
                        (tri_points[a][axis] - tri_points[b][axis]) ** 2
                        for axis in range(3)
                    )
                )
            )
    if not edge_lengths:
        result.error("canonical_with_attached_extras has no measurable source extra triangle edges")
        return
    ordered = sorted(edge_lengths)
    p99 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.99))]
    max_edge = ordered[-1]
    p99_ratio = p99 / diagonal
    max_ratio = max_edge / diagonal
    if p99_ratio > 0.15 or max_ratio > 0.40:
        result.error(
            "canonical_with_attached_extras extra source triangles have implausible rest-space edges: "
            f"p99Ratio={p99_ratio:.3f}, maxRatio={max_ratio:.3f}"
        )


def verify_acceptance_contract(
    result: Result,
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    summary: PrimitiveSummary | None,
    glb: Glb | None = None,
    ref: PrimitiveRef | None = None,
    *,
    require: bool = False,
) -> None:
    if not require and not uses_red_hair_canonical_acceptance(path, rig, manifest):
        return

    if rig is None:
        result.error("red_hair acceptance requires mask.rig.json")
        return

    if rig.get("profile") not in RED_HAIR_HYBRID_CANONICAL_PROFILES:
        result.error(
            "red_hair profile mismatch: "
            f"rig={rig.get('profile')!r}, expected one of={RED_HAIR_HYBRID_CANONICAL_PROFILES!r}"
        )
    if rig.get("morphQuality") != RED_HAIR_ACCEPTANCE_MORPH_QUALITY:
        result.error(
            "red_hair morphQuality mismatch: "
            f"rig={rig.get('morphQuality')!r}, "
            f"expected={RED_HAIR_ACCEPTANCE_MORPH_QUALITY!r}"
        )

    if manifest is None:
        result.error("red_hair acceptance requires mask.bundle.json")
    else:
        if manifest.get("profile") not in RED_HAIR_HYBRID_CANONICAL_PROFILES:
            result.error(
                "red_hair manifest profile mismatch: "
                f"manifest={manifest.get('profile')!r}, "
                f"expected one of={RED_HAIR_HYBRID_CANONICAL_PROFILES!r}"
            )
        if manifest.get("morphQuality") != RED_HAIR_ACCEPTANCE_MORPH_QUALITY:
            result.error(
                "red_hair manifest morphQuality mismatch: "
                f"manifest={manifest.get('morphQuality')!r}, "
                f"expected={RED_HAIR_ACCEPTANCE_MORPH_QUALITY!r}"
            )

    if "landmarkDeformation" in rig:
        result.error("red_hair acceptance must not enable landmarkDeformation")
    if "landmarkResidualRig" in rig:
        result.error("red_hair acceptance must not keep landmarkResidualRig")
    canonical_direct = rig.get("canonicalDirectRig")
    if not isinstance(canonical_direct, dict):
        result.error("red_hair acceptance requires canonicalDirectRig metadata")
    else:
        if canonical_direct.get("baseVertexCount") != 468:
            result.error("red_hair canonicalDirectRig baseVertexCount must be 468")
        if canonical_direct.get("runtimeLandmarks") != 478:
            result.error("red_hair canonicalDirectRig runtimeLandmarks must be 478")
    hybrid = rig.get("hybridCanonicalOuterRig")
    if not isinstance(hybrid, dict):
        result.error("red_hair acceptance requires hybridCanonicalOuterRig metadata")
    else:
        if hybrid.get("facePatchRenderPolicy") != "face_patch_only_glb_hidden":
            result.error("red_hair hybrid facePatchRenderPolicy must be face_patch_only_glb_hidden")
        if hybrid.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
            result.error("red_hair hybrid faceDeformation must be mediapipe_468_direct_vertex_buffer")
        validate_face_patch_frame(
            result,
            hybrid.get("facePatchFrame"),
            "red_hair hybridCanonicalOuterRig.facePatchFrame",
        )
        if "outerGeometry" in hybrid:
            result.error("red_hair hybridCanonicalOuterRig must not include outerGeometry")

    bundle_dir = path if path.is_dir() else path.parent
    verify_legacy_canonical_sidecars(result, bundle_dir)
    for forbidden in RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES:
        if (bundle_dir / forbidden).exists():
            result.error(f"red_hair full-conform file must not be packaged: {forbidden}")
    for forbidden in RED_HAIR_HYBRID_CANONICAL_FORBIDDEN_FILES:
        if (bundle_dir / forbidden).exists():
            result.error(f"red_hair GLB/attached-extra file must not be packaged: {forbidden}")

    if manifest is None:
        return
    files = manifest.get("files")
    if not isinstance(files, dict):
        result.error("red_hair manifest files must be an object")
        return
    missing = [name for name in RED_HAIR_CANONICAL_RUNTIME_FILES if name not in files]
    if missing:
        result.error("red_hair canonical manifest missing files: " + ", ".join(missing))
    unexpected = sorted(set(files) - set(RED_HAIR_CANONICAL_RUNTIME_FILES))
    if unexpected:
        result.error(
            "red_hair canonical manifest must only include face-patch files: "
            + ", ".join(unexpected)
        )
    forbidden = [name for name in RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES if name in files]
    if forbidden:
        result.error("red_hair manifest must not include full-conform files: " + ", ".join(forbidden))


def verify_red_hair_mv_debug_contract(
    result: Result,
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> None:
    label = RED_HAIR_MV_DEBUG_MASK_ID
    if rig is None:
        result.error(f"{label} acceptance requires mask.rig.json")
        return

    if rig.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
        result.error(
            f"{label} profile mismatch: "
            f"rig={rig.get('profile')!r}, expected={RED_HAIR_ACCEPTANCE_PROFILE!r}"
        )
    if rig.get("morphQuality") != FACE_PATCH_ONLY_MORPH_QUALITY:
        result.error(
            f"{label} morphQuality mismatch: "
            f"rig={rig.get('morphQuality')!r}, expected={FACE_PATCH_ONLY_MORPH_QUALITY!r}"
        )

    if manifest is None:
        result.error(f"{label} acceptance requires mask.bundle.json")
    else:
        if manifest.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
            result.error(
                f"{label} manifest profile mismatch: "
                f"manifest={manifest.get('profile')!r}, expected={RED_HAIR_ACCEPTANCE_PROFILE!r}"
            )
        if manifest.get("morphQuality") != FACE_PATCH_ONLY_MORPH_QUALITY:
            result.error(
                f"{label} manifest morphQuality mismatch: "
                f"manifest={manifest.get('morphQuality')!r}, expected={FACE_PATCH_ONLY_MORPH_QUALITY!r}"
            )

    hybrid = rig.get("hybridCanonicalOuterRig")
    if not isinstance(hybrid, dict):
        result.error(f"{label} acceptance requires hybridCanonicalOuterRig metadata")
        hybrid = {}
    else:
        if hybrid.get("facePatchRenderPolicy") != FACE_PATCH_ONLY_MORPH_QUALITY:
            result.error(f"{label} hybrid facePatchRenderPolicy must be {FACE_PATCH_ONLY_MORPH_QUALITY}")
        if hybrid.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
            result.error(f"{label} hybrid faceDeformation must be mediapipe_468_direct_vertex_buffer")

    face_patch_views = rig.get("facePatchViews")
    if face_patch_views is None and isinstance(hybrid, dict):
        face_patch_views = hybrid.get("facePatchViews")
    validate_face_patch_views(result, face_patch_views, f"{label} facePatchViews")

    bundle_dir = path if path.is_dir() else path.parent
    verify_single_fused_face_patch_sidecars(result, bundle_dir)

    if manifest is None:
        return
    files = manifest.get("files")
    if not isinstance(files, dict):
        result.error(f"{label} manifest files must be an object")
        return

    missing = [name for name in RED_HAIR_MV_DEBUG_RUNTIME_FILES if name not in files]
    if missing:
        result.error(f"{label} manifest missing files: " + ", ".join(missing))
    unexpected = sorted(set(files) - set(RED_HAIR_MV_DEBUG_RUNTIME_FILES))
    if unexpected:
        result.error(
            f"{label} manifest must only include single fused face-patch files: "
            + ", ".join(unexpected)
        )
    if "mask.glb" in files:
        result.error(f"{label} manifest must not include mask.glb")


def verify_legacy_canonical_acceptance_contract(
    result: Result,
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> None:
    if not uses_legacy_canonical_acceptance(path, rig, manifest):
        return

    bundle_dir = path if path.is_dir() else path.parent
    verify_legacy_canonical_sidecars(result, bundle_dir)

    files = manifest.get("files") if manifest is not None else None
    if not isinstance(files, dict):
        result.error("legacy_canonical_only acceptance requires mask.bundle.json files")
        return
    missing = [name for name in LEGACY_CANONICAL_REQUIRED_FILES if name not in files]
    if missing:
        result.error("legacy_canonical_only manifest missing files: " + ", ".join(missing))


def verify_canonical_with_attached_extras_contract(
    result: Result,
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    glb: Glb,
    ref: PrimitiveRef,
    summary: PrimitiveSummary,
) -> None:
    if not uses_canonical_with_attached_extras_acceptance(path, rig, manifest):
        return

    bundle_dir = path if path.is_dir() else path.parent
    if bundle_dir.name == RED_HAIR_ACCEPTANCE_MASK_ID:
        result.error(
            "red_hair must not activate canonical_with_attached_extras; "
            "use hybrid_canonical_overlay face-patch-only rendering"
        )
        return

    face_path = bundle_dir / "mask.face.jpg"
    meta_path = bundle_dir / "mask.extra_meta.json"

    if rig is None:
        result.error("canonical_with_attached_extras requires mask.rig.json")
        return
    if rig.get("profile") != CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE:
        result.error(
            "canonical_with_attached_extras profile mismatch: "
            f"rig={rig.get('profile')!r}, expected={CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE!r}"
        )
    if rig.get("morphQuality") != CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY:
        result.error(
            "canonical_with_attached_extras morphQuality mismatch: "
            f"rig={rig.get('morphQuality')!r}, "
            f"expected={CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY!r}"
        )

    files = manifest.get("files") if manifest is not None else None
    if manifest is None or not isinstance(files, dict):
        result.error("canonical_with_attached_extras requires mask.bundle.json files")
        files = {}
    else:
        if manifest.get("profile") != CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE:
            result.error(
                "canonical_with_attached_extras manifest profile mismatch: "
                f"manifest={manifest.get('profile')!r}, "
                f"expected={CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE!r}"
            )
        if manifest.get("morphQuality") != CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY:
            result.error(
                "canonical_with_attached_extras manifest morphQuality mismatch: "
                f"manifest={manifest.get('morphQuality')!r}, "
                f"expected={CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY!r}"
            )
        missing = [
            name for name in CANONICAL_WITH_ATTACHED_EXTRAS_REQUIRED_FILES
            if name not in files
        ]
        if missing:
            result.error(
                "canonical_with_attached_extras manifest missing files: "
                + ", ".join(missing)
            )

    verify_legacy_canonical_sidecars(result, bundle_dir)
    if not meta_path.is_file():
        result.error("canonical_with_attached_extras missing mask.extra_meta.json")
        return
    try:
        meta = load_rig(meta_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result.error(f"canonical_with_attached_extras failed to read mask.extra_meta.json: {exc}")
        return

    if meta.get("mode") != CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE:
        result.error(
            "canonical_with_attached_extras mask.extra_meta.json mode mismatch: "
            f"{meta.get('mode')!r}"
        )

    mask_glb_path = bundle_dir / "mask.glb"
    mask_glb_sha256 = sha256_file(mask_glb_path)
    provenance = meta.get("sourceProvenance")
    direct_source_is_package = points_to_package_mask_glb(meta.get("sourceGlb"))
    derived_source_is_package_backed = False
    if isinstance(provenance, dict):
        package_refs = (
            provenance.get("inputPackageMaskGlb"),
            provenance.get("packageMaskGlb"),
            provenance.get("derivedFrom"),
        )
        package_hashes = (
            provenance.get("inputPackageMaskGlbSha256"),
            provenance.get("packageMaskGlbSha256"),
            provenance.get("derivedFromSha256"),
        )
        derived_source_is_package_backed = any(
            points_to_package_mask_glb(value) for value in package_refs
        ) and any(normalize_hash(value) == mask_glb_sha256 for value in package_hashes)
        derived_source = provenance.get("derivedSourceGlb")
        if isinstance(derived_source, str) and derived_source != meta.get("sourceGlb"):
            result.error(
                "canonical_with_attached_extras sourceProvenance.derivedSourceGlb "
                "must match mask.extra_meta.json sourceGlb"
            )
        derived_hash = normalize_hash(provenance.get("derivedSourceGlbSha256"))
        if isinstance(derived_source, str) and derived_hash is not None:
            derived_path = Path(derived_source)
            if not derived_path.is_absolute():
                derived_path = Path.cwd() / derived_path
            if derived_path.is_file() and sha256_file(derived_path) != derived_hash:
                result.error(
                    "canonical_with_attached_extras derivedSourceGlbSha256 does not "
                    "match the derived source file"
                )
    if not direct_source_is_package and not derived_source_is_package_backed:
        result.error(
            "canonical_with_attached_extras source provenance must point to "
            "package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.glb "
            "or record a copied source derived from that package mask.glb with its sha256"
        )

    attached_rig = rig.get("canonicalWithAttachedExtrasRig")
    if not isinstance(attached_rig, dict):
        result.error("canonical_with_attached_extras requires canonicalWithAttachedExtrasRig")
        attached_rig = {}
    if attached_rig.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
        result.error(
            "canonical_with_attached_extras must keep mediapipe_468_direct_vertex_buffer face deformation"
        )
    if attached_rig.get("baseVertexCount") != 468:
        result.error("canonical_with_attached_extras baseVertexCount must be 468")
    if attached_rig.get("runtimeLandmarks") != 478:
        result.error("canonical_with_attached_extras runtimeLandmarks must be 478")
    if attached_rig.get("texturePath") != "mask.face.jpg":
        result.error("canonical_with_attached_extras texturePath must be mask.face.jpg")
    if attached_rig.get("uvPath") != "mask.uvs.bin":
        result.error("canonical_with_attached_extras uvPath must be mask.uvs.bin")
    hybrid_rig = rig.get("hybridCanonicalOuterRig")
    if isinstance(hybrid_rig, dict):
        validate_hybrid_fit_anchors(
            result,
            hybrid_rig.get("fitAnchors"),
            "canonical_with_attached_extras hybridCanonicalOuterRig",
            hybrid_rig.get("fitAnchorProvenance"),
            glb,
            ref,
            summary,
        )

    rig_files = attached_rig.get("files")
    if not isinstance(rig_files, dict):
        result.error("canonical_with_attached_extras rig files must be an object")
        rig_files = {}
    expected_rig_files = {
        "faceTexture": "mask.face.jpg",
        "indices": "mask.indices.bin",
        "parentMap": "mask.parent_map.bin",
        "uvs": "mask.uvs.bin",
        "sourceUvs": "mask.source_uvs.bin",
        "sourceTexture": "mask.source_texture.jpg",
        "extraRestPositions": "mask.extra_rest_positions.bin",
        "extraUvs": "mask.extra_uvs.bin",
        "extraModes": "mask.extra_modes.bin",
        "extraFaceTriangles": "mask.extra_face_triangles.bin",
        "extraBarycentric": "mask.extra_barycentric.bin",
        "extraRestOffsets": "mask.extra_rest_offsets.bin",
        "extraFollowWeights": "mask.extra_follow_weights.bin",
        "extraGroupIds": "mask.extra_group_ids.bin",
        "extraIndices": "mask.extra_indices.bin",
        "extraMeta": "mask.extra_meta.json",
    }
    for key, expected in expected_rig_files.items():
        if rig_files.get(key) != expected:
            result.error(
                "canonical_with_attached_extras rig file reference mismatch: "
                f"{key}={rig_files.get(key)!r}, expected={expected!r}"
            )

    mode_names = attached_rig.get("extraModes")
    if not isinstance(mode_names, list) or set(mode_names) != set(CANONICAL_WITH_ATTACHED_EXTRAS_MODE_VALUES):
        result.error(
            "canonical_with_attached_extras rig extraModes must list "
            "FACE_ATTACHED, RIGID_GROUP, BLENDED"
        )

    if not face_path.is_file():
        result.error("canonical_with_attached_extras projected mask.face.jpg is missing")
    else:
        face_bytes = face_path.read_bytes()
        if len(face_bytes) == 0:
            result.error("canonical_with_attached_extras projected mask.face.jpg is empty")
        elif not face_bytes.startswith(b"\xff\xd8"):
            result.error("canonical_with_attached_extras mask.face.jpg must be a JPEG")

    overlay = meta.get("canonicalOverlayUv")
    if not isinstance(overlay, dict):
        result.error("canonical_with_attached_extras requires canonicalOverlayUv metadata")
        overlay = {}
    projected = overlay.get("projectedFaceTexture")
    if not isinstance(projected, dict):
        result.error("canonical_with_attached_extras requires projectedFaceTexture metadata")
        projected = {}
    if projected.get("file") != "mask.face.jpg":
        result.error("canonical_with_attached_extras projectedFaceTexture.file must be mask.face.jpg")
    if projected.get("rendered") is not True:
        result.error("canonical_with_attached_extras projectedFaceTexture.rendered must be true")
    if projected.get("outputSize") != [1024, 1024]:
        result.error("canonical_with_attached_extras projectedFaceTexture.outputSize must be [1024, 1024]")
    if face_path.is_file() and projected.get("outputBytes") != face_path.stat().st_size:
        result.error(
            "canonical_with_attached_extras projectedFaceTexture.outputBytes mismatch: "
            f"meta={projected.get('outputBytes')!r}, actual={face_path.stat().st_size}"
        )
    verify_projected_face_texture_coverage(result, projected)
    if overlay.get("sourceTexture") != "mask.source_texture.jpg":
        result.error("canonical_with_attached_extras canonicalOverlayUv.sourceTexture must be mask.source_texture.jpg")
    if overlay.get("sourceTexCoord") != "TEXCOORD_0":
        result.error("canonical_with_attached_extras canonicalOverlayUv.sourceTexCoord must be TEXCOORD_0")
    verify_active_source_texture_and_uvs(result, bundle_dir, glb, ref, summary, overlay)

    canonical_uvs_path = bundle_dir / "mask.uvs.bin"
    extra_indices_path = bundle_dir / "mask.extra_indices.bin"
    if not canonical_uvs_path.is_file() or canonical_uvs_path.stat().st_size % 8 != 0:
        result.error("canonical_with_attached_extras cannot derive canonical vertex count from mask.uvs.bin")
        return
    canonical_total = canonical_uvs_path.stat().st_size // 8
    subdivision_count = canonical_total - 468
    extra_count = summary.vertex_count
    combined_count = canonical_total + extra_count
    extra_triangle_count = summary.triangle_count
    if not extra_indices_path.is_file() or extra_indices_path.stat().st_size % 12 != 0:
        result.error("canonical_with_attached_extras cannot derive extra triangle count from mask.extra_indices.bin")
        return
    extra_index_triangle_count = extra_indices_path.stat().st_size // 12
    bridge_triangle_count = extra_index_triangle_count - extra_triangle_count
    bridge_ratio = (
        bridge_triangle_count / float(extra_triangle_count)
        if extra_triangle_count > 0
        else 0.0
    )
    if (
        bridge_triangle_count > CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_TRIANGLES
        or bridge_ratio > CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_SOURCE_RATIO
    ):
        result.error(
            "canonical_with_attached_extras bridge triangle budget exceeded; "
            "bridge topology should be boundary-sized, not an extra-vertex fan: "
            f"bridgeTriangles={bridge_triangle_count}, "
            f"maxTriangles={CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_TRIANGLES}, "
            f"sourceRatio={bridge_ratio:.3f}, "
            f"maxSourceRatio={CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_SOURCE_RATIO:.3f}"
        )
    verify_projected_face_texture_samples(result, bundle_dir, canonical_total)

    base_vertex_count = meta.get("baseVertexRange")
    meta_canonical_total = meta.get("canonicalTotalVertexCount")
    meta_extra_count = meta.get("extraVertexCount")
    meta_combined_count = meta.get("combinedVertexCount")
    rig_subdivision_count = attached_rig.get("subdivisionVertexCount")
    meta_extra_triangle_count = meta.get("extraTriangleCount")
    meta_bridge_triangle_count = meta.get("bridgeTriangleCount")
    meta_extra_index_triangle_count = meta.get("extraIndexTriangleCount")
    if base_vertex_count != [0, 467]:
        result.error("canonical_with_attached_extras baseVertexRange must be [0, 467]")
    if meta_canonical_total != canonical_total:
        result.error(
            "canonical_with_attached_extras canonicalTotalVertexCount must match mask.uvs.bin: "
            f"meta={meta_canonical_total!r}, actual={canonical_total}"
        )
    if meta_extra_count != extra_count:
        result.error(
            "canonical_with_attached_extras extraVertexCount must match package mask.glb vertex count: "
            f"meta={meta_extra_count!r}, glb={extra_count}"
        )
    if meta_combined_count != combined_count:
        result.error(
            "canonical_with_attached_extras combinedVertexCount must be canonical + package mask.glb vertices: "
            f"meta={meta_combined_count!r}, actual={combined_count}"
        )
    if attached_rig.get("canonicalTotalVertexCount") != canonical_total:
        result.error("canonical_with_attached_extras rig canonicalTotalVertexCount must match mask.uvs.bin")
    if attached_rig.get("extraVertexCount") != extra_count:
        result.error("canonical_with_attached_extras rig extraVertexCount must match package mask.glb vertex count")
    if attached_rig.get("combinedVertexCount") != combined_count:
        result.error("canonical_with_attached_extras rig combinedVertexCount must be canonical + package mask.glb vertices")
    if rig_subdivision_count != subdivision_count:
        result.error(
            "canonical_with_attached_extras subdivisionVertexCount must be derived from mask.uvs.bin: "
            f"rig={rig_subdivision_count!r}, actual={subdivision_count}"
        )
    if canonical_total != 468 + subdivision_count:
        result.error(
            "canonical_with_attached_extras canonical vertex layout mismatch: "
            f"canonicalTotal={canonical_total}, subdivision={subdivision_count}"
        )
    if meta.get("subdivisionVertexRange") != [468, canonical_total - 1]:
        result.error("canonical_with_attached_extras subdivisionVertexRange must follow 468..canonicalEnd")
    if meta.get("extraVertexRange") != [canonical_total, combined_count - 1]:
        result.error("canonical_with_attached_extras extraVertexRange must start after canonical vertices")

    preservation = meta.get("sourceGeometryPreservation")
    if not isinstance(preservation, dict):
        result.error("canonical_with_attached_extras requires sourceGeometryPreservation metadata")
    else:
        expected_source_counts = {
            "originalVertexCount": summary.vertex_count,
            "keptVertexCount": summary.vertex_count,
            "originalTriangleCount": summary.triangle_count,
            "keptTriangleCount": summary.triangle_count,
            "removedVertexCount": 0,
            "removedTriangleCount": 0,
        }
        for key, expected in expected_source_counts.items():
            if preservation.get(key) != expected:
                result.error(
                    "canonical_with_attached_extras source mask.glb preservation mismatch: "
                    f"{key}={preservation.get(key)!r}, expected={expected!r}"
                )
    if summary.vertex_count != extra_count or summary.triangle_count != extra_triangle_count:
        result.error(
            "canonical_with_attached_extras active mask.glb must remain the preserved source geometry: "
            f"glbVertices={summary.vertex_count}, extraVertices={extra_count}, "
            f"glbTriangles={summary.triangle_count}, extraTriangles={extra_triangle_count}"
        )
    if meta_extra_triangle_count != extra_triangle_count:
        result.error(
            "canonical_with_attached_extras extraTriangleCount must match package mask.glb triangle count: "
            f"meta={meta_extra_triangle_count!r}, glb={extra_triangle_count}"
        )
    if meta_bridge_triangle_count != bridge_triangle_count:
        result.error(
            "canonical_with_attached_extras bridgeTriangleCount must be derived from mask.extra_indices.bin: "
            f"meta={meta_bridge_triangle_count!r}, actual={bridge_triangle_count}"
        )
    if meta_extra_index_triangle_count != extra_index_triangle_count:
        result.error(
            "canonical_with_attached_extras extraIndexTriangleCount must match mask.extra_indices.bin: "
            f"meta={meta_extra_index_triangle_count!r}, actual={extra_index_triangle_count}"
        )

    if isinstance(files, dict):
        manifest_glb = files.get("mask.glb")
        hybrid_rig = rig.get("hybridCanonicalOuterRig")
        outer_geometry = hybrid_rig.get("outerGeometry") if isinstance(hybrid_rig, dict) else None
        if isinstance(manifest_glb, dict) and normalize_hash(manifest_glb.get("sha256")) != mask_glb_sha256:
            result.error("canonical_with_attached_extras manifest mask.glb sha256 must match active package mask.glb")
        if isinstance(manifest_glb, dict) and isinstance(outer_geometry, dict):
            if outer_geometry.get("outerSha256") != manifest_glb.get("sha256"):
                result.error("canonical_with_attached_extras outerGeometry.outerSha256 must match manifest mask.glb")

    sidecar_sizes = {
        "mask.uvs.bin": canonical_total * 2 * 4,
        "mask.parent_map.bin": (canonical_total - 468) * 2 * 4,
        "mask.extra_rest_positions.bin": extra_count * 3 * 4,
        "mask.extra_uvs.bin": extra_count * 2 * 4,
        "mask.extra_modes.bin": extra_count,
        "mask.extra_face_triangles.bin": extra_count * 3 * 4,
        "mask.extra_barycentric.bin": extra_count * 3 * 4,
        "mask.extra_rest_offsets.bin": extra_count * 3 * 4,
        "mask.extra_follow_weights.bin": extra_count * 4,
        "mask.extra_group_ids.bin": extra_count * 4,
    }
    for name, expected_size in sidecar_sizes.items():
        sidecar = bundle_dir / name
        if not sidecar.is_file():
            result.error(f"canonical_with_attached_extras missing {name}")
        elif sidecar.stat().st_size != expected_size:
            result.error(
                f"canonical_with_attached_extras {name} size mismatch: "
                f"actual={sidecar.stat().st_size}, expected={expected_size}"
            )

    if bridge_triangle_count < 0:
        result.error("canonical_with_attached_extras extra index buffer has fewer triangles than package mask.glb")
    if extra_index_triangle_count != extra_triangle_count + bridge_triangle_count:
        result.error(
            "canonical_with_attached_extras extra index triangle count mismatch: "
            f"indexed={extra_index_triangle_count}, extra={extra_triangle_count}, bridge={bridge_triangle_count}"
        )

    try:
        modes = (bundle_dir / "mask.extra_modes.bin").read_bytes()
        face_triangles = read_uint32_values(bundle_dir / "mask.extra_face_triangles.bin")
        barycentric = read_float32_values(bundle_dir / "mask.extra_barycentric.bin")
        follow_weights = read_float32_values(bundle_dir / "mask.extra_follow_weights.bin")
        group_ids = read_uint32_values(bundle_dir / "mask.extra_group_ids.bin")
        extra_indices = read_uint32_values(extra_indices_path)
        rest_positions = read_float32_values(bundle_dir / "mask.extra_rest_positions.bin")
        rest_offsets = read_float32_values(bundle_dir / "mask.extra_rest_offsets.bin")
        extra_uvs = read_float32_values(bundle_dir / "mask.extra_uvs.bin")
    except (OSError, ValueError, struct.error) as exc:
        result.error(f"canonical_with_attached_extras failed to inspect extra sidecars: {exc}")
        return

    allowed_modes = set(CANONICAL_WITH_ATTACHED_EXTRAS_MODE_VALUES.values())
    invalid_modes = sorted(set(modes) - allowed_modes)
    if invalid_modes:
        result.error("canonical_with_attached_extras extra modes contain invalid values: " + repr(invalid_modes))
    mode_enum = meta.get("modeEnum")
    if mode_enum != CANONICAL_WITH_ATTACHED_EXTRAS_MODE_VALUES:
        result.error("canonical_with_attached_extras modeEnum must match FACE_ATTACHED=0/RIGID_GROUP=1/BLENDED=2")
    mode_counts = meta.get("modeCounts")
    if not isinstance(mode_counts, dict):
        result.error("canonical_with_attached_extras modeCounts must be recorded")
        mode_counts = {}
    for name, mode_value in CANONICAL_WITH_ATTACHED_EXTRAS_MODE_VALUES.items():
        actual_count = modes.count(mode_value)
        if mode_counts.get(name) != actual_count:
            result.error(
                "canonical_with_attached_extras modeCounts mismatch: "
                f"{name} meta={mode_counts.get(name)!r}, actual={actual_count}"
            )
        if actual_count <= 0:
            result.error(f"canonical_with_attached_extras must include {name} vertices")

    if len(face_triangles) != extra_count * 3:
        result.error("canonical_with_attached_extras face triangle count must match extraVertexCount")
    elif any(index >= 468 for index in face_triangles):
        result.error("canonical_with_attached_extras face triangle landmark index out of 0..467 range")

    if len(barycentric) != extra_count * 3:
        result.error("canonical_with_attached_extras barycentric count must match extraVertexCount")
    else:
        for index in range(0, len(barycentric), 3):
            triple = barycentric[index : index + 3]
            if not all(math.isfinite(value) for value in triple):
                result.error("canonical_with_attached_extras barycentric weights must be finite")
                break
            if abs(sum(triple) - 1.0) > 1e-3:
                result.error("canonical_with_attached_extras barycentric weights must sum to 1")
                break
        verify_source_triangle_cull_policy(
            result,
            bundle_dir,
            glb,
            ref,
            summary,
            canonical_total,
            meta,
            extra_indices,
            barycentric,
        )

    float_sidecars = {
        "mask.extra_rest_positions.bin": rest_positions,
        "mask.extra_rest_offsets.bin": rest_offsets,
        "mask.extra_uvs.bin": extra_uvs,
    }
    for name, values in float_sidecars.items():
        if not all(math.isfinite(value) for value in values):
            result.error(f"canonical_with_attached_extras {name} values must be finite")
    verify_extra_rest_triangle_geometry(
        result,
        canonical_total,
        extra_triangle_count,
        extra_indices,
        rest_positions,
    )

    if len(follow_weights) != extra_count:
        result.error("canonical_with_attached_extras follow weight count must match extraVertexCount")
    if len(group_ids) != extra_count:
        result.error("canonical_with_attached_extras group id count must match extraVertexCount")
    if len(follow_weights) == extra_count and len(modes) == extra_count:
        for mode, weight in zip(modes, follow_weights):
            if not math.isfinite(weight) or weight < 0.0 or weight > 1.0:
                result.error("canonical_with_attached_extras follow weights must be finite values in 0..1")
                break
            if mode == CANONICAL_WITH_ATTACHED_EXTRAS_MODE_VALUES["FACE_ATTACHED"] and abs(weight - 1.0) > 1e-6:
                result.error("canonical_with_attached_extras FACE_ATTACHED follow weights must be 1.0")
                break
            if mode == CANONICAL_WITH_ATTACHED_EXTRAS_MODE_VALUES["RIGID_GROUP"] and abs(weight) > 1e-6:
                result.error("canonical_with_attached_extras RIGID_GROUP follow weights must be 0.0")
                break

    if len(extra_indices) % 3 != 0:
        result.error("canonical_with_attached_extras extra indices must be uint32 triangles")
    elif len(extra_indices) != extra_index_triangle_count * 3:
        result.error("canonical_with_attached_extras extra index count must match extraIndexTriangleCount")
    elif extra_indices:
        if any(index >= combined_count for index in extra_indices):
            result.error("canonical_with_attached_extras extra index out of combined vertex range")
        extra_only = 0
        bridge_like = 0
        canonical_only = 0
        for offset in range(0, len(extra_indices), 3):
            triangle = extra_indices[offset : offset + 3]
            has_canonical = any(index < canonical_total for index in triangle)
            has_extra = any(index >= canonical_total for index in triangle)
            if has_canonical and has_extra:
                bridge_like += 1
            elif has_extra:
                extra_only += 1
            else:
                canonical_only += 1
        if extra_only != extra_triangle_count:
            result.error(
                "canonical_with_attached_extras source extra triangle count mismatch: "
                f"indices={extra_only}, meta={extra_triangle_count}"
            )
        if bridge_like != bridge_triangle_count:
            result.error(
                "canonical_with_attached_extras bridge triangle count mismatch: "
                f"indices={bridge_like}, meta={bridge_triangle_count}"
            )
        if canonical_only != 0:
            result.error("canonical_with_attached_extras extra index buffer must not contain canonical-only triangles")

    result.info(
        "canonical_with_attached_extras sidecars verified: "
        f"canonicalVertices={canonical_total}, extraVertices={extra_count}, "
        f"combinedVertices={combined_count}, extraTriangles={extra_index_triangle_count}"
    )


def verify_local_delta_acceptance_contract(
    result: Result,
    path: Path,
    glb: Glb,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    summary: PrimitiveSummary,
) -> None:
    if not uses_red_hair_local_delta_acceptance(path, rig, manifest):
        return

    bundle_dir = path if path.is_dir() else path.parent
    if rig is None:
        result.error("red_hair local-delta acceptance requires mask.rig.json")
    else:
        if rig.get("profile") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE:
            result.error(
                "red_hair local-delta profile mismatch: "
                f"rig={rig.get('profile')!r}, expected={RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if rig.get("morphQuality") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY:
            result.error(
                "red_hair local-delta morphQuality mismatch: "
                f"rig={rig.get('morphQuality')!r}, "
                f"expected={RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        if "landmarkDeformation" in rig:
            result.error("red_hair local-delta acceptance must not enable landmarkDeformation")
        if "landmarkResidualRig" in rig:
            result.error("red_hair local-delta acceptance must not keep landmarkResidualRig")
        local_delta = rig.get("localDeltaDeformation")
        if not isinstance(local_delta, dict):
            result.error("red_hair local-delta rig must include localDeltaDeformation")
        elif local_delta.get("directLandmarkVertexOverwrite") is not False:
            result.error(
                "red_hair local-delta localDeltaDeformation.directLandmarkVertexOverwrite must be false"
            )
        if canonical_direct_overwrite_active(rig):
            result.error("red_hair local-delta acceptance must not use canonical direct overwrite")
        target_names = rig.get("morphTargetNames")
        target_count = rig.get("targetCount")
        if not (
            isinstance(target_names, list)
            and any(isinstance(name, str) and name for name in target_names)
        ) and not (isinstance(target_count, int) and target_count > 0):
            result.error("red_hair local-delta rig must record at least one morph target")

    if manifest is None:
        result.error("red_hair local-delta acceptance requires mask.bundle.json")
    else:
        if manifest.get("profile") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE:
            result.error(
                "red_hair local-delta manifest profile mismatch: "
                f"manifest={manifest.get('profile')!r}, "
                f"expected={RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if manifest.get("morphQuality") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY:
            result.error(
                "red_hair local-delta manifest morphQuality mismatch: "
                f"manifest={manifest.get('morphQuality')!r}, "
                f"expected={RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        files = manifest.get("files")
        if not isinstance(files, dict):
            result.error("red_hair local-delta manifest files must be an object")
        else:
            missing = [name for name in RED_HAIR_LOCAL_DELTA_REQUIRED_FILES if name not in files]
            if missing:
                result.error("red_hair local-delta manifest missing files: " + ", ".join(missing))
            forbidden = [name for name in RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES if name in files]
            if forbidden:
                result.error(
                    "red_hair local-delta manifest must not include legacy full-conform files: "
                    + ", ".join(forbidden)
                )

    if summary.target_count <= 0:
        result.error("red_hair local-delta GLB primitive must contain morph targets")
    if not glb_has_unlit_material(glb):
        result.error(
            "red_hair local-delta GLB must use KHR_materials_unlit so it renders "
            "with color in the transparent AR overlay scene"
        )
    for forbidden in RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES:
        if (bundle_dir / forbidden).exists():
            result.error(f"red_hair local-delta legacy full-conform file must not be packaged: {forbidden}")


def verify_landmark_delta_acceptance_contract(
    result: Result,
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> None:
    if not uses_red_hair_landmark_delta_acceptance(path, rig, manifest):
        return

    bundle_dir = path if path.is_dir() else path.parent
    if rig is None:
        result.error("red_hair landmark-delta acceptance requires mask.rig.json")
    else:
        if rig.get("profile") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE:
            result.error(
                "red_hair landmark-delta profile mismatch: "
                f"rig={rig.get('profile')!r}, expected={RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if rig.get("morphQuality") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY:
            result.error(
                "red_hair landmark-delta morphQuality mismatch: "
                f"rig={rig.get('morphQuality')!r}, "
                f"expected={RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        local_delta = rig.get("localDeltaDeformation")
        if not isinstance(local_delta, dict):
            result.error("red_hair landmark-delta rig must include localDeltaDeformation")
        else:
            if local_delta.get("type") != "source_glb_landmark_residual_468":
                result.error(
                    "red_hair landmark-delta type must be source_glb_landmark_residual_468"
                )
            if local_delta.get("geometryUpdateMode") != "gltfio_set_geometry_at":
                result.error(
                    "red_hair landmark-delta geometryUpdateMode must be gltfio_set_geometry_at"
                )
            if local_delta.get("directLandmarkVertexOverwrite") is not False:
                result.error(
                    "red_hair landmark-delta directLandmarkVertexOverwrite must be false"
                )
            if local_delta.get("baseVertexCount") != 468:
                result.error("red_hair landmark-delta baseVertexCount must be 468")
            if local_delta.get("sourceVertexCount") is None:
                result.error("red_hair landmark-delta sourceVertexCount must be recorded")
        if canonical_direct_overwrite_active(rig):
            result.error("red_hair landmark-delta acceptance must not use canonical direct overwrite")

    if manifest is None:
        result.error("red_hair landmark-delta acceptance requires mask.bundle.json")
    else:
        if manifest.get("profile") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE:
            result.error(
                "red_hair landmark-delta manifest profile mismatch: "
                f"manifest={manifest.get('profile')!r}, "
                f"expected={RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if manifest.get("morphQuality") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY:
            result.error(
                "red_hair landmark-delta manifest morphQuality mismatch: "
                f"manifest={manifest.get('morphQuality')!r}, "
                f"expected={RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        files = manifest.get("files")
        if not isinstance(files, dict):
            result.error("red_hair landmark-delta manifest files must be an object")
        else:
            missing = [name for name in RED_HAIR_LANDMARK_DELTA_REQUIRED_FILES if name not in files]
            if missing:
                result.error("red_hair landmark-delta manifest missing files: " + ", ".join(missing))
            forbidden = [name for name in RED_HAIR_LANDMARK_DELTA_FORBIDDEN_FILES if name in files]
            if forbidden:
                result.error("red_hair landmark-delta manifest must not include canonical patch files: " + ", ".join(forbidden))

    glb_path = bundle_dir / "mask.glb"
    base_path = bundle_dir / "mask.base_positions.bin"
    weights_path = bundle_dir / "mask.deform_weights.bin"
    source_map_path = bundle_dir / "mask.landmark_source_map.bin"
    source_indices_path = bundle_dir / "mask.source_indices.bin"
    source_uvs_path = bundle_dir / "mask.source_uvs.bin"
    source_tangents_path = bundle_dir / "mask.source_tangents.bin"
    if all(sidecar.is_file() for sidecar in (glb_path, base_path, weights_path, source_map_path, source_indices_path, source_uvs_path, source_tangents_path)):
        try:
            glb = Glb(glb_path)
            ref = choose_primitive(glb.primitive_refs(), rig or {})
            if ref is None:
                raise ValueError("no source primitive")
            summary = summarize_primitive(glb, ref)
            vertex_count = summary.vertex_count
            index_count = summary.triangle_count * 3
        except (OSError, ValueError, KeyError, TypeError) as exc:
            result.error(f"red_hair landmark-delta failed to inspect source GLB: {exc}")
            vertex_count = 0
            index_count = 0
        if vertex_count > 0:
            if base_path.stat().st_size != vertex_count * 3 * 4:
                result.error("red_hair landmark-delta mask.base_positions.bin must be sourceVertexCount float3")
            if weights_path.stat().st_size != vertex_count * 4:
                result.error("red_hair landmark-delta mask.deform_weights.bin must be sourceVertexCount float")
            if source_uvs_path.stat().st_size != vertex_count * 2 * 4:
                result.error("red_hair landmark-delta mask.source_uvs.bin must be sourceVertexCount float2")
            if source_tangents_path.stat().st_size != vertex_count * 4 * 2:
                result.error("red_hair landmark-delta mask.source_tangents.bin must be sourceVertexCount SHORT4")
            else:
                try:
                    tangent_error = verify_source_qtangent_normals(glb, ref, source_tangents_path)
                except (OSError, ValueError, struct.error) as exc:
                    result.error(f"red_hair landmark-delta failed to inspect qTangent normals: {exc}")
                else:
                    if tangent_error is not None:
                        result.error(tangent_error)
        if index_count > 0 and source_indices_path.stat().st_size != index_count * 4:
            result.error("red_hair landmark-delta mask.source_indices.bin must mirror GLB index count as uint32")
        if source_map_path.stat().st_size != 468 * 4:
            result.error("red_hair landmark-delta mask.landmark_source_map.bin must contain 468 uint32 values")
        try:
            base = read_float32_values(base_path)
            weights = read_float32_values(weights_path)
            source_map = read_uint32_values(source_map_path)
        except (OSError, ValueError, struct.error) as exc:
            result.error(f"red_hair landmark-delta failed to inspect source landmark sidecars: {exc}")
        else:
            if base and not any(abs(base[index]) > 1e-8 for index in range(2, len(base), 3)):
                result.error("red_hair landmark-delta mask.base_positions.bin must not be a flat z=0 canonical plane")
            if not any(weight == 0.0 for weight in weights):
                result.error("red_hair landmark-delta must include fixed boundary weights")
            if sum(1 for weight in weights if weight > 0.0) < 468:
                result.error("red_hair landmark-delta must move at least 468 mapped source vertices")
            if len(source_map) == 468:
                if len(set(source_map)) != 468:
                    result.error("red_hair landmark-delta source map must contain 468 unique source vertices")
                if vertex_count > 0 and any(value >= vertex_count for value in source_map):
                    result.error("red_hair landmark-delta source map contains out-of-range source vertex")
    else:
        for sidecar in (base_path, weights_path, source_map_path, source_indices_path, source_uvs_path, source_tangents_path):
            if not sidecar.is_file():
                result.error(f"red_hair landmark-delta missing {sidecar.name}")
    for stale in RED_HAIR_LANDMARK_DELTA_FORBIDDEN_FILES:
        if (bundle_dir / stale).exists():
            result.error(f"red_hair landmark-delta stale canonical patch file must not be packaged: {stale}")


def verify_source_landmark_sparse_acceptance_contract(
    result: Result,
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> None:
    if not uses_red_hair_source_landmark_sparse_acceptance(path, rig, manifest):
        return

    bundle_dir = path if path.is_dir() else path.parent
    if rig is None:
        result.error("red_hair source-landmark-sparse acceptance requires mask.rig.json")
    else:
        if rig.get("profile") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE:
            result.error(
                "red_hair source-landmark-sparse profile mismatch: "
                f"rig={rig.get('profile')!r}, "
                f"expected={RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE!r}"
            )
        if rig.get("morphQuality") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY:
            result.error(
                "red_hair source-landmark-sparse morphQuality mismatch: "
                f"rig={rig.get('morphQuality')!r}, "
                f"expected={RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY!r}"
            )

    files = manifest.get("files") if manifest is not None else None
    if not isinstance(files, dict):
        result.error("red_hair source-landmark-sparse acceptance requires mask.bundle.json files")
    else:
        if manifest.get("profile") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE:
            result.error(
                "red_hair source-landmark-sparse manifest profile mismatch: "
                f"manifest={manifest.get('profile')!r}, "
                f"expected={RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE!r}"
            )
        if manifest.get("morphQuality") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY:
            result.error(
                "red_hair source-landmark-sparse manifest morphQuality mismatch: "
                f"manifest={manifest.get('morphQuality')!r}, "
                f"expected={RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        missing = [name for name in RED_HAIR_SOURCE_LANDMARK_SPARSE_REQUIRED_FILES if name not in files]
        if missing:
            result.error("red_hair source-landmark-sparse manifest missing files: " + ", ".join(missing))
        for name in RED_HAIR_SOURCE_LANDMARK_SPARSE_REQUIRED_FILES:
            raw_spec = files.get(name)
            if not isinstance(raw_spec, dict):
                continue
            if not isinstance(raw_spec.get("bytes"), int):
                result.error(f"red_hair source-landmark-sparse {name} manifest bytes must be recorded")
            sha = raw_spec.get("sha256")
            if not isinstance(sha, str) or len(sha) != 64:
                result.error(f"red_hair source-landmark-sparse {name} manifest sha256 must be recorded")

    glb_path = bundle_dir / "mask.glb"
    base_path = bundle_dir / "mask.base_positions.bin"
    source_indices_path = bundle_dir / "mask.source_indices.bin"
    source_uvs_path = bundle_dir / "mask.source_uvs.bin"
    source_tangents_path = bundle_dir / "mask.source_tangents.bin"
    deform_weights_path = bundle_dir / "mask.deform_weights.bin"
    sparse_offsets_path = bundle_dir / "mask.sparse_vertex_offsets.bin"
    sparse_indices_path = bundle_dir / "mask.sparse_landmark_indices.bin"
    sparse_weights_path = bundle_dir / "mask.sparse_landmark_weights.bin"
    sidecars = (
        base_path,
        source_indices_path,
        source_uvs_path,
        source_tangents_path,
        deform_weights_path,
        sparse_offsets_path,
        sparse_indices_path,
        sparse_weights_path,
    )
    if not all(sidecar.is_file() for sidecar in (glb_path, *sidecars)):
        for sidecar in (glb_path, *sidecars):
            if not sidecar.is_file():
                result.error(f"red_hair source-landmark-sparse missing {sidecar.name}")
        return

    try:
        glb = Glb(glb_path)
        ref = choose_primitive(glb.primitive_refs(), rig or {})
        if ref is None:
            raise ValueError("no source primitive")
        summary = summarize_primitive(glb, ref)
        vertex_count = summary.vertex_count
        index_count = summary.triangle_count * 3
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result.error(f"red_hair source-landmark-sparse failed to inspect source GLB: {exc}")
        return

    expected_sizes = {
        "mask.base_positions.bin": vertex_count * 3 * 4,
        "mask.source_indices.bin": index_count * 4,
        "mask.source_uvs.bin": vertex_count * 2 * 4,
        "mask.source_tangents.bin": vertex_count * 4 * 2,
        "mask.deform_weights.bin": vertex_count * 4,
        "mask.sparse_vertex_offsets.bin": (vertex_count + 1) * 4,
    }
    for name, expected_size in expected_sizes.items():
        actual_size = (bundle_dir / name).stat().st_size
        if actual_size != expected_size:
            result.error(
                f"red_hair source-landmark-sparse {name} size mismatch: "
                f"actual={actual_size}, expected={expected_size}"
            )

    try:
        source_indices = read_uint32_values(source_indices_path)
        deform_weights = read_float32_values(deform_weights_path)
        offsets = read_uint32_values(sparse_offsets_path)
        sparse_indices = read_uint32_values(sparse_indices_path)
        sparse_weights = read_float32_values(sparse_weights_path)
    except (OSError, ValueError, struct.error) as exc:
        result.error(f"red_hair source-landmark-sparse failed to inspect sidecars: {exc}")
        return

    if len(sparse_indices) != len(sparse_weights):
        result.error(
            "red_hair source-landmark-sparse sparse index/weight count mismatch: "
            f"indices={len(sparse_indices)}, weights={len(sparse_weights)}"
        )
    if offsets and offsets[0] != 0:
        result.error("red_hair source-landmark-sparse sparse offsets must start at 0")
    if any(current > next_value for current, next_value in zip(offsets, offsets[1:])):
        result.error("red_hair source-landmark-sparse sparse offsets must be monotonic")
    if offsets and offsets[-1] != len(sparse_indices):
        result.error(
            "red_hair source-landmark-sparse final sparse offset must equal sparse entry count: "
            f"offset={offsets[-1]}, entries={len(sparse_indices)}"
        )
    if any(index >= 468 for index in sparse_indices):
        result.error("red_hair source-landmark-sparse sparse landmark index out of 0..467 range")
    if vertex_count > 0 and any(index >= vertex_count for index in source_indices):
        result.error("red_hair source-landmark-sparse source index out of source vertex range")
    if not all(math.isfinite(weight) for weight in sparse_weights):
        result.error("red_hair source-landmark-sparse sparse landmark weights must be finite")
    if not deform_weights:
        result.error("red_hair source-landmark-sparse deform weights must not be empty")
    else:
        finite_deform_weights = [weight for weight in deform_weights if math.isfinite(weight)]
        zero_weight_count = sum(1 for weight in deform_weights if weight == 0.0)
        positive_weight_count = sum(1 for weight in deform_weights if weight > 0.0)
        if finite_deform_weights:
            min_weight = min(finite_deform_weights)
            max_weight = max(finite_deform_weights)
            mean_weight = sum(finite_deform_weights) / len(finite_deform_weights)
        else:
            min_weight = float("nan")
            max_weight = float("nan")
            mean_weight = float("nan")
        weight_stats = (
            f"zeroWeightCount={zero_weight_count}, "
            f"positiveWeightCount={positive_weight_count}, "
            f"min={min_weight:.6f}, max={max_weight:.6f}, mean={mean_weight:.6f}"
        )
        if len(finite_deform_weights) != len(deform_weights):
            result.error(
                "red_hair source-landmark-sparse deform weights must be finite: "
                + weight_stats
            )
        if any(weight < 0.0 or weight > 1.0 for weight in finite_deform_weights):
            result.error(
                "red_hair source-landmark-sparse deform weights must be in 0..1: "
                + weight_stats
            )
        if zero_weight_count <= 0:
            result.error(
                "red_hair source-landmark-sparse deform weights must pin non-face vertices: "
                + weight_stats
            )
        if positive_weight_count < 468:
            result.error(
                "red_hair source-landmark-sparse deform weights must move at least 468 vertices: "
                + weight_stats
            )


def region_name(value: Any) -> str | None:
    if isinstance(value, str) and value in PROTECTED_REGIONS:
        return value
    if isinstance(value, dict):
        for key in ("region", "name", "id", "key"):
            maybe = value.get(key)
            if isinstance(maybe, str) and maybe in PROTECTED_REGIONS:
                return maybe
    return None


def has_numeric_limit(value: Any) -> bool:
    if isinstance(value, (int, float)):
        return value >= 0
    if isinstance(value, dict):
        for key, child in value.items():
            if key in LIMIT_KEYS and isinstance(child, (int, float)) and child >= 0:
                return True
        return any(has_numeric_limit(child) for child in value.values())
    if isinstance(value, list):
        return any(has_numeric_limit(child) for child in value)
    return False


def protected_region_policy_state(rig: dict[str, Any]) -> tuple[set[str], set[str]]:
    present: set[str] = set()
    limited: set[str] = set()

    for item in walk_dicts(rig):
        for key, value in item.items():
            key_region = key if key in PROTECTED_REGIONS else None
            if key_region is not None:
                present.add(key_region)
                if has_numeric_limit(value):
                    limited.add(key_region)

            if key not in POLICY_KEYS:
                continue
            if isinstance(value, dict):
                for region in PROTECTED_REGIONS:
                    if region in value:
                        present.add(region)
                        if has_numeric_limit(value[region]):
                            limited.add(region)
            elif isinstance(value, list):
                for child in value:
                    region = region_name(child)
                    if region is None:
                        continue
                    present.add(region)
                    if has_numeric_limit(child):
                        limited.add(region)

        item_region = region_name(item)
        if item_region is not None:
            present.add(item_region)
            if has_numeric_limit(item):
                limited.add(item_region)

    return present, limited


def load_rig(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        value = json.load(f)
    if not isinstance(value, dict):
        raise ValueError("mask.rig.json root must be an object")
    return value


def resolve_bundle(path: Path) -> tuple[Path, Path]:
    if path.suffix.lower() == ".glb":
        return path, path.with_name("mask.rig.json")
    return path / "mask.glb", path / "mask.rig.json"


def candidate_paths(args: argparse.Namespace) -> list[Path]:
    if args.paths:
        return [Path(path) for path in args.paths]
    default_root = Path("package/maskon_core/android/src/main/assets/mask_tryon")
    paths = [path for path in default_root.iterdir() if (path / "mask.glb").is_file()]
    for mask_id in (RED_HAIR_ACCEPTANCE_MASK_ID, RED_HAIR_MV_DEBUG_MASK_ID):
        mask_path = default_root / mask_id
        if mask_path.is_dir() and (mask_path / "mask.bundle.json").is_file() and mask_path not in paths:
            paths.append(mask_path)
    return sorted(paths)


def choose_primitive(
    refs: list[PrimitiveRef],
    identifier_source: dict[str, Any] | None,
) -> PrimitiveRef:
    if identifier_source is None:
        return refs[0]

    for ref in refs:
        if "primitiveIndex" in identifier_source and identifier_source["primitiveIndex"] != ref.primitive_index:
            continue
        if "meshName" in identifier_source and identifier_source["meshName"] != (ref.mesh_name or ""):
            continue
        if "nodeName" in identifier_source and identifier_source["nodeName"] != (ref.node_name or ""):
            continue
        return ref
    return refs[0]


def verify_bundle(path: Path, strict: bool) -> Result:
    result = Result(path)
    glb_path, rig_path = resolve_bundle(path)
    bundle_dir = glb_path.parent
    manifest = verify_bundle_manifest(
        result,
        bundle_dir,
        required=strict or bundle_dir.name in {RED_HAIR_ACCEPTANCE_MASK_ID, RED_HAIR_MV_DEBUG_MASK_ID},
    )
    legacy_manifest_acceptance = uses_legacy_canonical_acceptance(path, None, manifest)

    if is_face_patch_only_bundle(path, manifest):
        rig: dict[str, Any] | None = None
        if rig_path.is_file():
            try:
                rig = load_rig(rig_path)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                result.error(f"failed to read mask.rig.json: {exc}")
                return result
        else:
            result.error(f"{bundle_dir.name} face-patch-only acceptance requires mask.rig.json")
        result.info(f"{bundle_dir.name} face-patch-only bundle has no manifest mask.glb; skipped GLB parse")
        if is_red_hair_mv_debug_bundle(path, manifest):
            verify_red_hair_mv_debug_contract(result, path, rig, manifest)
        else:
            verify_acceptance_contract(result, path, rig, manifest, None, require=True)
        return result

    if not glb_path.is_file():
        result.error(f"missing GLB: {glb_path}")
        return result

    try:
        glb = Glb(glb_path)
        refs = glb.primitive_refs()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result.error(f"failed to read GLB: {exc}")
        return result

    if not refs:
        result.error("GLB contains no mesh primitives")
        return result

    rig: dict[str, Any] | None = None
    identifier_source: dict[str, Any] | None = None
    if rig_path.is_file():
        try:
            rig = load_rig(rig_path)
            identifier_source = find_identifier_source(rig)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            result.error(f"failed to read mask.rig.json: {exc}")
            return result
    else:
        message = f"old asset warning: missing mask.rig.json beside {glb_path.name}"
        if legacy_manifest_acceptance:
            result.warn(message)
        elif strict:
            result.error(message)
        else:
            result.warn(message)

    ref = choose_primitive(refs, identifier_source)
    try:
        summary = summarize_primitive(glb, ref)
    except ValueError as exc:
        result.error(f"failed to summarize primitive: {exc}")
        return result

    result.info(
        "primitive "
        f"node={summary.node_name!r} mesh={summary.mesh_name!r} "
        f"primitiveIndex={summary.primitive_index} "
        f"vertexCount={summary.vertex_count} triangleCount={summary.triangle_count} "
        f"targetCount={summary.target_count}"
    )
    result.info(
        f"meshHash=sha256:{summary.mesh_hash} "
        f"targetManifestHash=sha256:{summary.target_manifest_hash}"
    )

    canonical_acceptance = uses_red_hair_canonical_acceptance(path, rig, manifest)
    attached_extras_acceptance = uses_canonical_with_attached_extras_acceptance(path, rig, manifest)
    local_delta_acceptance = uses_red_hair_local_delta_acceptance(path, rig, manifest)
    landmark_delta_acceptance = uses_red_hair_landmark_delta_acceptance(path, rig, manifest)
    source_landmark_sparse_acceptance = uses_red_hair_source_landmark_sparse_acceptance(path, rig, manifest)
    legacy_canonical_acceptance = uses_legacy_canonical_acceptance(path, rig, manifest)

    if (
        canonical_acceptance
        or attached_extras_acceptance
        or landmark_delta_acceptance
        or source_landmark_sparse_acceptance
        or legacy_canonical_acceptance
    ):
        result.info("source/overlay acceptance path does not require GLB morph target names")
    elif summary.target_count == 0:
        message = "old asset warning: GLB primitive has no morph targets"
        result.error(message) if strict or local_delta_acceptance else result.warn(message)
    elif summary.target_names is None:
        message = "GLB has morph targets but no extractable targetNames list"
        result.error(message) if strict or local_delta_acceptance else result.warn(message)
    elif len(summary.target_names) != summary.target_count:
        result.error(
            "targetNames length mismatch: "
            f"names={len(summary.target_names)}, targets={summary.target_count}"
        )
    else:
        result.info("targetNames=" + ",".join(summary.target_names))

    if canonical_acceptance:
        verify_acceptance_contract(result, path, rig, manifest, summary, glb, ref)
        verify_local_delta_acceptance_contract(result, path, glb, rig, manifest, summary)
        verify_landmark_delta_acceptance_contract(result, path, rig, manifest)
        verify_source_landmark_sparse_acceptance_contract(result, path, rig, manifest)
        return result

    if attached_extras_acceptance:
        verify_canonical_with_attached_extras_contract(result, path, rig, manifest, glb, ref, summary)
        verify_local_delta_acceptance_contract(result, path, glb, rig, manifest, summary)
        verify_landmark_delta_acceptance_contract(result, path, rig, manifest)
        verify_source_landmark_sparse_acceptance_contract(result, path, rig, manifest)
        return result

    if legacy_canonical_acceptance:
        verify_legacy_canonical_acceptance_contract(result, path, rig, manifest)
        verify_local_delta_acceptance_contract(result, path, glb, rig, manifest, summary)
        verify_landmark_delta_acceptance_contract(result, path, rig, manifest)
        verify_source_landmark_sparse_acceptance_contract(result, path, rig, manifest)
        return result

    if landmark_delta_acceptance or source_landmark_sparse_acceptance:
        verify_local_delta_acceptance_contract(result, path, glb, rig, manifest, summary)
        verify_landmark_delta_acceptance_contract(result, path, rig, manifest)
        verify_source_landmark_sparse_acceptance_contract(result, path, rig, manifest)
        return result

    if rig is None:
        verify_acceptance_contract(result, path, rig, manifest, summary, glb, ref)
        verify_legacy_canonical_acceptance_contract(result, path, rig, manifest)
        verify_canonical_with_attached_extras_contract(result, path, rig, manifest, glb, ref, summary)
        verify_local_delta_acceptance_contract(result, path, glb, rig, manifest, summary)
        verify_landmark_delta_acceptance_contract(result, path, rig, manifest)
        verify_source_landmark_sparse_acceptance_contract(result, path, rig, manifest)
        return result

    required_identifier_keys = BASE_IDENTIFIER_KEYS
    if identifier_source is None:
        result.error(
            "mask.rig.json does not contain stable identifiers: "
            + ", ".join(required_identifier_keys)
        )
    else:
        actual_identifier_values = {
            "nodeName": summary.node_name,
            "meshName": summary.mesh_name,
            "primitiveIndex": summary.primitive_index,
            "vertexCount": summary.vertex_count,
            "targetCount": summary.target_count,
            "meshHash": summary.mesh_hash,
            "targetManifestHash": summary.target_manifest_hash,
        }
        for field_name in required_identifier_keys:
            compare_field(
                result,
                identifier_source,
                field_name,
                actual_identifier_values[field_name],
                hash_field=field_name.endswith("Hash"),
            )

    rig_target_names = collect_morph_target_names(rig)
    if summary.target_count > 0 and summary.target_names:
        missing = [name for name in summary.target_names if name not in rig_target_names]
        if missing:
            result.error(
                "mask.rig.json missing morphTargetName stable identifiers: "
                + ", ".join(missing)
            )

    protected, limited = protected_region_policy_state(rig)
    missing_limits = sorted(protected - limited)
    if missing_limits:
        result.error(
            "protected morph regions missing numeric delta limit policy: "
            + ", ".join(missing_limits)
        )
    elif protected:
        result.info(
            "protected morph delta policies present: " + ", ".join(sorted(protected))
        )

    verify_acceptance_contract(result, path, rig, manifest, summary, glb, ref)
    verify_legacy_canonical_acceptance_contract(result, path, rig, manifest)
    verify_canonical_with_attached_extras_contract(result, path, rig, manifest, glb, ref, summary)
    verify_local_delta_acceptance_contract(result, path, glb, rig, manifest, summary)
    verify_landmark_delta_acceptance_contract(result, path, rig, manifest)
    verify_source_landmark_sparse_acceptance_contract(result, path, rig, manifest)
    return result


def print_result(result: Result) -> None:
    print(f"[bundle] {result.path}")
    for issue in result.issues:
        print(f"  [{issue.level}] {issue.message}")


def has_failures(result: Result) -> bool:
    return any(issue.level == "error" for issue in result.issues)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Verify Full GLB morph readiness for mask.glb + mask.rig.json bundles.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help=(
            "Bundle directories containing mask.glb, GLB-less face-patch bundles, or GLB files. "
            "Default scans package/maskon_core/android/src/main/assets/mask_tryon/*."
        ),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail old assets that lack mask.rig.json, morph targets, or target names.",
    )
    args = parser.parse_args(argv)

    paths = candidate_paths(args)
    if not paths:
        print("[error] no bundle paths found", file=sys.stderr)
        return 1

    results = [verify_bundle(path, strict=args.strict) for path in paths]
    for result in results:
        print_result(result)

    return 1 if any(has_failures(result) for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

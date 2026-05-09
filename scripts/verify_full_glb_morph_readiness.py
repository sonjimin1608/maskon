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
RED_HAIR_ACCEPTANCE_PROFILE = "hybrid_canonical_overlay"
RED_HAIR_ACCEPTANCE_MORPH_QUALITY = "tripo_full_rigid_canonical_face_overlay_v1"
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
    "mask.glb",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
    "mask.face.jpg",
    "mask.rig.json",
    "canonical_unlit.filamat",
)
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


def uses_red_hair_canonical_acceptance(
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
) -> bool:
    return (
        (rig is not None and rig.get("morphQuality") == RED_HAIR_ACCEPTANCE_MORPH_QUALITY)
        or (
            manifest is not None
            and manifest.get("morphQuality") == RED_HAIR_ACCEPTANCE_MORPH_QUALITY
        )
    )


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


def verify_legacy_canonical_sidecars(
    result: Result,
    bundle_dir: Path,
) -> None:
    uvs_path = bundle_dir / "mask.uvs.bin"
    parent_map_path = bundle_dir / "mask.parent_map.bin"
    indices_path = bundle_dir / "mask.indices.bin"
    face_path = bundle_dir / "mask.face.jpg"

    for sidecar in (uvs_path, parent_map_path, indices_path, face_path):
        if not sidecar.is_file():
            result.error(f"red_hair canonical sidecar missing: {sidecar.name}")
    if any(not sidecar.is_file() for sidecar in (uvs_path, parent_map_path, indices_path, face_path)):
        return

    uvs_size = uvs_path.stat().st_size
    if uvs_size % 8 != 0:
        result.error(f"red_hair mask.uvs.bin size must be float2 records: {uvs_size}")
        return
    total_vertices = uvs_size // 8
    if total_vertices < 468:
        result.error(
            "red_hair canonical vertex count too small: "
            f"vertices={total_vertices}, expected>=468"
        )

    expected_parent_bytes = max(total_vertices - 468, 0) * 8
    parent_size = parent_map_path.stat().st_size
    if parent_size != expected_parent_bytes:
        result.error(
            "red_hair mask.parent_map.bin size mismatch: "
            f"actual={parent_size}, expected={expected_parent_bytes}"
        )

    indices_size = indices_path.stat().st_size
    if indices_size == 0 or indices_size % 12 != 0:
        result.error(f"red_hair mask.indices.bin must contain uint32 triangles: {indices_size}")
    if face_path.stat().st_size == 0:
        result.error("red_hair mask.face.jpg is empty")


def verify_acceptance_contract(
    result: Result,
    path: Path,
    rig: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    summary: PrimitiveSummary,
) -> None:
    if not uses_red_hair_canonical_acceptance(path, rig, manifest):
        return

    if rig is None:
        result.error("red_hair acceptance requires mask.rig.json")
        return

    if rig.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
        result.error(
            "red_hair profile mismatch: "
            f"rig={rig.get('profile')!r}, expected={RED_HAIR_ACCEPTANCE_PROFILE!r}"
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
        if manifest.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
            result.error(
                "red_hair manifest profile mismatch: "
                f"manifest={manifest.get('profile')!r}, "
                f"expected={RED_HAIR_ACCEPTANCE_PROFILE!r}"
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
        if hybrid.get("outerGeometryMode") != "full_source_no_cutout":
            result.error("red_hair hybrid outerGeometryMode must be full_source_no_cutout")
        if hybrid.get("cutoutApplied") is not False:
            result.error("red_hair hybrid cutoutApplied must be false")
        if hybrid.get("facePatchRenderPolicy") != "overlay_above_outer":
            result.error("red_hair hybrid facePatchRenderPolicy must be overlay_above_outer")
        if hybrid.get("outerDeformation") != "rigid_root_pose_only":
            result.error("red_hair hybrid outerDeformation must be rigid_root_pose_only")
        if hybrid.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
            result.error("red_hair hybrid faceDeformation must be mediapipe_468_direct_vertex_buffer")
        outer_geometry = hybrid.get("outerGeometry")
        if not isinstance(outer_geometry, dict):
            result.error("red_hair acceptance requires outerGeometry metadata")
        else:
            if outer_geometry.get("cutoutApplied") is not False:
                result.error("red_hair outerGeometry cutoutApplied must be false")
            if outer_geometry.get("removedFaceCount") != 0:
                result.error("red_hair outerGeometry removedFaceCount must be 0")
            if outer_geometry.get("outerVertexCount") != summary.vertex_count:
                result.error(
                    "red_hair outerGeometry outerVertexCount mismatch: "
                    f"rig={outer_geometry.get('outerVertexCount')!r}, glb={summary.vertex_count}"
                )
            if summary.triangle_count and outer_geometry.get("outerFaceCount") != summary.triangle_count:
                result.error(
                    "red_hair outerGeometry outerFaceCount mismatch: "
                    f"rig={outer_geometry.get('outerFaceCount')!r}, glb={summary.triangle_count}"
                )

    bundle_dir = path if path.is_dir() else path.parent
    verify_legacy_canonical_sidecars(result, bundle_dir)
    for forbidden in RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES:
        if (bundle_dir / forbidden).exists():
            result.error(f"red_hair full-conform file must not be packaged: {forbidden}")

    if manifest is None:
        return
    files = manifest.get("files")
    if not isinstance(files, dict):
        result.error("red_hair manifest files must be an object")
        return
    missing = [name for name in RED_HAIR_CANONICAL_RUNTIME_FILES if name not in files]
    if missing:
        result.error("red_hair canonical manifest missing files: " + ", ".join(missing))
    forbidden = [name for name in RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES if name in files]
    if forbidden:
        result.error("red_hair manifest must not include full-conform files: " + ", ".join(forbidden))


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
    return sorted(path for path in default_root.iterdir() if (path / "mask.glb").is_file())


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

    if not glb_path.is_file():
        result.error(f"missing GLB: {glb_path}")
        return result
    bundle_dir = glb_path.parent
    manifest = verify_bundle_manifest(
        result,
        bundle_dir,
        required=strict or bundle_dir.name == RED_HAIR_ACCEPTANCE_MASK_ID,
    )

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
        result.error(message) if strict else result.warn(message)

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
    local_delta_acceptance = uses_red_hair_local_delta_acceptance(path, rig, manifest)
    landmark_delta_acceptance = uses_red_hair_landmark_delta_acceptance(path, rig, manifest)
    source_landmark_sparse_acceptance = uses_red_hair_source_landmark_sparse_acceptance(path, rig, manifest)

    if canonical_acceptance or landmark_delta_acceptance or source_landmark_sparse_acceptance:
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
        verify_acceptance_contract(result, path, rig, manifest, summary)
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
        verify_acceptance_contract(result, path, rig, manifest, summary)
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

    verify_acceptance_contract(result, path, rig, manifest, summary)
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
            "Bundle directories containing mask.glb, or GLB files. "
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

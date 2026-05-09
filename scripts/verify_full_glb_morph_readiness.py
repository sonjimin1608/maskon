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

    if canonical_acceptance:
        result.info("hybrid canonical overlay acceptance path does not require GLB morph target names")
    elif summary.target_count == 0:
        message = "old asset warning: GLB primitive has no morph targets"
        result.error(message) if strict else result.warn(message)
    elif summary.target_names is None:
        message = "GLB has morph targets but no extractable targetNames list"
        result.error(message) if strict else result.warn(message)
    elif len(summary.target_names) != summary.target_count:
        result.error(
            "targetNames length mismatch: "
            f"names={len(summary.target_names)}, targets={summary.target_count}"
        )
    else:
        result.info("targetNames=" + ",".join(summary.target_names))

    if canonical_acceptance:
        verify_acceptance_contract(result, path, rig, manifest, summary)
        return result

    if rig is None:
        verify_acceptance_contract(result, path, rig, manifest, summary)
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

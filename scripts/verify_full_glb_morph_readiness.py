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


BASE_IDENTIFIER_KEYS = (
    "nodeName",
    "meshName",
    "primitiveIndex",
    "vertexCount",
    "targetCount",
    "meshHash",
    "targetManifestHash",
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
        if buffer_index != 0:
            raise ValueError(f"external buffer unsupported for accessor: {accessor_index}")

        component_size = COMPONENT_SIZE.get(accessor.get("componentType"))
        component_count = TYPE_COMPONENTS.get(accessor.get("type"))
        if component_size is None or component_count is None:
            raise ValueError(f"unsupported accessor layout: {accessor_index}")

        element_size = component_size * component_count
        count = int(accessor["count"])
        view_offset = int(view.get("byteOffset", 0))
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


def sha256_json(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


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
        mesh_payload["indices"] = accessor_manifest(glb, ref.primitive["indices"])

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


def find_identifier_source(rig: dict[str, Any]) -> dict[str, Any] | None:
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
        f"vertexCount={summary.vertex_count} targetCount={summary.target_count}"
    )
    result.info(
        f"meshHash=sha256:{summary.mesh_hash} "
        f"targetManifestHash=sha256:{summary.target_manifest_hash}"
    )

    if summary.target_count == 0:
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

    if rig is None:
        return result

    if identifier_source is None:
        result.error(
            "mask.rig.json does not contain stable identifiers: "
            + ", ".join(BASE_IDENTIFIER_KEYS)
        )
    else:
        compare_field(result, identifier_source, "nodeName", summary.node_name)
        compare_field(result, identifier_source, "meshName", summary.mesh_name)
        compare_field(result, identifier_source, "primitiveIndex", summary.primitive_index)
        compare_field(result, identifier_source, "vertexCount", summary.vertex_count)
        compare_field(result, identifier_source, "targetCount", summary.target_count)
        compare_field(
            result,
            identifier_source,
            "meshHash",
            summary.mesh_hash,
            hash_field=True,
        )
        compare_field(
            result,
            identifier_source,
            "targetManifestHash",
            summary.target_manifest_hash,
            hash_field=True,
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

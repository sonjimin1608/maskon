#!/usr/bin/env python3
"""Write generated expression morph targets into a GLB and emit mask.rig.json."""
from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


OWNER_PREFIX = "maskon.generated."

COMPONENT_FLOAT = 5126
ARRAY_BUFFER = 34962
TYPE_COMPONENTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}
COMPONENT_SIZES = {
    5120: 1,
    5121: 1,
    5122: 2,
    5123: 2,
    5125: 4,
    5126: 4,
}


REQUIRED_CONTROLS = (
    "jawOpen",
    "mouthSmileLeft",
    "mouthSmileRight",
    "mouthFrownLeft",
    "mouthFrownRight",
    "mouthPucker",
    "eyeBlinkLeft",
    "eyeBlinkRight",
    "eyeWideLeft",
    "eyeWideRight",
)
OPTIONAL_BROW_CONTROLS = (
    "browInnerUp",
    "browDownLeft",
    "browDownRight",
)
ALL_GENERATED_CONTROLS = REQUIRED_CONTROLS + OPTIONAL_BROW_CONTROLS
PROTECTED_REGION_NAMES = (
    "protected",
    "silhouette",
    "decoration",
    "hair",
    "border",
)
MOVED_VERTEX_EPSILON = 1e-8


@dataclass
class WriterResult:
    source_glb: Path
    output_glb: Path
    output_rig_json: Path
    written: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    generated_targets: list[dict[str, Any]] = field(default_factory=list)
    morphStats: list[dict[str, Any]] = field(default_factory=list)
    protectedDelta: dict[str, Any] = field(default_factory=dict)
    movedVertices: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PrimitiveRef:
    node_index: int | None
    node_name: str
    mesh_index: int
    mesh_name: str
    primitive_index: int
    primitive: dict[str, Any]
    mesh: dict[str, Any]
    node_world: list[list[float]]
    inverse_node_world: tuple[list[list[float]], list[float]]


class _Glb:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.gltf, self.bin_chunk = self._load(path)

    @staticmethod
    def _load(path: Path) -> tuple[dict[str, Any], bytearray]:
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
            raise ValueError("GLB JSON chunk missing")
        text = json_chunk.decode("utf-8").rstrip("\x00").rstrip()
        gltf = json.loads(text)
        if not isinstance(gltf, dict):
            raise ValueError("GLB JSON root must be an object")
        return gltf, bytearray(bin_chunk)

    def primitive_refs(self) -> list[PrimitiveRef]:
        node_worlds = _node_world_matrices(self.gltf)
        node_for_mesh: dict[int, tuple[int, str, list[list[float]]]] = {}
        for node_index, node in enumerate(self.gltf.get("nodes", [])):
            mesh_index = node.get("mesh")
            if isinstance(mesh_index, int) and mesh_index not in node_for_mesh:
                node_for_mesh[mesh_index] = (
                    node_index,
                    str(node.get("name") or ""),
                    node_worlds.get(node_index, _identity4()),
                )

        refs: list[PrimitiveRef] = []
        for mesh_index, mesh in enumerate(self.gltf.get("meshes", [])):
            node_index, node_name, node_world = node_for_mesh.get(
                mesh_index,
                (None, "", _identity4()),
            )
            inverse = _inverse_affine(node_world)
            for primitive_index, primitive in enumerate(mesh.get("primitives", [])):
                refs.append(
                    PrimitiveRef(
                        node_index=node_index,
                        node_name=node_name,
                        mesh_index=mesh_index,
                        mesh_name=str(mesh.get("name") or ""),
                        primitive_index=primitive_index,
                        primitive=primitive,
                        mesh=mesh,
                        node_world=node_world,
                        inverse_node_world=inverse,
                    )
                )
        return refs

    def accessor_count(self, accessor_index: int) -> int:
        return int(self.gltf["accessors"][accessor_index]["count"])

    def accessor_bytes(self, accessor_index: int) -> bytes:
        accessor = self.gltf["accessors"][accessor_index]
        if "sparse" in accessor:
            raise ValueError(f"sparse accessor unsupported: {accessor_index}")

        view_index = accessor.get("bufferView")
        if view_index is None:
            return b""
        view = self.gltf["bufferViews"][view_index]
        if int(view.get("buffer", 0)) != 0:
            raise ValueError(f"external buffer unsupported: {accessor_index}")

        component_size = COMPONENT_SIZES.get(accessor.get("componentType"))
        component_count = TYPE_COMPONENTS.get(accessor.get("type"))
        if component_size is None or component_count is None:
            raise ValueError(f"unsupported accessor layout: {accessor_index}")

        element_size = component_size * component_count
        count = int(accessor["count"])
        start = (
            int(view.get("byteOffset", 0))
            + int(accessor.get("byteOffset", 0))
        )
        stride = int(view.get("byteStride", element_size))
        if stride == element_size:
            end = start + element_size * count
            return bytes(self.bin_chunk[start:end])

        out = bytearray()
        for i in range(count):
            element_start = start + stride * i
            out.extend(self.bin_chunk[element_start : element_start + element_size])
        return bytes(out)

    def read_vec3_accessor(self, accessor_index: int) -> list[tuple[float, float, float]]:
        accessor = self.gltf["accessors"][accessor_index]
        if accessor.get("componentType") != COMPONENT_FLOAT or accessor.get("type") != "VEC3":
            raise ValueError(f"POSITION accessor must be FLOAT VEC3: {accessor_index}")
        payload = self.accessor_bytes(accessor_index)
        count = int(accessor["count"])
        expected = count * 12
        if len(payload) < expected:
            raise ValueError(f"accessor payload too short: {accessor_index}")
        return [
            struct.unpack_from("<fff", payload, i * 12)
            for i in range(count)
        ]

    def append_vec3_accessor(
        self,
        values: list[tuple[float, float, float]],
        *,
        name: str,
    ) -> int:
        _pad_bytearray(self.bin_chunk, 4)
        byte_offset = len(self.bin_chunk)
        payload = bytearray()
        mins = [0.0, 0.0, 0.0]
        maxs = [0.0, 0.0, 0.0]
        if values:
            mins = [float(values[0][0]), float(values[0][1]), float(values[0][2])]
            maxs = list(mins)
        for value in values:
            x, y, z = float(value[0]), float(value[1]), float(value[2])
            mins[0] = min(mins[0], x)
            mins[1] = min(mins[1], y)
            mins[2] = min(mins[2], z)
            maxs[0] = max(maxs[0], x)
            maxs[1] = max(maxs[1], y)
            maxs[2] = max(maxs[2], z)
            payload.extend(struct.pack("<fff", x, y, z))
        self.bin_chunk.extend(payload)

        buffer_views = self.gltf.setdefault("bufferViews", [])
        accessors = self.gltf.setdefault("accessors", [])
        view_index = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": byte_offset,
                "byteLength": len(payload),
                "target": ARRAY_BUFFER,
            }
        )
        accessor_index = len(accessors)
        accessors.append(
            {
                "bufferView": view_index,
                "byteOffset": 0,
                "componentType": COMPONENT_FLOAT,
                "count": len(values),
                "type": "VEC3",
                "name": name,
                "min": mins,
                "max": maxs,
            }
        )
        self.gltf.setdefault("buffers", [{"byteLength": 0}])
        self.gltf["buffers"][0]["byteLength"] = len(self.bin_chunk)
        return accessor_index

    def to_bytes(self) -> bytes:
        self.gltf.setdefault("asset", {}).setdefault("version", "2.0")
        self.gltf.setdefault("buffers", [{"byteLength": 0}])
        self.gltf["buffers"][0]["byteLength"] = len(self.bin_chunk)

        json_payload = json.dumps(
            self.gltf,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        json_payload += b" " * ((4 - len(json_payload) % 4) % 4)
        bin_payload = bytes(self.bin_chunk)
        bin_payload += b"\x00" * ((4 - len(bin_payload) % 4) % 4)

        chunks = [
            struct.pack("<I4s", len(json_payload), b"JSON") + json_payload,
        ]
        if bin_payload:
            chunks.append(struct.pack("<I4s", len(bin_payload), b"BIN\x00") + bin_payload)
        total_length = 12 + sum(len(chunk) for chunk in chunks)
        return b"glTF" + struct.pack("<II", 2, total_length) + b"".join(chunks)


def write_rigged_glb(
    source_glb: Path,
    regions: dict,
    output_glb: Path,
    output_rig_json: Path,
    strict: bool,
) -> WriterResult:
    """Write generated morph targets and a stable mask.rig.json sidecar.

    The writer treats existing `maskon.generated.*` targets and targets listed in
    prior writer metadata as owned. Other existing targets are preserved.
    """
    result = WriterResult(
        source_glb=Path(source_glb),
        output_glb=Path(output_glb),
        output_rig_json=Path(output_rig_json),
    )

    try:
        glb = _Glb(result.source_glb)
        refs = glb.primitive_refs()
        if not refs:
            raise ValueError("GLB contains no mesh primitives")

        rig_primitives: list[dict[str, Any]] = []
        for ref in refs:
            primitive_record = _write_primitive_targets(
                glb=glb,
                ref=ref,
                regions=regions,
                strict=strict,
                warnings=result.warnings,
            )
            rig_primitives.append(primitive_record)
            result.generated_targets.extend(primitive_record["morphTargets"])
            result.morphStats.extend(primitive_record["morphStats"])

        for ref, primitive_record in zip(refs, rig_primitives):
            primitive_record["meshHash"] = f"sha256:{_mesh_hash(glb, ref)}"
            primitive_record["targetManifestHash"] = (
                f"sha256:{_target_manifest_hash(glb, ref)}"
            )

        result.protectedDelta = _aggregate_protected_delta(result.morphStats)
        result.movedVertices = _aggregate_moved_vertices(result.morphStats)
        rig_json = _build_rig_json(
            rig_primitives,
            morph_stats=result.morphStats,
            protected_delta=result.protectedDelta,
            moved_vertices=result.movedVertices,
        )
        glb_bytes = glb.to_bytes()
    except Exception as exc:  # noqa: BLE001 - public API returns errors.
        result.errors.append(str(exc))
        return result

    try:
        _write_text_atomic(result.output_rig_json, json.dumps(rig_json, indent=2) + "\n")
        _write_bytes_atomic(result.output_glb, glb_bytes)
    except Exception as exc:  # noqa: BLE001 - public API returns errors.
        result.errors.append(str(exc))
        return result

    result.written = True
    return result


def _write_primitive_targets(
    *,
    glb: _Glb,
    ref: PrimitiveRef,
    regions: dict,
    strict: bool,
    warnings: list[str],
) -> dict[str, Any]:
    attributes = ref.primitive.get("attributes", {})
    position_accessor = attributes.get("POSITION")
    if not isinstance(position_accessor, int):
        raise ValueError(
            f"mesh {ref.mesh_index} primitive {ref.primitive_index} has no POSITION accessor"
        )

    base_positions = glb.read_vec3_accessor(position_accessor)
    vertex_count = len(base_positions)
    existing_targets = ref.primitive.get("targets", [])
    if existing_targets is None:
        existing_targets = []
    if not isinstance(existing_targets, list):
        raise ValueError(
            f"mesh {ref.mesh_index} primitive {ref.primitive_index} targets must be a list"
        )

    target_names = _target_names_for(ref, len(existing_targets))
    owned_names = _writer_owned_names(ref, target_names)
    generated_names = set(ALL_GENERATED_CONTROLS)
    conflict_names = [
        name
        for name in target_names
        if name in generated_names and name not in owned_names
    ]
    if conflict_names:
        raise ValueError(
            "existing non-writer morph target conflicts with generated control name: "
            + ", ".join(conflict_names)
        )

    kept_targets: list[dict[str, Any]] = []
    kept_names: list[str] = []
    for index, target in enumerate(existing_targets):
        name = target_names[index] if index < len(target_names) else f"target_{index}"
        if name in owned_names:
            continue
        kept_targets.append(target)
        kept_names.append(name)

    controls = _controls_to_generate(regions, strict)
    protected_vertices = _protected_vertex_set(regions, vertex_count)
    if not protected_vertices:
        warnings.append(
            f"mesh {ref.mesh_index} primitive {ref.primitive_index}: "
            "no protected/silhouette/decoration/hair/border vertices found; "
            "protected delta stats use an empty protected set"
        )
    generated_records: list[dict[str, Any]] = []
    morph_stats: list[dict[str, Any]] = []
    for control_name in controls:
        deltas = _local_deltas_for_control(
            control_name=control_name,
            base_positions=base_positions,
            ref=ref,
            regions=regions,
            strict=strict,
            warnings=warnings,
        )
        if len(deltas) != vertex_count:
            raise ValueError(
                f"{control_name} delta count mismatch: {len(deltas)} != {vertex_count}"
            )
        stats = _morph_delta_stats(
            control_name=control_name,
            deltas=deltas,
            protected_vertices=protected_vertices,
            vertex_count=vertex_count,
            mesh_index=ref.mesh_index,
            primitive_index=ref.primitive_index,
        )
        accessor_index = glb.append_vec3_accessor(
            deltas,
            name=f"{OWNER_PREFIX}{control_name}.POSITION",
        )
        target_index = len(kept_targets)
        kept_targets.append({"POSITION": accessor_index})
        kept_names.append(control_name)
        generated_records.append(
            {
                "controlName": control_name,
                "morphTargetName": control_name,
                "ownerName": f"{OWNER_PREFIX}{control_name}",
                "ownerPrefix": OWNER_PREFIX,
                "targetIndex": target_index,
                "required": control_name in REQUIRED_CONTROLS,
                "vertexCount": vertex_count,
                "stats": stats,
            }
        )
        morph_stats.append(stats)

    ref.primitive["targets"] = kept_targets
    extras = ref.primitive.setdefault("extras", {})
    if not isinstance(extras, dict):
        extras = {}
        ref.primitive["extras"] = extras
    extras["targetNames"] = kept_names
    extras["maskonGeneratedMorphTargets"] = [
        record["morphTargetName"] for record in generated_records
    ]
    extras["maskonGeneratedOwnerPrefix"] = OWNER_PREFIX

    mesh_extras = ref.mesh.setdefault("extras", {})
    if isinstance(mesh_extras, dict):
        mesh_extras["targetNames"] = kept_names

    return {
        "nodeName": ref.node_name,
        "meshName": ref.mesh_name,
        "meshIndex": ref.mesh_index,
        "primitiveIndex": ref.primitive_index,
        "vertexCount": vertex_count,
        "targetCount": len(kept_targets),
        "morphTargets": generated_records,
        "morphStats": morph_stats,
        "preservedMorphTargetNames": kept_names[: len(kept_names) - len(generated_records)],
    }


def _controls_to_generate(regions: dict, strict: bool) -> tuple[str, ...]:
    controls = list(REQUIRED_CONTROLS)
    explicit_names = _explicit_control_names(regions)
    semantic_names = _semantic_region_names(regions)
    should_include_brows = strict or any(
        "brow" in name.lower() or "forehead" in name.lower()
        for name in explicit_names | semantic_names
    )
    if should_include_brows:
        controls.extend(OPTIONAL_BROW_CONTROLS)
    return tuple(controls)


def _local_deltas_for_control(
    *,
    control_name: str,
    base_positions: list[tuple[float, float, float]],
    ref: PrimitiveRef,
    regions: dict,
    strict: bool,
    warnings: list[str],
) -> list[tuple[float, float, float]]:
    explicit = _find_explicit_world_deltas(regions, control_name, len(base_positions))
    if explicit is None:
        explicit = _generate_world_deltas_from_semantics(
            regions,
            control_name,
            base_positions,
        )
        if explicit is None:
            message = (
                f"{control_name}: no explicit delta or semantic region source; "
                "emitting dense zero morph"
            )
            if strict and control_name in REQUIRED_CONTROLS:
                raise ValueError(message)
            warnings.append(message)
            explicit = [(0.0, 0.0, 0.0) for _ in base_positions]

    local_deltas: list[tuple[float, float, float]] = []
    inv3, inv_t = ref.inverse_node_world
    for base_local, delta_world in zip(base_positions, explicit):
        base_world = _transform_point(ref.node_world, base_local)
        target_world = _add3(base_world, delta_world)
        target_local = _transform_point_inverse(inv3, inv_t, target_world)
        local_deltas.append(_sub3(target_local, base_local))
    return local_deltas


def _find_explicit_world_deltas(
    regions: dict,
    control_name: str,
    vertex_count: int,
) -> list[tuple[float, float, float]] | None:
    candidates: list[Any] = []
    for key in (
        "morphDeltas",
        "morph_deltas",
        "controlDeltas",
        "control_deltas",
        "targets",
        "controls",
    ):
        container = regions.get(key) if isinstance(regions, dict) else None
        if isinstance(container, dict) and control_name in container:
            candidates.append(container[control_name])
    if isinstance(regions, dict) and control_name in regions:
        candidates.append(regions[control_name])

    owner_name = f"{OWNER_PREFIX}{control_name}"
    for key in ("morphDeltas", "targets", "controls"):
        container = regions.get(key) if isinstance(regions, dict) else None
        if isinstance(container, dict) and owner_name in container:
            candidates.append(container[owner_name])

    for candidate in candidates:
        parsed = _parse_delta_payload(candidate, vertex_count)
        if parsed is not None:
            return parsed
    return None


def _parse_delta_payload(
    payload: Any,
    vertex_count: int,
) -> list[tuple[float, float, float]] | None:
    if isinstance(payload, dict):
        for key in ("worldDeltas", "world_deltas", "deltaWorld", "deltas", "delta"):
            if key in payload:
                parsed = _parse_delta_payload(payload[key], vertex_count)
                if parsed is not None:
                    return parsed

        sparse = [(0.0, 0.0, 0.0) for _ in range(vertex_count)]
        found = False
        for key, value in payload.items():
            index = _parse_index(key)
            if index is None:
                continue
            vec = _as_vec3(value)
            if vec is None:
                continue
            if 0 <= index < vertex_count:
                sparse[index] = vec
                found = True
        return sparse if found else None

    if isinstance(payload, list):
        if len(payload) == vertex_count and all(_as_vec3(item) is not None for item in payload):
            return [_as_vec3(item) or (0.0, 0.0, 0.0) for item in payload]

        sparse = [(0.0, 0.0, 0.0) for _ in range(vertex_count)]
        found = False
        for item in payload:
            if not isinstance(item, dict):
                continue
            index = item.get("vertexIndex", item.get("vertex", item.get("index")))
            if not isinstance(index, int):
                continue
            vec = None
            for key in ("worldDelta", "world_delta", "delta", "value"):
                vec = _as_vec3(item.get(key))
                if vec is not None:
                    break
            if vec is not None and 0 <= index < vertex_count:
                sparse[index] = vec
                found = True
        return sparse if found else None

    return None


def _generate_world_deltas_from_semantics(
    regions: dict,
    control_name: str,
    base_positions: list[tuple[float, float, float]],
) -> list[tuple[float, float, float]] | None:
    semantic_weights = _semantic_weights(regions, len(base_positions))
    if not semantic_weights:
        return None

    frame = _face_frame(regions)
    scale = frame["scale"]
    out = [(0.0, 0.0, 0.0) for _ in base_positions]
    for region_name, direction, amount in _control_region_rules(control_name):
        weights = semantic_weights.get(region_name)
        if not weights:
            continue
        world_vector = _scale3(_frame_vector(frame, direction), amount * scale)
        for index, weight in weights.items():
            if 0 <= index < len(out):
                out[index] = _add3(out[index], _scale3(world_vector, weight))
    return out


def _control_region_rules(control_name: str) -> list[tuple[str, str, float]]:
    rules = {
        "jawOpen": [
            ("jaw", "down", 0.060),
            ("chin", "down", 0.052),
            ("lowerLip", "down", 0.045),
            ("mouth", "down", 0.026),
            ("upperLip", "up", 0.012),
        ],
        "mouthSmileLeft": [
            ("mouthCornerLeft", "left_up", 0.040),
            ("cheekLeft", "left_up", 0.018),
            ("mouthLeft", "left_up", 0.024),
        ],
        "mouthSmileRight": [
            ("mouthCornerRight", "right_up", 0.040),
            ("cheekRight", "right_up", 0.018),
            ("mouthRight", "right_up", 0.024),
        ],
        "mouthFrownLeft": [
            ("mouthCornerLeft", "left_down", 0.034),
            ("mouthLeft", "left_down", 0.018),
            ("upperLip", "left_down", 0.010),
            ("lowerLip", "left_down", 0.014),
            ("mouth", "left_down", 0.008),
        ],
        "mouthFrownRight": [
            ("mouthCornerRight", "right_down", 0.034),
            ("mouthRight", "right_down", 0.018),
            ("upperLip", "right_down", 0.010),
            ("lowerLip", "right_down", 0.014),
            ("mouth", "right_down", 0.008),
        ],
        "mouthPucker": [
            ("upperLip", "forward", 0.030),
            ("lowerLip", "forward", 0.030),
            ("mouth", "forward", 0.020),
            ("mouthCornerLeft", "right", 0.012),
            ("mouthCornerRight", "left", 0.012),
        ],
        "eyeBlinkLeft": [
            ("upperEyelidLeft", "down", 0.024),
            ("lowerEyelidLeft", "up", 0.014),
            ("eyeLeft", "down", 0.008),
        ],
        "eyeBlinkRight": [
            ("upperEyelidRight", "down", 0.024),
            ("lowerEyelidRight", "up", 0.014),
            ("eyeRight", "down", 0.008),
        ],
        "eyeWideLeft": [
            ("upperEyelidLeft", "up", 0.020),
            ("lowerEyelidLeft", "down", 0.012),
            ("eyeLeft", "up", 0.006),
        ],
        "eyeWideRight": [
            ("upperEyelidRight", "up", 0.020),
            ("lowerEyelidRight", "down", 0.012),
            ("eyeRight", "up", 0.006),
        ],
        "browInnerUp": [
            ("browInner", "up", 0.024),
            ("browLeft", "up", 0.010),
            ("browRight", "up", 0.010),
        ],
        "browDownLeft": [
            ("browLeft", "down", 0.022),
            ("browInnerLeft", "down", 0.016),
        ],
        "browDownRight": [
            ("browRight", "down", 0.022),
            ("browInnerRight", "down", 0.016),
        ],
    }
    return rules.get(control_name, [])


def _semantic_weights(regions: dict, vertex_count: int) -> dict[str, dict[int, float]]:
    containers: list[Any] = []
    for key in ("semanticRegions", "semantic_regions", "regions"):
        if isinstance(regions, dict) and key in regions:
            containers.append(regions[key])
    if isinstance(regions, dict):
        containers.append(regions)

    merged: dict[str, dict[int, float]] = {}
    for container in containers:
        if isinstance(container, dict):
            iterable = container.items()
        elif isinstance(container, list):
            iterable = ((None, item) for item in container)
        else:
            continue

        for raw_name, payload in iterable:
            name = _canonical_region_name(raw_name, payload)
            if name is None:
                continue
            weights = _parse_region_weights(payload, vertex_count)
            if not weights:
                continue
            for alias in _region_weight_names(name):
                merged.setdefault(alias, {}).update(weights)
    return merged


def _canonical_region_name(raw_name: Any, payload: Any) -> str | None:
    name = raw_name if isinstance(raw_name, str) else None
    if isinstance(payload, dict):
        for key in ("name", "region", "id", "key", "semantic"):
            if isinstance(payload.get(key), str):
                name = payload[key]
                break
    if not name:
        return None

    aliases = {
        "lips": "mouth",
        "mouth_center": "mouth",
        "mouthUpper": "mouthUpper",
        "mouth_upper": "mouthUpper",
        "upper_mouth": "mouthUpper",
        "mouthLower": "mouthLower",
        "mouth_lower": "mouthLower",
        "lower_mouth": "mouthLower",
        "upper_lip": "upperLip",
        "lower_lip": "lowerLip",
        "mouth_left": "mouthLeft",
        "mouth_right": "mouthRight",
        "left_mouth": "mouthLeft",
        "right_mouth": "mouthRight",
        "mouth_corner_left": "mouthCornerLeft",
        "mouth_corner_right": "mouthCornerRight",
        "left_mouth_corner": "mouthCornerLeft",
        "right_mouth_corner": "mouthCornerRight",
        "left_cheek": "cheekLeft",
        "right_cheek": "cheekRight",
        "left_eye": "eyeLeft",
        "right_eye": "eyeRight",
        "upper_eyelid_left": "upperEyelidLeft",
        "upper_eyelid_right": "upperEyelidRight",
        "lower_eyelid_left": "lowerEyelidLeft",
        "lower_eyelid_right": "lowerEyelidRight",
        "left_brow": "browLeft",
        "right_brow": "browRight",
        "inner_brow": "browInner",
        "brow_inner": "browInner",
        "brow_inner_left": "browInnerLeft",
        "brow_inner_right": "browInnerRight",
    }
    return aliases.get(name, name)


def _region_weight_names(name: str) -> tuple[str, ...]:
    aliases = {
        "mouthUpper": ("mouthUpper", "upperLip", "mouth", "mouthLeft", "mouthRight"),
        "mouthLower": ("mouthLower", "lowerLip", "mouth", "mouthLeft", "mouthRight"),
    }
    return aliases.get(name, (name,))


def _parse_region_weights(payload: Any, vertex_count: int) -> dict[int, float]:
    if isinstance(payload, dict):
        for key in ("weights", "vertices", "indices", "vertexIndices", "vertex_indices"):
            if key in payload:
                parsed = _parse_region_weights(payload[key], vertex_count)
                if parsed:
                    return parsed

        weights: dict[int, float] = {}
        for key, value in payload.items():
            index = _parse_index(key)
            if index is None:
                continue
            weight = _as_weight(value)
            if weight is not None and 0 <= index < vertex_count:
                weights[index] = weight
        return weights

    if isinstance(payload, list):
        weights: dict[int, float] = {}
        for item in payload:
            if isinstance(item, int):
                if 0 <= item < vertex_count:
                    weights[item] = 1.0
            elif isinstance(item, dict):
                index = item.get("vertexIndex", item.get("vertex", item.get("index")))
                if not isinstance(index, int):
                    continue
                weight = _as_weight(item.get("weight", item.get("value", 1.0)))
                if weight is not None and 0 <= index < vertex_count:
                    weights[index] = weight
        return weights

    return {}


def _protected_vertex_set(regions: dict, vertex_count: int) -> set[int]:
    weights = _semantic_weights(regions, vertex_count)
    protected: set[int] = set()
    for name in PROTECTED_REGION_NAMES:
        protected.update(weights.get(name, {}).keys())
    return protected


def _morph_delta_stats(
    *,
    control_name: str,
    deltas: list[tuple[float, float, float]],
    protected_vertices: set[int],
    vertex_count: int,
    mesh_index: int,
    primitive_index: int,
) -> dict[str, Any]:
    magnitudes = [_vec3_length(delta) for delta in deltas]
    protected_magnitudes = [
        magnitudes[index]
        for index in sorted(protected_vertices)
        if 0 <= index < len(magnitudes)
    ]
    moved_count = sum(1 for value in magnitudes if value > MOVED_VERTEX_EPSILON)
    moved_stats = {
        "count": moved_count,
        "vertexCount": vertex_count,
        "ratio": (moved_count / vertex_count) if vertex_count else 0.0,
        "epsilon": MOVED_VERTEX_EPSILON,
    }
    protected_stats = _numeric_stats(protected_magnitudes)
    protected_stats["vertexCount"] = len(protected_magnitudes)

    return {
        "controlName": control_name,
        "meshIndex": mesh_index,
        "primitiveIndex": primitive_index,
        "vertexCount": vertex_count,
        "count": moved_count,
        "ratio": moved_stats["ratio"],
        "delta": _numeric_stats(magnitudes),
        "movedVertices": moved_count,
        "movedVertexStats": moved_stats,
        "protectedVertexCount": len(protected_magnitudes),
        "protectedDelta": protected_stats,
        "protectedDeltaStats": protected_stats,
    }


def _aggregate_protected_delta(morph_stats: list[dict[str, Any]]) -> dict[str, Any]:
    by_control: dict[str, Any] = {}
    total_count = 0
    weighted_mean_sum = 0.0
    max_delta = 0.0
    p95_delta = 0.0
    for stats in morph_stats:
        control_name = str(stats.get("controlName", ""))
        protected = stats.get("protectedDeltaStats")
        if not isinstance(protected, dict):
            protected = stats.get("protectedDelta") if isinstance(stats.get("protectedDelta"), dict) else {}
        by_control[control_name] = protected
        count = int(protected.get("count", 0)) if isinstance(protected.get("count"), int) else 0
        mean = float(protected.get("mean", 0.0)) if isinstance(protected.get("mean"), (int, float)) else 0.0
        max_delta = max(max_delta, float(protected.get("max", 0.0)) if isinstance(protected.get("max"), (int, float)) else 0.0)
        p95_delta = max(p95_delta, float(protected.get("p95", 0.0)) if isinstance(protected.get("p95"), (int, float)) else 0.0)
        total_count += count
        weighted_mean_sum += mean * count
    return {
        "count": total_count,
        "max": max_delta,
        "p95": p95_delta,
        "mean": (weighted_mean_sum / total_count) if total_count else 0.0,
        "byControl": by_control,
    }


def _aggregate_moved_vertices(morph_stats: list[dict[str, Any]]) -> dict[str, Any]:
    by_control: dict[str, Any] = {}
    morphs: list[dict[str, Any]] = []
    total_moved = 0
    max_moved = 0
    for stats in morph_stats:
        control_name = str(stats.get("controlName", ""))
        moved = stats.get("movedVertexStats")
        if not isinstance(moved, dict):
            moved = {
                "count": stats.get("movedVertices", 0),
                "vertexCount": stats.get("vertexCount", 0),
                "ratio": 0.0,
            }
        by_control[control_name] = moved
        morph_entry = {
            "controlName": control_name,
            "count": moved.get("count", 0),
            "vertexCount": moved.get("vertexCount", 0),
            "ratio": moved.get("ratio", 0.0),
        }
        morphs.append(morph_entry)
        count = int(moved.get("count", 0)) if isinstance(moved.get("count"), int) else 0
        total_moved += count
        max_moved = max(max_moved, count)
    aggregate = {
        "total": total_moved,
        "max": max_moved,
        "morphs": morphs,
        "byControl": by_control,
    }
    for item in morphs:
        control_name = item["controlName"]
        if control_name:
            aggregate[control_name] = {
                "count": item["count"],
                "vertexCount": item["vertexCount"],
                "ratio": item["ratio"],
            }
    return aggregate


def _numeric_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "max": 0.0, "p95": 0.0, "mean": 0.0}
    sorted_values = sorted(float(value) for value in values)
    return {
        "count": len(sorted_values),
        "max": sorted_values[-1],
        "p95": _percentile(sorted_values, 0.95),
        "mean": sum(sorted_values) / len(sorted_values),
    }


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


def _vec3_length(value: tuple[float, float, float]) -> float:
    return math.sqrt(value[0] * value[0] + value[1] * value[1] + value[2] * value[2])


def _face_frame(regions: dict) -> dict[str, Any]:
    payload = regions.get("faceFrame", regions.get("face_frame", {})) if isinstance(regions, dict) else {}
    if not isinstance(payload, dict):
        payload = {}
    right = _first_vec(payload, ("right", "xAxis", "x_axis"), (1.0, 0.0, 0.0))
    up = _first_vec(payload, ("up", "yAxis", "y_axis"), (0.0, 1.0, 0.0))
    forward = _first_vec(payload, ("forward", "zAxis", "z_axis"), (0.0, 0.0, 1.0))
    scale = payload.get("scale", payload.get("faceScale", payload.get("face_scale", 1.0)))
    if not isinstance(scale, (int, float)) or scale <= 0:
        scale = 1.0
    return {
        "right": _normalize3(right),
        "up": _normalize3(up),
        "forward": _normalize3(forward),
        "scale": float(scale),
    }


def _frame_vector(frame: dict[str, Any], direction: str) -> tuple[float, float, float]:
    right = frame["right"]
    up = frame["up"]
    forward = frame["forward"]
    vectors = {
        "right": right,
        "left": _scale3(right, -1.0),
        "up": up,
        "down": _scale3(up, -1.0),
        "forward": forward,
        "left_up": _normalize3(_add3(_scale3(right, -1.0), up)),
        "right_up": _normalize3(_add3(right, up)),
        "left_down": _normalize3(_add3(_scale3(right, -1.0), _scale3(up, -1.0))),
        "right_down": _normalize3(_add3(right, _scale3(up, -1.0))),
    }
    return vectors[direction]


def _target_names_for(ref: PrimitiveRef, target_count: int) -> list[str]:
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
            names = list(candidate)
            if len(names) < target_count:
                names.extend(f"target_{i}" for i in range(len(names), target_count))
            return names[:target_count]
    return [f"target_{i}" for i in range(target_count)]


def _writer_owned_names(ref: PrimitiveRef, target_names: list[str]) -> set[str]:
    owned = {name for name in target_names if name.startswith(OWNER_PREFIX)}
    extras = ref.primitive.get("extras")
    if isinstance(extras, dict):
        generated = extras.get("maskonGeneratedMorphTargets")
        if isinstance(generated, list):
            owned.update(name for name in generated if isinstance(name, str))
    mesh_extras = ref.mesh.get("extras")
    if isinstance(mesh_extras, dict):
        generated = mesh_extras.get("maskonGeneratedMorphTargets")
        if isinstance(generated, list):
            owned.update(name for name in generated if isinstance(name, str))
    return owned


def _build_rig_json(
    primitives: list[dict[str, Any]],
    *,
    morph_stats: list[dict[str, Any]],
    protected_delta: dict[str, Any],
    moved_vertices: dict[str, Any],
) -> dict[str, Any]:
    first = primitives[0] if primitives else {}
    return {
        "schemaVersion": 1,
        "generatedBy": "scripts/auto_rig_glb_writer.py",
        "ownerPrefix": OWNER_PREFIX,
        "nodeName": first.get("nodeName", ""),
        "meshName": first.get("meshName", ""),
        "meshIndex": first.get("meshIndex", 0),
        "primitiveIndex": first.get("primitiveIndex", 0),
        "vertexCount": first.get("vertexCount", 0),
        "targetCount": first.get("targetCount", 0),
        "meshHash": first.get("meshHash", ""),
        "targetManifestHash": first.get("targetManifestHash", ""),
        "morphTargetNames": [
            target["morphTargetName"]
            for primitive in primitives
            for target in primitive.get("morphTargets", [])
        ],
        "morphStats": morph_stats,
        "protectedDelta": protected_delta,
        "protectedDeltaStats": protected_delta,
        "movedVertices": moved_vertices,
        "movedVertexStats": moved_vertices,
        "morphDeltaLimitPolicy": {
            "default": {"maxDelta": 0.05},
            "silhouette": {"maxDelta": 0.0},
            "decoration": {"maxDelta": 0.0},
            "hair": {"maxDelta": 0.0},
            "border": {"maxDelta": 0.0},
        },
        "bindCalibration": {
            "status": "placeholder",
            "neutralFrame": None,
            "notes": "Runtime bind calibration is intentionally not encoded as an entity id.",
        },
        "primitives": primitives,
    }


def _mesh_hash(glb: _Glb, ref: PrimitiveRef) -> str:
    attributes = ref.primitive.get("attributes", {})
    payload: dict[str, Any] = {
        "attributes": {},
        "indices": None,
        "mode": ref.primitive.get("mode", 4),
    }
    for name in sorted(attributes):
        accessor_index = attributes[name]
        if isinstance(accessor_index, int):
            payload["attributes"][name] = _accessor_manifest(glb, accessor_index)
    if isinstance(ref.primitive.get("indices"), int):
        payload["indices"] = _accessor_manifest(glb, ref.primitive["indices"])
    return _sha256_json(payload)


def _target_manifest_hash(glb: _Glb, ref: PrimitiveRef) -> str:
    targets = ref.primitive.get("targets", [])
    target_names = _target_names_for(ref, len(targets))
    manifest = []
    for index, target in enumerate(targets):
        if not isinstance(target, dict):
            continue
        target_payload = {
            "attributes": {},
            "name": target_names[index] if index < len(target_names) else None,
        }
        for name in sorted(target):
            accessor_index = target[name]
            if isinstance(accessor_index, int):
                target_payload["attributes"][name] = _accessor_manifest(glb, accessor_index)
        manifest.append(target_payload)
    return _sha256_json(manifest)


def _accessor_manifest(glb: _Glb, accessor_index: int) -> dict[str, Any]:
    accessor = glb.gltf["accessors"][accessor_index]
    return {
        "componentType": accessor.get("componentType"),
        "count": accessor.get("count"),
        "digest": hashlib.sha256(glb.accessor_bytes(accessor_index)).hexdigest(),
        "normalized": bool(accessor.get("normalized", False)),
        "type": accessor.get("type"),
    }


def _sha256_json(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _node_world_matrices(gltf: dict[str, Any]) -> dict[int, list[list[float]]]:
    nodes = gltf.get("nodes", [])
    child_to_parent: dict[int, int] = {}
    for parent_index, node in enumerate(nodes):
        for child in node.get("children", []) if isinstance(node, dict) else []:
            if isinstance(child, int):
                child_to_parent[child] = parent_index

    cache: dict[int, list[list[float]]] = {}

    def world(index: int) -> list[list[float]]:
        if index in cache:
            return cache[index]
        node = nodes[index] if 0 <= index < len(nodes) else {}
        local = _node_local_matrix(node if isinstance(node, dict) else {})
        parent = child_to_parent.get(index)
        cache[index] = _mat4_mul(world(parent), local) if parent is not None else local
        return cache[index]

    for index in range(len(nodes)):
        world(index)
    return cache


def _node_local_matrix(node: dict[str, Any]) -> list[list[float]]:
    if isinstance(node.get("matrix"), list) and len(node["matrix"]) == 16:
        values = [float(value) for value in node["matrix"]]
        return [[values[col * 4 + row] for col in range(4)] for row in range(4)]

    translation = _as_vec3(node.get("translation")) or (0.0, 0.0, 0.0)
    rotation = node.get("rotation") if isinstance(node.get("rotation"), list) else None
    scale = _as_vec3(node.get("scale")) or (1.0, 1.0, 1.0)
    matrix = _translation4(translation)
    matrix = _mat4_mul(matrix, _quat_to_mat4(rotation or [0.0, 0.0, 0.0, 1.0]))
    matrix = _mat4_mul(matrix, _scale4(scale))
    return matrix


def _identity4() -> list[list[float]]:
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _translation4(value: tuple[float, float, float]) -> list[list[float]]:
    out = _identity4()
    out[0][3], out[1][3], out[2][3] = value
    return out


def _scale4(value: tuple[float, float, float]) -> list[list[float]]:
    out = _identity4()
    out[0][0], out[1][1], out[2][2] = value
    return out


def _quat_to_mat4(value: list[Any]) -> list[list[float]]:
    x, y, z, w = [float(item) for item in value[:4]]
    length = math.sqrt(x * x + y * y + z * z + w * w)
    if length == 0:
        return _identity4()
    x, y, z, w = x / length, y / length, z / length, w / length
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return [
        [1 - 2 * (yy + zz), 2 * (xy - wz), 2 * (xz + wy), 0.0],
        [2 * (xy + wz), 1 - 2 * (xx + zz), 2 * (yz - wx), 0.0],
        [2 * (xz - wy), 2 * (yz + wx), 1 - 2 * (xx + yy), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _mat4_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [
        [sum(a[row][k] * b[k][col] for k in range(4)) for col in range(4)]
        for row in range(4)
    ]


def _inverse_affine(
    matrix: list[list[float]],
) -> tuple[list[list[float]], list[float]]:
    a = [row[:3] for row in matrix[:3]]
    t = [matrix[0][3], matrix[1][3], matrix[2][3]]
    det = (
        a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
        - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
        + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0])
    )
    if abs(det) < 1e-12:
        raise ValueError("node world transform is not invertible")
    inv_det = 1.0 / det
    inv = [
        [
            (a[1][1] * a[2][2] - a[1][2] * a[2][1]) * inv_det,
            (a[0][2] * a[2][1] - a[0][1] * a[2][2]) * inv_det,
            (a[0][1] * a[1][2] - a[0][2] * a[1][1]) * inv_det,
        ],
        [
            (a[1][2] * a[2][0] - a[1][0] * a[2][2]) * inv_det,
            (a[0][0] * a[2][2] - a[0][2] * a[2][0]) * inv_det,
            (a[0][2] * a[1][0] - a[0][0] * a[1][2]) * inv_det,
        ],
        [
            (a[1][0] * a[2][1] - a[1][1] * a[2][0]) * inv_det,
            (a[0][1] * a[2][0] - a[0][0] * a[2][1]) * inv_det,
            (a[0][0] * a[1][1] - a[0][1] * a[1][0]) * inv_det,
        ],
    ]
    return inv, t


def _transform_point(
    matrix: list[list[float]],
    point: tuple[float, float, float],
) -> tuple[float, float, float]:
    x, y, z = point
    return (
        matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z + matrix[0][3],
        matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z + matrix[1][3],
        matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z + matrix[2][3],
    )


def _transform_point_inverse(
    inv3: list[list[float]],
    translation: list[float],
    point: tuple[float, float, float],
) -> tuple[float, float, float]:
    shifted = (
        point[0] - translation[0],
        point[1] - translation[1],
        point[2] - translation[2],
    )
    return (
        inv3[0][0] * shifted[0] + inv3[0][1] * shifted[1] + inv3[0][2] * shifted[2],
        inv3[1][0] * shifted[0] + inv3[1][1] * shifted[1] + inv3[1][2] * shifted[2],
        inv3[2][0] * shifted[0] + inv3[2][1] * shifted[1] + inv3[2][2] * shifted[2],
    )


def _add3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale3(
    value: tuple[float, float, float],
    scale: float,
) -> tuple[float, float, float]:
    return (value[0] * scale, value[1] * scale, value[2] * scale)


def _normalize3(value: tuple[float, float, float]) -> tuple[float, float, float]:
    length = math.sqrt(value[0] * value[0] + value[1] * value[1] + value[2] * value[2])
    if length <= 1e-12:
        return (0.0, 0.0, 0.0)
    return (value[0] / length, value[1] / length, value[2] / length)


def _as_vec3(value: Any) -> tuple[float, float, float] | None:
    if (
        isinstance(value, (list, tuple))
        and len(value) >= 3
        and all(isinstance(item, (int, float)) for item in value[:3])
    ):
        return (float(value[0]), float(value[1]), float(value[2]))
    if isinstance(value, dict):
        keys = ("x", "y", "z")
        if all(isinstance(value.get(key), (int, float)) for key in keys):
            return (float(value["x"]), float(value["y"]), float(value["z"]))
    return None


def _first_vec(
    payload: dict[str, Any],
    keys: tuple[str, ...],
    fallback: tuple[float, float, float],
) -> tuple[float, float, float]:
    for key in keys:
        value = _as_vec3(payload.get(key))
        if value is not None:
            return value
    return fallback


def _parse_index(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _as_weight(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        for key in ("weight", "value", "w"):
            if isinstance(value.get(key), (int, float)):
                return float(value[key])
    return None


def _explicit_control_names(regions: dict) -> set[str]:
    names: set[str] = set()
    if not isinstance(regions, dict):
        return names
    for key in ("morphDeltas", "morph_deltas", "controlDeltas", "targets", "controls"):
        container = regions.get(key)
        if isinstance(container, dict):
            names.update(str(name).replace(OWNER_PREFIX, "") for name in container)
    return names


def _semantic_region_names(regions: dict) -> set[str]:
    names: set[str] = set()
    if not isinstance(regions, dict):
        return names
    for key in ("semanticRegions", "semantic_regions", "regions"):
        container = regions.get(key)
        if isinstance(container, dict):
            names.update(str(name) for name in container)
        elif isinstance(container, list):
            for item in container:
                name = _canonical_region_name(None, item)
                if name is not None:
                    names.add(name)
    return names


def _pad_bytearray(value: bytearray, alignment: int) -> None:
    padding = (alignment - (len(value) % alignment)) % alignment
    if padding:
        value.extend(b"\x00" * padding)


def _write_bytes_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _write_text_atomic(path: Path, text: str) -> None:
    _write_bytes_atomic(path, text.encode("utf-8"))

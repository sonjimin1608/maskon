#!/usr/bin/env python3
"""Small stdlib-first GLB helpers shared by auto-rigging scripts.

The reader intentionally follows the same GLB v2 assumptions as
verify_full_glb_morph_readiness.py: embedded JSON plus the first BIN chunk,
no external buffers, and no sparse accessor expansion.  Optional numpy support
is used for returned numeric arrays when available, but every helper keeps a
plain-list fallback.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

try:  # Optional: do not add to scripts/requirements.txt.
    import numpy as np
except ImportError:  # pragma: no cover - depends on local environment.
    np = None  # type: ignore[assignment]


GLB_MAGIC = b"glTF"
GLB_VERSION = 2
JSON_CHUNK_TYPE = b"JSON"
BIN_CHUNK_TYPE = b"BIN\x00"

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
INDEX_FORMATS = {
    5121: "<B",
    5123: "<H",
    5125: "<I",
}


@dataclass
class GlbDocument:
    """In-memory GLB document with direct JSON and BIN access for writers."""

    json_dict: dict[str, Any]
    bin_blob: bytes
    path: Path | None = None

    @property
    def gltf(self) -> dict[str, Any]:
        return self.json_dict

    @property
    def bin_chunk(self) -> bytes:
        return self.bin_blob

    def accessor_count(self, accessor_index: int) -> int:
        return int(self.json_dict["accessors"][accessor_index]["count"])

    def accessor_bytes(self, accessor_index: int) -> bytes:
        return _accessor_packed_bytes(self, accessor_index)

    def accessor_digest(self, accessor_index: int) -> str:
        return hashlib.sha256(self.accessor_bytes(accessor_index)).hexdigest()


@dataclass(frozen=True)
class PrimitiveRef:
    node_index: int | None
    node_name: str | None
    mesh_index: int
    mesh_name: str | None
    primitive_index: int
    primitive: dict[str, Any]
    mesh: dict[str, Any]


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_glb(path: str | Path) -> GlbDocument:
    glb_path = Path(path)
    data = glb_path.read_bytes()
    if len(data) < 20 or data[:4] != GLB_MAGIC:
        raise ValueError(f"not a GLB file: {glb_path}")

    version, total_length = struct.unpack_from("<II", data, 4)
    if version != GLB_VERSION:
        raise ValueError(f"unsupported GLB version {version}: {glb_path}")
    if total_length != len(data):
        raise ValueError(f"GLB length mismatch: header={total_length}, actual={len(data)}")

    offset = 12
    json_chunk: bytes | None = None
    bin_blob = b""
    while offset < len(data):
        if offset + 8 > len(data):
            raise ValueError(f"truncated GLB chunk header at byte {offset}: {glb_path}")
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
        offset += 8
        end = offset + chunk_len
        if end > len(data):
            raise ValueError(f"truncated GLB chunk payload at byte {offset}: {glb_path}")
        chunk = data[offset:end]
        offset = end

        if chunk_type == JSON_CHUNK_TYPE and json_chunk is None:
            json_chunk = chunk
        elif chunk_type == BIN_CHUNK_TYPE and not bin_blob:
            bin_blob = chunk

    if json_chunk is None:
        raise ValueError(f"GLB JSON chunk missing: {glb_path}")

    json_text = json_chunk.decode("utf-8").rstrip("\x00").rstrip()
    value = json.loads(json_text)
    if not isinstance(value, dict):
        raise ValueError(f"GLB JSON root must be an object: {glb_path}")
    return GlbDocument(json_dict=value, bin_blob=bin_blob, path=glb_path)


def write_glb(document: GlbDocument, output_path: str | Path) -> None:
    gltf = copy.deepcopy(document.json_dict)
    bin_blob = bytes(document.bin_blob)

    buffers = gltf.get("buffers")
    if bin_blob:
        if not isinstance(buffers, list) or not buffers:
            gltf["buffers"] = [{"byteLength": len(bin_blob)}]
        else:
            first = buffers[0]
            if not isinstance(first, dict):
                raise ValueError("buffers[0] must be an object")
            first["byteLength"] = len(bin_blob)
    elif isinstance(buffers, list) and buffers and isinstance(buffers[0], dict):
        buffers[0]["byteLength"] = 0

    json_blob = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_blob = _pad4(json_blob, b" ")
    chunks = [struct.pack("<I4s", len(json_blob), JSON_CHUNK_TYPE) + json_blob]

    if bin_blob:
        padded_bin = _pad4(bin_blob, b"\x00")
        chunks.append(struct.pack("<I4s", len(padded_bin), BIN_CHUNK_TYPE) + padded_bin)

    total_length = 12 + sum(len(chunk) for chunk in chunks)
    header = GLB_MAGIC + struct.pack("<II", GLB_VERSION, total_length)
    Path(output_path).write_bytes(header + b"".join(chunks))


def iter_mesh_primitives(document: GlbDocument) -> Iterator[PrimitiveRef]:
    meshes = document.json_dict.get("meshes", [])
    if not isinstance(meshes, list):
        return

    node_for_mesh: dict[int, tuple[int, str | None]] = {}
    for node_index, node in enumerate(document.json_dict.get("nodes", [])):
        if not isinstance(node, dict):
            continue
        mesh_index = node.get("mesh")
        if isinstance(mesh_index, int) and mesh_index not in node_for_mesh:
            node_for_mesh[mesh_index] = (node_index, _string_or_none(node.get("name")))

    for mesh_index, mesh in enumerate(meshes):
        if not isinstance(mesh, dict):
            continue
        node_index, node_name = node_for_mesh.get(mesh_index, (None, None))
        primitives = mesh.get("primitives", [])
        if not isinstance(primitives, list):
            continue
        for primitive_index, primitive in enumerate(primitives):
            if not isinstance(primitive, dict):
                continue
            yield PrimitiveRef(
                node_index=node_index,
                node_name=node_name,
                mesh_index=mesh_index,
                mesh_name=_string_or_none(mesh.get("name")),
                primitive_index=primitive_index,
                primitive=primitive,
                mesh=mesh,
            )


def get_accessor_f32_vec3(document: GlbDocument, accessor_index: int) -> Any:
    accessor = _accessor(document, accessor_index)
    if accessor.get("componentType") != 5126 or accessor.get("type") != "VEC3":
        raise ValueError(f"accessor {accessor_index} is not FLOAT VEC3")

    start, stride, element_size, count = _accessor_layout(document, accessor_index)
    if element_size != 12:
        raise ValueError(f"accessor {accessor_index} has unexpected VEC3 size {element_size}")

    rows: list[tuple[float, float, float]] = []
    for i in range(count):
        offset = start + stride * i
        _require_bin_range(document, offset, 12, accessor_index)
        rows.append(struct.unpack_from("<fff", document.bin_blob, offset))
    return np.asarray(rows, dtype=np.float32) if np is not None else rows


def get_accessor_indices(document: GlbDocument, accessor_index: int) -> Any:
    accessor = _accessor(document, accessor_index)
    if accessor.get("type") != "SCALAR":
        raise ValueError(f"index accessor {accessor_index} is not SCALAR")
    fmt = INDEX_FORMATS.get(accessor.get("componentType"))
    if fmt is None:
        raise ValueError(f"index accessor {accessor_index} has unsupported component type")

    start, stride, element_size, count = _accessor_layout(document, accessor_index)
    values: list[int] = []
    for i in range(count):
        offset = start + stride * i
        _require_bin_range(document, offset, element_size, accessor_index)
        values.append(int(struct.unpack_from(fmt, document.bin_blob, offset)[0]))
    return np.asarray(values, dtype=np.uint32) if np is not None else values


def get_node_world_matrix(document: GlbDocument, node_index: int) -> list[list[float]]:
    nodes = document.json_dict.get("nodes", [])
    if not isinstance(nodes, list) or node_index < 0 or node_index >= len(nodes):
        raise IndexError(f"node index out of range: {node_index}")

    parent_for_node: dict[int, int] = {}
    for parent_index, node in enumerate(nodes):
        if not isinstance(node, dict):
            continue
        children = node.get("children", [])
        if not isinstance(children, list):
            continue
        for child in children:
            if isinstance(child, int) and child not in parent_for_node:
                parent_for_node[child] = parent_index

    chain: list[int] = []
    seen: set[int] = set()
    cursor: int | None = node_index
    while cursor is not None:
        if cursor in seen:
            raise ValueError(f"cycle in node hierarchy at node {cursor}")
        seen.add(cursor)
        chain.append(cursor)
        cursor = parent_for_node.get(cursor)

    matrix = identity_matrix()
    for index in reversed(chain):
        node = nodes[index]
        if not isinstance(node, dict):
            raise ValueError(f"node {index} must be an object")
        matrix = matrix_multiply(matrix, node_local_matrix(node))
    return matrix


def bbox_from_points(points: Iterable[Sequence[float]]) -> dict[str, list[float]]:
    iterator = iter(points)
    try:
        first = next(iterator)
    except StopIteration as exc:
        raise ValueError("cannot compute bbox for empty point set") from exc

    min_v = [float(first[0]), float(first[1]), float(first[2])]
    max_v = list(min_v)
    for point in iterator:
        for axis in range(3):
            value = float(point[axis])
            min_v[axis] = min(min_v[axis], value)
            max_v[axis] = max(max_v[axis], value)

    size = [max_v[i] - min_v[i] for i in range(3)]
    center = [(min_v[i] + max_v[i]) * 0.5 for i in range(3)]
    return {"min": min_v, "max": max_v, "center": center, "size": size}


def accessor_bbox(document: GlbDocument, accessor_index: int) -> dict[str, list[float]]:
    return bbox_from_points(get_accessor_f32_vec3(document, accessor_index))


def primitive_bbox(document: GlbDocument, primitive_ref: PrimitiveRef) -> dict[str, list[float]]:
    position_accessor = primitive_ref.primitive.get("attributes", {}).get("POSITION")
    if not isinstance(position_accessor, int):
        raise ValueError("primitive has no POSITION accessor")
    return accessor_bbox(document, position_accessor)


def sha256_json(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def manifest_hash(value: Any) -> str:
    return sha256_json(value)


def accessor_manifest(document: GlbDocument, accessor_index: int) -> dict[str, Any]:
    accessor = _accessor(document, accessor_index)
    return {
        "componentType": accessor.get("componentType"),
        "count": accessor.get("count"),
        "digest": document.accessor_digest(accessor_index),
        "normalized": bool(accessor.get("normalized", False)),
        "type": accessor.get("type"),
    }


def mesh_hash_for_primitive(document: GlbDocument, primitive_ref: PrimitiveRef) -> str:
    primitive = primitive_ref.primitive
    attributes = primitive.get("attributes", {})
    if not isinstance(attributes, dict):
        raise ValueError("primitive attributes must be an object")

    mesh_payload: dict[str, Any] = {
        "attributes": {},
        "indices": None,
        "mode": primitive.get("mode", 4),
    }
    for name in sorted(attributes):
        accessor_index = attributes[name]
        if isinstance(accessor_index, int):
            mesh_payload["attributes"][name] = accessor_manifest(document, accessor_index)
    if isinstance(primitive.get("indices"), int):
        mesh_payload["indices"] = accessor_manifest(document, primitive["indices"])
    return sha256_json(mesh_payload)


def target_manifest_for_primitive(
    document: GlbDocument,
    primitive_ref: PrimitiveRef,
) -> list[dict[str, Any]]:
    targets = primitive_ref.primitive.get("targets", [])
    if not isinstance(targets, list):
        return []

    target_names = target_names_for_primitive(primitive_ref)
    manifest: list[dict[str, Any]] = []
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
                target_payload["attributes"][name] = accessor_manifest(document, accessor_index)
        manifest.append(target_payload)
    return manifest


def target_manifest_hash_for_primitive(
    document: GlbDocument,
    primitive_ref: PrimitiveRef,
) -> str:
    return sha256_json(target_manifest_for_primitive(document, primitive_ref))


def target_names_for_primitive(primitive_ref: PrimitiveRef) -> list[str] | None:
    primitive = primitive_ref.primitive
    mesh = primitive_ref.mesh
    candidates = [
        primitive.get("targetNames"),
        primitive.get("extras", {}).get("targetNames")
        if isinstance(primitive.get("extras"), dict)
        else None,
        mesh.get("extras", {}).get("targetNames")
        if isinstance(mesh.get("extras"), dict)
        else None,
    ]
    for candidate in candidates:
        if isinstance(candidate, list) and all(isinstance(item, str) for item in candidate):
            return list(candidate)
    return None


def identity_matrix() -> list[list[float]]:
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def node_local_matrix(node: dict[str, Any]) -> list[list[float]]:
    matrix = node.get("matrix")
    if isinstance(matrix, list) and len(matrix) == 16:
        return [
            [float(matrix[col * 4 + row]) for col in range(4)]
            for row in range(4)
        ]

    translation = _vec(node.get("translation"), [0.0, 0.0, 0.0], 3)
    rotation = _vec(node.get("rotation"), [0.0, 0.0, 0.0, 1.0], 4)
    scale = _vec(node.get("scale"), [1.0, 1.0, 1.0], 3)

    t = translation_matrix(translation)
    r = quaternion_matrix(rotation)
    s = scale_matrix(scale)
    return matrix_multiply(matrix_multiply(t, r), s)


def translation_matrix(translation: Sequence[float]) -> list[list[float]]:
    matrix = identity_matrix()
    matrix[0][3] = float(translation[0])
    matrix[1][3] = float(translation[1])
    matrix[2][3] = float(translation[2])
    return matrix


def scale_matrix(scale: Sequence[float]) -> list[list[float]]:
    matrix = identity_matrix()
    matrix[0][0] = float(scale[0])
    matrix[1][1] = float(scale[1])
    matrix[2][2] = float(scale[2])
    return matrix


def quaternion_matrix(rotation: Sequence[float]) -> list[list[float]]:
    x, y, z, w = (float(rotation[0]), float(rotation[1]), float(rotation[2]), float(rotation[3]))
    length = math.sqrt(x * x + y * y + z * z + w * w)
    if length == 0.0:
        return identity_matrix()
    x, y, z, w = x / length, y / length, z / length, w / length

    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return [
        [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy), 0.0],
        [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx), 0.0],
        [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def matrix_multiply(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> list[list[float]]:
    return [
        [
            sum(float(a[row][k]) * float(b[k][col]) for k in range(4))
            for col in range(4)
        ]
        for row in range(4)
    ]


def inverse_matrix(matrix: Sequence[Sequence[float]]) -> list[list[float]]:
    work = [
        [float(matrix[row][col]) for col in range(4)]
        + [1.0 if row == col else 0.0 for col in range(4)]
        for row in range(4)
    ]

    for col in range(4):
        pivot = max(range(col, 4), key=lambda row: abs(work[row][col]))
        if abs(work[pivot][col]) < 1e-12:
            raise ValueError("matrix is singular")
        if pivot != col:
            work[col], work[pivot] = work[pivot], work[col]

        pivot_value = work[col][col]
        work[col] = [value / pivot_value for value in work[col]]
        for row in range(4):
            if row == col:
                continue
            factor = work[row][col]
            if factor == 0.0:
                continue
            work[row] = [
                work[row][i] - factor * work[col][i]
                for i in range(8)
            ]

    return [[work[row][col + 4] for col in range(4)] for row in range(4)]


def transform_point(
    matrix: Sequence[Sequence[float]],
    point: Sequence[float],
) -> tuple[float, float, float]:
    x, y, z = float(point[0]), float(point[1]), float(point[2])
    out = [
        float(matrix[row][0]) * x
        + float(matrix[row][1]) * y
        + float(matrix[row][2]) * z
        + float(matrix[row][3])
        for row in range(4)
    ]
    w = out[3]
    if w != 0.0 and w != 1.0:
        return (out[0] / w, out[1] / w, out[2] / w)
    return (out[0], out[1], out[2])


def transform_points(matrix: Sequence[Sequence[float]], points: Iterable[Sequence[float]]) -> Any:
    rows = [transform_point(matrix, point) for point in points]
    return np.asarray(rows, dtype=np.float32) if np is not None else rows


def _pad4(blob: bytes, pad_byte: bytes) -> bytes:
    pad = (4 - (len(blob) % 4)) % 4
    return blob + pad_byte * pad


def _string_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _accessor(document: GlbDocument, accessor_index: int) -> dict[str, Any]:
    accessors = document.json_dict.get("accessors", [])
    if not isinstance(accessors, list) or accessor_index < 0 or accessor_index >= len(accessors):
        raise IndexError(f"accessor index out of range: {accessor_index}")
    accessor = accessors[accessor_index]
    if not isinstance(accessor, dict):
        raise ValueError(f"accessor {accessor_index} must be an object")
    return accessor


def _accessor_layout(
    document: GlbDocument,
    accessor_index: int,
) -> tuple[int, int, int, int]:
    accessor = _accessor(document, accessor_index)
    if "sparse" in accessor:
        raise ValueError(f"sparse accessor unsupported: {accessor_index}")

    view_index = accessor.get("bufferView")
    if view_index is None:
        return (0, 0, 0, int(accessor.get("count", 0)))

    views = document.json_dict.get("bufferViews", [])
    if not isinstance(views, list) or not isinstance(view_index, int) or view_index >= len(views):
        raise IndexError(f"bufferView index out of range for accessor: {accessor_index}")
    view = views[view_index]
    if not isinstance(view, dict):
        raise ValueError(f"bufferView {view_index} must be an object")
    buffer_start = _buffer_start(document, int(view.get("buffer", 0)), view)
    if buffer_start is None:
        raise ValueError(f"external buffer unsupported for accessor: {accessor_index}")

    component_size = COMPONENT_SIZE.get(accessor.get("componentType"))
    component_count = TYPE_COMPONENTS.get(accessor.get("type"))
    if component_size is None or component_count is None:
        raise ValueError(f"unsupported accessor layout: {accessor_index}")

    element_size = component_size * component_count
    count = int(accessor["count"])
    start = buffer_start + int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    stride = int(view.get("byteStride", element_size))
    if stride < element_size:
        raise ValueError(f"bufferView stride smaller than element size: {accessor_index}")
    return start, stride, element_size, count


def _accessor_packed_bytes(document: GlbDocument, accessor_index: int) -> bytes:
    compressed = _meshopt_compressed_accessor_bytes(document, accessor_index)
    if compressed is not None:
        return compressed

    start, stride, element_size, count = _accessor_layout(document, accessor_index)
    if count == 0 or element_size == 0:
        return b""

    if stride == element_size:
        size = element_size * count
        _require_bin_range(document, start, size, accessor_index)
        return document.bin_blob[start : start + size]

    out = bytearray()
    for i in range(count):
        offset = start + stride * i
        _require_bin_range(document, offset, element_size, accessor_index)
        out.extend(document.bin_blob[offset : offset + element_size])
    return bytes(out)


def _buffer_start(document: GlbDocument, buffer_index: int, view: dict[str, Any]) -> int | None:
    if buffer_index == 0:
        return 0

    buffers = document.json_dict.get("buffers", [])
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
    if base + byte_length <= len(document.bin_blob):
        return base

    if _is_meshopt_fallback_buffer(current) and _meshopt_extension(view) is not None:
        return None
    return None


def _meshopt_compressed_accessor_bytes(document: GlbDocument, accessor_index: int) -> bytes | None:
    accessor = _accessor(document, accessor_index)
    view_index = accessor.get("bufferView")
    if view_index is None:
        return None

    views = document.json_dict.get("bufferViews", [])
    if not isinstance(views, list) or not isinstance(view_index, int) or view_index >= len(views):
        return None
    view = views[view_index]
    if not isinstance(view, dict):
        return None

    buffers = document.json_dict.get("buffers", [])
    buffer_index = int(view.get("buffer", 0))
    fallback_buffer = (
        isinstance(buffers, list)
        and 0 <= buffer_index < len(buffers)
        and isinstance(buffers[buffer_index], dict)
        and _is_meshopt_fallback_buffer(buffers[buffer_index])
    )
    if not fallback_buffer:
        return None
    if _buffer_start(document, buffer_index, view) is not None:
        return None

    extension = _meshopt_extension(view)
    if extension is None:
        return None
    compressed_buffer = int(extension.get("buffer", 0))
    if compressed_buffer != 0:
        return None
    start = int(extension.get("byteOffset", 0))
    size = int(extension.get("byteLength", 0))
    _require_bin_range(document, start, size, accessor_index)
    return document.bin_blob[start : start + size]


def _is_meshopt_fallback_buffer(buffer: dict[str, Any]) -> bool:
    extensions = buffer.get("extensions")
    if not isinstance(extensions, dict):
        return False
    meshopt = extensions.get("EXT_meshopt_compression")
    return isinstance(meshopt, dict) and bool(meshopt.get("fallback"))


def _meshopt_extension(view: dict[str, Any]) -> dict[str, Any] | None:
    extensions = view.get("extensions")
    if not isinstance(extensions, dict):
        return None
    meshopt = extensions.get("EXT_meshopt_compression")
    return meshopt if isinstance(meshopt, dict) else None


def _require_bin_range(
    document: GlbDocument,
    offset: int,
    size: int,
    accessor_index: int,
) -> None:
    if offset < 0 or size < 0 or offset + size > len(document.bin_blob):
        raise ValueError(
            f"accessor {accessor_index} reads outside BIN chunk: "
            f"offset={offset}, size={size}, bin={len(document.bin_blob)}"
        )


def _vec(value: Any, fallback: list[float], expected_len: int) -> list[float]:
    if not isinstance(value, list) or len(value) != expected_len:
        return list(fallback)
    return [float(item) for item in value]

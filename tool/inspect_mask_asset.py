#!/usr/bin/env python3
"""Inspect a GLB mask asset and print canonicalization hints.

This is a repo-local inspection utility for mask assets that are rendered
through the Android native overlay. It does not mutate the asset. It extracts:

- primitive / material information
- overall bounds and centroid
- candidate symmetry / front axes
- heuristic anchor candidates for fitting

Usage:
    python tool/inspect_mask_asset.py --asset masksample/black_male_mask.glb
    python tool/inspect_mask_asset.py --asset masksample/black_male_mask.glb --pretty
"""

from __future__ import annotations

import argparse
import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any


COMPONENT_SIZE = {
    5120: 1,  # BYTE
    5121: 1,  # UNSIGNED_BYTE
    5122: 2,  # SHORT
    5123: 2,  # UNSIGNED_SHORT
    5125: 4,  # UNSIGNED_INT
    5126: 4,  # FLOAT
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
}


@dataclass(frozen=True)
class CandidateVertex:
    primitive: int
    vertex: int
    position: tuple[float, float, float]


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


def read_accessor(gltf: dict[str, Any], blob: bytes, accessor_index: int) -> list[tuple[float, ...]]:
    accessor = gltf["accessors"][accessor_index]
    buffer_view = gltf["bufferViews"][accessor["bufferView"]]
    component_type = accessor["componentType"]
    component_count = TYPE_COMPONENTS[accessor["type"]]
    fmt = "<" + COMPONENT_FORMAT[component_type] * component_count
    stride = buffer_view.get("byteStride", COMPONENT_SIZE[component_type] * component_count)
    offset = buffer_view.get("byteOffset", 0) + accessor.get("byteOffset", 0)

    values: list[tuple[float, ...]] = []
    for index in range(accessor["count"]):
        cursor = offset + (index * stride)
        values.append(struct.unpack_from(fmt, blob, cursor))
    return values


def normalize_position(position: tuple[float, float, float], minimum: list[float], maximum: list[float]) -> tuple[float, float, float]:
    normalized = []
    for axis in range(3):
        low = minimum[axis]
        high = maximum[axis]
        size = max(high - low, 1e-9)
        midpoint = (low + high) * 0.5
        normalized.append((position[axis] - midpoint) / (size * 0.5))
    return tuple(normalized)


def find_anchor_candidates(
    primitive_vertices: list[list[tuple[float, float, float]]],
    bounds_min: list[float],
    bounds_max: list[float],
) -> dict[str, CandidateVertex]:
    targets = {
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

    results: dict[str, CandidateVertex] = {}
    for name, (target, weights) in targets.items():
        best_score = math.inf
        best_vertex: CandidateVertex | None = None

        for primitive_index, vertices in enumerate(primitive_vertices):
            for vertex_index, vertex in enumerate(vertices):
                normalized = normalize_position(vertex, bounds_min, bounds_max)
                score = sum(
                    abs(normalized[axis] - target[axis]) * weights[axis]
                    for axis in range(3)
                )
                if score < best_score:
                    best_score = score
                    best_vertex = CandidateVertex(
                        primitive=primitive_index,
                        vertex=vertex_index,
                        position=vertex,
                    )

        if best_vertex is not None:
            results[name] = best_vertex

    return results


def find_outline_candidates(
    primitive_vertices: list[list[tuple[float, float, float]]],
) -> dict[str, CandidateVertex]:
    axes = {
        "top": (1, max),
        "bottom": (1, min),
        "left": (0, min),
        "right": (0, max),
    }
    results: dict[str, CandidateVertex] = {}

    for name, (axis, reducer) in axes.items():
        candidates = []
        for primitive_index, vertices in enumerate(primitive_vertices):
            if not vertices:
                continue
            vertex_index, position = reducer(
                enumerate(vertices),
                key=lambda item: item[1][axis],
            )
            candidates.append(
                CandidateVertex(
                    primitive=primitive_index,
                    vertex=vertex_index,
                    position=position,
                )
            )

        if not candidates:
            continue

        results[name] = reducer(candidates, key=lambda candidate: candidate.position[axis])

    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset", required=True, type=Path, help="Path to the GLB asset")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output")
    args = parser.parse_args()

    gltf, blob = load_glb(args.asset)
    materials = gltf.get("materials", [])
    mesh = gltf["meshes"][0]

    primitive_vertices: list[list[tuple[float, float, float]]] = []
    primitive_summaries: list[dict[str, Any]] = []
    bounds_min = [math.inf, math.inf, math.inf]
    bounds_max = [-math.inf, -math.inf, -math.inf]
    all_points: list[tuple[float, float, float]] = []

    for primitive_index, primitive in enumerate(mesh["primitives"]):
        position_accessor = primitive["attributes"]["POSITION"]
        positions = read_accessor(gltf, blob, position_accessor)
        primitive_vertices.append(positions)
        all_points.extend(positions)

        accessor = gltf["accessors"][position_accessor]
        primitive_min = accessor.get("min")
        primitive_max = accessor.get("max")
        primitive_summaries.append(
            {
                "primitive": primitive_index,
                "vertexCount": accessor["count"],
                "material": primitive.get("material"),
                "bounds": {
                    "min": primitive_min,
                    "max": primitive_max,
                },
            }
        )
        if primitive_min and primitive_max:
            for axis in range(3):
                bounds_min[axis] = min(bounds_min[axis], primitive_min[axis])
                bounds_max[axis] = max(bounds_max[axis], primitive_max[axis])

    centroid = [
        sum(point[axis] for point in all_points) / max(len(all_points), 1)
        for axis in range(3)
    ]
    size = [bounds_max[axis] - bounds_min[axis] for axis in range(3)]
    smallest_axis = min(range(3), key=lambda axis: size[axis])
    axis_names = ["x", "y", "z"]
    positive_extent = bounds_max[smallest_axis]
    negative_extent = abs(bounds_min[smallest_axis])
    front_sign = "+" if positive_extent >= negative_extent else "-"

    output = {
        "assetPath": str(args.asset).replace("\\", "/"),
        "scene": gltf.get("scene", 0),
        "nodeCount": len(gltf.get("nodes", [])),
        "primitiveCount": len(mesh["primitives"]),
        "materials": [
            {
                "index": index,
                "name": material.get("name"),
                "doubleSided": material.get("doubleSided", False),
            }
            for index, material in enumerate(materials)
        ],
        "bounds": {
            "min": bounds_min,
            "max": bounds_max,
            "size": size,
            "center": [(bounds_min[i] + bounds_max[i]) * 0.5 for i in range(3)],
        },
        "centroid": centroid,
        "candidateAxes": {
            "symmetryAxis": "x",
            "frontAxis": f"{front_sign}{axis_names[smallest_axis]}",
            "upAxis": "+y",
            "rightAxis": "+x",
        },
        "primitives": primitive_summaries,
        "fitAnchorCandidates": {
            name: {
                "primitive": candidate.primitive,
                "vertex": candidate.vertex,
                "position": list(candidate.position),
            }
            for name, candidate in find_anchor_candidates(
                primitive_vertices=primitive_vertices,
                bounds_min=bounds_min,
                bounds_max=bounds_max,
            ).items()
        },
        "fitOutlineCandidates": {
            name: {
                "primitive": candidate.primitive,
                "vertex": candidate.vertex,
                "position": list(candidate.position),
            }
            for name, candidate in find_outline_candidates(
                primitive_vertices=primitive_vertices,
            ).items()
        },
    }

    if args.pretty:
        print(json.dumps(output, indent=2))
    else:
        print(json.dumps(output))


if __name__ == "__main__":
    main()

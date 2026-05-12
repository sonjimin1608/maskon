#!/usr/bin/env python3
"""Static QA checks for mask runtime contracts.

This verifier is intentionally source-based. Worker F owns QA/static scaffolding,
so these checks avoid importing Android runtime classes or mutating app code.
Use --strict when a CI lane should fail on contracts that are documented here
but not yet represented by pure/runtime code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
MASK_TRYON = ASSETS / "mask_tryon"
RELEASE_GLB_LIMIT_BYTES = 32 * 1024 * 1024
RUNTIME_GLB_LIMIT_BYTES = 96 * 1024 * 1024
RELEASE_SIZE_PROFILES = {
    "mobile_proxy_morph",
    "mobile_local_delta_morph",
    "mobile_local_landmark_delta",
    "mobile_source_landmark_sparse",
    "canonical_with_attached_extras",
    "hybrid_canonical_outer",
    "hybrid_canonical_overlay",
    "legacy_canonical_only",
    "release",
}
NON_RELEASE_PROFILES = {"debug", "test_fixture"}
STRICT_LEGACY_PROFILES = {"canonical_recovery"}
MOBILE_PROXY_REQUIRED_FILES = {"mask.glb", "mask.rig.json", "mask.blendshapes.bin"}
MOBILE_PROXY_MAX_COMPONENTS = 1
MOBILE_PROXY_MAX_UNUSED_VERTICES = 0
MOBILE_PROXY_MIN_LARGEST_COMPONENT_RATIO = 0.95
MOBILE_PROXY_MAX_EDGE_P95_BBOX_RATIO = 0.025
MOBILE_PROXY_REQUIRED_AXIS_ALIGNMENT = "rotateX+90deg"
RED_HAIR_ACCEPTANCE_PROFILE = "hybrid_canonical_overlay"
RED_HAIR_ACCEPTANCE_MORPH_QUALITY = "tripo_full_rigid_canonical_face_overlay_v1"
RED_HAIR_MV_DEBUG_MASK_ID = "red_hair_mv_debug"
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
RED_HAIR_HYBRID_CANONICAL_PROFILES = {
    "hybrid_canonical_outer",
    RED_HAIR_ACCEPTANCE_PROFILE,
}
RED_HAIR_LEGACY_CANONICAL_ONLY_PROFILE = "legacy_canonical_only"
RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE = "mobile_local_delta_morph"
RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY = "red_hair_full_glb_local_delta_v1"
RED_HAIR_LOCAL_DELTA_REQUIRED_FILES = {
    "mask.glb",
    "mask.rig.json",
}
RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE = "mobile_local_landmark_delta"
RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY = "red_hair_source_glb_landmark_residual_v1"
RED_HAIR_LANDMARK_DELTA_REQUIRED_FILES = {
    "mask.glb",
    "mask.base_positions.bin",
    "mask.deform_weights.bin",
    "mask.landmark_source_map.bin",
    "mask.source_indices.bin",
    "mask.source_tangents.bin",
    "mask.source_uvs.bin",
    "mask.rig.json",
}
RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE = "mobile_source_landmark_sparse"
RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY = "red_hair_source_landmark_sparse_v1"
RED_HAIR_SOURCE_LANDMARK_SPARSE_REQUIRED_FILES = {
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
}
RED_HAIR_LANDMARK_DELTA_FORBIDDEN_FILES = {
    "canonical_face_patch.glb",
    "canonical_unlit.filamat",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.parent_map.bin",
    "mask.source_texture.jpg",
    "mask.uvs.bin",
    "source_unlit.filamat",
}
RED_HAIR_CANONICAL_RUNTIME_FILES = {
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
    "mask.face.jpg",
    "mask.rig.json",
    "canonical_unlit.filamat",
}
RED_HAIR_MV_DEBUG_RUNTIME_FILES = set(RED_HAIR_CANONICAL_RUNTIME_FILES)
RED_HAIR_MV_DEBUG_FORBIDDEN_RUNTIME_FILES = {
    "mask.face.left30.jpg",
    "mask.face.right30.jpg",
    "mask.uvs.left30.bin",
    "mask.uvs.right30.bin",
}
RED_HAIR_MV_DEBUG_VIEW_FILES = {
    "front": ("mask.face.jpg", "mask.uvs.bin"),
}
FACE_PATCH_VIEW_ID_KEYS = ("id", "view", "viewId", "name")
FACE_PATCH_VIEW_TEXTURE_KEYS = ("texture", "texturePath")
FACE_PATCH_VIEW_UV_KEYS = ("uvPath", "uvsPath")
RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE = "canonical_with_attached_extras"
RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY = "canonical_with_attached_extras_v1"
RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_REQUIRED_FILES = RED_HAIR_CANONICAL_RUNTIME_FILES.union(
    {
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
    }
)
RED_HAIR_HYBRID_CANONICAL_FORBIDDEN_FILES = (
    RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_REQUIRED_FILES - RED_HAIR_CANONICAL_RUNTIME_FILES
)
RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_TRIANGLES = 468
RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_MAX_BRIDGE_SOURCE_RATIO = 0.10
RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_MAX_FACE_TEXTURE_FILL_RATIO = 3.0
RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_MIN_FACE_TEXTURE_VISIBLE_RATIO = 0.18
RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES = {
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
}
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
CANONICAL_PROXY_PROVENANCE_MARKERS = (
    "canonical_proxy",
    "canonical proxy",
    "canonical face patch rest proxy",
    "canonical_overlay_rest_plane",
)


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    detail: str


def read_text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def read_text_if_exists(relative: str) -> str | None:
    path = ROOT / relative
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def read_all_text_under(relative: str, pattern: str) -> str:
    root = ROOT / relative
    if not root.is_dir():
        return ""
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(root.rglob(pattern))
        if path.is_file()
    )


def has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.MULTILINE | re.DOTALL) is not None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_float32_values(path: Path) -> tuple[float, ...]:
    data = path.read_bytes()
    if len(data) % 4 != 0:
        raise ValueError(f"{path.name}: byte length must be divisible by 4")
    return struct.unpack("<" + "f" * (len(data) // 4), data)


def glb_max_morph_target_count(path: Path) -> int:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"not a GLB file: {path}")
    version, total_length = struct.unpack_from("<II", data, 4)
    if version != 2:
        raise ValueError(f"unsupported GLB version {version}: {path}")
    if total_length != len(data):
        raise ValueError(f"GLB length mismatch: header={total_length}, actual={len(data)}")

    offset = 12
    gltf: dict[str, object] | None = None
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
        offset += 8
        chunk = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == b"JSON":
            gltf = json.loads(chunk.decode("utf-8").rstrip("\x00").rstrip())
            break
    if gltf is None:
        raise ValueError(f"GLB JSON chunk missing: {path}")

    max_count = 0
    meshes = gltf.get("meshes", [])
    if not isinstance(meshes, list):
        return 0
    for mesh in meshes:
        if not isinstance(mesh, dict):
            continue
        primitives = mesh.get("primitives", [])
        if not isinstance(primitives, list):
            continue
        for primitive in primitives:
            if not isinstance(primitive, dict):
                continue
            targets = primitive.get("targets", [])
            if isinstance(targets, list):
                max_count = max(max_count, len(targets))
    return max_count


def glb_first_primitive_counts(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"not a GLB file: {path}")
    version, total_length = struct.unpack_from("<II", data, 4)
    if version != 2 or total_length != len(data):
        raise ValueError(f"invalid GLB header: {path}")
    offset = 12
    gltf: dict[str, object] | None = None
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
        offset += 8
        chunk = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == b"JSON":
            gltf = json.loads(chunk.decode("utf-8").rstrip("\x00").rstrip())
            break
    if gltf is None:
        raise ValueError(f"GLB JSON chunk missing: {path}")
    meshes = gltf.get("meshes", [])
    accessors = gltf.get("accessors", [])
    if not isinstance(meshes, list) or not meshes:
        raise ValueError(f"GLB contains no meshes: {path}")
    mesh = meshes[0]
    if not isinstance(mesh, dict):
        raise ValueError("GLB mesh must be an object")
    primitives = mesh.get("primitives", [])
    if not isinstance(primitives, list) or not primitives:
        raise ValueError("GLB mesh contains no primitives")
    primitive = primitives[0]
    if not isinstance(primitive, dict):
        raise ValueError("GLB primitive must be an object")
    attributes = primitive.get("attributes", {})
    if not isinstance(attributes, dict) or not isinstance(attributes.get("POSITION"), int):
        raise ValueError("GLB primitive missing POSITION accessor")
    position_accessor = accessors[attributes["POSITION"]]
    vertex_count = int(position_accessor["count"])
    index_accessor_index = primitive.get("indices")
    index_count = 0
    if isinstance(index_accessor_index, int):
        index_accessor = accessors[index_accessor_index]
        index_count = int(index_accessor["count"])
    return vertex_count, index_count


def read_uint32_values(path: Path) -> tuple[int, ...]:
    data = path.read_bytes()
    if len(data) % 4 != 0:
        raise ValueError(f"{path.name}: byte length must be divisible by 4")
    return struct.unpack("<" + "I" * (len(data) // 4), data)


def glb_has_unlit_material(path: Path) -> bool:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"not a GLB file: {path}")
    version, total_length = struct.unpack_from("<II", data, 4)
    if version != 2:
        raise ValueError(f"unsupported GLB version {version}: {path}")
    if total_length != len(data):
        raise ValueError(f"GLB length mismatch: header={total_length}, actual={len(data)}")

    offset = 12
    gltf: dict[str, object] | None = None
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
        offset += 8
        chunk = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == b"JSON":
            gltf = json.loads(chunk.decode("utf-8").rstrip("\x00").rstrip())
            break
    if gltf is None:
        raise ValueError(f"GLB JSON chunk missing: {path}")

    materials = gltf.get("materials", [])
    if not isinstance(materials, list):
        return False
    for material in materials:
        if not isinstance(material, dict):
            continue
        extensions = material.get("extensions", {})
        if isinstance(extensions, dict) and "KHR_materials_unlit" in extensions:
            return True
    return False


def walk_dicts(value: object) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    if isinstance(value, dict):
        found.append(value)
        for child in value.values():
            found.extend(walk_dicts(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(walk_dicts(child))
    return found


def red_hair_local_delta_acceptance_candidate(
    rig: dict[str, object] | None,
    manifest: dict[str, object] | None,
) -> bool:
    return any(
        value in {
            RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE,
            RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def red_hair_landmark_delta_acceptance_candidate(
    rig: dict[str, object] | None,
    manifest: dict[str, object] | None,
) -> bool:
    return any(
        value in {
            RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE,
            RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def red_hair_source_landmark_sparse_acceptance_candidate(
    rig: dict[str, object] | None,
    manifest: dict[str, object] | None,
) -> bool:
    return any(
        value in {
            RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE,
            RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def red_hair_canonical_with_attached_extras_candidate(
    rig: dict[str, object] | None,
    manifest: dict[str, object] | None,
) -> bool:
    return any(
        value in {
            RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE,
            RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_MORPH_QUALITY,
        }
        for source in (rig, manifest)
        if source is not None
        for value in (source.get("profile"), source.get("morphQuality"))
    )


def canonical_direct_overwrite_active(rig: dict[str, object]) -> bool:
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
    return re.sub(r"[\s\-]+", "_", value.strip().lower())


def is_source_face_surface_provenance(value: object) -> bool:
    return (
        isinstance(value, str)
        and FIT_ANCHOR_SOURCE_SURFACE_MARKER in normalize_provenance_text(value)
    )


def is_canonical_proxy_provenance(value: object) -> bool:
    if not isinstance(value, str):
        return False
    normalized = normalize_provenance_text(value)
    if any(normalize_provenance_text(marker) in normalized for marker in CANONICAL_PROXY_PROVENANCE_MARKERS):
        return True
    return "canonical" in normalized and "proxy" in normalized


def fit_anchor_source_provenance_fields(*values: object) -> list[object]:
    fields: list[object] = []
    for value in values:
        if isinstance(value, dict):
            for key in FIT_ANCHOR_SOURCE_PROVENANCE_KEYS:
                fields.append(value.get(key))
    return fields


def fit_anchor_provenance_strings(value: object) -> list[str]:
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


def hybrid_fit_model_values(value: dict[str, object]) -> list[str]:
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


def validate_hybrid_fit_model(value: dict[str, object], prefix: str) -> list[str]:
    errors: list[str] = []
    model_values = hybrid_fit_model_values(value)
    normalized_models = [normalize_provenance_text(item) for item in model_values]
    if not any(
        item == HYBRID_CANONICAL_REQUIRED_FIT_MODEL
        or item.startswith(f"{HYBRID_CANONICAL_REQUIRED_FIT_MODEL}_")
        for item in normalized_models
    ):
        errors.append(
            f"{prefix}: fit model must be {HYBRID_CANONICAL_REQUIRED_FIT_MODEL}"
        )

    for text in fit_anchor_provenance_strings(value):
        normalized = normalize_provenance_text(text)
        for fragment in HYBRID_CANONICAL_FORBIDDEN_FIT_FRAGMENTS:
            if fragment in normalized:
                errors.append(
                    f"{prefix}: fit metadata must not reference {fragment} ({text!r})"
                )
    return errors


def validate_hybrid_lower_face_anchor_coverage(
    value: object,
    prefix: str,
) -> list[str]:
    if not isinstance(value, list):
        return [f"{prefix}: fitAnchors must be a list for lower-face coverage"]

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
        return [
            f"{prefix}: fitAnchors missing lower-face coverage groups "
            + ", ".join(missing_groups)
        ]
    return []


def validate_hybrid_root_fit_contract(
    value: dict[str, object],
    prefix: str,
) -> list[str]:
    errors = validate_hybrid_fit_model(value, prefix)
    errors.extend(
        validate_hybrid_lower_face_anchor_coverage(
            value.get("fitAnchors"),
            prefix,
        )
    )
    return errors


def finite_number(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def parse_finite_vec2(value: object) -> tuple[float, float] | None:
    if not isinstance(value, list) or len(value) != 2:
        return None
    if not all(finite_number(component) for component in value):
        return None
    return (float(value[0]), float(value[1]))


def parse_finite_vec3(value: object) -> tuple[float, float, float] | None:
    if not isinstance(value, list) or len(value) != 3:
        return None
    if not all(finite_number(component) for component in value):
        return None
    return (float(value[0]), float(value[1]), float(value[2]))


def uv_bounds_min_max(value: object) -> tuple[tuple[float, float], tuple[float, float]] | None:
    if not isinstance(value, dict):
        return None
    min_uv = parse_finite_vec2(value.get("min"))
    max_uv = parse_finite_vec2(value.get("max"))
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


def validate_face_patch_frame(value: object, prefix: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{prefix} must be an object"]

    errors: list[str] = []
    if value.get("schemaVersion") != FACE_PATCH_FRAME_SCHEMA_VERSION or isinstance(value.get("schemaVersion"), bool):
        errors.append(f"{prefix}.schemaVersion must be {FACE_PATCH_FRAME_SCHEMA_VERSION}")
    if value.get("source") != FACE_PATCH_FRAME_SOURCE:
        errors.append(f"{prefix}.source must be {FACE_PATCH_FRAME_SOURCE!r}")
    if value.get("texture") != FACE_PATCH_FRAME_TEXTURE:
        errors.append(f"{prefix}.texture must be {FACE_PATCH_FRAME_TEXTURE!r}")
    if value.get("uvPath") != FACE_PATCH_FRAME_UV_PATH:
        errors.append(f"{prefix}.uvPath must be {FACE_PATCH_FRAME_UV_PATH!r}")

    texture_size = value.get("textureSize")
    if (
        not isinstance(texture_size, list)
        or len(texture_size) != 2
        or any(isinstance(component, bool) or not isinstance(component, int) or component <= 0 for component in texture_size)
    ):
        errors.append(f"{prefix}.textureSize must be a positive integer pair")

    bounds_uv = value.get("boundsUv")
    if not isinstance(bounds_uv, dict):
        errors.append(f"{prefix}.boundsUv must be an object")
    else:
        if bounds_uv.get("origin") != "bottom_left":
            errors.append(f"{prefix}.boundsUv.origin must be 'bottom_left'")
        bounds = uv_bounds_min_max(bounds_uv)
        if bounds is None:
            errors.append(f"{prefix}.boundsUv must contain finite min/max UV pairs")
        else:
            min_uv, max_uv = bounds
            if not (0.0 <= min_uv[0] < max_uv[0] <= 1.0 and 0.0 <= min_uv[1] < max_uv[1] <= 1.0):
                errors.append(f"{prefix}.boundsUv must satisfy 0<=min<max<=1 for u and v")

    contour = value.get("outerContour")
    if not isinstance(contour, dict):
        errors.append(f"{prefix}.outerContour must be an object")
        contour = {}

    indices = contour.get("landmarkIndices")
    if (
        not isinstance(indices, list)
        or any(isinstance(index, bool) or not isinstance(index, int) for index in indices)
        or tuple(indices) != MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES
    ):
        errors.append(f"{prefix}.outerContour.landmarkIndices must exactly match MediaPipe face oval")

    points_uv = contour.get("pointsUv")
    if not isinstance(points_uv, list) or len(points_uv) != len(MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES):
        errors.append(f"{prefix}.outerContour.pointsUv must match landmarkIndices length")
    else:
        for index, point in enumerate(points_uv):
            uv = parse_finite_vec2(point)
            if uv is None:
                errors.append(f"{prefix}.outerContour.pointsUv[{index}] must be a finite UV pair")
                continue
            if not (0.0 <= uv[0] <= 1.0 and 0.0 <= uv[1] <= 1.0):
                errors.append(f"{prefix}.outerContour.pointsUv[{index}] must be normalized in 0..1")

    source_points = value.get("outerContourSourceLocal")
    if not isinstance(source_points, list) or len(source_points) != len(MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES):
        errors.append(f"{prefix}.outerContourSourceLocal must match landmarkIndices length")
    else:
        for index, item in enumerate(source_points):
            label = f"{prefix}.outerContourSourceLocal[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{label} must be an object")
                continue
            expected_landmark = MEDIAPIPE_FACE_OVAL_LANDMARK_INDICES[index]
            if item.get("landmarkIndex") != expected_landmark or isinstance(item.get("landmarkIndex"), bool):
                errors.append(f"{label}.landmarkIndex must be {expected_landmark}")
            if parse_finite_vec3(item.get("sourcePointLocal")) is None:
                errors.append(f"{label}.sourcePointLocal must be a finite float3")

    source_bounds = value.get("sourceLocalBounds")
    if not isinstance(source_bounds, dict):
        errors.append(f"{prefix}.sourceLocalBounds must be an object")
    else:
        min_point = parse_finite_vec3(source_bounds.get("min"))
        max_point = parse_finite_vec3(source_bounds.get("max"))
        if min_point is None or max_point is None:
            errors.append(f"{prefix}.sourceLocalBounds min/max must be finite float3 values")
        else:
            ranges = tuple(max_point[axis] - min_point[axis] for axis in range(3))
            if ranges[0] <= 0.0 or ranges[1] <= 0.0 or ranges[2] < 0.0:
                errors.append(
                    f"{prefix}.sourceLocalBounds must have positive x/y ranges and non-negative z range"
                )
    return errors


def validate_hybrid_fit_anchors(
    value: object,
    prefix: str,
    provenance: object | None = None,
) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        return [f"{prefix}: fitAnchors must be a list"]

    errors: list[str] = []
    if provenance is not None and not isinstance(provenance, dict):
        errors.append(f"{prefix}: fitAnchorProvenance must be an object")
    parent_source_surface = any(
        is_source_face_surface_provenance(field)
        for field in fit_anchor_source_provenance_fields(provenance)
    )
    for provenance_text in fit_anchor_provenance_strings(provenance):
        if is_canonical_proxy_provenance(provenance_text):
            errors.append(
                f"{prefix}: fitAnchorProvenance must not reference canonical proxy provenance "
                f"({provenance_text!r})"
            )
    if not value:
        errors.append(f"{prefix}: fitAnchors must not be empty when present")
    for index, anchor in enumerate(value):
        label = f"{prefix}: fitAnchors[{index}]"
        if not isinstance(anchor, dict):
            errors.append(f"{label} must be an object")
            continue

        anchor_provenance = anchor.get("provenance")
        anchor_source_surface = any(
            is_source_face_surface_provenance(field)
            for field in fit_anchor_source_provenance_fields(anchor, anchor_provenance)
        )
        if not parent_source_surface and not anchor_source_surface:
            errors.append(
                f"{label} provenance must identify {FIT_ANCHOR_SOURCE_SURFACE_MARKER}"
            )
        for provenance_text in fit_anchor_provenance_strings(anchor_provenance):
            if is_canonical_proxy_provenance(provenance_text):
                errors.append(
                    f"{label}.provenance must not reference canonical proxy provenance "
                    f"({provenance_text!r})"
                )
        for provenance_text in fit_anchor_provenance_strings({
            key: anchor.get(key)
            for key in FIT_ANCHOR_SOURCE_PROVENANCE_KEYS
            if key in anchor
        }):
            if is_canonical_proxy_provenance(provenance_text):
                errors.append(
                    f"{label} must not reference canonical proxy provenance "
                    f"({provenance_text!r})"
                )

        landmark_index = anchor.get("landmarkIndex", anchor.get("landmark"))
        if "landmarkIndex" in anchor and "landmark" in anchor and anchor["landmarkIndex"] != anchor["landmark"]:
            errors.append(f"{label}.landmarkIndex must match landmark when both are present")
        if (
            isinstance(landmark_index, bool)
            or not isinstance(landmark_index, int)
            or landmark_index < 0
            or landmark_index >= 468
        ):
            errors.append(f"{label}.landmarkIndex must be an integer in 0..467")

        if "weight" in anchor:
            weight = anchor.get("weight")
            if (
                isinstance(weight, bool)
                or not isinstance(weight, (int, float))
                or not math.isfinite(float(weight))
                or float(weight) < 0.0
                or float(weight) > 1.0
            ):
                errors.append(f"{label}.weight must be a finite number in 0..1")

        point = anchor.get("sourcePointLocal")
        if not isinstance(point, list) or len(point) not in (2, 3):
            errors.append(f"{label}.sourcePointLocal must be a finite float2 or float3")
            continue
        for component_index, component in enumerate(point):
            if (
                isinstance(component, bool)
                or not isinstance(component, (int, float))
                or not math.isfinite(float(component))
            ):
                errors.append(
                    f"{label}.sourcePointLocal[{component_index}] must be finite"
                )
    return errors


def check_478_468_separation() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    bake = read_text("scripts/bake_canonical_mask.py")
    required = [
        r"const\s+val\s+BASE_VERT_COUNT\s*=\s*468",
        r"landmarks\.size\s*<\s*BASE_VERT_COUNT",
        r"for\s*\(\s*i\s+in\s+0\s+until\s+BASE_VERT_COUNT\s*\)",
        r"478 landmarks \(468 face \+ 10 iris\)",
        r"CANONICAL_VERT_COUNT\s*=\s*468",
        r"face_landmarker\.task.*478 landmarks",
    ]
    missing = [pattern for pattern in required if not has(pattern, renderer + "\n" + bake)]
    if missing:
        return CheckResult(
            "478/468 separation",
            "FAIL",
            "Missing expected source markers: " + ", ".join(missing),
        )
    if has(r"until\s+478", renderer):
        return CheckResult(
            "478/468 separation",
            "FAIL",
            "Renderer iterates to 478; canonical mesh must use only first 468.",
        )
    return CheckResult(
        "478/468 separation",
        "PASS",
        "MediaPipe 478 input is documented; renderer and baker pin canonical base to 468.",
    )


def check_mirror_left_right_controls() -> CheckResult:
    analyzer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FaceAnalyzer.kt"
    )
    camera = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "CameraPreviewView.kt"
    )
    required = [
        (r"private\s+val\s+isFrontCamera:\s*Boolean", "FaceAnalyzer accepts front-camera flag"),
        (r"if\s*\(\s*isFrontCamera\s*\)\s*postScale\(-1f,\s*1f\)", "front camera applies horizontal mirror"),
        (r"switchCamera", "PlatformView exposes switchCamera"),
        (r"LENS_FACING_FRONT", "front lens constant is used"),
        (r"LENS_FACING_BACK", "back lens constant is used"),
        (r"FaceAnalyzer\(context,\s*isFront\)", "CameraPreviewView passes current facing into analyzer"),
    ]
    missing = [detail for pattern, detail in required if not has(pattern, analyzer + "\n" + camera)]
    if missing:
        return CheckResult("mirror left/right controls", "FAIL", "; ".join(missing))
    return CheckResult(
        "mirror left/right controls",
        "PASS",
        "Camera switching and front-camera mirror path are statically represented.",
    )


def check_face_lost_hold_then_hide() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    policy_path = (
        ROOT
        / "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "FaceLostStatePolicy.kt"
    )
    policy = policy_path.read_text(encoding="utf-8") if policy_path.exists() else ""
    combined = renderer + "\n" + policy
    hold_markers = [
        r"FACE_LOST_HOLD_MS",
        r"lastStableFaceUptimeMs",
        r"FaceLostState\.(TRACKING|HOLDING|HIDDEN)",
        r"FaceLostStatePolicy",
    ]
    if all(any(has(pattern, combined) for pattern in group) for group in [
        [hold_markers[0], hold_markers[3]],
        [hold_markers[1], hold_markers[3]],
        [hold_markers[2], hold_markers[3]],
    ]):
        return CheckResult(
            "face lost hold-then-hide",
            "PASS",
            "Renderer exposes hold-before-hide markers for the face-lost state machine.",
        )
    if has(r"setCanonicalVisible\(haveFace\)", renderer):
        return CheckResult(
            "face lost hold-then-hide",
            "WARN",
            "Current renderer hides immediately on lost face; add a pure state machine or runtime hold markers.",
        )
    return CheckResult(
        "face lost hold-then-hide",
        "FAIL",
        "Could not find either hold-before-hide markers or the current visibility transition.",
    )


def check_expression_qa_names() -> CheckResult:
    source = read_text("lib/services/gemini_image_sheet_client.dart")
    match = re.search(
        r"id:\s*'expression'.*?options:\s*<MaskPromptOption>\[(?P<body>.*?)\],",
        source,
        re.DOTALL,
    )
    if not match:
        return CheckResult("expression QA names", "FAIL", "Expression category not found.")
    ids = re.findall(r"id:\s*'([^']+)'", match.group("body"))
    expected = ["neutral", "blank", "calm", "subtleSmile", "confident"]
    if ids != expected:
        return CheckResult(
            "expression QA names",
            "FAIL",
            f"Expected expression ids {expected}, found {ids}.",
        )
    fragments = re.findall(r"fragment:\s*'([^']+)'", match.group("body"))
    if any("expression" not in f and "smile" not in f for f in fragments):
        return CheckResult(
            "expression QA names",
            "FAIL",
            "Expression fragments should remain expression/smile-specific.",
        )
    return CheckResult(
        "expression QA names",
        "PASS",
        "Expression QA ids are stable and ordered for prompt/regression tests.",
    )


def check_morph_verifier_expectations() -> CheckResult:
    constants = read_text("package/maskon_core/lib/src/shared/constants.dart")
    frame = read_text(
        "package/maskon_core/lib/src/native_bridge/models/face_blendshape_frame.dart"
    )
    rigging = read_text(
        "package/maskon_core/lib/src/mask_pipeline/stages/stage3_rigging.dart"
    )
    validator = read_text(
        "package/maskon_core/lib/src/mask_pipeline/validators/rigging_validator.dart"
    )
    required = [
        (r"blendshapeCount\s*=\s*52", "shared blendshapeCount constant is 52"),
        (r"expectedWeightCount\s*=\s*52", "bridge frame expects 52 weights"),
        (r"blendshapeManifestBytes", "rigging output carries a blendshape manifest"),
        (r"blendshapeCount\s*>\s*0", "current rigging validator checks positive morph count"),
    ]
    missing = [
        detail
        for pattern, detail in required
        if not has(pattern, constants + "\n" + frame + "\n" + rigging + "\n" + validator)
    ]
    if missing:
        return CheckResult("morph verifier expectations", "FAIL", "; ".join(missing))
    return CheckResult(
        "morph verifier expectations",
        "PASS",
        "Dart-side morph verifier expectations are pinned to ARKit 52 blendshapes.",
    )


def check_auto_rig_scaffolding_markers() -> CheckResult:
    expected = {
        "scripts/auto_rig_full_glb_masks.py": [
            r"mask\.glb",
            r"mask\.rig\.json",
            r"auto[_-]?rig",
        ],
        "scripts/auto_rig_landmark_regions.py": [
            r"landmark",
            r"region",
            r"protected",
        ],
        "scripts/auto_rig_glb_writer.py": [
            r"morphTargetNames|targetNames",
            r"mask\.rig\.json",
            r"WriterResult|writer_report|writerReport",
        ],
        "scripts/auto_rig_quality.py": [
            r"evaluate_auto_rig_quality",
            r"REQUIRED_MORPHS",
            r"previewUnavailable",
        ],
    }
    missing_files: list[str] = []
    missing_markers: list[str] = []
    for relative, patterns in expected.items():
        source = read_text_if_exists(relative)
        if source is None:
            missing_files.append(relative)
            continue
        for pattern in patterns:
            if not has(pattern, source):
                missing_markers.append(f"{relative}: {pattern}")

    if missing_files or missing_markers:
        details = []
        if missing_files:
            details.append("missing files: " + ", ".join(missing_files))
        if missing_markers:
            details.append("missing markers: " + ", ".join(missing_markers))
        return CheckResult("auto-rig scaffolding markers", "FAIL", "; ".join(details))

    return CheckResult(
        "auto-rig scaffolding markers",
        "PASS",
        "Offline auto-rig scripts expose the required release-gate markers.",
    )


def check_mobile_proxy_manifest_writer_markers() -> CheckResult:
    source = read_text("scripts/write_mask_bundle_manifests.py")
    required = [
        (r"PROFILE_CHOICES.*mobile_proxy_morph", "mobile_proxy_morph is an accepted manifest profile"),
        (r"PROFILE_CHOICES.*mobile_local_delta_morph", "mobile_local_delta_morph is an accepted manifest profile"),
        (r"PROFILE_CHOICES.*mobile_local_landmark_delta", "mobile_local_landmark_delta is an accepted manifest profile"),
        (r"PROFILE_CHOICES.*mobile_source_landmark_sparse", "mobile_source_landmark_sparse is an accepted manifest profile"),
        (r'default="mobile_proxy_morph"', "mobile_proxy_morph is the manifest writer default"),
        (r"RELEASE_SIZE_PROFILES\s*=\s*\{[^}]*mobile_proxy_morph[^}]*release", "mobile proxy and release share the 32MB gate"),
        (r"RELEASE_SIZE_PROFILES\s*=\s*\{[^}]*mobile_local_delta_morph", "mobile local delta morph uses the 32MB gate"),
        (r"RELEASE_SIZE_PROFILES\s*=\s*\{[^}]*mobile_local_landmark_delta", "mobile local landmark delta uses the 32MB gate"),
        (r"RELEASE_SIZE_PROFILES\s*=\s*\{[^}]*mobile_source_landmark_sparse", "mobile source landmark sparse uses the 32MB gate"),
        (r"RELEASE_GLB_LIMIT_BYTES\s*=\s*32\s*\*\s*1024\s*\*\s*1024", "32MB mobile release limit is pinned"),
        (r"RUNTIME_GLB_LIMIT_BYTES\s*=\s*96\s*\*\s*1024\s*\*\s*1024", "96MB hard runtime limit is pinned"),
        (r"mask\.rig\.json", "manifest writer can include mask.rig.json"),
        (r"mask\.blendshapes\.bin", "manifest writer can include mobile proxy morph output"),
        (r"canonical_recovery", "canonical_recovery is an accepted manifest profile"),
        (r"hybrid_canonical_overlay", "hybrid_canonical_overlay is an accepted manifest profile"),
        (r"verify_manifest", "manifest writer verifies hash and size after assembly"),
        (r"sha256_file", "manifest writer records sha256"),
    ]
    missing = [detail for pattern, detail in required if not has(pattern, source)]
    if has(r'default="canonical_recovery"', source):
        missing.append("canonical_recovery must not be the default manifest profile")
    if missing:
        return CheckResult("mobile proxy manifest writer markers", "FAIL", "; ".join(missing))
    return CheckResult(
        "mobile proxy manifest writer markers",
        "PASS",
        "Manifest writer defaults to mobile_proxy_morph and covers proxy outputs, canonical recovery, size gates, and hashes.",
    )


def check_pose_runtime_markers() -> CheckResult:
    runtime = read_all_text_under(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core",
        "*.kt",
    )
    required = [
        (r"facialTransformationMatrixes", "MediaPipe facialTransformationMatrixes output is referenced"),
        (r"asset\.root", "Filament GLB root entity is used for pose attachment"),
        (r"FaceLostStatePolicy\s*<\s*EnginePose\s*>", "face-lost hold policy is typed to EnginePose"),
    ]
    missing = [detail for pattern, detail in required if not has(pattern, runtime)]
    if not _has_engine_pose_transform_application(runtime):
        missing.append("TransformManager.setTransform applies the engine pose")
    if missing:
        return CheckResult("pose runtime markers", "FAIL", "; ".join(missing))
    return CheckResult(
        "pose runtime markers",
        "PASS",
        "Runtime source shows pose matrix extraction, root transform application, and EnginePose hold policy.",
    )


def check_runtime_glb_load_guard_markers() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    camera = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "CameraPreviewView.kt"
    )
    required = [
        (r"MAX_RUNTIME_GLB_BYTES\s*:\s*Long\s*=\s*96L\s*\*\s*1024L\s*\*\s*1024L", "96MB hard GLB limit"),
        (r"DEFAULT_RUNTIME_GLB_BYTES\s*:\s*Long\s*=\s*32L\s*\*\s*1024L\s*\*\s*1024L", "32MB default GLB budget"),
        (r"LOAD_REJECTED_TOO_LARGE|LoadRejectedTooLarge", "explicit too-large load state"),
        (r"FileChannel\.MapMode\.READ_ONLY", "mapped GLB load path"),
        (r"catch\s*\(\s*oom\s*:\s*OutOfMemoryError\s*\)", "OutOfMemoryError is handled separately"),
        (r"ExecutorService|newSingleThreadExecutor", "bundle copy/hash runs off the UI thread"),
        (r"sha256", "manifest hash verification is represented"),
        (r"Os\.rename", "atomic bundle replacement is represented"),
    ]
    missing = [detail for pattern, detail in required if not has(pattern, renderer + "\n" + camera)]
    load_glb_match = re.search(r"private\s+fun\s+loadGlb\b(?P<body>.*?)(?:\n\s*fun\s+loadMaskBundle\b)", renderer, re.DOTALL)
    if load_glb_match and "readBytes()" in load_glb_match.group("body"):
        missing.append("loadGlb still uses readBytes()")
    if missing:
        return CheckResult("runtime GLB load guard markers", "FAIL", "; ".join(missing))
    return CheckResult(
        "runtime GLB load guard markers",
        "PASS",
        "Renderer has size guard, mapped loading, OOM-specific handling, async hash copy, and atomic replace markers.",
    )


def check_hybrid_overlay_runtime_route() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    errors: list[str] = []

    def branch_containing(marker: str) -> str | None:
        marker_index = renderer.find(marker)
        if marker_index < 0:
            return None
        start = renderer.rfind("\n        } else if", 0, marker_index)
        if start < 0:
            start = renderer.rfind("\n        if", 0, marker_index)
        end = renderer.find("\n        } else if", marker_index)
        if end < 0:
            end = renderer.find("\n        return result", marker_index)
        return renderer[start:end] if start >= 0 and end >= 0 else None

    for marker in (
        'HYBRID_CANONICAL_OUTER_PROFILE = "hybrid_canonical_outer"',
        'HYBRID_CANONICAL_OVERLAY_PROFILE = "hybrid_canonical_overlay"',
        "HYBRID_CANONICAL_OVERLAY_PROFILES = setOf(",
        'CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE = "canonical_with_attached_extras"',
        'LEGACY_CANONICAL_ONLY_PROFILE = "legacy_canonical_only"',
        "useFullGlbCanonicalOverlay",
    ):
        if marker not in renderer:
            errors.append(f"missing runtime marker: {marker}")

    hybrid_load = branch_containing("profile in HYBRID_CANONICAL_OVERLAY_PROFILES || useFullGlbCanonicalOverlay")
    if not hybrid_load:
        errors.append("hybrid canonical overlay load branch not found")
    else:
        if "setupCanonicalFacePatchGeometry(" not in hybrid_load:
            errors.append("hybrid branch must install canonical face patch geometry")
        if "loadCanonicalWithExtraAttachment" in hybrid_load:
            errors.append("hybrid branch must not load attached-extra sidecars")
        if "hybridCanonicalOuterMode = canonicalReady" not in hybrid_load:
            errors.append("hybrid branch must enable hybridCanonicalOuterMode from canonicalReady")
        if "canonicalWithAttachedExtrasMode = false" not in hybrid_load:
            errors.append("hybrid branch must keep canonicalWithAttachedExtrasMode false")

    setup_face_patch = re.search(
        r"private\s+fun\s+setupCanonicalFacePatchGeometry\b(?P<body>.*?)(?:\n\s*private\s+fun\s+loadCanonicalWithExtraAttachment\b)",
        renderer,
        re.DOTALL,
    )
    if not setup_face_patch:
        errors.append("setupCanonicalFacePatchGeometry not found")
    elif "replaceGlbRenderable = false" not in setup_face_patch.group("body"):
        errors.append("hybrid face patch must not replace the original GLB renderable")

    hybrid_render = re.search(
        r"private\s+fun\s+renderHybridCanonicalOuterFrame\b(?P<body>.*?)(?:\n\s*private\s+fun\s+renderCanonicalWithAttachedExtrasFrame\b)",
        renderer,
        re.DOTALL,
    )
    if not hybrid_render:
        errors.append("renderHybridCanonicalOuterFrame not found")
    else:
        body = hybrid_render.group("body")
        if "extractProxyAttachmentPose" not in body:
            errors.append("hybrid render path missing marker: extractProxyAttachmentPose")
        if "setGlbVisible(false)" not in body:
            errors.append("hybrid render path must hide the original GLB and show only the face patch")
        if "updateLegacyCanonicalPositions(faceResult.faceLandmarks()[0])" not in body:
            errors.append("hybrid render path missing legacy face patch update marker")
        forbidden_render_markers = [
            "renderCanonicalWithAttachedExtrasFrame",
            "updateCanonicalWithAttachedExtrasPositions",
            "loadCanonicalWithExtraAttachment",
            "computeFaceAttachedExtraPosition",
        ]
        for marker in forbidden_render_markers:
            if marker in body:
                errors.append(f"hybrid render path must not use attached-extra path: {marker}")

    fit_root = re.search(
        r"private\s+fun\s+applyHybridCanonicalOuterFitRoot\b(?P<body>.*?)(?:\n\s*private\s+fun\s+solveHybridCanonicalFit\b)",
        renderer,
        re.DOTALL,
    )
    if fit_root:
        body = fit_root.group("body")
        if "solveHybridCanonicalFit(" not in body:
            errors.append("hybrid fit root must solve from fitAnchors")
        if "applyGlbRootTransform(mv, hybridCanonicalFitMatrixScratch)" not in body:
            errors.append("hybrid fit root must apply the fitted GLB root transform")
    elif "fitHybridCanonicalOuterRoot(" not in renderer:
        errors.append("hybrid GLB root fit helper not found")

    solve_fit = re.search(
        r"private\s+fun\s+solveHybridCanonicalFit\b(?P<body>.*?)(?:\n\s*private\s+fun\s+fillHybridCanonicalFitRootMatrix\b)",
        renderer,
        re.DOTALL,
    )
    fill_fit = re.search(
        r"private\s+fun\s+fillHybridCanonicalFitRootMatrix\b(?P<body>.*?)(?:\n\s*private\s+fun\s+maybeLogHybridCanonicalFit\b)",
        renderer,
        re.DOTALL,
    )
    fit_result = re.search(
        r"private\s+class\s+HybridCanonicalFitResult\b(?P<body>.*?)(?:\n\s*private\s+data\s+class\s+LandmarkViewportTransform\b)",
        renderer,
        re.DOTALL,
    )
    fit_contract_text = "\n".join(
        match.group("body")
        for match in (solve_fit, fill_fit, fit_result)
        if match is not None
    )
    if "scaleX" not in fit_contract_text or "scaleY" not in fit_contract_text:
        errors.append("hybrid GLB root fit must expose axis-scaled scaleX/scaleY")
    for marker in HYBRID_CANONICAL_FORBIDDEN_FIT_FRAGMENTS:
        if re.search(rf"\b{re.escape(marker)}\b", fit_contract_text, re.IGNORECASE):
            errors.append(f"hybrid GLB root fit must not use {marker}")

    attached_load = branch_containing("Installing canonical_with_attached_extras geometry")
    if not attached_load:
        errors.append("canonical_with_attached_extras load branch not found")
    else:
        if "loadCanonicalWithExtraAttachment" not in attached_load:
            errors.append("canonical_with_attached_extras branch must keep attached-extra loader")
        if "canonicalWithAttachedExtrasMode = true" not in attached_load:
            errors.append("canonical_with_attached_extras branch must enable its own mode")

    if errors:
        return CheckResult("hybrid overlay runtime route", "FAIL", "; ".join(errors))
    return CheckResult(
        "hybrid overlay runtime route",
        "PASS",
        "Hybrid profiles install only the canonical face patch and keep the original GLB hidden; attached extras remain isolated.",
    )


def _has_engine_pose_transform_application(runtime: str) -> bool:
    if has(r"transformManager\s*\.\s*setTransform\s*\(", runtime):
        return True
    aliases = re.findall(
        r"\b(?:val|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*.*?\.transformManager\b",
        runtime,
    )
    return any(has(rf"\b{re.escape(alias)}\s*\.\s*setTransform\s*\(", runtime) for alias in aliases)


def check_bundle_manifest_and_size_gates() -> CheckResult:
    errors: list[str] = []
    warnings: list[str] = []
    for mask_id in ("pink_hair", "red_hair", RED_HAIR_MV_DEBUG_MASK_ID):
        bundle_dir = MASK_TRYON / mask_id
        manifest_path = bundle_dir / "mask.bundle.json"
        if not manifest_path.is_file():
            errors.append(f"{mask_id}: missing mask.bundle.json")
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        profile = str(manifest.get("profile", "release"))
        red_hair_canonical_acceptance = (
            mask_id == "red_hair"
            and profile == RED_HAIR_ACCEPTANCE_PROFILE
            and manifest.get("morphQuality") == RED_HAIR_ACCEPTANCE_MORPH_QUALITY
        )
        if profile in STRICT_LEGACY_PROFILES and not red_hair_canonical_acceptance:
            warnings.append(f"{mask_id}: {profile} is a recovery profile and must not be used as strict default")
        files = manifest.get("files")
        if not isinstance(files, dict):
            errors.append(f"{mask_id}: manifest files must be an object")
            continue
        if profile == "mobile_proxy_morph":
            missing_mobile_files = sorted(MOBILE_PROXY_REQUIRED_FILES - set(files))
            if missing_mobile_files:
                errors.append(
                    f"{mask_id}: mobile_proxy_morph manifest missing "
                    + ", ".join(missing_mobile_files)
                )
        red_hair_face_patch_only = mask_id == "red_hair" and profile in RED_HAIR_HYBRID_CANONICAL_PROFILES
        mv_debug_face_patch_only = mask_id == RED_HAIR_MV_DEBUG_MASK_ID and (
            profile == RED_HAIR_ACCEPTANCE_PROFILE
            or manifest.get("morphQuality") == FACE_PATCH_ONLY_MORPH_QUALITY
        )
        face_patch_only = red_hair_face_patch_only or mv_debug_face_patch_only
        if face_patch_only:
            required_files = (
                RED_HAIR_MV_DEBUG_RUNTIME_FILES
                if mv_debug_face_patch_only
                else RED_HAIR_CANONICAL_RUNTIME_FILES
            )
            missing_hybrid_files = sorted(required_files - set(files))
            if missing_hybrid_files:
                errors.append(
                    f"{mask_id}: {profile} manifest missing "
                    + ", ".join(missing_hybrid_files)
                )
            unexpected_hybrid_files = sorted(set(files) - required_files)
            if unexpected_hybrid_files:
                errors.append(
                    f"{mask_id}: {profile} manifest must only include face-patch files "
                    + ", ".join(unexpected_hybrid_files)
                )
        if mask_id == "red_hair" and profile == RED_HAIR_LEGACY_CANONICAL_ONLY_PROFILE:
            legacy_required = RED_HAIR_CANONICAL_RUNTIME_FILES - {"mask.rig.json"}
            missing_legacy_files = sorted(legacy_required - set(files))
            if missing_legacy_files:
                errors.append(
                    f"{mask_id}: legacy_canonical_only manifest missing "
                    + ", ".join(missing_legacy_files)
                )
        if profile == RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE:
            missing_local_delta_files = sorted(RED_HAIR_LOCAL_DELTA_REQUIRED_FILES - set(files))
            if missing_local_delta_files:
                errors.append(
                    f"{mask_id}: mobile_local_delta_morph manifest missing "
                    + ", ".join(missing_local_delta_files)
                )
        if profile == RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE:
            missing_landmark_delta_files = sorted(RED_HAIR_LANDMARK_DELTA_REQUIRED_FILES - set(files))
            if missing_landmark_delta_files:
                errors.append(
                    f"{mask_id}: mobile_local_landmark_delta manifest missing "
                    + ", ".join(missing_landmark_delta_files)
                )
        if mask_id == "red_hair" and profile == RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE:
            missing_sparse_files = sorted(RED_HAIR_SOURCE_LANDMARK_SPARSE_REQUIRED_FILES - set(files))
            if missing_sparse_files:
                errors.append(
                    f"{mask_id}: mobile_source_landmark_sparse manifest missing "
                    + ", ".join(missing_sparse_files)
                )
        if mask_id == "red_hair" and profile == RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE:
            missing_attached_extra_files = sorted(
                RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_REQUIRED_FILES - set(files)
            )
            if missing_attached_extra_files:
                errors.append(
                    f"{mask_id}: canonical_with_attached_extras manifest missing "
                    + ", ".join(missing_attached_extra_files)
                )

        if not face_patch_only:
            mask_glb = bundle_dir / "mask.glb"
            if not mask_glb.is_file():
                errors.append(f"{mask_id}: missing mask.glb")
            else:
                size = mask_glb.stat().st_size
                if size > RUNTIME_GLB_LIMIT_BYTES:
                    errors.append(f"{mask_id}: mask.glb {size} exceeds hard limit {RUNTIME_GLB_LIMIT_BYTES}")
                elif profile in RELEASE_SIZE_PROFILES and size > RELEASE_GLB_LIMIT_BYTES:
                    errors.append(f"{mask_id}: {profile} mask.glb {size} exceeds {RELEASE_GLB_LIMIT_BYTES}")
                elif profile in NON_RELEASE_PROFILES.union(STRICT_LEGACY_PROFILES) and size > RELEASE_GLB_LIMIT_BYTES:
                    warnings.append(f"{mask_id}: {profile} mask.glb {size} exceeds release budget")

        for name, raw_spec in files.items():
            if not isinstance(raw_spec, dict):
                errors.append(f"{mask_id}: file spec for {name} must be an object")
                continue
            asset_value = raw_spec.get("asset")
            if isinstance(asset_value, str) and asset_value:
                path = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets" / asset_value
            elif name == "canonical_unlit.filamat":
                path = MASK_TRYON / "canonical_unlit.filamat"
            else:
                path = bundle_dir / name
            if not path.is_file():
                errors.append(f"{mask_id}: manifest file missing {name} -> {path}")
                continue
            expected_bytes = raw_spec.get("bytes")
            expected_sha = raw_spec.get("sha256")
            actual_bytes = path.stat().st_size
            if expected_bytes != actual_bytes:
                errors.append(f"{mask_id}: {name} bytes expected {expected_bytes}, actual {actual_bytes}")
            if expected_sha != sha256_file(path):
                errors.append(f"{mask_id}: {name} sha256 mismatch")

    if errors:
        return CheckResult("bundle manifest and size gates", "FAIL", "; ".join(errors))
    if warnings:
        return CheckResult("bundle manifest and size gates", "WARN", "; ".join(warnings))
    return CheckResult(
        "bundle manifest and size gates",
        "PASS",
        "Runtime bundles have manifest hash/size coverage and fit profile size gates.",
    )


def legacy_canonical_contract_errors(bundle_dir: Path) -> list[str]:
    errors: list[str] = []
    uvs_path = bundle_dir / "mask.uvs.bin"
    parent_map_path = bundle_dir / "mask.parent_map.bin"
    indices_path = bundle_dir / "mask.indices.bin"
    face_path = bundle_dir / "mask.face.jpg"

    for path in (uvs_path, parent_map_path, indices_path, face_path):
        if not path.is_file():
            errors.append(f"missing {path.name}")
    if errors:
        return errors

    uvs_size = uvs_path.stat().st_size
    if uvs_size % 8 != 0:
        errors.append(f"mask.uvs.bin size={uvs_size}, expected float2 records")
        total_vertices = 0
    else:
        total_vertices = uvs_size // 8
        if total_vertices < 468:
            errors.append(f"mask.uvs.bin vertices={total_vertices}, expected at least 468")

    expected_parent_bytes = max(total_vertices - 468, 0) * 8
    parent_size = parent_map_path.stat().st_size
    if total_vertices and parent_size != expected_parent_bytes:
        errors.append(
            f"mask.parent_map.bin size={parent_size}, expected {expected_parent_bytes}"
        )

    indices_size = indices_path.stat().st_size
    if indices_size == 0 or indices_size % 12 != 0:
        errors.append(f"mask.indices.bin size={indices_size}, expected uint32 triangles")

    if face_path.stat().st_size == 0:
        errors.append("mask.face.jpg is empty")
    return errors


def first_string_field(value: dict[str, object], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        raw = value.get(key)
        if isinstance(raw, str) and raw:
            return raw
    return None


def face_patch_view_id(value: dict[str, object]) -> str | None:
    return first_string_field(value, FACE_PATCH_VIEW_ID_KEYS)


def face_patch_views_by_id(value: object) -> dict[str, dict[str, object]] | None:
    if isinstance(value, dict):
        nested = value.get("views")
        if nested is not None:
            return face_patch_views_by_id(nested)
        views: dict[str, dict[str, object]] = {}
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


def validate_face_patch_views(value: object, prefix: str) -> list[str]:
    if value is None:
        return []
    views = face_patch_views_by_id(value)
    if views is None:
        return [f"{prefix} must be a list or object keyed by view id"]

    errors: list[str] = []
    unexpected_views = sorted(set(views) - {"front"})
    if unexpected_views:
        errors.append(
            f"{prefix} must be absent or front-only; found "
            + ", ".join(unexpected_views)
        )
    for view_id, (expected_texture, expected_uv_path) in RED_HAIR_MV_DEBUG_VIEW_FILES.items():
        view = views.get(view_id)
        if view is None:
            continue
        if not isinstance(view, dict):
            errors.append(f"{prefix}.{view_id} must be an object")
            continue

        texture = first_string_field(view, FACE_PATCH_VIEW_TEXTURE_KEYS)
        if texture != expected_texture:
            errors.append(f"{prefix}.{view_id}.texture must be {expected_texture!r}")

        uv_path = first_string_field(view, FACE_PATCH_VIEW_UV_KEYS)
        if uv_path != expected_uv_path:
            errors.append(f"{prefix}.{view_id}.uvPath must be {expected_uv_path!r}")
    return errors


def single_fused_face_patch_contract_errors(bundle_dir: Path) -> list[str]:
    errors = legacy_canonical_contract_errors(bundle_dir)
    for forbidden in sorted(RED_HAIR_MV_DEBUG_FORBIDDEN_RUNTIME_FILES):
        if (bundle_dir / forbidden).exists():
            errors.append(f"side runtime file must not be packaged: {forbidden}")
    if (bundle_dir / "mask.glb").exists():
        errors.append("mask.glb must not be packaged")
    return errors


def check_red_hair_hybrid_canonical_outer_acceptance() -> CheckResult:
    mask_id = "red_hair"
    bundle_dir = MASK_TRYON / mask_id
    errors: list[str] = []

    rig_path = bundle_dir / "mask.rig.json"
    manifest_path = bundle_dir / "mask.bundle.json"
    for path in (rig_path, manifest_path):
        if not path.is_file():
            errors.append(f"{mask_id}: missing {path.name}")
    if errors:
        return CheckResult("red_hair hybrid canonical overlay acceptance", "FAIL", "; ".join(errors))

    rig = json.loads(rig_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    if red_hair_local_delta_acceptance_candidate(rig, manifest):
        return CheckResult(
            "red_hair hybrid canonical overlay acceptance",
            "PASS",
            "red_hair is using the local-delta morph acceptance path; hybrid overlay rule remains available.",
        )
    if red_hair_landmark_delta_acceptance_candidate(rig, manifest):
        return CheckResult(
            "red_hair hybrid canonical overlay acceptance",
            "PASS",
            "red_hair is using the landmark-residual local-delta path; hybrid overlay rule remains available.",
        )
    if red_hair_source_landmark_sparse_acceptance_candidate(rig, manifest):
        return CheckResult(
            "red_hair hybrid canonical overlay acceptance",
            "PASS",
            "red_hair is using the source-landmark sparse path; hybrid overlay rule remains available.",
        )
    if red_hair_canonical_with_attached_extras_candidate(rig, manifest):
        return CheckResult(
            "red_hair hybrid canonical overlay acceptance",
            "FAIL",
            "red_hair must not activate canonical_with_attached_extras; use hybrid_canonical_overlay face-patch-only rendering.",
        )

    if rig.get("profile") not in RED_HAIR_HYBRID_CANONICAL_PROFILES:
        errors.append(
            f"{mask_id}: rig profile={rig.get('profile')!r}, "
            f"expected one of {sorted(RED_HAIR_HYBRID_CANONICAL_PROFILES)!r}"
        )
    if manifest.get("profile") not in RED_HAIR_HYBRID_CANONICAL_PROFILES:
        errors.append(
            f"{mask_id}: manifest profile={manifest.get('profile')!r}, "
            f"expected one of {sorted(RED_HAIR_HYBRID_CANONICAL_PROFILES)!r}"
        )
    if rig.get("morphQuality") != RED_HAIR_ACCEPTANCE_MORPH_QUALITY:
        errors.append(
            f"{mask_id}: rig morphQuality={rig.get('morphQuality')!r}, "
            f"expected {RED_HAIR_ACCEPTANCE_MORPH_QUALITY!r}"
        )
    if manifest.get("morphQuality") != RED_HAIR_ACCEPTANCE_MORPH_QUALITY:
        errors.append(
            f"{mask_id}: manifest morphQuality={manifest.get('morphQuality')!r}, "
            f"expected {RED_HAIR_ACCEPTANCE_MORPH_QUALITY!r}"
        )

    if "landmarkDeformation" in rig:
        errors.append(f"{mask_id}: mask.rig.json must not enable landmarkDeformation")
    if "landmarkResidualRig" in rig:
        errors.append(f"{mask_id}: mask.rig.json must not keep landmarkResidualRig")

    canonical_direct = rig.get("canonicalDirectRig")
    if not isinstance(canonical_direct, dict):
        errors.append(f"{mask_id}: mask.rig.json missing canonicalDirectRig metadata")
    else:
        if canonical_direct.get("baseVertexCount") != 468:
            errors.append(f"{mask_id}: canonicalDirectRig baseVertexCount must be 468")
        if canonical_direct.get("runtimeLandmarks") != 478:
            errors.append(f"{mask_id}: canonicalDirectRig runtimeLandmarks must be 478")
    hybrid = rig.get("hybridCanonicalOuterRig")
    if not isinstance(hybrid, dict):
            errors.append(f"{mask_id}: mask.rig.json missing hybridCanonicalOuterRig metadata")
    else:
        if hybrid.get("facePatchRenderPolicy") != "face_patch_only_glb_hidden":
            errors.append(f"{mask_id}: hybrid facePatchRenderPolicy must be face_patch_only_glb_hidden")
        if hybrid.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
            errors.append(f"{mask_id}: hybrid faceDeformation must be mediapipe_468_direct_vertex_buffer")
        errors.extend(validate_face_patch_frame(
            hybrid.get("facePatchFrame"),
            f"{mask_id}: hybridCanonicalOuterRig.facePatchFrame",
        ))
        if "outerGeometry" in hybrid:
            errors.append(f"{mask_id}: hybridCanonicalOuterRig must not include outerGeometry")

    files = manifest.get("files")
    if not isinstance(files, dict):
        errors.append(f"{mask_id}: manifest files must be an object")
    else:
        missing = sorted(RED_HAIR_CANONICAL_RUNTIME_FILES - set(files))
        if missing:
            errors.append(f"{mask_id}: manifest missing " + ", ".join(missing))
        unexpected = sorted(set(files) - RED_HAIR_CANONICAL_RUNTIME_FILES)
        if unexpected:
            errors.append(f"{mask_id}: manifest must only include face-patch files " + ", ".join(unexpected))
        for forbidden in sorted(RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES):
            if forbidden in files:
                errors.append(f"{mask_id}: manifest must not include {forbidden}")
        for name, raw_spec in files.items():
            if not isinstance(raw_spec, dict):
                errors.append(f"{mask_id}: file spec for {name} must be an object")
                continue
            asset = raw_spec.get("asset")
            path = ASSETS / asset if isinstance(asset, str) and asset else bundle_dir / name
            if not path.is_file():
                errors.append(f"{mask_id}: manifest file missing {name}")
                continue
            if raw_spec.get("bytes") != path.stat().st_size:
                errors.append(f"{mask_id}: {name} byte mismatch")
            if raw_spec.get("sha256") != sha256_file(path):
                errors.append(f"{mask_id}: {name} sha256 mismatch")

    for forbidden in sorted(RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES):
        if (bundle_dir / forbidden).exists():
            errors.append(f"{mask_id}: packaged full-conform file still exists: {forbidden}")
    for forbidden in sorted(RED_HAIR_HYBRID_CANONICAL_FORBIDDEN_FILES):
        if (bundle_dir / forbidden).exists():
            errors.append(f"{mask_id}: packaged GLB/attached-extra file still exists: {forbidden}")
    for contract_error in legacy_canonical_contract_errors(bundle_dir):
        errors.append(f"{mask_id}: {contract_error}")

    if errors:
        return CheckResult("red_hair hybrid canonical overlay acceptance", "FAIL", "; ".join(errors))
    return CheckResult(
        "red_hair hybrid canonical overlay acceptance",
        "PASS",
        "red_hair renders only the canonical 468 face patch and keeps the original GLB hidden.",
    )


def check_red_hair_mv_debug_face_patch_bundle() -> CheckResult:
    mask_id = RED_HAIR_MV_DEBUG_MASK_ID
    bundle_dir = MASK_TRYON / mask_id
    errors: list[str] = []

    rig_path = bundle_dir / "mask.rig.json"
    manifest_path = bundle_dir / "mask.bundle.json"
    for path in (rig_path, manifest_path):
        if not path.is_file():
            errors.append(f"{mask_id}: missing {path.name}")
    if errors:
        return CheckResult("red_hair_mv_debug face patch bundle", "FAIL", "; ".join(errors))

    rig = json.loads(rig_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    if rig.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
        errors.append(
            f"{mask_id}: rig profile={rig.get('profile')!r}, expected {RED_HAIR_ACCEPTANCE_PROFILE!r}"
        )
    if manifest.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
        errors.append(
            f"{mask_id}: manifest profile={manifest.get('profile')!r}, expected {RED_HAIR_ACCEPTANCE_PROFILE!r}"
        )
    if rig.get("morphQuality") != FACE_PATCH_ONLY_MORPH_QUALITY:
        errors.append(
            f"{mask_id}: rig morphQuality={rig.get('morphQuality')!r}, expected {FACE_PATCH_ONLY_MORPH_QUALITY!r}"
        )
    if manifest.get("morphQuality") != FACE_PATCH_ONLY_MORPH_QUALITY:
        errors.append(
            f"{mask_id}: manifest morphQuality={manifest.get('morphQuality')!r}, expected {FACE_PATCH_ONLY_MORPH_QUALITY!r}"
        )

    hybrid = rig.get("hybridCanonicalOuterRig")
    if not isinstance(hybrid, dict):
        errors.append(f"{mask_id}: mask.rig.json missing hybridCanonicalOuterRig metadata")
        hybrid = {}
    else:
        if hybrid.get("facePatchRenderPolicy") != FACE_PATCH_ONLY_MORPH_QUALITY:
            errors.append(f"{mask_id}: hybrid facePatchRenderPolicy must be {FACE_PATCH_ONLY_MORPH_QUALITY}")
        if hybrid.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
            errors.append(f"{mask_id}: hybrid faceDeformation must be mediapipe_468_direct_vertex_buffer")

    face_patch_views = rig.get("facePatchViews")
    if face_patch_views is None and isinstance(hybrid, dict):
        face_patch_views = hybrid.get("facePatchViews")
    errors.extend(validate_face_patch_views(face_patch_views, f"{mask_id}: facePatchViews"))

    files = manifest.get("files")
    if not isinstance(files, dict):
        errors.append(f"{mask_id}: manifest files must be an object")
    else:
        missing = sorted(RED_HAIR_MV_DEBUG_RUNTIME_FILES - set(files))
        if missing:
            errors.append(f"{mask_id}: manifest missing " + ", ".join(missing))
        unexpected = sorted(set(files) - RED_HAIR_MV_DEBUG_RUNTIME_FILES)
        if unexpected:
            errors.append(f"{mask_id}: manifest must only include single fused face-patch files " + ", ".join(unexpected))
        if "mask.glb" in files:
            errors.append(f"{mask_id}: manifest must not include mask.glb")

    for contract_error in single_fused_face_patch_contract_errors(bundle_dir):
        errors.append(f"{mask_id}: {contract_error}")

    if errors:
        return CheckResult("red_hair_mv_debug face patch bundle", "FAIL", "; ".join(errors))
    return CheckResult(
        "red_hair_mv_debug face patch bundle",
        "PASS",
        "red_hair_mv_debug has one fused face-patch asset and no GLB.",
    )


def check_red_hair_full_glb_local_delta_acceptance() -> CheckResult:
    mask_id = "red_hair"
    bundle_dir = MASK_TRYON / mask_id
    rig_path = bundle_dir / "mask.rig.json"
    manifest_path = bundle_dir / "mask.bundle.json"
    glb_path = bundle_dir / "mask.glb"
    rig = json.loads(rig_path.read_text(encoding="utf-8")) if rig_path.is_file() else None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )

    if not red_hair_local_delta_acceptance_candidate(rig, manifest):
        return CheckResult(
            "red_hair full GLB local-delta morph acceptance",
            "PASS",
            "mobile_local_delta_morph is not the active red_hair profile.",
        )

    errors: list[str] = []
    if rig is None:
        errors.append(f"{mask_id}: missing mask.rig.json")
    if manifest is None:
        errors.append(f"{mask_id}: missing mask.bundle.json")

    if "configurePbrOverlayRendering" not in renderer or "setExposure" not in renderer:
        errors.append(f"{mask_id}: PBR source GLB path must configure Filament exposure/post-processing")
    if "maybeInstallPendingSourceLandmarkDeltaGeometry" not in renderer or "mv.progress" not in renderer:
        errors.append(f"{mask_id}: setGeometryAt must wait for gltfio resource readiness")
    if "Source GLB material contract" not in renderer:
        errors.append(f"{mask_id}: source GLB material/attribute contract must be logged")
    if "VertexBuffer.VertexAttribute.COLOR" not in renderer or "VertexBuffer.VertexAttribute.UV1" not in renderer:
        errors.append(f"{mask_id}: source GLB replacement VB must provide gltfio ubershader COLOR and UV1")
    if "replacementAttributes=[POSITION, TANGENTS, COLOR, UV0, UV1]" not in renderer:
        errors.append(f"{mask_id}: source GLB replacement attribute log must include COLOR and UV1")
    if (
        "suppressLocalHoldRecalibration" not in renderer
        or "FaceTrackingVisibility.HOLDING_LAST_STABLE" not in renderer
        or "decision.visibility == FaceTrackingVisibility.VISIBLE" not in renderer
    ):
        errors.append(f"{mask_id}: transient local landmark hold recovery must not restart soft recalibration")
    local_frame = re.search(
        r"private\s+fun\s+renderLocalLandmarkDeltaFrame\b(?P<body>.*?)(?:\n\s*private\s+fun\s+renderHybridCanonicalOuterFrame\b)",
        renderer,
        re.DOTALL,
    )
    if local_frame:
        body = local_frame.group("body")
        if "else if (faceResult == null)" in body and "resetLocalLandmarkDeltaBaseline()" in body:
            errors.append(f"{mask_id}: transient faceResult loss must not reset landmark neutral baseline")
    local_frame = re.search(
        r"private\s+fun\s+renderLocalLandmarkDeltaFrame\b(?P<body>.*?)(?:\n\s*private\s+fun\s+renderHybridCanonicalOuterFrame\b)",
        renderer,
        re.DOTALL,
    )
    if local_frame and "setLegacyCanonicalVisible(true)" in local_frame.group("body"):
        errors.append(f"{mask_id}: mobile_local_landmark_delta must not render canonical patch overlay")
    local_load = re.search(
        r"if\s*\(\s*result\.isSuccess\s*&&\s*profile\s*==\s*MOBILE_LOCAL_LANDMARK_DELTA_PROFILE\s*\)(?P<body>.*?)(?:\n\s*}\s*else\s+if)",
        renderer,
        re.DOTALL,
    )
    if local_load and "setupCanonicalFacePatchGeometry" in local_load.group("body"):
        errors.append(f"{mask_id}: mobile_local_landmark_delta must not install canonical patch geometry")
    setup_source = re.search(
        r"private\s+fun\s+setupSourceLandmarkDeltaGeometry\b(?P<body>.*?)(?:\n\s*private\s+fun\s+singleSourceRenderableEntity\b)",
        renderer,
        re.DOTALL,
    )
    if setup_source:
        body = setup_source.group("body")
        if "buildCanonicalMaterialInstance" in body or "source_unlit.filamat" in body or "mask.source_texture.jpg" in body:
            errors.append(f"{mask_id}: mobile_local_landmark_delta must not use custom unlit material fallback")
        if "RenderableManager.Builder" in body:
            errors.append(f"{mask_id}: mobile_local_landmark_delta must not build a replacement renderable")
        if "setGeometryAt" not in body:
            errors.append(f"{mask_id}: mobile_local_landmark_delta must replace gltfio geometry with setGeometryAt")
        if "mask.source_tangents.bin" not in body:
            errors.append(f"{mask_id}: mobile_local_landmark_delta must upload source tangents")
    if "LightManager.Type.DIRECTIONAL" not in renderer or "installArOverlayKeyLight" not in renderer:
        errors.append(f"{mask_id}: original PBR material path needs AR overlay lighting")
    if not glb_path.is_file():
        errors.append(f"{mask_id}: missing mask.glb")

    if rig is not None:
        if rig.get("profile") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE:
            errors.append(
                f"{mask_id}: rig profile={rig.get('profile')!r}, "
                f"expected {RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if rig.get("morphQuality") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY:
            errors.append(
                f"{mask_id}: rig morphQuality={rig.get('morphQuality')!r}, "
                f"expected {RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        if "landmarkDeformation" in rig:
            errors.append(f"{mask_id}: mask.rig.json must not enable landmarkDeformation")
        if "landmarkResidualRig" in rig:
            errors.append(f"{mask_id}: mask.rig.json must not keep landmarkResidualRig")
        local_delta = rig.get("localDeltaDeformation")
        if not isinstance(local_delta, dict):
            errors.append(f"{mask_id}: mask.rig.json must include localDeltaDeformation")
        elif local_delta.get("directLandmarkVertexOverwrite") is not False:
            errors.append(
                f"{mask_id}: localDeltaDeformation.directLandmarkVertexOverwrite must be false"
            )
        if canonical_direct_overwrite_active(rig):
            errors.append(f"{mask_id}: canonical direct overwrite must not be the active path")
        target_names = rig.get("morphTargetNames")
        target_count = rig.get("targetCount")
        if not (
            isinstance(target_names, list)
            and any(isinstance(name, str) and name for name in target_names)
        ) and not (isinstance(target_count, int) and target_count > 0):
            errors.append(f"{mask_id}: mask.rig.json must record at least one morph target")

    if manifest is not None:
        if manifest.get("profile") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE:
            errors.append(
                f"{mask_id}: manifest profile={manifest.get('profile')!r}, "
                f"expected {RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if manifest.get("morphQuality") != RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY:
            errors.append(
                f"{mask_id}: manifest morphQuality={manifest.get('morphQuality')!r}, "
                f"expected {RED_HAIR_LOCAL_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        files = manifest.get("files")
        if not isinstance(files, dict):
            errors.append(f"{mask_id}: manifest files must be an object")
        else:
            for required in sorted(RED_HAIR_LOCAL_DELTA_REQUIRED_FILES):
                if required not in files:
                    errors.append(f"{mask_id}: manifest missing {required}")
            for forbidden in sorted(RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES):
                if forbidden in files:
                    errors.append(f"{mask_id}: manifest must not include {forbidden}")

    if glb_path.is_file():
        try:
            target_count = glb_max_morph_target_count(glb_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{mask_id}: failed to inspect GLB morph targets: {exc}")
        else:
            if target_count <= 0:
                errors.append(f"{mask_id}: full GLB must contain at least one morph target")
        try:
            has_unlit = glb_has_unlit_material(glb_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{mask_id}: failed to inspect GLB material extensions: {exc}")
        else:
            if not has_unlit:
                errors.append(
                    f"{mask_id}: local-delta full GLB must use KHR_materials_unlit "
                    "so it renders with color in the transparent AR overlay scene"
                )

    for forbidden in sorted(RED_HAIR_FORBIDDEN_FULL_CONFORM_FILES):
        if (bundle_dir / forbidden).exists():
            errors.append(f"{mask_id}: packaged legacy full-conform file still exists: {forbidden}")

    if errors:
        return CheckResult("red_hair full GLB local-delta morph acceptance", "FAIL", "; ".join(errors))
    return CheckResult(
        "red_hair full GLB local-delta morph acceptance",
        "PASS",
        "red_hair uses full GLB morph targets with matching profile/morphQuality and no active canonical overwrite path.",
    )


def check_red_hair_landmark_delta_acceptance() -> CheckResult:
    mask_id = "red_hair"
    bundle_dir = MASK_TRYON / mask_id
    rig_path = bundle_dir / "mask.rig.json"
    manifest_path = bundle_dir / "mask.bundle.json"
    rig = json.loads(rig_path.read_text(encoding="utf-8")) if rig_path.is_file() else None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None

    if not red_hair_landmark_delta_acceptance_candidate(rig, manifest):
        return CheckResult(
            "red_hair landmark residual local-delta acceptance",
            "PASS",
            "mobile_local_landmark_delta is not the active red_hair profile.",
        )

    errors: list[str] = []
    if rig is None:
        errors.append(f"{mask_id}: missing mask.rig.json")
    if manifest is None:
        errors.append(f"{mask_id}: missing mask.bundle.json")

    if rig is not None:
        if rig.get("profile") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE:
            errors.append(
                f"{mask_id}: rig profile={rig.get('profile')!r}, "
                f"expected {RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if rig.get("morphQuality") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY:
            errors.append(
                f"{mask_id}: rig morphQuality={rig.get('morphQuality')!r}, "
                f"expected {RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        local_delta = rig.get("localDeltaDeformation")
        if not isinstance(local_delta, dict):
            errors.append(f"{mask_id}: mask.rig.json must include localDeltaDeformation")
        else:
            if local_delta.get("type") != "source_glb_landmark_residual_468":
                errors.append(
                    f"{mask_id}: localDeltaDeformation.type must be source_glb_landmark_residual_468"
                )
            if local_delta.get("geometryUpdateMode") != "gltfio_set_geometry_at":
                errors.append(
                    f"{mask_id}: localDeltaDeformation.geometryUpdateMode must be gltfio_set_geometry_at"
                )
            if local_delta.get("directLandmarkVertexOverwrite") is not False:
                errors.append(
                    f"{mask_id}: localDeltaDeformation.directLandmarkVertexOverwrite must be false"
                )
            if local_delta.get("baseVertexCount") != 468:
                errors.append(f"{mask_id}: localDeltaDeformation.baseVertexCount must be 468")
            if local_delta.get("sourceVertexCount") is None:
                errors.append(f"{mask_id}: localDeltaDeformation.sourceVertexCount must be recorded")
        if canonical_direct_overwrite_active(rig):
            errors.append(f"{mask_id}: canonical direct overwrite must not be the active path")

    if manifest is not None:
        if manifest.get("profile") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE:
            errors.append(
                f"{mask_id}: manifest profile={manifest.get('profile')!r}, "
                f"expected {RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE!r}"
            )
        if manifest.get("morphQuality") != RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY:
            errors.append(
                f"{mask_id}: manifest morphQuality={manifest.get('morphQuality')!r}, "
                f"expected {RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        files = manifest.get("files")
        if not isinstance(files, dict):
            errors.append(f"{mask_id}: manifest files must be an object")
        else:
            for required in sorted(RED_HAIR_LANDMARK_DELTA_REQUIRED_FILES):
                if required not in files:
                    errors.append(f"{mask_id}: manifest missing {required}")
            for forbidden in sorted(RED_HAIR_LANDMARK_DELTA_FORBIDDEN_FILES):
                if forbidden in files:
                    errors.append(f"{mask_id}: manifest must not include canonical patch file {forbidden}")

    glb_path = bundle_dir / "mask.glb"
    base_path = bundle_dir / "mask.base_positions.bin"
    weights_path = bundle_dir / "mask.deform_weights.bin"
    source_map_path = bundle_dir / "mask.landmark_source_map.bin"
    source_uvs_path = bundle_dir / "mask.source_uvs.bin"
    source_tangents_path = bundle_dir / "mask.source_tangents.bin"
    source_indices_path = bundle_dir / "mask.source_indices.bin"
    if all(path.is_file() for path in (glb_path, base_path, weights_path, source_map_path, source_uvs_path, source_tangents_path, source_indices_path)):
        try:
            vertex_count, index_count = glb_first_primitive_counts(glb_path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{mask_id}: failed to inspect source GLB primitive: {exc}")
            vertex_count = 0
            index_count = 0
        if vertex_count > 0:
            if base_path.stat().st_size != vertex_count * 3 * 4:
                errors.append(f"{mask_id}: mask.base_positions.bin must contain sourceVertexCount float3 values")
            if weights_path.stat().st_size != vertex_count * 4:
                errors.append(f"{mask_id}: mask.deform_weights.bin must contain one float per source vertex")
            if source_uvs_path.stat().st_size != vertex_count * 2 * 4:
                errors.append(f"{mask_id}: mask.source_uvs.bin must contain sourceVertexCount float2 values")
            if source_tangents_path.stat().st_size != vertex_count * 4 * 2:
                errors.append(f"{mask_id}: mask.source_tangents.bin must contain sourceVertexCount SHORT4 values")
        if index_count > 0 and source_indices_path.stat().st_size != index_count * 4:
            errors.append(f"{mask_id}: mask.source_indices.bin must contain source GLB uint32 indices")
        if source_map_path.stat().st_size != 468 * 4:
            errors.append(f"{mask_id}: mask.landmark_source_map.bin must contain 468 uint32 values")
        try:
            base = read_float32_values(base_path)
            weights = read_float32_values(weights_path)
            source_map = read_uint32_values(source_map_path)
        except (OSError, ValueError, struct.error) as exc:
            errors.append(f"{mask_id}: failed to inspect source landmark sidecars: {exc}")
        else:
            if base and not any(abs(base[index]) > 1e-8 for index in range(2, len(base), 3)):
                errors.append(f"{mask_id}: mask.base_positions.bin must not be a flat z=0 canonical plane")
            if not any(weight == 0.0 for weight in weights):
                errors.append(f"{mask_id}: mask.deform_weights.bin must include fixed boundary weights")
            if sum(1 for weight in weights if weight > 0.0) < 468:
                errors.append(f"{mask_id}: mask.deform_weights.bin must move at least 468 mapped source vertices")
            if len(source_map) == 468:
                if len(set(source_map)) != 468:
                    errors.append(f"{mask_id}: mask.landmark_source_map.bin must map to 468 unique source vertices")
                if vertex_count > 0 and any(value >= vertex_count for value in source_map):
                    errors.append(f"{mask_id}: mask.landmark_source_map.bin contains out-of-range source vertex")
    else:
        for path in (base_path, weights_path, source_map_path, source_uvs_path, source_tangents_path, source_indices_path):
            if not path.is_file():
                errors.append(f"{mask_id}: missing {path.name}")

    for stale in sorted(RED_HAIR_LANDMARK_DELTA_FORBIDDEN_FILES):
        if (bundle_dir / stale).exists():
            errors.append(f"{mask_id}: stale canonical patch file still exists: {stale}")

    if errors:
        return CheckResult("red_hair landmark residual local-delta acceptance", "FAIL", "; ".join(errors))
    return CheckResult(
        "red_hair landmark residual local-delta acceptance",
        "PASS",
        "red_hair uses 468 landmark residual sidecars and disables absolute vertex overwrite.",
    )


def check_red_hair_source_landmark_sparse_acceptance() -> CheckResult:
    mask_id = "red_hair"
    bundle_dir = MASK_TRYON / mask_id
    rig_path = bundle_dir / "mask.rig.json"
    manifest_path = bundle_dir / "mask.bundle.json"
    rig = json.loads(rig_path.read_text(encoding="utf-8")) if rig_path.is_file() else None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None

    if not red_hair_source_landmark_sparse_acceptance_candidate(rig, manifest):
        return CheckResult(
            "red_hair source landmark sparse acceptance",
            "PASS",
            "mobile_source_landmark_sparse is not the active red_hair profile.",
        )

    errors: list[str] = []
    if rig is None:
        errors.append(f"{mask_id}: missing mask.rig.json")
    if manifest is None:
        errors.append(f"{mask_id}: missing mask.bundle.json")

    if rig is not None:
        if rig.get("profile") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE:
            errors.append(
                f"{mask_id}: rig profile={rig.get('profile')!r}, "
                f"expected {RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE!r}"
            )
        if rig.get("morphQuality") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY:
            errors.append(
                f"{mask_id}: rig morphQuality={rig.get('morphQuality')!r}, "
                f"expected {RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY!r}"
            )

    files = manifest.get("files") if manifest is not None else None
    if not isinstance(files, dict):
        errors.append(f"{mask_id}: manifest files must be an object")
    else:
        if manifest.get("profile") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE:
            errors.append(
                f"{mask_id}: manifest profile={manifest.get('profile')!r}, "
                f"expected {RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE!r}"
            )
        if manifest.get("morphQuality") != RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY:
            errors.append(
                f"{mask_id}: manifest morphQuality={manifest.get('morphQuality')!r}, "
                f"expected {RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_MORPH_QUALITY!r}"
            )
        for required in sorted(RED_HAIR_SOURCE_LANDMARK_SPARSE_REQUIRED_FILES):
            raw_spec = files.get(required)
            if not isinstance(raw_spec, dict):
                errors.append(f"{mask_id}: manifest missing {required}")
                continue
            path = bundle_dir / required
            expected_bytes = raw_spec.get("bytes")
            expected_sha = raw_spec.get("sha256")
            if not path.is_file():
                errors.append(f"{mask_id}: missing {required}")
                continue
            if expected_bytes != path.stat().st_size:
                errors.append(f"{mask_id}: {required} manifest bytes mismatch")
            if not isinstance(expected_sha, str) or expected_sha != sha256_file(path):
                errors.append(f"{mask_id}: {required} manifest sha256 mismatch")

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
    if all(path.is_file() for path in (glb_path, *sidecars)):
        try:
            vertex_count, index_count = glb_first_primitive_counts(glb_path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{mask_id}: failed to inspect source GLB primitive: {exc}")
            vertex_count = 0
            index_count = 0
        if vertex_count > 0:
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
                    errors.append(
                        f"{mask_id}: {name} size={actual_size}, expected {expected_size}"
                    )
        try:
            source_indices = read_uint32_values(source_indices_path)
            deform_weights = read_float32_values(deform_weights_path)
            offsets = read_uint32_values(sparse_offsets_path)
            sparse_indices = read_uint32_values(sparse_indices_path)
            sparse_weights = read_float32_values(sparse_weights_path)
        except (OSError, ValueError, struct.error) as exc:
            errors.append(f"{mask_id}: failed to inspect sparse sidecars: {exc}")
        else:
            if len(sparse_indices) != len(sparse_weights):
                errors.append(
                    f"{mask_id}: sparse index/weight count mismatch "
                    f"({len(sparse_indices)} != {len(sparse_weights)})"
                )
            if offsets and offsets[0] != 0:
                errors.append(f"{mask_id}: sparse vertex offsets must start at 0")
            if any(current > next_value for current, next_value in zip(offsets, offsets[1:])):
                errors.append(f"{mask_id}: sparse vertex offsets must be monotonic")
            if offsets and offsets[-1] != len(sparse_indices):
                errors.append(
                    f"{mask_id}: final sparse vertex offset={offsets[-1]}, "
                    f"entries={len(sparse_indices)}"
                )
            if any(index >= 468 for index in sparse_indices):
                errors.append(f"{mask_id}: sparse landmark index out of 0..467 range")
            if vertex_count > 0 and any(index >= vertex_count for index in source_indices):
                errors.append(f"{mask_id}: source index out of source vertex range")
            if not all(math.isfinite(weight) for weight in sparse_weights):
                errors.append(f"{mask_id}: sparse landmark weights must be finite")
            if not deform_weights:
                errors.append(f"{mask_id}: deform weights must not be empty")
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
                    errors.append(f"{mask_id}: deform weights must be finite ({weight_stats})")
                if any(weight < 0.0 or weight > 1.0 for weight in finite_deform_weights):
                    errors.append(f"{mask_id}: deform weights must be in 0..1 ({weight_stats})")
                if zero_weight_count <= 0:
                    errors.append(f"{mask_id}: deform weights must pin non-face vertices ({weight_stats})")
                if positive_weight_count < 468:
                    errors.append(f"{mask_id}: deform weights must move at least 468 vertices ({weight_stats})")
    else:
        for path in (glb_path, *sidecars):
            if not path.is_file():
                errors.append(f"{mask_id}: missing {path.name}")

    if errors:
        return CheckResult("red_hair source landmark sparse acceptance", "FAIL", "; ".join(errors))
    return CheckResult(
        "red_hair source landmark sparse acceptance",
        "PASS",
        "red_hair sparse source-landmark sidecars match manifest hashes, sizes, offset order, index ranges, and finite weights.",
    )


def check_mobile_proxy_topology_gates() -> CheckResult:
    errors: list[str] = []
    for mask_id in ("pink_hair", "red_hair"):
        if mask_id == "red_hair":
            manifest_path = MASK_TRYON / mask_id / "mask.bundle.json"
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest.get("profile") in {
                    RED_HAIR_ACCEPTANCE_PROFILE,
                    RED_HAIR_LOCAL_DELTA_ACCEPTANCE_PROFILE,
                    RED_HAIR_LANDMARK_DELTA_ACCEPTANCE_PROFILE,
                    RED_HAIR_SOURCE_LANDMARK_SPARSE_ACCEPTANCE_PROFILE,
                    RED_HAIR_CANONICAL_WITH_ATTACHED_EXTRAS_PROFILE,
                }:
                    continue
        report_path = MASK_TRYON / mask_id / "proxy_build_report.json"
        regions_path = MASK_TRYON / mask_id / "generated_regions.json"
        if not report_path.is_file():
            errors.append(f"{mask_id}: missing proxy_build_report.json")
            continue
        if not regions_path.is_file():
            errors.append(f"{mask_id}: missing generated_regions.json")
            continue
        report = json.loads(report_path.read_text(encoding="utf-8"))
        regions = json.loads(regions_path.read_text(encoding="utf-8"))
        gate = report.get("topologyGate")
        if not isinstance(gate, dict) or gate.get("passed") is not True:
            errors.append(f"{mask_id}: proxy topology gate did not pass")
        topology = report.get("topology")
        if not isinstance(topology, dict):
            errors.append(f"{mask_id}: missing topology metrics")
            continue
        component_count = int(topology.get("componentCount", -1))
        unused_vertices = int(topology.get("unusedVertexCount", -1))
        largest_ratio = float(topology.get("largestComponentRatio", 0.0))
        edge = topology.get("edgeLength", {})
        edge_p95 = (
            float(edge.get("p95NormalizedByBboxDiagonal", 1.0))
            if isinstance(edge, dict)
            else 1.0
        )
        if component_count > MOBILE_PROXY_MAX_COMPONENTS:
            errors.append(f"{mask_id}: componentCount={component_count}")
        if unused_vertices > MOBILE_PROXY_MAX_UNUSED_VERTICES:
            errors.append(f"{mask_id}: unusedVertexCount={unused_vertices}")
        if largest_ratio < MOBILE_PROXY_MIN_LARGEST_COMPONENT_RATIO:
            errors.append(f"{mask_id}: largestComponentRatio={largest_ratio:.4f}")
        if edge_p95 > MOBILE_PROXY_MAX_EDGE_P95_BBOX_RATIO:
            errors.append(f"{mask_id}: edge p95 normalized={edge_p95:.4f}")
        bind = regions.get("bindCalibration")
        alignment = bind.get("axisAlignment") if isinstance(bind, dict) else None
        if alignment != MOBILE_PROXY_REQUIRED_AXIS_ALIGNMENT:
            errors.append(f"{mask_id}: bind axisAlignment={alignment!r}")

    if errors:
        return CheckResult("mobile proxy topology gates", "FAIL", "; ".join(errors))
    return CheckResult(
        "mobile proxy topology gates",
        "PASS",
        "Proxy GLBs are single-component, compact, and free of unused vertices.",
    )


def check_red_hair_default_try_on_mask() -> CheckResult:
    flutter = read_text("lib/screens/camera/mask_try_on_screen.dart")
    native = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt"
    )
    missing: list[str] = []
    if not has(r"_selectedMask\s*=\s*'red_hair'", flutter):
        missing.append("Flutter selected mask default is not red_hair")
    if not has(r'DEFAULT_MASK_ID\s*=\s*"red_hair"', native):
        missing.append("native PlatformView default mask id is not red_hair")
    if missing:
        return CheckResult("red_hair default try-on mask", "FAIL", "; ".join(missing))
    return CheckResult(
        "red_hair default try-on mask",
        "PASS",
        "Flutter and native PlatformView defaults both enter try-on with red_hair.",
    )


def check_canonical_texture_loader_preserves_pixels() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    match = re.search(
        r"private\s+fun\s+loadJpgAsTexture\b(?P<body>.*?)(?:\n\s*private\s+fun\s+\w+)",
        renderer,
        re.DOTALL,
    )
    if not match:
        return CheckResult(
            "canonical texture loader preserves pixels",
            "FAIL",
            "MaskFilamentRenderer.loadJpgAsTexture was not found.",
        )
    body = match.group("body")
    forbidden = [
        "TARGET_TEXTURE_LUMINANCE",
        "MAX_TEXTURE_EXPOSURE",
        "TEXTURE_BACKGROUND_THRESHOLD",
        "val exposure",
        "* exposure",
        "Texture.InternalFormat.SRGB8_A8",
    ]
    present = [marker for marker in forbidden if marker in body]
    if present:
        return CheckResult(
            "canonical texture loader preserves pixels",
            "FAIL",
            "loadJpgAsTexture must upload decoded RGB unchanged as raw RGBA8; mutation/color-space markers: "
            + ", ".join(present),
        )
    if "Texture.InternalFormat.RGBA8" not in body:
        return CheckResult(
            "canonical texture loader preserves pixels",
            "FAIL",
            "loadJpgAsTexture must use Texture.InternalFormat.RGBA8 for raw JPG color matching.",
        )
    return CheckResult(
        "canonical texture loader preserves pixels",
        "PASS",
        "Canonical JPG texture upload uses raw RGBA8 without CPU-side exposure or luminance mutation.",
    )


def check_canonical_direct_landmarks_use_raw_landmarks() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    match = re.search(
        r"private\s+fun\s+updateLegacyCanonicalPositions\b"
        r"(?P<body>.*?)"
        r"(?:\n\s*private\s+fun\s+updateCanonicalWithAttachedExtras\b)",
        renderer,
        re.DOTALL,
    )
    if not match:
        return CheckResult(
            "canonical direct landmarks use raw 468 coordinates",
            "FAIL",
            "MaskFilamentRenderer.updateLegacyCanonicalPositions was not found.",
        )
    body = match.group("body")
    forbidden = [
        "latestLandmarkViewportTransform.get()",
        "viewportTransform.mapX(lm.x())",
        "viewportTransform.mapY(lm.y())",
        "viewportTransform.mapZ(lm.z())",
    ]
    present = [marker for marker in forbidden if marker in body]
    if present:
        return CheckResult(
            "canonical direct landmarks use raw 468 coordinates",
            "FAIL",
            "Direct 468 overwrite must not apply viewport transform; found: "
            + ", ".join(present),
        )

    raw_assignments = [
        (
            "raw lm.x() to working-space x",
            r"val\s+x\s*=\s*lm\.x\(\)",
            r"arr\[i\s*\*\s*3\]\s*=\s*\((?:x|lm\.x\(\))\s*\*\s*2f\s*-\s*1f\)\s*\*\s*COORD_SCALE_X",
        ),
        (
            "raw lm.y() to working-space y",
            r"val\s+y\s*=\s*lm\.y\(\)",
            r"arr\[i\s*\*\s*3\s*\+\s*1\]\s*=\s*\(1f\s*-\s*(?:y|lm\.y\(\))\s*\*\s*2f\)\s*\*\s*COORD_SCALE_Y",
        ),
        (
            "raw lm.z() to working-space z",
            r"val\s+z\s*=\s*lm\.z\(\)",
            r"arr\[i\s*\*\s*3\s*\+\s*2\]\s*=\s*-\s*(?:z|lm\.z\(\))\s*\*\s*COORD_SCALE_X",
        ),
    ]
    missing = [
        label
        for label, raw_pattern, assignment_pattern in raw_assignments
        if not has(raw_pattern, body) or not has(assignment_pattern, body)
    ]
    if missing:
        return CheckResult(
            "canonical direct landmarks use raw 468 coordinates",
            "FAIL",
            "Direct 468 overwrite must convert raw MediaPipe landmarks into working-space; missing: "
            + ", ".join(missing),
        )
    return CheckResult(
        "canonical direct landmarks use raw 468 coordinates",
        "PASS",
        "Direct canonical base vertices convert raw lm.x/lm.y/lm.z into working-space without viewport mapX/mapY/mapZ.",
    )


def check_canonical_direct_overlay_uses_orthographic_projection() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/"
        "MaskFilamentRenderer.kt"
    )
    required = [
        "private fun configureFrameCamera",
        "canonicalWithAttachedExtrasMode || legacyCanonicalMode",
        "hybridCanonicalOuterMode",
        "Camera.Projection.ORTHO",
        "-COORD_SCALE_X.toDouble()",
        "COORD_SCALE_X.toDouble()",
        "-COORD_SCALE_Y.toDouble()",
        "COORD_SCALE_Y.toDouble()",
    ]
    missing = [marker for marker in required if marker not in renderer]
    if missing:
        return CheckResult(
            "canonical direct overlay uses orthographic projection",
            "FAIL",
            "Canonical direct overlay must project normalized landmarks linearly; missing: "
            + ", ".join(missing),
        )
    return CheckResult(
        "canonical direct overlay uses orthographic projection",
        "PASS",
        "Canonical direct overlay maps MediaPipe normalized landmarks through an orthographic camera.",
    )


CHECKS = [
    check_478_468_separation,
    check_mirror_left_right_controls,
    check_face_lost_hold_then_hide,
    check_expression_qa_names,
    check_morph_verifier_expectations,
    check_auto_rig_scaffolding_markers,
    check_mobile_proxy_manifest_writer_markers,
    check_pose_runtime_markers,
    check_runtime_glb_load_guard_markers,
    check_hybrid_overlay_runtime_route,
    check_bundle_manifest_and_size_gates,
    check_red_hair_hybrid_canonical_outer_acceptance,
    check_red_hair_mv_debug_face_patch_bundle,
    check_red_hair_full_glb_local_delta_acceptance,
    check_red_hair_landmark_delta_acceptance,
    check_red_hair_source_landmark_sparse_acceptance,
    check_mobile_proxy_topology_gates,
    check_red_hair_default_try_on_mask,
    check_canonical_texture_loader_preserves_pixels,
    check_canonical_direct_landmarks_use_raw_landmarks,
    check_canonical_direct_overlay_uses_orthographic_projection,
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run static MaskOn QA checks.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat WARN results as failures.",
    )
    args = parser.parse_args()

    results = [check() for check in CHECKS]
    for result in results:
        print(f"[{result.status}] {result.name}: {result.detail}")

    failed = [r for r in results if r.status == "FAIL" or (args.strict and r.status == "WARN")]
    if failed:
        print(f"\n{len(failed)} static QA check(s) require attention.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

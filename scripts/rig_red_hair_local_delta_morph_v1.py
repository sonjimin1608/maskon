#!/usr/bin/env python3
"""Bake red_hair POSITION-only local morph targets into a full GLB.

This generator intentionally writes only GLB-local morph targets and metadata.
It does not create mask.blendshapes.bin or package files into Android assets.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
ANDROID_ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
DEFAULT_SOURCE = ANDROID_ASSETS / "sample_masks" / "red_hair.glb"
RED_HAIR_ASSET_DIR = ANDROID_ASSETS / "mask_tryon" / "red_hair"

GENERATOR = "scripts/rig_red_hair_local_delta_morph_v1.py"
PROFILE = "mobile_local_delta_morph"
MORPH_QUALITY = "red_hair_full_glb_local_delta_v1"
FRONT_AXIS = "+X"
MOVED_VERTEX_EPSILON = 1e-8
DEFAULT_BIND_LOCAL_SCALE = 0.21528077439803076
DEFAULT_BIND_TARGET_FACE_WIDTH_METERS = 0.19
EXPRESSION_DELTA_STRENGTH = 3.0
JAW_OPEN_LIMIT_RATIO = 0.22
MOUTH_LIMIT_RATIO = 0.18
EYE_LIMIT_RATIO = 0.11
BROW_LIMIT_RATIO = 0.12
PREVIOUS_BIND_RIG_CANDIDATES = (
    RED_HAIR_ASSET_DIR / "mask.rig.json",
    ROOT / "build" / "generated_rigs" / "red_hair" / "overlay_tmp" / "mask.rig.json",
    ROOT / "build" / "generated_rigs" / "red_hair" / "expression_v1_xfront_package" / "mask.rig.json",
    ROOT / "build" / "generated_rigs" / "red_hair" / "expression_v1_package" / "mask.rig.json",
)

TARGET_NAMES = (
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
    "browInnerUp",
    "browDownLeft",
    "browDownRight",
)


@dataclass(frozen=True, slots=True)
class FaceFrame:
    min_xyz: tuple[float, float, float]
    max_xyz: tuple[float, float, float]
    center: tuple[float, float, float]
    size: tuple[float, float, float]
    half_width: float
    half_height: float
    half_depth: float
    scale: float


@dataclass(frozen=True, slots=True)
class VertexInfo:
    x_norm: float
    y_norm: float
    z_norm: float
    multiplier: float
    hard_protected: bool
    hair: bool
    border: bool
    silhouette: bool


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Bake red_hair full-GLB local POSITION morph targets.",
    )
    parser.add_argument(
        "--source",
        "--input",
        dest="source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="Input red_hair GLB. Defaults to package sample_masks/red_hair.glb.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory that receives mask.glb, mask.rig.json, and mask.bundle.json.",
    )
    parser.add_argument(
        "--keep-normalized",
        action="store_true",
        help="Keep the temporary normalized GLB when meshopt decoding is needed.",
    )
    args = parser.parse_args(argv)

    source = args.source.resolve()
    output_dir = args.output_dir.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)

    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / "_work"
    normalized_source = _normalize_source_if_needed(source, work_dir)
    try:
        summary = _write_local_delta_bundle(
            source_glb=normalized_source,
            original_source=source,
            output_dir=output_dir,
            keep_normalized=args.keep_normalized,
        )
    finally:
        if not args.keep_normalized:
            shutil.rmtree(work_dir, ignore_errors=True)

    _verify_generated_bundle(output_dir)
    _assert_no_blendshape_sidecar(output_dir)

    print(f"[ok] source={source}")
    print(f"[ok] outputDir={output_dir}")
    print("[ok] morphTargets=" + ",".join(TARGET_NAMES))
    print(f"[ok] profile={PROFILE}")
    print(f"[ok] morphQuality={MORPH_QUALITY}")
    print(f"[ok] vertexCount={summary['vertexCount']}")
    return 0


def _normalize_source_if_needed(source: Path, work_dir: Path) -> Path:
    if not _has_meshopt_compression(source):
        return source
    work_dir.mkdir(parents=True, exist_ok=True)
    output = work_dir / "red_hair.normalized.glb"
    completed = subprocess.run(
        [_npx_command(), "--yes", "@gltf-transform/cli", "copy", str(source), str(output)],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError("failed to normalize meshopt GLB: " + message)
    if not output.is_file():
        raise FileNotFoundError(f"normalized GLB was not written: {output}")
    return output


def _npx_command() -> str:
    command = shutil.which("npx.cmd") or shutil.which("npx") or shutil.which("npx.ps1")
    if command is None:
        raise FileNotFoundError("npx was not found on PATH; required for meshopt GLB input")
    return command


def _has_meshopt_compression(path: Path) -> bool:
    gltf = _read_glb_json(path)
    if "EXT_meshopt_compression" in gltf.get("extensionsUsed", []):
        return True
    for view in gltf.get("bufferViews", []):
        if not isinstance(view, dict):
            continue
        extensions = view.get("extensions")
        if isinstance(extensions, dict) and "EXT_meshopt_compression" in extensions:
            return True
    return False


def _read_glb_json(path: Path) -> dict[str, Any]:
    import struct

    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"not a GLB file: {path}")
    offset = 12
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
        offset += 8
        chunk = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == b"JSON":
            value = json.loads(chunk.decode("utf-8").rstrip("\x00").rstrip())
            if not isinstance(value, dict):
                raise ValueError("GLB JSON root must be an object")
            return value
    raise ValueError(f"GLB JSON chunk missing: {path}")


def _write_local_delta_bundle(
    *,
    source_glb: Path,
    original_source: Path,
    output_dir: Path,
    keep_normalized: bool,
) -> dict[str, Any]:
    sys.path.insert(0, str(SCRIPTS))
    from auto_rig_glb_writer import (  # noqa: PLC0415
        OWNER_PREFIX,
        _Glb,
        _mesh_hash,
        _target_manifest_hash,
        _target_names_for,
        _writer_owned_names,
    )

    glb = _Glb(source_glb)
    refs = glb.primitive_refs()
    if len(refs) != 1:
        raise ValueError(f"red_hair local-delta v1 expects one mesh primitive, got {len(refs)}")
    ref = refs[0]
    position_accessor = ref.primitive.get("attributes", {}).get("POSITION")
    if not isinstance(position_accessor, int):
        raise ValueError("input GLB primitive has no POSITION accessor")

    positions = glb.read_vec3_accessor(position_accessor)
    vertex_count = len(positions)
    frame = _face_frame(positions)
    infos = [_classify_vertex(position, frame) for position in positions]
    region_counts = _region_counts(infos)
    existing_targets = ref.primitive.get("targets", [])
    if existing_targets is None:
        existing_targets = []
    if not isinstance(existing_targets, list):
        raise ValueError("GLB primitive targets must be a list")

    existing_names = _target_names_for(ref, len(existing_targets))
    kept_targets, kept_names = _kept_existing_targets(
        ref=ref,
        existing_targets=existing_targets,
        existing_names=existing_names,
        writer_owned_names=_writer_owned_names(ref, existing_names),
    )
    ref.primitive["targets"] = kept_targets

    generated_records: list[dict[str, Any]] = []
    stats_by_target: dict[str, Any] = {}
    for control_name in TARGET_NAMES:
        deltas = _deltas_for_target(control_name, infos, frame)
        stats = _delta_stats(deltas, infos)
        if stats["protectedMaxDelta"] != 0.0:
            raise ValueError(f"{control_name}: protected vertices received non-zero deltas")

        accessor_index = glb.append_vec3_accessor(
            deltas,
            name=f"{OWNER_PREFIX}{control_name}.POSITION",
        )
        target_index = len(ref.primitive["targets"])
        ref.primitive["targets"].append({"POSITION": accessor_index})
        kept_names.append(control_name)
        stats_by_target[control_name] = stats
        generated_records.append(
            {
                "controlName": control_name,
                "morphTargetName": control_name,
                "ownerName": f"{OWNER_PREFIX}{control_name}",
                "ownerPrefix": OWNER_PREFIX,
                "targetIndex": target_index,
                "attribute": "POSITION",
                "deltaSpace": "local",
                "vertexCount": vertex_count,
                "stats": stats,
            }
        )

    _write_target_names(ref, kept_names, OWNER_PREFIX)
    _force_unlit_materials(glb.gltf)
    mesh_hash = f"sha256:{_mesh_hash(glb, ref)}"
    target_manifest_hash = f"sha256:{_target_manifest_hash(glb, ref)}"
    output_glb = output_dir / "mask.glb"
    output_rig = output_dir / "mask.rig.json"
    output_glb.write_bytes(glb.to_bytes())

    rig = _build_rig_metadata(
        source=original_source,
        normalized_source=source_glb,
        ref=ref,
        vertex_count=vertex_count,
        face_count=_face_count(glb, ref),
        frame=frame,
        region_counts=region_counts,
        generated_records=generated_records,
        stats_by_target=stats_by_target,
        preserved_target_names=kept_names[: len(kept_names) - len(TARGET_NAMES)],
        mesh_hash=mesh_hash,
        target_manifest_hash=target_manifest_hash,
        target_count=len(ref.primitive["targets"]),
        keep_normalized=keep_normalized,
    )
    _write_json(output_rig, rig)
    _write_json(output_dir / "mask.bundle.json", _build_manifest(output_dir))
    return {"vertexCount": vertex_count}


def _force_unlit_materials(gltf: dict[str, Any]) -> None:
    materials = gltf.get("materials", [])
    if not isinstance(materials, list) or not materials:
        return

    extensions_used = gltf.setdefault("extensionsUsed", [])
    if isinstance(extensions_used, list) and "KHR_materials_unlit" not in extensions_used:
        extensions_used.append("KHR_materials_unlit")

    for material in materials:
        if not isinstance(material, dict):
            continue
        extensions = material.setdefault("extensions", {})
        if isinstance(extensions, dict):
            extensions.setdefault("KHR_materials_unlit", {})


def _kept_existing_targets(
    *,
    ref: Any,
    existing_targets: Sequence[Any],
    existing_names: Sequence[str],
    writer_owned_names: set[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    generated_names = set(TARGET_NAMES)
    kept_targets: list[dict[str, Any]] = []
    kept_names: list[str] = []
    for index, target in enumerate(existing_targets):
        if not isinstance(target, dict):
            raise ValueError(f"target {index} must be an object")
        name = existing_names[index] if index < len(existing_names) else f"target_{index}"
        if name in generated_names and name not in writer_owned_names:
            raise ValueError(f"existing non-generated morph target conflicts with {name}")
        if name in writer_owned_names or name.startswith("maskon.generated."):
            continue
        kept_targets.append(target)
        kept_names.append(name)
    return kept_targets, kept_names


def _write_target_names(ref: Any, target_names: list[str], owner_prefix: str) -> None:
    extras = ref.primitive.get("extras")
    if not isinstance(extras, dict):
        extras = {}
        ref.primitive["extras"] = extras
    extras["targetNames"] = target_names
    extras["maskonGeneratedMorphTargets"] = list(TARGET_NAMES)
    extras["maskonGeneratedOwnerPrefix"] = owner_prefix
    extras["maskonGeneratedDeltaSpace"] = "local_position"

    mesh_extras = ref.mesh.get("extras")
    if not isinstance(mesh_extras, dict):
        mesh_extras = {}
        ref.mesh["extras"] = mesh_extras
    mesh_extras["targetNames"] = target_names
    mesh_extras["maskonGeneratedMorphTargets"] = list(TARGET_NAMES)


def _face_count(glb: Any, ref: Any) -> int:
    index_accessor = ref.primitive.get("indices")
    if not isinstance(index_accessor, int) or ref.primitive.get("mode", 4) != 4:
        return 0
    return glb.accessor_count(index_accessor) // 3


def _face_frame(positions: Sequence[tuple[float, float, float]]) -> FaceFrame:
    min_xyz = tuple(min(position[axis] for position in positions) for axis in range(3))
    max_xyz = tuple(max(position[axis] for position in positions) for axis in range(3))
    center = tuple((min_xyz[axis] + max_xyz[axis]) * 0.5 for axis in range(3))
    size = tuple(max_xyz[axis] - min_xyz[axis] for axis in range(3))
    return FaceFrame(
        min_xyz=min_xyz,
        max_xyz=max_xyz,
        center=center,
        size=size,
        half_width=max(size[2] * 0.5, 1e-6),
        half_height=max(size[1] * 0.5, 1e-6),
        half_depth=max(size[0] * 0.5, 1e-6),
        scale=max(size[1], 1e-6),
    )


def _classify_vertex(position: tuple[float, float, float], frame: FaceFrame) -> VertexInfo:
    x_norm = (position[2] - frame.center[2]) / frame.half_width
    y_norm = (position[1] - frame.center[1]) / frame.half_height
    z_norm = (position[0] - frame.center[0]) / frame.half_depth
    oval_distance = math.sqrt((x_norm / 0.62) ** 2 + ((y_norm + 0.08) / 0.78) ** 2)

    hair = y_norm > 0.52 and abs(x_norm) > 0.12
    border = y_norm < -0.78 or abs(x_norm) > 0.82
    silhouette = oval_distance > 1.0 or z_norm < -0.55
    hard = hair or border or silhouette
    if hard:
        multiplier = 0.0
    elif oval_distance > 0.82:
        t = max(0.0, min(1.0, (1.0 - oval_distance) / 0.18))
        multiplier = t * t * (3.0 - 2.0 * t)
    else:
        multiplier = 1.0

    return VertexInfo(
        x_norm=x_norm,
        y_norm=y_norm,
        z_norm=z_norm,
        multiplier=multiplier,
        hard_protected=hard,
        hair=hair,
        border=border,
        silhouette=silhouette,
    )


def _region_counts(infos: Sequence[VertexInfo]) -> dict[str, int]:
    return {
        "vertexCount": len(infos),
        "active": sum(1 for info in infos if info.multiplier > 0.0),
        "protected": sum(1 for info in infos if info.hard_protected),
        "hair": sum(1 for info in infos if info.hair),
        "border": sum(1 for info in infos if info.border),
        "silhouette": sum(1 for info in infos if info.silhouette),
    }


def _deltas_for_target(
    name: str,
    infos: Sequence[VertexInfo],
    frame: FaceFrame,
) -> list[tuple[float, float, float]]:
    return [
        _clamp_delta(_strengthen_delta(_raw_delta(name, info, frame)), frame.scale, _target_limit(name))
        if info.multiplier > 0.0
        else (0.0, 0.0, 0.0)
        for info in infos
    ]


def _strengthen_delta(delta: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        delta[0] * EXPRESSION_DELTA_STRENGTH,
        delta[1] * EXPRESSION_DELTA_STRENGTH,
        delta[2] * EXPRESSION_DELTA_STRENGTH,
    )


def _raw_delta(name: str, info: VertexInfo, frame: FaceFrame) -> tuple[float, float, float]:
    scale = frame.scale
    x = info.x_norm
    y = info.y_norm
    multiplier = info.multiplier

    def gaussian(cx: float, cy: float, rx: float, ry: float) -> float:
        return math.exp(-0.5 * (((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))

    dx = dy = dz = 0.0
    if name == "jawOpen":
        dy += -0.055 * scale * gaussian(0.0, -0.55, 0.46, 0.22)
        dy += -0.035 * scale * gaussian(0.0, -0.34, 0.30, 0.12)
        dy += 0.012 * scale * gaussian(0.0, -0.25, 0.28, 0.10)
    elif name == "mouthSmileLeft":
        corner = gaussian(-0.22, -0.30, 0.16, 0.13)
        cheek = gaussian(-0.34, -0.08, 0.22, 0.18)
        dx += -0.018 * scale * corner - 0.010 * scale * cheek
        dy += 0.035 * scale * corner + 0.018 * scale * cheek
    elif name == "mouthSmileRight":
        corner = gaussian(0.22, -0.30, 0.16, 0.13)
        cheek = gaussian(0.34, -0.08, 0.22, 0.18)
        dx += 0.018 * scale * corner + 0.010 * scale * cheek
        dy += 0.035 * scale * corner + 0.018 * scale * cheek
    elif name == "mouthFrownLeft":
        corner = gaussian(-0.22, -0.30, 0.17, 0.13)
        dx += -0.008 * scale * corner
        dy += -0.030 * scale * corner - 0.010 * scale * gaussian(-0.10, -0.30, 0.22, 0.12)
    elif name == "mouthFrownRight":
        corner = gaussian(0.22, -0.30, 0.17, 0.13)
        dx += 0.008 * scale * corner
        dy += -0.030 * scale * corner - 0.010 * scale * gaussian(0.10, -0.30, 0.22, 0.12)
    elif name == "mouthPucker":
        mouth = gaussian(0.0, -0.30, 0.34, 0.15)
        dx += -math.copysign(0.014 * scale * mouth * min(abs(x) / 0.35, 1.0), x)
        dz += 0.020 * scale * mouth
    elif name == "eyeBlinkLeft":
        dy += -0.022 * scale * gaussian(-0.23, 0.17, 0.18, 0.055)
        dy += 0.012 * scale * gaussian(-0.23, 0.09, 0.18, 0.055)
    elif name == "eyeBlinkRight":
        dy += -0.022 * scale * gaussian(0.23, 0.17, 0.18, 0.055)
        dy += 0.012 * scale * gaussian(0.23, 0.09, 0.18, 0.055)
    elif name == "eyeWideLeft":
        dy += 0.022 * scale * gaussian(-0.23, 0.17, 0.18, 0.055)
        dy += -0.010 * scale * gaussian(-0.23, 0.09, 0.18, 0.055)
    elif name == "eyeWideRight":
        dy += 0.022 * scale * gaussian(0.23, 0.17, 0.18, 0.055)
        dy += -0.010 * scale * gaussian(0.23, 0.09, 0.18, 0.055)
    elif name == "browInnerUp":
        dy += 0.030 * scale * (
            gaussian(-0.12, 0.30, 0.15, 0.10)
            + gaussian(0.12, 0.30, 0.15, 0.10)
        )
    elif name == "browDownLeft":
        dy += -0.024 * scale * gaussian(-0.24, 0.29, 0.22, 0.11)
    elif name == "browDownRight":
        dy += -0.024 * scale * gaussian(0.24, 0.29, 0.22, 0.11)
    else:
        raise ValueError(f"unsupported target: {name}")

    return (dz * multiplier, dy * multiplier, dx * multiplier)


def _target_limit(name: str) -> float:
    if name == "jawOpen":
        return JAW_OPEN_LIMIT_RATIO
    if name.startswith("eye"):
        return EYE_LIMIT_RATIO
    if name.startswith("brow"):
        return BROW_LIMIT_RATIO
    return MOUTH_LIMIT_RATIO


def _clamp_delta(
    delta: tuple[float, float, float],
    scale: float,
    limit_ratio: float,
) -> tuple[float, float, float]:
    limit = max(scale * limit_ratio, 1e-8)
    length = _length(delta)
    if length <= limit:
        return delta
    factor = limit / length
    return (delta[0] * factor, delta[1] * factor, delta[2] * factor)


def _delta_stats(
    deltas: Sequence[tuple[float, float, float]],
    infos: Sequence[VertexInfo],
) -> dict[str, Any]:
    moved = 0
    total = 0.0
    max_delta = 0.0
    protected_max = 0.0
    for delta, info in zip(deltas, infos):
        length = _length(delta)
        total += length
        max_delta = max(max_delta, length)
        if length > MOVED_VERTEX_EPSILON:
            moved += 1
        if info.hard_protected:
            protected_max = max(protected_max, length)
    return {
        "maxDelta": max_delta,
        "meanDelta": total / len(deltas) if deltas else 0.0,
        "movedVertices": moved,
        "movedRatio": moved / len(deltas) if deltas else 0.0,
        "protectedMaxDelta": protected_max,
    }


def _length(delta: Sequence[float]) -> float:
    return math.sqrt(float(delta[0]) ** 2 + float(delta[1]) ** 2 + float(delta[2]) ** 2)


def _build_rig_metadata(
    *,
    source: Path,
    normalized_source: Path,
    ref: Any,
    vertex_count: int,
    face_count: int,
    frame: FaceFrame,
    region_counts: dict[str, int],
    generated_records: list[dict[str, Any]],
    stats_by_target: dict[str, Any],
    preserved_target_names: list[str],
    mesh_hash: str,
    target_manifest_hash: str,
    target_count: int,
    keep_normalized: bool,
) -> dict[str, Any]:
    normalized_from_source = normalized_source.resolve() != source.resolve()
    bind_calibration = _red_hair_bind_calibration()
    local_delta_deformation = {
        "schemaVersion": 1,
        "type": "full_glb_position_only_local_deltas",
        "sourcePositionBasis": "input_primitive_POSITION",
        "morphTargetAttribute": "POSITION",
        "targetEncoding": "gltf_local_delta",
        "syntheticDeterministicDeltas": True,
        "runtimeSidecarsUsed": False,
        "maskBlendshapesBinGenerated": False,
        "directLandmarkVertexOverwrite": False,
        "sourceMesh": {
            "vertexCount": vertex_count,
            "faceCount": face_count,
            "bounds": {
                "min": list(frame.min_xyz),
                "max": list(frame.max_xyz),
                "size": list(frame.size),
            },
        },
        "regionCounts": region_counts,
        "generationStats": {
            "deltaStrengthMultiplier": EXPRESSION_DELTA_STRENGTH,
            "targetCount": len(TARGET_NAMES),
            "targets": stats_by_target,
        },
    }
    return {
        "schemaVersion": 1,
        "generatedBy": GENERATOR,
        "profile": PROFILE,
        "morphQuality": MORPH_QUALITY,
        "shapePreserving": True,
        "deltaSpace": "local_position",
        "axisAlignment": "identityYUp",
        "frontAxis": FRONT_AXIS,
        "localScale": bind_calibration["localScale"],
        "bindCalibration": bind_calibration,
        "sourceGlb": str(source),
        "sourceGlbSha256": sha256_file(source),
        "sourceNormalization": {
            "meshoptDecoded": normalized_from_source,
            "normalizedSourceRetained": bool(normalized_from_source and keep_normalized),
            "normalizedSourceGlb": str(normalized_source)
            if normalized_from_source and keep_normalized
            else None,
        },
        "nodeName": ref.node_name,
        "meshName": ref.mesh_name,
        "meshIndex": ref.mesh_index,
        "primitiveIndex": ref.primitive_index,
        "vertexCount": vertex_count,
        "targetCount": target_count,
        "meshHash": mesh_hash,
        "targetManifestHash": target_manifest_hash,
        "targetNames": preserved_target_names + list(TARGET_NAMES),
        "morphTargetNames": list(TARGET_NAMES),
        "morphTargets": generated_records,
        "renderableMorphBindings": [
            {
                "nodeName": ref.node_name,
                "meshName": ref.mesh_name,
                "meshIndex": ref.mesh_index,
                "primitiveIndex": ref.primitive_index,
                "targetNames": list(TARGET_NAMES),
            }
        ],
        "morphDeltaLimitPolicy": {
            "default": {"maxDeltaRatio": MOUTH_LIMIT_RATIO},
            "jawOpen": {"maxDeltaRatio": JAW_OPEN_LIMIT_RATIO},
            "eye": {"maxDeltaRatio": EYE_LIMIT_RATIO},
            "brow": {"maxDeltaRatio": BROW_LIMIT_RATIO},
            "silhouette": {"maxDelta": 0.0},
            "hair": {"maxDelta": 0.0},
            "border": {"maxDelta": 0.0},
            "decoration": {"maxDelta": 0.0},
        },
        "protectedZeroDelta": {
            "status": "enforced",
            "regions": ["hair", "border", "silhouette"],
            "maxDelta": 0.0,
        },
        "localDeltaDeformation": local_delta_deformation,
        "localDeltaMorph": local_delta_deformation,
    }


def _red_hair_bind_calibration() -> dict[str, Any]:
    fallback_bind: dict[str, Any] | None = None
    for rig_path in PREVIOUS_BIND_RIG_CANDIDATES:
        bind = _read_bind_calibration(rig_path)
        if bind is None:
            continue
        if bind.get("orientationCorrection") == "rotateY-90deg":
            return bind
        fallback_bind = fallback_bind or bind
    return fallback_bind or _default_red_hair_bind_calibration()


def _read_bind_calibration(rig_path: Path) -> dict[str, Any] | None:
    if not rig_path.is_file():
        return None
    try:
        rig = json.loads(rig_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(rig, dict):
        return None
    bind = rig.get("bindCalibration")
    if not isinstance(bind, dict) or not _is_valid_column_major_matrix(bind.get("matrixColumnMajor")):
        return None
    local_scale = _positive_float(bind.get("localScale")) or _positive_float(rig.get("localScale"))
    target_face_width = _positive_float(bind.get("targetFaceWidthMeters"))
    normalized = json.loads(json.dumps(bind))
    normalized["axisAlignment"] = "identityYUp"
    normalized["frontAxis"] = FRONT_AXIS
    normalized["orientationCorrection"] = normalized.get("orientationCorrection") or "rotateY-90deg"
    normalized["localScale"] = local_scale or DEFAULT_BIND_LOCAL_SCALE
    normalized["targetFaceWidthMeters"] = target_face_width or DEFAULT_BIND_TARGET_FACE_WIDTH_METERS
    normalized["status"] = normalized.get("status") or "generated"
    return normalized


def _default_red_hair_bind_calibration() -> dict[str, Any]:
    scale = DEFAULT_BIND_LOCAL_SCALE
    return {
        "axisAlignment": "identityYUp",
        "engineFrame": {
            "forward": [0.0, 0.0, 1.0],
            "right": [1.0, 0.0, 0.0],
            "up": [0.0, 1.0, 0.0],
        },
        "frontAxis": FRONT_AXIS,
        "localScale": scale,
        "localTranslation": [0.0, 0.0, 0.0],
        "matrixColumnMajor": [
            0.0,
            0.0,
            scale,
            0.0,
            0.0,
            scale,
            0.0,
            0.0,
            -scale,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
        ],
        "orientationCorrection": "rotateY-90deg",
        "sourceFrame": {
            "forward": [1.0, 0.0, 0.0],
            "right": [0.0, 0.0, -1.0],
            "up": [0.0, 1.0, 0.0],
        },
        "status": "generated",
        "targetFaceWidthMeters": DEFAULT_BIND_TARGET_FACE_WIDTH_METERS,
    }


def _is_valid_column_major_matrix(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 16
        and all(isinstance(item, (int, float)) and math.isfinite(float(item)) for item in value)
    )


def _positive_float(value: Any) -> float | None:
    if not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number > 0.0 and math.isfinite(number) else None


def _build_manifest(output_dir: Path) -> dict[str, Any]:
    files = {}
    for name in ("mask.glb", "mask.rig.json"):
        path = output_dir / name
        if not path.is_file():
            raise FileNotFoundError(path)
        files[name] = {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
    return {
        "bundleVersion": 1,
        "maskId": "red_hair",
        "profile": PROFILE,
        "morphQuality": MORPH_QUALITY,
        "generatedBy": GENERATOR,
        "files": files,
        "sidecars": {
            "mask.blendshapes.bin": False,
        },
    }


def _verify_generated_bundle(output_dir: Path) -> None:
    command = [
        sys.executable,
        str(SCRIPTS / "verify_full_glb_morph_readiness.py"),
        str(output_dir),
        "--strict",
    ]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    output = (completed.stdout + completed.stderr).strip()
    if output:
        print(output)
    if completed.returncode != 0:
        raise RuntimeError(f"generated bundle verifier failed: {output_dir}")


def _assert_no_blendshape_sidecar(output_dir: Path) -> None:
    forbidden = output_dir / "mask.blendshapes.bin"
    if forbidden.exists():
        raise RuntimeError(f"forbidden sidecar exists: {forbidden}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

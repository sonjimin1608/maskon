#!/usr/bin/env python3
"""Bake a conservative expression rig into the red_hair Tripo GLB.

This is intentionally red_hair-only.  It keeps the runtime contract simple:
the output GLB receives 13 POSITION-only morph targets that the existing
mobile_proxy_morph renderer can drive through RenderableManager.setMorphWeights.
Legacy 468 sidecars remain compatibility files and are not used as the source
of expression deformation for this rig.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
ANDROID_ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
RED_HAIR_ASSET_DIR = ANDROID_ASSETS / "mask_tryon" / "red_hair"
DEFAULT_ASSET_GLB = RED_HAIR_ASSET_DIR / "mask.glb"
DEFAULT_RIG_JSON = RED_HAIR_ASSET_DIR / "mask.rig.json"
TRIPO_DIR = ROOT / "build" / "tripo_generated" / "red_hair"

PROFILE = "mobile_proxy_morph"
MORPH_QUALITY = "tripo_lowpoly_cage_baked_v1"
SOURCE_TASK_ID = "63ba4605-3c41-435a-865b-7fde34469b3e"
FRONT_AXIS = "+X"
EXPECTED_VERTEX_COUNT = 13_726
EXPECTED_FACE_COUNT = 11_546
MAX_OUTPUT_BYTES = 10 * 1024 * 1024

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


@dataclass(frozen=True)
class FaceFrame:
    min_xyz: tuple[float, float, float]
    max_xyz: tuple[float, float, float]
    center: tuple[float, float, float]
    size: tuple[float, float, float]
    half_width: float
    half_height: float
    half_depth: float
    scale: float


@dataclass(frozen=True)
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
    parser = argparse.ArgumentParser(description="Bake red_hair expression morphs.")
    parser.add_argument(
        "--source",
        type=Path,
        help="red_hair source GLB. Defaults to packaged red_hair/mask.glb.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Directory for generated mask.glb and mask.rig.json.",
    )
    parser.add_argument(
        "--package",
        action="store_true",
        help="After temp verification, atomically replace packaged red_hair mask.glb/rig/manifest.",
    )
    parser.add_argument(
        "--keep-normalized",
        action="store_true",
        help="Keep the normalized glTF-transform copy for inspection.",
    )
    args = parser.parse_args(argv)

    sys.path.insert(0, str(SCRIPTS))
    source = (args.source or _default_source()).resolve()
    _require_red_hair_source(source)

    output_dir = (args.output_dir or Path(tempfile.mkdtemp(prefix="red_hair_rig_v1_"))).resolve()
    work_dir = output_dir / "_work"
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        normalized_source = _normalize_source_if_needed(source, work_dir)
        regions = _build_cage_delta_regions(normalized_source)
        output_glb = output_dir / "mask.glb"
        output_rig = output_dir / "mask.rig.json"
        _write_rigged_output(
            source_glb=normalized_source,
            original_source=source,
            regions=regions,
            output_glb=output_glb,
            output_rig=output_rig,
        )
        _verify_generated_bundle(output_dir, strict=False)

        if args.package:
            _package_generated_outputs(output_dir)
            _verify_generated_bundle(RED_HAIR_ASSET_DIR, strict=True)

        if not args.keep_normalized:
            shutil.rmtree(work_dir, ignore_errors=True)
    except Exception as exc:  # noqa: BLE001 - CLI should print concise failure.
        print(f"[error] {exc}", file=sys.stderr)
        return 1

    print(f"[ok] source={source}")
    print(f"[ok] outputDir={output_dir}")
    print("[ok] morphTargets=" + ",".join(TARGET_NAMES))
    print(f"[ok] morphQuality={MORPH_QUALITY}")
    if args.package:
        print(f"[ok] packaged={RED_HAIR_ASSET_DIR}")
    return 0


def _default_source() -> Path:
    candidates = sorted(
        TRIPO_DIR.glob("tripo_*.glb"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if candidates:
        return candidates[0]
    if DEFAULT_ASSET_GLB.is_file():
        return DEFAULT_ASSET_GLB
    raise FileNotFoundError(
        f"no red_hair source GLB found: {DEFAULT_ASSET_GLB} or {TRIPO_DIR / 'tripo_*.glb'}"
    )


def _require_red_hair_source(source: Path) -> None:
    source = source.resolve()
    allowed_asset = DEFAULT_ASSET_GLB.resolve()
    allowed_tripo_dir = TRIPO_DIR.resolve()
    if source == allowed_asset:
        return
    if source.parent == allowed_tripo_dir and source.name.startswith("tripo_") and source.suffix == ".glb":
        return
    raise ValueError("this generator is scoped to packaged/build red_hair GLBs only")


def _normalize_source_if_needed(source: Path, work_dir: Path) -> Path:
    if not _has_meshopt_compression(source):
        return source

    output = work_dir / "red_hair.normalized.glb"
    command = [
        _npx_command(),
        "--yes",
        "@gltf-transform/cli",
        "copy",
        str(source),
        str(output),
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
    if completed.returncode != 0:
        stderr = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError("failed to normalize meshopt GLB with gltf-transform: " + stderr)
    if not output.is_file():
        raise FileNotFoundError(f"normalized GLB was not written: {output}")
    return output


def _npx_command() -> str:
    command = shutil.which("npx.cmd") or shutil.which("npx") or shutil.which("npx.ps1")
    if command is None:
        raise FileNotFoundError("npx was not found on PATH; required to decode EXT_meshopt_compression")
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


def _build_cage_delta_regions(source_glb: Path) -> dict[str, Any]:
    from auto_rig_glb_utils import (  # noqa: PLC0415
        get_accessor_f32_vec3,
        get_accessor_indices,
        iter_mesh_primitives,
        load_glb,
    )

    document = load_glb(source_glb)
    refs = list(iter_mesh_primitives(document))
    if len(refs) != 1:
        raise ValueError(f"red_hair v1 expects one mesh primitive, got {len(refs)}")
    ref = refs[0]
    primitive = ref.primitive
    attributes = primitive.get("attributes", {})
    position_accessor = attributes.get("POSITION")
    index_accessor = primitive.get("indices")
    if not isinstance(position_accessor, int) or not isinstance(index_accessor, int):
        raise ValueError("red_hair v1 requires POSITION and indexed triangles")

    positions = [
        (float(row[0]), float(row[1]), float(row[2]))
        for row in get_accessor_f32_vec3(document, position_accessor)
    ]
    indices = list(get_accessor_indices(document, index_accessor))
    face_count = len(indices) // 3
    if len(positions) != EXPECTED_VERTEX_COUNT:
        raise ValueError(f"unexpected red_hair vertex count {len(positions)}")
    if face_count != EXPECTED_FACE_COUNT:
        raise ValueError(f"unexpected red_hair face count {face_count}")

    frame = _face_frame(positions)
    infos = [_classify_vertex(position, frame) for position in positions]
    morph_deltas = {
        name: _deltas_for_target(name, infos, frame)
        for name in TARGET_NAMES
    }
    protected_indices = [index for index, info in enumerate(infos) if info.hard_protected]
    if not protected_indices:
        raise ValueError("protected region generation produced no protected vertices")
    active_count = len(positions) - len(protected_indices)
    if active_count < int(len(positions) * 0.15):
        raise ValueError(f"active vertex count too small: {active_count}")

    return {
        "generator": "scripts/rig_red_hair_expression_v1.py",
        "morphQuality": MORPH_QUALITY,
        "frontAxis": FRONT_AXIS,
        "sourceMesh": {
            "tripoTaskId": SOURCE_TASK_ID,
            "vertexCount": len(positions),
            "faceCount": face_count,
            "sourceBounds": {
                "min": list(frame.min_xyz),
                "max": list(frame.max_xyz),
            },
        },
        "semanticRegions": {
            "protected": protected_indices,
            "hair": [i for i, info in enumerate(infos) if info.hair],
            "border": [i for i, info in enumerate(infos) if info.border],
            "silhouette": [i for i, info in enumerate(infos) if info.silhouette],
            "decoration": [],
        },
        "morphDeltas": morph_deltas,
        "generationStats": _generation_stats(morph_deltas, protected_indices),
    }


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


def _deltas_for_target(name: str, infos: Sequence[VertexInfo], frame: FaceFrame) -> list[tuple[float, float, float]]:
    return [
        _clamp_delta(_raw_delta(name, info, frame), frame.scale, _target_limit(name))
        if info.multiplier > 0.0
        else (0.0, 0.0, 0.0)
        for info in infos
    ]


def _raw_delta(name: str, info: VertexInfo, frame: FaceFrame) -> tuple[float, float, float]:
    s = frame.scale
    x = info.x_norm
    y = info.y_norm
    m = info.multiplier

    def g(cx: float, cy: float, rx: float, ry: float) -> float:
        return math.exp(-0.5 * (((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))

    dx = dy = dz = 0.0
    if name == "jawOpen":
        dy += -0.055 * s * g(0.0, -0.55, 0.46, 0.22)
        dy += -0.035 * s * g(0.0, -0.34, 0.30, 0.12)
        dy += 0.012 * s * g(0.0, -0.25, 0.28, 0.10)
    elif name == "mouthSmileLeft":
        corner = g(-0.22, -0.30, 0.16, 0.13)
        cheek = g(-0.34, -0.08, 0.22, 0.18)
        dx += -0.018 * s * corner - 0.010 * s * cheek
        dy += 0.035 * s * corner + 0.018 * s * cheek
    elif name == "mouthSmileRight":
        corner = g(0.22, -0.30, 0.16, 0.13)
        cheek = g(0.34, -0.08, 0.22, 0.18)
        dx += 0.018 * s * corner + 0.010 * s * cheek
        dy += 0.035 * s * corner + 0.018 * s * cheek
    elif name == "mouthFrownLeft":
        corner = g(-0.22, -0.30, 0.17, 0.13)
        dx += -0.008 * s * corner
        dy += -0.030 * s * corner - 0.010 * s * g(-0.10, -0.30, 0.22, 0.12)
    elif name == "mouthFrownRight":
        corner = g(0.22, -0.30, 0.17, 0.13)
        dx += 0.008 * s * corner
        dy += -0.030 * s * corner - 0.010 * s * g(0.10, -0.30, 0.22, 0.12)
    elif name == "mouthPucker":
        mouth = g(0.0, -0.30, 0.34, 0.15)
        dx += -math.copysign(0.014 * s * mouth * min(abs(x) / 0.35, 1.0), x)
        dz += 0.020 * s * mouth
    elif name == "eyeBlinkLeft":
        dy += -0.022 * s * g(-0.23, 0.17, 0.18, 0.055)
        dy += 0.012 * s * g(-0.23, 0.09, 0.18, 0.055)
    elif name == "eyeBlinkRight":
        dy += -0.022 * s * g(0.23, 0.17, 0.18, 0.055)
        dy += 0.012 * s * g(0.23, 0.09, 0.18, 0.055)
    elif name == "eyeWideLeft":
        dy += 0.022 * s * g(-0.23, 0.17, 0.18, 0.055)
        dy += -0.010 * s * g(-0.23, 0.09, 0.18, 0.055)
    elif name == "eyeWideRight":
        dy += 0.022 * s * g(0.23, 0.17, 0.18, 0.055)
        dy += -0.010 * s * g(0.23, 0.09, 0.18, 0.055)
    elif name == "browInnerUp":
        dy += 0.030 * s * (g(-0.12, 0.30, 0.15, 0.10) + g(0.12, 0.30, 0.15, 0.10))
    elif name == "browDownLeft":
        dy += -0.024 * s * g(-0.24, 0.29, 0.22, 0.11)
    elif name == "browDownRight":
        dy += -0.024 * s * g(0.24, 0.29, 0.22, 0.11)
    else:
        raise ValueError(f"unsupported target: {name}")

    return (dz * m, dy * m, dx * m)


def _target_limit(name: str) -> float:
    if name == "jawOpen":
        return 0.075
    if name.startswith("eye") or name.startswith("brow"):
        return 0.040
    return 0.060


def _clamp_delta(delta: tuple[float, float, float], scale: float, limit_ratio: float) -> tuple[float, float, float]:
    limit = max(scale * limit_ratio, 1e-8)
    length = math.sqrt(delta[0] ** 2 + delta[1] ** 2 + delta[2] ** 2)
    if length <= limit:
        return delta
    factor = limit / length
    return (delta[0] * factor, delta[1] * factor, delta[2] * factor)


def _generation_stats(
    morph_deltas: dict[str, list[tuple[float, float, float]]],
    protected_indices: Sequence[int],
) -> dict[str, Any]:
    protected = set(protected_indices)
    by_target: dict[str, Any] = {}
    max_protected = 0.0
    for name, deltas in morph_deltas.items():
        magnitudes = [_length(delta) for delta in deltas]
        protected_magnitudes = [magnitudes[index] for index in protected if index < len(magnitudes)]
        max_protected = max(max_protected, max(protected_magnitudes, default=0.0))
        by_target[name] = {
            "maxDelta": max(magnitudes, default=0.0),
            "movedVertices": sum(1 for value in magnitudes if value > 1e-8),
            "protectedMaxDelta": max(protected_magnitudes, default=0.0),
        }
    if max_protected != 0.0:
        raise ValueError(f"hard protected vertices received non-zero delta: {max_protected}")
    return {
        "targetCount": len(morph_deltas),
        "protectedVertexCount": len(protected_indices),
        "hardProtectedMaxDelta": max_protected,
        "targets": by_target,
    }


def _length(delta: Sequence[float]) -> float:
    return math.sqrt(float(delta[0]) ** 2 + float(delta[1]) ** 2 + float(delta[2]) ** 2)


def _write_rigged_output(
    *,
    source_glb: Path,
    original_source: Path,
    regions: dict[str, Any],
    output_glb: Path,
    output_rig: Path,
) -> None:
    from auto_rig_glb_writer import write_rigged_glb  # noqa: PLC0415

    result = write_rigged_glb(
        source_glb=source_glb,
        regions=regions,
        output_glb=output_glb,
        output_rig_json=output_rig,
        strict=True,
    )
    if not result.written:
        raise RuntimeError("; ".join(result.errors or ["failed to write rigged GLB"]))
    _mark_materials_unlit(output_glb)
    if output_glb.stat().st_size > MAX_OUTPUT_BYTES:
        raise ValueError(f"generated red_hair mask.glb exceeds 10MB gate: {output_glb.stat().st_size}")
    _patch_rig_metadata(output_rig, original_source, regions)


def _patch_rig_metadata(path: Path, source: Path, regions: dict[str, Any]) -> None:
    rig = json.loads(path.read_text(encoding="utf-8"))
    bind = _red_hair_bind_calibration()
    rig["bindCalibration"] = bind

    rig["generatedBy"] = "scripts/rig_red_hair_expression_v1.py"
    rig["sourceGlb"] = str(source)
    rig["sourceTaskId"] = SOURCE_TASK_ID
    rig["profile"] = PROFILE
    rig["morphQuality"] = MORPH_QUALITY
    rig["shapePreserving"] = True
    rig["axisAlignment"] = "identityYUp"
    rig["frontAxis"] = FRONT_AXIS
    rig["targetNames"] = list(TARGET_NAMES)
    rig["morphTargetNames"] = list(TARGET_NAMES)
    rig["morphTargets"] = [
        {
            "morphTargetName": name,
            "controlName": name,
            "targetIndex": index,
            "vertexCount": EXPECTED_VERTEX_COUNT,
        }
        for index, name in enumerate(TARGET_NAMES)
    ]
    rig["renderableMorphBindings"] = [
        {
            "nodeName": rig.get("nodeName", ""),
            "meshName": rig.get("meshName", ""),
            "primitiveIndex": rig.get("primitiveIndex", 0),
            "targetNames": list(TARGET_NAMES),
        }
    ]
    rig["morphDeltaLimitPolicy"] = {
        "default": {"maxDelta": 0.060},
        "silhouette": {"maxDelta": 0.0},
        "decoration": {"maxDelta": 0.0},
        "hair": {"maxDelta": 0.0},
        "border": {"maxDelta": 0.0},
    }
    rig["protectedZeroDelta"] = {
        "status": "enforced",
        "regions": ["protected", "hair", "silhouette", "border", "decoration"],
        "maxDelta": 0.0,
    }
    rig["materialPolicy"] = {
        "mode": "unlit",
        "reason": "Tripo red_hair baseColor texture is authored for camera overlay; avoid dark PBR output without IBL.",
    }
    rig["expressionRig"] = {
        "schemaVersion": 1,
        "type": "offline_baked_glb_position_morphs",
        "runtimeSidecarsUsed": False,
        "frontAxis": FRONT_AXIS,
        "sourceMesh": regions["sourceMesh"],
        "targetCount": len(TARGET_NAMES),
        "morphTargets": list(TARGET_NAMES),
        "generationStats": regions["generationStats"],
        "landmarkPolicy": {
            "runtimeLandmarks": 478,
            "expressionScores": 52,
            "directLandmarkVertexOverwrite": False,
        },
    }
    rig["localScale"] = bind.get("localScale")
    path.write_text(json.dumps(rig, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _red_hair_bind_calibration() -> dict[str, Any]:
    existing = _existing_bind_calibration()
    local_scale = 0.21528077439803076
    if existing is not None:
        local_scale = float(existing.get("localScale", local_scale))
    return {
        "status": "generated",
        "axisAlignment": "identityYUp",
        "frontAxis": FRONT_AXIS,
        "orientationCorrection": "rotateY-90deg",
        "localScale": local_scale,
        "localTranslation": [0.0, 0.0, 0.0],
        "targetFaceWidthMeters": 0.19,
        "sourceFrame": {
            "right": [0.0, 0.0, -1.0],
            "up": [0.0, 1.0, 0.0],
            "forward": [1.0, 0.0, 0.0],
        },
        "engineFrame": {
            "right": [1.0, 0.0, 0.0],
            "up": [0.0, 1.0, 0.0],
            "forward": [0.0, 0.0, 1.0],
        },
        "matrixColumnMajor": [
            0.0, 0.0, local_scale, 0.0,
            0.0, local_scale, 0.0, 0.0,
            -local_scale, 0.0, 0.0, 0.0,
            0.0, 0.0, 0.0, 1.0,
        ],
    }


def _existing_bind_calibration() -> dict[str, Any] | None:
    if not DEFAULT_RIG_JSON.is_file():
        return None
    try:
        rig = json.loads(DEFAULT_RIG_JSON.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    bind = rig.get("bindCalibration")
    return bind if isinstance(bind, dict) else None


def _mark_materials_unlit(path: Path) -> None:
    blob = path.read_bytes()
    gltf, bin_chunk = _read_glb_chunks(blob)
    materials = gltf.get("materials")
    if not isinstance(materials, list):
        return
    for material in materials:
        if not isinstance(material, dict):
            continue
        extensions = material.setdefault("extensions", {})
        if isinstance(extensions, dict):
            extensions["KHR_materials_unlit"] = {}
        pbr = material.setdefault("pbrMetallicRoughness", {})
        if isinstance(pbr, dict):
            pbr["metallicFactor"] = 0.0
            pbr["roughnessFactor"] = 1.0
        material["doubleSided"] = True
    extensions_used = gltf.setdefault("extensionsUsed", [])
    if isinstance(extensions_used, list) and "KHR_materials_unlit" not in extensions_used:
        extensions_used.append("KHR_materials_unlit")
    path.write_bytes(_write_glb_chunks(gltf, bin_chunk))


def _read_glb_chunks(blob: bytes) -> tuple[dict[str, Any], bytes]:
    if blob[:4] != b"glTF":
        raise ValueError("GLB magic is not glTF")
    offset = 12
    json_chunk: bytes | None = None
    bin_chunk = b""
    while offset + 8 <= len(blob):
        length = int.from_bytes(blob[offset:offset + 4], "little")
        chunk_type = blob[offset + 4:offset + 8]
        payload = blob[offset + 8:offset + 8 + length]
        if chunk_type == b"JSON":
            json_chunk = payload
        elif chunk_type == b"BIN\x00":
            bin_chunk = payload
        offset += 8 + length
    if json_chunk is None:
        raise ValueError("GLB JSON chunk missing")
    return json.loads(json_chunk.rstrip(b" \t\r\n\x00").decode("utf-8")), bin_chunk


def _write_glb_chunks(gltf: dict[str, Any], bin_chunk: bytes) -> bytes:
    json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    out = bytearray()
    out += b"glTF"
    out += (2).to_bytes(4, "little")
    total_length = 12 + 8 + len(json_bytes)
    if bin_chunk:
        total_length += 8 + len(bin_chunk)
    out += total_length.to_bytes(4, "little")
    out += len(json_bytes).to_bytes(4, "little")
    out += b"JSON"
    out += json_bytes
    if bin_chunk:
        out += len(bin_chunk).to_bytes(4, "little")
        out += b"BIN\x00"
        out += bin_chunk
    return bytes(out)


def _verify_generated_bundle(bundle_dir: Path, *, strict: bool) -> None:
    command = [
        sys.executable,
        str(SCRIPTS / "verify_full_glb_morph_readiness.py"),
        str(bundle_dir),
    ]
    if strict:
        command.append("--strict")
    completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=False)
    output = (completed.stdout + completed.stderr).strip()
    if output:
        print(output)
    if completed.returncode != 0:
        raise RuntimeError(f"generated red_hair verifier failed for {bundle_dir}")


def _package_generated_outputs(output_dir: Path) -> None:
    _copy_atomic(output_dir / "mask.glb", RED_HAIR_ASSET_DIR / "mask.glb")
    _copy_atomic(output_dir / "mask.rig.json", RED_HAIR_ASSET_DIR / "mask.rig.json")

    from write_mask_bundle_manifests import write_manifest  # noqa: PLC0415

    write_manifest("red_hair", PROFILE, MORPH_QUALITY)


def _copy_atomic(source: Path, destination: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"missing generated file: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(f".{destination.name}.tmp.{next(tempfile._get_candidate_names())}")
    shutil.copy2(source, temp)
    temp.replace(destination)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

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
import re
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
MASK_TRYON = ASSETS / "mask_tryon"
RELEASE_GLB_LIMIT_BYTES = 32 * 1024 * 1024
RUNTIME_GLB_LIMIT_BYTES = 96 * 1024 * 1024
RELEASE_SIZE_PROFILES = {"mobile_proxy_morph", "release"}
NON_RELEASE_PROFILES = {"debug", "test_fixture"}
STRICT_LEGACY_PROFILES = {"canonical_recovery"}
MOBILE_PROXY_REQUIRED_FILES = {"mask.glb", "mask.rig.json", "mask.blendshapes.bin"}
MOBILE_PROXY_MAX_COMPONENTS = 1
MOBILE_PROXY_MAX_UNUSED_VERTICES = 0
MOBILE_PROXY_MIN_LARGEST_COMPONENT_RATIO = 0.95
MOBILE_PROXY_MAX_EDGE_P95_BBOX_RATIO = 0.025
MOBILE_PROXY_REQUIRED_AXIS_ALIGNMENT = "rotateX+90deg"
RED_HAIR_ACCEPTANCE_MORPH_QUALITY = "tripo_lowpoly_cage_baked_v1"
RIG_STABLE_FIELDS = {
    "nodeName",
    "meshName",
    "primitiveIndex",
    "vertexCount",
    "targetCount",
    "meshHash",
    "targetManifestHash",
}
PROTECTED_REGIONS = {"silhouette", "decoration", "hair", "border"}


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


def glb_morph_target_names(path: Path) -> list[str]:
    import struct

    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"not a GLB file: {path}")

    offset = 12
    gltf: dict | None = None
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

    for mesh in gltf.get("meshes", []):
        if not isinstance(mesh, dict):
            continue
        for primitive in mesh.get("primitives", []):
            if not isinstance(primitive, dict):
                continue
            targets = primitive.get("targets")
            if not isinstance(targets, list) or not targets:
                continue
            extras = primitive.get("extras") if isinstance(primitive.get("extras"), dict) else {}
            mesh_extras = mesh.get("extras") if isinstance(mesh.get("extras"), dict) else {}
            for candidate in (
                primitive.get("targetNames"),
                extras.get("targetNames"),
                mesh_extras.get("targetNames"),
            ):
                if isinstance(candidate, list) and all(isinstance(item, str) for item in candidate):
                    return list(candidate)
            return []
    return []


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
        (r'default="mobile_proxy_morph"', "mobile_proxy_morph is the manifest writer default"),
        (r"RELEASE_SIZE_PROFILES\s*=\s*\{[^}]*mobile_proxy_morph[^}]*release", "mobile proxy and release share the 32MB gate"),
        (r"RELEASE_GLB_LIMIT_BYTES\s*=\s*32\s*\*\s*1024\s*\*\s*1024", "32MB mobile release limit is pinned"),
        (r"RUNTIME_GLB_LIMIT_BYTES\s*=\s*96\s*\*\s*1024\s*\*\s*1024", "96MB hard runtime limit is pinned"),
        (r"mask\.rig\.json", "manifest writer can include mask.rig.json"),
        (r"mask\.blendshapes\.bin", "manifest writer can include mobile proxy morph output"),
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
        "Manifest writer defaults to mobile_proxy_morph and covers proxy outputs, rig JSON, size gates, and hashes.",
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
    for mask_id in ("pink_hair", "red_hair"):
        bundle_dir = MASK_TRYON / mask_id
        manifest_path = bundle_dir / "mask.bundle.json"
        if not manifest_path.is_file():
            errors.append(f"{mask_id}: missing mask.bundle.json")
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        profile = str(manifest.get("profile", "release"))
        if profile in STRICT_LEGACY_PROFILES:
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


def check_red_hair_full_glb_morph_acceptance() -> CheckResult:
    mask_id = "red_hair"
    bundle_dir = MASK_TRYON / mask_id
    errors: list[str] = []

    rig_path = bundle_dir / "mask.rig.json"
    manifest_path = bundle_dir / "mask.bundle.json"
    glb_path = bundle_dir / "mask.glb"
    for path in (rig_path, manifest_path, glb_path):
        if not path.is_file():
            errors.append(f"{mask_id}: missing {path.name}")
    if errors:
        return CheckResult("red_hair full GLB morph acceptance", "FAIL", "; ".join(errors))

    rig = json.loads(rig_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    missing_fields = sorted(RIG_STABLE_FIELDS - set(rig))
    if missing_fields:
        errors.append(f"{mask_id}: mask.rig.json missing top-level stable fields {missing_fields}")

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

    rig_names = rig.get("morphTargetNames")
    if not isinstance(rig_names, list) or not rig_names or not all(isinstance(item, str) for item in rig_names):
        errors.append(f"{mask_id}: mask.rig.json needs non-empty top-level morphTargetNames")
    else:
        target_count = rig.get("targetCount")
        if target_count != len(rig_names):
            errors.append(f"{mask_id}: targetCount={target_count}, morphTargetNames={len(rig_names)}")
        try:
            glb_names = glb_morph_target_names(glb_path)
            if rig_names != glb_names:
                errors.append(f"{mask_id}: rig morphTargetNames do not exactly match GLB targetNames")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{mask_id}: failed to read GLB targetNames: {exc}")

    policy = rig.get("morphDeltaLimitPolicy")
    if not isinstance(policy, dict):
        errors.append(f"{mask_id}: missing morphDeltaLimitPolicy object")
    else:
        missing_policy = sorted(PROTECTED_REGIONS - set(policy))
        if missing_policy:
            errors.append(f"{mask_id}: missing protected delta policies {missing_policy}")
        for region in sorted(PROTECTED_REGIONS.intersection(policy)):
            value = policy.get(region)
            limit = value.get("maxDelta") if isinstance(value, dict) else None
            if not isinstance(limit, (int, float)):
                errors.append(f"{mask_id}: {region} policy missing numeric maxDelta")

    files = manifest.get("files")
    if not isinstance(files, dict):
        errors.append(f"{mask_id}: manifest files must be an object")
    else:
        for required in ("mask.glb", "mask.rig.json", "mask.blendshapes.bin"):
            if required not in files:
                errors.append(f"{mask_id}: manifest missing {required}")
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

    if errors:
        return CheckResult("red_hair full GLB morph acceptance", "FAIL", "; ".join(errors))
    return CheckResult(
        "red_hair full GLB morph acceptance",
        "PASS",
        "red_hair has top-level stable rig fields, target names, protected delta policy, and manifest hash/size coverage.",
    )


def check_mobile_proxy_topology_gates() -> CheckResult:
    errors: list[str] = []
    for mask_id in ("pink_hair", "red_hair"):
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
    check_bundle_manifest_and_size_gates,
    check_red_hair_full_glb_morph_acceptance,
    check_mobile_proxy_topology_gates,
    check_red_hair_default_try_on_mask,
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

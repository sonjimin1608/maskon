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
RED_HAIR_ACCEPTANCE_PROFILE = "hybrid_canonical_overlay"
RED_HAIR_ACCEPTANCE_MORPH_QUALITY = "tripo_full_rigid_canonical_face_overlay_v1"
RED_HAIR_CANONICAL_RUNTIME_FILES = {
    "mask.glb",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
    "mask.face.jpg",
    "mask.rig.json",
    "canonical_unlit.filamat",
}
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


def check_red_hair_hybrid_canonical_outer_acceptance() -> CheckResult:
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
        return CheckResult("red_hair hybrid canonical overlay acceptance", "FAIL", "; ".join(errors))

    rig = json.loads(rig_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    if rig.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
        errors.append(
            f"{mask_id}: rig profile={rig.get('profile')!r}, "
            f"expected {RED_HAIR_ACCEPTANCE_PROFILE!r}"
        )
    if manifest.get("profile") != RED_HAIR_ACCEPTANCE_PROFILE:
        errors.append(
            f"{mask_id}: manifest profile={manifest.get('profile')!r}, "
            f"expected {RED_HAIR_ACCEPTANCE_PROFILE!r}"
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
        if hybrid.get("outerGeometryMode") != "full_source_no_cutout":
            errors.append(f"{mask_id}: hybrid outerGeometryMode must be full_source_no_cutout")
        if hybrid.get("cutoutApplied") is not False:
            errors.append(f"{mask_id}: hybrid cutoutApplied must be false")
        if hybrid.get("facePatchRenderPolicy") != "overlay_above_outer":
            errors.append(f"{mask_id}: hybrid facePatchRenderPolicy must be overlay_above_outer")
        if hybrid.get("outerDeformation") != "rigid_root_pose_only":
            errors.append(f"{mask_id}: hybrid outerDeformation must be rigid_root_pose_only")
        if hybrid.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
            errors.append(f"{mask_id}: hybrid faceDeformation must be mediapipe_468_direct_vertex_buffer")
        outer_geometry = hybrid.get("outerGeometry")
        if not isinstance(outer_geometry, dict):
            errors.append(f"{mask_id}: mask.rig.json missing outerGeometry metadata")
        else:
            if outer_geometry.get("cutoutApplied") is not False:
                errors.append(f"{mask_id}: outerGeometry cutoutApplied must be false")
            if outer_geometry.get("removedFaceCount") != 0:
                errors.append(f"{mask_id}: outerGeometry removedFaceCount must be 0")

    files = manifest.get("files")
    if not isinstance(files, dict):
        errors.append(f"{mask_id}: manifest files must be an object")
    else:
        for required in sorted(RED_HAIR_CANONICAL_RUNTIME_FILES):
            if required not in files:
                errors.append(f"{mask_id}: manifest missing {required}")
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
    for contract_error in legacy_canonical_contract_errors(bundle_dir):
        errors.append(f"{mask_id}: {contract_error}")

    if errors:
        return CheckResult("red_hair hybrid canonical overlay acceptance", "FAIL", "; ".join(errors))
    return CheckResult(
        "red_hair hybrid canonical overlay acceptance",
        "PASS",
        "red_hair uses full rigid GLB overlay plus canonical 468 face sidecars and excludes stale conform/morph sidecars.",
    )


def check_mobile_proxy_topology_gates() -> CheckResult:
    errors: list[str] = []
    for mask_id in ("pink_hair", "red_hair"):
        if mask_id == "red_hair":
            manifest_path = MASK_TRYON / mask_id / "mask.bundle.json"
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest.get("profile") == RED_HAIR_ACCEPTANCE_PROFILE:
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
    check_red_hair_hybrid_canonical_outer_acceptance,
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

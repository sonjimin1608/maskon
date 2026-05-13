#!/usr/bin/env python3
"""Static checks for the MVP face-patch cleanup."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MASK_TRYON = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets" / "mask_tryon"
DEBUG_BUNDLE = MASK_TRYON / "red_hair_mv_debug"
MASK_ID = "red_hair_mv_debug"
PROFILE = "hybrid_canonical_overlay"
MORPH_QUALITY = "face_patch_only"
RUNTIME_FILES = {
    "mask.bundle.json",
    "mask.rig.json",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
}


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    detail: str


def read_text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, flags=re.DOTALL) is not None


def section_between(text: str, start: str, end: str) -> str:
    start_index = text.find(start)
    if start_index < 0:
        return ""
    end_index = text.find(end, start_index + len(start))
    if end_index < 0:
        return text[start_index:]
    return text[start_index:end_index]


def check_try_on_defaults() -> CheckResult:
    flutter = read_text("lib/screens/camera/mask_try_on_screen.dart")
    native = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt"
    )
    errors: list[str] = []
    if "red_hair_mv_debug" not in flutter:
        errors.append("Flutter try-on screen does not load red_hair_mv_debug")
    if 'DEFAULT_MASK_ID = "red_hair_mv_debug"' not in native:
        errors.append("Native PlatformView default mask id is not red_hair_mv_debug")
    if 'SUPPORTED_MASK_IDS = setOf("red_hair_mv_debug")' not in native:
        errors.append("Native packaged mask ids are not MVP-only")
    if "LOCAL_MASK_PREFIX" not in native or "setLocalMaskBundle" not in native:
        errors.append("Native try-on does not support generated local bundles")
    if "SegmentedButton<String>" in flutter or "pink_hair" in flutter or "'red_hair'" in flutter:
        errors.append("try-on screen still exposes non-MVP mask selection")
    if errors:
        return CheckResult("try-on MVP defaults", "FAIL", "; ".join(errors))
    return CheckResult("try-on MVP defaults", "PASS", "try-on enters only red_hair_mv_debug")


def check_generation_flow_preserved() -> CheckResult:
    screen = read_text("lib/screens/debug/filament_test_screen.dart")
    gemini = read_text("lib/services/gemini_image_sheet_client.dart")
    library = read_text("lib/services/local_mask_library.dart")
    bundle_bridge = read_text(
        "package/maskon_core/lib/src/native_bridge/face_patch_bundle_bridge.dart"
    )
    channels = read_text("package/maskon_core/lib/src/native_bridge/channels.dart")
    native_bridge = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FacePatchBundleBridge.kt"
    )
    errors: list[str] = []
    required_screen_markers = (
        "maskPromptCategories",
        "buildMaskCategoryPrompt",
        "GeminiFrontMaskClient",
        "generateFrontMask",
        "LocalMaskLibrary",
        "createFacePatchBundle",
        "MaskTryOnScreen",
    )
    for marker in required_screen_markers:
        if marker not in screen:
            errors.append(f"generation screen missing {marker}")
    if "sample_masks/" in screen or "_SampleControls" in screen:
        errors.append("Filament debug screen still exposes packaged sample models")
    if any(marker in screen for marker in ("Tripo", "ImageSheetSplitter", "splitForTripoOrder")):
        errors.append("generation screen still references Tripo or image-sheet splitting")
    if "const List<MaskPromptCategory> maskPromptCategories" not in gemini:
        errors.append("Gemini category source list missing")
    if "buildGeminiFrontMaskPrompt" not in gemini:
        errors.append("Gemini front prompt builder missing")
    if "2x2" in gemini or "side profile" in gemini or "back exterior" in gemini:
        errors.append("Gemini prompt still asks for multiview sheet output")
    if "'/models/$model:generateContent'" not in gemini:
        errors.append("Gemini API request marker missing")
    if "generated_masks" not in library or "meta.json" not in library:
        errors.append("local mask library storage contract missing")
    if "MaskonChannels.facePatchBundleMethod" not in bundle_bridge or "MethodChannel" not in bundle_bridge:
        errors.append("Dart face patch bundle bridge is not wired to the shared channel")
    if "maskon/face_patch_bundle/method" not in channels:
        errors.append("Dart face patch bundle channel missing")
    if "FaceLandmarker.createFromOptions" not in native_bridge:
        errors.append("native face patch bridge does not run MediaPipe")
    if errors:
        return CheckResult("category API generation flow", "FAIL", "; ".join(errors))
    return CheckResult("front mask generation flow", "PASS", "Gemini front image and local bundle flow remains wired")


def check_debug_bundle_contract() -> CheckResult:
    errors: list[str] = []
    if not DEBUG_BUNDLE.is_dir():
        errors.append(f"missing bundle directory: {DEBUG_BUNDLE}")
    else:
        names = {item.name for item in DEBUG_BUNDLE.iterdir() if item.is_file()}
        missing = sorted(RUNTIME_FILES - names)
        unexpected = sorted(names - RUNTIME_FILES)
        if missing:
            errors.append("missing runtime files: " + ", ".join(missing))
        if unexpected:
            errors.append("unexpected runtime files: " + ", ".join(unexpected))
        if (DEBUG_BUNDLE / "mask.glb").exists():
            errors.append("mask.glb must not be packaged")
    if not (MASK_TRYON / "canonical_unlit.filamat").is_file():
        errors.append("missing shared canonical_unlit.filamat")
    if (MASK_TRYON / "pink_hair").exists() or (MASK_TRYON / "red_hair").exists():
        errors.append("non-MVP mask_tryon bundles still exist")

    manifest_path = DEBUG_BUNDLE / "mask.bundle.json"
    rig_path = DEBUG_BUNDLE / "mask.rig.json"
    if manifest_path.is_file() and rig_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rig = json.loads(rig_path.read_text(encoding="utf-8"))
        if manifest.get("maskId") != MASK_ID or rig.get("maskId") != MASK_ID:
            errors.append("manifest and rig must use red_hair_mv_debug")
        if manifest.get("profile") != PROFILE or rig.get("profile") != PROFILE:
            errors.append("manifest and rig must use hybrid_canonical_overlay")
        if manifest.get("morphQuality") != MORPH_QUALITY or rig.get("morphQuality") != MORPH_QUALITY:
            errors.append("manifest and rig must use face_patch_only")
    if errors:
        return CheckResult("debug face patch bundle", "FAIL", "; ".join(errors))
    return CheckResult("debug face patch bundle", "PASS", "only the model-less MVP face patch bundle remains")


def check_renderer_mvp_route() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt"
    )
    errors: list[str] = []
    required = (
        "isFacePatchOnlyBundle",
        "loadFacePatchOnlyBundle",
        "setupCanonicalFacePatchGeometry",
        "updateLegacyCanonicalPositions",
        "configureFrameCamera",
        "FACE_PATCH_ONLY_POLICY",
    )
    for marker in required:
        if marker not in renderer:
            errors.append(f"renderer missing {marker}")
    if errors:
        return CheckResult("renderer MVP face patch route", "FAIL", "; ".join(errors))
    return CheckResult("renderer MVP face patch route", "PASS", "face-patch-only renderer path is present")


def check_face_patch_prediction_guard() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt"
    )
    policy_block = section_between(
        renderer,
        "private val facePatchOnlyFaceLostPolicy",
        "private val localAttachmentFaceLostPolicy",
    )
    face_patch_block = section_between(
        renderer,
        "private fun renderFacePatchOnlyFrame",
        "private fun applyHybridCanonicalOuterFitRoot",
    )
    prediction_delta_block = section_between(
        renderer,
        "private fun applyFacePatchPredictionDeltaTransform",
        "private fun resetFacePatchPrediction",
    )
    legacy_block = section_between(
        renderer,
        "private fun updateLegacyCanonicalPositions",
        "private fun updateCanonicalWithAttachedExtras",
    )
    errors: list[str] = []
    required_policy_markers = (
        "FaceLostStatePolicy<Unit>",
        "hideAfterHold = false",
    )
    required_face_patch_markers = (
        "facePatchOnlyFaceLostPolicy.update(if (landmarks != null) Unit else null, nowMs)",
        "if (freshFaceResult != null && landmarks != null)",
        "updateLegacyCanonicalPositions(landmarks)",
        "applyFacePatchPredictionDeltaTransform(mv, nowMs)",
    )
    required_prediction_delta_markers = (
        "FACE_PATCH_PREDICTION_HARD_MAX_MS",
        "resetFacePatchPrediction()",
        "applyRenderableDeltaTransform",
        "entity = canonicalRenderableEntity",
        "entity = mouthInteriorRenderableEntity",
    )
    if not policy_block:
        errors.append("facePatchOnlyFaceLostPolicy block missing")
    for marker in required_policy_markers:
        if marker not in policy_block:
            errors.append(f"face-patch prediction policy marker missing {marker}")
    if not face_patch_block:
        errors.append("renderFacePatchOnlyFrame block missing")
    for marker in required_face_patch_markers:
        if marker not in face_patch_block:
            errors.append(f"face-patch prediction guard marker missing {marker}")
    if not has(r"if\s*\(\s*landmarks\s*==\s*null\s*\)\s*\{[^{}]*resetFacePatchPrediction\(\)", face_patch_block):
        errors.append("face-patch prediction guard missing reset when landmarks are null")
    if not prediction_delta_block:
        errors.append("applyFacePatchPredictionDeltaTransform block missing")
    for marker in required_prediction_delta_markers:
        if marker not in prediction_delta_block:
            errors.append(f"face-patch prediction delta marker missing {marker}")
    if not legacy_block:
        errors.append("updateLegacyCanonicalPositions block missing")
    forbidden_landmark_prediction = (
        "predict",
        "prediction",
        "velocity",
        "extrapolate",
        "extrapolation",
    )
    legacy_lower = legacy_block.lower()
    for marker in forbidden_landmark_prediction:
        if marker in legacy_lower:
            errors.append(f"updateLegacyCanonicalPositions contains landmark prediction marker {marker}")
    if errors:
        return CheckResult("face patch prediction guard", "FAIL", "; ".join(errors))
    return CheckResult(
        "face patch prediction guard",
        "PASS",
        "face-patch route guards held state without landmark prediction in raw upload",
    )


def check_camerax_viewport_contract() -> CheckResult:
    camera = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt"
    )
    errors: list[str] = []
    required = (
        "UseCaseGroup.Builder()",
        "previewView.viewPort",
        ".setViewPort(viewPort)",
        "ResolutionSelector.Builder()",
        "ResolutionStrategy(",
        ".setResolutionSelector(analysisResolutionSelector)",
        "provider.bindToLifecycle(this, selector, useCaseGroup)",
    )
    for marker in required:
        if marker not in camera:
            errors.append(f"CameraPreviewView.kt missing {marker}")
    if ".setTargetResolution(ANALYSIS_TARGET_RESOLUTION)" in camera:
        errors.append("CameraPreviewView.kt still calls setTargetResolution(ANALYSIS_TARGET_RESOLUTION)")
    if errors:
        return CheckResult("CameraX viewport crop contract", "FAIL", "; ".join(errors))
    return CheckResult("CameraX viewport crop contract", "PASS", "preview and analysis use the CameraX viewport contract")


CHECKS = (
    check_try_on_defaults,
    check_generation_flow_preserved,
    check_debug_bundle_contract,
    check_renderer_mvp_route,
    check_face_patch_prediction_guard,
    check_camerax_viewport_contract,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="Fail on any check failure.")
    args = parser.parse_args()

    results = [check() for check in CHECKS]
    for result in results:
        print(f"[{result.status}] {result.name}: {result.detail}")
    failed = [result for result in results if result.status != "PASS"]
    return 1 if failed and args.strict else 0


if __name__ == "__main__":
    raise SystemExit(main())

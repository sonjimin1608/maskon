#!/usr/bin/env python3
"""Static checks for the active-local-only face patch contract."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MASK_TRYON = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets" / "mask_tryon"
TEMPLATE_BUNDLE = MASK_TRYON / "template_face_patch"
LEGACY_DEBUG_MASK_ID = "red_hair_mv_debug"
TEMPLATE_FILES = {
    "mask.indices.bin",
    "mask.parent_map.bin",
}
FORBIDDEN_RUNTIME_MARKERS = (
    LEGACY_DEBUG_MASK_ID,
    "DEFAULT_MASK_ID",
    "SUPPORTED_MASK_IDS",
)
RUNTIME_SCAN_ROOTS = (
    ("lib", (".dart",)),
    ("package/maskon_core/lib", (".dart",)),
    ("package/maskon_core/android/src/main/kotlin", (".kt",)),
)
ACTIVE_RESOLVE_MARKERS = (
    "activeFixedMask",
    "ActiveFixedMask",
    "getActiveFixedMask",
    "loadActiveFixedMask",
    "resolveActiveMask",
    "bundleStoragePrefix",
    "sourceImageStoragePath",
)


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


def runtime_files() -> list[Path]:
    files: list[Path] = []
    for rel_root, suffixes in RUNTIME_SCAN_ROOTS:
        root = ROOT / rel_root
        if not root.is_dir():
            continue
        files.extend(
            path
            for path in root.rglob("*")
            if path.is_file() and path.suffix in suffixes
        )
    return sorted(files)


def check_active_local_only_runtime() -> CheckResult:
    errors: list[str] = []
    for path in runtime_files():
        rel_path = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        found = [marker for marker in FORBIDDEN_RUNTIME_MARKERS if marker in text]
        if found:
            errors.append(f"{rel_path} contains forbidden packaged-mask marker(s): {', '.join(found)}")

    native = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt"
    )
    if "setLocalMaskBundle" not in native or "localBundleDir" not in native:
        errors.append("CameraPreviewView.kt must keep the local bundle load route")
    if "readAssetBundleManifest" in native or "copyAssetAtomic(\"mask_tryon/$maskId" in native:
        errors.append("CameraPreviewView.kt still has packaged mask bundle loading")

    if errors:
        return CheckResult("active-local-only runtime", "FAIL", "; ".join(errors))
    return CheckResult("active-local-only runtime", "PASS", "runtime accepts only active local bundles")


def check_template_face_patch_assets() -> CheckResult:
    errors: list[str] = []
    legacy_bundle = MASK_TRYON / LEGACY_DEBUG_MASK_ID
    if legacy_bundle.exists():
        errors.append(f"packaged debug bundle must be absent: {legacy_bundle}")
    if not TEMPLATE_BUNDLE.is_dir():
        errors.append(f"missing template bundle directory: {TEMPLATE_BUNDLE}")
    else:
        names = {item.name for item in TEMPLATE_BUNDLE.iterdir() if item.is_file()}
        missing = sorted(TEMPLATE_FILES - names)
        unexpected = sorted(names - TEMPLATE_FILES)
        if missing:
            errors.append("template_face_patch missing files: " + ", ".join(missing))
        if unexpected:
            errors.append("template_face_patch has unexpected files: " + ", ".join(unexpected))

    if not (MASK_TRYON / "canonical_unlit.filamat").is_file():
        errors.append("missing shared canonical_unlit.filamat at mask_tryon root")

    if errors:
        return CheckResult("template face patch assets", "FAIL", "; ".join(errors))
    return CheckResult("template face patch assets", "PASS", "only template sidecars and shared material are packaged")


def check_generation_flow_preserved() -> CheckResult:
    debug_screen = read_text("lib/screens/debug/filament_test_screen.dart")
    signup_screen = read_text("lib/screens/auth/signup_screen.dart")
    required_screen = read_text("lib/screens/auth/required_mask_creation_screen.dart")
    app = read_text("lib/app.dart")
    gemini = read_text("lib/services/gemini_image_sheet_client.dart")
    front_mask_function = read_text("supabase/functions/generate-front-mask/index.ts")
    schema = read_text("supabase/schema.sql")
    library = read_text("lib/services/local_mask_library.dart")
    storage = read_text("lib/services/storage_service.dart")
    active_mask_service = read_text("lib/services/active_mask_service.dart")
    active_mask_creation_service = read_text("lib/services/active_mask_creation_service.dart")
    auth_provider = read_text("lib/providers/auth_provider.dart")
    auth_service = read_text("lib/services/auth_service.dart")
    try_on = read_text("lib/screens/camera/mask_try_on_screen.dart")
    capture = read_text("lib/screens/camera/custom_camera_screen.dart")
    studio = read_text("lib/screens/studio/mask_studio_screen.dart")
    bundle_bridge = read_text(
        "package/maskon_core/lib/src/native_bridge/face_patch_bundle_bridge.dart"
    )
    channels = read_text("package/maskon_core/lib/src/native_bridge/channels.dart")
    native_bridge = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FacePatchBundleBridge.kt"
    )

    errors: list[str] = []
    generation_flow = "\n".join((debug_screen, required_screen, active_mask_creation_service))
    required_generation_markers = (
        "maskPromptCategories",
        "buildMaskCategoryPrompt",
        "GeminiFrontMaskClient",
        "generateFrontMask",
        "LocalMaskLibrary",
        "createBundleDirectory",
        "FacePatchBundleBridge",
        "createFacePatchBundle",
        "saveMetadata",
    )
    for marker in required_generation_markers:
        if marker not in generation_flow:
            errors.append(f"generation flow missing {marker}")
    if "_generateSignupMask" in signup_screen or "GeminiFrontMaskClient" in signup_screen:
        errors.append("SignupScreen must not block on image generation")
    if "RequiredMaskCreationScreen" not in signup_screen or "initialSelection" not in signup_screen:
        errors.append("SignupScreen must route signup selection to the required mask screen")
    if "RequiredMaskCreationScreen" not in app or "!authProvider.hasActiveMask" not in app:
        errors.append("app root must gate authenticated users without active masks")
    if "ActiveMaskCreationService" not in required_screen or "refreshUser" not in required_screen:
        errors.append("RequiredMaskCreationScreen must create and refresh the active mask")

    if "const List<MaskPromptCategory> maskPromptCategories" not in gemini:
        errors.append("front image category source list missing")
    if "buildGeminiFrontMaskPrompt" not in gemini:
        errors.append("front image prompt builder missing")
    if "2x2" in gemini or "side profile" in gemini or "back exterior" in gemini:
        errors.append("front image prompt still asks for multiview sheet output")
    if "generate-front-mask" not in gemini:
        errors.append("Supabase front mask function marker missing")
    if "api.openai.com" in gemini or "'/images/generations'" in gemini:
        errors.append("front image client must not call OpenAI directly")
    for marker in ("client_request_id", "action: 'start'", "'action': 'status'"):
        if marker not in gemini:
            errors.append(f"front image client missing job polling marker {marker}")
    if "'quality': geminiFrontMaskQuality" not in gemini or "medium" not in gemini:
        errors.append("GPT Image medium quality marker missing")
    for marker in ("front_mask_generation_jobs", "EdgeRuntime.waitUntil", "front-mask-jobs"):
        if marker not in front_mask_function:
            errors.append(f"front mask function missing async job marker {marker}")
    if "front_mask_generation_jobs" not in schema:
        errors.append("front mask generation job schema missing")
    if "'image/png'" not in schema:
        errors.append("mask-bundles bucket must allow generated PNG job output")
    if "generated_masks" not in library or "meta.json" not in library:
        errors.append("local mask library storage contract missing")
    if "MaskonChannels.facePatchBundleMethod" not in bundle_bridge or "MethodChannel" not in bundle_bridge:
        errors.append("Dart face patch bundle bridge is not wired to the shared channel")
    if "maskon/face_patch_bundle/method" not in channels:
        errors.append("Dart face patch bundle channel missing")
    if "FaceLandmarker.createFromOptions" not in native_bridge:
        errors.append("native face patch bridge does not run MediaPipe")
    if "template_face_patch/mask.indices.bin" not in native_bridge:
        errors.append("native face patch bridge must copy indices from template_face_patch")
    if "template_face_patch/mask.parent_map.bin" not in native_bridge:
        errors.append("native face patch bridge must copy parent map from template_face_patch")

    service_text = "\n".join((auth_provider, auth_service, storage, active_mask_service, active_mask_creation_service))
    if "uploadActiveMaskBundle" not in storage or "mask-bundles" not in storage:
        errors.append("StorageService must upload active bundles to mask-bundles")
    if "saveActiveFixedMask" not in service_text:
        errors.append("active mask service must save the active fixed mask record")
    if "getActiveFixedMask" not in service_text and "loadActiveFixedMask" not in service_text:
        errors.append("active mask service must expose active fixed mask lookup")
    if "resolveActiveMask" not in active_mask_service:
        errors.append("ActiveMaskService must resolve active masks to local bundles")
    if "active_fixed_masks" not in service_text:
        errors.append("active mask service must use active_fixed_masks storage")

    for screen_name, text in (
        ("MaskTryOnScreen", try_on),
        ("CustomCameraScreen", capture),
    ):
        if "MaskTryOnPreview" not in text:
            errors.append(f"{screen_name} must create MaskTryOnPreview")
        if "localBundleDir:" not in text:
            errors.append(f"{screen_name} must pass localBundleDir to MaskTryOnPreview")
        if "required this.maskId" not in text or "required this.localBundleDir" not in text:
            errors.append(f"{screen_name} must require the active local mask before preview")
    if "_previewController.switchCamera()" not in capture or "Icons.cameraswitch" not in capture:
        errors.append("CustomCameraScreen must expose native camera switching")
    if "(_busy || _recording) ? null : _switchCamera" not in capture:
        errors.append("CustomCameraScreen must not switch cameras during recording")

    if "resolveActiveMask" not in studio or "ActiveMaskService" not in studio:
        errors.append("routing screens must resolve the active local mask before preview")

    if errors:
        return CheckResult("active mask generation flow", "FAIL", "; ".join(errors))
    return CheckResult(
        "active mask generation flow",
        "PASS",
        "GPT Image front image, local bundle baking, active storage, and active resolve remain wired",
    )


def check_renderer_face_patch_route() -> CheckResult:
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
        return CheckResult("renderer face patch route", "FAIL", "; ".join(errors))
    return CheckResult("renderer face patch route", "PASS", "face-patch renderer path is present")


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


def check_recording_privacy_cover() -> CheckResult:
    compositor = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/GpuCameraMaskCompositor.kt"
    )
    render_block = section_between(
        compositor,
        "private fun renderCameraToTarget",
        "private fun drawCameraFrame",
    )
    errors: list[str] = []
    required = (
        "val isVideoTarget = (target.targets and CameraEffect.VIDEO_CAPTURE) != 0",
        "val facePatchReady = if (isVideoTarget && hasFreshRecordingFaceResult())",
        "if (isVideoTarget && !facePatchReady)",
        "clearVideoPrivacyCover()",
        "drawCameraFrame(target)",
    )
    if not render_block:
        errors.append("GpuCameraMaskCompositor.kt renderCameraToTarget block missing")
    for marker in required:
        if marker not in render_block:
            errors.append(f"recording privacy cover marker missing {marker}")
    if "private fun clearVideoPrivacyCover()" not in compositor:
        errors.append("GpuCameraMaskCompositor.kt missing clearVideoPrivacyCover")
    if "private fun hasFreshRecordingFaceResult()" not in compositor:
        errors.append("GpuCameraMaskCompositor.kt missing recording face-result freshness guard")
    if "VIDEO_PRIVACY_COVER_A = 1f" not in compositor:
        errors.append("recording privacy cover must be opaque")
    if "RECORDING_FACE_RESULT_STALE_MS = 900L" not in compositor:
        errors.append("recording face-result freshness threshold must match the renderer stale window")
    if errors:
        return CheckResult("recording privacy cover", "FAIL", "; ".join(errors))
    return CheckResult(
        "recording privacy cover",
        "PASS",
        "video frames without a renderable face patch are covered before camera draw",
    )


CHECKS = (
    check_active_local_only_runtime,
    check_template_face_patch_assets,
    check_generation_flow_preserved,
    check_renderer_face_patch_route,
    check_face_patch_prediction_guard,
    check_camerax_viewport_contract,
    check_recording_privacy_cover,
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

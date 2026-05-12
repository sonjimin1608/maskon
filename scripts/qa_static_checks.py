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
MORPH_QUALITY = "face_patch_only_glb_hidden"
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
        errors.append("Native supported mask ids are not MVP-only")
    if "SegmentedButton<String>" in flutter or "pink_hair" in flutter or "'red_hair'" in flutter:
        errors.append("try-on screen still exposes non-MVP mask selection")
    if errors:
        return CheckResult("try-on MVP defaults", "FAIL", "; ".join(errors))
    return CheckResult("try-on MVP defaults", "PASS", "try-on enters only red_hair_mv_debug")


def check_generation_flow_preserved() -> CheckResult:
    screen = read_text("lib/screens/debug/filament_test_screen.dart")
    gemini = read_text("lib/services/gemini_image_sheet_client.dart")
    tripo = read_text("lib/services/tripo_client.dart")
    splitter = read_text("lib/services/image_sheet_splitter.dart")
    errors: list[str] = []
    required_screen_markers = (
        "maskPromptCategories",
        "buildMaskCategoryPrompt",
        "GeminiImageSheetClient",
        "generateMaskSheet",
        "ImageSheetSplitter",
        "splitForTripoOrder",
        "TripoClient",
        "generateMaskFromViews",
        "_loadFile('generation'",
    )
    for marker in required_screen_markers:
        if marker not in screen:
            errors.append(f"generation screen missing {marker}")
    if "sample_masks/" in screen or "_SampleControls" in screen:
        errors.append("Filament debug screen still exposes packaged sample GLBs")
    if "const List<MaskPromptCategory> maskPromptCategories" not in gemini:
        errors.append("Gemini category source list missing")
    if "buildGeminiMaskSheetPrompt" not in gemini:
        errors.append("Gemini sheet prompt builder missing")
    if "'/models/$model:generateContent'" not in gemini:
        errors.append("Gemini API request marker missing")
    if "https://api.tripo3d.ai/v2/openapi" not in tripo:
        errors.append("Tripo API base URL missing")
    if "tripoViewOrder" not in splitter:
        errors.append("image sheet Tripo view order missing")
    if errors:
        return CheckResult("category API generation flow", "FAIL", "; ".join(errors))
    return CheckResult("category API generation flow", "PASS", "Gemini and Tripo category flow remains wired")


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
            errors.append("manifest and rig must use face_patch_only_glb_hidden")
    if errors:
        return CheckResult("debug face patch bundle", "FAIL", "; ".join(errors))
    return CheckResult("debug face patch bundle", "PASS", "only the GLB-less MVP face patch bundle remains")


def check_renderer_mvp_route() -> CheckResult:
    renderer = read_text(
        "package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt"
    )
    errors: list[str] = []
    required = (
        "shouldUseFacePatchOnlyGlbHidden",
        "loadFacePatchOnlyGlbHidden",
        "setupCanonicalFacePatchGeometry",
        "updateLegacyCanonicalPositions",
        "configureFrameCamera",
        "FACE_PATCH_ONLY_GLB_HIDDEN_POLICY",
    )
    for marker in required:
        if marker not in renderer:
            errors.append(f"renderer missing {marker}")
    if errors:
        return CheckResult("renderer MVP face patch route", "FAIL", "; ".join(errors))
    return CheckResult("renderer MVP face patch route", "PASS", "face-patch-only renderer path is present")


CHECKS = (
    check_try_on_defaults,
    check_generation_flow_preserved,
    check_debug_bundle_contract,
    check_renderer_mvp_route,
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

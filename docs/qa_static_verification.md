# QA/static verification

This runbook covers the MVP face-patch path:

- The camera try-on screen loads only `red_hair_mv_debug`.
- `red_hair_mv_debug` is a GLB-less `hybrid_canonical_overlay` bundle with
  `face_patch_only_glb_hidden`.
- Category selection, Gemini front-image generation, native face-patch bundle
  baking, and local generated-mask loading remain available from the debug
  generation screen.

## MVP static verifier

Run from the repository root:

```powershell
python scripts/qa_static_checks.py --strict
```

The static verifier checks:

- Flutter/native try-on defaults point to `red_hair_mv_debug`.
- Native supported mask ids are limited to `red_hair_mv_debug`.
- The debug generation flow still references the category list, Gemini front
  image client, local mask library, native bundle bridge, and AR try-on launch.
- Only the `red_hair_mv_debug` face-patch bundle remains under
  `package/maskon_core/android/src/main/assets/mask_tryon/`, alongside the
  shared `canonical_unlit.filamat`.
- The renderer still exposes the face-patch-only route.
- `CameraPreviewView.kt` keeps preview and analysis bound through CameraX
  `UseCaseGroup`/`ViewPort` and uses `ResolutionSelector` for analysis sizing.
- The legacy `setTargetResolution(ANALYSIS_TARGET_RESOLUTION)` crop path does
  not return.

## Bundle verifier

Run the bundle verifier after regenerating or copying runtime assets:

```powershell
python scripts/verify_full_glb_morph_readiness.py --strict
```

The default target is:

```text
package/maskon_core/android/src/main/assets/mask_tryon/red_hair_mv_debug
```

The verifier checks manifest hashes, required sidecars, `mask.rig.json`
contract fields, and that no `mask.glb` is packaged.

## Manifest writer

Regenerate only the MVP bundle manifest:

```powershell
python scripts/write_mask_bundle_manifests.py
```

The writer intentionally supports only `red_hair_mv_debug`.

## Preserved generation-flow tests

These tests guard the category/API generation path and local mask storage:

```powershell
flutter test test/gemini_front_mask_client_test.dart test/local_mask_library_test.dart
```

## App smoke checks

Run the narrower Dart scaffold check:

```powershell
flutter test test/qa_static_scaffolding_test.dart
```

Run Android JVM unit tests when native renderer files change:

```powershell
cd android
.\gradlew.bat :maskon_core:testDebugUnitTest
cd ..
```

Run a final APK build for integration:

```powershell
flutter build apk --debug
```

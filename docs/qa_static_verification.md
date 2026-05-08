# QA/static verification

This runbook is for static and low-risk verification around the native mask
runtime contracts. It is intentionally source-based until the runtime exposes
small pure classes for geometry contracts, face-lost visibility, and morph QA.

## Static verifier

Run from the repository root:

```powershell
python scripts/qa_static_checks.py
```

Use strict mode when CI should fail on documented-but-not-yet-wired contracts:

```powershell
python scripts/qa_static_checks.py --strict
```

Current checks cover:

- 478 MediaPipe landmarks vs 468 canonical mesh separation.
- Front-camera mirror handling and left/right camera controls.
- Face-lost hold-then-hide state-machine markers.
- Stable expression QA option names.
- Morph verifier expectations around ARKit 52 blendshape weights/manifests.
- Offline auto-rig scaffolding markers for the full-GLB mask builder,
  landmark-region generator, GLB writer, and quality gate.
- Runtime pose markers for `facialTransformationMatrixes`, GLB root transforms,
  `TransformManager.setTransform`, and `FaceLostStatePolicy<EnginePose>`.

## Offline auto-rig release gate

Run the numeric quality gate after the auto-rig writer emits a region report and
writer report:

```powershell
python scripts/auto_rig_quality.py `
  package/maskon_core/android/src/main/assets/mask_tryon/<bundle> `
  --regions build/auto_rig/<bundle>/regions.json `
  --writer-report build/auto_rig/<bundle>/writer_report.json
```

Use strict mode for release candidates:

```powershell
python scripts/auto_rig_quality.py `
  package/maskon_core/android/src/main/assets/mask_tryon/<bundle> `
  --regions build/auto_rig/<bundle>/regions.json `
  --writer-report build/auto_rig/<bundle>/writer_report.json `
  --strict
```

Strict mode promotes critical numeric failures to errors. The gate checks:

- 10 required morph targets and 3 optional brow morph targets.
- Protected-region delta limits default to `max <= 0.0025`,
  `p95 <= 0.0010`, and `mean <= 0.0003`.
- Moved-vertex count and min/max delta range. When `perMorph` or
  `morphStats` is present, each required morph must move at least 10 vertices.
  Without per-morph stats, the aggregate moved count must be at least 10.
- Moved-vertex ratio is checked per morph when possible. The default upper
  bound is `0.35`; `jawOpen` and `mouthPucker` may use `0.45`. Aggregate-only
  reports use the relaxed `0.45` bound and emit a warning because the gate
  cannot prove which morph caused the movement.
- Region vertex counts and overlap ratio. Region groups `mouth`, `jaw`, `eye`,
  and `brow` default to `max(20, totalVertices * 0.03)`.
- Full-GLB high-poly matching may make the 3% threshold too large for current
  rough region reports. If the regions report provides `thresholds`, those
  values are authoritative. If it provides `adaptiveFullGlbThreshold`, the gate
  uses that value before falling back to the default 3% rule.
- Preview stats when a renderer reports them.

If no renderer is available in the environment, the gate records a
`previewUnavailable` warning instead of inventing a placeholder image. Numeric
vertex stats still run and strict mode still fails critical numeric regressions.

## Flutter and Dart tests

Run all root tests:

```powershell
flutter test
```

Run only this scaffold pin:

```powershell
flutter test test/qa_static_scaffolding_test.dart
```

Run package-level Dart tests when `package/maskon_core/test/` gains pure tests:

```powershell
Push-Location package/maskon_core
flutter test
Pop-Location
```

## Android unit tests

Run Android JVM unit tests for the native package module:

```powershell
cd android
.\gradlew.bat :maskon_core:testDebugUnitTest
cd ..
```

If Gradle does not expose the Flutter plugin module by that name in a given
checkout, list tasks first:

```powershell
cd android
.\gradlew.bat tasks --all | Select-String -Pattern "testDebugUnitTest|maskon_core"
cd ..
```

## Morph verifier expectations

Until a dedicated morph verifier exists, the static verifier pins the public
expectations:

- `MaskonConstants.blendshapeCount == 52`
- `FaceBlendshapeFrame.expectedWeightCount == 52`
- rigging output keeps `blendshapeManifestBytes`
- the current validator rejects zero morph output

When a pure verifier is added, keep these source checks as a smoke gate and add
data-driven tests for invalid weight count, missing manifest, and named QA
poses.

## Low-end performance checks

Use a connected low-end or throttled Android device. The goal is to catch
obvious regressions before deeper profiling.

```powershell
adb devices
flutter run --profile -d <deviceId>
```

Smoke flow:

- Open the mask try-on camera.
- Switch front/back camera twice and confirm left/right movement is mirrored
  only on the front camera.
- Cover the face briefly and confirm the mask does not flicker before it hides.
- Keep the face visible for 60 seconds and watch for sustained jank or memory
  growth.

Optional frame stats:

```powershell
adb shell dumpsys gfxinfo com.maskon.maskon framestats
adb shell dumpsys meminfo com.maskon.maskon
```

# maskon

This Project is made by Son, Myung, Hoom.

`maskon` is a Flutter app shell with camera UI and permission handling in the
root app. The Android-native AR mask pipeline now lives in the local
`package/maskon_mask_core` Flutter plugin so future SNS features can be built
separately from mask fitting, rendering, capture, and mask asset tooling.

## Package layout

- Root `lib/`: Flutter UI, preview composition widgets, debug overlay painters,
  and app-level permission flow.
- `package/maskon_mask_core/lib/`: Dart controller and data models for the
  existing `maskon/camera`, `maskon/faceMesh`, and `maskon/maskDebug` channels.
- `package/maskon_mask_core/android/`: CameraX, MediaPipe, Filament mask
  rendering, skin mapping, capture/export, and JVM tests.
- `package/maskon_mask_core/masksample/`: bundled sample GLB mask and rig.
- `package/maskon_mask_core/tool/`: mask asset preprocessing and QA tooling.

## Android face tracking

- Android face tracking uses MediaPipe Face Landmarker facial geometry for
  fitted mask placement.
- The fitted mask transform is driven by the MediaPipe facial transformation
  matrix plus the rig-specific local attach solve.
- Channel names remain unchanged:
  - `maskon/camera`
  - `maskon/faceMesh`
  - `maskon/maskDebug`
- ML Kit selfie segmentation is still used for skin mapping only.

## Android requirements

- Android `minSdk` is `24`.
- The app depends on the local `maskon_mask_core` plugin through
  `pubspec.yaml`.
- The MediaPipe model asset is bundled by the plugin at
  `package/maskon_mask_core/android/src/main/assets/mediapipe/face_landmarker.task`.

## Validation

Recommended local validation before shipping Android mask changes:

- `flutter analyze`
- `flutter test`
- `Push-Location package\maskon_mask_core; flutter analyze; flutter test; Pop-Location`
- `Push-Location android; $env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'; .\gradlew.bat :maskon_mask_core:compileDebugKotlin; Pop-Location`
- `Push-Location android; $env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'; .\gradlew.bat :maskon_mask_core:testDebugUnitTest; Pop-Location`
- `Push-Location android; $env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'; .\gradlew.bat :app:compileDebugKotlin; Pop-Location`
- `python -m pytest package\maskon_mask_core\tool\tests`

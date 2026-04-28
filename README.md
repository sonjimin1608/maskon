# maskon

This Project is made by Son, Myung, Hoom

`maskon` is a Flutter app with an Android-native AR mask pipeline. The live preview, still capture, and video recording paths are composited on Android, while Flutter keeps the current camera UI, debug mesh view, and mask inspector controls.

## Android face tracking

- Android face tracking now uses MediaPipe Face Landmarker facial geometry for fitted mask placement.
- The fitted mask transform is driven by the MediaPipe facial transformation matrix plus a rig-specific bind matrix derived from `fitAnchors`.
- Flutter channel names and payload shapes remain unchanged:
  - `maskon/camera`
  - `maskon/faceMesh`
  - `maskon/maskDebug`
- ML Kit selfie segmentation is still used for skin mapping only.

## Android requirements

- Android `minSdk` is `24`.
- The app bundles the MediaPipe model asset at `android/app/src/main/assets/mediapipe/face_landmarker.task`.
- The sample rig and mask assets remain under `masksample/`.

## Validation

Recommended local validation before shipping Android changes:

- `flutter analyze`
- `flutter test`
- `$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'; .\gradlew.bat :app:assembleDebug`
- `$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'; .\gradlew.bat :app:testDebugUnitTest`

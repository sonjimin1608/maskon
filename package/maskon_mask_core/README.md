# maskon_mask_core

Local Flutter plugin for the MaskOn Android mask pipeline.

This package owns the Android-native camera, MediaPipe face tracking, Filament
mask rendering, skin mapping, photo/video export, sample mask assets, and mask
asset tooling. The root app owns user-facing Flutter UI and permission flow.

The public Dart surface is intentionally small:

- `MaskCameraController`
- `MaskCameraInitResult`
- `NativeFaceMeshEvent` / `NativeFaceMesh`
- `MaskDebugSnapshot`
- `MaskDebugOptions`

The existing channel names remain stable for the root app:

- `maskon/camera`
- `maskon/faceMesh`
- `maskon/maskDebug`

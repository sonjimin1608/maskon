# MediaPipe Models

이 디렉토리에는 MaskOn 의 §4.2 MediaPipe Face Blendshapes 통합에 필요한 모델 파일이 들어간다.

## 필요 모델

### `face_landmarker.task` (필수, git 추적 제외)

Google MediaPipe FaceLandmarker — 478 face landmark + 52 ARKit-호환 blendshape 출력.

- **다운로드**: https://developers.google.com/mediapipe/solutions/vision/face_landmarker#models
  → `face_landmarker.task` (~3.8 MB) 의 latest 버전을 받아 본 디렉토리에 위치시킨다.
- **버전 정책**: MediaPipe Tasks Vision 0.10.14 (`package/maskon_core/android/build.gradle.kts` 참조) 와 호환되는 모델만 사용.
- **로딩 코드**: `mediapipe/face_landmarker.task` 경로로 `BaseOptions.builder().setModelAssetPath(...)` 에서 로드.

### `selfie_multiclass_256x256.tflite` (필수, git 추적 제외)

Google MediaPipe Image Segmenter — Selfie Multiclass. 6 클래스 (background / hair / body-skin / face-skin / clothes / others) confidence mask 출력. Head-swap 의 hair-inclusive head mask (hair + face-skin 결합) 산출에 사용.

- **다운로드**:
  ```
  curl -L -o selfie_multiclass_256x256.tflite \
    https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite
  ```
  (~16 MB float32. float16 변형은 ~8 MB.)
- **로딩 코드**: `mediapipe/selfie_multiclass_256x256.tflite` 경로로 `ImageSegmenter` 에서 로드 (`HeadSegmenter.kt`).

## .task / .tflite 파일 압축 비활성화

`build.gradle.kts` 의 `androidResources.noCompress` 에 `"task"`, `"tflite"` 가 등록되어 있어 빌드 시 압축되지 않고 raw asset 으로 보관된다. 이는 MediaPipe 가 mmap 으로 직접 로드하기 위함이다.

## git 추적

binary 모델 파일은 `.gitignore` 의 `*.task` / `*.tflite` / `*.onnx` 패턴으로 제외 (별도 배포 파이프라인 또는 개발자 로컬 다운로드 가정). 본 README 만 추적된다.

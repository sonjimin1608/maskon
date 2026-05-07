# maskon_core

## Android Runtime Boundary

`android/` owns the native mask runtime: CameraX preview/analysis, MediaPipe
FaceLandmarker, Filament PlatformViews/renderers, plugin channel registration,
and bundled Android assets. Do native mask runtime work here rather than in the
root app.

The root Flutter app should stay a UI shell: route screens, request
permissions, and call the public `maskon_core` Dart API. It should not register
native mask PlatformViews or carry CameraX/MediaPipe/Filament dependencies.

MaskOn Phase 0 도메인 코어 패키지. 외부 UI 코드는 `package:maskon_core/maskon_core.dart`
한 줄 import 으로 아래 4개 모듈에 접근한다.

- `mask_pipeline` — Nano Banana 2 default + GPT Image / Seedream / Nano Banana Pro
  fallback path 를 추상화한 4-Stage 마스크 생성 파이프라인.
- `native_bridge` — Kotlin/C++ 네이티브 (Filament 3D 렌더링, MediaPipe Face Blendshapes,
  CameraX 촬영) 와 Flutter 사이 단일 출처 브릿지.
- `identity` — 1인 1마스크 + 부계정 ₩3,900 슬롯 (최대 3 정체성, 변경 불가) 정책.
- `feed` — 영상 피드 데이터 모델 + 컨트롤러.

내부 구현은 `lib/src/` 아래에 격리되어 있고, 외부에 노출할 심볼은 `lib/maskon_core.dart`
의 barrel export 가 단일 출처다.

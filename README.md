# MaskOn

## 현재 작업 상태

기준일: 2026-05-13

이 작업트리의 현재 try-on 런타임은 **MVP face patch only** 경로가 기준이다.
기본 패키지 마스크는 `red_hair_mv_debug` 하나이며, 전체 `mask.glb`를 렌더링하지 않는다.
렌더러는 MediaPipe 얼굴 랜드마크로 canonical face patch 정점만 갱신하고,
텍스처는 `mask.face.jpg`를 사용한다.

현재 활성 계약은 다음과 같다.

| 항목 | 현재 값 |
|---|---|
| 기본 mask id | `red_hair_mv_debug` |
| runtime profile | `hybrid_canonical_overlay` |
| morph quality / render policy | `face_patch_only_glb_hidden` |
| packaged GLB | 없음. `mask.glb`를 번들에 넣지 않는다. |
| 얼굴 정점 갱신 | MediaPipe 468개 face landmark를 canonical vertex buffer 첫 468개에 직접 overwrite |
| subdivision | `mask.parent_map.bin` 기반 midpoint subdivision |
| 기본 패키지 번들 위치 | `package/maskon_core/android/src/main/assets/mask_tryon/red_hair_mv_debug/` |
| 공유 Filament material | `package/maskon_core/android/src/main/assets/mask_tryon/canonical_unlit.filamat` |

이 README에서 말하는 "현재 경로"는 `red_hair`, `pink_hair`, `mobile_proxy_morph`,
`mobile_source_landmark_sparse`, `canonical_with_attached_extras`가 아니라
`red_hair_mv_debug` face patch only 경로를 뜻한다.

## 런타임 경계

`package/maskon_core/android/`가 Android native mask runtime을 소유한다.

- CameraX preview / analysis
- MediaPipe FaceLandmarker
- Filament renderer / PlatformView
- Flutter method channel 등록
- Android mask assets
- face patch bundle 생성

루트 Flutter 앱은 UI shell 역할만 한다.

- route / permission UX
- Supabase auth / feed 화면
- debug front-mask generator 화면
- `maskon_core` public Dart API 호출

native mask runtime을 바꿔야 하면 먼저 `package/maskon_core/` 아래에서 처리한다.
루트 `android/app` 또는 루트 `lib/`는 앱 진입점, 권한, 화면 연결이 필요할 때만 만진다.

## 현재 try-on 흐름

1. `lib/screens/camera/mask_try_on_screen.dart`
   - 기본값은 `red_hair_mv_debug`.
   - packaged mask 선택지는 기본 마스크 하나다.
   - 저장된 local face patch bundle이 있으면 `setLocalMaskBundle`로 로드한다.

2. `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt`
   - native 기본 mask id는 `red_hair_mv_debug`.
   - packaged supported mask id도 `red_hair_mv_debug` 하나다.
   - `local_` prefix의 생성 번들은 별도 디렉터리에서 로드할 수 있다.

3. `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt`
   - `face_patch_only_glb_hidden` 정책이면 GLB 렌더링 없이 canonical face patch route를 탄다.
   - 런타임 얼굴 landmark로 canonical positions를 갱신한다.
   - `configureFrameCamera`와 legacy canonical update 경로가 face patch 표시 크기와 위치를 담당한다.

4. `package/maskon_core/android/src/main/assets/mask_tryon/red_hair_mv_debug/`
   - 포함 파일:
     - `mask.bundle.json`
     - `mask.rig.json`
     - `mask.face.jpg`
     - `mask.indices.bin`
     - `mask.uvs.bin`
     - `mask.parent_map.bin`
   - 포함하지 않는 파일:
     - `mask.glb`
     - blendshape / sparse weight / proxy morph 관련 sidecar

## face patch bundle 구조

`mask.rig.json`의 핵심 계약은 다음과 같다.

- `profile = "hybrid_canonical_overlay"`
- `morphQuality = "face_patch_only_glb_hidden"`
- `glbPolicy = "face_patch_only_no_glb"`
- `canonicalDirectRig.baseVertexCount = 468`
- `canonicalDirectRig.runtimeLandmarks = 478`
- `canonicalDirectRig.directLandmarkVertexOverwrite = true`
- `canonicalDirectRig.directLandmarkVertexOverwriteScope = "first_468_canonical_vertices"`
- `targetCount = 0`
- `morphTargetNames = []`

현재 기본 번들은 face patch용 텍스처와 canonical topology sidecar만 갖는다.
전체 머리카락/마스크 GLB를 head pose에 붙이는 구조가 아니다.

## 생성 플로우

debug front-mask generator는 유지되어 있다.

관련 파일:

- `lib/screens/debug/filament_test_screen.dart`
- `lib/services/gemini_image_sheet_client.dart`
- `lib/services/local_mask_library.dart`
- `package/maskon_core/lib/src/native_bridge/face_patch_bundle_bridge.dart`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FacePatchBundleBridge.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FacePatchBundleWriter.kt`

생성 흐름:

1. 사용자가 카테고리 선택으로 Gemini front mask 이미지를 만들거나 갤러리에서 정면 이미지를 고른다.
2. native `FacePatchBundleBridge`가 정면 이미지에서 MediaPipe landmark를 검출한다.
3. 이미지가 `mask.face.jpg`로 저장된다.
4. 기본 번들의 `mask.indices.bin`, `mask.parent_map.bin`, `canonical_unlit.filamat`을 복사한다.
5. 검출 landmark와 parent map으로 `mask.uvs.bin`을 만든다.
6. `FacePatchBundleWriter`가 `mask.rig.json`과 `mask.bundle.json`을 쓴다.
7. `LocalMaskLibrary`가 local bundle metadata를 저장하고, try-on 화면에서 해당 bundle을 열 수 있다.

생성 번들도 기본 번들과 같은 face patch only 계약을 따른다.

## 필수 준비물

| 항목 | 내용 |
|---|---|
| Flutter / Dart | `pubspec.yaml` 기준 Dart SDK `^3.11.4` |
| Android SDK | Android build와 실기기 실행 가능 상태 |
| JDK | Android Gradle Plugin 호환 JDK, JDK 17 권장 |
| Windows Developer Mode | Flutter plugin symlink 때문에 Windows에서는 필요 |
| Android device | CameraX / MediaPipe / Filament try-on 검증은 실기기 권장 |
| MediaPipe model | `package/maskon_core/android/src/main/assets/mediapipe/face_landmarker.task` |
| `.env` | 루트 `.env`가 Flutter asset으로 필요 |

Windows Developer Mode:

```powershell
start ms-settings:developers
```

MediaPipe 모델은 아래 README를 따른다.

```text
package/maskon_core/android/src/main/assets/mediapipe/README.md
```

## `.env`

루트 앱은 시작 시 `.env`를 읽는다. 이 파일은 비밀값을 담을 수 있으므로 커밋하지 않는다.

앱 실행에 필요한 값:

```dotenv
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
```

debug front-mask generator에서 Gemini 생성을 쓰려면 추가로 필요하다.

```dotenv
GEMINI_API_KEY=...
```

아래 값들은 기존 mask pipeline API 실험용으로 남아 있지만, 현재 face patch only try-on
기본 경로에는 필수가 아니다.

```dotenv
NANO_BANANA_API_KEY=
GPT_IMAGE_API_KEY=
SEEDREAM_API_KEY=
HUNYUAN3D_ENDPOINT=
EMBEDDING_ENDPOINT=
MASK_ASSET_CDN_BASE_URL=
```

## 설치와 실행

루트에서 실행한다.

```powershell
flutter pub get
```

Android 실기기 확인:

```powershell
flutter devices
flutter run -d <device-id>
```

APK smoke build:

```powershell
flutter build apk --debug
```

## 검증

현재 face patch only 계약의 가장 좁은 정적 검증:

```powershell
python scripts/qa_static_checks.py --strict
```

기본 번들 manifest / rig / sidecar 검증:

```powershell
python scripts/verify_full_glb_morph_readiness.py --strict
```

manifest만 다시 쓰거나 확인할 때:

```powershell
python scripts/write_mask_bundle_manifests.py --check
python scripts/write_mask_bundle_manifests.py
```

Dart scaffold / generator 저장 플로우 테스트:

```powershell
flutter test test/qa_static_scaffolding_test.dart
flutter test test/gemini_front_mask_client_test.dart test/local_mask_library_test.dart
```

native unit test:

```powershell
cd android
.\gradlew.bat :maskon_core:testDebugUnitTest
cd ..
```

renderer나 CameraX 쪽을 바꿨다면 마지막에 APK build까지 확인한다.

```powershell
flutter build apk --debug
```

## 주요 파일

```text
lib/
  main.dart
  app.dart
  screens/
    camera/mask_try_on_screen.dart
    debug/filament_test_screen.dart
  services/
    gemini_image_sheet_client.dart
    local_mask_library.dart

package/maskon_core/
  lib/
    maskon_core.dart
    src/native_bridge/
      channels.dart
      face_patch_bundle_bridge.dart
  android/src/main/
    kotlin/com/maskon/maskon_core/
      CameraPreviewView.kt
      FacePatchBundleBridge.kt
      FacePatchBundleWriter.kt
      MaskFilamentRenderer.kt
      MaskonCorePlugin.kt
    assets/
      mediapipe/
        README.md
        face_landmarker.task
      mask_tryon/
        canonical_unlit.filamat
        red_hair_mv_debug/
          mask.bundle.json
          mask.rig.json
          mask.face.jpg
          mask.indices.bin
          mask.uvs.bin
          mask.parent_map.bin

scripts/
  qa_static_checks.py
  verify_full_glb_morph_readiness.py
  write_mask_bundle_manifests.py
```

## 현재 기준에서 legacy인 것

아래 이름들은 파일이나 백업에 남아 있을 수 있지만, 현재 기본 try-on 계약이 아니다.

- `red_hair`
- `pink_hair`
- `sample_masks`
- `mobile_proxy_morph`
- `mobile_source_landmark_sparse`
- `canonical_with_attached_extras`
- `mask.glb` 기반 full GLB 렌더링
- blendshape target 기반 expression deformation

특히 `.agent/backups/mvp_face_patch_cleanup_20260512/` 아래 파일은 백업이다.
현재 runtime truth는 `package/maskon_core/android/src/main/assets/mask_tryon/` 아래 실제 파일이다.

## 자주 나는 문제

| 증상 | 확인할 것 |
|---|---|
| `Building with plugins requires symlink support` | Windows Developer Mode 켜기 |
| 앱 시작 시 Supabase 설정 오류 | 루트 `.env`의 `SUPABASE_URL`, `SUPABASE_ANON_KEY` 확인 |
| Gemini 생성 실패 | `.env`의 `GEMINI_API_KEY` 확인 |
| face patch bundle 생성 실패 | `mediapipe/face_landmarker.task` 존재 여부와 정면 이미지 얼굴 검출 여부 확인 |
| 기본 try-on에서 다른 마스크가 보임 | `MaskTryOnScreen`, `CameraPreviewView`, `mask_tryon/`에 legacy bundle이 남았는지 `qa_static_checks.py --strict`로 확인 |
| bundle 검증 실패 | `scripts/write_mask_bundle_manifests.py`로 manifest 재생성 후 `verify_full_glb_morph_readiness.py --strict` 실행 |

## 작업 원칙

- 현재 MVP에서는 face patch only 경로를 유지한다.
- GLB, proxy morph, sparse landmark, attached extras를 되살리는 변경은 별도 작업으로 분리한다.
- native runtime 변경은 `package/maskon_core/` 안에서 먼저 해결한다.
- README를 바꿀 때는 `docs/qa_static_verification.md`와 검증 스크립트의 현재 계약도 함께 확인한다.

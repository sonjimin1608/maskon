# MaskOn

## 현재 기준

현재 try-on/capture 기준은 active fixed mask를 local bundle로 resolve하는 active-local-only face patch 경로다. 앱은 패키지에 고정 debug mask bundle을 싣지 않고, 사용자가 생성한 active mask bundle을 local storage에서 로드한다.

패키지 asset에는 local bundle 생성에 필요한 template sidecar와 shared material만 둔다.

```text
package/maskon_core/android/src/main/assets/mask_tryon/template_face_patch/
  mask.indices.bin
  mask.parent_map.bin

package/maskon_core/android/src/main/assets/mask_tryon/canonical_unlit.filamat
```

`package/maskon_core/android/src/main/assets/mask_tryon/red_hair_mv_debug/`는 존재하면 안 된다. 런타임 코드에 `red_hair_mv_debug`, `DEFAULT_MASK_ID`, `SUPPORTED_MASK_IDS`가 남아 있으면 QA 실패 대상이다.

## 런타임 흐름

1. category 선택으로 GPT Image front image를 만든다.
2. `FacePatchBundleBridge`가 front image에서 MediaPipe landmark를 검출한다.
3. bridge가 `template_face_patch`의 `mask.indices.bin`, `mask.parent_map.bin`과 root `canonical_unlit.filamat`를 사용해 local face patch bundle을 만든다.
4. `LocalMaskLibrary`가 `generated_masks/<maskId>/` 아래 metadata와 bundle 경로를 저장한다.
5. active mask service/storage가 bundle을 `mask-bundles` storage와 `active_fixed_masks` record로 저장한다.
6. `MaskTryOnScreen`과 `CustomCameraScreen`은 active fixed mask를 local bundle로 resolve한 뒤 `MaskTryOnPreview`에 `maskId`와 `localBundleDir`를 넘긴다.

관련 파일:

- `lib/services/gemini_image_sheet_client.dart`
- `lib/services/local_mask_library.dart`
- `lib/services/storage_service.dart`
- `lib/providers/auth_provider.dart`
- `lib/services/auth_service.dart`
- `lib/screens/auth/signup_screen.dart`
- `lib/screens/camera/mask_try_on_screen.dart`
- `lib/screens/camera/custom_camera_screen.dart`
- `package/maskon_core/lib/src/native_bridge/face_patch_bundle_bridge.dart`
- `package/maskon_core/lib/src/native_bridge/mask_try_on_preview.dart`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FacePatchBundleBridge.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt`

## 환경

root `.env`에는 최소 Supabase 값이 필요하다.

```dotenv
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
```

GPT Image front image API key must stay in Supabase Edge Function secrets, not the app `.env`.

```dotenv
GPT_IMAGE_API_KEY=...
```

## 실행

```powershell
flutter pub get
flutter devices
flutter run -d <device-id>
```

APK smoke build:

```powershell
flutter build apk --debug
```

## 검증

정적 계약 검증:

```powershell
python scripts/qa_static_checks.py --strict
```

local bundle 검증:

```powershell
python scripts/verify_face_patch_bundle.py <local-bundle-dir>
```

APK asset 검증:

```powershell
python scripts/verify_apk_face_patch_assets.py
```

QA scaffold test:

```powershell
flutter test test/qa_static_scaffolding_test.dart
```

generation/local storage test:

```powershell
flutter test test/gemini_front_mask_client_test.dart test/local_mask_library_test.dart
```

Android JVM test:

```powershell
cd android
.\gradlew.bat :maskon_core:testDebugUnitTest
cd ..
```

## 작업 원칙

- packaged debug mask bundle을 되살리지 않는다.
- local/generated bundle 검증은 명시적인 bundle path로 한다.
- `scripts/write_mask_bundle_manifests.py`는 deprecated이며 실행 시 실패한다.
- 런타임 변경은 먼저 `package/maskon_core/` 안에서 해결하고, root app 변경은 active mask resolve에 필요한 범위로 제한한다.

# MaskOn

## 현재 기준

현재 try-on 런타임은 `red_hair_mv_debug` face patch only 경로가 기준이다.
전체 3D 모델을 로드하지 않고, MediaPipe 얼굴 랜드마크로 canonical face patch vertex buffer를 갱신한다.

기본 패키지 번들은 다음 위치에 있다.

```text
package/maskon_core/android/src/main/assets/mask_tryon/red_hair_mv_debug/
```

번들 파일:

- `mask.bundle.json`
- `mask.rig.json`
- `mask.face.jpg`
- `mask.indices.bin`
- `mask.uvs.bin`
- `mask.parent_map.bin`

공유 material:

```text
package/maskon_core/android/src/main/assets/mask_tryon/canonical_unlit.filamat
```

## 런타임 흐름

1. Flutter try-on 화면은 기본 `maskId`로 `red_hair_mv_debug`를 넘긴다.
2. `CameraPreviewView`가 packaged bundle 또는 local generated bundle을 준비한다.
3. `MaskFilamentRenderer`가 face patch geometry와 texture를 Filament renderable로 만든다.
4. 매 프레임 MediaPipe 얼굴 랜드마크가 들어오면 canonical vertex position을 갱신한다.

관련 파일:

- `lib/screens/camera/mask_try_on_screen.dart`
- `lib/screens/debug/filament_test_screen.dart`
- `lib/services/gemini_image_sheet_client.dart`
- `lib/services/local_mask_library.dart`
- `package/maskon_core/lib/src/native_bridge/face_patch_bundle_bridge.dart`
- `package/maskon_core/lib/src/native_bridge/mask_try_on_preview.dart`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FacePatchBundleBridge.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FacePatchBundleWriter.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt`

## 생성 흐름

Debug generator는 Gemini front image 또는 gallery front image에서 face patch bundle을 만든다.

1. 정면 이미지를 준비한다.
2. native `FacePatchBundleBridge`가 MediaPipe landmark를 검출한다.
3. `mask.face.jpg`, `mask.uvs.bin`, `mask.rig.json`, `mask.bundle.json`을 쓴다.
4. `LocalMaskLibrary`가 local bundle metadata를 저장한다.
5. try-on 화면에서 `setLocalMaskBundle`로 해당 bundle을 로드한다.

## 환경

루트 `.env`에는 최소 Supabase 값이 필요하다.

```dotenv
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
```

Debug generator를 쓰려면 Gemini 키도 필요하다.

```dotenv
GEMINI_API_KEY=...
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

번들 검증:

```powershell
python scripts/verify_face_patch_bundle.py --strict
```

Manifest 확인/재생성:

```powershell
python scripts/write_mask_bundle_manifests.py --check
python scripts/write_mask_bundle_manifests.py
```

Dart 테스트:

```powershell
flutter test test/qa_static_scaffolding_test.dart
flutter test test/gemini_front_mask_client_test.dart test/local_mask_library_test.dart
```

Android JVM 테스트:

```powershell
cd android
.\gradlew.bat :maskon_core:testDebugUnitTest
cd ..
```

## 작업 원칙

- face patch only 경로를 기본값으로 유지한다.
- native mask runtime 변경은 먼저 `package/maskon_core/` 안에서 해결한다.
- 불필요한 legacy loader, 백업 asset, 문서는 다시 추가하지 않는다.

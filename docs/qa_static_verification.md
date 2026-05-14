# QA/static verification

이 runbook은 active-local-only face patch 계약을 검증한다.

- 패키지에는 고정 debug mask bundle을 싣지 않는다.
- `red_hair_mv_debug`, `DEFAULT_MASK_ID`, `SUPPORTED_MASK_IDS`가 런타임에 남으면 실패한다.
- 패키지 asset은 local bundle 생성용 template과 shared material만 포함한다.
- 사용자의 active fixed mask는 생성, local 저장, Supabase storage/record 저장, try-on/capture resolve 흐름으로 연결된다.

## Static verifier

repository root에서 실행한다.

```powershell
python scripts/qa_static_checks.py --strict
```

검증 항목:

- `MaskTryOnScreen`, `CustomCameraScreen`, native preview/renderer/bridge runtime에 고정 debug mask id와 packaged-mask default가 남지 않았는지 확인한다.
- `package/maskon_core/android/src/main/assets/mask_tryon/template_face_patch/`에는 `mask.indices.bin`, `mask.parent_map.bin`만 있는지 확인한다.
- `package/maskon_core/android/src/main/assets/mask_tryon/canonical_unlit.filamat`가 root shared material로 남아 있는지 확인한다.
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair_mv_debug/`가 존재하면 실패한다.
- generation flow가 GPT Image 기반 `GeminiFrontMaskClient` -> `LocalMaskLibrary` -> `FacePatchBundleBridge` -> active mask service/storage -> `MaskTryOnScreen`/`CustomCameraScreen` active resolve로 이어지는지 확인한다.
- active storage/service가 `mask-bundles`, `active_fixed_masks`, `uploadActiveMaskBundle`, `saveActiveFixedMask`, active fixed mask lookup을 제공하는지 확인한다.
- renderer face-patch route, prediction guard, CameraX viewport 계약이 유지되는지 확인한다.

## Local bundle verification

generated local bundle을 명시해서 검증한다.

```powershell
python scripts/verify_face_patch_bundle.py <local-bundle-dir>
```

필요하면 manifest identity를 고정해서 확인한다.

```powershell
python scripts/verify_face_patch_bundle.py <local-bundle-dir> `
  --expected-mask-id local_123 `
  --expected-profile hybrid_canonical_overlay `
  --expected-morph-quality face_patch_only
```

검증 항목:

- `mask.bundle.json`, `mask.rig.json`이 존재하고 JSON object인지 확인한다.
- manifest와 rig의 `maskId`, `profile`, `morphQuality`가 서로 일치하는지 확인한다.
- manifest `files` 항목의 `bytes`, `sha256`이 실제 local file과 일치하는지 확인한다.
- local face patch bundle 안에 `mask.glb`가 있거나 manifest가 `mask.glb`를 참조하면 실패한다.

## APK asset verification

APK build 후 실행한다.

```powershell
python scripts/verify_apk_face_patch_assets.py
```

다른 APK를 검증하려면 경로를 넘긴다.

```powershell
python scripts/verify_apk_face_patch_assets.py path/to/app-debug.apk
```

검증 항목:

- `assets/mask_tryon/template_face_patch/`에 `mask.indices.bin`, `mask.parent_map.bin`만 packaged 되었는지 확인한다.
- `assets/mask_tryon/canonical_unlit.filamat`가 packaged 되었는지 확인한다.
- APK asset bytes와 sha256이 source asset과 일치하는지 확인한다.
- `assets/mask_tryon/red_hair_mv_debug/`가 packaged 되었으면 실패한다.

## Deprecated writer

`scripts/write_mask_bundle_manifests.py`는 deprecated다. active-local-only 계약에서는 packaged debug bundle manifest를 쓰지 않는다.

```powershell
python scripts/write_mask_bundle_manifests.py
```

이 명령은 의도적으로 실패하며, local bundle 검증은 `scripts/verify_face_patch_bundle.py <local-bundle-dir>`를 사용한다.

## Focused tests

QA scaffold test:

```powershell
flutter test test/qa_static_scaffolding_test.dart
```

generation/local storage 단위 테스트:

```powershell
flutter test test/gemini_front_mask_client_test.dart test/local_mask_library_test.dart
```

Android JVM tests:

```powershell
cd android
.\gradlew.bat :maskon_core:testDebugUnitTest
cd ..
```

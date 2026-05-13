# MaskOn 작업 목록

현재 작업 기준은 face patch only try-on이다.

## 현재 유지할 흐름

- [ ] `red_hair_mv_debug` packaged bundle 계약 유지
- [ ] Gemini/gallery front image -> local face patch bundle 생성 유지
- [ ] `MaskTryOnPreview`의 packaged/local bundle 로드 유지
- [ ] CameraX preview/analysis viewport 일치 유지
- [ ] MediaPipe face landmark 기반 canonical vertex 갱신 유지

## 다음 정리 후보

- [ ] `MaskFilamentRenderer.kt` 내부 legacy 함수명을 face patch 기준으로 더 축소
- [ ] `MaskFilamentRenderer.kt` 내부 retired profile/fallback code를 컴파일 단위로 더 축소
- [ ] `assets/models/canonical_sample.debug.png` 보존 필요 여부 확인
- [ ] `output/`, `tmp/` 실험 산출물 중 추적 필요 없는 파일 정리

## 검증

- [ ] `python scripts/qa_static_checks.py --strict`
- [ ] `python scripts/verify_face_patch_bundle.py --strict`
- [ ] `flutter test test/qa_static_scaffolding_test.dart`
- [ ] `cd android; .\gradlew.bat :maskon_core:testDebugUnitTest`
- [ ] `flutter build apk --debug`

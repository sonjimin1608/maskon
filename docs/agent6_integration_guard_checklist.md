# Agent 6 Integration Guard Checklist

작성 시점: 2026-05-10 KST
작업 트리: `C:\Users\audtp\OneDrive\Desktop\maskon-hoom-v2-worktree`
브랜치: `hoom-myung`

## 확인한 현재 사실

- `red_hair` 현재 bundle profile: `mobile_local_landmark_delta`
- `red_hair` 현재 morphQuality: `red_hair_source_glb_landmark_residual_v1`
- `red_hair` 현재 rig generator: `scripts/rig_red_hair_landmark_delta_v1.py`
- `red_hair` 현재 deformation type: `source_glb_landmark_residual_468`
- `pink_hair` 현재 bundle profile: `mobile_proxy_morph`
- `pink_hair` 현재 morphQuality: `generated_proxy_dense`
- `package/maskon_core/android/src/main/assets/mask_tryon/` 전체와 `*.glb`는 `.gitignore` 대상이다. asset/manifest 변경을 커밋해야 하면 일반 `git status`에 안 보일 수 있으므로 별도 확인이 필요하다.

## 핵심 Guard

- `red_hair`만 새 profile을 탄다.
  - `mask_tryon/red_hair/mask.bundle.json`의 `profile`은 `mobile_local_landmark_delta`여야 한다.
  - `mask_tryon/red_hair/mask.bundle.json`의 `morphQuality`는 `red_hair_source_glb_landmark_residual_v1`여야 한다.
  - `mask_tryon/red_hair/mask.rig.json`의 `profile`과 `morphQuality`도 manifest와 일치해야 한다.
  - `mask.rig.json`에는 `localDeltaDeformation.type = source_glb_landmark_residual_468`가 있어야 한다.
  - `localDeltaDeformation.directLandmarkVertexOverwrite`는 `false`여야 한다.
  - `localDeltaDeformation.geometryUpdateMode`는 `gltfio_set_geometry_at`이어야 한다.
  - manifest에는 `mask.base_positions.bin`, `mask.deform_weights.bin`, `mask.landmark_source_map.bin`, `mask.source_indices.bin`, `mask.source_tangents.bin`, `mask.source_uvs.bin`이 포함되어야 한다.
  - manifest에는 canonical patch 전용 파일인 `mask.indices.bin`, `mask.uvs.bin`, `mask.parent_map.bin`, `mask.face.jpg`, `mask.blendshapes.bin`이 섞이면 안 된다.

- `pink_hair`는 기존 profile을 유지한다.
  - `mask_tryon/pink_hair/mask.bundle.json`의 `profile`은 계속 `mobile_proxy_morph`여야 한다.
  - `mask_tryon/pink_hair/mask.bundle.json`의 `morphQuality`는 계속 `generated_proxy_dense`여야 한다.
  - `mask_tryon/pink_hair/mask.rig.json`도 `profile = mobile_proxy_morph`를 유지해야 한다.
  - `pink_hair`에 `mobile_local_delta_morph`, `mobile_local_landmark_delta`, `red_hair_*` morphQuality가 들어가면 통합 실패로 본다.
  - `scripts/write_mask_bundle_manifests.py --mask-id all`을 실행할 때는 특히 위험하다. red 전용 profile로 all 실행하면 pink manifest가 오염될 수 있다.

## 최종 검증 순서

1. 변경 목록 재확인
   - verify: `git status --short --untracked-files=all`
   - 목적: 다른 worker 변경과 Agent 6 문서 외 추가 오염을 먼저 분리한다.

2. profile manifest spot-check
   - verify:
     ```powershell
     @'
     import json
     from pathlib import Path
     root = Path("package/maskon_core/android/src/main/assets/mask_tryon")
     expected = {
         "red_hair": ("mobile_local_landmark_delta", "red_hair_source_glb_landmark_residual_v1"),
         "pink_hair": ("mobile_proxy_morph", "generated_proxy_dense"),
     }
     for mask_id, want in expected.items():
         manifest = json.loads((root / mask_id / "mask.bundle.json").read_text(encoding="utf-8"))
         rig = json.loads((root / mask_id / "mask.rig.json").read_text(encoding="utf-8"))
         got = (manifest.get("profile"), manifest.get("morphQuality"))
         rig_got = (rig.get("profile"), rig.get("morphQuality"))
         print(mask_id, "manifest=", got, "rig=", rig_got)
         assert got == want, (mask_id, got, want)
         assert rig_got == want, (mask_id, rig_got, want)
     '@ | python -
     ```
   - 목적: red/pink profile 분리 guard를 가장 좁게 확인한다.

3. red_hair bundle readiness
   - verify: `python scripts/verify_full_glb_morph_readiness.py --strict package/maskon_core/android/src/main/assets/mask_tryon/red_hair`
   - 목적: red_hair 새 profile의 sidecar/rig/manifest 계약을 확인한다.

4. pink_hair regression check
   - verify: `python scripts/verify_full_glb_morph_readiness.py --strict package/maskon_core/android/src/main/assets/mask_tryon/pink_hair`
   - 목적: 기존 `mobile_proxy_morph` 경로가 새 red_hair profile 변경에 끌려가지 않았는지 확인한다.

5. static guard
   - verify: `python scripts/qa_static_checks.py`
   - 목적: runtime/script guard가 함께 통과하는지 본다.

6. Android package-local unit test
   - verify: `cd package/maskon_core/android; .\gradlew.bat testDebugUnitTest`
   - 목적: renderer/deformer/pose 변경의 JVM 단위 회귀를 확인한다.

7. 최종 asset visibility 확인
   - verify: 실제 디바이스에서 `red_hair` 선택 후 표정/추적 유지 확인, 이어서 `pink_hair` 선택 후 기존 proxy morph 움직임 확인
   - 목적: manifest/테스트가 놓칠 수 있는 런타임 profile routing 오류를 화면 기준으로 확인한다.

## Rollback 포인트

- red_hair profile만 실패하면 red 전용 변경만 되돌린다.
  - 후보: `mask_tryon/red_hair/*`, `sample_masks/red_hair.glb`, `scripts/rig_red_hair_*`, red acceptance guard 추가분
  - 주의: `mask_tryon/`과 `*.glb`는 ignore 대상이므로 Git rollback만으로 복구되지 않을 수 있다. asset 교체 전 백업 또는 산출물 경로를 반드시 확인한다.

- pink_hair가 오염되면 red 작업과 분리해서 즉시 되돌린다.
  - 후보: `mask_tryon/pink_hair/mask.bundle.json`, `mask_tryon/pink_hair/mask.rig.json`
  - 원칙: pink_hair는 기존 `mobile_proxy_morph` / `generated_proxy_dense` 상태가 기준이다.

- runtime crash 또는 render regression이면 코드 rollback을 asset rollback보다 먼저 판단한다.
  - 후보: `MaskFilamentRenderer.kt`, `CameraPreviewView.kt`, `FaceAnalyzer.kt`, `FaceLostStatePolicy.kt`, `PoseMatrixScaffold.kt`, `ProxyAttachmentPose.kt`, `expression/*`
  - 기준: red profile loading branch, source landmark geometry install, neutral baseline, face-lost hold 정책 중 어느 단계에서 실패하는지 로그로 분리한다.

- manifest writer가 profile을 잘못 썼다면 writer 실행 범위부터 제한한다.
  - 후보: `scripts/write_mask_bundle_manifests.py`
  - 원칙: red 전용 산출물을 만들 때 `--mask-id red_hair`를 사용하고, `--mask-id all`은 마지막 통합자가 의도적으로 승인한 경우에만 사용한다.

## Staged 파일 후보

- Agent 6 산출물
  - `docs/agent6_integration_guard_checklist.md`

- runtime / renderer 구현 후보
  - `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt`
  - `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt`
  - `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FaceAnalyzer.kt`
  - `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FaceLostStatePolicy.kt`
  - `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/PoseMatrixScaffold.kt`
  - `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/ProxyAttachmentPose.kt`
  - `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/expression/*.kt`

- runtime test 후보
  - `package/maskon_core/android/src/test/kotlin/com/maskon/maskon_core/PoseMatrixScaffoldTest.kt`
  - `package/maskon_core/android/src/test/kotlin/com/maskon/maskon_core/ProxyAttachmentPoseEstimatorTest.kt`
  - `package/maskon_core/android/src/test/kotlin/com/maskon/maskon_core/expression/*.kt`

- script / acceptance guard 후보
  - `scripts/qa_static_checks.py`
  - `scripts/verify_full_glb_morph_readiness.py`
  - `scripts/write_mask_bundle_manifests.py`
  - `scripts/rig_red_hair_landmark_delta_v1.py`
  - `scripts/rig_red_hair_local_delta_morph_v1.py`

- asset 후보
  - `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/*`
  - `package/maskon_core/android/src/main/assets/sample_masks/red_hair.glb`
  - 주의: 이 후보들은 ignore 대상일 수 있어 필요 시 `git add -f`가 필요하다. pink_hair asset은 기존 profile 유지 확인 전 staging하지 않는다.

## 현재 dirty 상태 기능별 분류

- source landmark residual runtime route
  - `MaskFilamentRenderer.kt`
  - `expression/LandmarkResidualDeformer.kt`
  - `expression/LocalDeltaDeformer.kt`
  - `expression/SourceLandmarkResidualDeformer.kt`

- pose / local coordinate support
  - `PoseMatrixScaffold.kt`
  - `ProxyAttachmentPose.kt`
  - `PoseMatrixScaffoldTest.kt`
  - `ProxyAttachmentPoseEstimatorTest.kt`

- camera / face-analysis / lost tracking behavior
  - `CameraPreviewView.kt`
  - `FaceAnalyzer.kt`
  - `FaceLostStatePolicy.kt`

- acceptance and manifest tooling
  - `scripts/qa_static_checks.py`
  - `scripts/verify_full_glb_morph_readiness.py`
  - `scripts/write_mask_bundle_manifests.py`

- red_hair rig generation tooling
  - `scripts/rig_red_hair_landmark_delta_v1.py`
  - `scripts/rig_red_hair_local_delta_morph_v1.py`

- repository instruction / coordination file
  - `AGENTS.md`

## 통합 실패로 보는 조건

- `pink_hair` manifest 또는 rig가 `mobile_proxy_morph`가 아니다.
- `pink_hair`에 `red_hair_*` morphQuality가 기록된다.
- `red_hair` manifest와 rig의 `profile` 또는 `morphQuality`가 서로 다르다.
- `red_hair`가 `mobile_local_landmark_delta`인데 required landmark delta sidecar가 빠져 있다.
- `red_hair`가 source landmark delta profile인데 canonical patch sidecar를 active manifest에 섞는다.
- renderer가 `mobile_local_landmark_delta`에서도 canonical patch overlay를 설치한다.
- renderer가 `mobile_local_landmark_delta`에서 direct 468 vertex overwrite를 다시 켠다.

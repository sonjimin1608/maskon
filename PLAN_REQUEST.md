# PLAN REQUEST: red_hair cage/parent_map 표정 rig 설계 요청

## 요청 목적

GPT-5.5 Pro에게 이 문서를 그대로 전달해, 현재 `red_hair` Tripo low-poly GLB에 **cage/parent_map 기반 표정 rig**를 붙이는 구현 계획을 요청한다.

아직 구현하지 말 것. 이 문서의 목적은 Pro가 구현 전에 결정 완결적인 계획을 작성하게 하는 것이다.

## 현재 문제/목표

현재 앱의 `red_hair`는 Tripo v3.1 멀티뷰로 새로 생성한 low-poly GLB로 교체되어 있다. 이 모델은 깨지지 않고 작지만, 아직 앱용 expression morph/rig가 없다.

목표는 다음과 같다.

- 사용자 얼굴에서 MediaPipe가 인식한 52개 blendshape score를 기반으로 `red_hair` GLB mesh가 표정을 따라 변형되어야 한다.
- 단, 마스크/캐릭터의 원본 형태는 유지되어야 한다. 사용자 얼굴 모양으로 찌그러지거나 468 landmark face mesh처럼 변형되면 안 된다.
- 변형 방식은 dense automatic morph target보다 **cage/parent_map 기반**을 우선 검토한다.
- non-control vertex는 control cage/landmark parent의 weighted propagation을 따라가야 한다.
- hair, silhouette, border, decoration 같은 protected 영역은 표정으로 찢기거나 흔들리면 안 된다.
- 최종 런타임은 모바일에서 안정적으로 돌아야 한다.

## 현재 asset 상태

이번에 생성한 Tripo task:

- task id: `63ba4605-3c41-435a-865b-7fde34469b3e`
- source images:
  - front: `C:/Users/audtp/Downloads/split_images_8/split_1.png`
  - left: `C:/Users/audtp/Downloads/split_images_8/split_3.png`
  - back: `C:/Users/audtp/Downloads/split_images_8/split_5.png`
  - right: `C:/Users/audtp/Downloads/split_images_8/split_7.png`
- generated GLB: `build/tripo_generated/red_hair/tripo_63ba4605-3c41-435a-865b-7fde34469b3e.glb`
- preview: `build/tripo_generated/red_hair/tripo_preview.webp`

Generated GLB stats:

```json
{
  "bytes": 552660,
  "magic": "glTF",
  "version": 2,
  "meshCount": 1,
  "primitiveCount": 1,
  "vertexCount": 13726,
  "faceCount": 11546,
  "sourceBounds": {
    "min": [-0.44128418, -0.5, -0.451080322],
    "max": [0.44128418, 0.5, 0.451080322],
    "center": [0.0, 0.0, 0.0],
    "size": [0.88256836, 1.0, 0.902160644]
  },
  "extensionsUsed": ["KHR_mesh_quantization", "EXT_meshopt_compression"],
  "materials": 1,
  "images": 1,
  "textures": 1
}
```

현재 교체된 경로:

- `package/maskon_core/android/src/main/assets/sample_masks/red_hair.glb`
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.glb`
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.rig.json`
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.bundle.json`

현재 `red_hair/mask.rig.json`은 최소 bind calibration만 가진 unrigged 상태다.

- profile: `mobile_proxy_morph`
- morphQuality: `tripo_lowpoly_unrigged`
- shapePreserving: `true`
- axisAlignment: `identityYUp`
- localScale: `0.21528077439803076`
- morphTargets: `[]`
- renderableMorphBindings: `[]`

## 관련 파일 경로

핵심 런타임:

- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/CameraPreviewView.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/MaskFilamentRenderer.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/ProxyAttachmentPose.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FaceAnalyzer.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/ExpressionControlCalibrator.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/FaceFrameContracts.kt`

Flutter/UI:

- `lib/screens/camera/mask_try_on_screen.dart`
- `package/maskon_core/lib/src/native_bridge/mask_try_on_preview.dart`
- `lib/screens/debug/filament_test_screen.dart`

Asset/build scripts:

- `scripts/auto_rig_proxy_builder.py`
- `scripts/auto_rig_glb_writer.py`
- `scripts/auto_rig_full_glb_masks.py`
- `scripts/bake_canonical_mask.py`
- `scripts/qa_static_checks.py`
- `scripts/verify_full_glb_morph_readiness.py`
- `scripts/write_mask_bundle_manifests.py`

Current red_hair bundle:

- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.glb`
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.rig.json`
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.bundle.json`
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.parent_map.bin`
- `package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.blendshapes.bin`

Important: the existing `mask.parent_map.bin` and `mask.blendshapes.bin` are legacy/compat sidecars from older canonical paths. Do not assume they are valid for the new 13,726-vertex Tripo GLB unless verified.

## 현재 코드 흐름 요약

Camera try-on path:

1. `lib/screens/camera/mask_try_on_screen.dart`에서 `Red` 선택.
2. Flutter controller calls `setMask('red_hair')`.
3. Native `CameraPreviewView.setMaskInternalAsync('red_hair')`.
4. `ensureMaskBundle()` reads packaged `mask_tryon/red_hair/mask.bundle.json`.
5. Manifest hash/size mismatch가 있으면 packaged asset을 app files dir로 atomic copy.
6. `MaskFilamentRenderer.loadMaskBundle()` receives profile, morphQuality, GLB path, sidecar paths, rig path.
7. For `mobile_proxy_morph`, runtime uses `renderMobileProxyMorphFrame()`.
8. `ProxyAttachmentPoseEstimator` maps 478 landmarks to screen-space root pose.
9. Root transform is applied to GLB root.
10. Expression weights are applied only if GLB has named morph targets bound through `RenderableManager.setMorphWeights()`.

Current key issue:

- The new Tripo `red_hair` GLB has no app morph targets.
- Therefore `applyRenderableMorphWeights()` has nothing meaningful to drive for `red_hair`.
- We need a new cage/parent_map rig representation and runtime deformation path, or a generator that expands cage controls into valid GLB morph targets.

Legacy/canonical reference:

- `scripts/bake_canonical_mask.py` builds a 468-landmark canonical mesh.
- Base vertex indices `0..467` map directly to MediaPipe landmarks.
- Subdivision vertices follow parent pairs from `mask.parent_map.bin`.
- `MaskFilamentRenderer.updateLegacyCanonicalPositions()` updates base 468 and reconstructs derived vertices by parent average.
- This legacy path is stable but it changes the mask into a face-shaped canonical surface. We need to borrow its deterministic parent propagation idea without losing the Tripo mask identity.

## 실패 로그/테스트 결과

Observed failures before Tripo replacement:

- Previous proxy GLB pipeline produced visible cracked/fragmented mask surfaces.
- Runtime logs showed GLB load, rig binding, and face landmarks were working, so the failure was not camera load failure:
  - `GLB rig bound ... profile=mobile_proxy_morph ... morphBindings=1`
  - `state=Loaded maskId=red_hair ... profile=mobile_proxy_morph`
  - `Detected 478 face landmarks`
  - `Face visibility transition: HIDDEN -> VISIBLE`
- The visual failure was attributed to projected Delaunay/proxy topology and UV transfer, not to MediaPipe or Filament initialization.

Tripo replacement verification:

- `red_hair` Tripo GLB downloaded successfully.
- GLB header/magic: `glTF`
- Generated size: `552,660 bytes`
- 10MB gate: passed.
- Manifest hash/size verification: passed.
- `flutter build apk --debug`: passed.
- APK asset inspection:
  - `assets/sample_masks/red_hair.glb size=552660`
  - `assets/mask_tryon/red_hair/mask.glb size=552660`
  - `assets/mask_tryon/red_hair/mask.bundle.json size=1413`
- Installed to device with `adb install -r`: success.

Intentional non-goal in previous step:

- `verify_full_glb_morph_readiness.py --strict` was not used as a success criterion for the Tripo GLB because it is currently unrigged and has no app morph targets.

## 제약조건

- Blender 사용 금지.
- 모바일 런타임에서 원본 70MB+ GLB를 처리하는 방향 금지.
- 현재 Tripo low-poly GLB를 기반으로 해야 한다.
- 형태 보존이 최우선이다. 사용자 얼굴 landmark로 mesh를 직접 overwrite해서 캐릭터 형태가 얼굴형으로 바뀌면 안 된다.
- 표정은 사용자 blendshape를 따라야 하지만, hair/silhouette/border/protected 영역은 변형 제한 또는 zero delta여야 한다.
- v1 대상은 우선 `red_hair` 하나로 잡아도 된다.
- 구현 전 계획만 작성해야 한다. Pro는 파일 수정/코드 생성/명령 실행을 하지 말고 설계와 실행 계획만 내야 한다.
- 기존 `pink_hair` 경로는 건드리지 않는 계획이어야 한다.
- 새 산출물은 manifest/hash/size gate와 APK packaging 흐름에 들어가야 한다.
- 가능하면 이후 Android mobile generation으로 옮길 수 있게 데이터 구조는 단순 binary sidecar + JSON manifest 형태를 선호한다.

## Pro에게 요구할 핵심 판단

Pro는 다음 선택지를 비교하고 하나를 기본안으로 확정해 달라.

1. Custom runtime vertex update
   - GLB mesh를 읽어 Filament geometry를 동적 VertexBuffer로 교체.
   - cage control delta와 parent/weight map으로 매 프레임 vertex position 재계산.
   - 기존 GLB morph target 없이도 동작.

2. Offline baked GLB morph targets
   - cage/parent_map으로 control delta를 proxy 전체 vertex dense morph target으로 오프라인 확장.
   - 런타임은 기존 `RenderableManager.setMorphWeights()` 경로를 계속 사용.
   - glTF/Filament 호환성은 좋지만, 파일 크기와 자동 delta 품질 관리가 필요.

3. Hybrid
   - v1은 offline baked morph target으로 빠르게 붙이고,
   - v2에서 custom cage runtime으로 이동.

Pro는 선택한 기본안에 대해 다음을 결정해 달라.

- cage/control vertex 생성 방식
- 468 vs 478 사용 범위
- parent_map schema
- binary sidecar format
- `mask.rig.json` schema 변경
- protected region 정의와 검증 기준
- blendshape score to expression control mapping
- neutral baseline 처리
- smoothing/EMA/deadzone/gain/clamp 정책
- runtime data flow
- asset generation command flow
- failure fallback policy
- 테스트/QA gate

## Pro에게 요구할 출력 형식

응답은 한국어로 작성한다.

출력은 **구현 가능한 결정 완결 계획**이어야 하며, 구현자는 추가 설계 판단 없이 바로 작업을 시작할 수 있어야 한다.

반드시 다음 섹션을 포함한다.

1. 결론 요약
   - 선택한 기본안과 이유.

2. 목표/비목표
   - 이번 단계에서 할 것과 하지 않을 것.

3. 데이터 계약
   - 새 파일/sidecar 목록.
   - `mask.rig.json` 필드.
   - binary layout.
   - version/magic 값.

4. Offline generator 계획
   - Tripo GLB 입력에서 cage/parent_map/morph data를 만드는 절차.
   - protected 영역 생성/검증.
   - 실패 시 산출물 저장 정책.

5. Runtime 계획
   - 현재 `CameraPreviewView` -> `MaskFilamentRenderer` 흐름에서 어디에 붙일지.
   - blendshape score가 mesh deformation으로 가는 데이터 흐름.
   - root pose와 expression deformation 분리 방식.

6. QA/Test 계획
   - unit test.
   - static check.
   - asset verifier.
   - APK build.
   - device smoke.

7. 단계별 구현 순서
   - 파일 단위가 아니라 작업 단위로 작성.
   - 각 단계의 검증 명령 포함.

8. 위험/트레이드오프
   - 파일 크기, 성능, 형태 보존, Filament compatibility, Tripo topology 품질.

9. 명시적 assumptions
   - 불확실한 점은 숨기지 말고 assumption으로 적는다.

중요: Pro는 이 요청에 대해 코드를 작성하지 말고, 실행하지 말고, 계획만 작성해야 한다.

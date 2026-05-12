# MaskOn

ARKit 52 blendshape 표준 표정 추적과 **Head-Swap** 합성으로 캐릭터 머리를 입은 본인 영상을 생성·공유하는 SNS Flutter 앱.

> **현재 status (2026-05-12)**: **Phase C 완료** — jaw bone + 6 vertex morph (smile L/R, frown, pucker, browDown L/R) + bindCalibration 자동 생성 (`mask.rig.json`). 사용자 디바이스 검증 통과 (미소/찡그림/뽀뽀/눈썹 + face align 정확). 다음 진입: Phase D (viseme — 발음별 입모양). 자세한 진행은 `WORKLOG.md`.

## 핵심 기술

| 영역 | 도구 |
|---|---|
| 클라이언트 | Flutter `^3.11.4` |
| Android 네이티브 | Kotlin · Filament · MediaPipe Face Landmarker · ONNX Runtime · QNN (Snapdragon NPU) · OpenCV |
| Backend | Supabase (Auth / Postgres / RLS) + Cloudflare R2 (자산) |
| 마스크 이미지 생성 | Nano Banana (Gemini 2.5 Flash Image) |
| 3D mesh 생성 | Tripo3D |
| Auto-rigging | Python (numpy + PIL, custom GLB 처리) |

---

## 1. 시작하기 (Fresh Clone → 빌드 → 실행)

### 1.1 사전 요구사항

| 항목 | 버전 / 비고 |
|---|---|
| Flutter SDK | `^3.11.4` |
| Android Studio + SDK | API 34+ 권장. `adb` 가 PATH 에 등록 |
| JDK | 17 |
| (Windows) Developer Mode | **필수** — `start ms-settings:developers` |
| (macOS) Xcode | iOS 빌드 시 |
| Python (Stage 3 morph 생성 도구) | 3.10+ — `scripts/requirements.txt` 참조 |
| Node.js (Stage 3 GLB 압축) | 18+ — `npm install -g @gltf-transform/cli` |

> Android 실기 권장 (Snapdragon 8 Gen 2/3). 에뮬레이터는 Filament EGL 호환성 문제로 비추천.

### 1.2 클론 + 의존성

```powershell
git clone https://github.com/sonjimin1608/maskon.git
cd maskon
flutter pub get
```

### 1.3 `.env` 작성 (필수)

`.env` 는 Flutter asset 으로 등록되어 있어 미존재 시 빌드 실패. 프로젝트 루트에 다음 내용으로 생성:

```env
# Supabase (앱 실행 필수)
SUPABASE_URL=
SUPABASE_ANON_KEY=

# Mask Generation APIs (마스크 생성 시 필요)
NANO_BANANA_API_KEY=
TRIPO_API_KEY=

# Cloudflare R2 (자산 다운로드/업로드 시)
MASK_ASSET_CDN_BASE_URL=

# (선택) 추가 API
GPT_IMAGE_API_KEY=
SEEDREAM_API_KEY=
HUNYUAN3D_ENDPOINT=
EMBEDDING_ENDPOINT=
```

| 키 | 사용처 | 미입력 시 |
|---|---|---|
| `SUPABASE_URL` / `SUPABASE_ANON_KEY` | Auth · DB · Storage | 앱 시작 시 "Supabase 설정 필요" 화면 |
| `NANO_BANANA_API_KEY` | Stage 1 마스크 이미지 생성 | 마스크 생성 호출 실패 |
| `TRIPO_API_KEY` | Stage 2 mesh 생성 | 마스크 생성 호출 실패 |
| `MASK_ASSET_CDN_BASE_URL` | R2 자산 호스팅 | 자산 다운로드 실패 |

> Supabase 키와 R2 endpoint 는 팀 채널을 통해 받거나 본인 프로젝트 키 사용.

### 1.4 (Windows) Developer Mode

```powershell
start ms-settings:developers
```
미활성 시 빌드 에러: `Building with plugins requires symlink support`.

### 1.5 Android native asset 배치

바이너리 자산은 `.gitignore` 처리되어 클론에 포함되지 않음. 수동 배치 + Stage 3 pipeline 으로 생성 필요.

**MediaPipe 모델** — `package/maskon_core/android/src/main/assets/mediapipe/`:
- `face_landmarker.task` — Google MediaPipe 모델, 별도 다운로드 (`package/maskon_core/android/src/main/assets/mediapipe/README.md` 참조)

**Filament debug sample (sample_masks)** — `android/app/src/main/assets/sample_masks/`:
```
pink_hair.glb
red_hair.glb
```
→ Tripo3D 출력 GLB (Draco 압축). 팀 채널에서 받음. **표정 시연의 raw fallback path 용**.

**Try-on 화면 자산 (mask_tryon)** — `package/maskon_core/android/src/main/assets/mask_tryon/<name>/`:
```
mask.glb         ← jaw bone + 6 morph + black ellipsoid 포함 (Stage 3b pipeline 산출)
mask.rig.json    ← bindCalibration 매트릭스 (Stage 3b 가 자동 생성, face align 필수)
```
→ `mask_tryon/` 가 있으면 raw `sample_masks/` 보다 우선 로드. **§1.8 Stage 3 pipeline** 으로 생성. Phase C 부터 `mask.rig.json` 이 없으면 raw GLB normalize path 가 사용되어 마스크가 사용자 face 와 안 맞고 떠 보임.

**원본 Tripo 출력 (Stage 3 pipeline 입력)** — `samples/original/`:
```
빨간머리.glb
핑크머리.glb
```
→ Tripo3D 가 출력한 909k vertex 풀해상도 GLB (KHR_materials_specular). Spike D 의 textured render + MediaPipe FaceLandmarker 입력으로 사용.

> 위 자산은 모두 `.gitignore` 처리. 팀 채널에서 받거나 hanchaehun 머신에서 zip 으로 복사.

### 1.5.1 화면 / 작업별 필요 자원 매트릭스

어떤 화면을 띄울지·어떤 작업을 할지에 따라 필요한 `.env` 키와 native asset 이 다릅니다. 표정 구현 경쟁(§4.1) 작업자는 **카메라 + 얼굴 추적** 행 이상을 갖춰야 합니다.

| 작업 / 화면 | `.env` 추가 필요 키 | Native asset |
|---|---|---|
| `flutter build apk --debug` (compile 통과만) | — | — |
| 앱 실행 + SNS 피드 / 로그인 / 프로필 | `SUPABASE_URL`, `SUPABASE_ANON_KEY` | — |
| **카메라 + 얼굴 추적 (표정 구현 진입점)** | ↑ + 없음 | `mediapipe/face_landmarker.task` |
| Try-on / 마스크 미리보기 (표정 평가용) | ↑ + 없음 | ↑ + `mask_tryon/{pink_hair,red_hair}/*` + `canonical_unlit.filamat` |
| Filament 디버그 화면 | ↑ + 없음 | ↑ + `sample_masks/{pink_hair,red_hair}.glb` |
| Stage 1~2 마스크 생성 (사용자 제작 마스크) | `GEMINI_API_KEY`, `TRIPO_API_KEY` | — |
| Stage 4 자산 R2 업로드 / 다운로드 | `MASK_ASSET_CDN_BASE_URL` | — |

### 1.6 Android 실기 연결

- USB 디버깅 ON
- `adb devices` 로 디바이스 확인

### 1.7 빌드 + 실행

```powershell
flutter run                       # debug, 연결된 단말 자동 (또는 -d 로 지정)
flutter build apk --debug         # 의존성 resolve smoke test
flutter build apk --release       # release APK
```

### 1.8 Stage 3 — Mesh → Rigged GLB pipeline

Tripo3D 출력 GLB → (Stage 3a) vertex morph target — 또는 (Stage 3b) **jaw bone + cavity** → 디바이스용 `mask_tryon/<name>/mask.glb`.

**Stage 3a vs Stage 3b 선택**:
- **Stage 3a** (`generate_morph_glb.py`) — legacy: vertex morph 단독 (입 벌림에 lip stretch 한계). 직접 호출 권장 안 됨.
- **Stage 3b** (`inject_jaw_bone.py`) — **현재 채택 (Phase C 통합)**: jaw bone (mandible LBS) + 6 vertex morph (Stage A2 가 generate_morph_glb 의 helper 재사용) + black ellipsoid + mask.rig.json (Stage G bindCalibration 자동) — 한 번 호출로 완성.
- 결과 GLB 는 jawOpen 은 bone 회전, 표정 6개는 vertex morph, face align 은 bindCalibration. **§1.8.3 참고**.

#### 1.8.1 의존성 설치

```powershell
# Python (one-time)
pip install -r scripts/requirements.txt

# npm gltf-transform CLI (Stage 3 압축 + Draco 디코드)
npm install -g @gltf-transform/cli
```

#### 1.8.2 Pipeline 4단계 (red_hair 예시)

```powershell
# 1. Tripo 출력 (Draco) → plain GLB 디코드
gltf-transform copy samples/original/빨간머리.glb /tmp/red_hair_plain.glb

# 2. Spike D — 478 MediaPipe landmark → mesh vertex 매핑
python scripts/spike_d_landmark_to_mesh.py `
    --render-mesh samples/original/빨간머리.glb `
    --target-mesh /tmp/red_hair_plain.glb `
    --landmarker package/maskon_core/android/src/main/assets/mediapipe/face_landmarker.task `
    --output scripts/spike_d_red_hair_landmark_map.json `
    --debug-png /tmp/landmark_overlay.png

# 3. Variant E (k-NN + Wendland + renorm) morph 7개 + mouth interior plane 주입
python scripts/generate_morph_glb.py `
    --input /tmp/red_hair_plain.glb `
    --output /tmp/red_hair_morph.glb `
    --control jawOpen,smileLeft,smileRight,frown,pucker,browDownLeft,browDownRight `
    --magnitude-cm 3.0 --support-frac 0.03 --knn 12 `
    --landmark-map scripts/spike_d_red_hair_landmark_map.json

# 4. EXT_meshopt 압축 → 4.4MB
gltf-transform meshopt /tmp/red_hair_morph.glb /tmp/red_hair_morph.meshopt.glb

# 5. 디바이스 자산 배치
mkdir -Force android/app/src/main/assets/mask_tryon/red_hair
cp /tmp/red_hair_morph.meshopt.glb android/app/src/main/assets/mask_tryon/red_hair/mask.glb
# (선택) bindCalibration override — package 의 옛 mask.rig.json 가 새 mesh 와 안 맞을 때
echo '{"_note":"bindCalibration override — fallback path 사용"}' > android/app/src/main/assets/mask_tryon/red_hair/mask.rig.json
```

`mask_tryon/<name>/mask.glb` 배치 후 앱 빌드 (§1.7) — `CameraPreviewView` 가 raw 보다 우선 로드.

#### 1.8.3 Stage 3b — Jaw bone + 6 morph + bindCalibration (Phase C)

```powershell
# 1. mesh axis rotate (face front +Z)
python build/phase_b/rotate_mesh.py samples/original/빨간머리.glb build/phase_b/red_hair_low_poly_rot.glb

# 2. Spike D — 478 landmark → mesh vertex 매핑
python scripts/spike_d_landmark_to_mesh.py `
    --render-mesh build/phase_b/red_hair_low_poly_rot.glb `
    --target-mesh build/phase_b/red_hair_low_poly_rot.glb `
    --landmarker package/maskon_core/android/src/main/assets/mediapipe/face_landmarker.task `
    --output scripts/spike_d_red_hair_low_poly_landmark_map.json

# 3. Stage 3b (Phase C 통합) — jaw bone + 6 morph + ellipsoid + mask.rig.json
python scripts/inject_jaw_bone.py `
    --input build/phase_b/red_hair_low_poly_rot.glb `
    --landmark-map scripts/spike_d_red_hair_low_poly_landmark_map.json `
    --output build/phase_b/red_hair_rigged.glb `
    --manifest build/phase_b/red_hair_manifest.json `
    --rig-json build/phase_b/mask.rig.json `
    --morph-controls smileLeft,smileRight,frown,pucker,browDownLeft,browDownRight `
    --skip-quality-gate

# 4. deploy (GLB + bindCalibration 둘 다)
cp build/phase_b/red_hair_rigged.glb package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.glb
cp build/phase_b/mask.rig.json package/maskon_core/android/src/main/assets/mask_tryon/red_hair/mask.rig.json
```

**중요 CLI 옵션 (Phase C 신규)**:
- `--morph-controls` — comma-separated. 표정 vertex morph 6개. 생략 시 jaw bone 만 (표정 동작 안 함).
- `--rig-json` — `mask.rig.json` 출력 path. 생략 시 GLB sibling 으로 자동 생성. **반드시 deploy 해야** face align 정확.
- `--expression-intensity` (default 1.0) — 모든 morph 의 global multiplier.
- `--morph-support-frac` (default 0.20) — Wendland RBF support radius = mesh_diag × frac.
- `--morph-knn` (default 8) — RBF blending 의 k-NN.

**산출물 GLB 구조**:
- scene root = [world, GLTF (mesh+skin), head_root]
- mesh#0: face mesh + JOINTS_0/WEIGHTS_0 (head + jaw 2 joint skin) + **morph targets 6개** (smile L/R, frown, pucker, browDown L/R)
- mesh#1: black skull ellipsoid (head_root child, 정적, doubleSided)
- skin[0]: head_root (skeleton, identity IBM) + jaw (translation=hinge_mid, IBM=−hinge_mid)
- sibling `mask.rig.json`: bindCalibration matrix (4×4 column-major, m 단위. HeadSwapRenderer 가 cm 로 변환)

#### 1.8.4 Spike script (히스토리, 재현용)

| 스크립트 | 역할 |
|---|---|
| `spike_rbf_tps_morph.py` | Spike A — TPS baseline 측정 (GPU shader 필요성 검증) |
| `spike_rbf_wendland_morph.py` | Spike B — 5 variant 비교 (TPS/Wendland/k-NN/Shepard/Wendland-renorm). Variant E 채택 |
| `spike_d_landmark_to_mesh.py` | Spike D — front-render + MediaPipe + raycast → 478 landmark→vertex 매핑 |
| `generate_morph_glb.py` | Stage 3a — morph target + mouth interior plane GLB injector |
| `inject_jaw_bone.py` | **Stage 3b — jaw bone + LBS skin + black skull cavity injector (Phase B.PoC)** |

#### 1.8.4 Legacy auto-rigging 도구 (현재 미사용)

```bash
python scripts/auto_rig_full_glb_masks.py --help   # 폐기 예정 (decimation path)
```

`auto_rig_*.py` 는 commit `18d46ca` 의 Quadric Edge Collapse 접근. 자문 결과 decimation path 자체가 wrong 임이 확인됨. 새 pipeline (§1.8.2) 이 53k vertex 그대로 두고 morph 만 추가하는 정공법.

### 1.9 알려진 이슈

- `lib/app.dart` 의 `_kSkipAuth = true` — 회원가입 화면 버그로 인증 우회 활성화. 인증 정리 시 제거 예정.
- `pubspec.yaml` 에 Firebase deps 5개 잔존 (`firebase_core/auth/firestore/storage/app_check`) — 코드는 Supabase 로 전환 완료, deps 정리 보류.

### 1.10 자주 발생하는 빌드 에러

| 에러 | 해결 |
|---|---|
| `No file or variants found for asset: .env` | §1.3 `.env` 작성 |
| `Building with plugins requires symlink support` | §1.4 Developer Mode 활성화 |
| Filament 화면 검정 + `EGL_BAD_NATIVE_WINDOW` | 실기 사용 (에뮬레이터 비호환) |
| 시작 직후 "Supabase 설정 필요" 화면 | §1.3 `SUPABASE_URL` / `SUPABASE_ANON_KEY` 입력 |
| `NO_RENDERER` 채널 에러 | Filament PlatformView 미마운트 상태에서 method 호출 — 진입 화면 확인 |

---

## 2. 기능 구현 계획

### 2.1 합성 방식 — Head Swap

사용자 영상의 **머리 영역 전체를 캐릭터 머리 GLB 로 교체**. 표정은 ARKit 52 blendshape 표준으로 동기화되어 사용자가 웃으면 캐릭터도 웃는다. 몸은 사용자 영상 그대로 보존.

### 2.2 마스크 생성 4-Stage 파이프라인

| Stage | 역할 | 도구 |
|---|---|---|
| 1 | 카테고리 선택 → 5-view 마스크 이미지 생성 | Nano Banana (Gemini 2.5 Flash Image) |
| 2 | 5-view → 3D mesh GLB | Tripo3D (base, no `generate_parts`) |
| 3 | mesh → vertex morph target + sub-mesh state (mouth/eye) | Variant E (k-NN + Wendland + renorm) + procedural sub-mesh injection |
| 4 | uniqueness 검증 + R2 업로드 + Identity 등록 | ArcFace embedding + CollisionDetector |

**Stage 3 architecture** (2026-05-12 갱신, Phase C 시점):
- **Bone (jawOpen)**: mandible LBS skinning + black skull ellipsoid cavity — `inject_jaw_bone.py` Stage A-G (lip cut + geodesic skin weight + glTF skin 자동 inject)
- **vertex morph** (continuous): 표정 + viseme + eye 모두 vertex displacement
  - Phase C 완료 (6): smileLeft/Right, frown, pucker, browDownLeft/Right
  - Phase D 예정 (mouth 4): mouthFunnel, mouthShrugUpper, mouthRollLower/Upper, mouthPressLeft/Right
  - Phase D 예정 (eye 6): eyeBlinkLeft/Right (눈 감기), eyeSquintLeft/Right (눈웃음, 눈꼬리 올림), eyeWideLeft/Right (눈 크게)
  - 알고리즘: Variant E (k-NN + Wendland + renorm), `generate_morph_glb.build_anchor_displacement_landmark` 의 anatomical ratio 기반
- **bindCalibration** (mask.rig.json): `auto_rig_proxy_builder._bind_calibration` 알고리즘 (TARGET_FACE_WIDTH 0.19m) — face align 정확
- 폐기된 path:
  - sub-mesh state crescent overlay (Phase 1 안 — VTuber 5-state) → vertex morph (eyeBlink/Squint/Wide) 로 대체. 단일 path, archetype 무관
  - mouth_interior plane visibility 토글 (Phase 1 안) → black ellipsoid 항상 visible (Apple Animoji 패턴)
- **자동화 비용**: Tripo3D base + Nano Banana 1 호출 + Stage 3b 한 번 호출 = 자동 모든 표정 morph + bindCalibration
- 세부: §1.8 pipeline + `WORKLOG.md`

### 2.3 진행 상황

#### ✅ 완료

**Backend 인프라 — sonjimin1608**
- Firebase → Supabase 전면 마이그레이션 (auth / database / storage)
- Supabase Auth + 딥링크 로그인 flow
- `supabase/schema.sql` — profiles / posts / comments / follows / notifications + RLS + storage bucket 정책

**도메인 코어 — hanchaehun**
- `package/maskon_core/` 4 모듈 skeleton (identity / feed / mask_pipeline / native_bridge)
- mask runtime → maskon_core Android plugin 이전
- `IdentityController` + `FeedController` Provider 등록 (in-memory stub)

**마스크 생성 파이프라인 (Stage 1~2) — 명세현**
- `lib/services/gemini_image_sheet_client.dart` — Stage 1 카테고리 기반 5-view 생성
- `lib/services/tripo_client.dart` — Stage 2 mesh 생성
- `lib/services/image_sheet_splitter.dart` — 5-view 시트 분할

**얼굴 추적 + 표정 적용 — baseline (명세현 작성, 현재 main)**
- `FaceFrameContracts.kt` — 478 landmark + 52 blendshape 데이터 구조
- `FaceLostStatePolicy.kt` — 추적 끊김 정책
- `PoseMatrixScaffold.kt` — yaw/pitch/roll → 4×4 변환 행렬
- `ExpressionControlCalibrator.kt` — 52 blendshape → 9 핵심 컨트롤 (jaw / smile L·R / wink L·R / frown / eyeWide / pucker) + EMA + baseline
- `MaskFilamentRenderer.kt` — Filament 렌더러 head-swap 통합 (694줄 확장)

**표정 구현 초기 (hanchaehun, 2026-05-11) — `hoom` 브랜치**
- `HeadSwapRenderer.kt` — Filament Core API 직접 사용 (TextureView), morph target 적용, mouth_interior visibility 토글
- `ExpressionControlCalibrator.kt` — baseline calibration 임계값 완화
- Spike A~D — RBF/TPS Variant E + landmark→vertex 매핑 + dark plane sub-mesh
- `generate_morph_glb.py` — Stage 3a (morph 7개 + mouth interior)
- 디바이스 검증 (S25 Ultra) — smile / frown / pucker / brow 자연 변형 ✅

**Phase B.PoC — Bone path 채택 (hanchaehun, 2026-05-12) — `hoom` 브랜치**
- `inject_jaw_bone.py` — Stage 3b 신규: vertex weld 우회 (UV seam 보존) + lip cut (mesh edge loop inject) + geodesic skin weight + glTF skin 자동 주입 + inside-out black skull ellipsoid (Animoji 패턴)
- `HeadSwapRenderer.kt` — Phase A wiring: jaw entity 검출 + `transformManager.setTransform` + `animator.updateBoneMatrices` + TMJ anterior slide
- 디바이스 검증 (S25 Ultra) — jaw bone wiring sin wave 통과 ✅

**Phase C — 6 morph + bindCalibration (hanchaehun, 2026-05-12) — `hoom` 브랜치**
- `inject_jaw_bone.py` 확장:
  - Stage A2 (vertex morph delta) — `generate_morph_glb` 의 `variant_e_deform` + `build_anchor_displacement_landmark` 재사용. cut 된 vertex 에 RBF 적용
  - Stage D2 (morph target inject) — primitive.targets / mesh.weights / extras.targetNames 추가
  - Stage G (bindCalibration mask.rig.json) — `auto_rig_proxy_builder._bind_calibration` 알고리즘 (TARGET_FACE_WIDTH 0.19m)
  - Axis swap (gen → gltf), `CONTROL_AXIS_BOOST` tuple dict (character mesh 비례 보정), `mirror_x_delta` (smile 좌우 대칭화), ellipsoid 위치/크기 비례 조정
- `HeadSwapRenderer.kt`:
  - `setJawAngle(jawOpenWeight)` — Phase B 진입, jawOpen morph 0 강제 (bone+morph double motion 방지)
  - smile L/R weight 평균화 (mediapipe 비대칭 흡수)
  - pucker × `mouthClosedFactor` (입 벌릴 때 자동 비활성)
  - mouth_interior 항상 visible (Apple Animoji 패턴)
- 디바이스 검증 (S25 Ultra) — 미소/찡그림/뽀뽀/눈썹 + face align 정확 ✅
- 다음 (Phase D, 통합): mouth viseme (mouthFunnel/Shrug/Roll/Press, 발음별 입모양) + eye morph (eyeBlink/Squint/Wide, 눈 감기/눈웃음/눈 크게) 일괄 추가

> 위는 **현재 main 의 baseline + 표정 구현 초기**. 세 작업자가 자기 브랜치에서 진행 중 — §4.1 표정 구현 경쟁 모드 참조.

**Auto-rigging Python 파이프라인 — 명세현**
- `scripts/auto_rig_*.py` 7개 (proxy_builder · glb_writer · landmark_regions · quality · full_glb_masks · glb_utils)
- shape-preserving — mouth / jaw / eye / brow / cheek 영역 vertex 보존, 나머지 단순화

#### 🔄 진행 중

- **표정 구현 경쟁 (3인 동시 병행)** — §4.1 참조. 채택 결과에 따라 아래 ⏳ 대기 항목의 분담은 재배치
- 마스크 생성 카테고리 결정 로직 — 명세현 (잠정)

#### ⏳ 대기 *(분담은 표정 채택 후 재배치 — 아래는 잠정)*

| 작업 | 잠정 담당 |
|---|---|
| **Stage 4 자산 등록** — Embedding (ArcFace) / CollisionDetector / R2 업로드 / ParametricVariation / ArchetypePool | hanchaehun |
| **Build C 영상 합성** — Head Segmentation / Body Matting (RVM ONNX) / Lighting Harmonization (SH 9) / Composition / MediaCodec H.264 인코딩 | hanchaehun |
| **도메인 코어 인터페이스 안정화** — Identity / Feed Repository | hanchaehun |
| **PG 결제 + 본인인증** — `payment_gateway` / `phone_verification_gateway` 도메인 인터페이스 | hanchaehun |
| **PG 결제 + 본인인증 UI** — 결제 화면 / 본인인증 flow | sonjimin1608 |
| **SNS Feed UI** — `feed_screen` / `VideoPostCard` / 게시 flow | sonjimin1608 |
| **Stage 3 통합 테스트** — auto-rigging Python → 마스크 생성 flow E2E | 명세현 |

---

## 3. 디렉터리 구조

```
maskon/
├── lib/
│   ├── main.dart                          # entry — dotenv + Supabase 초기화
│   ├── app.dart                           # MaterialApp + Provider 와이어링 (_kSkipAuth 우회 위치)
│   ├── providers/                         # Auth / Feed Provider
│   ├── screens/                           # SNS UI 화면들
│   └── services/                          # Supabase + Gemini / Tripo client
├── package/maskon_core/                   # 도메인 코어 path 패키지
│   ├── lib/
│   │   ├── maskon_core.dart               # barrel export — 외부 import 진입점
│   │   └── src/
│   │       ├── mask_pipeline/             # Stage 1~4 + validators + uniqueness
│   │       ├── identity/                  # 정체성 / 슬롯 / 결제 도메인
│   │       ├── feed/                      # 영상 SNS feed 도메인
│   │       └── native_bridge/             # Filament / MediaPipe Dart bridge
│   └── android/src/main/
│       ├── kotlin/com/maskon/maskon_core/ # 얼굴 추적 + Filament 렌더러 + plugin
│       └── assets/                        # mediapipe / mask_tryon / sample_masks
├── android/app/                           # Android shell — manifest, MainActivity
├── ios/                                   # iOS shell
├── supabase/schema.sql                    # Postgres + storage bucket 정의
├── scripts/                               # auto_rig_*.py + QA 정적 검증
├── third_party/                           # OpenCV-android-sdk + ONNX Runtime headers
└── README.md
```

### Native runtime boundary
`package/maskon_core/android/` 가 native mask runtime 을 소유: CameraX, MediaPipe, Filament, PlatformViews, plugin channel, asset.
`android/app/` 는 UI shell — route / 권한 UX / manifest / `MainActivity` entrypoint.

---

## 4. 협업 영역

### 4.1 표정 구현 경쟁 모드 *(현재 진행 중)*

main 의 표정 baseline 위에서 **세 작업자 모두 자기 브랜치에서 표정 구현을 동시에 다시 진행**합니다. 평가 후 가장 성공/품질이 좋은 결과물을 채택해 main 에 머지하고, 이후 잔여 작업의 분담(§4.2)은 채택 후 재배치합니다.

| 작업자 | 작업 브랜치 (잠정) |
|---|---|
| hanchaehun | `hoom` 계열 |
| sonjimin1608 | `son` / `son-hoom-myung` |
| 명세현 | `hoom-myung` / `hoom-v2` |

**경쟁 영역 (자기 브랜치에서 자유롭게 수정 OK)**:
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/{FaceAnalyzer,FaceFrameContracts,FaceLostStatePolicy,PoseMatrixScaffold,MaskFilamentRenderer}.kt`
- `package/maskon_core/android/src/main/kotlin/com/maskon/maskon_core/expression/**`
- 표정 평가에 필요한 진입 화면 (마스크 미리보기 / try-on / Filament 디버그)

**경쟁 비대상 (자기 브랜치에서도 잠정 분담 §4.2 따름)**:
- Supabase 인프라 / SNS UI
- Stage 1~2 마스크 생성 client / Auto-rigging Python
- 도메인 코어 (`identity/`, `feed/`)

**평가 + 채택 절차**:
1. 각자 자기 브랜치에서 표정 구현
2. §1.5.1 매트릭스의 *카메라 + 얼굴 추적* 행 + *try-on 미리보기* 행에 필요한 자산을 갖추고 실기 시연
3. 정확도 / 안정성 / 성능 / 코드 품질 비교 → 채택자 결정
4. 채택 브랜치 → main 머지, 나머지 브랜치 폐기
5. 표정 채택 이후 잔여 분담 §4.2 재배치

### 4.2 잠정 분담 *(표정 채택 후 재배치 예정)*

| 담당자 | 영역 |
|---|---|
| **hanchaehun** | 도메인 코어 (Identity / Feed) · Stage 4 (Embedding / Collision / Upload) · Build C 영상 합성 · PG·본인인증 도메인 게이트웨이 · 협업자간 인터페이스 조율 |
| **sonjimin1608** | Supabase 인프라 (DB / Auth / Storage / Schema) · `lib/screens/**` UI 화면 · 결제·본인인증 UI |
| **명세현** | 마스크 생성 파이프라인 (Stage 1~3) + 카테고리 로직 · Auto-rigging Python 도구 · `package/maskon_core/android/` Kotlin (표정 외) |

> 위 표는 표정 채택 결과에 따라 재배치됩니다. 표정 채택자가 카메라/렌더링 전반을 owning 할 가능성이 있으므로, §3 디렉터리 구조의 협업자 영역 표시도 잠정.

### 절대 규칙
- 신규 비즈니스 로직은 **반드시** `package/maskon_core/` 안에서 생성
- §4.2 협업자 영역 파일은 자기 브랜치에서도 직접 수정 금지 — 인터페이스 협의 후 수정
- §4.1 표정 경쟁 영역은 자기 브랜치에서 자유롭게 작업, main 머지는 채택 후 일괄

# MaskOn MVP 작업계획 (Phase 0 Closed Beta 까지)

> 이 파일은 다음 세션에서 **이 파일만 보고** 작업을 재개할 수 있게 작성된 단일 진입점이다.
> 완료한 항목은 체크박스를 `[x]`로 표시한 뒤 **줄을 삭제**한다 (사용자 지시).
>
> - 사업 컨텍스트: `MaskOn_사업계획서.docx` (Phase 0 Bootstrap, ₩1,000만, closed beta 50명)
> - 도메인 코어: `package/maskon_core/` (단일 path 패키지, 4 모듈)
> - 외부 import 진입점: `package:maskon_core/maskon_core.dart` (barrel)
> - 절대 규칙: 신규 비즈니스 로직은 **반드시** `package/maskon_core/` 안에서 생성. 외부 파일을 패키지로 이동 금지. 외부 파일은 신규 모듈 연동을 위한 **수정**만 허용.

---

## 환경 셋업 가이드 (로컬 개발 환경 준비)

> Fresh clone 또는 새 머신에서 작업 시작 전 아래 항목을 순서대로 확인.
> 빌드/실행이 막힐 때 가장 먼저 볼 곳.

### 1. `.env` 파일 (Flutter asset 등록되어 있어 미존재 시 빌드 실패)
- `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`)
- 실 값은 §0.1 Backend 결정 + Supabase 콘솔 셋업 후 채움. Spike §2.1 (API 연동) 진입 전까지는 빈 값으로 두어도 빌드/렌더 spike 동작.
- 빌드 오류 `No file or variants found for asset: .env` → 이 단계 미수행.

### 2. Flutter dependencies
- `flutter pub get`
- pub.dev advisory `FormatException: advisoriesUpdated must be a String` 경고는 비블로킹 — 실제 dep 설치는 성공. 무시 OK.

### 3. Windows Developer Mode (Windows 머신 한정)
- `start ms-settings:developers` 실행 후 Developer Mode ON
- Flutter 가 plugin symlink 를 위해 필요. 안 켜면 빌드 시 `Building with plugins requires symlink support` 에러.

### 4. Android 실기 + USB 디버깅
- 에뮬레이터는 Filament OpenGL ES 호환성 문제로 권장 X — §2.2 Filament spike 검증은 실기 필수
- USB 디버깅 ON + `adb devices` 로 디바이스 인식 확인

### 5. 외부 binary 자산 (단계별 필요, git 추적 제외)
- §2.2 Filament spike: `android/app/src/main/assets/sample_masks/*.glb` 에 샘플 GLB 로컬 보유 (`samples/original/` 의 원본 ASCII 리네임 복사). 현재 `pink_hair.glb` / `red_hair.glb` 두 개.
- §4.2 MediaPipe 통합 진입 전: `android/app/src/main/assets/mediapipe/face_landmarker.task` 다운로드 — 해당 디렉토리 README 참조.
- 모든 binary 자산은 `.gitignore` 처리 (`*.glb`, `*.gltf`, `*.task`, `*.tflite`, `*.onnx`, `samples/`).

### 6. Backend 콘솔 셋업 (§0.1 결정 후)
- Supabase: 콘솔에서 project 생성 → URL + anon key 를 `.env` 의 `SUPABASE_URL` / `SUPABASE_ANON_KEY` 에 기록 → 본 파일 결정 로그에 project ref 기록
- Cloudflare R2: 콘솔에서 버킷 2개 (`mask-assets` 비공개, `videos` 공개 캐시) 생성 → public URL 을 `.env` 의 `MASK_ASSET_CDN_BASE_URL` 에 기록
- 둘 다 §0.1 결정 항목 — 미결정 시 빈 값 둬도 §2.2 Filament spike 등 backend-독립 작업은 동작.

### 자주 발생하는 빌드 오류 → 원인
| 오류 메시지 | 원인 | 해결 |
|---|---|---|
| `No file or variants found for asset: .env` | `.env` 미생성 | 위 1번 |
| `Building with plugins requires symlink support` | Windows Developer Mode OFF | 위 3번 |
| Filament 화면 검정 + `EGL_BAD_NATIVE_WINDOW` | 에뮬레이터 사용 | 위 4번 |
| `NO_RENDERER` 채널 에러 | Filament PlatformView 미마운트 상태에서 method 호출 | `FilamentTestScreen` 진입 후 호출 |

---

## 0. 시작 전 의사결정 (코드 작성 전 사용자 확인 필수)

> ✅ Backend 결정 완료 (2026-05-04): **Supabase + Cloudflare R2** — 결정 로그 참조.
> 이로부터 파생된 sub-decisions 가 아래 (Supabase / R2 항목) 에 추가됨.

### 0.1 Backend 파생 결정 (Supabase + R2 선택의 후속)
- [ ] **Supabase project + region**: `ap-northeast-2` (Seoul) vs `ap-northeast-1` (Tokyo). Seoul 이 latency 유리하나 일부 신규 기능 지연 가능. → Supabase 콘솔 가입 + project 생성 후 본 파일에 project ref 기록.
- [ ] **Supabase 요금제**: Free (500MB DB / 1GB egress / 50K MAU) 로 시작 vs Pro ($25/월, 8GB DB / 250GB egress). Phase 0 closed beta 50명은 Free 충분, alpha 진입 시 재검토.
- [ ] **R2 signed URL 발급 위치**: (a) Supabase Edge Function (Deno, JWT 그대로 사용), (b) Cloudflare Worker (R2 와 같은 콘솔). → `MaskAssetUploader` / 영상 업로드 flow 의 서버측 endpoint 위치 결정.
  - 영향: §3.3 (Stage 4 업로드), §6.4 (영상 인코딩 후 업로드), §8.5 (게시 flow)

### 0.2 도메인 결정 (Backend 와 무관)
- [ ] **Archetype 50종 카탈로그 출처**: 사람화 30 + 의인화 동물 20. (a) 자체 큐레이션, (b) 디자이너 컨설팅 ₩50만 결과물, (c) AI 자동 생성 후 review.
  - `ArchetypeLibrary.phase0` 의 entries 채우기 전 결정 필요.
- [ ] **마스크 생성 비동기 큐**: 5~10분 대기를 클라이언트가 polling 할지, 서버 push 를 받을지.
  - Supabase 선택 후 옵션: (a) **Supabase Realtime** (Postgres LISTEN/NOTIFY 기반, 별도 인프라 0), (b) **FCM push** (Firebase 의존 잔존), (c) 단순 클라이언트 polling.
  - 추천: (a) Supabase Realtime — Firebase 의존 없이 push UX 확보 가능.
- [ ] **PG 결제 사업자**: TossPayments / PortOne (구 iamport) / KG이니시스 중 택일. 학생창업팀 가입 절차 / 정산 단가 비교 후 결정.
- [ ] **휴대폰 SMS 본인인증 위탁사**: NICE 평가정보 vs SCI평가정보. 최소 약정·단가 비교.

### 0.3 Firebase 잔존 도구 결정 (Build A/B/C 전 결정)
- [ ] **Crashlytics 잔존 vs Sentry 전환**: Crashlytics 는 firebase_core 만 있으면 동작. Sentry 는 backend 와 독립. → §7 알파 빌드 전 결정.
- [ ] **App Distribution 잔존 vs Google Play Internal**: 알파 빌드 배포 채널. App Distribution 은 Firebase 잔존 필요. → §7 알파 빌드 전 결정.
- [ ] **App Check 잔존 여부**: 현재 활성화. Supabase 는 자체 JWT + RLS 로 권한 관리하므로 App Check 의 가치 재검토 필요. → §1.x 마이그레이션 중 결정.

> 위 항목은 결정되는 즉시 본 파일 하단의 `결정 로그`에 기록한다.

---

## 0.5 Backend 마이그레이션 정책 (Firebase → Supabase + R2)

> 2026-05-04 Backend 결정에 따른 현재 인프라 스냅샷 + 점진적 제거 계획.

### 현재 잔존 Firebase 의존성 (`pubspec.yaml`)
- `firebase_core: ^3.12.1` — Firebase 초기화 base. 다른 firebase_* 모두 의존.
- `firebase_auth: ^5.5.1` — `lib/providers/auth_provider.dart` 사용 중. § 8.3 (Supabase Auth 마이그레이션) 까지 유지.
- `cloud_firestore: ^5.6.5` — `lib/services/database_service.dart` (이미지 게시) 사용 중. §1.4 (DI 와이어링 + FeedController 교체) 후 제거.
- `firebase_storage: ^12.4.4` — `lib/services/storage_service.dart` 사용 중. §1.4 후 제거.
- `firebase_app_check: ^0.3.2+10` — `lib/main.dart` 활성화. §0.3 결정에 따라 잔존 또는 제거.

### 마이그레이션 시점표
| 시점 | 작업 | 제거되는 Firebase deps |
|---|---|---|
| §1.4 | `FeedController` / `IdentityController` Provider 등록 → 화면들이 Supabase 기반 Repository 사용 | (없음, 코드 교체만) |
| §8.1 | Supabase 스키마 + RLS 정의 | (없음, 인프라 작업) |
| §8.2 | `SupabaseFeedRepository` / `SupabaseIdentityRepository` 구현 → 기존 `feed_provider.dart` / `database_service.dart` / `storage_service.dart` / `post_model.dart` 삭제 | `cloud_firestore`, `firebase_storage` |
| §8.3 | Supabase Auth 통합 + `auth_provider.dart` 재작성 | `firebase_auth` |
| §0.3 결정 시점 | App Check / Crashlytics / App Distribution 잔존 결정 | (조건부) `firebase_core`, `firebase_app_check` |

### 절대 규칙
- 신규 코드는 **절대 Firebase API 직접 호출 금지**. 모두 Supabase / R2 경유.
- Firebase deps 는 마이그레이션 완료 모듈별로만 제거 (한꺼번에 제거 시 빌드 깨짐).
- Firebase 초기화 (`Firebase.initializeApp` in `lib/main.dart`) 는 위 표 마지막 시점까지 유지.

---

## 1. Pre-Spike 인프라 셋업 (스파이크 시작 전 1회 작업)

### 1.1 루트 `pubspec.yaml` 의존성 보강
- [ ] (PG 결정 후) `portone_flutter` 또는 `bootpay` 또는 `tosspayments_flutter`

### 1.2 `package/maskon_core/pubspec.yaml` 의존성 보강
- [ ] (선택) `vector_math` — head pose 처리

### 1.3 Android 네이티브 셋업
- [ ] `android/app/src/main/assets/mediapipe/face_landmarker.task` 실 모델 파일 다운로드 및 배치 (디렉토리·README·.gitignore 패턴은 준비됨, 사용자 수동 다운로드 필요 — `assets/mediapipe/README.md` 참조)
- [ ] (선택) ONNX Runtime QNN EP variant 로 교체 — Snapdragon Hexagon NPU 가속이 필요해진 시점에 (§4.3 WHENet 통합 시)
- [ ] gradle build smoke test — Developer Mode 활성화 + `flutter build apk --debug` 1회 실행해 의존성 resolve 검증

### 1.4 maskon_core 와 외부 UI 연결 (DI 와이어링)
- [ ] `MaskGenerationPipeline` Provider 등록 — §2~§3 Spike 에서 stages 실제 구현 후 와이어링 (지금 wiring 시 stub stages 가 의미 없음, app.dart 에 TODO 코멘트 남김)
- [ ] (§8.5 에서 본격 진행 예정) 기존 `lib/providers/feed_provider.dart` (이미지 인스타 클론) 사용처를 `FeedController` 로 교체 — `main_screen` / `feed_screen` / `post_card`→`VideoPostCard` / `post_detail_screen`
- [ ] (§8.2 마이그레이션 시) `lib/providers/feed_provider.dart` + `lib/models/post_model.dart` + `lib/services/database_service.dart` (이미지 게시용) 삭제

> 2026-05-04 진행 상황: `IdentityController` + `FeedController` Provider 등록 완료 (lib/app.dart). `IdentityRepository` / `FeedRepository` 는 maskon_core 의 `InMemoryIdentityRepository` / `InMemoryFeedRepository` stub 사용 — §8.2 Supabase 구현 등장 시 교체. 기존 Firebase 기반 `AuthProvider` / `FeedProvider` 는 화면 마이그레이션 (§8.5) 까지 잔존.

### 1.5 임시 우회: 인증 게이트 스킵 (Auth Skip)

> ⚠️ 임시 디버그 우회 — Spike §2.2 실기 검증 중 회원가입/로그인 화면 버그로 인해 도입.
> 본 우회는 **Spike 검증 편의용**이며, 알파(§7) 진입 전 또는 §8.3 Supabase Auth 마이그레이션 시점에 **반드시 제거**.

- 적용 위치: `lib/app.dart` 상단 `const bool _kSkipAuth = true;`
- 동작: `_kSkipAuth == true` 일 때 `Consumer<AuthProvider>` 게이트를 건너뛰고 곧바로 `MainScreen` 진입. `false` 로 되돌리면 원래 splash → login 분기 그대로 복귀.
- [ ] **원복 작업**: 회원가입/로그인 화면 버그 수정 후 `_kSkipAuth = false` 로 변경 → 검증 → 변수·관련 주석 제거 (혹은 §8.3 Supabase Auth 재작성 시 통째로 제거).
- [ ] **버그 root cause 파악 + 수정** (별도 항목 — 발견 시점에 본 절 또는 §8.3 하위에 기록).

---

## 2. Spike 1 — Multi-API 4-way 비교 + Filament prototype

> 산출물: (a) default API 결정, (b) 사용자 GLB 가 Filament 으로 모바일에서 렌더되는 prototype, (c) 5 archetype × 5회 quality 검증 데이터

### 2.1 Multi-API 4-way 비교
- [ ] `package/maskon_core/lib/src/mask_pipeline/api/nano_banana_api.dart` 실제 구현
  - [ ] Gemini 2.5 Flash Image API endpoint 호출 (2K 캔버스, 비대칭 5-view 그리드 prompt)
  - [ ] padding 전략 (워터마크 영역 흰 여백)
  - [ ] SynthID 보존 확인
- [ ] `gpt_image_api.dart` 실제 구현 (GPT Image 1.5)
- [ ] `seedream_api.dart` 실제 구현 (Seedream 4.5, 4K)
- [ ] (선택) `nano_banana_pro_api.dart` 추가 (best-in-class consistency)
- [ ] `tool/spike1_compare.dart` 또는 별도 CLI 스크립트 — 5 archetype × 5회 × 4 API = 100 샘플 자동 생성 + 메트릭 (character consistency, viewpoint adherence, anime style quality, padding quality) 채점
- [ ] 결과 default API 결정 (decision log 에 기록) → `MaskGenerationApiRouter` default 갱신

### 2.2 Filament 모바일 렌더링 prototype
- [ ] `dispatch` 핸들러 실 구현 — `applyHeadPose` / `applyBlendshapes` / `setLighting` / `flushFrame` (현재 `notImplemented`, Build A §4 에서 본격 진행)
- [ ] **polygon count 측정** — 현재 metric 에는 entity count 만 표시됨. gltfio FilamentAsset 으로부터 primitive index buffer 파싱 (gltf JSON 직접 파싱) 필요. 또는 모바일용 decimated GLB 생성 후 측정.
- [ ] **FPS 측정** — Choreographer doFrame 콜백에서 frame interval 누적 → 화면에 평균/95p fps 표시 추가
- [ ] **사용자 디바이스 검증** — flagship Snapdragon 8 Gen 2/3 에서 30fps 미리보기 도달 확인 (현재 `pink_hair.glb` 83MB / `red_hair.glb` 77MB 는 unoptimized — decimation 후 재측정)
- [ ] **GLB 최적화** (사업계획서 §3.3 의 5~15MB 목표 부합) — gltf-transform CLI 로 mesh decimation + KTX2 텍스처 압축 후 sample_masks 갱신
- [ ] 5 archetype Hunyuan3D 출력 quality 정량 검증 (Spike 2 §3 진입 후)

> 2026-05-04 진행 상황: PlatformView (`maskon/filament/view`) + Filament Engine/Scene/View/Renderer/UiHelper + gltfio AssetLoader 셋업 완료 (`android/app/src/main/kotlin/com/maskon/maskon/FilamentRenderer.kt`). `loadMaskFromGlb` / `reset` 동작. 자동 Y축 회전 카메라. Debug 빌드 한정 진입 버튼 (`lib/screens/main/main_screen.dart` FAB) → `FilamentTestScreen` (`lib/screens/debug/filament_test_screen.dart`). 두 GLB 샘플 (`pink_hair.glb` / `red_hair.glb`) 로 검증 가능. 측정 metric: file size, read/parse/resource ms, total ms, renderable count, entity count, bounding radius.
>
> 2026-05-04 실기 검증 1차 (Galaxy 5G, build 성공): GLB 로드 + Y축 자동 회전 정상. **노이즈 이슈 1건 fix**: `Renderer.ClearOptions { clear=true; clearColor=opaque-black }` 미설정으로 swap chain viewport 외부에 uninitialized GPU 메모리 (TV 노이즈) 표시 → `FilamentRenderer.init` 에서 명시 설정으로 해결. **FPS / polygon 미측정 (다음 세션)**. Render quality 매우 어두움 — 단일 directional sun light + IBL 부재 (Build C §6.2 lighting harmonization 의 baseline 으로 둠).
>
> **다음 세션 즉시 진입 작업 (§2.2 잔여, 우선순위 순):**
> 1. **FPS 측정 코드 추가** — `FilamentRenderer.doFrame` 에서 frame interval 누적 → `loadMaskFromGlb` 응답 또는 별도 method channel 로 평균/95p fps 노출 → `_ResultPanel` 에 표시. Flagship 30fps 도달 검증의 핵심.
> 2. **Polygon count 측정** — gltfio FilamentAsset primitive index buffer 또는 GLB JSON 파싱으로 삼각형 수 계산 → metric 에 추가. 사업계획서 5만폴리곤 budget 대비 측정.
> 3. **렌더 안정성 회귀 시나리오** — 핑크↔빨강↔Reset 5~10회 / 백그라운드↔포그라운드 / 화면 회전. 메모리 누수 / 크래시 / surface re-attach 검증.
> 4. **GLB 최적화** — `gltf-transform optimize *.glb --simplify 0.5 --texture-compress ktx2` 로 5~15MB 목표 도달 후 (1)(2) 재측정.
> 5. (선택) **카메라 framing 조정** — `distance = assetRadius * 2.5` → 모델 윗머리/턱 잘림 시 `* 3.0~3.5` 로 상향.

### 2.3 Spike 1 체크포인트
- [ ] 사용자가 결과 영상 1편 직접 review (사업계획서 6.5 — 바이브코딩 체크포인트)
- [ ] 결정 로그 갱신 (default API, 통과 archetype 종류)

---

## 3. Spike 2 — Stage 1~4 자동화 통합 + ARKit 52 blendshape 자동 rigging

### 3.1 Stage 2 (Hunyuan3D) Gateway 구현
- [ ] `Hunyuan3dGateway` 인터페이스 (이미 정의) 의 실제 구현 클래스 추가:
  - 옵션 A: 자체 GPU L4·T4급 spot instance + REST endpoint
  - 옵션 B: Modal credit 활용
- [ ] `MeshAsset` (GLB bytes + polygon count + UV resolution) 직렬화/응답 파싱
- [ ] 30~50% reject 가정으로 retry policy 동작 확인

### 3.2 Stage 3 (Blendshape Rigging) Gateway 구현
- [ ] `BlendshapeRiggingGateway` 실제 구현 — MediaPipe Face Mesh 478 landmark 기준 mesh 매핑 → ARKit 52 blendshape vertex displacement 계산 (Blender Python script + 자체 GPU)
- [ ] 사람화 / 의인화 동물 archetype 한정 매핑 — 실패 archetype 은 family fallback template

### 3.3 Stage 4 (Embedding + Collision + Upload) 구현
- [ ] `EmbeddingGateway` 실제 구현 — face (ArcFace) + hair color/style + mesh silhouette Fourier descriptor + texture color palette (K-means 5 dominant)
- [ ] `CollisionDetector` 실제 구현 — 기존 마스크 DB 와 cosine similarity, 0.92 threshold
- [ ] `MaskAssetUploader` 실제 구현 — Cloudflare R2 업로드 (서명 URL 발급 endpoint 는 §0.1 결정에 따라 Supabase Edge Function 또는 Cloudflare Worker), GLB + manifest path 반환
- [ ] mesh decimation + Draco compression 통합 (자산 5~15MB 목표)

### 3.4 Validators 실제 구현
- [ ] `ViewpointValidator` — silhouette symmetry + WHENet for 사람화·동물 + chirality token check
- [ ] `MeshValidator` — watertight check + manifold validator + topology defect detection
- [ ] `RiggingValidator` — blendshape weight 0.0~1.0 sweep → 시각 검증 모델 SSIM·perceptual loss 측정

### 3.5 Uniqueness Stack 실제 구현
- [ ] `ParametricVariationStrategy` — 12~16 차원 dictionary 정의 (색상 hex 100 팔레트, 머리 길이 4단계, 헤어스타일 21 카테고리, 얼굴형 5단계, 의상 30 카테고리, 액세서리 0~3 등)
- [ ] `ArchetypePool` — archetype별 남은 unique slot 추정량, 90%+ 시 비활성화 + variant 추천

### 3.6 Spike 2 통합 테스트
- [ ] 사람화·의인화 동물 archetype 5종 × 5회 = 25 sample E2E pipeline
- [ ] 단계별 retry rate 측정 (Stage1 ≈1.15회, Stage2 ≈1.7회, Stage3 ≈1.3회, Collision ≈1.02회)
- [ ] 마스크당 단가 측정 (목표 ₩335 이하)
- [ ] 사용자 체크포인트 review

---

## 4. Build A — 카메라 + MediaPipe Face Blendshapes + WHENet + 컴플라이언스

### 4.1 `MethodChannelCameraCaptureBridge` Kotlin 구현
- [ ] CameraX 1.3.4 Recorder + Preview UseCase 셋업, H.264 강제 + MIME 검증
- [ ] `prepare(spec)` / `startCapture` / `stopCapture` / `dispose` 핸들러
- [ ] 촬영 완료 시 `CapturedClip(localPath, durationMs)` 반환
- [ ] 권한 prompt — Flutter 측 `permission_handler` 또는 native 측 처리

### 4.2 MediaPipe Face Blendshapes 통합
- [ ] `MethodChannelMediapipeBridge` Kotlin 구현 (FaceLandmarker w/ blendshapes 모드)
- [ ] EventChannel 으로 `FaceBlendshapeFrame` (52 weight + timestampMicros) push
- [ ] EventChannel 으로 `HeadPoseFrame` (yaw/pitch/roll, 정면 ARKit-equivalent) push
- [ ] frame당 ~5ms 처리 검증

### 4.3 WHENet ONNX 모바일 port (yaw 360°)
- [ ] 모델 ONNX 변환 + asset 추가
- [ ] ONNX Runtime QNN EP 셋업 (Snapdragon Hexagon NPU)
- [ ] WHENet inference 결과를 `HeadPoseFrame` 으로 통합 (정면은 MediaPipe, 측면·후면은 WHENet)
- [ ] Kalman filter + IMU 자이로 융합 — yaw 80~110° 정확도 보정

### 4.4 합성 영상 1편 산출
- [ ] 사용자 영상 입력 → MediaPipe 표정 추출 → Filament mesh 에 적용 → 회전·표정 따라가는 1편 생성
- [ ] 검증: 사용자가 본인 영상 + 캐릭터 1편 직접 review

### 4.5 컴플라이언스 (코드 외 작업)
- [ ] 변호사 1회 컴플라이언스 검토 의뢰 (₩200만 즉시 집행)
  - 검토 항목: 딥페이크 처벌법, 개인정보보호법(생체정보 처리위탁), 청소년 보호, Nano Banana 2 ToS 워터마크, AI 콘텐츠 표시 의무
- [ ] 사용자 input 셀카 only 정책 enforcement 코드 (타인 사진 reject)
  - [ ] face matching — 가입 시 본인 셀카와 mask input 셀카 face embedding 비교
- [ ] AI 콘텐츠 워터마크 (C2PA / SynthID) 보존 + MaskOn 자체 가시 라벨 추가

---

## 5. Build B — 외부 컨설팅 (코드 측 후속 작업)

### 5.1 VTuber rigger 1회 컨설팅 (₩50만)
- [ ] 사람화·의인화 동물 archetype별 ARKit 52 blendshape 매핑 정합성 검증
- [ ] 부족 archetype 매핑 미세조정 → `Stage3Rigging` archetype 별 파라미터 노출

### 5.2 디자이너 컨설팅 1회 (₩50만)
- [ ] archetype 5종 prompt template review
- [ ] `ArchetypeLibrary.phase0` 의 `basePromptTemplate` 갱신

---

## 6. Build C — 30초 영상 백그라운드 합성 안정화

### 6.1 Body Matting (RVM)
- [ ] Robust Video Matting ONNX 모델 추가
- [ ] frame당 native inference (ONNX Runtime)
- [ ] 머리 영역 mask out + body alpha 보존

### 6.2 Lighting Harmonization
- [ ] 환경광 spherical harmonics 9 계수 추정 (native 측)
- [ ] Filament PBR material 에 SH 적용
- [ ] 회전 시 조명 변화 자명하게 반영

### 6.3 Composition Pipeline (Frame-by-Frame)
- [ ] Frame 처리 순서: body matte → head segmentation → head pose → blendshape → mesh render → lighting → composition (frequency separation alpha)
- [ ] Chunk 처리 + cool-down + 충전 중 옵션 (thermal throttling 대응)
- [ ] 30fps 미리보기 (정면 placeholder) + 백그라운드 100~200ms/frame 합성

### 6.4 영상 인코딩 (MediaCodec)
- [ ] 합성 결과 frames → H.264 (free tier 720p / Pro 1080p) → 로컬 mp4
- [ ] Cloudflare R2 업로드 (서명 URL 발급 endpoint 는 §0.1 결정 따름)

### 6.5 디바이스 측정
- [ ] flagship Galaxy S24, Pixel 8, 미드레인지 1대 — 처리 시간 / thermal / OOM 정량 비교
- [ ] 미드레인지 graceful degradation: polygon 5만 → 3만, blendshape 52 → 12

---

## 7. Alpha 테스트 (친구 5~10명)

- [ ] 크래시 리포팅 (§0.3 결정 따름): Firebase Crashlytics 잔존 vs Sentry 전환 → 결정된 도구 활성화
- [ ] 알파 빌드 배포 (§0.3 결정 따름): Firebase App Distribution vs Google Play Internal testing track
- [ ] 텔레메트리 — 영상 게시 카운트, archetype 분포, mask uniqueness collision rate, 처리 시간 분포
- [ ] 인터뷰 가이드 작성 (첫 인상, VTuber quality 도달 여부, "내 부캐 같은 느낌", 영상 게시 의향)
- [ ] 알파 결과 인터뷰 (W7~W8 스타일) → quality 약점 3가지 선정

---

## 8. Iteration — SNS feed 최소 + 본인인증 + 부계정 결제

### 8.1 Supabase schema + R2 버킷
- [ ] Postgres 테이블 정의: `users`, `mask_identities`, `video_posts`, `comments`, `sub_account_purchases`
- [ ] RLS 정책 — 부계정 슬롯 권한 (한 user 가 본인 정체성 외 슬롯 접근 불가) + 영상/댓글 작성자 본인 수정/삭제
- [ ] R2 버킷 2개 (`mask-assets` 비공개, `videos` 공개 캐시) + §0.1 결정된 endpoint 에서 서명 URL 발급
- [ ] migration 파일 (`supabase/migrations/*.sql`) 로 스키마 버전 관리

### 8.2 Repository 구현
- [ ] `SupabaseIdentityRepository` 구현 — Postgres `mask_identities` / `sub_account_purchases` CRUD
- [ ] `SupabaseFeedRepository` 구현 — Postgres `video_posts` / `comments` + R2 자산 URL resolve
- [ ] `IdentityController` / `FeedController` Provider 와이어링 검증 + Firebase 기반 기존 코드 (`feed_provider.dart`, `database_service.dart`, `storage_service.dart`, `post_model.dart`) 제거
- [ ] `pubspec.yaml` 에서 `cloud_firestore`, `firebase_storage` deps 제거

### 8.3 Auth + 본인인증 (Supabase Auth + NICE/SCI SMS 위탁)
- [ ] `lib/providers/auth_provider.dart` 를 Supabase Auth (email/password 또는 OAuth) 기반으로 재작성
- [ ] `pubspec.yaml` 에서 `firebase_auth` dep 제거
- [ ] NICE/SCI 위탁 계약 + 키 발급
- [ ] `package/maskon_core/lib/src/identity/` 안에 `phone_verification_gateway.dart` 인터페이스 + 실제 구현 추가
- [ ] 가입 flow 에 본인인증 단계 삽입 — Supabase Auth 가입 직후 본인인증 success → `users.is_verified = true`
- [ ] 만 14세 미만 가입 시 법정대리인 동의 flow

### 8.4 부계정 ₩3,900 결제 flow
- [ ] PG SDK 통합 (결정된 사업자)
- [ ] `package/maskon_core/lib/src/identity/` 안에 `payment_gateway.dart` 인터페이스 + 실제 구현 추가
- [ ] 결제 성공 → `IdentityRepository.recordPurchase` → 마스크 즉시 발급 (변경 불가, 후보 없음) → 슬롯 점유
- [ ] Pre-creation ceremony UX (5단계 confirmation flow + sample 갤러리)
- [ ] 기술적 결함 무료 재발급 자동 감지 (geometry validator 트리거)

### 8.5 SNS Feed 최소 기능
- [ ] `lib/screens/feed/feed_screen.dart` 를 `FeedController` 기반으로 재작성
- [ ] 영상용 `VideoPostCard` 위젯 (`video_player`) 신규 작성
- [ ] `lib/screens/create_post/create_post_screen.dart` 를 영상 촬영 + 마스크 합성 + 게시 flow 로 재작성
- [ ] `lib/screens/post_detail/post_detail_screen.dart` 댓글·좋아요 — `FeedRepository` 연동
- [ ] `lib/screens/profile/profile_screen.dart` — 활성 정체성의 영상 목록 + 슬롯 전환 UI
- [ ] 모더레이션 hook — Hive/Sightengine API 자동 검사 (게시 직전 또는 비동기)

---

## 9. Closed Beta — 50명 invite-only launch

- [ ] Invite code 시스템 (UUID 발급 + 사용 1회 enforce)
- [ ] 1개 학교 익명 커뮤니티 (에브리타임 등) 모집 채널 준비
- [ ] §7 에서 결정된 배포 채널로 closed beta 빌드 배포
- [ ] 24/7 모더레이션 운영 — 자체 룰 + Hive/Sightengine + 24시간 takedown SLA
- [ ] 신고 채널 + 작성자 식별 가능성 유지
- [ ] launch 안정성 모니터링 — §7 에서 결정된 크래시 리포팅 + 처리 시간 분위수 dashboard

---

## 10. KPI 측정 + 정부지원사업 신청

- [ ] 텔레메트리 적재 — D7 retention, 1인당 영상, NPS, archetype 분포, 부계정 conversion rate, mask uniqueness collision rate
- [ ] D7 retention ≥ 30% 측정 (closed beta launch + 7일)
- [ ] D30 retention 은 **M3~M5 maintenance mode** 동안 측정 (사업계획서 6.4)
- [ ] 1인당 게시 영상 ≥ 3개 측정
- [ ] 정부지원사업 신청서 작성 (예비창업패키지 / 청년창업사관학교 / 초기창업패키지 — 다중 신청)

---

## 결정 로그 (의사결정 시 여기에 기록)

> Format: `YYYY-MM-DD — 결정 항목 — 선택값 — 근거`

- 2026-05-04 — Backend — **Supabase (Auth/Postgres) + Cloudflare R2 (자산)** — 사업계획서 명시안과 일치. R2 egress 무료로 영상 SNS 확장 시 비용 hedge. Postgres RLS로 부계정 슬롯 권한 표현 깔끔. Firebase 의존성은 점진 제거 (§1.4 / §8.2).

---

## 다음 세션 시작 가이드 (이 파일을 처음 읽는 에이전트용)

1. `MaskOn_사업계획서.docx` 의 Phase 0 (1.2절, 6.4절, 12.1절) 부터 읽는다.
2. `package/maskon_core/lib/maskon_core.dart` (barrel) → 각 모듈의 모델·인터페이스 한 번 훑는다.
3. 이 파일 (`todolist.md`) 의 위에서부터 첫 번째 unchecked 항목을 잡는다.
4. 작업 전 영향 범위가 큰 항목 (특히 §0 의사결정) 은 **사용자 확인 필수**.
5. 코드는 항상 `package/maskon_core/` 안에. 외부(`lib/`, `android/app/`) 는 신규 모듈 연동 / 권한 / DI 와이어링 목적으로만 수정.
6. 완료 시 해당 라인을 **삭제** (사용자 지시).

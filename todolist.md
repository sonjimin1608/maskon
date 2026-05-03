# MaskOn MVP 작업계획 (Phase 0 Closed Beta 까지)

> 이 파일은 다음 세션에서 **이 파일만 보고** 작업을 재개할 수 있게 작성된 단일 진입점이다.
> 완료한 항목은 체크박스를 `[x]`로 표시한 뒤 **줄을 삭제**한다 (사용자 지시).
>
> - 사업 컨텍스트: `MaskOn_사업계획서.docx` (Phase 0 Bootstrap, ₩1,000만, closed beta 50명)
> - 도메인 코어: `package/maskon_core/` (단일 path 패키지, 4 모듈)
> - 외부 import 진입점: `package:maskon_core/maskon_core.dart` (barrel)
> - 절대 규칙: 신규 비즈니스 로직은 **반드시** `package/maskon_core/` 안에서 생성. 외부 파일을 패키지로 이동 금지. 외부 파일은 신규 모듈 연동을 위한 **수정**만 허용.

---

## 0. 시작 전 의사결정 (코드 작성 전 사용자 확인 필수)

- [ ] **Backend 선택**: 사업계획서는 Supabase + Cloudflare R2 명시. 현재 코드는 Firebase Auth/Firestore/Storage 셋업됨. 둘 중 하나로 통일하거나 hybrid (Auth는 Firebase, 자산은 R2) 결정.
  - 결정 시 영향: `IdentityRepository` / `FeedRepository` / `MaskAssetUploader` 의 구현 클래스가 결정됨
- [ ] **Archetype 50종 카탈로그 출처**: 사람화 30 + 의인화 동물 20. (a) 자체 큐레이션, (b) 디자이너 컨설팅 ₩50만 결과물, (c) AI 자동 생성 후 review.
  - `ArchetypeLibrary.phase0` 의 entries 채우기 전 결정 필요.
- [ ] **마스크 생성 비동기 큐**: 5~10분 대기를 클라이언트가 polling 할지, 서버 push (FCM)를 받을지.
- [ ] **PG 결제 사업자**: TossPayments / PortOne (구 iamport) / KG이니시스 중 택일. 학생창업팀 가입 절차 / 정산 단가 비교 후 결정.
- [ ] **휴대폰 SMS 본인인증 위탁사**: NICE 평가정보 vs SCI평가정보. 최소 약정·단가 비교.

> 위 항목은 결정되는 즉시 본 파일 하단의 `결정 로그`에 기록한다.

---

## 1. Pre-Spike 인프라 셋업 (스파이크 시작 전 1회 작업)

### 1.1 루트 `pubspec.yaml` 의존성 보강
- [ ] `dio: ^5.x` (또는 `http: ^1.x`) — Multi-API HTTP client
- [ ] `freezed_annotation` + `json_annotation` + dev `freezed` / `json_serializable` / `build_runner` — 모델 직렬화
- [ ] `video_player: ^2.x` — 피드 영상 재생
- [ ] `path: ^1.x`, `path_provider` (이미 있음) — 캐시/임시 파일 경로
- [ ] `crypto: ^3.x` — chirality token / 해시
- [ ] `flutter_dotenv: ^5.x` — `.env` 로드 (API key) → `MaskonEnv` 주입
- [ ] (PG 결정 후) `portone_flutter` 또는 `bootpay` 또는 `tosspayments_flutter`

### 1.2 `package/maskon_core/pubspec.yaml` 의존성 보강
- [ ] `dio` (또는 동일 client) — `MaskGenerationApi` 구현용
- [ ] `meta` (이미 있음)
- [ ] `crypto` — embedding hash
- [ ] (선택) `vector_math` — head pose 처리

### 1.3 Android 네이티브 셋업
- [ ] `android/app/build.gradle.kts` 에 dependencies 추가:
  - [ ] `androidx.camera:camera-core / camera-camera2 / camera-lifecycle / camera-video : 1.3.4`
  - [ ] `com.google.mediapipe:tasks-vision: 0.10.x` (FaceLandmarker w/ blendshapes)
  - [ ] `com.google.android.filament:filament-android: 1.51.6`
  - [ ] `com.google.android.filament:gltfio-android: 1.51.6`
  - [ ] `com.google.android.filament:filament-utils-android: 1.51.6`
  - [ ] `com.microsoft.onnxruntime:onnxruntime-android: 1.21.1` (또는 QNN EP variant)
- [ ] `android/app/src/main/AndroidManifest.xml` 권한 추가:
  - [ ] `android.permission.CAMERA`
  - [ ] `android.permission.RECORD_AUDIO`
  - [ ] `android.permission.INTERNET`
  - [ ] `<uses-feature android:name="android.hardware.camera" android:required="true"/>`
- [ ] `android/app/src/main/assets/mediapipe/face_landmarker.task` 모델 파일 추가 (FaceLandmarker w/ blendshapes 활성)
- [ ] `MainActivity.kt` 를 `FlutterFragmentActivity` 로 승격 (CameraX lifecycle 호환) + `configureFlutterEngine` 에 `MaskonChannels` 핸들러 등록

### 1.4 maskon_core 와 외부 UI 연결 (DI 와이어링)
- [ ] `lib/app.dart` 의 `MultiProvider` 에 추가:
  - [ ] `IdentityController` (생성 시 `IdentityRepository` 구현체 주입)
  - [ ] `FeedController` (생성 시 `FeedRepository` 구현체 주입)
  - [ ] `MaskGenerationPipeline` 싱글톤 (Provider 또는 별도 service locator)
- [ ] 기존 `lib/providers/feed_provider.dart` (이미지 인스타 클론) 사용처를 `FeedController` 로 점진적 교체:
  - [ ] `lib/screens/main/main_screen.dart`
  - [ ] `lib/screens/feed/feed_screen.dart`
  - [ ] `lib/widgets/post_card.dart` (영상용으로 재작성 또는 신규 `VideoPostCard`)
  - [ ] `lib/screens/post_detail/post_detail_screen.dart`
- [ ] 교체 완료 후 `lib/providers/feed_provider.dart` + `lib/models/post_model.dart` + `lib/services/database_service.dart` (이미지 게시용) 삭제 가능 여부 검토

### 1.5 `.env` / 환경 변수 인프라
- [ ] 루트에 `.env.example` 작성: `NANO_BANANA_API_KEY`, `GPT_IMAGE_API_KEY`, `SEEDREAM_API_KEY`, `HUNYUAN3D_ENDPOINT`, `EMBEDDING_ENDPOINT`, `MASK_ASSET_CDN_BASE_URL`
- [ ] `.gitignore` 에 `.env` 추가 확인
- [ ] `lib/main.dart` 부트스트랩에서 dotenv 로드 → `MaskonEnv` 인스턴스 생성 → DI 주입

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
- [ ] `MainActivity.kt` 또는 별도 `FilamentPlugin.kt` 에 PlatformView 등록 (`SurfaceView` 기반 Filament Engine)
- [ ] `MethodChannelFilamentBridge` Kotlin 측 구현:
  - [ ] `loadMaskFromGlb` — gltfio 로 GLB 로드
  - [ ] `dispatch(loadMask | applyHeadPose | applyBlendshapes | setLighting | flushFrame)` 핸들러
  - [ ] `reset` — Engine 정리
- [ ] 사용자 GLB 1개 (사람화 1종) 로 Filament 렌더 → polygon count, GLB 로딩 시간, fps 측정
- [ ] 5 archetype Hunyuan3D 출력 quality 정량 검증 (사람 reviewer 1회)
- [ ] 검증 기준: flagship Snapdragon 8 Gen 2/3 에서 30fps 미리보기 도달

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
- [ ] `MaskAssetUploader` 실제 구현 — Cloudflare R2 (또는 결정된 backend) 업로드, GLB + manifest path 반환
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
- [ ] Cloudflare R2 (또는 결정된 backend) 업로드

### 6.5 디바이스 측정
- [ ] flagship Galaxy S24, Pixel 8, 미드레인지 1대 — 처리 시간 / thermal / OOM 정량 비교
- [ ] 미드레인지 graceful degradation: polygon 5만 → 3만, blendshape 52 → 12

---

## 7. Alpha 테스트 (친구 5~10명)

- [ ] Firebase Crashlytics 활성화 (또는 Sentry)
- [ ] 알파 빌드 배포: Firebase App Distribution **또는** Google Play Internal testing track
- [ ] 텔레메트리 — 영상 게시 카운트, archetype 분포, mask uniqueness collision rate, 처리 시간 분포
- [ ] 인터뷰 가이드 작성 (첫 인상, VTuber quality 도달 여부, "내 부캐 같은 느낌", 영상 게시 의향)
- [ ] 알파 결과 인터뷰 (W7~W8 스타일) → quality 약점 3가지 선정

---

## 8. Iteration — SNS feed 최소 + 본인인증 + 부계정 결제

### 8.1 Backend schema (선택된 backend 에 따라)
- [ ] `users` / `mask_identities` / `video_posts` / `comments` / `sub_account_purchases` 컬렉션·테이블 정의
- [ ] 보안 규칙 (Firestore rules **또는** Supabase RLS)
- [ ] R2 (또는 Storage) 버킷 + 서명 URL flow

### 8.2 Repository 구현
- [ ] `IdentityRepository` 구현 클래스 (`FirestoreIdentityRepository` / `SupabaseIdentityRepository`)
- [ ] `FeedRepository` 구현 클래스
- [ ] `IdentityController` / `FeedController` Provider 와이어링 검증

### 8.3 본인인증 (NICE/SCI SMS 위탁)
- [ ] 위탁 계약 + 키 발급
- [ ] `package/maskon_core/lib/src/identity/` 안에 `phone_verification_gateway.dart` 인터페이스 + 실제 구현 추가
- [ ] 가입 flow 에 SMS 인증 단계 삽입 (현재 회원가입 화면 수정 — 외부 파일 수정 허용 범위)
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
- [ ] Google Play Internal testing 또는 Firebase App Distribution 으로 배포
- [ ] 24/7 모더레이션 운영 — 자체 룰 + Hive/Sightengine + 24시간 takedown SLA
- [ ] 신고 채널 + 작성자 식별 가능성 유지
- [ ] launch 안정성 모니터링 — Crashlytics + 처리 시간 분위수 dashboard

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

- (비어 있음)

---

## 다음 세션 시작 가이드 (이 파일을 처음 읽는 에이전트용)

1. `MaskOn_사업계획서.docx` 의 Phase 0 (1.2절, 6.4절, 12.1절) 부터 읽는다.
2. `package/maskon_core/lib/maskon_core.dart` (barrel) → 각 모듈의 모델·인터페이스 한 번 훑는다.
3. 이 파일 (`todolist.md`) 의 위에서부터 첫 번째 unchecked 항목을 잡는다.
4. 작업 전 영향 범위가 큰 항목 (특히 §0 의사결정) 은 **사용자 확인 필수**.
5. 코드는 항상 `package/maskon_core/` 안에. 외부(`lib/`, `android/app/`) 는 신규 모듈 연동 / 권한 / DI 와이어링 목적으로만 수정.
6. 완료 시 해당 라인을 **삭제** (사용자 지시).

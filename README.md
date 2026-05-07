# MaskOn

## Native Runtime Boundary

`package/maskon_core/android/` owns the native mask runtime: CameraX,
MediaPipe, Filament, Android PlatformViews, plugin channel registration, and
mask assets. The root app should stay a UI shell for routes, permission UX,
manifest/app policy, Firebase/SNS code, and the `MainActivity` entrypoint.

Phase 0 (Bootstrap, closed beta 50명) 단계의 마스크 기반 익명 SNS Flutter 앱.

- 사업 컨텍스트: `MaskOn_사업계획서.docx`
- 작업 진행 단일 진입점: [`todolist.md`](todolist.md)
- 도메인 코어: `package/maskon_core/` (4 모듈 — mask pipeline / identity / feed / native bridges)
- Backend: Supabase (Auth/Postgres) + Cloudflare R2 (자산). Firebase 의존은 §1.4 / §8.2 마이그레이션 시점에 점진 제거.

> ⚠️ 현재 상태 (2026-05-04): Spike §2.2 (Filament GLB 렌더링 prototype) 실기 검증 진행 중. 회원가입/로그인 화면 버그로 인해 `lib/app.dart` 의 `_kSkipAuth = true` 우회 활성화 — 자세한 내용은 `todolist.md` §1.5 참조.

---

## 1. 사전 요구사항

| 항목 | 버전 / 비고 |
|---|---|
| Flutter SDK | `^3.11.4` (pubspec.yaml 의 `environment.sdk`) |
| Dart | Flutter SDK 에 동봉 |
| Android Studio / Android SDK | API 34+ 권장. `adb` 가 PATH 에 등록되어 있어야 함 |
| JDK | Android Gradle Plugin 호환 버전 (JDK 17 권장) |
| (Windows) Developer Mode | **필수** (symlink 권한). `start ms-settings:developers` |
| (macOS) Xcode | iOS 빌드 시 (현 단계 주력은 Android) |

> ⚠️ Phase 0 §2.2 Filament spike 의 핵심 동작은 **Android 실기 (Snapdragon 8 Gen 2/3 권장)** 에서만 신뢰 가능. 에뮬레이터는 OpenGL ES 호환성 문제로 권장하지 않음.

---

## 2. 셋업 절차 (Fresh Clone → 실행)

### 2.1 저장소 클론
```powershell
git clone https://github.com/sonjimin1608/maskon.git
cd maskon
```

### 2.2 `.env` 파일 생성 (필수)
`.env` 는 Flutter asset 으로 등록되어 있어 미존재 시 빌드가 즉시 실패한다.

```powershell
Copy-Item .env.example .env
```

키 값은 본인이 사용하려는 모듈 범위에 한해 채우면 된다 (Phase 0 셋업 시점 전부 비워둬도 §2.2 Filament spike 는 동작):

| 키 | 사용 시점 | 미입력 시 영향 |
|---|---|---|
| `SUPABASE_URL` / `SUPABASE_ANON_KEY` | §8.x 진입 후 | 백엔드 호출 실패 (현재 단계 영향 X) |
| `MASK_ASSET_CDN_BASE_URL` | §3.3 / §6.4 | 자산 다운로드/업로드 영향 |
| `NANO_BANANA_API_KEY` / `GPT_IMAGE_API_KEY` / `SEEDREAM_API_KEY` | §2.1 Multi-API spike | 마스크 생성 spike 영향 |
| `HUNYUAN3D_ENDPOINT` / `EMBEDDING_ENDPOINT` | §3.x | Stage 2~4 영향 |

### 2.3 Flutter 의존성 설치
```powershell
flutter pub get
```

> `FormatException: advisoriesUpdated must be a String` 경고는 pub.dev advisory 응답 호환성 이슈 — **비블로킹**. 의존성 설치는 정상 완료되니 무시 OK.

### 2.4 Windows 머신 한정 — Developer Mode 활성화
Flutter 가 plugin symlink 를 만들기 위해 필요. 한 번만 ON 시키면 됨.

```powershell
start ms-settings:developers
```

> 미활성 시 빌드 에러: `Building with plugins requires symlink support`.

### 2.5 Android native assets 배치
native mask runtime asset 은 `package/maskon_core/android/src/main/assets/` 소유다. 바이너리 자산은 `.gitignore` 처리되어 있어 클론에 포함되지 않는다.

Try-on 기본 화면에는 아래 파일들이 필요하다.

```
package/maskon_core/android/src/main/assets/mask_tryon/
  ├── canonical_unlit.filamat
  ├── pink_hair/
  │   ├── mask.glb
  │   ├── mask.indices.bin
  │   ├── mask.uvs.bin
  │   ├── mask.parent_map.bin
  │   └── mask.face.jpg
  └── red_hair/
      ├── mask.glb
      ├── mask.indices.bin
      ├── mask.uvs.bin
      ├── mask.parent_map.bin
      └── mask.face.jpg
```

Filament debug sample 화면에는 아래 GLB 가 필요하다.

```
package/maskon_core/android/src/main/assets/sample_masks/
  ├── pink_hair.glb
  └── red_hair.glb
```

테스트용으로 임의 GLB 두 개를 위 경로에 두면 `FilamentTestScreen` 이 로드 가능 (debug 빌드 한정 진입 — `MainScreen` FAB).

### 2.6 MediaPipe 모델 다운로드
Try-on 카메라 분석은 `package/maskon_core/android/src/main/assets/mediapipe/face_landmarker.task` 를 필요로 한다. 자세한 내용은 `package/maskon_core/android/src/main/assets/mediapipe/README.md` 참조.

### 2.7 Android 실기 연결
- USB 디버깅 ON
- `adb devices` 로 디바이스가 보이는지 확인

### 2.8 빌드 + 실행
```powershell
flutter run                              # debug, 연결된 단말 또는 -d 로 지정
flutter build apk --debug                # 의존성 resolve smoke test
flutter build apk --release              # release APK
```

---

## 3. 자주 발생하는 빌드 에러 → 원인

| 에러 메시지 | 원인 | 해결 |
|---|---|---|
| `No file or variants found for asset: .env` | `.env` 미생성 | §2.2 |
| `Building with plugins requires symlink support` | Windows Developer Mode OFF | §2.4 |
| Filament 화면 검정 + `EGL_BAD_NATIVE_WINDOW` | 에뮬레이터 사용 | 실기 사용 (§2.7) |
| `NO_RENDERER` 채널 에러 | Filament PlatformView 미마운트 상태에서 method 호출 | `FilamentTestScreen` 진입 후 호출 |
| `Unresolved reference 'entityCount'` (Kotlin) | gltfio API 시그니처 차이 | 이미 fix 됨 — `entities.size` 사용 |

---

## 4. 프로젝트 구조 (관심 파일만)

```
maskon/
├── lib/
│   ├── main.dart                       # entry — Supabase + Firebase 초기화 + dotenv
│   ├── app.dart                        # MaterialApp + Provider 와이어링 (_kSkipAuth 우회 위치)
│   ├── providers/                      # Firebase 기반 Auth/Feed (§8.x 까지 잔존)
│   ├── screens/
│   │   ├── auth/                       # 로그인/스플래시 (현재 우회 중)
│   │   ├── main/                       # MainScreen debug FAB
│   │   ├── camera/mask_try_on_screen.dart     # permission/UI shell
│   │   └── debug/filament_test_screen.dart    # §2.2 spike UI shell
│   └── ...
├── package/maskon_core/                # 도메인 코어 path 패키지 (단일)
│   ├── lib/
│   │   ├── maskon_core.dart            # barrel — 외부 import 진입점
│   │   └── src/
│   │       ├── mask_pipeline/          # 4-Stage 마스크 생성
│   │       ├── identity/               # 정체성 / 슬롯 / 결제
│   │       ├── feed/                   # 영상 SNS feed
│   │       └── native_bridge/          # public Dart bridge/API
│   └── android/src/main/
│       ├── kotlin/com/maskon/maskon_core/      # plugin + CameraX/MediaPipe/Filament runtime
│       └── assets/                     # mediapipe / mask_tryon / sample_masks
├── android/app/src/main/
│   ├── AndroidManifest.xml             # app permissions / launcher policy
│   └── kotlin/com/maskon/maskon/MainActivity.kt
├── .env.example                        # 환경 변수 템플릿
├── todolist.md                         # 작업 단일 진입점
└── README.md
```

> **절대 규칙**: 신규 비즈니스 로직은 **반드시** `package/maskon_core/` 안에서 생성. 외부 파일 (`lib/`, `android/app/`) 은 신규 모듈 연동 / 권한 / DI 와이어링 목적으로만 수정.

---

## 5. 다음 작업 진입

`todolist.md` 위에서부터 첫 번째 unchecked 항목을 잡는다. 현재는 **§2.2 Filament prototype** 마무리 (FPS / polygon count 측정 + GLB 최적화) 가 다음 즉시 진입 작업.

상세 셋업 가이드와 결정 로그는 `todolist.md` 참조.

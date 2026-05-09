#!/usr/bin/env python3
"""
Bake an arbitrary-topology mask GLB into the per-account asset bundle:
  * <output>.glb        — Track A 용 (468 verts canonical 토폴로지 + baked texture)
  * <output>.face.jpg   — Track B 용 (inswapper 의 source_face — 정면 렌더 그대로)

입력 GLB 의 정면 외관을 MediaPipe FaceMesh 의 468-vertex 캐노니컬 토폴로지로
재구축한 새 GLB 와, 같은 정면 렌더 이미지를 source_face 사진으로 동시 산출.
서버 마스크 생성 API 의 reference 구현 — 서버는 이 한 번의 베이크로 사용자
계정에 귀속될 자산 묶음 (mask.glb, source_face.jpg, meta.json) 을 만든다.

결과 GLB 는 다음을 만족:
  * 468 verts (MediaPipe FACEMESH 와 동일 인덱스 순서)
  * Delaunay 삼각화 (정면 2D 좌표 기반, 결정적)
  * UV = MediaPipe landmark 의 정규화 (x, 1-y)
  * Texture = 입력 GLB 의 정면 렌더 이미지 (source_face.jpg 와 동일 이미지)

이 자산은 런타임에서 매 프레임 MediaPipe 가 추출하는 468 landmark 를 직접
vertex buffer 에 write 하여 사용자 얼굴 윤곽에 fit 시키는 face-mesh
deformation 렌더링의 입력으로 사용된다 (Stage 9-bis).

사용법:
    python scripts/bake_canonical_mask.py \\
        --input  assets/models/black_male_mask.glb \\
        --output assets/models/canonical_sample.glb

의존성: scripts/requirements.txt 참조.

알려진 마찰점:
    * pyrender 는 OpenGL 컨텍스트 필요. Windows 데스크탑에선 보통 동작.
      헤드리스 환경(서버)이면 PYOPENGL_PLATFORM=osmesa 로 OSMesa 백엔드 강제.
    * Python 3.14 + PyOpenGL 3.1.0 (pyrender 가 hard-pin) 은 ctypes 호환 문제로
      glGenTextures 등에서 깨짐. 이 경우 GLB 입력 대신 사전 렌더된 PNG/JPG 를
      --input 으로 넘겨 pyrender 단계를 우회 (workflow: GLB → 외부 뷰어로 정면
      스크린샷 → 이 스크립트). 추천 외부 뷰어: gltf-viewer.donmccurdy.com (웹) /
      Microsoft 3D Viewer / Blender.
    * MediaPipe FaceMesh 가 렌더 결과에서 얼굴을 못 잡으면 입력 GLB 의
      정면 정렬/조명을 의심. --debug-render 옵션으로 렌더 결과 PNG 저장 후 확인.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image


# 결과 GLB 의 vertex 개수 (MediaPipe FaceMesh 표준).
# refine_landmarks=True 면 478 (iris 10개 추가) 이지만 런타임 일관성을 위해 468 로 고정.
CANONICAL_VERT_COUNT = 468

# 머리 폭이 metric 기준 약 16cm 정도가 되도록 vertex 좌표 스케일.
# 런타임에선 사용자 landmark 로 덮어쓰여 의미가 사라지지만, GLB 뷰어에서 열어
# 디버깅할 때 합리적인 크기로 보이게 하기 위함.
HEAD_WIDTH_METERS = 0.16


def make_glb_unlit(glb_path: Path) -> None:
    """trimesh export GLB 의 모든 머티리얼에 KHR_materials_unlit 익스텐션 주입.

    배경: trimesh 의 GLB export 는 표준 PBR 머티리얼만 만들어서 Filament gltfio
    에서 PBR 셰이딩이 적용됨. 우리 텍스처는 이미 GLB 정면 렌더 (PBR lighting baked
    in) 라서 unlit 으로 바꿔야 정확. PBR 모드에선 IBL/normal/tangent 등 lighting
    종속성이 많고 빠지면 메시가 검정색으로만 보임 → unlit 이 가장 안정.
    """
    import json
    import struct

    data = glb_path.read_bytes()

    if data[0:4] != b"glTF":
        raise RuntimeError(f"Not a GLB file: {glb_path}")
    version = struct.unpack("<I", data[4:8])[0]

    json_chunk_len = struct.unpack("<I", data[12:16])[0]
    json_chunk_type = data[16:20]
    if json_chunk_type != b"JSON":
        raise RuntimeError(f"Expected JSON chunk, got {json_chunk_type!r}")
    json_text = data[20:20 + json_chunk_len].decode("utf-8").rstrip("\x00").rstrip()
    gltf = json.loads(json_text)

    materials = gltf.get("materials")
    if not materials:
        # trimesh 가 머티리얼을 만들지 않은 경우 — 텍스처도 없을 가능성. 스킵.
        print("      [warn] GLB 에 materials 가 없어 unlit 주입 스킵")
        return
    for mat in materials:
        ext = mat.setdefault("extensions", {})
        ext["KHR_materials_unlit"] = {}
        # alphaMode/doubleSided 명시 — 이전 unlit 시도가 invisible 였던 원인이
        # alphaMode 누락(BLEND 디폴트)일 수 있어서. doubleSided 도 culling 회피.
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = True

    extensions_used = gltf.setdefault("extensionsUsed", [])
    if "KHR_materials_unlit" not in extensions_used:
        extensions_used.append("KHR_materials_unlit")

    # Re-serialize, pad to 4-byte alignment with spaces (GLB JSON chunk requirement).
    new_json = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    pad = (4 - (len(new_json) % 4)) % 4
    new_json += b" " * pad

    bin_offset = 20 + json_chunk_len
    bin_chunk = data[bin_offset:]   # 4-byte length + 4-byte type + payload (그대로 보존)

    new_json_chunk = struct.pack("<I", len(new_json)) + json_chunk_type + new_json
    new_total = 12 + len(new_json_chunk) + len(bin_chunk)
    new_header = b"glTF" + struct.pack("<I", version) + struct.pack("<I", new_total)

    glb_path.write_bytes(new_header + new_json_chunk + bin_chunk)


def render_glb_frontal(
    glb_path: Path,
    out_w: int,
    out_h: int,
    front_axis: str = "+Z",
) -> np.ndarray:
    """Load GLB and render a frontal view. Returns RGB uint8 image (h, w, 3)."""
    import pyrender
    import trimesh

    src = trimesh.load(str(glb_path))

    scene = pyrender.Scene(
        bg_color=[0.0, 0.0, 0.0, 0.0],
        ambient_light=[0.6, 0.6, 0.6],
    )

    # GLB 는 단일 Trimesh 또는 Scene 으로 로드된다 — 양쪽 모두 처리.
    if isinstance(src, trimesh.Scene):
        geoms = list(src.geometry.values())
    else:
        geoms = [src]

    for geom in geoms:
        mesh = pyrender.Mesh.from_trimesh(geom, smooth=False)
        scene.add(mesh)

    # 씬 bounding box 로 카메라 거리 자동 결정.
    all_bounds = np.array([g.bounds for g in geoms])  # (n, 2, 3)
    bmin = all_bounds[:, 0, :].min(axis=0)
    bmax = all_bounds[:, 1, :].max(axis=0)
    center = (bmin + bmax) * 0.5
    extents = bmax - bmin
    diag = float(np.linalg.norm(extents))

    # +Z 방향으로 빠져 정면 응시. yfov 30° 기준 머리가 프레임 ~70% 차지하도록.
    yfov_deg = 30.0
    yfov = np.deg2rad(yfov_deg)
    distance = (diag * 0.7) / np.tan(yfov / 2.0)

    front_vec, up_vec = front_axis_vectors(front_axis)
    eye = center + front_vec * distance
    camera_pose = look_at_camera_pose(eye, center, up_vec)

    cam = pyrender.PerspectiveCamera(
        yfov=yfov,
        aspectRatio=out_w / out_h,
        znear=max(distance * 0.01, 0.001),
        zfar=distance * 10.0,
    )
    scene.add(cam, pose=camera_pose)

    # Key + fill light. PBR 머티리얼이 평평하게 보이지 않도록.
    key_light = pyrender.DirectionalLight(color=[1.0, 1.0, 1.0], intensity=4.0)
    key_pose = look_at_camera_pose(
        eye + np.array([0.0, diag * 0.5, 0.0], dtype=np.float32),
        center,
        up_vec,
    )
    scene.add(key_light, pose=key_pose)

    fill_light = pyrender.DirectionalLight(color=[1.0, 1.0, 1.0], intensity=2.0)
    fill_pose = look_at_camera_pose(
        eye - front_vec * (diag * 0.1) - np.array([0.0, diag * 0.2, 0.0], dtype=np.float32),
        center,
        up_vec,
    )
    scene.add(fill_light, pose=fill_pose)

    renderer = pyrender.OffscreenRenderer(out_w, out_h)
    try:
        color, _depth = renderer.render(scene)
    finally:
        renderer.delete()

    return color  # (h, w, 3) uint8 RGB


def front_axis_vectors(front_axis: str) -> tuple[np.ndarray, np.ndarray]:
    """Return camera direction and stable up vector for a model-local front axis."""
    axis = front_axis.strip().upper()
    mapping = {
        "+X": np.array([1.0, 0.0, 0.0], dtype=np.float32),
        "-X": np.array([-1.0, 0.0, 0.0], dtype=np.float32),
        "+Y": np.array([0.0, 1.0, 0.0], dtype=np.float32),
        "-Y": np.array([0.0, -1.0, 0.0], dtype=np.float32),
        "+Z": np.array([0.0, 0.0, 1.0], dtype=np.float32),
        "-Z": np.array([0.0, 0.0, -1.0], dtype=np.float32),
    }
    if axis not in mapping:
        raise ValueError(f"unsupported front axis: {front_axis}")
    front = mapping[axis]
    up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    if abs(float(np.dot(front, up))) > 0.95:
        up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    return front, up


def look_at_camera_pose(
    eye: np.ndarray,
    target: np.ndarray,
    up_hint: np.ndarray,
) -> np.ndarray:
    forward = target - eye
    forward_norm = np.linalg.norm(forward)
    if forward_norm <= 1e-8:
        raise ValueError("camera eye and target are identical")
    forward = forward / forward_norm
    right = np.cross(forward, up_hint)
    right_norm = np.linalg.norm(right)
    if right_norm <= 1e-8:
        raise ValueError("camera up vector is parallel to view direction")
    right = right / right_norm
    up = np.cross(right, forward)
    pose = np.eye(4, dtype=np.float32)
    pose[:3, 0] = right
    pose[:3, 1] = up
    pose[:3, 2] = -forward
    pose[:3, 3] = eye
    return pose


def detect_landmarks(image_rgb: np.ndarray, landmarker_model_path: Path) -> np.ndarray:
    """Run MediaPipe Tasks FaceLandmarker on RGB image. Returns (468, 3) of (x_norm, y_norm, z_rel).

    Tasks API 의 face_landmarker.task 모델은 478 landmarks 반환 (468 face mesh + 10 iris).
    canonical 토폴로지는 첫 468 — iris 는 별도 anchors 라 무시.

    Tasks API 채택 사유:
      * Mediapipe 0.10.18+ 에서 legacy `solutions.face_mesh` 가 모듈 attribute 로 노출되지 않는
        이슈 회피 (`AttributeError: module 'mediapipe' has no attribute 'solutions'`)
      * 안드로이드 런타임의 `FaceAnalyzer.kt` 와 동일 API 군 사용 — 일관성
      * 미래의 모델 교체/업그레이드 시 .task 파일만 갈아끼우면 됨
    """
    import tempfile
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    if not landmarker_model_path.is_file():
        raise FileNotFoundError(
            f"face_landmarker.task 모델 없음: {landmarker_model_path}\n"
            f"--landmarker-model 로 다른 경로를 지정하거나, 해당 경로에 모델 파일을 두세요."
        )

    base_options = mp_python.BaseOptions(model_asset_path=str(landmarker_model_path))
    options = vision.FaceLandmarkerOptions(
        base_options=base_options,
        output_face_blendshapes=False,
        output_facial_transformation_matrixes=False,
        num_faces=1,
        running_mode=vision.RunningMode.IMAGE,
    )

    # mp.Image(data=numpy_array) 는 Windows + mediapipe 0.10.x 빌드 일부에서
    # numpy 버퍼 직접 접근 시 access violation 발생. file-based API 로 우회.
    # PNG 디스크 IO 1회 추가되지만 베이크는 일회성이라 영향 무시 가능.
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    tmp_path = Path(tmp.name)
    try:
        Image.fromarray(image_rgb).save(tmp_path)
        with vision.FaceLandmarker.create_from_options(options) as landmarker:
            mp_image = mp.Image.create_from_file(str(tmp_path))
            result = landmarker.detect(mp_image)
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass

    if not result.face_landmarks:
        raise RuntimeError(
            "MediaPipe 가 렌더된 이미지에서 얼굴을 검출하지 못함. "
            "--debug-render 옵션으로 PNG 확인 권장. 입력 GLB 가 정면 정렬/적정 조명인지 점검."
        )

    face_lms = result.face_landmarks[0]
    if len(face_lms) < CANONICAL_VERT_COUNT:
        raise RuntimeError(
            f"FaceMesh landmark 개수 부족: {len(face_lms)} < {CANONICAL_VERT_COUNT}"
        )

    return np.array(
        [[lm.x, lm.y, lm.z] for lm in face_lms[:CANONICAL_VERT_COUNT]],
        dtype=np.float32,
    )


def build_canonical_mesh(image: np.ndarray, landmarks: np.ndarray):
    """Build trimesh.Trimesh with 468 verts / Delaunay triangulation / baked texture.

    Returns (mesh, parents) where:
        * mesh: trimesh.Trimesh with subdivided geometry (base 468 + midpoint verts)
        * parents: np.ndarray (n_new_verts, 2) — 각 새 vertex 의 두 부모 인덱스 (uint32).
                   런타임에서 base verts position 으로부터 새 verts 를 계산하기 위한 sidecar.
    """
    import trimesh
    from scipy.spatial import Delaunay

    h, w = image.shape[:2]

    # Vertex positions: 정규화 좌표(0~1) 를 metric 으로 매핑.
    # x: 화면 좌→우, y: 화면 위→아래(OpenGL 은 위가 +Y 라 부호 반전), z: 깊이.
    cx = (landmarks[:, 0] - 0.5) * HEAD_WIDTH_METERS
    cy = -(landmarks[:, 1] - 0.5) * HEAD_WIDTH_METERS
    cz = -landmarks[:, 2] * HEAD_WIDTH_METERS  # MediaPipe z 는 카메라 향 양수 → -Z 로 변환
    verts = np.stack([cx, cy, cz], axis=1).astype(np.float32)

    # UV: normalized landmark (x, 1-y) — 텍스처 원점이 좌하단(GL 표준).
    uv = np.stack([landmarks[:, 0], 1.0 - landmarks[:, 1]], axis=1).astype(np.float32)

    # Delaunay triangulation in 2D 이미지 픽셀 좌표.
    # 정면 평면이라 2D 가 곧 캐노니컬 토폴로지에 근사. (true MediaPipe canonical
    # triangulation 과는 약간 다를 수 있지만 결정적이고 일관됨.)
    px = landmarks[:, 0] * w
    py = landmarks[:, 1] * h
    tri = Delaunay(np.stack([px, py], axis=1))

    # Winding order 보정:
    # scipy.Delaunay 는 입력 2D 좌표계에서 CCW 순서로 simplex 반환. 입력은 image
    # space (y-down). 우리 3D 정점은 y-up 으로 부호 반전 (cy = -(y_norm - 0.5))
    # 했으므로 같은 인덱스 순서가 3D 에서는 CW (back-facing) 가 됨 → glTF 의
    # 기본 front-face 인 CCW 와 어긋나 정면에서 culling 으로 안 보이고, 뒷면만
    # 보이는 증상. 인덱스 순서를 뒤집어 3D 공간에서 CCW 로 맞춤.
    faces = tri.simplices[:, ::-1].astype(np.int64)

    # 1차 midpoint subdivision — 각 edge 의 중점에 새 vertex 를 만들어 1 tri → 4 sub-tris.
    # MediaPipe canonical face mesh 는 평탄한 영역(이마/뺨)에서 큰 삼각형이 만들어져
    # 인접 삼각형의 affine warp 사이에서 piecewise-linear 이음새가 시각적 "네모 블록"
    # 으로 보임. 4x density 로 시각적 부드러움 ↑. 새 vertex 의 position 은 베이크 시점엔
    # 부모 평균 (정적), 런타임에선 MediaPipe landmark 의 부모 두 개의 평균으로 재계산.
    sub_verts, sub_faces, sub_uv, parents = subdivide_midpoint(verts, faces, uv)

    # PIL Image 텍스처. trimesh.visual.TextureVisuals 가 GLB export 시
    # PNG 임베드된 baseColorTexture 로 변환됨.
    tex_pil = Image.fromarray(image)
    visuals = trimesh.visual.texture.TextureVisuals(uv=sub_uv, image=tex_pil)

    mesh = trimesh.Trimesh(
        vertices=sub_verts,
        faces=sub_faces,
        visual=visuals,
        process=False,  # 자동 머지/리오더 끔 — vertex 인덱스 보존이 핵심
    )
    return mesh, parents


def subdivide_midpoint(
    verts: np.ndarray,
    faces: np.ndarray,
    uv: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """1차 midpoint subdivision. base verts 는 인덱스 0..N-1 그대로 보존.

    각 triangle (v0, v1, v2) 마다:
        edge midpoints m01, m12, m20 을 (없으면) 새로 만들고
        4개의 sub-triangle 으로 교체:
            (v0, m01, m20), (m01, v1, m12), (m20, m12, v2), (m01, m12, m20)

    새 vertex 의 position/uv 는 부모 두 vertex 의 평균. 부모 인덱스는
    parents 배열로 반환 — 런타임에서 동일 산술로 새 vertex 의 매 프레임
    위치를 base verts 의 MediaPipe landmark 로부터 계산.

    Returns (new_verts, new_faces, new_uv, parents):
        * new_verts: (n_total, 3) float32 — base verts + midpoints
        * new_faces: (n_tri × 4, 3) int64 — 4x triangles
        * new_uv: (n_total, 2) float32
        * parents: (n_new_verts, 2) uint32 — 각 새 vertex 의 두 부모 vertex 인덱스
    """
    base_count = len(verts)

    # 가변 리스트로 모았다가 마지막에 numpy 변환 (insertion-order 보존 위해).
    out_verts = list(verts)
    out_uv = list(uv)
    parents: list[tuple[int, int]] = []
    out_faces: list[list[int]] = []

    # edge → midpoint vertex index. 같은 edge 가 두 triangle 에서 공유되므로
    # 한 번만 만들어야 watertight 보장.
    edge_to_mid: dict[tuple[int, int], int] = {}

    def get_or_create_midpoint(a: int, b: int) -> int:
        key = (a, b) if a < b else (b, a)
        cached = edge_to_mid.get(key)
        if cached is not None:
            return cached
        idx = len(out_verts)
        out_verts.append((verts[a] + verts[b]) * 0.5)
        out_uv.append((uv[a] + uv[b]) * 0.5)
        parents.append((a, b))
        edge_to_mid[key] = idx
        return idx

    for f in faces:
        v0, v1, v2 = int(f[0]), int(f[1]), int(f[2])
        m01 = get_or_create_midpoint(v0, v1)
        m12 = get_or_create_midpoint(v1, v2)
        m20 = get_or_create_midpoint(v2, v0)
        out_faces.append([v0, m01, m20])
        out_faces.append([m01, v1, m12])
        out_faces.append([m20, m12, v2])
        out_faces.append([m01, m12, m20])

    new_verts = np.asarray(out_verts, dtype=np.float32)
    new_faces = np.asarray(out_faces, dtype=np.int64)
    new_uv = np.asarray(out_uv, dtype=np.float32)
    parents_arr = np.asarray(parents, dtype=np.uint32) if parents else np.zeros((0, 2), dtype=np.uint32)

    print(f"      subdivide: base={base_count} verts → {len(new_verts)} verts ({len(parents)} new), "
          f"{len(faces)} tris → {len(new_faces)} tris (4x)")

    return new_verts, new_faces, new_uv, parents_arr


def load_pre_rendered_image(image_path: Path, target_size: int) -> np.ndarray:
    """Load pre-rendered frontal face image. Returns RGB uint8 (h, w, 3)."""
    img = Image.open(image_path).convert("RGB")
    # 정사각 캔버스 정렬 — 원본이 정사각 아니어도 짧은 변에 맞춰 letterbox.
    # MediaPipe 는 비정사각 입력도 받지만 결과 좌표가 픽셀 비율에 의존하므로
    # 일관성을 위해 정사각으로 맞춤.
    if img.width != img.height:
        side = min(img.width, img.height)
        left = (img.width - side) // 2
        top = (img.height - side) // 2
        img = img.crop((left, top, left + side, top + side))
    if img.width != target_size:
        img = img.resize((target_size, target_size), Image.LANCZOS)
    return np.array(img)


GLB_EXTS = {".glb", ".gltf"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp"}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bake GLB(또는 사전 렌더 이미지) → MediaPipe canonical-topology GLB",
    )
    parser.add_argument(
        "--input", type=Path, required=True,
        help="입력 GLB(.glb/.gltf — pyrender 로 정면 자동 렌더) 또는 사전 렌더 이미지(.png/.jpg/.jpeg/.bmp)",
    )
    parser.add_argument(
        "--output", type=Path, required=True,
        help="출력 GLB 경로 (예: assets/models/canonical_sample.glb)",
    )
    parser.add_argument(
        "--render-size", type=int, default=1024,
        help="정면 렌더/리사이즈 해상도 (정사각). 기본 1024.",
    )
    parser.add_argument(
        "--debug-render", action="store_true",
        help="MediaPipe 입력 이미지를 output 옆에 .debug.png 로 저장 (디버그용)",
    )
    parser.add_argument(
        "--front-axis",
        choices=("+X", "-X", "+Y", "-Y", "+Z", "-Z"),
        default="+Z",
        help="Model-local front direction used for GLB frontal rendering. red_hair Tripo uses +X.",
    )
    parser.add_argument(
        "--landmarker-model", type=Path,
        default=Path("assets/models/face_landmarker.task"),
        help="MediaPipe Tasks FaceLandmarker .task 모델 경로 (기본: assets/models/face_landmarker.task)",
    )
    args = parser.parse_args()

    if not args.input.is_file():
        print(f"[ERROR] 입력 파일 없음: {args.input}", file=sys.stderr)
        return 2

    ext = args.input.suffix.lower()
    if ext not in GLB_EXTS and ext not in IMG_EXTS:
        print(
            f"[ERROR] 지원하지 않는 입력 확장자: {ext}. "
            f"지원: {sorted(GLB_EXTS | IMG_EXTS)}",
            file=sys.stderr,
        )
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)

    if ext in GLB_EXTS:
        print(f"[1/5] Rendering frontal view (pyrender, frontAxis={args.front_axis}): {args.input}")
        image = render_glb_frontal(
            args.input,
            args.render_size,
            args.render_size,
            front_axis=args.front_axis,
        )
    else:
        print(f"[1/5] Loading pre-rendered image: {args.input}")
        image = load_pre_rendered_image(args.input, args.render_size)

    if args.debug_render:
        debug_path = args.output.with_suffix(".debug.png")
        Image.fromarray(image).save(debug_path)
        print(f"      → debug render: {debug_path}")

    print(f"[2/5] Detecting MediaPipe landmarks (Tasks API, model={args.landmarker_model})…")
    lms = detect_landmarks(image, args.landmarker_model)
    print(f"      → {len(lms)} landmarks")

    print("[3/5] Building canonical mesh (Delaunay + subdivision)…")
    mesh, parents = build_canonical_mesh(image, lms)
    print(f"      → {len(mesh.vertices)} verts, {len(mesh.faces)} triangles")

    print(f"[4/7] Exporting canonical GLB: {args.output}")
    mesh.export(str(args.output))
    # Post-process 옵션 (현재 비활성):
    #   * KHR_materials_unlit 주입 — gltfio 의 unlit ubershader 가 우리 setGeometryAt
    #     조합과 호환 X (invisible). 정공으로 .filamat 커스텀 unlit material 사용.
    # make_glb_unlit(args.output)

    # Track B 용 source_face.jpg 동시 출력 — 베이크에 쓴 정면 렌더 그대로.
    # 동일 이미지를 (1) GLB 텍스처, (2) inswapper source 양쪽이 공유.
    source_face_path = args.output.with_suffix(".face.jpg")
    print(f"[5/7] Exporting source_face: {source_face_path}")
    Image.fromarray(image).save(source_face_path, quality=92)

    # 런타임 aux 파일 — Android Kotlin 에서 GLB 를 풀파싱하지 않고 바로 ByteBuffer
    # 로 읽어 Filament VertexBuffer/IndexBuffer 에 주입하기 위한 사이드카.
    # GLB 안의 indices/UVs 와 동일 데이터의 raw binary 사본.
    indices_path = args.output.with_suffix(".indices.bin")
    uvs_path = args.output.with_suffix(".uvs.bin")
    parent_map_path = args.output.with_suffix(".parent_map.bin")
    print(f"[6/7] Exporting runtime aux files…")

    # Indices: uint32 little-endian, 3 per triangle.
    faces_u32 = mesh.faces.astype("<u4", copy=False)
    faces_u32.tofile(str(indices_path))

    # UVs: float32 little-endian, 2 per vertex (u, v).
    # mesh.visual.uv 가 trimesh 가 내부적으로 보존한 UV — 우리가 build 시 넣은 그대로.
    uvs_f32 = mesh.visual.uv.astype("<f4", copy=False)
    uvs_f32.tofile(str(uvs_path))

    # Parent map: uint32 little-endian, 2 per new vertex (parent_a, parent_b).
    # 길이 = (total_verts - base_verts) * 2 * 4 bytes.
    # 런타임에서 base 468 verts 는 MediaPipe landmark 로 직접 갱신, 새 verts 는
    # parent map 으로 부모 두 base vertex 의 평균을 매 프레임 계산.
    parent_map_u32 = parents.astype("<u4", copy=False)
    parent_map_u32.tofile(str(parent_map_path))

    print(f"      → {indices_path} ({faces_u32.size} uint32 = {len(mesh.faces)} triangles)")
    print(f"      → {uvs_path} ({uvs_f32.size} float32 = {len(mesh.visual.uv)} verts × 2)")
    print(f"[7/7] Parent map: {parent_map_path} ({parent_map_u32.size} uint32 = {len(parents)} new verts × 2)")

    print("Done.")
    print(f"  Track A 자산:        {args.output}")
    print(f"  Track A 사이드카:    {indices_path}, {uvs_path}, {parent_map_path}")
    print(f"  Track B 자산:        {source_face_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

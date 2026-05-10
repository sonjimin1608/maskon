#!/usr/bin/env python3
"""Spike D: MediaPipe canonical 478 landmark → 55k mesh vertex 정확 매핑.

목적: anchor placement 가 'Y bbox heuristic 추측' 에서 벗어나 실제 face landmark
위치 기반으로. 각 MediaPipe landmark (입꼬리, 코끝, 이마 등) 가 mesh 위 어느
vertex 에 해당하는지 산출.

알고리즘:
  1. mesh 정면 렌더 (pyrender)
  2. MediaPipe FaceLandmarker → 478 landmark (이미지 NDC 좌표)
  3. 각 landmark 픽셀 위치를 통해 camera 에서 ray cast
  4. mesh 와 첫 intersection 찾기
  5. intersection 의 nearest mesh vertex 가 해당 landmark 의 anchor

출력:
  scripts/spike_d_red_hair_landmark_map.json
  {
    "landmark_to_vertex": [vertex_idx_for_landmark_0, ..., vertex_idx_for_landmark_477],
    "mesh_vertex_count": 55437,
    "image_size": [W, H],
    ...
  }

이후 generate_morph_glb.py 가 이 매핑을 사용해 anatomical anchor 자동 배치.

사용법:
    python scripts/spike_d_landmark_to_mesh.py \\
        --mesh red_hair_plain.glb \\
        --landmarker face_landmarker.task \\
        --output scripts/spike_d_red_hair_landmark_map.json
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image


def render_frontal_glb_path(glb_path: str, w: int = 1024, h: int = 1024):
    """bake_canonical_mask.py 와 동일한 카메라 셋업 — samples/original 위에서 검증된 path.

    GLB 를 trimesh 로 force='mesh' 로드 (node transform 베이크) 후 pyrender Scene 에 추가.
    카메라는 mesh bbox center + Z+distance 에 두고 -Z 방향 응시 (pyrender default).
    """
    import pyrender

    src = trimesh.load(glb_path, force="mesh", process=False)
    scene = pyrender.Scene(
        bg_color=[0.0, 0.0, 0.0, 0.0],
        ambient_light=[0.6, 0.6, 0.6],
    )

    geoms = [src] if hasattr(src, "vertices") else list(getattr(src, "geometry", {}).values())
    for g in geoms:
        scene.add(pyrender.Mesh.from_trimesh(g, smooth=False))

    all_bounds = np.array([g.bounds for g in geoms])
    bmin = all_bounds[:, 0, :].min(axis=0)
    bmax = all_bounds[:, 1, :].max(axis=0)
    center = (bmin + bmax) * 0.5
    extents = bmax - bmin
    diag = float(np.linalg.norm(extents))

    yfov = np.deg2rad(30.0)
    distance = (diag * 0.7) / np.tan(yfov / 2.0)

    camera_pose = np.eye(4)
    camera_pose[:3, 3] = [center[0], center[1], center[2] + distance]

    cam = pyrender.PerspectiveCamera(
        yfov=yfov, aspectRatio=w / h,
        znear=max(distance * 0.01, 0.001),
        zfar=distance * 10.0,
    )
    scene.add(cam, pose=camera_pose)

    key = pyrender.DirectionalLight(color=[1, 1, 1], intensity=4.0)
    kp = np.eye(4); kp[:3, 3] = [center[0] + diag * 0.3, center[1] + diag * 0.5, center[2] + distance]
    scene.add(key, pose=kp)
    fill = pyrender.DirectionalLight(color=[1, 1, 1], intensity=2.0)
    fp = np.eye(4); fp[:3, 3] = [center[0] - diag * 0.3, center[1], center[2] + distance]
    scene.add(fill, pose=fp)

    renderer = pyrender.OffscreenRenderer(w, h)
    try:
        color, _ = renderer.render(scene)
    finally:
        renderer.delete()

    return color, camera_pose, yfov, w / h, distance, center


def render_frontal(mesh: trimesh.Trimesh, w: int = 1024, h: int = 1024):
    """pyrender 로 정면 RGB 렌더 + camera params 반환.

    Returns:
      rgb (H, W, 3) uint8
      camera_pose (4, 4) world coords of camera
      yfov: 카메라 vertical FOV (rad)
      aspect: w/h
      cam_distance: camera origin distance from world center
    """
    import pyrender

    scene = pyrender.Scene(
        bg_color=[0.0, 0.0, 0.0, 0.0],
        ambient_light=[0.7, 0.7, 0.7],
    )
    scene.add(pyrender.Mesh.from_trimesh(mesh, smooth=False))

    bbox_min = mesh.vertices.min(0)
    bbox_max = mesh.vertices.max(0)
    center = (bbox_min + bbox_max) * 0.5
    extents = bbox_max - bbox_min
    diag = float(np.linalg.norm(extents))

    yfov = np.deg2rad(30.0)
    distance = (diag * 0.7) / np.tan(yfov / 2.0)

    # Camera looks at origin from +Z. pyrender convention: camera_pose[:3, :3] = identity
    # → camera looks down -Z axis (camera local). Camera at world (0, 0, +d) looking at -Z
    # → world ray from camera goes to -Z → reaches origin which is at -d from camera.
    # Camera 는 -Z 위치에서 +Z 방향을 응시 — 우리 mesh 는 face 가 -Z 향함 (실측 확인됨).
    # 카메라가 face 를 보려면 camera 를 face 정면 (-Z) 에 두고 face 쪽 (+Z, mesh center) 을 응시.
    # pyrender 카메라 default = camera local -Z 응시. 따라서 camera local -Z 가
    # world +Z 향하도록 → 카메라를 180° Y rotate.
    cos180 = -1.0
    sin180 = 0.0
    camera_pose = np.array([
        [cos180,  0, sin180, center[0]],
        [0,       1, 0,      center[1]],
        [-sin180, 0, cos180, center[2] - distance],
        [0,       0, 0,      1],
    ], dtype=np.float64)

    cam = pyrender.PerspectiveCamera(yfov=yfov, aspectRatio=w / h, znear=0.001, zfar=distance * 10)
    scene.add(cam, pose=camera_pose)

    # Lights
    for offset in [(diag * 0.3, diag * 0.5, distance), (-diag * 0.3, 0, distance)]:
        light = pyrender.DirectionalLight(color=[1, 1, 1], intensity=4.0)
        lp = np.eye(4)
        lp[:3, 3] = [center[0] + offset[0], center[1] + offset[1], center[2] + offset[2]]
        scene.add(light, pose=lp)

    renderer = pyrender.OffscreenRenderer(w, h)
    try:
        color, _ = renderer.render(scene)
    finally:
        renderer.delete()

    return color, camera_pose, yfov, w / h, distance, center


def detect_landmarks(rgb: np.ndarray, landmarker_model_path: Path) -> np.ndarray:
    """MediaPipe FaceLandmarker → (478, 3) normalized landmark."""
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    options = vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(landmarker_model_path)),
        running_mode=vision.RunningMode.IMAGE,
        num_faces=1,
    )
    landmarker = vision.FaceLandmarker.create_from_options(options)
    try:
        # mediapipe 가 PNG 파일에서 직접 받는 게 가장 안정.
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            Image.fromarray(rgb).save(f.name)
            tmp_path = f.name
        mp_image = mp.Image.create_from_file(tmp_path)
        result = landmarker.detect(mp_image)
    finally:
        landmarker.close()

    if not result.face_landmarks:
        raise RuntimeError("MediaPipe 가 얼굴을 검출 못함 (anime/stylized 영역)")
    pts = result.face_landmarks[0]
    arr = np.array([[p.x, p.y, p.z] for p in pts], dtype=np.float64)
    print(f"  detected {len(arr)} landmarks")
    return arr


def landmark_to_mesh_vertex(
    mesh: trimesh.Trimesh,
    landmarks: np.ndarray,
    camera_pose: np.ndarray,
    yfov: float,
    aspect: float,
    image_w: int,
    image_h: int,
) -> np.ndarray:
    """각 landmark 의 3D ray cast → mesh hit → nearest vertex.

    Returns: (N_landmarks,) int array of mesh vertex indices.
    """
    cam_origin = camera_pose[:3, 3]
    # camera local: +X right, +Y up, -Z forward (pyrender/glTF convention)
    cam_x = camera_pose[:3, 0]
    cam_y = camera_pose[:3, 1]
    cam_z = camera_pose[:3, 2]  # camera looks toward -cam_z

    half_h = np.tan(yfov / 2.0)
    half_w = half_h * aspect

    verts = np.asarray(mesh.vertices)
    n = len(landmarks)
    vert_idx = np.full(n, -1, dtype=np.int64)
    hit_pos = np.full((n, 3), np.nan, dtype=np.float64)

    # trimesh 의 ray module
    rmi = trimesh.ray.ray_triangle.RayMeshIntersector(mesh)

    rays_origin = []
    rays_dir = []
    for i, (lx, ly, _lz) in enumerate(landmarks):
        # lx, ly in [0, 1] from MediaPipe (image space, top-left origin)
        # Convert to NDC [-1, 1]:
        ndc_x = (lx * 2.0 - 1.0)
        ndc_y = -(ly * 2.0 - 1.0)  # image Y flip
        # Camera-space direction (un-normalized):
        # forward = -cam_z, right = +cam_x, up = +cam_y
        dir_local = ndc_x * half_w * cam_x + ndc_y * half_h * cam_y - cam_z
        dir_local /= np.linalg.norm(dir_local)
        rays_origin.append(cam_origin)
        rays_dir.append(dir_local)
    rays_origin = np.asarray(rays_origin)
    rays_dir = np.asarray(rays_dir)

    # Batch ray cast — first hit only
    locations, ray_idxs, _tri_idxs = rmi.intersects_location(
        rays_origin, rays_dir, multiple_hits=False
    )
    hit_pos_per_ray = {}
    for loc, ridx in zip(locations, ray_idxs):
        hit_pos_per_ray[int(ridx)] = loc

    # KDTree 로 가장 가까운 vertex 찾기
    from scipy.spatial import cKDTree
    tree = cKDTree(verts)

    n_missing = 0
    for i in range(n):
        if i in hit_pos_per_ray:
            hp = hit_pos_per_ray[i]
            _, vi = tree.query(hp, k=1)
            vert_idx[i] = int(vi)
            hit_pos[i] = hp
        else:
            n_missing += 1
    if n_missing > 0:
        print(f"  ⚠️ {n_missing}/{n} landmark ray miss")
    return vert_idx, hit_pos


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--render-mesh", required=True,
                    help="텍스처 있는 GLB (samples/original/빨간머리.glb). landmark 검출용")
    ap.add_argument("--target-mesh", required=True,
                    help="anchor 매핑할 mesh (red_hair_plain.glb, 55k vert). 좌표계 동일")
    ap.add_argument("--landmarker", required=True, help="face_landmarker.task")
    ap.add_argument("--output", required=True)
    ap.add_argument("--debug-png", default=None, help="render + landmark overlay PNG")
    ap.add_argument("--image-size", type=int, default=1024)
    args = ap.parse_args()

    print(f"[1/4] load target mesh (raycast 대상): {args.target_mesh}")
    mesh = trimesh.load(args.target_mesh, force="mesh", process=False)
    print(f"  verts={len(mesh.vertices):,} faces={len(mesh.faces):,}")

    print(f"[2/4] front-render via {args.render_mesh}")
    rgb, cam_pose, yfov, aspect, cam_dist, scene_center = render_frontal_glb_path(
        args.render_mesh, args.image_size, args.image_size
    )
    print(f"  cam_dist={cam_dist:.3f}m yfov={np.rad2deg(yfov):.1f}deg")

    if args.debug_png:
        from PIL import Image as _PImage
        _PImage.fromarray(rgb).save(str(Path(args.debug_png).with_suffix(".raw.png")))
        print(f"  raw render → {Path(args.debug_png).with_suffix('.raw.png')}")

    print(f"[3/4] detect landmarks via MediaPipe")
    landmarks = detect_landmarks(rgb, Path(args.landmarker))

    print(f"[4/4] ray cast {len(landmarks)} landmarks → mesh vertex")
    vert_idx, hit_pos = landmark_to_mesh_vertex(
        mesh, landmarks, cam_pose, yfov, aspect, args.image_size, args.image_size
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "mesh_vertex_count": int(len(mesh.vertices)),
        "image_size": [args.image_size, args.image_size],
        "camera_pose_row_major": cam_pose.flatten().tolist(),
        "yfov_rad": float(yfov),
        "aspect": float(aspect),
        "scene_center": scene_center.tolist(),
        "landmark_count": int(len(landmarks)),
        "landmark_to_vertex": vert_idx.tolist(),
        "landmark_xy_normalized": landmarks[:, :2].tolist(),
        "landmark_hit_3d": hit_pos.tolist(),
        "missing_landmarks": int((vert_idx < 0).sum()),
    }
    out_path.write_text(json.dumps(payload, indent=2))
    print(f"  saved → {out_path}")
    print(f"  hit rate: {(vert_idx >= 0).sum()}/{len(vert_idx)}")

    # Sanity check: landmark 1 (nose tip) should be a forward-facing high-Z vertex
    if vert_idx[1] >= 0:
        v = mesh.vertices[vert_idx[1]]
        print(f"  landmark[1] (nose tip) → vertex {vert_idx[1]} at {tuple(round(c,3) for c in v)}")
    if vert_idx[61] >= 0:  # left mouth corner
        v = mesh.vertices[vert_idx[61]]
        print(f"  landmark[61] (left mouth corner) → vertex {vert_idx[61]} at {tuple(round(c,3) for c in v)}")
    if vert_idx[291] >= 0:  # right mouth corner
        v = mesh.vertices[vert_idx[291]]
        print(f"  landmark[291] (right mouth corner) → vertex {vert_idx[291]} at {tuple(round(c,3) for c in v)}")
    if vert_idx[10] >= 0:  # forehead center
        v = mesh.vertices[vert_idx[10]]
        print(f"  landmark[10] (forehead center) → vertex {vert_idx[10]} at {tuple(round(c,3) for c in v)}")

    if args.debug_png:
        from PIL import Image, ImageDraw
        img = Image.fromarray(rgb).convert("RGBA")
        draw = ImageDraw.Draw(img)
        for i, (lx, ly, _) in enumerate(landmarks):
            px, py = lx * img.width, ly * img.height
            color = (0, 255, 0, 200) if vert_idx[i] >= 0 else (255, 0, 0, 200)
            draw.ellipse((px - 2, py - 2, px + 2, py + 2), fill=color)
        img.save(args.debug_png)
        print(f"  debug PNG → {args.debug_png}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

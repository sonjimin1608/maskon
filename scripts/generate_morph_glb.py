#!/usr/bin/env python3
"""Variant E (k-NN + Wendland + renorm) 기반 morph target generator.

오프라인에서 anchor displacement config 로부터 풀 mesh displacement 계산 후
GLB 의 morph target 으로 직접 주입. Filament native morph 인프라 그대로 활용
— custom shader 작성 0줄.

Spike 단계 (1 morph target prototype):
    python scripts/generate_morph_glb.py \\
        --input  red_hair_plain.glb \\
        --output red_hair_morph_proto.glb \\
        --control jawOpen

생성 후 검증:
    gltf-transform inspect red_hair_morph_proto.glb
    # mesh primitive 의 targets 섹션 + extras.targetNames 확인
    gltf-transform meshopt red_hair_morph_proto.glb red_hair_morph_meshopt.glb

향후 9-control batch:
    --control jawOpen,smileL,smileR,winkL,winkR,frown,eyeWide,pucker,...

주의:
    * anchor 위치는 현재 face region k-FPS sampling — 실제 MediaPipe canonical
      landmark 매핑은 Spike D 영역. 이번 prototype 은 generation pipeline 검증용
    * morph target 은 ABSOLUTE delta (delta_pos = morph_pos - base_pos) 로 저장
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


# ─── Variant E core (spike_rbf_wendland_morph.py 와 동일 알고리즘) ───────────
def wendland_c2(r: np.ndarray, R: float) -> np.ndarray:
    rn = np.clip(r / R, 0.0, 1.0)
    base = (1.0 - rn) ** 4 * (1.0 + 4.0 * rn)
    base[r > R] = 0.0
    return base


def variant_e_deform(
    verts: np.ndarray,
    anchor_pos: np.ndarray,
    anchor_disp: np.ndarray,
    R: float,
    k_nn: int = 8,
) -> np.ndarray:
    """k-NN + Wendland + per-vertex renormalize. 출력: (N, 3) displacement."""
    tree = cKDTree(anchor_pos)
    dists, idxs = tree.query(verts, k=k_nn)
    raw_w = wendland_c2(dists, R)
    sum_w = raw_w.sum(axis=1, keepdims=True)
    weights = np.where(sum_w > 1e-12, raw_w / np.where(sum_w > 0, sum_w, 1), 0)
    return np.einsum("nk,nkd->nd", weights, anchor_disp[idxs])


# ─── MediaPipe canonical landmark indices (FaceMesh 478 점 중 anatomical 위치) ─
# Spike D 의 vertex 매핑과 함께 사용 → 정확한 anatomical anchor 배치.
LANDMARK_INDICES = {
    "nose_tip":            [1, 4],
    # chin + jawline 전체 (jaw 회전용 — Phase 1 에선 jawOpen 에서 안 씀)
    "chin":                [152, 175, 199, 200, 18, 32, 208, 421, 422,
                            150, 149, 176, 148, 136, 172,
                            378, 379, 400, 377, 365, 397],
    # upper lip (mouth top) — jawOpen 시 살짝 위로
    "upper_lip":           [0, 13, 12, 37, 39, 40, 267, 269, 270,
                            80, 81, 82, 311, 312, 271, 272],
    # lower lip (mouth bottom) — jawOpen 시 아래로 (chin 안 건드림)
    "lower_lip":           [17, 84, 314, 18, 87, 14, 317, 402, 318,
                            78, 95, 88, 178, 308, 324, 91, 146, 181, 405],
    "lower_lip_center":    [17, 84, 314, 18, 87, 14, 317, 402, 318,
                            78, 95, 88, 178, 308, 324],
    "upper_lip_center":    [0, 13, 12],
    "lip_left_corner":     [61, 91, 146, 76, 184],
    "lip_right_corner":    [291, 321, 375, 306, 408],
    "lip_outer_full":      [0, 17, 61, 291, 39, 37, 267, 269, 405, 314, 84, 181, 91, 146, 375,
                            78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308,
                            13, 12, 82, 311, 271, 272, 80, 81],
    # mouth_interior plane bbox 용 — outer 만 (inner mouth seam 제외)
    "lip_outer_only":      [61, 291, 0, 17, 37, 39, 40, 267, 269, 270,
                            91, 146, 181, 84, 314, 405, 321, 375],
    "brow_left":           [70, 63, 105, 66, 107, 55, 65, 52, 53, 46],
    "brow_right":          [336, 296, 334, 293, 300, 285, 295, 282, 283, 276],
    "forehead_center":     [10, 109, 338],
    "eye_left_outer":      [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246],
    "eye_right_outer":     [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466],
}


def landmark_anchor_vertices(landmark_map: dict, key: str, n_max: int = None) -> list:
    """LANDMARK_INDICES[key] 의 landmark 들이 가리키는 mesh vertex index 리스트."""
    lm_to_vert = landmark_map["landmark_to_vertex"]
    indices = LANDMARK_INDICES[key]
    if n_max is not None:
        indices = indices[:n_max]
    out = []
    for li in indices:
        vi = lm_to_vert[li]
        if vi >= 0:
            out.append(int(vi))
    return out


# ─── face region anchor sampling (legacy, K-FPS) ─────────────────────────
def select_face_anchors(verts: np.ndarray, k: int) -> np.ndarray:
    """legacy K-FPS — landmark map 안 쓸 때 fallback."""
    bbox_min, bbox_max = verts.min(0), verts.max(0)
    ext = bbox_max - bbox_min
    y_chin = bbox_min[1] + ext[1] * 0.32
    y_brow = bbox_min[1] + ext[1] * 0.78
    z_face = bbox_min[2] + ext[2] * 0.55
    in_face = (
        (verts[:, 2] > z_face) &
        (verts[:, 1] > y_chin) &
        (verts[:, 1] < y_brow)
    )
    cand = np.flatnonzero(in_face)
    if len(cand) < k:
        raise RuntimeError(f"face region 후보 {len(cand)} < {k}")
    rng = np.random.default_rng(seed=42)
    seed = cand[rng.integers(len(cand))]
    selected = [int(seed)]
    pool = np.setdiff1d(cand, [seed])
    pool_pos = verts[pool]
    while len(selected) < k:
        sel_pos = verts[selected]
        diff = pool_pos[:, None, :] - sel_pos[None, :, :]
        d = np.linalg.norm(diff, axis=2).min(axis=1)
        nxt = int(np.argmax(d))
        selected.append(int(pool[nxt]))
        pool = np.delete(pool, nxt)
        pool_pos = np.delete(pool_pos, nxt, axis=0)
    return np.array(selected, dtype=np.int64)


# ─── 9 control 의 anchor displacement config ────────────────────────────────
# 각 control 마다 anchor position 의 어떤 부분에 어떤 displacement 를 줄지 정의.
# 현재 prototype 단계 — 실제 MediaPipe canonical landmark 매핑은 Spike D 후 정밀 정의
def landmark_vertex_set_in_anchors(
    landmark_map: dict, anchor_idx: np.ndarray, key: str
) -> np.ndarray:
    """anchor_idx 중에서 LANDMARK_INDICES[key] 의 vertex 들과 매치되는 boolean mask."""
    if landmark_map is None:
        return np.zeros(len(anchor_idx), dtype=bool)
    target_verts = set(landmark_anchor_vertices(landmark_map, key))
    return np.array([int(vi) in target_verts for vi in anchor_idx], dtype=bool)


def jaw_hinge_gradient_displacement(
    anchor_idx: np.ndarray,
    anchor_pos: np.ndarray,
    landmark_map: dict,
    verts: np.ndarray,
    chin_drop_cm: float,
) -> np.ndarray:
    """해부학적 jaw 시뮬레이션 — chin tip 부터 hinge 까지 gradient translation.

    rotation 의 직관적 근사: chin tip 은 max +Z (world DOWN), hinge 영역 → 0,
    그 사이는 distance-based linear interpolation. mandible 영역만 displaced.
    실제 anatomy 의 회전과 거의 같은 시각 효과 (거리 비례 변위).
    """
    lm_to_vert = landmark_map["landmark_to_vertex"]
    chin_tip_vi = lm_to_vert[152]
    hinge_l_vi = lm_to_vert[234]
    hinge_r_vi = lm_to_vert[454]
    if chin_tip_vi < 0 or hinge_l_vi < 0 or hinge_r_vi < 0:
        # 모두 valid 안 되면 단순 +Z translation fallback
        target = set(landmark_anchor_vertices(landmark_map, "chin"))
        target.update(landmark_anchor_vertices(landmark_map, "lower_lip_center"))
        disp = np.zeros_like(anchor_pos)
        for i in range(len(anchor_idx)):
            if int(anchor_idx[i]) in target:
                disp[i, 2] = chin_drop_cm / 100.0
        return disp

    chin_tip = verts[chin_tip_vi]
    hinge_center = (verts[hinge_l_vi] + verts[hinge_r_vi]) * 0.5
    chin_to_hinge = float(np.linalg.norm(chin_tip - hinge_center))

    target = set(landmark_anchor_vertices(landmark_map, "chin"))
    target.update(landmark_anchor_vertices(landmark_map, "lower_lip_center"))

    disp = np.zeros_like(anchor_pos)
    drop_m = chin_drop_cm / 100.0
    for i in range(len(anchor_idx)):
        if int(anchor_idx[i]) in target:
            d_to_chin = float(np.linalg.norm(anchor_pos[i] - chin_tip))
            # 1.0 at chin tip, 0 at chin_to_hinge distance, 0 beyond
            factor = max(0.0, 1.0 - d_to_chin / chin_to_hinge)
            disp[i, 2] = +drop_m * factor
    return disp


def build_anchor_displacement_landmark(
    anchor_idx: np.ndarray,
    anchor_pos: np.ndarray,
    landmark_map: dict,
    control_name: str,
    magnitude_cm: float = 3.0,
    full_verts: np.ndarray = None,
) -> np.ndarray:
    """Anatomical landmark 기반 displacement (Spike D 산출 사용).

    Axis 매핑 (디바이스 검증):
      mesh +Y → world +Z (안쪽)
      mesh +Z → world -Y (아래)
      mesh +X → world +X (그대로)
    필요한 시각 효과 → mesh 좌표 변환:
      visual UP (world +Y)   → mesh -Z
      visual DOWN (world -Y) → mesh +Z
      visual FORWARD (world -Z) → mesh +Y
    """
    mag = magnitude_cm / 100.0
    disp = np.zeros_like(anchor_pos)

    # ⚠️ Subject's LEFT 측 = mesh X NEGATIVE (landmark 61 vertex at X=-0.055).
    #    OUTWARD 이동 (subject's perspective) = away from face center
    #    → subject's left:  mesh -X (more negative)
    #    → subject's right: mesh +X (more positive)
    #    INWARD (frown 안쪽으로) 은 반대 부호.
    if control_name == "jawOpen":
        # Phase 1: vertex morph 0. dark plane sub-mesh 의 visibility 토글로만 mouth open
        # 시각 신호. mesh 가 closed-mouth 라 lips part 불가능 (continuous skin) — 사용자 spec
        # 명시: "버튜버들도 입 벌렸을 때 디테일은 없잖아". plane visibility 가 전부.
        pass  # disp 모두 0
    elif control_name == "smileLeft":
        # subject's left corner: visual UP+OUT → mesh -Z + -X (OUTWARD, more negative)
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_left_corner")
        disp[m, 0] = -mag * 1.0
        disp[m, 2] = -mag * 1.0
    elif control_name == "smileRight":
        # subject's right corner: visual UP+OUT → mesh -Z + +X (OUTWARD, more positive)
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_right_corner")
        disp[m, 0] = +mag * 1.0
        disp[m, 2] = -mag * 1.0
    elif control_name == "frown":
        # mouth corners DOWN + INWARD → mesh +Z + 안쪽 X (left: +X, right: -X)
        m_l = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_left_corner")
        m_r = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_right_corner")
        disp[m_l, 0] = +mag * 0.4   # toward center (more positive)
        disp[m_l, 2] = +mag * 1.0   # down
        disp[m_r, 0] = -mag * 0.4   # toward center (more negative)
        disp[m_r, 2] = +mag * 1.0
    elif control_name == "pucker":
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_outer_full")
        disp[m, 1] = +mag * 3.0  # mag bump for 478-anchor dampening
    elif control_name == "browDownLeft":
        # subject's left brow: DOWN + 미간 안쪽으로 (toward center = more positive X)
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "brow_left")
        disp[m, 0] = +mag * 0.5
        disp[m, 2] = +mag * 1.5  # down
    elif control_name == "browDownRight":
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "brow_right")
        disp[m, 0] = -mag * 0.5
        disp[m, 2] = +mag * 1.5
    else:
        raise NotImplementedError(f"control_name={control_name} 미구현")
    return disp


def build_anchor_displacement(
    anchor_pos: np.ndarray, control_name: str, magnitude_cm: float = 1.5
) -> np.ndarray:
    bbox_min, bbox_max = anchor_pos.min(0), anchor_pos.max(0)
    y_mid = (bbox_min[1] + bbox_max[1]) * 0.5
    x_mid = (bbox_min[0] + bbox_max[0]) * 0.5
    z_max = bbox_max[2]
    mag = magnitude_cm / 100.0  # cm → m

    # ⚠️ Axis 매핑 (디바이스 검증 결과, 2026-05-11):
    #   mesh +Y (up) → world +Z (안쪽, 정면에서 안 보임)
    #   mesh +Z (face-front) → world -Y (아래)
    #   mesh +X → world +X (그대로)
    #   원인: MediaPipe face matrix 가 Y=face-forward, Z=up 컨벤션 사용. 우리 mesh 는
    #   gltf 표준 Y=up, Z=face-front 라 90° X-rotation 적용됨.
    # 따라서 시각적 효과를 얻으려면 displacement axis 를 다음과 같이 설정:
    #   visual UP    (world +Y)  → mesh -Z
    #   visual DOWN  (world -Y)  → mesh +Z
    #   visual FORWARD (world -Z, toward viewer) → mesh -Y
    #   visual BACK    (world +Z) → mesh +Y
    #   visual L/R   (world ±X)  → mesh ±X (그대로)
    #
    # Face anchor Y 영역 (mesh 기준, canonical render 로 검증):
    #   chin/jaw:   Y 0.30 ~ 0.36
    #   mouth/lip:  Y 0.36 ~ 0.42 (코 시작점 0.43 부터)
    #   nose:       Y 0.43 ~ 0.55
    #   eye:        Y 0.55 ~ 0.60
    #   brow:       Y 0.60 ~ 0.65

    disp = np.zeros_like(anchor_pos)
    if control_name == "jawOpen":
        # 시각적 chin drop (world -Y) → mesh +Z. central chin 만 (옆 hair 영향 회피)
        mask = (anchor_pos[:, 1] < 0.36) & (np.abs(anchor_pos[:, 0] - x_mid) < 0.15)
        disp[mask, 2] = +mag * 2.0
    elif control_name == "smileLeft":
        # 좌측 입꼬리 — 시각적 corners up + out → mesh -Z + +X
        mask = (anchor_pos[:, 0] > x_mid + 0.04) & (
            anchor_pos[:, 1] > 0.34
        ) & (anchor_pos[:, 1] < 0.42)
        disp[mask, 0] = +mag * 0.8
        disp[mask, 2] = -mag * 0.8
    elif control_name == "smileRight":
        mask = (anchor_pos[:, 0] < x_mid - 0.04) & (
            anchor_pos[:, 1] > 0.34
        ) & (anchor_pos[:, 1] < 0.42)
        disp[mask, 0] = -mag * 0.8
        disp[mask, 2] = -mag * 0.8
    elif control_name == "frown":
        # ⚠️ ExpressionControlCalibrator 의 FROWN = MediaPipe MOUTH_FROWN_LEFT/RIGHT
        # (입꼬리 down, 이마 frown 아님). 의미 일치시키려면 anchor 를 입꼬리에 두고
        # 시각적 corners DOWN + slightly inward (smile 의 반대).
        mask_l = (anchor_pos[:, 0] > x_mid + 0.04) & (
            anchor_pos[:, 1] > 0.34
        ) & (anchor_pos[:, 1] < 0.42)
        mask_r = (anchor_pos[:, 0] < x_mid - 0.04) & (
            anchor_pos[:, 1] > 0.34
        ) & (anchor_pos[:, 1] < 0.42)
        disp[mask_l, 0] = -mag * 0.4  # 좌측 입꼬리 inward
        disp[mask_l, 2] = +mag * 0.8  # world -Y down
        disp[mask_r, 0] = +mag * 0.4
        disp[mask_r, 2] = +mag * 0.8
    elif control_name == "pucker":
        # Lip 시각적 forward (world -Z toward viewer) → mesh +Y (NOT -Y. v3 sign error)
        mask = (
            (np.abs(anchor_pos[:, 0] - x_mid) < 0.08)
            & (anchor_pos[:, 1] > 0.36)
            & (anchor_pos[:, 1] < 0.42)
        )
        disp[mask, 1] = +mag * 1.5  # mesh +Y → world -Z (toward viewer)
    else:
        raise NotImplementedError(f"control_name={control_name} 미구현")
    return disp


def inject_mouth_interior_plane(
    gltf,
    bin_blob: bytearray,
    landmark_map: dict,
    verts: np.ndarray,
    color_rgba=(0.15, 0.04, 0.04, 1.0),
    z_offset_back: float = 0.005,
    size_scale: float = 1.0,
):
    """입 안 dark plane sub-mesh 주입.

    lip outer landmark bbox → flat rectangle mesh, 입술 surface 뒤로 z_offset_back 만큼
    이동 (mesh -Y direction = world +Z back). lip 닫혀있을 땐 depth test 가 가려줌
    (lip mesh occlusion). lip 벌어지면 plane 보임 (VTuber 식 mouth open 시각 신호).

    Args:
      gltf: pygltflib.GLTF2 (수정됨)
      bin_blob: bytearray (수정됨, 새 buffer 데이터 append)
      landmark_map: Spike D 출력
      verts: 풀 mesh vertex 배열
      color_rgba: 머티리얼 base color (default 다크 레드 #270a0a)
      z_offset_back: lip surface 에서 mesh -Y 방향 offset (m). 1.5cm 기본
      size_scale: lip bbox 대비 plane 크기 배율
    """
    from pygltflib import (
        BufferView, Accessor, Mesh, Primitive, Node, Material,
        PbrMetallicRoughness,
        FLOAT, UNSIGNED_SHORT, VEC3, SCALAR,
    )

    # 1. lip outer-only → 타원 X/Y bbox 산출 (입술 모양 정확).
    # 단, plane Z 는 lip_outer_full (inner seam 포함) 의 max Z 사용 — 입술 가장 forward 점
    # (seam) 이 plane 앞이 안 되도록 occlusion 회피.
    lip_idxs = LANDMARK_INDICES["lip_outer_only"]
    lip_full_idxs = LANDMARK_INDICES["lip_outer_full"]
    lm_to_vert = landmark_map["landmark_to_vertex"]
    lip_v_idx = [lm_to_vert[li] for li in lip_idxs if 0 <= lm_to_vert[li]]
    lip_full_v_idx = [lm_to_vert[li] for li in lip_full_idxs if 0 <= lm_to_vert[li]]
    if len(lip_v_idx) < 3:
        print("  [warn] lip landmark 부족 → mouth plane 주입 skip")
        return
    lip_pos = verts[lip_v_idx].astype(np.float64)
    lip_min = lip_pos.min(0)
    lip_max = lip_pos.max(0)
    lip_center = (lip_min + lip_max) * 0.5

    # plane Z 는 lip_outer_full 의 max Z 사용 (입술 가장 forward seam 포함)
    lip_full_pos = verts[lip_full_v_idx].astype(np.float64)
    lip_full_max_z = float(lip_full_pos[:, 2].max())
    print(
        f"  lip outer-only bbox: X=[{lip_min[0]:.3f},{lip_max[0]:.3f}] "
        f"Y=[{lip_min[1]:.3f},{lip_max[1]:.3f}] "
        f"Z=[{lip_min[2]:.3f},{lip_max[2]:.3f}]"
    )
    print(f"  lip full max Z (incl. seam): {lip_full_max_z:.3f}")

    # 2. Plane 은 mesh X-Y plane (constant Z) — normal = mesh +Z = face front direction.
    # 입술 가장 forward (seam 포함) 보다 더 앞으로 → occlusion 회피. 16-segment 타원형.
    plane_z = lip_full_max_z + 0.015  # 1.5cm 앞 (lip seam 보다 앞)
    half_x = (lip_max[0] - lip_min[0]) * 0.5 * size_scale
    half_y = (lip_max[1] - lip_min[1]) * 0.5 * size_scale
    cx, cy = lip_center[0], lip_center[1]

    n_seg = 16
    plane_verts_list = [[cx, cy, plane_z]]  # vertex 0 = center
    for i in range(n_seg):
        theta = 2.0 * np.pi * i / n_seg
        x = cx + half_x * np.cos(theta)
        y = cy + half_y * np.sin(theta)
        plane_verts_list.append([x, y, plane_z])
    plane_verts = np.array(plane_verts_list, dtype=np.float32)

    # Triangle fan from center vertex 0
    plane_indices_list = []
    for i in range(n_seg):
        nxt = (i + 1) % n_seg
        plane_indices_list.extend([0, i + 1, nxt + 1])
    plane_indices = np.array(plane_indices_list, dtype=np.uint16)

    # 3. append vertex buffer
    pad = (4 - (len(bin_blob) % 4)) % 4
    if pad: bin_blob.extend(b"\x00" * pad)
    pos_offset = len(bin_blob)
    pos_bytes = plane_verts.tobytes()
    bin_blob.extend(pos_bytes)
    pos_bv_idx = len(gltf.bufferViews)
    gltf.bufferViews.append(BufferView(
        buffer=0, byteOffset=pos_offset, byteLength=len(pos_bytes), target=34962  # ARRAY_BUFFER
    ))
    pos_acc_idx = len(gltf.accessors)
    gltf.accessors.append(Accessor(
        bufferView=pos_bv_idx, componentType=FLOAT, count=len(plane_verts), type=VEC3,
        min=plane_verts.min(0).tolist(), max=plane_verts.max(0).tolist(),
    ))

    # 4. append index buffer
    pad = (4 - (len(bin_blob) % 4)) % 4
    if pad: bin_blob.extend(b"\x00" * pad)
    ind_offset = len(bin_blob)
    ind_bytes = plane_indices.tobytes()
    bin_blob.extend(ind_bytes)
    ind_bv_idx = len(gltf.bufferViews)
    gltf.bufferViews.append(BufferView(
        buffer=0, byteOffset=ind_offset, byteLength=len(ind_bytes), target=34963  # ELEMENT_ARRAY_BUFFER
    ))
    ind_acc_idx = len(gltf.accessors)
    gltf.accessors.append(Accessor(
        bufferView=ind_bv_idx, componentType=UNSIGNED_SHORT, count=len(plane_indices), type=SCALAR,
    ))

    # 5. material — unlit dark color, OPAQUE. visibility 는 HeadSwapRenderer 의 layer mask 토글로 제어.
    mat = Material(
        name="mouth_interior",
        pbrMetallicRoughness=PbrMetallicRoughness(
            baseColorFactor=list(color_rgba[:3]) + [1.0],  # 알파 1.0 (불투명)
            metallicFactor=0.0,
            roughnessFactor=1.0,
        ),
        alphaMode="OPAQUE",
        doubleSided=True,
    )
    # KHR_materials_unlit extension (lighting 무관 단색)
    if mat.extensions is None:
        mat.extensions = {}
    mat.extensions["KHR_materials_unlit"] = {}
    mat_idx = len(gltf.materials)
    gltf.materials.append(mat)

    # extensionsUsed 갱신
    if gltf.extensionsUsed is None:
        gltf.extensionsUsed = []
    if "KHR_materials_unlit" not in gltf.extensionsUsed:
        gltf.extensionsUsed.append("KHR_materials_unlit")

    # 6. mesh + node
    new_mesh = Mesh(
        name="mouth_interior",
        primitives=[Primitive(
            attributes={"POSITION": pos_acc_idx},
            indices=ind_acc_idx,
            material=mat_idx,
            mode=4,  # TRIANGLES
        )],
    )
    new_mesh_idx = len(gltf.meshes)
    gltf.meshes.append(new_mesh)

    new_node = Node(name="mouth_interior_node", mesh=new_mesh_idx)
    new_node_idx = len(gltf.nodes)
    gltf.nodes.append(new_node)

    # 7. add to scene's root nodes (또는 root node 의 children)
    # gltf 의 첫 scene 에 루트로 추가
    if gltf.scenes and len(gltf.scenes) > 0:
        scene = gltf.scenes[0]
        if scene.nodes is None:
            scene.nodes = []
        scene.nodes.append(new_node_idx)

    print(
        f"  mouth interior plane: center=({cx:.3f},{cy:.3f},{plane_z:.3f}) "
        f"size=({2*half_x:.3f}x{2*half_y:.3f}) ellipse {n_seg}-seg color={color_rgba} "
        f"→ mesh#{new_mesh_idx} material#{mat_idx}"
    )


# ─── pygltflib 기반 morph target injection ───────────────────────────────────
def inject_morph_targets(
    in_glb_path: Path,
    out_glb_path: Path,
    target_deltas: list[np.ndarray],
    target_names: list[str],
    landmark_map: dict = None,
    add_mouth_interior: bool = False,
    mesh_verts: np.ndarray = None,
) -> None:
    """입력 GLB 의 첫 mesh primitive 에 morph target 들을 주입.

    각 target_delta 는 (N, 3) float32 displacement vector. mesh 의 vertex count 일치 필요.
    """
    import pygltflib
    from pygltflib import GLTF2, BufferView, Accessor, FLOAT, VEC3

    if len(target_deltas) != len(target_names):
        raise ValueError("target_deltas / target_names 길이 불일치")

    print(f"  load: {in_glb_path}")
    gltf = GLTF2().load_binary(str(in_glb_path))

    if not gltf.meshes or not gltf.meshes[0].primitives:
        raise RuntimeError("mesh primitive 없음")

    primitive = gltf.meshes[0].primitives[0]
    pos_accessor = gltf.accessors[primitive.attributes.POSITION]
    n_vertices = pos_accessor.count
    print(f"  base vertices: {n_vertices:,}")

    for delta, name in zip(target_deltas, target_names):
        if delta.shape != (n_vertices, 3):
            raise ValueError(
                f"target '{name}' shape {delta.shape} != ({n_vertices}, 3)"
            )

    # 기존 buffer (BIN chunk) 끝에 새 morph delta data 를 append.
    # pygltflib 는 binary_blob() 으로 BIN chunk 직접 접근 가능.
    bin_blob = bytearray(gltf.binary_blob())
    initial_bin_len = len(bin_blob)
    print(f"  base bin: {initial_bin_len:,} bytes")

    morph_target_dicts = []
    for delta, name in zip(target_deltas, target_names):
        delta_f32 = delta.astype(np.float32, copy=False)
        # 4-byte alignment 보장 (현재 bin_blob 은 보통 정렬되어 있음)
        pad = (4 - (len(bin_blob) % 4)) % 4
        if pad:
            bin_blob.extend(b"\x00" * pad)
        offset = len(bin_blob)
        delta_bytes = delta_f32.tobytes()
        bin_blob.extend(delta_bytes)
        byte_length = len(delta_bytes)

        # BufferView 추가
        bv_idx = len(gltf.bufferViews)
        gltf.bufferViews.append(
            BufferView(buffer=0, byteOffset=offset, byteLength=byte_length, target=None)
        )

        # Accessor 추가
        acc_idx = len(gltf.accessors)
        d_min = delta_f32.min(axis=0).tolist()
        d_max = delta_f32.max(axis=0).tolist()
        gltf.accessors.append(
            Accessor(
                bufferView=bv_idx,
                componentType=FLOAT,  # 5126
                count=n_vertices,
                type=VEC3,
                min=d_min,
                max=d_max,
            )
        )

        morph_target_dicts.append({"POSITION": acc_idx})
        print(f"    morph target '{name}': accessor {acc_idx}, "
              f"min={tuple(round(v*100,2) for v in d_min)}cm "
              f"max={tuple(round(v*100,2) for v in d_max)}cm")

    # primitive.targets 와 mesh.weights / mesh.extras.targetNames 설정
    primitive.targets = morph_target_dicts
    gltf.meshes[0].weights = [0.0] * len(target_deltas)  # 초기 weight = 0
    extras = gltf.meshes[0].extras or {}
    if not isinstance(extras, dict):
        extras = {}
    extras["targetNames"] = list(target_names)
    gltf.meshes[0].extras = extras

    # mouth interior plane (Phase 1)
    if add_mouth_interior and landmark_map is not None and mesh_verts is not None:
        inject_mouth_interior_plane(gltf, bin_blob, landmark_map, mesh_verts)

    # buffer 길이 업데이트
    gltf.buffers[0].byteLength = len(bin_blob)
    gltf.set_binary_blob(bytes(bin_blob))

    # Save
    print(f"  save: {out_glb_path}")
    gltf.save_binary(str(out_glb_path))
    final_size = out_glb_path.stat().st_size
    print(f"  final GLB: {final_size:,} bytes (added {final_size - in_glb_path.stat().st_size:+,} from base)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="plain GLB (Draco 미사용)")
    ap.add_argument("--output", required=True, help="morph 주입된 GLB 출력 경로")
    ap.add_argument("--anchors", type=int, default=50)
    ap.add_argument("--knn", type=int, default=8)
    ap.add_argument("--support-frac", type=float, default=0.20)
    ap.add_argument(
        "--control",
        default="jawOpen",
        help="comma-separated control names. 지원: jawOpen,smileLeft,smileRight,frown,pucker",
    )
    ap.add_argument("--magnitude-cm", type=float, default=1.5)
    ap.add_argument(
        "--landmark-map",
        default=None,
        help="Spike D 출력 JSON. 주어지면 anatomical landmark 기반 anchor 사용 (Y bbox heuristic 대신)",
    )
    args = ap.parse_args()

    in_path = Path(args.input)
    out_path = Path(args.output)
    if not in_path.exists():
        print(f"입력 GLB 없음: {in_path}", file=sys.stderr)
        return 1

    print(f"[1/4] load mesh: {in_path}")
    import trimesh
    mesh = trimesh.load(str(in_path), force="mesh", process=False)
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    diag = float(np.linalg.norm(verts.max(0) - verts.min(0)))
    R = diag * args.support_frac
    print(f"  verts={verts.shape[0]:,} diag={diag:.3f}m R={R:.3f}m({R*100:.1f}cm)")

    landmark_map = None
    if args.landmark_map:
        with open(args.landmark_map, encoding="utf-8") as f:
            landmark_map = json.load(f)
        print(f"  loaded landmark map: {landmark_map['landmark_count']} landmarks → mesh verts")

    print(f"[2/4] select anchors")
    if landmark_map is not None:
        # 478 landmark 전체를 anchor 로 사용. 대부분은 displacement = 0 (그자리 정지) 으로
        # 작용하여 face 영역의 정확한 boundary 형성. 변위된 anchor (입꼬리 등) 만 이동, 인근
        # 정지 anchor 들이 hair/jaw 등 비목표 영역으로의 변위 spread 차단.
        lm_to_vert = landmark_map["landmark_to_vertex"]
        anchor_set = set()
        for vi in lm_to_vert:
            if vi >= 0:
                anchor_set.add(int(vi))
        anchor_idx = np.array(sorted(anchor_set), dtype=np.int64)
        print(f"  478 landmark → {len(anchor_idx)} unique mesh anchors")
    else:
        print(f"  K-FPS face region (no landmark map)")
        anchor_idx = select_face_anchors(verts, args.anchors)
    anchor_pos = verts[anchor_idx]
    print(f"  selected {len(anchor_idx)} anchors total")

    controls = [c.strip() for c in args.control.split(",") if c.strip()]
    print(f"[3/4] generate {len(controls)} morph target(s): {controls}")
    deltas = []
    for ctl in controls:
        t0 = time.perf_counter()
        if landmark_map is not None:
            anchor_disp = build_anchor_displacement_landmark(
                anchor_idx, anchor_pos, landmark_map, ctl, args.magnitude_cm,
                full_verts=verts,
            )
        else:
            anchor_disp = build_anchor_displacement(anchor_pos, ctl, args.magnitude_cm)
        n_moving = int((np.linalg.norm(anchor_disp, axis=1) > 1e-9).sum())
        delta = variant_e_deform(verts, anchor_pos, anchor_disp, R, args.knn)
        dt = (time.perf_counter() - t0) * 1000
        mag = np.linalg.norm(delta, axis=1)
        moving_verts = int((mag > 1e-9).sum())
        print(
            f"  '{ctl}': {n_moving}/{len(anchor_idx)} anchors moving, "
            f"{moving_verts:,}/{verts.shape[0]:,} verts deformed, "
            f"max={mag.max()*100:.2f}cm  ({dt:.1f}ms)"
        )
        deltas.append(delta)

    print(f"[4/4] inject {len(deltas)} morph targets + mouth interior → {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    inject_morph_targets(
        in_path, out_path, deltas, controls,
        landmark_map=landmark_map,
        add_mouth_interior=(landmark_map is not None),
        mesh_verts=verts,
    )

    print()
    print("=" * 60)
    print("DONE — verify with:")
    print(f"  gltf-transform inspect {out_path}")
    print(f"  # check Mesh primitive 의 targets count + extras.targetNames")
    print(f"  gltf-transform meshopt {out_path} {out_path.with_suffix('.meshopt.glb')}")
    print(f"  # 압축 후 디바이스 배포")
    return 0


if __name__ == "__main__":
    sys.exit(main())

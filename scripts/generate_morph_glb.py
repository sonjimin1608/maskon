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


def jaw_open_anatomical_delta(
    new_verts: np.ndarray,
    dup_orig_idx: list[int],
    seam_upper_orig_idx: list[int],
    landmark_map: dict,
    angle_deg: float = 25.0,
    dup_weight: float = 1.0,  # v9: 무시됨 (always 1.0). CLI 호환성 유지용
    hinge_anterior_offset_ratio: float = 0.108,
    translation_down_cm: float = 0.0,  # v10: anatomical face_height×0.25 만으로 충분
) -> np.ndarray:
    """Anatomically-correct jaw rotation morph delta (TMJ biomechanics 기반).

    References:
      - TMJ rotation center: ear tragus 보다 ~13mm anterior + 약간 medial
        (Bhattarai et al., NepJOL 2020 — cadaver study 평균 12.5±3.5mm)
      - Max jawOpen ≈ 25° rotation (50mm interincisal arc / ~120mm mandible)
        (NCBI StatPearls NBK538486; pure rotation phase first 20-25mm)
      - Linear Blend Skinning (LBS) jaw bone weight distribution:
        * chin/lower-lip: full weight (1.0)
        * lip corner: ~50% (natural lip stretch by Y-position smoothstep)
        * hinge_Y 위: 0 (anatomical jaw bone influence boundary)
      - ARKit jawOpen blendshape: weight scale 0~1, anatomical max

    Scale-invariant — anterior offset 은 절대값 대신 tragus_to_chin 거리의
    비율 (default 0.108 = 13mm / 120mm cadaver 평균 비율). 캐릭터 mesh 의
    임의 비례에도 자동 적응.

    Algorithm:
      1. Anatomical hinge: tragus landmark + (tragus_to_chin × 0.108) anterior
      2. Rodrigues rotation around hinge axis (hinge_l ↔ hinge_r)
      3. LBS weight = smoothstep_Y × smoothstep_X × smoothstep_Z (continuous,
         no sparse-landmark stretch artifact)
      4. Cut effect: dup 14 vertex weight 강제 (lower lip 따라감),
         upper seam original 8 vertex weight 0 (cut 분리 보장)
    """
    n_new = new_verts.shape[0]
    delta = np.zeros((n_new, 3), dtype=np.float64)

    lm_to_vert = landmark_map["landmark_to_vertex"]
    if lm_to_vert[234] < 0 or lm_to_vert[454] < 0 or lm_to_vert[152] < 0:
        print("  [warn] tragus(234/454) or chin(152) landmark missing → skip")
        return delta

    # Anatomical hinge = tragus + anterior offset (TMJ rotation center).
    # Scale-invariant: offset = tragus_to_chin × 0.108 (cadaver 비율).
    tragus_l = new_verts[lm_to_vert[234]].astype(np.float64)
    tragus_r = new_verts[lm_to_vert[454]].astype(np.float64)
    chin_tip = new_verts[lm_to_vert[152]].astype(np.float64)
    tragus_mid = (tragus_l + tragus_r) * 0.5
    tragus_to_chin = float(np.linalg.norm(chin_tip - tragus_mid))
    hinge_anterior_offset_m = tragus_to_chin * hinge_anterior_offset_ratio
    # +Z 가 FORWARD (trimesh axis)
    anterior = np.array([0.0, 0.0, hinge_anterior_offset_m], dtype=np.float64)
    hinge_l = tragus_l + anterior
    hinge_r = tragus_r + anterior

    hinge_mid = (hinge_l + hinge_r) * 0.5
    hinge_axis_vec = hinge_r - hinge_l
    hinge_axis_len = float(np.linalg.norm(hinge_axis_vec))
    if hinge_axis_len < 1e-6:
        print("  [warn] hinge L/R 동일 → skip")
        return delta
    hinge_axis = hinge_axis_vec / hinge_axis_len

    # Y plateau curve (anatomical jaw bone rigid body):
    #   - vertex Y <= y_plateau_high (chin ~ lower_lip_outer): weight 1.0
    #     ← jaw bone rigid body 전체 동시 변위
    #   - y_plateau_high < vertex Y < y_plateau_high + transition: smoothstep
    #     ← lip thickness 영역 (1.5cm narrow)
    #   - vertex Y >= y_plateau_high + transition: weight 0
    #     ← upper lip outer + 이마 영향 X (lip 분리 보장)
    # Anatomical 근거:
    #   - mandible 은 rigid bone — 회전 시 chin~ramus 전체 함께 (단순 smoothstep
    #     은 chin tip 만 stretch artifact)
    #   - lip 분리 = lower lip outer 가 jaw 따라 떨어지고 upper lip 은 안 움직임
    lower_lip_v = [
        lm_to_vert[li] for li in LANDMARK_INDICES.get("lower_lip", [])
        if lm_to_vert[li] >= 0
    ]
    upper_lip_v = [
        lm_to_vert[li] for li in LANDMARK_INDICES.get("upper_lip", [])
        if lm_to_vert[li] >= 0
    ]
    if lower_lip_v:
        y_plateau_high = float(new_verts[lower_lip_v, 1].mean())
    else:
        # fallback: mid_jaw
        y_plateau_high = (float(hinge_mid[1]) + float(chin_tip[1])) * 0.5

    # v9: transition_width 자동 측정 — archetype 별 입술 두께 자동 적응.
    # v8 ×1.5cm hardcoded 라 캐릭터 mesh (4x scale) / 사람 비례 mesh 모두 동일
    # transition → 두꺼운 입술 mesh 의 일부가 잘못된 weight 영역. v9 에서
    # upper_lip mean Y ↔ lower_lip mean Y 거리를 transition_width 로 사용
    # (= vermilion thickness 자동 측정).
    #
    # Anime / 동물 mesh (입술 두께 ≈ 0): transition 0 면 step function 처럼
    # hard boundary → jagged shear. mesh-relative minimum 보장
    # (= face_height × 0.025, 캐릭터별 자동 scale).
    mesh_metrics = compute_mesh_metrics(landmark_map, new_verts)
    min_transition = mesh_metrics["face_height"] * 0.025
    if upper_lip_v:
        measured = float(new_verts[upper_lip_v, 1].mean()) - y_plateau_high
        transition_width = max(measured, min_transition)
    else:
        transition_width = min_transition
    y_transition_top = y_plateau_high + transition_width
    t_y = np.clip(
        (y_transition_top - new_verts[:, 1].astype(np.float64)) / transition_width,
        0.0, 1.0,
    )
    weight_y = t_y * t_y * (3.0 - 2.0 * t_y)
    print(
        f"  lip thickness 자동: measured="
        f"{(float(new_verts[upper_lip_v, 1].mean()) - y_plateau_high)*100 if upper_lip_v else 0:.2f}cm "
        f"min(face_height×2.5%)={min_transition*100:.2f}cm "
        f"→ transition_width={transition_width*100:.2f}cm"
    )

    # v9: X falloff face width 2.0x (jawline 양 끝 = gonial angle 까지 강한 weight).
    # v8 ×1.2 smoothstep 라 jaw outer 양 옆 (gonial angle, ramus) 는 quadratic
    # falloff 로 weight 약함 → chin tip 만 떨어지고 jawline 안 따라옴.
    # v9: ×2.0 로 늘려 face oval 내부는 거의 weight 1.0 plateau, 어깨/측면만 falloff.
    jaw_half_width = abs(float(tragus_r[0]) - float(tragus_l[0])) * 0.5
    x_extent = max(jaw_half_width * 2.0, 1e-6)
    t_x = np.clip(
        1.0 - np.abs(new_verts[:, 0].astype(np.float64) - float(hinge_mid[0])) / x_extent,
        0.0, 1.0,
    )
    weight_x = t_x * t_x * (3.0 - 2.0 * t_x)

    # Z falloff: face front 만 — neck/back 회피
    z_chin = float(chin_tip[2])
    z_threshold = z_chin - 0.08  # chin Z - 8cm 부터 falloff
    z_falloff_width = 0.08
    t_z = np.clip(
        (new_verts[:, 2].astype(np.float64) - z_threshold) / z_falloff_width,
        0.0, 1.0,
    )
    weight_z = t_z * t_z * (3.0 - 2.0 * t_z)

    weight = weight_y * weight_x * weight_z

    # v10: Landmark-explicit jaw_rigid 폐기 (sparse 39점 weight 1.0 강제 = spike
    # artifact 원인). spatial continuous weight field 만 사용 — subdivide 4x dense
    # + smoothstep 이 continuous 변형 보장.
    #
    # Corner pin spatial smoothing — lip Y 영역 안 corner X 부근 weight 감쇠.
    # 결과: lower lip 가운데 weight 1.0, corner 78/308 weight 0 → lower lip 이
    # ㅡ → U 형태 자연 변형 (양 끝 pin, 가운데 down). 인체공학적 mouth open 일치.
    def _vert_set_from_landmarks(landmarks):
        return {int(lm_to_vert[li]) for li in landmarks if lm_to_vert[li] >= 0}

    corner_l_vi = int(lm_to_vert[78]) if lm_to_vert[78] >= 0 else -1
    corner_r_vi = int(lm_to_vert[308]) if lm_to_vert[308] >= 0 else -1
    if corner_l_vi >= 0 and corner_r_vi >= 0:
        x_corner_l = float(new_verts[corner_l_vi, 0])
        x_corner_r = float(new_verts[corner_r_vi, 0])
        x_corner_mid = (x_corner_l + x_corner_r) * 0.5
        half_corner = abs(x_corner_r - x_corner_l) * 0.5
        # corner X 까지 1.0 → corner X 부터 0 으로 smoothstep (corner 내부 30% 영역)
        corner_smooth_band = max(half_corner * 0.30, 1e-4)
        x_dist = np.abs(new_verts[:, 0].astype(np.float64) - x_corner_mid)
        t_corner = np.clip(
            (half_corner - x_dist) / corner_smooth_band,
            0.0, 1.0,
        )
        weight_corner = t_corner * t_corner * (3.0 - 2.0 * t_corner)
        # lip Y 영역 안에서만 corner pin 적용. chin / jaw 영역은 1.0 reset.
        lip_y_min = y_plateau_high - transition_width * 0.5
        lip_y_max = y_transition_top + transition_width * 0.5
        in_lip_y_band = (
            (new_verts[:, 1].astype(np.float64) >= lip_y_min) &
            (new_verts[:, 1].astype(np.float64) <= lip_y_max)
        )
        weight_corner_final = np.where(in_lip_y_band, weight_corner, 1.0)
        weight = weight * weight_corner_final
        print(
            f"  corner pin spatial: corner_X=[{x_corner_l:.4f},{x_corner_r:.4f}] "
            f"smooth_band={corner_smooth_band*100:.2f}cm "
            f"lip_Y_band=[{lip_y_min:.4f},{lip_y_max:.4f}]"
        )

    # Upper pin (안전망): upper inner seam + corners → weight 0 강제.
    # Y plateau 가 이미 upper lip 위쪽 잡지만 inner seam (cut 의 upper 쪽) 은
    # Y position 이 lower lip 가까워서 spatial weight 가 부분 있을 수 있음 → 0 강제.
    upper_pin_verts = _vert_set_from_landmarks(LIP_OUTER_UPPER_LANDMARKS)
    upper_pin_verts |= _vert_set_from_landmarks(LIP_INNER_UPPER_LANDMARKS)
    upper_pin_verts |= _vert_set_from_landmarks(LIP_CORNER_LANDMARKS)
    if upper_pin_verts:
        weight[np.array(sorted(upper_pin_verts), dtype=np.int64)] = 0.0

    # Cut effect — dup vertex (inner seam lower 복제본) → mandible 따라감.
    # v9: dup_weight 인자 무시, 항상 1.0 (양 끝 pin + corners pin 으로 cut 형태
    # 결정. dup smoothing 의미 없음).
    n_orig = n_new - len(dup_orig_idx)
    if len(dup_orig_idx) > 0:
        dup_new_idx = np.arange(n_orig, n_new, dtype=np.int64)
        weight[dup_new_idx] = 1.0

    # Upper seam original (cut 의 upper 쪽) 안전망 — 이미 upper_pin_verts 의
    # LIP_INNER_UPPER 와 중복이지만 명시적 0 보장.
    if seam_upper_orig_idx:
        weight[np.array(seam_upper_orig_idx, dtype=np.int64)] = 0.0

    # v10: chin DOWN/BACKWARD 공식 mesh-relative.
    # v9: mandible_length = chin_tip ↔ tragus_mid 거리 × sin(angle).
    #     tragus 는 귀 옆 (anatomical mandible 보다 김) → character mesh 의
    #     23cm 인데 anatomical 사람 12cm 가정 → 변위 과도 (9.7cm chin DOWN).
    # v10: face_height × ARKit jawOpen ratio 사용.
    #     사람 face_height ≈ 20cm, anatomical chin DOWN ≈ 5cm (interincisal 5cm
    #     + chin 추가 ~1cm) → ratio 0.25. character mesh 가 face_height × 0.25
    #     로 자동 적응 (archetype 무관).
    angle_rad = np.deg2rad(angle_deg)
    face_height = mesh_metrics["face_height"]
    # 25° 가 anatomical max. user 가 다른 각도 주면 ratio 도 scale.
    # ratio_at_25 = 0.25; 다른 각도면 sin(angle) / sin(25°) 비례.
    angle_scale = float(np.sin(angle_rad)) / float(np.sin(np.deg2rad(25.0)))
    chin_down_m = face_height * 0.25 * angle_scale
    chin_backward_m = face_height * 0.05 * angle_scale  # backward 는 작음 (anatomical)
    mandible_length = float(np.linalg.norm(chin_tip - tragus_mid))  # log 용

    delta = np.zeros((n_new, 3), dtype=np.float64)
    delta[:, 1] = -weight * chin_down_m  # -Y = trimesh DOWN
    delta[:, 2] = -weight * chin_backward_m  # -Z = trimesh BACKWARD

    # translation_down_cm 인자 — 사용자 manual tune 으로 anatomical magnitude 보강
    if translation_down_cm != 0.0:
        delta[:, 1] += -weight * (translation_down_cm / 100.0)

    # 좌표 디버그 (다음 iteration 보정 결정용)
    chin_v_rel = chin_tip - hinge_mid
    n_moved = int((np.linalg.norm(delta, axis=1) > 1e-6).sum())
    disps_cm = np.linalg.norm(delta, axis=1) * 100
    chin_disp_cm = float(disps_cm[lm_to_vert[152]])
    chin_delta_trimesh = delta[lm_to_vert[152]]
    print(
        f"  jaw anatomical (linear LBS): angle={angle_deg:.1f}° "
        f"mandible={mandible_length*100:.1f}cm "
        f"target chin DOWN={chin_down_m*100:.2f}cm BACKWARD={chin_backward_m*100:.2f}cm "
        f"+ trans_extra={translation_down_cm:.1f}cm"
    )
    print(
        f"    chin delta (trimesh, w=1.0 target) = ({chin_delta_trimesh[0]*100:.2f}, "
        f"{chin_delta_trimesh[1]*100:.2f}, {chin_delta_trimesh[2]*100:.2f})cm "
        f"[target: -Y DOWN, -Z BACKWARD]"
    )
    print(
        f"    {n_moved:,} verts moved, max disp={disps_cm.max():.2f}cm chin_tip={chin_disp_cm:.2f}cm"
    )
    return delta


# Phase 2 v3 legacy alias (이전 호출자 호환). 새 호출은 jaw_open_anatomical_delta 사용.
jaw_open_rotation_delta = jaw_open_anatomical_delta


def jaw_open_direct_delta(
    new_verts: np.ndarray,
    dup_orig_idx: list[int],
    seam_upper_orig_idx: list[int],
    landmark_map: dict,
    magnitude_cm: float,
) -> np.ndarray:
    """Phase 2 jawOpen morph delta — RBF 우회한 직접 정의.

    이유: dup vertex 와 원본 vertex 가 동일 위치라 RBF 가 weighted-avg 시 cancel out.
    cut 결과 자체가 mesh hole 을 만들도록 직접 설정해야 한다.

    Strategy:
      - dup vertex 전체: mesh -Y (visual DOWN) — lower face 가 아래로 떨어져 hole 형성
      - upper seam 원본 vertex: mesh +Y small — upper lip 살짝 들림 (입 위쪽 살짝 열림)
      - chin 영역 (landmark 152 주변): chin tip 까지 gradient -Y (jaw 의 회전 시뮬)

    Returns: (N_new, 3) float delta.
    """
    n_new = new_verts.shape[0]
    n_orig = n_new - len(dup_orig_idx)
    mag = magnitude_cm / 100.0
    delta = np.zeros((n_new, 3), dtype=np.float64)

    # 1. dup vertex 전체 (lower seam side): -Y full magnitude
    dup_new_idx = np.arange(n_orig, n_new, dtype=np.int64)
    delta[dup_new_idx, 1] = -mag * 1.0

    # 2. upper seam 원본: +Y * 0.2 (살짝 위로)
    if seam_upper_orig_idx:
        delta[np.array(seam_upper_orig_idx, dtype=np.int64), 1] = +mag * 0.2

    # 3. chin gradient — jaw hinge → chin tip 까지 -Y, chin tip 에 max
    lm_to_vert = landmark_map["landmark_to_vertex"]
    chin_tip_vi = lm_to_vert[152]
    hinge_l_vi = lm_to_vert[234]
    hinge_r_vi = lm_to_vert[454]
    if chin_tip_vi >= 0 and hinge_l_vi >= 0 and hinge_r_vi >= 0:
        chin_tip = new_verts[chin_tip_vi]
        hinge_center = (new_verts[hinge_l_vi] + new_verts[hinge_r_vi]) * 0.5
        chin_to_hinge = float(np.linalg.norm(chin_tip - hinge_center))
        # chin landmark anchor vertex 들에만 gradient (lower_lip / seam 제외 — 이미 처리됨)
        chin_targets = set(landmark_anchor_vertices(landmark_map, "chin"))
        chin_targets -= set(seam_upper_orig_idx)
        chin_targets -= set(dup_orig_idx)  # 원본 seam idx 제거
        for vi in chin_targets:
            d = float(np.linalg.norm(new_verts[vi] - chin_tip))
            factor = max(0.0, 1.0 - d / chin_to_hinge)
            new_y = -mag * 0.8 * factor
            # min — 이미 다른 effect 가 있으면 더 깊은 쪽 (-Y 큰) 우선
            delta[vi, 1] = min(delta[vi, 1], new_y)
    return delta


def compute_mesh_metrics(landmark_map: dict, full_verts: np.ndarray) -> dict:
    """Mesh 자동 측정 — archetype 마다 다른 face 크기/비례 자동 대응.

    Returns dict with keys (meters, mesh coordinates):
      lip_width:    landmark 78↔308 X 거리 (입꼬리 사이)
      lip_height:   landmark 0↔17 Y 거리 (lip top↔bottom)
      face_width:   landmark 234↔454 X 거리 (tragus 사이)
      face_height:  landmark 10↔152 Y 거리 (이마↔턱)
      brow_to_eye:  landmark 105↔159 Y 거리 (left brow↔upper eyelid)
    fallback 값 = 사람 평균 (lip_width=4cm 등). landmark 누락 시 사용.
    """
    lm_to_vert = landmark_map["landmark_to_vertex"]
    def _dist_1d(a: int, b: int, axis: int) -> float:
        if lm_to_vert[a] < 0 or lm_to_vert[b] < 0:
            return None
        return abs(float(full_verts[lm_to_vert[a], axis] - full_verts[lm_to_vert[b], axis]))
    metrics = {
        "lip_width":   _dist_1d(78, 308, 0)  or 0.04,
        "lip_height":  _dist_1d(0, 17, 1)    or 0.015,
        "face_width":  _dist_1d(234, 454, 0) or 0.15,
        "face_height": _dist_1d(10, 152, 1)  or 0.20,
        "brow_to_eye": _dist_1d(105, 159, 1) or 0.025,
    }
    return metrics


def build_anchor_displacement_landmark(
    anchor_idx: np.ndarray,
    anchor_pos: np.ndarray,
    landmark_map: dict,
    control_name: str,
    magnitude_cm: float = 3.0,  # legacy, expression_intensity 로 대체
    full_verts: np.ndarray = None,
    expression_intensity: float = 1.0,
    mesh_metrics: dict = None,
) -> np.ndarray:
    """Anatomical landmark 기반 displacement (Spike D 산출 사용).

    Scale-invariant: 변위 = mesh_metric × anatomical_ratio × expression_intensity
    각 control 의 anatomical ratio 는 ARKit blendshape spec / FACS reference 기반.
    archetype 마다 다른 face 크기/비례 자동 대응 (manual tune 불필요).

    Axis 매핑 (디바이스 검증):
      visual UP   (world +Y) → mesh -Z
      visual DOWN (world -Y) → mesh +Z
      visual FORWARD (world -Z, toward viewer) → mesh +Y (캐릭터 입체)
      visual L/R (world ±X) → mesh ±X (그대로)
    Subject's LEFT 측 = mesh X NEGATIVE.
    """
    disp = np.zeros_like(anchor_pos)
    if mesh_metrics is None and full_verts is not None:
        mesh_metrics = compute_mesh_metrics(landmark_map, full_verts)
    if mesh_metrics is None:
        # full fallback — 사람 평균
        mesh_metrics = {
            "lip_width": 0.04, "lip_height": 0.015, "face_width": 0.15,
            "face_height": 0.20, "brow_to_eye": 0.025,
        }
    LW = mesh_metrics["lip_width"]
    LH = mesh_metrics["lip_height"]
    FW = mesh_metrics["face_width"]
    BE = mesh_metrics["brow_to_eye"]
    I = expression_intensity  # global multiplier (default 1.0)

    # ⚠️ Subject's LEFT 측 = mesh X NEGATIVE (landmark 61 vertex at X=-0.055).
    #    OUTWARD 이동 (subject's perspective) = away from face center
    #    → subject's left:  mesh -X (more negative)
    #    → subject's right: mesh +X (more positive)
    #    INWARD (frown 안쪽으로) 은 반대 부호.
    # v10: ratio 강화 (사용자 "smile/frown 너무 작다" feedback).
    # smile outward 0.20 → 0.40, up 0.50 → 0.80
    # frown inward 0.08 → 0.20, down 0.80 → 1.20
    # pucker forward 0.50 → 0.80
    # 단 ARKit weight 1.0 시 max — ExpressionControlCalibrator 가 정상 표정 0.3~0.7
    # 로 매핑하므로 평상 표정에서 자연스러운 visible 변형.
    if control_name == "jawOpen":
        # vertex morph 0 — jaw rotation 은 jaw_open_anatomical_delta 가 처리 (cut + LBS)
        pass
    elif control_name == "smileLeft":
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_left_corner")
        disp[m, 0] = -LW * 0.40 * I  # subject's left = mesh -X, OUTWARD (v10: 0.20→0.40)
        disp[m, 2] = -LH * 0.80 * I  # visual UP = mesh -Z (v10: 0.50→0.80)
    elif control_name == "smileRight":
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_right_corner")
        disp[m, 0] = +LW * 0.40 * I  # subject's right = mesh +X, OUTWARD
        disp[m, 2] = -LH * 0.80 * I
    elif control_name == "frown":
        m_l = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_left_corner")
        m_r = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_right_corner")
        disp[m_l, 0] = +LW * 0.20 * I  # inward (v10: 0.08→0.20)
        disp[m_l, 2] = +LH * 1.20 * I  # visual DOWN (v10: 0.80→1.20)
        disp[m_r, 0] = -LW * 0.20 * I
        disp[m_r, 2] = +LH * 1.20 * I
    elif control_name == "pucker":
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "lip_outer_full")
        disp[m, 1] = +LW * 0.80 * I  # FORWARD (v10: 0.50→0.80)
    elif control_name == "browDownLeft":
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "brow_left")
        disp[m, 0] = +FW * 0.02 * I  # inward (subject's left → mesh +X toward center)
        disp[m, 2] = +BE * 0.60 * I  # visual DOWN = mesh +Z
    elif control_name == "browDownRight":
        m = landmark_vertex_set_in_anchors(landmark_map, anchor_idx, "brow_right")
        disp[m, 0] = -FW * 0.02 * I
        disp[m, 2] = +BE * 0.60 * I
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


# ─── Phase 2: lip seam mesh cut (실제 입 벌어짐) ───────────────────────────────
# MediaPipe inner-lip ring 의 landmark.
#   - inner upper: 13(중앙) 81/82/311/312, 271/272 측면, 80/191/415/310 모서리쪽
#   - inner lower: 14(중앙) 87/178/317/402, 88/95/318/324 측면
#   - corner 78/308 은 upper/lower 가 공유 → 분리 시 skip (split 불가)
LIP_INNER_UPPER_LANDMARKS = [13, 81, 82, 311, 312, 271, 272, 80, 191, 415, 310]
LIP_INNER_LOWER_LANDMARKS = [14, 87, 178, 317, 402, 88, 95, 318, 324]
# outer ring — visible lip vermilion border (lip color line outer edge)
LIP_OUTER_UPPER_LANDMARKS = [0, 11, 12, 37, 39, 40, 185, 267, 269, 270, 409]
LIP_OUTER_LOWER_LANDMARKS = [17, 84, 181, 91, 146, 314, 405, 321, 375]
LIP_CORNER_LANDMARKS = [78, 308]


def subdivide_lower_face(
    verts: np.ndarray,
    faces: np.ndarray,
    landmark_map: dict,
    extra_attrs: dict | None = None,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """하관 region (hinge_mid_Y 아래) face 들을 1 level Loop subdivide.

    vertex density 증가로 morph weight gradient 가 smooth 분포 → mesh shear/
    zigzag artifact 감소. lip 분리 / jaw 변형 자연성 개선.

    Region: face 의 3 vertex 중 하나라도 hinge_mid_Y 보다 아래면 subdivide.
    Boundary face (non-jaw region) 는 trimesh 가 T-junction 자동 split.

    Vertex attributes (NORMAL/TEXCOORD_0/TANGENT) 자동 interpolation (linear
    midpoint). NORMAL 은 후 renormalize. landmark_to_vertex idx 는 original
    vertex (0~n_orig-1) 보존 — landmark 매핑 영향 없음.
    """
    import trimesh.remesh
    lm_to_vert = landmark_map["landmark_to_vertex"]
    if lm_to_vert[234] < 0 or lm_to_vert[454] < 0:
        print("  [warn] tragus landmark missing → subdivide skip")
        return verts, faces, (extra_attrs or {})

    tragus_l_y = float(verts[lm_to_vert[234], 1])
    tragus_r_y = float(verts[lm_to_vert[454], 1])
    hinge_y = (tragus_l_y + tragus_r_y) * 0.5

    vertex_in_jaw = verts[:, 1] < hinge_y
    face_in_jaw = vertex_in_jaw[faces].any(axis=1)
    jaw_face_idx = np.where(face_in_jaw)[0]

    if len(jaw_face_idx) == 0:
        print("  [warn] no jaw faces found → subdivide skip")
        return verts, faces, (extra_attrs or {})

    vertex_attrs = {k: np.asarray(v) for k, v in (extra_attrs or {}).items()}

    new_verts, new_faces, new_attrs = trimesh.remesh.subdivide(
        vertices=np.asarray(verts, dtype=np.float64),
        faces=np.asarray(faces, dtype=np.int64),
        face_index=jaw_face_idx,
        vertex_attributes=vertex_attrs,
    )

    # NORMAL renormalize (midpoint linear interpolate → unit length 보장 X)
    if "NORMAL" in new_attrs:
        n = np.asarray(new_attrs["NORMAL"], dtype=np.float32)
        norms = np.linalg.norm(n, axis=1, keepdims=True)
        norms = np.where(norms < 1e-6, 1.0, norms)
        new_attrs["NORMAL"] = (n / norms).astype(np.float32)

    print(
        f"  subdivide lower face: {len(jaw_face_idx):,}/{len(faces):,} jaw faces "
        f"(Y < {hinge_y:.3f})"
    )
    print(
        f"    {verts.shape[0]:,} → {new_verts.shape[0]:,} verts "
        f"(+{new_verts.shape[0] - verts.shape[0]} midpoints), "
        f"{faces.shape[0]:,} → {new_faces.shape[0]:,} faces"
    )

    new_verts = np.asarray(new_verts, dtype=np.float32)
    new_faces = np.asarray(new_faces, dtype=np.int64)
    return new_verts, new_faces, new_attrs


def cut_lip_seam_core(
    verts: np.ndarray,
    faces: np.ndarray,
    landmark_map: dict,
    extra_attrs: dict | None = None,
) -> tuple[np.ndarray, np.ndarray, dict, list[int], list[int]]:
    """입술 inner seam 의 vertex 를 복제해 upper/lower 분리.

    Tripo 출력 mesh 는 closed-mouth (입술 inner top/bottom 이 같은 vertex 로 봉합).
    이 함수는 seam vertex 들을 복제해 upper triangle 들은 원본 vertex 를, lower
    triangle 들은 복제 vertex 를 사용하게 만든다. 이렇게 분리된 vertex 들에
    jawOpen morph 가 +Y/-Y 로 적용되면 실제 mesh hole 이 형성된다.

    Args:
        verts:       (N, 3) float32 vertex positions.
        faces:       (F, 3) int face indices.
        landmark_map: spike_d 출력 dict (landmark_to_vertex 가짐).
        extra_attrs: optional dict of {name: (N, k) array} for NORMAL/TEXCOORD_0
                     같이 복제할 vertex attribute.

    Returns:
        new_verts:      (N + n_dup, 3) — 원본 + 복제본
        new_faces:      (F, 3) — lower triangle 의 seam idx 가 dup idx 로 교체됨
        new_extras:     extra_attrs 도 동일하게 확장
        dup_orig_idx:   복제된 원본 vertex index 리스트 (len == n_dup)
        seam_upper_idx: upper seam 원본 vertex idx 리스트 (jawOpen morph 용)
    """
    lm_to_vert = landmark_map["landmark_to_vertex"]

    # v9: 입술 안쪽 mouth slit (inner ring) 만 cut.
    # - corner 78/308 은 lip 좌우 끝 = 양 끝 pin (분리 불가, weight 0 으로 anchored)
    # - outer ring (vermilion border) 은 cut 금지 — cut 하면 입술 visible 표면이
    #   두 조각으로 쪼개져 lower outer 가 spike 처럼 늘어남 (v8 artifact 의 원인).
    # - 입술 형태는 rigid 유지, 입술 안쪽 line 에서만 분리. lower lip 자체는
    #   mandible LBS 의 일부로 통째 변위 (jaw_open_anatomical_delta 의 explicit weight).
    corner_verts = {int(lm_to_vert[li]) for li in LIP_CORNER_LANDMARKS if lm_to_vert[li] >= 0}
    upper_landmarks = LIP_INNER_UPPER_LANDMARKS
    lower_landmarks = LIP_INNER_LOWER_LANDMARKS
    upper_seam = {
        int(lm_to_vert[li]) for li in upper_landmarks if lm_to_vert[li] >= 0
    } - corner_verts
    lower_seam = {
        int(lm_to_vert[li]) for li in lower_landmarks if lm_to_vert[li] >= 0
    } - corner_verts
    seam_verts = upper_seam | lower_seam
    print(
        f"  seam vertex set: {len(seam_verts)} (upper={len(upper_seam)} lower={len(lower_seam)} "
        f"corners={len(corner_verts)} 제외)"
    )

    # 2. upper/lower lip 영역 mean Y (face classifier 기준)
    upper_lip_ring = LANDMARK_INDICES["upper_lip"]
    lower_lip_ring = LANDMARK_INDICES["lower_lip"]
    upper_v = [lm_to_vert[li] for li in upper_lip_ring if lm_to_vert[li] >= 0]
    lower_v = [lm_to_vert[li] for li in lower_lip_ring if lm_to_vert[li] >= 0]
    upper_mean_y = float(verts[upper_v, 1].mean())
    lower_mean_y = float(verts[lower_v, 1].mean())
    print(f"  upper_lip_mean_Y={upper_mean_y:.4f}  lower_lip_mean_Y={lower_mean_y:.4f}")
    if upper_mean_y <= lower_mean_y:
        # 안전망 — axis 가정 위배 시 fail-fast
        raise RuntimeError(
            f"mesh axis 가정 위배: upper Y({upper_mean_y}) <= lower Y({lower_mean_y}). "
            "mesh +Y = visual UP 가 깨졌으므로 cut 알고리즘 신뢰 불가"
        )

    # 3. 각 seam-incident face 를 upper/lower 로 분류
    seam_set = seam_verts
    seam_arr = np.fromiter(seam_set, dtype=np.int64)
    face_has_seam = np.isin(faces, seam_arr).any(axis=1)
    seam_face_idx = np.flatnonzero(face_has_seam)

    # centroid Y 가 upper_mean_y 보다 lower_mean_y 보다 가까운지로 결정
    centroid_y = verts[faces[seam_face_idx], 1].mean(axis=1)
    is_upper_face = np.abs(centroid_y - upper_mean_y) <= np.abs(centroid_y - lower_mean_y)
    upper_face_idx = seam_face_idx[is_upper_face]
    lower_face_idx = seam_face_idx[~is_upper_face]
    print(
        f"  seam-incident faces: total={len(seam_face_idx)} "
        f"upper={len(upper_face_idx)} lower={len(lower_face_idx)}"
    )

    # 4. seam vertex 복제. 원본 = upper face 사용, dup = lower face 사용.
    dup_orig_idx = sorted(seam_set)  # 정렬된 원본 vertex 리스트
    n_orig = verts.shape[0]
    orig_to_dup = {orig: n_orig + i for i, orig in enumerate(dup_orig_idx)}

    new_faces = faces.copy()
    # lower face 의 seam vertex 참조를 dup idx 로 교체
    for fi in lower_face_idx:
        for k in range(3):
            v = int(new_faces[fi, k])
            if v in orig_to_dup:
                new_faces[fi, k] = orig_to_dup[v]

    # 5. POSITION + extra attributes 복제
    dup_idx_arr = np.array(dup_orig_idx, dtype=np.int64)
    new_verts = np.vstack([verts, verts[dup_idx_arr]])
    new_extras: dict[str, np.ndarray] = {}
    if extra_attrs:
        for k, arr in extra_attrs.items():
            new_extras[k] = np.concatenate([arr, arr[dup_idx_arr]], axis=0)

    # 6. upper seam original idx 리스트 — jawOpen morph 에서 +Y 로 anchor 설정 시 사용.
    seam_upper_idx = sorted(upper_seam)
    return new_verts, new_faces, new_extras, dup_orig_idx, seam_upper_idx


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

    # Phase 2: plane Z 는 lip_outer_full 의 min Z (입술 가장 뒤, mouth interior 쪽).
    # hole backdrop 역할 — lip 보다 더 안쪽에 위치해야 입 벌렸을 때 hole 너머로 보임.
    lip_full_pos = verts[lip_full_v_idx].astype(np.float64)
    lip_full_min_z = float(lip_full_pos[:, 2].min())
    lip_full_max_z = float(lip_full_pos[:, 2].max())
    print(
        f"  lip outer-only bbox: X=[{lip_min[0]:.3f},{lip_max[0]:.3f}] "
        f"Y=[{lip_min[1]:.3f},{lip_max[1]:.3f}] "
        f"Z=[{lip_min[2]:.3f},{lip_max[2]:.3f}]"
    )
    print(f"  lip full Z range (incl. seam): [{lip_full_min_z:.3f}, {lip_full_max_z:.3f}]")

    # 2. Plane 은 mesh X-Y plane (constant Z) — normal = mesh +Z = face front direction.
    # Phase 2: lip 가장 뒤 (min Z) 보다 0.5cm 더 안쪽 → hole 뒤에서 backdrop 역할.
    plane_z = lip_full_min_z - 0.005  # 0.5cm 안쪽 (lip 뒤 — hole backdrop)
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
    # Phase 1 v17 패턴 — plane verts 는 trimesh axis 그대로 inject. mouth_interior_node
    # 의 rotation=None 이라 Filament 가 그대로 사용 → final = trimesh axis (head mesh 와 동일 좌표계).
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


# ─── GLB raw accessor I/O (pygltflib 보조) ────────────────────────────────────
_COMPONENT_DTYPE = {
    5120: np.int8,   # BYTE
    5121: np.uint8,  # UNSIGNED_BYTE
    5122: np.int16,  # SHORT
    5123: np.uint16, # UNSIGNED_SHORT
    5125: np.uint32, # UNSIGNED_INT
    5126: np.float32, # FLOAT
}
_TYPE_COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


# GLB 의 root node 가 [+90° X-rotation] quaternion ([sqrt(0.5), 0, 0, sqrt(0.5)]) 을 가져
# 라이브러리 (trimesh) 가 verts 를 자동 transform 한 결과: trimesh_y = -raw_z, trimesh_z = raw_y.
# 우리 알고리즘 (cut_lip_seam_core 등) 은 trimesh-style 좌표 가정 (Y=UP, Z=FORWARD) 으로 작성됐고
# Phase 1 까지 그렇게 동작 통과. 그래서 _read_accessor 결과 (raw) 를 항상 _trimesh_axis 로
# 변환해 사용, GLB write 시 _raw_axis 로 원복.
def _trimesh_axis(arr: np.ndarray) -> np.ndarray:
    """raw GLB POSITION/NORMAL/displacement → trimesh-style (+90° X-rotated)."""
    if arr.size == 0:
        return arr
    if arr.ndim == 1:
        x, y, z = arr
        return np.array([x, -z, y], dtype=arr.dtype)
    return np.ascontiguousarray(
        np.column_stack([arr[:, 0], -arr[:, 2], arr[:, 1]]).astype(arr.dtype, copy=False)
    )


def _raw_axis(arr: np.ndarray) -> np.ndarray:
    """trimesh-style → raw GLB (-90° X-rotation, inverse of _trimesh_axis)."""
    if arr.size == 0:
        return arr
    if arr.ndim == 1:
        x, y, z = arr
        return np.array([x, z, -y], dtype=arr.dtype)
    return np.ascontiguousarray(
        np.column_stack([arr[:, 0], arr[:, 2], -arr[:, 1]]).astype(arr.dtype, copy=False)
    )


def _read_accessor(gltf, bin_blob: bytes, acc_idx: int) -> np.ndarray:
    """gltf accessor 의 raw 데이터 → numpy array. interleaved layout 지원.

    sparse accessor 는 지원 안 함.
    """
    acc = gltf.accessors[acc_idx]
    bv = gltf.bufferViews[acc.bufferView]
    dtype = _COMPONENT_DTYPE[acc.componentType]
    n_comp = _TYPE_COMPONENTS[acc.type]
    bv_offset = bv.byteOffset or 0
    acc_offset = acc.byteOffset or 0
    elem_size = np.dtype(dtype).itemsize * n_comp
    stride = bv.byteStride or elem_size
    start = bv_offset + acc_offset

    if stride == elem_size:
        # packed
        raw = bin_blob[start : start + acc.count * elem_size]
        arr = np.frombuffer(raw, dtype=dtype, count=acc.count * n_comp)
        if n_comp > 1:
            arr = arr.reshape(acc.count, n_comp)
        return arr

    # interleaved — 각 element 가 stride bytes 간격으로 배치, 첫 elem_size bytes 사용
    if stride < elem_size:
        raise RuntimeError(f"accessor {acc_idx}: stride {stride} < element size {elem_size}")
    total_bytes = acc.count * stride
    raw = np.frombuffer(bin_blob[start : start + total_bytes], dtype=np.uint8)
    raw = raw.reshape(acc.count, stride)
    elem_bytes = np.ascontiguousarray(raw[:, :elem_size])
    out = elem_bytes.view(dtype)
    if n_comp > 1:
        out = out.reshape(acc.count, n_comp)
    else:
        out = out.reshape(acc.count)
    return out.copy()


def _append_accessor(
    gltf, bin_blob: bytearray, data: np.ndarray, component_type: int,
    type_str: str, target: int | None = None,
    add_min_max: bool = True,
) -> int:
    """data 를 bin_blob 끝에 append + BufferView/Accessor 추가. 새 accessor idx 반환."""
    from pygltflib import BufferView, Accessor
    pad = (4 - (len(bin_blob) % 4)) % 4
    if pad:
        bin_blob.extend(b"\x00" * pad)
    offset = len(bin_blob)
    buf = data.tobytes()
    bin_blob.extend(buf)
    bv_idx = len(gltf.bufferViews)
    gltf.bufferViews.append(
        BufferView(buffer=0, byteOffset=offset, byteLength=len(buf), target=target)
    )
    acc_idx = len(gltf.accessors)
    kwargs = dict(
        bufferView=bv_idx,
        componentType=component_type,
        count=data.shape[0] if data.ndim >= 1 else len(data),
        type=type_str,
    )
    if add_min_max and data.ndim == 2 and component_type == 5126:
        kwargs["min"] = data.min(axis=0).tolist()
        kwargs["max"] = data.max(axis=0).tolist()
    elif add_min_max and data.ndim == 1 and component_type == 5126:
        kwargs["min"] = [float(data.min())]
        kwargs["max"] = [float(data.max())]
    gltf.accessors.append(Accessor(**kwargs))
    return acc_idx


def apply_mesh_cut_to_glb_primitive(
    gltf, bin_blob: bytearray, landmark_map: dict,
    apply_subdivide: bool = False,
) -> tuple[np.ndarray, np.ndarray, list[int], list[int]]:
    """첫 mesh primitive 의 POSITION/NORMAL/TEXCOORD_0/indices 를 cut_lip_seam 적용본으로 교체.

    Returns:
        new_verts, new_faces, dup_orig_idx, seam_upper_idx
    """
    from pygltflib import UNSIGNED_INT, UNSIGNED_SHORT, FLOAT, VEC2, VEC3, SCALAR

    if not gltf.meshes or not gltf.meshes[0].primitives:
        raise RuntimeError("mesh primitive 없음")
    primitive = gltf.meshes[0].primitives[0]

    # 기존 accessor 데이터 읽기 (raw axis) → trimesh axis 변환
    raw_pos = _read_accessor(gltf, bytes(bin_blob), primitive.attributes.POSITION).astype(np.float32, copy=True)
    pos = _trimesh_axis(raw_pos)
    extra_attrs: dict[str, np.ndarray] = {}
    if primitive.attributes.NORMAL is not None:
        raw_n = _read_accessor(gltf, bytes(bin_blob), primitive.attributes.NORMAL).astype(np.float32, copy=True)
        extra_attrs["NORMAL"] = _trimesh_axis(raw_n)
    if primitive.attributes.TEXCOORD_0 is not None:
        # UV 는 axis 변환 X
        extra_attrs["TEXCOORD_0"] = _read_accessor(gltf, bytes(bin_blob), primitive.attributes.TEXCOORD_0).astype(np.float32, copy=True)
    if primitive.attributes.TANGENT is not None:
        # TANGENT 는 VEC4 (xyz + bitangent sign). xyz 만 trimesh axis 변환, w 는 그대로.
        raw_t = _read_accessor(gltf, bytes(bin_blob), primitive.attributes.TANGENT).astype(np.float32, copy=True)
        xyz = _trimesh_axis(raw_t[:, :3])
        extra_attrs["TANGENT"] = np.column_stack([xyz, raw_t[:, 3:4]]).astype(np.float32, copy=False)

    if primitive.indices is None:
        raise RuntimeError("primitive.indices 없음 — non-indexed mesh 미지원")
    idx_flat = _read_accessor(gltf, bytes(bin_blob), primitive.indices).astype(np.int64, copy=True).reshape(-1)
    if idx_flat.shape[0] % 3 != 0:
        raise RuntimeError(f"indices count {idx_flat.shape[0]} not divisible by 3")
    faces = idx_flat.reshape(-1, 3)
    print(f"  primitive 0: {pos.shape[0]:,} verts, {faces.shape[0]:,} faces, extras={list(extra_attrs.keys())}")

    # Subdivide lower face region (option) — vertex density 증가로 mesh shear 감소
    if apply_subdivide:
        pos, faces, extra_attrs = subdivide_lower_face(pos, faces, landmark_map, extra_attrs)

    new_verts, new_faces, new_extras, dup_orig_idx, seam_upper_idx = cut_lip_seam_core(
        pos, faces, landmark_map, extra_attrs
    )
    n_new = new_verts.shape[0]

    # 새 POSITION accessor — trimesh axis → raw axis 변환 후 inject
    raw_new_pos = _raw_axis(new_verts).astype(np.float32, copy=False)
    new_pos_acc = _append_accessor(
        gltf, bin_blob, raw_new_pos, FLOAT, VEC3, target=34962
    )
    primitive.attributes.POSITION = new_pos_acc

    # 새 NORMAL / TEXCOORD_0 / TANGENT accessor
    if "NORMAL" in new_extras:
        raw_new_n = _raw_axis(new_extras["NORMAL"]).astype(np.float32, copy=False)
        acc = _append_accessor(
            gltf, bin_blob, raw_new_n, FLOAT, VEC3, target=34962, add_min_max=False,
        )
        primitive.attributes.NORMAL = acc
    if "TEXCOORD_0" in new_extras:
        acc = _append_accessor(
            gltf, bin_blob, new_extras["TEXCOORD_0"].astype(np.float32, copy=False),
            FLOAT, VEC2, target=34962, add_min_max=False,
        )
        primitive.attributes.TEXCOORD_0 = acc
    if "TANGENT" in new_extras:
        from pygltflib import VEC4
        # TANGENT: xyz axis 변환, w 그대로
        tan = new_extras["TANGENT"]
        raw_xyz = _raw_axis(tan[:, :3])
        raw_tan = np.column_stack([raw_xyz, tan[:, 3:4]]).astype(np.float32, copy=False)
        acc = _append_accessor(
            gltf, bin_blob, raw_tan, FLOAT, VEC4, target=34962, add_min_max=False,
        )
        primitive.attributes.TANGENT = acc

    # 새 indices accessor — n_new <= 65535 면 UNSIGNED_SHORT, 아니면 UNSIGNED_INT
    flat = new_faces.reshape(-1)
    if n_new <= 65535:
        idx_data = flat.astype(np.uint16, copy=False)
        idx_ct = UNSIGNED_SHORT
    else:
        idx_data = flat.astype(np.uint32, copy=False)
        idx_ct = UNSIGNED_INT
    new_idx_acc = _append_accessor(
        gltf, bin_blob, idx_data, idx_ct, SCALAR, target=34963, add_min_max=False,
    )
    primitive.indices = new_idx_acc

    print(f"  cut applied: {pos.shape[0]:,} → {n_new:,} verts (+{len(dup_orig_idx)} dup)")
    return new_verts, new_faces, dup_orig_idx, seam_upper_idx


# ─── pygltflib 기반 morph target injection ───────────────────────────────────
def inject_morph_targets(
    in_glb_path: Path,
    out_glb_path: Path,
    target_deltas: list[np.ndarray],
    target_names: list[str],
    landmark_map: dict = None,
    add_mouth_interior: bool = False,
    mesh_verts: np.ndarray = None,
    apply_cut: bool = False,
    apply_subdivide: bool = False,
) -> None:
    """입력 GLB 의 첫 mesh primitive 에 morph target 들을 주입.

    각 target_delta 는 (N, 3) float32 displacement vector. mesh 의 vertex count 일치 필요.

    Phase 2: apply_cut=True 면 cut_lip_seam_core 가 GLB primitive 의 POSITION/indices/
    NORMAL/TEXCOORD 를 교체 후 morph target accessor 추가. target_deltas 는 cut 후
    vertex count (N + n_dup) 와 일치해야 한다.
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

    bin_blob = bytearray(gltf.binary_blob())
    initial_bin_len = len(bin_blob)
    print(f"  base bin: {initial_bin_len:,} bytes")

    if apply_cut and landmark_map is not None:
        print("  apply lip seam cut...")
        new_verts, _, _, _ = apply_mesh_cut_to_glb_primitive(
            gltf, bin_blob, landmark_map, apply_subdivide=apply_subdivide,
        )
        mesh_verts = new_verts  # mouth_interior plane bbox 산출용 갱신
        n_vertices = new_verts.shape[0]
    else:
        pos_accessor = gltf.accessors[primitive.attributes.POSITION]
        n_vertices = pos_accessor.count
    print(f"  vertex count (post-cut): {n_vertices:,}")

    for delta, name in zip(target_deltas, target_names):
        if delta.shape != (n_vertices, 3):
            raise ValueError(
                f"target '{name}' shape {delta.shape} != ({n_vertices}, 3)"
            )

    morph_target_dicts = []
    for delta, name in zip(target_deltas, target_names):
        # Phase 1 v17 패턴 — delta 는 trimesh axis 그대로 inject. base POSITION 은 raw axis
        # (node rotation 으로 trimesh axis 화) 이지만, Filament gltfio 의 morph 처리가
        # morph target 에도 node transform 을 적용하여 visual 적합. axis 변환 안 함.
        delta_f32 = np.ascontiguousarray(delta).astype(np.float32, copy=False)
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
    ap.add_argument("--magnitude-cm", type=float, default=1.5,
                    help="legacy (사용 안 됨). 모든 morph 가 mesh 비례 기반 anatomical ratio.")
    ap.add_argument(
        "--expression-intensity",
        type=float,
        default=1.0,
        help="모든 표정 morph 의 global intensity multiplier (default 1.0 = anatomical max). "
             "1.5 면 표정 강조, 0.7 면 subtle. archetype 무관 (mesh 비례 자동).",
    )
    ap.add_argument(
        "--jaw-angle-deg",
        type=float,
        default=25.0,
        help="jawOpen weight 1.0 시 jaw rotation 각도 (사용자 manual tuning)",
    )
    ap.add_argument(
        "--jaw-dup-weight",
        type=float,
        default=1.0,
        help="(v9: 무시됨, always 1.0) legacy CLI 호환성 유지. cut dup vertex 는 항상 mandible 따라감",
    )
    ap.add_argument(
        "--jaw-translation-down-cm",
        type=float,
        default=0.0,
        help="(v10: anatomical face_height×0.25 로 충분). 추가 DOWN cm — chin 더 떨어뜨릴 시 manual",
    )
    ap.add_argument(
        "--landmark-map",
        default=None,
        help="Spike D 출력 JSON. 주어지면 anatomical landmark 기반 anchor 사용 (Y bbox heuristic 대신)",
    )
    ap.add_argument(
        "--no-cut",
        action="store_true",
        help="Phase 2 lip seam cut 비활성화 (Phase 1 호환 모드 — visibility plane 만)",
    )
    ap.add_argument(
        "--subdivide-jaw",
        action="store_true",
        default=True,
        help="하관 region 1 level Loop subdivide (vertex density 증가 → mesh shear 감소)",
    )
    ap.add_argument(
        "--no-subdivide-jaw",
        dest="subdivide_jaw",
        action="store_false",
        help="subdivide 비활성화",
    )
    args = ap.parse_args()

    in_path = Path(args.input)
    out_path = Path(args.output)
    if not in_path.exists():
        print(f"입력 GLB 없음: {in_path}", file=sys.stderr)
        return 1

    print(f"[1/5] load mesh primitive: {in_path}")
    # pygltflib 로 GLB primitive 의 raw accessor 직접 읽기 — trimesh 의 Draco
    # decode/load 우회 (plain GLB 만 지원)
    from pygltflib import GLTF2
    gltf_probe = GLTF2().load_binary(str(in_path))
    if not gltf_probe.meshes or not gltf_probe.meshes[0].primitives:
        print(f"mesh primitive 없음", file=sys.stderr)
        return 1
    primitive_probe = gltf_probe.meshes[0].primitives[0]
    bin_probe = bytes(gltf_probe.binary_blob())
    raw_verts = _read_accessor(gltf_probe, bin_probe, primitive_probe.attributes.POSITION).astype(np.float32, copy=True)
    verts = _trimesh_axis(raw_verts)  # +90° X-rotation 으로 trimesh axis (Y=UP, Z=FORWARD)
    if primitive_probe.indices is None:
        print(f"primitive.indices 없음 — non-indexed mesh 미지원", file=sys.stderr)
        return 1
    idx_flat = _read_accessor(gltf_probe, bin_probe, primitive_probe.indices).astype(np.int64, copy=True).reshape(-1)
    faces = idx_flat.reshape(-1, 3)
    diag = float(np.linalg.norm(verts.max(0) - verts.min(0)))
    R = diag * args.support_frac
    print(f"  verts={verts.shape[0]:,} faces={faces.shape[0]:,} diag={diag:.3f}m R={R:.3f}m({R*100:.1f}cm)")

    landmark_map = None
    if args.landmark_map:
        with open(args.landmark_map, encoding="utf-8") as f:
            landmark_map = json.load(f)
        print(f"  loaded landmark map: {landmark_map['landmark_count']} landmarks → mesh verts")

    # Phase 2: lip seam cut — closed mouth mesh 를 upper/lower 로 분리 (실제 hole)
    apply_cut = landmark_map is not None and not args.no_cut
    apply_subdivide = args.subdivide_jaw and landmark_map is not None
    if apply_subdivide:
        print(f"[2a/5] subdivide lower face region (vertex density 증가)")
        verts, faces, _ = subdivide_lower_face(verts, faces, landmark_map, extra_attrs=None)
    if apply_cut:
        print(f"[2b/5] cut lip seam (Phase 2)")
        new_verts, new_faces, _, dup_orig_idx, seam_upper_idx = cut_lip_seam_core(
            verts, faces, landmark_map, extra_attrs=None,
        )
        print(f"  {verts.shape[0]:,} → {new_verts.shape[0]:,} verts (+{len(dup_orig_idx)} dup)")
    else:
        print(f"[2/5] cut skipped (no landmark map or --no-cut)")
        new_verts = verts
        new_faces = faces
        dup_orig_idx = []
        seam_upper_idx = []

    print(f"[3/5] select anchors")
    if landmark_map is not None:
        lm_to_vert = landmark_map["landmark_to_vertex"]
        anchor_set = set()
        for vi in lm_to_vert:
            if vi >= 0:
                anchor_set.add(int(vi))
        # Phase 2: dup vertex 들도 anchor 에 포함 — lower face 쪽 morph 효과 보장
        n_orig = verts.shape[0]
        for i in range(len(dup_orig_idx)):
            anchor_set.add(n_orig + i)
        anchor_idx = np.array(sorted(anchor_set), dtype=np.int64)
        print(f"  478 landmark + {len(dup_orig_idx)} dup → {len(anchor_idx)} unique anchors")
    else:
        print(f"  K-FPS face region (no landmark map)")
        anchor_idx = select_face_anchors(new_verts, args.anchors)
    anchor_pos = new_verts[anchor_idx]
    print(f"  selected {len(anchor_idx)} anchors total")

    controls = [c.strip() for c in args.control.split(",") if c.strip()]
    print(f"[4/5] generate {len(controls)} morph target(s): {controls}")
    deltas = []
    for ctl in controls:
        t0 = time.perf_counter()
        if ctl == "jawOpen" and apply_cut:
            # Phase 2 v3: anatomical jaw rotation (Rodrigues + smooth weight).
            # 이전 jaw_open_direct_delta 는 sparse landmark 만 -Y → 인접 face stretch
            # 로 찢어짐 artifact. rotation 방식은 모든 vertex 에 continuous weight 적용.
            delta_trimesh = jaw_open_rotation_delta(
                new_verts, dup_orig_idx, seam_upper_idx, landmark_map,
                angle_deg=args.jaw_angle_deg, dup_weight=args.jaw_dup_weight,
                translation_down_cm=args.jaw_translation_down_cm,
            )
            # base POSITION 이 _raw_axis 변환 후 inject 되었으므로 delta 도 raw axis 화
            delta = _raw_axis(delta_trimesh)
            n_moving_anchors = 0  # direct 라 anchor 개념 없음
        else:
            if landmark_map is not None:
                anchor_disp = build_anchor_displacement_landmark(
                    anchor_idx, anchor_pos, landmark_map, ctl, args.magnitude_cm,
                    full_verts=new_verts,
                    expression_intensity=args.expression_intensity,
                )
            else:
                anchor_disp = build_anchor_displacement(anchor_pos, ctl, args.magnitude_cm)
            n_moving_anchors = int((np.linalg.norm(anchor_disp, axis=1) > 1e-9).sum())
            delta = variant_e_deform(new_verts, anchor_pos, anchor_disp, R, args.knn)
        dt = (time.perf_counter() - t0) * 1000
        mag = np.linalg.norm(delta, axis=1)
        moving_verts = int((mag > 1e-9).sum())
        print(
            f"  '{ctl}': {n_moving_anchors}/{len(anchor_idx)} anchors moving, "
            f"{moving_verts:,}/{new_verts.shape[0]:,} verts deformed, "
            f"max={mag.max()*100:.2f}cm  ({dt:.1f}ms)"
        )
        deltas.append(delta)

    print(f"[5/5] inject {len(deltas)} morph targets + mouth interior → {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    inject_morph_targets(
        in_path, out_path, deltas, controls,
        landmark_map=landmark_map,
        add_mouth_interior=(landmark_map is not None),
        mesh_verts=new_verts,
        apply_cut=apply_cut,
        apply_subdivide=apply_subdivide,
    )

    print()
    print("=" * 60)
    print("DONE - verify with:")
    print(f"  gltf-transform inspect {out_path}")
    print(f"  # check Mesh primitive 의 targets count + extras.targetNames")
    print(f"  gltf-transform meshopt {out_path} {out_path.with_suffix('.meshopt.glb')}")
    print(f"  # 압축 후 디바이스 배포")
    return 0


if __name__ == "__main__":
    sys.exit(main())

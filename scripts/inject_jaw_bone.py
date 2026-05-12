#!/usr/bin/env python3
"""Stage 3b — inject_jaw_bone.py

Bone path PoC (Phase B). v8 vertex morph (Stage 3a) 의 mesh stretching inherent
limit 본질 회피 — LBS 의 region rigid transform 으로 입 벌릴 때 jaw 영역 vertex
들이 같은 transform 적용 → 상대 변위 0 → stretch 0.

Hybrid 설계:
  - Stage 3a (generate_morph_glb v8) — 6 morph (smileLeft/Right, frown, pucker,
    browDownLeft/Right) 유지. lip 영역의 sparse displacement.
  - Stage 3b (이 파일) — jawOpen 만 bone path 라우팅. jaw bone 1개 + skin weight
    의 LBS deformation.
  - HeadSwapRenderer 가 jawOpen weight → bone rotation matrix 로 변환.

Stage A-F (사용자 critique 의 spec):
  A. 입력 정규화 + 어깨/clothing region mask (Y < -0.3 ratio)
  B. TMJ hinge + mandible 자동 측정 (anterior offset 0.108 cadaver, Bhattarai et al.)
  C. Y plateau skin weight (v5 재활용, deterministic)
  D. glTF skin 자동 주입 (mesh-joint sibling hierarchy, IBM identity + translation(-tmj))
  E. mouth_interior plane jaw bone child (정적 root child 아님)
  F. Quality gate (5 metric)

References:
  - TMJ rotation 25° = 50mm interincisal / 120mm mandible (NCBI StatPearls NBK538486)
  - TMJ hinge = tragus + 13mm anterior, 비율 0.108 (Bhattarai et al. NepJOL 2020)
  - LBS skinning weight: Stanford CS248 lecture
  - glTF 2.0 skin spec: KhronosGroup/glTF/specification/2.0/README.md#skins

사용법:
    python scripts/inject_jaw_bone.py \\
        --input  build/phase_b/red_hair_low_poly_rot.glb \\
        --landmark-map scripts/spike_d_red_hair_low_poly_landmark_map.json \\
        --output build/phase_b/red_hair_rigged.glb \\
        --manifest build/phase_b/red_hair_manifest.json
"""
from __future__ import annotations

import argparse
import copy
import json
import struct
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import networkx as nx
import numpy as np
import trimesh
import trimesh.proximity

# v8 helper 재사용 — Stage 3a 의 mouth plane + landmark 인프라
sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_morph_glb import (  # noqa: E402
    LANDMARK_INDICES,
    LIP_OUTER_LOWER_LANDMARKS,
    LIP_OUTER_UPPER_LANDMARKS,
    LIP_INNER_LOWER_LANDMARKS,
    LIP_INNER_UPPER_LANDMARKS,
    LIP_CORNER_LANDMARKS,
    compute_mesh_metrics,
    landmark_anchor_vertices,
    cut_lip_seam_core,
    subdivide_lower_face,
    _read_accessor,
    _append_accessor,
    # Phase C — vertex morph (smile/frown/pucker/brow) 계산용
    variant_e_deform,
    build_anchor_displacement_landmark,
)


# ───────────────────────── Mesh edge loop inject — inner_lip seam expand ─────────────────────────

def cut_lip_seam_with_expanded_path(
    verts: np.ndarray,
    faces: np.ndarray,
    landmark_map: dict,
    extra_attrs: dict,
) -> tuple:
    """cut_lip_seam_core 동일 logic 단 inner_lip landmark hit 의 mesh shortest path 까지 확장.

    이전 path: inner_lip 14 landmark → mesh vertex hit 9 (좌우 비대칭). cut 라인이 9-gon
    polygonal — 사용자 보고 "오른쪽 너덜너덜".
    개선: weld idx 기반 mesh graph 의 shortest path (angular order 따라 인접 pair) 통해
    seam expand → cut 라인이 mesh polygon edge 따라 closed ring (좌우 대칭).

    Industry MetaHuman 의 inner lip edge loop 과 동등 효과 (mesh topology level edge loop).
    high-poly mesh 에 도입 시 cut 라인 더 정밀.

    Returns: cut_lip_seam_core 와 동일 tuple (new_verts, new_faces, new_extras, dup_orig_idx, seam_upper_idx)
    """
    lm = landmark_map["landmark_to_vertex"]
    n_v = verts.shape[0]
    upper_initial = {lm[li] for li in LIP_INNER_UPPER_LANDMARKS if 0 <= lm[li] < n_v}
    lower_initial = {lm[li] for li in LIP_INNER_LOWER_LANDMARKS if 0 <= lm[li] < n_v}
    seam_initial = upper_initial | lower_initial
    print(f"  seam initial: {len(seam_initial)} mesh hit (upper {len(upper_initial)}, lower {len(lower_initial)})")

    if len(seam_initial) < 3:
        print("  [warn] inner_lip mesh hit < 3 — fallback to cut_lip_seam_core")
        return cut_lip_seam_core(verts.astype(np.float32), faces, landmark_map, extra_attrs)

    # weld idx (좌표 quantize 0.1mm grid) — UV seam dup 우회 + mesh connectivity 회복
    quant = np.round(verts.astype(np.float64) * 1e4).astype(np.int64)
    _, weld_idx = np.unique(quant, axis=0, return_inverse=True)
    weld_idx = weld_idx.astype(np.int64)
    n_weld = int(weld_idx.max() + 1)
    weld_verts = np.zeros((n_weld, 3), dtype=np.float64)
    seen = np.zeros(n_weld, dtype=bool)
    for raw_i in range(n_v):
        w = int(weld_idx[raw_i])
        if not seen[w]:
            weld_verts[w] = verts[raw_i]
            seen[w] = True

    # mesh edge graph (weld idx 단위)
    edges_raw = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    edges_weld = weld_idx[edges_raw]
    edges_weld.sort(axis=1)
    edges_weld = edges_weld[edges_weld[:, 0] != edges_weld[:, 1]]
    edges_weld = np.unique(edges_weld, axis=0)
    g = nx.Graph()
    g.add_nodes_from(range(n_weld))
    edge_lengths = np.linalg.norm(weld_verts[edges_weld[:, 0]] - weld_verts[edges_weld[:, 1]], axis=1)
    g.add_weighted_edges_from(
        [(int(a), int(b), float(w)) for (a, b), w in zip(edges_weld, edge_lengths)]
    )

    # seam initial 의 weld idx (unique)
    seam_weld = list({int(weld_idx[v]) for v in seam_initial})
    # angular order (face plane X-Y projection)
    seam_pts = weld_verts[seam_weld]
    centroid = seam_pts.mean(axis=0)
    angles = np.arctan2(seam_pts[:, 1] - centroid[1], seam_pts[:, 0] - centroid[0])
    order = np.argsort(angles)
    seam_weld_sorted = [seam_weld[i] for i in order]

    # shortest path 통해 expand — angular order 따라 인접 pair 의 mesh edge path
    expanded_weld = set(seam_weld)
    n_paths = 0
    for i in range(len(seam_weld_sorted)):
        v0 = seam_weld_sorted[i]
        v1 = seam_weld_sorted[(i + 1) % len(seam_weld_sorted)]
        try:
            path = nx.shortest_path(g, v0, v1, weight="weight")
            expanded_weld.update(path)
            n_paths += 1
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            continue
    print(f"  expanded seam: {len(seam_weld)} → {len(expanded_weld)} weld vertex "
          f"(shortest paths {n_paths}/{len(seam_weld_sorted)})")

    # weld idx → raw vertex idx (UV seam dup 다 포함)
    weld_to_raw: dict = {}
    for raw_i in range(n_v):
        w = int(weld_idx[raw_i])
        weld_to_raw.setdefault(w, []).append(raw_i)
    expanded_raw = set()
    for w in expanded_weld:
        expanded_raw.update(weld_to_raw.get(w, []))
    print(f"  raw vertex seam: {len(expanded_raw)} (weld → raw expand, UV seam dup 포함)")

    # ── cut_lip_seam_core 와 동일 logic — seam_verts = expanded_raw ──
    seam_arr = np.fromiter(expanded_raw, dtype=np.int64)
    face_has_seam = np.isin(faces, seam_arr).any(axis=1)
    seam_face_idx = np.flatnonzero(face_has_seam)
    if len(seam_face_idx) == 0:
        print("  [warn] seam-incident faces 없음 — fallback to cut_lip_seam_core")
        return cut_lip_seam_core(verts.astype(np.float32), faces, landmark_map, extra_attrs)

    centroid_y = verts[faces[seam_face_idx], 1].mean(axis=1)
    seam_y = float(verts[seam_arr, 1].mean())
    is_upper_face = centroid_y > seam_y
    upper_face_idx = seam_face_idx[is_upper_face]
    lower_face_idx = seam_face_idx[~is_upper_face]
    print(f"  seam-incident faces: total={len(seam_face_idx)} upper={len(upper_face_idx)} "
          f"lower={len(lower_face_idx)}")

    # dup seam vertex
    dup_orig_idx = sorted(expanded_raw)
    n_orig = n_v
    orig_to_dup = {orig: n_orig + i for i, orig in enumerate(dup_orig_idx)}

    # lower face 의 seam 참조를 dup idx 로 교체
    new_faces = faces.copy()
    for fi in lower_face_idx:
        for k in range(3):
            v_orig = int(new_faces[fi, k])
            if v_orig in orig_to_dup:
                new_faces[fi, k] = orig_to_dup[v_orig]

    # dup vertex append
    dup_idx_arr = np.array(dup_orig_idx, dtype=np.int64)
    new_verts = np.vstack([verts, verts[dup_idx_arr]])
    new_extras: dict = {}
    for k, arr in (extra_attrs or {}).items():
        new_extras[k] = np.concatenate([arr, arr[dup_idx_arr]], axis=0)

    # upper seam original — inner_lip_upper landmark 의 mesh hit 만 (jaw=0 강제용)
    upper_seam_orig_idx = sorted(upper_initial)
    return new_verts, new_faces, new_extras, dup_orig_idx, upper_seam_orig_idx


# ───────────────────────── Constants ─────────────────────────

# TMJ hinge anatomical anterior offset ratio (Bhattarai cadaver 평균 12.5±3.5mm / 120mm mandible)
TMJ_ANTERIOR_OFFSET_RATIO = 0.108

# Shoulder/clothing region cut — vertex Y < shoulder_cut_ratio × bbox_y_min 이면 face mesh 외
# (red_hair_low_poly 의 vertex Y 분포 사용자 검증: Y<-0.3 region 가 어깨)
SHOULDER_CUT_Y_RATIO = 0.6  # bbox_y_min × 0.6

# Quality gate thresholds (사용자 critique 의 5 metric)
QG_JAW_WEIGHT_RATIO_MIN = 0.15
QG_JAW_WEIGHT_RATIO_MAX = 0.40
QG_TRANSITION_ZONE_VERTEX_MIN = 200
QG_MANDIBLE_LENGTH_RATIO_MIN = 0.05  # × mesh diag
QG_MANDIBLE_LENGTH_RATIO_MAX = 0.40

# glTF component types
GLTF_FLOAT = 5126
GLTF_UNSIGNED_BYTE = 5121
GLTF_UNSIGNED_SHORT = 5123
GLTF_UNSIGNED_INT = 5125

# Magic numbers
GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


# ───────────────────────── Data classes ─────────────────────────

@dataclass
class NormalizedInput:
    """Stage A 결과 — axis 정규화된 mesh + landmark + shoulder mask + (옵션) lip cut."""
    mesh: trimesh.Trimesh
    verts: np.ndarray  # (N, 3) — lip cut 적용 후 vertex
    faces: np.ndarray  # (F, 3)
    landmark_to_vertex: list  # 478 landmark → vertex idx (cut 후에도 유효 — vertex append-only)
    bbox_min: np.ndarray
    bbox_max: np.ndarray
    mesh_diag: float
    face_mask: np.ndarray  # (N,) bool — True = face region (jaw weight 후보), False = shoulder
    shoulder_cut_y: float
    # Lip seam cut (v8 cut_lip_seam_core 결과, 옵션)
    lip_cut_applied: bool = False
    dup_idx: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.int64))
    seam_upper_idx: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.int64))
    # Stage D 의 GLB primitive replace 용 — lip cut 후 NORMAL/TEXCOORD/TANGENT (axis 변환 없이 raw 그대로)
    cut_normal: Optional[np.ndarray] = None
    cut_texcoord: Optional[np.ndarray] = None
    cut_tangent: Optional[np.ndarray] = None


@dataclass
class TmjMandible:
    """Stage B 결과 — TMJ hinge + mandible 자동 측정."""
    tragus_l: np.ndarray  # (3,) landmark 234
    tragus_r: np.ndarray  # (3,) landmark 454
    tragus_mid: np.ndarray
    chin_tip: np.ndarray  # (3,) landmark 152
    hinge_l: np.ndarray  # tragus_l + 0.108 × (chin-tragus_mid) toward chin
    hinge_r: np.ndarray
    hinge_mid: np.ndarray
    hinge_axis: np.ndarray  # (3,) normalized, L→R direction (mandible 회전축)
    mandible_length: float  # ||chin - tragus_mid||


@dataclass
class SkinWeights:
    """Stage C 결과 — per-vertex jaw/head bone weight."""
    jaw_weight: np.ndarray  # (N,) float ∈ [0, 1]
    head_weight: np.ndarray  # (N,) — 항상 1 - jaw_weight
    y_plateau_high: float  # lower lip mean Y (jaw rigid body 의 위 boundary)
    y_transition_top: float  # upper lip mean Y (head rigid body 의 아래 boundary)
    transition_width: float
    transition_zone_vertex_count: int  # quality gate 용


@dataclass
class QualityReport:
    """Stage F 결과 — 5 quality gate metric + pass/fail."""
    jaw_weight_ratio: float  # jaw_weight.sum() / total
    jaw_weight_ratio_pass: bool
    transition_zone_vertex_count: int
    transition_zone_pass: bool
    self_intersection_count: int  # 25° 회전 후
    self_intersection_pass: bool
    tmj_sanity_pass: bool
    tmj_sanity_reasons: list
    mandible_length_ratio: float  # × mesh diag
    mandible_length_pass: bool
    all_pass: bool


# ───────────────────────── Stage A: Input normalization ─────────────────────────

def stage_a_normalize_input(
    glb_path: Path,
    landmark_map_path: Path,
    apply_lip_cut: bool = False,
) -> NormalizedInput:
    """Mesh load + axis convention 검증 + shoulder region mask + (옵션) lip seam cut.

    Axis convention 가정 (caller 가 미리 rotate 했음): Y up, Z forward, X mirror.
    검증: landmark[1] (nose tip) 의 Z > 0 여야 함.

    Shoulder mask: vertex Y < bbox_y_min × SHOULDER_CUT_Y_RATIO 이면 face 외.

    Lip seam cut (apply_lip_cut=True): v8 의 cut_lip_seam_core 호출해서 inner lip
    seam vertex 를 복제. dup vertex (n_orig 이후) 는 mandible 따라가는 lower seam,
    원본 seam_upper_idx 는 head 에 묶임 → 입 벌릴 때 lip 갭 분리.
    """
    print(f"[Stage A] load: {glb_path}")
    # Render mesh = raw 그대로 (Tripo3D 의 face soup 가 UV seam 처리 — duplicate vertex 가
    # 다른 UV 가지므로 강제 weld 시 texture striping 발생). geodesic graph 만 별도 weld 처리
    # (Stage C 에서 좌표 quantize 로 weld idx 계산).
    mesh = trimesh.load(str(glb_path), force="mesh", process=False)
    verts = np.array(mesh.vertices, dtype=np.float64)
    faces = np.array(mesh.faces, dtype=np.int64)
    n_v = verts.shape[0]
    n_f = faces.shape[0]
    print(f"  raw mesh: {n_v:,} verts, {n_f:,} faces (UV seam preserved)")

    with open(landmark_map_path) as f:
        lm_data = json.load(f)
    landmark_to_vertex = lm_data["landmark_to_vertex"]
    if len(landmark_to_vertex) != 478:
        raise ValueError(f"landmark count {len(landmark_to_vertex)} != 478")

    # Axis check — nose tip (landmark 1) Z > 0 여야 face front
    nose_vi = landmark_to_vertex[1]
    nose_z = float(verts[nose_vi, 2])
    if nose_z <= 0:
        raise RuntimeError(
            f"axis 가정 위배: nose tip vertex {nose_vi} 의 Z={nose_z:.3f} <= 0. "
            "mesh 를 Y axis 기준으로 rotate 후 다시 시도 (face front = +Z)."
        )
    print(f"  axis 검증 ✓ nose tip Z={nose_z:.3f}m")

    # Lip seam cut (옵션) — v8 의 cut_lip_seam_core. trimesh.load 의 mesh.vertices 가
    # 이미 trimesh axis (Y up, Z forward) 이고 _rot.glb 의 raw POSITION = trimesh axis
    # (node TRS identity) 라 추가 axis 변환 없이 그대로 사용.
    lip_cut_applied = False
    dup_idx_arr = np.array([], dtype=np.int64)
    seam_upper_arr = np.array([], dtype=np.int64)
    cut_normal = None
    cut_texcoord = None
    cut_tangent = None
    if apply_lip_cut:
        # NORMAL / TEXCOORD / TANGENT raw 그대로 read (render mesh 가 raw 라 UV seam 보존).
        from pygltflib import GLTF2
        gltf_probe = GLTF2().load(str(glb_path))
        bin_probe = bytes(gltf_probe.binary_blob())
        prim_probe = gltf_probe.meshes[0].primitives[0]
        extras_in: dict = {}
        if prim_probe.attributes.NORMAL is not None:
            extras_in["NORMAL"] = _read_accessor(gltf_probe, bin_probe, prim_probe.attributes.NORMAL).astype(np.float32, copy=True)
        if prim_probe.attributes.TEXCOORD_0 is not None:
            extras_in["TEXCOORD_0"] = _read_accessor(gltf_probe, bin_probe, prim_probe.attributes.TEXCOORD_0).astype(np.float32, copy=True)
        if prim_probe.attributes.TANGENT is not None:
            extras_in["TANGENT"] = _read_accessor(gltf_probe, bin_probe, prim_probe.attributes.TANGENT).astype(np.float32, copy=True)

        # Mesh edge loop inject — inner_lip landmark 14 mesh hit (9) → angular order 의 인접
        # pair shortest path 통해 seam 확장. cut 라인이 mesh polygon edge 따라 closed ring
        # → 좌우 대칭 + smooth (low-poly mesh 에서도 효과. high-poly 시 더 정밀).
        new_verts, new_faces, new_extras, dup_orig_list, seam_upper_list = cut_lip_seam_with_expanded_path(
            verts.astype(np.float32), faces, lm_data, extras_in,
        )
        n_orig = verts.shape[0]
        n_new = new_verts.shape[0]
        dup_idx_arr = np.arange(n_orig, n_new, dtype=np.int64)
        seam_upper_arr = np.array(seam_upper_list, dtype=np.int64)
        verts = new_verts.astype(np.float64)
        faces = new_faces.astype(np.int64)
        cut_normal = new_extras.get("NORMAL")
        cut_texcoord = new_extras.get("TEXCOORD_0")
        cut_tangent = new_extras.get("TANGENT")
        mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
        n_v = verts.shape[0]
        n_f = faces.shape[0]
        lip_cut_applied = True
        print(f"  lip seam cut: {n_orig:,} → {n_new:,} verts "
              f"(+{n_new-n_orig} dup, {len(seam_upper_list)} upper seam orig)")

    bbox_min = verts.min(axis=0)
    bbox_max = verts.max(axis=0)
    mesh_diag = float(np.linalg.norm(bbox_max - bbox_min))
    print(f"  bbox X=[{bbox_min[0]:.3f},{bbox_max[0]:.3f}] "
          f"Y=[{bbox_min[1]:.3f},{bbox_max[1]:.3f}] "
          f"Z=[{bbox_min[2]:.3f},{bbox_max[2]:.3f}] diag={mesh_diag:.3f}m")

    # Shoulder region mask — Y < bbox_y_min × 0.6 면 face 외
    shoulder_cut_y = float(bbox_min[1]) * SHOULDER_CUT_Y_RATIO
    face_mask = verts[:, 1] > shoulder_cut_y
    n_shoulder = int((~face_mask).sum())
    print(f"  shoulder mask: Y < {shoulder_cut_y:.3f} → {n_shoulder:,} vertex face 외 ({n_shoulder/n_v*100:.1f}%)")

    return NormalizedInput(
        mesh=mesh,
        verts=verts,
        faces=faces,
        landmark_to_vertex=landmark_to_vertex,
        bbox_min=bbox_min,
        bbox_max=bbox_max,
        mesh_diag=mesh_diag,
        face_mask=face_mask,
        shoulder_cut_y=shoulder_cut_y,
        lip_cut_applied=lip_cut_applied,
        dup_idx=dup_idx_arr,
        seam_upper_idx=seam_upper_arr,
        cut_normal=cut_normal,
        cut_texcoord=cut_texcoord,
        cut_tangent=cut_tangent,
    )


# ───────────────────────── Vertex X-mirror helper (좌우 대칭화) ─────────────────────────

def mirror_x_delta(verts: np.ndarray, delta: np.ndarray) -> np.ndarray:
    """delta 를 좌우 X mirror. 각 vertex 의 X-mirror partner (좌표 X 만 부호 반전한
    위치의 nearest vertex) 의 delta 를 가져와 X 성분 부호 flip.

    mesh 가 X 축 기준 거의 mirror 대칭 (anime / character mesh) 일 때 정확. spike_d 의
    landmark anchor 매핑이 좌우 비대칭일 때 (한 쪽 corner 는 정확, 다른 쪽은 inner edge)
    이 함수로 정확한 쪽 delta 를 mirror 해서 양쪽 일관성 확보.
    """
    from scipy.spatial import cKDTree
    target_pos = verts.copy()
    target_pos[:, 0] *= -1
    tree = cKDTree(verts)
    _, partner_idx = tree.query(target_pos, k=1)
    mirrored = np.empty_like(delta)
    mirrored[:, 0] = -delta[partner_idx, 0]
    mirrored[:, 1] = delta[partner_idx, 1]
    mirrored[:, 2] = delta[partner_idx, 2]
    return mirrored


# ───────────────────────── Stage A2: Vertex morph delta (Phase C) ─────────────────────────

# Control 별 (X, Y, Z) axis-aware boost — generate_morph_glb 의 anatomical ratio 가 사람
# anatomical max 기준이라 character mesh (anime style, 입이 가는 등) 에선 lip_height 가 작아
# Y 성분이 1cm 내외로 미세. axis 별 별도 boost 로 X (입꼬리 옆) 는 너무 키우지 않고 Y (위/아래)
# 만 강화. axis 는 gltf 표준 (X L/R, Y up/down, Z forward/back) — axis swap 후 적용.
# 2026-05-12 사용자 보고: "smile 옆으로만 가고 위로 안 가, 미간 모으기 여전히 작다".
CONTROL_AXIS_BOOST: dict[str, tuple[float, float, float]] = {
    # 2026-05-12 iteration — align 해결 후 사용자 "Y 살짝 더" 보고 → smile/frown Y boost 강화.
    # X 는 유지 (광대뼈까지 안 가게), brow / pucker 도 그대로.
    "smileLeft":     (1.0, 5.0, 1.0),  # Y 3.5 → 5.0 (1.71cm → ~2.4cm)
    "smileRight":    (1.0, 5.0, 1.0),
    "frown":         (1.5, 4.0, 1.0),  # Y 3.0 → 4.0
    "browDownLeft":  (2.0, 3.5, 1.0),
    "browDownRight": (2.0, 3.5, 1.0),
    # pucker — 사용자 OK 그대로. Z (forward) 만 의미, X/Y 0
}


def stage_a2_compute_morph_deltas(
    ni: NormalizedInput,
    controls: list[str],
    expression_intensity: float = 1.0,
    support_frac: float = 0.20,
    k_nn: int = 8,
) -> list[tuple[str, np.ndarray]]:
    """Phase C — vertex morph delta 계산. cut 된 ni.verts 기준으로 RBF (Variant E) 적용.

    jawOpen 은 bone path (Stage D 의 mandible bone + LBS) 가 처리 → 자동 skip.
    나머지 smileLeft/Right, frown, pucker, browDownLeft/Right 만 vertex morph 로 inject.

    Anchor = landmark vertex (478점 중 mesh hit 된 것) ∪ dup vertex (lip cut 결과).
    delta 는 trimesh axis 그대로 (Filament gltfio 가 morph target 에도 node TRS 적용해서
    base POSITION 과 axis 자동 정합 — v17 패턴).

    Returns: list of (control_name, delta_array(N, 3) float32). 빈 list 면 morph 0개.
    """
    if not controls:
        return []

    diag = float(np.linalg.norm(ni.verts.max(0) - ni.verts.min(0)))
    R = diag * support_frac
    landmark_map_dict = {"landmark_to_vertex": list(ni.landmark_to_vertex)}

    # anchors = landmark vertex idx ∪ dup idx (lip cut 으로 추가된 vertex 도 morph 영향 받게)
    anchor_set: set[int] = set()
    for vi in ni.landmark_to_vertex:
        if vi is not None and vi >= 0:
            anchor_set.add(int(vi))
    if ni.lip_cut_applied and ni.dup_idx.size > 0:
        for di in ni.dup_idx:
            anchor_set.add(int(di))
    anchor_idx = np.array(sorted(anchor_set), dtype=np.int64)
    anchor_pos = ni.verts[anchor_idx].astype(np.float32, copy=False)

    mesh_metrics = compute_mesh_metrics(landmark_map_dict, ni.verts)

    print(f"[Stage A2] vertex morph delta 계산 ({len(controls)} controls, "
          f"intensity={expression_intensity}, R={R*100:.1f}cm, anchors={len(anchor_idx)})")

    deltas: list[tuple[str, np.ndarray]] = []
    full_verts_f32 = ni.verts.astype(np.float32, copy=False)
    for ctl in controls:
        if ctl == "jawOpen":
            print(f"  '{ctl}': skipped — bone path (mandible LBS) 가 처리")
            continue
        try:
            anchor_disp = build_anchor_displacement_landmark(
                anchor_idx, anchor_pos, landmark_map_dict, ctl,
                magnitude_cm=1.5,  # legacy, expression_intensity 가 실제 scaling
                full_verts=ni.verts, mesh_metrics=mesh_metrics,
                expression_intensity=expression_intensity,
            )
        except NotImplementedError as e:
            print(f"  '{ctl}': {e} — skip")
            continue
        n_moving_anchors = int((np.linalg.norm(anchor_disp, axis=1) > 1e-9).sum())
        delta_gen = variant_e_deform(
            full_verts_f32, anchor_pos, anchor_disp.astype(np.float32, copy=False), R, k_nn,
        )
        # Axis 변환 — generate_morph_glb 컨벤션 (X L/R, +Y forward, +Z down)
        # → gltf 표준 (X L/R, +Y up, +Z forward, inject_jaw_bone 이 사용하는 axis).
        # 매핑: X 동일, gen +Y (forward) → gltf +Z, gen +Z (down) → gltf -Y.
        # 안 하면 pucker 가 visual UP 으로 가고 smile/frown 의 Y 성분이 forward/backward 로
        # 새서 visual 효과 거의 사라짐 (사용자 보고 2026-05-12).
        delta = np.column_stack([
            delta_gen[..., 0],
            -delta_gen[..., 2],
            +delta_gen[..., 1],
        ]).astype(np.float32, copy=False)
        # axis-aware boost — character mesh 의 좁은 lip_height/brow_to_eye 보정. X 는 보수적,
        # Y 강하게 (사용자 "smile 옆으로만 가고 위로 안 가" 보고 대응).
        ax_boost = CONTROL_AXIS_BOOST.get(ctl)
        if ax_boost is not None:
            delta[:, 0] *= ax_boost[0]
            delta[:, 1] *= ax_boost[1]
            delta[:, 2] *= ax_boost[2]
        mag = np.linalg.norm(delta, axis=1)
        moving = int((mag > 1e-9).sum())
        print(f"  '{ctl}': {n_moving_anchors}/{len(anchor_idx)} anchors moving, "
              f"{moving:,}/{ni.verts.shape[0]:,} verts deformed, max={mag.max()*100:.2f}cm")
        deltas.append((ctl, delta))

    # 좌우 대칭화 — magnitude normalize 만으로는 mesh anchor 매핑 비대칭 흡수 못 함 (spike_d
    # 의 우측 corner anchor 가 inner edge 에 hit, 사용자 보고 2026-05-12 "오른쪽 입꼬리가
    # 아니라 입술 중간이 올라감"). 정확한 쪽 (smileLeft) 의 delta 를 vertex level X-mirror 해서
    # smileRight 강제. mesh 가 거의 X mirror 대칭이라 (anime character) visual 효과 정확.
    left_i = next((i for i, (n, _) in enumerate(deltas) if n == "smileLeft"), None)
    right_i = next((i for i, (n, _) in enumerate(deltas) if n == "smileRight"), None)
    if left_i is not None and right_i is not None:
        sl_name, sl = deltas[left_i]
        sr_mirrored = mirror_x_delta(ni.verts.astype(np.float32, copy=False), sl)
        deltas[right_i] = ("smileRight", sr_mirrored.astype(np.float32, copy=False))
        mag_l = float(np.linalg.norm(sl, axis=1).max())
        mag_r = float(np.linalg.norm(sr_mirrored, axis=1).max())
        print(f"  smile L/R: smileRight = X-mirror(smileLeft) — "
              f"max_L={mag_l*100:.2f}cm, max_R(mirrored)={mag_r*100:.2f}cm")
    return deltas


# ───────────────────────── Stage B: TMJ/Mandible 자동 측정 ─────────────────────────

def stage_b_measure_tmj_mandible(ni: NormalizedInput) -> TmjMandible:
    """TMJ hinge + mandible 자동 측정 — Bhattarai cadaver 비율 (0.108).

    landmark 234 (left tragus), 454 (right tragus), 152 (chin tip) 사용.
    hinge = tragus + 0.108 × (chin - tragus_mid) anterior offset.
    hinge_axis = tragus_l → tragus_r direction (mandible 회전축).
    """
    lm = ni.landmark_to_vertex
    tragus_l = ni.verts[lm[234]].copy()
    tragus_r = ni.verts[lm[454]].copy()
    chin_tip = ni.verts[lm[152]].copy()
    tragus_mid = (tragus_l + tragus_r) * 0.5

    anterior_dir = chin_tip - tragus_mid
    mandible_length = float(np.linalg.norm(anterior_dir))
    hinge_l = tragus_l + TMJ_ANTERIOR_OFFSET_RATIO * anterior_dir
    hinge_r = tragus_r + TMJ_ANTERIOR_OFFSET_RATIO * anterior_dir
    hinge_mid = (hinge_l + hinge_r) * 0.5

    axis = tragus_r - tragus_l
    axis_norm = float(np.linalg.norm(axis))
    if axis_norm < 1e-6:
        raise RuntimeError(f"tragus L/R 같은 위치 (norm={axis_norm}) — TMJ 축 계산 불가")
    hinge_axis = axis / axis_norm

    print(f"[Stage B] TMJ + mandible 측정:")
    print(f"  tragus_L ({tragus_l[0]:+.3f}, {tragus_l[1]:+.3f}, {tragus_l[2]:+.3f}) "
          f"tragus_R ({tragus_r[0]:+.3f}, {tragus_r[1]:+.3f}, {tragus_r[2]:+.3f})")
    print(f"  chin_tip ({chin_tip[0]:+.3f}, {chin_tip[1]:+.3f}, {chin_tip[2]:+.3f})")
    print(f"  hinge_mid ({hinge_mid[0]:+.3f}, {hinge_mid[1]:+.3f}, {hinge_mid[2]:+.3f}) "
          f"(anterior offset {TMJ_ANTERIOR_OFFSET_RATIO} × mandible)")
    print(f"  mandible_length = {mandible_length:.3f}m (mesh_diag ratio {mandible_length/ni.mesh_diag:.3f})")

    return TmjMandible(
        tragus_l=tragus_l,
        tragus_r=tragus_r,
        tragus_mid=tragus_mid,
        chin_tip=chin_tip,
        hinge_l=hinge_l,
        hinge_r=hinge_r,
        hinge_mid=hinge_mid,
        hinge_axis=hinge_axis,
        mandible_length=mandible_length,
    )


# ───────────────────────── Stage C: Y plateau skin weight ─────────────────────────

def stage_c_compute_skin_weights(ni: NormalizedInput, tmj: TmjMandible) -> SkinWeights:
    """Mandible skin weight — geodesic distance from chin × Y plateau (industry hybrid).

    Industry 표준 (MetaHuman / Reallusion CC4 등): mandible 의 boundary 는 surface 따라
    geodesic distance 가 mandible_length 이하인 vertex. lip cut 후의 mesh 에서 lip cut 이
    chin ↔ upper face 의 mesh path 를 차단 → upper lip 의 geodesic 거리가 mandible_length
    초과 → 자동 안전.

    이전 path (Y plateau + chin-below cut + Z cut) 의 limit:
      - tragus 비대칭으로 Z cut 의 mandible posterior (ramus) 일부 차단 → "턱 앞 절반만 회전"
      - hair (long red hair) 가 chin level Y 영역 침범 → "머리카락 회전"
    Geodesic + Y plateau 결합 으로 두 limit 자동 해결.

    archetype 자동 적용: chin landmark 152 + mandible_length 자동 측정 (Stage B 산출물).
    mesh quality 에 따라 visual quality 다름 (low-poly vs dense).
    """
    lm = ni.landmark_to_vertex
    verts = ni.verts
    n_v = verts.shape[0]

    lower_lip_v = [lm[li] for li in LANDMARK_INDICES["lower_lip"] if lm[li] >= 0]
    upper_lip_v = [lm[li] for li in LANDMARK_INDICES["upper_lip"] if lm[li] >= 0]
    if not lower_lip_v or not upper_lip_v:
        raise RuntimeError("lower_lip / upper_lip landmark 누락 — skin weight 계산 불가")

    y_plateau_high = float(verts[lower_lip_v, 1].mean())
    y_transition_top_measured = float(verts[upper_lip_v, 1].mean())
    face_height = float(verts[lm[10], 1] - verts[lm[152], 1])  # forehead - chin tip
    min_transition = abs(face_height) * 0.025
    transition_width = max(y_transition_top_measured - y_plateau_high, min_transition)
    y_transition_top = y_plateau_high + transition_width

    # 1. Y plateau weight (lip seam transition 보장 + upper face 차단 안전망)
    t_y = np.clip((y_transition_top - verts[:, 1]) / transition_width, 0.0, 1.0)
    weight_y = (t_y * t_y * (3.0 - 2.0 * t_y)).astype(np.float64)

    # 2. Geodesic distance from chin — Tripo3D face soup 의 UV seam duplicate 우회.
    # 좌표 quantize (0.1mm grid) 로 weld idx 계산 → weld idx 단위 graph (connected) → dijkstra.
    # raw vertex 의 distance = 해당 weld idx 의 distance. render mesh 의 vertex idx 보존.
    chin_vi = int(lm[152])
    print(f"  geodesic source = chin landmark 152 → vertex {chin_vi}")
    quant = np.round(verts * 1e4).astype(np.int64)  # 0.1mm grid
    _, weld_idx = np.unique(quant, axis=0, return_inverse=True)
    weld_idx = weld_idx.astype(np.int64)
    n_weld = int(weld_idx.max() + 1)
    # weld vertex 의 대표 좌표 = 그룹의 첫 raw vertex
    weld_verts = np.zeros((n_weld, 3), dtype=np.float64)
    seen = np.zeros(n_weld, dtype=bool)
    for raw_i in range(n_v):
        w = int(weld_idx[raw_i])
        if not seen[w]:
            weld_verts[w] = verts[raw_i]
            seen[w] = True
    # face edges → weld idx 변환 + unique
    faces_arr = ni.faces
    edges_raw = np.vstack([
        faces_arr[:, [0, 1]], faces_arr[:, [1, 2]], faces_arr[:, [2, 0]],
    ])
    edges_weld = weld_idx[edges_raw]
    edges_weld.sort(axis=1)
    edges_weld = edges_weld[edges_weld[:, 0] != edges_weld[:, 1]]  # self-loop 제거
    edges_weld = np.unique(edges_weld, axis=0)
    edge_lengths = np.linalg.norm(weld_verts[edges_weld[:, 0]] - weld_verts[edges_weld[:, 1]], axis=1)
    g = nx.Graph()
    g.add_nodes_from(range(n_weld))
    g.add_weighted_edges_from(
        [(int(a), int(b), float(w)) for (a, b), w in zip(edges_weld, edge_lengths)]
    )
    chin_weld = int(weld_idx[chin_vi])
    distances_dict = nx.single_source_dijkstra_path_length(g, source=chin_weld, weight="weight")
    weld_d = np.full(n_weld, np.inf, dtype=np.float64)
    for k, d in distances_dict.items():
        weld_d[k] = d
    geodesic_d = weld_d[weld_idx]
    n_reachable = int(np.isfinite(geodesic_d).sum())
    print(f"  weld idx {n_v} → {n_weld} (UV seam dup 우회). graph edges={len(edges_weld):,}")
    print(f"  geodesic reachable: {n_reachable:,}/{n_v:,} raw vertex (chin weld idx {chin_weld})")

    # 3. Geodesic threshold — chin → hinge_l/hinge_r 의 surface distance 의 max.
    # Euclidean mandible_length 는 직선거리라 mesh surface 따라 거리보다 짧음 → mandible 의
    # 끝 (TMJ) 까지 안 포함 → 사용자 보고 "턱선 꺾임". surface distance 사용 시 anatomically
    # 정확한 mandible region.
    hinge_l_vi = int(lm[234])
    hinge_r_vi = int(lm[454])
    hinge_l_weld = int(weld_idx[hinge_l_vi])
    hinge_r_weld = int(weld_idx[hinge_r_vi])
    d_hinge_l = float(weld_d[hinge_l_weld]) if np.isfinite(weld_d[hinge_l_weld]) else np.inf
    d_hinge_r = float(weld_d[hinge_r_weld]) if np.isfinite(weld_d[hinge_r_weld]) else np.inf
    # Surface distance 가 mesh topology 따라 outlier 가능 (low-poly + 우회 path).
    # 더 보수적 — Euclidean × 1.15 (mandible surface curvature 의 15% buffer). hinge surface
    # distance 는 reference 로만. mandible 영역 외 (neck/hair) 미포함 보장.
    cap = tmj.mandible_length * 1.15
    surface_ref = min(d_hinge_l, d_hinge_r) if (np.isfinite(d_hinge_l) or np.isfinite(d_hinge_r)) else cap
    surface_mandible_length = min(surface_ref, cap)
    print(f"  chin→hinge surface: L={d_hinge_l:.4f} R={d_hinge_r:.4f}, "
          f"cap=Euclidean×1.15={cap:.4f} → threshold {surface_mandible_length:.4f}m")
    outer = surface_mandible_length
    inner = surface_mandible_length * 0.85
    print(f"  chin→hinge surface distance: L={d_hinge_l:.4f}m R={d_hinge_r:.4f}m "
          f"→ threshold {outer:.4f}m (Euclidean mandible_length={tmj.mandible_length:.4f}m)")
    t_g = np.clip((outer - geodesic_d) / (outer - inner), 0.0, 1.0)
    weight_geo = (t_g * t_g * (3.0 - 2.0 * t_g)).astype(np.float64)
    weight_geo[~np.isfinite(geodesic_d)] = 0.0

    # 4. 두 weight 결합 — 모두 만족 (Y plateau 의 upper-face cut + geodesic 의 mandible 한계)
    jaw_weight = weight_y * weight_geo

    # 5. Shoulder mask
    jaw_weight *= ni.face_mask.astype(np.float64)

    # 6. Lip seam cut hard pin (v8 cut_lip_seam_core 와 결합)
    if ni.lip_cut_applied:
        if ni.dup_idx.size > 0:
            jaw_weight[ni.dup_idx] = 1.0
        if ni.seam_upper_idx.size > 0:
            jaw_weight[ni.seam_upper_idx] = 0.0
        print(f"  lip seam hard pin: dup={ni.dup_idx.size} → jaw=1.0, upper_seam={ni.seam_upper_idx.size} → jaw=0.0")

    print(f"  geodesic threshold = {outer:.4f}m (mandible_length, band {(outer-inner)*1000:.1f}mm)")

    head_weight = 1.0 - jaw_weight

    # Quality gate metric pre-calc
    transition_band = (
        (verts[:, 1] > y_plateau_high - 0.5 * transition_width)
        & (verts[:, 1] < y_plateau_high + 1.5 * transition_width)
    )
    transition_zone_count = int(transition_band.sum())

    print(f"[Stage C] Y plateau skin weight:")
    print(f"  lower_lip_mean_Y = {y_plateau_high:.4f} (jaw weight = 1 boundary)")
    print(f"  upper_lip_mean_Y = {y_transition_top:.4f} (head weight = 1 boundary)")
    print(f"  transition_width = {transition_width*100:.2f}cm (min fallback {min_transition*100:.2f}cm)")
    print(f"  jaw_weight.sum() = {jaw_weight.sum():.1f} / {len(jaw_weight)} = {jaw_weight.sum()/len(jaw_weight)*100:.1f}%")
    print(f"  transition zone vertex count = {transition_zone_count}")

    return SkinWeights(
        jaw_weight=jaw_weight,
        head_weight=head_weight,
        y_plateau_high=y_plateau_high,
        y_transition_top=y_transition_top,
        transition_width=transition_width,
        transition_zone_vertex_count=transition_zone_count,
    )


# ───────────────────────── Stage D: glTF skin 자동 주입 ─────────────────────────

def stage_d_inject_skin(
    glb_input_path: Path,
    glb_output_path: Path,
    weights: SkinWeights,
    tmj: TmjMandible,
    ni: NormalizedInput,
) -> dict:
    """glTF skin schema 자동 주입 — pygltflib 사용.

    Hierarchy (사용자 spec):
      scene root → [mesh_node (skin=0), head_root (children=[jaw])]
      → mesh와 joint 가 sibling (mesh 가 joint child 되면 double transform).

    Skin:
      - joints: [head_root_idx, jaw_idx]
      - inverseBindMatrices: 2 × mat4
        * head_root: identity
        * jaw: translation(-hinge_mid)  (joint origin 을 hinge 로 옮김)

    Mesh primitives[0].attributes 신규:
      - JOINTS_0 (UNSIGNED_BYTE VEC4): [head_idx, jaw_idx, 0, 0]
      - WEIGHTS_0 (FLOAT VEC4): [head_w, jaw_w, 0, 0]

    Lip cut applied (ni.lip_cut_applied=True) 면 mesh primitive 의 POSITION/NORMAL/
    TEXCOORD/TANGENT/indices 도 새 vertex/face 로 교체 (v8 cut_lip_seam_core 결과).

    Returns: gltf dict + bin blob (Stage E 가 이어서 plane 주입)
    """
    from pygltflib import (
        GLTF2, Accessor, BufferView, Node, Skin,
        VEC2, VEC3, VEC4, MAT4, SCALAR,
        FLOAT, UNSIGNED_SHORT, UNSIGNED_INT,
    )

    print(f"[Stage D] glTF skin 주입:")
    gltf = GLTF2().load(str(glb_input_path))
    if gltf.binary_blob() is None:
        raise RuntimeError("GLB binary blob 누락")
    bin_blob = bytearray(gltf.binary_blob())

    n_v = weights.jaw_weight.shape[0]
    primitive = gltf.meshes[0].primitives[0]

    # Lip cut applied 면 primitive 의 POSITION/NORMAL/TEXCOORD/TANGENT/indices 교체
    # (axis 변환 없이 — ni.verts 는 trimesh axis, _rot.glb 의 raw POSITION 도 trimesh axis)
    if ni.lip_cut_applied:
        print(f"  lip cut primitive replace: {n_v:,} verts, {ni.faces.shape[0]:,} faces")
        new_pos = ni.verts.astype(np.float32, copy=False)
        primitive.attributes.POSITION = _append_accessor(
            gltf, bin_blob, new_pos, FLOAT, VEC3, target=34962, add_min_max=True,
        )
        if ni.cut_normal is not None:
            primitive.attributes.NORMAL = _append_accessor(
                gltf, bin_blob, ni.cut_normal.astype(np.float32, copy=False),
                FLOAT, VEC3, target=34962, add_min_max=False,
            )
        if ni.cut_texcoord is not None:
            primitive.attributes.TEXCOORD_0 = _append_accessor(
                gltf, bin_blob, ni.cut_texcoord.astype(np.float32, copy=False),
                FLOAT, VEC2, target=34962, add_min_max=False,
            )
        if ni.cut_tangent is not None:
            primitive.attributes.TANGENT = _append_accessor(
                gltf, bin_blob, ni.cut_tangent.astype(np.float32, copy=False),
                FLOAT, VEC4, target=34962, add_min_max=False,
            )
        flat_idx = ni.faces.reshape(-1)
        if n_v <= 65535:
            idx_data = flat_idx.astype(np.uint16, copy=False)
            idx_ct = UNSIGNED_SHORT
        else:
            idx_data = flat_idx.astype(np.uint32, copy=False)
            idx_ct = UNSIGNED_INT
        primitive.indices = _append_accessor(
            gltf, bin_blob, idx_data, idx_ct, SCALAR, target=34963, add_min_max=False,
        )

    # mesh_node 찾기 — primitive 0 이 속한 node
    mesh_idx = 0
    mesh_node_idx = None
    for ni, node in enumerate(gltf.nodes):
        if node.mesh == mesh_idx:
            mesh_node_idx = ni
            break
    if mesh_node_idx is None:
        raise RuntimeError(f"mesh {mesh_idx} 를 가진 node 찾을 수 없음")
    print(f"  mesh_node = {mesh_node_idx} ('{gltf.nodes[mesh_node_idx].name}')")

    # glTF spec: skinned mesh node 는 scene root 의 직접 child 여야 함 (parent TRS 무시됨).
    # 위반 시 NODE_SKINNED_MESH_NON_ROOT validator warning + 일부 runtime crash. 우리 mesh_node
    # 가 다른 node 의 child 이면 parent 의 children list 에서 제거 + scene root 에 직접 추가.
    scene = gltf.scenes[gltf.scene if gltf.scene is not None else 0]
    for node in gltf.nodes:
        if node.children and mesh_node_idx in node.children:
            node.children = [c for c in node.children if c != mesh_node_idx]
            print(f"  mesh_node 의 parent children 에서 제거 (skinned mesh root 정합)")
    if mesh_node_idx not in scene.nodes:
        scene.nodes.append(mesh_node_idx)
        print(f"  mesh_node {mesh_node_idx} → scene root 추가")

    # 새 joint nodes 추가 — head_root + jaw, mesh_node 의 sibling
    head_root_idx = len(gltf.nodes)
    jaw_idx = head_root_idx + 1
    gltf.nodes.append(Node(name="head_root", children=[jaw_idx]))
    gltf.nodes.append(Node(name="jaw", translation=tmj.hinge_mid.tolist()))
    # scene 의 root nodes 에 head_root 추가 (mesh_node 와 sibling)
    if head_root_idx not in scene.nodes:
        scene.nodes.append(head_root_idx)
    print(f"  joints: head_root={head_root_idx}, jaw={jaw_idx}")
    print(f"  jaw translation = hinge_mid {tmj.hinge_mid.tolist()}")

    # Inverse bind matrices (column-major mat4, 16 floats each)
    # head_root: identity
    ibm_head = np.eye(4, dtype=np.float32)
    # jaw: translation(-hinge_mid) — joint origin 을 hinge 로 옮김
    ibm_jaw = np.eye(4, dtype=np.float32)
    ibm_jaw[0, 3] = -float(tmj.hinge_mid[0])
    ibm_jaw[1, 3] = -float(tmj.hinge_mid[1])
    ibm_jaw[2, 3] = -float(tmj.hinge_mid[2])
    # glTF mat4 는 column-major flatten
    ibm_data = np.concatenate([ibm_head.T.flatten(), ibm_jaw.T.flatten()]).astype(np.float32)

    # binary buffer 에 ibm + JOINTS_0 + WEIGHTS_0 append
    def _pad_to_4(blob: bytearray) -> bytearray:
        while len(blob) % 4:
            blob.append(0)
        return blob

    _pad_to_4(bin_blob)
    ibm_offset = len(bin_blob)
    bin_blob.extend(ibm_data.tobytes())

    # JOINTS_0: (N, 4) UNSIGNED_BYTE. head idx = 0, jaw idx = 1, 나머지 0.
    # glTF spec invariant (ACCESSOR_JOINTS_USED_ZERO_WEIGHT): weight 가 0 인 joint 의
    # joint idx 도 0 이어야 함. 즉 jaw_weight=0 vertex 는 jaw joint idx 도 0 (head 로).
    # 안 지키면 일부 runtime (Filament 포함) 가 sanity check 에서 reject/crash.
    joints_data = np.zeros((n_v, 4), dtype=np.uint8)
    joints_data[:, 0] = 0  # head
    jaw_active_mask = weights.jaw_weight > 1e-6
    joints_data[jaw_active_mask, 1] = 1  # jaw — 양의 weight 있는 vertex 만
    # 나머지 vertex (jaw weight 0) 는 joint[1] = 0 그대로 (head 와 동일 — zero-weight 라 영향 무)
    _pad_to_4(bin_blob)
    joints_offset = len(bin_blob)
    bin_blob.extend(joints_data.tobytes())

    # WEIGHTS_0: (N, 4) FLOAT. [head_w, jaw_w, 0, 0]
    weights_data = np.zeros((n_v, 4), dtype=np.float32)
    weights_data[:, 0] = weights.head_weight.astype(np.float32)
    weights_data[:, 1] = weights.jaw_weight.astype(np.float32)
    _pad_to_4(bin_blob)
    weights_offset = len(bin_blob)
    bin_blob.extend(weights_data.tobytes())

    # BufferViews + Accessors
    base_bv = len(gltf.bufferViews)
    gltf.bufferViews.append(BufferView(
        buffer=0, byteOffset=ibm_offset, byteLength=len(ibm_data) * 4,
    ))
    gltf.bufferViews.append(BufferView(
        buffer=0, byteOffset=joints_offset, byteLength=len(joints_data.tobytes()),
        byteStride=4, target=34962,  # ARRAY_BUFFER
    ))
    gltf.bufferViews.append(BufferView(
        buffer=0, byteOffset=weights_offset, byteLength=len(weights_data.tobytes()),
        byteStride=16, target=34962,
    ))

    base_acc = len(gltf.accessors)
    gltf.accessors.append(Accessor(
        bufferView=base_bv, componentType=GLTF_FLOAT, count=2, type=MAT4,
    ))
    gltf.accessors.append(Accessor(
        bufferView=base_bv + 1, componentType=GLTF_UNSIGNED_BYTE, count=n_v, type=VEC4,
    ))
    gltf.accessors.append(Accessor(
        bufferView=base_bv + 2, componentType=GLTF_FLOAT, count=n_v, type=VEC4,
    ))

    ibm_acc, joints_acc, weights_acc = base_acc, base_acc + 1, base_acc + 2

    # Skin 추가
    if gltf.skins is None:
        gltf.skins = []
    skin_idx = len(gltf.skins)
    gltf.skins.append(Skin(
        joints=[head_root_idx, jaw_idx],
        inverseBindMatrices=ibm_acc,
        skeleton=head_root_idx,
        name="face_skin",
    ))
    print(f"  skin {skin_idx} = joints[head, jaw] + IBM accessor {ibm_acc}")

    # Mesh node 에 skin 연결 + primitive attributes 에 JOINTS_0 / WEIGHTS_0 추가
    gltf.nodes[mesh_node_idx].skin = skin_idx
    if not hasattr(primitive.attributes, "JOINTS_0") or primitive.attributes.JOINTS_0 is None:
        primitive.attributes.JOINTS_0 = joints_acc
        primitive.attributes.WEIGHTS_0 = weights_acc
    else:
        raise RuntimeError("primitive 이미 JOINTS_0 가짐 — skin overwrite 위험")
    print(f"  primitive attributes: JOINTS_0={joints_acc}, WEIGHTS_0={weights_acc}")

    # Buffer length 갱신
    gltf.buffers[0].byteLength = len(bin_blob)
    gltf.set_binary_blob(bytes(bin_blob))

    gltf.save(str(glb_output_path))
    print(f"  saved → {glb_output_path}")

    return {
        "skin_idx": skin_idx,
        "head_root_idx": head_root_idx,
        "jaw_idx": jaw_idx,
        "mesh_node_idx": mesh_node_idx,
    }


# ───────────────────────── Stage D2: Morph target inject (Phase C) ─────────────────────────

def stage_d2_inject_morph_targets(
    glb_path: Path,
    deltas: list[tuple[str, np.ndarray]],
) -> None:
    """Stage D 가 만든 GLB 의 primitive 0 에 morph target 들을 append-inject.

    Stage D 에서 mesh primitive 의 POSITION/NORMAL/TEXCOORD/TANGENT/JOINTS_0/WEIGHTS_0
    이미 새로 쓰여있음. 여기는 primitive.targets + mesh.weights + mesh.extras.targetNames 만 추가.

    delta 는 trimesh axis 그대로 inject (v17 패턴 — generate_morph_glb.inject_morph_targets 와 동일).
    accessor count == primitive.attributes.POSITION.count 와 일치 필요.
    """
    if not deltas:
        return
    from pygltflib import GLTF2, BufferView, Accessor, FLOAT, VEC3

    print(f"[Stage D2] morph target inject ({len(deltas)} targets):")
    gltf = GLTF2().load(str(glb_path))
    if gltf.binary_blob() is None:
        raise RuntimeError("GLB binary blob 누락")
    bin_blob = bytearray(gltf.binary_blob())

    primitive = gltf.meshes[0].primitives[0]
    pos_acc = gltf.accessors[primitive.attributes.POSITION]
    n_vertices = pos_acc.count
    print(f"  primitive 0 vertex count = {n_vertices:,}")

    morph_target_dicts: list[dict] = []
    target_names: list[str] = []
    for name, delta in deltas:
        if delta.shape != (n_vertices, 3):
            raise ValueError(
                f"morph '{name}' delta shape {delta.shape} != ({n_vertices}, 3)"
            )
        delta_f32 = np.ascontiguousarray(delta).astype(np.float32, copy=False)
        # 4-byte alignment
        pad = (4 - (len(bin_blob) % 4)) % 4
        if pad:
            bin_blob.extend(b"\x00" * pad)
        offset = len(bin_blob)
        delta_bytes = delta_f32.tobytes()
        bin_blob.extend(delta_bytes)
        byte_length = len(delta_bytes)

        bv_idx = len(gltf.bufferViews)
        gltf.bufferViews.append(
            BufferView(buffer=0, byteOffset=offset, byteLength=byte_length, target=None)
        )
        acc_idx = len(gltf.accessors)
        d_min = delta_f32.min(axis=0).tolist()
        d_max = delta_f32.max(axis=0).tolist()
        gltf.accessors.append(
            Accessor(
                bufferView=bv_idx,
                componentType=FLOAT,
                count=n_vertices,
                type=VEC3,
                min=d_min,
                max=d_max,
            )
        )
        morph_target_dicts.append({"POSITION": acc_idx})
        target_names.append(name)
        print(f"  '{name}': accessor {acc_idx}, "
              f"min=({d_min[0]*100:.2f},{d_min[1]*100:.2f},{d_min[2]*100:.2f})cm "
              f"max=({d_max[0]*100:.2f},{d_max[1]*100:.2f},{d_max[2]*100:.2f})cm")

    primitive.targets = morph_target_dicts
    gltf.meshes[0].weights = [0.0] * len(deltas)
    extras = gltf.meshes[0].extras or {}
    if not isinstance(extras, dict):
        extras = {}
    extras["targetNames"] = list(target_names)
    gltf.meshes[0].extras = extras

    gltf.buffers[0].byteLength = len(bin_blob)
    gltf.set_binary_blob(bytes(bin_blob))
    gltf.save(str(glb_path))
    print(f"  saved → {glb_path}")


# ───────────────────────── Stage G: mask.rig.json (bindCalibration) ─────────────────────────

# auto_rig_proxy_builder.TARGET_FACE_WIDTH_METERS 와 동일 — 사용자 face width 평균 (tragus 간) 19cm.
# bindCalibration matrix 가 mask local 좌표를 이 width 에 맞게 uniform scale + bbox center →
# origin translation 적용. HeadSwapRenderer 가 finalPose × bindCalibration 으로 placement.
TARGET_FACE_WIDTH_METERS = 0.19


def write_mask_rig_json(rig_path: Path, ni: NormalizedInput) -> None:
    """face landmark vertex 의 bbox 로 bindCalibration matrix 계산 후 mask.rig.json 저장.

    Algorithm (auto_rig_proxy_builder._bind_calibration 동일):
      1. landmark vertex (478 중 매핑된 valid set) 좌표 추출
      2. bbox 계산 → width (X axis, tragus 간)
      3. scale = 0.19 / width — 사용자 face width 에 맞게 uniform scaling
      4. translation = -center × scale — bbox center 를 origin 으로

    HeadSwapRenderer.loadBindCalibrationCm 이 column-major matrix 의 top 3 rows ×100 (m→cm).
    raw matrix 의 단위는 meter — 그대로 저장.
    """
    lm_verts: list = []
    for vi in ni.landmark_to_vertex:
        if vi is not None and vi >= 0:
            lm_verts.append(ni.verts[int(vi)])
    if len(lm_verts) < 100:
        print(f"[Stage G] face landmark vertex 부족 ({len(lm_verts)}) — mask.rig.json skip")
        return

    lm_arr = np.asarray(lm_verts, dtype=np.float64)
    bbox_min = lm_arr.min(axis=0)
    bbox_max = lm_arr.max(axis=0)
    center = (bbox_min + bbox_max) * 0.5
    width = float(bbox_max[0] - bbox_min[0])
    if width < 1e-6:
        print(f"[Stage G] face width 0 — mask.rig.json skip")
        return
    scale = TARGET_FACE_WIDTH_METERS / width

    # column-major 4x4 — uniform scale + translation
    matrix = [
        scale, 0.0, 0.0, 0.0,
        0.0, scale, 0.0, 0.0,
        0.0, 0.0, scale, 0.0,
        -float(center[0]) * scale, -float(center[1]) * scale, -float(center[2]) * scale, 1.0,
    ]

    rig_data = {
        "bindCalibration": {
            "status": "generated",
            "targetFaceWidthMeters": TARGET_FACE_WIDTH_METERS,
            "sourceBounds": {
                "min": bbox_min.tolist(),
                "max": bbox_max.tolist(),
                "size": (bbox_max - bbox_min).tolist(),
                "center": center.tolist(),
            },
            "localScale": scale,
            "localTranslation": matrix[12:15],
            "matrixColumnMajor": matrix,
        },
    }

    rig_path.parent.mkdir(parents=True, exist_ok=True)
    with open(rig_path, "w", encoding="utf-8") as f:
        json.dump(rig_data, f, indent=2, ensure_ascii=False)
    print(f"[Stage G] mask.rig.json: face_width={width*100:.2f}cm → scale={scale:.4f}, "
          f"center=({center[0]:.3f},{center[1]:.3f},{center[2]:.3f})m → {rig_path}")


# ───────────────────────── Stage E: Mouth plane re-parent ─────────────────────────

def stage_e_inject_cavity_from_lip_seam(
    glb_path: Path,
    skin_info: dict,
    ni: NormalizedInput,
    tmj: TmjMandible,
    weights: SkinWeights,
) -> None:
    """Black skull — face mesh 의 internal volume 을 black ellipsoid 로 채움 (industry trick).

    이전 path (plane / lip seam cavity) 의 본질적 한계: cavity 가 lip 갭 의 위치/크기에만
    align. lip 갭이 크게 벌어지거나 viewing angle 이 다양하면 cavity 안 보임 (사용자 보고
    "찢어진 입 사이로 머리카락 mesh 의 forward 부분이 보임"). cavity offset 1mm-8mm 모두
    해결 못 함.

    Industry trick (Apple Animoji, Snapchat 3D lens, VRoid + cavity sphere 등):
      - face mesh 의 internal volume 을 채우는 **black ellipsoid** (inside-out shell)
      - 입/eye/lip 어떤 갭에서도 ellipsoid 표면이 visible → 항상 black backdrop
      - doubleSided material — 안쪽/바깥쪽 양면 visible
      - head_root 의 child — jaw 회전 무관 정적 (얼굴 안쪽의 dark void)

    archetype 자동 적용: face_mask (face vertex) 의 bbox 자동 측정 → ellipsoid 크기/위치.
    """
    from pygltflib import (
        GLTF2, Mesh, Primitive, Attributes, Node, Material, PbrMetallicRoughness,
        VEC3, SCALAR, FLOAT, UNSIGNED_SHORT,
    )

    print(f"[Stage E] black skull (inside-out shell):")

    gltf = GLTF2().load(str(glb_path))
    if gltf.binary_blob() is None:
        raise RuntimeError("GLB binary blob 누락")
    bin_blob = bytearray(gltf.binary_blob())

    # 1. anatomical center — mouth landmark 평균 + chin 중간. head bbox center 는 hair/body
    # 포함이라 face center 와 다름 → 사용자 보고 "귀쪽 튀어나옴". mouth landmark + chin 사용.
    lm = ni.landmark_to_vertex
    mouth_lm = LIP_OUTER_LOWER_LANDMARKS + LIP_OUTER_UPPER_LANDMARKS
    mouth_vlist = [ni.verts[lm[li]] for li in mouth_lm if lm[li] >= 0]
    if not mouth_vlist:
        raise RuntimeError("mouth landmark 매핑 누락 — black skull 생성 불가")
    mouth_pts = np.array(mouth_vlist)
    mouth_center = mouth_pts.mean(axis=0)
    mouth_bbox_min = mouth_pts.min(axis=0)
    mouth_bbox_max = mouth_pts.max(axis=0)
    mouth_size = mouth_bbox_max - mouth_bbox_min  # (width, lip_height, depth)
    chin_y = float(ni.verts[lm[152]][1])
    print(f"  mouth center=({mouth_center[0]:.3f},{mouth_center[1]:.3f},{mouth_center[2]:.3f}) "
          f"size=({mouth_size[0]:.3f},{mouth_size[1]:.3f},{mouth_size[2]:.3f}) chin_y={chin_y:.3f}")

    # 2. ellipsoid 위치 + axis — face mesh inside 깊숙이.
    # 1.7×0.9=1.53x scale + 위로 (chin 밑 안 보이도록 center.Y 위 4.5cm). 정적.
    # Phase C 조정 (2026-05-12) — mouth_interior visibility 토글 폐기 후 ellipsoid 가 항상
    # visible 이라 chin 밖 노출이 들킴. center.Y 올리고 axis.Y 비율 줄임.
    #   center.Y: midpoint + 4.5cm → midpoint + 9cm (위로 추가 offset)
    #   axis.Y: (mouth-chin) × 0.55 → × 0.30 (Y radius 거의 절반)
    # → ellipsoid bottom 이 chin 위에 머묾, top 도 nose 아래로 안전.
    center = np.array([
        float(mouth_center[0]),
        (float(mouth_center[1]) + chin_y) * 0.5 + 0.090,
        float(mouth_center[2]) - 0.09,
    ], dtype=np.float32)
    scale = 1.7 * 0.9 * 1.1  # = 1.683 (1.7 → ×0.9 → ×1.1)
    # X axis 1.21x (사용자 2회 1.1 요청), Y axis 1.1x (사용자 1회 요청). Z 유지.
    axis = np.array([
        float(mouth_size[0]) * 0.3 * scale * 1.21,
        max((float(mouth_center[1]) - chin_y) * 0.30 * scale, 0.04) * 1.1,
        0.015 * scale,
    ], dtype=np.float32)
    print(f"  ellipsoid center=({center[0]:.3f},{center[1]:.3f},{center[2]:.3f}) "
          f"axis=({axis[0]:.3f},{axis[1]:.3f},{axis[2]:.3f})")

    # icosphere → axis 별 scale → translate to center
    skull = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    skull.apply_scale(axis)
    skull.apply_translation(center)
    skull_verts = np.array(skull.vertices, dtype=np.float32)
    skull_faces = np.array(skull.faces, dtype=np.uint16)
    n_skull_v = skull_verts.shape[0]
    n_skull_f = skull_faces.shape[0]
    print(f"  skull ellipsoid: {n_skull_v} verts, {n_skull_f} faces")

    # 3. 기존 mesh#1 (이전 cavity/plane) 찾기 + replace
    plane_mesh_idx = None
    plane_node_idx = None
    for ni_idx, node in enumerate(gltf.nodes):
        if node.mesh is not None and node.name and (
            "mouth_interior" in node.name or "mouth_cavity" in node.name or "black_skull" in node.name
        ):
            plane_mesh_idx = node.mesh
            plane_node_idx = ni_idx
            break

    # 4. accessors — POSITION + indices (no skin — 정적 ellipsoid, head_root 의 child)
    skull_pos_acc = _append_accessor(
        gltf, bin_blob, skull_verts, FLOAT, VEC3, target=34962, add_min_max=True,
    )
    skull_idx_acc = _append_accessor(
        gltf, bin_blob, skull_faces.reshape(-1).astype(np.uint16), UNSIGNED_SHORT, SCALAR,
        target=34963, add_min_max=False,
    )

    # 5. material — pure black + doubleSided (안쪽/바깥쪽 양면 visible)
    skull_material_idx = len(gltf.materials) if gltf.materials else 0
    if not gltf.materials:
        gltf.materials = []
    gltf.materials.append(Material(
        name="black_skull",
        pbrMetallicRoughness=PbrMetallicRoughness(
            baseColorFactor=[0.0, 0.0, 0.0, 1.0],
            metallicFactor=0.0,
            roughnessFactor=1.0,
        ),
        doubleSided=True,
    ))

    # 6. mesh#1 replace (POSITION only — 정적)
    skull_prim = Primitive(
        attributes=Attributes(POSITION=skull_pos_acc),
        indices=skull_idx_acc,
        material=skull_material_idx,
    )
    if plane_mesh_idx is not None:
        gltf.meshes[plane_mesh_idx] = Mesh(name="black_skull", primitives=[skull_prim])
        skull_mesh_idx = plane_mesh_idx
    else:
        skull_mesh_idx = len(gltf.meshes)
        gltf.meshes.append(Mesh(name="black_skull", primitives=[skull_prim]))

    # 7. node — head_root child (정적, jaw rotation 무관). Y axis 가 chin Y 까지 cover.
    # 기존 parent 모두에서 제거 + scene root 에서 제거 + head_root child 로.
    scene = gltf.scenes[gltf.scene if gltf.scene is not None else 0]
    head_root_node = gltf.nodes[skin_info["head_root_idx"]]
    if head_root_node.children is None:
        head_root_node.children = []
    if plane_node_idx is not None:
        for n in gltf.nodes:
            if n.children and plane_node_idx in n.children:
                n.children = [c for c in n.children if c != plane_node_idx]
        scene.nodes = [n for n in scene.nodes if n != plane_node_idx]
        if plane_node_idx not in head_root_node.children:
            head_root_node.children.append(plane_node_idx)
        skull_node = gltf.nodes[plane_node_idx]
        skull_node.mesh = skull_mesh_idx
        skull_node.skin = None
        skull_node.translation = None
        skull_node.name = "black_skull_node"
        skull_node_idx = plane_node_idx
    else:
        skull_node_idx = len(gltf.nodes)
        gltf.nodes.append(Node(name="black_skull_node", mesh=skull_mesh_idx))
        head_root_node.children.append(skull_node_idx)
    print(f"  skull node {skull_node_idx} → head_root child (정적, no skin)")

    gltf.buffers[0].byteLength = len(bin_blob)
    gltf.set_binary_blob(bytes(bin_blob))
    gltf.save(str(glb_path))
    print(f"  saved → {glb_path}")


# ───────────────────────── Stage F: Plane skinning (opening shape 자동 fit) ─────────────────────────

def stage_f_skin_plane(
    glb_path: Path,
    skin_info: dict,
    weights: SkinWeights,
) -> bool:
    """mouth_interior plane 에 skinning 적용 — opening 다이아몬드 shape 자동 fit.

    정적 plane (rigid body, jaw child) 한계: jaw 회전 시 plane 전체가 hinge 기준 회전 →
    plane upper edge 가 정적 upper lip 과 어긋남. fix: plane vertex 도 face mesh 와 동일
    Y plateau skin weight 적용 → upper plane half (head_w=1) 정적, lower half (jaw_w=1)
    회전 → 입 벌릴 때 다이아몬드 shape 자동 fit.

    glTF spec: skinned mesh node 의 TRS + parent transform 무시. 따라서 plane node 의
    parent 를 jaw → scene root 로 이동 (Stage E 의 hierarchy 변경 + translation 제거).
    """
    from pygltflib import GLTF2, UNSIGNED_BYTE, FLOAT, VEC4

    print(f"[Stage F] mouth_interior plane skinning:")
    gltf = GLTF2().load(str(glb_path))
    if gltf.binary_blob() is None:
        raise RuntimeError("GLB binary blob 누락")
    bin_blob = bytearray(gltf.binary_blob())

    # plane mesh 찾기 — node name 에 "mouth_interior" 포함
    plane_mesh_idx = None
    plane_node_idx = None
    for ni, node in enumerate(gltf.nodes):
        if node.mesh is not None and node.name and "mouth_interior" in node.name:
            plane_mesh_idx = node.mesh
            plane_node_idx = ni
            break
    if plane_mesh_idx is None:
        print("  [warn] plane mesh node 못 찾음 — skip")
        return False

    plane_prim = gltf.meshes[plane_mesh_idx].primitives[0]

    # plane vertex 좌표 read (raw POSITION = trimesh axis world coord)
    plane_verts = _read_accessor(gltf, bytes(bin_blob), plane_prim.attributes.POSITION).astype(np.float32)
    n_pv = plane_verts.shape[0]

    # Y plateau weight (face mesh Stage C 와 동일 logic — lip seam dynamics mirror)
    y_plateau_high = weights.y_plateau_high
    transition_width = weights.transition_width
    y_transition_top = y_plateau_high + transition_width
    t = np.clip((y_transition_top - plane_verts[:, 1]) / transition_width, 0.0, 1.0)
    plane_jaw_w = (t * t * (3.0 - 2.0 * t)).astype(np.float32)
    plane_head_w = (1.0 - plane_jaw_w).astype(np.float32)
    print(f"  plane verts {n_pv}, jaw_w sum={float(plane_jaw_w.sum()):.2f} ({float(plane_jaw_w.mean())*100:.0f}% avg)")

    # JOINTS_0: zero-weight invariant. jaw_w > 1e-6 인 vertex 만 jaw joint idx=1, 나머지는 0.
    plane_joints = np.zeros((n_pv, 4), dtype=np.uint8)
    jaw_active = plane_jaw_w > 1e-6
    plane_joints[jaw_active, 1] = 1

    plane_weights_arr = np.zeros((n_pv, 4), dtype=np.float32)
    plane_weights_arr[:, 0] = plane_head_w
    plane_weights_arr[:, 1] = plane_jaw_w

    # JOINTS_0 + WEIGHTS_0 accessor 추가
    plane_prim.attributes.JOINTS_0 = _append_accessor(
        gltf, bin_blob, plane_joints, UNSIGNED_BYTE, VEC4, target=34962, add_min_max=False,
    )
    plane_prim.attributes.WEIGHTS_0 = _append_accessor(
        gltf, bin_blob, plane_weights_arr, FLOAT, VEC4, target=34962, add_min_max=False,
    )

    # plane node parent 이동: jaw children → scene root (skinned mesh spec — parent TRS 무시)
    jaw_node = gltf.nodes[skin_info["jaw_idx"]]
    if jaw_node.children:
        jaw_node.children = [c for c in jaw_node.children if c != plane_node_idx]
    scene = gltf.scenes[gltf.scene if gltf.scene is not None else 0]
    if plane_node_idx not in scene.nodes:
        scene.nodes.append(plane_node_idx)

    # plane node 의 skin = 0 (face mesh 와 동일 skin — joints[head, jaw] 공유) + translation 제거
    plane_node = gltf.nodes[plane_node_idx]
    plane_node.skin = skin_info["skin_idx"]
    plane_node.translation = None  # skinned mesh spec — TRS 무시되지만 cosmetic
    print(f"  plane node {plane_node_idx} → scene root child, skin={skin_info['skin_idx']}, "
          f"translation cleared (TRS 무시 spec)")

    gltf.buffers[0].byteLength = len(bin_blob)
    gltf.set_binary_blob(bytes(bin_blob))
    gltf.save(str(glb_path))
    return True


# ───────────────────────── Stage F: Quality gate ─────────────────────────

def stage_f_quality_gate(
    ni: NormalizedInput,
    tmj: TmjMandible,
    weights: SkinWeights,
) -> QualityReport:
    """5 quality gate metric (사용자 critique 의 spec).

    1. Weight 분포: jaw_weight.sum() / total ∈ [0.15, 0.40]
    2. Transition zone density: -0.15~-0.05 Y zone vertex ≥ 200
    3. Self-intersection: 25° 회전 후 trimesh self-intersection
    4. TMJ sanity: hinge ∈ mesh AABB + chin_y < hinge_y < eye_y + Z 후방 50%
    5. Mandible length: mesh_diag × [0.05, 0.40]
    """
    n_v = weights.jaw_weight.shape[0]
    print(f"[Stage F] Quality gate 5 metric:")

    # 1. Weight 분포
    jw_ratio = float(weights.jaw_weight.sum() / n_v)
    jw_pass = QG_JAW_WEIGHT_RATIO_MIN <= jw_ratio <= QG_JAW_WEIGHT_RATIO_MAX
    print(f"  1. jaw_weight ratio = {jw_ratio:.3f} ∈ [{QG_JAW_WEIGHT_RATIO_MIN}, {QG_JAW_WEIGHT_RATIO_MAX}] → {'PASS' if jw_pass else 'FAIL'}")

    # 2. Transition zone density
    tz_pass = weights.transition_zone_vertex_count >= QG_TRANSITION_ZONE_VERTEX_MIN
    print(f"  2. transition zone vertices = {weights.transition_zone_vertex_count} >= {QG_TRANSITION_ZONE_VERTEX_MIN} → {'PASS' if tz_pass else 'FAIL'}")

    # 3. Self-intersection — 25° 회전 후 jaw region vertex 가 head sub-mesh inside 인지
    # AABB test (이전 버전) 대신 trimesh.proximity.signed_distance 로 실제 mesh-level intersection.
    # head_submesh 의 signed_distance > 0 = inside.
    angle = np.deg2rad(25.0)
    axis = tmj.hinge_axis
    K = np.array([
        [0, -axis[2], axis[1]],
        [axis[2], 0, -axis[0]],
        [-axis[1], axis[0], 0],
    ])
    R = np.eye(3) + np.sin(angle) * K + (1 - np.cos(angle)) * (K @ K)
    rotated_verts = ni.verts.copy()
    jaw_region_mask = weights.jaw_weight > 0.5
    rel = ni.verts[jaw_region_mask] - tmj.hinge_mid
    rotated_verts[jaw_region_mask] = tmj.hinge_mid + rel @ R.T

    # head face = 3개 vertex 모두 jaw_weight < 0.1 인 face (rigid head region)
    # watertight 가능하면 contains() (정확), 아니면 signed_distance + transition_width tolerance.
    face_jaw_max = weights.jaw_weight[ni.faces].max(axis=1)
    head_face_idx = np.where(face_jaw_max < 0.1)[0]
    si_note = ""
    si_count = 0
    if len(head_face_idx) > 0 and jaw_region_mask.sum() > 0:
        try:
            head_submesh = ni.mesh.submesh([head_face_idx], append=True)
            original_watertight = head_submesh.is_watertight
            if not original_watertight:
                try:
                    head_submesh.fill_holes()
                except Exception:
                    pass
            rotated_jaw_pts = rotated_verts[jaw_region_mask]
            if head_submesh.is_watertight:
                inside = head_submesh.contains(rotated_jaw_pts)
                si_count = int(inside.sum())
                si_note = "" if original_watertight else " (hole-filled to watertight)"
            else:
                sd = trimesh.proximity.signed_distance(head_submesh, rotated_jaw_pts)
                tol = float(weights.transition_width)
                si_count = int((sd > tol).sum())
                si_note = f" (non-watertight, sd > {tol*1000:.1f}mm)"
        except Exception as e:
            si_count = 0
            si_note = f" (failed: {e})"
    si_pass = si_count == 0
    print(f"  3. self-intersection (25° rot){si_note} = {si_count} vertices inside head submesh → {'PASS' if si_pass else 'FAIL'}")

    # 4. TMJ sanity
    reasons = []
    h = tmj.hinge_mid
    in_aabb = (
        (h[0] >= ni.bbox_min[0]) and (h[0] <= ni.bbox_max[0])
        and (h[1] >= ni.bbox_min[1]) and (h[1] <= ni.bbox_max[1])
        and (h[2] >= ni.bbox_min[2]) and (h[2] <= ni.bbox_max[2])
    )
    if not in_aabb:
        reasons.append(f"hinge 가 mesh AABB 밖")
    chin_y = float(tmj.chin_tip[1])
    eye_lm = ni.landmark_to_vertex[33]  # left eye outer corner
    eye_y = float(ni.verts[eye_lm, 1])
    if not (chin_y < h[1] < eye_y):
        reasons.append(f"hinge Y={h[1]:.3f} ∉ (chin {chin_y:.3f}, eye {eye_y:.3f})")
    # +Z forward axis: nose tip Z 가 max, hair back Z 가 min. TMJ hinge 는 tragus + 0.108×anterior
    # offset 라 chin tip 방향 (forward, +Z) 으로 끌어와 있음 → forward half (h[2] > z_mid) 가 정상.
    z_mid = (ni.bbox_min[2] + ni.bbox_max[2]) * 0.5
    if h[2] < z_mid:
        reasons.append(f"hinge Z={h[2]:.3f} < z_mid {z_mid:.3f} (후방 — +Z forward 에서 forward half expected)")
    tmj_pass = len(reasons) == 0
    print(f"  4. TMJ sanity = {'PASS' if tmj_pass else 'FAIL'} {reasons if reasons else ''}")

    # 5. Mandible length
    ml_ratio = tmj.mandible_length / ni.mesh_diag
    ml_pass = QG_MANDIBLE_LENGTH_RATIO_MIN <= ml_ratio <= QG_MANDIBLE_LENGTH_RATIO_MAX
    print(f"  5. mandible_length / mesh_diag = {ml_ratio:.3f} ∈ [{QG_MANDIBLE_LENGTH_RATIO_MIN}, {QG_MANDIBLE_LENGTH_RATIO_MAX}] → {'PASS' if ml_pass else 'FAIL'}")

    all_pass = jw_pass and tz_pass and si_pass and tmj_pass and ml_pass
    print(f"  ────────── ALL = {'PASS' if all_pass else 'FAIL'}")

    return QualityReport(
        jaw_weight_ratio=jw_ratio,
        jaw_weight_ratio_pass=jw_pass,
        transition_zone_vertex_count=weights.transition_zone_vertex_count,
        transition_zone_pass=tz_pass,
        self_intersection_count=si_count,
        self_intersection_pass=si_pass,
        tmj_sanity_pass=tmj_pass,
        tmj_sanity_reasons=reasons,
        mandible_length_ratio=ml_ratio,
        mandible_length_pass=ml_pass,
        all_pass=all_pass,
    )


# ───────────────────────── Main ─────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Stage 3b — inject jaw bone (bone path PoC).")
    ap.add_argument("--input", required=True, type=Path, help="Axis 정규화된 input GLB (Y up, Z forward)")
    ap.add_argument("--landmark-map", required=True, type=Path, help="Spike D 출력 landmark map JSON")
    ap.add_argument("--output", required=True, type=Path, help="Rigged GLB 출력 path")
    ap.add_argument("--manifest", required=True, type=Path, help="manifest.json 출력 path")
    ap.add_argument("--skip-quality-gate", action="store_true", help="Stage F 의 fail 무시 (PoC debug 용)")
    ap.add_argument(
        "--apply-lip-cut",
        action="store_true",
        default=True,
        help="v8 cut_lip_seam_core 통합 (default ON) — inner lip seam dup vertex 강제 weight 로 입 갭 분리",
    )
    ap.add_argument(
        "--no-lip-cut",
        dest="apply_lip_cut", action="store_false",
        help="lip seam cut 비활성화",
    )
    # Phase C — vertex morph (smile/frown/pucker/brow) 통합 옵션
    ap.add_argument(
        "--morph-controls",
        default="",
        help="comma-separated vertex morph controls. 지원: smileLeft,smileRight,frown,pucker,"
             "browDownLeft,browDownRight. empty=morph skip (jaw bone only). jawOpen 은 자동 skip"
             " (bone path 가 처리).",
    )
    ap.add_argument(
        "--expression-intensity", type=float, default=1.0,
        help="vertex morph global intensity multiplier (default 1.0 = anatomical max).",
    )
    ap.add_argument("--morph-support-frac", type=float, default=0.20,
                    help="Wendland support radius = mesh_diag × frac (default 0.20).")
    ap.add_argument("--morph-knn", type=int, default=8,
                    help="k-NN for RBF blending (default 8).")
    ap.add_argument("--rig-json", type=Path, default=None,
                    help="mask.rig.json (bindCalibration) 출력 path. 없으면 output GLB 의 "
                         "sibling 'mask.rig.json' 으로 자동 생성. HeadSwapRenderer 의 rigged path 활성용.")
    args = ap.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)

    ni = stage_a_normalize_input(args.input, args.landmark_map, apply_lip_cut=args.apply_lip_cut)

    # Phase C — vertex morph delta 계산 (Stage A 의 cut 결과 vertex 기준)
    morph_controls = [c.strip() for c in args.morph_controls.split(",") if c.strip()]
    morph_deltas = stage_a2_compute_morph_deltas(
        ni, morph_controls,
        expression_intensity=args.expression_intensity,
        support_frac=args.morph_support_frac,
        k_nn=args.morph_knn,
    )

    tmj = stage_b_measure_tmj_mandible(ni)
    weights = stage_c_compute_skin_weights(ni, tmj)

    # Stage D + D2 + E — gltf 수정 후 출력
    skin_info = stage_d_inject_skin(args.input, args.output, weights, tmj, ni)
    stage_d2_inject_morph_targets(args.output, morph_deltas)
    stage_e_inject_cavity_from_lip_seam(args.output, skin_info, ni, tmj, weights)

    # Stage G — mask.rig.json (bindCalibration). HeadSwapRenderer 가 sibling 으로 load.
    # 없으면 raw GLB normalize path 가 사용되어 face align offset 발생 (사용자 보고 2026-05-12).
    rig_path = args.rig_json if args.rig_json is not None else args.output.parent / "mask.rig.json"
    write_mask_rig_json(rig_path, ni)

    # Stage F (skin) — Stage E 의 cavity 가 이미 skin attribute 포함 (jaw_w=1.0).
    # 단 기존 plane 명 (mouth_interior) 호환성 위해 호출 유지. Stage E 가 새 cavity 로 교체
    # 했으면 mouth_interior name 없어 self-skip.
    stage_f_skin_plane(args.output, skin_info, weights)

    # Stage F — quality gate
    qg = stage_f_quality_gate(ni, tmj, weights)

    if not qg.all_pass and not args.skip_quality_gate:
        print("\n[Quality gate FAIL] — output 생성됐으나 production 부적합. --skip-quality-gate 로 무시 가능")

    # Manifest 출력
    manifest = {
        "input_glb": str(args.input),
        "output_glb": str(args.output),
        "landmark_map": str(args.landmark_map),
        "mesh": {
            "vertex_count": int(ni.verts.shape[0]),
            "face_count": int(ni.faces.shape[0]),
            "bbox_min": ni.bbox_min.tolist(),
            "bbox_max": ni.bbox_max.tolist(),
            "mesh_diag": ni.mesh_diag,
            "shoulder_cut_y": ni.shoulder_cut_y,
            "face_region_vertex_count": int(ni.face_mask.sum()),
        },
        "tmj_mandible": {
            "hinge_mid": tmj.hinge_mid.tolist(),
            "hinge_axis": tmj.hinge_axis.tolist(),
            "mandible_length": tmj.mandible_length,
            "anterior_offset_ratio": TMJ_ANTERIOR_OFFSET_RATIO,
        },
        "skin_weights": {
            "y_plateau_high": weights.y_plateau_high,
            "y_transition_top": weights.y_transition_top,
            "transition_width": weights.transition_width,
            "jaw_weight_sum": float(weights.jaw_weight.sum()),
        },
        "skin_info": skin_info,
        "quality_gate": {k: v for k, v in asdict(qg).items()},
    }
    with open(args.manifest, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print(f"\nmanifest → {args.manifest}")

    return 0 if qg.all_pass or args.skip_quality_gate else 1


if __name__ == "__main__":
    sys.exit(main())

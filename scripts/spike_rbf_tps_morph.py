#!/usr/bin/env python3
"""Spike A: RBF/TPS landmark-driven mesh deformation 정공법 검증.

목적: 53k vert mesh + 468 canonical anchor + per-frame displacement 으로
풀 mesh deform 가능한지 + 타이밍/메모리 cost 측정.

이번 스파이크는 아직 'real' canonical anchor 매핑은 안 함 (Spike B 영역).
대신 face 영역에서 K 개 vertex 를 sample 하여 anchor 로 두고, jaw open-style
synthetic displacement (lower face 를 -Y 로 2cm 평행이동) 을 줘서 TPS plumbing
+ 결과 mesh 의 시각 cleanness + solve/apply timing + memory footprint 를 본다.

다음 단계:
  Spike B: 실제 MediaPipe canonical 468 landmark → mesh surface anchor 매핑
  Spike C: K<<468 로 줄여 GPU/모바일 적합 사이즈 확인
  Spike D: Filament custom material + per-frame GPU 적용

사용법:
    python scripts/spike_rbf_tps_morph.py \\
      --input  /path/to/red_hair_plain.glb \\
      --output /tmp/red_hair_deformed.glb \\
      --anchors 68

red_hair_plain.glb 는 Draco 가 decode 된 plain GLB. 만드는 법:
    gltf-transform copy red_hair.glb red_hair_plain.glb
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import trimesh
from scipy.interpolate import RBFInterpolator


def select_face_anchors(verts: np.ndarray, k: int) -> np.ndarray:
    """Front-half + upper-half (face region) 에서 K 개 vertex index 균등 샘플링.

    Hair / shoulders / back 영역 제외. spike 단계의 임시 sampling — Spike B 에서
    실제 canonical 468 landmark 매핑으로 교체.
    """
    bbox_min = verts.min(axis=0)
    bbox_max = verts.max(axis=0)
    extents = bbox_max - bbox_min

    # Face region 추정: 전반부 (z > 0) + 상단 60% (y > 40% from bottom)
    z_threshold = bbox_min[2] + extents[2] * 0.5     # front 절반
    y_threshold = bbox_min[1] + extents[1] * 0.40    # 위 60%

    in_face_mask = (verts[:, 2] > z_threshold) & (verts[:, 1] > y_threshold)
    candidate_idx = np.flatnonzero(in_face_mask)
    print(f"  face region candidates: {len(candidate_idx)} (of {len(verts)})")

    if len(candidate_idx) < k:
        raise RuntimeError(f"face region has only {len(candidate_idx)} vertices, need {k}")

    # k-furthest-point sampling 으로 균등 분포.
    rng = np.random.default_rng(seed=42)
    seed = candidate_idx[rng.integers(len(candidate_idx))]
    selected = [int(seed)]
    pool = np.setdiff1d(candidate_idx, [seed])
    pool_pos = verts[pool]

    while len(selected) < k:
        sel_pos = verts[selected]
        # 각 candidate 의 nearest selected 까지 거리.
        diff = pool_pos[:, None, :] - sel_pos[None, :, :]
        d = np.linalg.norm(diff, axis=2).min(axis=1)
        nxt_local = int(np.argmax(d))
        selected.append(int(pool[nxt_local]))
        pool = np.delete(pool, nxt_local)
        pool_pos = np.delete(pool_pos, nxt_local, axis=0)

    return np.array(selected, dtype=np.int64)


def synthetic_jaw_drop(anchor_pos: np.ndarray, drop_cm: float = 2.0) -> np.ndarray:
    """Lower-half anchors 만 -Y 로 drop_cm 평행이동. 'jaw open' 시뮬레이션."""
    bbox_min = anchor_pos.min(axis=0)
    bbox_max = anchor_pos.max(axis=0)
    y_mid = (bbox_min[1] + bbox_max[1]) * 0.5

    # mesh 단위가 메터인 듯 (extents 0.85m head). drop_cm → drop_m.
    drop_m = drop_cm / 100.0

    disp = np.zeros_like(anchor_pos)
    lower_mask = anchor_pos[:, 1] < y_mid
    disp[lower_mask, 1] = -drop_m
    return disp


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="plain GLB (Draco 디코드된)")
    ap.add_argument("--output", required=True, help="deformed GLB 출력 경로")
    ap.add_argument("--anchors", type=int, default=68, help="anchor 개수 K (default 68)")
    ap.add_argument(
        "--drop-cm", type=float, default=2.0, help="jaw drop 시뮬 거리 (cm)"
    )
    args = ap.parse_args()

    in_path = Path(args.input)
    out_path = Path(args.output)
    if not in_path.exists():
        print(f"입력 GLB 없음: {in_path}", file=sys.stderr)
        return 1
    out_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"[1/6] 로드 — {in_path}")
    t0 = time.perf_counter()
    mesh = trimesh.load(str(in_path), force="mesh", process=False)
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    t_load = time.perf_counter() - t0
    print(
        f"      verts={verts.shape[0]:,}  faces={faces.shape[0]:,}  "
        f"bbox={tuple(np.round(verts.max(0) - verts.min(0), 3))}  "
        f"load={t_load*1000:.1f}ms"
    )

    print(f"[2/6] anchor 선택 — K={args.anchors}")
    t0 = time.perf_counter()
    anchor_idx = select_face_anchors(verts, args.anchors)
    anchor_pos = verts[anchor_idx]
    t_anchor = time.perf_counter() - t0
    print(f"      anchors selected in {t_anchor*1000:.1f}ms")

    print(f"[3/6] synthetic displacement (jaw drop {args.drop_cm}cm)")
    target_disp = synthetic_jaw_drop(anchor_pos, drop_cm=args.drop_cm)
    n_moving = int((np.linalg.norm(target_disp, axis=1) > 1e-9).sum())
    print(f"      {n_moving}/{len(anchor_idx)} anchors moving")

    print(f"[4/6] TPS fit — RBFInterpolator(thin_plate_spline)")
    t0 = time.perf_counter()
    rbf = RBFInterpolator(anchor_pos, target_disp, kernel="thin_plate_spline")
    t_fit = time.perf_counter() - t0
    print(f"      fit  : {t_fit*1000:.1f}ms")

    print(f"[5/6] apply — {len(verts):,} vertices")
    t0 = time.perf_counter()
    delta = rbf(verts)  # (N, 3)
    t_apply = time.perf_counter() - t0
    deformed = verts + delta
    print(f"      apply: {t_apply*1000:.1f}ms")
    print(f"      max disp magnitude: {np.linalg.norm(delta, axis=1).max()*100:.2f}cm")
    print(f"      mean disp magnitude: {np.linalg.norm(delta, axis=1).mean()*100:.2f}cm")

    # Anchor 위치 검증: TPS 가 정확히 통과해야 함.
    expected_anchor_disp = target_disp
    actual_anchor_disp = delta[anchor_idx]
    anchor_residual = np.linalg.norm(expected_anchor_disp - actual_anchor_disp, axis=1).max()
    print(f"      anchor residual (max): {anchor_residual*1e6:.3f} um (이상이면 TPS bug)")

    print(f"[6/6] 출력 저장 — {out_path}")
    deformed_mesh = trimesh.Trimesh(vertices=deformed, faces=faces, process=False)
    deformed_mesh.export(str(out_path))
    print(f"      output bytes: {out_path.stat().st_size:,}")

    print()
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"  mesh:   {verts.shape[0]:,} verts  /  {faces.shape[0]:,} tris")
    print(f"  anchors:{args.anchors}")
    print(f"  fit time:   {t_fit*1000:7.1f} ms  (offline, 1회 per asset)")
    print(f"  apply time: {t_apply*1000:7.1f} ms  (per frame)")
    print(f"  total per-frame budget @ 30fps = 33.3 ms")
    print(f"  per-frame CPU 비율: {(t_apply*1000)/33.3*100:5.1f}% of 30fps budget")

    # Memory footprint estimate.
    weight_matrix_size_bytes = (args.anchors + 4) * (args.anchors + 4) * 8 + (args.anchors * 3) * 8
    print(f"  RBF 내부 weight matrix ~{weight_matrix_size_bytes/1024:.1f}KB (sparse RBF 가능 시 더 작음)")

    print()
    print("Risk 평가:")
    if t_apply * 1000 > 33.3 * 0.5:
        print("  ⚠️  apply 시간 30fps 의 50% 초과 — GPU shader 로 옮겨야 함")
    else:
        print("  ✅ apply 시간 OK")
    if anchor_residual > 1e-5:
        print(f"  ⚠️  anchor residual {anchor_residual:.6f} — TPS solver 점검 필요")
    else:
        print("  ✅ TPS exact interpolation 통과")

    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Spike B: Wendland compact-support RBF + k-nearest precompute 검증.

Spike A (TPS) 의 핵심 issue 두 개 해결 시도:
  1. CPU apply 시간 30fps 의 1.5-5x — sparse k-nearest 으로 vertex×K_NN 만 평가
  2. TPS global support (p50 ≈ max) — Wendland compact-support 로 local 효과

세 variant 비교:
  A. TPS (baseline, Spike A)
  B. Wendland C² (compact-support, dense)
  C. k-nearest Shepard weighted (가장 sparse, 모바일 후보)

각 variant 측정:
  - p50/p99/max displacement (local 효과 정량)
  - fit / apply 시간
  - B matrix 사이즈 (precomputed sparse weights, 모바일 메모리 고려)
  - mesh integrity (degenerate triangle, NaN)

Wendland C² kernel:
  φ(r) = (1 - r/R)⁴ · (1 + 4r/R)    r ≤ R
       = 0                            r > R
  R = support radius. 작을수록 local.

K-nearest Shepard:
  v 의 K_NN 개 nearest anchor 만 사용. weight = 1/d² normalized.
  vertex × K_NN sparse matrix 로 mobile 친화.

사용법:
  python scripts/spike_rbf_wendland_morph.py \\
    --input  red_hair_plain.glb \\
    --output-dir /tmp/wendland \\
    --anchors 50
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import trimesh
from scipy.interpolate import RBFInterpolator
from scipy.spatial import cKDTree


def select_face_anchors(verts: np.ndarray, k: int) -> np.ndarray:
    """k-FPS sampling in face region (Spike A 와 동일)."""
    bbox_min, bbox_max = verts.min(0), verts.max(0)
    extents = bbox_max - bbox_min
    in_face = (verts[:, 2] > bbox_min[2] + extents[2] * 0.5) & (
        verts[:, 1] > bbox_min[1] + extents[1] * 0.40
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


def synthetic_jaw_drop(anchor_pos: np.ndarray, drop_cm: float = 2.0) -> np.ndarray:
    bbox_min, bbox_max = anchor_pos.min(0), anchor_pos.max(0)
    y_mid = (bbox_min[1] + bbox_max[1]) * 0.5
    drop_m = drop_cm / 100.0
    disp = np.zeros_like(anchor_pos)
    disp[anchor_pos[:, 1] < y_mid, 1] = -drop_m
    return disp


def deformation_stats(delta: np.ndarray, label: str) -> dict:
    mag = np.linalg.norm(delta, axis=1)
    return {
        "label": label,
        "max_cm": float(mag.max() * 100),
        "p99_cm": float(np.percentile(mag, 99) * 100),
        "p50_cm": float(np.percentile(mag, 50) * 100),
        "p10_cm": float(np.percentile(mag, 10) * 100),
        "zero_count": int((mag < 1e-9).sum()),
        "nan": bool(np.isnan(delta).any()),
    }


def variant_tps(verts, anchor_pos, anchor_disp):
    """A. Dense TPS (Spike A baseline)."""
    t0 = time.perf_counter()
    rbf = RBFInterpolator(anchor_pos, anchor_disp, kernel="thin_plate_spline")
    t_fit = time.perf_counter() - t0
    t0 = time.perf_counter()
    delta = rbf(verts)
    t_apply = time.perf_counter() - t0
    K = len(anchor_pos)
    weight_bytes = (K + 4) * (K + 4) * 8 + K * 3 * 8  # solver internal
    return delta, t_fit, t_apply, weight_bytes, "dense (no precompute matrix saved)"


def variant_wendland_dense(verts, anchor_pos, anchor_disp, support_radius):
    """B. Wendland C² compact-support, dense apply.

    각 vertex 에 대해 모든 anchor 의 distance 계산 후 R 안의 것만 사용.
    """
    t0 = time.perf_counter()
    # Wendland 는 RBFInterpolator 미지원. 직접 fit:
    # 1) anchor 사이 W kernel matrix
    # 2) solve W @ c = disp (no polynomial term — local kernel)
    K = len(anchor_pos)
    diff_aa = anchor_pos[:, None, :] - anchor_pos[None, :, :]
    dist_aa = np.linalg.norm(diff_aa, axis=2)
    W = wendland_c2(dist_aa, support_radius)
    # ridge for stability
    W += np.eye(K) * 1e-6
    coeffs = np.linalg.solve(W, anchor_disp)  # (K, 3)
    t_fit = time.perf_counter() - t0

    t0 = time.perf_counter()
    diff_va = verts[:, None, :] - anchor_pos[None, :, :]
    dist_va = np.linalg.norm(diff_va, axis=2)  # (N, K)
    Wva = wendland_c2(dist_va, support_radius)  # (N, K)
    delta = Wva @ coeffs  # (N, 3)
    t_apply = time.perf_counter() - t0

    # B matrix sparsity 측정
    nonzero_per_row = (Wva != 0).sum(axis=1)
    avg_active_anchors = float(nonzero_per_row.mean())
    weight_bytes = int(verts.shape[0] * avg_active_anchors * 8)  # if stored sparse
    return (
        delta,
        t_fit,
        t_apply,
        weight_bytes,
        f"avg active anchors per vert: {avg_active_anchors:.1f}/{K}",
    )


def variant_knn_wendland_renorm(verts, anchor_pos, anchor_disp, k_nn, support_radius):
    """E. k-nearest + Wendland + per-vertex renormalize within k_nn subset.

    weights = Wendland(d, R) within k_nn. If sum > 0 → normalize. If 0 → no movement.
    Partition of unity ON the k_nn subset. R 밖이면 0 ★. 안이면 정확히 disp blending.
    """
    t0 = time.perf_counter()
    tree = cKDTree(anchor_pos)
    dists, idxs = tree.query(verts, k=k_nn)
    raw_w = wendland_c2(dists, support_radius)  # (N, k_nn)
    sum_w = raw_w.sum(axis=1, keepdims=True)
    weights = np.where(sum_w > 1e-12, raw_w / np.where(sum_w > 0, sum_w, 1), 0)
    t_fit = time.perf_counter() - t0

    t0 = time.perf_counter()
    delta = np.einsum("nk,nkd->nd", weights, anchor_disp[idxs])
    t_apply = time.perf_counter() - t0

    weight_bytes = verts.shape[0] * k_nn * (4 + 4)
    nonzero = (weights != 0).sum()
    return (
        delta,
        t_fit,
        t_apply,
        weight_bytes,
        f"k_nn={k_nn} + Wendland R={support_radius:.3f}m + renorm, active={nonzero/verts.shape[0]:.2f}",
    )


def variant_knn_wendland(verts, anchor_pos, anchor_disp, k_nn, support_radius):
    """D. k-nearest + Wendland weight (no normalization).

    각 vertex 가 가장 가까운 k_nn anchor 만 query.
    Wendland C² weight (R 밖에선 0) 적용. **정규화 안 함** — partition of unity
    포기하고 compact-support 보장. R 밖 anchor 들은 자동으로 0 contribution.
    가장 모바일 친화 + local 효과 동시 확보.
    """
    t0 = time.perf_counter()
    tree = cKDTree(anchor_pos)
    dists, idxs = tree.query(verts, k=k_nn)  # (N, k_nn)
    weights = wendland_c2(dists, support_radius)  # (N, k_nn). R 밖은 0
    t_fit = time.perf_counter() - t0

    t0 = time.perf_counter()
    delta = np.einsum("nk,nkd->nd", weights, anchor_disp[idxs])
    t_apply = time.perf_counter() - t0

    weight_bytes = verts.shape[0] * k_nn * (4 + 4)  # idx + weight
    nonzero = (weights != 0).sum()
    avg_active = nonzero / verts.shape[0]
    return (
        delta,
        t_fit,
        t_apply,
        weight_bytes,
        f"k_nn={k_nn} + Wendland R={support_radius:.3f}m, avg active per vert: {avg_active:.2f}",
    )


def variant_knn_shepard(verts, anchor_pos, anchor_disp, k_nn):
    """C. k-nearest Shepard inverse-distance weighting.

    각 vertex 가 가장 가까운 k_nn anchor 만 사용. weight = 1/(d² + ε) normalized.
    가장 sparse + 모바일 친화 (precomputed (vertex_idx, anchor_idx, weight) tuple).
    """
    t0 = time.perf_counter()
    tree = cKDTree(anchor_pos)
    dists, idxs = tree.query(verts, k=k_nn)  # (N, k_nn)
    eps = 1e-6
    raw_w = 1.0 / (dists ** 2 + eps)
    weights = raw_w / raw_w.sum(axis=1, keepdims=True)  # normalize
    t_fit = time.perf_counter() - t0  # 사실 fit 이 아니라 precompute

    t0 = time.perf_counter()
    # delta[i] = sum_j weights[i,j] * anchor_disp[idxs[i,j]]
    delta = np.einsum("nk,nkd->nd", weights, anchor_disp[idxs])
    t_apply = time.perf_counter() - t0

    # 모바일 메모리: vertex 마다 (k_nn idx + k_nn weight) → 압축 가능
    weight_bytes = verts.shape[0] * k_nn * (4 + 4)  # idx int32 + weight f32
    return (
        delta,
        t_fit,
        t_apply,
        weight_bytes,
        f"sparse {k_nn}-nearest, weights normalized",
    )


def wendland_c2(r: np.ndarray, R: float) -> np.ndarray:
    """Wendland C² compactly supported RBF.

    φ(r) = (1 - r/R)⁴ · (1 + 4r/R)    r ≤ R
         = 0                          r > R
    """
    rn = np.clip(r / R, 0.0, 1.0)
    base = (1.0 - rn) ** 4 * (1.0 + 4.0 * rn)
    base[r > R] = 0.0
    return base


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--anchors", type=int, default=50)
    ap.add_argument("--drop-cm", type=float, default=2.0)
    ap.add_argument("--support-frac", type=float, default=0.20,
                    help="Wendland support R = mesh_diag × support_frac (default 0.20)")
    ap.add_argument("--knn", type=int, default=8)
    args = ap.parse_args()

    in_path = Path(args.input)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[load] {in_path}")
    mesh = trimesh.load(str(in_path), force="mesh", process=False)
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    print(f"  verts={verts.shape[0]:,}  faces={faces.shape[0]:,}")

    diag = float(np.linalg.norm(verts.max(0) - verts.min(0)))
    R = diag * args.support_frac
    print(f"  mesh diag={diag:.3f} m, Wendland R={R:.3f} m ({R*100:.1f}cm)")

    print(f"[anchors] selecting K={args.anchors} ...")
    anchor_idx = select_face_anchors(verts, args.anchors)
    anchor_pos = verts[anchor_idx]
    anchor_disp = synthetic_jaw_drop(anchor_pos, drop_cm=args.drop_cm)
    n_moving = int((np.linalg.norm(anchor_disp, axis=1) > 1e-9).sum())
    print(f"  K={args.anchors} ({n_moving} moving)")

    variants = []

    print("\n=== Variant A: Dense TPS ===")
    delta, t_fit, t_apply, wbytes, note = variant_tps(verts, anchor_pos, anchor_disp)
    stats = deformation_stats(delta, "TPS")
    print(f"  fit={t_fit*1000:.1f}ms  apply={t_apply*1000:.1f}ms  weights={wbytes/1024:.1f}KB")
    print(f"  disp: max={stats['max_cm']:.2f}cm  p99={stats['p99_cm']:.2f}cm  p50={stats['p50_cm']:.2f}cm  p10={stats['p10_cm']:.2f}cm  zero={stats['zero_count']}")
    print(f"  note: {note}")
    out_glb = out_dir / "deformed_tps.glb"
    trimesh.Trimesh(vertices=verts + delta, faces=faces, process=False).export(str(out_glb))
    variants.append(("A. TPS", t_fit, t_apply, wbytes, stats))

    print("\n=== Variant B: Wendland C² (compact-support, dense) ===")
    delta, t_fit, t_apply, wbytes, note = variant_wendland_dense(
        verts, anchor_pos, anchor_disp, R
    )
    stats = deformation_stats(delta, "Wendland-dense")
    print(f"  fit={t_fit*1000:.1f}ms  apply={t_apply*1000:.1f}ms  weights={wbytes/1024:.1f}KB")
    print(f"  disp: max={stats['max_cm']:.2f}cm  p99={stats['p99_cm']:.2f}cm  p50={stats['p50_cm']:.2f}cm  p10={stats['p10_cm']:.2f}cm  zero={stats['zero_count']}")
    print(f"  note: {note}")
    out_glb = out_dir / "deformed_wendland.glb"
    trimesh.Trimesh(vertices=verts + delta, faces=faces, process=False).export(str(out_glb))
    variants.append(("B. Wendland", t_fit, t_apply, wbytes, stats))

    print(f"\n=== Variant C: k-nearest Shepard (k={args.knn}) ===")
    delta, t_fit, t_apply, wbytes, note = variant_knn_shepard(
        verts, anchor_pos, anchor_disp, args.knn
    )
    stats = deformation_stats(delta, "knn-Shepard")
    print(f"  fit={t_fit*1000:.1f}ms  apply={t_apply*1000:.1f}ms  weights={wbytes/1024:.1f}KB")
    print(f"  disp: max={stats['max_cm']:.2f}cm  p99={stats['p99_cm']:.2f}cm  p50={stats['p50_cm']:.2f}cm  p10={stats['p10_cm']:.2f}cm  zero={stats['zero_count']}")
    print(f"  note: {note}")
    out_glb = out_dir / "deformed_knn.glb"
    trimesh.Trimesh(vertices=verts + delta, faces=faces, process=False).export(str(out_glb))
    variants.append(("C. k-NN Shepard", t_fit, t_apply, wbytes, stats))

    print(f"\n=== Variant D: k-nearest + Wendland raw (k={args.knn}, R={R:.3f}m) ===")
    delta, t_fit, t_apply, wbytes, note = variant_knn_wendland(
        verts, anchor_pos, anchor_disp, args.knn, R
    )
    stats = deformation_stats(delta, "knn-Wendland")
    print(f"  fit={t_fit*1000:.1f}ms  apply={t_apply*1000:.1f}ms  weights={wbytes/1024:.1f}KB")
    print(f"  disp: max={stats['max_cm']:.2f}cm  p99={stats['p99_cm']:.2f}cm  p50={stats['p50_cm']:.2f}cm  p10={stats['p10_cm']:.2f}cm  zero={stats['zero_count']}")
    print(f"  note: {note}")
    out_glb = out_dir / "deformed_knn_wendland.glb"
    trimesh.Trimesh(vertices=verts + delta, faces=faces, process=False).export(str(out_glb))
    variants.append(("D. k-NN+Wendland raw", t_fit, t_apply, wbytes, stats))

    print(f"\n=== Variant E: k-NN + Wendland + renorm (k={args.knn}, R={R:.3f}m) ===")
    delta, t_fit, t_apply, wbytes, note = variant_knn_wendland_renorm(
        verts, anchor_pos, anchor_disp, args.knn, R
    )
    stats = deformation_stats(delta, "knn-Wendland-renorm")
    print(f"  fit={t_fit*1000:.1f}ms  apply={t_apply*1000:.1f}ms  weights={wbytes/1024:.1f}KB")
    print(f"  disp: max={stats['max_cm']:.2f}cm  p99={stats['p99_cm']:.2f}cm  p50={stats['p50_cm']:.2f}cm  p10={stats['p10_cm']:.2f}cm  zero={stats['zero_count']}")
    print(f"  note: {note}")
    out_glb = out_dir / "deformed_knn_wendland_renorm.glb"
    trimesh.Trimesh(vertices=verts + delta, faces=faces, process=False).export(str(out_glb))
    variants.append(("E. k-NN+W renorm", t_fit, t_apply, wbytes, stats))

    print("\n" + "=" * 76)
    print(f"{'Variant':<18} {'fit ms':>8} {'apply ms':>9} {'30fps%':>7} {'weights KB':>11} {'p50/max ratio':>14}")
    print("-" * 76)
    for name, t_fit, t_apply, wbytes, stats in variants:
        ratio = stats["p50_cm"] / max(stats["max_cm"], 1e-9)
        print(
            f"{name:<18} {t_fit*1000:>8.1f} {t_apply*1000:>9.1f} "
            f"{(t_apply*1000)/33.3*100:>6.1f}% {wbytes/1024:>10.1f} "
            f"{ratio:>14.3f}"
        )
    print()
    print("이상적: p50/max → 0 (local), apply → < 16ms (60fps), weights → fits 모바일 RAM")
    print(f"\n출력 GLB: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

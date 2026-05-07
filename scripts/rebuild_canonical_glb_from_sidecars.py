#!/usr/bin/env python3
"""Rebuild a small canonical mask.glb from existing runtime sidecars."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image
import trimesh


HEAD_WIDTH_METERS = 0.16


def rebuild(bundle_dir: Path) -> Path:
    indices_path = bundle_dir / "mask.indices.bin"
    uvs_path = bundle_dir / "mask.uvs.bin"
    texture_path = bundle_dir / "mask.face.jpg"
    output_path = bundle_dir / "mask.glb"

    for path in (indices_path, uvs_path, texture_path):
        if not path.is_file():
            raise FileNotFoundError(f"missing required sidecar: {path}")

    indices = np.fromfile(indices_path, dtype="<u4")
    if indices.size % 3 != 0:
        raise ValueError(f"indices count must be divisible by 3: {indices.size}")
    faces = indices.reshape((-1, 3)).astype(np.int64, copy=False)

    uv = np.fromfile(uvs_path, dtype="<f4")
    if uv.size % 2 != 0:
        raise ValueError(f"uv float count must be divisible by 2: {uv.size}")
    uv = uv.reshape((-1, 2)).astype(np.float32, copy=False)

    vertices = np.zeros((uv.shape[0], 3), dtype=np.float32)
    vertices[:, 0] = (uv[:, 0] - 0.5) * HEAD_WIDTH_METERS
    vertices[:, 1] = (uv[:, 1] - 0.5) * HEAD_WIDTH_METERS

    texture = Image.open(texture_path).convert("RGB")
    visuals = trimesh.visual.texture.TextureVisuals(uv=uv, image=texture)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, visual=visuals, process=False)
    mesh.export(str(output_path))
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild canonical mask.glb from sidecar files.")
    parser.add_argument("bundle_dir", type=Path)
    args = parser.parse_args()
    output = rebuild(args.bundle_dir)
    print(f"[ok] wrote {output} ({output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

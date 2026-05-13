#!/usr/bin/env python3
"""Write the red_hair_mv_debug face-patch-only bundle manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
MASK_TRYON = ASSETS / "mask_tryon"
MASK_ID = "red_hair_mv_debug"
PROFILE = "hybrid_canonical_overlay"
MORPH_QUALITY = "face_patch_only_glb_hidden"
RELEASE_GLB_LIMIT_BYTES = 32 * 1024 * 1024
RUNTIME_GLB_LIMIT_BYTES = 96 * 1024 * 1024
RUNTIME_FILES = (
    "mask.rig.json",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_spec(path: Path, asset_path: str | None = None) -> dict[str, object]:
    spec: dict[str, object] = {
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }
    if asset_path is not None:
        spec["asset"] = asset_path
    return spec


def verify_manifest(bundle_dir: Path, manifest: dict[str, object]) -> None:
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValueError("manifest files must be an object")
    if "mask.glb" in files:
        raise ValueError("red_hair_mv_debug must not package mask.glb")
    for name, raw_spec in files.items():
        if not isinstance(raw_spec, dict):
            raise ValueError(f"file spec for {name} must be an object")
        asset = raw_spec.get("asset")
        path = ASSETS / asset if isinstance(asset, str) and asset else bundle_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"missing manifest file: {path}")
        if raw_spec.get("bytes") != path.stat().st_size:
            raise ValueError(f"{name} byte mismatch")
        if raw_spec.get("sha256") != sha256_file(path):
            raise ValueError(f"{name} sha256 mismatch")


def write_manifest(mask_id: str = MASK_ID) -> Path:
    if mask_id != MASK_ID:
        raise ValueError(f"unsupported mask id: {mask_id}")

    bundle_dir = MASK_TRYON / mask_id
    if not bundle_dir.is_dir():
        raise FileNotFoundError(f"missing bundle dir: {bundle_dir}")

    files: dict[str, dict[str, object]] = {}
    for name in RUNTIME_FILES:
        path = bundle_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"missing bundle file: {path}")
        files[name] = file_spec(path)

    shared_material = MASK_TRYON / "canonical_unlit.filamat"
    if not shared_material.is_file():
        raise FileNotFoundError(f"missing shared material: {shared_material}")
    files["canonical_unlit.filamat"] = file_spec(
        shared_material,
        "mask_tryon/canonical_unlit.filamat",
    )

    manifest = {
        "bundleVersion": 1,
        "maskId": mask_id,
        "profile": PROFILE,
        "morphQuality": MORPH_QUALITY,
        "releaseLimitBytes": RELEASE_GLB_LIMIT_BYTES,
        "runtimeHardLimitBytes": RUNTIME_GLB_LIMIT_BYTES,
        "files": files,
    }
    verify_manifest(bundle_dir, manifest)

    out_path = bundle_dir / "mask.bundle.json"
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False))
        handle.write("\n")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mask-id",
        choices=(MASK_ID,),
        default=MASK_ID,
        help="Only red_hair_mv_debug is supported in the MVP face patch bundle.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the existing manifest without rewriting it.",
    )
    args = parser.parse_args()

    if args.check:
        bundle_dir = MASK_TRYON / args.mask_id
        manifest_path = bundle_dir / "mask.bundle.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"missing manifest: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        verify_manifest(bundle_dir, manifest)
        print(f"[ok] verified {manifest_path}")
        return 0

    path = write_manifest(args.mask_id)
    print(f"[ok] wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

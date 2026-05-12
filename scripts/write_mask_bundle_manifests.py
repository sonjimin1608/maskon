#!/usr/bin/env python3
"""Write hash/size manifests for packaged mask_tryon bundles."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
MASK_TRYON = ASSETS / "mask_tryon"
MASK_IDS = ("pink_hair", "red_hair", "red_hair_mv_debug")
RELEASE_GLB_LIMIT_BYTES = 32 * 1024 * 1024
RUNTIME_GLB_LIMIT_BYTES = 96 * 1024 * 1024
RELEASE_SIZE_PROFILES = {
    "mobile_proxy_morph",
    "mobile_local_delta_morph",
    "mobile_local_landmark_delta",
    "mobile_source_landmark_sparse",
    "release",
    "hybrid_canonical_overlay",
}
PROFILE_CHOICES = (
    "mobile_proxy_morph",
    "mobile_local_delta_morph",
    "mobile_local_landmark_delta",
    "mobile_source_landmark_sparse",
    "release",
    "debug",
    "test_fixture",
    "canonical_recovery",
    "hybrid_canonical_outer",
    "hybrid_canonical_overlay",
)
RUNTIME_FILES = (
    "mask.glb",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
    "mask.face.jpg",
)
FACE_PATCH_ONLY_RUNTIME_FILES = (
    "mask.rig.json",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
)
LOCAL_DELTA_MORPH_RUNTIME_FILES = (
    "mask.glb",
    "mask.rig.json",
)
LOCAL_LANDMARK_DELTA_RUNTIME_FILES = (
    "mask.glb",
    "mask.base_positions.bin",
    "mask.deform_weights.bin",
    "mask.landmark_source_map.bin",
    "mask.source_indices.bin",
    "mask.source_tangents.bin",
    "mask.source_uvs.bin",
    "mask.rig.json",
)
SOURCE_LANDMARK_SPARSE_RUNTIME_FILES = (
    "mask.glb",
    "mask.rig.json",
    "mask.base_positions.bin",
    "mask.source_indices.bin",
    "mask.source_uvs.bin",
    "mask.source_tangents.bin",
    "mask.deform_weights.bin",
    "mask.sparse_vertex_offsets.bin",
    "mask.sparse_landmark_indices.bin",
    "mask.sparse_landmark_weights.bin",
)
OPTIONAL_RUNTIME_FILES = (
    "mask.rig.json",
    "mask.blendshapes.bin",
    "generated_regions.json",
    "source_regions.json",
    "qa_preview_stats.json",
    "auto_rig_report.json",
    "proxy.glb",
    "proxy_regions.json",
    "proxy_build_report.json",
    "proxy_source_map.json",
)
CANONICAL_OVERLAY_OPTIONAL_RUNTIME_FILES = (
    "mask.rig.json",
)
LOCAL_DELTA_MORPH_OPTIONAL_RUNTIME_FILES = ()
LOCAL_LANDMARK_DELTA_OPTIONAL_RUNTIME_FILES = ()
SOURCE_LANDMARK_SPARSE_OPTIONAL_RUNTIME_FILES = ()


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


def uses_face_patch_only_manifest(mask_id: str, profile: str, morph_quality: str) -> bool:
    return mask_id in {"red_hair", "red_hair_mv_debug"} and (
        profile == "hybrid_canonical_overlay"
        or morph_quality == "face_patch_only_glb_hidden"
    )


def validate_profile_size(bundle_dir: Path, profile: str, *, requires_glb: bool = True) -> None:
    if not requires_glb:
        return
    mask_glb = bundle_dir / "mask.glb"
    size = mask_glb.stat().st_size
    if size > RUNTIME_GLB_LIMIT_BYTES:
        raise ValueError(
            f"{bundle_dir.name}: mask.glb exceeds hard runtime limit "
            f"({size} > {RUNTIME_GLB_LIMIT_BYTES})"
        )
    if profile in RELEASE_SIZE_PROFILES and size > RELEASE_GLB_LIMIT_BYTES:
        raise ValueError(
            f"{bundle_dir.name}: {profile} mask.glb exceeds mobile release budget "
            f"({size} > {RELEASE_GLB_LIMIT_BYTES})"
        )


def verify_manifest(bundle_dir: Path, manifest: dict[str, object]) -> None:
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValueError(f"{bundle_dir.name}: manifest files must be an object")
    for name, raw_spec in files.items():
        if not isinstance(raw_spec, dict):
            raise ValueError(f"{bundle_dir.name}: file spec for {name} must be an object")
        asset = raw_spec.get("asset")
        if isinstance(asset, str) and asset:
            path = ASSETS / asset
        else:
            path = bundle_dir / str(name)
        if not path.is_file():
            raise FileNotFoundError(f"{bundle_dir.name}: missing manifest file: {path}")
        expected_bytes = raw_spec.get("bytes")
        expected_sha = raw_spec.get("sha256")
        actual_bytes = path.stat().st_size
        actual_sha = sha256_file(path)
        if expected_bytes != actual_bytes:
            raise ValueError(
                f"{bundle_dir.name}: {name} byte mismatch "
                f"({expected_bytes} != {actual_bytes})"
            )
        if expected_sha != actual_sha:
            raise ValueError(f"{bundle_dir.name}: {name} sha256 mismatch")


def write_manifest(mask_id: str, profile: str, morph_quality: str) -> Path:
    bundle_dir = MASK_TRYON / mask_id
    if not bundle_dir.is_dir():
        raise FileNotFoundError(f"missing bundle dir: {bundle_dir}")
    face_patch_only = uses_face_patch_only_manifest(mask_id, profile, morph_quality)
    validate_profile_size(bundle_dir, profile, requires_glb=not face_patch_only)

    files: dict[str, dict[str, object]] = {}
    if face_patch_only:
        runtime_files = FACE_PATCH_ONLY_RUNTIME_FILES
    elif profile == "mobile_local_delta_morph":
        runtime_files = LOCAL_DELTA_MORPH_RUNTIME_FILES
    elif profile == "mobile_local_landmark_delta":
        runtime_files = LOCAL_LANDMARK_DELTA_RUNTIME_FILES
    elif profile == "mobile_source_landmark_sparse":
        runtime_files = SOURCE_LANDMARK_SPARSE_RUNTIME_FILES
    else:
        runtime_files = RUNTIME_FILES
    for name in runtime_files:
        path = bundle_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"missing bundle file: {path}")
        files[name] = file_spec(path)
    if face_patch_only:
        optional_files = ()
    elif profile == "hybrid_canonical_overlay":
        optional_files = CANONICAL_OVERLAY_OPTIONAL_RUNTIME_FILES
    elif profile == "mobile_local_delta_morph":
        optional_files = LOCAL_DELTA_MORPH_OPTIONAL_RUNTIME_FILES
    elif profile == "mobile_local_landmark_delta":
        optional_files = LOCAL_LANDMARK_DELTA_OPTIONAL_RUNTIME_FILES
    elif profile == "mobile_source_landmark_sparse":
        optional_files = SOURCE_LANDMARK_SPARSE_OPTIONAL_RUNTIME_FILES
    else:
        optional_files = OPTIONAL_RUNTIME_FILES
    for name in optional_files:
        path = bundle_dir / name
        if path.is_file():
            files[name] = file_spec(path)

    if profile not in {"mobile_local_landmark_delta", "mobile_source_landmark_sparse"}:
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
        "profile": profile,
        "morphQuality": morph_quality,
        "releaseLimitBytes": RELEASE_GLB_LIMIT_BYTES,
        "runtimeHardLimitBytes": RUNTIME_GLB_LIMIT_BYTES,
        "files": files,
    }
    verify_manifest(bundle_dir, manifest)
    out_path = bundle_dir / "mask.bundle.json"
    out_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Write mask.bundle.json files.")
    parser.add_argument(
        "--profile",
        choices=PROFILE_CHOICES,
        default="mobile_proxy_morph",
        help="Bundle profile recorded in manifest.",
    )
    parser.add_argument(
        "--morph-quality",
        default="generated_proxy_dense",
        help="Morph quality recorded in manifest.",
    )
    parser.add_argument(
        "--mask-id",
        choices=MASK_IDS + ("all",),
        default="all",
        help="Bundle to write, or all packaged bundles.",
    )
    args = parser.parse_args()

    mask_ids = MASK_IDS if args.mask_id == "all" else (args.mask_id,)
    for mask_id in mask_ids:
        path = write_manifest(mask_id, args.profile, args.morph_quality)
        print(f"[ok] wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

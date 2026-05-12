#!/usr/bin/env python3
"""Verify the MVP face-patch-only mask bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE = (
    ROOT
    / "package"
    / "maskon_core"
    / "android"
    / "src"
    / "main"
    / "assets"
    / "mask_tryon"
    / "red_hair_mv_debug"
)
ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
MASK_ID = "red_hair_mv_debug"
PROFILE = "hybrid_canonical_overlay"
MORPH_QUALITY = "face_patch_only_glb_hidden"
FACE_PATCH_RUNTIME_FILES = {
    "mask.bundle.json",
    "mask.rig.json",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
}
MANIFEST_FILES = FACE_PATCH_RUNTIME_FILES - {"mask.bundle.json"} | {
    "canonical_unlit.filamat",
}


@dataclass
class Result:
    path: Path
    errors: list[str] = field(default_factory=list)
    infos: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, message: str) -> None:
        self.errors.append(message)

    def info(self, message: str) -> None:
        self.infos.append(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, result: Result) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        result.error(f"{path.name} is not readable JSON: {exc}")
        return None


def manifest_file_path(bundle_dir: Path, name: str, raw_spec: object) -> Path:
    if isinstance(raw_spec, dict):
        asset = raw_spec.get("asset")
        if isinstance(asset, str) and asset:
            return ASSETS / asset
    return bundle_dir / name


def verify_bundle(bundle_dir: Path) -> Result:
    result = Result(bundle_dir)
    if not bundle_dir.is_dir():
        result.error(f"bundle directory missing: {bundle_dir}")
        return result

    unexpected = sorted(
        item.name
        for item in bundle_dir.iterdir()
        if item.is_file() and item.name not in FACE_PATCH_RUNTIME_FILES
    )
    if unexpected:
        result.error("unexpected runtime files: " + ", ".join(unexpected))
    if (bundle_dir / "mask.glb").exists():
        result.error("mask.glb must not be packaged for the face-patch MVP")

    missing = sorted(name for name in FACE_PATCH_RUNTIME_FILES if not (bundle_dir / name).is_file())
    if missing:
        result.error("missing runtime files: " + ", ".join(missing))

    manifest = read_json(bundle_dir / "mask.bundle.json", result)
    rig = read_json(bundle_dir / "mask.rig.json", result)
    if manifest is None or rig is None:
        return result

    if manifest.get("maskId") != MASK_ID or rig.get("maskId") != MASK_ID:
        result.error("manifest and rig must both use maskId=red_hair_mv_debug")
    if manifest.get("profile") != PROFILE or rig.get("profile") != PROFILE:
        result.error("manifest and rig must both use profile=hybrid_canonical_overlay")
    if manifest.get("morphQuality") != MORPH_QUALITY or rig.get("morphQuality") != MORPH_QUALITY:
        result.error("manifest and rig must both use morphQuality=face_patch_only_glb_hidden")

    files = manifest.get("files")
    if not isinstance(files, dict):
        result.error("manifest files must be an object")
    else:
        missing_manifest = sorted(MANIFEST_FILES - set(files))
        unexpected_manifest = sorted(set(files) - MANIFEST_FILES)
        if missing_manifest:
            result.error("manifest missing files: " + ", ".join(missing_manifest))
        if unexpected_manifest:
            result.error("manifest has non-MVP files: " + ", ".join(unexpected_manifest))
        for name, raw_spec in files.items():
            if not isinstance(raw_spec, dict):
                result.error(f"manifest file spec for {name} must be an object")
                continue
            path = manifest_file_path(bundle_dir, name, raw_spec)
            if not path.is_file():
                result.error(f"manifest file missing: {path}")
                continue
            if raw_spec.get("bytes") != path.stat().st_size:
                result.error(f"{name} byte mismatch")
            if raw_spec.get("sha256") != sha256_file(path):
                result.error(f"{name} sha256 mismatch")

    canonical = rig.get("canonicalDirectRig")
    if not isinstance(canonical, dict):
        result.error("mask.rig.json missing canonicalDirectRig")
    else:
        if canonical.get("baseVertexCount") != 468:
            result.error("canonicalDirectRig baseVertexCount must be 468")
        if canonical.get("runtimeLandmarks") != 478:
            result.error("canonicalDirectRig runtimeLandmarks must be 478")
        if canonical.get("directLandmarkVertexOverwrite") is not True:
            result.error("canonicalDirectRig must enable direct landmark vertex overwrite")

    hybrid = rig.get("hybridCanonicalOuterRig")
    if not isinstance(hybrid, dict):
        result.error("mask.rig.json missing hybridCanonicalOuterRig")
    else:
        if hybrid.get("facePatchRenderPolicy") != MORPH_QUALITY:
            result.error("hybridCanonicalOuterRig facePatchRenderPolicy must be face_patch_only_glb_hidden")
        if hybrid.get("faceDeformation") != "mediapipe_468_direct_vertex_buffer":
            result.error("hybridCanonicalOuterRig faceDeformation must be mediapipe_468_direct_vertex_buffer")

    result.info("red_hair_mv_debug face-patch-only bundle verified")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[DEFAULT_BUNDLE],
        help="Bundle directories to verify. Defaults to the packaged red_hair_mv_debug bundle.",
    )
    parser.add_argument("--strict", action="store_true", help="Accepted for CI compatibility.")
    args = parser.parse_args()

    ok = True
    for raw_path in args.paths:
        path = raw_path if raw_path.is_absolute() else ROOT / raw_path
        result = verify_bundle(path)
        print(f"[bundle] {raw_path}")
        for info in result.infos:
            print(f"  [info] {info}")
        for error in result.errors:
            print(f"  [error] {error}")
        ok = ok and result.ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

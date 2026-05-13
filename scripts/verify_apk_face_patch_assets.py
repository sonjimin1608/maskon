#!/usr/bin/env python3
"""Verify face-patch-only assets inside the built debug APK."""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_APK = ROOT / "build" / "app" / "outputs" / "flutter-apk" / "app-debug.apk"
SOURCE_MASK_TRYON = (
    ROOT
    / "package"
    / "maskon_core"
    / "android"
    / "src"
    / "main"
    / "assets"
    / "mask_tryon"
)
MASK_ID = "red_hair_mv_debug"
PROFILE = "hybrid_canonical_overlay"
MORPH_QUALITY = "face_patch_only"
APK_BUNDLE_PREFIX = f"assets/mask_tryon/{MASK_ID}/"
APK_CANONICAL = "assets/mask_tryon/canonical_unlit.filamat"
APK_MASK_GLB = f"{APK_BUNDLE_PREFIX}mask.glb"
RUNTIME_FILES = (
    "mask.bundle.json",
    "mask.rig.json",
    "mask.face.jpg",
    "mask.indices.bin",
    "mask.uvs.bin",
    "mask.parent_map.bin",
)
EXPECTED_APK_TO_SOURCE = {
    f"{APK_BUNDLE_PREFIX}{name}": SOURCE_MASK_TRYON / MASK_ID / name
    for name in RUNTIME_FILES
}
EXPECTED_APK_TO_SOURCE[APK_CANONICAL] = SOURCE_MASK_TRYON / "canonical_unlit.filamat"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def load_apk_entry(apk: zipfile.ZipFile, name: str, errors: list[str]) -> bytes | None:
    matches = [item for item in apk.infolist() if item.filename == name]
    if not matches:
        errors.append(f"missing APK asset: {name}")
        return None
    if len(matches) > 1:
        errors.append(f"duplicate APK asset: {name}")
        return None
    return apk.read(matches[0])


def load_source_file(path: Path, errors: list[str]) -> bytes | None:
    if not path.is_file():
        errors.append(f"missing source asset: {display_path(path)}")
        return None
    return path.read_bytes()


def compare_asset(
    apk: zipfile.ZipFile,
    apk_name: str,
    source_path: Path,
    errors: list[str],
) -> bytes | None:
    apk_bytes = load_apk_entry(apk, apk_name, errors)
    source_bytes = load_source_file(source_path, errors)
    if apk_bytes is None or source_bytes is None:
        return apk_bytes

    apk_sha = sha256_bytes(apk_bytes)
    source_sha = sha256_bytes(source_bytes)
    if len(apk_bytes) != len(source_bytes) or apk_sha != source_sha:
        errors.append(
            f"{apk_name} differs from source {display_path(source_path)} "
            f"(apk bytes={len(apk_bytes)} sha256={apk_sha}, "
            f"source bytes={len(source_bytes)} sha256={source_sha})"
        )
    return apk_bytes


def parse_json_entry(name: str, data: bytes | None, errors: list[str]) -> dict[str, Any] | None:
    if data is None:
        return None
    try:
        decoded = data.decode("utf-8")
        value = json.loads(decoded)
    except Exception as exc:
        errors.append(f"{name} is not readable JSON: {exc}")
        return None
    if not isinstance(value, dict):
        errors.append(f"{name} must contain a JSON object")
        return None
    return value


def expect_field(
    owner: str,
    data: dict[str, Any],
    field: str,
    expected: object,
    errors: list[str],
) -> None:
    actual = data.get(field)
    if actual != expected:
        errors.append(f"{owner}.{field} must be {expected!r}, got {actual!r}")


def verify_contract(
    manifest: dict[str, Any] | None,
    rig: dict[str, Any] | None,
    errors: list[str],
) -> None:
    if manifest is not None:
        expect_field("mask.bundle.json", manifest, "maskId", MASK_ID, errors)
        expect_field("mask.bundle.json", manifest, "profile", PROFILE, errors)
        expect_field("mask.bundle.json", manifest, "morphQuality", MORPH_QUALITY, errors)
        files = manifest.get("files")
        if isinstance(files, dict) and "mask.glb" in files:
            errors.append("mask.bundle.json must not reference mask.glb")

    if rig is not None:
        expect_field("mask.rig.json", rig, "maskId", MASK_ID, errors)
        expect_field("mask.rig.json", rig, "profile", PROFILE, errors)
        expect_field("mask.rig.json", rig, "morphQuality", MORPH_QUALITY, errors)
        hybrid = rig.get("hybridCanonicalOuterRig")
        if not isinstance(hybrid, dict):
            errors.append("mask.rig.json missing hybridCanonicalOuterRig")
        else:
            actual = hybrid.get("facePatchRenderPolicy")
            if actual != MORPH_QUALITY:
                errors.append(
                    "mask.rig.json hybridCanonicalOuterRig.facePatchRenderPolicy "
                    f"must be {MORPH_QUALITY!r}, got {actual!r}"
                )


def verify_apk(apk_path: Path) -> list[str]:
    errors: list[str] = []
    if not apk_path.is_file():
        return [f"APK not found: {display_path(apk_path)}"]

    try:
        with zipfile.ZipFile(apk_path) as apk:
            names = set(apk.namelist())
            if not any(name.startswith(APK_BUNDLE_PREFIX) for name in names):
                errors.append(f"missing APK asset directory: {APK_BUNDLE_PREFIX}")
            if APK_CANONICAL not in names:
                errors.append(f"missing APK shared material: {APK_CANONICAL}")
            if APK_MASK_GLB in names:
                errors.append(f"mask.glb must not be packaged: {APK_MASK_GLB}")

            manifest_bytes: bytes | None = None
            rig_bytes: bytes | None = None
            for apk_name, source_path in EXPECTED_APK_TO_SOURCE.items():
                data = compare_asset(apk, apk_name, source_path, errors)
                if apk_name.endswith("/mask.bundle.json"):
                    manifest_bytes = data
                elif apk_name.endswith("/mask.rig.json"):
                    rig_bytes = data

            manifest = parse_json_entry("mask.bundle.json", manifest_bytes, errors)
            rig = parse_json_entry("mask.rig.json", rig_bytes, errors)
            verify_contract(manifest, rig, errors)
    except zipfile.BadZipFile as exc:
        errors.append(f"APK is not a readable zip file: {display_path(apk_path)} ({exc})")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "apk",
        nargs="?",
        type=Path,
        default=DEFAULT_APK,
        help=(
            "APK to verify. Defaults to "
            "build/app/outputs/flutter-apk/app-debug.apk."
        ),
    )
    args = parser.parse_args()

    apk_path = args.apk if args.apk.is_absolute() else ROOT / args.apk
    errors = verify_apk(apk_path)
    if errors:
        for error in errors:
            print(f"[error] {error}")
        return 1

    print(f"[ok] verified APK face-patch assets: {display_path(apk_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

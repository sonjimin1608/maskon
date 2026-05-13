#!/usr/bin/env python3
"""Verify active-local-only face-patch template assets inside an APK."""

from __future__ import annotations

import argparse
import hashlib
import zipfile
from pathlib import Path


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
TEMPLATE_DIR = SOURCE_MASK_TRYON / "template_face_patch"
LEGACY_DEBUG_MASK_ID = "red_hair_mv_debug"
APK_TEMPLATE_PREFIX = "assets/mask_tryon/template_face_patch/"
APK_CANONICAL = "assets/mask_tryon/canonical_unlit.filamat"
APK_LEGACY_PREFIX = f"assets/mask_tryon/{LEGACY_DEBUG_MASK_ID}/"
TEMPLATE_FILES = (
    "mask.indices.bin",
    "mask.parent_map.bin",
)
EXPECTED_APK_TO_SOURCE = {
    f"{APK_TEMPLATE_PREFIX}{name}": TEMPLATE_DIR / name
    for name in TEMPLATE_FILES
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
) -> None:
    apk_bytes = load_apk_entry(apk, apk_name, errors)
    source_bytes = load_source_file(source_path, errors)
    if apk_bytes is None or source_bytes is None:
        return

    apk_sha = sha256_bytes(apk_bytes)
    source_sha = sha256_bytes(source_bytes)
    if len(apk_bytes) != len(source_bytes) or apk_sha != source_sha:
        errors.append(
            f"{apk_name} differs from source {display_path(source_path)} "
            f"(apk bytes={len(apk_bytes)} sha256={apk_sha}, "
            f"source bytes={len(source_bytes)} sha256={source_sha})"
        )


def verify_apk(apk_path: Path) -> list[str]:
    errors: list[str] = []
    if not apk_path.is_file():
        return [f"APK not found: {display_path(apk_path)}"]

    try:
        with zipfile.ZipFile(apk_path) as apk:
            names = set(apk.namelist())
            if any(name.startswith(APK_LEGACY_PREFIX) for name in names):
                errors.append(f"legacy debug bundle must not be packaged: {APK_LEGACY_PREFIX}")
            if APK_CANONICAL not in names:
                errors.append(f"missing APK shared material: {APK_CANONICAL}")

            template_names = {
                name.removeprefix(APK_TEMPLATE_PREFIX)
                for name in names
                if name.startswith(APK_TEMPLATE_PREFIX) and not name.endswith("/")
            }
            missing_template = sorted(set(TEMPLATE_FILES) - template_names)
            unexpected_template = sorted(template_names - set(TEMPLATE_FILES))
            if missing_template:
                errors.append("missing APK template files: " + ", ".join(missing_template))
            if unexpected_template:
                errors.append("unexpected APK template files: " + ", ".join(unexpected_template))

            for apk_name, source_path in EXPECTED_APK_TO_SOURCE.items():
                compare_asset(apk, apk_name, source_path, errors)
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

    print(f"[ok] verified APK face-patch template assets: {display_path(apk_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Verify a generated local face-patch bundle manifest and file hashes."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_MANIFEST_FIELDS = (
    "maskId",
    "profile",
    "morphQuality",
)


@dataclass
class Expectations:
    mask_id: str | None = None
    profile: str | None = None
    morph_quality: str | None = None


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
    if not path.is_file():
        result.error(f"missing JSON file: {path.name}")
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        result.error(f"{path.name} is not readable JSON: {exc}")
        return None
    if not isinstance(value, dict):
        result.error(f"{path.name} must contain a JSON object")
        return None
    return value


def manifest_file_path(bundle_dir: Path, name: str, raw_spec: object) -> Path:
    if isinstance(raw_spec, dict):
        asset = raw_spec.get("asset")
        if isinstance(asset, str) and asset:
            candidate = Path(asset)
            return candidate if candidate.is_absolute() else bundle_dir / candidate
    return bundle_dir / name


def expect_non_empty_string(owner: str, data: dict[str, Any], field: str, result: Result) -> str | None:
    value = data.get(field)
    if not isinstance(value, str) or not value:
        result.error(f"{owner}.{field} must be a non-empty string")
        return None
    return value


def expect_equal(owner: str, field: str, actual: object, expected: object, result: Result) -> None:
    if actual != expected:
        result.error(f"{owner}.{field} must be {expected!r}, got {actual!r}")


def verify_identity_fields(
    manifest: dict[str, Any],
    rig: dict[str, Any],
    expectations: Expectations,
    result: Result,
) -> None:
    manifest_values: dict[str, str] = {}
    for field in REQUIRED_MANIFEST_FIELDS:
        value = expect_non_empty_string("mask.bundle.json", manifest, field, result)
        if value is not None:
            manifest_values[field] = value
        rig_value = rig.get(field)
        if rig_value != value:
            result.error(f"mask.rig.json.{field} must match manifest value {value!r}, got {rig_value!r}")

    if expectations.mask_id is not None:
        expect_equal(
            "mask.bundle.json",
            "maskId",
            manifest.get("maskId"),
            expectations.mask_id,
            result,
        )
    if expectations.profile is not None:
        expect_equal(
            "mask.bundle.json",
            "profile",
            manifest.get("profile"),
            expectations.profile,
            result,
        )
    if expectations.morph_quality is not None:
        expect_equal(
            "mask.bundle.json",
            "morphQuality",
            manifest.get("morphQuality"),
            expectations.morph_quality,
            result,
        )

    if len(manifest_values) == len(REQUIRED_MANIFEST_FIELDS):
        result.info(
            "manifest identity "
            f"maskId={manifest_values['maskId']} "
            f"profile={manifest_values['profile']} "
            f"morphQuality={manifest_values['morphQuality']}"
        )


def verify_manifest_files(bundle_dir: Path, manifest: dict[str, Any], result: Result) -> None:
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        result.error("mask.bundle.json files must be a non-empty object")
        return
    if "mask.glb" in files:
        result.error("generated face-patch bundle must not reference mask.glb")

    for name, raw_spec in files.items():
        if not isinstance(name, str) or not name:
            result.error("manifest file names must be non-empty strings")
            continue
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


def verify_bundle(bundle_dir: Path, expectations: Expectations) -> Result:
    result = Result(bundle_dir)
    if not bundle_dir.is_dir():
        result.error(f"bundle directory missing: {bundle_dir}")
        return result
    if (bundle_dir / "mask.glb").exists():
        result.error("generated face-patch bundle must not contain mask.glb")

    manifest = read_json(bundle_dir / "mask.bundle.json", result)
    rig = read_json(bundle_dir / "mask.rig.json", result)
    if manifest is None or rig is None:
        return result

    verify_identity_fields(manifest, rig, expectations, result)
    verify_manifest_files(bundle_dir, manifest, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="Generated local bundle directories to verify.",
    )
    parser.add_argument("--expected-mask-id", help="Optional expected manifest maskId.")
    parser.add_argument("--expected-profile", help="Optional expected manifest profile.")
    parser.add_argument("--expected-morph-quality", help="Optional expected manifest morphQuality.")
    parser.add_argument("--strict", action="store_true", help="Accepted for CI compatibility.")
    args = parser.parse_args()

    expectations = Expectations(
        mask_id=args.expected_mask_id,
        profile=args.expected_profile,
        morph_quality=args.expected_morph_quality,
    )
    ok = True
    for raw_path in args.paths:
        path = raw_path if raw_path.is_absolute() else ROOT / raw_path
        result = verify_bundle(path, expectations)
        print(f"[bundle] {raw_path}")
        for info in result.infos:
            print(f"  [info] {info}")
        for error in result.errors:
            print(f"  [error] {error}")
        ok = ok and result.ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

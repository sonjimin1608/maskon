#!/usr/bin/env python3
"""Deprecated packaged face-patch manifest writer.

The active-local-only contract generates manifests on device for local bundles.
Use scripts/verify_face_patch_bundle.py with an explicit local bundle path to
validate generated bundle manifests and hashes.
"""

from __future__ import annotations

import argparse
import sys


DEPRECATION_MESSAGE = (
    "write_mask_bundle_manifests.py is deprecated: packaged debug bundle "
    "manifests are no longer part of the active-local-only contract. "
    "Run scripts/verify_face_patch_bundle.py <local-bundle-dir> instead."
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Deprecated; always fails.")
    parser.add_argument("--mask-id", help="Deprecated; packaged mask ids are not supported.")
    parser.parse_args()

    print(f"[deprecated] {DEPRECATION_MESSAGE}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

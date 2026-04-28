#!/usr/bin/env python3
"""Normalize a GLB face-mask asset into the canonical mask coordinate system."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tool.mask_asset_pipeline import normalize_asset


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset", required=True, type=Path, help="Path to the input GLB asset")
    parser.add_argument("--out-dir", type=Path, help="Directory for normalized outputs")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print metadata output to stdout")
    args = parser.parse_args()

    metadata = normalize_asset(args.asset, out_dir=args.out_dir)
    if args.pretty:
        print(json.dumps(metadata, indent=2))
    else:
        print(json.dumps(metadata))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Orchestrate Full GLB auto-rig generation for bundled sample masks.

This script owns only CLI, bundle IO, reporting, and safe replacement. The
heavy rigging work is delegated to:

* auto_rig_landmark_regions.build_landmark_regions
* auto_rig_glb_writer.write_rigged_glb
* auto_rig_quality.evaluate_auto_rig_quality
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import importlib
import inspect
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
ANDROID_ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
SAMPLE_MASKS = ANDROID_ASSETS / "sample_masks"
MASK_TRYON = ANDROID_ASSETS / "mask_tryon"
SAMPLES_ORIGINAL = ROOT / "samples" / "original"
DEFAULT_RELEASE_GLB_LIMIT_BYTES = 32 * 1024 * 1024
MAX_RUNTIME_GLB_BYTES = 96 * 1024 * 1024

# auto_rig 는 raw vertex/index 데이터를 직접 읽으므로 Draco / Meshopt 압축된 입력은
# 처리 못 함. `sample_masks/*.glb` 는 모바일 런타임용 Draco+Basisu 압축본이라 부적격.
# 따라서 source 는 `samples/original/<korean>.glb` (Tripo3D 원본 uncompressed) 를 사용.
# 출력은 기존대로 `mask_tryon/<name>/` 에 모바일용 mask.glb (canonical + morph) 생성.
MASKS = {
    "pink_hair": {
        "source": SAMPLES_ORIGINAL / "핑크머리.glb",
        "bundle": MASK_TRYON / "pink_hair",
    },
    "red_hair": {
        "source": SAMPLES_ORIGINAL / "빨간머리.glb",
        "bundle": MASK_TRYON / "red_hair",
    },
}

REQUIRED_OUTPUTS = (
    "source_regions.json",
    "proxy.glb",
    "proxy_regions.json",
    "proxy_build_report.json",
    "proxy_source_map.json",
    "mask.glb",
    "mask.rig.json",
    "generated_regions.json",
    "auto_rig_report.json",
    "qa_preview_stats.json",
)

GENERATED_OUTPUTS = REQUIRED_OUTPUTS


class PipelineError(RuntimeError):
    """Raised for expected orchestration failures."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def jsonable(value: Any) -> Any:
    if hasattr(value, "to_json_dict") and callable(value.to_json_dict):
        return jsonable(value.to_json_dict())
    if dataclasses.is_dataclass(value):
        return jsonable(dataclasses.asdict(value))
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "tolist") and callable(value.tolist):
        return jsonable(value.tolist())
    if hasattr(value, "item") and callable(value.item):
        return jsonable(value.item())
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return jsonable(value.to_dict())
    if hasattr(value, "__dict__") and not isinstance(value, type):
        return jsonable(vars(value))
    return value


def extract_regions(region_result: Any) -> dict[str, Any]:
    data = jsonable(region_result)
    if isinstance(data, dict):
        return data
    return {}


def quality_json(quality_result: Any) -> dict[str, Any]:
    data = jsonable(quality_result)
    if not isinstance(data, dict):
        data = {}
    passed = getattr(quality_result, "passed", None)
    if isinstance(passed, bool):
        data.setdefault("qaPassed", passed)
        data.setdefault("passed", passed)
    return data


def read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    return value if isinstance(value, dict) else {"value": value}


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def load_function(module_name: str, names: tuple[str, ...]) -> Callable[..., Any]:
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise PipelineError(f"failed to import {module_name}: {exc}") from exc

    for name in names:
        func = getattr(module, name, None)
        if callable(func):
            return func
    expected = ", ".join(f"{module_name}.{name}" for name in names)
    raise PipelineError(f"missing pipeline function; expected one of: {expected}")


def call_pipeline(func: Callable[..., Any], **kwargs: Any) -> Any:
    signature = inspect.signature(func)
    if any(param.kind == inspect.Parameter.VAR_KEYWORD for param in signature.parameters.values()):
        return func(**kwargs)

    accepted = {
        name: value
        for name, value in kwargs.items()
        if name in signature.parameters
    }
    missing = [
        name
        for name, param in signature.parameters.items()
        if param.default is inspect.Parameter.empty
        and param.kind
        in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
        and name not in accepted
    ]
    if missing:
        raise PipelineError(
            f"{func.__module__}.{func.__name__} requires unsupported arguments: "
            + ", ".join(missing)
        )
    return func(**accepted)


def select_masks(selection: str) -> list[str]:
    if selection == "all":
        return list(MASKS.keys())
    return [selection]


def validate_inputs(mask_name: str, source_glb: Path, bundle_dir: Path, force: bool) -> None:
    if not source_glb.is_file():
        raise PipelineError(f"source GLB not found for {mask_name}: {source_glb}")
    if not bundle_dir.exists():
        bundle_dir.mkdir(parents=True)

    existing_generated = [name for name in GENERATED_OUTPUTS if (bundle_dir / name).exists()]
    if existing_generated and not force:
        raise PipelineError(
            f"{mask_name} already has generated rig outputs; use --force to replace: "
            + ", ".join(existing_generated)
        )


def new_report(mask_name: str, source_glb: Path, render_size: int, strict: bool) -> dict[str, Any]:
    return {
        "mask": mask_name,
        "sourceGlb": str(source_glb),
        "sourceGlbHash": sha256_file(source_glb) if source_glb.is_file() else None,
        "outputGlb": None,
        "outputGlbHash": None,
        "estimatedFrontalYawDegrees": None,
        "matchedLandmarkRatio": None,
        "matchedLandmarkCount": None,
        "regionStats": {},
        "morphStats": {},
        "qaPassed": False,
        "strict": strict,
        "renderSize": render_size,
        "errors": [],
        "warnings": [],
        "startedAtUnix": int(time.time()),
    }


def merge_report_fields(report: dict[str, Any], *sources: Any) -> None:
    field_aliases = {
        "estimatedFrontalYawDegrees": (
            "estimatedFrontalYawDegrees",
            "estimated_frontal_yaw_degrees",
        ),
        "matchedLandmarkRatio": (
            "matchedLandmarkRatio",
            "matched_landmark_ratio",
            "matchedRatio",
            "matched_ratio",
        ),
        "matchedLandmarkCount": (
            "matchedLandmarkCount",
            "matched_landmark_count",
            "matchedCount",
            "matched_count",
        ),
        "regionStats": ("regionStats", "region_stats"),
        "morphStats": ("morphStats", "morph_stats"),
        "qaPassed": ("qaPassed", "qa_passed"),
    }
    for source in sources:
        data = jsonable(source)
        if not isinstance(data, dict):
            continue
        candidates = [data]
        nested_report = data.get("report")
        if isinstance(nested_report, dict):
            candidates.append(nested_report)
            nested_validation = nested_report.get("validation")
            if isinstance(nested_validation, dict):
                candidates.append(nested_validation)
        nested_validation = data.get("validation")
        if isinstance(nested_validation, dict):
            candidates.append(nested_validation)

        for report_key, aliases in field_aliases.items():
            assigned = False
            for candidate in candidates:
                for alias in aliases:
                    if alias in candidate and candidate[alias] is not None:
                        report[report_key] = candidate[alias]
                        assigned = True
                        break
                if assigned:
                    break
        for key in ("errors", "warnings"):
            values = data.get(key)
            if isinstance(values, list):
                report[key].extend(str(item) for item in values)


def copy_success_outputs(temp_bundle: Path, final_bundle: Path) -> None:
    staged: list[tuple[Path, Path]] = []
    for name in REQUIRED_OUTPUTS:
        source = temp_bundle / name
        if not source.is_file():
            raise PipelineError(f"pipeline did not create required output: {source}")
        destination = final_bundle / name
        staged_path = final_bundle / f".{name}.tmp.{os.getpid()}"
        shutil.copy2(source, staged_path)
        staged.append((staged_path, destination))

    for staged_path, destination in [item for item in staged if item[1].name != "mask.glb"]:
        os.replace(staged_path, destination)
    for staged_path, destination in [item for item in staged if item[1].name == "mask.glb"]:
        os.replace(staged_path, destination)


def enforce_mobile_size_gate(output_glb: Path, profile: str, report: dict[str, Any]) -> None:
    size = output_glb.stat().st_size
    report["outputGlbBytes"] = size
    report["mobileSizeGate"] = {
        "profile": profile,
        "releaseLimitBytes": DEFAULT_RELEASE_GLB_LIMIT_BYTES,
        "runtimeHardLimitBytes": MAX_RUNTIME_GLB_BYTES,
        "actualBytes": size,
    }
    if size > MAX_RUNTIME_GLB_BYTES:
        raise PipelineError(
            f"generated GLB is not mobile-safe: {size} bytes > {MAX_RUNTIME_GLB_BYTES} hard limit"
        )
    if profile in {"release", "mobile_proxy_morph"} and size > DEFAULT_RELEASE_GLB_LIMIT_BYTES:
        raise PipelineError(
            f"release GLB exceeds mobile budget: {size} bytes > {DEFAULT_RELEASE_GLB_LIMIT_BYTES}"
        )
    if size > DEFAULT_RELEASE_GLB_LIMIT_BYTES:
        report["warnings"].append(
            f"{profile} GLB exceeds release budget ({size} > {DEFAULT_RELEASE_GLB_LIMIT_BYTES})"
        )


def write_failure_report(final_bundle: Path, report: dict[str, Any]) -> None:
    report["finishedAtUnix"] = int(time.time())
    report["qaPassed"] = False
    write_json(final_bundle / "auto_rig_report.json", report)


def run_mask(mask_name: str, args: argparse.Namespace, temp_root: Path) -> bool:
    spec = MASKS[mask_name]
    source_glb = spec["source"]
    final_bundle = spec["bundle"]
    report = new_report(mask_name, source_glb, args.render_size, args.strict)

    try:
        validate_inputs(mask_name, source_glb, final_bundle, args.force)
        temp_bundle = temp_root / mask_name
        temp_bundle.mkdir(parents=True, exist_ok=True)

        generated_regions = temp_bundle / "generated_regions.json"
        source_regions = temp_bundle / "source_regions.json"
        proxy_glb = temp_bundle / "proxy.glb"
        proxy_regions = temp_bundle / "proxy_regions.json"
        proxy_report = temp_bundle / "proxy_build_report.json"
        proxy_source_map = temp_bundle / "proxy_source_map.json"
        output_glb = temp_bundle / "mask.glb"
        rig_json = temp_bundle / "mask.rig.json"
        qa_stats = temp_bundle / "qa_preview_stats.json"
        temp_report_path = temp_bundle / "auto_rig_report.json"

        generate_regions = load_function(
            "auto_rig_landmark_regions",
            ("build_landmark_regions", "generate_landmark_regions", "auto_rig_landmark_regions"),
        )
        build_proxy = load_function(
            "auto_rig_proxy_builder",
            ("build_proxy_asset",),
        )
        write_glb = load_function(
            "auto_rig_glb_writer",
            ("write_rigged_glb", "write_full_glb_bundle", "auto_rig_glb_writer"),
        )
        evaluate_quality = load_function(
            "auto_rig_quality",
            ("evaluate_auto_rig_quality", "evaluate_bundle_quality", "auto_rig_quality"),
        )

        source_region_result = call_pipeline(
            generate_regions,
            glb_path=source_glb,
            render_size=args.render_size,
            strict=args.strict,
        )
        source_region_doc = jsonable(source_region_result)
        write_json(source_regions, source_region_doc if isinstance(source_region_doc, dict) else {})

        proxy_result = call_pipeline(
            build_proxy,
            source_glb=source_glb,
            source_regions_json=source_regions,
            proxy_glb=proxy_glb,
            proxy_regions_json=proxy_regions,
            proxy_source_map_json=proxy_source_map,
            proxy_report_json=proxy_report,
            texture_max_edge=args.texture_max_edge,
            strict=args.strict,
        )
        region_doc = read_json_if_exists(proxy_regions)
        if not region_doc:
            region_doc = jsonable(proxy_result)
        write_json(generated_regions, region_doc if isinstance(region_doc, dict) else {})
        regions = extract_regions(region_doc)

        writer_result = call_pipeline(
            write_glb,
            source_glb=proxy_glb,
            regions=regions,
            output_glb=output_glb,
            output_rig_json=rig_json,
            strict=args.strict,
        )
        writer_report = jsonable(writer_result)
        if not isinstance(writer_report, dict):
            writer_report = {}
        enforce_mobile_size_gate(output_glb, args.asset_profile, report)

        quality_result = call_pipeline(
            evaluate_quality,
            bundle_dir=temp_bundle,
            regions=regions,
            writer_report=writer_report,
            strict=args.strict,
        )
        quality_doc = quality_json(quality_result)
        write_json(qa_stats, quality_doc)

        merge_report_fields(
            report,
            proxy_result,
            source_region_doc,
            read_json_if_exists(proxy_report),
            region_doc,
            writer_report,
            quality_doc,
            read_json_if_exists(generated_regions),
            read_json_if_exists(rig_json),
            read_json_if_exists(qa_stats),
        )
        _patch_rig_metadata_from_proxy(
            rig_json,
            regions,
            proxy_report=read_json_if_exists(proxy_report),
        )

        report["outputGlb"] = str(final_bundle / "mask.glb")
        report["outputGlbHash"] = sha256_file(output_glb)
        report["profile"] = "mobile_proxy_morph"
        report["sourceProxyGlb"] = str(final_bundle / "proxy.glb")
        if not report["warnings"] and args.strict and not report["qaPassed"]:
            report["warnings"].append("strict mode completed without an explicit qaPassed=true signal")
        if args.strict and report["qaPassed"] is not True:
            raise PipelineError("strict mode requires qaPassed=true")

        report["finishedAtUnix"] = int(time.time())
        write_json(temp_report_path, report)
        copy_success_outputs(temp_bundle, final_bundle)
        print(f"[ok] {mask_name}: wrote {final_bundle}")
        return True
    except Exception as exc:
        message = str(exc) or exc.__class__.__name__
        report["errors"].append(message)
        if args.strict:
            report["errors"].append(traceback.format_exc())
        write_failure_report(final_bundle, report)
        print(f"[error] {mask_name}: {message}", file=sys.stderr)
        return False


def _patch_rig_metadata_from_proxy(
    rig_json: Path,
    regions: dict[str, Any],
    *,
    proxy_report: dict[str, Any],
) -> None:
    if not rig_json.is_file():
        return
    rig = read_json_if_exists(rig_json)
    if not isinstance(rig, dict):
        return
    rig["profile"] = "mobile_proxy_morph"
    rig["morphQuality"] = "generated_proxy_dense"
    rig["shapePreserving"] = True
    rig["proxy"] = {
        "profile": "mobile_proxy_morph",
        "sourceGlb": proxy_report.get("sourceGlb"),
        "sourceGlbSha256": proxy_report.get("sourceGlbSha256"),
        "proxyGlbSha256": proxy_report.get("proxyGlbSha256"),
        "proxyVertexCount": proxy_report.get("proxyVertexCount"),
        "proxyFaceCount": proxy_report.get("proxyFaceCount"),
    }
    bind = regions.get("bindCalibration") if isinstance(regions, dict) else None
    if isinstance(bind, dict):
        matrix = bind.get("matrixColumnMajor")
        if isinstance(matrix, list) and len(matrix) == 16:
            rig["bindCalibration"] = bind
    write_json(rig_json, rig)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate Full GLB auto-rig bundles for fixed sample mask inputs.",
    )
    parser.add_argument(
        "--mask",
        choices=("pink_hair", "red_hair", "all"),
        default="all",
        help="Mask bundle to generate. Defaults to all.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail when quality output does not explicitly pass.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace existing generated rig outputs in the target bundle.",
    )
    parser.add_argument(
        "--render-size",
        type=int,
        default=1024,
        help="Square render size passed to landmark and QA stages.",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep the temporary output directory for inspection.",
    )
    parser.add_argument(
        "--asset-profile",
        choices=("release", "debug", "test_fixture", "canonical_recovery", "mobile_proxy_morph"),
        default="mobile_proxy_morph",
        help="Mobile size-gate profile for generated mask.glb. Defaults to release.",
    )
    parser.add_argument(
        "--texture-max-edge",
        type=int,
        default=2048,
        help="Maximum texture edge for proxy base-color image. Defaults to 2048.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.render_size <= 0:
        print("[error] --render-size must be positive", file=sys.stderr)
        return 2

    temp_dir = Path(tempfile.mkdtemp(prefix="maskon_auto_rig_"))
    print(f"[temp] {temp_dir}")
    try:
        results = [run_mask(mask_name, args, temp_dir) for mask_name in select_masks(args.mask)]
    finally:
        if args.keep_temp:
            print(f"[temp-kept] {temp_dir}")
        else:
            shutil.rmtree(temp_dir, ignore_errors=True)
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

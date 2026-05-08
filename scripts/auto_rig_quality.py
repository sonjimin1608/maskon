#!/usr/bin/env python3
"""Offline quality gate for automatically rigged mask bundles.

The gate is intentionally numeric and stdlib-only. It does not try to render a
preview image in CI environments where no renderer is available; instead it
records a previewUnavailable warning and verifies the writer/vertex stats.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


REQUIRED_MORPHS = (
    "jawOpen",
    "mouthSmileLeft",
    "mouthSmileRight",
    "eyeBlinkLeft",
    "eyeBlinkRight",
    "mouthFrownLeft",
    "mouthFrownRight",
    "eyeWideLeft",
    "eyeWideRight",
    "mouthPucker",
)
OPTIONAL_BROW_MORPHS = ("browDownLeft", "browDownRight", "browInnerUp")
PROTECTED_REGION_NAMES = ("silhouette", "decoration", "hair", "border")

DEFAULT_PROTECTED_DELTA_LIMITS = {
    "max": 0.0025,
    "p95": 0.0010,
    "mean": 0.0003,
}
MIN_MOVED_VERTEX_COUNT = 10
DEFAULT_MAX_MOVED_VERTEX_RATIO = 0.35
RELAXED_MAX_MOVED_VERTEX_RATIO = 0.45
RELAXED_RATIO_MORPHS = ("jawOpen", "mouthPucker")
MAX_OVERLAP_RATIO = 0.05
REGION_ADAPTIVE_MIN_COUNT = 20
REGION_ADAPTIVE_RATIO = 0.03
REQUIRED_REGION_GROUPS = {
    "mouth": ("mouth", "lip", "smile", "pucker", "frown"),
    "jaw": ("jaw", "chin"),
    "eye": ("eye", "eyelid", "blink", "wink"),
    "brow": ("brow", "forehead"),
}
REGION_METADATA_KEYS = {
    "adaptiveFullGlbThreshold",
    "adaptive_full_glb_threshold",
    "faceFrame",
    "face_frame",
    "thresholds",
    "totalVertices",
    "totalVertexCount",
    "vertexCount",
}


@dataclass(frozen=True)
class QualityIssue:
    level: str
    code: str
    message: str


@dataclass
class QualityResult:
    bundle_dir: Path
    strict: bool
    issues: list[QualityIssue] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not any(issue.level == "error" for issue in self.issues)

    def info(self, code: str, message: str) -> None:
        self.issues.append(QualityIssue("info", code, message))

    def warn(self, code: str, message: str) -> None:
        self.issues.append(QualityIssue("warning", code, message))

    def error(self, code: str, message: str) -> None:
        self.issues.append(QualityIssue("error", code, message))

    def critical_numeric(self, code: str, message: str) -> None:
        if self.strict:
            self.error(code, message)
        else:
            self.warn(code, message)


def evaluate_auto_rig_quality(
    bundle_dir: Path,
    regions: dict,
    writer_report: dict,
    strict: bool,
) -> QualityResult:
    """Evaluate automatic rigging output against release-gate numeric checks."""
    result = QualityResult(bundle_dir=bundle_dir, strict=strict)
    bundle_dir = Path(bundle_dir)

    result.metrics["morphs"] = _check_morphs(result, writer_report)
    result.metrics["regions"] = _check_regions(result, regions)
    result.metrics["overlap"] = _check_region_overlap(result, regions)
    result.metrics["protectedDelta"] = _check_protected_delta(result, writer_report)
    result.metrics["movedVertices"] = _check_moved_vertices(result, writer_report)
    result.metrics["preview"] = _check_preview_stats(result, bundle_dir, writer_report)

    return result


def _check_morphs(result: QualityResult, writer_report: dict[str, Any]) -> dict[str, Any]:
    morph_names = set(_collect_morph_names(writer_report))
    missing_required = [name for name in REQUIRED_MORPHS if name not in morph_names]
    present_optional_brow = [name for name in OPTIONAL_BROW_MORPHS if name in morph_names]

    if missing_required:
        result.critical_numeric(
            "requiredMorphsMissing",
            "required morph target(s) missing: " + ", ".join(missing_required),
        )
    else:
        result.info("requiredMorphsPresent", "all 10 required morph targets are present")

    if len(present_optional_brow) < len(OPTIONAL_BROW_MORPHS):
        missing = sorted(set(OPTIONAL_BROW_MORPHS) - set(present_optional_brow))
        result.warn("optionalBrowMorphsMissing", "optional brow morph(s) missing: " + ", ".join(missing))
    else:
        result.info("optionalBrowMorphsPresent", "all 3 optional brow morph targets are present")

    return {
        "requiredCount": len(REQUIRED_MORPHS),
        "requiredPresent": sorted(set(REQUIRED_MORPHS).intersection(morph_names)),
        "requiredMissing": missing_required,
        "optionalBrowCount": len(OPTIONAL_BROW_MORPHS),
        "optionalBrowPresent": present_optional_brow,
    }


def _check_regions(result: QualityResult, regions: dict[str, Any]) -> dict[str, Any]:
    vertices_by_region = _region_vertices(regions)
    counts = {name: len(vertices) for name, vertices in vertices_by_region.items()}
    total_vertices = _total_region_vertices(regions, vertices_by_region)
    thresholds = _region_thresholds(regions, total_vertices)
    group_counts = _region_group_counts(vertices_by_region)
    failing_groups = [
        f"{name}={group_counts.get(name, 0)} < {thresholds[name]}"
        for name in REQUIRED_REGION_GROUPS
        if group_counts.get(name, 0) < thresholds[name]
    ]

    if not counts:
        result.critical_numeric("regionCountsMissing", "no rig regions were reported")
    elif failing_groups:
        result.critical_numeric(
            "regionCountsBelowAdaptiveThreshold",
            "region group(s) below adaptive threshold: " + ", ".join(failing_groups),
        )
    else:
        result.info("regionCountsPresent", f"{len(counts)} rig region count(s) reported")
    return {
        "regions": counts,
        "groups": group_counts,
        "thresholds": thresholds,
        "totalVertices": total_vertices,
    }


def _check_region_overlap(result: QualityResult, regions: dict[str, Any]) -> dict[str, Any]:
    vertices_by_region = _region_vertices(regions)
    total_vertices = len(set().union(*vertices_by_region.values())) if vertices_by_region else 0
    overlaps: list[dict[str, Any]] = []

    names = sorted(vertices_by_region)
    for left_index, left_name in enumerate(names):
        for right_name in names[left_index + 1 :]:
            shared = vertices_by_region[left_name].intersection(vertices_by_region[right_name])
            if not shared:
                continue
            denominator = max(1, min(len(vertices_by_region[left_name]), len(vertices_by_region[right_name])))
            overlaps.append(
                {
                    "left": left_name,
                    "right": right_name,
                    "count": len(shared),
                    "ratio": len(shared) / denominator,
                }
            )

    worst_ratio = max((item["ratio"] for item in overlaps), default=0.0)
    if worst_ratio > MAX_OVERLAP_RATIO:
        result.critical_numeric(
            "regionOverlapHigh",
            f"region overlap ratio {worst_ratio:.4f} exceeds {MAX_OVERLAP_RATIO:.4f}",
        )
    else:
        result.info("regionOverlapOk", f"max region overlap ratio {worst_ratio:.4f}")

    return {"totalVertices": total_vertices, "maxRatio": worst_ratio, "pairs": overlaps}


def _region_vertices(regions: dict[str, Any]) -> dict[str, set[int]]:
    containers: list[Any] = []
    for key in ("regions", "semanticRegions", "semantic_regions"):
        value = regions.get(key)
        if isinstance(value, (dict, list)):
            containers.append(value)
    if not containers:
        containers.append(
            {
                key: value
                for key, value in regions.items()
                if key not in REGION_METADATA_KEYS
            }
        )

    out: dict[str, set[int]] = {}
    for container in containers:
        if isinstance(container, dict):
            for name, payload in container.items():
                if name in REGION_METADATA_KEYS:
                    continue
                vertices = _vertex_set(payload)
                if vertices:
                    out[str(name)] = vertices
        elif isinstance(container, list):
            for item in container:
                if not isinstance(item, dict):
                    continue
                name = _region_name(item)
                if name is None:
                    continue
                vertices = _vertex_set(item)
                if vertices:
                    out[name] = vertices
    return out


def _total_region_vertices(regions: dict[str, Any], vertices_by_region: dict[str, set[int]]) -> int:
    reported = _numeric_value(regions, ("totalVertices", "totalVertexCount", "vertexCount"))
    if reported is not None and reported > 0:
        return int(reported)
    union = set().union(*vertices_by_region.values()) if vertices_by_region else set()
    return len(union)


def _region_thresholds(regions: dict[str, Any], total_vertices: int) -> dict[str, int]:
    explicit = _find_dict(regions, ("thresholds",))
    full_glb = _find_value(regions, ("adaptiveFullGlbThreshold", "adaptive_full_glb_threshold"))
    fallback = max(REGION_ADAPTIVE_MIN_COUNT, math.ceil(total_vertices * REGION_ADAPTIVE_RATIO))
    thresholds: dict[str, int] = {}
    for group in REQUIRED_REGION_GROUPS:
        value = _numeric_value(explicit, (group,)) if explicit else None
        if value is None and isinstance(full_glb, dict):
            value = _numeric_value(full_glb, (group,))
        if value is None and isinstance(full_glb, (int, float)):
            value = float(full_glb)
        thresholds[group] = int(value) if value is not None and value >= 0 else fallback
    return thresholds


def _region_group_counts(vertices_by_region: dict[str, set[int]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for group, fragments in REQUIRED_REGION_GROUPS.items():
        vertices: set[int] = set()
        for name, region_vertices in vertices_by_region.items():
            normalized = _normalize_name(name)
            if any(fragment in normalized for fragment in fragments):
                vertices.update(region_vertices)
        counts[group] = len(vertices)
    return counts


def _check_protected_delta(result: QualityResult, writer_report: dict[str, Any]) -> dict[str, Any]:
    stats = _find_dict(writer_report, ("protectedDelta", "protectedDeltaStats", "protected_delta_stats"))
    if stats is None:
        result.critical_numeric("protectedDeltaMissing", "protected delta max/p95/mean stats are missing")
        return {}

    limits = _find_dict(stats, ("limits", "limit", "thresholds")) or DEFAULT_PROTECTED_DELTA_LIMITS
    normalized = {
        "max": _numeric_value(stats, ("max", "maximum", "maxDelta")),
        "p95": _numeric_value(stats, ("p95", "percentile95", "p95Delta")),
        "mean": _numeric_value(stats, ("mean", "average", "meanDelta")),
    }

    for key, value in normalized.items():
        if value is None or not math.isfinite(value):
            result.critical_numeric("protectedDeltaInvalid", f"protected delta {key} is missing or non-finite")
            continue
        limit = _numeric_value(limits, (key,)) or DEFAULT_PROTECTED_DELTA_LIMITS[key]
        if value > limit:
            result.critical_numeric(
                "protectedDeltaExceeded",
                f"protected delta {key}={value:.6f} exceeds {limit:.6f}",
            )

    if not any(issue.code.startswith("protectedDelta") and issue.level != "info" for issue in result.issues):
        result.info("protectedDeltaOk", "protected delta max/p95/mean stats are within limits")
    return {"stats": normalized, "limits": limits}


def _check_moved_vertices(result: QualityResult, writer_report: dict[str, Any]) -> dict[str, Any]:
    stats = _find_dict(writer_report, ("movedVertices", "movedVertexStats", "moved_vertex_stats"))
    per_morph = _per_morph_stats(writer_report)
    if per_morph:
        return _check_per_morph_moved_vertices(result, per_morph)

    if stats is None:
        result.critical_numeric("movedVerticesMissing", "moved vertex min/max stats are missing")
        return {}

    count = _moved_count(stats)
    total = _moved_total(stats)
    min_moved = _moved_delta_min(stats)
    max_moved = _moved_delta_max(stats)
    ratio = (count / total) if count is not None and total and total > 0 else None

    if count is None or count < MIN_MOVED_VERTEX_COUNT:
        result.critical_numeric(
            "movedVerticesTooLow",
            f"aggregate moved vertex count is below {MIN_MOVED_VERTEX_COUNT}",
        )
    if ratio is not None and ratio > RELAXED_MAX_MOVED_VERTEX_RATIO:
        result.critical_numeric(
            "movedVerticesTooHigh",
            f"aggregate moved vertex ratio {ratio:.4f} exceeds {RELAXED_MAX_MOVED_VERTEX_RATIO:.4f}",
        )
    if ratio is not None:
        result.warn(
            "movedVerticesAggregateRatioFallback",
            "per-morph moved stats unavailable; aggregate ratio used relaxed 0.45 upper bound",
        )
    if min_moved is not None and min_moved < 0:
        result.critical_numeric("movedVertexMinInvalid", "moved vertex min delta is negative")
    if max_moved is not None and max_moved < 0:
        result.critical_numeric("movedVertexMaxInvalid", "moved vertex max delta is negative")
    if max_moved is not None and min_moved is not None and max_moved < min_moved:
        result.critical_numeric("movedVertexRangeInvalid", "moved vertex max delta is below min delta")

    if not any(issue.code.startswith("movedVert") and issue.level != "info" for issue in result.issues):
        result.info("movedVerticesOk", "moved vertex count and min/max range are valid")

    return {"count": count, "total": total, "ratio": ratio, "min": min_moved, "max": max_moved}


def _check_per_morph_moved_vertices(
    result: QualityResult,
    per_morph: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    for morph in REQUIRED_MORPHS:
        stats = per_morph.get(morph)
        if stats is None:
            result.critical_numeric("movedMorphStatsMissing", f"{morph} moved vertex stats are missing")
            metrics[morph] = {}
            continue
        count = _moved_count(stats)
        total = _moved_total(stats)
        min_moved = _moved_delta_min(stats)
        max_moved = _moved_delta_max(stats)
        ratio = _numeric_value(stats, ("ratio", "movedRatio"))
        if ratio is None and count is not None and total and total > 0:
            ratio = count / total

        ratio_limit = (
            RELAXED_MAX_MOVED_VERTEX_RATIO
            if morph in RELAXED_RATIO_MORPHS
            else DEFAULT_MAX_MOVED_VERTEX_RATIO
        )
        if count is None:
            result.warn(
                "movedMorphVerticesUnknown",
                f"{morph} moved vertex count is unavailable",
            )
        elif count < MIN_MOVED_VERTEX_COUNT:
            result.critical_numeric(
                "movedMorphVerticesTooLow",
                f"{morph} moved vertex count is below {MIN_MOVED_VERTEX_COUNT}",
            )
        if ratio is not None and ratio > ratio_limit:
            result.critical_numeric(
                "movedMorphRatioTooHigh",
                f"{morph} moved ratio {ratio:.4f} exceeds {ratio_limit:.4f}",
            )
        if min_moved is not None and min_moved < 0:
            result.critical_numeric("movedMorphMinInvalid", f"{morph} min delta is negative")
        if max_moved is not None and max_moved < 0:
            result.critical_numeric("movedMorphMaxInvalid", f"{morph} max delta is negative")
        if max_moved is not None and min_moved is not None and max_moved < min_moved:
            result.critical_numeric("movedMorphRangeInvalid", f"{morph} max delta is below min delta")

        metrics[morph] = {
            "count": count,
            "total": total,
            "ratio": ratio,
            "ratioLimit": ratio_limit,
            "min": min_moved,
            "max": max_moved,
        }

    if not any(issue.code.startswith("movedMorph") and issue.level != "info" for issue in result.issues):
        result.info("movedMorphVerticesOk", "required morph moved vertex counts and ratios are valid")
    return {"mode": "perMorph", "morphs": metrics}


def _per_morph_stats(writer_report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    payload = _find_value(writer_report, ("perMorph", "per_morph", "morphStats", "morph_stats"))
    if isinstance(payload, dict):
        out: dict[str, dict[str, Any]] = {}
        for name, stats in payload.items():
            if isinstance(stats, dict):
                out[str(name)] = stats
        return out
    if isinstance(payload, list):
        out = {}
        for item in payload:
            if not isinstance(item, dict):
                continue
            name = _stats_morph_name(item)
            if name is not None:
                out[name] = item
        return out
    return {}


def _moved_count(stats: dict[str, Any]) -> float | None:
    return _first_numeric(
        stats,
        (
            ("movedVertices",),
            ("movedVertexCount",),
            ("moved",),
            ("movedCount",),
            ("count",),
            ("movedVertexStats", "count"),
        ),
    )


def _moved_total(stats: dict[str, Any]) -> float | None:
    return _first_numeric(
        stats,
        (
            ("vertexCount",),
            ("totalVertices",),
            ("total",),
            ("movedVertexStats", "vertexCount"),
            ("movedVertexStats", "totalVertices"),
            ("movedVertexStats", "total"),
        ),
    )


def _moved_delta_min(stats: dict[str, Any]) -> float | None:
    return _first_numeric(
        stats,
        (
            ("min",),
            ("minMoved",),
            ("minDelta",),
            ("delta", "min"),
            ("movedVertexStats", "min"),
            ("movedVertexStats", "minDelta"),
        ),
    )


def _moved_delta_max(stats: dict[str, Any]) -> float | None:
    return _first_numeric(
        stats,
        (
            ("max",),
            ("maxMoved",),
            ("maxDelta",),
            ("delta", "max"),
            ("movedVertexStats", "max"),
            ("movedVertexStats", "maxDelta"),
        ),
    )


def _first_numeric(value: dict[str, Any], paths: tuple[tuple[str, ...], ...]) -> float | None:
    for path in paths:
        current: Any = value
        for key in path:
            if not isinstance(current, dict) or key not in current:
                current = None
                break
            current = current[key]
        if isinstance(current, (int, float)):
            return float(current)
    return None


def _check_preview_stats(
    result: QualityResult,
    bundle_dir: Path,
    writer_report: dict[str, Any],
) -> dict[str, Any]:
    stats = _find_dict(writer_report, ("previewStats", "preview", "preview_stats"))
    if stats:
        result.info("previewStatsPresent", "preview stats are present in writer report")
        return {"status": "available", "stats": stats}

    preview_files = [bundle_dir / "preview.png", bundle_dir / "preview.jpg"]
    if any(path.is_file() for path in preview_files):
        result.info("previewImagePresent", "preview image exists; render stats are not embedded")
        return {"status": "imageOnly"}

    result.warn(
        "previewUnavailable",
        "preview render is unavailable in this environment; numeric vertex stats were evaluated instead",
    )
    return {"status": "previewUnavailable"}


def _collect_morph_names(value: Any, *, allow_bare_string: bool = False) -> list[str]:
    names: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_lower = key.lower()
            key_is_morphy = (
                "morph" in key_lower
                or "target" in key_lower
                or "blendshape" in key_lower
            )
            if key in {"morphTargetName", "targetName", "controlName"} and isinstance(child, str):
                names.append(child)
            elif key == "name" and allow_bare_string and isinstance(child, str):
                names.append(child)
            elif key in {"morphTargetNames", "targetNames", "morphs", "morphTargets", "blendshapes"}:
                names.extend(_collect_morph_names(child, allow_bare_string=True))
            else:
                names.extend(_collect_morph_names(child))
    elif isinstance(value, list):
        for child in value:
            names.extend(_collect_morph_names(child, allow_bare_string=allow_bare_string))
    elif isinstance(value, str) and allow_bare_string:
        names.append(value)
    return names


def _vertex_set(value: Any) -> set[int]:
    if isinstance(value, dict):
        for key in ("vertices", "vertexIndices", "indices", "landmarks", "ids"):
            if key in value:
                return _vertex_set(value[key])
        return set()
    if isinstance(value, list):
        vertices: set[int] = set()
        for item in value:
            if isinstance(item, int):
                vertices.add(item)
            elif isinstance(item, dict):
                maybe = _numeric_value(item, ("vertex", "index", "id"))
                if maybe is not None and maybe.is_integer():
                    vertices.add(int(maybe))
        return vertices
    return set()


def _region_name(value: dict[str, Any]) -> str | None:
    for key in ("name", "region", "id", "key", "semantic"):
        item = value.get(key)
        if isinstance(item, str) and item:
            return item
    return None


def _stats_morph_name(value: dict[str, Any]) -> str | None:
    for key in ("morph", "morphName", "morphTargetName", "targetName", "controlName", "name"):
        item = value.get(key)
        if isinstance(item, str) and item:
            return item
    return None


def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _find_dict(value: Any, keys: tuple[str, ...]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    for key in keys:
        child = value.get(key)
        if isinstance(child, dict):
            return child
    for child in value.values():
        found = _find_dict(child, keys)
        if found is not None:
            return found
    return None


def _find_value(value: Any, keys: tuple[str, ...]) -> Any:
    if isinstance(value, dict):
        for key in keys:
            if key in value:
                return value[key]
        for child in value.values():
            found = _find_value(child, keys)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_value(child, keys)
            if found is not None:
                return found
    return None


def _numeric_value(value: Any, keys: tuple[str, ...]) -> float | None:
    if isinstance(value, dict):
        for key in keys:
            child = value.get(key)
            if isinstance(child, (int, float)):
                return float(child)
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        value = json.load(f)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def _print_result(result: QualityResult) -> None:
    print(f"[bundle] {result.bundle_dir}")
    for issue in result.issues:
        print(f"  [{issue.level}] {issue.code}: {issue.message}")
    print(json.dumps(result.metrics, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Evaluate offline auto-rig quality gates.")
    parser.add_argument("bundle_dir", type=Path, help="Bundle directory being released.")
    parser.add_argument("--regions", type=Path, required=True, help="JSON region report.")
    parser.add_argument("--writer-report", type=Path, required=True, help="JSON writer report.")
    parser.add_argument("--strict", action="store_true", help="Promote critical numeric gate failures to errors.")
    args = parser.parse_args(argv)

    result = evaluate_auto_rig_quality(
        args.bundle_dir,
        regions=_load_json(args.regions),
        writer_report=_load_json(args.writer_report),
        strict=args.strict,
    )
    _print_result(result)
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

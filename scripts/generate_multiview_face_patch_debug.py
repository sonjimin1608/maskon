#!/usr/bin/env python3
"""Bake a local multi-view face-patch sheet into red_hair_mv_debug assets.

This tool intentionally does not call image generation APIs. It only builds the
category prompt provenance and bakes a locally supplied 2x2 sheet image.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from bake_canonical_mask import (
    CANONICAL_VERT_COUNT,
    DEFAULT_LANDMARKER_MODEL,
    FACE_OVAL_LANDMARK_INDICES,
    PrimitiveRef,
    SourceMesh,
    build_canonical_mesh,
    build_face_patch_frame,
    detect_landmarks,
    sha256_file,
    write_core_sidecars,
)


ROOT = Path(__file__).resolve().parents[1]
DART_PROMPT_SOURCE = ROOT / "lib" / "services" / "gemini_image_sheet_client.dart"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "imagegen"
DEFAULT_ASSET_DIR = (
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

MASK_ID = "red_hair_mv_debug"
PROFILE = "hybrid_canonical_overlay"
MORPH_QUALITY = "face_patch_only_glb_hidden"
PROMPT_VERSION_FALLBACK = "maskon_category_sheet_v6_strict_views"
VIEW_SPECS = (
    ("front", "front", "mask.face.jpg", "mask.uvs.bin", 0, 0),
    ("left30", "left30", "mask.face.left30.jpg", "mask.uvs.left30.bin", 1, 0),
    ("right30", "right30", "mask.face.right30.jpg", "mask.uvs.right30.bin", 0, 1),
)
SIDE_RUNTIME_FILES = (
    "mask.face.left30.jpg",
    "mask.face.right30.jpg",
    "mask.uvs.left30.bin",
    "mask.uvs.right30.bin",
)
FUSED_SIDE_BLEND_STRENGTH = 0.0
FUSED_LEFT_BAND = (0.08, 0.28)
FUSED_RIGHT_BAND = (0.72, 0.92)


@dataclass(frozen=True)
class PromptOption:
    id: str
    fragment: str


@dataclass(frozen=True)
class PromptCategory:
    id: str
    options: tuple[PromptOption, ...]


@dataclass(frozen=True)
class PromptBuild:
    seed: int
    selection: dict[str, dict[str, str]]
    category_prompt: str
    sheet_prompt: str
    prompt_version: str


@dataclass(frozen=True)
class ViewBake:
    id: str
    label: str
    image: np.ndarray
    landmarks: np.ndarray
    crop_path: Path
    overlay_path: Path
    texture_name: str
    uv_name: str


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    output_dir = args.output_dir or make_default_output_dir(args.output_root)
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    seed = args.seed if args.seed is not None else time.time_ns()
    prompt = build_random_prompt(seed=seed, extra_request=args.extra_request)
    manifest: dict[str, Any] = {
        "schemaVersion": 1,
        "tool": "scripts/generate_multiview_face_patch_debug.py",
        "maskId": MASK_ID,
        "seed": prompt.seed,
        "selection": prompt.selection,
        "category_prompt": prompt.category_prompt,
        "sheet_prompt": prompt.sheet_prompt,
        "prompt_version": prompt.prompt_version,
        "sheet_image_source": None,
        "output_dir": str(output_dir),
    }

    sheet_path = args.sheet_image.resolve()
    if not sheet_path.is_file():
        raise FileNotFoundError(sheet_path)

    copied_sheet = output_dir / ("sheet" + sheet_path.suffix.lower())
    shutil.copy2(sheet_path, copied_sheet)
    manifest["generated_sheet_original"] = str(sheet_path)
    manifest["copied_sheet"] = str(copied_sheet)
    manifest["sheet_image_source"] = {
        "path": str(sheet_path),
        "copiedPath": str(copied_sheet),
        "bytes": sheet_path.stat().st_size,
        "sha256": sha256_file(sheet_path),
    }

    print(f"[1/5] Cropping local sheet: {sheet_path}")
    views = crop_sheet_and_detect(
        sheet_path=copied_sheet,
        output_dir=output_dir,
        landmarker_model=args.landmarker_model.resolve(),
    )
    manifest["views"] = [
        {
            "id": view.id,
            "label": view.label,
            "crop": str(view.crop_path),
            "overlay": str(view.overlay_path),
            "landmarks": int(len(view.landmarks)),
            "runtimeRole": "fused_texture_source",
        }
        for view in views
    ]
    manifest["crop_paths"] = {view.id: str(view.crop_path) for view in views}
    manifest["overlay_paths"] = {view.id: str(view.overlay_path) for view in views}

    asset_dir = args.asset_dir.resolve()
    print(f"[3/5] Writing {MASK_ID} face-patch-only assets: {asset_dir}")
    asset_manifest = bake_assets(asset_dir=asset_dir, views=views)
    manifest["asset_dir"] = str(asset_dir)
    manifest["asset_files"] = asset_manifest
    assert_no_glb(asset_dir)

    manifest_path = output_dir / "manifest.json"
    write_json(manifest_path, manifest)
    print(f"[5/5] Wrote manifest: {manifest_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate random category prompt provenance and bake a local 2x2 "
            "sheet image into the red_hair_mv_debug face-patch-only asset bundle."
        )
    )
    parser.add_argument(
        "--sheet-image",
        dest="sheet_image",
        type=Path,
        required=True,
        help="Local 2x2 sheet image to crop and bake. No API call is made.",
    )
    parser.add_argument("--seed", type=int, help="Seed for deterministic category selection.")
    parser.add_argument(
        "--extra-request",
        default="",
        help="Optional extra design detail appended with the app prompt template.",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help="Root for timestamped output folders.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Exact output directory. Defaults to output/imagegen/multiview_face_patch_debug_<timestamp>.",
    )
    parser.add_argument(
        "--asset-dir",
        type=Path,
        default=DEFAULT_ASSET_DIR,
        help="Asset directory to write.",
    )
    parser.add_argument(
        "--landmarker-model",
        type=Path,
        default=ROOT / DEFAULT_LANDMARKER_MODEL,
        help="MediaPipe Tasks FaceLandmarker model path.",
    )
    return parser


def make_default_output_dir(output_root: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return output_root / f"multiview_face_patch_debug_{timestamp}"


def build_random_prompt(seed: int, extra_request: str) -> PromptBuild:
    categories, prompt_version = load_prompt_categories(DART_PROMPT_SOURCE)
    rng = random.Random(seed)
    selected: dict[str, PromptOption] = {
        category.id: rng.choice(category.options) for category in categories
    }
    selection_manifest = {
        category_id: {
            "id": option.id,
            "fragment": option.fragment,
        }
        for category_id, option in selected.items()
    }
    category_prompt = build_category_prompt(selected, extra_request)
    sheet_prompt = build_sheet_prompt(category_prompt, prompt_version)
    return PromptBuild(
        seed=int(seed),
        selection=selection_manifest,
        category_prompt=category_prompt,
        sheet_prompt=sheet_prompt,
        prompt_version=prompt_version,
    )


def load_prompt_categories(path: Path) -> tuple[tuple[PromptCategory, ...], str]:
    text = path.read_text(encoding="utf-8")
    version_match = re.search(
        r"geminiMaskSheetPromptVersion\s*=\s*'([^']+)'",
        text,
        flags=re.DOTALL,
    )
    prompt_version = version_match.group(1) if version_match else PROMPT_VERSION_FALLBACK
    categories: list[PromptCategory] = []
    category_pattern = re.compile(
        r"MaskPromptCategory\(\s*id:\s*'(?P<id>[^']+)'.*?"
        r"options:\s*<MaskPromptOption>\[(?P<options>.*?)\]\s*,?\s*\)",
        flags=re.DOTALL,
    )
    option_pattern = re.compile(
        r"MaskPromptOption\(\s*id:\s*'(?P<id>[^']+)'.*?"
        r"fragment:\s*'(?P<fragment>[^']*)'",
        flags=re.DOTALL,
    )
    for category_match in category_pattern.finditer(text):
        options = tuple(
            PromptOption(
                id=option_match.group("id"),
                fragment=option_match.group("fragment"),
            )
            for option_match in option_pattern.finditer(category_match.group("options"))
        )
        if options:
            categories.append(
                PromptCategory(id=category_match.group("id"), options=options)
            )
    if not categories:
        raise RuntimeError(f"Could not parse maskPromptCategories from {path}")
    return tuple(categories), prompt_version


def build_category_prompt(
    selected: dict[str, PromptOption],
    extra_request: str,
) -> str:
    ordered_category_ids = (
        "gender",
        "style",
        "mood",
        "faceShape",
        "eyes",
        "expression",
        "outerSilhouette",
        "bangs",
        "colorTheme",
    )
    missing = [category_id for category_id in ordered_category_ids if category_id not in selected]
    if missing:
        raise RuntimeError("Missing prompt categories: " + ", ".join(missing))
    traits = ", ".join(selected[category_id].fragment for category_id in ordered_category_ids)
    prompt = (
        f"stylized cartoon full-face character mask, {traits}. "
        "Neutral peach face surface; palette colors the hair shell and small accents. "
        "Wearable digital character shell, non-photorealistic, semi-matte cartoon surface, "
        "readable facial landmarks, moderate human-like eyes, no oversized/chibi eyes, "
        "cohesive hair-shell volume, closed back-of-head shell, solid rear exterior, "
        "3D/AR tracking friendly."
    )
    trimmed_extra = extra_request.strip()
    if trimmed_extra:
        prompt += "\n" + f"Extra design detail to preserve in every view: {trimmed_extra}"
    return prompt.strip()


def build_sheet_prompt(category_prompt: str, prompt_version: str) -> str:
    return f"""Prompt template: {prompt_version}

Create one square 2x2 orthographic product sheet for multiview-to-3D reconstruction.

Design:
{category_prompt.strip()}

Layout:
- top-left: front exterior view, exact 0-degree front view
- top-right: left-facing exterior three-quarter view, exact 30-degree yaw, nose points slightly to the left edge
- bottom-left: right-facing exterior three-quarter view, exact 30-degree yaw, nose points slightly to the right edge
- bottom-right: back exterior view, exact 180-degree rear view

Use matching mask design, proportions, material, color, and scale in every quadrant.
Apply the Design, including any Extra design detail, consistently in all four views.
If the Design includes a special eye detail, every visible eye in the side views keeps that same detail.
Side views must be true 30-degree three-quarter views, not 90-degree side profiles.
Back exterior view shows the closed rear head and hair shell surface.
Centered orthographic views, equal scale, plain white background, clean product sheet.
No divider lines, borders, frames, text, labels, watermarks, logos, or extra objects.
Single centered mask object in each quadrant, ready for 3D reconstruction.
""".strip()


def crop_sheet_and_detect(
    sheet_path: Path,
    output_dir: Path,
    landmarker_model: Path,
) -> tuple[ViewBake, ...]:
    sheet = Image.open(sheet_path).convert("RGB")
    width, height = sheet.size
    if width < 2 or height < 2:
        raise RuntimeError(f"Sheet image is too small: {width}x{height}")

    crop_dir = output_dir / "crops"
    overlay_dir = output_dir / "overlays"
    crop_dir.mkdir(parents=True, exist_ok=True)
    overlay_dir.mkdir(parents=True, exist_ok=True)

    half_width = width // 2
    half_height = height // 2
    views: list[ViewBake] = []
    print("[2/5] Detecting MediaPipe landmarks in front/left30/right30 crops")
    for view_id, label, texture_name, uv_name, grid_x, grid_y in VIEW_SPECS:
        box = (
            grid_x * half_width,
            grid_y * half_height,
            (grid_x + 1) * half_width,
            (grid_y + 1) * half_height,
        )
        crop = sheet.crop(box)
        crop_path = crop_dir / f"{view_id}.jpg"
        crop.save(crop_path, quality=94)
        image = np.asarray(crop, dtype=np.uint8)
        landmarks = detect_landmarks(image, landmarker_model)
        if len(landmarks) < CANONICAL_VERT_COUNT:
            raise RuntimeError(
                f"{view_id}: landmark count {len(landmarks)} < {CANONICAL_VERT_COUNT}"
            )
        overlay_path = overlay_dir / f"{view_id}_landmarks_overlay.png"
        write_landmark_overlay(image, landmarks, overlay_path)
        print(f"      {view_id}: landmarks={len(landmarks)} crop={crop_path}")
        views.append(
            ViewBake(
                id=view_id,
                label=label,
                image=image,
                landmarks=landmarks,
                crop_path=crop_path,
                overlay_path=overlay_path,
                texture_name=texture_name,
                uv_name=uv_name,
            )
        )
    return tuple(views)


def write_landmark_overlay(
    image: np.ndarray,
    landmarks: np.ndarray,
    output_path: Path,
) -> None:
    height, width = image.shape[:2]
    overlay = Image.fromarray(image).convert("RGB")
    draw = ImageDraw.Draw(overlay)
    points = [
        (float(landmark[0]) * (width - 1), float(landmark[1]) * (height - 1))
        for landmark in landmarks
    ]
    for x, y in points:
        draw.ellipse((x - 1.25, y - 1.25, x + 1.25, y + 1.25), fill=(255, 64, 64))
    contour = [points[index] for index in FACE_OVAL_LANDMARK_INDICES]
    draw.line(contour + [contour[0]], fill=(32, 220, 96), width=2)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(output_path)


def bake_assets(asset_dir: Path, views: tuple[ViewBake, ...]) -> dict[str, dict[str, Any]]:
    if len(views) != 3:
        raise RuntimeError(f"Expected 3 views, got {len(views)}")
    front = views[0]
    left = next((view for view in views if view.id == "left30"), None)
    right = next((view for view in views if view.id == "right30"), None)
    if left is None or right is None:
        raise RuntimeError("Expected front, left30, and right30 views")
    asset_dir.mkdir(parents=True, exist_ok=True)

    print("[4/5] Building front canonical topology and fused runtime texture")
    mesh, parents, _base_faces = build_canonical_mesh(front.image, front.landmarks)
    fused_image = build_fused_front_texture(
        front=front,
        left=left,
        right=right,
        mesh=mesh,
        parents=parents,
    )
    written = write_core_sidecars(mesh, parents, fused_image, asset_dir / "mask")
    remove_obsolete_runtime_files(asset_dir)

    front_uvs = mesh.visual.uv.astype(np.float32)
    face_patch_frame = build_face_patch_frame(
        make_canonical_source_mesh(
            mesh=mesh,
            uvs=front_uvs,
            source_path=asset_dir / "mask.face.jpg",
        ),
        texture_size=[int(fused_image.shape[1]), int(fused_image.shape[0])],
        canonical_uvs=front_uvs,
        source_uvs=front_uvs,
    )
    face_patch_frame["sourceLocalBounds"]["sourceSpace"] = "canonical_face_patch_rest_local"
    face_patch_frame["sourceLocalBounds"]["from"] = "front_mediapipe_canonical_positions"
    rig = build_rig_metadata(
        canonical_vertex_count=len(mesh.vertices),
        subdivision_vertex_count=len(parents),
        face_patch_frame=face_patch_frame,
    )
    write_json(asset_dir / "mask.rig.json", rig)

    files = {
        "mask.face.jpg": asset_dir / "mask.face.jpg",
        "mask.indices.bin": written["indices"],
        "mask.uvs.bin": written["uvs"],
        "mask.parent_map.bin": written["parentMap"],
        "mask.rig.json": asset_dir / "mask.rig.json",
    }
    return {
        name: {
            "path": str(path),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for name, path in files.items()
    }


def build_fused_front_texture(
    front: ViewBake,
    left: ViewBake,
    right: ViewBake,
    mesh: Any,
    parents: np.ndarray,
) -> np.ndarray:
    if FUSED_SIDE_BLEND_STRENGTH <= 0.0:
        return front.image.copy()

    front_image = front.image.astype(np.float32)
    front_uvs = mesh.visual.uv.astype(np.float32)
    left_uvs = build_uvs_for_existing_topology(left.landmarks, parents)
    right_uvs = build_uvs_for_existing_topology(right.landmarks, parents)
    left_warp, left_valid = warp_view_to_front_uv(
        source_image=left.image,
        faces=mesh.faces,
        front_uvs=front_uvs,
        source_uvs=left_uvs,
        output_shape=front.image.shape,
    )
    right_warp, right_valid = warp_view_to_front_uv(
        source_image=right.image,
        faces=mesh.faces,
        front_uvs=front_uvs,
        source_uvs=right_uvs,
        output_shape=front.image.shape,
    )

    _height, width = front.image.shape[:2]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    left_weight = (
        (1.0 - smoothstep(FUSED_LEFT_BAND[0], FUSED_LEFT_BAND[1], x))
        * FUSED_SIDE_BLEND_STRENGTH
        * left_valid.astype(np.float32)
    )
    right_weight = (
        smoothstep(FUSED_RIGHT_BAND[0], FUSED_RIGHT_BAND[1], x)
        * FUSED_SIDE_BLEND_STRENGTH
        * right_valid.astype(np.float32)
    )
    side_total = np.clip(left_weight + right_weight, 0.0, FUSED_SIDE_BLEND_STRENGTH)
    front_weight = 1.0 - side_total
    fused = (
        front_image * front_weight[..., None]
        + left_warp * left_weight[..., None]
        + right_warp * right_weight[..., None]
    )
    return np.clip(fused, 0.0, 255.0).astype(np.uint8)


def warp_view_to_front_uv(
    source_image: np.ndarray,
    faces: np.ndarray,
    front_uvs: np.ndarray,
    source_uvs: np.ndarray,
    output_shape: tuple[int, ...],
) -> tuple[np.ndarray, np.ndarray]:
    output_height, output_width = output_shape[:2]
    source_height, source_width = source_image.shape[:2]
    output = np.zeros((output_height, output_width, 3), dtype=np.float32)
    valid = np.zeros((output_height, output_width), dtype=bool)
    target_xy = uv_to_image_xy(front_uvs, output_width, output_height)
    source_xy = uv_to_image_xy(source_uvs, source_width, source_height)
    source_float = source_image.astype(np.float32)

    for face in faces.astype(np.int64):
        dst = target_xy[face]
        src = source_xy[face]
        min_x = max(int(np.floor(np.min(dst[:, 0]))), 0)
        max_x = min(int(np.ceil(np.max(dst[:, 0]))), output_width - 1)
        min_y = max(int(np.floor(np.min(dst[:, 1]))), 0)
        max_y = min(int(np.ceil(np.max(dst[:, 1]))), output_height - 1)
        if min_x > max_x or min_y > max_y:
            continue

        xs = np.arange(min_x, max_x + 1, dtype=np.float32)
        ys = np.arange(min_y, max_y + 1, dtype=np.float32)
        grid_x, grid_y = np.meshgrid(xs, ys)
        weights = barycentric_weights(grid_x, grid_y, dst)
        if weights is None:
            continue
        w0, w1, w2 = weights
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            continue

        sample_x = w0 * src[0, 0] + w1 * src[1, 0] + w2 * src[2, 0]
        sample_y = w0 * src[0, 1] + w1 * src[1, 1] + w2 * src[2, 1]
        sampled = sample_bilinear(source_float, sample_x[inside], sample_y[inside])
        out_y = grid_y[inside].astype(np.int64)
        out_x = grid_x[inside].astype(np.int64)
        output[out_y, out_x] = sampled
        valid[out_y, out_x] = True

    return output, valid


def uv_to_image_xy(uvs: np.ndarray, width: int, height: int) -> np.ndarray:
    x = np.clip(uvs[:, 0], 0.0, 1.0) * (width - 1)
    y = (1.0 - np.clip(uvs[:, 1], 0.0, 1.0)) * (height - 1)
    return np.stack([x, y], axis=1).astype(np.float32)


def barycentric_weights(
    x: np.ndarray,
    y: np.ndarray,
    triangle: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    x0, y0 = triangle[0]
    x1, y1 = triangle[1]
    x2, y2 = triangle[2]
    denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(float(denom)) < 1e-8:
        return None
    w0 = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / denom
    w1 = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / denom
    w2 = 1.0 - w0 - w1
    return w0, w1, w2


def sample_bilinear(image: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    x = np.clip(x, 0.0, width - 1.0)
    y = np.clip(y, 0.0, height - 1.0)
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    x1 = np.clip(x0 + 1, 0, width - 1)
    y1 = np.clip(y0 + 1, 0, height - 1)
    wx = (x - x0).astype(np.float32)
    wy = (y - y0).astype(np.float32)

    top = image[y0, x0] * (1.0 - wx[:, None]) + image[y0, x1] * wx[:, None]
    bottom = image[y1, x0] * (1.0 - wx[:, None]) + image[y1, x1] * wx[:, None]
    return top * (1.0 - wy[:, None]) + bottom * wy[:, None]


def smoothstep(edge0: float, edge1: float, value: np.ndarray) -> np.ndarray:
    t = np.clip((value - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def remove_obsolete_runtime_files(asset_dir: Path) -> None:
    for name in SIDE_RUNTIME_FILES:
        path = asset_dir / name
        if path.exists():
            path.unlink()


def build_uvs_for_existing_topology(
    landmarks: np.ndarray,
    parents: np.ndarray,
) -> np.ndarray:
    base_uvs = np.stack(
        [landmarks[:, 0], 1.0 - landmarks[:, 1]],
        axis=1,
    ).astype(np.float32)
    uvs = [base_uvs[index].copy() for index in range(len(base_uvs))]
    for parent_a, parent_b in parents.astype(np.int64):
        uvs.append((uvs[int(parent_a)] + uvs[int(parent_b)]) * 0.5)
    return np.asarray(uvs, dtype=np.float32)


def make_canonical_source_mesh(mesh: Any, uvs: np.ndarray, source_path: Path) -> SourceMesh:
    return SourceMesh(
        path=source_path,
        primitive_ref=PrimitiveRef(
            node_index=None,
            node_name=None,
            mesh_index=0,
            mesh_name="canonical_face_patch",
            primitive_index=0,
            primitive={},
            world_matrix=np.eye(4, dtype=np.float32),
        ),
        positions=mesh.vertices.astype(np.float32),
        faces=mesh.faces.astype(np.int64),
        uvs=uvs.astype(np.float32),
        texture=None,
        original_vertex_count=len(mesh.vertices),
        original_triangle_count=len(mesh.faces),
    )


def build_rig_metadata(
    canonical_vertex_count: int,
    subdivision_vertex_count: int,
    face_patch_frame: dict[str, Any],
) -> dict[str, Any]:
    files = {
        "faceTexture": "mask.face.jpg",
        "indices": "mask.indices.bin",
        "uvs": "mask.uvs.bin",
        "parentMap": "mask.parent_map.bin",
    }
    hybrid = {
        "schemaVersion": 1,
        "type": "canonical_face_patch_only",
        "facePatchRenderPolicy": "face_patch_only_glb_hidden",
        "faceDeformation": "mediapipe_468_direct_vertex_buffer",
        "runtimeLandmarks": 478,
        "baseVertexCount": CANONICAL_VERT_COUNT,
        "canonicalTotalVertexCount": int(canonical_vertex_count),
        "subdivisionVertexCount": int(subdivision_vertex_count),
        "irisLandmarksUsedForGeometry": False,
        "facePatchFrame": face_patch_frame,
        "files": files,
    }
    return {
        "schemaVersion": 1,
        "maskId": MASK_ID,
        "profile": PROFILE,
        "morphQuality": MORPH_QUALITY,
        "generatedBy": "scripts/generate_multiview_face_patch_debug.py",
        "glbPolicy": "face_patch_only_no_glb",
        "facePatchFrame": face_patch_frame,
        "hybridCanonicalOuterRig": hybrid,
        "canonicalDirectRig": {
            "schemaVersion": 1,
            "type": "mediapipe_468_direct_vertex_buffer",
            "runtimeLandmarks": 478,
            "baseVertexCount": CANONICAL_VERT_COUNT,
            "totalVertexCount": int(canonical_vertex_count),
            "subdivisionVertexCount": int(subdivision_vertex_count),
            "directLandmarkVertexOverwrite": True,
            "directLandmarkVertexOverwriteScope": "first_468_canonical_vertices",
            "irisLandmarksUsedForGeometry": False,
            "subdivisionPolicy": "parent_map_two_parent_midpoint",
            "files": files,
        },
        "morphTargetNames": [],
        "targetCount": 0,
    }


def assert_no_glb(asset_dir: Path) -> None:
    glb_files = sorted(path.name for path in asset_dir.glob("*.glb"))
    if glb_files:
        raise RuntimeError(
            f"{asset_dir} must remain GLB-free; found: " + ", ".join(glb_files)
        )


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        raise SystemExit(1)

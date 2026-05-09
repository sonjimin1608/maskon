#!/usr/bin/env python3
"""Generate red_hair as full rigid Tripo GLB plus canonical face patch sidecars."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from bake_canonical_mask import build_canonical_mesh, detect_landmarks, render_glb_frontal
from rig_red_hair_expression_v1 import _has_meshopt_compression, _mark_materials_unlit, _npx_command


ROOT = Path(__file__).resolve().parents[1]
ANDROID_ASSETS = ROOT / "package" / "maskon_core" / "android" / "src" / "main" / "assets"
RED_HAIR_ASSET_DIR = ANDROID_ASSETS / "mask_tryon" / "red_hair"
SHARED_MATERIAL = ANDROID_ASSETS / "mask_tryon" / "canonical_unlit.filamat"
TRIPO_DIR = ROOT / "build" / "tripo_generated" / "red_hair"
DEFAULT_SOURCE = TRIPO_DIR / "tripo_63ba4605-3c41-435a-865b-7fde34469b3e.glb"
LANDMARKER_MODEL = ANDROID_ASSETS / "mediapipe" / "face_landmarker.task"
PROFILE = "hybrid_canonical_overlay"
MORPH_QUALITY = "tripo_full_rigid_canonical_face_overlay_v1"
BASE_VERTEX_COUNT = 468
FORBIDDEN_STALE_FILES = (
    "mask.blendshapes.bin",
    "mask.full_positions.bin",
    "mask.full_uvs.bin",
    "mask.full_indices.bin",
    "mask.landmark_map.bin",
    "mask.albedo.jpg",
    "auto_rig_report.json",
    "generated_regions.json",
    "source_regions.json",
    "qa_preview_stats.json",
    "proxy.glb",
    "proxy_regions.json",
    "proxy_build_report.json",
    "proxy_source_map.json",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build red_hair hybrid canonical overlay rig.")
    parser.add_argument("--input", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--front-axis", choices=("+X", "-X", "+Z", "-Z"), default="+X")
    parser.add_argument("--render-size", type=int, default=1024)
    parser.add_argument("--debug-render", action="store_true")
    parser.add_argument("--package", action="store_true")
    parser.add_argument("--landmarker-model", type=Path, default=LANDMARKER_MODEL)
    args = parser.parse_args()

    source = args.input.resolve()
    output_dir = args.output_dir.resolve()
    if source != DEFAULT_SOURCE.resolve():
        raise ValueError(f"red_hair hybrid generator is scoped to {DEFAULT_SOURCE}")
    if not source.is_file():
        raise FileNotFoundError(source)
    if not args.landmarker_model.is_file():
        raise FileNotFoundError(args.landmarker_model)

    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / "_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    normalized = normalize_source_if_needed(source, work_dir)

    print(f"[1/6] Rendering front image frontAxis={args.front_axis}: {normalized}")
    image = render_glb_frontal(
        normalized,
        args.render_size,
        args.render_size,
        front_axis=args.front_axis,
    )
    if args.debug_render:
        Image.fromarray(image).save(output_dir / "mask.debug.png")

    print("[2/6] Detecting canonical landmarks")
    landmarks = detect_landmarks(image, args.landmarker_model)
    print(f"      landmarks={len(landmarks)}")

    print("[3/6] Building canonical face patch sidecars")
    face_mesh, parents = build_canonical_mesh(image, landmarks)
    write_canonical_sidecars(output_dir, image, face_mesh, parents)

    print("[4/6] Building full rigid outer GLB")
    outer_stats = write_outer_full_glb(
        source_glb=normalized,
        output_glb=output_dir / "mask.glb",
    )

    print("[5/6] Writing rig metadata")
    rig = build_rig_metadata(
        source=source,
        front_axis=args.front_axis,
        canonical_vertex_count=len(face_mesh.vertices),
        subdivision_vertex_count=len(parents),
        outer_stats=outer_stats,
    )
    write_json(output_dir / "mask.rig.json", rig)
    copy_shared_material(output_dir)
    write_local_manifest(output_dir)

    if args.package:
        print("[6/6] Packaging red_hair assets")
        package_assets(output_dir)
    else:
        print("[6/6] Package skipped; temp output ready")
    return 0


def normalize_source_if_needed(source: Path, work_dir: Path) -> Path:
    if not _has_meshopt_compression(source):
        return source
    output = work_dir / "red_hair.normalized.glb"
    completed = subprocess.run(
        [_npx_command(), "--yes", "@gltf-transform/cli", "copy", str(source), str(output)],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip())
    return output


def write_canonical_sidecars(output_dir: Path, image: np.ndarray, mesh: Any, parents: np.ndarray) -> None:
    Image.fromarray(image).save(output_dir / "mask.face.jpg", quality=92)
    mesh.export(str(output_dir / "canonical_face_patch.glb"))
    mesh.faces.astype("<u4", copy=False).tofile(str(output_dir / "mask.indices.bin"))
    mesh.visual.uv.astype("<f4", copy=False).tofile(str(output_dir / "mask.uvs.bin"))
    parents.astype("<u4", copy=False).tofile(str(output_dir / "mask.parent_map.bin"))


def copy_shared_material(output_dir: Path) -> None:
    if not SHARED_MATERIAL.is_file():
        raise FileNotFoundError(SHARED_MATERIAL)
    shutil.copy2(SHARED_MATERIAL, output_dir / "canonical_unlit.filamat")


def write_outer_full_glb(source_glb: Path, output_glb: Path) -> dict[str, Any]:
    import trimesh

    scene = trimesh.load(str(source_glb), force="scene")
    if len(scene.geometry) != 1:
        raise ValueError(f"expected one red_hair geometry, got {len(scene.geometry)}")
    mesh = next(iter(scene.geometry.values()))
    original_faces = int(len(mesh.faces))
    original_vertices = int(len(mesh.vertices))

    shutil.copy2(source_glb, output_glb)
    _mark_materials_unlit(output_glb)
    return {
        "outerGeometryMode": "full_source_no_cutout",
        "cutoutApplied": False,
        "sourceVertexCount": original_vertices,
        "sourceFaceCount": original_faces,
        "outerVertexCount": original_vertices,
        "outerFaceCount": original_faces,
        "removedFaceCount": 0,
        "sourceSha256": sha256_file(source_glb),
        "outerSha256": sha256_file(output_glb),
    }


def build_rig_metadata(
    source: Path,
    front_axis: str,
    canonical_vertex_count: int,
    subdivision_vertex_count: int,
    outer_stats: dict[str, int],
) -> dict[str, Any]:
    previous = {}
    rig_path = RED_HAIR_ASSET_DIR / "mask.rig.json"
    if rig_path.is_file():
        previous = json.loads(rig_path.read_text(encoding="utf-8"))
    return {
        "profile": PROFILE,
        "morphQuality": MORPH_QUALITY,
        "shapePreserving": True,
        "generatedBy": "scripts/rig_red_hair_hybrid_canonical_outer_v1.py",
        "axisAlignment": "identityYUp",
        "frontAxis": front_axis,
        "localScale": previous.get("localScale", 0.21528077439803076),
        "bindCalibration": previous.get("bindCalibration"),
        "hybridCanonicalOuterRig": {
            "schemaVersion": 1,
            "type": "tripo_full_rigid_plus_canonical_face_overlay",
            "sourceGlb": str(source),
            "outerGeometryMode": "full_source_no_cutout",
            "cutoutApplied": False,
            "facePatchRenderPolicy": "overlay_above_outer",
            "outerDeformation": "rigid_root_pose_only",
            "faceDeformation": "mediapipe_468_direct_vertex_buffer",
            "runtimeLandmarks": 478,
            "baseVertexCount": BASE_VERTEX_COUNT,
            "canonicalTotalVertexCount": canonical_vertex_count,
            "subdivisionVertexCount": subdivision_vertex_count,
            "irisLandmarksUsedForGeometry": False,
            "outerGeometry": outer_stats,
            "files": {
                "outerGlb": "mask.glb",
                "faceTexture": "mask.face.jpg",
                "indices": "mask.indices.bin",
                "uvs": "mask.uvs.bin",
                "parentMap": "mask.parent_map.bin",
            },
        },
        "canonicalDirectRig": {
            "schemaVersion": 1,
            "type": "mediapipe_468_direct_vertex_buffer",
            "runtimeLandmarks": 478,
            "baseVertexCount": BASE_VERTEX_COUNT,
            "totalVertexCount": canonical_vertex_count,
            "subdivisionVertexCount": subdivision_vertex_count,
            "directLandmarkVertexOverwrite": True,
            "directLandmarkVertexOverwriteScope": "first_468_canonical_vertices",
            "irisLandmarksUsedForGeometry": False,
            "subdivisionPolicy": "parent_map_two_parent_midpoint",
            "files": {
                "faceTexture": "mask.face.jpg",
                "indices": "mask.indices.bin",
                "parentMap": "mask.parent_map.bin",
                "uvs": "mask.uvs.bin",
            },
        },
        "morphTargetNames": [],
        "targetCount": 0,
    }


def package_assets(output_dir: Path) -> None:
    RED_HAIR_ASSET_DIR.mkdir(parents=True, exist_ok=True)
    for name in (
        "mask.glb",
        "mask.face.jpg",
        "mask.indices.bin",
        "mask.uvs.bin",
        "mask.parent_map.bin",
        "mask.rig.json",
    ):
        shutil.copy2(output_dir / name, RED_HAIR_ASSET_DIR / name)
    for name in FORBIDDEN_STALE_FILES:
        path = RED_HAIR_ASSET_DIR / name
        if path.exists():
            path.unlink()

    from write_mask_bundle_manifests import write_manifest  # noqa: PLC0415

    write_manifest("red_hair", PROFILE, MORPH_QUALITY)


def write_local_manifest(output_dir: Path) -> None:
    files = {}
    for name in (
        "mask.glb",
        "mask.indices.bin",
        "mask.uvs.bin",
        "mask.parent_map.bin",
        "mask.face.jpg",
        "mask.rig.json",
        "canonical_unlit.filamat",
    ):
        path = output_dir / name
        if not path.is_file():
            raise FileNotFoundError(path)
        files[name] = {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
    write_json(
        output_dir / "mask.bundle.json",
        {
            "bundleVersion": 1,
            "maskId": "red_hair",
            "profile": PROFILE,
            "morphQuality": MORPH_QUALITY,
            "files": files,
        },
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())

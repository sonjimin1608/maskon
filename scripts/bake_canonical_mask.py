#!/usr/bin/env python3
"""
Bake a source mask GLB into the canonical MediaPipe face overlay sidecars.

Two modes are supported:

* legacy_canonical_only
  Keeps the historical behavior. The output GLB is a canonical face mesh whose
  first 468 vertices match MediaPipe FaceMesh landmark indices. Runtime can
  still overwrite vertex[0..467] directly and rebuild subdivision vertices from
  mask.parent_map.bin.

* canonical_with_attached_extras
  Keeps the same 468 direct landmark base and canonical subdivision sidecars,
  then derives extra geometry sidecars from the source GLB. The source GLB is
  treated as immutable. If --input and --output point to the same mask.glb, the
  script writes only sidecars and does not overwrite mask.glb.

Important contract:
  MediaPipe Tasks face_landmarker.task may return 478 landmarks (468 face +
  10 iris), but this baker pins the canonical mesh to CANONICAL_VERT_COUNT = 468.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import struct
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


CANONICAL_VERT_COUNT = 468
HEAD_WIDTH_METERS = 0.16
RUNTIME_COORD_SCALE_X = 0.4
RUNTIME_COORD_SCALE_Y = 0.45
RUNTIME_COORD_SCALE_Z = 0.04
DEFAULT_LANDMARKER_MODEL = Path(
    "package/maskon_core/android/src/main/assets/mediapipe/face_landmarker.task"
)

MODE_FACE_ATTACHED = 0
MODE_RIGID_GROUP = 1
MODE_BLENDED = 2

HYBRID_CANONICAL_FIT_MODEL = "axis_scaled_similarity"
HYBRID_CANONICAL_ROOT_FIT_METADATA = {
    "fitModel": HYBRID_CANONICAL_FIT_MODEL,
    "summary": "rotation + scaleX + scaleY + translation",
    "components": ["rotation", "scaleX", "scaleY", "translationX", "translationY"],
    "rotationComponent": "roll",
    "scaleComponents": ["scaleX", "scaleY"],
    "translationComponents": ["translationX", "translationY"],
    "source": "hybridCanonicalOuterRig.fitAnchors.sourcePointLocal",
    "target": "runtime_mediapipe_canonical_overlay_landmark_xy",
}

HYBRID_FIT_ANCHOR_SPECS = (
    (10, 1.0),
    (67, 1.0),
    (109, 1.0),
    (297, 1.0),
    (338, 1.0),
    (127, 1.0),
    (356, 1.0),
    (234, 1.0),
    (454, 1.0),
    (168, 1.0),
    (197, 1.0),
    (5, 1.0),
    # Low-weight lower-face stabilizers bound the outer GLB height without letting mouth motion drive root fit.
    (132, 0.2),
    (172, 0.2),
    (397, 0.2),
    (361, 0.2),
    (152, 0.2),
)

FACE_OVAL_LANDMARK_INDICES = (
    10,
    338,
    297,
    332,
    284,
    251,
    389,
    356,
    454,
    323,
    361,
    288,
    397,
    365,
    379,
    378,
    400,
    377,
    152,
    148,
    176,
    149,
    150,
    136,
    172,
    58,
    132,
    93,
    234,
    127,
    162,
    21,
    54,
    103,
    67,
    109,
)

GLB_EXTS = {".glb", ".gltf"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp"}

COMPONENT_SIZE = {
    5120: 1,  # BYTE
    5121: 1,  # UNSIGNED_BYTE
    5122: 2,  # SHORT
    5123: 2,  # UNSIGNED_SHORT
    5125: 4,  # UNSIGNED_INT
    5126: 4,  # FLOAT
}

COMPONENT_DTYPE = {
    5120: np.dtype("i1"),
    5121: np.dtype("u1"),
    5122: np.dtype("<i2"),
    5123: np.dtype("<u2"),
    5125: np.dtype("<u4"),
    5126: np.dtype("<f4"),
}

TYPE_COMPONENTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT4": 16,
}


@dataclass
class PrimitiveRef:
    node_index: int | None
    node_name: str | None
    mesh_index: int
    mesh_name: str | None
    primitive_index: int
    primitive: dict[str, Any]
    world_matrix: np.ndarray


@dataclass
class SourceTexture:
    image: Image.Image
    bytes_payload: bytes
    mime_type: str
    material_index: int | None
    texture_index: int | None
    image_index: int | None
    tex_coord: int
    preserved_original_bytes: bool


@dataclass
class SourceMesh:
    path: Path
    primitive_ref: PrimitiveRef
    positions: np.ndarray
    faces: np.ndarray
    uvs: np.ndarray
    texture: SourceTexture
    original_vertex_count: int
    original_triangle_count: int


@dataclass
class ProjectionCamera:
    front_axis: str
    width: int
    height: int
    yfov_degrees: float
    distance: float
    bbox_min: np.ndarray
    bbox_max: np.ndarray
    center: np.ndarray
    pose: np.ndarray
    view: np.ndarray


@dataclass
class RasterResult:
    image: np.ndarray
    uv_image: np.ndarray
    visible_mask: np.ndarray
    screen_xy: np.ndarray
    depth: np.ndarray
    camera: ProjectionCamera
    rasterized_triangle_count: int
    skipped_triangle_count: int


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def make_glb_unlit(glb_path: Path) -> None:
    """Inject KHR_materials_unlit into a trimesh-exported GLB."""
    data = glb_path.read_bytes()
    if data[0:4] != b"glTF":
        raise RuntimeError(f"Not a GLB file: {glb_path}")
    version = struct.unpack("<I", data[4:8])[0]

    json_chunk_len = struct.unpack("<I", data[12:16])[0]
    json_chunk_type = data[16:20]
    if json_chunk_type != b"JSON":
        raise RuntimeError(f"Expected JSON chunk, got {json_chunk_type!r}")
    json_text = data[20:20 + json_chunk_len].decode("utf-8").rstrip("\x00").rstrip()
    gltf = json.loads(json_text)

    materials = gltf.get("materials")
    if not materials:
        print("      [warn] GLB has no materials; skip unlit injection")
        return
    for mat in materials:
        ext = mat.setdefault("extensions", {})
        ext["KHR_materials_unlit"] = {}
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = True

    extensions_used = gltf.setdefault("extensionsUsed", [])
    if "KHR_materials_unlit" not in extensions_used:
        extensions_used.append("KHR_materials_unlit")

    new_json = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    new_json += b" " * ((4 - (len(new_json) % 4)) % 4)
    bin_offset = 20 + json_chunk_len
    bin_chunk = data[bin_offset:]

    new_json_chunk = struct.pack("<I", len(new_json)) + json_chunk_type + new_json
    new_total = 12 + len(new_json_chunk) + len(bin_chunk)
    new_header = b"glTF" + struct.pack("<I", version) + struct.pack("<I", new_total)
    glb_path.write_bytes(new_header + new_json_chunk + bin_chunk)


def front_axis_vectors(front_axis: str) -> tuple[np.ndarray, np.ndarray]:
    axis = front_axis.strip().upper()
    mapping = {
        "+X": np.array([1.0, 0.0, 0.0], dtype=np.float32),
        "-X": np.array([-1.0, 0.0, 0.0], dtype=np.float32),
        "+Y": np.array([0.0, 1.0, 0.0], dtype=np.float32),
        "-Y": np.array([0.0, -1.0, 0.0], dtype=np.float32),
        "+Z": np.array([0.0, 0.0, 1.0], dtype=np.float32),
        "-Z": np.array([0.0, 0.0, -1.0], dtype=np.float32),
    }
    if axis not in mapping:
        raise ValueError(f"unsupported front axis: {front_axis}")
    front = mapping[axis]
    up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    if abs(float(np.dot(front, up))) > 0.95:
        up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    return front, up


def look_at_camera_pose(
    eye: np.ndarray,
    target: np.ndarray,
    up_hint: np.ndarray,
) -> np.ndarray:
    forward = target - eye
    forward_norm = np.linalg.norm(forward)
    if forward_norm <= 1e-8:
        raise ValueError("camera eye and target are identical")
    forward = forward / forward_norm
    right = np.cross(forward, up_hint)
    right_norm = np.linalg.norm(right)
    if right_norm <= 1e-8:
        raise ValueError("camera up vector is parallel to view direction")
    right = right / right_norm
    up = np.cross(right, forward)
    pose = np.eye(4, dtype=np.float32)
    pose[:3, 0] = right
    pose[:3, 1] = up
    pose[:3, 2] = -forward
    pose[:3, 3] = eye
    return pose


def make_projection_camera(
    positions: np.ndarray,
    out_w: int,
    out_h: int,
    front_axis: str,
) -> ProjectionCamera:
    bmin = positions.min(axis=0)
    bmax = positions.max(axis=0)
    center = (bmin + bmax) * 0.5
    extents = bmax - bmin
    diag = float(np.linalg.norm(extents))
    yfov_deg = 30.0
    yfov = math.radians(yfov_deg)
    distance = (diag * 0.7) / math.tan(yfov / 2.0)

    front_vec, up_vec = front_axis_vectors(front_axis)
    eye = center + front_vec * distance
    pose = look_at_camera_pose(eye, center, up_vec)
    view = np.linalg.inv(pose).astype(np.float32)
    return ProjectionCamera(
        front_axis=front_axis,
        width=out_w,
        height=out_h,
        yfov_degrees=yfov_deg,
        distance=distance,
        bbox_min=bmin.astype(np.float32),
        bbox_max=bmax.astype(np.float32),
        center=center.astype(np.float32),
        pose=pose,
        view=view,
    )


def project_points(
    positions: np.ndarray,
    camera: ProjectionCamera,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ones = np.ones((len(positions), 1), dtype=np.float32)
    pts_h = np.concatenate([positions.astype(np.float32), ones], axis=1)
    cam = pts_h @ camera.view.T
    depth = -cam[:, 2]
    tan_y = math.tan(math.radians(camera.yfov_degrees) / 2.0)
    aspect = camera.width / camera.height
    safe_depth = np.maximum(depth, 1e-6)
    ndc_x = (cam[:, 0] / safe_depth) / (tan_y * aspect)
    ndc_y = (cam[:, 1] / safe_depth) / tan_y
    px = (ndc_x * 0.5 + 0.5) * (camera.width - 1)
    py = (1.0 - (ndc_y * 0.5 + 0.5)) * (camera.height - 1)
    screen = np.stack([px, py], axis=1).astype(np.float32)
    return screen, depth.astype(np.float32), cam.astype(np.float32)


def render_glb_frontal(
    glb_path: Path,
    out_w: int,
    out_h: int,
    front_axis: str = "+Z",
) -> np.ndarray:
    """Load GLB and render a frontal view. Returns RGB uint8 image."""
    import pyrender
    import trimesh

    src = trimesh.load(str(glb_path))
    scene = pyrender.Scene(
        bg_color=[0.0, 0.0, 0.0, 0.0],
        ambient_light=[0.6, 0.6, 0.6],
    )

    if isinstance(src, trimesh.Scene):
        geoms = list(src.geometry.values())
    else:
        geoms = [src]
    for geom in geoms:
        scene.add(pyrender.Mesh.from_trimesh(geom, smooth=False))

    all_bounds = np.array([g.bounds for g in geoms])
    bmin = all_bounds[:, 0, :].min(axis=0)
    bmax = all_bounds[:, 1, :].max(axis=0)
    center = (bmin + bmax) * 0.5
    diag = float(np.linalg.norm(bmax - bmin))

    yfov_deg = 30.0
    yfov = np.deg2rad(yfov_deg)
    distance = (diag * 0.7) / np.tan(yfov / 2.0)

    front_vec, up_vec = front_axis_vectors(front_axis)
    eye = center + front_vec * distance
    camera_pose = look_at_camera_pose(eye, center, up_vec)

    cam = pyrender.PerspectiveCamera(
        yfov=yfov,
        aspectRatio=out_w / out_h,
        znear=max(distance * 0.01, 0.001),
        zfar=distance * 10.0,
    )
    scene.add(cam, pose=camera_pose)

    key_light = pyrender.DirectionalLight(color=[1.0, 1.0, 1.0], intensity=4.0)
    key_pose = look_at_camera_pose(
        eye + np.array([0.0, diag * 0.5, 0.0], dtype=np.float32),
        center,
        up_vec,
    )
    scene.add(key_light, pose=key_pose)

    fill_light = pyrender.DirectionalLight(color=[1.0, 1.0, 1.0], intensity=2.0)
    fill_pose = look_at_camera_pose(
        eye - front_vec * (diag * 0.1) - np.array([0.0, diag * 0.2, 0.0], dtype=np.float32),
        center,
        up_vec,
    )
    scene.add(fill_light, pose=fill_pose)

    renderer = pyrender.OffscreenRenderer(out_w, out_h)
    try:
        color, _depth = renderer.render(scene)
    finally:
        renderer.delete()
    return color


def detect_landmarks(image_rgb: np.ndarray, landmarker_model_path: Path) -> np.ndarray:
    """Run MediaPipe Tasks FaceLandmarker and return the first 468 landmarks."""
    import tempfile
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    if not landmarker_model_path.is_file():
        raise FileNotFoundError(
            f"face_landmarker.task not found: {landmarker_model_path}"
        )

    base_options = mp_python.BaseOptions(model_asset_path=str(landmarker_model_path))
    options = vision.FaceLandmarkerOptions(
        base_options=base_options,
        output_face_blendshapes=False,
        output_facial_transformation_matrixes=False,
        num_faces=1,
        running_mode=vision.RunningMode.IMAGE,
    )

    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    tmp_path = Path(tmp.name)
    try:
        Image.fromarray(image_rgb).save(tmp_path)
        with vision.FaceLandmarker.create_from_options(options) as landmarker:
            mp_image = mp.Image.create_from_file(str(tmp_path))
            result = landmarker.detect(mp_image)
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass

    if not result.face_landmarks:
        raise RuntimeError(
            "MediaPipe did not detect a face in the bake render. "
            "Use --debug-render to inspect the frontal input."
        )

    face_lms = result.face_landmarks[0]
    if len(face_lms) < CANONICAL_VERT_COUNT:
        raise RuntimeError(
            f"FaceMesh landmark count too small: {len(face_lms)} < {CANONICAL_VERT_COUNT}"
        )
    return np.array(
        [[lm.x, lm.y, lm.z] for lm in face_lms[:CANONICAL_VERT_COUNT]],
        dtype=np.float32,
    )


def build_canonical_mesh(image: np.ndarray, landmarks: np.ndarray):
    """Build a 468-base canonical mesh plus midpoint subdivision."""
    import trimesh
    from scipy.spatial import Delaunay

    h, w = image.shape[:2]
    cx = (landmarks[:, 0] - 0.5) * HEAD_WIDTH_METERS
    cy = -(landmarks[:, 1] - 0.5) * HEAD_WIDTH_METERS
    cz = -landmarks[:, 2] * HEAD_WIDTH_METERS
    verts = np.stack([cx, cy, cz], axis=1).astype(np.float32)

    uv = np.stack([landmarks[:, 0], 1.0 - landmarks[:, 1]], axis=1).astype(np.float32)
    px = landmarks[:, 0] * w
    py = landmarks[:, 1] * h
    tri = Delaunay(np.stack([px, py], axis=1))
    faces = tri.simplices[:, ::-1].astype(np.int64)

    sub_verts, sub_faces, sub_uv, parents = subdivide_midpoint(verts, faces, uv)
    visuals = trimesh.visual.texture.TextureVisuals(
        uv=sub_uv,
        image=Image.fromarray(image),
    )
    mesh = trimesh.Trimesh(
        vertices=sub_verts,
        faces=sub_faces,
        visual=visuals,
        process=False,
    )
    return mesh, parents, faces


def subdivide_midpoint(
    verts: np.ndarray,
    faces: np.ndarray,
    uv: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    base_count = len(verts)
    out_verts = list(verts)
    out_uv = list(uv)
    parents: list[tuple[int, int]] = []
    out_faces: list[list[int]] = []
    edge_to_mid: dict[tuple[int, int], int] = {}

    def get_or_create_midpoint(a: int, b: int) -> int:
        key = (a, b) if a < b else (b, a)
        cached = edge_to_mid.get(key)
        if cached is not None:
            return cached
        idx = len(out_verts)
        out_verts.append((verts[a] + verts[b]) * 0.5)
        out_uv.append((uv[a] + uv[b]) * 0.5)
        parents.append((a, b))
        edge_to_mid[key] = idx
        return idx

    for f in faces:
        v0, v1, v2 = int(f[0]), int(f[1]), int(f[2])
        m01 = get_or_create_midpoint(v0, v1)
        m12 = get_or_create_midpoint(v1, v2)
        m20 = get_or_create_midpoint(v2, v0)
        out_faces.append([v0, m01, m20])
        out_faces.append([m01, v1, m12])
        out_faces.append([m20, m12, v2])
        out_faces.append([m01, m12, m20])

    new_verts = np.asarray(out_verts, dtype=np.float32)
    new_faces = np.asarray(out_faces, dtype=np.int64)
    new_uv = np.asarray(out_uv, dtype=np.float32)
    parents_arr = (
        np.asarray(parents, dtype=np.uint32)
        if parents
        else np.zeros((0, 2), dtype=np.uint32)
    )
    print(
        f"      subdivide: base={base_count} verts -> {len(new_verts)} verts "
        f"({len(parents)} new), {len(faces)} tris -> {len(new_faces)} tris"
    )
    return new_verts, new_faces, new_uv, parents_arr


def load_pre_rendered_image(image_path: Path, target_size: int) -> np.ndarray:
    img = Image.open(image_path).convert("RGB")
    if img.width != img.height:
        side = min(img.width, img.height)
        left = (img.width - side) // 2
        top = (img.height - side) // 2
        img = img.crop((left, top, left + side, top + side))
    if img.width != target_size:
        img = img.resize((target_size, target_size), Image.LANCZOS)
    return np.array(img)


def load_glb_chunks(path: Path) -> tuple[dict[str, Any], bytes]:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"not a GLB file: {path}")
    version, total_length = struct.unpack_from("<II", data, 4)
    if version != 2:
        raise ValueError(f"unsupported GLB version {version}: {path}")
    if total_length != len(data):
        raise ValueError(f"GLB length mismatch: header={total_length}, actual={len(data)}")

    offset = 12
    json_chunk: bytes | None = None
    bin_chunk = b""
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
        offset += 8
        chunk = data[offset: offset + chunk_len]
        offset += chunk_len
        if chunk_type == b"JSON":
            json_chunk = chunk
        elif chunk_type == b"BIN\x00":
            bin_chunk = chunk
    if json_chunk is None:
        raise ValueError(f"GLB JSON chunk missing: {path}")
    text = json_chunk.decode("utf-8").rstrip("\x00").rstrip()
    return json.loads(text), bin_chunk


def accessor_bytes(
    gltf: dict[str, Any],
    bin_chunk: bytes,
    accessor_index: int,
) -> bytes:
    accessor = gltf["accessors"][accessor_index]
    if "sparse" in accessor:
        raise ValueError(f"sparse accessor unsupported: {accessor_index}")
    view_index = accessor.get("bufferView")
    if view_index is None:
        return b""
    view = gltf["bufferViews"][view_index]
    if int(view.get("buffer", 0)) != 0:
        raise ValueError(f"external buffers are unsupported: accessor {accessor_index}")

    component_size = COMPONENT_SIZE.get(accessor.get("componentType"))
    component_count = TYPE_COMPONENTS.get(accessor.get("type"))
    if component_size is None or component_count is None:
        raise ValueError(f"unsupported accessor layout: {accessor_index}")
    element_size = component_size * component_count
    count = int(accessor["count"])
    start = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    stride = int(view.get("byteStride", element_size))
    if stride == element_size:
        return bin_chunk[start: start + element_size * count]

    out = bytearray()
    for i in range(count):
        element_start = start + stride * i
        out.extend(bin_chunk[element_start: element_start + element_size])
    return bytes(out)


def read_accessor_array(
    gltf: dict[str, Any],
    bin_chunk: bytes,
    accessor_index: int,
    expected_type: str | None = None,
) -> np.ndarray:
    accessor = gltf["accessors"][accessor_index]
    if expected_type is not None and accessor.get("type") != expected_type:
        raise ValueError(f"accessor {accessor_index} must be {expected_type}")
    component_type = accessor.get("componentType")
    dtype = COMPONENT_DTYPE.get(component_type)
    component_count = TYPE_COMPONENTS.get(accessor.get("type"))
    if dtype is None or component_count is None:
        raise ValueError(f"unsupported accessor type: {accessor_index}")
    payload = accessor_bytes(gltf, bin_chunk, accessor_index)
    count = int(accessor["count"])
    arr = np.frombuffer(payload, dtype=dtype, count=count * component_count).copy()
    arr = arr.reshape((count, component_count))
    if accessor.get("normalized", False):
        arr = normalize_accessor_array(arr, component_type)
    return arr


def normalize_accessor_array(arr: np.ndarray, component_type: int) -> np.ndarray:
    if component_type == 5120:
        return np.maximum(arr.astype(np.float32) / 127.0, -1.0)
    if component_type == 5121:
        return arr.astype(np.float32) / 255.0
    if component_type == 5122:
        return np.maximum(arr.astype(np.float32) / 32767.0, -1.0)
    if component_type == 5123:
        return arr.astype(np.float32) / 65535.0
    if component_type == 5125:
        return arr.astype(np.float32) / 4294967295.0
    return arr.astype(np.float32)


def translation_matrix(values: list[float]) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[:3, 3] = np.array(values[:3], dtype=np.float32)
    return m


def scale_matrix(values: list[float]) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = float(values[0])
    m[1, 1] = float(values[1])
    m[2, 2] = float(values[2])
    return m


def quaternion_matrix(values: list[float]) -> np.ndarray:
    x, y, z, w = [float(v) for v in values[:4]]
    n = x * x + y * y + z * z + w * w
    if n < 1e-8:
        return np.eye(4, dtype=np.float32)
    s = 2.0 / n
    xx, yy, zz = x * x * s, y * y * s, z * z * s
    xy, xz, yz = x * y * s, x * z * s, y * z * s
    wx, wy, wz = w * x * s, w * y * s, w * z * s
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = 1.0 - (yy + zz)
    m[0, 1] = xy - wz
    m[0, 2] = xz + wy
    m[1, 0] = xy + wz
    m[1, 1] = 1.0 - (xx + zz)
    m[1, 2] = yz - wx
    m[2, 0] = xz - wy
    m[2, 1] = yz + wx
    m[2, 2] = 1.0 - (xx + yy)
    return m


def node_local_matrix(node: dict[str, Any]) -> np.ndarray:
    if isinstance(node.get("matrix"), list) and len(node["matrix"]) == 16:
        return np.asarray(node["matrix"], dtype=np.float32).reshape((4, 4), order="F")
    m = np.eye(4, dtype=np.float32)
    if isinstance(node.get("translation"), list):
        m = m @ translation_matrix(node["translation"])
    if isinstance(node.get("rotation"), list):
        m = m @ quaternion_matrix(node["rotation"])
    if isinstance(node.get("scale"), list):
        m = m @ scale_matrix(node["scale"])
    return m


def node_world_matrices(gltf: dict[str, Any]) -> dict[int, np.ndarray]:
    nodes = gltf.get("nodes", [])
    child_indices = {
        int(child)
        for node in nodes
        if isinstance(node, dict)
        for child in node.get("children", [])
        if isinstance(child, int)
    }
    scene_index = int(gltf.get("scene", 0)) if isinstance(gltf.get("scene", 0), int) else 0
    scenes = gltf.get("scenes", [])
    roots: list[int] = []
    if scenes and 0 <= scene_index < len(scenes):
        roots = [
            int(idx)
            for idx in scenes[scene_index].get("nodes", [])
            if isinstance(idx, int)
        ]
    if not roots:
        roots = [idx for idx in range(len(nodes)) if idx not in child_indices]

    worlds: dict[int, np.ndarray] = {}

    def visit(node_index: int, parent: np.ndarray) -> None:
        node = nodes[node_index]
        local = node_local_matrix(node)
        world = parent @ local
        worlds[node_index] = world
        for child in node.get("children", []):
            if isinstance(child, int):
                visit(child, world)

    for root in roots:
        visit(root, np.eye(4, dtype=np.float32))
    for idx in range(len(nodes)):
        worlds.setdefault(idx, node_local_matrix(nodes[idx]))
    return worlds


def primitive_refs(gltf: dict[str, Any]) -> list[PrimitiveRef]:
    refs: list[PrimitiveRef] = []
    meshes = gltf.get("meshes", [])
    nodes = gltf.get("nodes", [])
    worlds = node_world_matrices(gltf)
    mesh_nodes: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    for node_index, node in enumerate(nodes):
        mesh_index = node.get("mesh")
        if isinstance(mesh_index, int):
            mesh_nodes.setdefault(mesh_index, []).append((node_index, node))

    for mesh_index, mesh in enumerate(meshes):
        node_candidates = mesh_nodes.get(mesh_index, [(None, {})])
        for node_index, node in node_candidates:
            world = (
                worlds.get(node_index, np.eye(4, dtype=np.float32))
                if node_index is not None
                else np.eye(4, dtype=np.float32)
            )
            for primitive_index, primitive in enumerate(mesh.get("primitives", [])):
                refs.append(
                    PrimitiveRef(
                        node_index=node_index,
                        node_name=node.get("name"),
                        mesh_index=mesh_index,
                        mesh_name=mesh.get("name"),
                        primitive_index=primitive_index,
                        primitive=primitive,
                        world_matrix=world,
                    )
                )
    return refs


def read_indices(
    gltf: dict[str, Any],
    bin_chunk: bytes,
    primitive: dict[str, Any],
    vertex_count: int,
) -> np.ndarray:
    if isinstance(primitive.get("indices"), int):
        raw = read_accessor_array(gltf, bin_chunk, primitive["indices"], "SCALAR")
        return raw.reshape(-1).astype(np.uint32)
    return np.arange(vertex_count, dtype=np.uint32)


def choose_source_primitive(gltf: dict[str, Any], bin_chunk: bytes) -> PrimitiveRef:
    candidates: list[tuple[int, PrimitiveRef]] = []
    for ref in primitive_refs(gltf):
        primitive = ref.primitive
        attributes = primitive.get("attributes", {})
        if primitive.get("mode", 4) != 4:
            continue
        if not isinstance(attributes, dict):
            continue
        if not isinstance(attributes.get("POSITION"), int):
            continue
        if not isinstance(attributes.get("TEXCOORD_0"), int):
            continue
        vertex_count = int(gltf["accessors"][attributes["POSITION"]]["count"])
        index_count = (
            int(gltf["accessors"][primitive["indices"]]["count"])
            if isinstance(primitive.get("indices"), int)
            else vertex_count
        )
        candidates.append((index_count, ref))
    if not candidates:
        raise ValueError("source GLB has no triangle primitive with POSITION and TEXCOORD_0")
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def extract_base_color_texture(
    path: Path,
    gltf: dict[str, Any],
    bin_chunk: bytes,
    primitive: dict[str, Any],
) -> SourceTexture:
    material_index = primitive.get("material")
    if not isinstance(material_index, int):
        raise ValueError("source primitive has no material")
    material = gltf.get("materials", [])[material_index]
    pbr = material.get("pbrMetallicRoughness", {})
    base = pbr.get("baseColorTexture")
    if not isinstance(base, dict) or not isinstance(base.get("index"), int):
        raise ValueError("source material has no pbrMetallicRoughness.baseColorTexture")
    texture_index = int(base["index"])
    tex_coord = int(base.get("texCoord", 0))
    if tex_coord != 0:
        raise ValueError(f"source base texture uses TEXCOORD_{tex_coord}; TEXCOORD_0 is required")
    texture = gltf.get("textures", [])[texture_index]
    image_index = texture.get("source")
    if not isinstance(image_index, int):
        raise ValueError("source texture has no image source")
    image_info = gltf.get("images", [])[image_index]
    mime_type = str(image_info.get("mimeType", "image/png"))

    if isinstance(image_info.get("bufferView"), int):
        view = gltf["bufferViews"][image_info["bufferView"]]
        if int(view.get("buffer", 0)) != 0:
            raise ValueError("external image buffers are unsupported")
        start = int(view.get("byteOffset", 0))
        length = int(view.get("byteLength", 0))
        payload = bin_chunk[start: start + length]
    elif isinstance(image_info.get("uri"), str):
        uri = image_info["uri"]
        if uri.startswith("data:"):
            raise ValueError("data URI image extraction is not implemented")
        payload = (path.parent / uri).read_bytes()
    else:
        raise ValueError("source image has neither bufferView nor uri")

    image = Image.open(io.BytesIO(payload)).convert("RGB")
    return SourceTexture(
        image=image,
        bytes_payload=payload,
        mime_type=mime_type,
        material_index=material_index,
        texture_index=texture_index,
        image_index=image_index,
        tex_coord=tex_coord,
        preserved_original_bytes=mime_type.lower() in {"image/jpeg", "image/jpg"},
    )


def load_source_mesh_from_glb(path: Path) -> SourceMesh:
    gltf, bin_chunk = load_glb_chunks(path)
    ref = choose_source_primitive(gltf, bin_chunk)
    primitive = ref.primitive
    attributes = primitive.get("attributes", {})
    positions = read_accessor_array(gltf, bin_chunk, attributes["POSITION"], "VEC3").astype(np.float32)
    uvs = read_accessor_array(gltf, bin_chunk, attributes["TEXCOORD_0"], "VEC2").astype(np.float32)
    indices = read_indices(gltf, bin_chunk, primitive, len(positions))
    if len(indices) % 3 != 0:
        raise ValueError("source index accessor is not divisible by 3")
    faces = indices.reshape((-1, 3)).astype(np.uint32)

    pos_h = np.concatenate(
        [positions, np.ones((len(positions), 1), dtype=np.float32)],
        axis=1,
    )
    positions_world = (pos_h @ ref.world_matrix.T)[:, :3].astype(np.float32)
    texture = extract_base_color_texture(path, gltf, bin_chunk, primitive)
    return SourceMesh(
        path=path,
        primitive_ref=ref,
        positions=positions_world,
        faces=faces,
        uvs=uvs,
        texture=texture,
        original_vertex_count=len(positions_world),
        original_triangle_count=len(faces),
    )


def sample_texture_bilinear(texture: np.ndarray, uv: np.ndarray) -> np.ndarray:
    h, w = texture.shape[:2]
    wrapped = uv - np.floor(uv)
    x = wrapped[:, 0] * (w - 1)
    y = wrapped[:, 1] * (h - 1)
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = (x0 + 1) % w
    y1 = (y0 + 1) % h
    dx = (x - x0)[:, None]
    dy = (y - y0)[:, None]
    c00 = texture[y0, x0].astype(np.float32)
    c10 = texture[y0, x1].astype(np.float32)
    c01 = texture[y1, x0].astype(np.float32)
    c11 = texture[y1, x1].astype(np.float32)
    c0 = c00 * (1.0 - dx) + c10 * dx
    c1 = c01 * (1.0 - dx) + c11 * dx
    return np.clip(c0 * (1.0 - dy) + c1 * dy, 0, 255).astype(np.uint8)


def fill_unseen_pixels(
    image: np.ndarray,
    uv_image: np.ndarray,
    visible_mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    if bool(visible_mask.all()):
        return image, uv_image
    if not bool(visible_mask.any()):
        return image, uv_image

    try:
        from scipy import ndimage

        nearest = ndimage.distance_transform_edt(
            ~visible_mask,
            return_distances=False,
            return_indices=True,
        )
        filled_image = image[nearest[0], nearest[1]]
        filled_uv = uv_image[nearest[0], nearest[1]]
        return filled_image.astype(np.uint8), filled_uv.astype(np.float32)
    except Exception:
        filled_image = image.copy()
        filled_uv = uv_image.copy()
        for _ in range(12):
            missing = ~visible_mask
            if not bool(missing.any()):
                break
            next_image = filled_image.copy()
            next_uv = filled_uv.copy()
            next_mask = visible_mask.copy()
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                shifted_mask = np.roll(visible_mask, shift=(dy, dx), axis=(0, 1))
                take = missing & shifted_mask
                if not bool(take.any()):
                    continue
                next_image[take] = np.roll(filled_image, shift=(dy, dx), axis=(0, 1))[take]
                next_uv[take] = np.roll(filled_uv, shift=(dy, dx), axis=(0, 1))[take]
                next_mask[take] = True
            filled_image, filled_uv, visible_mask = next_image, next_uv, next_mask
        return filled_image.astype(np.uint8), filled_uv.astype(np.float32)


def rasterize_source_texture(
    source: SourceMesh,
    out_size: int,
    front_axis: str,
) -> RasterResult:
    camera = make_projection_camera(source.positions, out_size, out_size, front_axis)
    screen_xy, depth, _cam = project_points(source.positions, camera)
    texture = np.asarray(source.texture.image.convert("RGB"))
    image = np.zeros((out_size, out_size, 3), dtype=np.uint8)
    uv_image = np.zeros((out_size, out_size, 2), dtype=np.float32)
    visible = np.zeros((out_size, out_size), dtype=bool)
    zbuf = np.full((out_size, out_size), np.inf, dtype=np.float32)

    rasterized = 0
    skipped = 0
    for face in source.faces:
        i0, i1, i2 = [int(v) for v in face]
        if min(depth[i0], depth[i1], depth[i2]) <= 1e-6:
            skipped += 1
            continue

        p0, p1, p2 = screen_xy[i0], screen_xy[i1], screen_xy[i2]
        min_x = max(int(math.floor(min(p0[0], p1[0], p2[0]))), 0)
        max_x = min(int(math.ceil(max(p0[0], p1[0], p2[0]))), out_size - 1)
        min_y = max(int(math.floor(min(p0[1], p1[1], p2[1]))), 0)
        max_y = min(int(math.ceil(max(p0[1], p1[1], p2[1]))), out_size - 1)
        if min_x > max_x or min_y > max_y:
            skipped += 1
            continue

        den = (
            (p1[1] - p2[1]) * (p0[0] - p2[0])
            + (p2[0] - p1[0]) * (p0[1] - p2[1])
        )
        if abs(float(den)) < 1e-8:
            skipped += 1
            continue

        yy, xx = np.mgrid[min_y: max_y + 1, min_x: max_x + 1].astype(np.float32)
        w0 = ((p1[1] - p2[1]) * (xx - p2[0]) + (p2[0] - p1[0]) * (yy - p2[1])) / den
        w1 = ((p2[1] - p0[1]) * (xx - p2[0]) + (p0[0] - p2[0]) * (yy - p2[1])) / den
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not bool(inside.any()):
            skipped += 1
            continue

        tri_depth = w0 * depth[i0] + w1 * depth[i1] + w2 * depth[i2]
        region_z = zbuf[min_y: max_y + 1, min_x: max_x + 1]
        take = inside & (tri_depth < region_z)
        if not bool(take.any()):
            continue

        tri_uv = (
            w0[..., None] * source.uvs[i0]
            + w1[..., None] * source.uvs[i1]
            + w2[..., None] * source.uvs[i2]
        ).astype(np.float32)
        sampled = sample_texture_bilinear(texture, tri_uv[take])

        region_img = image[min_y: max_y + 1, min_x: max_x + 1]
        region_uv = uv_image[min_y: max_y + 1, min_x: max_x + 1]
        region_visible = visible[min_y: max_y + 1, min_x: max_x + 1]
        region_img[take] = sampled
        region_uv[take] = tri_uv[take]
        region_visible[take] = True
        region_z[take] = tri_depth[take]
        rasterized += 1

    filled_image, filled_uv = fill_unseen_pixels(image, uv_image, visible)
    return RasterResult(
        image=filled_image,
        uv_image=filled_uv,
        visible_mask=visible,
        screen_xy=screen_xy,
        depth=depth,
        camera=camera,
        rasterized_triangle_count=rasterized,
        skipped_triangle_count=skipped,
    )


def bilinear_sample_float(image: np.ndarray, xy: np.ndarray) -> np.ndarray:
    h, w = image.shape[:2]
    x = np.clip(xy[:, 0], 0, w - 1)
    y = np.clip(xy[:, 1], 0, h - 1)
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    dx = (x - x0)[:, None]
    dy = (y - y0)[:, None]
    v00 = image[y0, x0]
    v10 = image[y0, x1]
    v01 = image[y1, x0]
    v11 = image[y1, x1]
    v0 = v00 * (1.0 - dx) + v10 * dx
    v1 = v01 * (1.0 - dx) + v11 * dx
    return (v0 * (1.0 - dy) + v1 * dy).astype(np.float32)


def sample_source_uvs_for_canonical(
    canonical_uvs: np.ndarray,
    uv_image: np.ndarray,
) -> np.ndarray:
    h, w = uv_image.shape[:2]
    xy = np.stack(
        [
            canonical_uvs[:, 0] * (w - 1),
            (1.0 - canonical_uvs[:, 1]) * (h - 1),
        ],
        axis=1,
    )
    return bilinear_sample_float(uv_image, xy)


def crop_raster_to_landmarks(
    raster: RasterResult,
    landmarks: np.ndarray,
    out_size: int,
) -> tuple[RasterResult, np.ndarray]:
    h, w = raster.image.shape[:2]
    px = landmarks[:, 0] * (w - 1)
    py = landmarks[:, 1] * (h - 1)
    min_x = float(np.min(px))
    max_x = float(np.max(px))
    min_y = float(np.min(py))
    max_y = float(np.max(py))
    span = max(max_x - min_x, max_y - min_y, 1.0)
    pad = span * 0.18
    size = span + pad * 2.0
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    left = cx - size * 0.5
    top = cy - size * 0.5
    right = cx + size * 0.5
    bottom = cy + size * 0.5

    image = Image.fromarray(raster.image)
    cropped_image = image.transform(
        (out_size, out_size),
        Image.Transform.EXTENT,
        (left, top, right, bottom),
        resample=Image.Resampling.BILINEAR,
    )
    uv_u = Image.fromarray(raster.uv_image[:, :, 0].astype(np.float32), mode="F").transform(
        (out_size, out_size),
        Image.Transform.EXTENT,
        (left, top, right, bottom),
        resample=Image.Resampling.BILINEAR,
    )
    uv_v = Image.fromarray(raster.uv_image[:, :, 1].astype(np.float32), mode="F").transform(
        (out_size, out_size),
        Image.Transform.EXTENT,
        (left, top, right, bottom),
        resample=Image.Resampling.BILINEAR,
    )
    visible = Image.fromarray((raster.visible_mask.astype(np.uint8) * 255)).transform(
        (out_size, out_size),
        Image.Transform.EXTENT,
        (left, top, right, bottom),
        resample=Image.Resampling.NEAREST,
    )

    scale = (out_size - 1) / max(size, 1.0)
    screen_xy = np.empty_like(raster.screen_xy, dtype=np.float32)
    screen_xy[:, 0] = (raster.screen_xy[:, 0] - left) * scale
    screen_xy[:, 1] = (raster.screen_xy[:, 1] - top) * scale
    cropped_landmarks = landmarks.copy()
    cropped_landmarks[:, 0] = ((px - left) * scale) / max(out_size - 1, 1)
    cropped_landmarks[:, 1] = ((py - top) * scale) / max(out_size - 1, 1)
    cropped_landmarks[:, :2] = np.clip(cropped_landmarks[:, :2], 0.0, 1.0)

    cropped_raster = RasterResult(
        image=np.asarray(cropped_image, dtype=np.uint8),
        uv_image=np.stack(
            [
                np.asarray(uv_u, dtype=np.float32),
                np.asarray(uv_v, dtype=np.float32),
            ],
            axis=2,
        ),
        visible_mask=np.asarray(visible, dtype=np.uint8) > 127,
        screen_xy=screen_xy,
        depth=raster.depth,
        camera=replace(raster.camera, width=out_size, height=out_size),
        rasterized_triangle_count=raster.rasterized_triangle_count,
        skipped_triangle_count=raster.skipped_triangle_count,
    )
    return cropped_raster, cropped_landmarks.astype(np.float32)


def source_positions_to_canonical_space(
    source_positions: np.ndarray,
    raster: RasterResult,
) -> np.ndarray:
    source_count = len(source_positions)
    screen_xy = raster.screen_xy
    out_size = raster.camera.width
    norm_x = screen_xy[:, 0] / max(out_size - 1, 1)
    norm_y = screen_xy[:, 1] / max(out_size - 1, 1)
    x = (norm_x * 2.0 - 1.0) * RUNTIME_COORD_SCALE_X
    y = (1.0 - norm_y * 2.0) * RUNTIME_COORD_SCALE_Y
    depth = raster.depth
    finite = np.isfinite(depth)
    if bool(finite.any()):
        median = float(np.median(depth[finite]))
        span = float(np.percentile(depth[finite], 95) - np.percentile(depth[finite], 5))
        if span < 1e-6:
            span = 1.0
        z = (median - depth) / span * RUNTIME_COORD_SCALE_Z
    else:
        z = np.zeros(source_count, dtype=np.float32)
    return np.stack([x, y, z], axis=1).astype(np.float32)


def canonical_uvs_to_runtime_space(canonical_uvs: np.ndarray) -> np.ndarray:
    x = (canonical_uvs[:, 0] * 2.0 - 1.0) * RUNTIME_COORD_SCALE_X
    y = (canonical_uvs[:, 1] * 2.0 - 1.0) * RUNTIME_COORD_SCALE_Y
    z = np.zeros(len(canonical_uvs), dtype=np.float32)
    return np.stack([x, y, z], axis=1).astype(np.float32)


def barycentric_2d(point: np.ndarray, tri: np.ndarray) -> np.ndarray:
    p0, p1, p2 = tri
    den = (
        (p1[1] - p2[1]) * (p0[0] - p2[0])
        + (p2[0] - p1[0]) * (p0[1] - p2[1])
    )
    if abs(float(den)) < 1e-10:
        return np.array([1.0, 0.0, 0.0], dtype=np.float32)
    w0 = ((p1[1] - p2[1]) * (point[0] - p2[0]) + (p2[0] - p1[0]) * (point[1] - p2[1])) / den
    w1 = ((p2[1] - p0[1]) * (point[0] - p2[0]) + (p0[0] - p2[0]) * (point[1] - p2[1])) / den
    w2 = 1.0 - w0 - w1
    weights = np.array([w0, w1, w2], dtype=np.float32)
    total = float(weights.sum())
    if abs(total) < 1e-8:
        return np.array([1.0, 0.0, 0.0], dtype=np.float32)
    return weights / total


def point_segment_distance_2d(point: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    denom = float(np.dot(ab, ab))
    if denom <= 1e-12:
        return float(np.linalg.norm(point - a))
    t = float(np.clip(np.dot(point - a, ab) / denom, 0.0, 1.0))
    closest = a + ab * t
    return float(np.linalg.norm(point - closest))


def point_triangle_distance_2d(point: np.ndarray, tri: np.ndarray, bary: np.ndarray) -> float:
    if np.all(bary >= -1e-5):
        return 0.0
    return min(
        point_segment_distance_2d(point, tri[0], tri[1]),
        point_segment_distance_2d(point, tri[1], tri[2]),
        point_segment_distance_2d(point, tri[2], tri[0]),
    )


def closest_segment_barycentric_2d(
    point: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    ia: int,
    ib: int,
) -> tuple[float, np.ndarray]:
    ab = b - a
    denom = float(np.dot(ab, ab))
    if denom <= 1e-12:
        weights = np.zeros(3, dtype=np.float32)
        weights[ia] = 1.0
        return float(np.linalg.norm(point - a)), weights
    t = float(np.clip(np.dot(point - a, ab) / denom, 0.0, 1.0))
    closest = a + ab * t
    weights = np.zeros(3, dtype=np.float32)
    weights[ia] = 1.0 - t
    weights[ib] = t
    return float(np.linalg.norm(point - closest)), weights


def closest_triangle_barycentric_2d(point: np.ndarray, tri: np.ndarray, bary: np.ndarray) -> tuple[float, np.ndarray]:
    if np.all(bary >= -1e-5):
        clipped = np.clip(bary, 0.0, 1.0).astype(np.float32)
        total = float(clipped.sum())
        return 0.0, clipped / total if total > 1e-8 else np.array([1.0, 0.0, 0.0], dtype=np.float32)

    candidates = (
        closest_segment_barycentric_2d(point, tri[0], tri[1], 0, 1),
        closest_segment_barycentric_2d(point, tri[1], tri[2], 1, 2),
        closest_segment_barycentric_2d(point, tri[2], tri[0], 2, 0),
    )
    return min(candidates, key=lambda item: item[0])


def round_json_floats(values: np.ndarray, digits: int = 9) -> list[float]:
    return [round(float(value), digits) for value in values]


def source_surface_sample_from_uv(
    source: SourceMesh,
    uv_triangles: np.ndarray,
    target_uv: np.ndarray,
    landmark_index: int,
) -> dict[str, Any]:
    best_triangle = -1
    best_distance = float("inf")
    best_margin = -float("inf")
    best_bary = np.array([1.0, 0.0, 0.0], dtype=np.float32)

    for triangle_index, tri_uv in enumerate(uv_triangles):
        bary = barycentric_2d(target_uv, tri_uv)
        if not bool(np.isfinite(bary).all()):
            continue
        distance, surface_bary = closest_triangle_barycentric_2d(target_uv, tri_uv, bary)
        margin = float(np.min(bary))
        if distance < best_distance - 1e-10 or (
            abs(distance - best_distance) <= 1e-10 and margin > best_margin
        ):
            best_triangle = triangle_index
            best_distance = distance
            best_margin = margin
            best_bary = surface_bary

    if best_triangle < 0:
        raise ValueError(f"could not map landmark {landmark_index} to a source GLB UV triangle")

    source_indices = source.faces[best_triangle]
    source_point = (source.positions[source_indices] * best_bary[:, None]).sum(axis=0)
    return {
        "landmarkIndex": int(landmark_index),
        "sourcePointLocal": round_json_floats(source_point),
        "sourcePrimitiveIndex": int(source.primitive_ref.primitive_index),
        "sourceTriangleIndex": int(best_triangle),
        "sourceIndices": [int(value) for value in source_indices],
        "barycentric": round_json_floats(best_bary),
        "sourceUv": round_json_floats(target_uv),
        "sourceUvProjectionDistance": round(float(best_distance), 9),
    }


def build_source_surface_fit_anchors(
    source: SourceMesh,
    source_uvs: np.ndarray,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if len(source_uvs) < CANONICAL_VERT_COUNT:
        raise ValueError("source UV sidecar must include the first 468 canonical landmark vertices")

    uv_triangles = source.uvs[source.faces]
    anchors: list[dict[str, Any]] = []
    max_uv_projection_distance = 0.0

    for landmark_index, weight in HYBRID_FIT_ANCHOR_SPECS:
        target_uv = source_uvs[landmark_index]
        sample = source_surface_sample_from_uv(source, uv_triangles, target_uv, landmark_index)
        max_uv_projection_distance = max(
            max_uv_projection_distance,
            float(sample["sourceUvProjectionDistance"]),
        )
        sample["weight"] = float(weight)
        anchors.append(sample)

    provenance = {
        "coordinateSource": "source_glb_face_surface",
        "sourcePointSource": "source_glb_face_surface_position_barycentric_interpolation",
        "sourceSpace": "mask_glb_root_local",
        "correspondence": (
            "mask.source_uvs.bin canonical landmark source UV -> source GLB TEXCOORD_0 "
            "triangle lookup -> POSITION barycentric interpolation"
        ),
        "surfaceGuarantee": (
            "Each sourcePointLocal is computed from mask.glb POSITION[sourceIndices] "
            "and the stored barycentric weights on sourceTriangleIndex."
        ),
        "sourceGlb": str(source.path),
        "sourceGlbSha256": sha256_file(source.path),
        "sourcePrimitiveIndex": int(source.primitive_ref.primitive_index),
        "sourceVertexCount": source.original_vertex_count,
        "sourceTriangleCount": source.original_triangle_count,
        "landmarkPolicy": (
            "stable upper-face/temple/side-contour/centerline anchors plus "
            "low-weight lower-face/jaw stabilizers; excludes lips and mouth interior from strong root fit"
        ),
        "lowerFaceLowWeightLandmarks": [
            int(landmark_index)
            for landmark_index, weight in HYBRID_FIT_ANCHOR_SPECS
            if float(weight) < 1.0
        ],
        "strongRootFitExcludedLandmarkClasses": ["lips", "mouth_interior"],
        "maxSourceUvProjectionDistance": round(float(max_uv_projection_distance), 9),
    }
    return anchors, provenance


def build_face_patch_frame(
    source: SourceMesh,
    canonical_uvs: np.ndarray,
    source_uvs: np.ndarray,
    texture_size: int | tuple[int, int] | list[int],
) -> dict[str, Any]:
    if len(canonical_uvs) < CANONICAL_VERT_COUNT:
        raise ValueError("canonical UV sidecar must include the first 468 face vertices")
    if len(source_uvs) < CANONICAL_VERT_COUNT:
        raise ValueError("source UV sidecar must include the first 468 canonical landmark vertices")

    if isinstance(texture_size, int):
        texture_size_pair = [int(texture_size), int(texture_size)]
    else:
        texture_size_pair = [int(texture_size[0]), int(texture_size[1])]

    landmark_indices = [int(value) for value in FACE_OVAL_LANDMARK_INDICES]
    contour_uvs = canonical_uvs[landmark_indices].astype(np.float32)
    uv_triangles = source.uvs[source.faces]
    contour_source_local: list[dict[str, Any]] = []
    for landmark_index in landmark_indices:
        contour_source_local.append(
            source_surface_sample_from_uv(
                source,
                uv_triangles,
                source_uvs[landmark_index],
                landmark_index,
            )
        )

    source_points = np.asarray(
        [entry["sourcePointLocal"] for entry in contour_source_local],
        dtype=np.float32,
    )
    return {
        "schemaVersion": 1,
        "source": "mediapipe_468_face_oval_from_bake_landmarks",
        "texture": "mask.face.jpg",
        "uvPath": "mask.uvs.bin",
        "textureSize": texture_size_pair,
        "boundsUv": {
            "origin": "bottom_left",
            "uMin": round(float(np.min(contour_uvs[:, 0])), 9),
            "vMin": round(float(np.min(contour_uvs[:, 1])), 9),
            "uMax": round(float(np.max(contour_uvs[:, 0])), 9),
            "vMax": round(float(np.max(contour_uvs[:, 1])), 9),
        },
        "outerContour": {
            "landmarkIndices": landmark_indices,
            "pointsUv": [round_json_floats(value) for value in contour_uvs],
            "closed": True,
        },
        "outerContourSourceLocal": contour_source_local,
        "sourceLocalBounds": {
            "sourceSpace": "mask_glb_root_local",
            "from": "outerContourSourceLocal",
            "min": round_json_floats(source_points.min(axis=0)),
            "max": round_json_floats(source_points.max(axis=0)),
        },
    }


def build_hybrid_canonical_root_fit_metadata() -> dict[str, Any]:
    return dict(HYBRID_CANONICAL_ROOT_FIT_METADATA)


def uses_red_hair_face_patch_only_contract(output: Path) -> bool:
    return output.parent.name == "red_hair"


def build_face_patch_only_hybrid_metadata(
    canonical_count: int,
    subdivision_count: int,
    face_patch_frame: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "type": "canonical_face_patch_only",
        "facePatchRenderPolicy": "face_patch_only_glb_hidden",
        "faceDeformation": "mediapipe_468_direct_vertex_buffer",
        "runtimeLandmarks": 478,
        "baseVertexCount": CANONICAL_VERT_COUNT,
        "canonicalTotalVertexCount": canonical_count,
        "subdivisionVertexCount": subdivision_count,
        "irisLandmarksUsedForGeometry": False,
        "facePatchFrame": face_patch_frame,
        "files": {
            "faceTexture": "mask.face.jpg",
            "indices": "mask.indices.bin",
            "uvs": "mask.uvs.bin",
            "parentMap": "mask.parent_map.bin",
        },
    }


def build_triangle_frame(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    x_axis = b - a
    x_len = np.linalg.norm(x_axis)
    if x_len <= 1e-8:
        x_axis = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    else:
        x_axis = x_axis / x_len
    normal = np.cross(b - a, c - a)
    n_len = np.linalg.norm(normal)
    if n_len <= 1e-8:
        normal = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    else:
        normal = normal / n_len
    y_axis = np.cross(normal, x_axis)
    y_len = np.linalg.norm(y_axis)
    if y_len <= 1e-8:
        y_axis = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    else:
        y_axis = y_axis / y_len
    return np.stack([x_axis, y_axis, normal], axis=1).astype(np.float32)


def nearest_canonical_triangles(
    points: np.ndarray,
    canonical_vertices: np.ndarray,
    base_faces: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    tri_xy = canonical_vertices[base_faces, :2]
    centroids = tri_xy.mean(axis=1)
    tri_indices = np.zeros(len(points), dtype=np.uint32)
    barycentric = np.zeros((len(points), 3), dtype=np.float32)
    distances = np.zeros(len(points), dtype=np.float32)
    inside = np.zeros(len(points), dtype=bool)

    try:
        from scipy.spatial import cKDTree

        tree = cKDTree(centroids)
        k = min(12, len(centroids))
        _d, candidates = tree.query(points[:, :2], k=k)
        if k == 1:
            candidates = candidates[:, None]
    except Exception:
        sq = ((points[:, None, :2] - centroids[None, :, :]) ** 2).sum(axis=2)
        candidates = np.argsort(sq, axis=1)[:, : min(12, len(centroids))]

    for i, point in enumerate(points[:, :2]):
        best_tri = int(candidates[i, 0])
        best_bary = barycentric_2d(point, tri_xy[best_tri])
        best_dist = point_triangle_distance_2d(point, tri_xy[best_tri], best_bary)
        for candidate in candidates[i]:
            ci = int(candidate)
            bary = barycentric_2d(point, tri_xy[ci])
            dist = point_triangle_distance_2d(point, tri_xy[ci], bary)
            if dist < best_dist:
                best_tri = ci
                best_bary = bary
                best_dist = dist
                if best_dist <= 1e-8 and np.all(best_bary >= -1e-5):
                    break
        tri_indices[i] = best_tri
        barycentric[i] = best_bary
        distances[i] = best_dist
        inside[i] = bool(best_dist <= 1e-7 and np.all(best_bary >= -1e-5))
    return base_faces[tri_indices].astype(np.uint32), barycentric, distances, inside


def edge_boundary_vertices(faces: np.ndarray) -> set[int]:
    edge_counts: dict[tuple[int, int], int] = {}
    for f in faces:
        a, b, c = [int(v) for v in f]
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            edge_counts[key] = edge_counts.get(key, 0) + 1
    vertices: set[int] = set()
    for (a, b), count in edge_counts.items():
        if count == 1:
            vertices.add(a)
            vertices.add(b)
    return vertices


def compute_extra_sidecars(
    source: SourceMesh,
    canonical_vertices: np.ndarray,
    canonical_uvs: np.ndarray,
    base_faces: np.ndarray,
    raster: RasterResult,
    max_bridge_vertices: int,
) -> dict[str, Any]:
    projected_positions = source_positions_to_canonical_space(source.positions, raster)
    runtime_canonical_vertices = canonical_uvs_to_runtime_space(canonical_uvs)
    face_triangles_all, bary_all, distances_all, inside_all = nearest_canonical_triangles(
        projected_positions,
        runtime_canonical_vertices[:CANONICAL_VERT_COUNT],
        base_faces,
    )
    face_centroids = projected_positions[source.faces].mean(axis=1)
    _centroid_triangles, _centroid_bary, _centroid_distances, centroid_inside = nearest_canonical_triangles(
        face_centroids,
        runtime_canonical_vertices[:CANONICAL_VERT_COUNT],
        base_faces,
    )

    # Source vertex slots remain 1:1 with the package GLB so runtime buffers and
    # validators can derive counts directly from mask.glb. Triangles that invade
    # the face patch or sit far outside the face halo are kept as slots but
    # degenerated so they cannot draw duplicate faces or long body shards.
    face_inside_counts = np.count_nonzero(inside_all[source.faces], axis=1)
    any_vertices_inside = face_inside_counts >= 1
    all_vertices_inside = face_inside_counts == 3
    majority_vertices_inside = face_inside_counts >= 2
    face_attach_threshold = RUNTIME_COORD_SCALE_X * 0.036
    blended_threshold = RUNTIME_COORD_SCALE_X * 0.120
    face_xy = runtime_canonical_vertices[:CANONICAL_VERT_COUNT, :2]
    face_diag = float(np.linalg.norm(np.ptp(face_xy, axis=0)))
    outer_keep_distance = max(face_diag * 0.16, face_attach_threshold * 4.0)
    triangle_max_distance = np.max(distances_all[source.faces], axis=1)
    far_from_face = triangle_max_distance > outer_keep_distance
    degenerate_mask = any_vertices_inside | centroid_inside | far_from_face
    keep_triangle_mask = ~degenerate_mask
    kept_faces_source = source.faces[keep_triangle_mask]
    if len(kept_faces_source) == 0:
        raise RuntimeError("extra classification removed every source triangle")

    source_to_extra = np.arange(source.original_vertex_count, dtype=np.int64)
    extra_positions = projected_positions
    extra_uvs = source.uvs.astype(np.float32)
    extra_face_triangles = face_triangles_all.astype(np.uint32)
    extra_bary = bary_all.astype(np.float32)
    distances = distances_all

    modes = np.full(source.original_vertex_count, MODE_RIGID_GROUP, dtype=np.uint8)
    follow = np.zeros(source.original_vertex_count, dtype=np.float32)

    face_mask = distances <= face_attach_threshold
    blend_mask = (distances > face_attach_threshold) & (distances <= blended_threshold)
    modes[face_mask] = MODE_FACE_ATTACHED
    follow[face_mask] = 1.0
    modes[blend_mask] = MODE_BLENDED
    follow[blend_mask] = np.clip(
        1.0 - (distances[blend_mask] - face_attach_threshold) / (blended_threshold - face_attach_threshold),
        0.0,
        1.0,
    ).astype(np.float32)

    rest_offsets = np.zeros_like(extra_positions, dtype=np.float32)
    for i, tri_indices in enumerate(extra_face_triangles):
        tri = runtime_canonical_vertices[tri_indices]
        surface = (
            tri[0] * extra_bary[i, 0]
            + tri[1] * extra_bary[i, 1]
            + tri[2] * extra_bary[i, 2]
        )
        frame = build_triangle_frame(tri[0], tri[1], tri[2])
        rest_offsets[i] = frame.T @ (extra_positions[i] - surface)

    canonical_count = len(canonical_vertices)
    source_triangles = (source_to_extra[source.faces].astype(np.int64) + canonical_count).astype(np.uint32)
    if bool(np.any(degenerate_mask)):
        source_triangles[degenerate_mask, 1] = source_triangles[degenerate_mask, 0]
        source_triangles[degenerate_mask, 2] = source_triangles[degenerate_mask, 0]

    kept_boundary_source_vertices = edge_boundary_vertices(kept_faces_source)
    bridge_candidates: list[int] = []
    if max_bridge_vertices > 0:
        for source_index in sorted(kept_boundary_source_vertices):
            extra_index = int(source_to_extra[source_index])
            if extra_index < 0:
                continue
            if modes[extra_index] == MODE_FACE_ATTACHED or (
                modes[extra_index] == MODE_BLENDED and follow[extra_index] >= 0.75
            ):
                bridge_candidates.append(source_index)
        if len(bridge_candidates) > max_bridge_vertices:
            bridge_candidates = bridge_candidates[:max_bridge_vertices]

    bridge_triangles: list[list[int]] = []
    for source_index in bridge_candidates:
        extra_index = int(source_to_extra[source_index])
        tri = extra_face_triangles[extra_index]
        bary = extra_bary[extra_index]
        top2 = np.argsort(bary)[-2:]
        a = int(tri[top2[0]])
        b = int(tri[top2[1]])
        e = canonical_count + extra_index
        if a != b and a != e and b != e:
            bridge_triangles.append([e, a, b])
    bridge_arr = (
        np.asarray(bridge_triangles, dtype=np.uint32)
        if bridge_triangles
        else np.zeros((0, 3), dtype=np.uint32)
    )
    extra_indices = (
        np.vstack([source_triangles, bridge_arr]).astype(np.uint32)
        if len(bridge_arr)
        else source_triangles
    )

    mode_counts = {
        "FACE_ATTACHED": int(np.count_nonzero(modes == MODE_FACE_ATTACHED)),
        "RIGID_GROUP": int(np.count_nonzero(modes == MODE_RIGID_GROUP)),
        "BLENDED": int(np.count_nonzero(modes == MODE_BLENDED)),
    }
    group_ids = np.zeros(source.original_vertex_count, dtype=np.uint32)

    return {
        "usedSourceVertices": np.arange(source.original_vertex_count, dtype=np.uint32),
        "extraRestPositions": extra_positions.astype(np.float32),
        "extraUvs": extra_uvs.astype(np.float32),
        "extraModes": modes,
        "extraFaceTriangles": extra_face_triangles.astype(np.uint32),
        "extraBarycentric": extra_bary.astype(np.float32),
        "extraRestOffsets": rest_offsets.astype(np.float32),
        "extraFollowWeights": follow.astype(np.float32),
        "extraGroupIds": group_ids,
        "extraIndices": extra_indices.astype(np.uint32),
        "keptSourceTriangles": source.faces.astype(np.uint32),
        "outsideSourceTriangles": kept_faces_source.astype(np.uint32),
        "bridgeTriangleCount": int(len(bridge_arr)),
        "bridgeQualifiedVertexCount": int(len(bridge_candidates)),
        "modeCounts": mode_counts,
        "degeneratedInteriorTriangleCount": int(np.count_nonzero(degenerate_mask)),
        "allVerticesInsideTriangleCount": int(np.count_nonzero(all_vertices_inside)),
        "anyVerticesInsideTriangleCount": int(np.count_nonzero(any_vertices_inside)),
        "majorityVerticesInsideTriangleCount": int(np.count_nonzero(majority_vertices_inside)),
        "centroidInsideTriangleCount": int(np.count_nonzero(centroid_inside)),
        "farFromFaceTriangleCount": int(np.count_nonzero(far_from_face)),
        "outerKeepDistance": float(outer_keep_distance),
        "removedTriangleCount": 0,
        "removedVertexCount": 0,
    }


def write_array(path: Path, array: np.ndarray, dtype: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.asarray(array, dtype=np.dtype(dtype)).tofile(str(path))


def save_source_texture(source: SourceMesh, path: Path) -> dict[str, Any]:
    texture = source.texture
    if texture.preserved_original_bytes:
        path.write_bytes(texture.bytes_payload)
    else:
        texture.image.save(path, quality=95)
    return {
        "materialIndex": texture.material_index,
        "textureIndex": texture.texture_index,
        "imageIndex": texture.image_index,
        "mimeType": texture.mime_type,
        "sourceTexCoord": texture.tex_coord,
        "originalBytes": len(texture.bytes_payload),
        "file": path.name,
        "outputMimeType": "image/jpeg",
        "outputBytes": path.stat().st_size,
        "originalSize": [texture.image.width, texture.image.height],
        "preservedOriginalBytes": texture.preserved_original_bytes,
    }


def maybe_export_canonical_glb(mesh: Any, output: Path, source_input: Path, mode: str) -> bool:
    if mode == "canonical_with_attached_extras":
        try:
            if output.resolve() == source_input.resolve():
                print(f"[skip] Not overwriting immutable source GLB: {output}")
                return False
        except OSError:
            pass
    print(f"[4/7] Exporting canonical GLB: {output}")
    mesh.export(str(output))
    return True


def write_core_sidecars(
    mesh: Any,
    parents: np.ndarray,
    face_image: np.ndarray,
    output: Path,
) -> dict[str, Path]:
    source_face_path = output.with_suffix(".face.jpg")
    indices_path = output.with_suffix(".indices.bin")
    uvs_path = output.with_suffix(".uvs.bin")
    parent_map_path = output.with_suffix(".parent_map.bin")

    print(f"[5/7] Exporting face texture: {source_face_path}")
    Image.fromarray(face_image).save(source_face_path, quality=92)

    print("[6/7] Exporting canonical runtime sidecars")
    faces_u32 = mesh.faces.astype("<u4", copy=False)
    faces_u32.tofile(str(indices_path))
    uvs_f32 = mesh.visual.uv.astype("<f4", copy=False)
    uvs_f32.tofile(str(uvs_path))
    parent_map_u32 = parents.astype("<u4", copy=False)
    parent_map_u32.tofile(str(parent_map_path))

    print(f"      {indices_path} ({faces_u32.size} uint32 = {len(mesh.faces)} triangles)")
    print(f"      {uvs_path} ({uvs_f32.size} float32 = {len(mesh.visual.uv)} verts x 2)")
    print(f"[7/7] Parent map: {parent_map_path} ({parent_map_u32.size} uint32)")
    return {
        "face": source_face_path,
        "indices": indices_path,
        "uvs": uvs_path,
        "parentMap": parent_map_path,
    }


def write_extra_sidecars(
    output: Path,
    source: SourceMesh,
    mesh: Any,
    parents: np.ndarray,
    raster: RasterResult,
    source_texture_meta: dict[str, Any],
    source_uvs: np.ndarray,
    extra: dict[str, Any],
    front_axis: str,
    render_size: int,
    max_bridge_vertices: int,
) -> None:
    out_dir = output.parent
    source_uvs_path = output.with_suffix(".source_uvs.bin")
    source_texture_path = output.with_suffix(".source_texture.jpg")
    meta_path = output.with_suffix(".extra_meta.json")

    write_array(source_uvs_path, source_uvs, "<f4")
    write_array(output.with_suffix(".extra_rest_positions.bin"), extra["extraRestPositions"], "<f4")
    write_array(output.with_suffix(".extra_uvs.bin"), extra["extraUvs"], "<f4")
    write_array(output.with_suffix(".extra_modes.bin"), extra["extraModes"], "u1")
    write_array(output.with_suffix(".extra_face_triangles.bin"), extra["extraFaceTriangles"], "<u4")
    write_array(output.with_suffix(".extra_barycentric.bin"), extra["extraBarycentric"], "<f4")
    write_array(output.with_suffix(".extra_rest_offsets.bin"), extra["extraRestOffsets"], "<f4")
    write_array(output.with_suffix(".extra_follow_weights.bin"), extra["extraFollowWeights"], "<f4")
    write_array(output.with_suffix(".extra_group_ids.bin"), extra["extraGroupIds"], "<u4")
    write_array(output.with_suffix(".extra_indices.bin"), extra["extraIndices"], "<u4")

    canonical_count = len(mesh.vertices)
    extra_count = len(extra["extraRestPositions"])
    source_triangle_count = len(extra["keptSourceTriangles"])
    bridge_count = int(extra["bridgeTriangleCount"])
    face_path = output.with_suffix(".face.jpg")
    source_glb_sha256 = sha256_file(source.path)

    meta = {
        "schemaVersion": 2,
        "mode": "canonical_with_attached_extras",
        "sourceGlb": str(source.path),
        "sourceGlbSha256": source_glb_sha256,
        "sourceProvenance": {
            "policy": "source_glb_is_active_package_mask_glb",
            "inputPackageMaskGlb": str(source.path),
            "inputPackageMaskGlbSha256": source_glb_sha256,
            "packageMaskGlb": str(source.path),
            "packageMaskGlbSha256": source_glb_sha256,
            "derivedFrom": str(source.path),
            "derivedFromSha256": source_glb_sha256,
            "derivedSourceGlb": str(source.path),
            "derivedSourceGlbSha256": source_glb_sha256,
        },
        "baseVertexRange": [0, CANONICAL_VERT_COUNT - 1],
        "subdivisionVertexRange": [CANONICAL_VERT_COUNT, canonical_count - 1],
        "extraVertexRange": [canonical_count, canonical_count + extra_count - 1],
        "canonicalTotalVertexCount": canonical_count,
        "subdivisionVertexCount": int(len(parents)),
        "extraVertexCount": extra_count,
        "combinedVertexCount": canonical_count + extra_count,
        "extraTriangleCount": source_triangle_count,
        "bridgeTriangleCount": bridge_count,
        "bridgeQualifiedVertexCount": int(extra["bridgeQualifiedVertexCount"]),
        "extraIndexTriangleCount": int(len(extra["extraIndices"])),
        "renderCanonicalSurface": True,
        "sourceGeometryPreservation": {
            "policy": "preserve_source_vertex_and_triangle_slots",
            "reason": "Source GLB vertex and triangle slots are retained so sidecar counts stay derivable from mask.glb.",
            "originalVertexCount": source.original_vertex_count,
            "originalTriangleCount": source.original_triangle_count,
            "keptVertexCount": extra_count,
            "keptTriangleCount": source_triangle_count,
            "removedVertexCount": int(extra["removedVertexCount"]),
            "removedTriangleCount": int(extra["removedTriangleCount"]),
        },
        "renderCullPolicy": {
            "policy": "degenerate_triangles_inside_face_or_outside_face_halo",
            "reason": "The dynamic canonical face overlay owns the face area; source triangles with any vertex inside or a centroid inside that patch are degenerated, and far source triangles outside the face halo are also degenerated to avoid body or decoration shards.",
            "degeneratedInteriorTriangleCount": int(extra["degeneratedInteriorTriangleCount"]),
            "anyVerticesInsideTriangleCount": int(extra["anyVerticesInsideTriangleCount"]),
            "allVerticesInsideTriangleCount": int(extra["allVerticesInsideTriangleCount"]),
            "majorityVerticesInsideTriangleCount": int(extra["majorityVerticesInsideTriangleCount"]),
            "centroidInsideTriangleCount": int(extra["centroidInsideTriangleCount"]),
            "farFromFaceTriangleCount": int(extra["farFromFaceTriangleCount"]),
            "outerKeepDistance": float(extra["outerKeepDistance"]),
            "outsideRenderableTriangleCount": int(len(extra["outsideSourceTriangles"])),
        },
        "bridgePolicy": {
            "policy": "disabled_by_default_unless_max_bridge_vertices_is_positive",
            "reason": "Generated bridge triangles are not authored source topology and can create long shards across the face. They remain opt-in for controlled debugging only.",
            "sourceTriangleCount": source_triangle_count,
            "bridgeTriangleCount": bridge_count,
            "qualifiedVertexCount": int(extra["bridgeQualifiedVertexCount"]),
            "outputTriangleCount": int(len(extra["extraIndices"])),
            "maxBridgeVertices": int(max_bridge_vertices),
        },
        "extraTexture": {
            "texture": source_texture_path.name,
            "uvs": output.with_suffix(".extra_uvs.bin").name,
            "source": "source_glb_texcoord_0",
            "runtimeUse": "Extra material preservation requires a runtime path that samples the source texture for extra vertices.",
        },
        "modeEnum": {
            "FACE_ATTACHED": MODE_FACE_ATTACHED,
            "RIGID_GROUP": MODE_RIGID_GROUP,
            "BLENDED": MODE_BLENDED,
        },
        "modeCounts": extra["modeCounts"],
        "followWeightPolicy": {
            "FACE_ATTACHED": 1.0,
            "RIGID_GROUP": 0.0,
            "BLENDED": "linear falloff from canonical seam to rigid outer geometry",
        },
        "canonicalOverlayUv": {
            "schemaVersion": 1,
            "source": "source_base_color_texture_atlas",
            "uvs": source_uvs_path.name,
            "sourceTexture": source_texture_path.name,
            "sourceTexCoord": "TEXCOORD_0",
            "mappingPolicy": "depth-rasterized frontal source mesh UV lookup at canonical image-space vertices",
            "sourcePrimitiveIndex": source.primitive_ref.primitive_index,
            "sourceVertexCount": source.original_vertex_count,
            "sourceTriangleCount": source.original_triangle_count,
            "texture": source_texture_meta,
            "projectedFaceTexture": {
                "file": face_path.name,
                "source": "source_texture_projection",
                "sourceTextureSize": [source.texture.image.width, source.texture.image.height],
                "outputSize": [render_size, render_size],
                "rendered": True,
                "visiblePixelCount": int(np.count_nonzero(raster.visible_mask)),
                "filledPixelCount": int(raster.visible_mask.size - np.count_nonzero(raster.visible_mask)),
                "projectionPolicy": "sample_source_texture_texcoord0_not_runtime_atlas_uvs",
                "outputBytes": face_path.stat().st_size,
            },
            "uvStats": {
                "canonicalUvCount": int(len(mesh.visual.uv)),
                "baseUvCount": CANONICAL_VERT_COUNT,
                "subdivisionUvCount": int(len(mesh.visual.uv) - CANONICAL_VERT_COUNT),
                "renderSize": [render_size, render_size],
                "frontAxis": front_axis,
                "raster": {
                    "visiblePixelCount": int(np.count_nonzero(raster.visible_mask)),
                    "rasterizedTriangleCount": raster.rasterized_triangle_count,
                    "skippedTriangleCount": raster.skipped_triangle_count,
                    "camera": {
                        "frontAxis": raster.camera.front_axis,
                        "yfovDegrees": raster.camera.yfov_degrees,
                        "distance": raster.camera.distance,
                        "bboxMin": raster.camera.bbox_min.tolist(),
                        "bboxMax": raster.camera.bbox_max.tolist(),
                    },
                },
                "uvRange": {
                    "uMin": float(np.min(source_uvs[:, 0])),
                    "uMax": float(np.max(source_uvs[:, 0])),
                    "vMin": float(np.min(source_uvs[:, 1])),
                    "vMax": float(np.max(source_uvs[:, 1])),
                },
            },
        },
        "heuristicLimitations": [
            "No semantic segmentation is authored in the source GLB.",
            "The baker degenerates triangles whose vertex or centroid is inside the canonical face patch, and triangles outside the face halo, while preserving source index-slot counts.",
            "Bridge triangles are disabled by default because generated, non-authored topology can create visible shards.",
            "FACE_ATTACHED/RIGID_GROUP/BLENDED are projection-distance heuristics.",
            "The script extracts one largest textured triangle primitive; multi-material preservation remains a future runtime/material contract.",
        ],
        "files": {
            "sourceUvs": source_uvs_path.name,
            "sourceTexture": source_texture_path.name,
            "extraRestPositions": output.with_suffix(".extra_rest_positions.bin").name,
            "extraUvs": output.with_suffix(".extra_uvs.bin").name,
            "extraModes": output.with_suffix(".extra_modes.bin").name,
            "extraFaceTriangles": output.with_suffix(".extra_face_triangles.bin").name,
            "extraBarycentric": output.with_suffix(".extra_barycentric.bin").name,
            "extraRestOffsets": output.with_suffix(".extra_rest_offsets.bin").name,
            "extraFollowWeights": output.with_suffix(".extra_follow_weights.bin").name,
            "extraGroupIds": output.with_suffix(".extra_group_ids.bin").name,
            "extraIndices": output.with_suffix(".extra_indices.bin").name,
        },
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"      {source_uvs_path} ({source_uvs.size} float32 = {len(source_uvs)} verts x 2)")
    print(f"      {source_texture_path} ({source_texture_path.stat().st_size} bytes)")
    print(f"      {meta_path} ({meta_path.stat().st_size} bytes)")
    print(f"      extra verts={extra_count}, source tris={source_triangle_count}, bridge tris={bridge_count}")


def update_rig_json_if_present(
    output: Path,
    source: SourceMesh,
    mesh: Any,
    parents: np.ndarray,
    source_uvs: np.ndarray,
    extra: dict[str, Any],
    texture_size: int | tuple[int, int] | list[int],
) -> None:
    rig_path = output.with_suffix(".rig.json")
    if not rig_path.is_file():
        return
    try:
        rig = json.loads(rig_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return

    canonical_count = len(mesh.vertices)
    extra_count = len(extra["extraRestPositions"])
    source_glb_sha256 = sha256_file(source.path)
    face_patch_only = uses_red_hair_face_patch_only_contract(output)
    face_patch_frame = build_face_patch_frame(
        source,
        mesh.visual.uv.astype(np.float32),
        source_uvs,
        texture_size,
    )
    rig["profile"] = "hybrid_canonical_overlay"
    rig["morphQuality"] = "tripo_full_rigid_canonical_face_overlay_v1"
    if face_patch_only:
        rig["generatedBy"] = "scripts/bake_canonical_mask.py --mode canonical_with_attached_extras --face-patch-only"
    else:
        rig["generatedBy"] = "scripts/bake_canonical_mask.py --mode canonical_with_attached_extras --source-surface-fit-anchors"
    rig.setdefault("canonicalDirectRig", {})
    rig["canonicalDirectRig"].update(
        {
            "schemaVersion": 1,
            "type": "mediapipe_468_direct_vertex_buffer",
            "runtimeLandmarks": 478,
            "baseVertexCount": CANONICAL_VERT_COUNT,
            "directLandmarkVertexOverwrite": True,
            "directLandmarkVertexOverwriteScope": "first_468_canonical_vertices",
            "irisLandmarksUsedForGeometry": False,
            "subdivisionPolicy": "parent_map_two_parent_midpoint",
            "subdivisionVertexCount": int(len(parents)),
            "totalVertexCount": canonical_count,
            "files": {
                "faceTexture": "mask.face.jpg",
                "indices": "mask.indices.bin",
                "uvs": "mask.uvs.bin",
                "parentMap": "mask.parent_map.bin",
            },
        }
    )

    hybrid = rig.get("hybridCanonicalOuterRig")
    if face_patch_only:
        rig["facePatchFrame"] = face_patch_frame
        rig["hybridCanonicalOuterRig"] = build_face_patch_only_hybrid_metadata(
            canonical_count,
            int(len(parents)),
            face_patch_frame,
        )
        rig.pop("canonicalWithAttachedExtrasRig", None)
    elif isinstance(hybrid, dict):
        hybrid.pop("supersededBy", None)
        hybrid.pop("supersededReason", None)
        hybrid["sourceGlb"] = str(source.path)
        hybrid["sourceGlbSha256"] = source_glb_sha256
        hybrid["canonicalTotalVertexCount"] = canonical_count
        hybrid["subdivisionVertexCount"] = int(len(parents))
        hybrid["baseVertexCount"] = CANONICAL_VERT_COUNT
        hybrid["runtimeLandmarks"] = 478
        hybrid["faceDeformation"] = "mediapipe_468_direct_vertex_buffer"
        hybrid["facePatchRenderPolicy"] = "face_patch_only_glb_hidden"
        hybrid["fitModel"] = HYBRID_CANONICAL_FIT_MODEL
        hybrid["rootFit"] = build_hybrid_canonical_root_fit_metadata()
        fit_anchors, fit_anchor_provenance = build_source_surface_fit_anchors(source, source_uvs)
        hybrid["fitAnchorProvenance"] = fit_anchor_provenance
        hybrid["fitAnchors"] = fit_anchors
        hybrid["facePatchFrame"] = face_patch_frame
        outer_geometry = hybrid.get("outerGeometry")
        if isinstance(outer_geometry, dict):
            outer_geometry.update(
                {
                    "sourceGlb": str(source.path),
                    "sourceSha256": source_glb_sha256,
                    "outerSha256": source_glb_sha256,
                    "sourceVertexCount": source.original_vertex_count,
                    "sourceFaceCount": source.original_triangle_count,
                    "outerVertexCount": source.original_vertex_count,
                    "outerFaceCount": source.original_triangle_count,
                    "removedFaceCount": 0,
                    "cutoutApplied": False,
                }
            )

    if not face_patch_only:
        rig["canonicalWithAttachedExtrasRig"] = {
            "schemaVersion": 2,
            "type": "canonical_468_direct_with_attached_source_extras",
            "runtimeLandmarks": 478,
            "baseVertexCount": CANONICAL_VERT_COUNT,
            "canonicalTotalVertexCount": canonical_count,
            "subdivisionVertexCount": int(len(parents)),
            "extraVertexCount": extra_count,
            "combinedVertexCount": canonical_count + extra_count,
            "extraTriangleCount": int(len(extra["keptSourceTriangles"])),
            "bridgeTriangleCount": int(extra["bridgeTriangleCount"]),
            "faceDeformation": "mediapipe_468_direct_vertex_buffer",
            "extraModes": ["FACE_ATTACHED", "RIGID_GROUP", "BLENDED"],
            "texturePath": "mask.face.jpg",
            "uvPath": "mask.uvs.bin",
            "sourceGeometryPolicy": "source_slots_with_face_patch_and_face_halo_degenerate_cull",
            "sourceGlb": str(source.path),
            "sourceGlbSha256": source_glb_sha256,
            "files": {
                "faceTexture": "mask.face.jpg",
                "indices": "mask.indices.bin",
                "uvs": "mask.uvs.bin",
                "parentMap": "mask.parent_map.bin",
                "sourceUvs": "mask.source_uvs.bin",
                "sourceTexture": "mask.source_texture.jpg",
                "extraRestPositions": "mask.extra_rest_positions.bin",
                "extraUvs": "mask.extra_uvs.bin",
                "extraModes": "mask.extra_modes.bin",
                "extraFaceTriangles": "mask.extra_face_triangles.bin",
                "extraBarycentric": "mask.extra_barycentric.bin",
                "extraRestOffsets": "mask.extra_rest_offsets.bin",
                "extraFollowWeights": "mask.extra_follow_weights.bin",
                "extraGroupIds": "mask.extra_group_ids.bin",
                "extraIndices": "mask.extra_indices.bin",
                "extraMeta": "mask.extra_meta.json",
            },
        }
    rig_path.write_text(json.dumps(rig, indent=2), encoding="utf-8")
    print(f"      updated rig metadata: {rig_path}")


def update_bundle_manifest_if_present(output: Path) -> None:
    manifest_path = output.parent / "mask.bundle.json"
    if not manifest_path.is_file():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    names = [
        "canonical_unlit.filamat",
        "mask.rig.json",
        "mask.face.jpg",
        "mask.indices.bin",
        "mask.uvs.bin",
        "mask.parent_map.bin",
    ]
    if not uses_red_hair_face_patch_only_contract(output):
        names.insert(1, "mask.glb")
    files: dict[str, Any] = {}
    old_files = manifest.get("files", {}) if isinstance(manifest.get("files"), dict) else {}
    for name in names:
        path = output.parent / name
        if not path.is_file():
            continue
        spec: dict[str, Any] = {
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        old_spec = old_files.get(name)
        if isinstance(old_spec, dict) and isinstance(old_spec.get("asset"), str):
            spec["asset"] = old_spec["asset"]
        files[name] = spec
    manifest["bundleVersion"] = manifest.get("bundleVersion", 1)
    manifest["profile"] = "hybrid_canonical_overlay"
    manifest["morphQuality"] = "tripo_full_rigid_canonical_face_overlay_v1"
    manifest["files"] = files
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"      updated bundle manifest: {manifest_path}")


def bake_legacy(args: argparse.Namespace, image: np.ndarray, landmarks: np.ndarray) -> int:
    print("[3/5] Building canonical mesh (Delaunay + subdivision)")
    mesh, parents, _base_faces = build_canonical_mesh(image, landmarks)
    print(f"      {len(mesh.vertices)} verts, {len(mesh.faces)} triangles")

    maybe_export_canonical_glb(mesh, args.output, args.input, args.mode)
    write_core_sidecars(mesh, parents, image, args.output)

    print("Done.")
    print(f"  canonical asset:   {args.output}")
    print(f"  canonical sidecars: {args.output.with_suffix('.indices.bin')}, "
          f"{args.output.with_suffix('.uvs.bin')}, {args.output.with_suffix('.parent_map.bin')}")
    print(f"  face texture:      {args.output.with_suffix('.face.jpg')}")
    return 0


def bake_canonical_with_attached_extras(
    args: argparse.Namespace,
    detect_image: np.ndarray,
    landmarks: np.ndarray,
) -> int:
    if args.input.suffix.lower() not in GLB_EXTS:
        raise ValueError("canonical_with_attached_extras requires a source GLB input")

    print("[3/8] Loading source GLB geometry/texture")
    source = load_source_mesh_from_glb(args.input)
    print(
        f"      source verts={source.original_vertex_count}, "
        f"tris={source.original_triangle_count}, texture={source.texture.image.size}"
    )

    print("[4/8] Projecting source texture into canonical face texture")
    full_raster = rasterize_source_texture(source, args.face_texture_size, args.front_axis)
    raster, face_landmarks = crop_raster_to_landmarks(
        full_raster,
        landmarks,
        args.face_texture_size,
    )
    face_image = raster.image
    source_texture_path = args.output.with_suffix(".source_texture.jpg")
    source_texture_meta = save_source_texture(source, source_texture_path)
    print(
        f"      rasterized={full_raster.rasterized_triangle_count}, "
        f"faceVisiblePixels={np.count_nonzero(raster.visible_mask)}"
    )

    print("[5/8] Building canonical mesh with projected face texture")
    mesh, parents, base_faces = build_canonical_mesh(face_image, face_landmarks)
    print(f"      {len(mesh.vertices)} verts, {len(mesh.faces)} triangles")
    maybe_export_canonical_glb(mesh, args.output, args.input, args.mode)
    write_core_sidecars(mesh, parents, face_image, args.output)

    print("[6/8] Sampling source UV provenance for canonical vertices")
    canonical_uvs = mesh.visual.uv.astype(np.float32)
    source_uvs = sample_source_uvs_for_canonical(canonical_uvs, raster.uv_image)

    print("[7/8] Classifying and attaching source extras")
    extra = compute_extra_sidecars(
        source,
        mesh.vertices.astype(np.float32),
        canonical_uvs,
        base_faces,
        raster,
        max_bridge_vertices=args.max_bridge_vertices,
    )
    write_extra_sidecars(
        args.output,
        source,
        mesh,
        parents,
        raster,
        source_texture_meta,
        source_uvs,
        extra,
        args.front_axis,
        args.face_texture_size,
        args.max_bridge_vertices,
    )

    print("[8/8] Updating local rig/manifest metadata when present")
    if args.update_rig_json:
        update_rig_json_if_present(
            args.output,
            source,
            mesh,
            parents,
            source_uvs,
            extra,
            args.face_texture_size,
        )
    if args.update_bundle_manifest:
        update_bundle_manifest_if_present(args.output)

    print("Done.")
    print(f"  source GLB unchanged: {args.input} sha256={sha256_file(args.input)}")
    print(f"  canonical vertices:   {len(mesh.vertices)} (base=468, subdivision={len(parents)})")
    print(f"  extra vertices:       {len(extra['extraRestPositions'])}")
    print(f"  extra triangles:      {len(extra['keptSourceTriangles'])} + bridge {extra['bridgeTriangleCount']}")
    print(f"  projected texture:    {args.output.with_suffix('.face.jpg')}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bake GLB or frontal image into MediaPipe canonical mask sidecars",
    )
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Input GLB/GLTF or pre-rendered face image.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Output GLB path/prefix, for example mask_tryon/red_hair/mask.glb.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Output bundle directory. Resolves to <output-dir>/mask.glb.",
    )
    parser.add_argument(
        "--mode",
        choices=("legacy_canonical_only", "canonical_with_attached_extras"),
        default="legacy_canonical_only",
        help="Bake mode. Defaults to the historical canonical-only path.",
    )
    parser.add_argument(
        "--render-size",
        type=int,
        default=1024,
        help="Frontal render size used for landmark detection.",
    )
    parser.add_argument(
        "--face-texture-size",
        type=int,
        default=1024,
        help="Projected mask.face.jpg size for canonical_with_attached_extras.",
    )
    parser.add_argument(
        "--debug-render",
        action="store_true",
        help="Save the MediaPipe detection input as <output>.debug.png.",
    )
    parser.add_argument(
        "--front-axis",
        choices=("+X", "-X", "+Y", "-Y", "+Z", "-Z"),
        default="+Z",
        help="Model-local front direction. The current red_hair asset uses +X.",
    )
    parser.add_argument(
        "--landmarker-model",
        type=Path,
        default=DEFAULT_LANDMARKER_MODEL,
        help="MediaPipe Tasks FaceLandmarker model path.",
    )
    parser.add_argument(
        "--max-bridge-vertices",
        type=int,
        default=0,
        help="Maximum source boundary vertices allowed to generate opt-in bridge triangles.",
    )
    parser.add_argument(
        "--update-rig-json",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Update mask.rig.json next to --output when present.",
    )
    parser.add_argument(
        "--update-bundle-manifest",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Update mask.bundle.json next to --output when present.",
    )
    args = parser.parse_args()
    if args.output is not None and args.output_dir is not None:
        parser.error("use either --output or --output-dir, not both")
    if args.output is None and args.output_dir is None:
        parser.error("one of --output or --output-dir is required")
    if args.output is None:
        args.output = args.output_dir / "mask.glb"
    return args


def main() -> int:
    args = parse_args()
    if not args.input.is_file():
        print(f"[ERROR] input file not found: {args.input}", file=sys.stderr)
        return 2

    ext = args.input.suffix.lower()
    if ext not in GLB_EXTS and ext not in IMG_EXTS:
        print(
            f"[ERROR] unsupported input extension: {ext}. "
            f"Supported: {sorted(GLB_EXTS | IMG_EXTS)}",
            file=sys.stderr,
        )
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)

    if ext in GLB_EXTS:
        print(f"[1/5] Rendering frontal view (frontAxis={args.front_axis}): {args.input}")
        detect_image = render_glb_frontal(
            args.input,
            args.render_size,
            args.render_size,
            front_axis=args.front_axis,
        )
    else:
        print(f"[1/5] Loading pre-rendered image: {args.input}")
        detect_image = load_pre_rendered_image(args.input, args.render_size)

    if args.debug_render:
        debug_path = args.output.with_suffix(".debug.png")
        Image.fromarray(detect_image).save(debug_path)
        print(f"      debug render: {debug_path}")

    print(f"[2/5] Detecting MediaPipe landmarks (model={args.landmarker_model})")
    landmarks = detect_landmarks(detect_image, args.landmarker_model)
    print(f"      {len(landmarks)} landmarks")

    if args.mode == "legacy_canonical_only":
        return bake_legacy(args, detect_image, landmarks)
    return bake_canonical_with_attached_extras(args, detect_image, landmarks)


if __name__ == "__main__":
    sys.exit(main())

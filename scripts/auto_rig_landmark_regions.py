#!/usr/bin/env python3
"""Build semantic landmark regions for mask rigging.

The module is intentionally usable without MediaPipe, pyrender, numpy, or
trimesh. Real render/detect hooks are present so a richer environment can plug
in multi-view detection later, while the current deterministic path recognizes
the mask_tryon canonical layout where the first 468 vertices are MediaPipe
FaceMesh anchors and optional midpoint vertices are described by
mask.parent_map.bin.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import tempfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


CANONICAL_LANDMARK_COUNT = 468
MATCH_RATIO_THRESHOLD = 0.80
MATCH_COUNT_THRESHOLD = 430
DEFAULT_RENDER_SIZE = 768
MAX_GRAPH_VERTICES = 120_000
DEFAULT_LANDMARKER_MODEL = Path(
    "package/maskon_core/android/src/main/assets/mediapipe/face_landmarker.task"
)
_GEOMETRY_CACHE: dict[str, tuple[list[Any], Any]] = {}

YAW_CANDIDATES = (-45, -35, -25, -15, -7.5, 0, 7.5, 15, 25, 35, 45)
MULTI_VIEW_YAW_OFFSETS = (-40, -30, -20, -10, 0, 10, 20, 30, 40)
CARDINAL_AXES = {
    "+X": (1.0, 0.0, 0.0),
    "-X": (-1.0, 0.0, 0.0),
    "+Y": (0.0, 1.0, 0.0),
    "-Y": (0.0, -1.0, 0.0),
    "+Z": (0.0, 0.0, 1.0),
    "-Z": (0.0, 0.0, -1.0),
}

LANDMARK_SEEDS: dict[str, tuple[int, ...]] = {
    "mouthUpper": (
        0, 13, 37, 39, 40, 61, 78, 80, 81, 82, 267, 269, 270, 291, 308,
        310, 311, 312, 409, 415,
    ),
    "mouthLower": (
        14, 17, 84, 87, 88, 91, 95, 146, 178, 181, 185, 191, 314, 317,
        318, 321, 324, 375, 402, 405,
    ),
    "jaw": (
        10, 58, 93, 127, 132, 136, 148, 149, 150, 152, 172, 176, 234,
        288, 323, 356, 361, 365, 377, 378, 379, 397, 400, 454,
    ),
    "eyeLeft": (
        249, 263, 362, 373, 374, 380, 381, 382, 384, 385, 386, 387,
        388, 390, 398, 466,
    ),
    "eyeRight": (
        7, 33, 133, 144, 145, 153, 154, 155, 157, 158, 159, 160, 161,
        163, 173, 246,
    ),
    "browLeft": (
        276, 282, 283, 285, 293, 295, 296, 300, 334, 336, 383, 442,
    ),
    "browRight": (
        46, 52, 53, 55, 63, 65, 66, 70, 105, 107, 156, 222,
    ),
    "cheekLeft": (
        280, 330, 346, 347, 348, 349, 350, 352, 355, 371, 411, 423,
        425, 426, 427, 436,
    ),
    "cheekRight": (
        50, 101, 116, 117, 118, 119, 120, 123, 126, 142, 187, 203,
        205, 206, 207, 216,
    ),
    "protected": (
        9, 21, 54, 67, 103, 109, 151, 162, 234, 251, 284, 297, 332,
        338, 356, 389, 454,
    ),
}

REGION_EXPANSION_DISTANCE = {
    "mouthUpper": 2,
    "mouthLower": 2,
    "jaw": 4,
    "eyeLeft": 2,
    "eyeRight": 2,
    "browLeft": 2,
    "browRight": 2,
    "cheekLeft": 3,
    "cheekRight": 3,
    "protected": 0,
}

REGION_PRIORITY = {
    "protected": 0,
    "mouthUpper": 10,
    "mouthLower": 11,
    "eyeLeft": 20,
    "eyeRight": 21,
    "browLeft": 30,
    "browRight": 31,
    "jaw": 40,
    "cheekLeft": 50,
    "cheekRight": 51,
}

LOCAL_REGION_MIN_RATIO = {
    "mouthUpper": 0.0005,
    "mouthLower": 0.0005,
    "jaw": 0.0005,
    "eyeLeft": 0.0002,
    "eyeRight": 0.0002,
    "browLeft": 0.0002,
    "browRight": 0.0002,
    "cheekLeft": 0.0002,
    "cheekRight": 0.0002,
    "protected": 0.0,
}
LOCAL_REGION_MIN_FLOOR = {
    "mouthUpper": 20,
    "mouthLower": 20,
    "jaw": 20,
    "eyeLeft": 10,
    "eyeRight": 10,
    "browLeft": 10,
    "browRight": 10,
    "cheekLeft": 10,
    "cheekRight": 10,
    "protected": 1,
}
LOCAL_REGION_RADIUS_SCALE = {
    "mouthUpper": 1.8,
    "mouthLower": 1.8,
    "jaw": 3.2,
    "eyeLeft": 1.3,
    "eyeRight": 1.3,
    "browLeft": 1.4,
    "browRight": 1.4,
    "cheekLeft": 2.0,
    "cheekRight": 2.0,
    "protected": 0.6,
}
LOCAL_REGION_TARGET_CAP_RATIO = {
    "jaw": 0.006,
}

# ARKit/MediaPipe 52-name surface. The required set is the minimum needed for
# visible face expression transfer; the optional set preserves the full runtime
# export contract without making every asset fail early.
REQUIRED_MORPHS = (
    "jawOpen",
    "mouthClose",
    "mouthFunnel",
    "mouthPucker",
    "mouthSmileLeft",
    "mouthSmileRight",
    "mouthFrownLeft",
    "mouthFrownRight",
    "eyeBlinkLeft",
    "eyeBlinkRight",
    "browDownLeft",
    "browDownRight",
    "browInnerUp",
    "browOuterUpLeft",
    "browOuterUpRight",
    "cheekPuff",
)

OPTIONAL_MORPHS = (
    "_neutral",
    "cheekSquintLeft",
    "cheekSquintRight",
    "eyeLookDownLeft",
    "eyeLookDownRight",
    "eyeLookInLeft",
    "eyeLookInRight",
    "eyeLookOutLeft",
    "eyeLookOutRight",
    "eyeLookUpLeft",
    "eyeLookUpRight",
    "eyeSquintLeft",
    "eyeSquintRight",
    "eyeWideLeft",
    "eyeWideRight",
    "jawForward",
    "jawLeft",
    "jawRight",
    "mouthDimpleLeft",
    "mouthDimpleRight",
    "mouthLeft",
    "mouthLowerDownLeft",
    "mouthLowerDownRight",
    "mouthPressLeft",
    "mouthPressRight",
    "mouthRight",
    "mouthRollLower",
    "mouthRollUpper",
    "mouthShrugLower",
    "mouthShrugUpper",
    "mouthStretchLeft",
    "mouthStretchRight",
    "mouthUpperUpLeft",
    "mouthUpperUpRight",
    "noseSneerLeft",
    "noseSneerRight",
)

COMPONENT_SIZE = {
    5120: 1,
    5121: 1,
    5122: 2,
    5123: 2,
    5125: 4,
    5126: 4,
}
TYPE_COMPONENTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


@dataclass
class RegionBuildResult:
    glb_path: str
    render_size: int
    strict: bool
    yaw_candidates: list[float]
    multi_view: list[dict[str, Any]]
    seeds: dict[str, list[int]]
    regions: dict[str, list[int]]
    required_morphs: list[str]
    optional_morphs: list[str]
    report: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "glbPath": self.glb_path,
            "renderSize": self.render_size,
            "strict": self.strict,
            "yawCandidates": self.yaw_candidates,
            "multiView": self.multi_view,
            "seeds": self.seeds,
            "regions": self.regions,
            "requiredMorphs": self.required_morphs,
            "optionalMorphs": self.optional_morphs,
            "report": self.report,
            "warnings": self.warnings,
            "errors": self.errors,
        }


@dataclass(frozen=True)
class PrimitiveSummary:
    vertex_count: int
    indices: list[int] | None


class HookUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class RenderedView:
    image_rgb: Any
    vertices: Any
    projected_pixels: Any
    camera_depth: Any
    valid_vertex_mask: Any
    metadata: dict[str, Any]


@dataclass(frozen=True)
class CameraFrame:
    camera_direction: str
    up_hint: str
    direction: Any
    up_hint_vector: Any
    right: Any
    up: Any
    forward: Any


@dataclass(frozen=True)
class FrontalEstimate:
    camera_direction: str
    up_hint: str
    yaw_degrees: float
    score: float
    matched_landmarks: int
    face_bbox_coverage: float
    symmetry: float
    candidates: list[dict[str, Any]]


class GlbReader:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.gltf, self.bin_chunk = self._load_glb(path)

    @staticmethod
    def _load_glb(path: Path) -> tuple[dict[str, Any], bytes]:
        data = path.read_bytes()
        if len(data) < 20 or data[:4] != b"glTF":
            raise ValueError(f"not a GLB file: {path}")
        version, total_length = struct.unpack_from("<II", data, 4)
        if version != 2:
            raise ValueError(f"unsupported GLB version {version}: {path}")
        if total_length != len(data):
            raise ValueError(
                f"GLB length mismatch: header={total_length}, actual={len(data)}"
            )

        offset = 12
        json_chunk: bytes | None = None
        bin_chunk = b""
        while offset + 8 <= len(data):
            chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
            offset += 8
            chunk = data[offset : offset + chunk_len]
            offset += chunk_len
            if chunk_type == b"JSON":
                json_chunk = chunk
            elif chunk_type == b"BIN\x00":
                bin_chunk = chunk
        if json_chunk is None:
            raise ValueError(f"GLB JSON chunk missing: {path}")

        text = json_chunk.decode("utf-8").rstrip("\x00").rstrip()
        return json.loads(text), bin_chunk

    def first_primitive_summary(self, read_indices: bool) -> PrimitiveSummary:
        meshes = self.gltf.get("meshes", [])
        if not meshes:
            raise ValueError("GLB contains no meshes")
        for mesh in meshes:
            for primitive in mesh.get("primitives", []):
                position_accessor = primitive.get("attributes", {}).get("POSITION")
                if not isinstance(position_accessor, int):
                    continue
                vertex_count = int(self.gltf["accessors"][position_accessor]["count"])
                indices = None
                if read_indices and isinstance(primitive.get("indices"), int):
                    indices = self.read_scalar_indices(int(primitive["indices"]))
                return PrimitiveSummary(vertex_count=vertex_count, indices=indices)
        raise ValueError("GLB contains no primitive with POSITION")

    def read_scalar_indices(self, accessor_index: int) -> list[int]:
        accessor = self.gltf["accessors"][accessor_index]
        if accessor.get("type") != "SCALAR":
            raise ValueError(f"indices accessor is not SCALAR: {accessor_index}")
        if "sparse" in accessor:
            raise ValueError(f"sparse indices accessor unsupported: {accessor_index}")

        component_type = int(accessor["componentType"])
        if component_type == 5121:
            fmt = "B"
        elif component_type == 5123:
            fmt = "H"
        elif component_type == 5125:
            fmt = "I"
        else:
            raise ValueError(f"unsupported index componentType: {component_type}")

        payload = self.accessor_bytes(accessor_index)
        size = COMPONENT_SIZE[component_type]
        return [
            item[0]
            for item in struct.iter_unpack("<" + fmt, payload[: len(payload) // size * size])
        ]

    def accessor_bytes(self, accessor_index: int) -> bytes:
        accessor = self.gltf["accessors"][accessor_index]
        if "sparse" in accessor:
            raise ValueError(f"sparse accessor unsupported: {accessor_index}")
        view_index = accessor.get("bufferView")
        if view_index is None:
            return b""
        view = self.gltf["bufferViews"][view_index]
        if int(view.get("buffer", 0)) != 0:
            raise ValueError(f"external buffer unsupported: {accessor_index}")

        component_size = COMPONENT_SIZE.get(int(accessor["componentType"]))
        component_count = TYPE_COMPONENTS.get(accessor["type"])
        if component_size is None or component_count is None:
            raise ValueError(f"unsupported accessor layout: {accessor_index}")

        element_size = component_size * component_count
        count = int(accessor["count"])
        start = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
        stride = int(view.get("byteStride", element_size))
        if stride == element_size:
            return self.bin_chunk[start : start + element_size * count]

        out = bytearray()
        for i in range(count):
            item_start = start + stride * i
            out.extend(self.bin_chunk[item_start : item_start + element_size])
        return bytes(out)


def _rotation_y_matrix(degrees: float) -> Any:
    import numpy as np

    radians = np.deg2rad(degrees)
    cos_v = float(np.cos(radians))
    sin_v = float(np.sin(radians))
    return np.array(
        [
            [cos_v, 0.0, sin_v, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [-sin_v, 0.0, cos_v, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def _rotation_axis_matrix(axis: Any, degrees: float) -> Any:
    import numpy as np

    axis = np.asarray(axis, dtype=np.float64)
    norm = float(np.linalg.norm(axis))
    if norm <= 0.0:
        raise ValueError("rotation axis must be non-zero")
    axis = axis / norm
    x, y, z = axis
    radians = float(np.deg2rad(degrees))
    cos_v = float(np.cos(radians))
    sin_v = float(np.sin(radians))
    one_minus = 1.0 - cos_v
    matrix = np.eye(4, dtype=np.float64)
    matrix[:3, :3] = np.array(
        [
            [
                cos_v + x * x * one_minus,
                x * y * one_minus - z * sin_v,
                x * z * one_minus + y * sin_v,
            ],
            [
                y * x * one_minus + z * sin_v,
                cos_v + y * y * one_minus,
                y * z * one_minus - x * sin_v,
            ],
            [
                z * x * one_minus - y * sin_v,
                z * y * one_minus + x * sin_v,
                cos_v + z * z * one_minus,
            ],
        ],
        dtype=np.float64,
    )
    return matrix


def _transform_about_center(matrix: Any, center: Any) -> Any:
    import numpy as np

    to_origin = np.eye(4, dtype=np.float64)
    to_origin[:3, 3] = -center
    back = np.eye(4, dtype=np.float64)
    back[:3, 3] = center
    return back @ matrix @ to_origin


def _axis_vector(label: str) -> Any:
    import numpy as np

    return np.array(CARDINAL_AXES[label], dtype=np.float64)


def _camera_frame(camera_direction: str, up_hint: str) -> CameraFrame:
    import numpy as np

    direction = _axis_vector(camera_direction)
    up_hint_vector = _axis_vector(up_hint)
    if abs(float(np.dot(direction, up_hint_vector))) > 0.999:
        raise ValueError(f"camera direction and up hint are parallel: {camera_direction}/{up_hint}")
    forward = -direction
    right = np.cross(forward, up_hint_vector)
    right = right / float(np.linalg.norm(right))
    up = np.cross(right, forward)
    up = up / float(np.linalg.norm(up))
    return CameraFrame(
        camera_direction=camera_direction,
        up_hint=up_hint,
        direction=direction,
        up_hint_vector=up_hint_vector,
        right=right,
        up=up,
        forward=forward,
    )


def _camera_pose(camera_position: Any, frame: CameraFrame) -> Any:
    import numpy as np

    pose = np.eye(4, dtype=np.float64)
    pose[:3, 0] = frame.right
    pose[:3, 1] = frame.up
    pose[:3, 2] = -frame.forward
    pose[:3, 3] = camera_position
    return pose


def _camera_candidates() -> list[tuple[str, str]]:
    candidates = []
    for direction_label, direction in CARDINAL_AXES.items():
        for up_label, up in CARDINAL_AXES.items():
            dot = sum(a * b for a, b in zip(direction, up))
            if abs(dot) > 0.999:
                continue
            candidates.append((direction_label, up_label))
    return candidates


def _load_world_geometries(glb_path: Path) -> tuple[list[Any], Any]:
    import numpy as np
    import trimesh

    cache_key = str(glb_path.resolve())
    cached = _GEOMETRY_CACHE.get(cache_key)
    if cached is not None:
        return cached

    src = trimesh.load(str(glb_path), force="scene")
    if isinstance(src, trimesh.Scene):
        geometries = list(src.geometry.values())
    else:
        geometries = [src]

    clean_geometries = []
    vertices = []
    for geom in geometries:
        if not hasattr(geom, "vertices") or len(geom.vertices) == 0:
            continue
        clean_geometries.append(geom)
        vertices.append(np.asarray(geom.vertices, dtype=np.float64))
    if not vertices:
        raise HookUnavailable(f"GLB has no renderable vertices: {glb_path}")
    result = (clean_geometries, np.vstack(vertices))
    _GEOMETRY_CACHE[cache_key] = result
    return result


def _project_vertices(
    vertices: Any,
    camera_position: Any,
    frame: CameraFrame,
    yfov: float,
    aspect: float,
    render_size: int,
) -> tuple[Any, Any, Any]:
    import numpy as np

    delta = vertices - camera_position.reshape(1, 3)
    x_cam = delta @ frame.right
    y_cam = delta @ frame.up
    forward_depth = delta @ frame.forward
    tan_half_y = float(np.tan(yfov / 2.0))
    tan_half_x = tan_half_y * aspect
    safe_depth = np.maximum(forward_depth, 1e-8)
    x_ndc = (x_cam / safe_depth) / tan_half_x
    y_ndc = (y_cam / safe_depth) / tan_half_y
    projected = np.stack(
        [
            (x_ndc + 1.0) * 0.5 * render_size,
            (1.0 - y_ndc) * 0.5 * render_size,
        ],
        axis=1,
    )
    valid = (
        (forward_depth > 0.0)
        & (x_ndc >= -1.0)
        & (x_ndc <= 1.0)
        & (y_ndc >= -1.0)
        & (y_ndc <= 1.0)
    )
    return projected, forward_depth, valid


def render_view_hook(
    glb_path: Path,
    render_size: int,
    yaw_degrees: float,
    camera_direction: str = "+Z",
    up_hint: str = "+Y",
) -> Any:
    """Render a yawed view and keep enough projection data for vertex matching."""
    try:
        import numpy as np
        import pyrender
    except Exception as exc:  # pragma: no cover - environment dependent hook.
        raise HookUnavailable(f"render hook unavailable: {exc}") from exc

    geometries, vertices = _load_world_geometries(glb_path)
    bmin = vertices.min(axis=0)
    bmax = vertices.max(axis=0)
    center = (bmin + bmax) * 0.5
    extents = bmax - bmin
    diag = float(np.linalg.norm(extents))
    if diag <= 0.0:
        raise HookUnavailable(f"GLB has degenerate bounds: {glb_path}")
    frame = _camera_frame(camera_direction, up_hint)

    yfov_deg = 30.0
    yfov = float(np.deg2rad(yfov_deg))
    right_extent = float((vertices @ frame.right).max() - (vertices @ frame.right).min())
    up_extent = float((vertices @ frame.up).max() - (vertices @ frame.up).min())
    depth_extent = float((vertices @ frame.forward).max() - (vertices @ frame.forward).min())
    plane_extent = max(right_extent, up_extent, 1e-6)
    distance = (plane_extent * 0.72) / float(np.tan(yfov / 2.0))
    distance = max(distance, depth_extent * 1.6, 0.001)
    camera_position = center + frame.direction * distance
    camera_pose = _camera_pose(camera_position, frame)

    yaw_matrix = _transform_about_center(
        _rotation_axis_matrix(frame.up, yaw_degrees),
        center,
    )
    homogeneous = np.concatenate(
        [vertices, np.ones((len(vertices), 1), dtype=np.float64)],
        axis=1,
    )
    rotated_vertices = (homogeneous @ yaw_matrix.T)[:, :3]
    projected, depth, valid = _project_vertices(
        rotated_vertices,
        camera_position,
        frame,
        yfov,
        1.0,
        render_size,
    )

    scene = pyrender.Scene(
        bg_color=[0.0, 0.0, 0.0, 0.0],
        ambient_light=[0.6, 0.6, 0.6],
    )
    for geom in geometries:
        mesh = pyrender.Mesh.from_trimesh(geom, smooth=False)
        scene.add(mesh, pose=yaw_matrix)

    camera = pyrender.PerspectiveCamera(
        yfov=yfov,
        aspectRatio=1.0,
        znear=max(distance * 0.01, 0.001),
        zfar=distance * 10.0,
    )
    scene.add(camera, pose=camera_pose)

    key_light = pyrender.DirectionalLight(color=[1.0, 1.0, 1.0], intensity=4.0)
    key_pose = np.eye(4, dtype=np.float64)
    key_pose[:3, 3] = camera_position + frame.right * (diag * 0.3) + frame.up * (diag * 0.5)
    scene.add(key_light, pose=key_pose)

    fill_light = pyrender.DirectionalLight(color=[1.0, 1.0, 1.0], intensity=2.0)
    fill_pose = np.eye(4, dtype=np.float64)
    fill_pose[:3, 3] = camera_position - frame.right * (diag * 0.3)
    scene.add(fill_light, pose=fill_pose)

    renderer = pyrender.OffscreenRenderer(render_size, render_size)
    try:
        color, _depth_image = renderer.render(scene)
    finally:
        renderer.delete()

    return RenderedView(
        image_rgb=color,
        vertices=vertices,
        projected_pixels=projected,
        camera_depth=depth,
        valid_vertex_mask=valid,
        metadata={
            "yawDegrees": yaw_degrees,
            "cameraDirection": camera_direction,
            "upHint": up_hint,
            "renderSize": render_size,
            "yfovDegrees": yfov_deg,
            "cameraPosition": [float(v) for v in camera_position],
            "cameraRight": [float(v) for v in frame.right],
            "cameraUp": [float(v) for v in frame.up],
            "cameraForward": [float(v) for v in frame.forward],
            "boundsMin": [float(v) for v in bmin],
            "boundsMax": [float(v) for v in bmax],
            "rightExtent": right_extent,
            "upExtent": up_extent,
            "depthExtent": depth_extent,
            "validProjectedVertexCount": int(valid.sum()),
        },
    )


def detect_landmarks_hook(rendered_image: Any) -> list[tuple[float, float, float]]:
    """Detect MediaPipe face landmarks from a rendered RGB image."""
    try:
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        from PIL import Image
    except Exception as exc:  # pragma: no cover - environment dependent hook.
        raise HookUnavailable(f"landmark detect hook unavailable: {exc}") from exc

    model_path = DEFAULT_LANDMARKER_MODEL
    if not model_path.is_file():
        raise HookUnavailable(f"face_landmarker.task missing: {model_path}")

    base_options = mp_python.BaseOptions(model_asset_path=str(model_path))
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
        Image.fromarray(rendered_image.image_rgb).save(tmp_path)
        with vision.FaceLandmarker.create_from_options(options) as landmarker:
            mp_image = mp.Image.create_from_file(str(tmp_path))
            result = landmarker.detect(mp_image)
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass

    if not result.face_landmarks:
        raise HookUnavailable("MediaPipe detected no face landmarks in rendered view")
    landmarks = result.face_landmarks[0]
    if len(landmarks) < CANONICAL_LANDMARK_COUNT:
        raise HookUnavailable(
            f"MediaPipe returned too few landmarks: {len(landmarks)}"
        )
    return [
        (float(lm.x), float(lm.y), float(lm.z))
        for lm in landmarks[:CANONICAL_LANDMARK_COUNT]
    ]


def is_mask_tryon_canonical_bundle(glb_path: Path) -> bool:
    parts = {part.lower() for part in glb_path.parts}
    return (
        glb_path.name == "mask.glb"
        and "mask_tryon" in parts
        and (
            glb_path.with_suffix(".parent_map.bin").is_file()
            or glb_path.with_suffix(".uvs.bin").is_file()
        )
    )


def match_landmarks_to_projected_vertices(
    rendered: RenderedView,
    landmarks: list[tuple[float, float, float]],
    render_size: int,
) -> tuple[dict[int, int], dict[int, tuple[float, float, int]], dict[str, Any]]:
    import numpy as np
    from scipy.spatial import cKDTree

    valid_indices = np.flatnonzero(rendered.valid_vertex_mask)
    if len(valid_indices) == 0:
        return {}, {}, {"validProjectedVertexCount": 0, "maxPixelDistance": 0.0}

    valid_points = rendered.projected_pixels[valid_indices]
    valid_depth = rendered.camera_depth[valid_indices]
    tree = cKDTree(valid_points)
    landmark_pixels = np.array(
        [(lm[0] * render_size, lm[1] * render_size) for lm in landmarks],
        dtype=np.float64,
    )
    max_distance = max(10.0, render_size * 0.05)
    k = min(8, len(valid_indices))
    distances, nearest = tree.query(
        landmark_pixels,
        k=k,
        distance_upper_bound=max_distance,
    )
    if k == 1:
        distances = distances[:, None]
        nearest = nearest[:, None]

    anchors: dict[int, int] = {}
    scores: dict[int, tuple[float, float, int]] = {}
    for landmark_index in range(len(landmarks)):
        best: tuple[float, float, int] | None = None
        for candidate_distance, candidate_slot in zip(
            distances[landmark_index],
            nearest[landmark_index],
        ):
            if not np.isfinite(candidate_distance) or candidate_slot >= len(valid_indices):
                continue
            vertex_index = int(valid_indices[int(candidate_slot)])
            depth = float(valid_depth[int(candidate_slot)])
            candidate = (float(candidate_distance), depth, vertex_index)
            if best is None or candidate < best:
                best = candidate
        if best is None:
            continue
        anchors[landmark_index] = best[2]
        scores[landmark_index] = best

    stats = {
        "validProjectedVertexCount": int(len(valid_indices)),
        "maxPixelDistance": float(max_distance),
        "matchedLandmarks": int(len(anchors)),
    }
    return anchors, scores, stats


def merge_anchor_matches(
    best_scores: dict[int, tuple[float, float, int]],
    view_scores: dict[int, tuple[float, float, int]],
) -> None:
    for landmark_index, score in view_scores.items():
        previous = best_scores.get(landmark_index)
        if previous is None or score < previous:
            best_scores[landmark_index] = score


def converted_seed_regions(anchor_by_landmark: dict[int, int]) -> dict[str, tuple[int, ...]]:
    converted: dict[str, tuple[int, ...]] = {}
    for region, landmark_indices in LANDMARK_SEEDS.items():
        vertices = []
        seen = set()
        for landmark_index in landmark_indices:
            vertex_index = anchor_by_landmark.get(landmark_index)
            if vertex_index is None or vertex_index in seen:
                continue
            seen.add(vertex_index)
            vertices.append(vertex_index)
        converted[region] = tuple(vertices)
    return converted


def landmark_detection_metrics(
    landmarks: list[tuple[float, float, float]],
) -> dict[str, float]:
    xs = [lm[0] for lm in landmarks]
    ys = [lm[1] for lm in landmarks]
    min_x = max(0.0, min(xs))
    max_x = min(1.0, max(xs))
    min_y = max(0.0, min(ys))
    max_y = min(1.0, max(ys))
    coverage = max(0.0, max_x - min_x) * max(0.0, max_y - min_y)
    center_x = (min_x + max_x) * 0.5
    center_y = (min_y + max_y) * 0.5
    left_eye = [landmarks[i] for i in LANDMARK_SEEDS["eyeLeft"] if i < len(landmarks)]
    right_eye = [landmarks[i] for i in LANDMARK_SEEDS["eyeRight"] if i < len(landmarks)]
    eye_balance = 0.0
    if left_eye and right_eye:
        left_center = sum(lm[0] for lm in left_eye) / len(left_eye)
        right_center = sum(lm[0] for lm in right_eye) / len(right_eye)
        eye_balance = abs((left_center + right_center) - 1.0)
    symmetry = abs(center_x - 0.5) + abs(center_y - 0.5) * 0.25 + eye_balance
    return {
        "landmarkCount": float(len(landmarks)),
        "faceBboxCoverage": float(coverage),
        "symmetry": float(symmetry),
        "bboxMinX": float(min_x),
        "bboxMaxX": float(max_x),
        "bboxMinY": float(min_y),
        "bboxMaxY": float(max_y),
    }


def frontal_score(metrics: dict[str, float]) -> float:
    return (
        metrics["landmarkCount"] * 1000.0
        + metrics["faceBboxCoverage"] * 100.0
        - metrics["symmetry"] * 25.0
    )


def estimate_frontal_view(
    glb_path: Path,
    render_size: int,
    warnings: list[str],
) -> FrontalEstimate:
    candidates: list[dict[str, Any]] = []
    best: dict[str, Any] | None = None
    for camera_direction, up_hint in _camera_candidates():
        candidate: dict[str, Any] = {
            "cameraDirection": camera_direction,
            "upHint": up_hint,
            "yawDegrees": 0.0,
            "status": "notRun",
            "matchedLandmarks": 0,
        }
        try:
            rendered = render_view_hook(
                glb_path,
                render_size,
                0.0,
                camera_direction=camera_direction,
                up_hint=up_hint,
            )
            landmarks = detect_landmarks_hook(rendered)
            metrics = landmark_detection_metrics(landmarks)
            score = frontal_score(metrics)
            candidate.update(
                {
                    "status": "ok",
                    "matchedLandmarks": len(landmarks),
                    "score": score,
                    "metrics": metrics,
                    "render": rendered.metadata,
                }
            )
            if best is None or score > float(best["score"]):
                best = candidate
        except (HookUnavailable, RuntimeError, OSError, ValueError) as exc:
            candidate.update({"status": "fallback", "warning": str(exc)})
        candidates.append(candidate)

    if best is None:
        warnings.append("estimatedFrontal cardinal camera search found no detectable view")
        return FrontalEstimate(
            camera_direction="+Z",
            up_hint="+Y",
            yaw_degrees=0.0,
            score=0.0,
            matched_landmarks=0,
            face_bbox_coverage=0.0,
            symmetry=0.0,
            candidates=candidates,
        )

    metrics = best["metrics"]
    return FrontalEstimate(
        camera_direction=str(best["cameraDirection"]),
        up_hint=str(best["upHint"]),
        yaw_degrees=0.0,
        score=float(best["score"]),
        matched_landmarks=int(best["matchedLandmarks"]),
        face_bbox_coverage=float(metrics["faceBboxCoverage"]),
        symmetry=float(metrics["symmetry"]),
        candidates=candidates,
    )


def build_multiview_plan(
    estimated_frontal_yaw: float,
    camera_direction: str = "+Z",
    up_hint: str = "+Y",
) -> list[dict[str, Any]]:
    return [
        {
            "role": "estimatedFrontal" if offset == 0 else "offset",
            "cameraDirection": camera_direction,
            "upHint": up_hint,
            "estimatedFrontalYawDegrees": estimated_frontal_yaw,
            "yawOffsetDegrees": offset,
            "yawDegrees": estimated_frontal_yaw + offset,
            "pitchDegrees": 0,
            "rollDegrees": 0,
        }
        for offset in MULTI_VIEW_YAW_OFFSETS
    ]


def try_real_multiview_matching(
    glb_path: Path,
    render_size: int,
    warnings: list[str],
) -> tuple[
    list[dict[str, Any]],
    dict[float, int],
    FrontalEstimate,
    dict[int, int],
    Any | None,
]:
    frontal = estimate_frontal_view(glb_path, render_size, warnings)
    plan = build_multiview_plan(
        frontal.yaw_degrees,
        camera_direction=frontal.camera_direction,
        up_hint=frontal.up_hint,
    )
    matched_by_yaw: dict[float, int] = {}
    best_scores: dict[int, tuple[float, float, int]] = {}
    source_vertices = None
    views: list[dict[str, Any]] = []
    for view_plan in plan:
        yaw = view_plan["yawDegrees"]
        view = {**view_plan, "status": "notRun", "matchedLandmarks": 0}
        try:
            rendered = render_view_hook(
                glb_path,
                render_size,
                yaw,
                camera_direction=frontal.camera_direction,
                up_hint=frontal.up_hint,
            )
            source_vertices = rendered.vertices
            landmarks = detect_landmarks_hook(rendered)
            _anchors, view_scores, match_stats = match_landmarks_to_projected_vertices(
                rendered,
                landmarks,
                render_size,
            )
            merge_anchor_matches(best_scores, view_scores)
            matched = int(match_stats["matchedLandmarks"])
            view.update(
                {
                    "status": "ok",
                    "matchedLandmarks": matched,
                    "render": rendered.metadata,
                    "matching": match_stats,
                }
            )
            matched_by_yaw[yaw] = matched
        except (HookUnavailable, RuntimeError, OSError, ValueError) as exc:
            view.update({"status": "fallback", "warning": str(exc)})
        views.append(view)

    anchor_by_landmark = {
        landmark_index: score[2]
        for landmark_index, score in best_scores.items()
    }
    if not anchor_by_landmark:
        warnings.append(
            "real multi-view render/detect hooks were unavailable"
        )
    return views, matched_by_yaw, frontal, anchor_by_landmark, source_vertices


def load_parent_map(glb_path: Path, vertex_count: int, warnings: list[str]) -> list[tuple[int, int]]:
    path = glb_path.with_suffix(".parent_map.bin")
    if not path.is_file():
        return []
    data = path.read_bytes()
    if len(data) % 8 != 0:
        warnings.append(f"ignored malformed parent map byte length: {path}")
        return []
    parents = [
        item
        for item in struct.iter_unpack("<II", data)
        if item[0] < CANONICAL_LANDMARK_COUNT and item[1] < CANONICAL_LANDMARK_COUNT
    ]
    expected = max(0, vertex_count - CANONICAL_LANDMARK_COUNT)
    if expected and len(parents) != expected:
        warnings.append(
            "parent map count does not match vertex tail: "
            f"parents={len(parents)}, expected={expected}"
        )
    return parents


def build_adjacency(vertex_count: int, indices: list[int] | None) -> list[set[int]]:
    adjacency = [set() for _ in range(vertex_count)]
    if not indices:
        return adjacency
    usable = len(indices) - (len(indices) % 3)
    for offset in range(0, usable, 3):
        a, b, c = indices[offset], indices[offset + 1], indices[offset + 2]
        if a >= vertex_count or b >= vertex_count or c >= vertex_count:
            continue
        adjacency[a].update((b, c))
        adjacency[b].update((a, c))
        adjacency[c].update((a, b))
    return adjacency


def add_parent_edges(
    adjacency: list[set[int]],
    parents: list[tuple[int, int]],
    vertex_count: int,
) -> None:
    for tail, (a, b) in enumerate(parents, start=CANONICAL_LANDMARK_COUNT):
        if tail >= vertex_count:
            break
        adjacency[tail].update((a, b))
        adjacency[a].add(tail)
        adjacency[b].add(tail)


def expand_regions_graph(
    vertex_count: int,
    adjacency: list[set[int]],
    seeds_by_region: dict[str, tuple[int, ...]] | None = None,
) -> dict[str, list[int]]:
    seeds_by_region = seeds_by_region or LANDMARK_SEEDS
    claims: dict[int, tuple[int, int, str]] = {}
    protected = set(seeds_by_region["protected"])
    queue: deque[tuple[int, str, int]] = deque()

    for region, seeds in seeds_by_region.items():
        max_distance = REGION_EXPANSION_DISTANCE[region]
        for seed in seeds:
            if seed >= vertex_count:
                continue
            if region != "protected" and seed in protected:
                continue
            queue.append((seed, region, 0))

    while queue:
        vertex, region, distance = queue.popleft()
        if vertex in protected and region != "protected":
            continue

        candidate = (distance, REGION_PRIORITY[region], region)
        previous = claims.get(vertex)
        if previous is not None and previous <= candidate:
            continue
        claims[vertex] = candidate

        if distance >= REGION_EXPANSION_DISTANCE[region]:
            continue
        for neighbor in adjacency[vertex]:
            queue.append((neighbor, region, distance + 1))

    regions = {name: [] for name in LANDMARK_SEEDS}
    for vertex, (_distance, _priority, region) in claims.items():
        regions[region].append(vertex)
    return {name: sorted(values) for name, values in regions.items()}


def expand_regions_anchor_fallback(
    vertex_count: int,
    parents: list[tuple[int, int]],
    seeds_by_region: dict[str, tuple[int, ...]] | None = None,
) -> dict[str, list[int]]:
    seeds_by_region = seeds_by_region or LANDMARK_SEEDS
    base_regions = {name: set() for name in LANDMARK_SEEDS}
    protected = set(seeds_by_region["protected"])
    seed_owner: dict[int, str] = {}
    for region, seeds in seeds_by_region.items():
        for seed in seeds:
            if seed >= vertex_count:
                continue
            if region != "protected" and seed in protected:
                continue
            current = seed_owner.get(seed)
            if current is None or REGION_PRIORITY[region] < REGION_PRIORITY[current]:
                seed_owner[seed] = region

    for seed, region in seed_owner.items():
        base_regions[region].add(seed)

    parent_owner = dict(seed_owner)
    for tail, (a, b) in enumerate(parents, start=CANONICAL_LANDMARK_COUNT):
        if tail >= vertex_count:
            break
        owners = [parent_owner.get(a), parent_owner.get(b)]
        owners = [owner for owner in owners if owner is not None]
        if not owners:
            continue
        owner = min(owners, key=lambda item: REGION_PRIORITY[item])
        if owner != "protected" and (a in protected or b in protected):
            continue
        base_regions[owner].add(tail)

    return {name: sorted(values) for name, values in base_regions.items()}


def _region_target_count(region: str, vertex_count: int) -> int:
    ratio = LOCAL_REGION_MIN_RATIO[region]
    floor = LOCAL_REGION_MIN_FLOOR[region]
    return max(floor, int(vertex_count * ratio))


def expand_regions_local_radius(
    vertices: Any,
    seeds_by_region: dict[str, tuple[int, ...]],
) -> tuple[dict[str, list[int]], dict[str, Any]]:
    import numpy as np
    from scipy.spatial import cKDTree

    vertex_count = int(len(vertices))
    tree = cKDTree(vertices)
    bmin = vertices.min(axis=0)
    bmax = vertices.max(axis=0)
    diag = float(np.linalg.norm(bmax - bmin))
    protected_vertices = set(seeds_by_region.get("protected", ()))
    claims: dict[int, tuple[int, str, float]] = {}
    thresholds: dict[str, Any] = {}

    for region, seeds in seeds_by_region.items():
        valid_seeds = [seed for seed in seeds if 0 <= seed < vertex_count]
        target_count = _region_target_count(region, vertex_count)
        thresholds[region] = {
            "minCount": target_count,
            "ratio": LOCAL_REGION_MIN_RATIO[region],
            "floor": LOCAL_REGION_MIN_FLOOR[region],
        }
        if not valid_seeds:
            continue

        seed_points = vertices[valid_seeds]
        if region == "protected":
            candidates = set(valid_seeds)
            radius = 0.0
        else:
            centroid = seed_points.mean(axis=0)
            spread = float(np.median(np.linalg.norm(seed_points - centroid, axis=1)))
            radius = max(
                spread * LOCAL_REGION_RADIUS_SCALE[region],
                diag * 0.006 * LOCAL_REGION_RADIUS_SCALE[region],
            )
            candidates = set()
            for seed in valid_seeds:
                candidates.update(int(v) for v in tree.query_ball_point(vertices[seed], radius))
            cap_ratio = LOCAL_REGION_TARGET_CAP_RATIO.get(region, 0.003)
            target_cap = min(
                vertex_count,
                max(target_count, min(vertex_count, int(vertex_count * cap_ratio))),
            )
            if len(candidates) < target_count:
                nearest_count = min(vertex_count, target_count)
                nearest = tree.query(centroid, k=nearest_count)[1]
                candidates.update(int(v) for v in np.atleast_1d(nearest))
            if len(candidates) > target_cap:
                candidate_list = np.array(sorted(candidates), dtype=np.int64)
                distances = np.linalg.norm(vertices[candidate_list] - centroid, axis=1)
                keep = np.argsort(distances)[:target_cap]
                candidates = set(int(v) for v in candidate_list[keep])
            candidates.difference_update(protected_vertices)

        thresholds[region]["radius"] = float(radius)
        thresholds[region]["candidateCount"] = len(candidates)
        for vertex in candidates:
            distance = 0.0
            if region != "protected":
                distance = float(np.min(np.linalg.norm(vertices[vertex] - seed_points, axis=1)))
            candidate = (REGION_PRIORITY[region], region, distance)
            previous = claims.get(vertex)
            if previous is None or candidate < previous:
                claims[vertex] = candidate

    regions = {name: [] for name in LANDMARK_SEEDS}
    for vertex, (_priority, region, _distance) in claims.items():
        regions[region].append(vertex)
    return {name: sorted(values) for name, values in regions.items()}, thresholds


def validate_result(
    regions: dict[str, list[int]],
    matched_count: int,
    errors: list[str],
    enforce_match_thresholds: bool = True,
) -> dict[str, Any]:
    matched_ratio = matched_count / CANONICAL_LANDMARK_COUNT
    if enforce_match_thresholds and matched_ratio < MATCH_RATIO_THRESHOLD:
        errors.append(
            "landmark match ratio below threshold: "
            f"{matched_ratio:.3f} < {MATCH_RATIO_THRESHOLD:.2f}"
        )
    if enforce_match_thresholds and matched_count < MATCH_COUNT_THRESHOLD:
        errors.append(
            "landmark matched count below threshold: "
            f"{matched_count} < {MATCH_COUNT_THRESHOLD}"
        )

    empty_regions = [
        name for name, values in regions.items()
        if name != "protected" and len(values) == 0
    ]
    if empty_regions:
        errors.append("empty semantic regions: " + ", ".join(empty_regions))

    protected = set(regions.get("protected", []))
    overlaps = {
        name: sorted(protected.intersection(values))
        for name, values in regions.items()
        if name != "protected" and protected.intersection(values)
    }
    if overlaps:
        errors.append("protected overlap policy violated: " + json.dumps(overlaps))

    return {
        "matchedCount": matched_count,
        "matchedRatio": round(matched_ratio, 6),
        "thresholds": {
            "matchRatio": MATCH_RATIO_THRESHOLD,
            "matchedCount": MATCH_COUNT_THRESHOLD,
            "requiredLandmarkCount": CANONICAL_LANDMARK_COUNT,
            "protectedOverlap": 0,
        },
        "regionCounts": {name: len(values) for name, values in regions.items()},
        "protectedOverlapCount": sum(len(values) for values in overlaps.values()),
    }


def build_landmark_regions(
    glb_path: Path,
    render_size: int = DEFAULT_RENDER_SIZE,
    strict: bool = False,
) -> RegionBuildResult:
    warnings: list[str] = []
    errors: list[str] = []
    glb_path = Path(glb_path)

    if render_size <= 0:
        raise ValueError(f"render_size must be positive: {render_size}")
    if not glb_path.is_file():
        raise FileNotFoundError(f"missing GLB: {glb_path}")

    canonical_bundle_hint = is_mask_tryon_canonical_bundle(glb_path)
    if canonical_bundle_hint:
        frontal = FrontalEstimate(
            camera_direction="+Z",
            up_hint="+Y",
            yaw_degrees=0.0,
            score=0.0,
            matched_landmarks=0,
            face_bbox_coverage=0.0,
            symmetry=0.0,
            candidates=[],
        )
        multi_view = build_multiview_plan(
            frontal.yaw_degrees,
            camera_direction=frontal.camera_direction,
            up_hint=frontal.up_hint,
        )
        real_matches: dict[float, int] = {}
        anchor_by_landmark: dict[int, int] = {}
        matched_vertices = None
    else:
        (
            multi_view,
            real_matches,
            frontal,
            anchor_by_landmark,
            matched_vertices,
        ) = try_real_multiview_matching(
            glb_path,
            render_size,
            warnings,
        )

    try:
        reader = GlbReader(glb_path)
        probe = reader.first_primitive_summary(read_indices=False)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"failed to read GLB: {exc}") from exc

    face_vertex_count = int(len(matched_vertices)) if matched_vertices is not None else probe.vertex_count
    use_full_graph = face_vertex_count <= MAX_GRAPH_VERTICES
    if not use_full_graph:
        warnings.append(
            "vertex count exceeds graph guard; using decimated/anchor fallback: "
            f"{face_vertex_count} > {MAX_GRAPH_VERTICES}"
        )

    summary = probe
    if use_full_graph:
        try:
            summary = reader.first_primitive_summary(read_indices=True)
        except ValueError as exc:
            warnings.append(f"indices unavailable; using anchor fallback: {exc}")

    parents = load_parent_map(glb_path, summary.vertex_count, warnings)
    canonical_direct = (
        summary.vertex_count >= CANONICAL_LANDMARK_COUNT
        and canonical_bundle_hint
    )
    full_glb_matching_unavailable = not canonical_direct and not anchor_by_landmark
    needs_review = False
    if canonical_direct:
        fallback_matched = CANONICAL_LANDMARK_COUNT
        effective_seeds = LANDMARK_SEEDS
        warnings.append(
            "deterministic fallback matched first 468 vertices as mask_tryon "
            "canonical MediaPipe anchors"
        )
    elif summary.vertex_count < CANONICAL_LANDMARK_COUNT:
        fallback_matched = 0
        effective_seeds = converted_seed_regions(anchor_by_landmark)
        errors.append(
            "GLB has fewer vertices than canonical landmark count: "
            f"{summary.vertex_count} < {CANONICAL_LANDMARK_COUNT}"
        )
    elif full_glb_matching_unavailable:
        fallback_matched = 0
        effective_seeds = converted_seed_regions(anchor_by_landmark)
        needs_review = True
        message = "multi-view landmark matching unavailable for full GLB"
        warnings.append(f"needsReview: {message}")
        if strict:
            errors.append(message)
    else:
        fallback_matched = 0
        effective_seeds = converted_seed_regions(anchor_by_landmark)

    matched_count = len(anchor_by_landmark) if anchor_by_landmark else fallback_matched

    adaptive_region_thresholds: dict[str, Any] = {}
    region_count_warnings: list[str] = []
    if not canonical_direct and anchor_by_landmark and matched_vertices is not None:
        regions, adaptive_region_thresholds = expand_regions_local_radius(
            matched_vertices,
            effective_seeds,
        )
        expansion_mode = "localRadius"
        for region, threshold in adaptive_region_thresholds.items():
            if region == "protected":
                continue
            count = len(regions.get(region, []))
            min_count = int(threshold["minCount"])
            if count < min_count:
                region_count_warnings.append(
                    "region count below adaptive min: "
                    f"{region}={count} < {min_count}"
                )
    elif use_full_graph and summary.indices:
        adjacency = build_adjacency(summary.vertex_count, summary.indices)
        add_parent_edges(adjacency, parents, summary.vertex_count)
        regions = expand_regions_graph(summary.vertex_count, adjacency, effective_seeds)
        expansion_mode = "graphDistance"
    else:
        regions = expand_regions_anchor_fallback(
            summary.vertex_count,
            parents,
            effective_seeds,
        )
        expansion_mode = "anchorFallback"
        if not parents:
            warnings.append(
                "no parent map or indices available; regions contain seed anchors only"
            )

    validation = validate_result(
        regions,
        matched_count,
        errors,
        enforce_match_thresholds=not (needs_review and not strict),
    )
    if strict and warnings:
        validation["strictWarningsPresent"] = True

    report = {
        "strategy": {
            "matching": "realHooksWithDeterministicCanonicalFallback",
            "expansion": expansion_mode,
            "overlapPolicy": "protectedWinsAndMustNotOverlap",
        },
        "glb": {
            "vertexCount": face_vertex_count,
            "primaryPrimitiveVertexCount": summary.vertex_count,
            "indexCount": len(summary.indices) if summary.indices else 0,
            "hasParentMap": bool(parents),
            "parentMapCount": len(parents),
            "canonicalDirectAnchors": canonical_direct,
        },
        "landmarkAnchors": {
            str(index): vertex
            for index, vertex in sorted(anchor_by_landmark.items())
        },
        "effectiveSeeds": {name: list(values) for name, values in effective_seeds.items()},
        "estimatedFrontalCameraDirection": frontal.camera_direction,
        "estimatedFrontalUpHint": frontal.up_hint,
        "estimatedFrontalYawDegrees": frontal.yaw_degrees,
        "estimatedFrontal": {
            "cameraDirection": frontal.camera_direction,
            "upHint": frontal.up_hint,
            "yawDegrees": frontal.yaw_degrees,
            "score": frontal.score,
            "matchedLandmarks": frontal.matched_landmarks,
            "faceBboxCoverage": frontal.face_bbox_coverage,
            "symmetry": frontal.symmetry,
        },
        "frontalCandidates": frontal.candidates,
        "yawCandidates": list(YAW_CANDIDATES),
        "multiView": multi_view,
        "needsReview": needs_review,
        "validation": validation,
    }
    if adaptive_region_thresholds:
        report["validation"]["adaptiveRegionThresholds"] = adaptive_region_thresholds
    if region_count_warnings:
        report["validation"]["regionCountWarnings"] = region_count_warnings
        warnings.extend(region_count_warnings)

    return RegionBuildResult(
        glb_path=str(glb_path),
        render_size=render_size,
        strict=strict,
        yaw_candidates=list(YAW_CANDIDATES),
        multi_view=multi_view,
        seeds={name: list(values) for name, values in effective_seeds.items()},
        regions=regions,
        required_morphs=list(REQUIRED_MORPHS),
        optional_morphs=list(OPTIONAL_MORPHS),
        report=report,
        warnings=warnings,
        errors=errors,
    )


def write_result(result: RegionBuildResult, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = result.to_json_dict()
    output_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Build generated_regions.json from a mask GLB.",
    )
    parser.add_argument("glb_path", type=Path, help="Input mask.glb path.")
    parser.add_argument(
        "--render-size",
        type=int,
        default=DEFAULT_RENDER_SIZE,
        help=f"Hook render size for real multi-view matching (default: {DEFAULT_RENDER_SIZE}).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail full GLBs when real multi-view landmark matching is unavailable.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output JSON path (default: generated_regions.json beside the GLB).",
    )
    args = parser.parse_args(argv)

    result = build_landmark_regions(
        glb_path=args.glb_path,
        render_size=args.render_size,
        strict=args.strict,
    )
    output = args.output or args.glb_path.with_name("generated_regions.json")
    write_result(result, output)

    print(f"[regions] wrote {output}")
    print(
        "[regions] matched "
        f"{result.report['validation']['matchedCount']}/"
        f"{CANONICAL_LANDMARK_COUNT}"
    )
    for warning in result.warnings:
        print(f"[warn] {warning}")
    for error in result.errors:
        print(f"[error] {error}", file=sys.stderr)
    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

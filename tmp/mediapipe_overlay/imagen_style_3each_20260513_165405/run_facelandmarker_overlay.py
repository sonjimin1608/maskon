from __future__ import annotations

import json
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[3]
INPUT_DIR = ROOT / "output" / "imagegen" / "imagen_style_3each_20260513_165405"
OUTPUT_DIR = ROOT / "tmp" / "mediapipe_overlay" / "imagen_style_3each_20260513_165405"
MODEL_PATH = (
    ROOT
    / "package"
    / "maskon_core"
    / "android"
    / "src"
    / "main"
    / "assets"
    / "mediapipe"
    / "face_landmarker.task"
)


def _connections(*groups: set[tuple[int, int]]) -> set[tuple[int, int]]:
    result: set[tuple[int, int]] = set()
    for group in groups:
        result.update(group)
    return result


MESH_CONNECTIONS: set[tuple[int, int]] = set()
FEATURE_CONNECTIONS = {
    "face_oval": _connections(
        {
            (10, 338),
            (338, 297),
            (297, 332),
            (332, 284),
            (284, 251),
            (251, 389),
            (389, 356),
            (356, 454),
            (454, 323),
            (323, 361),
            (361, 288),
            (288, 397),
            (397, 365),
            (365, 379),
            (379, 378),
            (378, 400),
            (400, 377),
            (377, 152),
            (152, 148),
            (148, 176),
            (176, 149),
            (149, 150),
            (150, 136),
            (136, 172),
            (172, 58),
            (58, 132),
            (132, 93),
            (93, 234),
            (234, 127),
            (127, 162),
            (162, 21),
            (21, 54),
            (54, 103),
            (103, 67),
            (67, 109),
            (109, 10),
        }
    ),
    "left_eye": _connections(
        {
            (263, 249),
            (249, 390),
            (390, 373),
            (373, 374),
            (374, 380),
            (380, 381),
            (381, 382),
            (382, 362),
            (263, 466),
            (466, 388),
            (388, 387),
            (387, 386),
            (386, 385),
            (385, 384),
            (384, 398),
            (398, 362),
            (474, 475),
            (475, 476),
            (476, 477),
            (477, 474),
        }
    ),
    "right_eye": _connections(
        {
            (33, 7),
            (7, 163),
            (163, 144),
            (144, 145),
            (145, 153),
            (153, 154),
            (154, 155),
            (155, 133),
            (33, 246),
            (246, 161),
            (161, 160),
            (160, 159),
            (159, 158),
            (158, 157),
            (157, 173),
            (173, 133),
            (469, 470),
            (470, 471),
            (471, 472),
            (472, 469),
        }
    ),
    "left_brow": _connections(
        {
            (276, 283),
            (283, 282),
            (282, 295),
            (295, 285),
            (300, 293),
            (293, 334),
            (334, 296),
            (296, 336),
        }
    ),
    "right_brow": _connections(
        {
            (46, 53),
            (53, 52),
            (52, 65),
            (65, 55),
            (70, 63),
            (63, 105),
            (105, 66),
            (66, 107),
        }
    ),
    "lips": _connections(
        {
            (61, 146),
            (146, 91),
            (91, 181),
            (181, 84),
            (84, 17),
            (17, 314),
            (314, 405),
            (405, 321),
            (321, 375),
            (375, 291),
            (61, 185),
            (185, 40),
            (40, 39),
            (39, 37),
            (37, 0),
            (0, 267),
            (267, 269),
            (269, 270),
            (270, 409),
            (409, 291),
            (78, 95),
            (95, 88),
            (88, 178),
            (178, 87),
            (87, 14),
            (14, 317),
            (317, 402),
            (402, 318),
            (318, 324),
            (324, 308),
            (78, 191),
            (191, 80),
            (80, 81),
            (81, 82),
            (82, 13),
            (13, 312),
            (312, 311),
            (311, 310),
            (310, 415),
            (415, 308),
        }
    ),
}
FEATURE_COLORS = {
    "face_oval": (255, 180, 0, 255),
    "left_eye": (0, 180, 255, 255),
    "right_eye": (0, 180, 255, 255),
    "left_brow": (255, 80, 210, 255),
    "right_brow": (255, 80, 210, 255),
    "lips": (255, 60, 60, 255),
}
KEY_INDICES = {
    "left_eye_outer": 33,
    "right_eye_outer": 263,
    "nose_tip": 1,
    "mouth_left": 61,
    "mouth_right": 291,
    "chin": 152,
}


def _xy(landmarks, index: int, width: int, height: int) -> tuple[float, float]:
    point = landmarks[index]
    return point.x * width, point.y * height


def _draw_connections(
    draw: ImageDraw.ImageDraw,
    landmarks,
    width: int,
    height: int,
    connections: set[tuple[int, int]],
    color: tuple[int, int, int, int],
    line_width: int,
) -> None:
    for start, end in connections:
        if start >= len(landmarks) or end >= len(landmarks):
            continue
        draw.line([_xy(landmarks, start, width, height), _xy(landmarks, end, width, height)], fill=color, width=line_width)


def _feature_bounds(landmarks, indices: set[int], width: int, height: int) -> dict[str, float]:
    xs = [landmarks[i].x * width for i in indices if i < len(landmarks)]
    ys = [landmarks[i].y * height for i in indices if i < len(landmarks)]
    if not xs or not ys:
        return {"width": 0.0, "height": 0.0}
    return {
        "width": round(max(xs) - min(xs), 2),
        "height": round(max(ys) - min(ys), 2),
    }


def _draw_overlay(image_path: Path, result, output_path: Path) -> dict[str, object]:
    image = Image.open(image_path).convert("RGBA")
    width, height = image.size
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    detected = bool(result.face_landmarks)
    summary: dict[str, object] = {
        "input": str(image_path),
        "detected": detected,
        "width": width,
        "height": height,
        "landmark_count": 0,
        "blendshape_count": len(result.face_blendshapes[0]) if result.face_blendshapes else 0,
        "has_transform": bool(result.facial_transformation_matrixes),
        "overlay": str(output_path),
    }

    if detected:
        landmarks = result.face_landmarks[0]
        summary["landmark_count"] = len(landmarks)
        for point in landmarks:
            x = point.x * width
            y = point.y * height
            r = max(1, width // 420)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=(0, 255, 80, 110))
        _draw_connections(draw, landmarks, width, height, MESH_CONNECTIONS, (0, 255, 80, 70), 1)
        for name, connections in FEATURE_CONNECTIONS.items():
            _draw_connections(draw, landmarks, width, height, connections, FEATURE_COLORS[name], 3)

        for name, index in KEY_INDICES.items():
            x, y = _xy(landmarks, index, width, height)
            r = max(4, width // 180)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 0, 255), outline=(0, 0, 0, 255), width=1)
            draw.text((x + r + 2, y - r), name, fill=(0, 0, 0, 255))

        left_eye_indices = {i for edge in FEATURE_CONNECTIONS["left_eye"] for i in edge}
        right_eye_indices = {i for edge in FEATURE_CONNECTIONS["right_eye"] for i in edge}
        lip_indices = {i for edge in FEATURE_CONNECTIONS["lips"] for i in edge}
        summary["feature_bounds_px"] = {
            "left_eye": _feature_bounds(landmarks, left_eye_indices, width, height),
            "right_eye": _feature_bounds(landmarks, right_eye_indices, width, height),
            "lips": _feature_bounds(landmarks, lip_indices, width, height),
        }
        summary["features_ok"] = (
            len(landmarks) >= 468
            and summary["feature_bounds_px"]["left_eye"]["width"] > width * 0.04
            and summary["feature_bounds_px"]["right_eye"]["width"] > width * 0.04
            and summary["feature_bounds_px"]["lips"]["width"] > width * 0.04
        )
    else:
        draw.rectangle((8, 8, width - 8, 60), fill=(255, 0, 0, 200))
        draw.text((18, 24), "NO FACE DETECTED", fill=(255, 255, 255, 255))
        summary["features_ok"] = False

    composite = Image.alpha_composite(image, overlay).convert("RGB")
    composite.save(output_path)
    return summary


def _make_contact_sheet(summaries: list[dict[str, object]], output_path: Path) -> None:
    thumb_w = 320
    label_h = 78
    cols = 3
    rows = 3
    sheet = Image.new("RGB", (cols * thumb_w, rows * (thumb_w + label_h)), "white")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arial.ttf", 15)
    except Exception:
        font = ImageFont.load_default()

    manifest = json.loads((INPUT_DIR / "manifest.json").read_text(encoding="utf-8-sig"))
    items_by_file = {Path(item["front_file"]).name: item for item in manifest["items"]}

    for index, summary in enumerate(summaries):
        img = Image.open(summary["overlay"]).convert("RGB")
        img.thumbnail((thumb_w, thumb_w), Image.Resampling.LANCZOS)
        x = (index % cols) * thumb_w + (thumb_w - img.width) // 2
        y = (index // cols) * (thumb_w + label_h) + (thumb_w - img.height) // 2
        sheet.paste(img, (x, y))

        source_name = Path(summary["input"]).name
        item = items_by_file.get(source_name, {})
        ids = item.get("ids", {})
        status = "PASS" if summary.get("features_ok") else "FAIL"
        label = (
            f"{index + 1:02d} {status} {ids.get('style', '')}\n"
            f"{ids.get('faceShape', '')} / {ids.get('eyes', '')}\n"
            f"lm={summary.get('landmark_count')} blend={summary.get('blendshape_count')}"
        )
        lx = (index % cols) * thumb_w + 8
        ly = (index // cols) * (thumb_w + label_h) + thumb_w + 6
        draw.multiline_text((lx, ly), label, fill=(20, 20, 20), font=font, spacing=3)

    sheet.save(output_path)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    image_paths = sorted(INPUT_DIR.glob("case_*_front.png"))
    base_options = python.BaseOptions(model_asset_path=str(MODEL_PATH))
    options = vision.FaceLandmarkerOptions(
        base_options=base_options,
        output_face_blendshapes=True,
        output_facial_transformation_matrixes=True,
        num_faces=1,
        min_face_detection_confidence=0.3,
        min_face_presence_confidence=0.3,
        min_tracking_confidence=0.3,
    )
    summaries: list[dict[str, object]] = []
    with vision.FaceLandmarker.create_from_options(options) as detector:
        for image_path in image_paths:
            mp_image = mp.Image.create_from_file(str(image_path))
            result = detector.detect(mp_image)
            output_path = OUTPUT_DIR / f"{image_path.stem}_mediapipe_overlay.png"
            summaries.append(_draw_overlay(image_path, result, output_path))

    summary_path = OUTPUT_DIR / "summary.json"
    summary_path.write_text(json.dumps(summaries, indent=2, ensure_ascii=False), encoding="utf-8")
    _make_contact_sheet(summaries, OUTPUT_DIR / "contact_sheet_mediapipe_overlay.png")
    print(summary_path)
    print(OUTPUT_DIR / "contact_sheet_mediapipe_overlay.png")


if __name__ == "__main__":
    main()

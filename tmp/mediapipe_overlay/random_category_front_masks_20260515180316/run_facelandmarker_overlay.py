from __future__ import annotations

import json
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[3]
RUN_NAME = "random_category_front_masks_20260515180316"
INPUT_DIR = ROOT / "output" / "imagegen" / RUN_NAME
OUTPUT_DIR = ROOT / "tmp" / "mediapipe_overlay" / RUN_NAME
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


FEATURE_CONNECTIONS = {
    "face_oval": {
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
    },
    "left_eye": {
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
    },
    "right_eye": {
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
    },
    "left_brow": {
        (276, 283),
        (283, 282),
        (282, 295),
        (295, 285),
        (300, 293),
        (293, 334),
        (334, 296),
        (296, 336),
    },
    "right_brow": {
        (46, 53),
        (53, 52),
        (52, 65),
        (65, 55),
        (70, 63),
        (63, 105),
        (105, 66),
        (66, 107),
    },
    "nose": {
        (168, 6),
        (6, 197),
        (197, 195),
        (195, 5),
        (5, 4),
        (4, 1),
        (1, 2),
        (2, 98),
        (98, 97),
        (2, 327),
        (327, 326),
        (64, 98),
        (98, 2),
        (2, 327),
        (327, 294),
    },
    "lips": {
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
    },
}

FEATURE_COLORS = {
    "face_oval": (255, 190, 0, 255),
    "left_eye": (0, 190, 255, 255),
    "right_eye": (0, 190, 255, 255),
    "left_brow": (255, 70, 210, 255),
    "right_brow": (255, 70, 210, 255),
    "nose": (170, 80, 255, 255),
    "lips": (255, 60, 60, 255),
}

KEY_POINTS = {
    "L eye": 33,
    "R eye": 263,
    "nose": 1,
    "mouth L": 61,
    "mouth R": 291,
    "chin": 152,
}


def xy(landmarks, index: int, width: int, height: int) -> tuple[float, float]:
    point = landmarks[index]
    return point.x * width, point.y * height


def indices_for(name: str) -> set[int]:
    return {point for edge in FEATURE_CONNECTIONS[name] for point in edge}


def bounds(landmarks, indices: set[int], width: int, height: int) -> dict[str, float]:
    xs = [landmarks[index].x * width for index in indices if index < len(landmarks)]
    ys = [landmarks[index].y * height for index in indices if index < len(landmarks)]
    if not xs or not ys:
        return {"width": 0.0, "height": 0.0}
    return {
        "width": round(max(xs) - min(xs), 2),
        "height": round(max(ys) - min(ys), 2),
    }


def draw_connections(draw, landmarks, width: int, height: int, name: str) -> None:
    color = FEATURE_COLORS[name]
    for start, end in FEATURE_CONNECTIONS[name]:
        if start < len(landmarks) and end < len(landmarks):
            draw.line([xy(landmarks, start, width, height), xy(landmarks, end, width, height)], fill=color, width=4)


def draw_overlay(image_path: Path, result, output_path: Path) -> dict[str, object]:
    image = Image.open(image_path).convert("RGBA")
    width, height = image.size
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    summary: dict[str, object] = {
        "input": str(image_path),
        "overlay": str(output_path),
        "detected": bool(result.face_landmarks),
        "width": width,
        "height": height,
        "landmark_count": 0,
        "blendshape_count": len(result.face_blendshapes[0]) if result.face_blendshapes else 0,
        "has_transform": bool(result.facial_transformation_matrixes),
    }

    if not result.face_landmarks:
        draw.rectangle((10, 10, width - 10, 64), fill=(220, 0, 0, 220))
        draw.text((22, 26), "NO FACE DETECTED", fill=(255, 255, 255, 255))
        summary["features_ok"] = False
        Image.alpha_composite(image, overlay).convert("RGB").save(output_path)
        return summary

    landmarks = result.face_landmarks[0]
    summary["landmark_count"] = len(landmarks)
    dot_radius = max(1, width // 430)
    for point in landmarks:
        x = point.x * width
        y = point.y * height
        draw.ellipse((x - dot_radius, y - dot_radius, x + dot_radius, y + dot_radius), fill=(0, 255, 90, 110))
    for feature in ["face_oval", "left_eye", "right_eye", "left_brow", "right_brow", "nose", "lips"]:
        draw_connections(draw, landmarks, width, height, feature)
    for label, index in KEY_POINTS.items():
        if index >= len(landmarks):
            continue
        x, y = xy(landmarks, index, width, height)
        radius = max(5, width // 170)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(255, 255, 0, 255), outline=(0, 0, 0, 255), width=2)
        draw.text((x + radius + 4, y - radius), label, fill=(0, 0, 0, 255))

    feature_bounds = {
        "left_eye": bounds(landmarks, indices_for("left_eye"), width, height),
        "right_eye": bounds(landmarks, indices_for("right_eye"), width, height),
        "nose": bounds(landmarks, indices_for("nose"), width, height),
        "lips": bounds(landmarks, indices_for("lips"), width, height),
    }
    summary["feature_bounds_px"] = feature_bounds
    summary["features_ok"] = (
        len(landmarks) >= 468
        and feature_bounds["left_eye"]["width"] > width * 0.035
        and feature_bounds["right_eye"]["width"] > width * 0.035
        and feature_bounds["nose"]["height"] > height * 0.035
        and feature_bounds["lips"]["width"] > width * 0.035
    )
    Image.alpha_composite(image, overlay).convert("RGB").save(output_path)
    return summary


def font(size: int):
    for path in [Path("C:/Windows/Fonts/malgun.ttf"), Path("C:/Windows/Fonts/arial.ttf")]:
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def short_label(item: dict[str, object], summary: dict[str, object]) -> str:
    selections = item["selections"]
    style = selections["style"]["labelKo"]
    face = selections["faceType"]["labelKo"]
    eyes = selections["eyes"]["labelKo"]
    skin = selections["skinTone"]["labelKo"]
    status = "PASS" if summary.get("features_ok") else "FAIL"
    return (
        f"{item['index']:02d} {status} | {style}\n"
        f"{face} / {eyes} / {skin}\n"
        f"lm={summary['landmark_count']} blend={summary['blendshape_count']}"
    )


def make_contact_sheet(items: list[dict[str, object]], summaries: list[dict[str, object]], output_path: Path) -> None:
    cols = 2
    thumb = 420
    label_h = 118
    pad = 18
    rows = (len(items) + cols - 1) // cols
    tile_w = thumb + pad * 2
    tile_h = thumb + label_h + pad
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), "white")
    draw = ImageDraw.Draw(sheet)
    label_font = font(18)
    summaries_by_name = {Path(summary["input"]).name: summary for summary in summaries}
    for index, item in enumerate(items):
        source_name = Path(item["output"]).name
        summary = summaries_by_name[source_name]
        image = Image.open(summary["overlay"]).convert("RGB")
        image.thumbnail((thumb, thumb), Image.Resampling.LANCZOS)
        tile_x = (index % cols) * tile_w
        tile_y = (index // cols) * tile_h
        sheet.paste(image, (tile_x + pad + (thumb - image.width) // 2, tile_y + pad))
        draw.multiline_text(
            (tile_x + pad, tile_y + pad + thumb + 8),
            short_label(item, summary),
            fill=(20, 20, 20),
            font=label_font,
            spacing=5,
        )
    sheet.save(output_path)


def make_category_report(items: list[dict[str, object]], summaries: list[dict[str, object]], output_path: Path) -> None:
    summaries_by_name = {Path(summary["input"]).name: summary for summary in summaries}
    headers = ["case", "status", "style", "gender", "mood", "face", "eyes", "eyeColor", "expression", "skin", "bangs", "colorTheme", "overlay"]
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for item in items:
        source_name = Path(item["output"]).name
        summary = summaries_by_name[source_name]
        selections = item["selections"]
        status = "PASS" if summary.get("features_ok") else "FAIL"
        overlay = Path(summary["overlay"]).name
        values = [
            f"{item['index']:02d}",
            status,
            selections["style"]["labelKo"],
            selections["gender"]["labelKo"],
            selections["mood"]["labelKo"],
            selections["faceType"]["labelKo"],
            selections["eyes"]["labelKo"],
            selections["eyeColor"]["labelKo"],
            selections["expression"]["labelKo"],
            selections["skinTone"]["labelKo"],
            selections["bangs"]["labelKo"],
            selections["colorTheme"]["labelKo"],
            overlay,
        ]
        lines.append("| " + " | ".join(str(value).replace("|", "/") for value in values) + " |")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((INPUT_DIR / "manifest.json").read_text(encoding="utf-8-sig"))
    items = manifest["items"]
    options = vision.FaceLandmarkerOptions(
        base_options=python.BaseOptions(model_asset_path=str(MODEL_PATH)),
        output_face_blendshapes=True,
        output_facial_transformation_matrixes=True,
        num_faces=1,
        min_face_detection_confidence=0.3,
        min_face_presence_confidence=0.3,
        min_tracking_confidence=0.3,
    )
    summaries: list[dict[str, object]] = []
    with vision.FaceLandmarker.create_from_options(options) as detector:
        for item in items:
            image_path = ROOT / item["output"]
            result = detector.detect(mp.Image.create_from_file(str(image_path)))
            output_path = OUTPUT_DIR / f"{image_path.stem}_mediapipe_overlay.png"
            summaries.append(draw_overlay(image_path, result, output_path))
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summaries, indent=2, ensure_ascii=False), encoding="utf-8")
    make_contact_sheet(items, summaries, OUTPUT_DIR / "contact_sheet_mediapipe_overlay.png")
    make_category_report(items, summaries, OUTPUT_DIR / "category_report.md")
    print(OUTPUT_DIR / "summary.json")
    print(OUTPUT_DIR / "contact_sheet_mediapipe_overlay.png")
    print(OUTPUT_DIR / "category_report.md")


if __name__ == "__main__":
    main()

"""量测 5–16 图编辑输出的锚点颜色掩码、质心与区域，并生成拼图预览。"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent


def nearest_anchor_pixels(image: Image.Image, anchors: list[dict[str, object]]):
    width, height = image.size
    pixels = image.load()
    names = [str(a["description"]) for a in anchors]
    colors = [tuple(int(v) for v in a["color_rgb"]) for a in anchors]
    stats = {
        name: {
            "count": 0,
            "sum_x": 0,
            "sum_y": 0,
            "min_x": width,
            "min_y": height,
            "max_x": -1,
            "max_y": -1,
        }
        for name in names
    }

    for y in range(height):
        for x in range(width):
            r, g, b = pixels[x, y][:3]
            # 跳过接近白色的背景像素
            if r > 235 and g > 235 and b > 235:
                continue
            best_index = -1
            best_distance = 1e18
            for index, (cr, cg, cb) in enumerate(colors):
                distance = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
                if distance < best_distance:
                    best_distance = distance
                    best_index = index
            if best_index < 0 or best_distance > 110 * 110:
                continue
            stat = stats[names[best_index]]
            stat["count"] += 1
            stat["sum_x"] += x
            stat["sum_y"] += y
            stat["min_x"] = min(stat["min_x"], x)
            stat["min_y"] = min(stat["min_y"], y)
            stat["max_x"] = max(stat["max_x"], x)
            stat["max_y"] = max(stat["max_y"], y)

    result = {}
    total = width * height
    for name in names:
        stat = stats[name]
        count = stat["count"]
        if count == 0:
            result[name] = {"count": 0}
            continue
        cx = stat["sum_x"] / count / width
        cy = stat["sum_y"] / count / height
        result[name] = {
            "count": count,
            "fraction": round(count / total, 4),
            "center_norm": [round(cx, 4), round(cy, 4)],
            "bbox_norm": [
                round(stat["min_x"] / width, 4),
                round(stat["min_y"] / height, 4),
                round(stat["max_x"] / width, 4),
                round(stat["max_y"] / height, 4),
            ],
        }
    return result


def zone_of(cx: float) -> str:
    if cx < 1 / 3:
        return "left"
    if cx > 2 / 3:
        return "right"
    return "center"


def measure_one(count: int) -> dict[str, object]:
    result_path = ROOT / f"result-{count}.json"
    data = json.loads(result_path.read_text(encoding="utf-8"))
    anchors = data["anchors"]
    output_path = ROOT / f"output-{count}.png"
    entry: dict[str, object] = {
        "count": count,
        "anchors": [a["index"] for a in anchors],
        "expected_zones": ["left", "center", "right"],
    }
    if not output_path.exists():
        entry["error"] = "missing output"
        return entry
    with Image.open(output_path) as image:
        image = image.convert("RGB")
        entry["output_size"] = list(image.size)
        masks = nearest_anchor_pixels(image, anchors)
        sampled = []
        for anchor in anchors:
            key = str(anchor["description"])
            mask = masks[key]
            zone = None
            if mask.get("count"):
                zone = zone_of(mask["center_norm"][0])
            sampled.append(
                {
                    "index": anchor["index"],
                    "description": anchor["description"],
                    "expected_color_rgb": anchor["color_rgb"],
                    **mask,
                    "detected_zone": zone,
                }
            )
        expected = ["left", "center", "right"]
        entry["anchors_detail"] = sampled
        entry["all_zones_match"] = all(
            item["detected_zone"] == expected[position]
            for position, item in enumerate(sampled)
        )
    return entry


def build_contact_sheet(counts: list[int], name: str, columns: int = 3) -> None:
    from PIL import ImageDraw, ImageFont

    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()
    thumbs: list[tuple[int, Image.Image]] = []
    for count in counts:
        path = ROOT / f"output-{count}.png"
        if not path.exists():
            continue
        with Image.open(path) as image:
            thumb = image.convert("RGB")
            thumb.thumbnail((480, 480), Image.LANCZOS)
            thumbs.append((count, thumb.copy()))
    if not thumbs:
        return
    cell_w, cell_h = 500, 500
    rows = math.ceil(len(thumbs) / columns)
    sheet = Image.new("RGB", (cell_w * columns, cell_h * rows), (245, 245, 245))
    draw = ImageDraw.Draw(sheet)
    for position, (count, thumb) in enumerate(thumbs):
        x = (position % columns) * cell_w + (cell_w - thumb.width) // 2
        y = (position // columns) * cell_h + (cell_h - thumb.height) // 2
        sheet.paste(thumb, (x, y))
        draw.text(((position % columns) * cell_w + 12, (position // columns) * cell_h + 8), f"N={count}", fill=(0, 0, 0), font=font)
    sheet.save(ROOT / name, format="PNG", optimize=True)


if __name__ == "__main__":
    counts = list(range(5, 17))
    results = []
    for count in counts:
        if not (ROOT / f"result-{count}.json").exists():
            continue
        entry = measure_one(count)
        results.append(entry)
        detail = entry.get("anchors_detail") or []
        print(
            f"N={count} size={entry.get('output_size')} match={entry.get('all_zones_match')} "
            + "; ".join(
                f"{d['index']}:{d.get('description')} zone={d.get('detected_zone')} "
                f"frac={d.get('fraction')} center={d.get('center_norm')}"
                for d in detail
            )
        )
    (ROOT / "measurements.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    available = [r["count"] for r in results if r.get("all_zones_match") is not None]
    build_contact_sheet([c for c in counts if c <= 10], "contact-sheet-5-10.png")
    build_contact_sheet([c for c in counts if c >= 11], "contact-sheet-11-16.png")

"""生成 1 图 / 3 图编辑抽样用的三张合成参考图（640x480 PNG）。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
INPUTS = ROOT / "inputs"


def build() -> list[dict[str, object]]:
    INPUTS.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, object]] = []

    # 1: 白底、居中偏左的红色实心圆
    img = Image.new("RGB", (640, 480), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((120, 110, 380, 370), fill=(220, 20, 20))
    items.append(("input-1-red-circle.png", img, "white background with a red circle"))

    # 2: 深蓝底、黄色三角形
    img = Image.new("RGB", (640, 480), (18, 36, 102))
    draw = ImageDraw.Draw(img)
    draw.polygon([(320, 80), (140, 400), (500, 400)], fill=(240, 200, 20))
    items.append(("input-2-blue-triangle.png", img, "dark blue background with a yellow triangle"))

    # 3: 浅绿底、右侧紫色正方形
    img = Image.new("RGB", (640, 480), (190, 230, 190))
    draw = ImageDraw.Draw(img)
    draw.rectangle((380, 140, 600, 360), fill=(120, 30, 180))
    items.append(("input-3-green-square.png", img, "light green background with a purple square"))

    meta = []
    for name, image, description in items:
        path = INPUTS / name
        image.save(path, format="PNG", optimize=False)
        data = path.read_bytes()
        meta.append(
            {
                "file": f"inputs/{name}",
                "description": description,
                "width": image.width,
                "height": image.height,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    (ROOT / "inputs.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return meta


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))

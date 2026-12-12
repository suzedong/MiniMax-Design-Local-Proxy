from __future__ import annotations

import asyncio
import base64
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from image_outpaint import (  # noqa: E402
    prepare_outpaint_payload,
    recover_geometry,
)
from workflows import WorkflowManager  # noqa: E402


def png_bytes(image: Image.Image) -> bytes:
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def sample_original() -> Image.Image:
    image = Image.new("RGB", (240, 180), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 25, 200, 140), fill=(35, 115, 215))
    draw.ellipse((70, 50, 160, 120), fill=(245, 185, 45))
    draw.rectangle((175, 115, 215, 155), fill=(35, 175, 95))
    return image


class OutpaintGeometryTests(unittest.TestCase):
    def test_recovers_scaled_offset_and_builds_mask(self) -> None:
        original = sample_original()
        canvas = Image.new("RGB", (560, 400), "white")
        scaled = original.resize((360, 270), Image.Resampling.BILINEAR)
        canvas.paste(scaled, (110, 60))
        payload = {
            "prompt": "向外扩展画布",
            "image_paths": ["https://assets.test/canvas.png"],
            "org_input": "https://assets.test/original.png",
        }

        result = prepare_outpaint_payload(payload, png_bytes(canvas), png_bytes(original))

        self.assertIsNotNone(result)
        assert result is not None
        prepared, geometry = result
        self.assertAlmostEqual(geometry.x, 110, delta=2)
        self.assertAlmostEqual(geometry.y, 60, delta=2)
        self.assertAlmostEqual(geometry.width, 360, delta=3)
        self.assertAlmostEqual(geometry.height, 270, delta=3)
        self.assertEqual(payload["image_paths"], ["https://assets.test/canvas.png"])
        self.assertNotIn("erase_mask", payload)
        self.assertEqual(len(prepared["image_paths"]), 1)
        self.assertEqual(prepared["org_input"], payload["org_input"])
        self.assertTrue(prepared["erase_mask"].startswith("data:image/png;base64,"))

        encoded = prepared["erase_mask"].split(",", 1)[1]
        mask = Image.open(io.BytesIO(base64.b64decode(encoded)))
        self.assertEqual(mask.mode, "L")
        self.assertEqual(mask.size, canvas.size)
        self.assertEqual(mask.getpixel((5, 5)), 255)
        self.assertEqual(mask.getpixel((555, 395)), 255)
        self.assertEqual(
            mask.getpixel(
                (geometry.x + geometry.width // 2, geometry.y + geometry.height // 2)
            ),
            0,
        )

    def test_recovers_unscaled_original_with_white_margins(self) -> None:
        original = sample_original()
        canvas = Image.new("RGB", (480, 360), "white")
        canvas.paste(original, (130, 90))

        geometry = recover_geometry(canvas, original)

        self.assertIsNotNone(geometry)
        assert geometry is not None
        self.assertAlmostEqual(geometry.x, 130, delta=2)
        self.assertAlmostEqual(geometry.y, 90, delta=2)
        self.assertAlmostEqual(geometry.width, original.width, delta=3)
        self.assertAlmostEqual(geometry.height, original.height, delta=3)

    def test_rejects_different_image_at_same_content_bbox(self) -> None:
        original = Image.new("RGB", (180, 120), "white")
        ImageDraw.Draw(original).rectangle((20, 20, 160, 100), fill=(220, 30, 30))
        canvas = Image.new("RGB", (320, 240), "white")
        ImageDraw.Draw(canvas).rectangle((70, 50, 210, 130), fill=(30, 30, 220))

        self.assertIsNone(recover_geometry(canvas, original))

    def test_rejects_white_original_and_inconsistent_aspect_ratio(self) -> None:
        white = Image.new("RGB", (160, 120), "white")
        canvas = sample_original()
        self.assertIsNone(recover_geometry(canvas, white))

        original = Image.new("RGB", (180, 120), "white")
        ImageDraw.Draw(original).rectangle((20, 30, 140, 90), fill=(30, 30, 30))
        mismatched = Image.new("RGB", (320, 260), "white")
        ImageDraw.Draw(mismatched).rectangle((70, 40, 190, 140), fill=(30, 30, 30))
        self.assertIsNone(recover_geometry(mismatched, original))


class OutpaintWorkflowTests(unittest.TestCase):
    def test_nano_outpaint_renders_canvas_and_mask(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        payload = {
            "prompt": "向外扩展白色区域",
            "image_paths": ["https://assets.test/canvas.png"],
            "org_input": "https://assets.test/original.png",
            "aspect_ratio": "16:9",
            "resolution": "2K",
            "seed": 1234,
            "erase_mask": "data:image/png;base64,AAAA",
        }
        spec = manager.spec_for("image", "nano_outpaint", payload)
        upload = AsyncMock(side_effect=["mask.png", "canvas.png"])

        workflow = asyncio.run(manager.render(spec, payload, upload, "image"))

        self.assertEqual(upload.await_count, 2)
        self.assertEqual(workflow["9"]["inputs"]["image"], "mask.png")
        self.assertEqual(workflow["8"]["inputs"]["image"], "canvas.png")
        self.assertEqual(workflow["13"]["inputs"]["seed"], 1234)
        self.assertEqual(workflow["3"]["inputs"]["text"], "向外扩展白色区域")
        self.assertEqual(workflow["1"]["inputs"]["unet_name"], "flux1-fill-dev-fp8.safetensors")
        self.assertEqual(workflow["2"]["inputs"]["type"], "flux")
        self.assertEqual(workflow["10"]["inputs"]["image"], ["9", 0])
        self.assertEqual(workflow["11"]["inputs"]["pixels"], ["8", 0])
        self.assertEqual(workflow["11"]["inputs"]["mask"], ["10", 0])
        self.assertEqual(workflow["13"]["inputs"]["positive"], ["11", 0])
        self.assertEqual(workflow["13"]["inputs"]["latent_image"], ["11", 2])
        self.assertEqual(workflow["15"]["inputs"]["destination"], ["8", 0])
        self.assertEqual(workflow["15"]["inputs"]["mask"], ["10", 0])
        self.assertEqual(workflow["16"]["inputs"]["images"], ["15", 0])


if __name__ == "__main__":
    unittest.main()

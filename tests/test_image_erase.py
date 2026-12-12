from __future__ import annotations

import base64
import struct
import sys
import unittest
import zlib
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from image_erase import (  # noqa: E402
    MASK_SIZE,
    erase_render_payload,
    parse_bboxes,
    redraw_render_payload,
)
from workflows import WorkflowManager  # noqa: E402


def png_pixels(data_url: str) -> tuple[int, int, bytes]:
    png = base64.b64decode(data_url.split(",", 1)[1])
    offset = 8
    width = height = 0
    compressed = bytearray()
    while offset < len(png):
        length = struct.unpack(">I", png[offset : offset + 4])[0]
        chunk_type = png[offset + 4 : offset + 8]
        data = png[offset + 8 : offset + 8 + length]
        if chunk_type == b"IHDR":
            width, height = struct.unpack(">II", data[:8])
        elif chunk_type == b"IDAT":
            compressed.extend(data)
        offset += length + 12
    return width, height, zlib.decompress(bytes(compressed))


class EraseMaskTests(unittest.TestCase):
    def test_parse_bboxes_accepts_multiple_normalized_boxes(self) -> None:
        prompt = (
            "请编辑图1，仅擦除<bbox>0 0 100 200</bbox>"
            "<bbox>900 800 1000 1000</bbox>"
        )
        self.assertEqual(
            parse_bboxes(prompt, erase_only=True, max_boxes=100),
            [(0, 0, 100, 200), (900, 800, 1000, 1000)],
        )

    def test_parse_bboxes_rejects_invalid_and_excess_boxes(self) -> None:
        invalid = [
            None,
            "普通提示词<bbox>0 0 1 1</bbox>",
            "请编辑图1，仅擦除",
            "请编辑图1，仅擦除<bbox>0 0 0 1</bbox>",
            "请编辑图1，仅擦除<bbox>900 0 1001 1</bbox>",
            "请编辑图1，仅擦除<bbox>0 0 1</bbox>",
            "请编辑图1，仅擦除<bbox>0 0 1 1</bbox><bbox>",
        ]
        for prompt in invalid:
            with self.subTest(prompt=prompt):
                self.assertIsNone(
                    parse_bboxes(prompt, erase_only=True, max_boxes=100)
                )
        too_many = "请编辑图1，仅擦除" + "<bbox>0 0 1 1</bbox>" * 101
        self.assertIsNone(parse_bboxes(too_many, erase_only=True, max_boxes=100))

    def test_mask_png_contains_filled_rectangles(self) -> None:
        prepared = erase_render_payload(
            {
                "prompt": (
                    "请编辑图1，仅擦除<bbox>10 20 30 40</bbox>"
                    "<bbox>900 900 1000 1000</bbox>，保持其他内容不变。"
                )
            }
        )
        width, height, scanlines = png_pixels(prepared["erase_mask"])
        self.assertEqual((width, height), (MASK_SIZE, MASK_SIZE))
        stride = width + 1

        def pixel(x: int, y: int) -> int:
            self.assertEqual(scanlines[y * stride], 0)
            return scanlines[y * stride + 1 + x]

        self.assertEqual(pixel(10, 20), 255)
        self.assertEqual(pixel(29, 39), 255)
        self.assertEqual(pixel(30, 39), 0)
        self.assertEqual(pixel(10, 40), 0)
        self.assertEqual(pixel(999, 999), 255)
        self.assertEqual(pixel(500, 500), 0)
        self.assertNotIn("<bbox>", prepared["prompt"])
        self.assertNotIn("</bbox>", prepared["prompt"])


class RedrawMaskTests(unittest.TestCase):
    def test_prepare_preserves_instruction_and_builds_mask(self) -> None:
        payload = {
            "prompt": "改为霓虹灯<bbox>10 20 30 40</bbox>，保留其余内容",
            "image_paths": ["source.png"],
        }
        prepared = redraw_render_payload(payload)
        self.assertEqual(prepared["prompt"], "改为霓虹灯，保留其余内容")
        self.assertTrue(prepared["erase_mask"].startswith("data:image/png;base64,"))
        self.assertIn("<bbox>", payload["prompt"])
        self.assertNotIn("erase_mask", payload)

    def test_rejects_erase_prefix_and_invalid_bbox(self) -> None:
        prompts = [
            "请编辑图1，仅擦除<bbox>0 0 10 10</bbox>",
            "普通重绘提示词",
            "重绘<bbox>900 0 100 10</bbox>",
            "重绘<bbox>0 0 10 10</bbox><bbox>",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                with self.assertRaises(ValueError):
                    redraw_render_payload({"prompt": prompt})


class EraseWorkflowTests(IsolatedAsyncioTestCase):
    async def test_render_connects_latent_mask_and_original_composite(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        source = "https://assets.test/source.png"
        payload = {
            "prompt": "请编辑图1，仅擦除<bbox>100 200 300 400</bbox>，保留背景。",
            "image_paths": [source],
            "seed": 123,
            "size": "2K",
        }
        spec = manager.spec_for("image", "seedream_erase", payload)
        self.assertIn("seedream_erase.json", spec["template"])
        self.assertNotIn("ratio_crop", spec)
        prepared = erase_render_payload(payload)
        upload_image = AsyncMock(side_effect=["erase-mask.png", "source.png"])

        workflow = await manager.render(spec, prepared, upload_image)

        self.assertEqual(
            [call.args[0] for call in upload_image.await_args_list],
            [prepared["erase_mask"], source],
        )
        self.assertEqual(workflow["45"]["inputs"]["image"], "source.png")
        self.assertEqual(workflow["200"]["inputs"]["image"], "erase-mask.png")
        self.assertNotIn("<bbox>", workflow["43"]["inputs"]["value"])
        self.assertEqual(workflow["38"]["inputs"]["latent_image"], ["203", 0])
        self.assertEqual(workflow["203"]["inputs"]["mask"], ["202", 0])
        self.assertEqual(workflow["202"]["inputs"]["resize_type.width"], ["50", 0])
        self.assertEqual(workflow["202"]["inputs"]["resize_type.height"], ["50", 1])
        self.assertEqual(workflow["205"]["inputs"]["resize_type.width"], ["204", 0])
        self.assertEqual(workflow["205"]["inputs"]["resize_type.height"], ["204", 1])
        self.assertEqual(workflow["208"]["inputs"]["destination"], ["45", 0])
        self.assertEqual(workflow["208"]["inputs"]["source"], ["207", 0])
        self.assertEqual(workflow["9"]["inputs"]["images"], ["208", 0])
        self.assertNotIn("erase_mask", payload)
        self.assertIn("45", workflow)
        self.assertNotIn("100", workflow)
        self.assertNotIn("102", workflow)
        self.assertNotIn("103", workflow)
        self.assertNotIn("144", workflow)
        self.assertNotIn("images.image_2", workflow["32"]["inputs"])
        self.assertNotIn("images.image2", workflow["34"]["inputs"])
        self.assertNotIn("images.image_16", workflow["32"]["inputs"])

    async def test_redraw_render_uses_two_references_and_prunes_tail(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        source = "https://assets.test/source.png"
        reference = "https://assets.test/reference.png"
        payload = {
            "prompt": "改为霓虹灯<bbox>100 200 300 400</bbox>，保留其余内容",
            "image_paths": [source, reference],
            "model": "doubao-seedream-5-0-pro-260628",
            "seed": 456,
            "size": "2K",
        }
        spec = manager.spec_for("image", "seedream_redraw", payload)
        self.assertIn("seedream_redraw.json", spec["template"])
        prepared = redraw_render_payload(payload)
        upload_image = AsyncMock(
            side_effect=["redraw-mask.png", "source.png", "reference.png"]
        )

        workflow = await manager.render(spec, prepared, upload_image)

        self.assertEqual(
            [call.args[0] for call in upload_image.await_args_list],
            [prepared["erase_mask"], source, reference],
        )
        self.assertEqual(workflow["45"]["inputs"]["image"], "source.png")
        self.assertEqual(workflow["100"]["inputs"]["image"], "reference.png")
        self.assertEqual(workflow["200"]["inputs"]["image"], "redraw-mask.png")
        self.assertEqual(workflow["43"]["inputs"]["value"], "改为霓虹灯，保留其余内容")
        self.assertEqual(
            workflow["32"]["inputs"]["images.image_2"], ["102", 0]
        )
        self.assertEqual(workflow["34"]["inputs"]["images.image2"], ["102", 0])
        self.assertNotIn("103", workflow)
        self.assertNotIn("104", workflow)
        self.assertNotIn("105", workflow)
        self.assertNotIn("142", workflow)
        self.assertNotIn("images.image_3", workflow["32"]["inputs"])
        self.assertNotIn("images.image3", workflow["34"]["inputs"])
        self.assertNotIn("images.image_16", workflow["32"]["inputs"])
        self.assertEqual(workflow["38"]["inputs"]["latent_image"], ["203", 0])
        self.assertEqual(workflow["208"]["inputs"]["destination"], ["45", 0])
        self.assertEqual(workflow["9"]["inputs"]["images"], ["208", 0])
        self.assertEqual(
            workflow["9"]["inputs"]["filename_prefix"],
            "image_minimax_h3_redraw",
        )
        self.assertIn("<bbox>", payload["prompt"])
        self.assertNotIn("erase_mask", payload)


if __name__ == "__main__":
    unittest.main()

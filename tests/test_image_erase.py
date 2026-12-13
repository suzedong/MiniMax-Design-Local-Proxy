from __future__ import annotations

import base64
import io
import sys
import unittest
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from image_erase import (  # noqa: E402
    ERASE_INSTRUCTION,
    MAX_ERASE_BOXES,
    erase_untouched_boxes,
    parse_bboxes,
    prepare_inpaint_payload,
)
from workflows import WorkflowManager  # noqa: E402


def sample_image_bytes(width: int = 200, height: int = 100) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (12, 34, 56)).save(buffer, format="PNG")
    return buffer.getvalue()


def png_image(data_url: str) -> Image.Image:
    raw = base64.b64decode(data_url.split(",", 1)[1])
    with Image.open(io.BytesIO(raw)) as image:
        return image.convert(image.mode).copy()


class BBoxParseTests(unittest.TestCase):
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


class InpaintPayloadTests(unittest.TestCase):
    def test_erase_builds_original_size_mask_and_canvas(self) -> None:
        payload = {
            "prompt": (
                "请编辑图1，仅擦除<bbox>100 200 300 400</bbox>"
                "<bbox>800 100 1000 900</bbox>"
            ),
            "image_paths": ["source.png"],
        }
        prepared = prepare_inpaint_payload(
            payload, sample_image_bytes(), erase=True
        )

        mask = png_image(prepared["erase_mask"])
        self.assertEqual(mask.size, (200, 100))
        self.assertEqual(mask.getpixel((20, 20)), 255)
        self.assertEqual(mask.getpixel((59, 39)), 255)
        self.assertEqual(mask.getpixel((60, 20)), 0)
        self.assertEqual(mask.getpixel((20, 40)), 0)
        self.assertEqual(mask.getpixel((199, 89)), 255)
        self.assertEqual(mask.getpixel((199, 99)), 0)
        self.assertEqual(mask.getpixel((100, 50)), 0)

        canvas = png_image(prepared["inpaint_canvas"]).convert("RGB")
        self.assertEqual(canvas.size, (200, 100))
        self.assertEqual(canvas.getpixel((20, 20)), (0, 0, 0))
        self.assertEqual(canvas.getpixel((199, 89)), (0, 0, 0))
        self.assertEqual(canvas.getpixel((199, 99)), (12, 34, 56))
        self.assertEqual(canvas.getpixel((100, 80)), (12, 34, 56))

        self.assertEqual(
            prepared["prompt"],
            "只修改画面中黑色方块区域："
            + ERASE_INSTRUCTION
            + "。区域外的其他画面内容保持不变。",
        )
        for hint in ("交界线", "透视线", "光照方向", "纯色", "残影"):
            self.assertIn(hint, prepared["prompt"])
        self.assertNotIn("<bbox>", prepared["prompt"])
        self.assertNotIn("erase_mask", payload)
        self.assertNotIn("inpaint_canvas", payload)
        self.assertEqual(payload["image_paths"], ["source.png"])

    def test_redraw_keeps_instruction_and_adds_region_constraint(self) -> None:
        payload = {
            "prompt": "改为霓虹灯<bbox>10 20 30 40</bbox>，保留其余内容",
            "image_paths": ["source.png"],
        }
        prepared = prepare_inpaint_payload(
            payload, sample_image_bytes(), erase=False
        )
        self.assertEqual(
            prepared["prompt"],
            "只修改画面中黑色方块区域：改为霓虹灯，保留其余内容。"
            "区域外的其他画面内容保持不变。",
        )
        self.assertTrue(prepared["erase_mask"].startswith("data:image/png;base64,"))
        self.assertTrue(
            prepared["inpaint_canvas"].startswith("data:image/png;base64,")
        )
        self.assertIn("<bbox>", payload["prompt"])
        self.assertNotIn("erase_mask", payload)

    def test_rejects_unsupported_prompts_and_invalid_bbox(self) -> None:
        image = sample_image_bytes()
        redraw_prompts = [
            "请编辑图1，仅擦除<bbox>0 0 10 10</bbox>",
            "普通重绘提示词",
            "重绘<bbox>900 0 100 10</bbox>",
            "重绘<bbox>0 0 10 10</bbox><bbox>",
        ]
        for prompt in redraw_prompts:
            with self.subTest(prompt=prompt):
                with self.assertRaises(ValueError):
                    prepare_inpaint_payload(
                        {"prompt": prompt}, image, erase=False
                    )
        erase_prompts = [
            "普通提示词<bbox>0 0 10 10</bbox>",
            "请编辑图1，仅擦除<bbox>0 0 0 10</bbox>",
        ]
        for prompt in erase_prompts:
            with self.subTest(prompt=prompt):
                with self.assertRaises(ValueError):
                    prepare_inpaint_payload(
                        {"prompt": prompt}, image, erase=True
                    )

        too_many = "请编辑图1，仅擦除" + "<bbox>0 0 1 1</bbox>" * (
            MAX_ERASE_BOXES + 1
        )
        with self.assertRaises(ValueError):
            prepare_inpaint_payload({"prompt": too_many}, image, erase=True)


class InpaintWorkflowTests(IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.manager = WorkflowManager(ROOT / "config.yaml")

    async def test_erase_render_binds_canvas_mask_and_original(self) -> None:
        source = "https://assets.test/source.png"
        payload = {
            "prompt": "请编辑图1，仅擦除<bbox>100 200 300 400</bbox>，保留背景。",
            "image_paths": [source],
            "seed": 123,
            "size": "2K",
        }
        spec = self.manager.spec_for("image", "seedream_erase", payload)
        self.assertIn("api_image_qwen_edit_2511_inpaint.json", spec["template"])
        self.assertNotIn("ratio_crop", spec)
        prepared = prepare_inpaint_payload(
            payload, sample_image_bytes(), erase=True
        )
        upload_image = AsyncMock(
            side_effect=["erase-mask.png", "inpaint-canvas.png", "source.png"]
        )

        workflow = await self.manager.render(spec, prepared, upload_image)

        self.assertEqual(
            [call.args[0] for call in upload_image.await_args_list],
            [prepared["erase_mask"], prepared["inpaint_canvas"], source],
        )
        self.assertEqual(workflow["7"]["inputs"]["image"], "source.png")
        self.assertEqual(workflow["8"]["inputs"]["image"], "inpaint-canvas.png")
        self.assertEqual(workflow["9"]["inputs"]["image"], "erase-mask.png")
        self.assertEqual(workflow["12"]["inputs"]["prompt"], prepared["prompt"])
        self.assertEqual(workflow["16"]["inputs"]["seed"], 123)
        self.assertEqual(workflow["18"]["inputs"]["destination"], ["7", 0])
        self.assertEqual(workflow["18"]["inputs"]["source"], ["22", 0])
        self.assertEqual(workflow["18"]["inputs"]["mask"], ["10", 0])
        self.assertEqual(workflow["19"]["inputs"]["images"], ["18", 0])
        self.assertEqual(workflow["22"]["inputs"]["width"], ["21", 0])
        self.assertEqual(workflow["22"]["inputs"]["height"], ["21", 1])
        self.assertNotIn("20", workflow)
        self.assertNotIn("image2", workflow["12"]["inputs"])
        self.assertNotIn("image2", workflow["14"]["inputs"])
        self.assertNotIn("erase_mask", payload)

    async def test_redraw_render_uses_second_reference(self) -> None:
        source = "https://assets.test/source.png"
        reference = "https://assets.test/reference.png"
        payload = {
            "prompt": "改为霓虹灯<bbox>100 200 300 400</bbox>，保留其余内容",
            "image_paths": [source, reference],
            "model": "doubao-seedream-5-0-pro-260628",
            "seed": 456,
            "size": "2K",
        }
        spec = self.manager.spec_for("image", "seedream_redraw", payload)
        self.assertIn("api_image_qwen_edit_2511_inpaint.json", spec["template"])
        prepared = prepare_inpaint_payload(
            payload, sample_image_bytes(), erase=False
        )
        upload_image = AsyncMock(
            side_effect=[
                "redraw-mask.png",
                "redraw-canvas.png",
                "source.png",
                "reference.png",
            ]
        )

        workflow = await self.manager.render(spec, prepared, upload_image)

        self.assertEqual(
            [call.args[0] for call in upload_image.await_args_list],
            [
                prepared["erase_mask"],
                prepared["inpaint_canvas"],
                source,
                reference,
            ],
        )
        self.assertEqual(workflow["7"]["inputs"]["image"], "source.png")
        self.assertEqual(workflow["20"]["inputs"]["image"], "reference.png")
        self.assertEqual(workflow["12"]["inputs"]["image2"], ["20", 0])
        self.assertEqual(workflow["14"]["inputs"]["image2"], ["20", 0])
        self.assertEqual(
            workflow["12"]["inputs"]["prompt"],
            "只修改画面中黑色方块区域：改为霓虹灯，保留其余内容。"
            "区域外的其他画面内容保持不变。",
        )
        self.assertIn("<bbox>", payload["prompt"])
        self.assertNotIn("erase_mask", payload)

    async def test_redraw_single_reference_prunes_second_image(self) -> None:
        source = "https://assets.test/source.png"
        payload = {
            "prompt": "改为霓虹灯<bbox>100 200 300 400</bbox>，保留其余内容",
            "image_paths": [source],
            "model": "doubao-seedream-5-0-pro-260628",
            "seed": 789,
        }
        spec = self.manager.spec_for("image", "seedream_redraw", payload)
        prepared = prepare_inpaint_payload(
            payload, sample_image_bytes(), erase=False
        )
        upload_image = AsyncMock(
            side_effect=["redraw-mask.png", "redraw-canvas.png", "source.png"]
        )

        workflow = await self.manager.render(spec, prepared, upload_image)

        self.assertNotIn("20", workflow)
        self.assertNotIn("image2", workflow["12"]["inputs"])
        self.assertNotIn("image2", workflow["14"]["inputs"])
        self.assertEqual(workflow["8"]["inputs"]["image"], "redraw-canvas.png")


class EraseUntouchedTests(unittest.TestCase):
    prompt = "请编辑图1，仅擦除<bbox>50 50 150 150</bbox>"

    def _canvas_bytes(self) -> bytes:
        prepared = prepare_inpaint_payload(
            {"prompt": self.prompt, "image_paths": ["https://assets.test/source.png"]},
            sample_image_bytes(),
            erase=True,
        )
        return base64.b64decode(prepared["inpaint_canvas"].split(",", 1)[1])

    def _solid_bytes(self, size: tuple[int, int], color: tuple[int, int, int]) -> bytes:
        buffer = io.BytesIO()
        Image.new("RGB", size, color).save(buffer, format="PNG")
        return buffer.getvalue()

    def test_detects_box_that_still_matches_black_canvas(self) -> None:
        canvas_bytes = self._canvas_bytes()
        self.assertEqual(
            erase_untouched_boxes(canvas_bytes, canvas_bytes, self.prompt),
            [(50, 50, 150, 150)],
        )

    def test_skips_repainted_region_and_mismatched_size(self) -> None:
        canvas_bytes = self._canvas_bytes()
        repainted = self._solid_bytes((200, 100), (190, 180, 170))
        self.assertEqual(
            erase_untouched_boxes(repainted, canvas_bytes, self.prompt), []
        )
        self.assertEqual(
            erase_untouched_boxes(
                self._solid_bytes((100, 50), (0, 0, 0)), canvas_bytes, self.prompt
            ),
            [],
        )

    def test_ignores_redraw_prompt_and_broken_bytes(self) -> None:
        canvas_bytes = self._canvas_bytes()
        redraw = "把电脑调亮一些<bbox>50 50 150 150</bbox>"
        self.assertEqual(erase_untouched_boxes(canvas_bytes, canvas_bytes, redraw), [])
        self.assertEqual(erase_untouched_boxes(b"not-a-png", canvas_bytes, self.prompt), [])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import image_panorama as panorama  # noqa: E402


def _png(width: int, height: int, color: tuple[int, int, int] = (30, 60, 90)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, format="PNG")
    return buffer.getvalue()


class PanoramaPromptTests(unittest.TestCase):
    def test_prompt_markers(self) -> None:
        self.assertTrue(
            panorama.is_panorama_prompt(
                "Generate a 360-degree equirectangular panorama with seamless edges"
            )
        )
        self.assertTrue(panorama.is_panorama_prompt("360 degree panorama of a room"))
        self.assertFalse(panorama.is_panorama_prompt("普通图片编辑"))
        self.assertFalse(panorama.is_panorama_prompt(None))

    def test_target_size(self) -> None:
        self.assertEqual(panorama.panorama_target_size("2880x1440"), (2880, 1440))
        self.assertEqual(panorama.panorama_target_size(" 2048 x 1024 "), (2048, 1024))
        self.assertIsNone(panorama.panorama_target_size("1024x1024"))
        self.assertIsNone(panorama.panorama_target_size("auto"))
        self.assertIsNone(panorama.panorama_target_size(None))


class PanoramaCanvasTests(unittest.TestCase):
    def test_square_reference_is_centered_on_green_canvas(self) -> None:
        canvas = panorama.build_panorama_canvas(_png(60, 60), 200, 100)
        with Image.open(io.BytesIO(canvas)) as image:
            rgb = image.convert("RGB")
            self.assertEqual(rgb.size, (200, 100))
            self.assertEqual(rgb.getpixel((2, 2)), panorama.CANVAS_FILL)
            self.assertEqual(rgb.getpixel((198, 98)), panorama.CANVAS_FILL)
            self.assertNotEqual(rgb.getpixel((100, 50)), panorama.CANVAS_FILL)

    def test_equirectangular_reference_fills_canvas_without_green(self) -> None:
        canvas = panorama.build_panorama_canvas(_png(120, 60), 200, 100)
        with Image.open(io.BytesIO(canvas)) as image:
            rgb = image.convert("RGB")
            self.assertEqual(rgb.size, (200, 100))
            self.assertEqual(rgb.getpixel((2, 2)), (30, 60, 90))
            self.assertEqual(rgb.getpixel((198, 98)), (30, 60, 90))

    def test_prepare_payload_replaces_paths_and_prompt(self) -> None:
        payload = {
            "prompt": "original prompt",
            "image_paths": ["data:image/png;base64,AAAA"],
            "size": "2880x1440",
        }
        prepared = panorama.prepare_panorama_payload(payload, _png(60, 60))
        self.assertNotIn("image_paths", prepared)
        self.assertEqual(prepared["prompt"], panorama.PANORAMA_FILL_PROMPT)
        self.assertEqual(prepared["size"], "2880x1440")
        self.assertEqual(len(prepared["reference_images"]), 1)
        self.assertTrue(
            prepared["reference_images"][0].startswith("data:image/png;base64,")
        )


def _column_mae(image: Image.Image, left_x: int, right_x: int) -> float:
    left = image.crop((left_x, 0, left_x + 1, image.height)).convert("RGB")
    right = image.crop((right_x, 0, right_x + 1, image.height)).convert("RGB")
    left_bytes = left.tobytes()
    right_bytes = right.tobytes()
    total = sum(abs(a - b) for a, b in zip(left_bytes, right_bytes))
    return total / len(left_bytes)


def _split_edge_image(width: int = 320, height: int = 160, edge: int = 40) -> Image.Image:
    """左边缘纯红、右边缘纯蓝、其余纯绿，模拟环绕接缝两侧内容不一致。"""
    image = Image.new("RGB", (width, height), (0, 128, 0))
    image.paste(Image.new("RGB", (edge, height), (220, 20, 20)), (0, 0))
    image.paste(Image.new("RGB", (edge, height), (20, 20, 220)), (width - edge, 0))
    return image


class PanoramaSeamBlendTests(unittest.TestCase):
    def test_band_scales_and_clamps(self) -> None:
        self.assertEqual(panorama.panorama_seam_band(2880), 115)
        self.assertEqual(panorama.panorama_seam_band(64), 8)
        self.assertEqual(panorama.panorama_seam_band(2), 1)
        self.assertEqual(panorama.panorama_seam_band(100000), 160)

    def test_blend_makes_seam_columns_identical(self) -> None:
        original = _split_edge_image()
        before = _column_mae(original, 0, original.width - 1)
        blended = panorama.blend_panorama_seam(original, band=40)

        self.assertEqual(blended.size, original.size)
        self.assertEqual(blended.mode, "RGB")
        self.assertGreater(before, 100)
        self.assertEqual(_column_mae(blended, 0, blended.width - 1), 0)
        # 接缝邻列同样趋同，环绕后不会出现一条硬边。
        self.assertLess(_column_mae(blended, 1, blended.width - 2), 1)
        self.assertEqual(blended.getpixel((0, 80)), blended.getpixel((319, 80)))

    def test_blend_keeps_content_outside_band(self) -> None:
        original = _split_edge_image()
        blended = panorama.blend_panorama_seam(original, band=40)

        self.assertEqual(blended.getpixel((40, 80)), original.getpixel((40, 80)))
        self.assertEqual(blended.getpixel((279, 80)), original.getpixel((279, 80)))
        self.assertEqual(blended.getpixel((160, 80)), (0, 128, 0))
        # 带宽内边缘像素被部分混合，不等于原图。
        self.assertNotEqual(blended.getpixel((20, 80)), original.getpixel((20, 80)))

    def test_bytes_round_trip_keeps_format_and_size(self) -> None:
        buffer = io.BytesIO()
        _split_edge_image().save(buffer, format="PNG")
        blended = panorama.blend_panorama_seam_bytes(buffer.getvalue(), band=40)

        with Image.open(io.BytesIO(blended)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (320, 160))
            rgb = image.convert("RGB")
            self.assertEqual(_column_mae(rgb, 0, rgb.width - 1), 0)

    def test_rgba_alpha_channel_survives(self) -> None:
        image = _split_edge_image().convert("RGBA")
        image.putalpha(200)
        blended = panorama.blend_panorama_seam_bytes(_png_rgba(image))
        with Image.open(io.BytesIO(blended)) as result:
            self.assertEqual(result.mode, "RGBA")
            self.assertEqual(result.getchannel("A").getextrema(), (200, 200))


def _png_rgba(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


if __name__ == "__main__":
    unittest.main()

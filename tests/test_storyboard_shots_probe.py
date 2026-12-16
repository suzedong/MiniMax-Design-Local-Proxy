from __future__ import annotations

import base64
import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import probe_storyboard_shots as probe  # noqa: E402

from workflows import WorkflowManager  # noqa: E402

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class StoryboardPlanTests(unittest.TestCase):
    def normalize(self, data: dict[str, Any]) -> dict[str, Any]:
        return probe.normalize_plan(data, ROOT)

    def test_defaults_prefix_and_sequential_seeds(self) -> None:
        plan = self.normalize(
            {
                "seed": 100,
                "prompt_prefix": "  Same room and same woman.  ",
                "shots": [
                    {"prompt": " She enters. "},
                    {"id": "close-up", "prompt": "She smiles.", "seed": 7},
                ],
            }
        )
        self.assertEqual(plan["ratio"], "16:9")
        self.assertEqual(plan["resolution"], "1K")
        self.assertEqual(plan["prompt_prefix"], "Same room and same woman.")
        self.assertEqual([shot["id"] for shot in plan["shots"]], ["shot-001", "close-up"])
        self.assertEqual([shot["seed"] for shot in plan["shots"]], [100, 7])
        self.assertEqual(plan["shots"][0]["prompt"], "She enters.")
        layout = probe.grid_layout(plan, len(plan["shots"]))
        self.assertEqual(
            layout,
            {
                "shot_count": 2,
                "columns": 3,
                "rows": 1,
                "cell_width": 960,
                "cell_height": 540,
                "gap": 8,
                "background": "white",
                "fit": "cover",
                "width": 2896,
                "height": 540,
            },
        )

    def test_relative_reference_resolves_from_plan_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / "ref.png").write_bytes(PNG_1X1)
            plan_path = base / "shots.json"
            plan_path.write_text(
                '{"reference_images": ["ref.png"], "shots": [{"prompt": "test"}]}',
                encoding="utf-8",
            )
            plan = probe.load_plan(plan_path)
            self.assertEqual(plan["reference_images"], [str((base / "ref.png").resolve())])

    def test_invalid_plans_are_rejected(self) -> None:
        valid = {
            "seed": 1,
            "background": "white",
            "shots": [
                {"id": "same", "prompt": "one"},
                {"id": "same", "prompt": "two"},
            ],
        }
        duplicate = copy.deepcopy(valid)
        with self.assertRaisesRegex(ValueError, "镜头 id 重复"):
            self.normalize(duplicate)

        cases: list[tuple[str, dict[str, Any], str]] = [
            ("empty", {"shots": []}, "1–16"),
            ("unknown", {"shots": [{"prompt": "one"}], "extra": True}, "未知字段"),
            (
                "missing prompt",
                {"shots": [{"id": "one"}]},
                "prompt 必须是非空字符串",
            ),
            (
                "bad background type",
                {"shots": [{"prompt": "one"}], "background": []},
                "background 必须",
            ),
            (
                "bad seed",
                {"shots": [{"prompt": "one"}], "seed": True},
                "seed 必须是整数",
            ),
            (
                "missing local reference",
                {
                    "shots": [{"prompt": "one"}],
                    "reference_images": ["not-there.png"],
                },
                "存在的本地文件",
            ),
        ]
        for name, data, message in cases:
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, message):
                    self.normalize(data)

        boundary = {"shots": [{"prompt": "x" * 5000}]}
        self.assertEqual(len(self.normalize(boundary)["shots"][0]["prompt"]), 5000)
        boundary["prompt_prefix"] = "p"
        with self.assertRaisesRegex(ValueError, "5000"):
            self.normalize(boundary)

    def test_limit_selects_first_shots(self) -> None:
        plan = self.normalize(
            {"shots": [{"prompt": "one"}, {"prompt": "two"}, {"prompt": "three"}]}
        )
        selected = probe.selected_plan(plan, 2)
        self.assertEqual([shot["index"] for shot in selected["shots"]], [1, 2])
        self.assertEqual(len(plan["shots"]), 3)


class StoryboardWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_render_t2i_and_edit_without_network(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        plan = probe.normalize_plan(
            {
                "prompt_prefix": "Same character.",
                "shots": [{"prompt": "A wide shot.", "seed": 123}],
            },
            ROOT,
        )
        shot = plan["shots"][0]

        async def placeholder_upload(_: Any) -> str:
            return "dry-run-reference.png"

        for references in ([], ["https://example.test/reference.png"]):
            with self.subTest(references=len(references)):
                payload = probe.build_payload(plan, shot, references)
                self.assertEqual(payload["prompt"], "Same character.\n\nA wide shot.")
                self.assertEqual(payload["seed"], 123)
                self.assertEqual(payload["ratio"], "16:9")
                spec = manager.spec_for("image", "minimax", payload)
                workflow = await manager.render(spec, payload, placeholder_upload)
                self.assertGreater(len(workflow), 10)
                self.assertTrue(spec["template"])


class StoryboardCompositionTests(unittest.TestCase):
    def test_ffmpeg_normalizes_and_lays_out_shots_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            plan = probe.normalize_plan(
                {
                    "columns": 2,
                    "cell_width": 160,
                    "cell_height": 90,
                    "gap": 4,
                    "shots": [
                        {"prompt": "red"},
                        {"prompt": "blue"},
                        {"prompt": "green"},
                    ],
                },
                base,
            )
            sources = []
            for name, color, size in (
                ("red", "red", "320x240"),
                ("blue", "blue", "240x320"),
                ("green", "green", "200x200"),
            ):
                source = base / f"{name}.png"
                probe.run_ffmpeg(
                    [
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=c={color}:s={size}:r=1",
                        "-frames:v",
                        "1",
                        str(source),
                    ]
                )
                sources.append(source)

            cells = []
            for index, source in enumerate(sources, start=1):
                cell = base / "cells" / f"{index:03d}.png"
                probe.normalize_cell(source, cell, plan)
                cells.append(cell)

            output = base / "storyboard.png"
            layout = probe.compose_storyboard(cells, output, plan)
            self.assertEqual((layout["rows"], layout["width"], layout["height"]), (2, 324, 184))
            self.assertEqual(png_size(output), (324, 184))
            assert_color(self, ffmpeg_pixel(output, 80, 45), (255, 0, 0))
            assert_color(self, ffmpeg_pixel(output, 244, 45), (0, 0, 255))
            assert_color(self, ffmpeg_pixel(output, 80, 139), (0, 128, 0))
            assert_color(self, ffmpeg_pixel(output, 161, 45), (255, 255, 255))
            assert_color(self, ffmpeg_pixel(output, 244, 139), (255, 255, 255))

            contained = base / "contain.png"
            contain_plan = {**plan, "fit": "contain"}
            probe.normalize_cell(sources[0], contained, contain_plan)
            self.assertEqual(png_size(contained), (160, 90))
            assert_color(self, ffmpeg_pixel(contained, 0, 45), (255, 255, 255))
            assert_color(self, ffmpeg_pixel(contained, 80, 45), (255, 0, 0))


def png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("输出不是 PNG")
    return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")


def ffmpeg_pixel(path: Path, x: int, y: int) -> tuple[int, int, int]:
    completed = subprocess.run(
        [
            probe.ffmpeg_exe(),
            "-v",
            "error",
            "-i",
            str(path),
            "-vf",
            f"crop=1:1:{x}:{y}",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr.decode("utf-8", errors="replace"))
    return completed.stdout[0], completed.stdout[1], completed.stdout[2]


def assert_color(
    test: unittest.TestCase, actual: tuple[int, int, int], expected: tuple[int, int, int]
) -> None:
    for value, target in zip(actual, expected, strict=True):
        test.assertLessEqual(abs(value - target), 3, (actual, expected))


if __name__ == "__main__":
    unittest.main()

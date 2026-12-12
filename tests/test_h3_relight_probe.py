from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from workflows import WorkflowManager

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "probe_h3_relight.py"
SPEC = importlib.util.spec_from_file_location("probe_h3_relight", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
relight_probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(relight_probe)

LIGHT = {
    "lightType": "spotlight",
    "lightness": "5.0",
    "azimuth": "45",
    "elevation": "30",
    "kelvin": "6500K",
}


class RelightProbeInputTests(unittest.TestCase):
    def test_reads_design_request_and_builds_dual_reference_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            request_path = Path(temporary_directory) / "relight.json"
            request_path.write_text(
                json.dumps(
                    {
                        "inputs": {
                            "input_img": "https://example.test/source.png",
                            "reference_img": "https://example.test/light.png",
                            "light1": json.dumps(LIGHT),
                            "light2": "",
                            "light3": "",
                            "background": "black",
                            "effect": "default",
                        },
                        "params": {"user_intent": "保持人物不变，只改变阴影"},
                    }
                ),
                encoding="utf-8",
            )
            args = relight_probe.parse_args(
                ["--request", str(request_path), "--seed", "123"]
            )
            probe = relight_probe.resolve_probe(args)

        self.assertEqual(probe["source"], "https://example.test/source.png")
        self.assertEqual(probe["reference"], "https://example.test/light.png")
        self.assertEqual(probe["lights"], [(1, LIGHT)])
        self.assertEqual(probe["background"], "black")
        self.assertEqual(probe["intent"], "保持人物不变，只改变阴影")
        self.assertEqual(probe["seed"], 123)

        prompt = relight_probe.build_prompt(probe)
        self.assertIn("<Picture 1>", prompt)
        self.assertIn("<Picture 2>", prompt)
        self.assertIn("type=spotlight", prompt)
        self.assertIn("intensity=5.0", prompt)
        self.assertIn("azimuth=45", prompt)
        self.assertIn("elevation=30", prompt)
        self.assertIn("kelvin=6500K", prompt)
        self.assertIn("solid black background", prompt)
        self.assertIn("保持人物不变，只改变阴影", prompt)

    def test_rejects_nonempty_light_missing_required_field(self) -> None:
        invalid_light = {
            "lightType": "directionalLight",
            "lightness": "3.0",
            "azimuth": "-90",
        }
        args = relight_probe.parse_args(
            [
                "--source",
                "https://example.test/source.png",
                "--light",
                json.dumps(invalid_light),
            ]
        )
        with self.assertRaisesRegex(ValueError, "elevation"):
            relight_probe.resolve_probe(args)

    def test_converts_local_image_to_data_url(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            image_path = Path(temporary_directory) / "source.png"
            image_path.write_bytes(b"abc")
            result = relight_probe.asset_source(str(image_path))
        self.assertEqual(result, "data:image/png;base64,YWJj")

    def test_finalize_output_renames_part_file_to_result_filename(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_dir = Path(temporary_directory)
            part_path = output_dir / ".download.part"
            part_path.write_bytes(b"image")
            output = SimpleNamespace(
                filename="result.png",
                path=part_path,
            )

            relight_probe.finalize_outputs([output], output_dir)

            self.assertEqual(output.path, output_dir / "result.png")
            self.assertEqual((output_dir / "result.png").read_bytes(), b"image")
            self.assertFalse(part_path.exists())


class RelightProbeRenderTests(unittest.IsolatedAsyncioTestCase):
    async def test_renders_actual_dual_reference_edit_workflow_without_network(self) -> None:
        args = relight_probe.parse_args(
            [
                "--source",
                "https://example.test/source.png",
                "--reference",
                "https://example.test/light.png",
                "--light",
                json.dumps(LIGHT),
                "--seed",
                "123",
                "--resolution",
                "1K",
            ]
        )
        probe = relight_probe.resolve_probe(args)
        payload = relight_probe.build_payload(probe)
        manager = WorkflowManager(ROOT / "config.yaml")
        spec = manager.spec_for("image", "minimax", payload)

        async def upload(_: str) -> str:
            return "probe-upload.png"

        workflow = await manager.render(spec, payload, upload)

        self.assertEqual(workflow["43"]["inputs"]["value"], payload["prompt"])
        self.assertEqual(workflow["45"]["inputs"]["image"], "probe-upload.png")
        self.assertEqual(workflow["100"]["inputs"]["image"], "probe-upload.png")
        self.assertEqual(workflow["38"]["inputs"]["seed"], 123)
        self.assertEqual(
            workflow["56"]["inputs"]["resize_type.megapixels"], 1
        )
        self.assertIn("images.image_1", workflow["32"]["inputs"])
        self.assertIn("images.image_2", workflow["32"]["inputs"])
        self.assertNotIn("images.image_3", workflow["32"]["inputs"])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import asyncio
import base64
import json
import struct
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import BackgroundTasks
from fastapi.responses import JSONResponse
from proxy_state_support import (
    ROOT,
    FakeComfyUIClient,
    ProxyStateTestCase,
    make_comfy_file,
    proxy,
)

import storyboard
from workflows import WorkflowManager

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def make_payload(
    *,
    references: list[str] | None = None,
    grid_setting: object = None,
    prompt: object = "  同一房间、同一人物的四个连续镜头  ",
) -> dict:
    refs = references if references is not None else ["https://assets.test/ref.png"]
    inputs: dict[str, object] = {"user_prompt": prompt}
    for index in range(1, 5):
        inputs[f"reference_image_{index}"] = refs[index - 1] if index <= len(refs) else ""
    if grid_setting is None:
        grid_setting = json.dumps({"rows": 2, "cols": 2, "cell_ratio": "1:1"})
    inputs["grid_setting"] = grid_setting
    return {"inputs": inputs, "asset_keys": []}


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("输出不是 PNG")
    return struct.unpack(">II", data[16:24])


class StoryboardRequestTests(unittest.TestCase):
    def test_valid_request_normalizes_prompt_references_and_plan(self) -> None:
        result = storyboard.image_request(make_payload(references=[
            " https://assets.test/one.png ",
            "https://assets.test/two.png",
        ]))
        self.assertEqual(result["prompt"], "同一房间、同一人物的四个连续镜头")
        self.assertEqual(result["reference_images"], [
            "https://assets.test/one.png",
            "https://assets.test/two.png",
        ])
        self.assertEqual(result["ratio"], "1:1")
        self.assertEqual(result["resolution"], "1K")
        self.assertEqual(result["_storyboard"], {
            "rows": 2,
            "cols": 2,
            "cell_width": 960,
            "cell_height": 960,
            "gap": 0,
        })

    def test_invalid_requests_are_rejected_before_scheduling(self) -> None:
        cases = [
            ("empty prompt", make_payload(prompt="  "), "user_prompt"),
            ("invalid reference", make_payload(references=[
                "https://assets.test/one.png", 123
            ]), "reference_image_2"),
            (
                "three by three",
                make_payload(grid_setting=json.dumps({
                    "rows": 3, "cols": 3, "cell_ratio": "16:9",
                })),
                "仅支持 2×2",
            ),
            (
                "boolean rows",
                make_payload(grid_setting=json.dumps({
                    "rows": True, "cols": 2, "cell_ratio": "1:1",
                })),
                "整数",
            ),
            (
                "unhashable ratio",
                make_payload(grid_setting=json.dumps({
                    "rows": 2, "cols": 2, "cell_ratio": ["1:1"],
                })),
                "cell_ratio",
            ),
            ("invalid grid json", make_payload(grid_setting="{bad"), "有效 JSON"),
            ("grid not string", make_payload(grid_setting={}), "JSON 字符串"),
        ]
        for name, payload, message in cases:
            with self.subTest(name=name):
                with self.assertRaisesRegex(storyboard.StoryboardRequestError, message):
                    storyboard.image_request(payload)

    def test_production_h3_template_accepts_four_references(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        image_request = storyboard.image_request(make_payload(references=[
            f"https://assets.test/{index}.png" for index in range(4)
        ]))
        spec = manager.spec_for("image", "minimax", image_request)
        upload = AsyncMock(side_effect=[f"image-{index}.png" for index in range(4)])
        workflow = asyncio.run(manager.render(spec, image_request, upload))

        self.assertEqual(workflow["43"]["inputs"]["value"], image_request["prompt"])
        self.assertEqual(upload.await_count, 4)


class StoryboardPngClient(FakeComfyUIClient):
    async def submit(self, workflow, client_id, *, deadline=None) -> str:
        prompt_id = f"storyboard-{len(type(self).submit_calls) + 1}"
        await super().submit(workflow, client_id, deadline=deadline)
        return prompt_id

    async def wait_for_result(
        self,
        prompt_id,
        output_kind,
        output_dir: Path,
        *,
        deadline=None,
        phase_observer=None,
    ):
        type(self).wait_calls.append((self.base_url, prompt_id, output_kind))
        return [make_comfy_file(
            output_dir, f"{prompt_id}.png", PNG_1X1, "image/png"
        )]


class StoryboardDagProxyTests(ProxyStateTestCase):
    async def test_four_shots_are_composed_and_mapped_to_storyboard_output(self) -> None:
        request = self.json_request(make_payload())
        background = BackgroundTasks()
        with (
            patch.object(proxy, "storyboard_local_enabled", return_value=True),
            patch.object(proxy, "ComfyUIClient", StoryboardPngClient),
            patch.object(storyboard, "CELL_MAX_SIDE", 32),
        ):
            response = await proxy.run_vibe_dag(
                storyboard.DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertIsNotNone(task)
        self.assertEqual(task.status, "success")
        self.assertEqual(task.vibe_dag_id, storyboard.DAG_ID)
        self.assertEqual(
            task.provider_task_id,
            "storyboard-1,storyboard-2,storyboard-3,storyboard-4",
        )
        self.assertEqual(len(task.file_ids), 1)
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 4)
        self.assertEqual(len(FakeComfyUIClient.wait_calls), 4)
        self.assertEqual(len(FakeComfyUIClient.upload_calls), 4)
        self.assertEqual({call[2] for call in FakeComfyUIClient.wait_calls}, {"image"})
        self.assertTrue(all(client.closed for client in FakeComfyUIClient.clients))

        stored_file = proxy.store.get_file(task.file_ids[0])
        self.assertIsNotNone(stored_file)
        self.assertTrue(stored_file.path.is_file())
        self.assertEqual(png_size(stored_file.path), (64, 64))

        query_request = self.json_request({})
        query_response = await proxy.query_vibe_dag(run_id, query_request)
        data = json.loads(query_response.body)["data"]
        self.assertEqual(data["status"], "finished")
        self.assertEqual(data["asset_outputs"][0]["key"], storyboard.OUTPUT_KEY)
        self.assertIn(task.file_ids[0], data["asset_outputs"][0]["url"])

    async def test_invalid_grid_returns_vibe_error_without_background_work(self) -> None:
        payload = make_payload(grid_setting=json.dumps({
            "rows": 3, "cols": 3, "cell_ratio": "16:9",
        }))
        background = BackgroundTasks()
        with patch.object(proxy, "storyboard_local_enabled", return_value=True):
            response = await proxy.run_vibe_dag(
                storyboard.DAG_ID, self.json_request(payload), background
            )
        body = json.loads(response.body)
        self.assertEqual(body["base_resp"]["status_code"], 400)
        self.assertIn("2×2", body["base_resp"]["status_msg"])
        self.assertEqual(background.tasks, [])

    async def test_disabled_switch_forwards_to_cloud(self) -> None:
        cloud_response = JSONResponse({"cloud": True})
        with (
            patch.object(proxy, "storyboard_local_enabled", return_value=False),
            patch.object(proxy, "forward", new=AsyncMock(return_value=cloud_response)) as forward,
        ):
            response = await proxy.run_vibe_dag(
                storyboard.DAG_ID, self.json_request(make_payload()), BackgroundTasks()
            )
        self.assertIs(response, cloud_response)
        forward.assert_awaited_once()
        self.assertEqual(
            forward.await_args.kwargs["upstream_base"], proxy.vibe_cloud_base()
        )

    def test_switch_is_reread_from_user_yaml_and_generations_are_drained(self) -> None:
        user_config = Path(self.temp.name) / "user.yaml"
        user_config.write_text(
            "desktop:\n  storyboard_local: true\n", encoding="utf-8"
        )
        path = f"/vibe/dag/{storyboard.DAG_ID}/run"
        with (
            patch.object(proxy, "USER_CONFIG_PATH", user_config),
            patch.object(proxy.manager, "config", {"desktop": {"storyboard_local": False}}),
        ):
            self.assertTrue(proxy.storyboard_local_enabled())
            self.assertTrue(proxy.is_generation_request("POST", path))
            user_config.write_text(
                "desktop:\n  storyboard_local: false\n", encoding="utf-8"
            )
            self.assertFalse(proxy.storyboard_local_enabled())
            self.assertFalse(proxy.is_generation_request("POST", path))


if __name__ == "__main__":
    unittest.main()

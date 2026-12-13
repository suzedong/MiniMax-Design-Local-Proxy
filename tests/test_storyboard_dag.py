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
    def test_valid_request_builds_single_four_panel_prompt(self) -> None:
        result = storyboard.image_request(make_payload(references=[
            " https://assets.test/one.png ",
            "https://assets.test/two.png",
        ]))

        self.assertIn("一张 2×2 分镜排版图，精确 2 行 2 列，共 4 个等大画格", result["prompt"])
        self.assertIn(storyboard.CONTINUITY_RULE, result["prompt"])
        for index in range(1, 5):
            self.assertIn(f"第 {index} 格：", result["prompt"])
        # 只有一句话时保留整段故事，各格使用景别指令。
        self.assertIn("故事：同一房间、同一人物的四个连续镜头", result["prompt"])
        self.assertEqual(result["reference_images"], [
            "https://assets.test/one.png",
            "https://assets.test/two.png",
        ])
        self.assertEqual(result["ratio"], "1:1")
        self.assertEqual(result["resolution"], "1K")
        self.assertGreaterEqual(result["seed"], 1)
        self.assertEqual(result["_storyboard"], {"rows": 2, "cols": 2})

    def test_grid_size_selects_resolution_and_overall_ratio(self) -> None:
        cases = [
            (2, 2, "1:1", "1K", "1:1"),
            (2, 5, "1:1", "4K", "5:2"),
            (3, 3, "1:1", "2K", "1:1"),
            (3, 2, "16:9", "2K", "32:27"),
            (4, 4, "4:3", "4K", "4:3"),
            (5, 5, "9:16", "4K", "9:16"),
            (5, 1, "16:9", "4K", "16:45"),
            (1, 5, "16:9", "4K", "80:9"),
        ]
        for rows, cols, cell_ratio, resolution, ratio in cases:
            with self.subTest(rows=rows, cols=cols, cell_ratio=cell_ratio):
                result = storyboard.image_request(make_payload(
                    grid_setting=json.dumps({
                        "rows": rows, "cols": cols, "cell_ratio": cell_ratio,
                    }),
                ))
                self.assertEqual(result["resolution"], resolution)
                self.assertEqual(result["ratio"], ratio)
                self.assertIn(f"共 {rows * cols} 个等大画格", result["prompt"])
                self.assertIn(f"第 {rows * cols} 格：", result["prompt"])

    def test_multi_clause_story_is_distributed_across_panels(self) -> None:
        result = storyboard.image_request(make_payload(
            prompt="女孩推门进入书店。她抬头望向书架。一本旧书发出蓝光。她伸手触碰书脊。"
        ))
        prompt = result["prompt"]
        self.assertIn(f"第 1 格：{storyboard.panel_directive(0, 4)}，女孩推门进入书店", prompt)
        self.assertIn(f"第 4 格：{storyboard.panel_directive(3, 4)}，她伸手触碰书脊", prompt)
        self.assertNotIn("故事：", prompt)

    def test_nine_panel_story_keeps_order_and_merges_overflow(self) -> None:
        actions = storyboard.panel_actions("一。二。三。四。五。六。七。八。九。十。", 9)
        self.assertEqual(len(actions), 9)
        self.assertEqual(actions[0], "一")
        self.assertEqual(actions[8], "九，十")
        result = storyboard.image_request(make_payload(
            grid_setting=json.dumps({"rows": 3, "cols": 3, "cell_ratio": "1:1"}),
            prompt="一。二。三。四。五。六。七。八。九。",
        ))
        self.assertIn("精确 3 行 3 列，共 9 个等大画格", result["prompt"])
        self.assertIn("第 9 格：", result["prompt"])

    def test_single_prompt_is_truncated_to_the_limit(self) -> None:
        result = storyboard.single_prompt(
            "长" * (storyboard.PROMPT_MAX_CHARS + 200), 2, 2
        )
        self.assertEqual(len(result), storyboard.PROMPT_MAX_CHARS)

    def test_invalid_requests_are_rejected_before_scheduling(self) -> None:
        cases = [
            ("empty prompt", make_payload(prompt="  "), "user_prompt"),
            ("invalid reference", make_payload(references=[
                "https://assets.test/one.png", 123
            ]), "reference_image_2"),
            (
                "six by six",
                make_payload(grid_setting=json.dumps({
                    "rows": 6, "cols": 6, "cell_ratio": "16:9",
                })),
                "1–5 行列",
            ),
            (
                "single panel",
                make_payload(grid_setting=json.dumps({
                    "rows": 1, "cols": 1, "cell_ratio": "1:1",
                })),
                "至少需要两格",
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

    def test_production_h3_template_binds_single_prompt_and_references(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        request = storyboard.image_request(make_payload(references=[
            f"https://assets.test/{index}.png" for index in range(4)
        ]))
        spec = manager.spec_for("image", "minimax", request)
        upload = AsyncMock(side_effect=[f"image-{index}.png" for index in range(4)])
        workflow = asyncio.run(manager.render(spec, request, upload))

        self.assertEqual(workflow["43"]["inputs"]["value"], request["prompt"])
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
    async def test_single_generation_is_mapped_to_storyboard_output(self) -> None:
        request = self.json_request(make_payload())
        background = BackgroundTasks()
        manager = WorkflowManager(ROOT / "config.yaml")
        with (
            patch.object(proxy, "storyboard_local_enabled", return_value=True),
            patch.object(proxy, "ComfyUIClient", StoryboardPngClient),
            patch.object(proxy, "manager", manager),
            patch.object(manager, "spec_for", wraps=manager.spec_for) as spec_for,
        ):
            response = await proxy.run_vibe_dag(
                storyboard.DAG_ID, request, background
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                spec_for.call_args.args[:2], ("image", "storyboard")
            )
            run_id = json.loads(response.body)["data"]["run_id"]
            await background()

        task = proxy.store.get(run_id)
        self.assertIsNotNone(task)
        self.assertEqual(task.status, "success")
        self.assertEqual(task.vibe_dag_id, storyboard.DAG_ID)
        self.assertEqual(task.provider_task_id, "storyboard-1")
        self.assertEqual(len(task.file_ids), 1)

        # 单次生成：一次提交、一次等待、只上传原始参考图。
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertEqual(len(FakeComfyUIClient.wait_calls), 1)
        self.assertEqual(len(FakeComfyUIClient.upload_calls), 1)
        _, _, submitted = FakeComfyUIClient.submit_calls[0]
        self.assertIn("一张 2×2 分镜排版图，精确 2 行 2 列，共 4 个等大画格", submitted["43"]["inputs"]["value"])
        self.assertIn("故事：同一房间、同一人物的四个连续镜头", submitted["43"]["inputs"]["value"])
        prefixes = [
            node["inputs"]["filename_prefix"]
            for node in submitted.values()
            if node.get("class_type") == "SaveImage"
        ]
        self.assertGreaterEqual(len(prefixes), 1)
        self.assertTrue(all(run_id in prefix for prefix in prefixes))
        self.assertTrue(all(prefix.endswith("-storyboard") for prefix in prefixes))
        self.assertEqual({call[2] for call in FakeComfyUIClient.wait_calls}, {"image"})

        stored_file = proxy.store.get_file(task.file_ids[0])
        self.assertIsNotNone(stored_file)
        self.assertTrue(stored_file.path.is_file())
        self.assertEqual(png_size(stored_file.path), (1, 1))

        query_response = await proxy.query_vibe_dag(run_id, self.json_request({}))
        data = json.loads(query_response.body)["data"]
        self.assertEqual(data["status"], "finished")
        self.assertEqual(data["asset_outputs"][0]["key"], storyboard.OUTPUT_KEY)
        self.assertIn(task.file_ids[0], data["asset_outputs"][0]["url"])

    async def test_submission_unknown_uses_main_flow_reconciliation(self) -> None:
        task = self.new_task()
        payload = storyboard.image_request(make_payload())
        payload["extra_storyboard"] = {"should_not_be_rendered": True}
        spec = proxy.manager.spec_for("image", "storyboard", payload)
        FakeComfyUIClient.submit_unknown = True
        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy.manager, "render", wraps=proxy.manager.render) as render,
            patch.object(proxy, "_record_timing", wraps=proxy._record_timing) as record,
        ):
            await proxy.process_task(
                task.id, "image", "minimax", payload, spec
            )

        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.provider_task_id, FakeComfyUIClient.prompt_id)
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertGreaterEqual(len(FakeComfyUIClient.find_calls), 1)
        self.assertEqual(len(FakeComfyUIClient.wait_calls), 1)
        rendered_payload = render.await_args.args[1]
        self.assertFalse(any(key.endswith("_storyboard") for key in rendered_payload))
        phases = [call.args[1] for call in record.call_args_list]
        self.assertEqual(phases[:3], ["prepare", "submit", "reconcile"])
        self.assertIn("queue_execute", phases)
        self.assertIn("output_download", phases)

    async def test_invalid_grid_returns_vibe_error_without_background_work(self) -> None:
        payload = make_payload(grid_setting=json.dumps({
            "rows": 6, "cols": 6, "cell_ratio": "16:9",
        }))
        background = BackgroundTasks()
        with patch.object(proxy, "storyboard_local_enabled", return_value=True):
            response = await proxy.run_vibe_dag(
                storyboard.DAG_ID, self.json_request(payload), background
            )
        body = json.loads(response.body)
        self.assertEqual(body["base_resp"]["status_code"], 400)
        self.assertIn("1–5", body["base_resp"]["status_msg"])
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

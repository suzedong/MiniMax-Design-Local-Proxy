from __future__ import annotations

import asyncio
import base64
import copy
import errno
import hashlib
import io
import json
import logging
import os
import runpy
import sqlite3
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi import BackgroundTasks, Request
from fastapi.responses import Response
from PIL import Image
from proxy_state_support import (
    _CONFIG,
    MAX_INPUT_REDIRECTS,
    ROOT,
    AsyncChunks,
    ComfyUIError,
    ComfyUIExecutionError,
    ComfyUIInstancePool,
    ComfyUISubmissionUnknown,
    FakeComfyUIClient,
    ProxyStateTestCase,
    RealComfyUIClient,
    TaskStore,
    WorkflowError,
    WorkflowManager,
    compatible_object_info,
    load_clear_journal,
    make_comfy_file,
    proxy,
    request_fingerprint,
    request_parameters,
    save_clear_journal,
)

import design_vibe
from image_outpaint import OutpaintGeometry


class PanoramaSeamClient(FakeComfyUIClient):
    """返回左右边缘不一致的 2:1 PNG，用于验证全景接缝后处理。"""

    async def wait_for_result(
        self,
        prompt_id: str,
        output_kind: str,
        output_dir: Path,
        *,
        deadline: float | None = None,
        phase_observer=None,
    ) -> list[Any]:
        type(self).wait_calls.append((self.base_url, prompt_id, output_kind))
        image = Image.new("RGB", (320, 160), (0, 128, 0))
        image.paste(Image.new("RGB", (40, 160), (220, 20, 20)), (0, 0))
        image.paste(Image.new("RGB", (40, 160), (20, 20, 220)), (280, 0))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return [
            make_comfy_file(
                output_dir, f"{prompt_id}.png", buffer.getvalue(), "image/png"
            )
        ]


class RequestGuardTests(IsolatedAsyncioTestCase):
    async def call_guard(
        self,
        headers: list[tuple[bytes, bytes]] | None = None,
        *,
        enabled: bool = True,
        allowed_hosts: set[str] | None = None,
        allowed_origins: set[str] | None = None,
    ) -> int:
        async def downstream(scope, receive, send) -> None:
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        app = proxy.LoopbackRequestGuardMiddleware(
            downstream,
            enabled=enabled,
            allowed_hosts=allowed_hosts or {"127.0.0.1:8787", "localhost:8787"},
            allowed_origins=allowed_origins
            or {
                "http://127.0.0.1:8787",
                "http://localhost:8787",
                "http://cloud.test:80",
            },
        )
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/__proxy/health",
            "headers": headers
            if headers is not None
            else [(b"host", b"127.0.0.1:8787")],
        }
        messages = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message) -> None:
            messages.append(message)

        await app(scope, receive, send)
        return next(
            message["status"]
            for message in messages
            if message["type"] == "http.response.start"
        )

    async def test_allows_none_same_origin_and_configured_cloud_origin(self) -> None:
        for origin in (None, b"http://127.0.0.1:8787", b"http://localhost:8787", b"http://cloud.test"):
            headers = [(b"host", b"127.0.0.1:8787")]
            if origin is not None:
                headers.append((b"origin", origin))
            self.assertEqual(await self.call_guard(headers), 204)
        self.assertEqual(
            await self.call_guard([(b"host", b"LOCALHOST:8787")]),
            204,
        )

    async def test_rejects_missing_duplicate_and_invalid_hosts(self) -> None:
        invalid_headers = [
            [],
            [(b"host", b"evil.test:8787")],
            [(b"host", b"127.0.0.1:8787.evil.test")],
            [(b"host", b"127.0.0.1:8787@evil.test")],
            [
                (b"host", b"127.0.0.1:8787"),
                (b"host", b"evil.test:8787"),
            ],
        ]
        for headers in invalid_headers:
            with self.subTest(headers=headers):
                self.assertEqual(await self.call_guard(headers), 400)

    async def test_rejects_cross_site_malformed_and_duplicate_origins(self) -> None:
        invalid_origins = [
            b"https://evil.test",
            b"null",
            b"http://127.0.0.1:8787.evil.test",
            b"not-a-url",
            b"http://127.0.0.1:8787/path",
        ]
        for origin in invalid_origins:
            with self.subTest(origin=origin):
                status = await self.call_guard(
                    [(b"host", b"127.0.0.1:8787"), (b"origin", origin)]
                )
                self.assertEqual(status, 403)
        self.assertEqual(
            await self.call_guard(
                [
                    (b"host", b"127.0.0.1:8787"),
                    (b"origin", b"http://127.0.0.1:8787"),
                    (b"origin", b"https://evil.test"),
                ]
            ),
            403,
        )

    def test_safe_log_path_strips_query_and_newlines(self) -> None:
        self.assertEqual(
            proxy.safe_log_path(
                "http://comfy.test:8188/history/task-1?token=secret\n"
            ),
            "/history/task-1",
        )

    async def test_rejection_logs_reason_host_and_normalized_origin(self) -> None:
        with self.assertLogs("proxy.guards", level="WARNING") as captured:
            status = await self.call_guard(
                [
                    (b"host", b"127.0.0.1:8787"),
                    (b"origin", b"https://evil.test"),
                ]
            )
        self.assertEqual(status, 403)
        message = "\n".join(captured.output)
        self.assertIn("Design 拒绝", message)
        self.assertIn("path=/__proxy/health", message)
        self.assertIn("status=403", message)
        self.assertIn("reason=请求来源不在允许列表中", message)
        self.assertIn("host=127.0.0.1:8787", message)
        self.assertIn("origin=https://evil.test:443", message)

    async def test_explicit_origin_and_non_loopback_bypass(self) -> None:
        self.assertEqual(
            await self.call_guard(
                [(b"host", b"127.0.0.1:8787"), (b"origin", b"https://design.example")],
                allowed_origins={"https://design.example:443"},
            ),
            204,
        )
        self.assertEqual(
            await self.call_guard(
                [(b"host", b"evil.test"), (b"origin", b"https://evil.test")],
                enabled=False,
            ),
            204,
        )


class ProxyStartupTests(unittest.TestCase):
    def test_main_builds_uvicorn_server_with_existing_app(self) -> None:
        with (
            patch.dict(os.environ, {proxy.PROXY_MANAGED_LOGS_ENV: "0"}),
            patch("tasks.TaskStore"),
            patch("uvicorn.Server") as server,
        ):
            namespace = runpy.run_path(str(ROOT / "src" / "proxy.py"), run_name="__main__")

        server.assert_called_once()
        self.assertIs(server.call_args.args[0].app, namespace["app"])
        server.return_value.run.assert_called_once_with()


class ComfyServiceLabelTests(unittest.TestCase):
    def test_production_templates_map_to_stable_labels(self) -> None:
        cases = {
            "_ref_官方模板/H3/API/api_video_minimax_h3_t2v.json": "h3 t2v",
            "_ref_官方模板/H3/API/api_video_minimax_h3_i2v.json": "h3 i2v",
            "workflows/api_video_minimax_h3_i2v_first_last.json": "h3 i2v first-last",
            "workflows/api_video_minimax_h3_r2v_audio.json": "h3 r2v",
            "_ref_官方模板/H3/API/api_video_minimax_h3_multiframe_reference.json": "h3 multiframe",
            "workflows/api_video_minimax_h3_r2v_video.json": "h3 r2v video",
            "_ref_官方模板/H3/API/api_video_minimax_h3_fun_controlnet_union.json": "h3 control",
            "_ref_官方模板/H3/API/api_video_minimax_h3_i2v_continuation.json": "h3 continuation",
            "_ref_官方模板/H3/API/api_image_minimax_h3_image_t2i.json": "h3 t2i",
            "workflows/api_image_minimax_h3_image_edit_16.json": "h3 edit",
            "workflows/api_image_qwen_edit_2511_multiangle.json": "qwen multi-shot",
            "workflows/api_image_qwen_edit_2509_relight.json": "qwen relight",
            "workflows/api_image_seedvr2_upscale.json": "seedvr2 upscale",
            "workflows/api_image_birefnet_remove_background.json": "birefnet",
            "workflows/api_image_qwen_image_layered.json": "qwen layered",
            "workflows/api_image_qwen_edit_2511_inpaint.json": "qwen inpaint",
            "workflows/api_image_qwen_edit_2511_outpaint.json": "qwen outpaint",
            "workflows/api_image_qwen_2_1_panorama_outpaint.json": "qwen panorama",
            "_ref_官方模板/Music3/API/api_audio_minimax_music_3.json": "music3",
        }
        for template, expected in cases.items():
            with self.subTest(template=template):
                self.assertEqual(
                    proxy._comfy_service_label("image", {"template": template}, "minimax"),
                    expected,
                )

    def test_storyboard_unknown_template_and_missing_fallbacks(self) -> None:
        self.assertEqual(
            proxy._comfy_service_label(
                "image",
                {"template": "workflows/api_image_minimax_h3_image_edit_16.json"},
                "minimax",
                payload={"prompt": "cat", "_storyboard": {"frames": []}},
            ),
            "storyboard",
        )
        self.assertEqual(
            proxy._comfy_service_label(
                "image",
                {"template": "workflows/api_custom.json"},
                "minimax",
            ),
            "custom",
        )
        self.assertEqual(proxy._comfy_service_label("image", {"template": "image.json"}, "minimax"), "image")
        self.assertEqual(proxy._comfy_service_label("image", {}, "minimax"), "minimax")
        self.assertEqual(proxy._comfy_service_label("video", None, None), "video")
        self.assertEqual(proxy._comfy_service_label("image", None, None, workflow_provider="storyboard"), "storyboard")


class ProxyStateTests(ProxyStateTestCase):
    async def test_request_guard_applies_to_health_tasks_files_and_passthrough(self) -> None:
        cases = [
            ("GET", "/__proxy/health"),
            ("POST", "/__proxy/shutdown"),
            ("POST", "/api/v1/video/minimax-v3/generate"),
            ("GET", "/__proxy/files/missing"),
            ("GET", "/api/v1/credit/wallet"),
        ]
        for method, path in cases:
            with self.subTest(method=method, path=path):
                status, body, _ = await self.asgi_call(
                    proxy.app,
                    [b""],
                    path,
                    headers=[(b"origin", b"https://evil.test")],
                    method=method,
                )
                self.assertEqual(status, 403)
                payload = json.loads(body)
                self.assertEqual(payload["base_resp"]["status_code"], 403)

        status, _, _ = await self.asgi_call(
            proxy.app,
            [b""],
            "/__proxy/health",
            headers=[(b"host", b"evil.test:8787")],
            method="GET",
        )
        self.assertEqual(status, 400)
        status, _, _ = await self.asgi_call(
            proxy.app,
            [b""],
            "/__proxy/health",
            headers=[(b"origin", b"http://cloud.test")],
            method="GET",
        )
        self.assertEqual(status, 200)
        status, _, _ = await self.asgi_call(
            proxy.app, [b""], "/__proxy/files/missing", method="GET"
        )
        self.assertEqual(status, 404)

    async def test_local_shutdown_validates_loopback_token_and_server(self) -> None:
        old_token = proxy.PROCESS_START_TOKEN
        old_server = getattr(proxy.app.state, "uvicorn_server", None)
        self.addCleanup(setattr, proxy, "PROCESS_START_TOKEN", old_token)
        self.addCleanup(setattr, proxy.app.state, "uvicorn_server", old_server)
        proxy.PROCESS_START_TOKEN = 123456789
        http_server = MagicMock()
        http_server.should_exit = False
        proxy.app.state.uvicorn_server = http_server
        headers = [(b"x-proxy-process-token", b"123456789")]

        status, body, _ = await self.asgi_call(
            proxy.app, [b""], "/__proxy/shutdown", headers=headers, method="POST"
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["stopping"])
        self.assertTrue(http_server.should_exit)

        http_server.should_exit = False
        status, _, _ = await self.asgi_call(
            proxy.app,
            [b""],
            "/__proxy/shutdown",
            headers=[(b"x-proxy-process-token", b"wrong")],
            method="POST",
        )
        self.assertEqual(status, 403)
        self.assertFalse(http_server.should_exit)

        request = Request(
            {
                "type": "http",
                "app": proxy.app,
                "client": ("192.0.2.10", 12345),
                "headers": headers,
            }
        )
        response = await proxy.shutdown_proxy(request)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(http_server.should_exit)

        proxy.app.state.uvicorn_server = None
        status, _, _ = await self.asgi_call(
            proxy.app, [b""], "/__proxy/shutdown", headers=headers, method="POST"
        )
        self.assertEqual(status, 503)

    def test_existing_database_adds_prompt_column(self) -> None:
        database_path = Path(self.temp.name) / "legacy.sqlite3"
        connection = sqlite3.connect(database_path)
        connection.execute(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                provider TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                provider_task_id TEXT,
                error TEXT,
                fingerprint TEXT NOT NULL,
                instance_url TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO tasks(
                id, kind, provider, status, created_at, updated_at, fingerprint, instance_url
            ) VALUES ('legacy', 'image', 'minimax', 'success', 1, 2, 'legacy-fp', '8000')
            """
        )
        connection.commit()
        connection.close()

        store = TaskStore(Path(self.temp.name) / "generated", database_path)
        try:
            columns = {
                row[1] for row in store._conn.execute("PRAGMA table_info(tasks)")
            }
            self.assertIn("prompt", columns)
            self.assertIn("vibe_dag_id", columns)
            legacy = store.get("legacy")
            self.assertIsNone(legacy.prompt)
            self.assertIsNone(legacy.vibe_dag_id)
        finally:
            store.close()

    def test_vibe_dag_id_survives_reopen(self) -> None:
        database_path = Path(self.temp.name) / "vibe.sqlite3"
        store = TaskStore(Path(self.temp.name) / "generated", database_path)
        task, created = store.get_or_create(
            "image",
            "minimax",
            "relight-fingerprint",
            vibe_dag_id=design_vibe.RELIGHT_DAG_ID,
        )
        self.assertTrue(created)
        store.close()

        store = TaskStore(Path(self.temp.name) / "generated", database_path)
        try:
            restored = store.get(task.id)
            self.assertEqual(restored.vibe_dag_id, design_vibe.RELIGHT_DAG_ID)
        finally:
            store.close()

    async def test_sqlite_round_trip_and_idempotent_completion(self) -> None:
        task = self.new_task("video", "minimax_v3", prompt="湖面上的小船")
        proxy.store.set_instance(task.id, "http://comfy-0.test")
        proxy.store.mark_submitting(task.id)
        proxy.store.mark_running(task.id, "prompt-video", "http://comfy-0.test")
        output = make_comfy_file(self.output_dir, "boat.mp4", b"video-bytes", "video/mp4")
        proxy.store.complete(task.id, [output], "prompt-video")
        first = proxy.store.get(task.id)
        first_file_id = first.file_ids[0]
        proxy.store.complete(
            task.id,
            [make_comfy_file(self.output_dir, "other.mp4", b"other", "video/mp4")],
            "prompt-video",
        )
        self.assertEqual(first_file_id, proxy.store.get(task.id).file_ids[0])

        proxy.store.close()
        proxy.store = TaskStore(Path(self.temp.name) / "generated", Path(self.temp.name) / "state.sqlite3")
        restored = proxy.store.get(task.id)
        self.assertEqual(restored.status, "success")
        self.assertEqual(restored.prompt, "湖面上的小船")
        self.assertEqual(restored.provider_task_id, "prompt-video")
        self.assertEqual(restored.instance_url, "http://comfy-0.test")
        stored = proxy.store.get_file(first_file_id)
        self.assertEqual(stored.path.read_bytes(), b"video-bytes")
        served = await proxy.serve_generated_file(first_file_id)
        self.assertEqual(served.status_code, 200)
        result = await proxy.query_video_task(task.id, None)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["file_id"], first_file_id)

    async def test_nonterminal_states_keep_client_protocol_pending(self) -> None:
        task = self.new_task()
        for status in ("submitting", "running", "unknown"):
            if status == "submitting":
                proxy.store.mark_submitting(task.id)
            elif status == "running":
                proxy.store.mark_running(task.id, "prompt-image", "http://comfy-0.test")
            else:
                proxy.store.mark_unknown(task.id, "checking")
            result = await proxy.query_image_task("minimax", task.id, None)
            self.assertEqual(result["status"], "pending")
        proxy.store.complete(
            task.id,
            [make_comfy_file(self.output_dir, "image.png", b"png", "image/png")],
            "prompt-image",
        )
        result = await proxy.query_image_task("minimax", task.id, None)
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["image_urls"]), 1)
        self.assertEqual(result["provider_task_id"], "prompt-image")

    def test_concurrent_fingerprint_and_terminal_release(self) -> None:
        def create():
            return proxy.store.get_or_create("image", "minimax", "same-fingerprint")

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: create(), range(16)))
        self.assertEqual(sum(created for _, created in results), 1)
        self.assertEqual(len({task.id for task, _ in results}), 1)
        task = results[0][0]
        duplicate, created = create()
        self.assertFalse(created)
        self.assertEqual(duplicate.id, task.id)
        proxy.store.mark_submitting(task.id)
        self.assertFalse(create()[1])
        proxy.store.mark_running(task.id, "prompt-active", "http://comfy-0.test")
        self.assertFalse(create()[1])
        proxy.store.mark_unknown(task.id, "checking")
        self.assertFalse(create()[1])

        proxy.store.complete(task.id, [], "prompt-complete")
        regenerated, created = create()
        self.assertTrue(created)
        self.assertNotEqual(regenerated.id, task.id)
        proxy.store.fail(regenerated.id, "failed")
        after_failure, created = create()
        self.assertTrue(created)
        self.assertNotEqual(after_failure.id, regenerated.id)

    async def test_recent_tasks_include_prompt_and_remain_bounded(self) -> None:
        old_task, _ = proxy.store.get_or_create(
            "image", "minimax", "old-task", prompt="旧提示", params="1:1 · 1K"
        )
        proxy.store.complete(old_task.id, [], "old-provider-task")
        new_task, _ = proxy.store.get_or_create(
            "video", "minimax_v3", "new-task", prompt="新提示", params="16:9 · 8s"
        )
        proxy.store.fail(new_task.id, "明确错误")

        recent = (await proxy.recent_tasks(1))["tasks"]
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["prompt"], "新提示")
        self.assertEqual(recent[0]["params"], "16:9 · 8s")
        self.assertEqual(recent[0]["error"], "明确错误")
        self.assertEqual((await proxy.recent_tasks(50))["tasks"][1]["prompt"], "旧提示")
        self.assertEqual((await proxy.recent_tasks(50))["tasks"][1]["params"], "1:1 · 1K")
        for limit, expected in ((0, 1), (51, 50), (-1, 1), (100, 50)):
            with self.subTest(limit=limit), patch.object(
                proxy.store, "recent", return_value=[]
            ) as recent_call:
                await proxy.recent_tasks(limit)
            recent_call.assert_called_once_with(expected)

    def test_request_parameters_summarize_media_options(self) -> None:
        self.assertEqual(
            request_parameters(
                "image",
                {
                    "size": "1776x2368",
                    "resolution": "2k",
                    "image_paths": ["https://assets.test/ref.png"],
                    "seed": 7,
                },
            ),
            "3:4 · 1776×2368 · 2K · 1 图 · seed 7",
        )
        self.assertEqual(
            request_parameters(
                "video", {"aspect_ratio": "16:9", "duration": 5, "fps": 24}
            ),
            "16:9 · 5s · 24fps",
        )
        self.assertEqual(request_parameters("audio", {}), "")

    def test_schedule_dedupes_and_fingerprint_semantics(self) -> None:
        payload_a = {"prompt": "boat", "size": {"width": 1024, "height": 1024}}
        payload_b = {"size": {"height": 1024, "width": 1024}, "prompt": "boat"}
        with patch.object(proxy.manager, "spec_for", return_value={"spec": True}):
            first_bg, second_bg = BackgroundTasks(), BackgroundTasks()
            first = proxy.schedule_generation("image", "minimax", payload_a, first_bg)
            second = proxy.schedule_generation("image", "minimax", payload_b, second_bg)
            self.assertEqual(first["task_id"], second["task_id"])
            self.assertEqual(proxy.store.get(first["task_id"]).prompt, "boat")
            self.assertEqual(len(first_bg.tasks), 1)
            self.assertEqual(len(second_bg.tasks), 0)
            proxy.store.complete(first["task_id"], [], "prompt-done")
            third = proxy.schedule_generation("image", "minimax", payload_a, BackgroundTasks())
            self.assertNotEqual(first["task_id"], third["task_id"])

        self.assertEqual(
            request_fingerprint("image", "minimax", payload_a),
            request_fingerprint("image", "minimax", payload_b),
        )
        changed_url = dict(payload_a, image="https://example.test/a?x=1")
        self.assertNotEqual(
            request_fingerprint("image", "minimax", payload_a),
            request_fingerprint("image", "minimax", changed_url),
        )
        self.assertNotEqual(
            request_fingerprint("image", "minimax", {"images": ["a", "b"]}),
            request_fingerprint("image", "minimax", {"images": ["b", "a"]}),
        )
        self.assertNotEqual(
            request_fingerprint("image", "minimax", {"prompt": "boat"}),
            request_fingerprint("image", "minimax", {"prompt": "boat", "seed": 1}),
        )

    async def test_real_client_finds_client_id_and_classifies_timeout(self) -> None:
        prompt_entry = [1, "prompt-history", {}, {"client_id": "comfy-recover"}, []]
        queue_entries = []

        def history_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/queue":
                return httpx.Response(
                    200, json={"queue_running": queue_entries, "queue_pending": []}
                )
            if request.url.path == "/history":
                return httpx.Response(200, json={"prompt-history": {"prompt": prompt_entry}})
            return httpx.Response(404)

        client = RealComfyUIClient(_CONFIG["comfyui"] | {"base_url": "http://comfy.test"})
        await client._client.aclose()
        client._client = httpx.AsyncClient(
            transport=httpx.MockTransport(history_handler), base_url=client.base_url
        )
        async with client:
            self.assertEqual(await client.find_prompt_id("comfy-recover"), "prompt-history")
            queue_entries.append(
                [1, "prompt-queue", {}, {"client_id": "comfy-recover"}, []]
            )
            self.assertEqual(await client.find_prompt_id("comfy-recover"), "prompt-queue")

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("response lost", request=request)

        client = RealComfyUIClient(_CONFIG["comfyui"] | {"base_url": "http://comfy.test"})
        await client._client.aclose()
        client._client = httpx.AsyncClient(
            transport=httpx.MockTransport(timeout_handler), base_url=client.base_url
        )
        async with client:
            with self.assertRaises(ComfyUISubmissionUnknown):
                await client.submit({}, "comfy-timeout")

    async def test_submit_non_object_json_is_submission_unknown(self) -> None:
        for payload in ([], None):
            with self.subTest(payload=payload):
                def handler(request: httpx.Request) -> httpx.Response:
                    return httpx.Response(200, json=payload)

                client = RealComfyUIClient(_CONFIG["comfyui"] | {"base_url": "http://comfy.test"})
                await client._client.aclose()
                client._client = httpx.AsyncClient(
                    transport=httpx.MockTransport(handler), base_url=client.base_url
                )
                async with client:
                    with self.assertRaises(ComfyUISubmissionUnknown):
                        await client.submit({}, "comfy-non-object")

    async def test_submit_node_errors_are_definitive_failures(self) -> None:
        def node_error_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json={"prompt_id": None, "node_errors": {"14": {"errors": ["bad"]}}}
            )

        client = RealComfyUIClient(_CONFIG["comfyui"] | {"base_url": "http://comfy.test"})
        await client._client.aclose()
        client._client = httpx.AsyncClient(
            transport=httpx.MockTransport(node_error_handler), base_url=client.base_url
        )
        async with client:
            with self.assertRaises(ComfyUIError) as caught:
                await client.submit({}, "comfy-node-error")
        self.assertNotIsInstance(caught.exception, ComfyUISubmissionUnknown)

    async def test_workflow_rejection_logs_request_and_reason(self) -> None:
        request = self.json_request({"prompt": "test"})
        request.scope["path"] = "/api/v2/image/minimax/generate"
        with (
            patch.object(
                proxy.manager,
                "spec_for",
                side_effect=WorkflowError("未知测试模板"),
            ),
            self.assertLogs("h3-comfy-proxy", level="WARNING") as captured,
        ):
            response = proxy.schedule_generation(
                "image",
                "minimax",
                {"prompt": "test"},
                BackgroundTasks(),
                request=request,
            )
        self.assertEqual(response.status_code, 503)
        message = "\n".join(captured.output)
        self.assertIn("Design 拒绝", message)
        self.assertIn("path=/api/v2/image/minimax/generate", message)
        self.assertIn("reason=workflow_spec", message)
        self.assertIn("kind=image provider=minimax", message)
        self.assertIn("detail=未知测试模板", message)

    async def test_cloud_forward_logs_reason_status_and_path_without_query(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"base_resp": {"status_code": 0}})

        cloud = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(cloud.aclose)
        proxy.app.state.cloud_client = cloud
        request = self.json_request({})
        request.scope["path"] = "/api/v1/credit/wallet"
        request.scope["query_string"] = b"token=secret&device_id=private"
        with self.assertLogs("h3-comfy-proxy", level="INFO") as captured:
            response = await proxy.forward(request, reason="unit_test_passthrough")
        self.assertEqual(response.status_code, 200)
        async for _ in response.body_iterator:
            pass
        message = "\n".join(captured.output)
        self.assertIn("Design 云端转发", message)
        self.assertIn("method=POST path=/api/v1/credit/wallet", message)
        self.assertIn("reason=unit_test_passthrough", message)
        self.assertIn("status=200", message)
        self.assertIn("duration_ms=", message)
        self.assertNotIn("token=secret", message)
        self.assertNotIn("device_id=private", message)

    async def test_comfy_api_logs_task_path_status_and_poll_level(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/prompt":
                return httpx.Response(
                    200, json={"prompt_id": "prompt-log", "node_errors": {}}
                )
            if request.url.path == "/history/prompt-log":
                return httpx.Response(200, json={})
            if request.url.path == "/object_info":
                return httpx.Response(500, text="test failure")
            return httpx.Response(404)

        client = await self.download_client(handler)
        client.task_id = "task-log"
        async with client:
            with self.assertLogs(
                "h3-comfy-proxy.comfy", level="DEBUG"
            ) as captured:
                await client._request(
                    "GET",
                    "/history/prompt-log",
                    params={"token": "secret"},
                )
                prompt_id = await client.submit({}, "client-log")
                with self.assertRaises(ComfyUIError):
                    await client._request("GET", "/object_info")
        self.assertEqual(prompt_id, "prompt-log")
        messages = [record.getMessage() for record in captured.records]
        history = next(item for item in messages if "path=/history/prompt-log" in item)
        prompt = next(item for item in messages if "path=/prompt" in item)
        failure = next(item for item in messages if "path=/object_info" in item)
        history_record = next(
            record
            for record in captured.records
            if "path=/history/prompt-log" in record.getMessage()
        )
        prompt_record = next(
            record
            for record in captured.records
            if "path=/prompt" in record.getMessage()
        )
        failure_record = next(
            record
            for record in captured.records
            if "path=/object_info" in record.getMessage()
        )
        self.assertEqual(history_record.levelno, logging.DEBUG)
        self.assertEqual(prompt_record.levelno, logging.INFO)
        self.assertEqual(failure_record.levelno, logging.WARNING)
        self.assertIn("task_id=task-log", history)
        self.assertIn("method=GET", history)
        self.assertIn("status=200", history)
        self.assertIn("duration_ms=", history)
        self.assertIn("task_id=task-log", prompt)
        self.assertIn("method=POST", prompt)
        self.assertIn("status=200", prompt)
        self.assertIn("status=500", failure)
        self.assertNotIn("token=secret", "\n".join(messages))

    async def test_empty_network_error_message_includes_exception_type(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("")

        client = await self.download_client(handler)
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "ConnectTimeout"):
                await client._request("GET", "/system_stats")

    async def test_recovery_with_prompt_id_never_resubmits(self) -> None:
        task = self.new_task()
        proxy.store.set_instance(task.id, "http://comfy-0.test")
        proxy.store.mark_submitting(task.id)
        proxy.store.mark_running(task.id, "prompt-existing", "http://comfy-0.test")
        with patch.object(proxy, "ComfyUIClient", FakeComfyUIClient):
            await proxy.recover_task(task.id)
        restored = proxy.store.get(task.id)
        self.assertEqual(restored.status, "success")
        self.assertEqual(restored.provider_task_id, "prompt-existing")
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(FakeComfyUIClient.object_info_calls, [])
        self.assertEqual(len(FakeComfyUIClient.wait_calls), 1)
        self.assertTrue(proxy.store.get_file(restored.file_ids[0]).path.is_file())
        self.assertEqual(sum(proxy.comfy_pool._active.values()), 0)
        self.assertEqual(proxy.metrics["completed"], 1)

    async def test_recovery_running_missing_prompt_fails_without_waiting(self) -> None:
        task = self.new_task()
        proxy.store.set_instance(task.id, "http://comfy-0.test")
        proxy.store.mark_running(task.id, "prompt-gone", "http://comfy-0.test")
        FakeComfyUIClient.prompt_exists_result = False
        with patch.object(proxy, "ComfyUIClient", FakeComfyUIClient):
            await proxy.recover_task(task.id)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "failed")
        self.assertIn("prompt-gone", result.error)
        self.assertEqual(FakeComfyUIClient.exists_calls, ["prompt-gone"])
        self.assertEqual(FakeComfyUIClient.wait_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.metrics["failed"], 1)

    async def test_recovery_unknown_hit_and_unconfirmed_miss(self) -> None:
        task = self.new_task()
        proxy.store.mark_submitting(task.id)
        proxy.store.mark_unknown(task.id, "submit response lost")
        FakeComfyUIClient.prompts[task.id] = "prompt-recovered"
        with patch.object(proxy, "ComfyUIClient", FakeComfyUIClient):
            await proxy.recover_task(task.id)
        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertEqual(proxy.store.get(task.id).provider_task_id, "prompt-recovered")
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(sum(proxy.comfy_pool._active.values()), 0)

        missing = self.new_task("video", "minimax_v3")
        proxy.store.mark_submitting(missing.id)
        proxy.store.mark_unknown(missing.id, "unknown")
        proxy.reconcile_seconds = 0
        with patch.object(proxy, "ComfyUIClient", FakeComfyUIClient):
            await proxy.recover_task(missing.id)
        self.assertEqual(proxy.store.get(missing.id).status, "unknown")
        self.assertIn("无法确认", proxy.store.get(missing.id).error)
        self.assertNotIn("未自动重试", proxy.store.get(missing.id).error)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.metrics["completed"], 1)
        self.assertEqual(proxy.metrics["failed"], 0)

    async def test_response_lost_then_late_success_only_submits_once(self) -> None:
        task = self.new_task()
        FakeComfyUIClient.submit_unknown = True
        FakeComfyUIClient.visible_after = 2
        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy.manager, "render", new=AsyncMock(return_value={"node": {}})),
        ):
            spec = proxy.manager.spec_for("image", "minimax", {})
            await proxy.process_task(task.id, task.kind, task.provider, {"prompt": "boat"}, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.provider_task_id, FakeComfyUIClient.prompt_id)
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertGreaterEqual(len(FakeComfyUIClient.find_calls), 2)
        submit_deadline = next(
            value for operation, value in FakeComfyUIClient.deadline_calls
            if operation == "submit"
        )
        wait_deadline = next(
            value for operation, value in FakeComfyUIClient.deadline_calls
            if operation == "wait"
        )
        find_deadlines = [
            value for operation, value in FakeComfyUIClient.deadline_calls
            if operation == "find"
        ]
        self.assertEqual(submit_deadline, wait_deadline)
        self.assertEqual(len(set(find_deadlines)), 1)
        self.assertLessEqual(find_deadlines[0], submit_deadline)

    async def test_seedream_erase_process_prepares_mask_before_render(self) -> None:
        source = "https://assets.test/source.png"
        payload = {
            "prompt": "请编辑图1，仅擦除<bbox>100 200 300 400</bbox>",
            "image_paths": [source],
            "model": proxy.SEEDREAM_REDRAW_MODEL,
        }
        task = self.new_task("image", "seedream")
        spec = proxy.manager.spec_for("image", "minimax", payload)
        render = AsyncMock(return_value={"node": {}})

        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy.manager, "render", new=render),
        ):
            await proxy.process_task(task.id, "image", "seedream", payload, spec)

        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertNotIn("erase_mask", payload)
        prepared = render.await_args.args[1]
        self.assertNotIn("<bbox>", prepared["prompt"])
        self.assertIn("把区域内的物体完整移除", prepared["prompt"])
        for key in ("erase_mask", "inpaint_canvas"):
            self.assertTrue(prepared[key].startswith("data:image/png;base64,"))
        self.assertEqual(prepared["image_paths"], [source])

    async def test_seedream_erase_retries_once_when_region_stays_black(self) -> None:
        source = "https://assets.test/source.png"
        payload = {
            "prompt": "请编辑图1，仅擦除<bbox>100 200 300 400</bbox>",
            "image_paths": [source],
            "model": proxy.SEEDREAM_REDRAW_MODEL,
        }
        image_bytes = FakeComfyUIClient.image_bytes
        prepared = await asyncio.to_thread(
            proxy.prepare_inpaint_payload, dict(payload), image_bytes, erase=True
        )
        canvas_bytes = base64.b64decode(prepared["inpaint_canvas"].split(",", 1)[1])
        buffer = io.BytesIO()
        with Image.open(io.BytesIO(image_bytes)) as sample:
            Image.new("RGB", sample.size, (180, 170, 160)).save(
                buffer, format="PNG"
            )
        repainted_bytes = buffer.getvalue()
        outputs = [canvas_bytes, repainted_bytes]
        written: list[str] = []

        async def wait_for_result(
            self,
            prompt_id,
            output_kind,
            output_dir,
            *,
            deadline=None,
            phase_observer=None,
        ):
            index = len(written)
            name = f"attempt-{index}.png"
            (output_dir / name).write_bytes(outputs[index])
            written.append(name)
            return [make_comfy_file(output_dir, name, outputs[index], "image/png")]

        workflow = {
            "9": {
                "class_type": "SaveImage",
                "inputs": {"images": ["8", 0], "filename_prefix": "qwen_inpaint"},
            },
            "16": {"class_type": "KSampler", "inputs": {"seed": 42}},
        }
        task = self.new_task("image", "seedream")
        spec = proxy.manager.spec_for("image", "minimax", payload)
        render = AsyncMock(return_value=copy.deepcopy(workflow))

        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy.manager, "render", new=render),
            patch.object(FakeComfyUIClient, "wait_for_result", new=wait_for_result),
        ):
            await proxy.process_task(task.id, "image", "seedream", payload, spec)

        stored = proxy.store.get(task.id)
        self.assertEqual(stored.status, "success")
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 2)
        self.assertEqual(written, ["attempt-0.png", "attempt-1.png"])
        retried = FakeComfyUIClient.submit_calls[1][2]
        self.assertEqual(
            retried["9"]["inputs"]["filename_prefix"],
            f"qwen_inpaint_{task.id}-retry1",
        )
        self.assertEqual(retried["16"]["inputs"]["seed"], 42 + 7919)

    async def test_seedream_erase_fails_when_retry_region_still_black(self) -> None:
        source = "https://assets.test/source.png"
        payload = {
            "prompt": "请编辑图1，仅擦除<bbox>100 200 300 400</bbox>",
            "image_paths": [source],
            "model": proxy.SEEDREAM_REDRAW_MODEL,
        }
        prepared = await asyncio.to_thread(
            proxy.prepare_inpaint_payload,
            dict(payload),
            FakeComfyUIClient.image_bytes,
            erase=True,
        )
        canvas_bytes = base64.b64decode(prepared["inpaint_canvas"].split(",", 1)[1])

        async def wait_for_result(
            self,
            prompt_id,
            output_kind,
            output_dir,
            *,
            deadline=None,
            phase_observer=None,
        ):
            name = "attempt.png"
            (output_dir / name).write_bytes(canvas_bytes)
            return [make_comfy_file(output_dir, name, canvas_bytes, "image/png")]

        task = self.new_task("image", "seedream")
        spec = proxy.manager.spec_for("image", "minimax", payload)
        render = AsyncMock(
            return_value={
                "9": {
                    "class_type": "SaveImage",
                    "inputs": {"filename_prefix": "qwen_inpaint"},
                }
            }
        )

        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy.manager, "render", new=render),
            patch.object(FakeComfyUIClient, "wait_for_result", new=wait_for_result),
        ):
            await proxy.process_task(task.id, "image", "seedream", payload, spec)

        stored = proxy.store.get(task.id)
        self.assertEqual(stored.status, "failed")
        self.assertIn("擦除未生效", stored.error or "")
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 2)

    async def test_seedream_redraw_process_prepares_mask_before_render(self) -> None:
        source = "https://assets.test/source.png"
        reference = "https://assets.test/reference.png"
        payload = {
            "prompt": "把电脑调亮一些<bbox>644 81 918 508</bbox>",
            "image_paths": [source, reference],
            "model": proxy.SEEDREAM_REDRAW_MODEL,
        }
        task = self.new_task("image", "seedream")
        spec = proxy.manager.spec_for("image", "minimax", payload)
        render = AsyncMock(return_value={"node": {}})

        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy.manager, "render", new=render),
        ):
            await proxy.process_task(task.id, "image", "seedream", payload, spec)

        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertIn("<bbox>", payload["prompt"])
        self.assertNotIn("erase_mask", payload)
        prepared = render.await_args.args[1]
        self.assertEqual(
            prepared["prompt"],
            "只修改画面中黑色方块区域：把电脑调亮一些。区域外的其他画面内容保持不变。",
        )
        for key in ("erase_mask", "inpaint_canvas"):
            self.assertTrue(prepared[key].startswith("data:image/png;base64,"))
        self.assertEqual(prepared["image_paths"], [source, reference])

    async def test_nano_outpaint_process_injects_mask_without_changing_fingerprint(self) -> None:
        canvas = "https://assets.test/outpaint-canvas.png"
        original = "https://assets.test/outpaint-original.png"
        payload = {
            "prompt": "扩展画布",
            "image_paths": [canvas],
            "org_input": original,
            "resolution": "2K",
        }
        fingerprint = request_fingerprint("image", "nano_banana", payload)
        parameters = request_parameters("image", payload)
        task = self.new_task("image", "nano_banana")
        spec = proxy.manager.spec_for("image", "nano_outpaint", payload)
        rendered_payload = {
            **payload,
            "erase_mask": "data:image/png;base64,bWFzaw==",
        }
        fetch = AsyncMock(side_effect=[b"canvas", b"original"])
        prepare = MagicMock(
            return_value=(rendered_payload, OutpaintGeometry(10, 20, 300, 200))
        )
        spec_for = MagicMock()
        render = AsyncMock(return_value={"node": {}})

        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(
                FakeComfyUIClient, "fetch_image_bytes", new=fetch, create=True
            ),
            patch.object(proxy, "prepare_outpaint_payload", new=prepare),
            patch.object(proxy.manager, "spec_for", spec_for),
            patch.object(proxy.manager, "render", new=render),
        ):
            await proxy.process_task(
                task.id,
                "image",
                "nano_banana",
                payload,
                spec,
                workflow_provider="nano_outpaint",
            )

        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertEqual(fetch.await_count, 2)
        prepare.assert_called_once_with(payload, b"canvas", b"original")
        spec_for.assert_not_called()
        self.assertIs(render.await_args.args[0], spec)
        self.assertIs(render.await_args.args[1], rendered_payload)
        self.assertEqual(payload["image_paths"], [canvas])
        self.assertNotIn("erase_mask", payload)
        self.assertEqual(
            request_fingerprint("image", "nano_banana", payload), fingerprint
        )
        self.assertEqual(request_parameters("image", payload), parameters)

    async def test_nano_outpaint_analysis_failure_marks_task_failed(self) -> None:
        canvas = "https://assets.test/outpaint-canvas.png"
        original = "https://assets.test/outpaint-original.png"
        payload = {
            "prompt": "扩展画布",
            "image_paths": [canvas],
            "org_input": original,
        }
        spec = proxy.manager.spec_for("image", "nano_outpaint", payload)
        render = AsyncMock(return_value={"node": {}})

        for mode in ("download_error", "unreliable_geometry"):
            with self.subTest(mode=mode):
                task, created = proxy.store.get_or_create(
                    "image", "nano_banana", f"fp-nano-outpaint-{mode}"
                )
                self.assertTrue(created)
                render.reset_mock()
                spec_for = MagicMock(return_value=spec)
                fetch = AsyncMock()
                if mode == "download_error":
                    fetch.side_effect = ComfyUIError("download failed")
                else:
                    fetch.return_value = b"image"
                prepare = MagicMock(return_value=None)

                with (
                    patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
                    patch.object(
                FakeComfyUIClient, "fetch_image_bytes", new=fetch, create=True
            ),
                    patch.object(proxy, "prepare_outpaint_payload", new=prepare),
                    patch.object(proxy.manager, "spec_for", spec_for),
                    patch.object(proxy.manager, "render", new=render),
                ):
                    await proxy.process_task(
                        task.id,
                        "image",
                        "nano_banana",
                        payload,
                        spec,
                        workflow_provider="nano_outpaint",
                    )

                self.assertEqual(proxy.store.get(task.id).status, "failed")
                spec_for.assert_not_called()
                render.assert_not_called()
                if mode == "download_error":
                    prepare.assert_not_called()
                else:
                    prepare.assert_called_once()

    async def test_fault_execution_error_retries_image_once(self) -> None:
        class RetryClient(FakeComfyUIClient):
            retry_submission_states: list[tuple[str, str | None]] = []

            async def submit(
                self, workflow: dict, client_id: str, *, deadline: float | None = None
            ) -> str:
                attempt = len(type(self).submit_calls) + 1
                await super().submit(workflow, client_id, deadline=deadline)
                if attempt == 2:
                    task = proxy.store.get(client_id)
                    assert task is not None
                    type(self).retry_submission_states.append(
                        (task.status, task.provider_task_id)
                    )
                return f"prompt-retry-{attempt}"

            async def wait_for_result(
                self,
                prompt_id: str,
                output_kind: str,
                output_dir: Path,
                *,
                deadline: float | None = None,
                phase_observer=None,
            ):
                if prompt_id == "prompt-retry-1":
                    raise ComfyUIExecutionError(
                        "ComfyUI 执行失败：节点 23:5: Fault failed: 2"
                    )
                return await super().wait_for_result(
                    prompt_id,
                    output_kind,
                    output_dir,
                    deadline=deadline,
                    phase_observer=phase_observer,
                )

        RetryClient.reset()
        RetryClient.retry_submission_states = []
        task = self.new_task()
        spec = proxy.manager.spec_for("image", "minimax", {})
        with patch.object(proxy, "ComfyUIClient", RetryClient):
            await proxy.process_task(task.id, "image", "minimax", {}, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.provider_task_id, "prompt-retry-2")
        self.assertEqual(len(RetryClient.submit_calls), 2)
        self.assertEqual(
            RetryClient.retry_submission_states,
            [("submitting", None)],
        )

    async def test_other_execution_error_is_not_retried(self) -> None:
        class FailingClient(FakeComfyUIClient):
            async def wait_for_result(
                self,
                prompt_id: str,
                output_kind: str,
                output_dir: Path,
                *,
                deadline: float | None = None,
                phase_observer=None,
            ):
                raise ComfyUIExecutionError(
                    "ComfyUI 执行失败：节点 23:5: shape mismatch"
                )

        FailingClient.reset()
        task = self.new_task()
        spec = proxy.manager.spec_for("image", "minimax", {})
        with patch.object(proxy, "ComfyUIClient", FailingClient):
            await proxy.process_task(task.id, "image", "minimax", {}, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "failed")
        self.assertIn("shape mismatch", result.error)
        self.assertEqual(len(FailingClient.submit_calls), 1)

    async def test_recovery_multi_instance_reconcile_shares_budget(self) -> None:
        class SplitRecoveryClient(FakeComfyUIClient):
            async def find_prompt_id(
                self,
                client_id: str,
                include_history: bool = True,
                timeout: float | None = None,
                *,
                deadline: float | None = None,
            ) -> str | None:
                type(self).find_calls.append(client_id)
                if deadline is not None:
                    type(self).deadline_calls.append(("find", deadline))
                if len(type(self).find_calls) == 1:
                    return None
                return "prompt-split-recovery"

        SplitRecoveryClient.reset()
        task = self.new_task()
        proxy.store.mark_submitting(task.id)
        proxy.store.mark_unknown(task.id, "submit response lost")
        with patch.object(proxy, "ComfyUIClient", SplitRecoveryClient):
            await proxy.recover_task(task.id)
        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertEqual(SplitRecoveryClient.submit_calls, [])
        self.assertGreaterEqual(len(SplitRecoveryClient.find_calls), 2)
        find_deadlines = [
            value for operation, value in SplitRecoveryClient.deadline_calls
            if operation == "find"
        ]
        wait_deadline = next(
            value for operation, value in SplitRecoveryClient.deadline_calls
            if operation == "wait"
        )
        self.assertEqual(len(set(find_deadlines)), 1)
        self.assertLessEqual(find_deadlines[0], wait_deadline)

    async def test_lifespan_pending_failure_and_recovery_cancellation(self) -> None:
        pending = self.new_task()
        async with proxy.lifespan(proxy.app):
            pass
        self.assertEqual(proxy.store.get(pending.id).status, "failed")
        self.assertIn("未自动重试", proxy.store.get(pending.id).error)

        running = self.new_task("video", "minimax_v3")
        proxy.store.set_instance(running.id, "http://comfy-0.test")
        proxy.store.mark_submitting(running.id)
        proxy.store.mark_running(running.id, "prompt-waiting", "http://comfy-0.test")
        FakeComfyUIClient.wait_event = asyncio.Event()
        with patch.object(proxy, "ComfyUIClient", FakeComfyUIClient):
            context = proxy.lifespan(proxy.app)
            await context.__aenter__()
            await asyncio.sleep(0.03)
            await context.__aexit__(None, None, None)
            self.assertEqual(proxy.store.get(running.id).status, "unknown")
            self.assertIn("待对账", proxy.store.get(running.id).error)
            FakeComfyUIClient.wait_event = None
            await proxy.recover_task(running.id)
        self.assertEqual(proxy.store.get(running.id).status, "success")

    async def test_compatibility_validation_missing_node_model_and_dynamic_schema(self) -> None:
        spec = proxy.manager.spec_for("image", "minimax", {})
        info = compatible_object_info()
        self.assertEqual(proxy.manager.compatibility_errors("image", spec, info), [])

        missing_node = copy.deepcopy(info)
        missing_node.pop("UNETLoader")
        errors = proxy.manager.compatibility_errors("image", spec, missing_node)
        self.assertTrue(any("缺少节点 UNETLoader" in error for error in errors))

        missing_model = copy.deepcopy(info)
        missing_model["UNETLoader"]["input"]["required"]["unet_name"] = [["other.safetensors"]]
        errors = proxy.manager.compatibility_errors("image", spec, missing_model)
        self.assertTrue(any("model.safetensors" in error for error in errors))

        dynamic_schema = copy.deepcopy(info)
        dynamic_schema["UNETLoader"]["input"]["required"]["unet_name"] = ["STRING"]
        self.assertEqual(
            proxy.manager.compatibility_errors("image", spec, dynamic_schema), []
        )

    async def test_music3_workflow_bindings_and_seed(self) -> None:
        spec = proxy.manager.spec_for("audio", "minimax", {})
        rendered = await proxy.manager.render(
            spec,
            {"prompt": "测试器乐", "lyrics": "", "seed": 77},
            AsyncMock(),
        )
        text_encode = rendered["37:13"]["inputs"]
        self.assertEqual(text_encode["caption"], "测试器乐")
        self.assertEqual(text_encode["lyrics"], "")
        self.assertEqual(text_encode["seed"], ["37:38", 0])
        self.assertEqual(text_encode["max_duration"], 60)
        self.assertEqual(text_encode["cfg_scale"], 1.7)
        self.assertEqual(text_encode["top_k"], 50)
        self.assertEqual(rendered["37:38"]["inputs"]["seed"], 77)
        self.assertEqual(rendered["37:9"]["inputs"]["seed"], ["37:38", 0])
        self.assertEqual(rendered["35"]["inputs"]["format"], "mp3")
        self.assertEqual(rendered["35"]["inputs"]["format.quality"], "V0")

        with patch("workflows.secrets.randbelow", return_value=12345):
            random_render = await proxy.manager.render(
                spec,
                {"prompt": "测试人声", "lyrics": "[Verse]\n测试歌词"},
                AsyncMock(),
            )
        self.assertEqual(random_render["37:38"]["inputs"]["seed"], 12345)
        self.assertEqual(
            random_render["37:13"]["inputs"]["lyrics"],
            "[Verse]\n测试歌词",
        )

    def test_audio_compatibility_requires_audio_output_and_music3_models(self) -> None:
        spec = proxy.manager.spec_for("audio", "minimax", {})
        info = compatible_object_info()
        self.assertEqual(proxy.manager.compatibility_errors("audio", spec, info), [])

        missing_output = copy.deepcopy(info)
        missing_output.pop("SaveAudioAdvanced")
        errors = proxy.manager.compatibility_errors("audio", spec, missing_output)
        self.assertTrue(any("SaveAudioAdvanced" in error for error in errors), errors)

        missing_model = copy.deepcopy(info)
        missing_model["UNETLoader"]["input"]["required"]["unet_name"] = [["other.safetensors"]]
        errors = proxy.manager.compatibility_errors("audio", spec, missing_model)
        self.assertTrue(
            any("minimax_music3_dit_fp16.safetensors" in error for error in errors),
            errors,
        )

    async def test_audio_history_output_download_and_persistence(self) -> None:
        outputs = {
            "35": {
                "audio": [
                    {"filename": "final.mp3", "subfolder": "audio", "type": "output"},
                    {"filename": "preview.mp3", "subfolder": "audio", "type": "temp"},
                    {"filename": "missing.mp3", "subfolder": "audio"},
                ]
            }
        }

        def download(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/view")
            self.assertEqual(request.url.params["filename"], "final.mp3")
            self.assertEqual(request.url.params["subfolder"], "audio")
            self.assertEqual(request.url.params["type"], "output")
            return httpx.Response(
                200,
                headers={"Content-Type": "audio/mpeg", "Content-Length": "6"},
                stream=httpx.ByteStream(b"MP3_OK"),
            )

        requests = []

        def record_download(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return download(request)

        client = await self.download_client(record_download)
        async with client:
            files = await client._download_outputs(outputs, self.output_dir)
            files = client._select_outputs(files, "audio")
        self.assertEqual(len(requests), 1)
        self.assertEqual(len(files), 1)
        self.assertEqual(Path(files[0].filename).suffix, ".mp3")
        self.assertEqual(files[0].media_type, "audio/mpeg")
        self.assertEqual(files[0].path.read_bytes(), b"MP3_OK")

        task = self.new_task("audio", "minimax")
        proxy.store.mark_running(task.id, "music-prompt", "http://comfy-0.test")
        proxy.store.complete(task.id, files, "music-prompt")
        stored = proxy.store.get(task.id)
        assert stored is not None
        indexed = proxy.store.get_file(stored.file_ids[0])
        assert indexed is not None
        self.assertEqual(indexed.path.suffix, ".mp3")
        result = await proxy.query_music_task(task.id, object())
        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["audio_url"],
            f"http://127.0.0.1:8787/__proxy/files/{indexed.id}",
        )
        response = await proxy.serve_generated_file(indexed.id)
        self.assertEqual(response.media_type, "audio/mpeg")
        self.assertEqual(Path(response.path).read_bytes(), b"MP3_OK")

    async def test_music_query_skips_missing_file_index_entries(self) -> None:
        task = self.new_task("audio", "minimax")
        output = make_comfy_file(self.output_dir, "song.mp3", b"MP3", "audio/mpeg")
        proxy.store.complete(task.id, [output], "music-partial-files")
        stored = proxy.store.get(task.id)
        assert stored is not None
        valid_id = stored.file_ids[0]
        stored.file_ids = ["missing-file", valid_id]

        with patch.object(proxy.store, "get", return_value=stored):
            result = await proxy.query_music_task(task.id, object())

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["base_resp"]["status_code"], 0)
        self.assertEqual(
            result["audio_url"],
            f"http://127.0.0.1:8787/__proxy/files/{valid_id}",
        )

    async def test_music_query_without_valid_files_remains_running(self) -> None:
        task = self.new_task("audio", "minimax")
        proxy.store.complete(task.id, [], "music-missing-files")
        stored = proxy.store.get(task.id)
        assert stored is not None
        stored.file_ids = ["missing-file-1", "missing-file-2"]

        with patch.object(proxy.store, "get", return_value=stored):
            result = await proxy.query_music_task(task.id, object())

        self.assertEqual(result["status"], "running")
        self.assertEqual(result["base_resp"]["status_code"], 0)
        self.assertNotIn("audio_url", result)

    async def test_preflight_single_flight_cache_and_health(self) -> None:
        class SlowClient(FakeComfyUIClient):
            gate = None
            started = None

            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                type(self).started.set()
                await type(self).gate.wait()
                return compatible_object_info()

        SlowClient.reset()
        SlowClient.gate = asyncio.Event()
        SlowClient.started = asyncio.Event()
        spec = proxy.manager.spec_for("image", "minimax", {})
        base_url = proxy.comfy_pool.urls[0]
        with patch.object(proxy, "ComfyUIClient", SlowClient):
            checks = [
                asyncio.create_task(proxy.preflight.ensure(base_url, "image", spec))
                for _ in range(3)
            ]
            await asyncio.wait_for(SlowClient.started.wait(), 1)
            await asyncio.sleep(0)
            self.assertEqual(len(SlowClient.object_info_calls), 1)
            SlowClient.gate.set()
            await asyncio.gather(*checks)
            await proxy.preflight.ensure(base_url, "image", spec)
            self.assertEqual(len(SlowClient.object_info_calls), 1)

            active = self.new_task()
            health = await proxy.health()
            self.assertEqual(health["active_tasks"], 1)
            self.assertEqual(health["pid"], os.getpid())
            self.assertEqual(health["project_root"], str(proxy.BASE_DIR))
            self.assertEqual(health["limits"]["max_request_body_bytes"], 128)
            self.assertEqual(health["limits"]["max_audio_bytes"], 33554432)
            self.assertEqual(health["limits"]["max_output_bytes"], 536870912)
            self.assertEqual(health["limits"]["max_output_files"], 32)
            self.assertEqual(
                health["limits"]["max_total_output_bytes"], 1073741824
            )
            self.assertEqual(health["preflight"][base_url]["status"], "passed")
            self.assertEqual(len(SlowClient.object_info_calls), 1)
            self.assertEqual(proxy.store.get(active.id).status, "pending")

            proxy.preflight.cache_seconds = 0
            await proxy.preflight.ensure(base_url, "image", spec)
            self.assertEqual(len(SlowClient.object_info_calls), 2)

    async def test_preflight_failure_backoff_limits_rechecks(self) -> None:
        class OfflineClient(FakeComfyUIClient):
            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                raise ComfyUIError("offline")

        OfflineClient.reset()
        spec = proxy.manager.spec_for("image", "minimax", {})
        base_url = proxy.comfy_pool.urls[0]
        with patch.object(proxy, "ComfyUIClient", OfflineClient):
            for _ in range(3):
                with self.assertRaises(ComfyUIError):
                    await proxy.preflight.ensure(base_url, "image", spec)
        self.assertEqual(OfflineClient.object_info_calls, [base_url])

    async def test_preflight_partial_template_failure_does_not_block_other_specs(self) -> None:
        class PartialClient(FakeComfyUIClient):
            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                return compatible_object_info()

        def compatibility(kind, spec, object_info):
            if kind == "video":
                return ["模拟视频模板缺节点"]
            return []

        PartialClient.reset()
        base_url = proxy.comfy_pool.urls[0]
        t2i = proxy.manager.spec_for("image", "minimax", {})
        broken = proxy.manager.spec_for("video", "minimax_v3", {})
        with (
            patch.object(proxy, "ComfyUIClient", PartialClient),
            patch.object(proxy.manager, "compatibility_errors", side_effect=compatibility),
        ):
            await proxy.preflight.ensure(base_url, "image", t2i)
            self.assertEqual(len(PartialClient.object_info_calls), 1)
            with self.assertRaises(ComfyUIError) as raised:
                await proxy.preflight.ensure(base_url, "video", broken)
            self.assertIn("模拟视频模板缺节点", str(raised.exception))
            self.assertEqual(len(PartialClient.object_info_calls), 1)

            # 缓存过期后，失败的其它模板不应阻止本模板重新确认
            proxy.preflight.cache_seconds = 0
            await proxy.preflight.ensure(base_url, "image", t2i)
            self.assertEqual(len(PartialClient.object_info_calls), 2)
            with self.assertRaises(ComfyUIError):
                await proxy.preflight.ensure(base_url, "video", broken)
            self.assertEqual(len(PartialClient.object_info_calls), 2)

    async def test_preflight_precedes_upload_and_post(self) -> None:
        class OrderedClient(FakeComfyUIClient):
            operations: list[str] = []

            async def object_info(self) -> dict[str, Any]:
                type(self).operations.append("preflight")
                return await super().object_info()

            async def upload_image(self, source) -> str:
                type(self).operations.append("upload")
                return await super().upload_image(source)

            async def submit(
                self,
                workflow: dict[str, Any],
                client_id: str,
                *,
                deadline: float | None = None,
            ) -> str:
                type(self).operations.append("submit")
                return await super().submit(workflow, client_id, deadline=deadline)

        OrderedClient.reset()
        OrderedClient.operations = []
        payload = {"image_paths": ["https://example.test/reference.png"]}
        spec = proxy.manager.spec_for("image", "minimax", payload)
        task = self.new_task()
        with patch.object(proxy, "ComfyUIClient", OrderedClient):
            await proxy.process_task(task.id, "image", "minimax", payload, spec)
        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertEqual(OrderedClient.operations[:3], ["preflight", "upload", "submit"])

    async def test_preflight_failure_fails_after_all_instances(self) -> None:
        class RejectingClient(FakeComfyUIClient):
            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                raise ComfyUIError("incompatible instance")

        RejectingClient.reset()
        task = self.new_task()
        spec = proxy.manager.spec_for("image", "minimax", {})
        with patch.object(proxy, "ComfyUIClient", RejectingClient):
            await proxy.process_task(task.id, "image", "minimax", {}, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "failed")
        self.assertIn("均未通过兼容性预检", result.error)
        self.assertIn("incompatible instance", result.error)
        self.assertEqual(
            {client.base_url for client in RejectingClient.clients},
            {"http://comfy-0.test", "http://comfy-1.test"},
        )
        self.assertEqual(RejectingClient.upload_calls, [])
        self.assertEqual(RejectingClient.submit_calls, [])

    async def test_preflight_failure_switches_to_next_instance(self) -> None:
        class PartlyOfflineClient(FakeComfyUIClient):
            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                if self.base_url == "http://comfy-0.test":
                    raise ComfyUIError("incompatible instance")
                return compatible_object_info()

        PartlyOfflineClient.reset()
        task = self.new_task()
        spec = proxy.manager.spec_for("image", "minimax", {})
        with patch.object(proxy, "ComfyUIClient", PartlyOfflineClient):
            await proxy.process_task(task.id, "image", "minimax", {}, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.instance_url, "http://comfy-1.test")
        self.assertEqual(
            [call[0] for call in PartlyOfflineClient.submit_calls],
            ["http://comfy-1.test"],
        )
        self.assertEqual(PartlyOfflineClient.upload_calls, [])

    async def test_prepare_upload_failure_closes_client_and_releases_instance(self) -> None:
        class UploadFailClient(FakeComfyUIClient):
            async def upload_image(self, source) -> str:
                type(self).upload_calls.append(str(source))
                raise ComfyUIError("素材上传失败")

        UploadFailClient.reset()
        payload = {"reference_images": ["https://assets.test/ref.png"]}
        spec = proxy.manager.spec_for("image", "minimax", payload)
        task = self.new_task()
        with (
            patch.object(proxy, "ComfyUIClient", UploadFailClient),
            patch.object(
                proxy.comfy_pool, "release", wraps=proxy.comfy_pool.release
            ) as release,
        ):
            await proxy.process_task(task.id, "image", "minimax", payload, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "failed")
        self.assertIn("素材上传失败", result.error)
        self.assertEqual(release.call_count, 1)
        self.assertEqual(release.call_args.args[0], result.instance_url)
        self.assertTrue(UploadFailClient.clients)
        self.assertTrue(all(client.closed for client in UploadFailClient.clients))
        self.assertEqual(sum(proxy.comfy_pool.active_counts().values()), 0)
        self.assertEqual(UploadFailClient.submit_calls, [])

    async def test_continuation_frame_failure_closes_client_and_releases_instance(
        self,
    ) -> None:
        class FrameFailClient(FakeComfyUIClient):
            async def extract_last_frame(self, source) -> str:
                type(self).upload_calls.append(str(source))
                raise ComfyUIError("末帧提取失败")

        FrameFailClient.reset()
        payload = {"video_url": "https://assets.test/source.mp4"}
        spec = proxy.manager.spec_for("video", "continuation", payload)
        task = self.new_task("video", "continuation")
        with (
            patch.object(proxy, "ComfyUIClient", FrameFailClient),
            patch.object(
                proxy.comfy_pool, "release", wraps=proxy.comfy_pool.release
            ) as release,
        ):
            await proxy.process_task(
                task.id, "video", "continuation", payload, spec
            )
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "failed")
        self.assertIn("末帧提取失败", result.error)
        self.assertEqual(release.call_count, 1)
        self.assertTrue(all(client.closed for client in FrameFailClient.clients))
        self.assertEqual(sum(proxy.comfy_pool.active_counts().values()), 0)
        self.assertEqual(FrameFailClient.submit_calls, [])

    async def test_render_failure_closes_client_and_releases_instance(self) -> None:
        FakeComfyUIClient.reset()
        payload = {"prompt": "测试渲染失败"}
        spec = proxy.manager.spec_for("image", "minimax", payload)
        task = self.new_task()
        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(
                proxy.manager,
                "render",
                new=AsyncMock(side_effect=RuntimeError("工作流渲染失败")),
            ),
            patch.object(
                proxy.comfy_pool, "release", wraps=proxy.comfy_pool.release
            ) as release,
        ):
            await proxy.process_task(task.id, "image", "minimax", payload, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "failed")
        self.assertIn("工作流渲染失败", result.error)
        self.assertEqual(release.call_count, 1)
        self.assertTrue(all(client.closed for client in FakeComfyUIClient.clients))
        self.assertEqual(sum(proxy.comfy_pool.active_counts().values()), 0)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

    async def test_cancelled_prepare_closes_client_and_releases_instance_once(
        self,
    ) -> None:
        class BlockingUploadClient(FakeComfyUIClient):
            started: asyncio.Event
            block: asyncio.Event

            async def upload_image(self, source) -> str:
                type(self).upload_calls.append(str(source))
                type(self).started.set()
                await type(self).block.wait()
                return "input.png"

        BlockingUploadClient.reset()
        BlockingUploadClient.started = asyncio.Event()
        BlockingUploadClient.block = asyncio.Event()
        payload = {"reference_images": ["https://assets.test/ref.png"]}
        spec = proxy.manager.spec_for("image", "minimax", payload)
        task = self.new_task()
        with (
            patch.object(proxy, "ComfyUIClient", BlockingUploadClient),
            patch.object(
                proxy.comfy_pool, "release", wraps=proxy.comfy_pool.release
            ) as release,
        ):
            running = asyncio.create_task(
                proxy.process_task(task.id, "image", "minimax", payload, spec)
            )
            await asyncio.wait_for(BlockingUploadClient.started.wait(), 1)
            running.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await running
        BlockingUploadClient.block.set()
        self.assertEqual(release.call_count, 1)
        self.assertTrue(
            all(client.closed for client in BlockingUploadClient.clients)
        )
        self.assertEqual(sum(proxy.comfy_pool.active_counts().values()), 0)
        self.assertEqual(BlockingUploadClient.submit_calls, [])

    async def test_startup_preflight_failure_does_not_block_streaming_cloud(self) -> None:
        class OfflineClient(FakeComfyUIClient):
            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                raise ComfyUIError("offline")

        OfflineClient.reset()
        stream = AsyncChunks([b"cloud-", b"response"])
        cloud_stream = stream

        def cloud_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"content-type": "text/plain", "x-cloud": "yes"},
                stream=cloud_stream,
            )

        with patch.object(proxy, "ComfyUIClient", OfflineClient):
            async with proxy.lifespan(proxy.app):
                checks = proxy.preflight.tasks()
                if checks:
                    await asyncio.gather(*checks)
                self.assertTrue(
                    all(item["status"] == "failed" for item in proxy.preflight.summary().values())
                )
                await proxy.app.state.cloud_client.aclose()
                cloud = httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler))
                proxy.app.state.cloud_client = cloud
                try:
                    response = await proxy.forward(self.json_request({"payload": 1}), "v2/cloud")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["x-cloud"], "yes")
                    chunks = [chunk async for chunk in response.body_iterator]
                    self.assertEqual(b"".join(chunks), b"cloud-response")
                    self.assertTrue(stream.closed)
                    self.assertNotIn("content-length", response.headers)
                finally:
                    await cloud.aclose()

    async def test_cloud_concurrency_waits_for_entire_response_stream(self) -> None:
        semaphore = asyncio.Semaphore(1)
        proxy.app.state.cloud_request_semaphore = semaphore
        body_reads: list[str] = []
        streams: list[AsyncChunks] = []
        first_started = asyncio.Event()
        release_first = asyncio.Event()

        def cloud_handler(_request: httpx.Request) -> httpx.Response:
            if not streams:
                stream = AsyncChunks(
                    [b"first"], started=first_started, block=release_first
                )
            else:
                stream = AsyncChunks([b"second"])
            streams.append(stream)
            return httpx.Response(200, stream=stream)

        async def collect(response: Response) -> bytes:
            return b"".join([chunk async for chunk in response.body_iterator])

        cloud = httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler))
        proxy.app.state.cloud_client = cloud
        try:
            first = await proxy.forward(
                self.json_request(
                    {"request": "first"}, on_body=lambda: body_reads.append("first")
                ),
                "v2/cloud",
            )
            second_task = asyncio.create_task(
                proxy.forward(
                    self.json_request(
                        {"request": "second"},
                        on_body=lambda: body_reads.append("second"),
                    ),
                    "v2/cloud",
                )
            )
            await asyncio.sleep(0)
            self.assertEqual(body_reads, ["first"])
            self.assertFalse(second_task.done())

            first_task = asyncio.create_task(collect(first))
            await asyncio.wait_for(first_started.wait(), 1)
            self.assertEqual(body_reads, ["first"])
            self.assertFalse(second_task.done())

            release_first.set()
            self.assertEqual(await asyncio.wait_for(first_task, 1), b"first")
            second = await asyncio.wait_for(second_task, 1)
            self.assertEqual(body_reads, ["first", "second"])
            self.assertEqual(await collect(second), b"second")
            self.assertEqual(semaphore._value, 1)
            self.assertTrue(all(stream.closed for stream in streams))
        finally:
            release_first.set()
            await cloud.aclose()

    async def test_cloud_permit_released_when_response_stream_closes_early(self) -> None:
        semaphore = asyncio.Semaphore(1)
        proxy.app.state.cloud_request_semaphore = semaphore
        stream = AsyncChunks([b"first", b"second"])

        def cloud_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=stream)

        cloud = httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler))
        proxy.app.state.cloud_client = cloud
        try:
            response = await proxy.forward(self.json_request({}), "v2/cloud")
            iterator = response.body_iterator.__aiter__()
            self.assertEqual(await iterator.__anext__(), b"first")
            await iterator.aclose()
            self.assertTrue(stream.closed)
            self.assertEqual(semaphore._value, 1)
        finally:
            await cloud.aclose()

    async def test_cloud_permit_released_after_stream_error_and_502(self) -> None:
        semaphore = asyncio.Semaphore(1)
        proxy.app.state.cloud_request_semaphore = semaphore
        stream = AsyncChunks([b"partial"], error=httpx.ReadError("broken stream"))

        def broken_stream_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=stream)

        cloud = httpx.AsyncClient(
            transport=httpx.MockTransport(broken_stream_handler)
        )
        proxy.app.state.cloud_client = cloud
        try:
            response = await proxy.forward(self.json_request({}), "v2/cloud")
            with self.assertLogs(proxy.logger.name, level="WARNING"):
                with self.assertRaises(httpx.ReadError):
                    _ = [chunk async for chunk in response.body_iterator]
            self.assertTrue(stream.closed)
            self.assertEqual(semaphore._value, 1)
        finally:
            await cloud.aclose()

        def offline_handler(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        cloud = httpx.AsyncClient(transport=httpx.MockTransport(offline_handler))
        proxy.app.state.cloud_client = cloud
        try:
            response = await proxy.forward(self.json_request({}), "v2/cloud")
            self.assertEqual(response.status_code, 502)
            self.assertEqual(json.loads(response.body)["base_resp"]["status_code"], 502)
            self.assertEqual(semaphore._value, 1)
        finally:
            await cloud.aclose()

    async def test_cloud_permit_released_after_body_failure_and_cancellation(self) -> None:
        semaphore = asyncio.Semaphore(1)
        proxy.app.state.cloud_request_semaphore = semaphore

        async def failed_receive():
            raise RuntimeError("body failed")

        request = Request(
            {
                "type": "http",
                "method": "POST",
                "app": proxy.app,
                "path": "/",
                "query_string": b"",
                "headers": [],
            },
            failed_receive,
        )
        with self.assertRaisesRegex(RuntimeError, "body failed"):
            await proxy.forward(request, "v2/cloud")
        self.assertEqual(semaphore._value, 1)

        body_started = asyncio.Event()
        body_block = asyncio.Event()

        async def blocked_receive():
            body_started.set()
            await body_block.wait()
            return {"type": "http.request", "body": b"", "more_body": False}

        request = Request(
            {
                "type": "http",
                "method": "POST",
                "app": proxy.app,
                "path": "/",
                "query_string": b"",
                "headers": [],
            },
            blocked_receive,
        )
        task = asyncio.create_task(proxy.forward(request, "v2/cloud"))
        await asyncio.wait_for(body_started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(semaphore._value, 1)

    async def test_cloud_concurrency_configuration_and_health(self) -> None:
        for limit in (4, 0, -1):
            with self.subTest(limit=limit):
                with patch.object(proxy, "cloud_max_concurrent_requests", limit):
                    async with proxy.lifespan(proxy.app):
                        semaphore = proxy.app.state.cloud_request_semaphore
                        if limit > 0:
                            self.assertEqual(semaphore._value, limit)
                        else:
                            self.assertIsNone(semaphore)
                        health = await proxy.health()
                        self.assertEqual(
                            health["limits"]["max_cloud_concurrent_requests"], limit
                        )
                    self.assertIsNone(proxy.app.state.cloud_request_semaphore)

    async def test_streamed_output_order_atomic_completion_and_video_selection(self) -> None:
        image_outputs = {
            "9": {
                "images": [
                    {"filename": "first.png", "subfolder": "", "type": "output"},
                    {"filename": "second.png", "subfolder": "", "type": "output"},
                    {"filename": "first.png", "subfolder": "", "type": "output"},
                ]
            }
        }
        video_outputs = {
            "7": {
                "images": [
                    {"filename": "source.mp4", "subfolder": "", "type": "input"},
                ]
            },
            "8": {
                "videos": [
                    {"filename": "first.mp4", "subfolder": "", "type": "output"},
                    {"filename": "second.mp4", "subfolder": "", "type": "output"},
                ]
            },
        }
        histories = {
            "prompt-images": {"status": {"completed": True}, "outputs": image_outputs},
            "prompt-videos": {"status": {"completed": True}, "outputs": video_outputs},
        }
        contents = {
            "first.png": [b"first-", b"image"],
            "second.png": [b"second-", b"image"],
            "source.mp4": [b"source-", b"video"],
            "first.mp4": [b"first-", b"video"],
            "second.mp4": [b"second-", b"video"],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/history/"):
                prompt_id = request.url.path.rsplit("/", 1)[1]
                return httpx.Response(200, json={prompt_id: histories[prompt_id]})
            filename = request.url.params["filename"]
            media_type = "image/png" if filename.endswith(".png") else "video/mp4"
            return httpx.Response(
                200,
                headers={"content-type": media_type},
                stream=AsyncChunks(contents[filename]),
            )

        client = await self.download_client(handler)
        async with client:
            images = await client.wait_for_result("prompt-images", "image", self.output_dir)
            self.assertEqual([item.filename for item in images], ["first.png", "second.png"])
            self.assertEqual(images[0].path.read_bytes(), b"first-image")
            temporary_paths = [item.path for item in images]
            task = self.new_task()
            proxy.store.complete(task.id, images, "prompt-images")
            result = proxy.store.get(task.id)
            self.assertEqual(result.status, "success")
            self.assertEqual(
                [proxy.store.get_file(file_id).path.read_bytes() for file_id in result.file_ids],
                [b"first-image", b"second-image"],
            )
            self.assertTrue(all(not path.exists() for path in temporary_paths))

            duplicate = make_comfy_file(
                self.output_dir, "duplicate.png", b"duplicate", "image/png"
            )
            duplicate_path = duplicate.path
            original_ids = list(result.file_ids)
            proxy.store.complete(task.id, [duplicate], "prompt-images")
            self.assertEqual(proxy.store.get(task.id).file_ids, original_ids)
            self.assertFalse(duplicate_path.exists())

            videos = await client.wait_for_result("prompt-videos", "video", self.output_dir)
            self.assertEqual([item.filename for item in videos], ["first.mp4"])
            self.assertEqual(videos[0].path.read_bytes(), b"first-video")
            RealComfyUIClient._cleanup_paths(videos)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_streaming_download_failure_and_cancellation_clean_parts(self) -> None:
        failure_stream = AsyncChunks(
            [b"partial"], error=httpx.ReadError("download interrupted")
        )

        def failing_handler(request: httpx.Request) -> httpx.Response:
            filename = request.url.params["filename"]
            stream = (
                AsyncChunks([b"complete"])
                if filename == "first.png"
                else failure_stream
            )
            return httpx.Response(200, headers={"content-type": "image/png"}, stream=stream)

        outputs = {
            "9": {
                "images": [
                    {"filename": "first.png", "type": "output"},
                    {"filename": "second.png", "type": "output"},
                ]
            }
        }
        client = await self.download_client(failing_handler, output_download_retries=0)
        async with client:
            with self.assertRaises(ComfyUIError):
                await client._download_outputs(outputs, self.output_dir)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])
        self.assertTrue(failure_stream.closed)

        started = asyncio.Event()
        block = asyncio.Event()
        blocking_stream = AsyncChunks([b"partial"], started=started, block=block)

        blocking_calls = []

        def blocking_handler(request: httpx.Request) -> httpx.Response:
            blocking_calls.append(request)
            return httpx.Response(
                200, headers={"content-type": "image/png"}, stream=blocking_stream
            )

        client = await self.download_client(
            blocking_handler,
            output_download_retries=3,
            output_download_retry_backoff_seconds=0,
        )
        async with client:
            download = asyncio.create_task(
                client._download_outputs(
                    {"9": {"images": [{"filename": "blocking.png", "type": "output"}]}}, self.output_dir
                )
            )
            await asyncio.wait_for(started.wait(), 1)
            download.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await download
        self.assertEqual(len(blocking_calls), 1)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])
        self.assertTrue(blocking_stream.closed)

    async def test_wait_for_result_tolerates_transient_poll_errors(self) -> None:
        calls = {"history": 0}
        outputs = {"9": {"images": [{"filename": "ok.png", "type": "output"}]}}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/history/"):
                calls["history"] += 1
                if calls["history"] <= 2:
                    raise httpx.ConnectError("blip", request=request)
                return httpx.Response(
                    200,
                    json={"prompt-1": {"status": {"completed": True}, "outputs": outputs}},
                )
            return httpx.Response(
                200, headers={"content-type": "image/png"}, stream=AsyncChunks([b"ok"])
            )

        client = await self.download_client(
            handler, poll_interval_seconds=0.01, poll_error_grace_seconds=5
        )
        async with client:
            files = await client.wait_for_result("prompt-1", "image", self.output_dir)
            self.assertEqual([item.filename for item in files], ["ok.png"])
            RealComfyUIClient._cleanup_paths(files)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_wait_for_result_fails_after_error_grace(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down", request=request)

        client = await self.download_client(
            handler, poll_interval_seconds=0.01, poll_error_grace_seconds=0.05
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "无法获取状态"):
                await client.wait_for_result("prompt-2", "image", self.output_dir)

    async def test_wait_for_result_missing_prompt_fails_fast(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/queue":
                return httpx.Response(
                    200, json={"queue_running": [], "queue_pending": []}
                )
            return httpx.Response(200, json={})

        client = await self.download_client(
            handler,
            poll_interval_seconds=0.01,
            missing_prompt_seconds=0.05,
            poll_error_grace_seconds=5,
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "均找不到"):
                await client.wait_for_result("prompt-3", "image", self.output_dir)

    async def test_wait_for_result_keeps_polling_while_queued(self) -> None:
        calls = {"history": 0}
        outputs = {"9": {"images": [{"filename": "queued.png", "type": "output"}]}}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/queue":
                return httpx.Response(
                    200, json={"queue_running": [[0, "prompt-4"]], "queue_pending": []}
                )
            if request.url.path.startswith("/history/"):
                calls["history"] += 1
                if calls["history"] <= 2:
                    return httpx.Response(200, json={})
                return httpx.Response(
                    200,
                    json={"prompt-4": {"status": {"completed": True}, "outputs": outputs}},
                )
            return httpx.Response(
                200, headers={"content-type": "image/png"}, stream=AsyncChunks([b"queued"])
            )

        client = await self.download_client(
            handler,
            poll_interval_seconds=0.01,
            missing_prompt_seconds=0.03,
            poll_error_grace_seconds=5,
        )
        async with client:
            files = await client.wait_for_result("prompt-4", "image", self.output_dir)
            self.assertEqual([item.filename for item in files], ["queued.png"])
            RealComfyUIClient._cleanup_paths(files)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_wait_for_result_timeout_does_not_delete_after_budget(self) -> None:
        deletes: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/queue" and request.method == "POST":
                deletes.append(json.loads(request.content))
                return httpx.Response(200, json={})
            if request.url.path == "/queue":
                return httpx.Response(
                    200, json={"queue_running": [], "queue_pending": [[0, "prompt-5"]]}
                )
            return httpx.Response(200, json={})

        client = await self.download_client(
            handler,
            poll_interval_seconds=0.01,
            max_wait_seconds=0.05,
            missing_prompt_seconds=5,
            poll_error_grace_seconds=5,
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "超时"):
                await client.wait_for_result("prompt-5", "image", self.output_dir)
        self.assertEqual(deletes, [])

    async def test_expired_budget_skips_http_request(self) -> None:
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            return httpx.Response(200, json={})

        client = await self.download_client(handler)
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "总等待时间已超时"):
                await client._request(
                    "GET", "/history/expired", deadline=time.monotonic() - 1
                )
        self.assertEqual(calls, [])

    async def test_blocking_poll_stops_at_total_budget(self) -> None:
        calls = []
        started = asyncio.Event()
        blocker = asyncio.Event()

        async def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            started.set()
            await blocker.wait()
            return httpx.Response(200, json={})

        client = await self.download_client(handler, poll_interval_seconds=0.01)
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "总等待时间已超时"):
                await client.wait_for_result(
                    "prompt-blocked",
                    "image",
                    self.output_dir,
                    deadline=time.monotonic() + 0.03,
                )
        self.assertTrue(started.is_set())
        self.assertEqual(calls, ["/history/prompt-blocked"])

    async def test_submit_budget_timeout_is_submission_unknown(self) -> None:
        calls = []
        blocker = asyncio.Event()

        async def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            await blocker.wait()
            return httpx.Response(200, json={"prompt_id": "late"})

        client = await self.download_client(handler)
        async with client:
            with self.assertRaises(ComfyUISubmissionUnknown):
                await client.submit(
                    {}, "task-blocked", deadline=time.monotonic() + 0.03
                )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].url.path, "/prompt")

    async def test_find_prompt_id_can_skip_full_history(self) -> None:
        requests: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request.url.path)
            if request.url.path == "/queue":
                return httpx.Response(
                    200, json={"queue_running": [], "queue_pending": []}
                )
            return httpx.Response(
                200,
                json={
                    "p-done": {
                        "prompt": [0, "p-done", {}, {"client_id": "task-x"}],
                    }
                },
            )

        client = await self.download_client(handler)
        async with client:
            self.assertIsNone(await client.find_prompt_id("task-x", include_history=False))
            self.assertNotIn("/history", requests)
            self.assertEqual(await client.find_prompt_id("task-x"), "p-done")

    async def test_reconcile_queries_full_history_at_reduced_frequency(self) -> None:
        calls = {"history": 0, "queue": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/queue":
                calls["queue"] += 1
                return httpx.Response(
                    200, json={"queue_running": [], "queue_pending": []}
                )
            calls["history"] += 1
            return httpx.Response(200, json={})

        client = await self.download_client(handler, poll_interval_seconds=0.01)
        async with client:
            found = await proxy._find_prompt_id("task-missing", [client], 0.12)
        self.assertIsNone(found)
        self.assertGreaterEqual(calls["queue"], 4)
        self.assertLess(calls["history"], calls["queue"])
        self.assertLessEqual(calls["history"], calls["queue"] // 3 + 1)

    async def test_reconcile_requests_use_short_timeout(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/queue":
                return httpx.Response(
                    200, json={"queue_running": [], "queue_pending": []}
                )
            return httpx.Response(200, json={})

        client = await self.download_client(handler, request_timeout_seconds=120)
        original = proxy.reconcile_timeout
        proxy.reconcile_timeout = 0.05
        try:
            async with client:
                with patch.object(client, "_request", wraps=client._request) as patched:
                    self.assertFalse(
                        await proxy._prompt_exists_with_grace(client, "p-1")
                    )
                    await proxy._find_prompt_id("task-t", [client], 0.03)
                    timeouts = [
                        call.kwargs.get("timeout")
                        for call in patched.await_args_list
                    ]
        finally:
            proxy.reconcile_timeout = original
        self.assertTrue(timeouts)
        self.assertTrue(all(value == 0.05 for value in timeouts), timeouts)

    async def test_recent_tasks_endpoint_returns_latest_with_limit(self) -> None:
        old_id = self.new_task("image", "minimax").id
        new_id = self.new_task("video", "continuum").id
        proxy.store.fail(new_id, "明确的失败原因")

        data = await proxy.recent_tasks(50)
        ids = [item["task_id"] for item in data["tasks"]]
        self.assertIn(old_id, ids)
        self.assertIn(new_id, ids)
        failed = next(item for item in data["tasks"] if item["task_id"] == new_id)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["error"], "明确的失败原因")
        self.assertEqual(failed["kind"], "video")

        limited = await proxy.recent_tasks(1)
        self.assertEqual(len(limited["tasks"]), 1)
        clamped = await proxy.recent_tasks(0)
        self.assertEqual(len(clamped["tasks"]), 1)

    async def test_recent_tasks_endpoint_returns_executor_and_service(self) -> None:
        comfy_task = self.new_task("image", "minimax")
        proxy.store.mark_submitting(
            comfy_task.id, executor="comfyui", service="h3 t2i"
        )
        tela_task = self.new_task("video", "minimax_v3")
        proxy.store.mark_tela_submitting(
            tela_task.id, "http://tela.test", service="video.t2v"
        )
        legacy_task = self.new_task("image", "minimax_v3")

        data = await proxy.recent_tasks(50)
        by_id = {item["task_id"]: item for item in data["tasks"]}
        self.assertEqual(by_id[comfy_task.id]["provider"], "minimax")
        self.assertEqual(by_id[comfy_task.id]["executor"], "comfyui")
        self.assertEqual(by_id[comfy_task.id]["service"], "h3 t2i")
        self.assertEqual(by_id[tela_task.id]["executor"], "tela")
        self.assertEqual(by_id[tela_task.id]["service"], "video.t2v")
        self.assertIsNone(by_id[legacy_task.id]["executor"])
        self.assertIsNone(by_id[legacy_task.id]["service"])
        self.assertEqual(by_id[legacy_task.id]["provider"], "minimax_v3")

    async def test_outputs_accept_only_explicit_output(self) -> None:
        outputs = {
            "9": {"images": [{"filename": "final.png", "type": "output"}]},
            "10": {"images": [{"filename": "preview.png", "type": "temp"}]},
            "11": {"images": [{"filename": "missing.png"}]},
            "12": {"images": [{"filename": "custom.png", "type": "custom"}]},
        }

        def handler(request: httpx.Request) -> httpx.Response:
            filename = request.url.params["filename"]
            return httpx.Response(
                200,
                headers={"content-type": "image/png"},
                stream=AsyncChunks([filename.encode()]),
            )

        client = await self.download_client(handler)
        async with client:
            files = await client._download_outputs(outputs, self.output_dir)
            self.assertEqual([item.filename for item in files], ["final.png"])
            RealComfyUIClient._cleanup_paths(files)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_preflight_internal_error_marks_failed(self) -> None:
        class HealthyClient(FakeComfyUIClient):
            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                return {}

        HealthyClient.reset()
        spec = proxy.manager.spec_for("image", "minimax", {})
        base_url = proxy.comfy_pool.urls[0]
        with patch.object(proxy, "ComfyUIClient", HealthyClient):
            with patch.object(
                proxy.manager,
                "production_specs",
                side_effect=RuntimeError("broken template"),
            ):
                with self.assertRaisesRegex(ComfyUIError, "预检内部错误"):
                    await proxy.preflight.ensure(base_url, "image", spec)
        state = proxy.preflight.summary()[base_url]
        self.assertEqual(state["status"], "failed")
        self.assertIn("预检内部错误", state["error"])

    async def test_video_query_forwards_non_video_task(self) -> None:
        task = self.new_task("image", "minimax")
        proxy.store.mark_running(task.id, "prompt-image", "http://comfy-0.test")
        expected = Response(content=b"cloud")
        with patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward:
            result = await proxy.query_video_task(task.id, object())
        self.assertIs(result, expected)
        forward.assert_awaited_once()

    async def test_complete_sqlite_failure_rolls_back_and_cleans_files(self) -> None:
        task = self.new_task()
        outputs = [
            make_comfy_file(self.output_dir, "first.png", b"first", "image/png"),
            make_comfy_file(self.output_dir, "second.png", b"second", "image/png"),
        ]
        temporary_paths = [item.path for item in outputs]
        connection = proxy.store._conn

        class FailingConnection:
            def __init__(self, wrapped):
                self.wrapped = wrapped

            def execute(self, sql, *args):
                if "UPDATE tasks SET status='success'" in sql:
                    raise RuntimeError("injected SQLite failure")
                return self.wrapped.execute(sql, *args)

            def __getattr__(self, name):
                return getattr(self.wrapped, name)

        proxy.store._conn = FailingConnection(connection)
        try:
            with self.assertRaisesRegex(RuntimeError, "injected SQLite failure"):
                proxy.store.complete(task.id, outputs, "prompt-rollback")
        finally:
            proxy.store._conn = connection
        self.assertEqual(proxy.store.get(task.id).status, "pending")
        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM files WHERE task_id=?", (task.id,)).fetchone()[0],
            0,
        )
        self.assertTrue(all(not path.exists() for path in temporary_paths))
        self.assertEqual(list(self.output_dir.glob("comfy_file_*")), [])

    async def test_generation_routes_and_cloud_passthrough(self) -> None:
        cases = (
            (proxy.generate_image, "minimax", {"prompt": "image"}, "image", "minimax"),
            (proxy.generate_video, None, {"prompt": "video"}, "video", "minimax_v3"),
            (
                proxy.continue_video,
                None,
                {"video_url": "https://example.test/source.mp4"},
                "video",
                "continuation",
            ),
        )
        with patch.object(proxy.manager, "spec_for", return_value={"spec": True}):
            for route, provider, payload, kind, expected_provider in cases:
                background = BackgroundTasks()
                if provider is None:
                    response = await route(self.json_request(payload), background)
                else:
                    response = await route(
                        provider, self.json_request(payload), background
                    )
                self.assertEqual(response["base_resp"]["status_code"], 0)
                task = proxy.store.get(response["task_id"])
                self.assertEqual((task.kind, task.provider), (kind, expected_provider))
                self.assertEqual(len(background.tasks), 1)

        expected = Response(content=b"cloud")
        with patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward:
            for provider in ("unsupported", "qwen"):
                with self.subTest(provider=provider):
                    response = await proxy.generate_image(
                        provider, object(), BackgroundTasks()
                    )
                    self.assertIs(response, expected)
        self.assertEqual(forward.await_count, 2)

    async def test_openai_panorama_takeover_and_cloud_passthrough(self) -> None:
        prompt = (
            "Generate a 360-degree equirectangular panorama with seamless "
            "left and right edges."
        )
        buffer = io.BytesIO()
        Image.new("RGB", (60, 60), (30, 60, 90)).save(buffer, format="PNG")
        reference = (
            "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
        )
        payload = {
            "prompt": prompt,
            "model": "gpt-image-2",
            "size": "2880x1440",
            "image_paths": [reference],
            "quality": "low",
            "n": 1,
        }
        expected = Response(content=b"cloud")
        with (
            patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward,
            patch.object(proxy, "schedule_generation") as schedule,
        ):
            for candidate in (
                {**payload, "size": "1024x1024"},
                {**payload, "prompt": "普通图片编辑"},
                {**payload, "model": "gpt-image-1"},
            ):
                with self.subTest(candidate=candidate.get("size")):
                    response = await proxy.generate_image(
                        "openai", self.json_request(candidate), BackgroundTasks()
                    )
                    self.assertIs(response, expected)
            self.assertEqual(forward.await_count, 3)
            schedule.assert_not_called()

        with (
            patch.object(proxy, "panorama_local_enabled", return_value=False),
            patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward,
            patch.object(proxy, "schedule_generation") as schedule,
        ):
            response = await proxy.generate_image(
                "openai", self.json_request(payload), BackgroundTasks()
            )
        self.assertIs(response, expected)
        self.assertEqual(
            forward.await_args.kwargs["reason"], "panorama_local_disabled"
        )
        schedule.assert_not_called()

        with (
            patch.object(proxy, "panorama_local_enabled", return_value=True),
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": "pano"}
            ) as schedule,
        ):
            response = await proxy.generate_image(
                "openai", self.json_request(payload), BackgroundTasks()
            )
        self.assertEqual(response["task_id"], "pano")
        self.assertEqual(schedule.call_args.args[:2], ("image", "openai"))
        self.assertEqual(schedule.call_args.kwargs["workflow_provider"], "panorama")
        scheduled = schedule.call_args.args[2]
        self.assertNotIn("image_paths", scheduled)
        self.assertTrue(
            scheduled["reference_images"][0].startswith("data:image/png;base64,")
        )
        self.assertEqual(
            (scheduled["target_width"], scheduled["target_height"]), (2880, 1440)
        )
        self.assertIn("equirectangular", scheduled["prompt"])
        fallback = schedule.call_args.kwargs["h3_fallback"]
        self.assertEqual(fallback["workflow_provider"], None)
        self.assertIn("reference_images", fallback["payload"])

        with (
            patch.object(proxy, "panorama_local_enabled", return_value=True),
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": "pano-h3"}
            ) as schedule,
        ):
            response = await proxy.generate_image(
                "openai",
                self.json_request(
                    {**payload, "image_paths": ["https://example.test/a.png"]}
                ),
                BackgroundTasks(),
            )
        self.assertEqual(response["task_id"], "pano-h3")
        self.assertIsNone(schedule.call_args.kwargs["workflow_provider"])
        self.assertIsNone(schedule.call_args.kwargs["h3_fallback"])
        scheduled = schedule.call_args.args[2]
        self.assertEqual(scheduled["image_paths"], ["https://example.test/a.png"])

        without_reference = {key: value for key, value in payload.items() if key != "image_paths"}
        with (
            patch.object(proxy, "panorama_local_enabled", return_value=True),
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": "pano-t2i"}
            ) as schedule,
        ):
            response = await proxy.generate_image(
                "openai", self.json_request(without_reference), BackgroundTasks()
            )
        self.assertEqual(response["task_id"], "pano-t2i")
        scheduled = schedule.call_args.args[2]
        self.assertNotIn("reference_images", scheduled)
        self.assertEqual(scheduled["prompt"], prompt)
        self.assertEqual(
            (scheduled["target_width"], scheduled["target_height"]), (2880, 1440)
        )


    async def test_openai_panorama_undecodable_reference_falls_back_to_h3(self) -> None:
        payload = {
            "prompt": "360-degree equirectangular panorama",
            "model": "gpt-image-2",
            "size": "2880x1440",
            "image_paths": ["https://example.test/a.png"],
            "n": 1,
        }
        with (
            patch.object(proxy, "panorama_local_enabled", return_value=True),
            patch.object(proxy, "forward", new=AsyncMock()) as forward,
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": "pano-h3"}
            ) as schedule,
        ):
            response = await proxy.generate_image(
                "openai", self.json_request(payload), BackgroundTasks()
            )
        self.assertEqual(response["task_id"], "pano-h3")
        forward.assert_not_awaited()
        self.assertIsNone(schedule.call_args.kwargs["workflow_provider"])
        self.assertIsNone(schedule.call_args.kwargs["h3_fallback"])
        scheduled = schedule.call_args.args[2]
        self.assertEqual(scheduled["image_paths"], ["https://example.test/a.png"])
        self.assertEqual(
            (scheduled["target_width"], scheduled["target_height"]), (2880, 1440)
        )

    async def test_panorama_output_is_seam_blended(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        payload = {"prompt": "four season panorama", "size": "2880x1440"}
        spec = manager.spec_for("image", "panorama", payload)
        task = self.new_task("image", "openai")
        with (
            patch.object(proxy, "ComfyUIClient", PanoramaSeamClient),
            patch.object(proxy.preflight, "ensure", new=AsyncMock()),
            patch.object(proxy.manager, "render", new=manager.render),
        ):
            await proxy.process_task(task.id, "image", "openai", payload, spec)

        completed = proxy.store.get(task.id)
        self.assertEqual(completed.status, "success", completed.error)
        self.assertEqual(len(completed.file_ids), 1)
        stored = proxy.store.get_file(completed.file_ids[0])
        self.assertIsNotNone(stored)
        with Image.open(stored.path) as image:
            self.assertEqual(image.size, (320, 160))
            rgb = image.convert("RGB")
            self.assertEqual(
                rgb.crop((0, 0, 1, 160)).tobytes(),
                rgb.crop((319, 0, 320, 160)).tobytes(),
            )

    async def test_seedream_route_accepts_redraw_and_erase_workflows(self) -> None:
        redraw = {
            "prompt": "把电脑调亮一些<bbox>644 81 918 508</bbox>",
            "image_paths": ["https://example.test/source.png"],
            "model": proxy.SEEDREAM_REDRAW_MODEL,
            "aspect_ratio": "16:9",
            "size": "2K",
        }
        with patch.object(
            proxy, "schedule_generation", return_value={"task_id": "redraw-task"}
        ) as schedule:
            response = await proxy.generate_image(
                "seedream", self.json_request(redraw), BackgroundTasks()
            )
        self.assertEqual(response["task_id"], "redraw-task")
        self.assertEqual(schedule.call_args.args[:3], ("image", "seedream", redraw))
        self.assertEqual(
            schedule.call_args.kwargs["workflow_provider"], "seedream_redraw"
        )

        erase_prompt = (
            "请编辑图1，仅擦除 <bbox>644 81 918 508</bbox> 区域，"
            "并用周围环境自然补全。区域外内容保持不变。"
        )
        erase = {**redraw, "prompt": erase_prompt}
        with patch.object(
            proxy, "schedule_generation", return_value={"task_id": "erase-task"}
        ) as schedule:
            response = await proxy.generate_image(
                "seedream", self.json_request(erase), BackgroundTasks()
            )
        self.assertEqual(response["task_id"], "erase-task")
        self.assertEqual(schedule.call_args.args[:3], ("image", "seedream", erase))
        self.assertEqual(
            schedule.call_args.kwargs["workflow_provider"], "seedream_erase"
        )

        denied = [
            {**redraw, "prompt": "普通图生图提示词"},
            {**redraw, "prompt": "非法区域<bbox>900 81 100 508</bbox>"},
            {**erase, "prompt": erase_prompt.replace("644 81 918 508", "900 81 100 508")},
            {**erase, "image_paths": [redraw["image_paths"][0]] * 2},
            {**erase, "prompt": erase_prompt.replace("<bbox>", "<box>")},
            {**redraw, "model": "doubao-seedream-4-5-251128"},
            {**redraw, "image_paths": [redraw["image_paths"][0]] * 3},
        ]
        expected = Response(content=b"cloud")
        with (
            patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward,
            patch.object(proxy, "schedule_generation") as schedule,
        ):
            for payload in denied:
                response = await proxy.generate_image(
                    "seedream", self.json_request(payload), BackgroundTasks()
                )
                self.assertIs(response, expected)
            self.assertEqual(forward.await_count, len(denied))
            schedule.assert_not_called()

        disabled_cases = (
            (redraw, "redraw_local_enabled", "seedream_redraw_local_disabled"),
            (erase, "erase_local_enabled", "seedream_erase_local_disabled"),
        )
        for payload, switch_name, reason in disabled_cases:
            with (
                patch.object(proxy, switch_name, return_value=False),
                patch.object(
                    proxy, "forward", new=AsyncMock(return_value=expected)
                ) as forward,
                patch.object(proxy, "schedule_generation") as schedule,
            ):
                response = await proxy.generate_image(
                    "seedream", self.json_request(payload), BackgroundTasks()
                )
            self.assertIs(response, expected)
            self.assertEqual(forward.await_args.kwargs["reason"], reason)
            schedule.assert_not_called()

    async def test_nano_outpaint_v1_waits_and_returns_image_url(self) -> None:
        task = self.new_task("image", "nano_banana")
        output = make_comfy_file(
            self.output_dir, "outpaint.png", b"png", "image/png"
        )
        proxy.store.complete(task.id, [output], "prompt-outpaint")
        file_id = proxy.store.get(task.id).file_ids[0]
        prompt = "fixed outpaint prompt"
        payload = {
            "prompt": prompt,
            "model_name": "nano_banana_2",
            "image_paths": ["source.png"],
        }
        with (
            patch.object(
                proxy,
                "NANO_BANANA_OUTPAINT_PROMPT_SHA256",
                hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            ),
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": task.id}
            ) as schedule,
            patch.dict(
                proxy.manager.config,
                {"server": {"public_base_url": "http://127.0.0.1:8787"}},
            ),
        ):
            status, body, _messages = await self.asgi_call(
                proxy.app,
                [json.dumps(payload).encode("utf-8")],
                "/api/v1/image/nano_banana/generate",
            )
        self.assertEqual(status, 200)
        response = json.loads(body)
        schedule.assert_called_once()
        self.assertEqual(schedule.call_args.args[:3], ("image", "nano_banana", payload))
        self.assertEqual(response["status"], "success")
        self.assertEqual(
            response["image_url"],
            f"http://127.0.0.1:8787/__proxy/files/{file_id}",
        )

        expected = Response(content=b"cloud")
        with patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward:
            response = await proxy.generate_nano_banana_outpaint(
                self.json_request({**payload, "prompt": "普通 Nano 编辑"}),
                BackgroundTasks(),
            )
        self.assertIs(response, expected)
        self.assertEqual(forward.await_args.kwargs["reason"], "nano_non_outpaint")

        with (
            patch.object(
                proxy,
                "NANO_BANANA_OUTPAINT_PROMPT_SHA256",
                hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            ),
            patch.object(proxy, "outpaint_local_enabled", return_value=False),
            patch.object(
                proxy, "forward", new=AsyncMock(return_value=expected)
            ) as forward,
            patch.object(proxy, "schedule_generation") as schedule,
        ):
            response = await proxy.generate_nano_banana_outpaint(
                self.json_request(payload), BackgroundTasks()
            )
        self.assertIs(response, expected)
        self.assertEqual(
            forward.await_args.kwargs["reason"], "nano_outpaint_local_disabled"
        )
        schedule.assert_not_called()

    async def test_nano_outpaint_provider_selection_requires_original(self) -> None:
        prompt = "fixed outpaint prompt"
        canvas = "https://assets.test/canvas.png"
        original = "https://assets.test/original.png"
        payload = {
            "prompt": prompt,
            "model_name": "nano_banana_2",
            "image_paths": [canvas],
        }
        cases = [
            ({}, None, False),
            ({"org_input": ""}, None, False),
            ({"org_input": None}, None, False),
            (
                {"org_input": original, "image_paths": [canvas, "second.png"]},
                None,
                False,
            ),
            ({"org_input": original}, "nano_outpaint", True),
        ]

        with (
            patch.object(
                proxy,
                "NANO_BANANA_OUTPAINT_PROMPT_SHA256",
                hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            ),
            patch.object(proxy, "outpaint_local_enabled", return_value=True),
            patch.object(
                proxy,
                "_outpaint_geometry_recoverable",
                new=AsyncMock(return_value=True),
            ),
            patch.object(proxy, "schedule_generation", return_value={}) as schedule,
        ):
            for extra, expected_provider, expects_h3_fallback in cases:
                with self.subTest(expected_provider=expected_provider, extra=extra):
                    candidate = {**payload, **extra}
                    response = await proxy.generate_nano_banana_outpaint(
                        self.json_request(candidate), BackgroundTasks()
                    )
                    self.assertEqual(response, {})
                    self.assertEqual(
                        schedule.call_args.kwargs["workflow_provider"],
                        expected_provider,
                    )
                    fallback = schedule.call_args.kwargs["h3_fallback"]
                    if expects_h3_fallback:
                        self.assertEqual(fallback["workflow_provider"], None)
                        self.assertEqual(schedule.call_args.args[2], fallback["payload"])
                    else:
                        self.assertIsNone(fallback)
                    scheduled_payload = schedule.call_args.args[2]
                    self.assertNotIn("erase_mask", scheduled_payload)

        # 几何不可恢复：不再转发云端，直接改走本地 H3 默认编辑工作流。
        with (
            patch.object(
                proxy,
                "NANO_BANANA_OUTPAINT_PROMPT_SHA256",
                hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            ),
            patch.object(proxy, "outpaint_local_enabled", return_value=True),
            patch.object(
                proxy,
                "_outpaint_geometry_recoverable",
                new=AsyncMock(return_value=False),
            ),
            patch.object(proxy, "forward", new=AsyncMock()) as forward,
            patch.object(proxy, "schedule_generation", return_value={}) as schedule,
        ):
            response = await proxy.generate_nano_banana_outpaint(
                self.json_request({**payload, "org_input": original}),
                BackgroundTasks(),
            )
        self.assertEqual(response, {})
        forward.assert_not_awaited()
        schedule.assert_called_once()
        self.assertIsNone(schedule.call_args.kwargs["workflow_provider"])
        self.assertIsNone(schedule.call_args.kwargs["h3_fallback"])
        self.assertEqual(
            schedule.call_args.args[2], {**payload, "org_input": original}
        )

    async def test_sync_image_background_tasks_only_run_once(self) -> None:
        task = self.new_task("image", "nano_banana")
        output = make_comfy_file(
            self.output_dir, "outpaint.png", b"png", "image/png"
        )
        proxy.store.complete(task.id, [output], "prompt-outpaint")
        calls = 0

        async def run_once() -> None:
            nonlocal calls
            calls += 1

        background = BackgroundTasks()
        background.add_task(run_once)
        result = await proxy.await_sync_image_result(
            task.id, background, self.json_request({})
        )
        self.assertEqual(result["status"], "success")
        await asyncio.sleep(0)
        self.assertEqual(calls, 1)
        self.assertEqual(background.tasks, [])
        await background()
        self.assertEqual(calls, 1)

    async def test_sync_image_wait_maps_failure_and_timeout(self) -> None:
        request = self.json_request({})
        failed = MagicMock(status="failed", error="generation failed")
        with patch.object(proxy.store, "get", return_value=failed):
            response = await proxy.await_sync_image_result(
                "task-failed", BackgroundTasks(), request
            )
        self.assertEqual(response.status_code, 502)
        self.assertIn("generation failed", response.body.decode("utf-8"))

        pending = MagicMock(status="running")
        with (
            patch.object(proxy.store, "get", return_value=pending),
            patch.object(proxy, "SYNC_IMAGE_WAIT_SECONDS", -1),
        ):
            response = await proxy.await_sync_image_result(
                "task-timeout", BackgroundTasks(), request
            )
        self.assertEqual(response.status_code, 504)
        self.assertEqual(json.loads(response.body)["task_id"], "task-timeout")

    async def test_enhance_route_normalizes_resize_and_forwards_fallback(self) -> None:
        with patch.object(
            proxy, "schedule_generation", return_value={"task_id": "local-enhance"}
        ) as scheduled:
            target_response = await proxy.generate_image(
                "enhance",
                self.json_request(
                    {
                        "image_url": "https://example.test/source.png",
                        "multiple": 2,
                        "target_width": "3840",
                        "target_height": "2160",
                    }
                ),
                BackgroundTasks(),
            )
            multiple_response = await proxy.generate_image(
                "enhance",
                self.json_request(
                    {
                        "image_url": "https://example.test/source.png",
                        "multiple": 4,
                    }
                ),
                BackgroundTasks(),
            )

        self.assertEqual(target_response["task_id"], "local-enhance")
        self.assertEqual(multiple_response["task_id"], "local-enhance")
        target_payload = scheduled.call_args_list[0].args[2]
        multiple_payload = scheduled.call_args_list[1].args[2]
        self.assertEqual(
            (target_payload["target_width"], target_payload["target_height"]),
            (3840, 2160),
        )
        self.assertEqual(multiple_payload["multiple"], 4.0)

        expected = Response(content=b"cloud")
        with patch.object(
            proxy, "forward", new=AsyncMock(return_value=expected)
        ) as forward:
            invalid_payloads = (
                {"image_url": "https://example.test/source.png"},
                {
                    "image_url": "https://example.test/source.png",
                    "target_width": 3840,
                },
                {
                    "image_url": "https://example.test/source.png",
                    "multiple": "invalid",
                },
                {
                    "image_url": "https://example.test/source.png",
                    "multiple": 0,
                },
                {
                    "image_url": "https://example.test/source.png",
                    "multiple": float("nan"),
                },
                {
                    "image_url": "https://example.test/source.png",
                    "multiple": float("inf"),
                },
                {
                    "image_url": "https://example.test/source.png",
                    "target_width": float("inf"),
                    "target_height": 2160,
                },
            )
            for payload in invalid_payloads:
                response = await proxy.generate_image(
                    "enhance", self.json_request(payload), BackgroundTasks()
                )
                self.assertIs(response, expected)
        self.assertEqual(forward.await_count, len(invalid_payloads))

        with (
            patch.object(proxy, "enhance_local_enabled", return_value=False),
            patch.object(
                proxy, "forward", new=AsyncMock(return_value=expected)
            ) as disabled_forward,
            patch.object(proxy, "schedule_generation") as disabled_schedule,
        ):
            response = await proxy.generate_image(
                "enhance",
                self.json_request(
                    {
                        "image_url": "https://example.test/source.png",
                        "multiple": 2,
                    }
                ),
                BackgroundTasks(),
            )
        self.assertIs(response, expected)
        self.assertEqual(
            disabled_forward.await_args.kwargs["reason"], "enhance_local_disabled"
        )
        disabled_schedule.assert_not_called()

    async def test_seedvr2_workflow_target_and_multiple_modes(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        spec = manager.spec_for(
            "image", "enhance", {"image_url": "https://example.test/source.png"}
        )
        upload = AsyncMock(return_value="comfy-input.png")

        target = await manager.render(
            spec,
            {
                "image_url": "https://example.test/source.png",
                "multiple": 2,
                "target_width": 3840,
                "target_height": 2160,
            },
            upload,
        )
        target_resize = target["57"]["inputs"]
        self.assertEqual(target["1"]["inputs"]["image"], "comfy-input.png")
        self.assertEqual(target_resize["resize_type"], "scale dimensions")
        self.assertEqual(target_resize["resize_type.width"], 3840)
        self.assertEqual(target_resize["resize_type.height"], 2160)
        self.assertEqual(target_resize["resize_type.crop"], "disabled")
        self.assertNotIn("resize_type.multiplier", target_resize)
        self.assertEqual(
            request_parameters(
                "image",
                {
                    "image_url": "https://example.test/source.png",
                    "target_width": 3840,
                    "target_height": 2160,
                },
            ),
            "16:9 · 3840×2160 · 8.29MP · 1 图",
        )

        multiple = await manager.render(
            spec,
            {
                "image_url": "https://example.test/source.png",
                "multiple": 4,
            },
            upload,
        )
        multiple_resize = multiple["57"]["inputs"]
        self.assertEqual(multiple_resize["resize_type"], "scale by multiplier")
        self.assertEqual(multiple_resize["resize_type.multiplier"], 4)
        self.assertNotIn("resize_type.width", multiple_resize)
        self.assertNotIn("resize_type.height", multiple_resize)
        self.assertNotIn("resize_type.crop", multiple_resize)

    async def test_seedvr2_simulated_prompt_and_enhance_query(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        payload = {
            "image_url": "https://example.test/source.png",
            "multiple": 2,
            "target_width": 2048,
            "target_height": 1152,
        }
        spec = manager.spec_for("image", "enhance", payload)
        task = self.new_task("image", "enhance")
        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy.preflight, "ensure", new=AsyncMock()),
            patch.object(proxy.manager, "render", new=manager.render),
        ):
            await proxy.process_task(task.id, "image", "enhance", payload, spec)

        completed = proxy.store.get(task.id)
        self.assertEqual(completed.status, "success", completed.error)
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        workflow = FakeComfyUIClient.submit_calls[0][2]
        self.assertEqual(workflow["52"]["class_type"], "UNETLoader")
        self.assertEqual(workflow["57"]["inputs"]["resize_type.width"], 2048)
        self.assertNotIn("resize_type.multiplier", workflow["57"]["inputs"])

        result = await proxy.query_image_task("enhance", task.id, object())
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(result["image_urls"]), 1)
        self.assertEqual(result["image_url"], result["image_urls"][0])

    async def test_panorama_workflow_selection_and_render(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")

        async def upload(source: Any) -> str:
            return "panorama_canvas.png"

        edit_payload = {
            "prompt": "fill green areas",
            "reference_images": ["data:image/png;base64,AAAA"],
            "target_width": 2880,
            "target_height": 1440,
            "seed": 123,
        }
        edit_spec = manager.spec_for("image", "panorama", edit_payload)
        workflow = await manager.render(edit_spec, edit_payload, upload)
        self.assertEqual(workflow["7"]["inputs"]["image"], "panorama_canvas.png")
        self.assertEqual(workflow["8"]["inputs"]["prompt"], "fill green areas")
        self.assertEqual(workflow["11"]["inputs"]["seed"], 123)
        self.assertEqual(workflow["21"]["inputs"]["resize_type.width"], 2880)
        self.assertEqual(workflow["21"]["inputs"]["resize_type.height"], 1440)
        self.assertEqual(workflow["28"]["class_type"], "SaveImage")

        t2i_payload = {"prompt": "four season panorama", "size": "2880x1440"}
        t2i_spec = manager.spec_for("image", "panorama", t2i_payload)
        t2i = await manager.render(t2i_spec, t2i_payload, upload)
        self.assertNotIn("14", t2i)
        self.assertEqual(t2i["23:5"]["inputs"]["width"], 2880)
        self.assertEqual(t2i["23:5"]["inputs"]["height"], 1440)
        self.assertEqual(t2i["23:24"]["inputs"]["value"], "four season panorama")

    async def test_remove_background_route_normalizes_image_path_and_queries(self) -> None:
        source = "data:image/png;base64,AAAA"
        with patch.object(
            proxy, "schedule_generation", return_value={"task_id": "remove-bg"}
        ) as scheduled:
            response = await proxy.generate_image(
                "remove-background",
                self.json_request({"image_path": source}),
                BackgroundTasks(),
            )

        self.assertEqual(response["task_id"], "remove-bg")
        kind, provider, payload = scheduled.call_args.args[:3]
        self.assertEqual((kind, provider), ("image", "remove-background"))
        self.assertEqual(payload["image_path"], source)
        self.assertEqual(payload["image_paths"], [source])

        task = self.new_task("image", "remove-background")
        output = make_comfy_file(
            self.output_dir, "birefnet-cutout_00001_.png", b"png", "image/png"
        )
        proxy.store.complete(task.id, [output], "prompt-remove-bg")
        result = await proxy.query_image_task("remove-background", task.id, object())
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["image_url"], result["image_urls"][0])

        expected = Response(content=b"cloud")
        with (
            patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward,
            patch.object(proxy, "schedule_generation") as denied_schedule,
        ):
            for payload in ({}, {"image_path": ""}, {"image_path": 123}):
                response = await proxy.generate_image(
                    "remove-background",
                    self.json_request(payload),
                    BackgroundTasks(),
                )
                self.assertIs(response, expected)
        self.assertEqual(forward.await_count, 3)
        denied_schedule.assert_not_called()

        with (
            patch.object(
                proxy, "remove_background_local_enabled", return_value=False
            ),
            patch.object(
                proxy, "forward", new=AsyncMock(return_value=expected)
            ) as disabled_forward,
            patch.object(proxy, "schedule_generation") as disabled_schedule,
        ):
            response = await proxy.generate_image(
                "remove-background",
                self.json_request({"image_path": source}),
                BackgroundTasks(),
            )
        self.assertIs(response, expected)
        self.assertEqual(
            disabled_forward.await_args.kwargs["reason"],
            "remove_background_local_disabled",
        )
        disabled_schedule.assert_not_called()

    async def test_layer_decompose_route_separates_base_and_layers(self) -> None:
        task = self.new_task("image", "layer-decompose")
        outputs = [
            make_comfy_file(
                self.output_dir, "qwen-layered-full_00001_.png", b"full", "image/png"
            ),
            make_comfy_file(
                self.output_dir, "qwen-layered-layers_00001_.png", b"layer-1", "image/png"
            ),
            make_comfy_file(
                self.output_dir, "qwen-layered-layers_00002_.png", b"layer-2", "image/png"
            ),
        ]
        proxy.store.complete(task.id, outputs, "prompt-layered")
        file_ids = proxy.store.get(task.id).file_ids
        payload = {
            "image": "https://example.test/source.png",
            "prompt": "拆分图层",
            "size": "auto",
            "output_format": "png",
            "optimize_mode": "standard",
            "watermark": False,
        }
        with patch.object(
            proxy, "schedule_generation", return_value={"task_id": task.id}
        ) as scheduled:
            response = await proxy.generate_layer_decompose(
                self.json_request(payload), BackgroundTasks()
            )

        _, provider, local_payload = scheduled.call_args.args[:3]
        self.assertEqual(provider, "layer-decompose")
        self.assertEqual(local_payload["image_paths"], [payload["image"]])
        self.assertEqual(local_payload["layers"], 2)
        self.assertEqual(
            response["base_image_url"],
            f"http://127.0.0.1:8787/__proxy/files/{file_ids[0]}",
        )
        self.assertEqual(
            [layer["image_url"] for layer in response["layers"]],
            [
                f"http://127.0.0.1:8787/__proxy/files/{file_ids[1]}",
                f"http://127.0.0.1:8787/__proxy/files/{file_ids[2]}",
            ],
        )
        self.assertEqual([layer["z_index"] for layer in response["layers"]], [0, 1])
        self.assertTrue(
            all(layer["size"] == "" for layer in response["layers"])
        )
        self.assertTrue(
            proxy.is_generation_request(
                "POST", "/api/v1/image/seedream/layer-decompose"
            )
        )

        expected = Response(content=b"cloud")
        denied = [
            {**payload, "image": ""},
            {**payload, "size": "2K"},
            {**payload, "output_format": "jpeg"},
            {**payload, "optimize_mode": "fast"},
            {**payload, "watermark": True},
            {**payload, "prompt": 123},
            {**payload, "layers": 0},
            {**payload, "layers": 17},
            {**payload, "layers": "3"},
            {**payload, "layers": True},
        ]
        with (
            patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward,
            patch.object(proxy, "schedule_generation") as denied_schedule,
        ):
            for item in denied:
                response = await proxy.generate_layer_decompose(
                    self.json_request(item), BackgroundTasks()
                )
                self.assertIs(response, expected)
        self.assertEqual(forward.await_count, len(denied))
        denied_schedule.assert_not_called()

    async def test_layer_decompose_accepts_variable_layer_count(self) -> None:
        task = self.new_task("image", "layer-decompose")
        outputs = [
            make_comfy_file(
                self.output_dir, "qwen-layered-full_00001_.png", b"full", "image/png"
            ),
            make_comfy_file(
                self.output_dir, "qwen-layered-layers_00001_.png", b"layer-1", "image/png"
            ),
            make_comfy_file(
                self.output_dir, "qwen-layered-layers_00002_.png", b"layer-2", "image/png"
            ),
            make_comfy_file(
                self.output_dir, "qwen-layered-layers_00003_.png", b"layer-3", "image/png"
            ),
        ]
        proxy.store.complete(task.id, outputs, "prompt-layered")
        payload = {
            "image": "https://example.test/source.png",
            "prompt": "",
            "layers": 3,
        }
        with patch.object(
            proxy, "schedule_generation", return_value={"task_id": task.id}
        ) as scheduled:
            response = await proxy.generate_layer_decompose(
                self.json_request(payload), BackgroundTasks()
            )

        _, provider, local_payload = scheduled.call_args.args[:3]
        self.assertEqual(provider, "layer-decompose")
        self.assertEqual(local_payload["layers"], 3)
        self.assertEqual(len(response["layers"]), 3)
        self.assertEqual([layer["z_index"] for layer in response["layers"]], [0, 1, 2])

    async def test_layer_decompose_requires_base_and_at_least_one_layer(self) -> None:
        task = self.new_task("image", "layer-decompose")
        outputs = [
            make_comfy_file(
                self.output_dir, "qwen-layered-full_00001_.png", b"full", "image/png"
            )
        ]
        proxy.store.complete(task.id, outputs, "prompt-layered")
        payload = {"image": "https://example.test/source.png", "prompt": ""}
        with patch.object(
            proxy, "schedule_generation", return_value={"task_id": task.id}
        ):
            response = await proxy.generate_layer_decompose(
                self.json_request(payload), BackgroundTasks()
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("图层任务输出不完整", response.body.decode("utf-8"))

    async def test_layer_decompose_takeover_switch_defaults_on_and_forwards_when_off(
        self,
    ) -> None:
        self.assertTrue(proxy.layer_local_enabled())
        payload = {
            "image": "https://example.test/source.png",
            "prompt": "拆分图层",
            "size": "auto",
            "output_format": "png",
            "optimize_mode": "standard",
            "watermark": False,
        }
        expected = Response(content=b"cloud")
        with (
            patch.object(proxy, "layer_local_enabled", return_value=False),
            patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward,
            patch.object(proxy, "schedule_generation") as denied_schedule,
        ):
            response = await proxy.generate_layer_decompose(
                self.json_request(payload), BackgroundTasks()
            )
        self.assertIs(response, expected)
        self.assertEqual(forward.await_args.kwargs["reason"], "layer_local_disabled")
        denied_schedule.assert_not_called()

    async def test_birefnet_and_qwen_production_workflow_bindings(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        upload = AsyncMock(return_value="comfy-source.png")

        remove_payload = {"image_paths": ["https://example.test/source.png"]}
        remove_spec = manager.spec_for("image", "remove-background", remove_payload)
        remove = await manager.render(remove_spec, remove_payload, upload)
        self.assertEqual(remove["1"]["inputs"]["image"], "comfy-source.png")
        self.assertEqual(remove["4"]["class_type"], "InvertMask")
        self.assertEqual(remove["5"]["inputs"]["alpha"], ["4", 0])

        layer_payload = {
            "image_paths": ["https://example.test/source.png"],
            "prompt": "保留各元素",
            "seed": 1234,
        }
        layer_spec = manager.spec_for("image", "layer-decompose", layer_payload)
        layer = await manager.render(layer_spec, layer_payload, upload)
        self.assertEqual(layer["1"]["inputs"]["image"], "comfy-source.png")
        self.assertEqual(layer["7"]["inputs"]["text"], "保留各元素")
        self.assertEqual(layer["13"]["inputs"]["seed"], 1234)
        self.assertEqual(layer["12"]["inputs"]["layers"], 2)
        self.assertEqual(layer["13"]["inputs"]["steps"], 20)
        self.assertEqual(layer["17"]["inputs"]["filename_prefix"], "proxy/qwen-layered-layers")
        self.assertEqual(layer["21"]["inputs"]["filename_prefix"], "proxy/qwen-layered-full")

        four = {**layer_payload, "layers": 4}
        four_spec = manager.spec_for("image", "layer-decompose", four)
        rendered_four = await manager.render(four_spec, four, upload)
        self.assertEqual(rendered_four["12"]["inputs"]["layers"], 4)
        self.assertEqual(rendered_four["7"]["inputs"]["text"], "保留各元素")

        for provider in ("remove-background", "layer-decompose"):
            with self.subTest(provider=provider):
                with self.assertRaisesRegex(WorkflowError, "最多支持 1 张"):
                    manager.spec_for(
                        "image",
                        provider,
                        {"image_paths": ["https://example.test/1.png", "https://example.test/2.png"]},
                    )

    async def test_file_upload_uses_cloud_passthrough(self) -> None:
        boundary = "b"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="a"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode() + b"voice-bytes" + f"\r\n--{boundary}--\r\n".encode()
        uploaded: list[httpx.Request] = []

        def cloud_handler(request: httpx.Request) -> httpx.Response:
            uploaded.append(request)
            return httpx.Response(201, json={"file_url": "https://cloud.test/voice.wav"})

        cloud = httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler))
        proxy.app.state.cloud_client = cloud
        before = proxy.store.count()
        try:
            status, response_body, _messages = await self.asgi_call(
                proxy.app,
                [body],
                "/api/v1/files/upload",
                headers=[
                    (
                        b"content-type",
                        f"multipart/form-data; boundary={boundary}".encode(),
                    )
                ],
            )
        finally:
            await cloud.aclose()

        self.assertEqual(status, 201)
        self.assertEqual(
            json.loads(response_body), {"file_url": "https://cloud.test/voice.wav"}
        )
        self.assertEqual(proxy.store.count(), before)
        self.assertEqual(len(uploaded), 1)
        self.assertEqual(uploaded[0].method, "POST")
        self.assertEqual(uploaded[0].url, "http://cloud.test/api/v1/files/upload")
        self.assertEqual(uploaded[0].content, body)
        self.assertEqual(
            uploaded[0].headers["content-type"],
            f"multipart/form-data; boundary={boundary}",
        )

    async def test_unknown_local_task_still_uses_cloud_passthrough(self) -> None:
        expected = Response(content=b"cloud")
        with patch.object(proxy, "forward", new=AsyncMock(return_value=expected)) as forward:
            result = await proxy.query_video_task("not-local", object())
        self.assertIs(result, expected)
        forward.assert_awaited_once()

    async def test_music3_generation_routes_and_cloud_fallback(self) -> None:
        instrumental_background = BackgroundTasks()
        result = await proxy.generate_music(
            self.json_request(
                {
                    "model": " Music_3.0 ",
                    "prompt": "本地器乐路由",
                    "is_instrumental": True,
                }
            ),
            instrumental_background,
        )
        instrumental = proxy.store.get(result["task_id"])
        assert instrumental is not None
        self.assertEqual(instrumental.kind, "audio")
        self.assertEqual(instrumental.provider, "minimax")
        self.assertEqual(instrumental_background.tasks[0].args[3]["lyrics"], "")

        vocal_background = BackgroundTasks()
        result = await proxy.generate_music(
            self.json_request(
                {
                    "model": "Music-3.0",
                    "prompt": "本地人声路由",
                    "is_instrumental": False,
                    "lyrics": "[Verse]\n本地歌词",
                }
            ),
            vocal_background,
        )
        self.assertEqual(proxy.store.get(result["task_id"]).kind, "audio")
        self.assertEqual(
            vocal_background.tasks[0].args[3]["lyrics"],
            "[Verse]\n本地歌词",
        )

        fallback_payloads = [
            {"model": "music-2.0", "prompt": "其他模型", "is_instrumental": True},
            {
                "model": "music-3.0",
                "prompt": "封面",
                "is_instrumental": True,
                "audio_url": "https://example.test/source.mp3",
            },
            {
                "model": "music-3.0",
                "prompt": "参考音频",
                "is_instrumental": True,
                "reference_audios": ["https://example.test/source.mp3"],
            },
            {"model": "music-3.0", "prompt": "缺歌词", "is_instrumental": False},
            {
                "model": "music-3.0",
                "prompt": "空白歌词",
                "is_instrumental": False,
                "lyrics": "  ",
            },
        ]
        with patch.object(
            proxy,
            "forward",
            new=AsyncMock(return_value=Response(status_code=202)),
        ) as cloud:
            for payload in fallback_payloads:
                before = proxy.store.count()
                response = await proxy.generate_music(
                    self.json_request(payload), BackgroundTasks()
                )
                self.assertEqual(response.status_code, 202)
                self.assertEqual(proxy.store.count(), before)

            invalid = self.json_request({})
            invalid.json = AsyncMock(side_effect=ValueError("invalid JSON"))
            before = proxy.store.count()
            response = await proxy.generate_music(invalid, BackgroundTasks())
            self.assertEqual(response.status_code, 202)
            self.assertEqual(proxy.store.count(), before)
            self.assertEqual(cloud.await_count, len(fallback_payloads) + 1)

    async def test_music_task_query_states_and_forwarding(self) -> None:
        task = self.new_task("audio", "minimax")
        result = await proxy.query_music_task(task.id, object())
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["task_id"], task.id)

        proxy.store.mark_running(task.id, "music-query", "http://comfy-0.test")
        result = await proxy.query_music_task(task.id, object())
        self.assertEqual(result["status"], "running")
        self.assertEqual(result["provider_task_id"], "music-query")

        proxy.store.fail(task.id, "音乐预检失败")
        result = await proxy.query_music_task(task.id, object())
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "音乐预检失败")
        self.assertEqual(result["base"]["message"], "音乐预检失败")
        self.assertEqual(result["base_resp"]["status_code"], 500)

        no_file, created = proxy.store.get_or_create("audio", "minimax", "music-no-file")
        self.assertTrue(created)
        proxy.store.complete(no_file.id, [], "music-no-file")
        result = await proxy.query_music_task(no_file.id, object())
        self.assertEqual(result["status"], "running")

        image_task = self.new_task("image", "minimax")
        with patch.object(
            proxy,
            "forward",
            new=AsyncMock(return_value=Response()),
        ) as cloud:
            response = await proxy.query_music_task(image_task.id, object())
            self.assertEqual(response.status_code, 200)
            response = await proxy.query_music_task("unknown-music", object())
            self.assertEqual(response.status_code, 200)
            self.assertEqual(cloud.await_count, 2)

    async def test_audio_task_completes_through_existing_pipeline(self) -> None:
        spec = proxy.manager.spec_for("audio", "minimax", {})
        payload = {
            "model": "music-3.0",
            "prompt": "完整音频管线",
            "lyrics": "",
            "seed": 991,
            "is_instrumental": True,
        }
        task = self.new_task("audio", "minimax")
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        with patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)):
            await proxy.process_task(task.id, "audio", "minimax", payload, spec)
        stored = proxy.store.get(task.id)
        assert stored is not None
        self.assertEqual(stored.status, "success")
        self.assertEqual(stored.provider_task_id, FakeComfyUIClient.prompt_id)
        self.assertEqual(len(stored.file_ids), 1)
        audio = proxy.store.get_file(stored.file_ids[0])
        assert audio is not None
        self.assertEqual(audio.media_type, "audio/mpeg")
        self.assertEqual(audio.path.read_bytes(), b"generated-content")
        self.assertEqual(
            FakeComfyUIClient.submit_calls[0][2]["37:38"]["inputs"]["seed"],
            991,
        )
        result = await proxy.query_music_task(task.id, object())
        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["audio_url"],
            f"http://127.0.0.1:8787/__proxy/files/{audio.id}",
        )

    async def test_process_records_ordered_phase_timings_and_health_aggregates(self) -> None:
        task = self.new_task()
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        with (
            patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)),
            patch.object(proxy, "_record_timing", wraps=proxy._record_timing) as record,
        ):
            await proxy.process_task(
                task.id,
                "image",
                "minimax",
                {"prompt": "image"},
                proxy.manager.spec_for("image", "minimax", {}),
            )

        calls = record.call_args_list
        self.assertEqual(
            [call.args[1] for call in calls],
            ["prepare", "submit", "queue_execute", "output_download"],
        )
        self.assertTrue(all(call.args[0] == task.id for call in calls))
        self.assertEqual(calls[1].kwargs["prompt_id"], "prompt-fake")
        self.assertEqual(calls[2].kwargs["instance_url"], "http://comfy-0.test")
        self.assertTrue(all(call.args[3] == "success" for call in calls))
        health = await proxy.health()
        for phase in ("prepare", "submit", "queue_execute", "output_download"):
            self.assertEqual(health["timings"][phase]["count"], 1)
        self.assertEqual(health["timings"]["queue_execute"]["total_ms"], 1)
        self.assertEqual(health["timings"]["output_download"]["total_ms"], 2)

    async def test_submission_unknown_records_separate_reconcile_phase(self) -> None:
        task = self.new_task()
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        FakeComfyUIClient.submit_unknown = True
        with (
            patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)),
            patch.object(proxy, "_record_timing", wraps=proxy._record_timing) as record,
        ):
            await proxy.process_task(
                task.id,
                "image",
                "minimax",
                {"prompt": "image"},
                proxy.manager.spec_for("image", "minimax", {}),
            )

        phases = {call.args[1]: call for call in record.call_args_list}
        self.assertEqual(
            list(phases),
            ["prepare", "submit", "reconcile", "queue_execute", "output_download"],
        )
        self.assertEqual(phases["submit"].args[3], "unknown")
        self.assertEqual(phases["reconcile"].args[3], "success")
        self.assertEqual(phases["reconcile"].kwargs["prompt_id"], "prompt-fake")
        self.assertEqual(proxy.store.get(task.id).status, "success")

    async def test_recovery_records_only_post_restart_phases(self) -> None:
        task = self.new_task()
        proxy.store.set_instance(task.id, "http://comfy-0.test")
        proxy.store.mark_submitting(task.id)
        proxy.store.mark_running(task.id, "prompt-running", "http://comfy-0.test")
        with (
            patch.object(proxy, "ComfyUIClient", FakeComfyUIClient),
            patch.object(proxy, "_record_timing", wraps=proxy._record_timing) as record,
        ):
            await proxy.recover_task(task.id)

        calls = record.call_args_list
        self.assertEqual(
            [call.args[1] for call in calls],
            ["recovery_probe", "queue_execute", "output_download"],
        )
        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertTrue(all(call.kwargs["recovered"] for call in calls))
        self.assertTrue(all(call.kwargs["initial_status"] == "running" for call in calls))
        health = await proxy.health()
        self.assertEqual(health["timings"]["prepare"]["count"], 0)
        self.assertEqual(health["timings"]["submit"]["count"], 0)
        self.assertEqual(health["timings"]["recovery_probe"]["count"], 1)

    async def test_health_timing_aggregation_and_structured_fields(self) -> None:
        with self.assertLogs(proxy.logger.name, level="INFO") as captured:
            proxy._record_timing(
                "task-timing",
                "prepare",
                0.01,
                "success",
                instance_url="http://comfy-0.test",
            )
            proxy._record_timing(
                "task-timing",
                "prepare",
                0.02,
                "failed",
                prompt_id="prompt-timing",
            )
        health = await proxy.health()
        self.assertEqual(set(health["timings"]), set(proxy.TIMING_PHASES))
        self.assertEqual(
            health["timings"]["prepare"],
            {"count": 2, "total_ms": 30, "avg_ms": 15.0, "max_ms": 20},
        )
        message = "\n".join(captured.output)
        for field in (
            "task_id=task-timing",
            "prompt_id=prompt-timing",
            "instance_url=http://comfy-0.test",
            "phase=prepare",
            "duration_ms=20",
            "outcome=failed",
            "recovered=false",
        ):
            self.assertIn(field, message)

    async def test_wait_observer_covers_success_failure_and_cancellation(self) -> None:
        outputs = {
            "9": {
                "images": [{"filename": "done.png", "type": "output"}]
            }
        }
        calls: list[str] = []

        def success_handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            if request.url.path.startswith("/history/"):
                return httpx.Response(
                    200,
                    json={
                        "prompt-observer": {
                            "status": {"status_str": "success", "completed": True},
                            "outputs": outputs,
                        }
                    },
                )
            return httpx.Response(
                200, content=b"image", headers={"Content-Type": "image/png"}
            )

        client = await self.download_client(success_handler)
        observations: list[tuple[str, str, float]] = []
        async with client:
            files = await client.wait_for_result(
                "prompt-observer",
                "image",
                self.output_dir,
                phase_observer=lambda *args: observations.append(args),
            )
        self.assertEqual(files[0].path.read_bytes(), b"image")
        self.assertEqual(
            [(phase, outcome) for phase, outcome, _ in observations],
            [("queue_execute", "success"), ("output_download", "success")],
        )
        self.assertTrue(all(duration >= 0 for _, _, duration in observations))

        def error_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "prompt-error": {
                        "status": {"status_str": "error", "messages": ["boom"]}
                    }
                },
            )

        client = await self.download_client(error_handler)
        observations = []
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "boom"):
                await client.wait_for_result(
                    "prompt-error",
                    "image",
                    self.output_dir,
                    phase_observer=lambda *args: observations.append(args),
                )
        self.assertEqual(
            [(phase, outcome) for phase, outcome, _ in observations],
            [("queue_execute", "failed")],
        )

        def download_error_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/history/"):
                return httpx.Response(
                    200,
                    json={
                        "prompt-download-error": {
                            "status": {"status_str": "success", "completed": True},
                            "outputs": outputs,
                        }
                    },
                )
            return httpx.Response(500, content=b"download failed")

        client = await self.download_client(
            download_error_handler,
            output_download_retries=0,
            output_download_retry_backoff_seconds=0,
        )
        observations = []
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "HTTP 500"):
                await client.wait_for_result(
                    "prompt-download-error",
                    "image",
                    self.output_dir,
                    phase_observer=lambda *args: observations.append(args),
                )
        self.assertEqual(
            [(phase, outcome) for phase, outcome, _ in observations],
            [("queue_execute", "success"), ("output_download", "failed")],
        )

        started = asyncio.Event()
        blocked = asyncio.Event()

        def blocked_download_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/history/"):
                return httpx.Response(
                    200,
                    json={
                        "prompt-download-cancelled": {
                            "status": {"status_str": "success", "completed": True},
                            "outputs": outputs,
                        }
                    },
                )
            return httpx.Response(
                200,
                stream=AsyncChunks([b"image"], started=started, block=blocked),
                headers={"Content-Type": "image/png"},
            )

        client = await self.download_client(blocked_download_handler)
        observations = []
        async with client:
            downloading = asyncio.create_task(
                client.wait_for_result(
                    "prompt-download-cancelled",
                    "image",
                    self.output_dir,
                    phase_observer=lambda *args: observations.append(args),
                )
            )
            await asyncio.wait_for(started.wait(), timeout=1)
            downloading.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await downloading
        self.assertEqual(
            [(phase, outcome) for phase, outcome, _ in observations],
            [("queue_execute", "success"), ("output_download", "cancelled")],
        )

        history_calls = 0

        def pending_handler(request: httpx.Request) -> httpx.Response:
            nonlocal history_calls
            history_calls += 1
            return httpx.Response(200, json={})

        client = await self.download_client(pending_handler, poll_interval_seconds=10)
        observations = []
        async with client:
            pending = asyncio.create_task(
                client.wait_for_result(
                    "prompt-cancelled",
                    "image",
                    self.output_dir,
                    phase_observer=lambda *args: observations.append(args),
                )
            )
            while history_calls == 0:
                await asyncio.sleep(0)
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
        self.assertEqual(
            [(phase, outcome) for phase, outcome, _ in observations],
            [("queue_execute", "cancelled")],
        )

    async def test_wait_observer_failure_does_not_change_task_result(self) -> None:
        outputs = {
            "9": {"images": [{"filename": "done.png", "type": "output"}]}
        }

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/history/"):
                return httpx.Response(
                    200,
                    json={
                        "prompt-observer-error": {
                            "status": {"status_str": "success", "completed": True},
                            "outputs": outputs,
                        }
                    },
                )
            return httpx.Response(200, content=b"image")

        def broken_observer(*args) -> None:
            raise RuntimeError("observer failed")

        client = await self.download_client(handler)
        async with client:
            files = await client.wait_for_result(
                "prompt-observer-error",
                "image",
                self.output_dir,
                phase_observer=broken_observer,
            )
        self.assertEqual(files[0].path.read_bytes(), b"image")



class ConfigKeyWarningTests(ProxyStateTestCase):
    def manager_with_configs(self, base: str, user: str | None = None) -> WorkflowManager:
        root = Path(self.temp.name)
        config_path = root / "config.yaml"
        config_path.write_text(base, encoding="utf-8")
        user_path = root / "config.user.yaml"
        if user is not None:
            user_path.write_text(user, encoding="utf-8")
        return WorkflowManager(
            config_path,
            user_config_path=user_path if user is not None else None,
        )

    def test_unknown_base_and_workflow_keys_warn_without_values(self) -> None:
        secret = "do-not-print-this-value"
        with self.assertLogs(WorkflowManager.__module__, level="WARNING") as captured:
            manager = self.manager_with_configs(
                f"""\
unknown_top_level: true
comfyui:
  poll_interval_secnds: 2
cloud:
  api_token: {secret}
workflows:
  video:
    default:
      text_to_video:
        template: unused.json
        max_reference_image: 1
        bindings:
          prompt:
            node: "6"
            input: text
            context: prompt
"""
            )

        output = "\n".join(captured.output)
        config_path = Path(self.temp.name) / "config.yaml"
        self.assertIn("基础配置", output)
        self.assertIn(str(config_path), output)
        self.assertIn("unknown_top_level", output)
        self.assertIn("comfyui.poll_interval_secnds", output)
        self.assertIn("cloud.api_token", output)
        self.assertIn(
            "workflows.video.default.text_to_video.max_reference_image", output
        )
        self.assertNotIn(secret, output)
        self.assertEqual(manager.config["cloud"]["api_token"], secret)

    def test_unknown_user_override_is_located_and_merge_is_unchanged(self) -> None:
        with self.assertLogs(WorkflowManager.__module__, level="WARNING") as captured:
            manager = self.manager_with_configs(
                """\
server:
  port: 8787
  max_active_tasks: 3
""",
                """\
server:
  max_active_tasks: 1
  max_active_task: 2
workflows:
  image:
    default:
      t2i:
        template: unused.json
        resoluton_megapixels: {}
""",
            )

        output = "\n".join(captured.output)
        user_path = Path(self.temp.name) / "config.user.yaml"
        self.assertIn("用户覆盖配置", output)
        self.assertIn(str(user_path), output)
        self.assertIn("server.max_active_task", output)
        self.assertIn("workflows.image.default.t2i.resoluton_megapixels", output)
        self.assertNotIn("基础配置", output)
        self.assertEqual(manager.config["server"]["port"], 8787)
        self.assertEqual(manager.config["server"]["max_active_tasks"], 1)
        self.assertEqual(manager.config["server"]["max_active_task"], 2)

    def test_dynamic_workflow_and_value_map_names_are_not_warned(self) -> None:
        with self.assertNoLogs(WorkflowManager.__module__, level="WARNING"):
            self.manager_with_configs(
                """\
comfyui:
  base_url: http://127.0.0.1:8000
desktop:
  auto_start: false
value_maps:
  arbitrary_request_field:
    custom_option: 1
workflows:
  video:
    custom_provider:
      custom_mode:
        template: unused.json
        fps: 24
        frames_offset: -1
        min_reference_images: 1
        max_reference_images: 9
        max_reference_audios: 3
        resolution_megapixels:
          custom_resolution: 1.0
        bindings:
          arbitrary_request_field:
            node: "6"
            input: text
        optional_inputs:
          arbitrary_request_field: []
        optional_nodes:
          arbitrary_request_field: []
        value_maps:
          arbitrary_request_field:
            custom_option: 2
"""
            )

    def test_production_config_has_no_unknown_keys(self) -> None:
        with self.assertNoLogs(WorkflowManager.__module__, level="WARNING"):
            WorkflowManager(ROOT / "config.yaml")


class H3FirstLastFrameTests(ProxyStateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager = WorkflowManager(ROOT / "config.yaml")

    def test_last_frame_selects_first_last_workflow(self) -> None:
        spec = self.manager.spec_for(
            "video",
            "minimax_v3",
            {
                "first_frame_image": "https://assets.test/first.png",
                "last_frame_image": "https://assets.test/last.png",
            },
        )
        self.assertIn("i2v_first_last", spec["template"])

    def test_last_frame_only_still_uses_first_last_workflow(self) -> None:
        spec = self.manager.spec_for(
            "video", "minimax_v3", {"last_frame_image": "https://assets.test/last.png"}
        )
        self.assertIn("i2v_first_last", spec["template"])

    def test_first_frame_only_keeps_existing_i2v_workflow(self) -> None:
        spec = self.manager.spec_for(
            "video", "minimax_v3", {"first_frame_image": "https://assets.test/first.png"}
        )
        self.assertIn("api_video_minimax_h3_i2v.json", spec["template"])

    async def test_both_frames_bind_and_upload(self) -> None:
        payload = {
            "prompt": "从首帧过渡到末帧",
            "first_frame_image": "https://assets.test/first.png",
            "last_frame_image": "https://assets.test/last.png",
            "seed": 3,
        }
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        upload_image = AsyncMock(side_effect=["first.png", "last.png"])
        workflow = await self.manager.render(spec, payload, upload_image)

        self.assertEqual(workflow["114"]["inputs"]["image"], "first.png")
        self.assertEqual(workflow["140"]["inputs"]["image"], "last.png")
        inputs = workflow["105:104"]["inputs"]
        self.assertEqual(inputs["first_frame"], ["114", 0])
        self.assertEqual(inputs["last_frame"], ["140", 0])
        self.assertEqual(inputs["prompt"], "从首帧过渡到末帧")
        self.assertEqual(workflow["105:15"]["inputs"]["noise_seed"], 3)

    async def test_single_frame_prunes_absent_side(self) -> None:
        payload = {"last_frame_image": "https://assets.test/last.png"}
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        upload_image = AsyncMock(return_value="last.png")
        workflow = await self.manager.render(spec, payload, upload_image)

        self.assertNotIn("114", workflow)
        inputs = workflow["105:104"]["inputs"]
        self.assertNotIn("first_frame", inputs)
        self.assertEqual(inputs["last_frame"], ["140", 0])
        upload_image.assert_awaited_once_with("https://assets.test/last.png")


class H3ReferenceVideoTests(ProxyStateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager = WorkflowManager(ROOT / "config.yaml")

    def test_multiple_reference_videos_select_reference_video_workflow(self) -> None:
        spec = self.manager.spec_for(
            "video",
            "minimax_v3",
            {
                "reference_videos": [
                    "https://assets.test/one.mp4",
                    "https://assets.test/two.mp4",
                ]
            },
        )
        self.assertIn("r2v_video.json", spec["template"])

    def test_reference_mode_overrides_auto_split(self) -> None:
        videos = ["https://assets.test/one.mp4"]
        explicit = self.manager.spec_for(
            "video",
            "minimax_v3",
            {"reference_videos": videos, "reference_mode": "reference_video_to_video"},
        )
        self.assertIn("r2v_video.json", explicit["template"])

        control = self.manager.spec_for(
            "video",
            "minimax_v3",
            {
                "reference_videos": videos * 2,
                "reference_mode": "control_video",
            },
        )
        self.assertIn("fun_controlnet_union", control["template"])

    def test_invalid_reference_mode_is_rejected(self) -> None:
        with self.assertRaisesRegex(WorkflowError, "reference_mode 仅支持"):
            self.manager.spec_for(
                "video",
                "minimax_v3",
                {
                    "reference_videos": ["https://assets.test/one.mp4"],
                    "reference_mode": "unknown",
                },
            )

    async def test_three_reference_videos_bind_frames_and_audio(self) -> None:
        videos = [f"https://assets.test/{index}.mp4" for index in range(3)]
        payload = {"prompt": "<Video 1> 的运镜", "reference_videos": videos}
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        upload_video = AsyncMock(side_effect=["v0.mp4", "v1.mp4", "v2.mp4"])
        workflow = await self.manager.render(
            spec, payload, AsyncMock(), upload_video=upload_video
        )

        inputs = workflow["136"]["inputs"]
        for index in range(3):
            loader = str(200 + index)
            decoder = str(210 + index)
            self.assertEqual(workflow[loader]["inputs"]["file"], f"v{index}.mp4")
            self.assertEqual(workflow[decoder]["inputs"]["video"], [loader, 0])
            self.assertEqual(inputs[f"ref_videos.ref_video_{index}"], [decoder, 0])
            self.assertEqual(
                inputs[f"ref_video_audios.ref_video_audio_{index}"], [decoder, 1]
            )
        self.assertFalse(any(key.startswith("ref_images.") for key in inputs))
        self.assertFalse(any(key.startswith("ref_audios.") for key in inputs))
        self.assertEqual(inputs["prompt"], ["138", 0])
        self.assertEqual(workflow["138"]["inputs"]["value"], "<Video 1> 的运镜")

    async def test_two_reference_videos_prune_third_branch(self) -> None:
        videos = ["https://assets.test/one.mp4", "https://assets.test/two.mp4"]
        payload = {"reference_videos": videos}
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        upload_video = AsyncMock(side_effect=["one.mp4", "two.mp4"])
        workflow = await self.manager.render(
            spec, payload, AsyncMock(), upload_video=upload_video
        )

        self.assertNotIn("202", workflow)
        self.assertNotIn("212", workflow)
        inputs = workflow["136"]["inputs"]
        self.assertNotIn("ref_videos.ref_video_2", inputs)
        self.assertNotIn("ref_video_audios.ref_video_audio_2", inputs)
        self.assertIn("ref_videos.ref_video_1", inputs)

    def test_reference_videos_still_reject_images_and_first_frame(self) -> None:
        for payload in (
            {
                "reference_videos": ["https://assets.test/one.mp4"],
                "reference_images": ["https://assets.test/pic.png"],
            },
            {
                "reference_videos": ["https://assets.test/one.mp4"],
                "first_frame_image": "https://assets.test/first.png",
            },
        ):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(WorkflowError, "控制视频模板不支持"):
                    self.manager.spec_for("video", "minimax_v3", payload)


class H3AdaptiveRatioTests(ProxyStateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager = WorkflowManager(ROOT / "config.yaml")

    @staticmethod
    def _png_data_url(width: int, height: int) -> str:
        image = Image.new("RGB", (width, height), (20, 40, 60))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()

    async def _render_adaptive(self, payload, *, image=None, video=None):
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        probe_image = AsyncMock(return_value=image)
        probe_video = AsyncMock(return_value=video)
        workflow = await self.manager.render(
            spec,
            payload,
            AsyncMock(return_value="input.png"),
            AsyncMock(return_value="input.mp4"),
            upload_audio=AsyncMock(return_value="input.mp3"),
            probe_image_dimensions=probe_image,
            probe_video_dimensions=probe_video,
        )
        return workflow, probe_image, probe_video

    async def test_adaptive_uses_first_reference_image_ratio(self) -> None:
        workflow, probe_image, probe_video = await self._render_adaptive(
            {
                "prompt": "跟随参考图",
                "ratio": "adaptive",
                "reference_images": ["https://assets.test/first.png"],
            },
            image=(1080, 1920),
        )
        self.assertEqual(workflow["115"]["inputs"]["aspect_ratio"], "9:16 (Portrait Widescreen)")
        probe_image.assert_awaited_once_with("https://assets.test/first.png")
        probe_video.assert_not_awaited()

    async def test_adaptive_uses_aspect_ratio_field_first_frame(self) -> None:
        workflow, probe_image, _ = await self._render_adaptive(
            {
                "prompt": "首帧运镜",
                "aspect_ratio": " Adaptive ",
                "first_frame_image": "https://assets.test/first.png",
            },
            image=(1920, 1080),
        )
        self.assertEqual(workflow["115"]["inputs"]["aspect_ratio"], "16:9 (Widescreen)")
        probe_image.assert_awaited_once_with("https://assets.test/first.png")

    async def test_adaptive_probes_reference_video_last_frame(self) -> None:
        workflow, probe_image, probe_video = await self._render_adaptive(
            {
                "prompt": "参考视频",
                "ratio": "adaptive",
                "reference_videos": ["https://assets.test/reference.mp4"],
            },
            image=(1920, 1080),
            video=(1080, 1920),
        )
        self.assertEqual(workflow["115"]["inputs"]["aspect_ratio"], "9:16 (Portrait Widescreen)")
        probe_image.assert_not_awaited()
        probe_video.assert_awaited_once_with("https://assets.test/reference.mp4")

    async def test_adaptive_falls_back_to_16_9_without_probe_result(self) -> None:
        for payload in (
            {"prompt": "纯文本", "ratio": "adaptive"},
            {
                "prompt": "探测失败",
                "ratio": "adaptive",
                "reference_images": ["https://assets.test/broken.png"],
            },
        ):
            with self.subTest(payload=payload):
                workflow, probe_image, _ = await self._render_adaptive(payload)
                self.assertEqual(
                    workflow["115"]["inputs"]["aspect_ratio"], "16:9 (Widescreen)"
                )
                if payload.get("reference_images"):
                    probe_image.assert_awaited_once_with("https://assets.test/broken.png")

    def test_adaptive_value_map_fallback_exists(self) -> None:
        ratio_map = self.manager.config["value_maps"]["ratio"]
        self.assertEqual(ratio_map["adaptive"], "16:9 (Widescreen)")
        self.assertEqual(
            self.manager._mapped_value({"ratio": ratio_map}, "ratio", "adaptive"),
            "16:9 (Widescreen)",
        )

    async def test_adaptive_task_pipeline_probes_reference_image(self) -> None:
        payload = {
            "prompt": "参考图竖屏",
            "ratio": "adaptive",
            "reference_images": ["https://assets.test/portrait.png"],
        }
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        task = self.new_task("video", "minimax_v3")
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        client.upload_image = AsyncMock(return_value="portrait.png")
        FakeComfyUIClient.image_bytes = base64.b64decode(
            self._png_data_url(1080, 1920).split(",", 1)[1]
        )
        with (
            patch.object(proxy, "manager", self.manager),
            patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)),
        ):
            await proxy.process_task(task.id, "video", "minimax_v3", payload, spec)

        stored = proxy.store.get(task.id)
        assert stored is not None
        self.assertEqual(stored.status, "success", stored.error)
        submitted = FakeComfyUIClient.submit_calls[0][2]
        self.assertEqual(
            submitted["115"]["inputs"]["aspect_ratio"], "9:16 (Portrait Widescreen)"
        )
        self.assertEqual(FakeComfyUIClient.probe_image_calls, ["https://assets.test/portrait.png"])

    async def test_adaptive_task_pipeline_probes_video_last_frame(self) -> None:
        payload = {
            "prompt": "参考视频横屏",
            "ratio": "adaptive",
            "reference_videos": ["https://assets.test/reference.mp4"],
        }
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        task = self.new_task("video", "minimax_v3")
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        client.upload_video = AsyncMock(return_value="reference.mp4")
        FakeComfyUIClient.last_frame_data_url = self._png_data_url(1080, 1920)
        with (
            patch.object(proxy, "manager", self.manager),
            patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)),
        ):
            await proxy.process_task(task.id, "video", "minimax_v3", payload, spec)

        stored = proxy.store.get(task.id)
        assert stored is not None
        self.assertEqual(stored.status, "success", stored.error)
        submitted = FakeComfyUIClient.submit_calls[0][2]
        self.assertEqual(
            submitted["115"]["inputs"]["aspect_ratio"], "9:16 (Portrait Widescreen)"
        )
        self.assertEqual(FakeComfyUIClient.probe_video_calls, ["https://assets.test/reference.mp4"])


class ReferenceAudioWorkflowTests(ProxyStateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager = WorkflowManager(ROOT / "config.yaml")

    def test_r2v_image_count_routing_and_multiframe_compatibility(self) -> None:
        for count in range(1, 10):
            with self.subTest(count=count):
                payload = {
                    "reference_images": [
                        f"https://assets.test/{index}.png" for index in range(count)
                    ]
                }
                spec = self.manager.spec_for("video", "minimax_v3", payload)
                expected = "multiframe_reference" if count == 4 else "r2v_audio"
                self.assertIn(expected, spec["template"])

        four_images = {
            "reference_images": [f"https://assets.test/{index}.png" for index in range(4)]
        }
        explicit_r2v = self.manager.spec_for(
            "video",
            "minimax_v3",
            dict(four_images, reference_mode="reference_to_video"),
        )
        self.assertIn("r2v_audio", explicit_r2v["template"])
        explicit_multiframe = self.manager.spec_for(
            "video",
            "minimax_v3",
            dict(four_images, reference_mode="multiframe_reference"),
        )
        self.assertIn("multiframe_reference", explicit_multiframe["template"])

        for count, message in ((3, "至少需要 4 张"), (5, "最多支持 4 张")):
            with self.subTest(multiframe_count=count):
                payload = {
                    "reference_images": [
                        f"https://assets.test/{index}.png" for index in range(count)
                    ],
                    "reference_mode": "multiframe_reference",
                }
                with self.assertRaisesRegex(WorkflowError, message):
                    self.manager.spec_for("video", "minimax_v3", payload)
        with self.assertRaisesRegex(WorkflowError, "reference_mode 仅支持"):
            self.manager.spec_for(
                "video",
                "minimax_v3",
                {
                    "reference_images": ["https://assets.test/picture.png"],
                    "reference_mode": "unknown",
                },
            )

    async def test_multiframe_default_bindings_remain_unchanged(self) -> None:
        sources = [f"https://assets.test/{index}.png" for index in range(4)]
        payload = {"reference_images": sources}
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        upload_image = AsyncMock(side_effect=[f"frame-{index}.png" for index in range(4)])
        workflow = await self.manager.render(spec, payload, upload_image)

        for index, node_id in enumerate(("164", "157", "159", "167")):
            self.assertEqual(workflow[node_id]["inputs"]["image"], f"frame-{index}.png")
        self.assertEqual(
            [call.args[0] for call in upload_image.await_args_list], sources
        )

    async def test_r2v_nine_images_and_three_audios_preserve_order(self) -> None:
        images = [f"https://assets.test/image-{index}.png" for index in range(9)]
        audios = [f"https://assets.test/audio-{index}.wav" for index in range(3)]
        payload = {"reference_images": images, "reference_audios": audios}
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        upload_image = AsyncMock(side_effect=[f"image-{index}.png" for index in range(9)])
        upload_audio = AsyncMock(side_effect=[f"audio-{index}.wav" for index in range(3)])
        workflow = await self.manager.render(
            spec, payload, upload_image, upload_audio=upload_audio
        )

        image_nodes = ["137", "139"] + [str(node) for node in range(150, 157)]
        for index, node_id in enumerate(image_nodes):
            self.assertEqual(workflow[node_id]["inputs"]["image"], f"image-{index}.png")
            self.assertEqual(
                workflow["136"]["inputs"][f"ref_images.ref_image_{index}"],
                [node_id, 0],
            )
        for index in range(3):
            node_id = str(147 + index)
            self.assertEqual(workflow[node_id]["inputs"]["audio"], f"audio-{index}.wav")
            self.assertEqual(
                workflow["136"]["inputs"][f"ref_audios.ref_audio_{index}"],
                [node_id, 0],
            )
        self.assertEqual([call.args[0] for call in upload_image.await_args_list], images)
        self.assertEqual([call.args[0] for call in upload_audio.await_args_list], audios)

    async def test_r2v_four_images_with_audio_cleans_unused_tail(self) -> None:
        payload = {
            "reference_images": [f"https://assets.test/{index}.png" for index in range(4)],
            "reference_audios": ["https://assets.test/voice.wav"],
        }
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        self.assertIn("r2v_audio", spec["template"])
        workflow = await self.manager.render(
            spec,
            payload,
            AsyncMock(side_effect=[f"image-{index}.png" for index in range(4)]),
            upload_audio=AsyncMock(return_value="voice.wav"),
        )

        image_nodes = ["137", "139"] + [str(node) for node in range(150, 157)]
        for index, node_id in enumerate(image_nodes):
            key = f"ref_images.ref_image_{index}"
            if index < 4:
                self.assertIn(node_id, workflow)
                self.assertEqual(workflow["136"]["inputs"][key], [node_id, 0])
            else:
                self.assertNotIn(node_id, workflow)
                self.assertNotIn(key, workflow["136"]["inputs"])
        self.assertEqual(workflow["147"]["inputs"]["audio"], "voice.wav")
        for node_id in ("148", "149"):
            self.assertNotIn(node_id, workflow)

    async def test_r2v_tenth_image_is_rejected_before_asset_upload(self) -> None:
        payload = {
            "reference_images": [f"https://assets.test/{index}.png" for index in range(10)],
            "reference_audios": ["https://assets.test/voice.wav"],
        }
        with self.assertRaisesRegex(WorkflowError, "最多支持 9 张参考图片"):
            self.manager.spec_for("video", "minimax_v3", payload)

        valid_payload = dict(payload, reference_images=payload["reference_images"][:9])
        spec = self.manager.spec_for("video", "minimax_v3", valid_payload)
        upload_image = AsyncMock()
        upload_audio = AsyncMock()
        with self.assertRaisesRegex(WorkflowError, "最多支持 9 张参考图片"):
            await self.manager.render(
                spec, payload, upload_image, upload_audio=upload_audio
            )
        upload_image.assert_not_awaited()
        upload_audio.assert_not_awaited()

    async def test_r2v_zero_to_three_audio_bindings_and_tail_cleanup(self) -> None:
        for count in range(4):
            with self.subTest(count=count):
                audios: list[Any] = [
                    f"https://assets.test/voice-{index}.wav" for index in range(count)
                ]
                if count == 3:
                    audios[1] = {"url": audios[1]}
                    audios[2] = {"download_url": audios[2]}
                payload = {
                    "prompt": "<Picture 1> 按参考声音表演",
                    "reference_images": ["https://assets.test/picture.png"],
                    "reference_audios": audios,
                    "seed": 17,
                }
                spec = self.manager.spec_for("video", "minimax_v3", payload)
                upload_image = AsyncMock(return_value="picture.png")
                upload_audio = AsyncMock(
                    side_effect=[f"voice-{index}.wav" for index in range(count)]
                )
                workflow = await self.manager.render(
                    spec, payload, upload_image, upload_audio=upload_audio
                )

                inputs = workflow["136"]["inputs"]
                self.assertEqual(inputs["ref_images.ref_image_0"], ["137", 0])
                self.assertNotIn("ref_images.ref_image_1", inputs)
                self.assertEqual(workflow["137"]["inputs"]["image"], "picture.png")
                for index in range(3):
                    node_id = str(147 + index)
                    key = f"ref_audios.ref_audio_{index}"
                    if index < count:
                        self.assertEqual(
                            workflow[node_id]["inputs"]["audio"], f"voice-{index}.wav"
                        )
                        self.assertEqual(inputs[key], [node_id, 0])
                    else:
                        self.assertNotIn(node_id, workflow)
                        self.assertNotIn(key, inputs)
                upload_image.assert_awaited_once_with("https://assets.test/picture.png")
                self.assertEqual(
                    [call.args[0] for call in upload_audio.await_args_list], audios
                )

    async def test_r2v_single_audio_string_is_supported(self) -> None:
        source = "https://assets.test/single.mp3"
        payload = {
            "reference_images": ["https://assets.test/picture.png"],
            "reference_audios": source,
        }
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        upload_audio = AsyncMock(return_value="single.mp3")
        workflow = await self.manager.render(
            spec, payload, AsyncMock(return_value="picture.png"), upload_audio=upload_audio
        )
        self.assertEqual(workflow["147"]["inputs"]["audio"], "single.mp3")
        upload_audio.assert_awaited_once_with(source)

    async def test_r2v_audio_validation_happens_before_asset_upload(self) -> None:
        one_audio = {
            "reference_images": ["https://assets.test/picture.png"],
            "reference_audios": ["https://assets.test/one.wav"],
        }
        spec = self.manager.spec_for("video", "minimax_v3", one_audio)
        upload_image = AsyncMock(return_value="picture.png")
        upload_audio = AsyncMock(return_value="one.wav")

        four_audios = dict(one_audio, reference_audios=[f"https://assets.test/{i}.wav" for i in range(4)])
        with self.assertRaisesRegex(WorkflowError, "最多支持 3 个参考音频"):
            self.manager.spec_for("video", "minimax_v3", four_audios)
        with self.assertRaisesRegex(WorkflowError, "最多支持 3 个参考音频"):
            await self.manager.render(
                spec, four_audios, upload_image, upload_audio=upload_audio
            )
        upload_image.assert_not_awaited()
        upload_audio.assert_not_awaited()

        limited_spec = copy.deepcopy(spec)
        limited_spec["bindings"]["reference_audios"] = limited_spec["bindings"][
            "reference_audios"
        ][:1]
        two_audios = dict(one_audio, reference_audios=one_audio["reference_audios"] * 2)
        with self.assertRaisesRegex(WorkflowError, "只配置了 1 个参考音频节点"):
            await self.manager.render(
                limited_spec, two_audios, upload_image, upload_audio=upload_audio
            )
        upload_image.assert_not_awaited()
        upload_audio.assert_not_awaited()

        with self.assertRaisesRegex(WorkflowError, "缺少音频上传器"):
            await self.manager.render(spec, one_audio, upload_image)
        upload_image.assert_not_awaited()

    async def test_generic_binding_capacity_is_checked_before_asset_upload(self) -> None:
        images = ["https://assets.test/one.png", "https://assets.test/two.png"]
        audio = "https://assets.test/voice.wav"
        spec = self.manager.spec_for(
            "video",
            "minimax_v3",
            {"reference_images": images[:1], "reference_audios": [audio]},
        )
        spec["bindings"]["reference_images"] = spec["bindings"]["reference_images"][:1]
        upload_image = AsyncMock(return_value="picture.png")
        upload_video = AsyncMock(return_value="control.mp4")
        upload_audio = AsyncMock(return_value="voice.wav")

        with self.assertRaisesRegex(WorkflowError, "reference_images 有 2 个值"):
            await self.manager.render(
                spec,
                {"reference_images": images, "reference_audios": [audio]},
                upload_image,
                upload_video=upload_video,
                upload_audio=upload_audio,
            )
        upload_image.assert_not_awaited()
        upload_video.assert_not_awaited()
        upload_audio.assert_not_awaited()

        workflow = await self.manager.render(
            spec,
            {"reference_images": images[:1], "reference_audios": [audio]},
            upload_image,
            upload_video=upload_video,
            upload_audio=upload_audio,
        )
        self.assertEqual(workflow["137"]["inputs"]["image"], "picture.png")
        self.assertEqual(workflow["147"]["inputs"]["audio"], "voice.wav")
        upload_image.assert_awaited_once_with(images[0])
        upload_audio.assert_awaited_once_with(audio)
        upload_video.assert_not_awaited()

    async def test_reference_video_capacity_is_checked_before_asset_upload(self) -> None:
        videos = [
            "https://assets.test/one.mp4",
            "https://assets.test/two.mp4",
            "https://assets.test/three.mp4",
            "https://assets.test/four.mp4",
        ]
        upload_image = AsyncMock(return_value="picture.png")
        upload_video = AsyncMock(return_value="control.mp4")

        with self.assertRaisesRegex(WorkflowError, "最多支持 3 个参考视频"):
            self.manager.spec_for("video", "minimax_v3", {"reference_videos": videos})
        upload_image.assert_not_awaited()
        upload_video.assert_not_awaited()

    async def test_single_reference_video_keeps_control_video_capacity(self) -> None:
        videos = ["https://assets.test/one.mp4", "https://assets.test/two.mp4"]
        spec = self.manager.spec_for(
            "video",
            "minimax_v3",
            {"reference_videos": videos, "reference_mode": "control_video"},
        )
        upload_image = AsyncMock(return_value="picture.png")
        upload_video = AsyncMock(return_value="control.mp4")

        with self.assertRaisesRegex(WorkflowError, "最多支持 1 个控制视频"):
            await self.manager.render(
                spec,
                {"reference_videos": videos},
                upload_image,
                upload_video=upload_video,
            )
        upload_image.assert_not_awaited()
        upload_video.assert_not_awaited()

    async def test_reference_audio_rejects_unsupported_modes_and_invalid_sources(self) -> None:
        unsupported = [
            {"reference_audios": ["https://assets.test/voice.wav"]},
            {
                "first_frame_image": "https://assets.test/first.png",
                "reference_audios": ["https://assets.test/voice.wav"],
            },
            {
                "reference_images": [f"https://assets.test/{i}.png" for i in range(4)],
                "reference_audios": ["https://assets.test/voice.wav"],
                "reference_mode": "multiframe_reference",
            },
        ]
        for payload in unsupported:
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(WorkflowError, "参考音频仅支持"):
                    self.manager.spec_for("video", "minimax_v3", payload)

        for invalid in ("", " ", [], {}, {"url": ""}, None):
            with self.subTest(invalid=invalid):
                payload = {
                    "reference_images": ["https://assets.test/picture.png"],
                    "reference_audios": [invalid],
                }
                with self.assertRaisesRegex(WorkflowError, "第 1 个参考音频"):
                    self.manager.spec_for("video", "minimax_v3", payload)

    async def test_r2v_audio_completes_through_existing_task_pipeline(self) -> None:
        audios = ["https://assets.test/one.wav", "https://assets.test/two.wav"]
        payload = {
            "prompt": "<Picture 1> 使用 <Audio 1> 和 <Audio 2>",
            "reference_images": ["https://assets.test/picture.png"],
            "reference_audios": audios,
        }
        spec = self.manager.spec_for("video", "minimax_v3", payload)
        task = self.new_task("video", "minimax_v3")
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        client.upload_image = AsyncMock(return_value="picture.png")
        client.upload_audio = AsyncMock(side_effect=["one.wav", "two.wav"])
        with (
            patch.object(proxy, "manager", self.manager),
            patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)),
        ):
            await proxy.process_task(task.id, "video", "minimax_v3", payload, spec)

        stored = proxy.store.get(task.id)
        assert stored is not None
        self.assertEqual(stored.status, "success")
        self.assertEqual(stored.provider_task_id, FakeComfyUIClient.prompt_id)
        self.assertEqual(proxy.store.active_count(), 0)
        self.assertEqual(
            [call.args[0] for call in client.upload_audio.await_args_list], audios
        )
        submitted = FakeComfyUIClient.submit_calls[0][2]
        self.assertEqual(submitted["147"]["inputs"]["audio"], "one.wav")
        self.assertEqual(submitted["148"]["inputs"]["audio"], "two.wav")
        self.assertEqual(
            submitted["136"]["inputs"]["ref_audios.ref_audio_1"], ["148", 0]
        )
        self.assertNotIn("149", submitted)


class H3ImageMultiReferenceTests(ProxyStateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager = WorkflowManager(ROOT / "config.yaml")

    @staticmethod
    def image_chain(index: int) -> tuple[str, str, str]:
        if index == 0:
            return "45", "56", "48"
        first = 100 + 3 * (index - 1)
        return str(first), str(first + 1), str(first + 2)

    def assert_rendered_chains(
        self, workflow: dict[str, Any], count: int, megapixels: int
    ) -> None:
        for index in range(16):
            load_id, total_id, scaled_id = self.image_chain(index)
            qwen_id = str(200 + index)
            conditioning_key = f"images.image_{index + 1}"
            text_key = f"images.image{index + 1}"
            if index >= count:
                for node_id in (load_id, total_id, scaled_id, qwen_id):
                    self.assertNotIn(node_id, workflow)
                self.assertNotIn(conditioning_key, workflow["32"]["inputs"])
                self.assertNotIn(text_key, workflow["34"]["inputs"])
                continue

            self.assertEqual(
                workflow[load_id]["inputs"]["image"], f"upload-{index}.png"
            )
            self.assertEqual(
                workflow[total_id]["inputs"]["input"], [load_id, 0]
            )
            self.assertEqual(
                workflow[total_id]["inputs"]["resize_type.megapixels"],
                megapixels,
            )
            self.assertEqual(
                workflow[scaled_id]["inputs"]["input"], [total_id, 0]
            )
            self.assertEqual(
                workflow[qwen_id]["inputs"]["input"], [scaled_id, 0]
            )
            self.assertEqual(
                workflow[qwen_id]["inputs"]["resize_type.megapixels"], 1
            )
            self.assertEqual(
                workflow["32"]["inputs"][conditioning_key], [scaled_id, 0]
            )
            self.assertEqual(
                workflow["34"]["inputs"][text_key], [qwen_id, 0]
            )

        self.assertEqual(workflow["50"]["inputs"]["image"], ["48", 0])
        self.assertEqual(workflow["62"]["inputs"]["image_a"], ["48", 0])

    async def render_count(
        self, count: int, resolution: str = "1K"
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], AsyncMock]:
        sources = [f"https://assets.test/ref-{index}.png" for index in range(count)]
        payload = {
            "prompt": "<Picture 1> 参考输入，保持顺序",
            "image_paths": sources,
            "resolution": resolution,
            "seed": 1234,
        }
        spec = self.manager.spec_for("image", "minimax", payload)
        self.assertIn("api_image_minimax_h3_image_edit_16.json", spec["template"])
        upload_image = AsyncMock(
            side_effect=[f"upload-{index}.png" for index in range(count)]
        )
        workflow = await self.manager.render(spec, payload, upload_image)
        self.assertEqual(
            [call.args[0] for call in upload_image.await_args_list], sources
        )
        self.assertEqual(workflow["43"]["inputs"]["value"], payload["prompt"])
        self.assertEqual(workflow["38"]["inputs"]["seed"], 1234)
        return workflow, payload, spec, upload_image

    def test_image_reference_count_selection_and_limit(self) -> None:
        for count in (1, 2, 16):
            with self.subTest(count=count):
                payload = {
                    "image_paths": [
                        f"https://assets.test/ref-{index}.png"
                        for index in range(count)
                    ]
                }
                spec = self.manager.spec_for("image", "minimax", payload)
                self.assertIn("image_edit_16", spec["template"])

        t2i = self.manager.spec_for("image", "minimax", {"prompt": "无参考图"})
        self.assertIn("image_t2i", t2i["template"])

        seventeen = {
            "image_paths": [
                f"https://assets.test/ref-{index}.png" for index in range(17)
            ]
        }
        with self.assertRaisesRegex(WorkflowError, "最多支持 16 张参考图片"):
            self.manager.spec_for("image", "minimax", seventeen)

    async def test_single_and_double_image_chains_prune_unused_tail(self) -> None:
        for count in (1, 2):
            with self.subTest(count=count):
                workflow, _, _, _ = await self.render_count(count)
                self.assert_rendered_chains(workflow, count, 1)

    async def test_sixteen_images_preserve_order_and_broadcast_resolution(self) -> None:
        for resolution, megapixels in (("1K", 1), ("2K", 4), ("4K", 16)):
            with self.subTest(resolution=resolution):
                workflow, _, _, _ = await self.render_count(16, resolution)
                self.assert_rendered_chains(workflow, 16, megapixels)
                self.assertEqual(
                    len(
                        [
                            key
                            for key in workflow["32"]["inputs"]
                            if key.startswith("images.image_")
                        ]
                    ),
                    16,
                )

    async def test_seventeen_images_are_rejected_before_upload(self) -> None:
        sixteen = {
            "image_paths": [
                f"https://assets.test/ref-{index}.png" for index in range(16)
            ]
        }
        spec = self.manager.spec_for("image", "minimax", sixteen)
        seventeen = {
            "image_paths": [
                f"https://assets.test/ref-{index}.png" for index in range(17)
            ]
        }
        upload_image = AsyncMock()
        with self.assertRaisesRegex(WorkflowError, "最多支持 16 张参考图片"):
            await self.manager.render(spec, seventeen, upload_image)
        upload_image.assert_not_awaited()

    async def test_t2i_ratio_and_resolution_bind_to_resolution_selector(self) -> None:
        payload = {
            "prompt": "比例回归",
            "size": {"width": 1536, "height": 2048},
            "resolution": "2K",
        }
        spec = self.manager.spec_for("image", "minimax", payload)
        self.assertIn("image_t2i", spec["template"])
        workflow = await self.manager.render(spec, payload, AsyncMock())

        self.assertEqual(
            workflow["14"]["inputs"]["aspect_ratio"], "3:4 (Portrait Standard)"
        )
        self.assertEqual(workflow["14"]["inputs"]["megapixels"], 4)

    async def test_t2i_all_design_aspect_ratios(self) -> None:
        presets = {
            "1:1": "1:1 (Square)",
            "4:3": "4:3 (Standard)",
            "3:4": "3:4 (Portrait Standard)",
            "16:9": "16:9 (Widescreen)",
            "9:16": "9:16 (Portrait Widescreen)",
            "3:2": "3:2 (Photo)",
            "2:3": "2:3 (Portrait Photo)",
            "21:9": "21:9 (Ultrawide)",
        }
        for ratio, option in presets.items():
            with self.subTest(ratio=ratio):
                payload = {"prompt": "比例回归", "aspect_ratio": ratio, "resolution": "1K"}
                spec = self.manager.spec_for("image", "minimax", payload)
                workflow = await self.manager.render(spec, payload, AsyncMock())
                self.assertEqual(workflow["14"]["inputs"]["aspect_ratio"], option)
                self.assertEqual(workflow["14"]["inputs"]["megapixels"], 1)

        for ratio, dimensions in (("3:1", (1728, 576)), ("1:3", (576, 1728))):
            with self.subTest(ratio=ratio):
                payload = {"prompt": "比例回归", "aspect_ratio": ratio}
                spec = self.manager.spec_for("image", "minimax", payload)
                workflow = await self.manager.render(spec, payload, AsyncMock())
                self.assertNotIn("14", workflow)
                inputs = workflow["23:5"]["inputs"]
                self.assertEqual((inputs["width"], inputs["height"]), dimensions)

    async def test_t2i_extreme_ratio_4k_dimensions(self) -> None:
        payload = {"prompt": "比例回归", "aspect_ratio": "3:1", "resolution": "4K"}
        spec = self.manager.spec_for("image", "minimax", payload)
        workflow = await self.manager.render(spec, payload, AsyncMock())

        self.assertNotIn("14", workflow)
        inputs = workflow["23:5"]["inputs"]
        self.assertEqual((inputs["width"], inputs["height"]), (6912, 2304))

    async def test_edit_requested_ratio_center_crops_first_reference(self) -> None:
        payload = {
            "prompt": "比例编辑",
            "image_paths": ["https://assets.test/ref-0.png"],
            "size": "1776x2368",
            "seed": 9,
        }
        spec = dict(self.manager.spec_for("image", "minimax", payload))
        spec["ratio_mode"] = "center"
        self.assertIn("image_edit_16", spec["template"])
        workflow = await self.manager.render(
            spec, payload, AsyncMock(return_value="upload-0.png")
        )

        inputs = workflow["56"]["inputs"]
        self.assertEqual(inputs["resize_type"], "scale dimensions")
        self.assertEqual(inputs["resize_type.crop"], "center")
        width, height = inputs["resize_type.width"], inputs["resize_type.height"]
        self.assertEqual((width % 32, height % 32), (0, 0))
        self.assertAlmostEqual(width / height, 3 / 4, places=3)
        self.assertEqual(workflow["48"]["inputs"]["input"], ["56", 0])
        self.assertEqual(workflow["50"]["inputs"]["image"], ["48", 0])

    async def test_edit_without_ratio_keeps_reference_ratio(self) -> None:
        payload = {
            "prompt": "无比例",
            "image_paths": ["https://assets.test/ref-0.png"],
            "resolution": "1K",
        }
        spec = self.manager.spec_for("image", "minimax", payload)
        workflow = await self.manager.render(
            spec, payload, AsyncMock(return_value="upload-0.png")
        )

        self.assertEqual(workflow["56"]["inputs"]["resize_type"], "scale total pixels")
        self.assertEqual(workflow["56"]["inputs"]["resize_type.megapixels"], 1)

    async def test_edit_pad_modes_resize_and_pad_instead_of_cropping(self) -> None:
        payload = {
            "prompt": "留边对比",
            "image_paths": ["https://assets.test/ref-0.png"],
            "size": "1776x2368",
        }
        for mode in ("pad", "pad_edge", "pillarbox_blur"):
            with self.subTest(mode=mode):
                spec = dict(self.manager.spec_for("image", "minimax", payload))
                spec["ratio_mode"] = mode
                workflow = await self.manager.render(
                    spec, payload, AsyncMock(return_value="upload-0.png")
                )

                node = workflow["56"]
                self.assertEqual(node["class_type"], "ImageResizeKJv2")
                self.assertEqual(node["inputs"]["image"], ["45", 0])
                self.assertEqual(node["inputs"]["keep_proportion"], mode)
                self.assertEqual(node["inputs"]["pad_color"], "255, 255, 255")
                self.assertEqual(node["inputs"]["divisible_by"], 32)
                width, height = node["inputs"]["width"], node["inputs"]["height"]
                self.assertEqual((width % 32, height % 32), (0, 0))
                self.assertAlmostEqual(width / height, 3 / 4, places=3)
                self.assertEqual(workflow["48"]["inputs"]["input"], ["56", 0])

    async def test_edit_pad_mode_rejects_unknown_ratio_mode(self) -> None:
        payload = {
            "prompt": "非法留边模式",
            "image_paths": ["https://assets.test/ref-0.png"],
            "size": "1776x2368",
        }
        spec = dict(self.manager.spec_for("image", "minimax", payload))
        spec["ratio_mode"] = "blur"
        with self.assertRaises(WorkflowError):
            await self.manager.render(
                spec, payload, AsyncMock(return_value="upload-0.png")
            )

    async def test_edit_pad_mode_without_ratio_keeps_total_pixel_scaling(self) -> None:
        payload = {
            "prompt": "无比例留边",
            "image_paths": ["https://assets.test/ref-0.png"],
            "resolution": "1K",
        }
        spec = dict(self.manager.spec_for("image", "minimax", payload))
        spec["ratio_mode"] = "pad"
        workflow = await self.manager.render(
            spec, payload, AsyncMock(return_value="upload-0.png")
        )

        self.assertEqual(workflow["56"]["class_type"], "ResizeImageMaskNode")
        self.assertEqual(workflow["56"]["inputs"]["resize_type"], "scale total pixels")

    async def test_image_route_accepts_two_and_rejects_seventeen(self) -> None:
        with patch.object(proxy, "manager", self.manager):
            for count in (2, 17):
                with self.subTest(count=count):
                    payload = {
                        "prompt": "多参考图路由回归",
                        "image_paths": [
                            f"https://assets.test/ref-{index}.png"
                            for index in range(count)
                        ],
                    }
                    background = BackgroundTasks()
                    before = proxy.store.count()
                    response = await proxy.generate_image(
                        "minimax", self.json_request(payload), background
                    )
                    if count == 2:
                        self.assertEqual(response["base_resp"]["status_code"], 0)
                        self.assertEqual(proxy.store.count(), before + 1)
                        self.assertEqual(len(background.tasks), 1)
                    else:
                        self.assertEqual(response.status_code, 503)
                        self.assertIn("最多支持 16 张参考图片", response.body.decode("utf-8"))
                        self.assertEqual(proxy.store.count(), before)
                        self.assertEqual(len(background.tasks), 0)

    async def test_two_images_complete_through_existing_task_pipeline(self) -> None:
        workflow, payload, spec, _ = await self.render_count(2)
        self.assert_rendered_chains(workflow, 2, 1)
        task = self.new_task("image", "minimax")
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        client.upload_image = AsyncMock(
            side_effect=["upload-0.png", "upload-1.png"]
        )
        with (
            patch.object(proxy, "manager", self.manager),
            patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)),
        ):
            await proxy.process_task(task.id, "image", "minimax", payload, spec)

        stored = proxy.store.get(task.id)
        assert stored is not None
        self.assertEqual(stored.status, "success")
        self.assertEqual(proxy.store.active_count(), 0)
        submitted = FakeComfyUIClient.submit_calls[0][2]
        self.assert_rendered_chains(submitted, 2, 1)

    async def test_submitted_save_images_use_task_scoped_filename_prefix(self) -> None:
        workflow, payload, spec, _ = await self.render_count(2)
        self.assertTrue(
            any(node.get("class_type") == "SaveImage" for node in workflow.values())
        )
        task = self.new_task("image", "minimax")
        client = FakeComfyUIClient({"base_url": "http://comfy-0.test"})
        client.upload_image = AsyncMock(
            side_effect=["upload-0.png", "upload-1.png"]
        )
        with (
            patch.object(proxy, "manager", self.manager),
            patch.object(proxy, "_select_instance", new=AsyncMock(return_value=client)),
        ):
            await proxy.process_task(task.id, "image", "minimax", payload, spec)

        submitted = FakeComfyUIClient.submit_calls[0][2]
        prefixes = [
            node["inputs"]["filename_prefix"]
            for node in submitted.values()
            if node.get("class_type") == "SaveImage"
        ]
        self.assertTrue(prefixes)
        self.assertTrue(all(prefix.endswith(task.id) for prefix in prefixes))


class DesignVibeTests(ProxyStateTestCase):
    def test_camera_prompt_uses_official_angle_buckets(self) -> None:
        self.assertEqual(
            proxy.design_vibe.camera_prompt(0, 60, 0),
            "front view high-angle shot wide shot",
        )
        horizontal_cases = (
            (0, "front view"),
            (22, "front view"),
            (23, "front-right quarter view"),
            (45, "front-right quarter view"),
            (67, "front-right quarter view"),
            (68, "right side view"),
            (90, "right side view"),
            (135, "back-right quarter view"),
            (180, "back view"),
            (225, "back-left quarter view"),
            (270, "left side view"),
            (315, "front-left quarter view"),
            (337, "front-left quarter view"),
            (338, "front view"),
            (359, "front view"),
            (360, "front view"),
        )
        for angle, phrase in horizontal_cases:
            with self.subTest(horizontal=angle):
                self.assertIn(phrase, proxy.design_vibe.camera_prompt(angle, 0, 5))
        vertical_cases = (
            (-30, "low-angle shot"),
            (-15, "eye-level shot"),
            (14, "eye-level shot"),
            (15, "elevated shot"),
            (44, "elevated shot"),
            (45, "high-angle shot"),
        )
        for angle, phrase in vertical_cases:
            with self.subTest(vertical=angle):
                self.assertIn(phrase, proxy.design_vibe.camera_prompt(0, angle, 5))
        zoom_cases = (
            (0, "wide shot"),
            (1.9, "wide shot"),
            (2, "medium shot"),
            (5, "medium shot"),
            (6, "close-up"),
            (10, "close-up"),
        )
        for zoom, phrase in zoom_cases:
            with self.subTest(zoom=zoom):
                self.assertIn(phrase, proxy.design_vibe.camera_prompt(0, 0, zoom))

    def test_multi_shot_payload_preserves_all_parameters(self) -> None:
        payload = proxy.design_vibe.multi_shot_image_request({
            "inputs": {
                "image_url": " https://example.test/room.png ",
                "horizontal_angle": "45",
                "vertical_angle": "15",
                "zoom": "5.0",
            }
        })
        self.assertEqual(
            payload,
            {
                "prompt": (
                    "front-right quarter view elevated shot medium shot"
                ),
                "camera_prompt": (
                    "<sks> front-right quarter view elevated shot medium shot"
                ),
                "image_url": "https://example.test/room.png",
                "horizontal_angle": 45,
                "vertical_angle": 15,
                "zoom": 5,
            },
        )
        variants = [
            payload,
            {**payload, "horizontal_angle": 90},
            {**payload, "vertical_angle": 30},
            {**payload, "zoom": 10},
        ]
        fingerprints = {
            request_fingerprint("image", "minimax", variant) for variant in variants
        }
        self.assertEqual(len(fingerprints), 4)
        summary = request_parameters("image", payload)
        self.assertIn("H45° / V15° / Z5", summary)
        with self.assertRaises(proxy.design_vibe.VibeRequestError):
            proxy.design_vibe.multi_shot_image_request({"inputs": {"image_url": ""}})
        with self.assertRaises(proxy.design_vibe.VibeRequestError):
            proxy.design_vibe.multi_shot_image_request({
                "inputs": {
                    "image_url": "https://example.test/room.png",
                    "horizontal_angle": True,
                }
            })

    def test_multi_shot_renders_qwen_workflow_with_lora_trigger(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        image_request = design_vibe.multi_shot_image_request({
            "inputs": {
                "image_url": "https://example.test/room.png",
                "horizontal_angle": "90",
                "vertical_angle": "0",
                "zoom": "5",
            }
        })
        spec = manager.spec_for("image", "multi_shot_qwen", image_request)
        workflow = asyncio.run(
            manager.render(spec, image_request, AsyncMock(return_value="room.png"))
        )
        self.assertEqual(
            workflow["13"]["inputs"]["prompt"],
            "<sks> right side view eye-level shot medium shot",
        )
        self.assertEqual(workflow["1"]["inputs"]["image"], "room.png")
        self.assertEqual(workflow["3"]["inputs"]["strength_model"], 0.85)
        self.assertEqual(workflow["15"]["inputs"]["steps"], 4)
        self.assertEqual(workflow["15"]["inputs"]["cfg"], 1.0)
        self.assertEqual(workflow["17"]["class_type"], "SaveImage")

    def test_multi_shot_h3_engine_keeps_default_edit_workflow(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        image_request = design_vibe.multi_shot_image_request({
            "inputs": {"image_url": "https://example.test/room.png"}
        })
        spec = manager.spec_for("image", "minimax", image_request)
        self.assertIn(
            "api_image_minimax_h3_image_edit_16.json",
            str(manager.template_path(spec)),
        )

    def test_multi_shot_always_selects_qwen_with_h3_fallback(self) -> None:
        payload = {"inputs": {"image_url": "https://example.test/room.png"}}
        request = self.json_request(payload)
        with (
            patch.object(proxy, "multi_shot_local_enabled", return_value=True),
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": "run-ms"}
            ) as schedule,
        ):
            response = asyncio.run(
                proxy.run_vibe_dag(
                    design_vibe.DAG_ID, request, BackgroundTasks()
                )
            )
        self.assertEqual(json.loads(response.body)["data"]["run_id"], "run-ms")
        self.assertEqual(
            schedule.call_args.kwargs["workflow_provider"], "multi_shot_qwen"
        )
        fallback = schedule.call_args.kwargs["h3_fallback"]
        self.assertEqual(fallback["workflow_provider"], None)
        self.assertEqual(
            fallback["payload"]["prompt"], schedule.call_args.args[2]["prompt"]
        )

    def test_relight_payload_builds_h3_request(self) -> None:
        light = {
            "lightType": "rectAreaLight",
            "lightness": "65",
            "azimuth": "45°",
            "elevation": "30°",
            "kelvin": "5600",
            "color": "#ffd9a0",
        }
        result = design_vibe.relight_image_request(
            {
                "prompt": "顶层提示词",
                "params": {"user_intent": "参数中的意图"},
                "inputs": {
                    "input_img": " https://example.com/source.png ",
                    "reference_img": "https://example.com/light.png",
                    "light1": json.dumps(light),
                    "light2": "",
                    "light3": None,
                    "background": "black",
                    "effect": " soft shadows ",
                    "user_intent": "输入中的意图",
                },
            }
        )
        self.assertEqual(
            result["reference_images"],
            ["https://example.com/source.png", "https://example.com/light.png"],
        )
        self.assertEqual(result["relight_light_count"], 1)
        self.assertEqual(result["relight_background"], "black")
        self.assertIn("参数中的意图", result["prompt"])
        self.assertNotIn("输入中的意图", result["prompt"])
        self.assertIn("rectAreaLight", result["prompt"])
        self.assertIn("45°", result["prompt"])
        self.assertIn("5600", result["prompt"])
        self.assertIn("#ffd9a0", result["prompt"])
        self.assertIn("soft shadows", result["prompt"])

    def test_relight_qwen2509_engine_builds_descriptive_prompt(self) -> None:
        light = {
            "lightType": "spotlight",
            "lightness": "8.0",
            "azimuth": "90",
            "elevation": "45",
            "kelvin": "3200",
        }
        result = design_vibe.relight_image_request(
            {
                "inputs": {
                    "input_img": "https://example.com/source.png",
                    "light1": json.dumps(light),
                }
            },
            engine="qwen2509",
        )
        prompt = result["prompt"]
        self.assertTrue(prompt.startswith(design_vibe.RELIGHT_QWEN_TRIGGER))
        self.assertIn("warm", prompt)
        self.assertIn("spotlight", prompt)
        self.assertIn("from the right", prompt)
        self.assertIn("at mid height", prompt)
        self.assertNotIn("azimuth=", prompt)
        self.assertNotIn("elevation=", prompt)

    def test_relight_qwen2509_renders_production_template(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        image_request = design_vibe.relight_image_request(
            {
                "inputs": {
                    "input_img": "https://example.test/room.png",
                    "light1": json.dumps(
                        {
                            "lightType": "spotlight",
                            "lightness": "8.0",
                            "azimuth": "90",
                            "elevation": "45",
                            "kelvin": "3200",
                        }
                    ),
                }
            },
            engine="qwen2509",
        )
        spec = manager.spec_for("image", "relight_qwen2509", image_request)
        workflow = asyncio.run(
            manager.render(spec, image_request, AsyncMock(return_value="room.png"))
        )
        self.assertEqual(workflow["12"]["inputs"]["prompt"], image_request["prompt"])
        self.assertEqual(workflow["1"]["inputs"]["image"], "room.png")
        self.assertEqual(workflow["13"]["inputs"]["steps"], 4)
        self.assertEqual(workflow["13"]["inputs"]["cfg"], 1.0)
        self.assertEqual(
            workflow["3"]["inputs"]["lora_name"],
            "Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors",
        )
        self.assertEqual(
            workflow["4"]["inputs"]["lora_name"], "Qwen-Image-Edit-2509-Relight.safetensors"
        )

    def test_relight_qwen2509_engine_picks_dedicated_provider(self) -> None:
        payload = {
            "inputs": {
                "input_img": "https://example.com/source.png",
                "light1": json.dumps(
                    {
                        "lightType": "directionalLight",
                        "lightness": "6.0",
                        "azimuth": "-90",
                        "elevation": "30",
                        "kelvin": "9000",
                    }
                ),
            }
        }
        request = self.json_request(payload)
        with (
            patch.object(proxy, "relight_local_enabled", return_value=True),
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": "run-2509"}
            ) as schedule,
        ):
            response = asyncio.run(
                proxy.run_vibe_dag(
                    design_vibe.RELIGHT_DAG_ID, request, BackgroundTasks()
                )
            )
        self.assertEqual(json.loads(response.body)["data"]["run_id"], "run-2509")
        self.assertEqual(schedule.call_args.kwargs["workflow_provider"], "relight_qwen2509")
        prompt = schedule.call_args.args[2]["prompt"]
        self.assertIn("cool blue", prompt)
        self.assertIn("from the left", prompt)
        fallback = schedule.call_args.kwargs["h3_fallback"]
        self.assertEqual(fallback["workflow_provider"], None)
        h3_payload = design_vibe.relight_image_request(payload)
        self.assertEqual(fallback["payload"]["prompt"], h3_payload["prompt"])
        self.assertNotIn(design_vibe.RELIGHT_QWEN_TRIGGER, fallback["payload"]["prompt"])

    def test_relight_reference_image_falls_back_to_h3_provider(self) -> None:
        payload = {
            "inputs": {
                "input_img": "https://example.com/source.png",
                "reference_img": "https://example.com/light.png",
            }
        }
        request = self.json_request(payload)
        with (
            patch.object(proxy, "relight_local_enabled", return_value=True),
            patch.object(
                proxy, "schedule_generation", return_value={"task_id": "run-h3"}
            ) as schedule,
        ):
            asyncio.run(
                proxy.run_vibe_dag(
                    design_vibe.RELIGHT_DAG_ID, request, BackgroundTasks()
                )
            )
        self.assertIsNone(schedule.call_args.kwargs["workflow_provider"])
        self.assertIsNone(schedule.call_args.kwargs["h3_fallback"])
        prompt = schedule.call_args.args[2]["prompt"]
        self.assertNotIn(design_vibe.RELIGHT_QWEN_TRIGGER, prompt)
        self.assertIn("<Picture 2>", prompt)

    def test_relight_payload_defaults_and_validation(self) -> None:
        result = design_vibe.relight_image_request(
            {"inputs": {"input_img": "https://example.com/source.png"}}
        )
        self.assertEqual(
            result["reference_images"], ["https://example.com/source.png"]
        )
        self.assertEqual(result["relight_light_count"], 0)
        self.assertEqual(result["relight_background"], "default")

        invalid_inputs = [
            {},
            {"input_img": ""},
            {"input_img": "https://example.com/source.png", "background": "gray"},
            {"input_img": "https://example.com/source.png", "light1": "not-json"},
            {
                "input_img": "https://example.com/source.png",
                "light1": json.dumps({"lightType": "point"}),
            },
            {
                "input_img": "https://example.com/source.png",
                "light1": json.dumps(
                    {
                        "lightType": "spotlight",
                        "lightness": 1,
                        "azimuth": "0",
                        "elevation": "0",
                    }
                ),
            },
        ]
        for inputs in invalid_inputs:
            with self.subTest(inputs=inputs):
                with self.assertRaises(design_vibe.VibeRequestError):
                    design_vibe.relight_image_request({"inputs": inputs})

        with self.assertRaisesRegex(design_vibe.VibeRequestError, "最多"):
            design_vibe.parse_relight_lights(["{}", "{}", "{}", "{}"])

    def test_relight_submit_and_query_use_dedicated_output_key(self) -> None:
        payload = {
            "inputs": {
                "input_img": "https://example.com/source.png",
                "reference_img": "https://example.com/reference.png",
                "light1": "",
                "background": "white",
            }
        }
        request = self.json_request(payload)
        background = BackgroundTasks()
        with (
            patch.object(proxy, "relight_local_enabled", return_value=True),
            patch.object(
                proxy,
                "schedule_generation",
                return_value={"task_id": "run-relight"},
            ) as schedule,
        ):
            response = asyncio.run(
                proxy.run_vibe_dag(
                    design_vibe.RELIGHT_DAG_ID, request, background
                )
            )
        self.assertEqual(json.loads(response.body)["data"]["run_id"], "run-relight")
        schedule.assert_called_once()
        self.assertEqual(schedule.call_args.args[:2], ("image", "minimax"))
        self.assertEqual(
            schedule.call_args.kwargs["vibe_dag_id"], design_vibe.RELIGHT_DAG_ID
        )
        self.assertEqual(
            schedule.call_args.args[2]["reference_images"],
            [
                "https://example.com/source.png",
                "https://example.com/reference.png",
            ],
        )

        task, _ = proxy.store.get_or_create(
            "image",
            "minimax",
            "relight-output",
            prompt="Relight test",
            vibe_dag_id=design_vibe.RELIGHT_DAG_ID,
        )
        self.assertEqual(task.vibe_dag_id, design_vibe.RELIGHT_DAG_ID)
        query_result = {
            "status": "success",
            "image_urls": ["http://files/relight.png"],
        }
        with patch.object(
            proxy,
            "query_image_task",
            new=AsyncMock(return_value=query_result),
        ):
            query_request = self.json_request({})
            response = asyncio.run(
                proxy.query_vibe_dag(task.id, query_request)
            )
        data = json.loads(response.body)["data"]
        self.assertEqual(data["status"], "finished")
        self.assertEqual(
            data["asset_outputs"][0]["key"], design_vibe.RELIGHT_OUTPUT_KEY
        )

    def test_relight_switch_only_controls_new_submission(self) -> None:
        path = Path(self.temp.name) / "user.yaml"
        path.write_text("desktop:\n  relight_local: false\n", encoding="utf-8")
        with (
            patch.object(proxy, "USER_CONFIG_PATH", path),
            patch.object(proxy, "manager") as manager,
        ):
            manager.config = {"desktop": {"relight_local": True}}
            self.assertFalse(proxy.relight_local_enabled())
            self.assertFalse(
                proxy.is_generation_request(
                    "POST", f"/vibe/dag/{design_vibe.RELIGHT_DAG_ID}/run"
                )
            )

        request = self.json_request({"inputs": {}})
        cloud_response = Response(b'{"cloud": true}', status_code=200)
        with (
            patch.object(proxy, "relight_local_enabled", return_value=False),
            patch.object(
                proxy, "forward", new=AsyncMock(return_value=cloud_response)
            ) as forward,
        ):
            response = asyncio.run(
                proxy.run_vibe_dag(
                    design_vibe.RELIGHT_DAG_ID,
                    request,
                    BackgroundTasks(),
                )
            )
        self.assertIs(response, cloud_response)
        forward.assert_awaited_once()

    def test_relight_payload_renders_with_production_h3_template(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        image_request = design_vibe.relight_image_request(
            {
                "inputs": {
                    "input_img": "https://example.com/source.png",
                    "reference_img": "https://example.com/reference.png",
                    "light1": json.dumps(
                        {
                            "lightType": "spotlight",
                            "lightness": "70",
                            "azimuth": "30",
                            "elevation": "45",
                        }
                    ),
                }
            }
        )
        spec = manager.spec_for("image", "minimax", image_request)
        upload = AsyncMock(side_effect=["source.png", "reference.png"])
        workflow = asyncio.run(manager.render(spec, image_request, upload))

        self.assertIn("only its illumination and shadows", workflow["43"]["inputs"]["value"])
        self.assertEqual(workflow["45"]["inputs"]["image"], "source.png")
        self.assertEqual(workflow["100"]["inputs"]["image"], "reference.png")
        self.assertEqual(
            [call.args[0] for call in upload.await_args_list],
            [
                "https://example.com/source.png",
                "https://example.com/reference.png",
            ],
        )

    def test_takeover_switches_are_reread_from_user_yaml(self) -> None:
        user_config = Path(self.temp.name) / "config.user.yaml"
        configured = {"desktop": {"multi_shot_local": True}}
        with (
            patch.object(proxy, "USER_CONFIG_PATH", user_config),
            patch.object(proxy.manager, "config", configured),
        ):
            self.assertTrue(proxy.multi_shot_local_enabled())
            user_config.write_text(
                "desktop:\n  multi_shot_local: false\n", encoding="utf-8"
            )
            self.assertFalse(proxy.multi_shot_local_enabled())
            user_config.write_text(
                "desktop:\n  multi_shot_local: invalid\n", encoding="utf-8"
            )
            self.assertTrue(proxy.multi_shot_local_enabled())

            for key, function_name in (
                ("redraw_local", "redraw_local_enabled"),
                ("erase_local", "erase_local_enabled"),
                ("outpaint_local", "outpaint_local_enabled"),
                ("panorama_local", "panorama_local_enabled"),
                ("layer_local", "layer_local_enabled"),
            ):
                with self.subTest(key=key):
                    configured["desktop"] = {key: True}
                    user_config.write_text(
                        f"desktop:\n  {key}: false\n", encoding="utf-8"
                    )
                    self.assertFalse(getattr(proxy, function_name)())
                    user_config.write_text(
                        f"desktop:\n  {key}: invalid\n", encoding="utf-8"
                    )
                    self.assertTrue(getattr(proxy, function_name)())

    async def test_submit_maps_run_id_and_original_inputs(self) -> None:
        request = self.json_request({
            "inputs": {
                "image_url": "https://example.test/room.png",
                "horizontal_angle": "90",
                "vertical_angle": "45",
                "zoom": "10",
            },
            "asset_keys": [],
        })
        background = BackgroundTasks()
        schedule = MagicMock(return_value={"task_id": "local-run-1"})
        with (
            patch.object(proxy, "multi_shot_local_enabled", return_value=True),
            patch.object(proxy, "schedule_generation", schedule),
        ):
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.DAG_ID, request, background
            )
        body = json.loads(response.body)
        self.assertEqual(body["base_resp"]["status_code"], 0)
        self.assertEqual(body["data"]["run_id"], "local-run-1")
        args, kwargs = schedule.call_args
        self.assertEqual(args[:2], ("image", "minimax"))
        self.assertEqual(args[2]["horizontal_angle"], 90)
        self.assertEqual(args[2]["vertical_angle"], 45)
        self.assertEqual(args[2]["zoom"], 10)
        self.assertIs(args[3], background)
        self.assertIs(kwargs["request"], request)

    async def test_other_dag_is_forwarded_to_vibe_cloud(self) -> None:
        request = self.json_request({"inputs": {}})
        forward = AsyncMock(return_value=Response(status_code=200))
        with patch.object(proxy, "forward", forward):
            response = await proxy.run_vibe_dag(
                "another-dag", request, BackgroundTasks()
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(forward.await_args.kwargs["upstream_base"], proxy.vibe_cloud_base())
        self.assertEqual(forward.await_args.kwargs["reason"], "vibe_dag_cloud")

    async def test_other_vibe_paths_use_vibe_upstream(self) -> None:
        request = self.json_request({})
        forward = AsyncMock(return_value=Response(status_code=200))
        with patch.object(proxy, "forward", forward):
            response = await proxy.passthrough("vibe/dag/another/cancel", request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(forward.await_args.args[1], "vibe/dag/another/cancel")
        self.assertEqual(
            forward.await_args.kwargs["upstream_base"], proxy.vibe_cloud_base()
        )
        self.assertEqual(
            forward.await_args.kwargs["reason"], "vibe_cloud_passthrough"
        )

    async def test_credit_calculate_cost_returns_zero_locally_and_other_requests_pass_through(self) -> None:
        forward = AsyncMock(return_value=Response(status_code=200))
        with patch.object(proxy, "forward", forward):
            with self.assertLogs("h3-comfy-proxy", level="INFO") as captured:
                status, body, _ = await self.asgi_call(
                    proxy.app,
                    [b'{"model":"test"}'],
                    "/api/v1/credit/calculate-cost",
                    headers=[(b"content-type", b"application/json")],
                    method="POST",
                )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"estimated_credits": 0})
        forward.assert_not_awaited()
        log_text = "\n".join(captured.output)
        self.assertIn(
            "Design 计费报价本地归零 method=POST path=/api/v1/credit/calculate-cost status=200",
            log_text,
        )

        for method, path in (
            ("GET", "/api/v1/credit/balance"),
            ("GET", "/api/v1/credit/calculate-cost"),
            ("POST", "/api/v1/credit/calculate-cost/extra"),
        ):
            with self.subTest(method=method, path=path):
                forward = AsyncMock(return_value=Response(status_code=200))
                with patch.object(proxy, "forward", forward):
                    status, _, _ = await self.asgi_call(
                        proxy.app, [b""], path, method=method
                    )
                self.assertEqual(status, 200)
                forward.assert_awaited_once()

    def test_target_submit_is_generation_only_when_local_enabled(self) -> None:
        path = f"/vibe/dag/{proxy.design_vibe.DAG_ID}/run"
        with patch.object(proxy, "multi_shot_local_enabled", return_value=True):
            self.assertTrue(proxy.is_generation_request("POST", path))
        with patch.object(proxy, "multi_shot_local_enabled", return_value=False):
            self.assertFalse(proxy.is_generation_request("POST", path))
        self.assertFalse(
            proxy.is_generation_request("POST", "/vibe/dag/another/run")
        )

    async def test_disabled_submit_preserves_vibe_upstream_query_and_headers(self) -> None:
        seen = {}

        async def handler(upstream_request: httpx.Request) -> httpx.Response:
            seen["url"] = str(upstream_request.url)
            seen["authorization"] = upstream_request.headers.get("authorization")
            seen["group"] = upstream_request.headers.get("x-group-id")
            seen["body"] = await upstream_request.aread()
            return httpx.Response(200, json={"data": {"run_id": "cloud-run"}})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        proxy.app.state.cloud_client = client
        self.addAsyncCleanup(client.aclose)
        payload = {"inputs": {"image_url": "https://example.test/room.png"}}
        request = self.json_request(payload)
        request.scope["path"] = f"/vibe/dag/{proxy.design_vibe.DAG_ID}/run"
        request.scope["query_string"] = b"token=query-token&trace=1"
        request.scope["headers"].extend([
            (b"authorization", b"Bearer secret"),
            (b"x-group-id", b"group-1"),
            (b"x-session-id", b"session-1"),
        ])
        config = {"cloud": {"vibe_base_url": "http://vibe.test/"}}
        with (
            patch.object(proxy, "multi_shot_local_enabled", return_value=False),
            patch.object(proxy.manager, "config", config),
        ):
            response = await proxy.run_vibe_dag(
                proxy.design_vibe.DAG_ID, request, BackgroundTasks()
            )
        async for _ in response.body_iterator:
            pass
        self.assertIn("http://vibe.test/vibe/dag/", seen["url"])
        self.assertIn("token=query-token", seen["url"])
        self.assertIn("trace=1", seen["url"])
        self.assertEqual(seen["authorization"], "Bearer secret")
        self.assertEqual(seen["group"], "group-1")
        self.assertEqual(json.loads(seen["body"]), payload)

    async def test_query_maps_local_statuses_after_switch_is_disabled(self) -> None:
        task, _ = proxy.store.get_or_create("image", "minimax", "vibe-fingerprint")
        request = self.json_request({})
        cases = (
            ({"status": "running"}, "running"),
            ({"status": "success", "image_urls": ["http://files/1.png"]}, "finished"),
            ({"status": "success", "image_urls": []}, "failed"),
            ({"status": "failed", "base_resp": {"status_msg": "H3 failed"}}, "failed"),
        )
        for result, expected in cases:
            with self.subTest(expected=expected, result=result):
                query = AsyncMock(return_value=result)
                with patch.object(proxy, "query_image_task", query):
                    response = await proxy.query_vibe_dag(task.id, request)
                body = json.loads(response.body)
                self.assertEqual(body["data"]["status"], expected)
                if expected == "finished":
                    self.assertEqual(
                        body["data"]["asset_outputs"],
                        [{
                            "key": "image_1",
                            "status": "finished",
                            "url": "http://files/1.png",
                        }],
                    )
                query.assert_awaited_once_with("minimax", task.id, request)

    async def test_unknown_run_is_forwarded_to_vibe_cloud(self) -> None:
        request = self.json_request({})
        forward = AsyncMock(return_value=Response(status_code=200))
        with patch.object(proxy, "forward", forward):
            await proxy.query_vibe_dag("official-run", request)
        self.assertEqual(forward.await_args.kwargs["reason"], "unknown_vibe_run")
        self.assertEqual(forward.await_args.kwargs["upstream_base"], proxy.vibe_cloud_base())


class ProxyLimitTests(ProxyStateTestCase):
    async def test_data_url_chunked_single_and_total_limits(self):
        uploads = []

        def handler(request):
            uploads.append(request)
            return httpx.Response(200, json={"name": "input.png", "subfolder": ""})

        content = b"a" * 50000
        client = await self.download_client(
            handler, max_image_bytes=50000, max_total_asset_bytes=50000
        )
        async with client:
            await client.upload_image(self.data_url(content))
            self.assertEqual(client._asset_bytes, 50000)
            self.assertEqual(len(uploads), 1)
            with self.assertRaisesRegex(ComfyUIError, "累计"):
                await client.upload_image(self.data_url(b"b"))
            self.assertEqual(len(uploads), 1)

        client = await self.download_client(
            handler, max_image_bytes=4, max_total_asset_bytes=20
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "单文件"):
                await client.upload_image(self.data_url(b"12345"))
            self.assertEqual(client._asset_bytes, 0)
        self.assertEqual(len(uploads), 1)

    async def test_http_declared_actual_interruption_and_exact_limits(self):
        uploads = []
        streams = []

        def make_stream(chunks, error=None):
            stream = AsyncChunks(chunks, error=error)
            streams.append(stream)
            return stream

        def handler(request):
            if request.url.path == "/declared":
                return httpx.Response(
                    200,
                    headers={"content-length": "9"},
                    stream=make_stream([b"123456789"]),
                )
            if request.url.path == "/actual":
                return httpx.Response(
                    200,
                    headers={"content-length": "1"},
                    stream=make_stream([b"12", b"345"]),
                )
            if request.url.path == "/broken":
                return httpx.Response(
                    200, stream=make_stream([b"12"], httpx.ReadError("broken"))
                )
            if request.url.path == "/exact":
                return httpx.Response(
                    200,
                    headers={"content-length": "4", "content-type": "image/png"},
                    stream=make_stream([b"12", b"34"]),
                )
            if request.url.path == "/upload/image":
                uploads.append(request)
                return httpx.Response(200, json={"name": "input.png", "subfolder": ""})
            raise AssertionError(request.url.path)

        for path in ("declared", "actual"):
            client = await self.download_client(
                handler, max_image_bytes=4, max_total_asset_bytes=20
            )
            async with client:
                with self.assertRaisesRegex(ComfyUIError, "单文件"):
                    await client.upload_image(f"http://assets.test/{path}")
                self.assertEqual(client._asset_bytes, 0)
        self.assertEqual(uploads, [])
        self.assertTrue(all(stream.closed for stream in streams))

        client = await self.download_client(
            handler, max_image_bytes=4, max_total_asset_bytes=20
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "下载图片失败"):
                await client.upload_image("http://assets.test/broken")
            self.assertEqual(client._asset_bytes, 0)
        self.assertEqual(uploads, [])
        self.assertTrue(streams[-1].closed)

        client = await self.download_client(
            handler, max_image_bytes=4, max_total_asset_bytes=4
        )
        async with client:
            self.assertEqual(
                await client.upload_image("http://assets.test/exact"), "input.png"
            )
            self.assertEqual(client._asset_bytes, 4)
        self.assertEqual(len(uploads), 1)

    async def test_http_video_and_total_asset_limits(self):
        uploads = []

        def handler(request):
            if request.url.path == "/image":
                return httpx.Response(200, content=b"1234")
            if request.url.path == "/video":
                return httpx.Response(200, content=b"5678")
            if request.url.path == "/extra":
                return httpx.Response(200, content=b"9")
            if request.url.path == "/upload/image":
                uploads.append(request)
                return httpx.Response(200, json={"name": "input.bin", "subfolder": ""})
            raise AssertionError(request.url.path)

        client = await self.download_client(
            handler,
            max_image_bytes=4,
            max_video_bytes=4,
            max_total_asset_bytes=8,
        )
        async with client:
            await client.upload_image("http://assets.test/image")
            await client.upload_video("http://assets.test/video")
            self.assertEqual(client._asset_bytes, 8)
            self.assertEqual(len(uploads), 2)
            with self.assertRaisesRegex(ComfyUIError, "累计"):
                await client.upload_video("http://assets.test/extra")
            self.assertEqual(len(uploads), 2)

    async def test_audio_http_data_url_multipart_and_asset_limits(self):
        uploads = []

        def handler(request):
            if request.url.path == "/voice.wav":
                return httpx.Response(
                    200, content=b"1234", headers={"content-type": "audio/wav"}
                )
            if request.url.path == "/upload/image":
                uploads.append(request)
                return httpx.Response(200, json={"name": "voice.wav", "subfolder": ""})
            raise AssertionError(request.url.path)

        client = await self.download_client(
            handler, max_audio_bytes=4, max_total_asset_bytes=5
        )
        async with client:
            self.assertEqual(
                await client.upload_audio({"url": "http://assets.test/voice.wav"}),
                "voice.wav",
            )
            self.assertEqual(
                await client.upload_audio(self.data_url(b"5", "audio/mpeg")),
                "voice.wav",
            )
            self.assertEqual(client._asset_bytes, 5)
            with self.assertRaisesRegex(ComfyUIError, "累计"):
                await client.upload_audio(self.data_url(b"6", "audio/mpeg"))
        self.assertEqual(len(uploads), 2)
        multipart = uploads[0].content
        self.assertIn(b'name="image"', multipart)
        self.assertIn(b"voice.wav", multipart)
        self.assertIn(b"audio/wav", multipart)
        self.assertIn(b"1234", multipart)

        client = await self.download_client(
            handler, max_audio_bytes=4, max_total_asset_bytes=20
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "音频大小.*单文件上限"):
                await client.upload_audio(self.data_url(b"12345", "audio/wav"))
            self.assertEqual(client._asset_bytes, 0)
        self.assertEqual(len(uploads), 2)

    async def test_image_video_and_audio_share_total_asset_limit(self):
        uploads = []

        def handler(request):
            if request.url.path in ("/image", "/video", "/audio"):
                return httpx.Response(200, content=b"1234")
            if request.url.path == "/extra":
                return httpx.Response(200, content=b"5")
            if request.url.path == "/upload/image":
                uploads.append(request)
                return httpx.Response(200, json={"name": "input.bin"})
            raise AssertionError(request.url.path)

        client = await self.download_client(
            handler,
            max_image_bytes=4,
            max_video_bytes=4,
            max_audio_bytes=4,
            max_total_asset_bytes=12,
        )
        async with client:
            await client.upload_image("http://assets.test/image")
            await client.upload_video("http://assets.test/video")
            await client.upload_audio("http://assets.test/audio")
            self.assertEqual(client._asset_bytes, 12)
            with self.assertRaisesRegex(ComfyUIError, "累计"):
                await client.upload_audio("http://assets.test/extra")
        self.assertEqual(len(uploads), 3)

    async def test_audio_rejects_unsupported_media_type_and_asset_scheme(self):
        uploads = []
        response_media_type = ""

        def handler(request):
            if request.url.path == "/audio":
                headers = {"content-type": response_media_type} if response_media_type else {}
                return httpx.Response(200, content=b"1234", headers=headers)
            if request.url.path == "/upload/image":
                uploads.append(request)
                return httpx.Response(200, json={"name": "voice.bin"})
            raise AssertionError(request.url.path)

        client = await self.download_client(handler)
        input_files = self.track_input_files(client)
        async with client:
            for media_type in ("text/html", "application/json", "video/mp4", "image/png"):
                with self.subTest(media_type=media_type):
                    response_media_type = media_type
                    with self.assertRaisesRegex(ComfyUIError, "参考音频响应类型不支持"):
                        await client.upload_audio("http://assets.test/audio")
            with self.assertRaisesRegex(ComfyUIError, "参考音频响应类型不支持"):
                await client.upload_audio(self.data_url(b"bad", "text/html"))
            with self.assertRaisesRegex(ComfyUIError, "不支持的音频引用"):
                await client.upload_audio("asset://voice")
            self.assertEqual(uploads, [])
            self.assertEqual(client._asset_bytes, 0)

            for media_type in ("", "application/octet-stream", "binary/octet-stream", "audio/wav; charset=binary"):
                with self.subTest(allowed_media_type=media_type):
                    response_media_type = media_type
                    self.assertEqual(
                        await client.upload_audio("http://assets.test/audio"), "voice.bin"
                    )
            self.assertEqual(len(uploads), 4)
            self.assertEqual(client._asset_bytes, 16)
        self.assertTrue(input_files)
        self.assertTrue(all(not path.exists() for path in input_files))

    async def test_audio_download_retries_after_redirect(self):
        paths = []
        final_calls = 0

        def handler(request):
            nonlocal final_calls
            paths.append(request.url.path)
            if request.url.path == "/start":
                return httpx.Response(307, headers={"Location": "/final.wav"})
            if request.url.path == "/final.wav":
                final_calls += 1
                if final_calls == 1:
                    return httpx.Response(503, content=b"busy")
                return httpx.Response(
                    200, content=b"audio", headers={"content-type": "audio/wav"}
                )
            if request.url.path == "/upload/image":
                return httpx.Response(200, json={"name": "voice.wav"})
            raise AssertionError(request.url.path)

        client = await self.download_client(
            handler, input_download_retries=1, input_download_retry_backoff_seconds=0
        )
        input_files = self.track_input_files(client)
        async with client:
            self.assertEqual(
                await client.upload_audio("https://cdn.test/start"), "voice.wav"
            )
            self.assertEqual(client._asset_bytes, 5)
        self.assertEqual(
            paths, ["/start", "/final.wav", "/start", "/final.wav", "/upload/image"]
        )
        self.assertEqual(len(input_files), 2)
        self.assertTrue(all(not path.exists() for path in input_files))

    async def test_large_inputs_stream_upload_unchanged_and_bind_nodes(self):
        input_files: list[Path] = []
        read_sizes: list[int] = []
        original_new = RealComfyUIClient._new_input_path
        original_open = Path.open

        def tracked_new() -> Path:
            path = original_new()
            input_files.append(path)
            return path

        class TrackingReader:
            def __init__(self, handle):
                self.handle = handle

            def read(self, size: int = -1):
                read_sizes.append(size)
                return self.handle.read(size)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return self.handle.__exit__(*args)

            def __getattr__(self, name):
                return getattr(self.handle, name)

        def tracked_open(path, *args, **kwargs):
            handle = original_open(path, *args, **kwargs)
            mode = args[0] if args else kwargs.get("mode", "r")
            if path in input_files and mode == "rb":
                return TrackingReader(handle)
            return handle

        with patch.object(RealComfyUIClient, "_new_input_path", side_effect=tracked_new), patch.object(
            Path, "open", new=tracked_open
        ):
            for kind, filename, media_type in (
                ("image", "large.png", "image/png"),
                ("video", "control.mp4", "video/mp4"),
                ("audio", "voice.wav", "audio/wav"),
            ):
                with self.subTest(kind=kind):
                    input_files.clear()
                    read_sizes.clear()
                    uploads = []
                    pattern = kind.encode("ascii") + b"\0" + bytes(range(256))
                    content = (pattern * (1024 * 1024 // len(pattern) + 1))[:1024 * 1024]
                    source_url = f"http://assets.test/{filename}"

                    def handler(request):
                        if request.url.path == f"/{filename}":
                            return httpx.Response(
                                200, content=content, headers={"content-type": media_type}
                            )
                        if request.url.path == "/upload/image":
                            uploads.append(request)
                            return httpx.Response(
                                200, json={"name": f"stored-{kind}", "subfolder": ""}
                            )
                        raise AssertionError(request.url.path)

                    if kind == "image":
                        spec = {
                            "template": "image.json",
                            "bindings": {"reference_images": ["2.inputs.image"]},
                        }
                        payload = {"reference_images": [source_url]}
                        node, input_name = "2", "image"
                    elif kind == "video":
                        spec = {
                            "template": "video.json",
                            "bindings": {"reference_video_1": "3.inputs.file"},
                        }
                        payload = {"reference_videos": [source_url]}
                        node, input_name = "3", "file"
                    else:
                        spec = {
                            "template": "video.json",
                            "max_reference_audios": 1,
                            "bindings": {"reference_audios": ["3.inputs.audio"]},
                        }
                        payload = {"reference_audios": [source_url]}
                        node, input_name = "3", "audio"

                    client = await self.download_client(handler)
                    async with client:
                        workflow = await proxy.manager.render(
                            spec,
                            payload,
                            client.upload_image,
                            client.upload_video,
                            client.upload_audio,
                        )
                    self.assertEqual(
                        workflow[node]["inputs"][input_name], f"stored-{kind}"
                    )
                    self.assertEqual(len(uploads), 1)
                    body = uploads[0].content
                    self.assertIn(content, body)
                    self.assertIn(filename.encode(), body)
                    self.assertIn(media_type.encode(), body)
                    self.assertTrue(read_sizes)
                    self.assertTrue(all(0 < size <= 65536 for size in read_sizes))
                    self.assertEqual(client._asset_bytes, len(content))
                    self.assertEqual(len(input_files), 1)
                    self.assertFalse(input_files[0].exists())

    async def test_cancelled_input_download_removes_temp_file(self):
        started = asyncio.Event()

        class SlowStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b"partial"
                started.set()
                await asyncio.Event().wait()

        def handler(request):
            if request.url.path == "/source.png":
                return httpx.Response(
                    200,
                    headers={"content-type": "image/png"},
                    stream=SlowStream(),
                )
            raise AssertionError(request.url.path)

        client = await self.download_client(handler)
        input_files = self.track_input_files(client)
        async with client:
            task = asyncio.create_task(
                client.upload_image("http://assets.test/source.png")
            )
            await asyncio.wait_for(started.wait(), timeout=2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(client._asset_bytes, 0)
        self.assertEqual(len(input_files), 1)
        self.assertFalse(input_files[0].exists())

    async def test_cancelled_upload_closes_and_removes_temp_file(self):
        upload_started = asyncio.Event()
        handles = []
        original_open = Path.open

        def tracked_open(path, *args, **kwargs):
            handle = original_open(path, *args, **kwargs)
            mode = args[0] if args else kwargs.get("mode", "r")
            if mode == "rb":
                handles.append(handle)
            return handle

        async def handler(request):
            if request.url.path == "/source.png":
                return httpx.Response(200, content=b"image-bytes")
            if request.url.path == "/upload/image":
                upload_started.set()
                await asyncio.Event().wait()
            raise AssertionError(request.url.path)

        client = await self.download_client(handler)
        input_files = self.track_input_files(client)
        with patch.object(Path, "open", new=tracked_open):
            async with client:
                task = asyncio.create_task(
                    client.upload_image("http://assets.test/source.png")
                )
                await asyncio.wait_for(upload_started.wait(), timeout=2)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertEqual(client._asset_bytes, len(b"image-bytes"))
        self.assertEqual(len(handles), 1)
        self.assertTrue(handles[0].closed)
        self.assertEqual(len(input_files), 1)
        self.assertFalse(input_files[0].exists())

    async def test_control_video_uses_video_budget_and_render_fallback(self):
        uploads = []

        def handler(request):
            uploads.append(request)
            return httpx.Response(200, json={"name": "input.mp4", "subfolder": ""})

        client = await self.download_client(
            handler, max_image_bytes=1, max_video_bytes=4, max_total_asset_bytes=4
        )
        spec = {
            "template": "video.json",
            "bindings": {"reference_video_1": "3.inputs.file"},
        }
        payload = {"reference_videos": [self.data_url(b"1234", "video/mp4")]}
        async with client:
            workflow = await proxy.manager.render(
                spec, payload, client.upload_image, client.upload_video
            )
        self.assertEqual(workflow["3"]["inputs"]["file"], "input.mp4")
        self.assertEqual(len(uploads), 1)

        fallback = AsyncMock(return_value="fallback.mp4")
        workflow = await proxy.manager.render(spec, payload, fallback)
        self.assertEqual(workflow["3"]["inputs"]["file"], "fallback.mp4")
        fallback.assert_awaited_once()

    async def test_continuation_source_and_frame_share_total_budget(self):
        uploads = []

        def handler(request):
            if request.url.path == "/source.mp4":
                return httpx.Response(
                    200, content=b"123456", headers={"content-type": "video/mp4"}
                )
            if request.url.path == "/upload/image":
                uploads.append(request)
                return httpx.Response(200, json={"name": "frame.png", "subfolder": ""})
            raise AssertionError(request.url.path)

        client = await self.download_client(
            handler,
            max_image_bytes=4,
            max_video_bytes=6,
            max_total_asset_bytes=10,
        )
        frame = self.data_url(b"1234")
        source_paths = []

        async def extract(source_path):
            source_paths.append(source_path)
            self.assertEqual(source_path.read_bytes(), b"123456")
            return frame

        async with client:
            with patch("comfy.extract_last_frame", side_effect=extract) as extract_mock:
                extracted = await client.extract_last_frame("http://assets.test/source.mp4")
                self.assertEqual(extracted, frame)
                extract_mock.assert_awaited_once()
            self.assertFalse(source_paths[0].exists())
            self.assertEqual(client._asset_bytes, 6)
            await client.upload_image(extracted)
            self.assertEqual(client._asset_bytes, 10)
        self.assertEqual(len(uploads), 1)

    async def test_asset_limit_prevents_upload_and_prompt_in_task(self):
        calls = []

        def handler(request):
            calls.append((request.method, request.url.path))
            if request.url.path == "/object_info":
                return httpx.Response(200, json=compatible_object_info())
            if request.url.path == "/image.png":
                return httpx.Response(
                    200, content=b"123456789", headers={"content-length": "9"}
                )
            if request.url.path in ("/upload/image", "/prompt"):
                return httpx.Response(200, json={"name": "unexpected"})
            raise AssertionError(request.url.path)

        clients = [
            await self.download_client(
                handler, max_image_bytes=8, max_total_asset_bytes=100
            ),
            await self.download_client(handler),
        ]
        payload = {"prompt": "limited", "image_paths": ["http://assets.test/image.png"]}
        request = self.json_request(payload)
        response = await proxy.generate_image("minimax", request, BackgroundTasks())
        task_id = response["task_id"]
        with patch.object(proxy, "ComfyUIClient", side_effect=lambda settings: clients.pop(0)):
            spec = proxy.manager.spec_for("image", "minimax", payload)
            await proxy.process_task(task_id, "image", "minimax", payload, spec)
        task = proxy.store.get(task_id)
        self.assertEqual(task.status, "failed")
        self.assertIn("单文件上限", task.error)
        self.assertNotIn("/upload/image", [path for _, path in calls])
        self.assertNotIn("/prompt", [path for _, path in calls])

    async def test_request_body_declared_chunked_and_exact_limits(self):
        async def run(chunks, declared):
            entered = []
            received = bytearray()

            async def downstream(scope, receive, send):
                entered.append(True)
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    received.extend(message.get("body", b""))
                    if not message.get("more_body"):
                        break
                await Response(b"ok")(scope, receive, send)

            app = proxy.RequestBodyLimitMiddleware(downstream, max_bytes=8)
            headers = []
            if declared is not None:
                headers.append((b"content-length", str(declared).encode()))
            status, body, _ = await self.asgi_call(app, chunks, "/limited", headers)
            return status, body, entered, bytes(received)

        status, body, entered, _ = await run([], 9)
        self.assertEqual(status, 413)
        self.assertEqual(json.loads(body)["base_resp"]["status_code"], 413)
        self.assertEqual(entered, [])

        for declared in (None, 1):
            with self.subTest(declared=declared):
                status, body, _, _ = await run([b"12345", b"6789"], declared)
                self.assertEqual(status, 413)
                self.assertEqual(json.loads(body)["base_resp"]["status_code"], 413)

        status, body, entered, received = await run([b"1234", b"5678"], 8)
        self.assertEqual((status, body, received), (200, b"ok", b"12345678"))
        self.assertEqual(entered, [True])

    async def test_request_body_limit_checks_unread_chunked_body(self):
        async def downstream(scope, receive, send):
            await Response(b"ok")(scope, receive, send)

        app = proxy.RequestBodyLimitMiddleware(downstream, max_bytes=8)
        for chunks, expected in (([b"12345", b"6789"], 413), ([b"12345678"], 200)):
            with self.subTest(chunks=chunks):
                status, body, _ = await self.asgi_call(app, chunks, "/unread")
                self.assertEqual(status, expected)
                if expected == 413:
                    self.assertEqual(json.loads(body)["base_resp"]["status_code"], 413)

    async def test_request_body_413_has_no_task_side_effects(self):
        body = json.dumps({"prompt": "x" * 200}).encode()
        path = "/api/v2/image/minimax/generate"
        before = proxy.store._conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        cases = [
            ([body], str(len(body)).encode()),
            ([body[:100], body[100:]], b"1"),
        ]
        for index, (chunks, declared) in enumerate(cases):
            with self.subTest(declared=declared):
                with self.assertLogs("h3-comfy-proxy", level="WARNING") as captured:
                    status, response_body, messages = await self.asgi_call(
                        proxy.app,
                        chunks,
                        path,
                        [
                            (b"content-type", b"application/json"),
                            (b"content-length", declared),
                        ],
                    )
                self.assertEqual(status, 413)
                log_message = "\n".join(captured.output)
                self.assertIn("Design 拒绝", log_message)
                self.assertIn(f"path={path}", log_message)
                self.assertIn("status=413", log_message)
                expected_reason = (
                    "Content-Length 超过请求体上限"
                    if index == 0
                    else "实际接收请求体超过上限"
                )
                self.assertIn(f"reason={expected_reason}", log_message)
                start = next(
                    item for item in messages if item["type"] == "http.response.start"
                )
                self.assertIn((b"connection", b"close"), start["headers"])
                self.assertEqual(
                    json.loads(response_body)["base_resp"]["status_code"], 413
                )
                after = proxy.store._conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
                self.assertEqual(after, before)
                self.assertEqual(proxy.store.count(), 0)
        self.assertEqual(proxy.metrics["request_rejected"], len(cases))
        self.assertEqual(FakeComfyUIClient.submit_calls, [])

    async def test_invalid_json_and_cloud_binary_stream(self):
        status, body, _ = await self.asgi_call(
            proxy.app,
            [b"{"],
            "/api/v2/image/minimax/generate",
            [(b"content-type", b"application/json"), (b"content-length", b"1")],
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["base_resp"]["status_code"], 400)

        cloud_bodies = []

        async def cloud_handler(request):
            cloud_bodies.append(request.content)
            return httpx.Response(
                200,
                headers={"content-type": "application/octet-stream", "x-cloud": "yes"},
                stream=AsyncChunks([b"\x00\xff", b"binary"]),
            )

        cloud = httpx.AsyncClient(transport=httpx.MockTransport(cloud_handler))
        proxy.app.state.cloud_client = cloud
        try:
            payload = json.dumps(
                {"model": "nano-banana-2", "prompt": "cloud"}
            ).encode()
            status, body, messages = await self.asgi_call(
                proxy.app,
                [payload[:20], payload[20:]],
                "/api/v2/image/nano_banana/generate",
                [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(payload)).encode()),
                ],
            )
            self.assertEqual((status, body), (200, b"\x00\xffbinary"))
            response_start = next(
                item for item in messages if item["type"] == "http.response.start"
            )
            self.assertIn((b"x-cloud", b"yes"), response_start["headers"])
            self.assertEqual(
                json.loads(cloud_bodies[0])["model"], "nano-banana-2"
            )
        finally:
            await cloud.aclose()

    async def test_output_download_declared_and_actual_limits_clean_parts(self):
        calls = []

        def handler(request):
            filename = request.url.params["filename"]
            calls.append(filename)
            if filename == "declared.png":
                return httpx.Response(
                    200,
                    headers={"content-type": "image/png", "content-length": "9"},
                    stream=AsyncChunks([b"123456789"]),
                )
            if filename == "actual.png":
                return httpx.Response(
                    200,
                    headers={"content-type": "image/png"},
                    stream=AsyncChunks([b"12345", b"6789"]),
                )
            return httpx.Response(
                200,
                headers={"content-type": "image/png"},
                stream=AsyncChunks([b"1234", b"5678"]),
            )

        client = await self.download_client(handler, max_output_bytes=8)
        async with client:
            for filename in ("declared.png", "actual.png"):
                with self.subTest(filename=filename):
                    with self.assertRaisesRegex(ComfyUIError, "超过上限"):
                        await client._download_output(
                            {"filename": filename, "subfolder": "", "type": "output"},
                            self.output_dir,
                        )
            exact = await client._download_output(
                {"filename": "exact.png", "subfolder": "", "type": "output"},
                self.output_dir,
            )
            self.assertEqual(exact.filename, "exact.png")
            self.assertEqual(exact.path.read_bytes(), b"12345678")
            RealComfyUIClient._cleanup_path(exact.path)
        self.assertEqual(calls.count("declared.png"), 1)
        self.assertEqual(calls.count("actual.png"), 1)
        self.assertEqual(calls.count("exact.png"), 1)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])


    async def test_output_kind_filters_descriptors_before_view_download(self):
        cases = {
            "video": (
                ["poster.png", "first.mp4", "second.mp4"],
                ["first.mp4"],
            ),
            "image": (
                ["clip.mp4", "first.png", "second.jpg"],
                ["first.png", "second.jpg"],
            ),
            "audio": (
                ["cover.png", "first.mp3", "second.wav"],
                ["first.mp3"],
            ),
        }
        for kind, (descriptor_names, expected) in cases.items():
            with self.subTest(kind=kind):
                calls = []

                def handler(request):
                    if request.url.path.startswith("/history/"):
                        outputs = {
                            "9": {
                                "images": [
                                    {
                                        "filename": name,
                                        "subfolder": "",
                                        "type": "output",
                                    }
                                    for name in descriptor_names
                                ]
                            }
                        }
                        return httpx.Response(
                            200,
                            json={
                                "prompt": {
                                    "status": {"completed": True},
                                    "outputs": outputs,
                                }
                            },
                        )
                    self.assertEqual(request.url.path, "/view")
                    filename = request.url.params["filename"]
                    calls.append(filename)
                    if filename in {"poster.png", "clip.mp4", "cover.png"}:
                        return httpx.Response(500, text="unrelated output broken")
                    return httpx.Response(
                        200,
                        headers={"content-type": "application/octet-stream"},
                        stream=AsyncChunks([b"output"]),
                    )

                client = await self.download_client(handler)
                task_dir = self.output_dir / kind
                async with client:
                    files = await client.wait_for_result(
                        "prompt", kind, task_dir
                    )
                    try:
                        self.assertEqual(
                            [file.filename for file in files], expected
                        )
                    finally:
                        RealComfyUIClient._cleanup_paths(files)
                self.assertEqual(calls, expected)
                self.assertEqual(list(task_dir.glob(".*.part")), [])

    async def test_output_file_count_limit_and_deduplicated_boundary(self):
        calls = []

        def handler(request):
            calls.append(request.url.params["filename"])
            return httpx.Response(
                200,
                headers={"content-length": "1"},
                stream=AsyncChunks([b"x"]),
            )

        entries = [
            {"filename": f"{index}.png", "subfolder": "", "type": "output"}
            for index in range(3)
        ]
        client = await self.download_client(handler, max_output_files=2)
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "任务输出文件数 3 超过上限 2"):
                await client._download_outputs(
                    {"9": {"images": entries}},
                    self.output_dir,
                    output_kind="image",
                )
            self.assertEqual(calls, [])
            self.assertEqual(list(self.output_dir.iterdir()), [])

            files = await client._download_outputs(
                {"9": {"images": entries[:2] + [entries[0]]}},
                self.output_dir,
                output_kind="image",
            )
            try:
                self.assertEqual(len(files), 2)
            finally:
                RealComfyUIClient._cleanup_paths(files)
        self.assertEqual(calls, ["0.png", "1.png"])
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_total_byte_limit_declared_actual_and_cleanup(self):
        calls = []

        def handler(request):
            filename = request.url.params["filename"]
            calls.append(filename)
            if filename == "first.png":
                return httpx.Response(
                    200,
                    headers={"content-length": "4"},
                    stream=AsyncChunks([b"1234"]),
                )
            if filename == "second-declared.png":
                return httpx.Response(
                    200,
                    headers={"content-length": "5"},
                    stream=AsyncChunks([b"12345"]),
                )
            if filename == "second-actual.png":
                return httpx.Response(
                    200,
                    headers={"content-length": "1"},
                    stream=AsyncChunks([b"12", b"3456"]),
                )
            return httpx.Response(
                200,
                headers={"content-length": "3"},
                stream=AsyncChunks([b"123"]),
            )

        def entry(filename):
            return {"filename": filename, "subfolder": "", "type": "output"}

        client = await self.download_client(
            handler,
            max_output_bytes=20,
            max_output_files=4,
            max_total_output_bytes=7,
        )
        async with client:
            for mode in ("declared", "actual"):
                with self.subTest(mode=mode):
                    calls.clear()
                    task_dir = self.output_dir / mode
                    second = f"second-{mode}.png"
                    with self.assertRaisesRegex(ComfyUIError, "累计输出"):
                        await client._download_outputs(
                            {"9": {"images": [entry("first.png"), entry(second)]}},
                            task_dir,
                            output_kind="image",
                        )
                    self.assertEqual(calls, ["first.png", second])
                    self.assertEqual(list(task_dir.iterdir()), [])

            files = await client._download_outputs(
                {
                    "9": {
                        "images": [
                            entry("first.png"),
                            entry("second-exact.png"),
                        ]
                    }
                },
                self.output_dir / "exact",
                output_kind="image",
            )
            try:
                self.assertEqual(
                    [file.path.stat().st_size for file in files], [4, 3]
                )
            finally:
                RealComfyUIClient._cleanup_paths(files)
            self.assertEqual(
                list((self.output_dir / "exact").iterdir()), []
            )

    async def test_output_download_coalesces_writes_with_bounded_buffer(self) -> None:
        content = b"abcdefghij"

        def handler(request):
            return httpx.Response(
                200,
                headers={"content-type": "application/octet-stream"},
                stream=AsyncChunks([b"abc", b"de", b"fghij"]),
            )

        client = await self.download_client(handler)
        real_to_thread = asyncio.to_thread
        write_sizes = []

        async def recording_to_thread(func, *args, **kwargs):
            if getattr(func, "__name__", "") == "write":
                write_sizes.append(len(args[0]))
            return await real_to_thread(func, *args, **kwargs)

        async with client:
            with (
                patch("comfy.OUTPUT_WRITE_BUFFER_BYTES", 8),
                patch("comfy.asyncio.to_thread", side_effect=recording_to_thread),
            ):
                result = await client._download_output(
                    {"filename": "buffered.bin", "type": "output"}, self.output_dir
                )
            try:
                self.assertEqual(result.path.read_bytes(), content)
            finally:
                RealComfyUIClient._cleanup_path(result.path)
        self.assertEqual(write_sizes, [8, 2])
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_retries_transient_failures(self) -> None:
        calls = []

        def handler(request):
            calls.append(request)
            if len(calls) == 1:
                raise httpx.ConnectError("boom", request=request)
            if len(calls) == 2:
                return httpx.Response(503, text="busy")
            return httpx.Response(
                200,
                headers={"content-type": "image/png"},
                stream=AsyncChunks([b"complete"]),
            )

        client = await self.download_client(
            handler,
            output_download_retries=2,
            output_download_retry_backoff_seconds=0,
        )
        async with client:
            result = await client._download_output(
                {"filename": "result.png", "subfolder": "", "type": "output"},
                self.output_dir,
            )
            self.assertEqual(result.filename, "result.png")
            self.assertEqual(result.media_type, "image/png")
            self.assertEqual(result.path.read_bytes(), b"complete")
            RealComfyUIClient._cleanup_path(result.path)
        self.assertEqual(len(calls), 3)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_retries_partial_stream_without_mixing_content(self) -> None:
        calls = []
        streams = []

        def handler(request):
            calls.append(request)
            stream = (
                AsyncChunks([b"partial"], error=httpx.ReadError("interrupted"))
                if len(calls) == 1
                else AsyncChunks([b"complete"])
            )
            streams.append(stream)
            return httpx.Response(
                200, headers={"content-type": "image/png"}, stream=stream
            )

        client = await self.download_client(
            handler,
            output_download_retries=1,
            output_download_retry_backoff_seconds=0,
        )
        async with client:
            result = await client._download_output(
                {"filename": "result.png", "type": "output"}, self.output_dir
            )
            self.assertEqual(result.path.read_bytes(), b"complete")
            RealComfyUIClient._cleanup_path(result.path)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_retry_exhaustion_cleans_parts(self) -> None:
        for failure in ("network", "http"):
            with self.subTest(failure=failure):
                calls = []

                def handler(request):
                    calls.append(request)
                    if failure == "network":
                        raise httpx.ConnectError("boom", request=request)
                    return httpx.Response(503, text="busy")

                client = await self.download_client(
                    handler,
                    output_download_retries=2,
                    output_download_retry_backoff_seconds=0,
                )
                async with client:
                    expected = "boom" if failure == "network" else "HTTP 503"
                    with self.assertRaisesRegex(ComfyUIError, expected):
                        await client._download_output(
                            {"filename": "result.png", "type": "output"},
                            self.output_dir,
                        )
                self.assertEqual(len(calls), 3)
                self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_budget_timeout_cleans_part_without_retry(self) -> None:
        calls = []
        streams = []
        started = asyncio.Event()
        blocker = asyncio.Event()

        def handler(request):
            calls.append(request)
            stream = AsyncChunks([], started=started, block=blocker)
            streams.append(stream)
            return httpx.Response(
                200, headers={"content-type": "image/png"}, stream=stream
            )

        client = await self.download_client(
            handler,
            output_download_retries=3,
            output_download_retry_backoff_seconds=0,
            request_timeout_seconds=10,
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "总等待时间已超时"):
                await client._download_output(
                    {"filename": "blocked.png", "type": "output"},
                    self.output_dir,
                    deadline=time.monotonic() + 0.03,
                )
        self.assertTrue(started.is_set())
        self.assertEqual(len(calls), 1)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_retry_backoff_consumes_total_budget(self) -> None:
        calls = []
        clock = [100.0]

        def handler(request):
            calls.append(request)
            raise httpx.ConnectError("boom", request=request)

        async def advance(delay):
            clock[0] += delay

        client = await self.download_client(
            handler,
            output_download_retries=3,
            output_download_retry_backoff_seconds=1,
            request_timeout_seconds=10,
        )
        with (
            patch("comfy.time.monotonic", side_effect=lambda: clock[0]),
            patch("comfy.asyncio.sleep", side_effect=advance) as sleep,
        ):
            async with client:
                with self.assertRaisesRegex(ComfyUIError, "总等待时间已超时"):
                    await client._download_output(
                        {"filename": "retry.png", "type": "output"},
                        self.output_dir,
                        deadline=100.25,
                    )
        self.assertEqual(len(calls), 1)
        self.assertEqual(sleep.await_count, 1)
        self.assertAlmostEqual(sleep.await_args.args[0], 0.25)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_does_not_retry_4xx(self) -> None:
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(404, text="missing")

        client = await self.download_client(
            handler,
            output_download_retries=3,
            output_download_retry_backoff_seconds=0,
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "HTTP 404"):
                await client._download_output(
                    {"filename": "missing.png", "type": "output"}, self.output_dir
                )
        self.assertEqual(len(calls), 1)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_retries_zero_disables_retry(self) -> None:
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(503, text="busy")

        client = await self.download_client(
            handler,
            output_download_retries=0,
            output_download_retry_backoff_seconds=0,
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "HTTP 503"):
                await client._download_output(
                    {"filename": "result.png", "type": "output"}, self.output_dir
                )
        self.assertEqual(len(calls), 1)
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])

    async def test_output_download_retry_uses_linear_backoff(self) -> None:
        calls = []

        def handler(request):
            calls.append(request)
            if len(calls) < 3:
                raise httpx.ConnectError("boom", request=request)
            return httpx.Response(
                200, headers={"content-type": "image/png"}, content=b"complete"
            )

        client = await self.download_client(
            handler,
            output_download_retries=2,
            output_download_retry_backoff_seconds=0.25,
        )
        with patch("comfy.asyncio.sleep", new=AsyncMock()) as sleep:
            async with client:
                result = await client._download_output(
                    {"filename": "result.png", "type": "output"}, self.output_dir
                )
                self.assertEqual(result.path.read_bytes(), b"complete")
                RealComfyUIClient._cleanup_path(result.path)
        self.assertEqual(len(calls), 3)
        self.assertEqual(
            [item.args[0] for item in sleep.await_args_list], [0.25, 0.5]
        )
        self.assertEqual(list(self.output_dir.glob(".*.part")), [])


class ProxyP2Tests(ProxyStateTestCase):
    async def test_admission_limit_and_fingerprint_reuse(self) -> None:
        server = proxy.manager.config["server"]
        original = server.get("max_active_tasks")
        server["max_active_tasks"] = 1
        payload_a = {"prompt": "boat"}
        payload_b = {"prompt": "cat"}
        try:
            with patch.object(proxy.manager, "spec_for", return_value={"spec": True}):
                first_bg = BackgroundTasks()
                first = proxy.schedule_generation("image", "minimax", payload_a, first_bg)
                self.assertEqual(len(first_bg.tasks), 1)

                second_bg = BackgroundTasks()
                second = proxy.schedule_generation("image", "minimax", payload_b, second_bg)
                self.assertEqual(second.status_code, 503)
                self.assertEqual(
                    json.loads(second.body)["base_resp"]["status_code"], 503
                )
                self.assertEqual(len(second_bg.tasks), 0)

                reused_bg = BackgroundTasks()
                reused = proxy.schedule_generation("image", "minimax", payload_a, reused_bg)
                self.assertEqual(reused["task_id"], first["task_id"])
                self.assertEqual(len(reused_bg.tasks), 0)

                proxy.store.complete(first["task_id"], [], "prompt-done")
                third_bg = BackgroundTasks()
                third = proxy.schedule_generation("image", "minimax", payload_b, third_bg)
                self.assertEqual(third["base_resp"]["status_code"], 0)
                self.assertEqual(len(third_bg.tasks), 1)

            health = await proxy.health()
            self.assertEqual(health["limits"]["max_active_tasks"], 1)
        finally:
            if original is None:
                server.pop("max_active_tasks", None)
            else:
                server["max_active_tasks"] = original

    async def test_default_admission_limit_is_three_under_concurrent_requests(self) -> None:
        server = proxy.manager.config["server"]
        original = server.pop("max_active_tasks", None)
        try:
            with patch.object(proxy.manager, "spec_for", return_value={"spec": True}):
                async def submit(index: int):
                    return await asyncio.to_thread(
                        proxy.schedule_generation,
                        "image",
                        "minimax",
                        {"prompt": f"concurrent-{index}"},
                        BackgroundTasks(),
                    )

                results = await asyncio.gather(*(submit(index) for index in range(16)))

            statuses = [
                0 if isinstance(result, dict) else result.status_code
                for result in results
            ]
            self.assertEqual(statuses.count(0), 3)
            self.assertEqual(statuses.count(503), 13)
            health = await proxy.health()
            self.assertEqual(health["limits"]["max_active_tasks"], 3)
        finally:
            if original is None:
                server.pop("max_active_tasks", None)
            else:
                server["max_active_tasks"] = original

    def test_retention_purge_removes_terminal_tasks_and_files(self) -> None:
        success = self.new_task("image", "minimax")
        output = make_comfy_file(self.output_dir, "done.png", b"bytes", "image/png")
        proxy.store.complete(success.id, [output], "prompt-done")
        stored = proxy.store.get_file(proxy.store.get(success.id).file_ids[0])
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertTrue(stored.path.exists())

        failed = self.new_task("video", "minimax_v3")
        proxy.store.fail(failed.id, "boom")
        active = self.new_task("image", "minimax")

        old = 1.0
        for task_id in (success.id, failed.id, active.id):
            proxy.store._conn.execute(
                "UPDATE tasks SET updated_at=? WHERE id=?", (old, task_id)
            )

        deleted_tasks, deleted_files = proxy.store.purge_expired(100.0)
        self.assertEqual((deleted_tasks, deleted_files), (2, 1))
        self.assertIsNone(proxy.store.get(success.id))
        self.assertIsNone(proxy.store.get(failed.id))
        self.assertIsNotNone(proxy.store.get(active.id))
        self.assertFalse(stored.path.exists())
        self.assertEqual(
            proxy.store._conn.execute("SELECT COUNT(*) FROM files").fetchone()[0], 0
        )

    def create_expired_file_task(self, label: str) -> tuple[Any, Any]:
        task = self.new_task("image", "minimax")
        output = make_comfy_file(
            self.output_dir, f"{label}.png", label.encode(), "image/png"
        )
        proxy.store.complete(task.id, [output], f"prompt-{label}")
        record = proxy.store.get(task.id)
        assert record is not None
        stored = proxy.store.get_file(record.file_ids[0])
        assert stored is not None
        proxy.store._conn.execute(
            "UPDATE tasks SET updated_at=1.0 WHERE id=?", (task.id,)
        )
        return task, stored

    def test_purge_records_each_failure_and_retries_without_new_tasks(self) -> None:
        _, first = self.create_expired_file_task("first")
        _, second = self.create_expired_file_task("second")
        _, third = self.create_expired_file_task("third")
        history = self.output_dir / "comfy_file_pre_sqlite_history.png"
        history.write_bytes(b"keep-history")
        notes = self.output_dir / "notes.txt"
        notes.write_bytes(b"keep-notes")

        real_unlink = Path.unlink

        def fail_two(path: Path) -> None:
            if path == first.path:
                raise PermissionError(errno.EACCES, "permission denied")
            if path == second.path:
                raise OSError(errno.EBUSY, "file in use")
            real_unlink(path)

        with patch.object(Path, "unlink", autospec=True, side_effect=fail_two):
            with self.assertLogs("tasks", level="WARNING") as logs:
                deleted_tasks, deleted_files = proxy.store.purge_expired(100.0)

        self.assertEqual((deleted_tasks, deleted_files), (3, 1))
        self.assertFalse(third.path.exists())
        self.assertTrue(first.path.exists())
        self.assertTrue(second.path.exists())
        self.assertEqual(proxy.store.pending_deletion_count(), 2)
        rows = {
            row["path"]: row
            for row in proxy.store._conn.execute(
                "SELECT path, attempts, last_error FROM pending_file_deletions"
            )
        }
        self.assertEqual(rows[str(first.path)]["attempts"], 1)
        self.assertIn("permission denied", rows[str(first.path)]["last_error"])
        self.assertEqual(rows[str(second.path)]["attempts"], 1)
        self.assertIn("file in use", rows[str(second.path)]["last_error"])
        self.assertEqual(len(logs.output), 2)

        # 待删路径不因为任务/files 索引已删除而被当成未登记历史产物。
        parts, orphans = proxy.store.cleanup_stale_files()
        self.assertEqual((parts, orphans), (0, 1))
        self.assertTrue(history.exists())
        self.assertTrue(notes.exists())

        # 即使没有新的过期任务，后续定期清理也会重试既有待删记录。
        deleted_tasks, deleted_files = proxy.store.purge_expired(100.0)
        self.assertEqual((deleted_tasks, deleted_files), (0, 0))
        self.assertFalse(first.path.exists())
        self.assertFalse(second.path.exists())
        self.assertEqual(proxy.store.pending_deletion_count(), 0)
        self.assertTrue(history.exists())
        self.assertTrue(notes.exists())

    async def test_commit_crash_is_retried_by_startup_after_reopen(self) -> None:
        _, stored = self.create_expired_file_task("crash")

        class SimulatedCommitCrash(BaseException):
            pass

        original = proxy.store._delete_registered_paths

        def crash_after_commit(paths: list[Path]) -> tuple[int, int]:
            if paths:
                raise SimulatedCommitCrash
            return original(paths)

        with patch.object(
            proxy.store, "_delete_registered_paths", side_effect=crash_after_commit
        ):
            with self.assertRaises(SimulatedCommitCrash):
                proxy.store.purge_expired(100.0)

        self.assertEqual(proxy.store.pending_deletion_count(), 1)
        self.assertTrue(stored.path.exists())
        state_db = proxy.store.state_db
        proxy.store.close()
        proxy.store = TaskStore(self.output_dir, state_db)

        storage_config = proxy.manager.config["storage"]
        with (
            patch.object(proxy.comfy_pool, "urls", []),
            patch.dict(
                storage_config,
                {"retention_days": 0, "cleanup_orphan_files": False},
            ),
        ):
            async with proxy.app.router.lifespan_context(proxy.app):
                pass

        self.assertFalse(stored.path.exists())
        self.assertEqual(proxy.store.pending_deletion_count(), 0)

    async def test_startup_retries_only_exact_clear_journal_paths(self) -> None:
        registered = self.output_dir / "comfy_file_registered.png"
        unregistered = self.output_dir / "comfy_file_unregistered.png"
        personal = self.output_dir / "personal.png"
        registered.write_bytes(b"registered")
        unregistered.write_bytes(b"history")
        personal.write_bytes(b"personal")
        state_db = proxy.store.state_db
        save_clear_journal(state_db, [registered])

        # 模拟一键清除已删除数据库及 WAL/SHM，只留下独立的精确路径清单。
        proxy.store.close()
        for suffix in ("", "-wal", "-shm"):
            Path(f"{state_db}{suffix}").unlink(missing_ok=True)
        proxy.store = TaskStore(self.output_dir, state_db)

        storage_config = proxy.manager.config["storage"]
        with (
            patch.object(proxy.comfy_pool, "urls", []),
            patch.dict(
                storage_config,
                {
                    "output_dir": str(self.output_dir),
                    "state_db": str(state_db),
                    "retention_days": 0,
                    "cleanup_orphan_files": False,
                },
            ),
        ):
            async with proxy.app.router.lifespan_context(proxy.app):
                pass

        self.assertFalse(registered.exists())
        self.assertTrue(unregistered.exists())
        self.assertTrue(personal.exists())
        self.assertEqual(load_clear_journal(state_db), [])

    async def test_retention_cancellation_leaves_retryable_pending_paths(self) -> None:
        _, stored = self.create_expired_file_task("cancel")
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        real_unlink = Path.unlink

        def block_then_fail(path: Path) -> None:
            if path == stored.path:
                started.set()
                release.wait(2)
                raise PermissionError(errno.EACCES, "still locked")
            real_unlink(path)

        def run_purge() -> tuple[int, int]:
            try:
                return proxy.store.purge_expired(100.0)
            finally:
                finished.set()

        with patch.object(
            Path, "unlink", autospec=True, side_effect=block_then_fail
        ):
            worker = asyncio.create_task(asyncio.to_thread(run_purge))
            self.assertTrue(await asyncio.to_thread(started.wait, 2))
            worker.cancel()
            release.set()
            await asyncio.gather(worker, return_exceptions=True)
            self.assertTrue(await asyncio.to_thread(finished.wait, 2))

        self.assertEqual(proxy.store.pending_deletion_count(), 1)
        self.assertTrue(stored.path.exists())
        resolved, failed = proxy.store.retry_pending_deletions()
        self.assertEqual((resolved, failed), (1, 0))
        self.assertFalse(stored.path.exists())

    def test_orphan_cleanup_failure_is_isolated_and_retried_exactly(self) -> None:
        part = self.output_dir / ".broken.part"
        part.write_bytes(b"partial")
        orphan = self.output_dir / "comfy_file_opt_in.png"
        orphan.write_bytes(b"orphan")
        real_unlink = Path.unlink

        def fail_orphan(path: Path) -> None:
            if path == orphan:
                raise PermissionError(errno.EACCES, "locked")
            real_unlink(path)

        with patch.object(Path, "unlink", autospec=True, side_effect=fail_orphan):
            parts, orphans = proxy.store.cleanup_stale_files(remove_orphans=True)

        self.assertEqual((parts, orphans), (1, 0))
        self.assertFalse(part.exists())
        self.assertTrue(orphan.exists())
        self.assertEqual(proxy.store.pending_deletion_count(), 1)

        resolved, failed = proxy.store.retry_pending_deletions()
        self.assertEqual((resolved, failed), (1, 0))
        self.assertFalse(orphan.exists())
        self.assertEqual(proxy.store.pending_deletion_count(), 0)

    async def test_input_download_retries_transient_failures(self) -> None:
        calls = []

        def handler(request):
            if request.method == "POST":
                return httpx.Response(200, json={"name": "input.png", "subfolder": ""})
            calls.append(request)
            if len(calls) == 1:
                raise httpx.ConnectError("boom", request=request)
            if len(calls) == 2:
                return httpx.Response(503, text="busy")
            return httpx.Response(
                200, headers={"content-type": "image/png"}, content=b"1234"
            )

        client = await self.download_client(
            handler,
            input_download_retries=2,
            input_download_retry_backoff_seconds=0,
        )
        async with client:
            self.assertEqual(await client.upload_image("http://assets.test/a"), "input.png")
            self.assertEqual(client._asset_bytes, 4)
        self.assertEqual(len(calls), 3)

    async def test_input_download_does_not_retry_4xx(self) -> None:
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(404, text="missing")

        client = await self.download_client(
            handler,
            input_download_retries=3,
            input_download_retry_backoff_seconds=0,
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "HTTP 404"):
                await client.upload_image("http://assets.test/missing")
            self.assertEqual(client._asset_bytes, 0)
        self.assertEqual(len(calls), 1)

    async def test_input_302_and_307_follow_relative_location_to_final_asset(self) -> None:
        for status_code in (302, 307):
            with self.subTest(status_code=status_code):
                calls: list[str] = []

                def handler(request: httpx.Request) -> httpx.Response:
                    calls.append(request.url.path)
                    if request.url.path == "/media/start":
                        return httpx.Response(
                            status_code,
                            headers={"Location": "../assets/final.png"},
                            content=b"redirect explanation, not an image",
                        )
                    if request.url.path == "/assets/final.png":
                        return httpx.Response(
                            200,
                            content=b"final image",
                            headers={"Content-Type": "image/png"},
                        )
                    self.assertEqual(request.url.path, "/upload/image")
                    return httpx.Response(200, json={"name": "input.png"})

                client = await self.download_client(handler)
                async with client:
                    self.assertEqual(
                        await client.upload_image("https://cdn.test/media/start"),
                        "input.png",
                    )
                self.assertEqual(
                    calls, ["/media/start", "/assets/final.png", "/upload/image"]
                )

    async def test_input_redirect_errors_are_not_retried(self) -> None:
        cases = (
            ({"Location": "file:///tmp/asset.png"}, "仅支持 HTTP/HTTPS", 1),
            ({}, "缺少 Location", 1),
            ({"Location": "/media/start"}, "超过 5 跳", MAX_INPUT_REDIRECTS + 1),
        )
        for headers, message, expected_calls in cases:
            with self.subTest(message=message):
                calls = 0

                def handler(request: httpx.Request) -> httpx.Response:
                    nonlocal calls
                    calls += 1
                    return httpx.Response(302, headers=headers, content=b"not an asset")

                client = await self.download_client(
                    handler,
                    input_download_retries=3,
                    input_download_retry_backoff_seconds=0,
                )
                async with client:
                    with self.assertRaisesRegex(ComfyUIError, message):
                        await client.upload_image("https://cdn.test/media/start")
                self.assertEqual(calls, expected_calls)

    async def test_redirected_final_response_preserves_retry_and_size_limits(self) -> None:
        final_calls = 0

        def retry_handler(request: httpx.Request) -> httpx.Response:
            nonlocal final_calls
            if request.url.path == "/start":
                return httpx.Response(302, headers={"Location": "/final"})
            if request.url.path == "/final":
                final_calls += 1
                if final_calls == 1:
                    return httpx.Response(503, content=b"temporary")
                return httpx.Response(
                    200, content=b"image", headers={"Content-Type": "image/png"}
                )
            return httpx.Response(200, json={"name": "input.png"})

        client = await self.download_client(
            retry_handler,
            input_download_retries=1,
            input_download_retry_backoff_seconds=0,
        )
        async with client:
            self.assertEqual(await client.upload_image("https://cdn.test/start"), "input.png")
        self.assertEqual(final_calls, 2)

        for mode in ("declared", "actual"):
            with self.subTest(mode=mode):
                def size_handler(request: httpx.Request) -> httpx.Response:
                    if request.url.path == "/start":
                        return httpx.Response(307, headers={"Location": "/final"})
                    if mode == "declared":
                        return httpx.Response(
                            200,
                            stream=AsyncChunks([b"12345"]),
                            headers={"Content-Length": "5"},
                        )
                    return httpx.Response(200, stream=AsyncChunks([b"123", b"45"]))

                client = await self.download_client(size_handler, max_image_bytes=4)
                async with client:
                    with self.assertRaisesRegex(ComfyUIError, "单文件"):
                        await client.upload_image("https://cdn.test/start")

        calls = 0

        def not_found(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if request.url.path == "/start":
                return httpx.Response(302, headers={"Location": "/final"})
            return httpx.Response(404, content=b"missing")

        client = await self.download_client(
            not_found,
            input_download_retries=3,
            input_download_retry_backoff_seconds=0,
        )
        async with client:
            with self.assertRaisesRegex(ComfyUIError, "HTTP 404"):
                await client.upload_image("https://cdn.test/start")
        self.assertEqual(calls, 2)

    async def test_redirected_final_asset_still_counts_toward_total_limit(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/one":
                return httpx.Response(200, content=b"1234")
            if request.url.path == "/two":
                return httpx.Response(302, headers={"Location": "/final"})
            if request.url.path == "/final":
                return httpx.Response(200, content=b"5")
            return httpx.Response(200, json={"name": "input.png"})

        client = await self.download_client(
            handler, max_image_bytes=4, max_total_asset_bytes=4
        )
        async with client:
            self.assertEqual(await client.upload_image("https://cdn.test/one"), "input.png")
            with self.assertRaisesRegex(ComfyUIError, "累计"):
                await client.upload_image("https://cdn.test/two")

    async def test_output_302_and_307_follow_location_to_final_output(self) -> None:
        for status_code in (302, 307):
            with self.subTest(status_code=status_code):
                calls: list[str] = []
                payload = f"final output {status_code}".encode()

                def handler(request: httpx.Request) -> httpx.Response:
                    calls.append(request.url.path)
                    if request.url.path == "/view":
                        return httpx.Response(
                            status_code,
                            headers={"Location": "/assets/final.png"},
                            content=b"redirect explanation, not an image",
                        )
                    self.assertEqual(request.url.path, "/assets/final.png")
                    return httpx.Response(
                        200,
                        headers={"Content-Type": "image/png"},
                        stream=AsyncChunks([payload]),
                    )

                client = await self.download_client(handler)
                async with client:
                    result = await client._download_output(
                        {"filename": "source.png", "type": "output"},
                        self.output_dir,
                    )
                    downloaded = result.path.read_bytes()
                    media_type = result.media_type
                    filename = result.filename
                    RealComfyUIClient._cleanup_path(result.path)
                self.assertEqual(filename, "source.png")
                self.assertEqual(media_type, "image/png")
                self.assertEqual(downloaded, payload)
                self.assertEqual(calls, ["/view", "/assets/final.png"])
                self.assertEqual(list(self.output_dir.glob(".*.part")), [])


class ProxyP1Tests(ProxyStateTestCase):
    async def test_recovery_prompt_exists_retries_transient_errors(self) -> None:
        class Flaky:
            poll_error_grace = 0.2
            poll_interval = 0.01

            def __init__(self, outcomes):
                self.outcomes = list(outcomes)
                self.calls = 0

            async def prompt_exists(self, prompt_id, timeout=None, *, deadline=None):
                self.calls += 1
                index = min(self.calls - 1, len(self.outcomes) - 1)
                outcome = self.outcomes[index]
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

        flaky = Flaky([ComfyUIError("down"), ComfyUIError("down"), True])
        self.assertTrue(await proxy._prompt_exists_with_grace(flaky, "p"))
        self.assertEqual(flaky.calls, 3)

        gone = Flaky([False])
        self.assertFalse(await proxy._prompt_exists_with_grace(gone, "p"))
        self.assertEqual(gone.calls, 1)

        always_down = Flaky([ComfyUIError("down")])
        always_down.poll_error_grace = 0.05
        with self.assertRaisesRegex(ComfyUIError, "无法确认"):
            await proxy._prompt_exists_with_grace(always_down, "p")

    def test_cleanup_stale_files_removes_parts_and_orphans(self) -> None:
        part = self.output_dir / ".deadbeef.part"
        part.write_bytes(b"partial")
        orphan = self.output_dir / "comfy_file_orphan.png"
        orphan.write_bytes(b"orphan")
        unrelated = self.output_dir / "notes.txt"
        unrelated.write_bytes(b"keep")

        task = self.new_task("image", "minimax")
        output = make_comfy_file(self.output_dir, "kept.png", b"kept-bytes", "image/png")
        proxy.store.complete(task.id, [output], "prompt-kept")
        kept = proxy.store.get_file(proxy.store.get(task.id).file_ids[0])
        assert kept is not None

        parts, orphans = proxy.store.cleanup_stale_files()
        self.assertEqual((parts, orphans), (1, 1))
        self.assertFalse(part.exists())
        self.assertTrue(orphan.exists())

        parts, orphans = proxy.store.cleanup_stale_files(remove_orphans=True)
        self.assertEqual((parts, orphans), (0, 1))
        self.assertFalse(orphan.exists())
        self.assertTrue(kept.path.exists())
        self.assertTrue(unrelated.exists())

    async def test_retention_loop_purges_periodically(self) -> None:
        calls = []

        def fake_purge(cutoff):
            calls.append(cutoff)
            return (0, 0)

        with patch.object(proxy.store, "purge_expired", side_effect=fake_purge):
            loop = asyncio.create_task(proxy._retention_loop(0.01, 1))
            await asyncio.sleep(0.1)
            loop.cancel()
            await asyncio.gather(loop, return_exceptions=True)
        self.assertGreaterEqual(len(calls), 1)

    def test_instance_pool_rejects_invalid_base_urls(self) -> None:
        with self.assertRaisesRegex(ComfyUIError, "base_urls"):
            ComfyUIInstancePool({"base_urls": ["http://a.test", "10.0.0.5:8000"]})

    def test_instance_pool_prefers_least_active_then_round_robin(self) -> None:
        pool = ComfyUIInstancePool(
            {"base_urls": ["http://a.test", "http://b.test"]}
        )
        ordered = lambda: [item["base_url"] for item in pool.candidates()]  # noqa: E731
        # 计数 0：负载相同时按轮询起点
        self.assertEqual(ordered(), ["http://a.test", "http://b.test"])
        pool.acquire("http://a.test")
        # 计数 1：b 空闲，优先于仍有任务的 a
        self.assertEqual(ordered(), ["http://b.test", "http://a.test"])
        pool.acquire("http://b.test")
        # 计数 2（回到起点）：负载相同，按轮询起点
        self.assertEqual(ordered(), ["http://a.test", "http://b.test"])
        self.assertEqual(ordered(), ["http://b.test", "http://a.test"])
        pool.release("http://a.test")
        pool.release("http://a.test")
        pool.release("http://b.test")
        pool.release("http://b.test")
        self.assertEqual(sum(pool._active.values()), 0)

    def test_instance_settings_apply_per_kind_max_wait(self) -> None:
        default_wait = float(_CONFIG["comfyui"]["max_wait_seconds"])
        self.assertEqual(
            proxy._instance_settings("http://comfy.test", "image")["max_wait_seconds"],
            900,
        )
        self.assertEqual(
            proxy._instance_settings("http://comfy.test", "video")["max_wait_seconds"],
            default_wait,
        )
        self.assertEqual(
            proxy._instance_settings("http://comfy.test")["max_wait_seconds"],
            default_wait,
        )

    async def test_metrics_track_schedule_reuse_rejection_and_completion(self) -> None:
        server = proxy.manager.config["server"]
        with patch.object(proxy.manager, "spec_for", return_value={"spec": True}):
            proxy.schedule_generation("image", "minimax", {"prompt": "a"}, BackgroundTasks())
            proxy.schedule_generation("image", "minimax", {"prompt": "a"}, BackgroundTasks())
            original = server.get("max_active_tasks")
            server["max_active_tasks"] = 1
            try:
                rejected = proxy.schedule_generation(
                    "image", "minimax", {"prompt": "b"}, BackgroundTasks()
                )
            finally:
                if original is None:
                    server.pop("max_active_tasks", None)
                else:
                    server["max_active_tasks"] = original
        self.assertEqual(rejected.status_code, 503)
        self.assertEqual(proxy.metrics["accepted"], 1)
        self.assertEqual(proxy.metrics["reused"], 1)
        self.assertEqual(proxy.metrics["rejected"], 1)

        task = self.new_task()
        spec = proxy.manager.spec_for("image", "minimax", {})
        with patch.object(proxy, "ComfyUIClient", FakeComfyUIClient):
            await proxy.process_task(task.id, "image", "minimax", {}, spec)
        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertEqual(proxy.metrics["completed"], 1)
        self.assertEqual(sum(proxy.comfy_pool._active.values()), 0)
        health = await proxy.health()
        self.assertEqual(health["metrics"]["accepted"], 1)
        self.assertEqual(health["metrics"]["completed"], 1)
        self.assertEqual(
            health["instances"], {url: 0 for url in proxy.comfy_pool.urls}
        )
        proxy.comfy_pool.acquire(proxy.comfy_pool.urls[0])
        loaded = await proxy.health()
        self.assertEqual(loaded["instances"][proxy.comfy_pool.urls[0]], 1)
        proxy.comfy_pool.release(proxy.comfy_pool.urls[0])

    async def test_metrics_count_instance_switch(self) -> None:
        class PartlyOfflineClient(FakeComfyUIClient):
            async def object_info(self) -> dict[str, Any]:
                type(self).object_info_calls.append(self.base_url)
                if self.base_url == "http://comfy-0.test":
                    raise ComfyUIError("offline")
                return compatible_object_info()

        PartlyOfflineClient.reset()
        task = self.new_task()
        spec = proxy.manager.spec_for("image", "minimax", {})
        with patch.object(proxy, "ComfyUIClient", PartlyOfflineClient):
            await proxy.process_task(task.id, "image", "minimax", {}, spec)
        self.assertEqual(proxy.store.get(task.id).status, "success")
        self.assertEqual(proxy.metrics["instance_switches"], 1)
        self.assertEqual(proxy.metrics["completed"], 1)
        self.assertEqual(sum(proxy.comfy_pool._active.values()), 0)

    async def test_empty_output_fails_task_and_queries_report_failure(self) -> None:
        class EmptyOutputClient(FakeComfyUIClient):
            async def wait_for_result(
                self, prompt_id, output_kind, output_dir, *, deadline=None, phase_observer=None
            ):
                type(self).wait_calls.append((self.base_url, prompt_id, output_kind))
                return []

        EmptyOutputClient.reset()
        task = self.new_task()
        spec = proxy.manager.spec_for("image", "minimax", {})
        with patch.object(proxy, "ComfyUIClient", EmptyOutputClient):
            await proxy.process_task(task.id, "image", "minimax", {}, spec)
        result = proxy.store.get(task.id)
        self.assertEqual(result.status, "failed")
        self.assertIn("没有返回可用的输出文件", result.error)
        self.assertEqual(proxy.metrics["failed"], 1)

        empty_video = self.new_task("video", "minimax_v3")
        proxy.store.complete(empty_video.id, [], "prompt-empty-video")
        video = await proxy.query_video_task(empty_video.id, self.json_request({}))
        self.assertEqual(video["status"], "failed")
        self.assertEqual(video["base_resp"]["status_code"], 500)

        empty_image = self.new_task("image", "minimax")
        proxy.store.complete(empty_image.id, [], "prompt-empty-image")
        image = await proxy.query_image_task(
            "minimax", empty_image.id, self.json_request({})
        )
        self.assertEqual(image["status"], "failed")
        self.assertEqual(image["base_resp"]["status_code"], 500)

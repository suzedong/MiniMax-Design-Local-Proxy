from __future__ import annotations

import asyncio
import base64
import copy
import errno
import json
import os
import plistlib
import queue
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import yaml
from fastapi import BackgroundTasks, Request
from fastapi.responses import Response

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_MODULE_TEMP = tempfile.TemporaryDirectory(prefix="h3-proxy-tests-config-")
_MODULE_DIR = Path(_MODULE_TEMP.name)
_CONFIG = {
    "comfyui": {
        "base_urls": ["http://comfy-0.test", "http://comfy-1.test"],
        "poll_interval_seconds": 0.01,
        "max_wait_seconds": 1,
        "image_max_wait_seconds": 900,
        "request_timeout_seconds": 0.05,
        "submission_reconcile_seconds": 0.05,
    },
    "cloud": {"base_url": "http://cloud.test", "timeout_seconds": 1},
    "server": {
        "public_base_url": "http://127.0.0.1:8787",
        "max_request_body_bytes": 128,
    },
    "workflows": {
        "image": {"default": {"template": "image.json", "bindings": {"reference_images": ["2.inputs.images"]}}},
        "video": {"default": {"template": "video.json", "bindings": {}}},
        "audio": {
            "default": {
                "music": {
                    "template": str(
                        ROOT
                        / "_ref_官方模板"
                        / "Music3"
                        / "API"
                        / "api_audio_minimax_music_3.json"
                    ),
                    "bindings": {
                        "prompt": "37:13.inputs.caption",
                        "lyrics": "37:13.inputs.lyrics",
                        "seed": "37:38.inputs.seed",
                    },
                }
            }
        },
    },
    "storage": {
        "output_dir": str(_MODULE_DIR / "initial-files"),
        "state_db": str(_MODULE_DIR / "initial-state.sqlite3"),
    },
}
_CONFIG_PATH = _MODULE_DIR / "config.yaml"
_CONFIG_PATH.write_text(yaml.safe_dump(_CONFIG), encoding="utf-8")
(_MODULE_DIR / "image.json").write_text(
    json.dumps({
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "model.safetensors"}},
        "2": {"class_type": "SaveImage", "inputs": {}},
    }),
    encoding="utf-8",
)
(_MODULE_DIR / "video.json").write_text(
    json.dumps({"3": {"class_type": "SaveVideo", "inputs": {}}}), encoding="utf-8"
)
os.environ["H3_PROXY_CONFIG"] = str(_CONFIG_PATH)

import design_gateway  # noqa: E402
import windows_gateway  # noqa: E402
import proxy  # noqa: E402
import desktop_runtime  # noqa: E402
import runtime_paths  # noqa: E402
from comfy import (  # noqa: E402
    ComfyFile,
    ComfyUIError,
    ComfyUIClient as RealComfyUIClient,
    ComfyUIInstancePool,
    ComfyUISubmissionUnknown,
    MAX_INPUT_REDIRECTS,
)
from tasks import (  # noqa: E402
    TaskStore,
    load_clear_journal,
    request_fingerprint,
    retry_clear_journal,
    save_clear_journal,
)
from workflows import WorkflowError, WorkflowManager  # noqa: E402


def tearDownModule():
    proxy.store.close()


def compatible_object_info() -> dict[str, Any]:
    result: dict[str, Any] = {}
    model_fields = {
        "unet_name", "clip_name", "clip_name1", "clip_name2", "clip_name3",
        "clip_name4", "vae_name", "lora_name",
    }
    for _, _, spec in proxy.manager.production_specs():
        for node in proxy.manager.load_template(spec).values():
            class_type = node["class_type"]
            info = result.setdefault(class_type, {"input": {"required": {}, "optional": {}}})
            for field in model_fields.intersection(node["inputs"]):
                value = node["inputs"][field]
                if isinstance(value, str):
                    choices = info["input"]["required"].setdefault(field, [[]])
                    if value not in choices[0]:
                        choices[0].append(value)
    return result


def make_comfy_file(output_dir: Path, filename: str, content: bytes, media_type: str) -> ComfyFile:
    path = output_dir / f".{uuid.uuid4().hex}.part"
    path.write_bytes(content)
    return ComfyFile(filename, path, media_type)


class AsyncChunks(httpx.AsyncByteStream):
    def __init__(
        self,
        chunks: list[bytes],
        error: Exception | None = None,
        started: asyncio.Event | None = None,
        block: asyncio.Event | None = None,
    ):
        self.chunks = chunks
        self.error = error
        self.started = started
        self.block = block
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
        if self.started is not None:
            self.started.set()
        if self.block is not None:
            await self.block.wait()
        if self.error is not None:
            raise self.error

    async def aclose(self) -> None:
        self.closed = True


class FakeComfyUIClient:
    prompt_id = "prompt-fake"
    prompts: dict[str, str] = {}
    submit_unknown = False
    visible_after = 1
    prompt_exists_result = True
    wait_event: asyncio.Event | None = None
    submit_calls: list[tuple[str, str, dict]] = []
    find_calls: list[str] = []
    exists_calls: list[str] = []
    wait_calls: list[tuple[str, str, str]] = []
    object_info_calls: list[str] = []
    upload_calls: list[str] = []
    deadline_calls: list[tuple[str, float]] = []
    clients: list[FakeComfyUIClient] = []
    close_calls: list[str] = []

    @classmethod
    def reset(cls) -> None:
        cls.prompts = {}
        cls.submit_unknown = False
        cls.visible_after = 1
        cls.prompt_exists_result = True
        cls.wait_event = None
        cls.submit_calls = []
        cls.find_calls = []
        cls.exists_calls = []
        cls.wait_calls = []
        cls.object_info_calls = []
        cls.upload_calls = []
        cls.deadline_calls = []
        cls.clients = []
        cls.close_calls = []

    def __init__(self, settings: dict):
        self.base_url = settings["base_url"]
        self.poll_interval = float(settings.get("poll_interval_seconds", 0.01))
        self.closed = False
        type(self).clients.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.aclose()

    async def aclose(self) -> None:
        self.closed = True
        type(self).close_calls.append(self.base_url)

    async def submit(
        self, workflow: dict, client_id: str, *, deadline: float | None = None
    ) -> str:
        type(self).submit_calls.append((self.base_url, client_id, workflow))
        if deadline is not None:
            type(self).deadline_calls.append(("submit", deadline))
        if type(self).submit_unknown:
            type(self).prompts[client_id] = type(self).prompt_id
            raise ComfyUISubmissionUnknown("模拟 /prompt 响应丢失")
        return type(self).prompt_id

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
        if len(type(self).find_calls) < type(self).visible_after:
            return None
        return type(self).prompts.get(client_id)

    async def prompt_exists(
        self,
        prompt_id: str,
        timeout: float | None = None,
        *,
        deadline: float | None = None,
    ) -> bool:
        type(self).exists_calls.append(prompt_id)
        if deadline is not None:
            type(self).deadline_calls.append(("exists", deadline))
        return type(self).prompt_exists_result

    async def object_info(self) -> dict[str, Any]:
        type(self).object_info_calls.append(self.base_url)
        return compatible_object_info()

    async def wait_for_result(
        self,
        prompt_id: str,
        output_kind: str,
        output_dir: Path,
        *,
        deadline: float | None = None,
        phase_observer=None,
    ) -> list[ComfyFile]:
        type(self).wait_calls.append((self.base_url, prompt_id, output_kind))
        if deadline is not None:
            type(self).deadline_calls.append(("wait", deadline))
        if type(self).wait_event is not None:
            await type(self).wait_event.wait()
        if phase_observer is not None:
            phase_observer("queue_execute", "success", 0.001)
            phase_observer("output_download", "success", 0.002)
        suffix = {"video": ".mp4", "audio": ".mp3"}.get(output_kind, ".png")
        media_type = {
            "video": "video/mp4",
            "audio": "audio/mpeg",
        }.get(output_kind, "image/png")
        return [
            make_comfy_file(output_dir, f"result{suffix}", b"generated-content", media_type)
        ]

    async def upload_image(self, source) -> str:
        type(self).upload_calls.append(str(source))
        return "input.png"

    async def upload_video(self, source) -> str:
        type(self).upload_calls.append(str(source))
        return "input.mp4"

    async def upload_audio(self, source) -> str:
        type(self).upload_calls.append(str(source))
        return "input.mp3"

    async def extract_last_frame(self, source) -> str:
        type(self).upload_calls.append(str(source))
        return "data:image/png;base64,AAAA"


class ProxyStateTestCase(IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="h3-proxy-state-test-")
        root = Path(self.temp.name)
        proxy.store.close()
        proxy.store = TaskStore(root / "generated", root / "state.sqlite3")
        proxy.reconcile_seconds = 0.05
        proxy.comfy_pool = ComfyUIInstancePool(_CONFIG["comfyui"])
        proxy.preflight = proxy.CompatibilityPreflight()
        proxy.app.state.cloud_request_semaphore = None
        proxy.recovery_tasks.clear()
        proxy.metrics.clear()
        for values in proxy.timing_metrics.values():
            values.update(count=0, total_ms=0, avg_ms=0, max_ms=0)
        self.output_dir = proxy.store.output_dir
        FakeComfyUIClient.reset()

    def tearDown(self) -> None:
        proxy.store.close()
        self.temp.cleanup()

    async def download_client(self, handler, **settings) -> RealComfyUIClient:
        client = RealComfyUIClient(
            _CONFIG["comfyui"] | {"base_url": "http://comfy.test"} | settings
        )
        await client._client.aclose()
        client._client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler), base_url=client.base_url
        )
        return client

    @staticmethod
    def track_input_files(client: RealComfyUIClient) -> list[Path]:
        paths: list[Path] = []
        original_new = client._new_input_path

        def tracked_new() -> Path:
            path = original_new()
            paths.append(path)
            return path

        client._new_input_path = tracked_new
        return paths

    @staticmethod
    def json_request(payload: dict, on_body=None) -> Request:
        body = json.dumps(payload).encode("utf-8")

        async def receive():
            if on_body is not None:
                on_body()
            return {"type": "http.request", "body": body, "more_body": False}

        return Request(
            {
                "type": "http",
                "method": "POST",
                "app": proxy.app,
                "path": "/",
                "query_string": b"",
                "headers": [(b"content-type", b"application/json")],
            },
            receive,
        )

    async def asgi_call(self, app, chunks, path, headers=None):
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"testserver"), *(headers or [])],
            "client": ("testclient", 123),
            "server": ("testserver", 80),
        }
        pending = list(chunks)
        messages = []

        async def receive():
            if pending:
                return {
                    "type": "http.request",
                    "body": pending.pop(0),
                    "more_body": bool(pending),
                }
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)

        await app(scope, receive, send)
        start = next(item for item in messages if item["type"] == "http.response.start")
        body = b"".join(
            item.get("body", b"")
            for item in messages
            if item["type"] == "http.response.body"
        )
        return start["status"], body, messages

    @staticmethod
    def data_url(content, media_type="image/png"):
        return f"data:{media_type};base64," + base64.b64encode(content).decode()

    def new_task(
        self,
        kind: str = "image",
        provider: str = "minimax",
        prompt: str | None = None,
    ):
        task, created = proxy.store.get_or_create(
            kind, provider, f"fp-{kind}-{provider}", prompt=prompt
        )
        assert created
        return task

class ProxyStateTests(ProxyStateTestCase):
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
            self.assertIsNone(store.get("legacy").prompt)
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
            "image", "minimax", "old-task", prompt="旧提示"
        )
        proxy.store.complete(old_task.id, [], "old-provider-task")
        new_task, _ = proxy.store.get_or_create(
            "video", "minimax_v3", "new-task", prompt="新提示"
        )
        proxy.store.fail(new_task.id, "明确错误")

        recent = (await proxy.recent_tasks(1))["tasks"]
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["prompt"], "新提示")
        self.assertEqual(recent[0]["error"], "明确错误")
        self.assertEqual((await proxy.recent_tasks(50))["tasks"][1]["prompt"], "旧提示")
        for limit, expected in ((0, 1), (51, 50), (-1, 1), (100, 50)):
            with self.subTest(limit=limit), patch.object(
                proxy.store, "recent", return_value=[]
            ) as recent_call:
                await proxy.recent_tasks(limit)
            recent_call.assert_called_once_with(expected)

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

    async def test_recovery_unknown_hit_and_miss(self) -> None:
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
        self.assertEqual(proxy.store.get(missing.id).status, "failed")
        self.assertIn("未自动重试", proxy.store.get(missing.id).error)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.metrics["completed"], 1)
        self.assertEqual(proxy.metrics["failed"], 1)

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
            self.assertEqual(proxy.store.get(running.id).status, "running")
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
        self.assertIn("所有 ComfyUI 实例均未通过兼容性预检", result.error)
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
            unsupported = await proxy.generate_image("unsupported", object(), BackgroundTasks())
            decompose = await proxy.generate_image(
                "seedream",
                self.json_request({"model": "seedream-5-layer-decompose"}),
                BackgroundTasks(),
            )
        self.assertIs(unsupported, expected)
        self.assertIs(decompose, expected)
        self.assertEqual(forward.await_count, 2)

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


class ConsoleStateTests(TestCase):
    @staticmethod
    def console() -> desktop_runtime.ConsoleSession:
        console = desktop_runtime.ConsoleSession()
        console.logs = []
        console.log_event = console.logs.append
        console.health_state = desktop_runtime.HealthState(online=True, health={"tasks": 0})
        console.desktop_ready = False
        console.auto_start_pending = False
        return console

    @staticmethod
    def apply_refresh(console: desktop_runtime.ConsoleSession, **payload) -> None:
        sequence = console.refresh_sequence
        console.pending_refresh = sequence
        event = desktop_runtime.WorkerEvent(
            "refresh", sequence, console.action_sequence, payload
        )
        console._handle_refresh(event)

    def test_health_single_blip_and_recovery(self) -> None:
        initial = desktop_runtime.HealthState(online=True, health={"tasks": 3})
        first = desktop_runtime._reduce_health_state(initial, error="temporary")
        self.assertTrue(first.online)
        self.assertEqual(first.failures, 1)
        self.assertEqual(first.health, {"tasks": 3})

        second = desktop_runtime._reduce_health_state(first, error="still failing")
        self.assertFalse(second.online)
        self.assertEqual(second.failures, 2)
        recovered = desktop_runtime._reduce_health_state(second, health={"tasks": 4})
        self.assertTrue(recovered.online)
        self.assertEqual(recovered.failures, 0)
        self.assertEqual(recovered.health, {"tasks": 4})

    def test_duplicate_actions_and_stale_action_results(self) -> None:
        console = self.console()
        begin_action = desktop_runtime.ConsoleSession._begin_action
        self.assertEqual(begin_action(console, "start_proxy"), 1)
        self.assertIsNone(begin_action(console, "stop_proxy"))
        self.assertEqual(console.action_sequence, 1)

        console.action_sequence = 2
        console.busy_action = "start_proxy"
        console.generation = 2
        stale = desktop_runtime.WorkerEvent(
            "action",
            1,
            1,
            {"action": "start_proxy", "messages": ["stale"], "process": None},
        )
        desktop_runtime.ConsoleSession._handle_action(console, stale)
        self.assertEqual(console.busy_action, "start_proxy")
        self.assertEqual(console.logs, [])

        current = desktop_runtime.WorkerEvent(
            "action",
            2,
            2,
            {
                "action": "start_proxy",
                "messages": ["current"],
                "process": {"generation": 2, "pid": 123},
                "health": None,
            },
        )
        desktop_runtime.ConsoleSession._handle_action(console, current)
        self.assertIsNone(console.busy_action)
        self.assertEqual(console.owned_process, {"generation": 2, "pid": 123})
        self.assertEqual(console.logs, ["current"])

    def test_start_design_action_and_busy_gate(self) -> None:
        console = self.console()
        desktop_runtime.ConsoleSession.start_design(console)
        self.assertEqual(console.commands.get_nowait(), ("start_design", 1, 1, {}))
        self.assertEqual(console.busy_action, "start_design")

        desktop_runtime.ConsoleSession.start_design(console)
        self.assertTrue(console.commands.empty())

    def test_failed_task_probe_keeps_last_rows_and_recovery_clears_notice(self) -> None:
        console = self.console()
        rows = [("old", "video", "h3", "运行中", "保留", "running")]
        console.task_rows = rows
        console.last_task_snapshot = list(rows)
        console._render_tasks = MagicMock()

        self.apply_refresh(
            console,
            health={"status": "ok"},
            tasks=None,
            design_processes={},
            design_record={},
            probe_errors={"tasks": "tasks unavailable"},
        )

        self.assertEqual(console.task_rows, rows)
        self.assertEqual(console.last_task_snapshot, rows)
        self.assertEqual(console.tasks_error, "tasks unavailable")
        console._render_tasks.assert_not_called()

        self.apply_refresh(
            console,
            health={"status": "ok"},
            tasks=[],
            design_processes={},
            design_record={},
            probe_errors={},
        )
        self.assertIsNone(console.tasks_error)
        console._render_tasks.assert_called_once_with([])

    def test_design_probe_failures_show_unknown_and_block_unsafe_start(self) -> None:
        console = self.console()
        console._message = MagicMock()

        self.apply_refresh(
            console,
            health={"status": "ok"},
            design_processes=None,
            design_record=None,
            probe_errors={
                "design_processes": "process unavailable",
                "design_record": "record unavailable",
            },
        )

        self.assertEqual(console.design_process_error, "process unavailable")
        self.assertEqual(console.design_status_text, "○ 状态未知")
        self.assertIn("暂停启动", console.design_detail_text)
        console.start_design()
        console._message.assert_called_once()
        self.assertTrue(console.commands.empty())

        self.apply_refresh(
            console,
            health={"status": "ok"},
            design_processes={42: 123456},
            design_record=None,
            probe_errors={"design_record": "record unavailable"},
        )

        self.assertIsNone(console.design_process_error)
        self.assertEqual(console.design_record_error, "record unavailable")
        self.assertEqual(console.design_status_text, "● 运行中 · 来源未知")
        self.assertIn("启动记录读取失败", console.design_detail_text)

    def test_windows_design_launch_uses_python_gateway(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        installation = object()
        with (
            patch.object(desktop_runtime.sys, "platform", "win32"),
            patch.object(windows_gateway, "find_installation", return_value=installation),
            patch.object(windows_gateway, "launch", return_value=2468) as launch,
            patch.object(desktop_runtime.subprocess, "run") as run,
        ):
            worker._start_design(1, 1)
        launch.assert_called_once_with(installation, launch_source="console")
        run.assert_not_called()
        event = worker.events.get_nowait()
        self.assertTrue(event.payload["ok"])
        self.assertIn("2468", event.payload["messages"][0])

    def test_design_status_distinguishes_console_and_external_sources(self) -> None:
        console = self.console()
        console.last_design_status = None
        record = {
            "pid": 42,
            "started_at": "2026-01-01T00:00:00Z",
            "process_start_token": "process-token",
            "proxy_url": desktop_runtime.PROXY_URL,
            "platform": "darwin",
            "launch_source": "console",
        }
        refresh = desktop_runtime.ConsoleSession._refresh_design_status
        refresh(console, {})
        self.assertEqual("○ 未运行", console.design_status_text)
        self.assertEqual("本地健康监测", console.design_detail_text)

        console.design_processes = {42: "process-token"}
        for online, expected_detail in (
            (True, "代理连接正常"),
            (False, "代理离线"),
            (None, "代理状态检查中"),
        ):
            with self.subTest(online=online):
                console.health_state = desktop_runtime.HealthState(online=online)
                refresh(console, record)
                self.assertIn("控制台接管", console.design_status_text)
                self.assertEqual(expected_detail, console.design_detail_text)

        console.health_state = desktop_runtime.HealthState(online=True)
        for source in ("command_line", None):
            with self.subTest(source=source):
                external = dict(record)
                if source is None:
                    external.pop("launch_source")
                else:
                    external["launch_source"] = source
                refresh(console, external)
                status = console.design_status_text
                if source == "command_line":
                    self.assertIn("外部启动（命令行）", status)
                else:
                    self.assertIn("来源未确认", status)
                self.assertIn(
                    "请完全退出 MiniMax Design 后再通过控制台启动",
                    console.design_detail_text,
                )
                self.assertNotIn("请通过控制台重新启动", status)

        for unmatched in ({}, dict(record, pid=43)):
            refresh(console, unmatched)
            self.assertIn("来源未确认", console.design_status_text)
            self.assertIn(
                "请完全退出 MiniMax Design 后再通过控制台启动",
                console.design_detail_text,
            )

    def test_out_of_order_refresh_and_old_exit_do_not_replace_new_process(self) -> None:
        console = self.console()
        console.action_sequence = 2
        console.generation = 2
        console.refresh_sequence = 2
        console.pending_refresh = 2
        console.owned_process = {"generation": 2, "pid": 222}

        stale = desktop_runtime.WorkerEvent("refresh", 1, 2, {"process_exit": {"generation": 2}})
        desktop_runtime.ConsoleSession._handle_refresh(console, stale)
        self.assertEqual(console.pending_refresh, 2)
        self.assertEqual(console.owned_process, {"generation": 2, "pid": 222})
        self.assertEqual(console.logs, [])

        old_exit = desktop_runtime.WorkerEvent(
            "refresh",
            2,
            2,
            {
                "health": {"tasks": 0},
                "process": {"generation": 2, "pid": 222},
                "process_exit": {
                    "generation": 1,
                    "pid": 111,
                    "returncode": -1,
                    "intentional_stop": False,
                },
                "design_processes": {},
                "design_record": {},
                "logs": "",
                "log_errors": [],
            },
        )
        desktop_runtime.ConsoleSession._handle_refresh(console, old_exit)
        self.assertIsNone(console.pending_refresh)
        self.assertEqual(console.owned_process, {"generation": 2, "pid": 222})
        self.assertFalse(any("意外退出" in message for message in console.logs))

        console.refresh_sequence = 3
        console.pending_refresh = 3
        current_exit = desktop_runtime.WorkerEvent(
            "refresh",
            3,
            2,
            {
                "health": {"tasks": 0},
                "process": None,
                "process_exit": {
                    "generation": 2,
                    "pid": 222,
                    "returncode": -1,
                    "intentional_stop": False,
                },
                "design_processes": {},
                "design_record": {},
                "logs": "",
                "log_errors": [],
            },
        )
        desktop_runtime.ConsoleSession._handle_refresh(console, current_exit)
        self.assertIsNone(console.owned_process)
        self.assertTrue(any("意外退出" in message for message in console.logs))

    def test_design_record_rejects_pid_reuse_and_missing_start_time(self) -> None:
        record = {
            "pid": 42,
            "started_at": "1970-01-01T00:00:00.1234567Z",
            "proxy_url": desktop_runtime.PROXY_URL,
        }
        started = desktop_runtime.WINDOWS_EPOCH_OFFSET_100NS + 1_234_567
        self.assertTrue(desktop_runtime._design_record_matches(record, {42: started}))
        self.assertTrue(
            desktop_runtime._design_record_matches(record, {42: record["started_at"]})
        )
        self.assertFalse(desktop_runtime._design_record_matches(record, {42: started + 1}))
        self.assertFalse(desktop_runtime._design_record_matches(record, {43: started}))
        without_start = dict(record)
        without_start.pop("started_at")
        self.assertFalse(desktop_runtime._design_record_matches(without_start, {42: started}))

    def test_project_log_paths_and_client_directory_creation(self) -> None:
        self.assertEqual(desktop_runtime.LOG_DIR, desktop_runtime.ROOT / "logs")
        for path in (desktop_runtime.STDOUT_LOG, desktop_runtime.STDERR_LOG, desktop_runtime.CLIENT_LOG):
            self.assertEqual(path.parent, desktop_runtime.LOG_DIR)
        self.assertEqual(desktop_runtime.DESIGN_LAUNCH_RECORD.parent, Path(tempfile.gettempdir()))

        with tempfile.TemporaryDirectory(prefix="h3-console-project-log-test-") as temp:
            log = Path(temp) / "project" / "logs" / "client.log"
            console = self.console()
            with (
                patch.object(desktop_runtime, "CLIENT_LOG", log),
                patch.object(desktop_runtime, "CLIENT_LOG_BACKUP", Path(f"{log}.1")),
            ):
                desktop_runtime.ConsoleSession.log_event(console, "项目日志")
            self.assertTrue(log.parent.is_dir())
            self.assertIn("项目日志", log.read_text(encoding="utf-8"))

    def test_client_log_rotation_uses_utf8_size_and_replaces_backup(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-console-client-log-test-") as temp:
            root = Path(temp)
            log = root / "client.log"
            backup = root / "client.log.1"
            initial = ("旧" * 19 + "\n").encode("utf-8")
            log.write_bytes(initial)
            backup.write_bytes(b"stale backup")
            console = self.console()
            with (
                patch.object(desktop_runtime, "CLIENT_LOG", log),
                patch.object(desktop_runtime, "CLIENT_LOG_BACKUP", backup),
                patch.object(desktop_runtime, "CLIENT_LOG_MAX_BYTES", 64),
            ):
                desktop_runtime.ConsoleSession.log_event(console, "中文")
                self.assertEqual(backup.read_bytes(), initial)
                self.assertIn("中文", log.read_text(encoding="utf-8"))
                self.assertNotIn("旧", log.read_text(encoding="utf-8"))

                desktop_runtime.ConsoleSession.log_event(console, "next")
                content = log.read_text(encoding="utf-8")
                self.assertIn("中文", content)
                self.assertIn("next", content)
                self.assertEqual(backup.read_bytes(), initial)
                self.assertLessEqual(log.stat().st_size, 64)

    def test_event_drain_processes_100_per_round_in_fifo_order(self) -> None:
        console = self.console()
        console.events = queue.Queue()
        for sequence in range(101):
            kind = "refresh" if sequence % 2 == 0 else "action"
            console.events.put(desktop_runtime.WorkerEvent(kind, sequence, 0, {}))
        handled: list[tuple[str, int]] = []
        console._handle_refresh = lambda event: handled.append((event.kind, event.sequence))
        console._handle_action = lambda event: handled.append((event.kind, event.sequence))
        self.assertEqual(console.drain_events(), 100)
        self.assertEqual(console.events.qsize(), 1)
        self.assertEqual(
            handled,
            [
                ("refresh" if sequence % 2 == 0 else "action", sequence)
                for sequence in range(100)
            ],
        )

        self.assertEqual(console.drain_events(), 1)
        self.assertEqual(handled[-1], ("refresh", 100))
        self.assertTrue(console.events.empty())

    def test_log_truncation_resets_offset_without_replaying_old_content(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-console-log-test-") as temp:
            root = Path(temp)
            stdout = root / "stdout.log"
            stderr = root / "stderr.log"
            worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
            worker.offsets = {stdout: 0, stderr: 0}
            worker.tracebacks = {stdout: False, stderr: False}
            with (
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(desktop_runtime, "STDERR_LOG", stderr),
            ):
                stdout.write_text("Started server process 123\n", encoding="utf-8")
                first, errors = worker._read_proxy_logs()
                self.assertIn("Started server process 123", first)
                self.assertEqual(errors, [])

                stdout.write_text("ERROR: new\n", encoding="utf-8")
                second, errors = worker._read_proxy_logs()
                self.assertIn("ERROR: new", second)
                self.assertNotIn("Started server process", second)
                self.assertEqual(errors, [])
                self.assertEqual(worker.offsets[stdout], stdout.stat().st_size)

    def test_log_read_waits_for_complete_utf8_line(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-console-log-test-") as temp:
            root = Path(temp)
            stdout = root / "stdout.log"
            stderr = root / "stderr.log"
            worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
            worker.offsets = {stdout: 0, stderr: 0}
            worker.tracebacks = {stdout: False, stderr: False}
            with (
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(desktop_runtime, "STDERR_LOG", stderr),
            ):
                message = "WARNING 发现输出目录中 33 个未被 SQLite 索引的文件\n"
                encoded = message.encode("utf-8")
                split_at = encoded.index("发".encode("utf-8")) + 1
                stdout.write_bytes(encoded[:split_at])
                first, errors = worker._read_proxy_logs()
                self.assertEqual(first, "")
                self.assertEqual(errors, [])
                self.assertEqual(worker.offsets[stdout], 0)

                with stdout.open("ab") as stream:
                    stream.write(encoded[split_at:])
                second, errors = worker._read_proxy_logs()
                self.assertIn(message.strip(), second)
                self.assertNotIn("�", second)
                self.assertEqual(errors, [])
                self.assertEqual(worker.offsets[stdout], stdout.stat().st_size)

    def test_music_proxy_log_filtering(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        path = Path("stdout.log")
        worker.tracebacks = {path: False}
        submit = (
            'INFO:     127.0.0.1:50268 - '
            '"POST /api/v2/audio/music/minimax HTTP/1.1" 200 OK'
        )
        poll = (
            'INFO:     127.0.0.1:50272 - '
            '"GET /api/v2/audio/music/minimax/tasks/task-1 HTTP/1.1" 200 OK'
        )
        download = (
            'INFO:     127.0.0.1:50274 - '
            '"GET /__proxy/files/file-1 HTTP/1.1" 200 OK'
        )
        self.assertEqual(
            worker._format_proxy_log(path, "运行", submit),
            "[接收] INFO: 客户端 127.0.0.1:50268 → 代理 127.0.0.1:8787 | "
            '"POST /api/v2/audio/music/minimax HTTP/1.1" 200 OK\n',
        )
        self.assertIsNone(worker._format_proxy_log(path, "运行", poll))
        self.assertEqual(
            worker._format_proxy_log(path, "运行", download),
            "[下载] INFO: 客户端 127.0.0.1:50274 → 代理 127.0.0.1:8787 | "
            '"GET /__proxy/files/file-1 HTTP/1.1" 200 OK\n',
        )

    def test_proxy_log_distinguishes_outbound_and_result_downloads(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        path = Path("stderr.log")
        worker.tracebacks = {path: False}
        prompt = (
            "2026-12-02 23:29:18,171 INFO HTTP Request: "
            'POST http://10.203.3.52:8000/prompt "HTTP/1.1 200 OK"'
        )
        history = (
            "2026-12-02 23:29:19,171 INFO HTTP Request: "
            'GET http://10.203.3.52:8000/history/task-1 "HTTP/1.1 200 OK"'
        )
        output = (
            "2026-12-02 23:29:20,171 INFO HTTP Request: "
            'GET http://10.203.3.52:8000/view?filename=result.png "HTTP/1.1 200 OK"'
        )
        cloud = (
            "2026-12-02 23:29:21,171 INFO HTTP Request: "
            'POST https://design.minimax.cn/api/v2/image/enhance/generate "HTTP/1.1 200 OK"'
        )
        cloud_poll = (
            "2026-12-02 23:29:22,171 INFO HTTP Request: "
            'GET https://design.minimax.cn/api/v1/config "HTTP/1.1 200 OK"'
        )
        self.assertEqual(
            worker._format_proxy_log(path, "运行", prompt),
            "[出站] " + prompt + "\n",
        )
        self.assertIsNone(worker._format_proxy_log(path, "运行", history))
        self.assertEqual(
            worker._format_proxy_log(path, "运行", output),
            "[取回] " + output + "\n",
        )
        self.assertEqual(
            worker._format_proxy_log(path, "运行", cloud),
            "[出站] " + cloud + "\n",
        )
        self.assertIsNone(worker._format_proxy_log(path, "运行", cloud_poll))

    def test_metric_counts_normalizes_missing_and_invalid_values(self) -> None:
        self.assertIsNone(desktop_runtime.metric_counts(None))
        self.assertIsNone(desktop_runtime.metric_counts([]))
        counts = desktop_runtime.metric_counts(
            {"accepted": 3, "rejected": "2", "failed": None, "completed": "bad"}
        )
        assert counts is not None
        self.assertEqual(counts["accepted"], 3)
        self.assertEqual(counts["rejected"], 2)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(counts["completed"], 0)
        self.assertEqual(counts["instance_switches"], 0)
        self.assertEqual(counts["request_rejected"], 0)

    def test_show_health_includes_metrics_and_instance_load(self) -> None:
        logs: list[str] = []
        console = self.console()
        console.last_status = "运行中"
        console.last_tasks = 5
        console.last_metrics = (1, 0, 0, 0, 1, 0, 0)
        console.log_event = logs.append
        health = {
            "tasks": 6,
            "active_tasks": 1,
            "comfyui": ["http://h:8000", "http://h:8001"],
            "instances": {"http://h:8000": 1, "http://h:8001": 0},
            "metrics": {
                "accepted": 2,
                "reused": 0,
                "rejected": 0,
                "request_rejected": 0,
                "completed": 2,
                "failed": 0,
                "instance_switches": 1,
            },
            "preflight": {},
        }
        desktop_runtime.ConsoleSession._show_health(
            console, health, desktop_runtime.HealthState(online=True)
        )
        self.assertIn("任务 6", console.status_text)
        self.assertNotIn(desktop_runtime.PROXY_URL, console.status_text)
        self.assertIn("负载 1/0", console.detail_text)
        self.assertIn("预检 通过 0 · 检查中 0 · 失败 0", console.detail_secondary_text)
        self.assertIn("完成 2", console.detail_secondary_text)
        self.assertIn("失败 0", console.detail_secondary_text)
        self.assertIn("拒绝 0", console.detail_secondary_text)
        self.assertTrue(any("指标：接收 2" in line for line in logs))
        self.assertEqual(console.last_metrics, (2, 0, 0, 0, 2, 0, 1))

    def test_task_row_and_render_dedupes_unchanged(self) -> None:
        row = desktop_runtime.task_row(
            {
                "status": "failed",
                "kind": "video",
                "provider": "minimax_v3",
                "updated_at": 1700000000,
                "prompt": "原始提示",
                "error": "第一行\n第二行",
            }
        )
        self.assertEqual(row[1], "video")
        self.assertEqual(row[3], "失败")
        self.assertEqual(row[4], "第一行 第二行")
        self.assertEqual(row[5], "failed")

        rendered = []
        console = self.console()
        console.listener = SimpleNamespace(tasks_changed=rendered.append)
        tasks = [
            {
                "status": "success",
                "kind": "image",
                "provider": "minimax",
                "updated_at": 1700000000,
                "error": None,
                "prompt": "一只戴红围巾的猫",
            }
        ]
        console._render_tasks(tasks)
        console._render_tasks(tasks)
        self.assertEqual(len(rendered), 1)
        self.assertEqual(rendered[0][0][4], "一只戴红围巾的猫")
        self.assertEqual(rendered[0][0][5], "success")

        console._render_tasks([dict(tasks[0], prompt="更新提示")])
        self.assertEqual(len(rendered), 2)
        self.assertEqual(rendered[1][0][4], "更新提示")
        self.assertEqual(desktop_runtime.task_row({"status": "success"})[4], "")

    def test_settings_completion_starts_first_run_and_requests_safe_restart(self) -> None:
        settings = desktop_runtime.DesktopSettings(
            ("http://127.0.0.1:8188",), "generated_files", True
        )
        console = self.console()
        console.first_run = True
        console.desktop_ready = False
        console.settings = None
        console.log_event = MagicMock()
        console.enqueue_refresh = MagicMock()
        console.settings_finished(settings, True)
        self.assertFalse(console.first_run)
        self.assertTrue(console.desktop_ready)
        self.assertTrue(console.auto_start_pending)
        self.assertEqual(console.settings, settings)

        console = self.console()
        console.first_run = False
        console.desktop_ready = True
        console.settings = None
        console.restart_after_stop = False
        console.stop_proxy = MagicMock()
        console.log_event = MagicMock()
        console.enqueue_refresh = MagicMock()
        console.settings_finished(settings, False)
        self.assertTrue(console.restart_pending)
        console.stop_proxy.assert_not_called()
        console.respond_restart(True)
        self.assertTrue(console.restart_after_stop)
        console.stop_proxy.assert_called_once_with()

    def test_cancelled_first_run_allows_later_settings_without_auto_start(self) -> None:
        console = self.console()
        console.first_run = True
        console.desktop_ready = False
        console.auto_start_pending = True
        console.log_event = MagicMock()
        console.settings_finished(None, True)
        self.assertFalse(console.first_run)
        self.assertTrue(console.desktop_ready)
        self.assertFalse(console.auto_start_pending)

    def test_non_first_invalid_settings_recovery_restores_auto_start(self) -> None:
        console = self.console()
        console.first_run = False
        console.desktop_ready = False
        console.settings_error = "用户配置无法解析"
        console.log_event = MagicMock()
        console.open_settings = MagicMock()

        console.desktop_startup()
        console.open_settings.assert_called_once_with(False)

        console.settings_finished(None, False)
        self.assertFalse(console.desktop_ready)
        self.assertFalse(console.auto_start_pending)
        self.assertEqual(console.settings_error, "用户配置无法解析")

        settings = desktop_runtime.DesktopSettings(
            ("http://127.0.0.1:8188",), "generated_files", True
        )
        console.settings_finished(settings, False)
        self.assertTrue(console.desktop_ready)
        self.assertTrue(console.auto_start_pending)
        self.assertIsNone(console.settings_error)

        console.start_proxy = MagicMock()
        self.apply_refresh(console, health={"status": "ok"})
        console.start_proxy.assert_called_once_with()
        self.assertFalse(console.auto_start_pending)

    def test_failed_stop_never_restarts_or_closes(self) -> None:
        for flag in ("restart_after_stop", "close_after_stop"):
            with self.subTest(flag=flag):
                console = self.console()
                console.closed = False
                console.action_sequence = 1
                console.busy_action = "stop_proxy"
                console.restart_after_stop = flag == "restart_after_stop"
                console.close_after_stop = flag == "close_after_stop"
                console.start_proxy = MagicMock()
                console._finish_close = MagicMock()
                console.log_event = MagicMock()
                console.enqueue_refresh = MagicMock()
                event = desktop_runtime.WorkerEvent(
                    "action",
                    1,
                    1,
                    {"action": "stop_proxy", "ok": False, "process": None, "messages": []},
                )
                desktop_runtime.ConsoleSession._handle_action(console, event)
                console.start_proxy.assert_not_called()
                console._finish_close.assert_not_called()
                self.assertFalse(console.restart_after_stop)
                self.assertFalse(console.close_after_stop)

    def test_successful_stop_honors_restart_and_close_requests(self) -> None:
        for flag in ("restart_after_stop", "close_after_stop"):
            with self.subTest(flag=flag):
                console = self.console()
                console.closed = False
                console.action_sequence = 1
                console.busy_action = "stop_proxy"
                console.restart_after_stop = flag == "restart_after_stop"
                console.close_after_stop = flag == "close_after_stop"
                console.start_proxy = MagicMock()
                console._finish_close = MagicMock()
                console.log_event = MagicMock()
                console.enqueue_refresh = MagicMock()
                event = desktop_runtime.WorkerEvent(
                    "action",
                    1,
                    1,
                    {"action": "stop_proxy", "ok": True, "process": None, "messages": []},
                )
                desktop_runtime.ConsoleSession._handle_action(console, event)
                if flag == "restart_after_stop":
                    console.start_proxy.assert_called_once_with()
                    console._finish_close.assert_not_called()
                else:
                    console.start_proxy.assert_not_called()
                    console._finish_close.assert_called_once_with(preserve_proxy=False)

    def test_refresh_auto_starts_once_and_single_instance_focuses(self) -> None:
        console = self.console()
        console.closed = False
        console.pending_refresh = 1
        console.refresh_sequence = 1
        console.action_sequence = 1
        console.busy_action = None
        console.desktop_ready = True
        console.auto_start_pending = True
        console.health_state = desktop_runtime.HealthState()
        console.start_proxy = MagicMock()
        console._refresh_design_status = MagicMock()
        console._render_tasks = MagicMock()
        console.log_event = MagicMock()
        event = desktop_runtime.WorkerEvent(
            "refresh",
            1,
            1,
            {
                "health": None,
                "error": "offline",
                "process": None,
                "process_exit": None,
                "design_processes": {},
                "design_record": {},
                "logs": "",
                "log_errors": [],
            },
        )
        desktop_runtime.ConsoleSession._handle_refresh(console, event)
        console.start_proxy.assert_called_once_with()
        self.assertFalse(console.auto_start_pending)

        listener = SimpleNamespace(activation_requested=MagicMock())
        console.listener = listener
        console.single_instance = SimpleNamespace(poll_activation=lambda: True)
        console.poll_single_instance()
        listener.activation_requested.assert_called_once_with()

    def test_close_choice_preserves_or_stops_proxy(self) -> None:
        for choice in ("stop", "preserve", "cancel"):
            with self.subTest(choice=choice):
                console = self.console()
                console.closed = False
                console.busy_action = None
                console.close_after_stop = False
                console.stop_proxy = MagicMock()
                console._finish_close = MagicMock()
                console.request_close()
                console.respond_close(choice)
                if choice == "stop":
                    self.assertTrue(console.close_after_stop)
                    console.stop_proxy.assert_called_once_with()
                    console._finish_close.assert_not_called()
                elif choice == "preserve":
                    self.assertFalse(console.close_after_stop)
                    console.stop_proxy.assert_not_called()
                    console._finish_close.assert_called_once_with()
                else:
                    console.stop_proxy.assert_not_called()
                    console._finish_close.assert_not_called()

    def test_diagnostic_export_uses_health_dict_and_redacts_sensitive_data(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        with tempfile.TemporaryDirectory(prefix="h3-diagnostic-export-") as temp:
            root = Path(temp)
            stdout = root / "stdout.log"
            stderr = root / "stderr.log"
            client = root / "client.log"
            stdout.write_text(
                "Authorization: Bearer secret-token\n"
                "https://user:pass@example.com/path?key=secret\n",
                encoding="utf-8",
            )
            stderr.write_text("stderr", encoding="utf-8")
            client.write_text("client", encoding="utf-8")
            health = {
                "status": "ok",
                "project_id": desktop_runtime.PROJECT_ID,
                "recent_tasks": [
                    {
                        "kind": "image",
                        "status": "failed",
                        "created_at": 1,
                        "updated_at": 2,
                        "error": "sensitive task error",
                    }
                ],
            }
            with (
                patch.object(desktop_runtime, "LOG_DIR", root),
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(desktop_runtime, "STDERR_LOG", stderr),
                patch.object(desktop_runtime, "CLIENT_LOG", client),
                patch.object(desktop_runtime, "_health", return_value=health),
            ):
                worker._export_diagnostics(1, 1)
            event = worker.events.get_nowait()
            self.assertTrue(event.payload["ok"])
            report_path = next(root.glob("diagnostic-*.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(
                report["health"]["recent_tasks"],
                [{"kind": "image", "status": "failed", "created_at": 1, "updated_at": 2}],
            )
            rendered = json.dumps(report, ensure_ascii=False)
            self.assertNotIn("sensitive task error", rendered)
            self.assertNotIn("secret-token", rendered)
            self.assertNotIn("user:pass", rendered)
            self.assertNotIn("key=secret", rendered)

    def test_diagnostic_export_redacts_structured_health_and_all_keys(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        with tempfile.TemporaryDirectory(prefix="h3-diagnostic-structured-") as temp:
            root = Path(temp)
            stdout = root / "stdout.log"
            stderr = root / "stderr.log"
            client = root / "client.log"
            stdout.write_text(
                "GET http://192.168.1.50:8188/history?token=log-token\n"
                "WARNING http://192.168.1.50:9：请求 ComfyUI 失败\n"
                r"C:\\Users\\alice\\AppData\\Local\\MiniMax Design\log.json"
                "\n/Users/alice/Library/Logs/client.log\n",
                encoding="utf-8",
            )
            stderr.write_text("stderr", encoding="utf-8")
            client.write_text("client", encoding="utf-8")
            health = {
                "status": "ok",
                "comfyui": ["http://192.168.1.50:8188"],
                "cloud": "https://api.minimax.test/v1?key=cloud-key",
                "instances": {"http://192.168.1.50:8188": 1},
                "preflight": {
                    "http://192.168.1.50:8188": {
                        "status": "passed",
                        "error": "http://192.168.1.50:8188 连接成功",
                    }
                },
                "access_token": "health-token",
                "recent_tasks": [
                    {
                        "kind": "image",
                        "status": "failed",
                        "created_at": 1,
                        "updated_at": 2,
                        "error": "task detail",
                    }
                ],
            }
            with (
                patch.object(desktop_runtime, "LOG_DIR", root),
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(desktop_runtime, "STDERR_LOG", stderr),
                patch.object(desktop_runtime, "CLIENT_LOG", client),
                patch.object(desktop_runtime, "_health", return_value=health),
            ):
                worker._export_diagnostics(1, 1)
            event = worker.events.get_nowait()
            self.assertTrue(event.payload["ok"])
            report_path = next(root.glob("diagnostic-*.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))

            def walk(value):
                if isinstance(value, dict):
                    for key, item in value.items():
                        yield str(key)
                        yield from walk(item)
                elif isinstance(value, list):
                    for item in value:
                        yield from walk(item)
                else:
                    yield str(value)

            joined = "\n".join(walk(report))
            for secret in (
                "alice",
                "192.168.1.50",
                "health-token",
                "log-token",
                "cloud-key",
                "task detail",
            ):
                self.assertNotIn(secret, joined)
            self.assertIn("api.minimax.test", report["health"]["cloud"])
            self.assertEqual(report["health"]["access_token"], "<redacted>")
            self.assertEqual(len(report["health"]["instances"]), 1)
            self.assertEqual(len(report["health"]["preflight"]), 1)
            self.assertEqual(
                list(report["health"]["instances"]),
                list(report["health"]["preflight"]),
            )

    def test_diagnostic_export_failure_returns_action_result(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        with (
            patch.object(desktop_runtime, "_health", return_value={}),
            patch.object(
                desktop_runtime,
                "redact_diagnostic_value",
                side_effect=RuntimeError("redaction boom"),
            ),
        ):
            worker._export_diagnostics(1, 1)
        event = worker.events.get_nowait()
        self.assertEqual(event.kind, "action")
        self.assertFalse(event.payload["ok"])
        self.assertIsNone(event.payload["process"])
        self.assertIn("导出诊断失败：redaction boom", event.payload["messages"][0])

    def test_clear_artifacts_deletes_only_program_files(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        with tempfile.TemporaryDirectory(prefix="h3-clear-artifacts-") as temp:
            root = Path(temp)
            logs = root / "logs"
            output = root / "output"
            nested = output / "nested"
            backup = root / "gateway-backup"
            nested.mkdir(parents=True)
            backup.mkdir()
            stdout = logs / "stdout.log"
            stderr = logs / "stderr.log"
            client = logs / "client.log"
            client_backup = logs / "client.log.1"
            diagnostic = logs / "diagnostic-20261203-010101.json"
            state_db = root / "proxy_state.sqlite3"
            generated = output / "comfy_file_abc.mp4"
            partial = output / ".abc.part"
            deleted = [
                stdout,
                stderr,
                client,
                client_backup,
                diagnostic,
                state_db,
                Path(f"{state_db}-wal"),
                Path(f"{state_db}-shm"),
                generated,
                partial,
            ]
            for path in deleted:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("delete", encoding="utf-8")
            preserved = [
                logs / "other.log",
                root / "config.yaml",
                root / "config.user.yaml",
                backup / "main.js",
                output / "personal.mp4",
                nested / "comfy_file_nested.mp4",
            ]
            for path in preserved:
                path.write_text("keep", encoding="utf-8")
            (output / "comfy_file_directory").mkdir()
            manager = SimpleNamespace(
                storage_path=lambda key, default: {
                    "output_dir": output,
                    "state_db": state_db,
                }[key]
            )
            worker.offsets = {stdout: 123, stderr: 456}
            worker.tracebacks = {stdout: True, stderr: True}
            with (
                patch.object(desktop_runtime, "LOG_DIR", logs),
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(desktop_runtime, "STDERR_LOG", stderr),
                patch.object(desktop_runtime, "CLIENT_LOG", client),
                patch.object(desktop_runtime, "CLIENT_LOG_BACKUP", client_backup),
                patch.object(desktop_runtime, "WorkflowManager", return_value=manager),
                patch.object(desktop_runtime, "_proxy_process_identity", return_value=None),
            ):
                worker._clear_artifacts(1, 1)

            event = worker.events.get_nowait()
            self.assertTrue(event.payload["ok"], event.payload["messages"])
            for path in deleted:
                self.assertFalse(path.exists(), path)
            for path in preserved:
                self.assertEqual(path.read_text(encoding="utf-8"), "keep", path)
            self.assertTrue((output / "comfy_file_directory").is_dir())
            self.assertEqual(worker.offsets, {stdout: 0, stderr: 0})
            self.assertEqual(worker.tracebacks, {stdout: False, stderr: False})

    def test_clear_artifacts_preflight_never_deletes_while_proxy_is_listening(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        with tempfile.TemporaryDirectory(prefix="h3-clear-preflight-") as temp:
            stdout = Path(temp) / "stdout.log"
            stdout.write_text("keep", encoding="utf-8")
            with (
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(
                    desktop_runtime,
                    "_proxy_process_identity",
                    return_value=SimpleNamespace(pid=42),
                ),
                patch.object(desktop_runtime, "WorkflowManager") as manager_type,
            ):
                worker._clear_artifacts(1, 1)
            event = worker.events.get_nowait()
            self.assertFalse(event.payload["ok"])
            self.assertIn("未删除任何内容", event.payload["messages"][0])
            self.assertEqual(stdout.read_text(encoding="utf-8"), "keep")
            manager_type.assert_not_called()

    def test_clear_artifacts_collects_delete_errors_and_continues(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        with tempfile.TemporaryDirectory(prefix="h3-clear-partial-") as temp:
            root = Path(temp)
            stdout = root / "stdout.log"
            stderr = root / "stderr.missing.log"
            client = root / "client.log"
            client_backup = root / "client.missing.log.1"
            stdout.write_text("locked", encoding="utf-8")
            client.write_text("delete", encoding="utf-8")
            output = root / "output"
            state_db = root / "state.sqlite3"
            manager = SimpleNamespace(
                storage_path=lambda key, default: {
                    "output_dir": output,
                    "state_db": state_db,
                }[key]
            )
            original_unlink = Path.unlink

            def unlink(path: Path) -> None:
                if path == stdout:
                    raise PermissionError("occupied")
                original_unlink(path)

            with (
                patch.object(desktop_runtime, "LOG_DIR", root),
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(desktop_runtime, "STDERR_LOG", stderr),
                patch.object(desktop_runtime, "CLIENT_LOG", client),
                patch.object(desktop_runtime, "CLIENT_LOG_BACKUP", client_backup),
                patch.object(desktop_runtime, "WorkflowManager", return_value=manager),
                patch.object(desktop_runtime, "_proxy_process_identity", return_value=None),
                patch.object(Path, "unlink", new=unlink),
            ):
                worker._clear_artifacts(1, 1)
            event = worker.events.get_nowait()
            self.assertFalse(event.payload["ok"])
            self.assertTrue(stdout.exists())
            self.assertFalse(client.exists())
            self.assertIn("1 项删除失败", event.payload["messages"][0])
            self.assertIn("occupied", event.payload["messages"][1])

    def test_clear_artifacts_keeps_retry_record_after_database_deletion(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        with tempfile.TemporaryDirectory(prefix="h3-clear-retry-") as temp:
            root = Path(temp)
            logs = root / "logs"
            output = root / "output"
            output.mkdir(parents=True)
            state_db = root / "state.sqlite3"
            state_db.write_text("not-a-database", encoding="utf-8")
            locked = output / "comfy_file_locked.mp4"
            removed = output / "comfy_file_removed.mp4"
            locked.write_bytes(b"locked")
            removed.write_bytes(b"removed")
            manager = SimpleNamespace(
                storage_path=lambda key, default: {
                    "output_dir": output,
                    "state_db": state_db,
                }[key]
            )
            original_unlink = Path.unlink

            def unlink(path: Path) -> None:
                if path == locked:
                    raise PermissionError(errno.EACCES, "occupied")
                original_unlink(path)

            with (
                patch.object(desktop_runtime, "LOG_DIR", logs),
                patch.object(desktop_runtime, "STDOUT_LOG", logs / "stdout.log"),
                patch.object(desktop_runtime, "STDERR_LOG", logs / "stderr.log"),
                patch.object(desktop_runtime, "CLIENT_LOG", logs / "client.log"),
                patch.object(
                    desktop_runtime, "CLIENT_LOG_BACKUP", logs / "client.log.1"
                ),
                patch.object(desktop_runtime, "WorkflowManager", return_value=manager),
                patch.object(
                    desktop_runtime, "_proxy_process_identity", return_value=None
                ),
                patch.object(Path, "unlink", new=unlink),
            ):
                worker._clear_artifacts(1, 1)

            event = worker.events.get_nowait()
            self.assertFalse(event.payload["ok"])
            self.assertFalse(state_db.exists())
            self.assertFalse(removed.exists())
            self.assertTrue(locked.exists())
            self.assertEqual(load_clear_journal(state_db), [locked])
            self.assertIn("1 项删除失败", event.payload["messages"][0])

            resolved, failed = retry_clear_journal(state_db)
            self.assertEqual((resolved, failed), (1, 0))
            self.assertFalse(locked.exists())
            self.assertEqual(load_clear_journal(state_db), [])

    def test_clear_artifacts_rejects_active_tasks(self) -> None:
        console = self.console()
        console.health_state = desktop_runtime.HealthState(
            online=True, health={"active_tasks": 2}
        )
        console.clear_artifacts()
        self.assertTrue(console.clear_pending)
        console.respond_clear_artifacts(True)
        self.assertFalse(console.clear_pending)
        self.assertFalse(console.clear_after_stop)
        self.assertFalse(console.restart_after_clear)
        self.assertTrue(console.commands.empty())

    def test_clear_artifacts_stop_failure_never_queues_deletion(self) -> None:
        console = self.console()
        console.health_state = desktop_runtime.HealthState(
            online=True, health={"active_tasks": 0}
        )
        console.log_event = MagicMock()
        console._message = MagicMock()
        console._enqueue_refresh = MagicMock()
        console.start_proxy = MagicMock()
        console.clear_artifacts()
        console.respond_clear_artifacts(True)
        sequence, action_sequence, _ = console.commands.get_nowait()[1:]
        event = desktop_runtime.WorkerEvent(
            "action",
            sequence,
            action_sequence,
            {"action": "stop_proxy", "ok": False, "process": None, "messages": []},
        )
        desktop_runtime.ConsoleSession._handle_action(console, event)
        self.assertTrue(console.commands.empty())
        self.assertFalse(console.clear_after_stop)
        self.assertFalse(console.restart_after_clear)
        console.start_proxy.assert_not_called()
        console._message.assert_called_once_with(
            "已取消清除", "代理未安全停止，未删除任何内容。", "warning"
        )

    def test_clear_after_stop_restores_running_proxy_even_on_partial_failure(self) -> None:
        for clear_ok in (True, False):
            with self.subTest(clear_ok=clear_ok):
                console = self.console()
                console.health_state = desktop_runtime.HealthState(
                    online=True, health={"active_tasks": 0}
                )
                console.log_event = MagicMock()
                console._message = MagicMock()
                console._enqueue_refresh = MagicMock()
                console.start_proxy = MagicMock()
                console.listener = SimpleNamespace(
                    logs_cleared=MagicMock(), tasks_changed=MagicMock()
                )
                console.task_rows = [("old", "video", "h3", "已完成", "旧任务", "succeeded")]
                console.clear_artifacts()
                console.respond_clear_artifacts(True)
                sequence, action_sequence, _ = console.commands.get_nowait()[1:]
                desktop_runtime.ConsoleSession._handle_action(
                    console,
                    desktop_runtime.WorkerEvent(
                        "action",
                        sequence,
                        action_sequence,
                        {"action": "stop_proxy", "ok": True, "process": None, "messages": []},
                    ),
                )
                command = console.commands.get_nowait()
                self.assertEqual(command[0], "clear_artifacts")
                console.start_proxy.assert_not_called()
                desktop_runtime.ConsoleSession._handle_action(
                    console,
                    desktop_runtime.WorkerEvent(
                        "action",
                        command[1],
                        command[2],
                        {
                            "action": "clear_artifacts",
                            "ok": clear_ok,
                            "messages": ["clear result"],
                        },
                    ),
                )
                console.start_proxy.assert_called_once_with()
                self.assertFalse(console.restart_after_clear)
                if clear_ok:
                    self.assertEqual(console.task_rows, [])
                    console.listener.logs_cleared.assert_called_once_with()
                    console.listener.tasks_changed.assert_called_once_with([])
                else:
                    self.assertEqual(console.task_rows[0][0], "old")
                    console.listener.logs_cleared.assert_not_called()

    def test_clear_artifacts_keeps_originally_stopped_proxy_stopped(self) -> None:
        console = self.console()
        console.health_state = desktop_runtime.HealthState()
        console.log_event = MagicMock()
        console._message = MagicMock()
        console._enqueue_refresh = MagicMock()
        console.start_proxy = MagicMock()
        console.clear_artifacts()
        console.respond_clear_artifacts(True)
        command = console.commands.get_nowait()
        self.assertEqual(command[0], "clear_artifacts")
        desktop_runtime.ConsoleSession._handle_action(
            console,
            desktop_runtime.WorkerEvent(
                "action",
                command[1],
                command[2],
                {"action": "clear_artifacts", "ok": True, "messages": ["cleared"]},
            ),
        )
        console.start_proxy.assert_not_called()
        self.assertFalse(console.restart_after_clear)


class DesktopRuntimePathTests(TestCase):
    def test_source_runtime_preserves_project_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-source-runtime-") as temp:
            explicit = Path(temp) / "custom" / "config.yaml"
            with patch.dict(os.environ, {"H3_PROXY_CONFIG": str(explicit)}, clear=True):
                with patch.object(runtime_paths.sys, "frozen", False, create=True):
                    runtime = runtime_paths.runtime_configuration()
            self.assertFalse(runtime.paths.packaged)
            self.assertEqual(runtime_paths.SOURCE_ROOT, ROOT)
            self.assertEqual(runtime.paths.resource_dir, ROOT)
            self.assertEqual(runtime.paths.data_dir, ROOT)
            self.assertEqual(runtime.config_path, explicit.resolve())
            self.assertIsNone(runtime.user_config_path)
            self.assertEqual(runtime.storage_base_dir, explicit.resolve().parent)
            self.assertEqual(runtime.paths.logs_dir, runtime_paths.SOURCE_ROOT / "logs")
            self.assertEqual(
                runtime.paths.design_launch_record.parent, Path(tempfile.gettempdir())
            )

    def test_design_launch_record_uses_shared_runtime_path(self) -> None:
        expected = runtime_paths.runtime_configuration().paths.design_launch_record
        self.assertEqual(design_gateway.LAUNCH_RECORD, expected)
        self.assertEqual(desktop_runtime.DESIGN_LAUNCH_RECORD, expected)

        with tempfile.TemporaryDirectory(prefix="h3-packaged-launch-record-") as temp:
            root = Path(temp).resolve()
            data_dir = root / "data"
            script = (
                "import runtime_paths; "
                "runtime_paths.sys.frozen = True; "
                f"runtime_paths.sys._MEIPASS = {str(root / 'resources')!r}; "
                "import design_gateway, desktop_runtime; "
                "print(design_gateway.LAUNCH_RECORD); "
                "print(desktop_runtime.DESIGN_LAUNCH_RECORD)"
            )
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=ROOT,
                env=dict(
                    os.environ,
                    PYTHONPATH=str(SRC),
                    H3_PROXY_DATA_DIR=str(data_dir),
                ),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            packaged_record = data_dir / "minimax_h3_proxy.design.json"
            self.assertEqual(result.stdout.splitlines(), [str(packaged_record)] * 2)

    def test_source_modules_use_src_and_share_project_root(self) -> None:
        self.assertEqual(runtime_paths.SOURCE_ROOT, ROOT)
        self.assertEqual(proxy.BASE_DIR, ROOT)
        self.assertEqual(desktop_runtime.ROOT, ROOT)
        self.assertEqual(desktop_runtime.MODULE_DIR, SRC)
        self.assertEqual(design_gateway.ROOT, ROOT)
        self.assertEqual(windows_gateway.ROOT, ROOT)
        for name in (
            "proxy",
            "desktop_runtime",
            "comfy",
            "workflows",
            "tasks",
            "runtime_paths",
            "design_gateway",
            "windows_gateway",
            "desktop_services",
            "process_identity",
        ):
            with self.subTest(module=name):
                module = __import__(name)
                self.assertEqual(Path(module.__file__).resolve().parent, SRC)
        self.assertEqual(desktop_runtime.RUNTIME.paths.state_db_default, "data/proxy_state.sqlite3")
        manager = WorkflowManager(ROOT / "config.yaml")
        self.assertEqual(
            manager.storage_path("state_db", desktop_runtime.RUNTIME.paths.state_db_default),
            ROOT / "data" / "proxy_state.sqlite3",
        )

    def test_packaged_runtime_separates_resources_and_platform_data(self) -> None:
        for platform in ("win32", "darwin"):
            with self.subTest(platform=platform):
                with tempfile.TemporaryDirectory(prefix="h3-packaged-runtime-") as temp:
                    root = Path(temp).resolve()
                    resource = root / "read-only-resources"
                    home = root / "home"
                    local = root / "local"
                    environ = {"LOCALAPPDATA": str(local)}
                    with patch.dict(os.environ, environ, clear=True):
                        with patch.multiple(
                            runtime_paths.sys,
                            platform=platform,
                            frozen=True,
                            _MEIPASS=str(resource),
                            create=True,
                        ), patch.object(runtime_paths.Path, "home", return_value=home):
                            runtime = runtime_paths.runtime_configuration()
                    expected_data = (
                        local / runtime_paths.APP_DIR_NAME
                        if platform == "win32"
                        else home
                        / "Library"
                        / "Application Support"
                        / runtime_paths.APP_DIR_NAME
                    )
                    self.assertTrue(runtime.paths.packaged)
                    self.assertEqual(runtime.paths.resource_dir, resource.resolve())
                    self.assertEqual(runtime.paths.data_dir, expected_data.resolve())
                    self.assertEqual(runtime.config_path, resource / "config.yaml")
                    self.assertEqual(runtime.user_config_path, expected_data / "config.user.yaml")
                    self.assertEqual(runtime.storage_base_dir, expected_data)
                    self.assertEqual(runtime.paths.logs_dir, expected_data / "logs")
                    self.assertEqual(runtime.paths.state_db_default, "proxy_state.sqlite3")
                    self.assertEqual(
                        runtime.paths.design_launch_record.parent, expected_data
                    )

    def test_packaged_data_directory_can_be_overridden(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-data-override-") as temp:
            root = Path(temp).resolve()
            with patch.dict(
                os.environ, {"H3_PROXY_DATA_DIR": str(root / "data")}, clear=True
            ):
                with patch.multiple(
                    runtime_paths.sys,
                    platform="win32",
                    frozen=True,
                    _MEIPASS=str(root / "resources"),
                    create=True,
                ):
                    runtime = runtime_paths.runtime_configuration()
            self.assertEqual(runtime.paths.data_dir, root / "data")
            self.assertEqual(runtime.storage_base_dir, root / "data")

    def test_console_honors_user_config_environment_override(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-console-config-") as temp:
            user_config = Path(temp) / "custom-user.yaml"
            environ = dict(
                os.environ,
                H3_PROXY_USER_CONFIG=str(user_config),
                PYTHONPATH=str(SRC),
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import desktop_runtime; print(desktop_runtime.USER_CONFIG_PATH)",
                ],
                cwd=ROOT,
                env=environ,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(result.stdout.strip()), user_config.resolve())

    def test_user_config_deep_merges_without_moving_templates(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-config-overlay-") as temp:
            root = Path(temp).resolve()
            resource = root / "resources"
            data = root / "data"
            resource.mkdir()
            data.mkdir()
            config_path = resource / "config.yaml"
            user_path = data / "config.user.yaml"
            config_path.write_text(
                yaml.safe_dump({
                    "comfyui": {
                        "base_urls": ["http://old.test"],
                        "poll_interval_seconds": 2,
                    },
                    "storage": {"output_dir": "generated", "state_db": "state.sqlite3"},
                    "workflows": {
                        "image": {"default": {"template": "image.json", "bindings": {}}}
                    },
                }),
                encoding="utf-8",
            )
            user_path.write_text(
                yaml.safe_dump({
                    "comfyui": {"base_urls": ["http://new.test"]},
                    "storage": {"output_dir": "chosen"},
                }),
                encoding="utf-8",
            )
            manager = WorkflowManager(
                config_path, user_config_path=user_path, storage_base_dir=data
            )
            self.assertEqual(manager.config["comfyui"]["base_urls"], ["http://new.test"])
            self.assertEqual(manager.config["comfyui"]["poll_interval_seconds"], 2)
            self.assertEqual(manager.config["storage"]["state_db"], "state.sqlite3")
            self.assertEqual(manager.storage_path("output_dir", "generated_files"), data / "chosen")
            self.assertEqual(manager.storage_path("state_db", "proxy_state.sqlite3"), data / "state.sqlite3")
            spec = manager.config["workflows"]["image"]["default"]
            self.assertEqual(manager.template_path(spec), resource / "image.json")
            self.assertFalse((resource / "chosen").exists())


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

    async def test_control_video_capacity_is_checked_before_asset_upload(self) -> None:
        videos = ["https://assets.test/one.mp4", "https://assets.test/two.mp4"]
        spec = self.manager.spec_for(
            "video", "minimax_v3", {"reference_videos": videos}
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
        for chunks, declared in cases:
            with self.subTest(declared=declared):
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

    async def test_invalid_json_decompose_cache_and_cloud_stream(self):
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
                {"model": "seedream-5-layer-decompose", "prompt": "split"}
            ).encode()
            status, body, messages = await self.asgi_call(
                proxy.app,
                [payload[:20], payload[20:]],
                "/api/v2/image/seedream/generate",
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
                json.loads(cloud_bodies[0])["model"], "seedream-5-layer-decompose"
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
        active = self.new_task("image", "openai")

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


class DarwinCompatibilityTests(TestCase):
    def worker(self) -> desktop_runtime.ProxyWorker:
        return desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())

    def event(self, worker: desktop_runtime.ProxyWorker) -> desktop_runtime.WorkerEvent:
        return worker.events.get_nowait()

    def completed(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    def healthy(
        self,
        pid: int = 42,
        started_at: float = 123.5,
        root: str | None = None,
        instance_id: str | None = None,
        process_start_token: int | str = 123456789,
    ):
        return {
            "status": "ok",
            "pid": pid,
            "started_at": started_at,
            "process_start_token": process_start_token,
            "active_tasks": 0,
            "project_id": runtime_paths.PROJECT_ID,
            "instance_id": instance_id or desktop_runtime.RUNTIME.paths.instance_id,
            "project_root": str(desktop_runtime.ROOT) if root is None else root,
        }

    def test_lsof_listener_states(self) -> None:
        with patch.object(desktop_runtime.sys, "platform", "darwin"):
            with patch.object(
                desktop_runtime.subprocess, "run", return_value=self.completed(1)
            ) as run:
                self.assertIsNone(desktop_runtime._proxy_listener_pid())
                self.assertNotIn("creationflags", run.call_args.kwargs)
            with patch.object(
                desktop_runtime.subprocess,
                "run",
                return_value=self.completed(stdout="42\n42\n"),
            ):
                self.assertEqual(desktop_runtime._proxy_listener_pid(), 42)
            with patch.object(
                desktop_runtime.subprocess,
                "run",
                return_value=self.completed(stdout="42\n43\n"),
            ):
                with self.assertRaisesRegex(RuntimeError, "多个监听进程"):
                    desktop_runtime._proxy_listener_pid()
            with patch.object(
                desktop_runtime.subprocess,
                "run",
                return_value=self.completed(2, stderr="lsof failed"),
            ):
                with self.assertRaisesRegex(RuntimeError, "lsof failed"):
                    desktop_runtime._proxy_listener_pid()

    def test_design_ps_filters_helpers_and_record_rejects_pid_reuse(self) -> None:
        executable = str(desktop_runtime.DESIGN_MAC_EXECUTABLES[0])
        output = (
            f" 42 Mon Nov 30 12:00:00 2026 {executable}\n"
            f" 43 Mon Nov 30 12:00:01 2026 {executable} --type=renderer\n"
            " 44 Mon Nov 30 12:00:02 2026 /Applications/Other.app/Contents/MacOS/Other\n"
        )
        with patch.object(
            desktop_runtime.subprocess, "run", return_value=self.completed(stdout=output)
        ):
            processes = desktop_runtime._darwin_design_processes()
        self.assertEqual(processes, {42: "Mon Nov 30 12:00:00 2026"})
        record = {
            "pid": 42,
            "started_at": "2026-11-30T04:00:00Z",
            "process_start_token": "Mon Nov 30 12:00:00 2026",
            "proxy_url": desktop_runtime.PROXY_URL,
            "platform": "darwin",
        }
        self.assertTrue(desktop_runtime._design_record_matches(record, processes))
        self.assertFalse(
            desktop_runtime._design_record_matches(
                record, {42: "Mon Nov 30 12:00:03 2026"}
            )
        )
        without_token = dict(record)
        without_token.pop("process_start_token")
        self.assertFalse(desktop_runtime._design_record_matches(without_token, processes))

    def test_start_proxy_uses_darwin_popen_options(self) -> None:
        process = MagicMock(pid=321)
        process.poll.return_value = None
        with tempfile.TemporaryDirectory(prefix="h3-darwin-start-") as temp:
            with (
                patch.object(desktop_runtime.sys, "platform", "darwin"),
                patch.object(desktop_runtime, "STDOUT_LOG", Path(temp) / "logs" / "stdout.log"),
                patch.object(desktop_runtime, "STDERR_LOG", Path(temp) / "logs" / "stderr.log"),
                patch.object(
                    desktop_runtime, "_proxy_listener_pid", side_effect=[None, 321]
                ),
                patch.object(desktop_runtime, "_health", return_value=self.healthy(321)),
                patch.object(
                    desktop_runtime, "_operating_process_start_token", return_value=123456789
                ),
                patch.object(desktop_runtime.subprocess, "Popen", return_value=process) as popen,
            ):
                worker = self.worker()
                worker._start_proxy(1, 1, 1)
        self.assertEqual(
            popen.call_args.args[0], [sys.executable, str(SRC / "proxy.py")]
        )
        self.assertEqual(popen.call_args.kwargs["cwd"], ROOT)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertNotIn("creationflags", popen.call_args.kwargs)
        self.assertEqual(popen.call_args.kwargs["env"]["PYTHONIOENCODING"], "utf-8")
        self.assertTrue(self.event(worker).payload["ok"])

    def test_owned_proxy_stop_uses_terminate_then_only_owned_kill(self) -> None:
        process = MagicMock(pid=42)
        process.poll.side_effect = [None, -15]
        process.wait.return_value = -15
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(desktop_runtime, "_proxy_listener_pid", return_value=42),
            patch.object(desktop_runtime, "_health", return_value=self.healthy(42)),
            patch.object(
                desktop_runtime, "_operating_process_start_token", return_value=123456789
            ),
        ):
            worker = self.worker()
            worker.process = process
            worker._stop_proxy(1, 1, 1)
        process.terminate.assert_called_once_with()
        process.kill.assert_not_called()
        self.assertTrue(self.event(worker).payload["ok"])

        process = MagicMock(pid=43)
        process.poll.return_value = None
        process.wait.side_effect = [
            subprocess.TimeoutExpired("proxy", 1),
            subprocess.TimeoutExpired("proxy", 1),
        ]
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(desktop_runtime, "_proxy_listener_pid", return_value=43),
            patch.object(desktop_runtime, "_health", return_value=self.healthy(43)),
            patch.object(
                desktop_runtime, "_operating_process_start_token", return_value=123456789
            ),
        ):
            worker = self.worker()
            worker.process = process
            worker._stop_proxy(2, 2, 2)
        process.terminate.assert_called_once_with()
        process.kill.assert_called_once_with()
        self.assertFalse(self.event(worker).payload["ok"])

    def test_adopted_proxy_stop_rechecks_identity(self) -> None:
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(desktop_runtime, "_proxy_listener_pid", side_effect=[42, 42, None]),
            patch.object(desktop_runtime, "_health", side_effect=[self.healthy(), self.healthy()]),
            patch.object(
                desktop_runtime, "_operating_process_start_token", return_value=123456789
            ),
            patch.object(desktop_runtime.os, "kill") as kill,
        ):
            worker = self.worker()
            worker._stop_proxy(1, 1, 1)
        kill.assert_called_once_with(42, signal.SIGTERM)
        self.assertTrue(self.event(worker).payload["ok"])

    def test_adopted_proxy_stop_rejects_wrong_owner_and_instance_change(self) -> None:
        for health_values in (
            [self.healthy(instance_id="/other/project")],
            [self.healthy(started_at=1), self.healthy(started_at=2)],
        ):
            with self.subTest(health_values=health_values):
                with (
                    patch.object(desktop_runtime.sys, "platform", "darwin"),
                    patch.object(desktop_runtime, "_proxy_listener_pid", return_value=42),
                    patch.object(desktop_runtime, "_health", side_effect=health_values),
                    patch.object(
                        desktop_runtime, "_operating_process_start_token", return_value=123456789
                    ),
                    patch.object(desktop_runtime.os, "kill") as kill,
                ):
                    worker = self.worker()
                    worker._stop_proxy(1, 1, 1)
                kill.assert_not_called()
                self.assertFalse(self.event(worker).payload["ok"])

    def test_adopted_proxy_timeout_does_not_force_kill(self) -> None:
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(desktop_runtime, "STOP_TIMEOUT", 0),
            patch.object(desktop_runtime, "_proxy_listener_pid", return_value=42),
            patch.object(desktop_runtime, "_health", side_effect=[self.healthy(), self.healthy()]),
            patch.object(
                desktop_runtime, "_operating_process_start_token", return_value=123456789
            ),
            patch.object(desktop_runtime.os, "kill") as kill,
        ):
            worker = self.worker()
            worker._stop_proxy(1, 1, 1)
        kill.assert_called_once_with(42, signal.SIGTERM)
        self.assertFalse(self.event(worker).payload["ok"])

    def test_start_rejects_healthy_json_from_foreign_service(self) -> None:
        foreign = self.healthy()
        foreign["project_id"] = "another.service"
        with (
            patch.object(desktop_runtime, "_proxy_listener_pid", return_value=42),
            patch.object(desktop_runtime, "_health", return_value=foreign),
            patch.object(desktop_runtime.subprocess, "Popen") as popen,
        ):
            worker = self.worker()
            worker._start_proxy(1, 1, 1)
        popen.assert_not_called()
        event = self.event(worker)
        self.assertFalse(event.payload["ok"])
        self.assertIn("拒绝接管或停止", event.payload["messages"][0])

    def test_proxy_identity_rejects_pid_reuse(self) -> None:
        with (
            patch.object(desktop_runtime, "_proxy_listener_pid", return_value=42),
            patch.object(desktop_runtime, "_health", return_value=self.healthy()),
            patch.object(
                desktop_runtime, "_operating_process_start_token", return_value=999999999
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "PID 已被复用"):
                desktop_runtime._proxy_process_identity()

    def test_windows_owned_stop_never_uses_taskkill(self) -> None:
        process = MagicMock(pid=42)
        process.poll.side_effect = [None, 0]
        process.wait.return_value = 0
        with (
            patch.object(desktop_runtime.sys, "platform", "win32"),
            patch.object(desktop_runtime, "_proxy_listener_pid", return_value=42),
            patch.object(desktop_runtime, "_health", return_value=self.healthy()),
            patch.object(
                desktop_runtime, "_operating_process_start_token", return_value=123456789
            ),
            patch.object(
                desktop_runtime.subprocess,
                "run",
                side_effect=AssertionError("不得调用 taskkill 或其他外部停止命令"),
            ) as run,
        ):
            worker = self.worker()
            worker.process = process
            worker._stop_proxy(1, 1, 1)
        run.assert_not_called()
        process.terminate.assert_called_once_with()
        self.assertTrue(self.event(worker).payload["ok"])

    def test_source_python_launcher_adopts_only_verified_actual_listener(self) -> None:
        process = MagicMock(pid=1000)
        process.poll.return_value = None
        with (
            patch.object(
                desktop_runtime,
                "_proxy_listener_pid",
                side_effect=[None, 321, 321, 321, None],
            ),
            patch.object(desktop_runtime, "_health", return_value=self.healthy(321)),
            patch.object(desktop_runtime, "_operating_process_start_token", return_value=123456789),
            patch.object(desktop_runtime.subprocess, "Popen", return_value=process),
            patch.object(desktop_runtime.os, "kill") as kill,
        ):
            worker = self.worker()
            worker._start_proxy(1, 1, 1)
            self.assertTrue(self.event(worker).payload["ok"])
            self.assertEqual(worker.proxy_pid, 321)
            worker._stop_proxy(1, 2, 2)
        self.assertTrue(self.event(worker).payload["ok"])
        process.terminate.assert_not_called()
        process.kill.assert_not_called()
        kill.assert_called_once_with(321, signal.SIGTERM)

    def test_stop_refuses_active_or_unknown_tasks_before_signalling(self) -> None:
        for active_tasks in (1, None, True, "unknown"):
            with self.subTest(active_tasks=active_tasks):
                health = self.healthy(42)
                health["active_tasks"] = active_tasks
                with (
                    patch.object(desktop_runtime, "_proxy_listener_pid", return_value=42),
                    patch.object(desktop_runtime, "_health", return_value=health),
                    patch.object(desktop_runtime, "_operating_process_start_token", return_value=123456789),
                    patch.object(desktop_runtime.os, "kill") as kill,
                ):
                    worker = self.worker()
                    worker._stop_proxy(1, 1, 1)
                kill.assert_not_called()
                self.assertFalse(self.event(worker).payload["ok"])

    def test_packaged_proxy_uses_internal_child_entry(self) -> None:
        process = MagicMock(pid=321)
        process.poll.return_value = None
        with tempfile.TemporaryDirectory(prefix="h3-packaged-start-") as temp:
            data_dir = Path(temp) / "data"
            runtime = SimpleNamespace(
                paths=SimpleNamespace(
                    packaged=True, data_dir=data_dir, instance_id="packaged-instance"
                )
            )
            with (
                patch.object(desktop_runtime, "RUNTIME", runtime),
                patch.object(desktop_runtime, "_proxy_listener_pid", side_effect=[None, 321]),
                patch.object(
                    desktop_runtime,
                    "_health",
                    return_value=self.healthy(321, instance_id="packaged-instance"),
                ),
                patch.object(
                    desktop_runtime, "_operating_process_start_token", return_value=123456789
                ),
                patch.object(desktop_runtime, "STDOUT_LOG", Path(temp) / "stdout.log"),
                patch.object(desktop_runtime, "STDERR_LOG", Path(temp) / "stderr.log"),
                patch.object(desktop_runtime.subprocess, "Popen", return_value=process) as popen,
            ):
                worker = self.worker()
                worker._start_proxy(1, 1, 1)
            self.assertEqual(popen.call_args.args[0], [sys.executable, "--proxy-child"])
            self.assertEqual(
                popen.call_args.kwargs["env"]["H3_PROXY_DATA_DIR"], str(data_dir)
            )
        self.assertTrue(self.event(worker).payload["ok"])

    def test_packaged_macos_gateway_uses_internal_child_entry(self) -> None:
        runtime = SimpleNamespace(paths=SimpleNamespace(packaged=True))
        worker = self.worker()
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(desktop_runtime, "RUNTIME", runtime),
            patch.object(
                desktop_runtime.subprocess,
                "run",
                return_value=self.completed(stdout="started"),
            ) as run,
        ):
            worker._start_design(1, 1)
        self.assertEqual(
            run.call_args.args[0],
            [sys.executable, "--design-gateway", "--launch-source", "console"],
        )
        self.assertTrue(self.event(worker).payload["ok"])

        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(desktop_runtime, "RUNTIME", runtime),
            patch.object(
                desktop_runtime.subprocess, "run", return_value=self.completed()
            ) as run,
        ):
            worker._restore_design(2, 2)
        self.assertEqual(
            run.call_args.args[0],
            [sys.executable, "--design-gateway", "--restore"],
        )
        self.assertTrue(self.event(worker).payload["ok"])

    def test_packaged_macos_permission_guidance_uses_desktop_restart(self) -> None:
        runtime = SimpleNamespace(paths=SimpleNamespace(packaged=True))
        with patch.object(desktop_runtime, "RUNTIME", runtime):
            message = desktop_runtime._design_failure_message(
                "[Errno 1] Operation not permitted: gateway/main.js"
            )
        self.assertIn("重新打开桌面应用", message)
        self.assertNotIn("start_console.command", message)

    def test_design_gateway_child_forwards_arguments_and_exit_code(self) -> None:
        import proxy_client

        with (
            patch.object(proxy_client.sys, "platform", "darwin"),
            patch.object(design_gateway, "main", return_value=7) as main,
        ):
            with self.assertRaises(SystemExit) as raised:
                proxy_client._run_design_gateway_child(["--restore"])
        self.assertEqual(raised.exception.code, 7)
        main.assert_called_once_with(["--restore"])

        if sys.platform != "win32":
            return
        # Windows 子进程分派到 windows_gateway；ctypes.wintypes 仅在该平台可导入。
        import windows_gateway

        with (
            patch.object(proxy_client.sys, "platform", "win32"),
            patch.object(windows_gateway, "main", return_value=7) as main,
        ):
            with self.assertRaises(SystemExit) as raised:
                proxy_client._run_design_gateway_child(["--restore"])
        self.assertEqual(raised.exception.code, 7)
        main.assert_called_once_with(["--restore"])

    def test_design_launch_and_open_generated_use_macos_commands(self) -> None:
        with patch.object(desktop_runtime.sys, "platform", "darwin"), patch.object(
            desktop_runtime.subprocess, "run", return_value=self.completed(stdout="started")
        ) as run:
            worker = self.worker()
            worker._start_design(1, 1)
        self.assertEqual(
            run.call_args.args[0],
            [
                sys.executable,
                str(SRC / "design_gateway.py"),
                "--launch-source",
                "console",
            ],
        )
        self.assertEqual(
            run.call_args.kwargs["timeout"], design_gateway.CONSOLE_LAUNCH_TIMEOUT
        )
        self.assertNotIn("creationflags", run.call_args.kwargs)
        self.assertTrue(self.event(worker).payload["ok"])

        with tempfile.TemporaryDirectory(prefix="h3-darwin-open-") as temp:
            root = Path(temp).resolve()
            config_path = root / "config.yaml"
            config_path.write_text(
                yaml.safe_dump({"storage": {"output_dir": "chosen-output"}}),
                encoding="utf-8",
            )
            runtime = SimpleNamespace(
                config_path=config_path,
                user_config_path=None,
                storage_base_dir=root,
            )
            with patch.object(desktop_runtime.sys, "platform", "darwin"), patch.object(
                desktop_runtime, "RUNTIME", runtime
            ), patch.object(desktop_runtime.subprocess, "run") as run:
                worker = self.worker()
                worker._open_generated_files(2, 2)
            self.assertEqual(
                run.call_args.args[0],
                ["/usr/bin/open", str(root / "chosen-output")],
            )
        self.assertTrue(self.event(worker).payload["ok"])

    def test_permission_failures_include_actionable_guidance(self) -> None:
        worker = self.worker()
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(
                desktop_runtime.subprocess,
                "run",
                return_value=self.completed(
                    returncode=1,
                    stderr="[Errno 1] Operation not permitted: '/Applications/MiniMax Design.app'",
                ),
            ),
        ):
            worker._start_design(2, 4)
        message = self.event(worker).payload["messages"][0]
        self.assertIn("Operation not permitted", message)
        self.assertIn("系统设置 → 隐私与安全性 → App 管理", message)
        self.assertIn("实际启动控制台的宿主", message)
        self.assertIn("不会从另一终端自动继承", message)
        self.assertIn("./scripts/start_console.command", message)

        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(
                desktop_runtime.subprocess,
                "run",
                side_effect=PermissionError(1, "Operation not permitted", "gateway/main.js"),
            ),
        ):
            worker._start_design(2, 5)
        direct = self.event(worker).payload["messages"][0]
        self.assertIn("Operation not permitted", direct)
        self.assertIn("App 管理", direct)

    def test_design_timeout_preserves_bytes_text_and_empty_output(self) -> None:
        worker = self.worker()
        cases = (
            (b"stdout bytes", b"stderr bytes", "stdout bytes", "stderr bytes"),
            ("stdout text", "stderr text", "stdout text", "stderr text"),
            (None, None, "无输出", None),
        )
        for index, (stdout, stderr, expected_stdout, expected_stderr) in enumerate(cases):
            with self.subTest(stdout=stdout, stderr=stderr):
                error = subprocess.TimeoutExpired(
                    "design_gateway.py",
                    design_gateway.CONSOLE_LAUNCH_TIMEOUT,
                    output=stdout,
                    stderr=stderr,
                )
                with (
                    patch.object(desktop_runtime.sys, "platform", "darwin"),
                    patch.object(desktop_runtime.subprocess, "run", side_effect=error),
                ):
                    worker._start_design(2, 10 + index)
                event = self.event(worker)
                self.assertFalse(event.payload["ok"])
                message = event.payload["messages"][0]
                self.assertIn("外层超时", message)
                self.assertIn(expected_stdout, message)
                if expected_stderr is not None:
                    self.assertIn(expected_stderr, message)

    def test_design_outer_timeout_derives_from_internal_budget(self) -> None:
        self.assertGreater(
            design_gateway.CONSOLE_LAUNCH_TIMEOUT, design_gateway.LAUNCH_BUDGET
        )
        self.assertEqual(
            design_gateway.CONSOLE_LAUNCH_TIMEOUT,
            design_gateway.LAUNCH_BUDGET + design_gateway.LAUNCH_CLEANUP_GRACE,
        )


class DesignGatewayTests(TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="h3-design-gateway-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.backup_root = self.root / "backup"
        self.original = (
            b'const before = "original";\n'
            + design_gateway.ORIGINAL.encode("utf-8")
            + b'\nconst after = "unchanged";\n'
        )
        self.patched = self.original.replace(
            design_gateway.ORIGINAL.encode("utf-8"),
            design_gateway.PATCHED.encode("utf-8"),
            1,
        )
        hashes = patch.multiple(
            design_gateway,
            ORIGINAL_SHA256=design_gateway.sha256(self.original),
            PATCHED_SHA256=design_gateway.sha256(self.patched),
        )
        hashes.start()
        self.addCleanup(hashes.stop)
        self.installation = self.make_installation(self.original)

    def make_installation(self, gateway_content: bytes) -> design_gateway.Installation:
        app = self.root / "MiniMax Design.app"
        contents = app / "Contents"
        contents.mkdir(parents=True)
        info = {
            "CFBundleShortVersionString": design_gateway.SUPPORTED_VERSION,
            "CFBundleVersion": design_gateway.SUPPORTED_BUILD,
            "CFBundleIdentifier": design_gateway.SUPPORTED_BUNDLE_ID,
            "CFBundleExecutable": "MiniMax Design",
        }
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        executable = contents / "MacOS" / "MiniMax Design"
        executable.parent.mkdir()
        executable.write_bytes(b"#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        gateway = contents / "Resources" / "gateway" / "dist" / "main.js"
        gateway.parent.mkdir(parents=True)
        gateway.write_bytes(gateway_content)
        gateway.chmod(0o640)
        return design_gateway.inspect_installation(app)

    def test_inspection_accepts_4019_and_rejects_4018(self) -> None:
        self.assertEqual(
            (self.installation.version, self.installation.build),
            ("4.0.19", "4.0.19.176"),
        )
        info_path = self.installation.app / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "4.0.18"
        info["CFBundleVersion"] = "4.0.18.174"
        info_path.write_bytes(plistlib.dumps(info))
        with self.assertRaisesRegex(design_gateway.GatewayError, "不支持的.*版本"):
            design_gateway.inspect_installation(self.installation.app)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse(self.backup_root.exists())

    def test_patch_is_idempotent_and_never_overwrites_original_backup(self) -> None:
        gateway = self.installation.gateway
        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        self.assertEqual(gateway.read_bytes(), self.patched)
        if os.name != "nt":
            self.assertEqual(gateway.stat().st_mode & 0o777, 0o640)
        backup, manifest = design_gateway._backup_paths(self.installation, self.backup_root)
        original_stat = backup.stat()
        manifest_bytes = manifest.read_bytes()
        self.assertEqual(backup.read_bytes(), self.original)

        self.assertFalse(design_gateway.apply_patch(self.installation, self.backup_root))
        self.assertEqual(backup.read_bytes(), self.original)
        self.assertEqual(backup.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(manifest.read_bytes(), manifest_bytes)

    def test_patch_rejects_duplicate_signature_without_writing_backup(self) -> None:
        duplicate = self.original + self.original
        self.installation.gateway.write_bytes(duplicate)
        with patch.multiple(
            design_gateway,
            ORIGINAL_SHA256=design_gateway.sha256(duplicate),
            PATCHED_SHA256="unused",
        ):
            with self.assertRaisesRegex(design_gateway.GatewayError, "特征不唯一"):
                design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), duplicate)
        self.assertFalse(self.backup_root.exists())

    def test_patch_failure_rolls_back_and_preserves_backup(self) -> None:
        real_write = design_gateway._atomic_write
        failed = False

        def fail_after_patch(path: Path, data: bytes, mode: int = 0o600) -> None:
            nonlocal failed
            real_write(path, data, mode)
            if path == self.installation.gateway and data == self.patched and not failed:
                failed = True
                raise OSError("simulated write verification failure")

        with patch.object(design_gateway, "_atomic_write", side_effect=fail_after_patch):
            with self.assertRaisesRegex(design_gateway.GatewayError, "已回滚"):
                design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertTrue(failed)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        backup, _ = design_gateway._backup_paths(self.installation, self.backup_root)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_unwritable_patch_reports_unchanged_original(self) -> None:
        real_write = design_gateway._atomic_write

        def deny_patch(path: Path, data: bytes, mode: int = 0o600) -> None:
            if path == self.installation.gateway and data == self.patched:
                raise PermissionError("operation not permitted")
            real_write(path, data, mode)

        with patch.object(design_gateway, "_atomic_write", side_effect=deny_patch):
            with self.assertRaisesRegex(design_gateway.GatewayError, "原始文件未改变"):
                design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)

    def test_restore_verifies_hash_and_refuses_mismatched_backup(self) -> None:
        design_gateway.apply_patch(self.installation, self.backup_root)
        _, manifest_path = design_gateway._backup_paths(self.installation, self.backup_root)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["build"] = "older-build"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(design_gateway.GatewayError, "不匹配"):
            design_gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

        manifest["build"] = design_gateway.SUPPORTED_BUILD
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertTrue(design_gateway.restore(self.installation, self.backup_root))
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertEqual(
            design_gateway.sha256(self.installation.gateway.read_bytes()),
            design_gateway.ORIGINAL_SHA256,
        )
        self.assertFalse(design_gateway.restore(self.installation, self.backup_root))

    def test_launch_passes_both_gateway_variables_and_writes_record(self) -> None:
        record = self.root / "state" / "design.json"
        token = "Mon Nov 30 12:00:00 2026"
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")
        with (
            patch.object(design_gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(
                design_gateway,
                "design_processes",
                side_effect=[{}, {}, {4321: token}],
            ),
            patch.object(design_gateway.subprocess, "run", return_value=completed) as run,
        ):
            pid = design_gateway.launch(
                self.installation,
                self.backup_root,
                record_path=record,
                launch_source="console",
            )
        self.assertEqual(pid, 4321)
        command = run.call_args.args[0]
        self.assertEqual(command[:2], ["/usr/bin/open", "-n"])
        self.assertIn(f"CLOUD_GATEWAY_BASE_URL={design_gateway.PROXY_URL}", command)
        self.assertIn(f"HILO_LOCAL_CLOUD_GATEWAY_BASE_URL={design_gateway.PROXY_URL}", command)
        saved = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual(saved["pid"], 4321)
        self.assertEqual(saved["process_start_token"], token)
        self.assertEqual(saved["proxy_url"], design_gateway.PROXY_URL)
        self.assertEqual(saved["platform"], "darwin")
        self.assertEqual(saved["launch_source"], "console")

    def test_launch_waits_share_budget_and_timeout_restores_original(self) -> None:
        record = self.root / "launch.json"
        clock = [100.0]

        def advance(seconds: float) -> None:
            clock[0] += seconds

        with (
            patch.object(design_gateway, "check_proxy_health") as check,
            patch.object(design_gateway, "apply_patch", return_value=True),
            patch.object(design_gateway, "restore", return_value=True) as restore,
            patch.object(design_gateway, "design_processes", return_value={}) as processes,
            patch.object(
                design_gateway.subprocess,
                "run",
                return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
            ) as run,
            patch.object(design_gateway.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(design_gateway.time, "sleep", side_effect=advance),
        ):
            with self.assertRaisesRegex(design_gateway.GatewayError, "总预算"):
                design_gateway.launch(self.installation, self.backup_root, record)

        self.assertEqual(check.call_args.kwargs["timeout"], 3.0)
        self.assertEqual(processes.call_args_list[0].kwargs["timeout"], 10.0)
        self.assertEqual(run.call_args.kwargs["timeout"], 15.0)
        self.assertAlmostEqual(clock[0], 100.0 + design_gateway.LAUNCH_BUDGET)
        restore.assert_called_once_with(self.installation, self.backup_root)
        self.assertFalse(record.exists())

    def test_rejected_launch_restores_original_gateway(self) -> None:
        completed = SimpleNamespace(returncode=1, stdout="", stderr="not permitted")
        with (
            patch.object(design_gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(design_gateway, "design_processes", side_effect=[{}, {}, {}]),
            patch.object(design_gateway.subprocess, "run", return_value=completed),
        ):
            with self.assertRaisesRegex(design_gateway.GatewayError, "已恢复原始网关"):
                design_gateway.launch(
                    self.installation,
                    self.backup_root,
                    record_path=self.root / "design.json",
                )
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse((self.root / "design.json").exists())

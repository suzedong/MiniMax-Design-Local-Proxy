from __future__ import annotations

import asyncio
import atexit
import base64
import io
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any
from unittest import IsolatedAsyncioTestCase

import httpx
import yaml
from fastapi import Request
from PIL import Image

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
        # 测试使用 .test 假主机和 MockTransport，不进行真实公共地址解析。
        "allow_private_inputs": True,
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
import desktop_runtime  # noqa: E402
import gateway_common  # noqa: E402
import proxy  # noqa: E402
import runtime_paths  # noqa: E402
import windows_gateway  # noqa: E402
from comfy import (  # noqa: E402
    MAX_INPUT_REDIRECTS,
    ComfyFile,
    ComfyUIError,
    ComfyUIExecutionError,
    ComfyUIInstancePool,
    ComfyUISubmissionUnknown,
)
from comfy import (  # noqa: E402
    ComfyUIClient as RealComfyUIClient,
)
from comfy import (  # noqa: E402
    _dimensions_from_data_url as comfy_dimensions_from_data_url,
)
from comfy import (  # noqa: E402
    image_dimensions_from_bytes as comfy_image_dimensions_from_bytes,
)
from tasks import (  # noqa: E402
    TaskStore,
    load_clear_journal,
    request_fingerprint,
    retry_clear_journal,
    save_clear_journal,
)
from workflows import WorkflowError, WorkflowManager, request_parameters  # noqa: E402

__all__ = [
    "_CONFIG",
    "MAX_INPUT_REDIRECTS",
    "ROOT",
    "SRC",
    "AsyncChunks",
    "ComfyUIError",
    "ComfyUIExecutionError",
    "ComfyUIInstancePool",
    "ComfyUISubmissionUnknown",
    "FakeComfyUIClient",
    "ProxyStateTestCase",
    "RealComfyUIClient",
    "TaskStore",
    "WorkflowError",
    "WorkflowManager",
    "compatible_object_info",
    "design_gateway",
    "desktop_runtime",
    "gateway_common",
    "load_clear_journal",
    "make_comfy_file",
    "proxy",
    "request_fingerprint",
    "request_parameters",
    "retry_clear_journal",
    "runtime_paths",
    "save_clear_journal",
    "windows_gateway",
]

# 多个测试模块共享同一 proxy.store；退出时统一关闭，避免各模块重复关闭。
atexit.register(lambda: proxy.store.close())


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


def _sample_png(width: int = 64, height: int = 48) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (30, 60, 90)).save(buffer, format="PNG")
    return buffer.getvalue()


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
    fetch_image_calls: list[str] = []
    fetch_audio_calls: list[str] = []
    image_media_type = "image/png"
    audio_media_type = "audio/mpeg"
    deadline_calls: list[tuple[str, float]] = []
    clients: list[FakeComfyUIClient] = []
    close_calls: list[str] = []
    image_bytes = b""
    last_frame_data_url = "data:image/png;base64,AAAA"
    probe_image_calls: list[str] = []
    probe_video_calls: list[str] = []
    _cleanup_paths = staticmethod(RealComfyUIClient._cleanup_paths)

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
        cls.fetch_image_calls = []
        cls.fetch_audio_calls = []
        cls.image_media_type = "image/png"
        cls.audio_media_type = "audio/mpeg"
        cls.deadline_calls = []
        cls.clients = []
        cls.close_calls = []
        cls.image_bytes = _sample_png()
        cls.last_frame_data_url = "data:image/png;base64,AAAA"
        cls.probe_image_calls = []
        cls.probe_video_calls = []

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
        return type(self).last_frame_data_url

    async def fetch_image_bytes(self, source) -> bytes:
        return type(self).image_bytes

    async def fetch_image_with_media_type(
        self, source, *, count_asset=False
    ) -> tuple[bytes, str]:
        type(self).fetch_image_calls.append(str(source))
        return type(self).image_bytes, type(self).image_media_type

    async def probe_image_dimensions(self, source) -> tuple[int, int] | None:
        type(self).probe_image_calls.append(str(source))
        data = await self.fetch_image_bytes(source)
        return comfy_image_dimensions_from_bytes(data)

    async def probe_video_dimensions(self, source) -> tuple[int, int] | None:
        type(self).probe_video_calls.append(str(source))
        return comfy_dimensions_from_data_url(type(self).last_frame_data_url)

    async def fetch_audio_with_media_type(
        self, source, *, count_asset=False
    ) -> tuple[bytes, str]:
        type(self).fetch_audio_calls.append(str(source))
        return b"fake-audio-content", type(self).audio_media_type


class ProxyStateTestCase(IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="h3-proxy-state-test-")
        root = Path(self.temp.name)
        proxy.store.close()
        proxy.store = TaskStore(root / "generated", root / "state.sqlite3")
        proxy.reconcile_seconds = 0.05
        proxy.stopping = False
        proxy.request_lifecycle.reset()
        proxy.comfy_pool = ComfyUIInstancePool(_CONFIG["comfyui"])
        proxy.tela_pool = proxy.tela.TelaPool({"enabled": False})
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

    async def asgi_call(self, app, chunks, path, headers=None, method="POST"):
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"127.0.0.1:8787"), *(headers or [])],
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8787),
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

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import proxy_state_support  # noqa: F401

import tela


class TelaNodeTests(unittest.TestCase):
    def test_url_validation_requires_key_only_for_non_loopback(self) -> None:
        for url in (
            "http://127.0.0.1:8765/",
            "http://localhost:8765/",
            "http://[::1]:8765/",
        ):
            self.assertEqual(
                tela.validate_node_url(url, None), url.rstrip("/")
            )
        self.assertEqual(
            tela.validate_node_url("https://tela.example/", "secret"),
            "https://tela.example",
        )
        with self.assertRaises(tela.TelaPreflightError):
            tela.validate_node_url("https://tela.example", None)
        for invalid_url in (
            "ftp://127.0.0.1/tela",
            "http://[::1",
            "http://127.0.0.1:invalid",
        ):
            with self.subTest(url=invalid_url), self.assertRaises(
                tela.TelaPreflightError
            ):
                tela.validate_node_url(invalid_url, None)

    def test_enabled_default_follows_platform(self) -> None:
        self.assertTrue(tela.default_tela_enabled("win32"))
        self.assertFalse(tela.default_tela_enabled("darwin"))
        self.assertFalse(tela.default_tela_enabled("linux"))
        with patch.object(tela.sys, "platform", "win32"):
            self.assertTrue(tela.TelaPool({}).enabled)
            self.assertFalse(tela.TelaPool({"enabled": False}).enabled)
        with patch.object(tela.sys, "platform", "darwin"):
            self.assertFalse(tela.TelaPool({}).enabled)
            self.assertTrue(tela.TelaPool({"enabled": True}).enabled)
        self.assertFalse(tela.TelaPool({"enabled": "yes"}).enabled)

    def test_pool_has_capacity_one_and_caches_preflight(self) -> None:
        pool = tela.TelaPool(
            {
                "base_urls": ["http://tela-0.test", "http://tela-1.test"],
                "preflight_cache_seconds": 30,
            }
        )
        first = pool.candidates()[0]
        self.assertTrue(pool.try_acquire(first))
        self.assertFalse(pool.try_acquire(first))
        self.assertEqual(pool.active_counts()[first], 1)
        pool.release(first)
        pool.release(first)
        self.assertEqual(pool.active_counts()[first], 0)

        self.assertEqual(pool.cached_preflight(first), (False, None))
        pool.cache_preflight(first, None)
        self.assertEqual(pool.cached_preflight(first), (True, None))
        pool.cache_preflight(first, "model missing")
        self.assertEqual(pool.cached_preflight(first), (True, "model missing"))
        self.assertEqual(pool.cached_preflight(first, "video"), (False, None))
        pool.cache_preflight(first, None, "video")
        self.assertEqual(pool.cached_preflight(first, "video"), (True, None))
        self.assertEqual(pool.cached_preflight(first), (True, "model missing"))
        self.assertEqual(pool.cached_preflight(first, "video_ref"), (False, None))
        pool.cache_preflight(first, "ref model missing", "video_ref")
        self.assertEqual(
            pool.cached_preflight(first, "video_ref"),
            (True, "ref model missing"),
        )
        self.assertEqual(pool.cached_preflight(first, "video"), (True, None))
        self.assertEqual(pool.cached_preflight(first), (True, "model missing"))
        self.assertEqual(pool.cached_preflight(first, "upscaler"), (False, None))
        pool.cache_preflight(first, None, "upscaler")
        self.assertEqual(pool.cached_preflight(first, "upscaler"), (True, None))
        self.assertEqual(pool.cached_preflight(first), (True, "model missing"))


    def test_build_upscale_body_uses_size_or_model_multiple(self) -> None:
        image = "data:image/png;base64,QQ=="
        sized = tela.build_upscale_body(
            upscaler="seedvr2",
            image=image,
            width=2048,
            height=1024,
            multiple=4,
        )
        self.assertEqual(
            sized,
            {
                "images": [image],
                "upscaler": "seedvr2",
                "size": "2048x1024",
                "response_format": "url",
                "output_format": "png",
            },
        )
        multiple = tela.build_upscale_body(
            upscaler="seedvr2",
            image=image,
            width=None,
            height=None,
            multiple=2.5,
        )
        self.assertEqual(multiple["upscaler"], "seedvr2:x2.5")
        self.assertNotIn("size", multiple)
        self.assertNotIn("model", multiple)
        self.assertNotIn("prompt", multiple)
        for width, height, value in (
            (2048, None, None),
            (None, None, None),
            (None, None, 0),
            (None, None, float("nan")),
        ):
            with self.subTest(width=width, height=height, multiple=value):
                with self.assertRaises(tela.TelaError):
                    tela.build_upscale_body(
                        upscaler="seedvr2",
                        image=image,
                        width=width,
                        height=height,
                        multiple=value,
                    )

    def test_build_edit_body_validates_images_dimensions_and_request_size(self) -> None:
        images = ["data:image/png;base64,QQ=="]
        body = tela.build_edit_body(
            model="h3-image",
            quant=None,
            prompt="edit cat",
            images=images,
            width=None,
            height=None,
            seed=7,
        )
        self.assertEqual(
            body,
            {
                "model": "h3-image",
                "prompt": "edit cat",
                "images": images,
                "seed": 7,
                "response_format": "url",
                "output_format": "png",
            },
        )
        sized = tela.build_edit_body(
            model="h3-image",
            quant="int8",
            prompt="edit cat",
            images=images,
            width=1024,
            height=768,
            seed=0,
        )
        self.assertEqual(sized["size"], "1024x768")
        self.assertEqual(sized["quant"], "int8")

        for image_count in (0, 17):
            with self.subTest(image_count=image_count):
                with self.assertRaises(tela.TelaError):
                    tela.build_edit_body(
                        model="h3-image",
                        quant=None,
                        prompt="cat",
                        images=images * image_count,
                        width=None,
                        height=None,
                        seed=1,
                    )
        for width, height in ((1024, None), (None, 768)):
            with self.subTest(width=width, height=height):
                with self.assertRaises(tela.TelaError):
                    tela.build_edit_body(
                        model="h3-image",
                        quant=None,
                        prompt="cat",
                        images=images,
                        width=width,
                        height=height,
                        seed=1,
                    )
        with patch("tela.TELA_MAX_REQUEST_BODY_BYTES", 1):
            with self.assertRaisesRegex(tela.TelaError, "请求体超过"):
                tela.build_edit_body(
                    model="h3-image",
                    quant=None,
                    prompt="cat",
                    images=images,
                    width=None,
                    height=None,
                    seed=1,
                )

    def test_build_video_body_adds_keyframes_and_refs_only_when_present(self) -> None:
        base = {
            "model": "video-model",
            "prompt": "cat",
            "width": 512,
            "height": 288,
            "frames": 73,
            "seed": 7,
            "audio": "generate",
        }
        plain = tela.build_video_body(**base)
        self.assertNotIn("first_frame", plain)
        self.assertNotIn("last_frame", plain)
        self.assertNotIn("refs", plain)

        first = "data:image/png;base64,QQ=="
        last = "data:image/jpeg;base64,Qg=="
        refs = [first, "data:audio/mpeg;base64,Qw=="]
        body = tela.build_video_body(
            **base, first_frame=first, last_frame=last, refs=refs
        )
        self.assertEqual(body["first_frame"], first)
        self.assertEqual(body["last_frame"], last)
        self.assertEqual(body["refs"], refs)

        with patch("tela.TELA_MAX_VIDEO_REQUEST_BODY_BYTES", 1):
            with self.assertRaisesRegex(tela.TelaError, "256 MiB"):
                tela.build_video_body(**base)

        exact_size = len(
            json.dumps(
                body, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
        )
        with patch("tela.TELA_MAX_VIDEO_REQUEST_BODY_BYTES", exact_size):
            self.assertEqual(
                tela.build_video_body(
                    **base, first_frame=first, last_frame=last, refs=refs
                ),
                body,
            )
        with patch("tela.TELA_MAX_VIDEO_REQUEST_BODY_BYTES", exact_size - 1):
            with self.assertRaisesRegex(tela.TelaError, "256 MiB"):
                tela.build_video_body(
                    **base, first_frame=first, last_frame=last, refs=refs
                )


class TelaClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="h3-tela-client-")
        self.addCleanup(self.temp.cleanup)
        self.output_dir = Path(self.temp.name)
        self.settings = {
            "api_key": "tela-secret",
            "model": "h3-image",
            "quant": None,
        }

    def mount(self, handler):
        transport = httpx.MockTransport(handler)
        real_client = httpx.AsyncClient

        def factory(**kwargs):
            kwargs["transport"] = transport
            return real_client(**kwargs)

        return patch.object(tela.httpx, "AsyncClient", side_effect=factory)

    async def test_client_ignores_system_proxy_environment(self) -> None:
        captured: list[dict] = []
        real_client = httpx.AsyncClient

        def factory(**kwargs):
            captured.append(kwargs)
            kwargs["transport"] = httpx.MockTransport(
                lambda request: httpx.Response(200, json={"ok": True})
            )
            return real_client(**kwargs)

        with patch.object(tela.httpx, "AsyncClient", side_effect=factory):
            async with tela.TelaClient(
                "http://127.0.0.1:8765", self.settings, self.output_dir
            ) as client:
                self.assertFalse(client.client._trust_env)
        self.assertTrue(captured)
        self.assertIs(captured[0]["trust_env"], False)

    async def test_preflight_checks_health_and_exact_model(self) -> None:
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            self.assertEqual(request.headers["authorization"], "Bearer tela-secret")
            if request.url.path == "/health":
                return httpx.Response(200, json={"ok": True})
            if request.url.path == "/v1/models":
                return httpx.Response(
                    200, json={"data": [{"id": "other"}, {"id": "h3-image"}]}
                )
            return httpx.Response(404)

        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                await client.preflight()

        self.assertEqual(
            [request.url.path for request in requests], ["/health", "/v1/models"]
        )

    async def test_preflight_rejects_health_loading_weights(self) -> None:
        paths: list[str] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            paths.append(request.url.path)
            if request.url.path == "/health":
                return httpx.Response(
                    200,
                    json={"ok": True, "ready": False, "status": "loading", "version": "0.5.21"},
                )
            return httpx.Response(200, json={"data": [{"id": "h3-image"}]})

        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaPreflightError, "尚未就绪"):
                    await client.preflight()
        self.assertEqual(paths, ["/health"])

        async def status_loading(request: httpx.Request) -> httpx.Response:
            paths.append(request.url.path)
            if request.url.path == "/health":
                return httpx.Response(200, json={"ok": True, "status": "loading"})
            return httpx.Response(200, json={"data": [{"id": "h3-image"}]})

        paths.clear()
        with self.mount(status_loading):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaPreflightError, "尚未就绪"):
                    await client.preflight()
        self.assertEqual(paths, ["/health"])

        async def ready(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                return httpx.Response(
                    200, json={"ok": True, "ready": True, "status": "ok"}
                )
            return httpx.Response(200, json={"data": [{"id": "h3-image"}]})

        with self.mount(ready):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                await client.preflight()

        async def missing_model(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                return httpx.Response(200)
            return httpx.Response(200, json={"data": [{"id": "other"}]})

        with self.mount(missing_model):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaPreflightError, "h3-image"):
                    await client.preflight()

    async def test_upscaler_preflight_requires_upscaler_capability(self) -> None:
        entries = [{"id": "seedvr2", "upscaler": False}]

        async def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                return httpx.Response(200, json={"ok": True})
            if request.url.path == "/v1/models":
                return httpx.Response(200, json={"data": entries})
            return httpx.Response(404)

        settings = {**self.settings, "upscaler": "seedvr2"}
        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaPreflightError, "seedvr2"):
                    await client.preflight("upscaler")

            entries[0]["upscaler"] = True
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                await client.preflight("upscaler")

    async def test_video_ref_preflight_requires_ref2va_model(self) -> None:
        entries = [{"id": "fl-model"}]

        async def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                return httpx.Response(200, json={"ok": True})
            if request.url.path == "/v1/models":
                return httpx.Response(200, json={"data": entries})
            return httpx.Response(404)

        settings = {
            **self.settings,
            "video_model": "fl-model",
            "video_ref_model": "ref-model",
        }
        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaPreflightError, "ref-model"):
                    await client.preflight("video_ref")

            entries.append({"id": "ref-model"})
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                await client.preflight("video_ref")

    async def test_upscale_posts_independent_upscaler_contract(self) -> None:
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "img-upscale",
                            "url": "/v1/images/img-upscale/content",
                            "size": "2048x1024",
                        }
                    ]
                },
            )

        body = tela.build_upscale_body(
            upscaler="seedvr2",
            image="data:image/png;base64,QQ==",
            width=2048,
            height=1024,
            multiple=None,
        )
        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                image = await client.upscale(
                    body=body, deadline=time.monotonic() + 10
                )

        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].method, "POST")
        self.assertEqual(requests[0].url.path, "/v1/images/edits")
        self.assertEqual(json.loads(requests[0].content), body)
        self.assertNotIn("model", json.loads(requests[0].content))
        self.assertNotIn("prompt", json.loads(requests[0].content))
        self.assertEqual(image.image_id, "img-upscale")
        self.assertEqual(image.actual_size, "2048x1024")

    async def test_video_create_poll_download_and_delete_contract(self) -> None:
        requests = []
        polls = 0
        body = {
            "model": "h3-video",
            "prompt": "cat turns",
            "size": "1536x864",
            "frames": 144,
            "seed": 7,
            "audio": "generate",
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal polls
            requests.append((request.method, request.url.path))
            self.assertEqual(request.headers["authorization"], "Bearer tela-secret")
            if request.method == "POST" and request.url.path == "/v1/videos":
                self.assertEqual(json.loads(request.content), body)
                return httpx.Response(200, json={"id": "vid-http"})
            if request.method == "GET" and request.url.path == "/v1/videos/vid-http":
                polls += 1
                status = "queued" if polls == 1 else "completed"
                return httpx.Response(200, json={"id": "vid-http", "status": status})
            if (
                request.method == "GET"
                and request.url.path == "/v1/videos/vid-http/content"
            ):
                return httpx.Response(
                    200, content=b"video-bytes", headers={"content-type": "video/mp4"}
                )
            if request.method == "DELETE" and request.url.path == "/v1/videos/vid-http":
                return httpx.Response(200, json={"deleted": True})
            return httpx.Response(404)

        settings = {**self.settings, "video_model": "h3-video"}
        with self.mount(handler), patch("tela.asyncio.sleep", new=AsyncMock()):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                deadline = time.monotonic() + 10
                video_id = await client.create_video(body, deadline)
                self.assertEqual(video_id, "vid-http")
                job = await client.wait_video(video_id, deadline)
                self.assertEqual(job["status"], "completed")
                output = await client.download_video(video_id, deadline)
                self.assertEqual(output.path.read_bytes(), b"video-bytes")
                self.assertEqual(output.filename, "tela-vid-http.mp4")
                self.assertEqual(output.media_type, "video/mp4")
                await client.delete_video(video_id, deadline)

        self.assertEqual(polls, 2)
        self.assertEqual(
            requests,
            [
                ("POST", "/v1/videos"),
                ("GET", "/v1/videos/vid-http"),
                ("GET", "/v1/videos/vid-http"),
                ("GET", "/v1/videos/vid-http/content"),
                ("DELETE", "/v1/videos/vid-http"),
            ],
        )

    async def test_video_wait_status_errors_retries_and_timeout(self) -> None:
        settings = {**self.settings, "video_model": "h3-video"}

        async def wait_error(
            response_factory, expected_error: type[Exception], pattern: str
        ) -> int:
            calls = 0

            async def handler(request: httpx.Request) -> httpx.Response:
                nonlocal calls
                calls += 1
                return response_factory(request, calls)

            with self.mount(handler):
                async with tela.TelaClient(
                    "http://tela.test", settings, self.output_dir
                ) as client:
                    with self.assertRaisesRegex(expected_error, pattern):
                        await client.wait_video("vid-1", time.monotonic() + 10)
            return calls

        for status in ("failed", "cancelled", "canceled"):
            with self.subTest(status=status):
                calls = await wait_error(
                    lambda request, calls, status=status: httpx.Response(
                        200,
                        json={"status": status, "error": {"message": "boom"}},
                    ),
                    tela.TelaError,
                    "tela 视频生成失败：boom",
                )
                self.assertEqual(calls, 1)

        calls = await wait_error(
            lambda request, calls: httpx.Response(404, json={"error": "not_found"}),
            tela.TelaError,
            "不存在或已过期",
        )
        self.assertEqual(calls, 1)
        calls = await wait_error(
            lambda request, calls: httpx.Response(403, text="forbidden"),
            tela.TelaError,
            "HTTP 403",
        )
        self.assertEqual(calls, 1)
        calls = await wait_error(
            lambda request, calls: httpx.Response(200, json={"status": "paused"}),
            tela.TelaError,
            "状态无法识别",
        )
        self.assertEqual(calls, 1)

        polls = 0

        async def retry_handler(request: httpx.Request) -> httpx.Response:
            nonlocal polls
            polls += 1
            if polls == 1:
                return httpx.Response(500, text="busy")
            return httpx.Response(200, json={"id": "vid-1", "status": "completed"})

        with self.mount(retry_handler), patch("tela.asyncio.sleep", new=AsyncMock()):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                job = await client.wait_video("vid-1", time.monotonic() + 10)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(polls, 2)

        called = False

        async def timeout_handler(request: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(200, json={"status": "completed"})

        with self.mount(timeout_handler):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaSubmissionUnknown, "等待超时"):
                    await client.wait_video("vid-1", time.monotonic() - 1)
        self.assertFalse(called)

    async def test_video_create_and_delete_errors(self) -> None:
        settings = {**self.settings, "video_model": "h3-video"}
        body = {
            "model": "h3-video",
            "prompt": "cat",
            "size": "512x288",
            "frames": 73,
            "seed": 7,
            "audio": "none",
        }

        async def disconnected(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection reset", request=request)

        with self.mount(disconnected):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaSubmissionUnknown, "结果未知"):
                    await client.create_video(body, time.monotonic() + 10)

        calls = 0

        async def rejects(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(
                413, json={"error": {"code": "payload_too_large"}}
            )

        with self.mount(rejects):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaError, "HTTP 413"):
                    await client.create_video(body, time.monotonic() + 10)
        self.assertEqual(calls, 1)

        statuses = [404, 400]

        async def delete_handler(request: httpx.Request) -> httpx.Response:
            status = statuses.pop(0)
            return httpx.Response(status, json={"error": "test"})

        with self.mount(delete_handler):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                await client.delete_video("vid-1", time.monotonic() + 10)
                with self.assertRaisesRegex(tela.TelaError, "视频删除失败（HTTP 400）"):
                    await client.delete_video("vid-1", time.monotonic() + 10)

    async def test_generate_posts_t2i_request_and_parses_relative_content_url(self) -> None:
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "image 1",
                            "url": "/v1/images/image%201/content",
                            "size": "64x48",
                        }
                    ]
                },
            )

        settings = {**self.settings, "quant": "int8"}
        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                image = await client.generate(
                    prompt="一只猫",
                    width=1024,
                    height=768,
                    seed=0,
                    deadline=time.monotonic() + 10,
                )

        body = json.loads(requests[0].content)
        self.assertEqual(
            body,
            {
                "model": "h3-image",
                "prompt": "一只猫",
                "size": "1024x768",
                "seed": 0,
                "response_format": "url",
                "output_format": "png",
                "quant": "int8",
            },
        )
        self.assertEqual(image.image_id, "image 1")
        self.assertEqual(
            image.url, "http://tela.test/v1/images/image%201/content"
        )
        self.assertEqual(image.actual_size, "64x48")

    async def test_edit_posts_ordered_images_and_optional_size(self) -> None:
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "img-edit",
                            "url": "/v1/images/img-edit/content",
                            "size": "64x48",
                        }
                    ]
                },
            )

        body = tela.build_edit_body(
            model="h3-image",
            quant=None,
            prompt="edit these",
            images=[
                "data:image/png;base64,Zmlyc3Q=",
                "data:image/jpeg;base64,c2Vjb25k",
            ],
            width=1024,
            height=768,
            seed=9,
        )
        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                image = await client.edit(
                    body=body, deadline=time.monotonic() + 10
                )

        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].method, "POST")
        self.assertEqual(requests[0].url.path, "/v1/images/edits")
        self.assertEqual(json.loads(requests[0].content), body)
        self.assertEqual(
            json.loads(requests[0].content)["images"],
            [
                "data:image/png;base64,Zmlyc3Q=",
                "data:image/jpeg;base64,c2Vjb25k",
            ],
        )
        self.assertEqual(image.image_id, "img-edit")
        self.assertEqual(image.url, "http://tela.test/v1/images/img-edit/content")

    async def test_generate_omits_null_quant_and_accepts_image_id(self) -> None:
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json={"data": [{"id": "img-2"}]})

        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                image = await client.generate(
                    prompt="cat",
                    width=64,
                    height=64,
                    seed=7,
                    deadline=time.monotonic() + 10,
                )

        self.assertNotIn("quant", json.loads(requests[0].content))
        self.assertEqual(image.url, "http://tela.test/v1/images/img-2/content")

    async def test_generate_rejects_non_single_or_cross_origin_response(self) -> None:
        responses = [
            {"data": []},
            {"data": [{"id": "a"}, {"id": "b"}]},
            {"data": [{"id": "a", "url": "https://evil.test/a.png"}]},
        ]
        for response_body in responses:
            async def handler(request: httpx.Request, body=response_body) -> httpx.Response:
                return httpx.Response(200, json=body)

            with self.subTest(body=response_body):
                with self.mount(handler):
                    async with tela.TelaClient(
                        "http://tela.test", self.settings, self.output_dir
                    ) as client:
                        with self.assertRaises(tela.TelaError):
                            await client.generate(
                                prompt="cat",
                                width=64,
                                height=64,
                                seed=1,
                                deadline=time.monotonic() + 10,
                            )

    async def test_generate_timeout_is_unknown_and_not_a_preflight_failure(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("read timed out", request=request)

        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                with self.assertRaises(tela.TelaSubmissionUnknown):
                    await client.generate(
                        prompt="cat",
                        width=64,
                        height=64,
                        seed=1,
                        deadline=time.monotonic() + 10,
                    )

    async def test_generate_http_errors_are_not_retried(self) -> None:
        for status in (400, 401, 429, 500):
            with self.subTest(status=status):
                requests: list[httpx.Request] = []

                def handler(request: httpx.Request) -> httpx.Response:
                    requests.append(request)
                    return httpx.Response(status, json={"error": "rejected"})

                with self.mount(handler):
                    async with tela.TelaClient(
                        "http://tela.test", self.settings, self.output_dir
                    ) as client:
                        with self.assertRaisesRegex(tela.TelaError, "图片生成失败"):
                            await client.generate(
                                prompt="cat",
                                width=64,
                                height=64,
                                seed=1,
                                deadline=time.monotonic() + 5,
                            )
                self.assertEqual(len(requests), 1)

    async def test_download_stream_error_cleans_temp_file(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=b"partial-image")

        async def broken_bytes(self: httpx.Response):
            yield b"partial"
            raise httpx.ReadError("stream interrupted")

        with self.mount(handler), patch.object(
            httpx.Response, "aiter_bytes", broken_bytes
        ):
            async with tela.TelaClient(
                "http://tela.test", self.settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaError, "下载失败"):
                    await client.download(
                        tela.TelaImage(
                            "img-1",
                            "http://tela.test/v1/images/img-1/content",
                            None,
                        ),
                        time.monotonic() + 5,
                    )
        self.assertEqual(list(self.output_dir.iterdir()), [])

    async def test_download_enforces_single_and_total_size_limits_and_cleans_temp(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=b"x" * 11)

        settings = {
            **self.settings,
            "max_output_bytes": 10,
            "max_total_output_bytes": 100,
        }
        image = tela.TelaImage("img-1", "http://tela.test/image.png", None)
        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                with self.assertRaisesRegex(tela.TelaError, "大小限制"):
                    await client.download(image, time.monotonic() + 10)

        self.assertEqual(list(self.output_dir.iterdir()), [])

    async def test_download_success_returns_output_file(self) -> None:
        content = b"png-content"

        async def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/v1/images/img-1/content")
            return httpx.Response(
                200, content=content, headers={"content-length": str(len(content))}
            )

        image = tela.TelaImage(
            "img-1", "http://tela.test/v1/images/img-1/content", None
        )
        settings = {**self.settings, "max_output_files": 0}
        with self.mount(handler):
            async with tela.TelaClient(
                "http://tela.test", settings, self.output_dir
            ) as client:
                output = await client.download(image, time.monotonic() + 10)

        self.assertEqual(output.path.read_bytes(), content)
        self.assertEqual(output.filename, "tela-img-1.png")
        self.assertEqual(output.media_type, "image/png")
        output.path.unlink()


if __name__ == "__main__":
    unittest.main()

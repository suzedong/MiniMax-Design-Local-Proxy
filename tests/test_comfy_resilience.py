from __future__ import annotations

import asyncio
import base64
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import comfy  # noqa: E402


def dns_info(address: str):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))


class TrackingByteStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]):
        self.chunks = chunks
        self.pulled = 0
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            self.pulled += 1
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


class ComfyResilienceTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="h3-comfy-resilience-")
        self.addCleanup(self.temp_dir.cleanup)

    def make_client(self, **settings) -> comfy.ComfyUIClient:
        values = {
            "base_url": "http://comfy.test:8188",
            "request_timeout_seconds": 5,
            "input_download_retries": 0,
            "input_download_retry_backoff_seconds": 0,
        }
        values.update(settings)
        client = comfy.ComfyUIClient(values)
        self.addAsyncCleanup(client.aclose)
        return client

    async def replace_transport(self, client: comfy.ComfyUIClient, handler) -> None:
        await client._client.aclose()
        client._client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            base_url=client.base_url,
            trust_env=False,
        )

    @staticmethod
    def track_input_paths(client: comfy.ComfyUIClient) -> list[Path]:
        paths: list[Path] = []
        original_new = client._new_input_path

        def tracked_new() -> Path:
            path = original_new()
            paths.append(path)
            return path

        client._new_input_path = tracked_new
        return paths

    def source_file(self, content: bytes = b"source-video") -> Path:
        path = Path(self.temp_dir.name) / "source.mp4"
        path.write_bytes(content)
        return path


class InputUrlSecurityTests(ComfyResilienceTestCase):
    async def test_rejects_private_loopback_and_link_local_literals(self) -> None:
        client = self.make_client()
        urls = [
            "http://10.0.0.1/image.png",
            "http://192.168.1.10/image.png",
            "http://127.0.0.1/image.png",
            "http://169.254.1.10/image.png",
            "http://[::1]/image.png",
            "http://[fe80::10]/image.png",
            "http://[fc00::10]/image.png",
        ]
        for url in urls:
            with self.subTest(url=url):
                with self.assertRaisesRegex(comfy.ComfyUIError, "非公共地址"):
                    await client._validate_input_url(url)

    async def test_rejects_dns_result_when_any_address_is_private(self) -> None:
        client = self.make_client()
        infos = [dns_info("8.8.8.8"), dns_info("10.0.0.1")]
        with patch.object(comfy.socket, "getaddrinfo", return_value=infos) as lookup:
            with self.assertRaisesRegex(comfy.ComfyUIError, "非公共地址"):
                await client._validate_input_url("http://mixed.test/image.png")
        lookup.assert_called_once_with(
            "mixed.test", None, 0, socket.SOCK_STREAM
        )

    async def test_accepts_dns_result_when_all_addresses_are_global(self) -> None:
        client = self.make_client()
        infos = [dns_info("8.8.8.8"), dns_info("1.1.1.1")]
        with patch.object(comfy.socket, "getaddrinfo", return_value=infos):
            await client._validate_input_url("http://public.test/image.png")

    async def test_rejects_userinfo(self) -> None:
        client = self.make_client()
        for url in (
            "http://user@8.8.8.8/image.png",
            "http://user:secret@8.8.8.8/image.png",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(comfy.ComfyUIError, "用户名或密码"):
                    await client._validate_input_url(url)

    async def test_allowlist_rejects_unlisted_and_explicitly_allows_private_hosts(self) -> None:
        client = self.make_client(
            allowed_input_hosts=["allowed.test", "127.0.0.1"]
        )
        with patch.object(
            comfy.socket,
            "getaddrinfo",
            side_effect=AssertionError("允许列表命中后不应解析 DNS"),
        ):
            with self.assertRaisesRegex(comfy.ComfyUIError, "不在允许列表"):
                await client._validate_input_url("http://blocked.test/image.png")
            await client._validate_input_url("http://allowed.test:8080/image.png")
            await client._validate_input_url("http://127.0.0.1/image.png")

    async def test_allow_private_inputs_bypasses_address_validation(self) -> None:
        client = self.make_client(allow_private_inputs=True)
        with patch.object(
            comfy.socket,
            "getaddrinfo",
            side_effect=AssertionError("显式允许私网后不应解析 DNS"),
        ):
            await client._validate_input_url("http://127.0.0.1/image.png")
            await client._validate_input_url("http://internal.test/image.png")

    async def test_comfyui_host_is_trusted_only_when_exception_enabled(self) -> None:
        trusted = self.make_client()
        with patch.object(
            comfy.socket,
            "getaddrinfo",
            side_effect=AssertionError("ComfyUI 主机例外不应解析 DNS"),
        ):
            await trusted._validate_input_url("http://comfy.test:8188/view")

        untrusted = self.make_client(allow_comfyui_input_host=False)
        with patch.object(
            comfy.socket,
            "getaddrinfo",
            return_value=[dns_info("10.0.0.1")],
        ):
            with self.assertRaisesRegex(comfy.ComfyUIError, "非公共地址"):
                await untrusted._validate_input_url("http://comfy.test:8188/view")

    async def test_redirect_to_private_address_is_rejected_before_second_request(self) -> None:
        requests: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(str(request.url))
            if request.url.path == "/start.png":
                return httpx.Response(
                    302,
                    headers={"location": "http://127.0.0.1/secret.png"},
                )
            return httpx.Response(200, content=b"should not be requested")

        client = self.make_client()
        await self.replace_transport(client, handler)
        input_paths = self.track_input_paths(client)
        with patch.object(
            comfy.socket,
            "getaddrinfo",
            return_value=[dns_info("8.8.8.8")],
        ):
            with self.assertRaisesRegex(comfy.ComfyUIError, "非公共地址"):
                await client._fetch("http://assets.test/start.png", "image")

        self.assertEqual(len(requests), 1)
        self.assertEqual(input_paths and len(input_paths), 1)
        self.assertFalse(input_paths[0].exists())


class ErrorDetailTests(ComfyResilienceTestCase):
    async def test_read_error_detail_stops_at_2000_bytes_and_caller_closes(self) -> None:
        stream = TrackingByteStream(
            [b"A" * 1000, b"B" * 1000, b"C" * 1000, b"D" * 1000]
        )
        response = httpx.Response(400, stream=stream)
        try:
            detail = await comfy._read_error_detail(response)
            self.assertEqual(detail, "A" * 1000 + "B" * 1000)
            self.assertEqual(stream.pulled, 2)
            self.assertFalse(stream.closed)
        finally:
            await response.aclose()
        self.assertTrue(stream.closed)

    async def test_request_4xx_and_5xx_large_error_bodies_are_bounded_and_closed(self) -> None:
        streams: dict[int, TrackingByteStream] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            status = int(request.url.path.rsplit("/", 1)[-1])
            stream = TrackingByteStream(
                [b"A" * 1000, b"B" * 1000, b"C" * 1000, b"D" * 1000]
            )
            streams[status] = stream
            return httpx.Response(status, stream=stream)

        client = self.make_client()
        await self.replace_transport(client, handler)
        for status in (400, 500):
            with self.subTest(status=status):
                with self.assertRaises(comfy.ComfyUIError) as caught:
                    await client._request("GET", f"/error/{status}")
                message = str(caught.exception)
                self.assertIn(f"HTTP {status}", message)
                self.assertIn("GET /error/" + str(status), message)
                self.assertTrue(message.endswith("A" * 1000 + "B" * 1000))
                self.assertNotIn("C" * 1000, message)
                self.assertEqual(streams[status].pulled, 2)
                self.assertTrue(streams[status].closed)

    async def test_request_success_response_remains_json_usable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"ok": True, "value": 42})

        client = self.make_client()
        await self.replace_transport(client, handler)
        response = await client._request("GET", "/object_info")
        self.assertEqual(response.json(), {"ok": True, "value": 42})


class FFmpegCleanupTests(ComfyResilienceTestCase):
    def make_process(self, communicate) -> MagicMock:
        process = MagicMock()
        process.returncode = None
        process.communicate = AsyncMock(side_effect=communicate)
        return process

    @staticmethod
    def patch_ffmpeg_executable():
        return patch.object(
            comfy.imageio_ffmpeg, "get_ffmpeg_exe", return_value="ffmpeg-test"
        )

    async def test_extract_last_frame_success(self) -> None:
        png = b"\x89PNG\r\n\x1a\n-frame"

        async def communicate():
            process.returncode = 0
            return png, b""

        process = self.make_process(communicate)
        create = AsyncMock(return_value=process)
        with self.patch_ffmpeg_executable(), patch.object(
            comfy.asyncio, "create_subprocess_exec", new=create
        ):
            result = await comfy.extract_last_frame(self.source_file())

        self.assertEqual(result, "data:image/png;base64," + base64.b64encode(png).decode())
        create.assert_awaited_once()
        process.communicate.assert_awaited_once()
        process.kill.assert_not_called()

    async def test_empty_source_file_fails_before_spawning(self) -> None:
        create = AsyncMock()
        with self.patch_ffmpeg_executable(), patch.object(
            comfy.asyncio, "create_subprocess_exec", new=create
        ):
            with self.assertRaisesRegex(comfy.ComfyUIError, "源视频为空"):
                await comfy.extract_last_frame(self.source_file(b""))
        create.assert_not_awaited()

    async def test_nonzero_exit_stderr_is_reported(self) -> None:
        async def communicate():
            process.returncode = 1
            return b"", b"decoder failed"

        process = self.make_process(communicate)
        with self.patch_ffmpeg_executable(), patch.object(
            comfy.asyncio,
            "create_subprocess_exec",
            new=AsyncMock(return_value=process),
        ):
            with self.assertRaisesRegex(comfy.ComfyUIError, "decoder failed"):
                await comfy.extract_last_frame(self.source_file())
        process.kill.assert_not_called()

    async def test_zero_exit_without_stdout_is_reported(self) -> None:
        async def communicate():
            process.returncode = 0
            return b"", b""

        process = self.make_process(communicate)
        with self.patch_ffmpeg_executable(), patch.object(
            comfy.asyncio,
            "create_subprocess_exec",
            new=AsyncMock(return_value=process),
        ):
            with self.assertRaisesRegex(comfy.ComfyUIError, "未输出图片"):
                await comfy.extract_last_frame(self.source_file())

    async def test_spawn_os_error_is_wrapped(self) -> None:
        with self.patch_ffmpeg_executable(), patch.object(
            comfy.asyncio,
            "create_subprocess_exec",
            new=AsyncMock(side_effect=OSError("cannot execute")),
        ):
            with self.assertRaisesRegex(comfy.ComfyUIError, "cannot execute"):
                await comfy.extract_last_frame(self.source_file())

    async def test_timeout_kills_and_reaps_process(self) -> None:
        calls = 0

        async def communicate():
            nonlocal calls
            calls += 1
            if calls == 1:
                await asyncio.Event().wait()
            process.returncode = -9
            return b"", b""

        process = self.make_process(communicate)
        real_wait_for = asyncio.wait_for
        timeouts: list[float] = []

        async def fast_wait_for(awaitable, timeout):
            timeouts.append(timeout)
            return await real_wait_for(awaitable, timeout=0.01)

        with self.patch_ffmpeg_executable(), patch.object(
            comfy.asyncio,
            "create_subprocess_exec",
            new=AsyncMock(return_value=process),
        ), patch.object(comfy.asyncio, "wait_for", new=fast_wait_for):
            with self.assertRaisesRegex(comfy.ComfyUIError, "超过 120 秒"):
                await comfy.extract_last_frame(self.source_file())

        self.assertEqual(timeouts, [120])
        self.assertEqual(process.communicate.await_count, 2)
        process.kill.assert_called_once_with()
        self.assertEqual(process.returncode, -9)

    async def test_external_cancellation_kills_and_shields_reap(self) -> None:
        calls = 0
        first_started = asyncio.Event()
        reap_started = asyncio.Event()
        finish_reap = asyncio.Event()
        shield_calls: list[object] = []
        real_shield = asyncio.shield

        def tracking_shield(awaitable):
            shield_calls.append(awaitable)
            return real_shield(awaitable)

        async def communicate():
            nonlocal calls
            calls += 1
            if calls == 1:
                first_started.set()
                await asyncio.Event().wait()
            reap_started.set()
            await finish_reap.wait()
            process.returncode = -9
            return b"", b""

        process = self.make_process(communicate)
        with self.patch_ffmpeg_executable(), patch.object(
            comfy.asyncio,
            "create_subprocess_exec",
            new=AsyncMock(return_value=process),
        ), patch.object(comfy.asyncio, "shield", side_effect=tracking_shield):
            task = asyncio.create_task(comfy.extract_last_frame(self.source_file()))
            await asyncio.wait_for(first_started.wait(), timeout=2)
            task.cancel()
            await asyncio.wait_for(reap_started.wait(), timeout=2)
            self.assertFalse(task.done())
            process.kill.assert_called_once_with()
            self.assertEqual(len(shield_calls), 1)
            finish_reap.set()
            with self.assertRaises(asyncio.CancelledError):
                await task

        self.assertEqual(process.communicate.await_count, 2)
        self.assertEqual(process.returncode, -9)


if __name__ == "__main__":
    unittest.main()

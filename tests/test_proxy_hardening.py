from __future__ import annotations

import time
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import BackgroundTasks
from proxy_state_support import ProxyStateTestCase, proxy, request_fingerprint

from comfy import ComfyUIError, ComfyUISubmissionUnknown, _ComfyBudgetExceeded
from proxy_guards import LoopbackRequestGuardMiddleware


class ReconcileClient:
    def __init__(self, base_url: str, result) -> None:
        self.base_url = base_url
        self.poll_interval = 0.002
        self.result = result
        self.calls = 0

    async def find_prompt_id(self, *_args, **_kwargs):
        self.calls += 1
        if callable(self.result):
            return await self.result(self.calls)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class ReconcileBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_original_generation_deadline_does_not_consume_reconcile_budget(self) -> None:
        client = ReconcileClient("http://comfy.test:8188", None)
        with patch.object(proxy, "reconcile_timeout", 0.005):
            result = await proxy._find_prompt_id(
                "task-missing",
                [client],
                timeout_seconds=0.02,
                deadline=time.monotonic() - 1,
            )
        self.assertIsNone(result)
        self.assertGreater(client.calls, 0)

    async def test_prompt_found_after_original_deadline_still_returns_instance(self) -> None:
        client = ReconcileClient("http://comfy.test:8188", "prompt-late")
        result = await proxy._find_prompt_id(
            "task-found",
            [client],
            timeout_seconds=0.02,
            deadline=time.monotonic() - 1,
        )
        self.assertEqual(result, (client, "prompt-late"))

    async def test_partial_query_failure_is_unknown_not_absent(self) -> None:
        healthy = ReconcileClient("http://comfy-0.test:8188", None)
        failing = ReconcileClient(
            "http://comfy-1.test:8188", ComfyUIError("HTTP 500")
        )
        with patch.object(proxy, "reconcile_timeout", 0.005):
            with self.assertRaises(ComfyUISubmissionUnknown):
                await proxy._find_prompt_id(
                    "task-partial",
                    [healthy, failing],
                    timeout_seconds=0.02,
                )

    async def test_budget_interruption_keeps_prior_confirmed_absence(self) -> None:
        async def result(call: int):
            if call == 1:
                return None
            raise _ComfyBudgetExceeded("预算到期")

        client = ReconcileClient("http://comfy.test:8188", result)
        with patch.object(proxy, "reconcile_timeout", 0.005):
            self.assertIsNone(
                await proxy._find_prompt_id(
                    "task-confirmed", [client], timeout_seconds=0.015
                )
            )


class WorkerCancellationTests(ProxyStateTestCase):
    async def test_pending_cancellation_fails_without_recovery(self) -> None:
        task = self.new_task()
        with patch.object(proxy, "_schedule_recovery") as schedule:
            proxy._handle_worker_cancellation(task.id)
        record = proxy.store.get(task.id)
        self.assertEqual(record.status, "failed")
        self.assertIn("提交前", record.error)
        schedule.assert_not_called()

    async def test_submitting_cancellation_preserves_unknown_and_schedules_recovery(self) -> None:
        task = self.new_task()
        proxy.store.mark_submitting(task.id)
        with patch.object(proxy, "_schedule_recovery") as schedule:
            proxy._handle_worker_cancellation(task.id)
        record = proxy.store.get(task.id)
        self.assertEqual(record.status, "unknown")
        schedule.assert_called_once_with(task.id, force=True)

    async def test_running_prompt_cancellation_keeps_prompt_and_instance(self) -> None:
        task = self.new_task()
        proxy.store.mark_running(task.id, "prompt-1", "http://comfy-0.test:8188")
        with patch.object(proxy, "_schedule_recovery"):
            proxy._handle_worker_cancellation(task.id)
        record = proxy.store.get(task.id)
        self.assertEqual(record.status, "unknown")
        self.assertEqual(record.provider_task_id, "prompt-1")
        self.assertEqual(record.instance_url, "http://comfy-0.test:8188")

    async def test_terminal_task_is_not_overwritten_by_late_cancellation(self) -> None:
        task = self.new_task()
        proxy.store.fail(task.id, "already terminal")
        with patch.object(proxy, "_schedule_recovery") as schedule:
            proxy._handle_worker_cancellation(task.id)
        record = proxy.store.get(task.id)
        self.assertEqual(record.status, "failed")
        self.assertEqual(record.error, "already terminal")
        schedule.assert_not_called()

    async def test_orphan_unknown_task_is_recovered_and_reschedules_unknown(self) -> None:
        payload = {"prompt": "boat"}
        fingerprint = request_fingerprint("image", "minimax", payload)
        task, _ = proxy.store.get_or_create(
            "image", "minimax", fingerprint, max_active=0, prompt="boat"
        )
        proxy.store.mark_submitting(task.id)
        proxy.store.mark_unknown(task.id, "previous uncertainty")
        background = BackgroundTasks()
        with (
            patch.object(proxy.manager, "spec_for", return_value={"spec": True}),
            patch.object(proxy, "recover_task", new=AsyncMock()) as recover,
            patch.object(proxy, "_schedule_recovery") as schedule,
        ):
            result = proxy.schedule_generation(
                "image", "minimax", payload, background
            )
            self.assertEqual(result["task_id"], task.id)
            self.assertEqual(len(background.tasks), 1)
            await background()
        recover.assert_awaited_once_with(task.id)
        self.assertEqual(proxy.store.get(task.id).status, "unknown")
        schedule.assert_called_once()
        self.assertEqual(schedule.call_args.args[0], task.id)
        self.assertTrue(schedule.call_args.kwargs["force"])
        proxy.pending_worker_ids.discard(task.id)
        proxy.worker_tasks.pop(task.id, None)

    async def test_worker_start_after_stopping_cannot_begin_submission(self) -> None:
        task = self.new_task()
        proxy.stopping = True
        try:
            with patch.object(proxy, "process_task", new=AsyncMock()) as process:
                await proxy._run_scheduled_process(
                    task.id, "image", "minimax", {"prompt": "boat"}, {"spec": True}
                )
            process.assert_not_awaited()
            record = proxy.store.get(task.id)
            self.assertEqual(record.status, "failed")
            self.assertIn("提交前", record.error)
        finally:
            proxy.stopping = False
            proxy.worker_tasks.pop(task.id, None)
            proxy.pending_worker_ids.discard(task.id)

    async def test_orphan_pending_fingerprint_is_rebuilt(self) -> None:
        payload = {"prompt": "boat"}
        fingerprint = request_fingerprint("image", "minimax", payload)
        old, _ = proxy.store.get_or_create(
            "image", "minimax", fingerprint, max_active=0, prompt="boat"
        )
        background = BackgroundTasks()
        with (
            patch.object(proxy.manager, "spec_for", return_value={"spec": True}),
            patch.object(proxy, "_run_scheduled_process", new=AsyncMock()),
        ):
            result = proxy.schedule_generation(
                "image", "minimax", payload, background
            )
            new_id = result["task_id"]
            self.assertNotEqual(new_id, old.id)
            self.assertEqual(len(background.tasks), 1)
            await background()
        self.assertEqual(proxy.store.get(old.id).status, "failed")
        self.assertEqual(proxy.store.get(new_id).status, "pending")
        proxy.pending_worker_ids.discard(new_id)
        proxy.worker_tasks.pop(new_id, None)


class RequestLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def test_generation_route_detection_matches_registered_routes(self) -> None:
        generation_paths = [
            "/api/v1/video/minimax-v3/generate",
            "/api/v1/video/minimax-v3/continuation/generate",
            "/api/v2/image/minimax/generate",
            "/api/v1/image/nano_banana/generate",
            "/api/v2/audio/music/minimax",
        ]
        for path in generation_paths:
            with self.subTest(path=path):
                self.assertTrue(proxy.is_generation_request("POST", path))
        self.assertFalse(proxy.is_generation_request("GET", generation_paths[0]))
        self.assertFalse(proxy.is_generation_request("POST", "/__proxy/health"))
        self.assertFalse(proxy.is_generation_request("POST", "/api/v2/image/generate"))

    async def test_idle_tracks_requests_and_draining_rejects_only_generation(self) -> None:
        lifecycle = proxy.RequestLifecycle()
        self.assertTrue(lifecycle.enter("GET", "/__proxy/tasks"))
        self.assertFalse(await lifecycle.wait_idle(0.001))
        lifecycle.exit()
        self.assertTrue(await lifecycle.wait_idle(0))
        lifecycle.draining = True
        self.assertFalse(lifecycle.enter("POST", "/api/v2/image/minimax/generate"))
        self.assertTrue(lifecycle.enter("GET", "/__proxy/tasks"))
        lifecycle.exit()

    async def test_health_checks_do_not_keep_stop_draining_active(self) -> None:
        lifecycle = proxy.RequestLifecycle()

        async def downstream(_scope, _receive, send) -> None:
            self.assertEqual(lifecycle.inflight, 0)
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        app = proxy.RequestLifecycleMiddleware(downstream, lifecycle=lifecycle)
        scope = {"type": "http", "method": "GET", "path": "/__proxy/health", "headers": []}

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(_message) -> None:
            pass

        await app(scope, receive, send)
        self.assertEqual(lifecycle.inflight, 0)
        self.assertTrue(await lifecycle.wait_idle(0))

    async def test_response_body_completion_releases_before_background_work(self) -> None:
        lifecycle = proxy.RequestLifecycle()
        background_finished = False

        async def downstream(_scope, _receive, send) -> None:
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            nonlocal background_finished
            self.assertEqual(lifecycle.inflight, 0)
            background_finished = True

        app = proxy.RequestLifecycleMiddleware(downstream, lifecycle=lifecycle)
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v2/image/minimax/generate",
            "headers": [],
        }

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(_message) -> None:
            pass

        await app(scope, receive, send)
        self.assertTrue(background_finished)
        self.assertEqual(lifecycle.inflight, 0)


class RemoteAccessTests(unittest.TestCase):
    def test_non_loopback_requires_explicit_remote_and_token(self) -> None:
        with self.assertRaisesRegex(ValueError, "allow_remote"):
            proxy._resolve_server_access(
                {"host": "0.0.0.0"}, environ={"PROXY_ACCESS_TOKEN": "x" * 32}
            )
        with self.assertRaisesRegex(ValueError, "访问令牌"):
            proxy._resolve_server_access(
                {"host": "0.0.0.0", "allow_remote": True}, environ={}
            )
        host, loopback, token = proxy._resolve_server_access(
            {"host": "0.0.0.0", "allow_remote": True},
            environ={"PROXY_ACCESS_TOKEN": "x" * 32},
        )
        self.assertEqual(host, "0.0.0.0")
        self.assertFalse(loopback)
        self.assertEqual(token, "x" * 32)

    def test_loopback_does_not_require_remote_switch_or_token(self) -> None:
        for host in ("127.0.0.1", "localhost", "::1"):
            with self.subTest(host=host):
                _, loopback, token = proxy._resolve_server_access(
                    {"host": host}, environ={}
                )
                self.assertTrue(loopback)
                self.assertEqual(token, "")


class AccessTokenGuardTests(ProxyStateTestCase):
    async def test_bearer_and_header_tokens_are_required_and_compared(self) -> None:
        token = "t" * 32

        async def downstream(_scope, _receive, send) -> None:
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        app = LoopbackRequestGuardMiddleware(
            downstream,
            enabled=True,
            allowed_hosts={"127.0.0.1:8787"},
            allowed_origins=set(),
            required_access_token=token,
        )
        status, _, _ = await self.asgi_call(app, [b""], "/__proxy/health")
        self.assertEqual(status, 401)
        status, _, _ = await self.asgi_call(
            app,
            [b""],
            "/__proxy/health",
            headers=[(b"authorization", b"Bearer wrong")],
        )
        self.assertEqual(status, 401)
        status, _, _ = await self.asgi_call(
            app,
            [b""],
            "/__proxy/health",
            headers=[(b"authorization", f"Bearer {token}".encode())],
        )
        self.assertEqual(status, 204)
        status, _, _ = await self.asgi_call(
            app,
            [b""],
            "/__proxy/health",
            headers=[(b"x-proxy-access-token", token.encode())],
        )
        self.assertEqual(status, 204)
        status, _, _ = await self.asgi_call(
            app,
            [b""],
            "/__proxy/health",
            headers=[
                (b"x-proxy-access-token", token.encode()),
                (b"x-proxy-access-token", token.encode()),
            ],
        )
        self.assertEqual(status, 401)
        for headers in (
            [
                (b"authorization", f"Bearer {token}".encode()),
                (b"x-proxy-access-token", token.encode()),
            ],
            [
                (b"authorization", f"Bearer {token}".encode()),
                (b"authorization", f"Bearer {token}".encode()),
            ],
        ):
            with self.subTest(headers=headers):
                status, _, _ = await self.asgi_call(
                    app, [b""], "/__proxy/health", headers=headers
                )
                self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()

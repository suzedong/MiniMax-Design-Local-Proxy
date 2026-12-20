from __future__ import annotations

import http.server
import json
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import desktop_runtime
import gateway_common
import gateway_profiles
import proxy_logging
from desktop_runtime import (
    HealthState,
    ProbePool,
    ProxyWorker,
    _reduce_health_state,
    _run_probe,
    _summarize_preflight,
    task_row,
)


def make_patch_candidate(*, patched_sha256: str = "b" * 64) -> gateway_common.PatchCandidate:
    app = Path("/Applications/MiniMax Design.app")
    return gateway_common.PatchCandidate(
        platform="darwin",
        version="4.0.19",
        build="4.0.19.176",
        app=app,
        executable=app / "Contents/MacOS/MiniMax Design",
        gateway=app / "Contents/Resources/main.js",
        original_sha256="a" * 64,
        patched_sha256=patched_sha256,
    )


def make_replace_plan(
    path: Path, candidate: gateway_common.PatchCandidate
) -> gateway_profiles.ProfileImportPlan:
    profile = candidate.profile()
    return gateway_profiles.ProfileImportPlan(
        path=path,
        changes=(gateway_profiles.ProfileImportChange("add", profile),),
        resulting_local=(profile,),
        existing_digest=None,
    )


class HealthStateTests(unittest.TestCase):
    def test_initial_and_first_failure_are_unknown_then_second_is_offline(self) -> None:
        state = HealthState()
        self.assertIsNone(state.online)

        state = _reduce_health_state(state, {"status": "ok"})
        self.assertIs(state.online, True)
        failed = _reduce_health_state(state, None, "暂时失败")
        self.assertIs(failed.online, True)
        self.assertEqual(failed.failures, 1)
        offline = _reduce_health_state(failed, None, "仍然失败")
        self.assertIs(offline.online, False)
        self.assertEqual(offline.failures, 2)
        recovered = _reduce_health_state(offline, {"status": "ok"})
        self.assertIs(recovered.online, True)
        self.assertEqual(recovered.failures, 0)

    def test_preflight_reads_real_instance_mapping(self) -> None:
        summary = _summarize_preflight(
            {
                "preflight": {
                    "instances": {
                        "127.0.0.1:8188": {"status": "passed", "error": None},
                        "127.0.0.1:8189": {"status": "checking", "error": None},
                    }
                }
            }
        )
        self.assertTrue(summary.available)
        self.assertEqual((summary.checking, summary.passed, summary.failed), (1, 1, 0))
        self.assertEqual(summary.errors, ())

        summary = _summarize_preflight(
            {
                "preflight": {
                    "instances": [
                        {"status": "failed", "error": "节点缺失"},
                        {"status": "passed", "error": None},
                    ]
                }
            }
        )
        self.assertTrue(summary.available)
        self.assertEqual((summary.checking, summary.passed, summary.failed), (0, 1, 1))
        self.assertIn("节点缺失", summary.errors[0])

        empty = _summarize_preflight({"preflight": {"instances": {}}})
        self.assertTrue(empty.available)
        self.assertEqual((empty.checking, empty.passed, empty.failed), (0, 0, 0))
        self.assertEqual(empty.errors, ())

    def test_preflight_accepts_other_shapes_and_error_details(self) -> None:
        self.assertFalse(_summarize_preflight({}).available)
        self.assertFalse(_summarize_preflight({"status": "ok"}).available)

        unavailable = _summarize_preflight({"preflight": "unsupported"})
        self.assertTrue(unavailable.available)
        self.assertEqual(
            (unavailable.checking, unavailable.passed, unavailable.failed), (0, 0, 0)
        )

        summary = _summarize_preflight(
            {"preflight": {"127.0.0.1:8188": "passed", "127.0.0.1:8189": {"status": "failed"}}}
        )
        self.assertTrue(summary.available)
        self.assertEqual((summary.checking, summary.passed, summary.failed), (0, 1, 1))
        self.assertEqual(summary.errors, ("127.0.0.1:8189：未提供详细错误",))

        summary = _summarize_preflight(
            {
                "preflight": [
                    {"url": "http://127.0.0.1:8188", "status": "checking"},
                    {"status": "failed", "detail": ["节点缺失", "模型缺失"]},
                ]
            }
        )
        self.assertEqual((summary.checking, summary.passed, summary.failed), (1, 0, 1))
        self.assertEqual(summary.errors, ('1：["节点缺失", "模型缺失"]',))


class WorkerProtocolTests(unittest.TestCase):
    def test_refresh_command_preserves_refresh_and_action_sequences(self) -> None:
        commands: queue.Queue = queue.Queue()
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(commands, events)
        commands.put(("refresh", 12, 5, {}))
        commands.put(("close", 0, 0, {}))
        with patch.object(worker, "_refresh") as refresh:
            worker.run()
        refresh.assert_called_once_with(12, 5, force_gateway=False)
        self.assertTrue(commands.empty())

    def test_open_design_backups_dispatches_and_opens_existing_root(self) -> None:
        import design_gateway

        commands: queue.Queue = queue.Queue()
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(commands, events)
        commands.put(("open_design_backups", 12, 5, {}))
        commands.put(("close", 0, 0, {}))
        with patch.object(worker, "_open_design_backups") as open_backups:
            worker.run()
        open_backups.assert_called_once_with(12, 5)

        with tempfile.TemporaryDirectory(prefix="h3-design-backups-") as directory:
            backup_root = Path(directory)
            with (
                patch.object(desktop_runtime.sys, "platform", "darwin"),
                patch.object(design_gateway, "BACKUP_ROOT", backup_root),
                patch.object(desktop_runtime.subprocess, "run") as run,
                patch.object(worker, "_process_info", return_value={}),
            ):
                worker._open_design_backups(13, 6)
            result = events.get_nowait()
            self.assertTrue(result.payload["ok"])
            run.assert_called_once_with(
                ["/usr/bin/open", str(backup_root)], check=True, timeout=10
            )

            missing = backup_root / "missing"
            with (
                patch.object(desktop_runtime.sys, "platform", "darwin"),
                patch.object(design_gateway, "BACKUP_ROOT", missing),
                patch.object(desktop_runtime.subprocess, "run") as run_missing,
                patch.object(worker, "_process_info", return_value={}),
            ):
                worker._open_design_backups(14, 7)
            failed = events.get_nowait()
            self.assertFalse(failed.payload["ok"])
            self.assertIn("尚不存在", failed.payload["messages"][0])
            run_missing.assert_not_called()

    def test_gateway_import_preview_then_commit_replaces_invalid_store(self) -> None:
        commands: queue.Queue = queue.Queue()
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(commands, events)
        with tempfile.TemporaryDirectory(prefix="h3-gateway-import-worker-") as directory:
            root = Path(directory)
            target = root / "gateway-profiles.user.json"
            source = root / "incoming.json"
            target.write_text("{broken", encoding="utf-8")
            source.write_text(
                json.dumps({
                    "schema_version": 1,
                    "profiles": [{
                        "platform": "darwin",
                        "version": "9.9.9",
                        "build": "9.9.9.1",
                        "transform_id": "cloud_gateway_env_v1",
                        "original_sha256": "a" * 64,
                        "patched_sha256": "b" * 64,
                    }],
                }),
                encoding="utf-8",
            )
            with patch.object(desktop_runtime, "USER_PROFILE_PATH", target):
                worker._preview_gateway_import(1, 1, {"path": str(source)})
                preview = events.get_nowait()
                self.assertEqual(preview.kind, "action")
                self.assertTrue(preview.payload["ok"])
                plan = preview.payload["import_plan"]
                self.assertIsInstance(plan, gateway_profiles.ProfileImportPlan)
                self.assertTrue(plan.replace_invalid)
                self.assertEqual(preview.payload["source_path"], str(source))
                self.assertEqual(target.read_text(encoding="utf-8"), "{broken")

                worker._commit_gateway_import(
                    2, 2, {"import_plan": plan}
                )
                committed = events.get_nowait()
                self.assertTrue(committed.payload["ok"])
                document = json.loads(target.read_text(encoding="utf-8"))
                self.assertEqual(len(document["profiles"]), 1)
                self.assertEqual(document["profiles"][0]["build"], "9.9.9.1")

    def test_gateway_import_commit_rejects_changed_target_after_preview(self) -> None:
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(queue.Queue(), events)
        with tempfile.TemporaryDirectory(prefix="h3-gateway-import-conflict-") as directory:
            root = Path(directory)
            target = root / "gateway-profiles.user.json"
            source = root / "incoming.json"
            source.write_text(
                json.dumps({
                    "schema_version": 1,
                    "profiles": [{
                        "platform": "darwin",
                        "version": "9.9.9",
                        "build": "9.9.9.1",
                        "transform_id": "cloud_gateway_env_v1",
                        "original_sha256": "a" * 64,
                        "patched_sha256": "b" * 64,
                    }],
                }),
                encoding="utf-8",
            )
            with patch.object(desktop_runtime, "USER_PROFILE_PATH", target):
                worker._preview_gateway_import(1, 1, {"path": str(source)})
                plan = events.get_nowait().payload["import_plan"]
                target.write_text(
                    json.dumps({"schema_version": 1, "profiles": []}),
                    encoding="utf-8",
                )
                worker._commit_gateway_import(2, 2, {"import_plan": plan})
                result = events.get_nowait()
                self.assertFalse(result.payload["ok"])
                self.assertIn("变化", result.payload["messages"][0])
                self.assertEqual(
                    json.loads(target.read_text(encoding="utf-8"))["profiles"], []
                )

    def test_remove_gateway_profile_rechecks_digest_and_reports_result(self) -> None:
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(queue.Queue(), events)
        entry = {
            "platform": "darwin",
            "version": "9.9.9",
            "build": "9.9.9.1",
            "transform_id": "cloud_gateway_env_v1",
            "original_sha256": "a" * 64,
            "patched_sha256": "b" * 64,
        }
        with tempfile.TemporaryDirectory(prefix="h3-gateway-remove-") as directory:
            target = Path(directory) / "gateway-profiles.user.json"
            target.write_text(
                json.dumps({"schema_version": 1, "profiles": [entry]}),
                encoding="utf-8",
            )
            with patch.object(desktop_runtime, "USER_PROFILE_PATH", target):
                registry = gateway_profiles.load_registry(target)
                key = entry["platform"], entry["build"], entry["original_sha256"]
                worker._remove_gateway_profile(
                    1,
                    1,
                    {"key": key, "expected_digest": registry.local_digest},
                )
                result = events.get_nowait()
                self.assertEqual(result.payload["action"], "remove_gateway_profile")
                self.assertTrue(result.payload["ok"])
                self.assertEqual(
                    json.loads(target.read_text(encoding="utf-8"))["profiles"], []
                )

                target.write_text(
                    json.dumps({"schema_version": 1, "profiles": [entry]}),
                    encoding="utf-8",
                )
                worker._remove_gateway_profile(
                    2,
                    2,
                    {"key": key, "expected_digest": "0" * 64},
                )
                failure = events.get_nowait()
                self.assertFalse(failure.payload["ok"])
                self.assertIn("刷新", failure.payload["messages"][0])
                self.assertEqual(
                    len(json.loads(target.read_text(encoding="utf-8"))["profiles"]), 1
                )

    def test_prepare_design_patch_returns_replace_plan_or_failure(self) -> None:
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(queue.Queue(), events)
        candidate = make_patch_candidate()
        with tempfile.TemporaryDirectory(prefix="h3-patch-prepare-") as directory:
            profile_path = Path(directory) / "gateway-profiles.user.json"
            with (
                patch.object(desktop_runtime, "USER_PROFILE_PATH", profile_path),
                patch.object(worker, "_prepare_patch_candidate", return_value=candidate),
            ):
                worker._prepare_design_patch(7, 3)
                prepared = events.get_nowait().payload
            self.assertTrue(prepared["ok"])
            self.assertEqual(prepared["patch_mode"], "replace")
            self.assertIsInstance(prepared["import_plan"], gateway_profiles.ProfileImportPlan)
            self.assertEqual(prepared["import_plan"].path, profile_path)
            self.assertEqual(prepared["patch_candidate"], candidate.to_dict())

            with (
                patch.object(worker, "_prepare_patch_candidate") as prepare,
                patch.object(
                    gateway_profiles,
                    "plan_automatic_profile",
                    side_effect=gateway_profiles.ProfileConflictError("conflict"),
                ),
            ):
                prepare.return_value = candidate
                worker._prepare_design_patch(8, 4)
                failed = events.get_nowait().payload
            self.assertFalse(failed["ok"])
            self.assertNotIn("import_plan", failed)
            self.assertNotIn("patch_candidate", failed)
            self.assertNotIn("patch_mode", failed)

    def test_replace_commits_before_platform_and_reports_profile_change(self) -> None:
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(queue.Queue(), events)
        candidate = make_patch_candidate()
        with tempfile.TemporaryDirectory(prefix="h3-patch-replace-") as directory:
            profile_path = Path(directory) / "gateway-profiles.user.json"
            plan = make_replace_plan(profile_path, candidate)
            order: list[str] = []
            with (
                patch.object(desktop_runtime, "USER_PROFILE_PATH", profile_path),
                patch.object(
                    gateway_profiles,
                    "commit_import_plan",
                    side_effect=lambda *args, **kwargs: order.append("commit") or False,
                ) as commit,
                patch.object(
                    worker,
                    "_replace_patch_candidate",
                    side_effect=lambda value: order.append("replace"),
                ) as replace,
            ):
                worker._replace_design_patch(1, 1, {
                    "import_plan": plan,
                    "patch_candidate": candidate.to_dict(),
                })
                payload = events.get_nowait().payload
            self.assertEqual(order, ["commit", "replace"])
            commit.assert_called_once_with(plan, confirmed=True)
            replace.assert_called_once_with(candidate)
            self.assertTrue(payload["ok"])
            self.assertFalse(payload["profile_changed"])

    def test_replace_rejects_mismatched_plan_or_candidate_before_commit(self) -> None:
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(queue.Queue(), events)
        candidate = make_patch_candidate()
        with tempfile.TemporaryDirectory(prefix="h3-patch-validation-") as directory:
            profile_path = Path(directory) / "gateway-profiles.user.json"
            plan = make_replace_plan(profile_path, candidate)
            other_path_plan = make_replace_plan(
                profile_path.with_name("other.json"), candidate
            )
            other_candidate = make_patch_candidate(patched_sha256="c" * 64)
            cases = (
                ("plan-path", other_path_plan, candidate),
                ("candidate", plan, other_candidate),
            )
            for label, selected_plan, selected_candidate in cases:
                with self.subTest(label=label):
                    with (
                        patch.object(
                            gateway_profiles, "commit_import_plan"
                        ) as commit,
                        patch.object(worker, "_replace_patch_candidate") as replace,
                    ):
                        worker._replace_design_patch(1, 1, {
                            "import_plan": selected_plan,
                            "patch_candidate": selected_candidate.to_dict(),
                        })
                        payload = events.get_nowait().payload
                    self.assertFalse(payload["ok"])
                    self.assertIn("替换前复核失败", payload["messages"][0])
                    commit.assert_not_called()
                    replace.assert_not_called()

    def test_replace_commit_failure_skips_platform_and_keeps_profile_after_replace_failure(
        self,
    ) -> None:
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(queue.Queue(), events)
        candidate = make_patch_candidate()
        with tempfile.TemporaryDirectory(prefix="h3-patch-failures-") as directory:
            profile_path = Path(directory) / "gateway-profiles.user.json"
            plan = make_replace_plan(profile_path, candidate)
            with (
                patch.object(desktop_runtime, "USER_PROFILE_PATH", profile_path),
                patch.object(
                    gateway_profiles,
                    "commit_import_plan",
                    side_effect=gateway_profiles.ProfileStoreChanged("changed"),
                ),
                patch.object(worker, "_replace_patch_candidate") as replace,
            ):
                worker._replace_design_patch(1, 1, {
                    "import_plan": plan,
                    "patch_candidate": candidate.to_dict(),
                })
                commit_failed = events.get_nowait().payload
            self.assertFalse(commit_failed["ok"])
            self.assertIn("本地档案登记失败", commit_failed["messages"][0])
            replace.assert_not_called()
            self.assertFalse(profile_path.exists())

            with (
                patch.object(desktop_runtime, "USER_PROFILE_PATH", profile_path),
                patch.object(
                    worker,
                    "_replace_patch_candidate",
                    side_effect=gateway_common.GatewayError("read-only"),
                ),
            ):
                worker._replace_design_patch(2, 2, {
                    "import_plan": plan,
                    "patch_candidate": candidate.to_dict(),
                })
                replace_failed = events.get_nowait().payload
            self.assertFalse(replace_failed["ok"])
            self.assertTrue(replace_failed["profile_changed"])
            self.assertIn("会保留", replace_failed["messages"][1])
            registry = gateway_profiles.load_registry(profile_path)
            self.assertEqual(len(registry.local_profiles), 1)
            self.assertEqual(
                registry.local_profiles[0].original_sha256, candidate.original_sha256
            )


class ProxyLogRotationTests(unittest.TestCase):
    def test_stream_rotates_with_one_bounded_backup(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-log-stream-") as temp:
            path = Path(temp) / "stdout.log"
            stream = proxy_logging.RotatingLogStream(path, max_bytes=128)
            try:
                for index in range(20):
                    stream.write(f"ERROR: line {index:02d}\n")
                    stream.flush()
            finally:
                stream.close()
            backup = Path(f"{path}.1")
            self.assertTrue(backup.is_file())
            self.assertLessEqual(path.stat().st_size, 128)
            self.assertLessEqual(backup.stat().st_size, 128)
            current = path.read_bytes()
            self.assertIn(b"line 19", current)
            self.assertNotIn(b"\0", current)
            self.assertNotIn(b"\0", backup.read_bytes())

    def test_log_read_resets_offset_after_in_place_rotation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-log-read-") as temp:
            root = Path(temp)
            stdout = root / "stdout.log"
            stderr = root / "stderr.log"
            stdout.write_bytes(b"ERROR: old\n" * 40)
            worker = ProxyWorker(queue.Queue(), queue.Queue())
            worker.offsets = {stdout: 0, stderr: 0}
            worker.tracebacks = {stdout: False, stderr: False}
            with (
                patch.object(desktop_runtime, "STDOUT_LOG", stdout),
                patch.object(desktop_runtime, "STDERR_LOG", stderr),
            ):
                first, errors = worker._read_proxy_logs()
                self.assertIn("ERROR: old", first)
                self.assertEqual(errors, [])
                old_offset = worker.offsets[stdout]

                stream = proxy_logging.RotatingLogStream(stdout, max_bytes=128)
                try:
                    stream.write("ERROR: new\n")
                    stream.flush()

                    self.assertLess(stdout.stat().st_size, old_offset)
                    output, errors = worker._read_proxy_logs()
                    self.assertIn("ERROR: new", output)
                    self.assertNotIn("ERROR: old", output)
                    self.assertEqual(errors, [])
                    self.assertEqual(worker.offsets[stdout], stdout.stat().st_size)
                    self.assertIn(b"ERROR: old", Path(f"{stdout}.1").read_bytes())

                    second, errors = worker._read_proxy_logs()
                    self.assertEqual(second, "")
                    self.assertEqual(errors, [])
                finally:
                    stream.close()

    def test_child_process_rotates_standard_output_without_sparse_prefix(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-log-process-") as temp:
            root = Path(temp)
            stdout = root / proxy_logging.PROXY_STDOUT_LOG_NAME
            stderr = root / proxy_logging.PROXY_STDERR_LOG_NAME
            code = (
                "import sys; sys.path.insert(0, sys.argv[1]); "
                "from pathlib import Path; "
                "from proxy_logging import configure_proxy_logs; "
                "configure_proxy_logs(Path(sys.argv[2]), max_bytes=128); "
                "[(print(f'ERROR: child {i:02d}', flush=True)) for i in range(30)]"
            )
            with stdout.open("wb") as out, stderr.open("wb") as err:
                child = subprocess.Popen(
                    [sys.executable, "-c", code, str(SRC), str(root)],
                    stdout=out,
                    stderr=err,
                )
            child.wait(timeout=10)
            self.assertEqual(child.returncode, 0, stderr.read_text(encoding="utf-8"))
            backup = Path(f"{stdout}.1")
            current = stdout.read_bytes()
            self.assertTrue(backup.is_file(), f"current={current!r}, files={list(root.iterdir())}")
            self.assertIn(b"child 29", current)
            self.assertNotIn(b"\0", current)
            self.assertNotIn(b"\0", backup.read_bytes())


class LoopbackProbeTransportTests(unittest.TestCase):
    def test_health_and_tasks_ignore_stale_global_proxy(self) -> None:
        probes = desktop_runtime.desktop_probes

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path.startswith("/__proxy/health"):
                    payload = {"status": "ok", "pid": 42}
                elif self.path.startswith("/__proxy/tasks"):
                    payload = {"tasks": []}
                else:
                    self.send_error(404)
                    return
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        with socket.socket() as dead_probe:
            dead_probe.bind(("127.0.0.1", 0))
            dead_proxy_port = dead_probe.getsockname()[1]
        previous_opener = urllib.request._opener
        urllib.request._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler(
                {"http": f"http://127.0.0.1:{dead_proxy_port}"}
            )
        )
        self.addCleanup(setattr, urllib.request, "_opener", previous_opener)
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with (
                patch.object(probes, "PROXY_URL", base_url),
                patch.object(urllib.request, "proxy_bypass", return_value=False),
            ):
                health = probes._health()
                tasks = probes._recent_tasks()
            self.assertEqual(health["pid"], 42)
            self.assertEqual(tasks, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertFalse(thread.is_alive())


class ProbeIsolationTests(unittest.TestCase):
    def test_run_probe_returns_value_and_propagates_exception(self) -> None:
        self.assertEqual(_run_probe("ok", lambda: 42, timeout=0.1), 42)
        error = RuntimeError("probe failed")

        def fail() -> None:
            raise error

        with self.assertRaises(RuntimeError) as caught:
            _run_probe("fail", fail, timeout=0.1)
        self.assertIs(caught.exception, error)

    def test_windows_netstat_failure_is_not_reported_as_no_listener(self) -> None:
        completed = subprocess.CompletedProcess(
            args=["netstat"], returncode=1, stdout="", stderr="access denied"
        )
        with (
            patch.object(desktop_runtime.sys, "platform", "win32"),
            patch.object(desktop_runtime.subprocess, "run", return_value=completed),
        ):
            with self.assertRaisesRegex(RuntimeError, "netstat 返回 1"):
                desktop_runtime._proxy_listener_pid()

    def test_refresh_records_each_failure_and_keeps_other_probe_results(self) -> None:
        worker = ProxyWorker(queue.Queue(), queue.Queue())
        release_record = threading.Event()
        health = {"status": "ok"}
        processes = {101: 123456}

        def broken_tasks() -> list[dict]:
            raise RuntimeError("tasks unavailable")

        def blocked_record() -> dict:
            release_record.wait(timeout=2)
            return {}

        try:
            with (
                patch.object(desktop_runtime, "PROBE_TIMEOUT_SECONDS", 0.01),
                patch.object(desktop_runtime, "_health", return_value=health),
                patch.object(desktop_runtime, "_recent_tasks", side_effect=broken_tasks),
                patch.object(desktop_runtime, "_design_processes", return_value=processes),
                patch.object(desktop_runtime, "_design_launch_record", side_effect=blocked_record),
                patch.object(
                    worker,
                    "_read_proxy_logs",
                    return_value=("new log", ["log warning"]),
                ),
            ):
                try:
                    worker._refresh(9, 3)
                finally:
                    release_record.set()
        finally:
            release_record.set()

        event = worker.events.get_nowait()
        self.assertEqual((event.kind, event.sequence, event.action_sequence), ("refresh", 9, 3))
        self.assertIs(event.payload["health"], health)
        self.assertIsNone(event.payload["tasks"])
        self.assertIs(event.payload["design_processes"], processes)
        self.assertIsNone(event.payload["design_record"])
        self.assertEqual(event.payload["logs"], "new log")
        self.assertEqual(event.payload["log_errors"], ["log warning"])
        self.assertEqual(event.payload["probe_errors"]["tasks"], "tasks unavailable")
        self.assertIn("design_record 探测超过 0.01 秒", event.payload["probe_errors"]["design_record"])
        self.assertNotIn("health", event.payload["probe_errors"])
        self.assertNotIn("design_processes", event.payload["probe_errors"])
        self.assertNotIn("logs", event.payload["probe_errors"])


class ProbePoolTests(unittest.TestCase):
    @staticmethod
    def _probe_threads() -> int:
        return sum(
            1
            for thread in threading.enumerate()
            if thread.name.startswith("desktop-probe-")
        )

    def test_pool_reuses_bounded_threads_across_submissions(self) -> None:
        baseline = self._probe_threads()
        pool = ProbePool(max_workers=2)
        try:
            results = [
                _run_probe(f"probe-{index}", lambda index=index: index, timeout=1, pool=pool)
                for index in range(12)
            ]
            self.assertLessEqual(self._probe_threads() - baseline, 2)
        finally:
            pool.shutdown()
        self.assertEqual(results, list(range(12)))

    def test_pool_thread_count_stays_bounded_when_probes_hang(self) -> None:
        baseline = self._probe_threads()
        pool = ProbePool(max_workers=2)
        release = threading.Event()

        def blocked() -> None:
            release.wait(timeout=5)

        try:
            for index in range(4):
                with self.assertRaises(TimeoutError):
                    _run_probe(f"hung-{index}", blocked, timeout=0.01, pool=pool)
            self.assertLessEqual(self._probe_threads() - baseline, 2)
        finally:
            release.set()
            pool.shutdown()

    def test_shutdown_does_not_wait_for_hung_probe(self) -> None:
        pool = ProbePool(max_workers=1)
        release = threading.Event()

        def blocked() -> None:
            release.wait(timeout=5)

        try:
            with self.assertRaises(TimeoutError):
                _run_probe("hung", blocked, timeout=0.01, pool=pool)
            started = time.monotonic()
            pool.shutdown()
            self.assertLess(time.monotonic() - started, 0.5)
        finally:
            release.set()
        with self.assertRaises(RuntimeError):
            pool.submit(lambda: None)

    def test_same_key_replaces_queued_probe_and_cancels_stale_future(self) -> None:
        pool = ProbePool(max_workers=1, max_pending=4)
        started = threading.Event()
        release = threading.Event()

        def blocked() -> str:
            started.set()
            release.wait(timeout=2)
            return "running"

        try:
            running = pool.submit(blocked)
            self.assertTrue(started.wait(timeout=1))
            stale = pool.submit(lambda: "stale", key="health")
            fresh = pool.submit(lambda: "fresh", key="health")
            self.assertTrue(stale.cancelled())
            self.assertFalse(fresh.done())
            release.set()
            self.assertEqual(running.result(timeout=2), "running")
            self.assertEqual(fresh.result(timeout=2), "fresh")
        finally:
            release.set()
            pool.shutdown()

    def test_pending_limit_also_evicts_unkeyed_jobs(self) -> None:
        pool = ProbePool(max_workers=1, max_pending=2)
        started = threading.Event()
        release = threading.Event()

        def blocked() -> None:
            started.set()
            release.wait(timeout=2)

        try:
            running = pool.submit(blocked)
            self.assertTrue(started.wait(timeout=1))
            oldest = pool.submit(lambda: "oldest")
            keyed = pool.submit(lambda: "keyed", key="tasks")
            newest = pool.submit(lambda: "newest")
            self.assertTrue(oldest.cancelled())
            self.assertFalse(keyed.cancelled())
            self.assertFalse(newest.cancelled())
            release.set()
            running.result(timeout=2)
            self.assertEqual(keyed.result(timeout=2), "keyed")
            self.assertEqual(newest.result(timeout=2), "newest")
        finally:
            release.set()
            pool.shutdown()

    def test_worker_close_shuts_down_probe_pool(self) -> None:
        worker = ProxyWorker(queue.Queue(), queue.Queue())
        worker.commands.put(("close", 0, 0, {}))
        worker.run()
        with self.assertRaises(RuntimeError):
            worker.probe_pool.submit(lambda: None)


class TaskPresentationTests(unittest.TestCase):
    def test_existing_labels_provider_and_error_limit_are_preserved(self) -> None:
        expected = {
            "pending": "排队",
            "submitting": "提交中",
            "running": "运行中",
            "success": "成功",
            "failed": "失败",
        }
        for raw_status, label in expected.items():
            with self.subTest(status=raw_status):
                row = task_row(
                    {
                        "task_id": "task-1",
                        "kind": "video",
                        "provider": "minimax-h3-local",
                        "status": raw_status,
                        "created_at": 0,
                        "error": "x" * 200,
                    }
                )
                self.assertEqual(row[3], label)
                self.assertEqual(row[2], "minimax-h3-local")
                self.assertEqual(row[5], raw_status)
                self.assertEqual(row[4], "x" * 157 + "...")

    def test_executor_and_service_replace_provider_in_third_column(self) -> None:
        row = task_row(
            {
                "kind": "video",
                "provider": "minimax_v3",
                "executor": "comfyui",
                "service": "h3 t2v",
                "status": "success",
                "created_at": 0,
            }
        )
        self.assertEqual(row[2], "comfyui · h3 t2v")
        row = task_row(
            {
                "kind": "image",
                "provider": "minimax",
                "executor": "tela",
                "service": "image.edit",
                "status": "failed",
            }
        )
        self.assertEqual(row[2], "tela · image.edit")
        row = task_row(
            {
                "kind": "image",
                "provider": "minimax",
                "executor": "comfyui",
                "service": None,
                "status": "success",
            }
        )
        self.assertEqual(row[2], "comfyui")
        row = task_row(
            {
                "kind": "image",
                "provider": "minimax",
                "executor": " ",
                "service": "h3 t2i",
                "status": "success",
            }
        )
        self.assertEqual(row[2], "minimax")


if __name__ == "__main__":
    unittest.main()

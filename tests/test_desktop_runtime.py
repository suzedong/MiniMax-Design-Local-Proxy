from __future__ import annotations

import queue
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import desktop_runtime
from desktop_runtime import (
    HealthState,
    ProxyWorker,
    _reduce_health_state,
    _run_probe,
    _summarize_preflight,
    task_row,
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


class WorkerProtocolTests(unittest.TestCase):
    def test_refresh_command_preserves_refresh_and_action_sequences(self) -> None:
        commands: queue.Queue = queue.Queue()
        events: queue.Queue = queue.Queue()
        worker = ProxyWorker(commands, events)
        commands.put(("refresh", 12, 5, {}))
        commands.put(("close", 0, 0, {}))
        with patch.object(worker, "_refresh") as refresh:
            worker.run()
        refresh.assert_called_once_with(12, 5)
        self.assertTrue(commands.empty())


class ProbeIsolationTests(unittest.TestCase):
    def test_run_probe_returns_value_and_propagates_exception(self) -> None:
        self.assertEqual(_run_probe("ok", lambda: 42, timeout=0.1), 42)
        error = RuntimeError("probe failed")

        def fail() -> None:
            raise error

        with self.assertRaises(RuntimeError) as caught:
            _run_probe("fail", fail, timeout=0.1)
        self.assertIs(caught.exception, error)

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


if __name__ == "__main__":
    unittest.main()

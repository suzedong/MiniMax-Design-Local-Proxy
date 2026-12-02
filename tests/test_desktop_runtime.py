from __future__ import annotations

import queue
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from desktop_runtime import HealthState, ProxyWorker, _reduce_health_state, _summarize_preflight, task_row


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

from __future__ import annotations

import errno
import json
import os
import queue
import signal
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

import yaml
from proxy_state_support import (
    ROOT,
    SRC,
    WorkflowManager,
    design_gateway,
    desktop_runtime,
    load_clear_journal,
    proxy,
    retry_clear_journal,
    runtime_paths,
    windows_gateway,
)

import gateway_profiles
import process_identity
from desktop_services import save_desktop_settings


def make_import_plan(*, invalid: bool = False) -> gateway_profiles.ProfileImportPlan:
    profile = gateway_profiles.GatewayProfile(
        platform="darwin",
        version="9.9.9",
        build="9.9.9.1",
        transform_id="cloud_gateway_env_v1",
        original_sha256="a" * 64,
        patched_sha256="b" * 64,
    )
    return gateway_profiles.ProfileImportPlan(
        path=Path("gateway-profiles.user.json"),
        changes=(gateway_profiles.ProfileImportChange("add", profile),),
        resulting_local=(profile,),
        existing_digest=None,
        existing_invalid_error="bad json" if invalid else None,
        replace_invalid=invalid,
    )


def make_patch_candidate() -> desktop_runtime.gateway_common.PatchCandidate:
    app = Path("/Applications/MiniMax Design.app")
    return desktop_runtime.gateway_common.PatchCandidate(
        platform="darwin",
        version="4.0.19",
        build="4.0.19.176",
        app=app,
        executable=app / "Contents/MacOS/MiniMax Design",
        gateway=app / "Contents/Resources/main.js",
        original_sha256="a" * 64,
        patched_sha256="b" * 64,
    )


def make_action_event(command: tuple, ok: bool, **extra) -> desktop_runtime.WorkerEvent:
    payload = {
        "action": command[0],
        "ok": ok,
        "messages": ["done"],
        "process": None,
        "health": None,
    }
    payload.update(extra)
    return desktop_runtime.WorkerEvent("action", command[1], command[2], payload)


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
        with patch.object(console, "_message") as message:
            console.start_design()
        message.assert_called_once()
        self.assertTrue(console.commands.empty())

        console.design_gateway_status = {
            "file_state": "original_ready",
            "backup_state": "not_needed",
            "errors": [],
        }
        desktop_runtime.ConsoleSession.start_design(console)
        self.assertEqual(console.commands.get_nowait(), ("start_design", 1, 1, {}))
        self.assertEqual(console.busy_action, "start_design")

        desktop_runtime.ConsoleSession.start_design(console)
        self.assertTrue(console.commands.empty())

    def test_design_gateway_gates_restore_and_recheck_forces_refresh(self) -> None:
        console = self.console()
        console.design_gateway_status = {
            "file_state": "patched_ready",
            "backup_state": "missing",
            "errors": ["backup missing"],
        }
        with patch.object(console, "_message") as message:
            console.restore_design()
        message.assert_called_once()
        self.assertFalse(console.restore_pending)

        console.design_gateway_status["backup_state"] = "available"
        console.restore_design()
        self.assertTrue(console.restore_pending)
        console.design_gateway_status["backup_state"] = "invalid"
        with patch.object(console, "_message") as message:
            console.respond_restore(True)
        message.assert_called_once()
        self.assertFalse(console.restore_pending)
        self.assertTrue(console.commands.empty())

        console.recheck_design_gateway()
        self.assertEqual(console.design_gateway_status["file_state"], "checking")
        self.assertEqual(
            console.commands.get_nowait(),
            ("refresh", 1, 0, {"force_gateway": True}),
        )

    def test_manual_gateway_recheck_logs_result_even_when_snapshot_is_unchanged(self) -> None:
        console = self.console()
        gateway = {
            "version": "4.0.22",
            "build": "4.0.22.184",
            "file_state": "unsupported_build",
            "profile_state": "unmatched",
            "transform_state": "unknown",
            "backup_state": "missing",
            "errors": ["unsupported build"],
        }
        with patch.object(console, "log_event") as log_event:
            self.apply_refresh(
                console,
                health={"status": "ok"},
                design_gateway=gateway,
                probe_errors={},
            )
            log_event.reset_mock()
            self.apply_refresh(
                console,
                health={"status": "ok"},
                design_gateway=gateway,
                probe_errors={},
            )
            log_event.assert_not_called()

            console.recheck_design_gateway()
            log_event.reset_mock()
            self.apply_refresh(
                console,
                health={"status": "ok"},
                design_gateway=gateway,
                probe_errors={},
            )

        self.assertEqual(console.design_gateway_status["file_state"], "unsupported_build")
        messages = [call.args[0] for call in log_event.call_args_list]
        self.assertEqual(len(messages), 1)
        self.assertTrue(messages[0].startswith("Design 网关重新检测："))
        self.assertIn("4.0.22.184", messages[0])

    def test_design_upgrade_warning_notifies_once_and_clears_with_new_record(self) -> None:
        console = self.console()
        warning = "已阻断旧版本自动恢复，启动记录和旧备份均已保留。"
        with patch.object(console, "_message") as message:
            self.apply_refresh(
                console,
                health={"status": "ok"},
                design_processes={},
                design_record={"pid": 4321, "restore_state": "restore_blocked_upgrade"},
                design_restore_warning=warning,
                probe_errors={},
            )
            self.assertEqual(console.design_restore_warning, warning)
            self.assertEqual(message.call_count, 1)

            self.apply_refresh(
                console,
                health={"status": "ok"},
                design_processes={},
                design_record={"pid": 4321, "restore_state": "restore_blocked_upgrade"},
                design_restore_warning=warning,
                probe_errors={},
            )
            self.assertEqual(message.call_count, 1)

            self.apply_refresh(
                console,
                health={"status": "ok"},
                design_processes={},
                design_record={"pid": 5555},
                design_restore_warning=None,
                probe_errors={},
            )
            self.assertIsNone(console.design_restore_warning)
            self.assertIsNone(console._notified_restore_warning)

    def test_open_design_backups_command_and_failure_message(self) -> None:
        console = self.console()
        console.open_design_backups()
        command = console.commands.get_nowait()
        self.assertEqual(command, ("open_design_backups", 1, 1, {}))
        console.open_design_backups()
        self.assertTrue(console.commands.empty())

        with patch.object(console, "_message") as message:
            console._handle_action(
                desktop_runtime.WorkerEvent(
                    "action",
                    command[1],
                    command[2],
                    {
                        "action": "open_design_backups",
                        "ok": False,
                        "messages": ["备份目录尚不存在"],
                        "process": None,
                        "health": None,
                    },
                )
            )
            message.assert_called_once_with(
                "无法打开 Design 备份目录", "备份目录尚不存在", "warning"
            )

    def test_gateway_import_confirm_forces_gateway_refresh(self) -> None:
        session = self.console()
        plan = make_import_plan()
        with patch.object(session, "_enqueue_refresh") as refresh:
            self.assertTrue(session.preview_gateway_import("/tmp/incoming.json"))
            preview_command = session.commands.get_nowait()
            self.assertEqual(preview_command[0], "preview_gateway_import")
            self.assertEqual(preview_command[3], {"path": "/tmp/incoming.json"})
            self.assertFalse(session.preview_gateway_import("/tmp/other.json"))
            self.assertFalse(session.cancel_gateway_import())

            session._handle_action(desktop_runtime.WorkerEvent(
                "action",
                preview_command[1],
                preview_command[2],
                {
                    "action": "preview_gateway_import",
                    "ok": True,
                    "messages": ["preview"],
                    "process": None,
                    "health": None,
                    "import_plan": plan,
                    "source_path": "/tmp/incoming.json",
                },
            ))
            self.assertEqual(session.gateway_import_plan, plan)
            self.assertEqual(session.gateway_import_source, "/tmp/incoming.json")
            self.assertIsNone(session.busy_action)
            refresh.assert_called_once_with(force_gateway=False)

            self.assertTrue(session.commit_gateway_import())
            commit_command = session.commands.get_nowait()
            self.assertEqual(commit_command[0], "commit_gateway_import")
            self.assertIs(commit_command[3]["import_plan"], plan)
            session._handle_action(desktop_runtime.WorkerEvent(
                "action",
                commit_command[1],
                commit_command[2],
                {
                    "action": "commit_gateway_import",
                    "ok": True,
                    "messages": ["written"],
                    "process": None,
                    "health": None,
                },
            ))
            self.assertIsNone(session.gateway_import_plan)
            self.assertEqual(refresh.call_count, 2)
            refresh.assert_called_with(force_gateway=True)

    def test_gateway_import_cancel_and_failed_commit_clear_pending_plan(self) -> None:
        session = self.console()
        plan = make_import_plan()
        session.gateway_import_plan = plan
        self.assertTrue(session.cancel_gateway_import())
        self.assertIsNone(session.gateway_import_plan)
        self.assertFalse(session.commit_gateway_import())

        session.gateway_import_plan = plan
        self.assertTrue(session.commit_gateway_import())
        command = session.commands.get_nowait()
        with patch.object(session, "_enqueue_refresh") as refresh:
            session._handle_action(desktop_runtime.WorkerEvent(
                "action",
                command[1],
                command[2],
                {
                    "action": "commit_gateway_import",
                    "ok": False,
                    "messages": ["changed"],
                    "process": None,
                    "health": None,
                },
            ))
            self.assertIsNone(session.gateway_import_plan)
            refresh.assert_called_once_with(force_gateway=False)

    def test_design_patch_prepare_replace_gate_busy_stale_and_cancel(self) -> None:
        session = self.console()
        session.listener = MagicMock()
        plan = make_import_plan()
        candidate = make_patch_candidate()
        self.assertTrue(session.prepare_design_patch_replace())
        prepare_command = session.commands.get_nowait()
        self.assertEqual(prepare_command[0], "prepare_design_patch")
        self.assertEqual(session.gateway_import_mode, "replace")
        self.assertFalse(session.prepare_design_patch_replace())
        self.assertFalse(session.export_design_patch("/tmp/out.js"))
        self.assertFalse(session.cancel_gateway_import())

        stale_command = (prepare_command[0], prepare_command[1] - 1, prepare_command[2], {})
        session._handle_action(make_action_event(stale_command, True, import_plan=plan))
        self.assertEqual(session.busy_action, "prepare_design_patch")
        session.listener.gateway_import_previewed.assert_not_called()

        with patch.object(session, "_enqueue_refresh"):
            session._handle_action(make_action_event(
                prepare_command,
                True,
                import_plan=plan,
                patch_candidate=candidate.to_dict(),
                patch_mode="replace",
            ))
        self.assertIsNone(session.busy_action)
        self.assertIs(session.gateway_import_plan, plan)
        self.assertEqual(session.design_patch_candidate, candidate)
        session.listener.gateway_import_previewed.assert_called_once_with(
            True, plan, ["done"]
        )

        session.gateway_import_mode = "file"
        self.assertFalse(session.replace_design_patch())
        session.gateway_import_mode = "replace"
        session.design_patch_candidate = None
        self.assertFalse(session.replace_design_patch())
        session.design_patch_candidate = candidate
        session.gateway_import_plan = None
        self.assertFalse(session.replace_design_patch())
        session.gateway_import_plan = plan

        self.assertTrue(session.replace_design_patch())
        replace_command = session.commands.get_nowait()
        self.assertEqual(replace_command[0], "replace_design_patch")
        self.assertIs(replace_command[3]["import_plan"], plan)
        self.assertEqual(replace_command[3]["patch_candidate"], candidate.to_dict())
        self.assertFalse(session.replace_design_patch())
        self.assertFalse(session.cancel_gateway_import())
        with patch.object(session, "_enqueue_refresh") as refresh:
            session._handle_action(make_action_event(
                replace_command, False, profile_changed=True
            ))
        self.assertIsNone(session.busy_action)
        self.assertIsNone(session.gateway_import_plan)
        self.assertIsNone(session.design_patch_candidate)
        self.assertEqual(session.gateway_import_mode, "file")
        session.listener.design_patch_replaced.assert_called_once_with(
            False, ["done"], True
        )
        refresh.assert_called_once_with(force_gateway=False)

        session.gateway_import_plan = plan
        session.design_patch_candidate = candidate
        session.gateway_import_mode = "replace"
        self.assertTrue(session.cancel_gateway_import())
        self.assertIsNone(session.gateway_import_plan)
        self.assertIsNone(session.design_patch_candidate)
        self.assertEqual(session.gateway_import_mode, "file")
        self.assertFalse(session.replace_design_patch())

    def test_design_patch_replace_success_clears_and_forces_refresh(self) -> None:
        session = self.console()
        session.listener = MagicMock()
        session.gateway_import_plan = make_import_plan()
        session.design_patch_candidate = make_patch_candidate()
        session.gateway_import_mode = "replace"
        self.assertTrue(session.replace_design_patch())
        command = session.commands.get_nowait()
        with patch.object(session, "_enqueue_refresh") as refresh:
            session._handle_action(make_action_event(
                command, True, profile_changed=False
            ))
        self.assertIsNone(session.gateway_import_plan)
        self.assertIsNone(session.design_patch_candidate)
        self.assertEqual(session.gateway_import_mode, "file")
        self.assertIsNone(session.busy_action)
        session.listener.design_patch_replaced.assert_called_once_with(
            True, ["done"], False
        )
        refresh.assert_called_once_with(force_gateway=True)

    def test_design_patch_export_rejects_empty_path_and_clears_replace_preview(self) -> None:
        session = self.console()
        session.listener = MagicMock()
        self.assertFalse(session.export_design_patch(""))
        self.assertTrue(session.commands.empty())

        session.gateway_import_plan = make_import_plan()
        session.design_patch_candidate = make_patch_candidate()
        session.gateway_import_mode = "replace"
        self.assertTrue(session.export_design_patch("/tmp/full main.js"))
        self.assertIsNone(session.gateway_import_plan)
        self.assertIsNone(session.design_patch_candidate)
        self.assertEqual(session.gateway_import_mode, "file")
        command = session.commands.get_nowait()
        self.assertEqual(command[0], "export_design_patch")
        self.assertEqual(command[3], {"output_path": "/tmp/full main.js"})
        session._handle_action(make_action_event(
            command, True, output_path="/tmp/full main.js"
        ))
        session.listener.design_patch_exported.assert_called_once_with(
            True, ["done"], "/tmp/full main.js"
        )
        self.assertIsNone(session.busy_action)

    def test_gateway_profile_remove_command_and_result_refresh(self) -> None:
        session = self.console()
        session.listener = MagicMock()
        key = ("darwin", "9.9.9.1", "a" * 64)
        with patch.object(session, "_enqueue_refresh") as refresh:
            self.assertTrue(session.remove_gateway_profile(key, "digest-a"))
            command = session.commands.get_nowait()
            self.assertEqual(command[0], "remove_gateway_profile")
            self.assertEqual(
                command[3], {"key": key, "expected_digest": "digest-a"}
            )
            self.assertFalse(session.remove_gateway_profile(key, "digest-a"))
            session._handle_action(desktop_runtime.WorkerEvent(
                "action",
                command[1],
                command[2],
                {
                    "action": "remove_gateway_profile",
                    "ok": True,
                    "messages": ["removed"],
                    "process": None,
                    "health": None,
                },
            ))
            session.listener.gateway_profile_removed.assert_called_once_with(
                True, ["removed"]
            )
            refresh.assert_called_once_with(force_gateway=True)

            refresh.reset_mock()
            self.assertTrue(session.remove_gateway_profile(key, "digest-a"))
            failed_command = session.commands.get_nowait()
            session._handle_action(desktop_runtime.WorkerEvent(
                "action",
                failed_command[1],
                failed_command[2],
                {
                    "action": "remove_gateway_profile",
                    "ok": False,
                    "messages": ["changed"],
                    "process": None,
                    "health": None,
                },
            ))
            session.listener.gateway_profile_removed.assert_called_with(
                False, ["changed"]
            )
            refresh.assert_called_once_with(force_gateway=False)

    def test_failed_task_probe_keeps_last_rows_and_recovery_clears_notice(self) -> None:
        console = self.console()
        rows = [("old", "video", "h3", "运行中", "保留", "running")]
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

    def test_windows_restore_requires_design_closed(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        installation = SimpleNamespace(executable=Path("MiniMax Design.exe"))
        with (
            patch.object(desktop_runtime.sys, "platform", "win32"),
            patch.object(windows_gateway, "find_installation", return_value=installation),
            patch.object(windows_gateway, "design_processes", return_value={42: "token"}),
            patch.object(windows_gateway, "restore") as restore,
        ):
            worker._restore_design(1, 1)

        restore.assert_not_called()
        event = worker.events.get_nowait()
        self.assertFalse(event.payload["ok"])
        self.assertIn("请先完全退出 MiniMax Design", event.payload["messages"][0])

    def test_windows_restore_checks_processes_before_restore(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        installation = SimpleNamespace(executable=Path("MiniMax Design.exe"))
        with (
            patch.object(desktop_runtime.sys, "platform", "win32"),
            patch.object(windows_gateway, "find_installation", return_value=installation),
            patch.object(windows_gateway, "design_processes", return_value={}) as processes,
            patch.object(windows_gateway, "restore") as restore,
        ):
            worker._restore_design(1, 1)

        processes.assert_called_once_with(installation.executable)
        restore.assert_called_once_with(installation)
        event = worker.events.get_nowait()
        self.assertTrue(event.payload["ok"])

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
        self.assertEqual("", console.design_detail_text)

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

    def test_structured_proxy_log_categories(self) -> None:
        worker = desktop_runtime.ProxyWorker(queue.Queue(), queue.Queue())
        path = Path("stderr.log")
        worker.tracebacks = {path: False}
        records = {
            "cloud": (
                "2026-12-08 22:00:00,000 INFO h3-comfy-proxy: "
                "Design 云端转发 method=POST path=/api/v1/example "
                "reason=no_local_route status=200 duration_ms=12"
            ),
            "file": (
                "2026-12-08 22:00:01,000 INFO h3-comfy-proxy: "
                "Design 本地文件下载 method=GET path=/__proxy/files/file-1 status=200"
            ),
            "comfy": (
                "2026-12-08 22:00:02,000 INFO h3-comfy-proxy.comfy: "
                "ComfyUI API task_id=task-1 instance=http://comfy.test "
                "method=POST path=/prompt status=200 duration_ms=20"
            ),
            "accept": (
                "2026-12-08 22:00:03,000 INFO h3-comfy-proxy: "
                "Design 接管 method=POST path=/api/v2/video/generate task_id=task-1"
            ),
            "reject": (
                "2026-12-08 22:00:04,000 WARNING proxy.guards: "
                "Design 拒绝 method=POST path=/__proxy/health status=403 "
                "reason=请求来源不在允许列表中"
            ),
        }
        expectations = {
            "cloud": "[透传] ",
            "file": "[下载] ",
            "comfy": "[ComfyUI] ",
            "accept": "[接收] ",
            "reject": "[错误] ",
        }
        for name, line in records.items():
            with self.subTest(name=name):
                formatted = worker._format_proxy_log(path, "运行", line)
                self.assertEqual(formatted, expectations[name] + line + "\n")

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
        self.assertNotIn("tela", console.detail_secondary_text)
        self.assertTrue(any("指标：接收 2" in line for line in logs))
        self.assertEqual(console.last_metrics, (2, 0, 0, 0, 2, 0, 1))

    def test_show_health_formats_tela_nodes(self) -> None:
        console = self.console()
        health = {
            "tasks": 0,
            "active_tasks": 0,
            "comfyui": [],
            "instances": {},
            "preflight": {},
            "tela": {
                "enabled": True,
                "instances": {
                    "http://127.0.0.1:8765": {
                        "active": 1,
                        "capacity": 1,
                        "preflight": "passed",
                    },
                    "http://127.0.0.1:8766": {
                        "active": 0,
                        "capacity": 1,
                        "preflight": "failed",
                        "error": "model missing",
                    },
                    "http://127.0.0.1:8767": {
                        "active": 0,
                        "capacity": 1,
                        "preflight": "unknown",
                    },
                },
            },
        }
        desktop_runtime.ConsoleSession._show_health(
            console, health, desktop_runtime.HealthState(online=True)
        )
        self.assertIn(
            "tela 127.0.0.1:8765 1/1·通过", console.detail_secondary_text
        )
        self.assertIn(
            "127.0.0.1:8766 0/1·失败", console.detail_secondary_text
        )
        self.assertIn(
            "127.0.0.1:8767 0/1·未知", console.detail_secondary_text
        )

        health["tela"]["enabled"] = False
        desktop_runtime.ConsoleSession._show_health(
            console, health, desktop_runtime.HealthState(online=True)
        )
        self.assertIn("tela 关闭", console.detail_secondary_text)
        self.assertNotIn("8765", console.detail_secondary_text)

    def test_task_row_and_render_dedupes_unchanged(self) -> None:
        row = desktop_runtime.task_row(
            {
                "status": "failed",
                "kind": "video",
                "provider": "minimax_v3",
                "updated_at": 1700000000,
                "prompt": "原始提示",
                "params": "16:9 · 5s · 24fps",
                "error": "第一行\n第二行",
            }
        )
        self.assertEqual(row[1], "video")
        self.assertEqual(row[3], "失败")
        self.assertEqual(row[4], "第一行 第二行")
        self.assertEqual(row[5], "failed")
        self.assertEqual(row[6], "16:9 · 5s · 24fps")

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
                "params": "1:1 · 2K",
            }
        ]
        console._render_tasks(tasks)
        console._render_tasks(tasks)
        self.assertEqual(len(rendered), 1)
        self.assertEqual(rendered[0][0][4], "一只戴红围巾的猫")
        self.assertEqual(rendered[0][0][5], "success")
        self.assertEqual(rendered[0][0][6], "1:1 · 2K")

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

    def test_desktop_and_takeover_settings_do_not_require_restart(self) -> None:
        previous = desktop_runtime.DesktopSettings(
            ("http://127.0.0.1:8188",), "generated_files", True, True
        )
        updated = desktop_runtime.DesktopSettings(
            previous.comfyui_urls, previous.output_dir, False, False
        )
        console = self.console()
        console.settings = previous
        console.first_run = False
        console.desktop_ready = True
        console.restart_pending = False
        console.restart_after_stop = False
        console.stop_proxy = MagicMock()
        console.log_event = MagicMock()
        console.enqueue_refresh = MagicMock()

        console.settings_finished(updated, False)

        self.assertEqual(console.settings, updated)
        self.assertFalse(console.restart_pending)
        self.assertFalse(console.restart_after_stop)
        console.stop_proxy.assert_not_called()
        console.log_event.assert_called_with(
            "多角度接管设置已保存，对新任务立即生效，无需重启代理。"
        )

        storyboard_enabled = desktop_runtime.DesktopSettings(
            updated.comfyui_urls,
            updated.output_dir,
            updated.auto_start,
            updated.multi_shot_local,
            updated.relight_local,
            False,
        )
        console.settings = updated
        console.settings_finished(storyboard_enabled, False)

        self.assertEqual(console.settings, storyboard_enabled)
        console.log_event.assert_called_with(
            "Storyboard 接管设置已保存，对新任务立即生效，无需重启代理。"
        )

        current = replace(storyboard_enabled, panorama_local=True)
        for field, label in (
            ("redraw_local", "重绘"),
            ("erase_local", "擦除"),
            ("outpaint_local", "扩图"),
            ("enhance_local", "高清"),
            ("remove_background_local", "去背景"),
            ("panorama_local", "全景"),
            ("layer_local", "图层拆分"),
        ):
            changed = replace(current, **{field: False})
            console.settings = current
            console.settings_finished(changed, False)
            self.assertEqual(console.settings, changed)
            self.assertFalse(console.restart_pending)
            console.log_event.assert_called_with(
                f"{label}接管设置已保存，对新任务立即生效，无需重启代理。"
            )
            current = changed

    def test_tela_settings_require_proxy_restart(self) -> None:
        previous = desktop_runtime.default_desktop_settings(False)
        for field, value in (
            ("tela_enabled", True),
            ("tela_image_edit_enabled", True),
            ("tela_base_urls", ("http://127.0.0.1:8766",)),
            ("tela_model", "other-image-model"),
        ):
            with self.subTest(field=field):
                console = self.console()
                console.settings = previous
                console.first_run = False
                console.desktop_ready = True
                console.restart_pending = False
                console.restart_after_stop = False
                console.stop_proxy = MagicMock()
                console.log_event = MagicMock()
                console.enqueue_refresh = MagicMock()
                changed = replace(previous, **{field: value})

                console.settings_finished(changed, False)

                self.assertEqual(console.settings, changed)
                self.assertTrue(console.restart_pending)
                console.stop_proxy.assert_not_called()
                console.log_event.assert_called_with(
                    "桌面设置已保存；ComfyUI、生成目录或 tela 设置变更需要重启代理后生效。"
                )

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
            self.assertEqual(report["app_version"], desktop_runtime.APP_VERSION)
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
                Path(f"{stdout}.1"),
                Path(f"{stderr}.1"),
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
            root = Path(temp).resolve()
            logs = root / "logs"
            output = root / "output"
            output.mkdir(parents=True)
            state_db = root / "state.sqlite3"
            state_db.write_text("not-a-database", encoding="utf-8")
            locked = output / "comfy_file_locked.mp4"
            removed = output / "comfy_file_removed.mp4"
            locked.write_bytes(b"locked")
            removed.write_bytes(b"removed")
            journal = Path(f"{state_db}.clear-pending.json")
            journal.write_text(
                json.dumps({"version": 1, "paths": [str(locked), str(removed)]}),
                encoding="utf-8",
            )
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
                patch.object(
                    desktop_runtime,
                    "load_clear_journal",
                    wraps=desktop_runtime.load_clear_journal,
                ) as load_journal,
                patch.object(
                    desktop_runtime,
                    "save_clear_journal",
                    wraps=desktop_runtime.save_clear_journal,
                ) as save_journal,
                patch.object(Path, "unlink", new=unlink),
            ):
                worker._clear_artifacts(1, 1)

            event = worker.events.get_nowait()
            self.assertFalse(event.payload["ok"])
            self.assertFalse(state_db.exists())
            self.assertFalse(removed.exists())
            self.assertTrue(locked.exists())
            load_journal.assert_called_once_with(state_db, output_dir=output)
            self.assertEqual(save_journal.call_count, 2)
            for call in save_journal.call_args_list:
                self.assertEqual(call.args[0], state_db)
                self.assertEqual(call.kwargs, {"output_dir": output})
            self.assertEqual(load_clear_journal(state_db, output_dir=output), [locked.resolve()])
            payload = json.loads(journal.read_text(encoding="utf-8"))
            self.assertEqual(payload["version"], 2)
            self.assertEqual(payload["output_dir"], str(output.resolve()))
            self.assertEqual(payload["paths"], [str(locked.resolve())])
            self.assertIn("1 项删除失败", event.payload["messages"][0])

            resolved, failed = retry_clear_journal(state_db, output_dir=output)
            self.assertEqual((resolved, failed), (1, 0))
            self.assertFalse(locked.exists())
            self.assertEqual(load_clear_journal(state_db, output_dir=output), [])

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
                console.last_task_snapshot = [
                    ("old", "video", "h3", "已完成", "旧任务", "succeeded")
                ]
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
                    self.assertEqual(console.last_task_snapshot, [])
                    console.listener.logs_cleared.assert_called_once_with()
                    console.listener.tasks_changed.assert_called_once_with([])
                else:
                    self.assertEqual(console.last_task_snapshot[0][0], "old")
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
            with patch.dict(os.environ, {}, clear=True):
                with patch.object(runtime_paths.sys, "frozen", False, create=True):
                    default_runtime = runtime_paths.runtime_configuration()
            self.assertEqual(
                default_runtime.user_config_path, ROOT / "config.user.yaml"
            )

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

            explicit_user = Path(temp) / "custom-user.yaml"
            with patch.dict(
                os.environ,
                {"H3_PROXY_USER_CONFIG": str(explicit_user)},
            ):
                with patch.object(runtime_paths.sys, "frozen", False, create=True):
                    runtime = runtime_paths.runtime_configuration()
            self.assertEqual(runtime.user_config_path, explicit_user.resolve())

    def test_source_desktop_settings_are_used_by_reloaded_proxy_manager(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-source-user-config-") as temp:
            root = Path(temp).resolve()
            data_dir = root / "data"
            output_dir = root / "chosen-output"
            environ = {
                key: value
                for key, value in os.environ.items()
                if key not in {"H3_PROXY_CONFIG", "H3_PROXY_USER_CONFIG"}
            }
            environ["H3_PROXY_DATA_DIR"] = str(data_dir)
            with patch.dict(os.environ, environ, clear=True):
                with patch.object(runtime_paths.sys, "frozen", False, create=True):
                    runtime = runtime_paths.runtime_configuration()

            user_path = runtime.user_config_path or runtime.paths.user_config
            settings = desktop_runtime.DesktopSettings(
                comfyui_urls=("http://comfy.test:8188",),
                output_dir=str(output_dir),
                auto_start=False,
                tela_enabled=True,
                tela_image_edit_enabled=True,
                tela_base_urls=("http://tela.test:8765",),
                tela_model="test-image",
            )
            save_desktop_settings(user_path, settings)

            manager = WorkflowManager(
                runtime.config_path,
                user_config_path=runtime.user_config_path,
                storage_base_dir=runtime.storage_base_dir,
            )
            self.assertEqual(
                manager.config["comfyui"]["base_urls"], ["http://comfy.test:8188"]
            )
            self.assertEqual(
                manager.storage_path("output_dir", "generated_files"), output_dir
            )
            self.assertIs(manager.config["tela"]["enabled"], True)
            self.assertIs(manager.config["tela"]["image_edit_enabled"], True)
            self.assertEqual(
                manager.config["tela"]["base_urls"], ["http://tela.test:8765"]
            )
            self.assertEqual(manager.config["tela"]["model"], "test-image")
            self.assertEqual(runtime.user_config_path, data_dir / "config.user.yaml")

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
        self.assertEqual(
            popen.call_args.kwargs["env"][desktop_runtime.PROXY_MANAGED_LOGS_ENV], "1"
        )
        self.assertEqual(popen.call_args.kwargs["stdout"].mode, "wb")
        self.assertEqual(popen.call_args.kwargs["stderr"].mode, "wb")
        self.assertTrue(self.event(worker).payload["ok"])

    def test_owned_proxy_stop_uses_terminate_then_only_owned_kill(self) -> None:
        process = MagicMock(pid=42)
        process.poll.side_effect = [None, -15]
        process.wait.return_value = -15
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(desktop_runtime, "_proxy_listener_pid", side_effect=[42, 42, None]),
            patch.object(desktop_runtime, "_health", return_value=self.healthy(42)),
            patch.object(
                desktop_runtime,
                "_operating_process_start_token",
                side_effect=[123456789, 123456789, ProcessLookupError],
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
                desktop_runtime,
                "_operating_process_start_token",
                side_effect=[123456789, 123456789, ProcessLookupError],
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
            patch.object(desktop_runtime, "_proxy_listener_pid", side_effect=[42, 42, None]),
            patch.object(desktop_runtime, "_health", return_value=self.healthy()),
            patch.object(
                desktop_runtime,
                "_operating_process_start_token",
                side_effect=[123456789, 123456789, ProcessLookupError],
            ),
            patch.object(
                desktop_runtime.subprocess,
                "run",
                side_effect=AssertionError("不得调用 taskkill 或其他外部停止命令"),
            ) as run,
            patch.object(desktop_runtime, "request_proxy_shutdown") as shutdown,
        ):
            worker = self.worker()
            worker.process = process
            worker._stop_proxy(1, 1, 1)
        run.assert_not_called()
        shutdown.assert_called_once_with(123456789)
        process.terminate.assert_not_called()
        self.assertTrue(self.event(worker).payload["ok"])

    def test_windows_shutdown_http_errors_control_forced_fallback(self) -> None:
        for status, terminate_calls, expected_ok in ((404, 1, True), (403, 0, False)):
            with self.subTest(status=status):
                process = MagicMock(pid=42)
                process.poll.side_effect = [None, 0]
                process.wait.return_value = 0
                error = desktop_runtime.urllib.error.HTTPError(
                    "http://127.0.0.1:8787/__proxy/shutdown",
                    status,
                    "shutdown error",
                    {},
                    None,
                )
                with (
                    patch.object(desktop_runtime.sys, "platform", "win32"),
                    patch.object(
                        desktop_runtime,
                        "_proxy_listener_pid",
                        side_effect=[42, 42, None],
                    ),
                    patch.object(desktop_runtime, "_health", return_value=self.healthy()),
                    patch.object(
                        desktop_runtime,
                        "_operating_process_start_token",
                        side_effect=[123456789, 123456789, ProcessLookupError],
                    ),
                    patch.object(
                        desktop_runtime, "request_proxy_shutdown", side_effect=error
                    ),
                ):
                    worker = self.worker()
                    worker.process = process
                    worker._stop_proxy(1, 1, 1)
                self.assertEqual(process.terminate.call_count, terminate_calls)
                self.assertEqual(self.event(worker).payload["ok"], expected_ok)

    def test_source_python_launcher_adopts_only_verified_actual_listener(self) -> None:
        process = MagicMock(pid=1000)
        process.poll.return_value = None
        with (
            patch.object(desktop_runtime.sys, "platform", "darwin"),
            patch.object(
                desktop_runtime,
                "_proxy_listener_pid",
                side_effect=[None, 321, 321, 321, None],
            ),
            patch.object(desktop_runtime, "_health", return_value=self.healthy(321)),
            patch.object(
                desktop_runtime,
                "_operating_process_start_token",
                side_effect=[123456789, 123456789, 123456789, ProcessLookupError],
            ),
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

    def test_process_token_probe_distinguishes_missing_pid_from_failure(self) -> None:
        completed_missing = self.completed(returncode=1, stdout="", stderr="")
        with (
            patch.object(process_identity.sys, "platform", "darwin"),
            patch.object(process_identity.subprocess, "run", return_value=completed_missing),
        ):
            with self.assertRaises(ProcessLookupError):
                process_identity.process_start_token(42)

        completed_error = self.completed(returncode=1, stdout="", stderr="ps failed")
        with (
            patch.object(process_identity.sys, "platform", "darwin"),
            patch.object(process_identity.subprocess, "run", return_value=completed_error),
        ):
            with self.assertRaisesRegex(RuntimeError, "ps failed"):
                process_identity.process_start_token(42)

        with (
            patch.object(process_identity.sys, "platform", "win32"),
            patch.object(process_identity, "_OpenProcess", return_value=0, create=True),
            patch.object(process_identity.ctypes, "get_last_error", return_value=87, create=True),
        ):
            with self.assertRaises(ProcessLookupError):
                process_identity.process_start_token(42)

        with (
            patch.object(process_identity.sys, "platform", "win32"),
            patch.object(process_identity, "_OpenProcess", return_value=0, create=True),
            patch.object(process_identity.ctypes, "get_last_error", return_value=5, create=True),
        ):
            with self.assertRaisesRegex(RuntimeError, "Win32 错误 5"):
                process_identity.process_start_token(42)

    def test_windows_token_detects_exited_child_while_popen_is_retained(self) -> None:
        if sys.platform != "win32":
            self.skipTest("Windows 退出时间语义")
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        try:
            process.wait(timeout=10)
            with self.assertRaises(ProcessLookupError):
                process_identity.process_start_token(process.pid)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)

    def test_stop_owned_child_without_health_identity_is_allowed(self) -> None:
        process = MagicMock(pid=42)
        process.poll.return_value = None
        process.wait.return_value = 0
        worker = self.worker()
        worker.process = process
        worker.proxy_pid = 42
        with (
            patch.object(desktop_runtime, "_proxy_listener_pid", side_effect=[None, None]),
            patch.object(desktop_runtime, "_health") as health,
            patch.object(desktop_runtime, "_operating_process_start_token") as token,
        ):
            worker._stop_proxy(1, 1, 1)
        result = self.event(worker).payload
        self.assertTrue(result["ok"], result)
        process.terminate.assert_called_once_with()
        health.assert_not_called()
        token.assert_not_called()
        self.assertIsNone(worker.proxy_identity)

    def test_stop_without_listener_but_running_old_token_fails_closed(self) -> None:
        process = MagicMock(pid=42)
        process.poll.return_value = None
        process.wait.return_value = 0
        identity = desktop_runtime.ProxyIdentity(42, "instance", 123456789, 123.5, {})
        worker = self.worker()
        worker.process = process
        worker.proxy_pid = 42
        worker.proxy_identity = identity
        monotonic = patch.object(desktop_runtime.time, "monotonic", side_effect=[0, 0, 16])
        with (
            patch.object(desktop_runtime, "_proxy_listener_pid", return_value=None),
            patch.object(desktop_runtime, "_operating_process_start_token", return_value=123456789),
            patch.object(desktop_runtime.time, "sleep") as sleep,
            monotonic,
        ):
            worker._stop_proxy(1, 1, 1)
        result = self.event(worker).payload
        self.assertFalse(result["ok"])
        self.assertIn("尚未确认退出", "\n".join(result["messages"]))
        self.assertIs(worker.proxy_identity, identity)
        self.assertEqual(worker.proxy_pid, 42)
        sleep.assert_called()

    def test_stop_activity_counters_are_optional_but_invalid_values_block(self) -> None:
        health = {"active_tasks": 0}
        self.assertIsNone(desktop_runtime.proxy_stop_activity_reason(health))
        for key in ("inflight_requests", "active_workers"):
            with self.subTest(key=key, value=0):
                self.assertIsNone(
                    desktop_runtime.proxy_stop_activity_reason({**health, key: 0})
                )
            for value in (1, -1, True, "1", None):
                with self.subTest(key=key, value=value):
                    self.assertIsNotNone(
                        desktop_runtime.proxy_stop_activity_reason({**health, key: value})
                    )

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
            self.assertEqual(
                popen.call_args.kwargs["env"][desktop_runtime.PROXY_MANAGED_LOGS_ENV],
                "1",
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



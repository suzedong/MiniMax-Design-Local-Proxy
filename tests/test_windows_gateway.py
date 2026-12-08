from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import gateway_common  # noqa: E402
import windows_gateway as gateway  # noqa: E402


class WindowsGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="windows-gateway-tests-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.backup_root = self.root / "user-data" / "gateway-backup"
        self.record_path = self.root / "user-data" / "design.json"
        self.original = (
            b"const gateway = {cloudGateway:{baseUrl:(process.env.CLOUD_GATEWAY_BASE_URL??"
            b'"https://cloud.example")}};\n'
        )
        self.patched = self.original.replace(
            gateway.ORIGINAL.encode("utf-8"), gateway.PATCHED.encode("utf-8"), 1
        )
        self.assertNotEqual(self.original, self.patched)
        self.real_read_exe_version = gateway._read_exe_version
        for patcher in (
            patch.multiple(
                gateway,
                ORIGINAL_SHA256=gateway.sha256(self.original),
                PATCHED_SHA256=gateway.sha256(self.patched),
            ),
            patch.object(gateway, "_read_exe_version", return_value=gateway.SUPPORTED_BUILD),
            patch.object(gateway.sys, "platform", "win32"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.installation = self.make_installation(self.original)

    def make_installation(self, content: bytes) -> gateway.Installation:
        executable = (
            self.root
            / "client"
            / "Programs"
            / "MiniMax Design"
            / "current"
            / gateway.EXECUTABLE_NAME
        )
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.write_bytes(b"fake executable; version API is mocked")
        main_js = executable.parent / "resources" / "gateway" / "dist" / "main.js"
        main_js.parent.mkdir(parents=True, exist_ok=True)
        main_js.write_bytes(content)
        return gateway.inspect_installation(executable)

    def test_find_installation_uses_local_app_data_and_exact_version(self) -> None:
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "client")}):
            found = gateway.find_installation()
        self.assertEqual(found, self.installation)
        self.assertEqual(found.version, "4.0.20")
        self.assertEqual(found.build, "4.0.20.178")

    def test_inspection_rejects_unsupported_version(self) -> None:
        with patch.object(gateway, "_read_exe_version", return_value="4.0.19.176"):
            with self.assertRaisesRegex(gateway.GatewayError, "不支持的.*版本"):
                gateway.inspect_installation(self.installation.executable)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse(self.backup_root.exists())

    def test_inspection_rejects_unsupported_structure(self) -> None:
        executable = self.root / "elsewhere" / gateway.EXECUTABLE_NAME
        executable.parent.mkdir()
        executable.write_bytes(b"fake")
        with self.assertRaisesRegex(gateway.GatewayError, "安装结构"):
            gateway.inspect_installation(executable)

    def test_patch_rejects_unknown_hash_without_creating_backup(self) -> None:
        self.installation.gateway.write_bytes(b"unknown gateway")
        with self.assertRaisesRegex(gateway.GatewayError, "哈希不受支持"):
            gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), b"unknown gateway")
        self.assertFalse(self.backup_root.exists())

    def test_patch_rejects_duplicate_code_signature(self) -> None:
        duplicate = self.original + self.original
        self.installation.gateway.write_bytes(duplicate)
        with patch.multiple(
            gateway,
            ORIGINAL_SHA256=gateway.sha256(duplicate),
            PATCHED_SHA256="unused",
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "特征不唯一"):
                gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), duplicate)
        self.assertFalse(self.backup_root.exists())

    def test_patch_is_idempotent_and_preserves_original_backup(self) -> None:
        self.assertTrue(gateway.apply_patch(self.installation, self.backup_root))
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)
        backup, manifest_path = gateway._backup_paths(self.installation, self.backup_root)
        backup_mtime = backup.stat().st_mtime_ns
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        self.assertEqual(backup.read_bytes(), self.original)
        self.assertEqual(manifest["version"], gateway.SUPPORTED_VERSION)
        self.assertEqual(manifest["build"], gateway.SUPPORTED_BUILD)
        self.assertEqual(manifest["original_sha256"], gateway.ORIGINAL_SHA256)
        self.assertEqual(manifest["patched_sha256"], gateway.PATCHED_SHA256)
        self.assertNotEqual(backup.parent, self.installation.gateway.parent)

        self.assertFalse(gateway.apply_patch(self.installation, self.backup_root))
        self.assertEqual(backup.read_bytes(), self.original)
        self.assertEqual(backup.stat().st_mtime_ns, backup_mtime)
        self.assertEqual(manifest_path.read_bytes(), manifest_bytes)

    def test_corrupted_backup_blocks_idempotent_patch_and_restore(self) -> None:
        gateway.apply_patch(self.installation, self.backup_root)
        backup, _ = gateway._backup_paths(self.installation, self.backup_root)
        backup.write_bytes(b"corrupted")
        with self.assertRaisesRegex(gateway.GatewayError, "备份哈希校验失败"):
            gateway.apply_patch(self.installation, self.backup_root)
        with self.assertRaisesRegex(gateway.GatewayError, "备份哈希校验失败"):
            gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)
        self.assertEqual(backup.read_bytes(), b"corrupted")

    def test_restore_rejects_manifest_bound_to_another_build(self) -> None:
        gateway.apply_patch(self.installation, self.backup_root)
        _, manifest_path = gateway._backup_paths(self.installation, self.backup_root)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["build"] = "4.0.19.176"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(gateway.GatewayError, "元数据与当前客户端不匹配"):
            gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

    def test_patch_write_failure_after_replace_rolls_back(self) -> None:
        real_write = gateway_common.atomic_write
        failed = False

        def fail_after_patch(path: Path, data: bytes, mode: int = 0o600) -> None:
            nonlocal failed
            real_write(path, data, mode)
            if path == self.installation.gateway and data == self.patched and not failed:
                failed = True
                raise OSError("simulated post-write failure")

        with patch.object(gateway_common, "atomic_write", side_effect=fail_after_patch):
            with self.assertRaisesRegex(gateway.GatewayError, "已回滚原始文件"):
                gateway.apply_patch(self.installation, self.backup_root)
        self.assertTrue(failed)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        backup, _ = gateway._backup_paths(self.installation, self.backup_root)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_patch_write_denied_leaves_original_unchanged(self) -> None:
        real_write = gateway_common.atomic_write

        def deny_patch(path: Path, data: bytes, mode: int = 0o600) -> None:
            if path == self.installation.gateway and data == self.patched:
                raise PermissionError("simulated denial")
            real_write(path, data, mode)

        with patch.object(gateway_common, "atomic_write", side_effect=deny_patch):
            with self.assertRaisesRegex(gateway.GatewayError, "原始文件未改变"):
                gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)

    def test_restore_is_atomic_idempotent_and_verifies_original_hash(self) -> None:
        gateway.apply_patch(self.installation, self.backup_root)
        self.assertTrue(gateway.restore(self.installation, self.backup_root))
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertEqual(
            gateway.sha256(self.installation.gateway.read_bytes()),
            gateway.ORIGINAL_SHA256,
        )
        self.assertFalse(gateway.restore(self.installation, self.backup_root))
        backup, _ = gateway._backup_paths(self.installation, self.backup_root)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_restore_reports_post_write_readback_failure(self) -> None:
        gateway.apply_patch(self.installation, self.backup_root)
        real_write = gateway_common.atomic_write
        real_read = gateway_common.read_gateway
        restored = False

        def write_and_mark(path: Path, data: bytes, mode: int = 0o600) -> None:
            nonlocal restored
            real_write(path, data, mode)
            if path == self.installation.gateway and data == self.original:
                restored = True

        def fail_readback(spec: gateway.PatchSpec):
            if restored:
                raise OSError("simulated readback failure")
            return real_read(spec)

        with (
            patch.object(gateway_common, "atomic_write", side_effect=write_and_mark),
            patch.object(gateway_common, "read_gateway", side_effect=fail_readback),
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "回读复核失败"):
                gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)

    def test_process_enumeration_excludes_children_and_other_installations(self) -> None:
        entries = [
            gateway.ProcessEntry(10, 4, gateway.EXECUTABLE_NAME),
            gateway.ProcessEntry(11, 10, gateway.EXECUTABLE_NAME),
            gateway.ProcessEntry(12, 11, gateway.EXECUTABLE_NAME),
            gateway.ProcessEntry(20, 4, gateway.EXECUTABLE_NAME),
            gateway.ProcessEntry(30, 4, "python.exe"),
        ]
        other = self.root / "other" / gateway.EXECUTABLE_NAME
        details = {
            10: (str(self.installation.executable), 1010),
            11: (str(self.installation.executable), 1011),
            12: (str(self.installation.executable), 1012),
            20: (str(other), 1020),
        }
        with (
            patch.object(gateway, "_enumerate_processes", return_value=entries),
            patch.object(gateway, "_process_details", side_effect=lambda pid: details[pid]),
        ):
            processes = gateway.design_processes(self.installation.executable)
        self.assertEqual(processes, {10: 1010})

    def test_launch_uses_popen_environment_and_real_filetime_record(self) -> None:
        token = gateway.WINDOWS_EPOCH_OFFSET_100NS + 1_700_000_000 * 10_000_000 + 1_234_567
        process = MagicMock(pid=2468, _handle=777)
        process.poll.return_value = None
        clock = [100.0]

        def advance(seconds: float) -> None:
            clock[0] += seconds

        with (
            patch.dict(os.environ, {"ELECTRON_RUN_AS_NODE": "1"}),
            patch.object(gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(
                gateway,
                "design_processes",
                side_effect=[{}, {}, {2468: token}],
            ),
            patch.object(gateway, "_process_start_filetime", return_value=token) as start_time,
            patch.object(gateway.subprocess, "Popen", return_value=process) as popen,
            patch.object(gateway.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(gateway.time, "sleep", side_effect=advance),
        ):
            pid = gateway.launch(
                self.installation,
                self.backup_root,
                self.record_path,
                launch_source="console",
            )
        self.assertEqual(pid, 2468)
        start_time.assert_called_once_with(2468, 777)
        self.assertGreaterEqual(clock[0], 100.0 + gateway.LAUNCH_STABILITY_SECONDS)
        self.assertEqual(popen.call_args.args[0], [str(self.installation.executable)])
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.installation.app))
        environment = popen.call_args.kwargs["env"]
        self.assertNotIn("ELECTRON_RUN_AS_NODE", environment)
        self.assertEqual(environment["CLOUD_GATEWAY_BASE_URL"], gateway.PROXY_URL)
        self.assertEqual(environment["HILO_LOCAL_CLOUD_GATEWAY_BASE_URL"], gateway.PROXY_URL)
        record = json.loads(self.record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["pid"], 2468)
        self.assertEqual(record["process_start_filetime"], token)
        self.assertEqual(record["process_start_token"], str(token))
        self.assertEqual(record["started_at"], gateway._filetime_iso(token))
        self.assertEqual(record["platform"], "win32")
        self.assertEqual(record["launch_source"], "console")

    def test_early_exit_reports_code_and_restores_gateway(self) -> None:
        token = gateway.WINDOWS_EPOCH_OFFSET_100NS + 1_700_000_000 * 10_000_000
        process = MagicMock(pid=2468, _handle=777)
        process.poll.return_value = 1
        with (
            patch.object(gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(gateway, "design_processes", side_effect=[{}, {}, {}]),
            patch.object(gateway, "_process_start_filetime", return_value=token),
            patch.object(gateway.subprocess, "Popen", return_value=process),
            patch.object(gateway.time, "monotonic", return_value=100.0),
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "退出码 1"):
                gateway.launch(self.installation, self.backup_root, self.record_path)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse(self.record_path.exists())

    def test_identity_mismatch_errors_and_restores_gateway(self) -> None:
        token = gateway.WINDOWS_EPOCH_OFFSET_100NS + 1_700_000_000 * 10_000_000
        process = MagicMock(pid=2468, _handle=777)
        process.poll.return_value = None
        clock = [100.0]

        def advance(seconds: float) -> None:
            clock[0] += seconds

        with (
            patch.object(gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(gateway, "design_processes", side_effect=[{}, {}, {}, {}]),
            patch.object(gateway, "_process_start_filetime", return_value=token),
            patch.object(gateway.subprocess, "Popen", return_value=process),
            patch.object(gateway.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(gateway.time, "sleep", side_effect=advance),
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "身份复核失败"):
                gateway.launch(self.installation, self.backup_root, self.record_path)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse(self.record_path.exists())

    def test_restore_failure_after_early_exit_is_reported(self) -> None:
        token = gateway.WINDOWS_EPOCH_OFFSET_100NS + 1_700_000_000 * 10_000_000
        process = MagicMock(pid=2468, _handle=777)
        process.poll.return_value = 3
        with (
            patch.object(gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(gateway, "design_processes", side_effect=[{}, {}, {}]),
            patch.object(gateway, "_process_start_filetime", return_value=token),
            patch.object(gateway.subprocess, "Popen", return_value=process),
            patch.object(gateway.time, "monotonic", return_value=100.0),
            patch.object(
                gateway, "restore", side_effect=gateway.GatewayError("disk busy")
            ),
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "自动恢复也失败"):
                gateway.launch(self.installation, self.backup_root, self.record_path)
        self.assertFalse(self.record_path.exists())

    def test_popen_failure_restores_only_when_no_client_process_exists(self) -> None:
        with (
            patch.object(gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(gateway, "design_processes", side_effect=[{}, {}, {}]),
            patch.object(gateway.subprocess, "Popen", side_effect=OSError("simulated launch failure")),
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "已恢复原始网关文件"):
                gateway.launch(self.installation, self.backup_root, self.record_path)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse(self.record_path.exists())

    def test_popen_failure_does_not_restore_if_client_may_be_running(self) -> None:
        with (
            patch.object(gateway, "check_proxy_health", return_value={"status": "ok"}),
            patch.object(gateway, "design_processes", side_effect=[{}, {}, {2468: 1010}]),
            patch.object(gateway.subprocess, "Popen", side_effect=OSError("simulated launch failure")),
            patch.object(gateway, "restore") as restore,
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "客户端已启动"):
                gateway.launch(self.installation, self.backup_root, self.record_path)
        restore.assert_not_called()
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

    def test_proxy_health_requires_current_project_and_installation_identity(self) -> None:
        health = {
            "status": "ok",
            "project_id": gateway.PROJECT_ID,
            "instance_id": gateway.RUNTIME.paths.instance_id,
        }
        response = MagicMock()
        response.__enter__.return_value = response
        with (
            patch.object(gateway_common.urllib.request, "urlopen", return_value=response),
            patch.object(gateway_common.json, "load", return_value=health),
        ):
            self.assertEqual(gateway.check_proxy_health(), health)

        for field in ("project_id", "instance_id"):
            with self.subTest(field=field):
                invalid = dict(health)
                invalid[field] = "different-instance"
                with (
                    patch.object(
                        gateway_common.urllib.request, "urlopen", return_value=response
                    ),
                    patch.object(gateway_common.json, "load", return_value=invalid),
                ):
                    with self.assertRaisesRegex(gateway.GatewayError, "当前安装实例"):
                        gateway.check_proxy_health()

    def test_health_failure_happens_before_patch_or_process_creation(self) -> None:
        with (
            patch.object(gateway, "check_proxy_health", side_effect=gateway.GatewayError("offline")),
            patch.object(gateway, "apply_patch") as apply_patch,
            patch.object(gateway.subprocess, "Popen") as popen,
        ):
            with self.assertRaisesRegex(gateway.GatewayError, "offline"):
                gateway.launch(self.installation, self.backup_root, self.record_path)
        apply_patch.assert_not_called()
        popen.assert_not_called()
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)

    def test_non_windows_import_does_not_require_windll(self) -> None:
        script = (
            "import ctypes, sys; "
            "sys.platform = 'linux'; "
            "ctypes.__dict__.pop('WinDLL', None); "
            "import windows_gateway"
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            env=dict(os.environ, PYTHONPATH=str(SRC)),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_non_windows_platform_has_clear_error(self) -> None:
        with patch.object(gateway.sys, "platform", "linux"):
            with self.assertRaisesRegex(gateway.GatewayError, "仅支持 Windows"):
                self.real_read_exe_version(self.installation.executable)

    def test_restore_command_line_uses_injected_fake_installation(self) -> None:
        with (
            patch.object(gateway, "find_installation", return_value=self.installation),
            patch.object(gateway, "design_processes", return_value={}),
            patch.object(gateway, "restore", return_value=False) as restore,
        ):
            self.assertEqual(gateway.main(["--restore"]), 0)
        restore.assert_called_once_with(self.installation)


if __name__ == "__main__":
    unittest.main()

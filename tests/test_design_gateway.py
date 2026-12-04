from __future__ import annotations

import json
import os
import plistlib
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from proxy_state_support import design_gateway, gateway_common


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
        real_write = gateway_common.atomic_write
        failed = False

        def fail_after_patch(path: Path, data: bytes, mode: int = 0o600) -> None:
            nonlocal failed
            real_write(path, data, mode)
            if path == self.installation.gateway and data == self.patched and not failed:
                failed = True
                raise OSError("simulated write verification failure")

        with patch.object(gateway_common, "atomic_write", side_effect=fail_after_patch):
            with self.assertRaisesRegex(design_gateway.GatewayError, "已回滚"):
                design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertTrue(failed)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        backup, _ = design_gateway._backup_paths(self.installation, self.backup_root)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_unwritable_patch_reports_unchanged_original(self) -> None:
        real_write = gateway_common.atomic_write

        def deny_patch(path: Path, data: bytes, mode: int = 0o600) -> None:
            if path == self.installation.gateway and data == self.patched:
                raise PermissionError("operation not permitted")
            real_write(path, data, mode)

        with patch.object(gateway_common, "atomic_write", side_effect=deny_patch):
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

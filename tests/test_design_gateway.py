from __future__ import annotations

import io
import json
import os
import plistlib
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from proxy_state_support import design_gateway, gateway_common

import gateway_profiles


class DesignGatewayTests(TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="h3-design-gateway-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.backup_root = self.root / "backup"
        self.original = (
            b'const before = "original";\n'
            + design_gateway.ORIGINAL.encode("utf-8")
            + b"\n"
            + design_gateway.DAG_ESTIMATES_ORIGINAL.encode("utf-8")
            + b'\nconst after = "unchanged";\n'
        )
        self.patched = self.original.replace(
            design_gateway.ORIGINAL.encode("utf-8"),
            design_gateway.PATCHED.encode("utf-8"),
            1,
        ).replace(
            design_gateway.DAG_ESTIMATES_ORIGINAL.encode("utf-8"),
            design_gateway.DAG_ESTIMATES_PATCHED.encode("utf-8"),
            1,
        )
        self.original_sha256 = design_gateway.sha256(self.original)
        self.patched_sha256 = design_gateway.sha256(self.patched)
        self.profile_path = self.root / "gateway-profiles.user.json"
        profile_path = patch.object(
            design_gateway, "USER_PROFILE_PATH", self.profile_path
        )
        profile_path.start()
        self.addCleanup(profile_path.stop)
        self.write_test_profile()
        self.installation = self.make_installation(self.original)

    def write_test_profile(
        self,
        *,
        original_content: bytes | None = None,
        patched_content: bytes | None = None,
    ) -> None:
        original = self.original if original_content is None else original_content
        patched = self.patched if patched_content is None else patched_content
        profile = gateway_profiles.GatewayProfile(
            platform=design_gateway.PLATFORM,
            version="4.0.19",
            build="4.0.19.176",
            transform_id=gateway_common.TRANSFORM_CLOUD_GATEWAY_ENV_V1,
            original_sha256=design_gateway.sha256(original),
            patched_sha256=design_gateway.sha256(patched),
        )
        self.profile_path.write_text(
            json.dumps({
                "schema_version": 1,
                "profiles": [profile.to_document_entry()],
            }),
            encoding="utf-8",
        )

    def write_variant_profiles(self, originals: list[bytes]) -> None:
        entries = []
        for original in originals:
            patched = original.replace(
                design_gateway.ORIGINAL.encode("utf-8"),
                design_gateway.PATCHED.encode("utf-8"),
                1,
            ).replace(
                design_gateway.DAG_ESTIMATES_ORIGINAL.encode("utf-8"),
                design_gateway.DAG_ESTIMATES_PATCHED.encode("utf-8"),
                1,
            )
            profile = gateway_profiles.GatewayProfile(
                platform=design_gateway.PLATFORM,
                version="4.0.19",
                build="4.0.19.176",
                transform_id=gateway_common.TRANSFORM_CLOUD_GATEWAY_ENV_V1,
                original_sha256=design_gateway.sha256(original),
                patched_sha256=design_gateway.sha256(patched),
            )
            entries.append(profile.to_document_entry())
        self.profile_path.write_text(
            json.dumps({"schema_version": 1, "profiles": entries}),
            encoding="utf-8",
        )

    def _current_backup_paths(
        self, original_sha256: str | None = None
    ) -> tuple[Path, Path]:
        return gateway_common.backup_paths(
            self.installation.version,
            self.installation.build,
            self.backup_root,
            self.original_sha256 if original_sha256 is None else original_sha256,
        )

    def _legacy_backup_paths(self) -> tuple[Path, Path]:
        return gateway_common.backup_paths(
            self.installation.version, self.installation.build, self.backup_root
        )

    def _move_backup_to_legacy(self, original_sha256: str) -> None:
        hashed_backup, hashed_manifest = self._current_backup_paths(original_sha256)
        legacy_backup, legacy_manifest = self._legacy_backup_paths()
        legacy_backup.parent.mkdir(parents=True, exist_ok=True)
        hashed_backup.replace(legacy_backup)
        hashed_manifest.replace(legacy_manifest)

    def make_installation(self, gateway_content: bytes) -> design_gateway.Installation:
        app = self.root / "MiniMax Design.app"
        contents = app / "Contents"
        contents.mkdir(parents=True)
        info = {
            "CFBundleShortVersionString": "4.0.19",
            "CFBundleVersion": "4.0.19.176",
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

    def test_inspection_accepts_migrated_versions_and_rejects_unknown(self) -> None:
        self.assertEqual(
            (self.installation.version, self.installation.build),
            ("4.0.19", "4.0.19.176"),
        )
        info_path = self.installation.app / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "4.0.18"
        info["CFBundleVersion"] = "4.0.18.174"
        info_path.write_bytes(plistlib.dumps(info))
        accepted = design_gateway.inspect_installation(self.installation.app)
        self.assertEqual((accepted.version, accepted.build), ("4.0.18", "4.0.18.174"))

        info["CFBundleShortVersionString"] = "4.0.20"
        info["CFBundleVersion"] = "4.0.20.178"
        info_path.write_bytes(plistlib.dumps(info))
        accepted = design_gateway.inspect_installation(self.installation.app)
        self.assertEqual((accepted.version, accepted.build), ("4.0.20", "4.0.20.178"))

        info["CFBundleShortVersionString"] = "4.0.17"
        info["CFBundleVersion"] = "4.0.17.170"
        info_path.write_bytes(plistlib.dumps(info))
        with self.assertRaisesRegex(design_gateway.GatewayError, "不支持的.*版本"):
            design_gateway.inspect_installation(self.installation.app)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse(self.backup_root.exists())

    def test_detect_reports_ready_mismatch_and_invalid_backup(self) -> None:
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        self.assertEqual(status.file_state, "original_ready")
        self.assertEqual(status.backup_state, "not_needed")
        self.assertEqual(status.profile_source, "local")
        self.assertTrue(status.can_launch)
        self.assertFalse(status.can_restore)

        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        self.assertEqual(status.file_state, "patched_ready")
        self.assertEqual(status.backup_state, "available")
        self.assertTrue(status.can_restore)
        self.assertEqual(status.to_dict()["schema_version"], 1)

        backup, manifest_path = self._current_backup_paths()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["build"] = "4.0.18.174"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        self.assertEqual(status.backup_state, "mismatch")
        self.assertFalse(status.can_restore)
        with self.assertRaisesRegex(design_gateway.GatewayError, "不匹配"):
            design_gateway.restore(self.installation, self.backup_root)

        manifest["build"] = self.installation.build
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        backup.write_bytes(b"corrupt")
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        self.assertEqual(status.backup_state, "invalid")
        self.assertFalse(status.can_restore)
        with self.assertRaisesRegex(design_gateway.GatewayError, "哈希校验失败"):
            design_gateway.restore(self.installation, self.backup_root)

    def test_detect_reuses_unchanged_file_cache_only_when_signature_matches(self) -> None:
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        original_resolve_file = gateway_common.GatewayStatusResolver.resolve_file
        with patch.object(
            gateway_common.GatewayStatusResolver,
            "resolve_file",
            autospec=True,
            wraps=original_resolve_file,
        ) as resolve_file:
            cached = design_gateway.detect_gateway_state(
                self.installation.app, self.backup_root, cached=status
            )
            self.assertIs(cached, status)
            resolve_file.assert_not_called()

            stat = self.installation.gateway.stat()
            os.utime(
                self.installation.gateway,
                ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
            )
            changed = design_gateway.detect_gateway_state(
                self.installation.app, self.backup_root, cached=status
            )
            self.assertIsNot(changed, status)
            resolve_file.assert_called_once()

    def test_detect_fails_closed_for_unknown_file_build_and_installation(self) -> None:
        missing = design_gateway.detect_gateway_state(
            self.root / "Missing.app", self.backup_root
        )
        self.assertEqual(missing.file_state, "not_installed")
        self.assertFalse(missing.can_launch)

        self.installation.gateway.write_bytes(b"unknown gateway")
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        self.assertEqual(status.file_state, "unknown_file")
        self.assertEqual(status.backup_state, "missing")
        self.assertFalse(status.can_launch)
        with self.assertRaisesRegex(design_gateway.GatewayError, "哈希不受支持"):
            design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertFalse(self.backup_root.exists())

        self.installation.gateway.write_bytes(self.original)
        info_path = self.installation.app / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "9.9.9"
        info["CFBundleVersion"] = "9.9.9.999"
        info_path.write_bytes(plistlib.dumps(info))
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        self.assertEqual(status.file_state, "unsupported_build")
        self.assertFalse(status.can_launch)

        info_path.write_bytes(b"not a plist")
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        self.assertEqual(status.file_state, "check_failed")

    def test_inspect_cli_prints_stable_json(self) -> None:
        status = design_gateway.detect_gateway_state(
            self.installation.app, self.backup_root
        )
        output = io.StringIO()
        with (
            patch.object(design_gateway.sys, "platform", "darwin"),
            patch.object(design_gateway, "detect_gateway_state", return_value=status) as detect,
            redirect_stdout(output),
        ):
            result = design_gateway.main(["--inspect-gateway"])
        self.assertEqual(result, 0)
        detect.assert_called_once_with()
        self.assertEqual(json.loads(output.getvalue()), status.to_dict())

    def test_operation_rechecks_version_and_original_restore_needs_no_backup(self) -> None:
        self.assertFalse(
            design_gateway.restore(self.installation, self.backup_root)
        )
        self.assertFalse(self.backup_root.exists())

        info_path = self.installation.app / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "4.0.18"
        info["CFBundleVersion"] = "4.0.18.174"
        info_path.write_bytes(plistlib.dumps(info))
        with self.assertRaisesRegex(design_gateway.GatewayError, "操作前发生变化"):
            design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertFalse(self.backup_root.exists())

    def test_patch_is_idempotent_and_never_overwrites_original_backup(self) -> None:
        gateway = self.installation.gateway
        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        self.assertEqual(gateway.read_bytes(), self.patched)
        if os.name != "nt":
            self.assertEqual(gateway.stat().st_mode & 0o777, 0o640)
        backup, manifest = self._current_backup_paths()
        original_stat = backup.stat()
        manifest_bytes = manifest.read_bytes()
        self.assertEqual(backup.read_bytes(), self.original)

        self.assertFalse(design_gateway.apply_patch(self.installation, self.backup_root))
        self.assertEqual(backup.read_bytes(), self.original)
        self.assertEqual(backup.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.assertEqual(manifest.read_bytes(), manifest_bytes)

    def test_same_build_original_variants_have_isolated_backups(self) -> None:
        original_b = self.original + b"// variant-b\n"
        hash_b = design_gateway.sha256(original_b)
        self.write_variant_profiles([self.original, original_b])

        design_gateway.apply_patch(self.installation, self.backup_root)
        backup_a, manifest_a = self._current_backup_paths()
        self.assertTrue(design_gateway.restore(self.installation, self.backup_root))

        self.installation.gateway.write_bytes(original_b)
        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        backup_b, manifest_b = self._current_backup_paths(hash_b)

        self.assertEqual(backup_a.read_bytes(), self.original)
        self.assertEqual(backup_b.read_bytes(), original_b)
        self.assertNotEqual(backup_a.parent, backup_b.parent)
        self.assertEqual(json.loads(manifest_a.read_text())["original_sha256"], self.original_sha256)
        self.assertEqual(json.loads(manifest_b.read_text())["original_sha256"], hash_b)
        legacy_backup, legacy_manifest = self._legacy_backup_paths()
        self.assertFalse(legacy_backup.exists())
        self.assertFalse(legacy_manifest.exists())

        self.assertTrue(design_gateway.restore(self.installation, self.backup_root))
        self.assertEqual(self.installation.gateway.read_bytes(), original_b)
        self.assertEqual(backup_a.read_bytes(), self.original)

    def test_legacy_flat_backup_restores_in_place_without_migration(self) -> None:
        design_gateway.apply_patch(self.installation, self.backup_root)
        self._move_backup_to_legacy(self.original_sha256)
        hashed_backup, hashed_manifest = self._current_backup_paths()
        legacy_backup, legacy_manifest = self._legacy_backup_paths()
        self.assertFalse(hashed_backup.exists())
        self.assertFalse(hashed_manifest.exists())

        self.assertTrue(design_gateway.restore(self.installation, self.backup_root))
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertTrue(legacy_backup.exists())
        self.assertTrue(legacy_manifest.exists())

        backup_stat = legacy_backup.stat()
        manifest_bytes = legacy_manifest.read_bytes()
        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        self.assertEqual(legacy_backup.stat().st_mtime_ns, backup_stat.st_mtime_ns)
        self.assertEqual(legacy_manifest.read_bytes(), manifest_bytes)
        self.assertFalse(hashed_backup.exists())
        self.assertFalse(hashed_manifest.exists())

    def test_legacy_flat_manifest_missing_identity_field_is_rejected(self) -> None:
        design_gateway.apply_patch(self.installation, self.backup_root)
        self._move_backup_to_legacy(self.original_sha256)
        _, legacy_manifest = self._legacy_backup_paths()
        manifest = json.loads(legacy_manifest.read_text(encoding="utf-8"))
        del manifest["original_sha256"]
        legacy_manifest.write_text(json.dumps(manifest), encoding="utf-8")

        with self.assertRaisesRegex(design_gateway.GatewayError, "缺少必要字段"):
            design_gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

    def _switch_to_unknown_build(self) -> None:
        info_path = self.installation.app / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "4.0.22"
        info["CFBundleVersion"] = "4.0.22.999"
        info_path.write_bytes(plistlib.dumps(info))

    def test_apply_rechecks_build_after_backup_before_write(self) -> None:
        original_ensure_backup = gateway_common.ensure_backup

        def switch_after_backup(*args, **kwargs):
            result = original_ensure_backup(*args, **kwargs)
            self._switch_to_unknown_build()
            return result

        with patch.object(
            gateway_common, "ensure_backup", side_effect=switch_after_backup
        ):
            with self.assertRaisesRegex(
                design_gateway.GatewayError, "restore_blocked_upgrade"
            ):
                design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)

    def test_restore_rechecks_build_after_backup_validation_before_write(self) -> None:
        design_gateway.apply_patch(self.installation, self.backup_root)
        original_validate_backup = gateway_common.validate_backup

        def switch_after_validation(*args, **kwargs):
            result = original_validate_backup(*args, **kwargs)
            self._switch_to_unknown_build()
            return result

        with patch.object(
            gateway_common, "validate_backup", side_effect=switch_after_validation
        ):
            with self.assertRaisesRegex(
                design_gateway.GatewayError, "restore_blocked_upgrade"
            ):
                design_gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

    def test_replace_candidate_rechecks_build_before_write(self) -> None:
        candidate = gateway_common.PatchCandidate(
            platform=design_gateway.PLATFORM,
            version=self.installation.version,
            build=self.installation.build,
            app=self.installation.app,
            executable=self.installation.executable,
            gateway=self.installation.gateway,
            original_sha256=self.original_sha256,
            patched_sha256=self.patched_sha256,
        )
        original_ensure_backup = gateway_common.ensure_backup

        def switch_after_backup(*args, **kwargs):
            result = original_ensure_backup(*args, **kwargs)
            self._switch_to_unknown_build()
            return result

        with (
            patch.object(design_gateway, "_find_application", return_value=self.installation.app),
            patch.object(design_gateway, "design_processes", return_value={}),
            patch.object(
                gateway_common, "ensure_backup", side_effect=switch_after_backup
            ),
        ):
            with self.assertRaisesRegex(
                design_gateway.GatewayError, "restore_blocked_upgrade"
            ):
                design_gateway.replace_candidate(candidate, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)

    def test_other_legacy_hash_preserves_flat_and_allows_current_hash_dir(self) -> None:
        original_b = self.original + b"// variant-b\n"
        patched_b = original_b.replace(
            design_gateway.ORIGINAL.encode("utf-8"),
            design_gateway.PATCHED.encode("utf-8"),
            1,
        ).replace(
            design_gateway.DAG_ESTIMATES_ORIGINAL.encode("utf-8"),
            design_gateway.DAG_ESTIMATES_PATCHED.encode("utf-8"),
            1,
        )
        hash_b = design_gateway.sha256(original_b)
        self.write_variant_profiles([self.original, original_b])
        design_gateway.apply_patch(self.installation, self.backup_root)
        self._move_backup_to_legacy(self.original_sha256)
        legacy_backup, legacy_manifest = self._legacy_backup_paths()
        legacy_bytes = (legacy_backup.read_bytes(), legacy_manifest.read_bytes())

        self.installation.gateway.write_bytes(original_b)
        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        backup_b, manifest_b = self._current_backup_paths(hash_b)
        self.assertEqual(backup_b.read_bytes(), original_b)
        self.assertEqual(
            json.loads(manifest_b.read_text())["original_sha256"], hash_b
        )
        self.assertEqual(legacy_backup.read_bytes(), legacy_bytes[0])
        self.assertEqual(legacy_manifest.read_bytes(), legacy_bytes[1])

        backup_b.unlink()
        manifest_b.unlink()
        with self.assertRaisesRegex(design_gateway.GatewayError, "不匹配"):
            design_gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), patched_b)
        self.assertEqual(legacy_backup.read_bytes(), legacy_bytes[0])

    def test_invalid_current_hash_backup_cannot_use_legacy_or_be_overwritten(self) -> None:
        design_gateway.apply_patch(self.installation, self.backup_root)
        backup, manifest_path = self._current_backup_paths()
        legacy_backup, legacy_manifest = self._legacy_backup_paths()
        legacy_backup.parent.mkdir(parents=True, exist_ok=True)
        legacy_backup.write_bytes(backup.read_bytes())
        legacy_manifest.write_bytes(manifest_path.read_bytes())
        backup.write_bytes(b"corrupted-current-backup")

        with self.assertRaisesRegex(design_gateway.GatewayError, "备份哈希校验失败"):
            design_gateway.apply_patch(self.installation, self.backup_root)
        with self.assertRaisesRegex(design_gateway.GatewayError, "备份哈希校验失败"):
            design_gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

        self.installation.gateway.write_bytes(self.original)
        with self.assertRaisesRegex(design_gateway.GatewayError, "备份哈希校验失败"):
            design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertEqual(backup.read_bytes(), b"corrupted-current-backup")
        self.assertEqual(legacy_backup.read_bytes(), self.original)

        backup.write_bytes(self.original)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        del manifest["original_sha256"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(design_gateway.GatewayError, "缺少必要字段"):
            design_gateway.apply_patch(self.installation, self.backup_root)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_backup_lookup_never_scans_another_build(self) -> None:
        spec = design_gateway._patch_spec(self.installation, self.backup_root)
        other_backup, other_manifest = gateway_common.backup_paths(
            spec.version, "other-build", self.backup_root, spec.original_sha256
        )
        other_backup.parent.mkdir(parents=True)
        other_backup.write_bytes(self.original)
        other_manifest.write_text(json.dumps(spec.manifest), encoding="utf-8")

        self.installation.gateway.write_bytes(self.patched)
        with self.assertRaisesRegex(design_gateway.GatewayError, "备份不存在"):
            design_gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

        self.installation.gateway.write_bytes(self.original)
        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        current_backup, current_manifest = self._current_backup_paths()
        self.assertEqual(current_backup.read_bytes(), self.original)
        self.assertTrue(current_manifest.exists())
        self.assertEqual(other_backup.read_bytes(), self.original)
        self.assertEqual(json.loads(other_manifest.read_text()), spec.manifest)

    def test_patch_rejects_duplicate_signature_without_writing_backup(self) -> None:
        duplicate = self.original + self.original
        self.installation.gateway.write_bytes(duplicate)
        self.write_test_profile(original_content=duplicate)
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
        backup, _ = self._current_backup_paths()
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
        _, manifest_path = self._current_backup_paths()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["build"] = "older-build"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(design_gateway.GatewayError, "不匹配"):
            design_gateway.restore(self.installation, self.backup_root)
        self.assertEqual(self.installation.gateway.read_bytes(), self.patched)

        manifest["build"] = "4.0.19.176"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertTrue(design_gateway.restore(self.installation, self.backup_root))
        self.assertEqual(self.installation.gateway.read_bytes(), self.original)
        self.assertEqual(
            design_gateway.sha256(self.installation.gateway.read_bytes()),
            self.original_sha256,
        )
        self.assertFalse(design_gateway.restore(self.installation, self.backup_root))

    def test_launch_allows_missing_backup_and_writes_record(self) -> None:
        self.assertTrue(design_gateway.apply_patch(self.installation, self.backup_root))
        backup, manifest_path = self._current_backup_paths()
        backup.unlink()
        manifest_path.unlink()
        with self.assertRaisesRegex(design_gateway.GatewayError, "备份不存在"):
            design_gateway.apply_patch(self.installation, self.backup_root)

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
        self.assertIn(f"HILO_VIBE_BASE_URL={design_gateway.PROXY_URL}", command)
        saved = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual(saved["pid"], 4321)
        self.assertEqual(saved["process_start_token"], token)
        self.assertEqual(saved["proxy_url"], design_gateway.PROXY_URL)
        self.assertEqual(saved["platform"], "darwin")
        self.assertEqual(saved["launch_source"], "console")
        self.assertEqual(
            saved["pending_restore"],
            {"version": self.installation.version, "build": self.installation.build},
        )

    def test_launch_record_upgrade_marker_preserves_identity_and_is_sticky(self) -> None:
        record = gateway_common.launch_record(
            pid=4321,
            token="token",
            platform="darwin",
            launch_source="console",
            extra={
                "pending_restore": {
                    "version": self.installation.version,
                    "build": self.installation.build,
                }
            },
        )
        updated, changed = gateway_common.reconcile_launch_record_restore(
            record, current_version="4.0.21", current_build="4.0.21.200"
        )
        self.assertTrue(changed)
        self.assertEqual(updated["pid"], 4321)
        self.assertEqual(updated["process_start_token"], "token")
        self.assertEqual(updated["pending_restore"], record["pending_restore"])
        self.assertEqual(updated["restore_state"], "restore_blocked_upgrade")
        self.assertEqual(updated["restore_block"]["current_build"], "4.0.21.200")
        self.assertNotIn("restore_state", record)
        warning = gateway_common.launch_record_restore_warning(updated)
        self.assertIn("旧版本自动恢复", warning)
        self.assertIn("4.0.21.200", warning)

        again, changed_again = gateway_common.reconcile_launch_record_restore(
            updated, current_version="4.0.20", current_build=self.installation.build
        )
        self.assertFalse(changed_again)
        self.assertIs(again, updated)

        same, unchanged = gateway_common.reconcile_launch_record_restore(
            record,
            current_version=self.installation.version,
            current_build=self.installation.build,
        )
        self.assertFalse(unchanged)
        self.assertIs(same, record)

    def test_restore_revalidates_build_before_writing(self) -> None:
        current = SimpleNamespace(version="4.0.21", build="4.0.21.200")
        with patch.object(design_gateway, "discover_installation", return_value=current):
            with self.assertRaisesRegex(
                design_gateway.GatewayError, "restore_blocked_upgrade"
            ):
                design_gateway.restore(self.installation, self.backup_root)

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

    def make_future_installation(self) -> design_gateway.Installation:
        info_path = self.installation.app / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "4.0.22"
        info["CFBundleVersion"] = "4.0.22.999"
        info_path.write_bytes(plistlib.dumps(info))
        return design_gateway.discover_installation(self.installation.app)

    def test_explicit_patch_prepare_and_export_allow_unknown_build(self) -> None:
        future = self.make_future_installation()
        with self.assertRaisesRegex(design_gateway.GatewayError, "不支持的.*版本"):
            design_gateway.inspect_installation(future.app)

        output = self.root / "main-patched.js"
        with patch.object(design_gateway, "_find_application", return_value=future.app):
            candidate = design_gateway.prepare_patch()
            exported_candidate, exported_path = design_gateway.export_patch(output)

        self.assertEqual(candidate, exported_candidate)
        self.assertEqual(
            (candidate.version, candidate.build), ("4.0.22", "4.0.22.999")
        )
        self.assertEqual(candidate.original_sha256, self.original_sha256)
        self.assertEqual(candidate.patched_sha256, self.patched_sha256)
        self.assertEqual(
            gateway_common.PatchCandidate.from_dict(candidate.to_dict()), candidate
        )
        self.assertEqual(exported_path, output)
        self.assertEqual(output.read_bytes(), self.patched)
        self.assertEqual(
            candidate.suggested_filename, "main-4.0.22.999-patched.js"
        )
        self.assertEqual(future.gateway.read_bytes(), self.original)

    def test_replace_unknown_build_registers_profile_and_rechecks_identity(self) -> None:
        future = self.make_future_installation()
        with patch.object(design_gateway, "_find_application", return_value=future.app):
            candidate = design_gateway.prepare_patch()
            plan = gateway_profiles.plan_automatic_profile(
                self.profile_path, candidate.profile()
            )
            self.assertEqual([change.action for change in plan.changes], ["add"])
            gateway_profiles.commit_import_plan(plan, confirmed=True)

            with patch.object(design_gateway, "design_processes", return_value={42: "running"}):
                with self.assertRaisesRegex(design_gateway.GatewayError, "请先完全退出"):
                    design_gateway.replace_candidate(candidate, self.backup_root)
            self.assertEqual(future.gateway.read_bytes(), self.original)
            self.assertFalse(self.backup_root.exists())

            changed = self.root / "other-main.js"
            changed.write_bytes(self.original)
            wrong_document = candidate.to_dict()
            wrong_document["gateway"] = str(changed)
            wrong_candidate = gateway_common.PatchCandidate.from_dict(wrong_document)
            with self.assertRaisesRegex(design_gateway.GatewayError, "网关路径与候选不一致"):
                design_gateway.replace_candidate(wrong_candidate, self.backup_root)

            future.gateway.write_bytes(self.original + b"// changed after preview\n")
            with self.assertRaisesRegex(design_gateway.GatewayError, "内容或补丁结果已变化"):
                design_gateway.replace_candidate(candidate, self.backup_root)
            future.gateway.write_bytes(self.original)

            with patch.object(design_gateway, "design_processes", return_value={}):
                self.assertTrue(
                    design_gateway.replace_candidate(candidate, self.backup_root)
                )

        self.assertEqual(future.gateway.read_bytes(), self.patched)
        backup, manifest_path = gateway_common.backup_paths(
            future.version,
            future.build,
            self.backup_root,
            candidate.original_sha256,
        )
        self.assertEqual(backup.read_bytes(), self.original)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["build"], "4.0.22.999")
        self.assertEqual(manifest["original_sha256"], candidate.original_sha256)

    def test_patch_cli_json_bridge(self) -> None:
        candidate = gateway_common.PatchCandidate(
            platform=design_gateway.PLATFORM,
            version="4.0.22",
            build="4.0.22.999",
            app=self.installation.app,
            executable=self.installation.executable,
            gateway=self.installation.gateway,
            original_sha256=self.original_sha256,
            patched_sha256=self.patched_sha256,
        )
        output = self.root / "main-patched.js"
        with patch.object(design_gateway.sys, "platform", "darwin"):
            stdout = io.StringIO()
            with (
                patch.object(design_gateway, "prepare_patch", return_value=candidate),
                redirect_stdout(stdout),
            ):
                self.assertEqual(design_gateway.main(["--prepare-patch"]), 0)
            self.assertEqual(
                gateway_common.PatchCandidate.from_dict(json.loads(stdout.getvalue())),
                candidate,
            )

            stdout = io.StringIO()
            with (
                patch.object(
                    design_gateway, "export_patch", return_value=(candidate, output)
                ) as export,
                redirect_stdout(stdout),
            ):
                self.assertEqual(
                    design_gateway.main(["--export-patch", str(output)]), 0
                )
            export.assert_called_once_with(output)
            self.assertEqual(json.loads(stdout.getvalue())["output_path"], str(output))

            stdout = io.StringIO()
            with (
                patch.object(
                    design_gateway, "replace_candidate", return_value=True
                ) as replace,
                redirect_stdout(stdout),
            ):
                self.assertEqual(
                    design_gateway.main([
                        "--replace-patch",
                        json.dumps(candidate.to_dict()),
                    ]),
                    0,
                )
            replace.assert_called_once_with(candidate)
            self.assertTrue(json.loads(stdout.getvalue())["changed"])

    def test_proxy_health_requires_matching_project_instance_and_root(self) -> None:
        valid = {
            "project_id": design_gateway.PROJECT_ID,
            "instance_id": design_gateway.RUNTIME.paths.instance_id,
            "project_root": str(design_gateway.ROOT),
        }
        with patch.object(
            design_gateway.gateway_common, "read_proxy_health", return_value=valid
        ):
            design_gateway.check_proxy_health()

        for key in ("project_id", "instance_id", "project_root"):
            with self.subTest(key=key):
                invalid = dict(valid)
                invalid[key] = "other-installation"
                with patch.object(
                    design_gateway.gateway_common, "read_proxy_health", return_value=invalid
                ):
                    with self.assertRaisesRegex(
                        design_gateway.GatewayError, "当前项目或安装实例"
                    ):
                        design_gateway.check_proxy_health()

    def test_proxy_health_query_failure_blocks_launch(self) -> None:
        with patch.object(
            design_gateway.gateway_common,
            "read_proxy_health",
            side_effect=design_gateway.GatewayError("健康查询失败"),
        ):
            with self.assertRaisesRegex(design_gateway.GatewayError, "健康查询失败"):
                design_gateway.check_proxy_health()

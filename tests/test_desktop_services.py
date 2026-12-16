from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import desktop_services
from desktop_services import (
    DesktopError,
    DesktopSettings,
    InvalidUserConfig,
    SingleInstance,
    default_desktop_settings,
    load_desktop_settings,
    redact_diagnostic_text,
    redact_diagnostic_value,
    save_desktop_settings,
    validate_http_urls,
)
from runtime_paths import RuntimePaths


class DesktopSettingsTests(unittest.TestCase):
    def test_tela_enabled_default_follows_platform(self) -> None:
        with patch.object(sys, "platform", "win32"):
            self.assertTrue(default_desktop_settings(False).tela_enabled)
        with patch.object(sys, "platform", "darwin"):
            self.assertFalse(default_desktop_settings(False).tela_enabled)

    def test_defaults_and_round_trip_preserve_advanced_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            self.assertEqual(load_desktop_settings(path, False), default_desktop_settings(False))
            self.assertTrue(default_desktop_settings(True).auto_start)
            self.assertTrue(default_desktop_settings(False).multi_shot_local)
            self.assertTrue(default_desktop_settings(False).relight_local)
            self.assertTrue(default_desktop_settings(False).storyboard_local)
            self.assertTrue(default_desktop_settings(False).redraw_local)
            self.assertTrue(default_desktop_settings(False).erase_local)
            self.assertTrue(default_desktop_settings(False).outpaint_local)
            self.assertTrue(default_desktop_settings(False).enhance_local)
            self.assertTrue(default_desktop_settings(False).remove_background_local)
            self.assertTrue(default_desktop_settings(False).panorama_local)
            self.assertTrue(default_desktop_settings(False).layer_local)
            self.assertEqual(
                default_desktop_settings(False).tela_enabled,
                sys.platform == "win32",
            )
            self.assertEqual(default_desktop_settings(False).tela_root_dir, "")
            self.assertEqual(default_desktop_settings(False).tela_mode, "on_demand")
            path.write_text(
                yaml.safe_dump({
                    "cloud": {"max_concurrent_requests": 2},
                    "comfyui": {"poll_interval_seconds": 0.2},
                    "tela": {
                        "enabled": True,
                        "root_dir": "D:/Tela-H3-Studio",
                        "mode": "resident",
                        "image_edit_enabled": True,
                        "enhance_enabled": False,
                        "video_enabled": True,
                        "base_urls": ["http://127.0.0.1:8765"],
                        "api_key": "remove-me",
                        "model": "h3-image",
                    },
                }),
                encoding="utf-8",
            )
            settings = DesktopSettings(
                ("http://127.0.0.1:8188", "https://comfy.example/prefix"),
                "output",
                True,
                False,
                False,
                True,
                False,
                False,
                False,
                False,
                False,
                False,
                False,
                tela_enabled=True,
                tela_root_dir="D:/Tela-H3-Studio",
                tela_mode="resident",
            )
            save_desktop_settings(path, settings)
            self.assertEqual(load_desktop_settings(path, True), settings)
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.assertEqual(data["cloud"]["max_concurrent_requests"], 2)
            self.assertEqual(data["comfyui"]["poll_interval_seconds"], 0.2)
            self.assertEqual(
                data["tela"],
                {
                    "enabled": True,
                    "root_dir": "D:/Tela-H3-Studio",
                    "mode": "resident",
                },
            )
            self.assertFalse(data["desktop"]["multi_shot_local"])
            self.assertFalse(data["desktop"]["relight_local"])
            self.assertTrue(data["desktop"]["storyboard_local"])
            self.assertFalse(data["desktop"]["redraw_local"])
            self.assertFalse(data["desktop"]["erase_local"])
            self.assertFalse(data["desktop"]["outpaint_local"])
            self.assertFalse(data["desktop"]["enhance_local"])
            self.assertFalse(data["desktop"]["remove_background_local"])
            self.assertFalse(data["desktop"]["panorama_local"])
            self.assertFalse(data["desktop"]["layer_local"])

    def test_invalid_settings_are_rejected(self) -> None:
        invalid_urls = (
            [],
            ["file:///tmp/comfy"],
            ["http://user:pass@127.0.0.1:8188"],
            ["http://127.0.0.1:8188/?token=secret"],
            ["http://127.0.0.1:invalid"],
        )
        for urls in invalid_urls:
            with self.subTest(urls=urls):
                with self.assertRaises(DesktopError):
                    validate_http_urls(urls, "ComfyUI")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            original = b"- not-a-mapping\n"
            path.write_bytes(original)
            with self.assertRaises(InvalidUserConfig):
                load_desktop_settings(path, True)
            with self.assertRaises(DesktopError):
                save_desktop_settings(
                    path,
                    DesktopSettings(("http://localhost:8188",), "", True),
                )
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(path.parent.glob(f"{path.name}.invalid-*")), [])

    def test_invalid_yaml_encoding_top_level_and_fields_are_recoverable(self) -> None:
        cases = {
            "yaml": b"comfyui: [\n",
            "utf8": b"desktop:\n  auto_start: \xff\n",
            "top_level": b"- not-a-mapping\n",
            "urls": yaml.safe_dump(
                {"comfyui": {"base_urls": ["file:///tmp/comfy"]}}
            ).encode("utf-8"),
            "tela_section": yaml.safe_dump({"tela": []}).encode("utf-8"),
            "tela_root_dir": yaml.safe_dump(
                {"tela": {"root_dir": ["file:///tmp/tela"]}}
            ).encode("utf-8"),
            "tela_enabled": yaml.safe_dump(
                {"tela": {"enabled": "yes"}}
            ).encode("utf-8"),
            "tela_mode": yaml.safe_dump(
                {"tela": {"mode": "always"}}
            ).encode("utf-8"),
            "output_dir": yaml.safe_dump(
                {"storage": {"output_dir": ["not", "a", "path"]}}
            ).encode("utf-8"),
            "auto_start": yaml.safe_dump(
                {"desktop": {"auto_start": "yes"}}
            ).encode("utf-8"),
            "multi_shot_local": yaml.safe_dump(
                {"desktop": {"multi_shot_local": "yes"}}
            ).encode("utf-8"),
            "relight_local": yaml.safe_dump(
                {"desktop": {"relight_local": "yes"}}
            ).encode("utf-8"),
            "storyboard_local": yaml.safe_dump(
                {"desktop": {"storyboard_local": "yes"}}
            ).encode("utf-8"),
            "redraw_local": yaml.safe_dump(
                {"desktop": {"redraw_local": "yes"}}
            ).encode("utf-8"),
            "erase_local": yaml.safe_dump(
                {"desktop": {"erase_local": "yes"}}
            ).encode("utf-8"),
            "outpaint_local": yaml.safe_dump(
                {"desktop": {"outpaint_local": "yes"}}
            ).encode("utf-8"),
            "enhance_local": yaml.safe_dump(
                {"desktop": {"enhance_local": "yes"}}
            ).encode("utf-8"),
            "remove_background_local": yaml.safe_dump(
                {"desktop": {"remove_background_local": "yes"}}
            ).encode("utf-8"),
            "panorama_local": yaml.safe_dump(
                {"desktop": {"panorama_local": "yes"}}
            ).encode("utf-8"),
            "layer_local": yaml.safe_dump(
                {"desktop": {"layer_local": "yes"}}
            ).encode("utf-8"),
            "section": yaml.safe_dump({"comfyui": []}).encode("utf-8"),
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            for name, content in cases.items():
                with self.subTest(case=name):
                    path.write_bytes(content)
                    with self.assertRaises(InvalidUserConfig):
                        load_desktop_settings(path, False)

    def test_repair_invalid_fields_backs_up_original_and_preserves_advanced_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            original = yaml.safe_dump(
                {
                    "cloud": {"max_concurrent_requests": 2},
                    "comfyui": {
                        "base_urls": ["file:///tmp/invalid"],
                        "poll_interval_seconds": 0.2,
                    },
                    "storage": {
                        "output_dir": ["invalid"],
                        "cleanup_orphan_files": True,
                    },
                    "desktop": {"auto_start": "yes", "custom_value": 7},
                    "tela": {
                        "enabled": True,
                        "root_dir": "D:/Tela-H3-Studio",
                        "mode": "on_demand",
                        "image_edit_enabled": True,
                        "base_urls": ["http://127.0.0.1:8765"],
                        "api_key": "remove-me",
                        "model": "h3-image",
                    },
                }
            ).encode("utf-8")
            path.write_bytes(original)
            replacement = DesktopSettings(
                ("https://comfy.example/prefix",),
                "recovered-output",
                False,
                tela_enabled=True,
                tela_root_dir="D:/Tela-H3-Studio",
                tela_mode="resident",
            )

            backup = save_desktop_settings(path, replacement)

            self.assertIsNotNone(backup)
            assert backup is not None
            self.assertTrue(backup.name.startswith(f"{path.name}.invalid-"))
            self.assertEqual(backup.read_bytes(), original)
            self.assertEqual(load_desktop_settings(path, False), replacement)
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.assertEqual(data["cloud"]["max_concurrent_requests"], 2)
            self.assertEqual(data["comfyui"]["poll_interval_seconds"], 0.2)
            self.assertTrue(data["storage"]["cleanup_orphan_files"])
            self.assertEqual(data["desktop"]["custom_value"], 7)
            self.assertEqual(
                data["tela"],
                {
                    "enabled": True,
                    "root_dir": "D:/Tela-H3-Studio",
                    "mode": "resident",
                },
            )

    def test_repair_invalid_yaml_starts_from_empty_overlay(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            original = b"comfyui: [unterminated\n"
            path.write_bytes(original)
            replacement = DesktopSettings(
                ("http://127.0.0.1:8188",), "generated_files", True
            )

            backup = save_desktop_settings(path, replacement)

            self.assertIsNotNone(backup)
            assert backup is not None
            self.assertEqual(backup.read_bytes(), original)
            self.assertEqual(load_desktop_settings(path, True), replacement)

    def test_unparseable_config_requires_confirmation_before_full_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.yaml"
            original = "cloud:\n  api_key: secret\ncomfyui: [broken\n"
            path.write_text(original, encoding="utf-8")
            settings = DesktopSettings(("http://127.0.0.1:8188",), "outputs", False)
            with patch.object(desktop_services, "_backup_invalid_config") as backup:
                with self.assertRaises(
                    desktop_services.ConfigRebuildConfirmationRequired
                ) as caught:
                    save_desktop_settings(path, settings, allow_full_rebuild=False)
                backup.assert_not_called()
            self.assertIn("YAML", caught.exception.reason)
            self.assertEqual(path.read_text(encoding="utf-8"), original)

            backup_path = save_desktop_settings(path, settings, allow_full_rebuild=True)
            self.assertIsNotNone(backup_path)
            assert backup_path is not None
            self.assertEqual(backup_path.read_text(encoding="utf-8"), original)
            saved = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.assertNotIn("cloud", saved)
            self.assertEqual(saved["storage"]["output_dir"], "outputs")

    def test_failed_invalid_config_backup_refuses_to_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            original = b"comfyui: [\n"
            path.write_bytes(original)
            with patch.object(desktop_services, "_atomic_write", side_effect=OSError("locked")):
                with self.assertRaisesRegex(DesktopError, "无法备份无效用户配置"):
                    save_desktop_settings(
                        path,
                        DesktopSettings(("http://127.0.0.1:8188",), "output", False),
                    )
            self.assertEqual(path.read_bytes(), original)

    def test_failed_replace_preserves_previous_config_and_cleans_temporary(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            path.write_text("desktop:\n  auto_start: false\n", encoding="utf-8")
            original = path.read_bytes()
            with patch.object(desktop_services.os, "replace", side_effect=OSError("locked")):
                with self.assertRaisesRegex(DesktopError, "无法保存"):
                    save_desktop_settings(path, default_desktop_settings(True))
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(Path(temp).glob(".config.user.yaml.*")), [])


class SingleInstanceTests(unittest.TestCase):
    # 沙箱/无 ps 权限环境无法读取真实启动令牌，注入确定值验证复核逻辑本身。
    @unittest.skipUnless(sys.platform in {"win32", "darwin"}, "desktop platforms only")
    @patch.object(
        desktop_services,
        "process_start_token",
        return_value="test-process-token",
    )
    def test_second_instance_activates_verified_existing_process(
        self, _mock_token
    ) -> None:
        with tempfile.TemporaryDirectory() as temp:
            paths = RuntimePaths(False, Path(temp), Path(temp))
            first = SingleInstance(paths)
            second = SingleInstance(paths)
            third = SingleInstance(paths)
            try:
                self.assertTrue(first.acquire())
                self.assertFalse(second.acquire())
                second.activate_existing()
                deadline = time.monotonic() + 2
                activated = first.poll_activation()
                while not activated and time.monotonic() < deadline:
                    time.sleep(0.01)
                    activated = first.poll_activation()
                self.assertTrue(activated)
                self.assertFalse(first.poll_activation())
                first.close()
                self.assertTrue(third.acquire())
            finally:
                third.close()
                second.close()
                first.close()

    @unittest.skipUnless(sys.platform in {"win32", "darwin"}, "desktop platforms only")
    @patch.object(
        desktop_services,
        "process_start_token",
        return_value="test-process-token",
    )
    def test_activation_rejects_process_identity_mismatch(self, _mock_token) -> None:
        with tempfile.TemporaryDirectory() as temp:
            paths = RuntimePaths(False, Path(temp), Path(temp))
            instance = SingleInstance(paths)
            try:
                self.assertTrue(instance.acquire())
                record = json.loads(instance.endpoint_path.read_text(encoding="utf-8"))
                record["process_start_token"] = "wrong-token"
                instance.endpoint_path.write_text(json.dumps(record), encoding="utf-8")
                with patch.object(desktop_services.socket, "create_connection") as connect:
                    with self.assertRaisesRegex(DesktopError, "启动时间不符"):
                        instance.activate_existing()
                connect.assert_not_called()
            finally:
                instance.close()


class DiagnosticRedactionTests(unittest.TestCase):
    def test_redacts_home_credentials_and_url_query(self) -> None:
        text = (
            f"path={Path.home() / 'secret'} "
            "Authorization: Bearer abc123 api_key=xyz "
            "https://user:pass@example.com:8443/v1/assets?id=secret"
        )
        redacted = redact_diagnostic_text(text)
        self.assertNotIn("abc123", redacted)
        self.assertNotIn("xyz", redacted)
        self.assertNotIn("user:pass", redacted)
        self.assertNotIn("id=secret", redacted)
        self.assertNotIn(str(Path.home()), redacted)
        self.assertIn("https://example.com:8443/v1/assets", redacted)

    def test_redacts_platform_user_dirs_json_escaped_paths_and_internal_hosts(
        self,
    ) -> None:
        text = (
            r"C:\\Users\\alice\\AppData\\Local\\MiniMax Design"
            "\n"
            "C:\\Users\\alice\\AppData\\Roaming\\config.yaml\n"
            "/Users/alice/Library/Logs/proxy.log\n"
            "/home/bob/.cache/comfy.log\n"
            "http://192.168.1.20:8188/object_info?token=abc\n"
            "http://comfy-box:8188/history\n"
            "https://user:pass@192.168.1.30/view?filename=x\n"
        )
        redacted = redact_diagnostic_text(text, ["comfy-box"])
        self.assertNotIn("alice", redacted)
        self.assertNotIn("bob", redacted)
        self.assertNotIn("192.168.1.20", redacted)
        self.assertNotIn("192.168.1.30", redacted)
        self.assertNotIn("comfy-box", redacted)
        self.assertNotIn("user:pass", redacted)
        self.assertNotIn("token=abc", redacted)
        self.assertIn("/Users/<user>/Library/Logs/proxy.log", redacted)
        self.assertIn("C:\\Users\\<user>\\AppData\\Roaming\\config.yaml", redacted)

    def test_explicit_runtime_paths_remove_unique_data_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "h3-private-data"
            config = root / "config.user.yaml"
            escaped = json.dumps(str(config))[1:-1]
            text = f"{config}\n{root.as_posix()}/logs/proxy.log\n{escaped}"
            redacted = redact_diagnostic_text(text, sensitive_paths=[root])
            self.assertNotIn(root.name, redacted)
            self.assertNotIn(str(root), redacted)
            self.assertEqual(redacted.count("<path-1>"), 3)

    def test_structured_redaction_keeps_json_parseable_and_aliases_hosts(self) -> None:
        report = {
            "config_path": r"C:\\Users\\alice\\app\\config.yaml",
            "health": {
                "comfyui": ["http://192.168.1.20:8188", "http://comfy-box:8188"],
                "cloud": "https://api.example.com/v1?key=secret",
                "instances": {
                    "http://192.168.1.20:8188": 1,
                    "http://comfy-box:8188": 0,
                },
                "access_token": "supersecret",
                "proxy_host": "comfy-box",
                "nested": [{"password": "pw"}, {"note": "https://user:pass@10.0.0.5/x"}],
            },
            "logs": {
                "stdout.log": "GET http://192.168.1.20:8188/history?token=xyz",
            },
        }
        sanitized = redact_diagnostic_value(
            report, ["192.168.1.20", "comfy-box"]
        )
        rendered = json.dumps(sanitized, ensure_ascii=False)
        self.assertEqual(json.loads(rendered), sanitized)
        for secret in (
            "alice",
            "192.168.1.20",
            "comfy-box",
            "10.0.0.5",
            "supersecret",
            '"pw"',
            "key=secret",
            "token=xyz",
            "user:pass",
        ):
            self.assertNotIn(secret, rendered)
        self.assertEqual(sanitized["health"]["access_token"], "<redacted>")
        self.assertEqual(sanitized["health"]["nested"][0]["password"], "<redacted>")
        self.assertEqual(len(sanitized["health"]["instances"]), 2)
        self.assertNotEqual(
            list(sanitized["health"]["instances"])[0],
            list(sanitized["health"]["instances"])[1],
        )


if __name__ == "__main__":
    unittest.main()

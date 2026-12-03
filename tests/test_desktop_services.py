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
    SingleInstance,
    default_desktop_settings,
    load_desktop_settings,
    redact_diagnostic_text,
    redact_diagnostic_value,
    save_desktop_settings,
    validate_comfyui_urls,
)
from runtime_paths import RuntimePaths


class DesktopSettingsTests(unittest.TestCase):
    def test_defaults_and_round_trip_preserve_advanced_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            self.assertEqual(load_desktop_settings(path, False), default_desktop_settings(False))
            self.assertTrue(default_desktop_settings(True).auto_start)
            path.write_text(
                yaml.safe_dump({
                    "cloud": {"max_concurrent_requests": 2},
                    "comfyui": {"poll_interval_seconds": 0.2},
                }),
                encoding="utf-8",
            )
            settings = DesktopSettings(
                ("http://127.0.0.1:8188", "https://comfy.example/prefix"),
                "output",
                True,
            )
            save_desktop_settings(path, settings)
            self.assertEqual(load_desktop_settings(path, True), settings)
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.assertEqual(data["cloud"]["max_concurrent_requests"], 2)
            self.assertEqual(data["comfyui"]["poll_interval_seconds"], 0.2)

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
                    validate_comfyui_urls(urls)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.user.yaml"
            path.write_text("- not-a-mapping\n", encoding="utf-8")
            with self.assertRaises(DesktopError):
                load_desktop_settings(path, True)
            with self.assertRaises(DesktopError):
                save_desktop_settings(path, DesktopSettings(("http://localhost:8188",), "", True))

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
    @unittest.skipUnless(sys.platform in {"win32", "darwin"}, "desktop platforms only")
    def test_second_instance_activates_verified_existing_process(self) -> None:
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
    def test_activation_rejects_process_identity_mismatch(self) -> None:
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

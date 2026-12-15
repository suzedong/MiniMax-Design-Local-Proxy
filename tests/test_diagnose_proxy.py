from __future__ import annotations

import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "diagnose_proxy.py"
_spec = importlib.util.spec_from_file_location("diagnose_proxy", SCRIPT)
diagnose = importlib.util.module_from_spec(_spec)
sys.modules["diagnose_proxy"] = diagnose
_spec.loader.exec_module(diagnose)


class DiagnoseHelperTests(unittest.TestCase):
    def test_redact_nested_sensitive_keys(self):
        config = {
            "tela": {"api_key": "secret-token", "model": "h3", "base_urls": ["http://n:8765"]},
            "server": {"access_token": "abc", "port": 8787},
            "cloud": {"base_url": "https://api.test/v1?key=leak"},
        }
        cleaned = diagnose.redact(config)
        self.assertEqual(cleaned["tela"]["api_key"], "<redacted>")
        self.assertEqual(cleaned["server"]["access_token"], "<redacted>")
        self.assertEqual(cleaned["tela"]["model"], "h3")
        self.assertEqual(cleaned["cloud"]["base_url"], "https://api.test/v1")
        self.assertNotIn("leak", json.dumps(cleaned, ensure_ascii=False))

    def test_redact_empty_credential_stays_empty(self):
        self.assertEqual(diagnose.redact({"api_key": None})["api_key"], None)

    def test_redact_inline_credentials_in_text(self):
        cases = [
            "ERROR call failed api_key=abc123xyz",
            "token: supersecret encountered",
            "Authorization Bearer eyJhbGciOiJIUzI1NiJ9 payload",
            "x-access-token=abc def",
        ]
        for text in cases:
            with self.subTest(text=text):
                cleaned = diagnose.redact(text)
                self.assertNotIn("abc123xyz", cleaned)
                self.assertNotIn("supersecret", cleaned)
                self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", cleaned)
                self.assertIn("<redacted>", cleaned)

    def test_one_line_truncates_and_flattens(self):
        self.assertEqual(diagnose._one_line("  a\n b\t c ", 100), "a b c")
        self.assertEqual(diagnose._one_line("x" * 10, 5), "x" * 5 + "...")
        self.assertIsNone(diagnose._one_line(None, 10))

    def test_deep_merge_preserves_nested_defaults(self):
        base = {"a": {"x": 1, "y": 2}, "b": 3}
        merged = diagnose._deep_merge(base, {"a": {"y": 9, "z": 7}})
        self.assertEqual(merged, {"a": {"x": 1, "y": 9, "z": 7}, "b": 3})
        self.assertEqual(base, {"a": {"x": 1, "y": 2}, "b": 3})


class ConfigTests(unittest.TestCase):
    def test_load_config_with_user_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "config.yaml"
            user = root / "config.user.yaml"
            base.write_text(
                yaml.safe_dump({"comfyui": {"base_urls": ["http://a"], "max_wait_seconds": 100},
                                "tela": {"enabled": False}}),
                encoding="utf-8",
            )
            user.write_text(yaml.safe_dump({"tela": {"enabled": True}}), encoding="utf-8")
            config = diagnose.load_config(base, user)
            self.assertEqual(config["comfyui"]["base_urls"], ["http://a"])
            self.assertTrue(config["tela"]["enabled"])

    def test_load_config_rejects_non_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text("- a\n- b\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                diagnose.load_config(path, None)

    def test_config_summary_shape(self):
        summary = diagnose.config_summary(
            {
                "comfyui": {"base_urls": ["http://c:8000"], "max_wait_seconds": 3600},
                "tela": {"enabled": True, "api_key": "secret"},
                "server": {"host": "0.0.0.0", "port": 9000, "allow_remote": True},
                "storage": {"state_db": "data/x.sqlite3"},
            }
        )
        self.assertEqual(summary["server"]["listen"], "0.0.0.0:9000")
        self.assertTrue(summary["server"]["allow_remote"])
        self.assertEqual(summary["comfyui"]["base_urls"], ["http://c:8000"])
        self.assertTrue(summary["tela"]["enabled"])
        self.assertNotIn("api_key", summary["tela"])
        self.assertNotIn("video_enabled", summary["tela"])


class TaskStatsTests(unittest.TestCase):
    def _make_db(self, path: Path):
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE TABLE tasks (id TEXT PRIMARY KEY, kind TEXT, provider TEXT, "
            "status TEXT, created_at REAL, updated_at REAL, error TEXT)"
        )
        rows = [
            ("s1", "image", "comfyui", "success", 1.0, 1.0, None),
            ("f1", "video", "comfyui", "failed", 2.0, 3.0, "下载失败 HTTP 404"),
            ("r1", "image", "tela", "running", 4.0, 4.0, None),
            ("u1", "image", "tela", "unknown", 5.0, 5.0, None),
        ]
        conn.executemany("INSERT INTO tasks VALUES (?,?,?,?,?,?,?)", rows)
        conn.commit()
        conn.close()

    def test_stats_and_active_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "state.sqlite3"
            self._make_db(db)
            stats = diagnose.collect_task_stats(db)
            self.assertTrue(stats["available"])
            self.assertEqual(stats["by_status"]["success"], 1)
            self.assertEqual(stats["by_status"]["failed"], 1)
            self.assertEqual(stats["active_count"], 2)
            self.assertEqual(stats["recent_failures"][0]["task_id"], "f1")
            self.assertIn("404", stats["recent_failures"][0]["error"])

    def test_missing_db_is_reported_not_raised(self):
        stats = diagnose.collect_task_stats(Path("/no/such/state.sqlite3"))
        self.assertFalse(stats["available"])
        self.assertIn("不存在", stats["error"])

    def test_read_only_connection_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "state.sqlite3"
            self._make_db(db)
            before = db.stat().st_size
            diagnose.collect_task_stats(Path(tmp) / "absent.sqlite3")
            db2 = Path(tmp) / "state.sqlite3"
            self.assertEqual(db2.stat().st_size, before)


class LogTests(unittest.TestCase):
    def test_log_error_summary_with_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "minimax_h3_proxy.stderr.log").write_text(
                "\n".join(
                    [
                        "INFO 一切正常",
                        "ERROR task failed token=supersecret",
                        "Traceback (most recent call last):",
                        "CRITICAL boom",
                    ]
                ),
                encoding="utf-8",
            )
            result = diagnose.collect_log_errors(logs, tail_lines=100, error_limit=10)
            info = result["files"]["minimax_h3_proxy.stderr.log"]
            self.assertEqual(info["tail_lines"], 4)
            self.assertEqual(info["error_lines"], 3)
            self.assertGreaterEqual(len(result["samples"]), 1)
            self.assertNotIn("supersecret", json.dumps(result, ensure_ascii=False))

    def test_missing_logs_dir(self):
        result = diagnose.collect_log_errors(Path("/no/such/logs"))
        self.assertIn("error", result)


class ProbeTests(unittest.TestCase):
    def test_probe_http_error_counts_as_reachable(self):
        fake_error = diagnose.urllib.error.HTTPError("http://x", 503, "busy", {}, None)
        with mock.patch.object(diagnose.urllib.request, "urlopen", side_effect=fake_error):
            result = diagnose.probe_url("http://x/health", 1)
        self.assertTrue(result["reachable"])
        self.assertEqual(result["status"], 503)

    def test_probe_network_error_is_unreachable(self):
        with mock.patch.object(
            diagnose.urllib.request,
            "urlopen",
            side_effect=diagnose.urllib.error.URLError("refused"),
        ):
            result = diagnose.probe_url("http://x:1", 1)
        self.assertFalse(result["reachable"])
        self.assertIn("refused", result["error"])

    def test_probe_invalid_url(self):
        result = diagnose.probe_url("ftp://x", 1)
        self.assertFalse(result["reachable"])

    def test_probe_backends_tela_uses_health_endpoint(self):
        config = {
            "comfyui": {"base_urls": ["http://127.0.0.1:8188"]},
            "tela": {"base_urls": ["http://127.0.0.1:8765"]},
        }
        with mock.patch.object(
            diagnose, "probe_url", side_effect=lambda url, timeout: {"url": url}
        ) as mocked:
            diagnose.probe_backends(config, timeout=1)
        called = [call.args[0] for call in mocked.call_args_list]
        self.assertIn("http://127.0.0.1:8188", called)  # ComfyUI 仍探测根路径
        self.assertIn("http://127.0.0.1:8765/health", called)  # tela 探测健康端点
        self.assertNotIn("http://127.0.0.1:8765", called)  # 不再探测裸根路径

    def test_probe_backends_tela_trailing_slash_no_double_slash(self):
        config = {"tela": {"base_urls": ["http://127.0.0.1:8765/"]}}
        with mock.patch.object(
            diagnose, "probe_url", side_effect=lambda url, timeout: {"url": url}
        ) as mocked:
            diagnose.probe_backends(config, timeout=1)
        self.assertEqual(mocked.call_args_list[0].args[0], "http://127.0.0.1:8765/health")


class ReportTests(unittest.TestCase):
    def _args(self, root: Path, **overrides):
        values = {
            "config": str(root / "config.yaml"),
            "user_config": str(root / "missing.user.yaml"),
            "data_dir": str(root),
            "logs_dir": str(root / "logs"),
            "state_db": str(root / "state.sqlite3"),
            "tail": 50,
            "error_limit": 5,
            "timeout": 0.1,
            "no_probe": True,
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def test_build_report_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "logs").mkdir()
            (root / "config.yaml").write_text(
                yaml.safe_dump({"tela": {"enabled": True, "api_key": "s3cr3t"},
                                "comfyui": {"base_urls": ["http://c:8000"]}}),
                encoding="utf-8",
            )
            report = diagnose.build_report(self._args(root))
            self.assertNotIn("error", report["config"])
            self.assertTrue(report["config"]["tela"]["enabled"])
            self.assertTrue(report["probe"]["skipped"])
            self.assertFalse(report["tasks"]["available"])
            text = diagnose.format_text(report)
            self.assertIn("配置摘要", text)
            self.assertIn("后端探测", text)
            self.assertNotIn("s3cr3t", text)

    def test_main_json_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.yaml").write_text("tela:\n  enabled: false\n", encoding="utf-8")
            argv = [
                "--config", str(root / "config.yaml"),
                "--user-config", str(root / "none.yaml"),
                "--data-dir", str(root),
                "--logs-dir", str(root / "logs"),
                "--state-db", str(root / "none.sqlite3"),
                "--no-probe", "--json",
            ]
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = diagnose.main(argv)
            self.assertEqual(code, 0)
            payload = json.loads(buffer.getvalue())
            self.assertIn("app_version", payload)
            self.assertIn("tasks", payload)


if __name__ == "__main__":
    unittest.main()

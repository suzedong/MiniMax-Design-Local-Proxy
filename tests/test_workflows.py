# ruff: noqa: E402

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import workflows
from workflows import WorkflowManager


class WorkflowTemplateCacheTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="h3-workflow-cache-")
        self.base = Path(self.temporary.name).resolve()
        self.template_path = self.base / "template.json"
        self.write_template("default")
        self.config_path = self.base / "config.yaml"
        self.config_path.write_text("{}\n", encoding="utf-8")
        self.manager = WorkflowManager(self.config_path)
        self.spec = {
            "template": self.template_path.name,
            "bindings": {"prompt": "1.inputs.prompt"},
        }

    def tearDown(self):
        self.temporary.cleanup()

    def write_template(self, prompt: str) -> None:
        self.template_path.write_text(
            json.dumps(
                {
                    "1": {"class_type": "TextNode", "inputs": {"prompt": prompt}},
                    "2": {"class_type": "SaveImage", "inputs": {}},
                }
            ),
            encoding="utf-8",
        )

    def test_load_template_reuses_json_and_returns_independent_copies(self):
        # 只替换 workflows 模块持有的 json 引用，避免全量测试中其它线程的 json.loads
        # 被同一个全局补丁计数，导致缓存命中断言出现顺序相关的假失败。
        json_stub = SimpleNamespace(
            loads=Mock(wraps=json.loads),
            JSONDecodeError=json.JSONDecodeError,
        )
        with patch.object(workflows, "json", json_stub):
            first = self.manager.load_template(self.spec)
            first["1"]["inputs"]["prompt"] = "mutated"
            second = self.manager.load_template(self.spec)

        self.assertEqual(json_stub.loads.call_count, 1)
        self.assertEqual(second["1"]["inputs"]["prompt"], "default")

    def test_load_template_reloads_after_same_size_file_change(self):
        self.assertEqual(
            self.manager.load_template(self.spec)["1"]["inputs"]["prompt"],
            "default",
        )
        before = self.template_path.stat()
        self.write_template("updated")
        current = self.template_path.stat()
        os.utime(
            self.template_path,
            ns=(current.st_atime_ns, before.st_mtime_ns + 1_000_000_000),
        )
        after = self.template_path.stat()
        self.assertEqual(before.st_size, after.st_size)
        self.assertNotEqual(
            (before.st_mtime_ns, before.st_size),
            (after.st_mtime_ns, after.st_size),
        )

        reloaded = self.manager.load_template(self.spec)
        self.assertEqual(reloaded["1"]["inputs"]["prompt"], "updated")

    def test_render_does_not_mutate_cached_template(self):
        spec = {
            **self.spec,
            "optional_nodes": {"keep": [["2"]]},
        }

        async def render_pair():
            first = await self.manager.render(
                spec, {"prompt": "first"}, AsyncMock()
            )
            second = await self.manager.render(
                spec, {"prompt": "second", "keep": [1]}, AsyncMock()
            )
            return first, second

        first, second = asyncio.run(render_pair())
        self.assertNotIn("2", first)
        self.assertIn("2", second)
        self.assertEqual(second["1"]["inputs"]["prompt"], "second")
        self.assertIn("2", self.manager.load_template(self.spec))

    def test_template_cache_is_bounded(self):
        with patch.object(workflows, "_TEMPLATE_CACHE_LIMIT", 2):
            paths = []
            for index in range(4):
                path = self.base / f"template-{index}.json"
                path.write_text(
                    json.dumps({"1": {"class_type": "TextNode", "inputs": {}}}),
                    encoding="utf-8",
                )
                self.manager.load_template({"template": path.name})
                paths.append(path.resolve())

        self.assertEqual(len(self.manager._template_cache), 2)
        self.assertNotIn(paths[0], self.manager._template_cache)
        self.assertNotIn(paths[1], self.manager._template_cache)
        self.assertIn(paths[2], self.manager._template_cache)
        self.assertIn(paths[3], self.manager._template_cache)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_docs.py"
_spec = importlib.util.spec_from_file_location("check_docs", SCRIPT)
check_docs = importlib.util.module_from_spec(_spec)
sys.modules["check_docs"] = check_docs
_spec.loader.exec_module(check_docs)

DATE = "2026-12-15"


def write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def issues_of(report: check_docs.Report, category: str) -> list[tuple[str, int, str]]:
    return [(item.path, item.line, item.message) for item in report.issues if item.category == category]


class HelperTests(unittest.TestCase):
    def test_slugify_matches_chinese_anchors(self):
        self.assertEqual(check_docs.slugify("4.5 代理接入设计"), "45-代理接入设计")
        self.assertEqual(
            check_docs.slugify("代理 参考图编辑 1 至 16 图经生产代理的真实样本（2026-12-15）"),
            "代理-参考图编辑-1-至-16-图经生产代理的真实样本2026-12-15",
        )
        self.assertEqual(
            check_docs.slugify("ComfyUI 标准 T2V 经生产代理的真实样本（2026-12-15）"),
            "comfyui-标准-t2v-经生产代理的真实样本2026-12-15",
        )

    def test_collect_anchors_ignores_code_fences(self):
        text = "# 标题\n\n```md\n## 代码块内标题\n```\n\n## 第二节 `code`\n<a id=\"custom\"></a>\n"
        anchors = check_docs.collect_anchors(text)
        self.assertIn("标题", anchors)
        self.assertIn("第二节-code", anchors)
        self.assertIn("custom", anchors)
        self.assertNotIn("代码块内标题", anchors)


class CleanFixtureTests(unittest.TestCase):
    def build_fixture(self, root: Path) -> list[str]:
        write(root, "README.md", f"# Demo\n\n> **核对日期**：{DATE}。\n\n- [指南](docs/guide.md#第二节)\n")
        write(
            root,
            "docs/guide.md",
            f"# 指南\n\n> **核对日期**：{DATE}。\n\n## 第二节\n\n![示意](assets/demo.png)\n\n返回 [首页](../README.md#demo)\n",
        )
        write(root, "docs/flow.svg", "<svg><desc>演示</desc></svg>")
        write(
            root,
            "docs/file-map.md",
            f"# 索引\n\n> **核对日期**：{DATE}。\n\n| 文件 | 职责 |\n| --- | --- |\n"
            "| `README.md` | 说明 |\n| `docs/guide.md` | 指南 |\n| `docs/flow.svg` | 图 |\n"
            "| `docs/assets/` | 资源目录 |\n| `scripts/` | 脚本目录 |\n",
        )
        write(root, "docs/assets/demo.png", "")
        write(root, "docs/assets/evidence/shot.png", "")
        write(root, "docs/project-memory.md", "<!-- 镜像，无核对日期 -->\n")
        write(root, "scripts/tool.py", "")
        write(root, ".gitignore", "*.tmp\n")
        write(root, ".workbuddy/memory/2026-12-15.md", "历史日志：能力分析\n")
        return [
            "README.md",
            "docs/guide.md",
            "docs/flow.svg",
            "docs/file-map.md",
            "docs/assets/demo.png",
            "docs/assets/evidence/shot.png",
            "docs/project-memory.md",
            "scripts/tool.py",
            ".gitignore",
            ".workbuddy/memory/2026-12-15.md",
        ]

    def test_clean_fixture_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = check_docs.run_checks(root, self.build_fixture(root))
            self.assertEqual([issue.format() for issue in report.issues], [])
            self.assertEqual(report.docs, 4)
            self.assertEqual(report.images, 1)
            self.assertEqual(report.links, 2)

    def test_broken_links_and_anchors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "docs/guide.md", f"# 指南\n\n> **核对日期**：{DATE}。\n\n## 存在\n")
            write(
                root,
                "docs/broken.md",
                f"# 坏链\n\n> **核对日期**：{DATE}。\n\n"
                "[不存在](missing.md)、[错锚点](guide.md#没有这一节)、[本页错锚点](#也不存在)\n",
            )
            report = check_docs.run_checks(root, ["docs/guide.md", "docs/broken.md"])
            messages = [item[2] for item in issues_of(report, "link")]
            self.assertEqual(len(messages), 3)
            self.assertTrue(any("missing.md" in item for item in messages))
            self.assertTrue(any("guide.md#没有这一节" in item for item in messages))
            self.assertTrue(any("#也不存在" in item for item in messages))

    def test_image_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "generated_files/outside.png", "")
            write(root, "docs/assets/ok.png", "")
            write(
                root,
                "docs/bad.md",
                f"# 图\n\n> **核对日期**：{DATE}。\n\n"
                "![外置](../generated_files/outside.png)\n"
                "![缺文件](assets/missing.png)\n"
                "![](assets/ok.png)\n"
                "![远程](https://example.com/a.png)\n",
            )
            report = check_docs.run_checks(root, ["docs/bad.md", "generated_files/outside.png"])
            messages = [item[2] for item in issues_of(report, "image")]
            self.assertEqual(len(messages), 4)
            self.assertTrue(any("不在 docs/ 下" in item for item in messages))
            self.assertTrue(any("图片文件不存在" in item for item in messages))
            self.assertTrue(any("缺少替代文字" in item for item in messages))
            self.assertTrue(any("仓库内相对路径" in item for item in messages))

    def test_file_map_coverage_skips_hidden_and_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "README.md", f"# Demo\n\n> **核对日期**：{DATE}。\n")
            write(root, "docs/listed.md", f"# 已登记\n\n> **核对日期**：{DATE}。\n")
            write(
                root,
                "docs/file-map.md",
                f"# 索引\n\n> **核对日期**：{DATE}。\n\n| `README.md` | 说明 |\n| `docs/listed.md` | 已登记 |\n",
            )
            write(root, "src/new_module.py", "")
            write(root, "docs/assets/evidence/shot.png", "")
            write(root, ".gitignore", "")
            write(root, ".workbuddy/memory/2026-12-15.md", "")
            report = check_docs.run_checks(
                root,
                [
                    "README.md",
                    "docs/listed.md",
                    "docs/file-map.md",
                    "src/new_module.py",
                    "docs/assets/evidence/shot.png",
                    ".gitignore",
                    ".workbuddy/memory/2026-12-15.md",
                ],
            )
            self.assertEqual(
                issues_of(report, "file-map"),
                [("src/new_module.py", 0, "未在 docs/file-map.md 登记职责")],
            )

    def test_date_metadata_required_and_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "docs/missing.md", "# 缺少日期\n")
            write(root, "docs/invalid.md", "# 日期错误\n\n> **核对日期**：2026-02-30。\n")
            write(root, "docs/valid.md", f"# 正常\n\n> **核对日期**：{DATE}。\n")
            write(root, "docs/project-memory.md", "# 镜像\n")
            report = check_docs.run_checks(
                root,
                ["docs/missing.md", "docs/invalid.md", "docs/valid.md", "docs/project-memory.md"],
            )
            issues = issues_of(report, "date")
            by_path = {path: (line, message) for path, line, message in issues}
            self.assertEqual(set(by_path), {"docs/missing.md", "docs/invalid.md"})
            self.assertIn("2026-02-30", by_path["docs/invalid.md"][1])

    def test_stale_terms_in_markdown_and_svg(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "docs/page.md", f"# 页\n\n> **核对日期**：{DATE}。\n\n旧称能力分析。\n")
            write(root, "docs/pic.svg", "<svg><desc>minimax-design-capability-proxy-map</desc></svg>")
            write(root, ".workbuddy/memory/2026-12-15.md", "历史日志：能力分析\n")
            report = check_docs.run_checks(
                root, ["docs/page.md", "docs/pic.svg", ".workbuddy/memory/2026-12-15.md"]
            )
            issues = issues_of(report, "stale-name")
            self.assertEqual(len(issues), 2)
            self.assertEqual({item[0] for item in issues}, {"docs/page.md", "docs/pic.svg"})


class RepositoryTests(unittest.TestCase):
    def test_repository_docs_pass(self):
        report = check_docs.run_checks(ROOT)
        self.assertEqual([issue.format() for issue in report.issues], [])
        self.assertGreater(report.docs, 0)
        self.assertGreater(report.files, 0)


if __name__ == "__main__":
    unittest.main()

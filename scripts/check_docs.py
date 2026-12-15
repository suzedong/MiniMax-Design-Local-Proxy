"""文档结构自检：链接与锚点、图片位置、file-map 覆盖、核对日期与旧名清单。

只做机械核对，不判断内容是否正确，不访问网络。
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]

# 旧名清单：已更名文档的路径/文件名片段与已废弃称谓，不应再出现在文档、镜像和图中。
STALE_TERMS: tuple[str, ...] = (
    "minimax-design-comfyui-capability-analysis",
    "minimax-design-capability-analysis",
    "minimax-design-capability-proxy-map",
    "lan-agent-image-gateway",
    "tela-node-integration-plan",
    "desktop-app-plan",
    "gateway-version-compatibility-design",
    "能力分析",
    "图片生成网关",
)

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
EXPLICIT_ANCHOR_RE = re.compile(r"""<a\s+(?:id|name)=["']([^"']+)["']""", re.IGNORECASE)
LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
DATE_RE = re.compile(r"\*\*核对日期\*\*[：:]\s*(\d{4}-\d{2}-\d{2})")
SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")

EXCLUDED_PREFIXES = ("docs/assets/evidence/",)
MIRROR_DOC = "docs/project-memory.md"


@dataclass(frozen=True)
class Issue:
    category: str
    path: str
    line: int
    message: str

    def format(self) -> str:
        location = f"{self.path}:{self.line}" if self.line else self.path
        return f"[{self.category}] {location}: {self.message}"


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)
    docs: int = 0
    links: int = 0
    images: int = 0
    files: int = 0


def slugify(heading: str) -> str:
    """按 GitHub 标题锚点规则生成小写 slug，保留中日韩文字、字母、数字、连字符和下划线。"""
    text = re.sub(r"[`*~]", "", heading.strip().lower())
    kept = "".join(ch for ch in text if ch in "-_ " or unicodedata.category(ch)[0] in "LN")
    return kept.replace(" ", "-")


def collect_anchors(text: str) -> set[str]:
    anchors: set[str] = set()
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading = HEADING_RE.match(line)
        if heading:
            anchors.add(slugify(heading.group(2)))
        for explicit in EXPLICIT_ANCHOR_RE.finditer(line):
            anchors.add(explicit.group(1).lower())
    return anchors


def list_repository_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"无法列出仓库文件：{detail or 'git ls-files 失败'}")
    return sorted({item for item in result.stdout.decode("utf-8").split("\0") if item})


def _is_external(url: str) -> bool:
    return bool(SCHEME_RE.match(url))


def _is_hidden(rel: str) -> bool:
    return any(part.startswith(".") for part in rel.split("/"))


def _is_doc(rel: str) -> bool:
    return (
        rel.lower().endswith(".md")
        and not rel.startswith(EXCLUDED_PREFIXES)
        and not _is_hidden(rel)
    )


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _check_image(
    report: Report,
    root: Path,
    doc_rel: str,
    doc_dir: Path,
    line_no: int,
    alt: str,
    url: str,
) -> None:
    if _is_external(url):
        report.issues.append(Issue("image", doc_rel, line_no, f"图片必须使用仓库内相对路径：{url}"))
        return
    if not alt.strip():
        report.issues.append(Issue("image", doc_rel, line_no, f"图片缺少替代文字：{url}"))
    target_part = unquote(url.split("#", 1)[0])
    target = (doc_dir / target_part).resolve()
    try:
        in_root = target.relative_to(root).as_posix()
    except ValueError:
        report.issues.append(Issue("image", doc_rel, line_no, f"图片位于仓库之外：{url}"))
        return
    if not in_root.startswith("docs/"):
        report.issues.append(Issue("image", doc_rel, line_no, f"图片不在 docs/ 下：{url}"))
    if not target.is_file():
        report.issues.append(Issue("image", doc_rel, line_no, f"图片文件不存在：{url}"))


def _check_link(
    report: Report,
    root: Path,
    doc_rel: str,
    doc_dir: Path,
    anchors: set[str],
    anchors_by_doc: dict[str, set[str]],
    line_no: int,
    url: str,
) -> None:
    path_part, _, anchor = url.partition("#")
    path_part = unquote(path_part)
    anchor = unquote(anchor)
    if not path_part:
        if anchor and anchor.lower() not in anchors:
            report.issues.append(Issue("link", doc_rel, line_no, f"文档内锚点不存在：{url}"))
        return
    target = (doc_dir / path_part).resolve()
    if not target.exists():
        report.issues.append(Issue("link", doc_rel, line_no, f"链接目标不存在：{url}"))
        return
    if not anchor or target.suffix.lower() != ".md":
        return
    try:
        target_rel = target.relative_to(root).as_posix()
    except ValueError:
        report.issues.append(Issue("link", doc_rel, line_no, f"链接位于仓库之外：{url}"))
        return
    target_anchors = anchors_by_doc.get(target_rel)
    if target_anchors is not None and anchor.lower() not in target_anchors:
        report.issues.append(Issue("link", doc_rel, line_no, f"章节锚点不存在：{url}"))


def _scan_document(
    report: Report,
    root: Path,
    rel: str,
    text: str,
    anchors: set[str],
    anchors_by_doc: dict[str, set[str]],
) -> None:
    current = root / rel
    doc_dir = current.parent
    in_fence = False
    for line_no, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in IMAGE_RE.finditer(line):
            report.images += 1
            _check_image(report, root, rel, doc_dir, line_no, match.group(1), match.group(2))
        for match in LINK_RE.finditer(line):
            url = match.group(2)
            if _is_external(url):
                continue
            report.links += 1
            _check_link(report, root, rel, doc_dir, anchors, anchors_by_doc, line_no, url)


def check_file_map(root: Path, files: list[str]) -> list[Issue]:
    file_map = root / "docs" / "file-map.md"
    if not file_map.is_file():
        return [Issue("file-map", "docs/file-map.md", 0, "文件不存在")]
    text = _read_text(file_map)
    issues: list[Issue] = []
    for rel in files:
        if rel == "docs/file-map.md" or _is_hidden(rel) or rel.startswith(EXCLUDED_PREFIXES):
            continue
        parts = rel.split("/")
        base = parts[-1]
        ancestors = ["/".join(parts[:index]) + "/" for index in range(len(parts) - 1, 0, -1)]
        if rel in text or base in text or any(prefix in text for prefix in ancestors):
            continue
        issues.append(Issue("file-map", rel, 0, "未在 docs/file-map.md 登记职责"))
    return issues


def check_dates(root: Path, docs: list[str]) -> list[Issue]:
    issues: list[Issue] = []
    for rel in docs:
        if rel == MIRROR_DOC:
            continue
        head = _read_text(root / rel).splitlines()[:20]
        found: tuple[int, str] | None = None
        for line_no, line in enumerate(head, 1):
            match = DATE_RE.search(line)
            if match:
                found = (line_no, match.group(1))
                break
        if found is None:
            issues.append(Issue("date", rel, 0, "顶部 20 行内缺少 **核对日期** 元数据"))
            continue
        try:
            dt.date.fromisoformat(found[1])
        except ValueError:
            issues.append(Issue("date", rel, found[0], f"核对日期不是有效的 ISO 日期：{found[1]}"))
    return issues


def check_stale_terms(root: Path, targets: list[str]) -> list[Issue]:
    issues: list[Issue] = []
    for rel in targets:
        path = root / rel
        if not path.is_file():
            continue
        lines = _read_text(path).splitlines()
        for term in STALE_TERMS:
            for line_no, line in enumerate(lines, 1):
                if term in line:
                    issues.append(Issue("stale-name", rel, line_no, f"包含旧名或旧称“{term}”"))
    return issues


def run_checks(root: Path, files: list[str] | None = None) -> Report:
    root = root.resolve()
    items = list_repository_files(root) if files is None else sorted(files)
    docs = [rel for rel in items if _is_doc(rel)]
    texts = {rel: _read_text(root / rel) for rel in docs}
    anchors_by_doc = {rel: collect_anchors(texts[rel]) for rel in docs}
    report = Report(docs=len(docs), files=len(items))
    for rel in docs:
        _scan_document(report, root, rel, texts[rel], anchors_by_doc[rel], anchors_by_doc)
    report.issues.extend(check_file_map(root, items))
    report.issues.extend(check_dates(root, docs))
    svg_docs = [
        rel
        for rel in items
        if rel.startswith("docs/")
        and rel.lower().endswith(".svg")
        and not rel.startswith(EXCLUDED_PREFIXES)
        and not _is_hidden(rel)
    ]
    report.issues.extend(check_stale_terms(root, docs + svg_docs))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查文档链接、锚点、图片位置、file-map 覆盖、核对日期与旧名清单")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录，默认使用脚本所在仓库")
    args = parser.parse_args(argv)
    try:
        report = run_checks(args.root)
    except RuntimeError as exc:
        print(f"文档自检失败：{exc}", file=sys.stderr)
        return 2
    if report.issues:
        for issue in report.issues:
            print(issue.format())
        print(f"\n文档自检发现 {len(report.issues)} 个问题。", file=sys.stderr)
        return 1
    print(
        f"文档自检通过：{report.docs} 份文档，{report.links} 个本地链接，{report.images} 张图片，"
        f"{report.files} 个仓库文件，file-map 覆盖、核对日期与旧名清单均通过。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

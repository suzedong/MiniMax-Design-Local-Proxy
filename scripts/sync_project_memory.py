"""把本项目的 TRAE 项目记忆单向镜像到 docs/project-memory.md。

源文件由 TRAE 维护（默认位于 ~/.trae-cn/memory/projects/<项目目录名哈希>/project_memory.md），
本脚本只负责覆盖镜像文件，不回写记忆。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MIRROR_PATH = REPO_ROOT / "docs" / "project-memory.md"
MEMORY_ROOTS = (
    Path.home() / ".trae-cn" / "memory" / "projects",
    Path.home() / ".trae" / "memory" / "projects",
)
HEADER = """<!-- 由 scripts/sync_project_memory.py 从 TRAE 项目记忆单向镜像生成，不要手工编辑本文件。 -->
<!-- 源：{source} -->

> TRAE 项目记忆镜像：内容是 TRAE 本机项目记忆的只读快照，用于跨机器同步；需要修改时在本机 TRAE 中更新记忆，然后重新运行 `python scripts/sync_project_memory.py`。

"""


def _display(path: Path) -> str:
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        return path.as_posix()


def find_memory_files() -> list[Path]:
    """按项目目录名匹配 TRAE 记忆文件，找不到时返回空列表。"""
    found: list[Path] = []
    for root in MEMORY_ROOTS:
        if not root.is_dir():
            continue
        for path in root.glob("*/project_memory.md"):
            if REPO_ROOT.name in path.parent.name:
                found.append(path)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="把 TRAE 项目记忆镜像到 docs/project-memory.md"
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="显式指定 TRAE 记忆文件；默认按项目目录名在 TRAE 记忆目录中查找",
    )
    args = parser.parse_args(argv)

    if args.source is not None:
        source = args.source.expanduser()
        if not source.is_file():
            print(f"找不到记忆文件：{source}", file=sys.stderr)
            return 1
    else:
        candidates = find_memory_files()
        if not candidates:
            print("未找到本项目的 TRAE 记忆文件，请用 --source 指定", file=sys.stderr)
            return 1
        source = max(candidates, key=lambda item: item.stat().st_mtime)
        if len(candidates) > 1:
            print(
                f"存在 {len(candidates)} 个候选记忆文件，使用最新修改的：{_display(source)}"
            )

    content = source.read_text(encoding="utf-8")
    MIRROR_PATH.write_text(
        HEADER.format(source=_display(source)) + content,
        encoding="utf-8",
        newline="\n",
    )
    print(
        f"已同步 {_display(source)} -> {MIRROR_PATH.relative_to(REPO_ROOT).as_posix()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

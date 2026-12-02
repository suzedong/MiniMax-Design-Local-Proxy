#!/bin/zsh
set -e
ROOT="${0:A:h:h}"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
if [[ -x "$PYTHON" ]]; then
    if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' 2>/dev/null; then
        echo "项目虚拟环境需要 Python 3.10 或更新版本；请删除 .venv 后重新运行本脚本。" >&2
        exit 1
    fi
else
    PYTHON=""
    candidates=(
        /opt/homebrew/opt/python@3.*/bin/python3.<->(N)
        /usr/local/opt/python@3.*/bin/python3.<->(N)
        /opt/homebrew/bin/python3
        /usr/local/bin/python3
        python3
        python
    )
    for candidate in "${candidates[@]}"; do
        if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' 2>/dev/null; then
            PYTHON="$candidate"
            break
        fi
    done
    if [[ -z "$PYTHON" ]]; then
        echo "未找到 Python 3.10+。请先安装 python.org / Homebrew Python。" >&2
        exit 1
    fi
    "$PYTHON" -m venv "$ROOT/.venv"
    PYTHON="$ROOT/.venv/bin/python"
fi

"$PYTHON" -m pip install -r "$ROOT/requirements-desktop.txt"
if ! "$PYTHON" -c 'from PySide6 import QtQml, QtQuick, QtQuickControls2' 2>/dev/null; then
    echo "PySide6 Qt Quick 组件不可用，请检查桌面依赖安装结果。" >&2
    exit 1
fi
exec "$PYTHON" "$ROOT/src/proxy_client.py"

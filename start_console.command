#!/bin/zsh
set -e
ROOT="${0:A:h}"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
    echo "未找到项目 .venv。请先运行 start_proxy.command 创建环境。" >&2
    exit 1
fi
if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3, 10)); import tkinter' 2>/dev/null; then
    echo "控制台需要 Python 3.10+ 和 tkinter。请安装带 Tk 的 Python，并用它重新创建 .venv。" >&2
    exit 1
fi

exec "$PYTHON" "$ROOT/proxy_client.py"

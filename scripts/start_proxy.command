#!/bin/zsh
set -e
ROOT="${0:A:h:h}"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
if [[ -e "$PYTHON" ]]; then
    if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))'; then
        echo "现有 .venv 的 Python 低于 3.10，请手动移除 .venv 后重试。" >&2
        exit 1
    fi
else
    PYTHON=""
    for version in 3.14 3.13 3.12 3.11 3.10; do
        for candidate in "/opt/homebrew/bin/python$version" "/usr/local/bin/python$version"; do
            if [[ -x "$candidate" ]] && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))'; then
                PYTHON="$candidate"
                break 2
            fi
        done
        candidate=$(command -v "python$version" 2>/dev/null || true)
        if [[ -n "$candidate" ]] && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))'; then
            PYTHON="$candidate"
            break
        fi
    done
    if [[ -z "$PYTHON" ]]; then
        echo "未找到 Python 3.10+。请安装 python.org / Homebrew Python 后重试。" >&2
        exit 1
    fi
    "$PYTHON" -m venv "$ROOT/.venv"
    PYTHON="$ROOT/.venv/bin/python"
fi

"$PYTHON" -m pip install -r "$ROOT/requirements.txt"
echo "启动 H3 -> ComfyUI 代理；监听地址和 ComfyUI 实例以 config.yaml 为准。"
exec "$PYTHON" "$ROOT/src/proxy.py"

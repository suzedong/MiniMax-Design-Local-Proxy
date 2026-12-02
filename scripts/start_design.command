#!/bin/zsh
set -e
ROOT="${0:A:h:h}"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]] || ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' 2>/dev/null; then
    PYTHON=""
    for version in 3.14 3.13 3.12 3.11 3.10; do
        for candidate in "/opt/homebrew/bin/python$version" "/usr/local/bin/python$version"; do
            if [[ -x "$candidate" ]]; then
                PYTHON="$candidate"
                break 2
            fi
        done
        candidate=$(command -v "python$version" 2>/dev/null || true)
        if [[ -n "$candidate" ]]; then
            PYTHON="$candidate"
            break
        fi
    done
fi
if [[ -z "$PYTHON" ]]; then
    echo "未找到 Python 3.10+，无法启动 MiniMax Design 适配器。" >&2
    exit 1
fi

exec "$PYTHON" "$ROOT/src/design_gateway.py" "$@"

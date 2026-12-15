from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_step(command: list[str]) -> int:
    print(f"\n> {' '.join(command)}", flush=True)
    return subprocess.call(command, cwd=ROOT)


def main() -> int:
    lint_status = run_step([sys.executable, "-m", "ruff", "check", "src", "tests", "scripts"])
    if lint_status != 0:
        return lint_status
    doc_status = run_step([sys.executable, "scripts/check_docs.py"])
    if doc_status != 0:
        return doc_status
    return run_step([sys.executable, "-m", "unittest", "discover", "-s", "tests"])


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Smoke-test a frozen build without ComfyUI, Design, or user state."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from app_version import APP_VERSION  # noqa: E402


class SmokeError(RuntimeError):
    pass


def find_executable(explicit: str | None) -> Path:
    if explicit:
        candidate = Path(explicit).expanduser().resolve()
        if not candidate.is_file():
            raise SmokeError(f"Frozen executable not found: {candidate}")
        return candidate

    if sys.platform == "win32":
        candidates = [
            ROOT / "dist" / "MiniMaxDesignLocalProxy" / "MiniMaxDesignLocalProxy.exe"
        ]
    elif sys.platform == "darwin":
        candidates = [
            ROOT
            / "dist"
            / "MiniMax Design Local Proxy.app"
            / "Contents"
            / "MacOS"
            / "MiniMaxDesignLocalProxy",
            ROOT / "dist" / "MiniMaxDesignLocalProxy" / "MiniMaxDesignLocalProxy",
        ]
    else:
        candidates = [
            ROOT / "dist" / "MiniMaxDesignLocalProxy" / "MiniMaxDesignLocalProxy"
        ]

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    searched = "\n".join(f"  {path}" for path in candidates)
    raise SmokeError(
        "Frozen executable not found; build the PyInstaller package first. Searched:\n"
        + searched
    )


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _rewrite_template_paths(value: Any, source_root: Path) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "template" and isinstance(child, str):
                template = (source_root / child).resolve()
                if not template.is_file():
                    raise SmokeError(f"Missing production workflow: {template}")
                value[key] = str(template)
            else:
                _rewrite_template_paths(child, source_root)
    elif isinstance(value, list):
        for child in value:
            _rewrite_template_paths(child, source_root)


def _template_relative_paths(value: Any, source_root: Path) -> set[str]:
    relatives: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "template" and isinstance(child, str):
                template = (source_root / child).resolve()
                relatives.add(template.relative_to(source_root).as_posix())
            else:
                relatives.update(_template_relative_paths(child, source_root))
    elif isinstance(value, list):
        for child in value:
            relatives.update(_template_relative_paths(child, source_root))
    return relatives


def make_smoke_config(
    source_root: Path, data_dir: Path, port: int
) -> tuple[dict[str, Any], set[str]]:
    source_root = source_root.resolve()
    config_path = source_root / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise SmokeError(f"Invalid production config: {config_path}")

    resource_relatives = _template_relative_paths(config, source_root)
    _rewrite_template_paths(config, source_root)

    server = config.setdefault("server", {})
    server["host"] = "127.0.0.1"
    server["port"] = port
    server["public_base_url"] = f"http://127.0.0.1:{port}"

    comfyui = config.setdefault("comfyui", {})
    comfyui["base_urls"] = ["http://127.0.0.1:9"]
    cloud = config.setdefault("cloud", {})
    cloud["base_url"] = "http://127.0.0.1:9"

    storage = config.setdefault("storage", {})
    storage["output_dir"] = str(data_dir / "generated")
    storage["state_db"] = str(data_dir / "state.sqlite3")
    return config, resource_relatives


def smoke_environment(
    config_path: Path, user_config_path: Path, data_dir: Path
) -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "H3_PROXY_CONFIG": str(config_path),
            "H3_PROXY_USER_CONFIG": str(user_config_path),
            "H3_PROXY_DATA_DIR": str(data_dir),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "QT_QPA_PLATFORM": "offscreen",
            "QT_QUICK_BACKEND": "software",
        }
    )
    environment.pop("H3_PROXY_MANAGED_LOGS", None)
    environment.pop("ELECTRON_RUN_AS_NODE", None)
    return environment


def _log_tail(path: Path, limit: int = 6000) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if len(text) > limit:
        text = text[-limit:]
    return f"--- {path} ---\n{text}\n"


def collect_logs(data_dir: Path) -> str:
    paths = [data_dir / "proxy-stdout.log", *sorted(data_dir.rglob("*.log"))]
    chunks: list[str] = []
    seen: set[Path] = set()
    for path in paths:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        chunks.append(_log_tail(path))
    return "\n".join(chunks) or "(no log files)"


def wait_for_health(
    process: subprocess.Popen[bytes],
    port: int,
    data_dir: Path,
    timeout: float,
) -> dict[str, Any]:
    url = f"http://127.0.0.1:{port}/__proxy/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None

    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SmokeError(
                f"Proxy child exited early with code {process.returncode}.\n"
                f"{collect_logs(data_dir)}"
            )
        try:
            with opener.open(url, timeout=2) as response:
                payload = json.load(response)
            if isinstance(payload, dict) and payload.get("status") == "ok":
                return payload
            last_error = SmokeError(f"Unexpected health payload: {payload!r}")
        except (OSError, ValueError) as exc:
            last_error = exc
        time.sleep(0.25)

    raise SmokeError(
        f"Health check did not become ready within {timeout:.0f}s: {last_error}\n"
        f"{collect_logs(data_dir)}"
    )


def verify_health_and_resources(
    health: dict[str, Any],
    source_root: Path,
    data_dir: Path,
    resource_relatives: set[str],
) -> None:
    if health.get("version") != APP_VERSION:
        raise SmokeError(
            f"Health version {health.get('version')!r} does not match "
            f"APP_VERSION {APP_VERSION!r}"
        )

    reported_data_dir = health.get("data_dir")
    if not reported_data_dir:
        raise SmokeError(f"Health response has no data_dir: {health!r}")
    actual_data_dir = Path(str(reported_data_dir)).resolve()
    if os.path.normcase(str(actual_data_dir)) != os.path.normcase(
        str(data_dir.resolve())
    ):
        raise SmokeError(
            f"Health data_dir {actual_data_dir} does not match temporary "
            f"data directory {data_dir.resolve()}"
        )

    project_root_value = health.get("project_root")
    if not project_root_value:
        raise SmokeError(f"Health response has no project_root: {health!r}")
    project_root = Path(str(project_root_value)).resolve()
    if not project_root.is_dir():
        raise SmokeError(f"Resource directory does not exist: {project_root}")

    required = {"config.yaml", "assets/h3_proxy.png", *resource_relatives}
    for qml_file in (source_root / "src" / "qml").rglob("*"):
        if qml_file.is_file():
            required.add(qml_file.relative_to(source_root).as_posix())

    missing = [relative for relative in sorted(required) if not (project_root / relative).is_file()]
    if missing:
        raise SmokeError(
            "Frozen resource directory is missing files:\n"
            + "\n".join(f"  {relative}" for relative in missing)
        )


def stop_proxy(process: subprocess.Popen[bytes], data_dir: Path) -> None:
    if process.poll() is not None:
        if process.returncode != 0:
            raise SmokeError(
                f"Proxy exited with code {process.returncode}.\n"
                f"{collect_logs(data_dir)}"
            )
        return

    windows_terminated = False
    try:
        if sys.platform == "win32":
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            process.send_signal(signal.SIGINT)
        try:
            return_code = process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            if sys.platform != "win32":
                raise
            process.terminate()
            return_code = process.wait(timeout=5)
            windows_terminated = True
            print("CTRL_BREAK did not stop the windowed proxy; used process.terminate().")
    except (OSError, subprocess.TimeoutExpired) as exc:
        process.kill()
        process.wait(timeout=5)
        raise SmokeError(
            f"Proxy did not stop normally: {exc}\n{collect_logs(data_dir)}"
        ) from exc

    if return_code != 0 and not windows_terminated:
        raise SmokeError(
            f"Proxy stopped with non-zero code {return_code}.\n"
            f"{collect_logs(data_dir)}"
        )


def kill_proxy(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def run_qml_smoke(
    executable: Path, environment: dict[str, str], timeout: float
) -> None:
    try:
        result = subprocess.run(
            [str(executable), "--qml-smoke"],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SmokeError(f"Offscreen QML smoke timed out after {timeout:.0f}s") from exc
    if result.returncode != 0:
        raise SmokeError(
            f"Offscreen QML smoke failed with code {result.returncode}.\n"
            f"{result.stdout}"
        )


def run_smoke(args: argparse.Namespace) -> None:
    source_root = args.source_root.expanduser().resolve()
    executable = find_executable(args.executable)
    data_dir = Path(tempfile.mkdtemp(prefix="minimax-frozen-smoke-")).resolve()
    if args.keep_temp:
        print(f"Temporary smoke directory: {data_dir}")

    try:
        port = free_port()
        config, resource_relatives = make_smoke_config(source_root, data_dir, port)
        config_path = data_dir / "smoke-config.json"
        config_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        environment = smoke_environment(
            config_path, data_dir / "config.user.yaml", data_dir
        )

        creation_flags = 0
        if sys.platform == "win32":
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP
        stdout_path = data_dir / "proxy-stdout.log"
        with stdout_path.open("wb") as stdout_file:
            process = subprocess.Popen(
                [str(executable), "--proxy-child"],
                cwd=str(source_root),
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=stdout_file,
                stderr=subprocess.STDOUT,
                creationflags=creation_flags,
            )

        try:
            health = wait_for_health(process, port, data_dir, args.startup_timeout)
            verify_health_and_resources(
                health, source_root, data_dir, resource_relatives
            )
            stop_proxy(process, data_dir)
        except Exception:
            kill_proxy(process)
            raise

        run_qml_smoke(executable, environment, args.startup_timeout)
        print(
            "Frozen smoke passed: proxy health/version, temporary data/config, "
            "bundled resources, proxy shutdown, and offscreen QML."
        )
    finally:
        if not args.keep_temp:
            shutil.rmtree(data_dir, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", help="Path to the frozen executable")
    parser.add_argument(
        "--source-root", type=Path, default=ROOT, help="Repository root (for resources)"
    )
    parser.add_argument(
        "--startup-timeout", type=float, default=60, help="Health/QML timeout in seconds"
    )
    parser.add_argument(
        "--keep-temp", action="store_true", help="Keep temporary config/data for debugging"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        run_smoke(args)
    except SmokeError as exc:
        print(f"Frozen smoke failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

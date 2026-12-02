from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

APP_DIR_NAME = "MiniMaxDesignLocalProxy"
PROJECT_ID = "com.minimax.design.localproxy"
SOURCE_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class RuntimePaths:
    packaged: bool
    resource_dir: Path
    data_dir: Path

    @property
    def instance_id(self) -> str:
        root = Path(sys.executable).resolve().parent if self.packaged else self.resource_dir
        return str(root)

    @property
    def default_config(self) -> Path:
        return self.resource_dir / "config.yaml"

    @property
    def user_config(self) -> Path:
        return self.data_dir / "config.user.yaml"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def qml_dir(self) -> Path:
        return self.resource_dir / "src" / "qml"

    @property
    def qml_main(self) -> Path:
        return self.qml_dir / "Main.qml"

    @property
    def state_db_default(self) -> str:
        return "proxy_state.sqlite3" if self.packaged else "data/proxy_state.sqlite3"

    @property
    def design_launch_record(self) -> Path:
        if self.packaged:
            return self.data_dir / "minimax_h3_proxy.design.json"
        return Path(tempfile.gettempdir()) / "minimax_h3_proxy.design.json"


@dataclass(frozen=True)
class RuntimeConfiguration:
    paths: RuntimePaths
    config_path: Path
    user_config_path: Path | None
    storage_base_dir: Path


def _default_data_dir(platform: str, environ: Mapping[str, str]) -> Path:
    if platform == "win32":
        root = Path(environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / APP_DIR_NAME


def runtime_configuration() -> RuntimeConfiguration:
    packaged = bool(getattr(sys, "frozen", False))
    if packaged:
        resource_dir = Path(
            getattr(sys, "_MEIPASS", None) or Path(sys.executable).resolve().parent
        )
    else:
        resource_dir = SOURCE_ROOT

    data_override = os.environ.get("H3_PROXY_DATA_DIR")
    data_dir = (
        Path(data_override).expanduser()
        if data_override
        else _default_data_dir(sys.platform, os.environ)
        if packaged
        else SOURCE_ROOT
    )
    paths = RuntimePaths(
        packaged=packaged,
        resource_dir=resource_dir.resolve(),
        data_dir=data_dir.resolve(),
    )

    config_override = os.environ.get("H3_PROXY_CONFIG")
    user_config_override = os.environ.get("H3_PROXY_USER_CONFIG")
    config_path = (
        Path(config_override).expanduser() if config_override else paths.default_config
    ).resolve()
    if user_config_override:
        user_config_path = Path(user_config_override).expanduser().resolve()
    elif packaged and not config_override:
        user_config_path = paths.user_config
    else:
        user_config_path = None
    storage_base_dir = (
        config_path.parent if config_override or not packaged else paths.data_dir
    )
    return RuntimeConfiguration(paths, config_path, user_config_path, storage_base_dir)

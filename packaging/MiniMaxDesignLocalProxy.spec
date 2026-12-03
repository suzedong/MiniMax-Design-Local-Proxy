# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path

import yaml
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

project_dir = Path(SPECPATH).resolve().parent
config_path = project_dir / "config.yaml"
config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
template_paths = set()


def collect_templates(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "template" and isinstance(child, str):
                path = (project_dir / child).resolve()
                path.relative_to(project_dir)
                if not path.is_file():
                    raise FileNotFoundError(f"Missing production workflow: {path}")
                template_paths.add(path)
            else:
                collect_templates(child)
    elif isinstance(value, list):
        for child in value:
            collect_templates(child)


collect_templates(config.get("workflows", {}))
datas = [
    (str(config_path), "."),
    (str(project_dir / "src" / "qml"), "src/qml"),
    (str(project_dir / "assets" / "h3_proxy.png"), "assets"),
]
for path in sorted(template_paths):
    datas.append((str(path), str(path.parent.relative_to(project_dir))))
datas += collect_data_files("imageio_ffmpeg")

hiddenimports = [
    *collect_submodules("uvicorn"),
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickControls2",
]
analysis = Analysis(
    [str(project_dir / "src" / "proxy_client.py")],
    pathex=[str(project_dir / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[str(project_dir / "packaging" / "hooks")],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(analysis.pure)
executable = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="MiniMaxDesignLocalProxy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(project_dir / "assets" / "h3_proxy.ico"),
)
collection = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="MiniMaxDesignLocalProxy",
)

if sys.platform == "darwin":
    app = BUNDLE(
        collection,
        name="MiniMax Design Local Proxy.app",
        icon=str(project_dir / "assets" / "h3_proxy.icns"),
        bundle_identifier="com.minimax.design.localproxy",
        info_plist={
            "CFBundleDisplayName": "MiniMax Design Local Proxy",
            "NSHighResolutionCapable": True,
        },
    )

# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path

import yaml
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

project_dir = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(project_dir / "src"))
from app_version import APP_VERSION, PROJECT_VERSION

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

windows_version = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    numeric_version = tuple(int(part) for part in PROJECT_VERSION.split(".")[:4])
    numeric_version = (*numeric_version, *(0,) * (4 - len(numeric_version)))
    windows_version = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=numeric_version,
            prodvers=numeric_version,
            mask=0x3F,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", "MiniMax"),
                            StringStruct(
                                "FileDescription", "MiniMax Design Local Proxy"
                            ),
                            StringStruct("FileVersion", APP_VERSION),
                            StringStruct("InternalName", "MiniMaxDesignLocalProxy"),
                            StringStruct(
                                "OriginalFilename", "MiniMaxDesignLocalProxy.exe"
                            ),
                            StringStruct("ProductName", "MiniMax Design Local Proxy"),
                            StringStruct("ProductVersion", PROJECT_VERSION),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )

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
    version=windows_version,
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
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": PROJECT_VERSION,
            "NSHighResolutionCapable": True,
        },
    )

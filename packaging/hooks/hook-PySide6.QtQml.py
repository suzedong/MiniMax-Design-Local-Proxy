"""Collect only the Qt QML modules imported by the desktop console."""

from pathlib import PurePath

from PyInstaller.utils.hooks.qt import add_qt6_dependencies, pyside6_library_info

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
qml_binaries, qml_datas = pyside6_library_info.collect_qtqml_files()

qml_root = PurePath(pyside6_library_info.qt_rel_dir) / "qml"
allowed_roots = ("QtCore", "QtNetwork", "QtQml", "QtQuick")


def _is_console_qml_module(entry):
    destination = PurePath(entry[1])
    try:
        relative = destination.relative_to(qml_root).as_posix()
    except ValueError:
        return True
    return any(
        relative == root or relative.startswith(f"{root}/")
        for root in allowed_roots
    )


binaries += [entry for entry in qml_binaries if _is_console_qml_module(entry)]
datas += [entry for entry in qml_datas if _is_console_qml_module(entry)]

from __future__ import annotations

import ctypes
import os
import sys

from proxy_logging import PROXY_MANAGED_LOGS_ENV


def _run_proxy_child() -> None:
    os.environ[PROXY_MANAGED_LOGS_ENV] = "1"

    import uvicorn

    from proxy import app, manager

    server = manager.config.get("server", {})
    uvicorn.run(
        app,
        host=str(server.get("host", "127.0.0.1")),
        port=int(server.get("port", 8787)),
        reload=False,
        access_log=False,
    )


def _run_design_gateway_child(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        import windows_gateway

        raise SystemExit(windows_gateway.main(argv))
    import design_gateway

    raise SystemExit(design_gateway.main(argv))


def _desktop_main(*, qml_smoke: bool = False) -> int:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    from desktop_controller import DesktopController
    from desktop_services import SingleInstance
    from runtime_paths import runtime_configuration

    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MiniMax.Design.LocalProxy")

    runtime = runtime_configuration()
    instance = SingleInstance(runtime.paths)
    if not instance.acquire():
        instance.activate_existing()
        print("另一个桌面控制台正在运行；已请求激活现有窗口。", file=sys.stderr)
        return 0

    app = None
    try:
        QQuickStyle.setStyle("Fusion")
        app = QGuiApplication(sys.argv[:1])
        app.setApplicationName("MiniMax Design Local Proxy")
        app.setApplicationDisplayName("MiniMax Design Local Proxy")
        app.setWindowIcon(
            QIcon(str(runtime.paths.resource_dir / "assets" / "h3_proxy.png"))
        )
        app.setOrganizationName("MiniMax")
        app.setQuitOnLastWindowClosed(False)

        controller = DesktopController(instance)
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("controller", controller)
        try:
            engine.load(QUrl.fromLocalFile(str(runtime.paths.qml_main)))
            if not engine.rootObjects():
                raise RuntimeError("QML 引擎未创建主窗口，请检查 QML 错误输出。")
        except Exception as exc:
            print(f"QML 加载失败：{runtime.paths.qml_main}\n{exc}", file=sys.stderr)
            return 2

        if qml_smoke:
            controller.shutdown()
            return 0

        app.aboutToQuit.connect(controller.shutdown)
        controller.start()
        return app.exec()
    finally:
        if app is not None and app.closingDown() and "controller" in locals():
            controller.shutdown()
        instance.close()


def main() -> int:
    if "--proxy-child" in sys.argv:
        _run_proxy_child()
        return 0
    if "--design-gateway" in sys.argv:
        return _run_design_gateway_child(sys.argv[2:])
    if "--qml-smoke" in sys.argv:
        return _desktop_main(qml_smoke=True)
    return _desktop_main()


if __name__ == "__main__":
    raise SystemExit(main())

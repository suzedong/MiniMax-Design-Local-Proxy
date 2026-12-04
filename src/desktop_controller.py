from __future__ import annotations

import json
import queue
import threading
import urllib.request

import PySide6
from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
    qVersion,
)
from PySide6.QtGui import QGuiApplication

from desktop_runtime import (
    CLIENT_LOG_MAX_BYTES,
    EVENT_BATCH_SIZE,
    LOG_TEXT_MAX_LINES,
    PROXY_URL,
    RUNTIME,
    USER_CONFIG_PATH,
    ConsoleSession,
    DesktopError,
    DesktopSettings,
    SingleInstance,
)
from desktop_services import (
    InvalidUserConfig,
    default_desktop_settings,
    save_desktop_settings,
    validate_comfyui_urls,
)

DANGER = "#FF6B81"
SUCCESS = "#45D6B5"
CODE = "#C8D6E8"


def _log_color(line: str) -> str:
    lowered = line.lower()
    error_text = lowered.replace("标准错误：", "").replace("不含任务错误详情", "")
    if any(word in error_text for word in ("error", "failed", "exception", "失败", "错误", "异常")):
        return DANGER
    if any(word in lowered for word in ("warning", "warn", "警告")):
        return "#E5B567"
    if any(word in line for word in ("成功", "正常", "已启动", "已恢复", "已就绪", "已完成", "已导出")):
        return SUCCESS
    return CODE


class LogModel(QAbstractListModel):
    TextRole = Qt.ItemDataRole.UserRole + 1
    ColorRole = Qt.ItemDataRole.UserRole + 2

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, str]] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def roleNames(self) -> dict[int, bytes]:
        return {self.TextRole: b"text", self.ColorRole: b"color"}

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        text, color = self._rows[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, self.TextRole):
            return text
        if role == self.ColorRole:
            return color
        return None

    def append_text(self, text: str) -> None:
        lines = text.splitlines()
        if not lines:
            return
        lines = lines[-LOG_TEXT_MAX_LINES:]
        overflow = max(0, len(self._rows) + len(lines) - LOG_TEXT_MAX_LINES)
        if overflow:
            self.beginRemoveRows(QModelIndex(), 0, overflow - 1)
            del self._rows[:overflow]
            self.endRemoveRows()
        first = len(self._rows)
        self.beginInsertRows(QModelIndex(), first, first + len(lines) - 1)
        self._rows.extend((line, _log_color(line)) for line in lines)
        self.endInsertRows()

    def clear(self) -> None:
        if not self._rows:
            return
        self.beginResetModel()
        self._rows.clear()
        self.endResetModel()


class TaskModel(QAbstractListModel):
    TimeRole = Qt.ItemDataRole.UserRole + 1
    KindRole = Qt.ItemDataRole.UserRole + 2
    ProviderRole = Qt.ItemDataRole.UserRole + 3
    StatusRole = Qt.ItemDataRole.UserRole + 4
    SummaryRole = Qt.ItemDataRole.UserRole + 5
    RawStatusRole = Qt.ItemDataRole.UserRole + 6
    _ROLE_NAMES = (b"time", b"kind", b"provider", b"status", b"summary", b"rawStatus")

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, str, str, str, str, str]] = []
        self._snapshot: tuple[tuple[str, ...], ...] | None = None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.TimeRole + index: name for index, name in enumerate(self._ROLE_NAMES)
        }

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        offset = role - self.TimeRole
        if 0 <= offset < len(self._ROLE_NAMES):
            return self._rows[index.row()][offset]
        if role == Qt.ItemDataRole.DisplayRole:
            return self._rows[index.row()][3]
        return None

    def replace_tasks(self, rows: list[tuple[str, str, str, str, str, str]]) -> None:
        rows = rows[:8]
        snapshot = tuple(rows)
        if snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()


class SettingsDraft(QObject):
    urlsTextChanged = Signal()
    outputDirChanged = Signal()
    autoStartChanged = Signal()
    firstRunChanged = Signal()
    loadWarningChanged = Signal()
    checkingChanged = Signal()
    checkStateChanged = Signal()
    checkTextChanged = Signal()
    finished = Signal(bool)
    messageRequested = Signal(str, str, str)

    def __init__(self, session: ConsoleSession, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._session = session
        self._urls_text = ""
        self._output_dir = ""
        self._auto_start = False
        self._settings: DesktopSettings | None = None
        self._first_run: bool | None = None
        self._load_warning = ""
        self._checking = False
        self._check_state = "idle"
        self._check_text = "尚未检查；检查不会提交生成任务。"
        self._check_queue: queue.Queue = queue.Queue()
        self._check_generation: int | None = None
        self._generation_counter = 0

    def load(
        self, settings: DesktopSettings, first_run: bool, load_warning: str = ""
    ) -> None:
        self.cancel_check()
        self._settings = settings
        self._first_run = first_run
        self._set_load_warning(load_warning)
        self.urlsText = "\n".join(settings.comfyui_urls)
        self.outputDir = settings.output_dir
        self.autoStart = settings.auto_start
        self._set_first_run(first_run)
        self._set_check_state("idle")
        self._set_check_text("尚未检查；检查不会提交生成任务。")

    def _get_urls_text(self) -> str:
        return self._urls_text

    def _set_urls_text(self, value: str) -> None:
        value = str(value)
        if value != self._urls_text:
            self._urls_text = value
            self.urlsTextChanged.emit()

    def _get_output_dir(self) -> str:
        return self._output_dir

    def _set_output_dir(self, value: str) -> None:
        value = str(value)
        if value != self._output_dir:
            self._output_dir = value
            self.outputDirChanged.emit()

    def _get_auto_start(self) -> bool:
        return self._auto_start

    def _set_auto_start(self, value: bool) -> None:
        value = bool(value)
        if value != self._auto_start:
            self._auto_start = value
            self.autoStartChanged.emit()

    def _get_first_run(self) -> bool:
        return bool(self._first_run)

    def _set_first_run(self, value: bool) -> None:
        if value != self._first_run:
            self._first_run = value
            self.firstRunChanged.emit()

    def _get_load_warning(self) -> str:
        return self._load_warning

    def _set_load_warning(self, value: str) -> None:
        value = str(value)
        if value != self._load_warning:
            self._load_warning = value
            self.loadWarningChanged.emit()

    def _get_checking(self) -> bool:
        return self._checking

    def _set_checking(self, value: bool) -> None:
        if value != self._checking:
            self._checking = value
            self.checkingChanged.emit()

    def _get_check_state(self) -> str:
        return self._check_state

    def _set_check_state(self, value: str) -> None:
        if value != self._check_state:
            self._check_state = value
            self.checkStateChanged.emit()

    def _get_check_text(self) -> str:
        return self._check_text

    def _set_check_text(self, value: str) -> None:
        if value != self._check_text:
            self._check_text = value
            self.checkTextChanged.emit()

    urlsText = Property(str, _get_urls_text, _set_urls_text, notify=urlsTextChanged)
    outputDir = Property(str, _get_output_dir, _set_output_dir, notify=outputDirChanged)
    autoStart = Property(bool, _get_auto_start, _set_auto_start, notify=autoStartChanged)
    resourceDir = Property(str, lambda self: str(RUNTIME.paths.resource_dir), constant=True)
    dataDir = Property(str, lambda self: str(RUNTIME.paths.data_dir), constant=True)
    configPath = Property(str, lambda self: str(USER_CONFIG_PATH), constant=True)
    firstRun = Property(bool, _get_first_run, notify=firstRunChanged)
    loadWarning = Property(str, _get_load_warning, notify=loadWarningChanged)
    checking = Property(bool, _get_checking, notify=checkingChanged)
    checkState = Property(str, _get_check_state, notify=checkStateChanged)
    checkText = Property(str, _get_check_text, notify=checkTextChanged)

    @Slot()
    def check(self) -> None:
        if self._settings is None or self._checking:
            return
        try:
            urls = validate_comfyui_urls(self._urls_text.splitlines())
        except DesktopError as exc:
            self._set_check_state("failed")
            self._set_check_text(str(exc))
            self.messageRequested.emit("ComfyUI 地址无效", str(exc), "error")
            return
        self._generation_counter += 1
        generation = self._generation_counter
        self._check_generation = generation
        self._set_checking(True)
        self._set_check_state("checking")
        self._set_check_text("正在后台检查…")

        def perform_check() -> None:
            messages = []
            passed = 0
            for url in urls:
                try:
                    with urllib.request.urlopen(f"{url}/system_stats", timeout=4) as response:
                        result = json.load(response)
                    if not isinstance(result, dict):
                        raise ValueError("响应不是 JSON 对象")
                    passed += 1
                    messages.append(f"{url}：可用")
                except Exception as exc:
                    messages.append(f"{url}：{exc}")
            self._check_queue.put((generation, passed, len(urls), "；".join(messages)))

        threading.Thread(
            target=perform_check, name="comfyui-settings-check", daemon=True
        ).start()

    def _poll_check(self) -> None:
        try:
            while True:
                result = self._check_queue.get_nowait()
                generation = result[0]
                if self._settings is None or generation != self._check_generation:
                    continue
                self._set_checking(False)
                self._check_generation = None
                if len(result) == 2:
                    message = "\n".join(str(item) for item in result[1])
                    self._set_check_state("passed")
                    self._set_check_text(message)
                    continue
                _, passed, total, message = result
                self._set_check_state(
                    "success" if passed == total else "partial" if passed else "failed"
                )
                self._set_check_text(message)
                if passed != total:
                    self.messageRequested.emit(
                        "ComfyUI 检查未全部通过", message + "\n仍可保存配置并稍后重试。", "warning"
                    )
        except queue.Empty:
            pass

    def poll_check(self) -> None:
        self._poll_check()

    def cancel_check(self) -> None:
        self._generation_counter += 1
        self._check_generation = None
        self._set_checking(False)

    @Slot()
    def save(self) -> None:
        if self._settings is None:
            return
        try:
            settings = DesktopSettings(
                validate_comfyui_urls(self._urls_text.splitlines()),
                self._output_dir.strip(),
                self._auto_start,
            )
            save_desktop_settings(USER_CONFIG_PATH, settings)
        except DesktopError as exc:
            self.messageRequested.emit("无法保存设置", str(exc), "error")
            return
        first_run = bool(self._first_run)
        self._settings = None
        self._first_run = None
        self._set_load_warning("")
        self.cancel_check()
        self._session.settings_finished(settings, first_run)
        self.finished.emit(True)

    @Slot()
    def cancel(self) -> None:
        if self._settings is None:
            return
        first_run = bool(self._first_run)
        self._settings = None
        self._first_run = None
        self.cancel_check()
        self._session.settings_finished(None, first_run)
        self.finished.emit(False)

    @Slot(QUrl)
    def select_output_directory(self, selected: QUrl) -> None:
        if self._settings is None:
            return
        directory = selected.toLocalFile()
        if directory:
            self.outputDir = directory


class DesktopController(QObject):
    stateChanged = Signal()
    settingsRequested = Signal()
    messageRequested = Signal(str, str, str)
    restartRequested = Signal()
    restoreRequested = Signal()
    clearArtifactsRequested = Signal()
    closeRequested = Signal()

    def __init__(
        self, single_instance: SingleInstance | None = None, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.session = ConsoleSession(single_instance, listener=self)
        self._runtime_log_model = LogModel(self)
        self._proxy_log_model = LogModel(self)
        self._task_model = TaskModel(self)
        self._settings_draft = SettingsDraft(self.session, self)
        self._draft = self._settings_draft
        self._event_timer = QTimer(self)
        self._event_timer.setInterval(50)
        self._event_timer.timeout.connect(self._drain_events)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(200)
        self._refresh_timer.timeout.connect(self._scheduled_refresh)
        self._instance_timer = QTimer(self)
        self._instance_timer.setInterval(250)
        self._instance_timer.timeout.connect(self.session.poll_single_instance)

    def start(self) -> None:
        self.session.start()
        self._event_timer.start()
        self._refresh_timer.start(200)
        self._instance_timer.start()
        QTimer.singleShot(0, self.session.desktop_startup)

    def runtime_log(self, line: str) -> None:
        self.runtimeLogModel.append_text(line)

    def proxy_logs(self, text: str) -> None:
        self.proxyLogModel.append_text(text)

    def logs_cleared(self) -> None:
        self.runtimeLogModel.clear()
        self.proxyLogModel.clear()

    def tasks_changed(self, rows: list[tuple[str, str, str, str, str, str]]) -> None:
        self.taskModel.replace_tasks(rows)

    def state_changed(self) -> None:
        self.stateChanged.emit()

    def message_requested(self, title: str, message: str, severity: str) -> None:
        self.messageRequested.emit(title, message, severity)

    def settings_requested(self, first_run: bool) -> None:
        self._open_settings(first_run)

    def restart_requested(self) -> None:
        self.restartRequested.emit()

    def restore_requested(self) -> None:
        self.restoreRequested.emit()

    def clear_artifacts_requested(self) -> None:
        self.clearArtifactsRequested.emit()

    def close_requested(self) -> None:
        self.closeRequested.emit()

    def activation_requested(self) -> None:
        for window in QGuiApplication.topLevelWindows():
            window.raise_()
            window.requestActivate()

    def close_finished(self) -> None:
        self._event_timer.stop()
        self._refresh_timer.stop()
        self._instance_timer.stop()
        app = QCoreApplication.instance()
        if app is not None:
            app.exit(0)

    def shutdown(self) -> None:
        if not self.session.closed:
            self.session._finish_close()

    def _drain_events(self) -> None:
        self.session.drain_events()
        self._settings_draft.poll_check()

    def _scheduled_refresh(self) -> None:
        if self.session.closed:
            return
        self.session.enqueue_refresh()
        self._refresh_timer.start(700)

    def _open_settings(self, first_run: bool = False) -> None:
        if self.session.closed or self.session.busy_action is not None:
            return
        load_warning = ""
        try:
            settings = self.session.settings_for_edit()
        except InvalidUserConfig as exc:
            settings = default_desktop_settings(RUNTIME.paths.packaged)
            load_warning = (
                f"原用户配置无效：{exc}\n"
                "已载入可编辑的默认草稿。保存时会先将原文件备份到配置同目录，"
                "再写入本次设置。"
            )
        except DesktopError as exc:
            self.messageRequested.emit("无法读取用户配置", str(exc), "error")
            return
        self._settings_draft = SettingsDraft(self.session, self)
        self._draft = self._settings_draft
        self._settings_draft.load(settings, first_run, load_warning)
        self.settingsRequested.emit()

    @Slot()
    def startProxy(self) -> None:
        self.session.start_proxy()

    @Slot()
    def stopProxy(self) -> None:
        self.session.stop_proxy()

    @Slot()
    def startDesign(self) -> None:
        self.session.start_design()

    @Slot()
    def restoreDesign(self) -> None:
        self.session.restore_design()

    @Slot()
    def openGenerated(self) -> None:
        self.session.open_generated_files()

    @Slot()
    def exportDiagnostics(self) -> None:
        self.session.export_diagnostics()

    @Slot()
    def clearArtifacts(self) -> None:
        self.session.clear_artifacts()

    @Slot()
    def openSettings(self) -> None:
        self._open_settings(False)

    @Slot()
    def refresh(self) -> None:
        self.session.enqueue_refresh()

    @Slot()
    def requestClose(self) -> None:
        self.session.request_close()

    @Slot(str)
    def respondClose(self, choice: str) -> None:
        self.session.respond_close(choice)

    @Slot(bool)
    def respondRestart(self, accepted: bool) -> None:
        self.session.respond_restart(accepted)

    @Slot(bool)
    def respondRestore(self, accepted: bool) -> None:
        self.session.respond_restore(accepted)

    @Slot(bool)
    def respondClearArtifacts(self, accepted: bool) -> None:
        self.session.respond_clear_artifacts(accepted)

    def _can_manage(self) -> bool:
        return not self.session.closed and self.session.busy_action is None

    def _get_can_start_proxy(self) -> bool:
        return (
            self._can_manage()
            and self.session.health_state.online is not True
            and self.session.owned_process is None
        )

    def _get_can_stop_proxy(self) -> bool:
        return self._can_manage() and (
            self.session.health_state.online is True or self.session.owned_process is not None
        )

    def _get_can_start_design(self) -> bool:
        return (
            self._can_manage()
            and not self.session.design_processes
            and not self.session.design_process_error
        )

    def _get_task_notice_text(self) -> str:
        if not self.session.tasks_error:
            return ""
        if self._task_model.rowCount():
            return "任务状态未知 · 显示上次成功结果"
        return "任务状态未知"

    def _get_task_empty_text(self) -> str:
        if self.session.tasks_error:
            return "暂时无法获取最近任务，请查看运行日志"
        return "暂无任务记录"

    def _get_can_clear_artifacts(self) -> bool:
        return self._can_manage() and not (
            self.session.closing
            or self.session.auto_start_pending
            or self.session.restart_pending
            or self.session.restore_pending
            or self.session.close_choice_pending
            or self.session.clear_pending
        )

    runtimeLogModel = Property(
        QObject, lambda self: self._runtime_log_model, constant=True
    )
    proxyLogModel = Property(QObject, lambda self: self._proxy_log_model, constant=True)
    taskModel = Property(QObject, lambda self: self._task_model, constant=True)
    taskNoticeText = Property(
        str, _get_task_notice_text, notify=stateChanged
    )
    taskEmptyText = Property(str, _get_task_empty_text, notify=stateChanged)
    settingsDraft = Property(QObject, lambda self: self._settings_draft, constant=True)
    statusText = Property(str, lambda self: self.session.status_text, notify=stateChanged)
    detailText = Property(str, lambda self: self.session.detail_text, notify=stateChanged)
    detailSecondaryText = Property(
        str, lambda self: self.session.detail_secondary_text, notify=stateChanged
    )
    designStatusText = Property(
        str, lambda self: self.session.design_status_text, notify=stateChanged
    )
    designDetailText = Property(
        str, lambda self: self.session.design_detail_text, notify=stateChanged
    )
    busyAction = Property(str, lambda self: self.session.busy_action or "", notify=stateChanged)
    proxyUrl = Property(str, lambda self: PROXY_URL, constant=True)
    dataDir = Property(str, lambda self: str(RUNTIME.paths.data_dir), constant=True)
    versionText = Property(
        str, lambda self: f"PySide6 {PySide6.__version__} · Qt {qVersion()}", constant=True
    )
    canStartProxy = Property(bool, _get_can_start_proxy, notify=stateChanged)
    canStopProxy = Property(bool, _get_can_stop_proxy, notify=stateChanged)
    canStartDesign = Property(bool, _get_can_start_design, notify=stateChanged)
    canRestoreDesign = Property(bool, _can_manage, notify=stateChanged)
    canOpenSettings = Property(bool, _can_manage, notify=stateChanged)
    canExportDiagnostics = Property(bool, _can_manage, notify=stateChanged)
    canClearArtifacts = Property(bool, _get_can_clear_artifacts, notify=stateChanged)
    canOpenGenerated = Property(bool, _can_manage, notify=stateChanged)


__all__ = [
    "CLIENT_LOG_MAX_BYTES", "EVENT_BATCH_SIZE", "LOG_TEXT_MAX_LINES", "DesktopController",
    "LogModel", "SettingsDraft", "TaskModel",
]

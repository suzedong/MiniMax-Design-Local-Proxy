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

import gateway_common
import gateway_profiles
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
    design_gateway_allows_launch,
    design_gateway_allows_restore,
)
from desktop_services import (
    ConfigRebuildConfirmationRequired,
    InvalidUserConfig,
    default_desktop_settings,
    save_desktop_settings,
    validate_http_urls,
)
from tela_service import RESIDENT_RISK_MESSAGE, RESIDENT_RISK_TITLE

DANGER = "#FF6B81"
SUCCESS = "#45D6B5"
CODE = "#C8D6E8"

DESIGN_FILE_STATE_LABELS = {
    "not_installed": "未安装",
    "unsupported_build": "版本不受支持",
    "unknown_file": "文件未识别",
    "check_failed": "检测失败",
    "original_ready": "原版就绪",
    "patched_ready": "已补丁",
    "checking": "正在检测",
}
DESIGN_BACKUP_STATE_LABELS = {
    "not_needed": "无需备份",
    "available": "可用",
    "missing": "缺失",
    "mismatch": "不匹配",
    "invalid": "无效",
    "unknown": "未知",
}
DESIGN_PROFILE_SOURCE_LABELS = {
    "builtin": "内置",
    "local": "本地导入",
    "local_override": "本地覆盖",
}
DESIGN_PLATFORM_LABELS = {
    "darwin": "macOS",
    "win32": "Windows",
}
GATEWAY_IMPORT_ACTION_LABELS = {
    "unchanged": "一致/重复",
    "add": "新增",
    "update": "更新",
    "override_builtin": "覆盖内置",
    "remove_override": "移除本地覆盖",
}


def _format_gateway_import_plan(
    plan: gateway_profiles.ProfileImportPlan, source: str
) -> str:
    counts = {action: 0 for action in GATEWAY_IMPORT_ACTION_LABELS}
    lines = [
        f"来源文件：{source}",
        f"写入后本地档案：{len(plan.resulting_local)} 项",
    ]
    if plan.existing_invalid_error:
        lines.extend([
            "",
            "警告：现有本地档案无法解析或合并。确认后不会尝试保留其中条目，"
            "而会以本次导入内容重建完整文件。",
            f"原因：{plan.existing_invalid_error}",
        ])
    for change in plan.changes:
        counts[change.action] = counts.get(change.action, 0) + 1
        profile = change.incoming
        lines.extend([
            "",
            f"[{GATEWAY_IMPORT_ACTION_LABELS.get(change.action, change.action)}] "
            f"{profile.platform} / {profile.version} / build {profile.build}",
            f"transform_id：{profile.transform_id}",
            f"original_sha256：{profile.original_sha256}",
            f"patched_sha256：{profile.patched_sha256}",
        ])
    summary = "；".join(
        f"{label} {counts.get(action, 0)}"
        for action, label in GATEWAY_IMPORT_ACTION_LABELS.items()
    )
    lines[1:1] = [f"差异统计：{summary}"]
    if not plan.changes:
        lines.append("")
        lines.append("档案内容一致，无需写入。")
    return "\n".join(lines)


def _format_design_patch_confirmation(
    plan: gateway_profiles.ProfileImportPlan,
    candidate: gateway_common.PatchCandidate,
) -> str:
    target = [
        "替换目标（仅使用平台安装发现的位置）：",
        f"version={candidate.version}, build={candidate.build}",
        f"App：{candidate.app}",
        f"可执行文件：{candidate.executable}",
        f"网关：{candidate.gateway}",
    ]
    warning = (
        "警告：唯一已知代码特征校验只用于确认可执行这项转换，"
        "不代表官方 main.js 的其他部分已被审计或适用于当前 Build。"
        "确认后会先登记本地档案，再备份并原子替换当前网关；取消不会写档案或修改客户端。"
    )
    return "\n".join(target) + "\n\n" + _format_gateway_import_plan(
        plan, "当前安装的原版 main.js"
    ) + "\n\n" + warning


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

    @Slot(result=str)
    def full_text(self) -> str:
        return "\n".join(text for text, _color in self._rows)

    @Slot(result=bool)
    def copy_to_clipboard(self) -> bool:
        text = self.full_text()
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False
        clipboard.setText(text)
        return True


class TaskModel(QAbstractListModel):
    TimeRole = Qt.ItemDataRole.UserRole + 1
    KindRole = Qt.ItemDataRole.UserRole + 2
    ProviderRole = Qt.ItemDataRole.UserRole + 3
    StatusRole = Qt.ItemDataRole.UserRole + 4
    SummaryRole = Qt.ItemDataRole.UserRole + 5
    RawStatusRole = Qt.ItemDataRole.UserRole + 6
    ParamsRole = Qt.ItemDataRole.UserRole + 7
    DetailRole = Qt.ItemDataRole.UserRole + 8
    _ROLE_NAMES = (
        b"time", b"kind", b"provider", b"status", b"summary", b"rawStatus", b"params", b"detail",
    )

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, ...]] = []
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

    def replace_tasks(self, rows: list[tuple[str, ...]]) -> None:
        normalized: list[tuple[str, ...]] = []
        for row in rows[:8]:
            values = tuple(row[:8])
            if len(values) == 7:
                values = values + (values[4],)
            if len(values) == 8:
                normalized.append(values)
        snapshot = tuple(normalized)
        if snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        self.beginResetModel()
        self._rows = normalized
        self.endResetModel()

    @Slot(int, result=bool)
    def copy_task_to_clipboard(self, row: int) -> bool:
        if not 0 <= row < len(self._rows):
            return False
        text = self._rows[row][7]
        if not text:
            return False
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False
        clipboard.setText(text)
        return True

    @Slot(int, result="QVariantMap")
    def taskAt(self, row: int) -> dict[str, str]:
        if not 0 <= row < len(self._rows):
            return {}
        keys = (
            "time", "kind", "provider", "status", "summary", "rawStatus", "params", "detail",
        )
        task = dict(zip(keys, self._rows[row], strict=True))
        task["index"] = row
        return task


class GatewayProfileListModel(QAbstractListModel):
    PlatformLabelRole = Qt.ItemDataRole.UserRole + 1
    VersionRole = Qt.ItemDataRole.UserRole + 2
    BuildRole = Qt.ItemDataRole.UserRole + 3
    TransformRole = Qt.ItemDataRole.UserRole + 4
    OriginalRole = Qt.ItemDataRole.UserRole + 5
    PatchedRole = Qt.ItemDataRole.UserRole + 6
    SourceLabelRole = Qt.ItemDataRole.UserRole + 7
    ManagementLabelRole = Qt.ItemDataRole.UserRole + 8
    RemovableRole = Qt.ItemDataRole.UserRole + 9
    _ROLE_NAMES = (
        b"platformLabel",
        b"version",
        b"build",
        b"transformId",
        b"originalSha256",
        b"patchedSha256",
        b"sourceLabel",
        b"managementLabel",
        b"removable",
    )

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._entries: list[dict[str, object]] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._entries)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.PlatformLabelRole + index: name
            for index, name in enumerate(self._ROLE_NAMES)
        }

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._entries):
            return None
        offset = role - self.PlatformLabelRole
        if 0 <= offset < len(self._ROLE_NAMES):
            name = self._ROLE_NAMES[offset].decode("ascii")
            return self._entries[index.row()].get(name)
        return None

    def entry_at(self, row: int) -> dict[str, object] | None:
        if not 0 <= row < len(self._entries):
            return None
        return dict(self._entries[row])

    def set_registry(self, registry: gateway_profiles.ProfileRegistry) -> None:
        effective = {profile.key: profile for profile in registry.profiles}
        local = {profile.key: profile for profile in registry.local_profiles}
        builtin_keys = {profile.key for profile in gateway_profiles.BUILTIN_PROFILES}
        entries: list[dict[str, object]] = []
        for key in sorted(set(effective) | set(local)):
            effective_profile = effective.get(key)
            local_profile = local.get(key)
            profile = (
                local_profile
                if local_profile is not None and registry.local_error
                else effective_profile or local_profile
            )
            if profile is None:
                continue
            if local_profile is not None and registry.local_error:
                source_label = "本地未生效"
            elif effective_profile is not None:
                source_label = DESIGN_PROFILE_SOURCE_LABELS.get(
                    effective_profile.source, effective_profile.source
                )
                if effective_profile.source == "builtin" and local_profile is not None:
                    source_label = "内置 · 本地副本"
            elif local_profile is not None:
                source_label = "本地未生效"
            else:
                source_label = "未知"
            if local_profile is None:
                management_label = ""
            elif effective_profile is not None and effective_profile.source == "local_override":
                management_label = "恢复内置"
            elif key in builtin_keys:
                management_label = "移除覆盖" if local_profile.override_builtin else "移除副本"
            else:
                management_label = "删除"
            entries.append({
                "platformLabel": DESIGN_PLATFORM_LABELS.get(
                    profile.platform, profile.platform
                ),
                "version": profile.version,
                "build": profile.build,
                "transformId": profile.transform_id,
                "originalSha256": profile.original_sha256,
                "patchedSha256": profile.patched_sha256,
                "sourceLabel": source_label,
                "managementLabel": management_label,
                "removable": local_profile is not None,
                "key": profile.key,
            })
        self.beginResetModel()
        self._entries = entries
        self.endResetModel()


class SettingsDraft(QObject):
    urlsTextChanged = Signal()
    outputDirChanged = Signal()
    autoStartChanged = Signal()
    multiShotLocalChanged = Signal()
    relightLocalChanged = Signal()
    storyboardLocalChanged = Signal()
    redrawLocalChanged = Signal()
    eraseLocalChanged = Signal()
    outpaintLocalChanged = Signal()
    enhanceLocalChanged = Signal()
    removeBackgroundLocalChanged = Signal()
    panoramaLocalChanged = Signal()
    layerLocalChanged = Signal()
    telaEnabledChanged = Signal()
    telaRootDirChanged = Signal()
    telaModeChanged = Signal()
    telaResidentRiskRequested = Signal(str, str)
    firstRunChanged = Signal()
    loadWarningChanged = Signal()
    checkingChanged = Signal()
    checkStateChanged = Signal()
    checkTextChanged = Signal()
    gatewayImportChanged = Signal()
    gatewayCatalogChanged = Signal()
    gatewayRemoveStateChanged = Signal()
    gatewayRemoveConfirmationRequested = Signal(str, str)
    configRebuildConfirmationRequested = Signal(str, str)
    finished = Signal(bool)
    messageRequested = Signal(str, str, str)

    def __init__(self, session: ConsoleSession, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._session = session
        self._urls_text = ""
        self._output_dir = ""
        self._auto_start = False
        self._multi_shot_local = True
        self._relight_local = True
        self._storyboard_local = True
        self._redraw_local = True
        self._erase_local = True
        self._outpaint_local = True
        self._enhance_local = True
        self._remove_background_local = True
        self._panorama_local = True
        self._layer_local = True
        self._tela_enabled = False
        self._tela_root_dir = ""
        self._tela_mode = "on_demand"
        self._pending_tela_mode: str | None = None
        self._settings: DesktopSettings | None = None
        self._first_run: bool | None = None
        self._load_warning = ""
        self._checking = False
        self._check_state = "idle"
        self._check_text = "尚未检查；检查不会提交生成任务。"
        self._check_queue: queue.Queue = queue.Queue()
        self._check_generation: int | None = None
        self._generation_counter = 0
        self._gateway_import_busy = False
        self._gateway_import_preview = ""
        self._gateway_import_replace_invalid = False
        self._gateway_profiles = GatewayProfileListModel(self)
        self._gateway_profile_summary = ""
        self._gateway_profile_error = ""
        self._gateway_profile_digest: str | None = None
        self._gateway_remove_busy = False
        self._pending_profile_removal: tuple[tuple[str, str, str], str] | None = None
        self._pending_rebuild_settings: DesktopSettings | None = None
        self._completion_after_message: tuple[DesktopSettings, bool] | None = None

    def load(
        self, settings: DesktopSettings, first_run: bool, load_warning: str = ""
    ) -> None:
        self.cancel_check()
        self._set_gateway_import_busy(False)
        self._clear_gateway_import_preview()
        self._set_gateway_remove_busy(False)
        self._clear_pending_profile_removal()
        self._pending_rebuild_settings = None
        self._completion_after_message = None
        self._settings = settings
        self._first_run = first_run
        self._set_load_warning(load_warning)
        self.urlsText = "\n".join(settings.comfyui_urls)
        self.outputDir = settings.output_dir
        self.autoStart = settings.auto_start
        self.multiShotLocal = settings.multi_shot_local
        self.relightLocal = settings.relight_local
        self.storyboardLocal = settings.storyboard_local
        self.redrawLocal = settings.redraw_local
        self.eraseLocal = settings.erase_local
        self.outpaintLocal = settings.outpaint_local
        self.enhanceLocal = settings.enhance_local
        self.removeBackgroundLocal = settings.remove_background_local
        self.panoramaLocal = settings.panorama_local
        self.layerLocal = settings.layer_local
        self.telaEnabled = settings.tela_enabled
        self.telaRootDir = settings.tela_root_dir
        self.telaMode = settings.tela_mode
        self._pending_tela_mode = None
        self._set_first_run(first_run)
        self._set_check_state("idle")
        self._set_check_text("尚未检查；检查不会提交生成任务。")
        self.refresh_gateway_profiles()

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

    def _get_multi_shot_local(self) -> bool:
        return self._multi_shot_local

    def _set_multi_shot_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._multi_shot_local:
            self._multi_shot_local = value
            self.multiShotLocalChanged.emit()

    def _get_relight_local(self) -> bool:
        return self._relight_local

    def _set_relight_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._relight_local:
            self._relight_local = value
            self.relightLocalChanged.emit()

    def _get_storyboard_local(self) -> bool:
        return self._storyboard_local

    def _set_storyboard_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._storyboard_local:
            self._storyboard_local = value
            self.storyboardLocalChanged.emit()

    def _get_redraw_local(self) -> bool:
        return self._redraw_local

    def _set_redraw_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._redraw_local:
            self._redraw_local = value
            self.redrawLocalChanged.emit()

    def _get_erase_local(self) -> bool:
        return self._erase_local

    def _set_erase_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._erase_local:
            self._erase_local = value
            self.eraseLocalChanged.emit()

    def _get_outpaint_local(self) -> bool:
        return self._outpaint_local

    def _set_outpaint_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._outpaint_local:
            self._outpaint_local = value
            self.outpaintLocalChanged.emit()

    def _get_enhance_local(self) -> bool:
        return self._enhance_local

    def _set_enhance_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._enhance_local:
            self._enhance_local = value
            self.enhanceLocalChanged.emit()

    def _get_remove_background_local(self) -> bool:
        return self._remove_background_local

    def _set_remove_background_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._remove_background_local:
            self._remove_background_local = value
            self.removeBackgroundLocalChanged.emit()

    def _get_panorama_local(self) -> bool:
        return self._panorama_local

    def _set_panorama_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._panorama_local:
            self._panorama_local = value
            self.panoramaLocalChanged.emit()

    def _get_layer_local(self) -> bool:
        return self._layer_local

    def _set_layer_local(self, value: bool) -> None:
        value = bool(value)
        if value != self._layer_local:
            self._layer_local = value
            self.layerLocalChanged.emit()

    def _get_tela_enabled(self) -> bool:
        return self._tela_enabled

    def _set_tela_enabled(self, value: bool) -> None:
        value = bool(value)
        if value != self._tela_enabled:
            self._tela_enabled = value
            self.telaEnabledChanged.emit()

    def _get_tela_root_dir(self) -> str:
        return self._tela_root_dir

    def _set_tela_root_dir(self, value: str) -> None:
        value = str(value)
        if value != self._tela_root_dir:
            self._tela_root_dir = value
            self.telaRootDirChanged.emit()

    def _get_tela_mode(self) -> str:
        return self._tela_mode

    def _set_tela_mode(self, value: str) -> None:
        value = str(value)
        if value not in {"on_demand", "resident"}:
            value = "on_demand"
        if value != self._tela_mode:
            self._tela_mode = value
            self.telaModeChanged.emit()

    @Slot(str)
    def request_tela_mode(self, mode: str) -> None:
        """切换启动模式；选择常驻时先弹出显存风险确认。"""
        if mode not in {"on_demand", "resident"} or mode == self._tela_mode:
            return
        if mode == "resident":
            self._pending_tela_mode = "resident"
            self.telaResidentRiskRequested.emit(
                RESIDENT_RISK_TITLE, RESIDENT_RISK_MESSAGE
            )
            return
        self._pending_tela_mode = None
        self.telaMode = "on_demand"

    @Slot()
    def confirm_tela_resident(self) -> None:
        pending = self._pending_tela_mode
        self._pending_tela_mode = None
        if pending == "resident":
            self.telaMode = "resident"

    @Slot()
    def cancel_tela_resident(self) -> None:
        self._pending_tela_mode = None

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
    multiShotLocal = Property(
        bool,
        _get_multi_shot_local,
        _set_multi_shot_local,
        notify=multiShotLocalChanged,
    )
    relightLocal = Property(
        bool,
        _get_relight_local,
        _set_relight_local,
        notify=relightLocalChanged,
    )
    storyboardLocal = Property(
        bool,
        _get_storyboard_local,
        _set_storyboard_local,
        notify=storyboardLocalChanged,
    )
    redrawLocal = Property(
        bool,
        _get_redraw_local,
        _set_redraw_local,
        notify=redrawLocalChanged,
    )
    eraseLocal = Property(
        bool,
        _get_erase_local,
        _set_erase_local,
        notify=eraseLocalChanged,
    )
    outpaintLocal = Property(
        bool,
        _get_outpaint_local,
        _set_outpaint_local,
        notify=outpaintLocalChanged,
    )
    enhanceLocal = Property(
        bool,
        _get_enhance_local,
        _set_enhance_local,
        notify=enhanceLocalChanged,
    )
    removeBackgroundLocal = Property(
        bool,
        _get_remove_background_local,
        _set_remove_background_local,
        notify=removeBackgroundLocalChanged,
    )
    panoramaLocal = Property(
        bool,
        _get_panorama_local,
        _set_panorama_local,
        notify=panoramaLocalChanged,
    )
    layerLocal = Property(
        bool,
        _get_layer_local,
        _set_layer_local,
        notify=layerLocalChanged,
    )
    telaEnabled = Property(
        bool,
        _get_tela_enabled,
        _set_tela_enabled,
        notify=telaEnabledChanged,
    )
    telaRootDir = Property(
        str,
        _get_tela_root_dir,
        _set_tela_root_dir,
        notify=telaRootDirChanged,
    )
    telaMode = Property(
        str,
        _get_tela_mode,
        _set_tela_mode,
        notify=telaModeChanged,
    )
    resourceDir = Property(str, lambda self: str(RUNTIME.paths.resource_dir), constant=True)
    dataDir = Property(str, lambda self: str(RUNTIME.paths.data_dir), constant=True)
    configPath = Property(str, lambda self: str(USER_CONFIG_PATH), constant=True)
    firstRun = Property(bool, _get_first_run, notify=firstRunChanged)
    loadWarning = Property(str, _get_load_warning, notify=loadWarningChanged)
    checking = Property(bool, _get_checking, notify=checkingChanged)
    checkState = Property(str, _get_check_state, notify=checkStateChanged)
    checkText = Property(str, _get_check_text, notify=checkTextChanged)
    gatewayImportBusy = Property(
        bool, lambda self: self._gateway_import_busy, notify=gatewayImportChanged
    )
    gatewayImportPending = Property(
        bool,
        lambda self: bool(self._gateway_import_preview),
        notify=gatewayImportChanged,
    )
    gatewayImportPreviewText = Property(
        str, lambda self: self._gateway_import_preview, notify=gatewayImportChanged
    )
    gatewayImportReplaceInvalid = Property(
        bool,
        lambda self: self._gateway_import_replace_invalid,
        notify=gatewayImportChanged,
    )
    gatewayReplacePending = Property(
        bool,
        lambda self: (
            bool(self._gateway_import_preview)
            and getattr(self._session, "gateway_import_mode", "file") == "replace"
            and getattr(self._session, "design_patch_candidate", None) is not None
        ),
        notify=gatewayImportChanged,
    )
    gatewayBusyAction = Property(
        str,
        lambda self: str(getattr(self._session, "busy_action", "") or ""),
        notify=gatewayImportChanged,
    )
    gatewayProfiles = Property(
        QObject, lambda self: self._gateway_profiles, constant=True
    )
    gatewayProfileSummary = Property(
        str,
        lambda self: self._gateway_profile_summary,
        notify=gatewayCatalogChanged,
    )
    gatewayProfileError = Property(
        str,
        lambda self: self._gateway_profile_error,
        notify=gatewayCatalogChanged,
    )
    gatewayRemoveBusy = Property(
        bool,
        lambda self: self._gateway_remove_busy,
        notify=gatewayRemoveStateChanged,
    )
    gatewayRemovePending = Property(
        bool,
        lambda self: self._pending_profile_removal is not None,
        notify=gatewayRemoveStateChanged,
    )

    @Slot()
    def refresh_gateway_profiles(self) -> None:
        registry = self._session.gateway_profile_registry()
        if self.gatewayReplacePending and not self._gateway_import_busy:
            plan = getattr(self._session, "gateway_import_plan", None)
            if plan is None or plan.existing_digest != registry.local_digest:
                self._session.cancel_gateway_import()
                self._clear_gateway_import_preview()
        self._gateway_profile_digest = registry.local_digest
        self._gateway_profile_error = registry.local_error or ""
        self._gateway_profile_summary = (
            f"内置 {len(gateway_profiles.BUILTIN_PROFILES)} · "
            f"本地 {len(registry.local_profiles)} · 生效 {len(registry.profiles)}"
        )
        self._gateway_profiles.set_registry(registry)
        self.gatewayCatalogChanged.emit()

    def _set_gateway_remove_busy(self, value: bool) -> None:
        value = bool(value)
        if value != self._gateway_remove_busy:
            self._gateway_remove_busy = value
            self.gatewayRemoveStateChanged.emit()

    def _clear_pending_profile_removal(self) -> None:
        if self._pending_profile_removal is None:
            return
        self._pending_profile_removal = None
        self.gatewayRemoveStateChanged.emit()

    @Slot(int)
    def request_gateway_profile_remove(self, row: int) -> None:
        if (
            self._settings is None
            or self._gateway_import_busy
            or self._gateway_remove_busy
            or self._gateway_import_preview
        ):
            return
        entry = self._gateway_profiles.entry_at(row)
        if entry is None or not entry.get("removable"):
            return
        key = entry["key"]
        if not isinstance(key, tuple) or self._gateway_profile_digest is None:
            return
        self._pending_profile_removal = (key, self._gateway_profile_digest)
        self.gatewayRemoveStateChanged.emit()
        action = str(entry.get("managementLabel") or "删除本地条目")
        message = (
            f"{entry.get('platformLabel')} / {entry.get('version')} / "
            f"Build {entry.get('build')}\n"
            f"转换器：{entry.get('transformId')}\n"
            f"原始 SHA-256：{entry.get('originalSha256')}\n"
            f"补丁 SHA-256：{entry.get('patchedSha256')}\n\n"
            "此操作只修改本地档案文件，不会修改 Design 安装、现有备份或已补丁文件。"
        )
        if action == "恢复内置":
            message += "\n移除覆盖后，将重新使用同自然键的内置档案。"
        if self._gateway_profile_error:
            message += "\n删除后会重新校验整张本地档案；若仍有冲突，本次不会写入。"
        self.gatewayRemoveConfirmationRequested.emit(f"{action}？", message)

    @Slot()
    def cancel_gateway_profile_remove(self) -> None:
        if not self._gateway_remove_busy:
            self._clear_pending_profile_removal()

    @Slot()
    def confirm_gateway_profile_remove(self) -> None:
        if (
            self._settings is None
            or self._gateway_remove_busy
            or self._gateway_import_busy
            or self._pending_profile_removal is None
        ):
            return
        key, digest = self._pending_profile_removal
        if self._session.remove_gateway_profile(key, digest):
            self._pending_profile_removal = None
            self._set_gateway_remove_busy(True)
            self.gatewayRemoveStateChanged.emit()
        else:
            self._clear_pending_profile_removal()
            self.refresh_import_state()

    def gateway_profile_removed(self, ok: bool, messages: list[str]) -> None:
        self._set_gateway_remove_busy(False)
        self._clear_pending_profile_removal()
        self.refresh_gateway_profiles()
        message = "\n".join(str(item) for item in messages) or (
            "本地档案条目已移除。" if ok else "本地档案条目未移除。"
        )
        self.messageRequested.emit(
            "本地档案条目已移除" if ok else "无法移除本地档案条目",
            message,
            "info" if ok else "error",
        )

    def _set_gateway_import_busy(self, value: bool) -> None:
        value = bool(value)
        if value != self._gateway_import_busy:
            self._gateway_import_busy = value
            self.gatewayImportChanged.emit()

    def _clear_gateway_import_preview(self) -> None:
        changed = bool(self._gateway_import_preview) or self._gateway_import_replace_invalid
        self._gateway_import_preview = ""
        self._gateway_import_replace_invalid = False
        if changed:
            self.gatewayImportChanged.emit()

    def refresh_import_state(self) -> None:
        action = getattr(self._session, "busy_action", None)
        busy = action in {
            "preview_gateway_import",
            "commit_gateway_import",
            "prepare_design_patch",
            "export_design_patch",
            "replace_design_patch",
        }
        self._set_gateway_import_busy(busy)
        remove_busy = action == "remove_gateway_profile"
        self._set_gateway_remove_busy(remove_busy)
        if self.gatewayReplacePending and not busy:
            status = getattr(self._session, "design_gateway_status", None)
            if isinstance(status, dict) and status.get("file_state") == "checking":
                self._session.cancel_gateway_import()
                self._clear_gateway_import_preview()

    def gateway_import_previewed(
        self,
        ok: bool,
        plan: gateway_profiles.ProfileImportPlan | None,
        messages: list[str],
    ) -> None:
        self._set_gateway_import_busy(False)
        self._clear_gateway_import_preview()
        if not ok or plan is None:
            message = "\n".join(str(item) for item in messages) or "无法生成导入预览。"
            self.messageRequested.emit(
                "无法预览网关档案或准备替换", message, "error"
            )
            return
        source = str(getattr(self._session, "gateway_import_source", ""))
        if getattr(self._session, "gateway_import_mode", "file") == "replace":
            candidate = getattr(self._session, "design_patch_candidate", None)
            if not isinstance(candidate, gateway_common.PatchCandidate):
                self.messageRequested.emit(
                    "无法准备替换", "补丁候选信息无效，请重新准备。", "error"
                )
                return
            self._gateway_import_preview = _format_design_patch_confirmation(
                plan, candidate
            )
        else:
            self._gateway_import_preview = _format_gateway_import_plan(plan, source)
        self._gateway_import_replace_invalid = plan.replace_invalid
        self.gatewayImportChanged.emit()

    def gateway_import_committed(self, ok: bool, messages: list[str]) -> None:
        self._set_gateway_import_busy(False)
        self._clear_gateway_import_preview()
        self.refresh_gateway_profiles()
        message = "\n".join(str(item) for item in messages) or (
            "档案已写入。" if ok else "档案未写入。"
        )
        self.messageRequested.emit(
            "网关档案导入完成" if ok else "网关档案导入失败",
            message,
            "info" if ok else "error",
        )

    @Slot(result=str)
    def default_design_patch_url(self) -> str:
        status = getattr(self._session, "design_gateway_status", None)
        build = status.get("build") if isinstance(status, dict) else None
        filename = gateway_common.suggested_patch_filename(build)
        return QUrl.fromLocalFile(str(RUNTIME.paths.data_dir / filename)).toString()

    @Slot()
    def prepare_design_patch_replace(self) -> None:
        if (
            self._settings is None
            or self._gateway_import_busy
            or self._gateway_remove_busy
            or self._pending_profile_removal is not None
        ):
            return
        if self._session.prepare_design_patch_replace():
            self._clear_pending_profile_removal()
            self._clear_gateway_import_preview()
            self._set_gateway_import_busy(True)

    @Slot(QUrl)
    @Slot(str)
    def export_design_patch(self, selected: QUrl | str) -> None:
        if (
            self._settings is None
            or self._gateway_import_busy
            or self._gateway_remove_busy
            or self._pending_profile_removal is not None
        ):
            return
        path = selected.toLocalFile() if isinstance(selected, QUrl) else str(selected)
        if not path:
            return
        if self._session.export_design_patch(path):
            self._clear_gateway_import_preview()
            self._set_gateway_import_busy(True)

    def design_patch_exported(
        self, ok: bool, messages: list[str], output_path: str = ""
    ) -> None:
        self._set_gateway_import_busy(False)
        message = "\n".join(str(item) for item in messages) or (
            f"补丁文件已保存：{output_path}" if ok else "补丁文件未生成。"
        )
        self.messageRequested.emit(
            "补丁文件已生成" if ok else "无法生成补丁文件",
            message,
            "info" if ok else "error",
        )

    def design_patch_replaced(
        self, ok: bool, messages: list[str], profile_changed: bool = False
    ) -> None:
        self._set_gateway_import_busy(False)
        self._clear_gateway_import_preview()
        self.refresh_gateway_profiles()
        message = "\n".join(str(item) for item in messages) or (
            "当前安装已替换。" if ok else "当前安装未替换。"
        )
        self.messageRequested.emit(
            "Design 网关已替换" if ok else "Design 网关替换未完成",
            message,
            "info" if ok else "error",
        )

    @Slot(QUrl)
    @Slot(str)
    def preview_gateway_import(self, selected: QUrl | str) -> None:
        if (
            self._settings is None
            or self._gateway_import_busy
            or self._gateway_remove_busy
            or self._pending_profile_removal is not None
        ):
            return
        if isinstance(selected, QUrl):
            path = selected.toLocalFile()
        else:
            path = str(selected)
        if not path:
            return
        if self._session.preview_gateway_import(path):
            self._clear_pending_profile_removal()
            self._clear_gateway_import_preview()
            self._set_gateway_import_busy(True)

    @Slot()
    def confirm_gateway_import(self) -> None:
        if (
            self._settings is None
            or self._gateway_import_busy
            or self._gateway_remove_busy
            or self._pending_profile_removal is not None
            or not self._gateway_import_preview
        ):
            return
        if self.gatewayReplacePending:
            started = self._session.replace_design_patch()
        else:
            started = self._session.commit_gateway_import()
        if started:
            self._set_gateway_import_busy(True)

    @Slot()
    def cancel_gateway_import(self) -> None:
        if self._gateway_import_busy:
            return
        cancel = getattr(self._session, "cancel_gateway_import", None)
        if callable(cancel):
            cancel()
        self._clear_gateway_import_preview()

    def _discard_gateway_changes_for_close(self) -> bool:
        if self._gateway_import_busy or self._gateway_remove_busy:
            return False
        cancel = getattr(self._session, "cancel_gateway_import", None)
        if callable(cancel) and cancel() is False:
            return False
        self._clear_gateway_import_preview()
        self._clear_pending_profile_removal()
        return True

    @Slot()
    def check(self) -> None:
        if self._settings is None or self._checking:
            return
        try:
            urls = validate_http_urls(self._urls_text.splitlines(), "ComfyUI")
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

    def _persist_settings(
        self, settings: DesktopSettings, *, allow_full_rebuild: bool
    ) -> None:
        try:
            backup = save_desktop_settings(
                USER_CONFIG_PATH, settings, allow_full_rebuild=allow_full_rebuild
            )
        except ConfigRebuildConfirmationRequired as exc:
            self._pending_rebuild_settings = settings
            self.configRebuildConfirmationRequested.emit(
                "确认重建无效配置",
                "现有用户配置无法解析，其中的云端、工作流绑定及其他高级设置将全部丢失。"
                "继续保存将先备份原文件，再重建为仅包含本次桌面设置的覆盖层。\n\n"
                f"解析原因：{exc.reason}",
            )
            return
        except DesktopError as exc:
            self.messageRequested.emit("无法保存设置", str(exc), "error")
            return
        first_run = bool(self._first_run)
        self._pending_rebuild_settings = None
        self._settings = None
        self._first_run = None
        self._set_load_warning("")
        self.cancel_check()
        self.cancel_gateway_import()
        if backup is not None:
            self._completion_after_message = (settings, first_run)
            self.messageRequested.emit(
                "设置已保存，原配置已备份",
                f"实际备份路径：\n{backup}\n\n确认后设置窗口将关闭。",
                "warning",
            )
            return
        self._session.settings_finished(settings, first_run)
        self.finished.emit(True)

    @Slot()
    def save(self) -> None:
        if self._settings is None:
            return
        if self._gateway_import_busy or self._gateway_remove_busy:
            return
        if self._pending_profile_removal is not None:
            self.messageRequested.emit(
                "请先确认档案移除",
                "请先确认或取消当前本地档案条目移除，再保存运行设置。",
                "warning",
            )
            return
        if self._gateway_import_preview:
            self.messageRequested.emit(
                "请先完成档案导入",
                "请先确认写入或取消当前网关档案预览，再保存运行设置。",
                "warning",
            )
            return
        try:
            settings = DesktopSettings(
                validate_http_urls(self._urls_text.splitlines(), "ComfyUI"),
                self._output_dir.strip(),
                self._auto_start,
                self._multi_shot_local,
                self._relight_local,
                self._storyboard_local,
                self._redraw_local,
                self._erase_local,
                self._outpaint_local,
                self._enhance_local,
                self._remove_background_local,
                self._panorama_local,
                self._layer_local,
                self._tela_enabled,
                self._tela_root_dir.strip(),
                self._tela_mode,
            )
        except DesktopError as exc:
            self.messageRequested.emit("无法保存设置", str(exc), "error")
            return
        self._persist_settings(settings, allow_full_rebuild=False)

    @Slot()
    def confirm_config_rebuild(self) -> None:
        settings = self._pending_rebuild_settings
        if settings is None:
            return
        self._pending_rebuild_settings = None
        self._persist_settings(settings, allow_full_rebuild=True)

    @Slot()
    def cancel_config_rebuild(self) -> None:
        self._pending_rebuild_settings = None

    @Slot()
    def settings_message_closed(self) -> None:
        completion = self._completion_after_message
        if completion is None:
            return
        self._completion_after_message = None
        settings, first_run = completion
        self._session.settings_finished(settings, first_run)
        self.finished.emit(True)

    @Slot()
    def cancel(self) -> None:
        self._pending_rebuild_settings = None
        if self._completion_after_message is not None:
            self.settings_message_closed()
            return
        if self._settings is None:
            return
        if not self._discard_gateway_changes_for_close():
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
    telaStartRiskRequested = Signal(str, str)

    def __init__(
        self, single_instance: SingleInstance | None = None, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.session = ConsoleSession(single_instance, listener=self)
        self._runtime_log_model = LogModel(self)
        self._proxy_log_model = LogModel(self)
        self._task_model = TaskModel(self)
        self._settings_draft = SettingsDraft(self.session, self)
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
        self._pending_tela_service_action: str | None = None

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
        self._settings_draft.refresh_import_state()
        self.stateChanged.emit()

    def gateway_import_previewed(
        self, ok: bool, plan: object, messages: list[str]
    ) -> None:
        self._settings_draft.gateway_import_previewed(ok, plan, messages)

    def gateway_import_committed(self, ok: bool, messages: list[str]) -> None:
        self._settings_draft.gateway_import_committed(ok, messages)

    def design_patch_exported(
        self, ok: bool, messages: list[str], output_path: str = ""
    ) -> None:
        self._settings_draft.design_patch_exported(ok, messages, output_path)

    def design_patch_replaced(
        self, ok: bool, messages: list[str], profile_changed: bool = False
    ) -> None:
        self._settings_draft.design_patch_replaced(ok, messages, profile_changed)

    def gateway_profile_removed(self, ok: bool, messages: list[str]) -> None:
        self._settings_draft.gateway_profile_removed(ok, messages)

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
        self._settings_draft.load(settings, first_run, load_warning)
        self.settingsRequested.emit()

    @Slot()
    def startProxy(self) -> None:
        self.session.start_proxy()

    @Slot()
    def stopProxy(self) -> None:
        self.session.stop_proxy()

    def _get_tela_service_snapshot(self) -> dict | None:
        health = self.session.health_state.health
        if not isinstance(health, dict):
            return None
        tela = health.get("tela")
        if not isinstance(tela, dict):
            return None
        service = tela.get("service")
        return service if isinstance(service, dict) else None

    def _get_tela_service_state(self) -> str:
        snapshot = self._get_tela_service_snapshot()
        if snapshot is None:
            return "unknown"
        return str(snapshot.get("state") or "unknown")

    def _get_tela_service_mode(self) -> str:
        snapshot = self._get_tela_service_snapshot()
        if snapshot is not None and snapshot.get("mode"):
            return str(snapshot["mode"])
        settings = self.session.settings
        if settings is not None:
            return settings.tela_mode
        return "on_demand"

    def _get_tela_service_status_text(self) -> str:
        labels = {
            "unconfigured": "未配置",
            "stopped": "未启动",
            "starting": "启动中",
            "ready": "就绪",
            "conflict": "已让出（Tela-H3-Studio 运行中）",
            "error": "异常",
            "unknown": "未知",
        }
        snapshot = self._get_tela_service_snapshot()
        if snapshot is None:
            return "代理未运行或尚未返回 tela 服务状态"
        state = str(snapshot.get("state") or "unknown")
        mode_label = "常驻服务" if snapshot.get("mode") == "resident" else "按需启动"
        endpoint = snapshot.get("endpoint") or "http://127.0.0.1:8765"
        return f"{labels.get(state, state)} · {mode_label} · {endpoint}"

    def _get_tela_service_detail(self) -> str:
        snapshot = self._get_tela_service_snapshot()
        if snapshot is None:
            return ""
        parts: list[str] = []
        root_dir = snapshot.get("root_dir")
        if root_dir:
            parts.append(f"根目录 {root_dir}")
        else:
            setting = snapshot.get("root_setting")
            if setting:
                parts.append(f"根目录配置 {setting}")
        if snapshot.get("pid"):
            parts.append(f"PID {snapshot['pid']}")
        if snapshot.get("studio_active"):
            parts.append("Tela-H3-Studio 正在运行，代理已让出")
        last_error = snapshot.get("last_error")
        if last_error:
            parts.append(f"最近错误：{last_error}")
        log_path = snapshot.get("log_path")
        if log_path:
            parts.append(f"日志 {log_path}")
        return " · ".join(parts)

    def _get_proxy_online(self) -> bool:
        return self.session.health_state.online is True

    def _get_tela_service_busy(self) -> bool:
        return self.session.busy_action == "tela_service"

    def _run_tela_service_action(self, action: str) -> None:
        handlers = {
            "start": self.session.tela_service_start,
            "stop": self.session.tela_service_stop,
            "restart": self.session.tela_service_restart,
            "check": self.session.tela_service_check,
        }
        handler = handlers.get(action)
        if handler is not None:
            handler()
        self.stateChanged.emit()

    def _request_tela_service_action(self, action: str) -> None:
        if action in {"start", "restart"} and self._get_tela_service_mode() == "resident":
            self._pending_tela_service_action = action
            self.telaStartRiskRequested.emit(
                RESIDENT_RISK_TITLE, RESIDENT_RISK_MESSAGE
            )
            return
        self._run_tela_service_action(action)

    @Slot()
    def telaServiceStart(self) -> None:
        self._request_tela_service_action("start")

    @Slot()
    def telaServiceStop(self) -> None:
        self._run_tela_service_action("stop")

    @Slot()
    def telaServiceRestart(self) -> None:
        self._request_tela_service_action("restart")

    @Slot()
    def telaServiceCheck(self) -> None:
        self._run_tela_service_action("check")

    @Slot()
    def confirmTelaStartRisk(self) -> None:
        action = self._pending_tela_service_action
        self._pending_tela_service_action = None
        if action is not None:
            self._run_tela_service_action(action)

    @Slot()
    def cancelTelaStartRisk(self) -> None:
        self._pending_tela_service_action = None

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
    def recheckDesignGateway(self) -> None:
        self.session.recheck_design_gateway()

    @Slot()
    def openDesignBackups(self) -> None:
        self.session.open_design_backups()

    @Slot()
    def showDesignGatewayDetails(self) -> None:
        status = self._design_gateway_status()
        if not status:
            self.messageRequested.emit(
                "Design 网关检测详情", "尚未收到检测结果，请点击“重新检测”。", "info"
            )
            return
        errors = status.get("errors", [])
        error_lines = "\n".join(str(error) for error in errors) if isinstance(errors, list) else str(errors)
        lines = [
            f"平台：{status.get('platform') or '未知'}",
            f"版本：{status.get('version') or '未知'}",
            f"Build：{status.get('build') or '未知'}",
            f"文件状态：{status.get('file_state') or '未知'}",
            f"档案来源：{status.get('profile_source') or '无匹配'}",
            f"转换 ID：{status.get('transform_id') or '无'}",
            f"备份状态：{status.get('backup_state') or '未知'}",
            "",
            "错误与提示：" if error_lines else "错误与提示：无",
        ]
        if error_lines:
            lines.append(error_lines)
        if self.session.design_restore_warning:
            lines.extend(["", self.session.design_restore_warning])
        if self.session.design_process_error:
            lines.extend(["", f"进程探测：{self.session.design_process_error}"])
        if self.session.design_record_error:
            lines.extend(["", f"启动记录：{self.session.design_record_error}"])
        self.messageRequested.emit(
            "Design 网关检测详情",
            "\n".join(lines),
            "warning" if error_lines or self.session.design_restore_warning else "info",
        )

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
            and design_gateway_allows_launch(self.session.design_gateway_status)
        )

    def _get_can_restore_design(self) -> bool:
        return self._can_manage() and design_gateway_allows_restore(
            self.session.design_gateway_status
        )

    def _design_gateway_status(self) -> dict:
        status = self.session.design_gateway_status
        return status if isinstance(status, dict) else {}

    def _get_design_gateway_file_text(self) -> str:
        status = self._design_gateway_status()
        state = str(status.get("file_state") or "")
        state_text = DESIGN_FILE_STATE_LABELS.get(state, state or "等待首次检测")
        return (
            f"版本 {status.get('version') or '—'} · "
            f"Build {status.get('build') or '—'} · {state_text}"
        )

    def _get_design_gateway_profile_text(self) -> str:
        status = self._design_gateway_status()
        source = str(status.get("profile_source") or "")
        source_text = DESIGN_PROFILE_SOURCE_LABELS.get(source, source or "无匹配")
        transform = status.get("transform_id") or "—"
        backup = str(status.get("backup_state") or "unknown")
        backup_text = DESIGN_BACKUP_STATE_LABELS.get(backup, backup)
        text = f"档案 {source_text} · 转换 {transform} · 备份 {backup_text}"
        if self.session.design_restore_warning:
            text += " · 旧版自动恢复已阻断"
        return text

    def _get_can_recheck_design(self) -> bool:
        return self._can_manage() and self._design_gateway_status().get("file_state") != "checking"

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
    designGatewayFileText = Property(
        str, _get_design_gateway_file_text, notify=stateChanged
    )
    designGatewayProfileText = Property(
        str, _get_design_gateway_profile_text, notify=stateChanged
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
    canRestoreDesign = Property(bool, _get_can_restore_design, notify=stateChanged)
    canRecheckDesign = Property(bool, _get_can_recheck_design, notify=stateChanged)
    telaServiceState = Property(
        str, _get_tela_service_state, notify=stateChanged
    )
    telaServiceMode = Property(str, _get_tela_service_mode, notify=stateChanged)
    telaServiceStatusText = Property(
        str, _get_tela_service_status_text, notify=stateChanged
    )
    telaServiceDetail = Property(
        str, _get_tela_service_detail, notify=stateChanged
    )
    telaServiceBusy = Property(bool, _get_tela_service_busy, notify=stateChanged)
    proxyOnline = Property(bool, _get_proxy_online, notify=stateChanged)
    canShowDesignGatewayDetails = Property(
        bool, lambda self: bool(self._design_gateway_status()), notify=stateChanged
    )
    canOpenSettings = Property(bool, _can_manage, notify=stateChanged)
    canExportDiagnostics = Property(bool, _can_manage, notify=stateChanged)
    canClearArtifacts = Property(bool, _get_can_clear_artifacts, notify=stateChanged)
    canOpenGenerated = Property(bool, _can_manage, notify=stateChanged)
    canOpenDesignBackups = Property(bool, _can_manage, notify=stateChanged)


__all__ = [
    "CLIENT_LOG_MAX_BYTES", "EVENT_BATCH_SIZE", "LOG_TEXT_MAX_LINES", "DesktopController",
    "LogModel", "SettingsDraft", "TaskModel",
]

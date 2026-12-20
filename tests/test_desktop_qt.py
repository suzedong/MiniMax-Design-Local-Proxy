from __future__ import annotations

import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_BACKEND", "software")

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PySide6.QtCore import (
    Q_ARG,
    QMetaObject,
    QObject,
    QPoint,
    QPointF,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

import desktop_controller
import desktop_runtime
import gateway_common
import gateway_profiles
from desktop_controller import DesktopController, LogModel, SettingsDraft, TaskModel
from desktop_services import default_desktop_settings, load_desktop_settings


def make_local_profile() -> gateway_profiles.GatewayProfile:
    return gateway_profiles.GatewayProfile(
        platform="darwin",
        version="9.9.9",
        build="9.9.9.1",
        transform_id="cloud_gateway_env_v1",
        original_sha256="a" * 64,
        patched_sha256="b" * 64,
    )


def make_import_plan(
    *,
    invalid: bool = False,
    profile: gateway_profiles.GatewayProfile | None = None,
) -> gateway_profiles.ProfileImportPlan:
    profile = profile or make_local_profile()
    return gateway_profiles.ProfileImportPlan(
        path=Path("gateway-profiles.user.json"),
        changes=(gateway_profiles.ProfileImportChange("add", profile),),
        resulting_local=(profile,),
        existing_digest=None,
        existing_invalid_error="bad json" if invalid else None,
        replace_invalid=invalid,
    )


def make_patch_candidate() -> gateway_common.PatchCandidate:
    app = Path("/Applications/MiniMax Design.app")
    return gateway_common.PatchCandidate(
        platform="darwin",
        version="4.0.19",
        build="4.0.19.176",
        app=app,
        executable=app / "Contents/MacOS/MiniMax Design",
        gateway=app / "Contents/Resources/main.js",
        original_sha256="a" * 64,
        patched_sha256="b" * 64,
    )


class QtTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QGuiApplication.instance() or QGuiApplication([])


class LogModelTests(QtTestCase):
    def test_roles_colors_and_batch_limit(self) -> None:
        model = LogModel()
        self.assertEqual(
            model.roleNames(),
            {model.TextRole: b"text", model.ColorRole: b"color"},
        )
        model.append_text("\n".join(f"line-{index}" for index in range(1999)))
        model.append_text("普通\nERROR failed\n警告\n成功\nlast\nextra")
        self.assertEqual(model.rowCount(), 2000)
        self.assertEqual(model.index(0, 0).data(model.TextRole), "line-5")
        self.assertEqual(model.index(1999, 0).data(model.TextRole), "extra")
        error_index = next(
            index
            for index in range(model.rowCount())
            if model.index(index, 0).data(model.TextRole) == "ERROR failed"
        )
        self.assertEqual(
            model.index(error_index, 0).data(model.ColorRole),
            desktop_controller.DANGER,
        )

        model.append_text("\n".join(f"burst-{index}" for index in range(2100)))
        self.assertEqual(model.rowCount(), 2000)
        self.assertEqual(model.index(0, 0).data(model.TextRole), "burst-100")
        self.assertEqual(model.index(1999, 0).data(model.TextRole), "burst-2099")
        model.clear()
        self.assertEqual(model.rowCount(), 0)
        model.clear()
        self.assertEqual(model.rowCount(), 0)

    def test_informational_error_phrases_are_not_danger(self) -> None:
        stderr_path = (
            "[07:31:51] 标准错误：C:\\Users\\SZD\\AppData\\Local\\"
            "MiniMaxDesignLocalProxy\\logs\\minimax_h3_proxy.stderr.log"
        )
        diagnostic = (
            "[07:33:28] 诊断已导出（不含任务错误详情，日志已脱敏）："
            "C:\\logs\\diagnostic-20261203-073328.json"
        )
        self.assertEqual(desktop_controller._log_color(stderr_path), desktop_controller.CODE)
        self.assertEqual(desktop_controller._log_color(diagnostic), desktop_controller.SUCCESS)
        self.assertEqual(
            desktop_controller._log_color("[07:33:28] 诊断导出失败：权限不足"),
            desktop_controller.DANGER,
        )
        self.assertEqual(
            desktop_controller._log_color("[07:31:51] 标准错误：代理启动失败"),
            desktop_controller.DANGER,
        )


class TaskModelTests(QtTestCase):
    def test_roles_limit_and_snapshot_deduplication(self) -> None:
        model = TaskModel()
        rows = [
            (f"time-{index}", "video", "h3", "运行中", "", "running", "16:9 · 5s")
            for index in range(10)
        ]
        resets: list[None] = []
        model.modelReset.connect(lambda: resets.append(None))
        model.replace_tasks(rows)
        self.assertEqual(model.rowCount(), 8)
        self.assertEqual(model.index(0, 0).data(model.TimeRole), "time-0")
        self.assertEqual(model.index(0, 0).data(model.KindRole), "video")
        self.assertEqual(model.index(0, 0).data(model.ProviderRole), "h3")
        self.assertEqual(model.index(0, 0).data(model.StatusRole), "运行中")
        self.assertEqual(model.index(0, 0).data(model.SummaryRole), "")
        self.assertEqual(model.index(0, 0).data(model.RawStatusRole), "running")
        self.assertEqual(model.index(0, 0).data(model.ParamsRole), "16:9 · 5s")
        self.assertEqual(len(resets), 1)

        model.replace_tasks(rows)
        self.assertEqual(len(resets), 1)
        changed = list(rows)
        changed[0] = ("time-0", "video", "h3", "运行中", "新的提示词", "running", "16:9 · 5s")
        model.replace_tasks(changed)
        self.assertEqual(len(resets), 2)
        self.assertEqual(model.index(0, 0).data(model.SummaryRole), "新的提示词")
        self.assertEqual(model.index(0, 0).data(Qt.ItemDataRole.DisplayRole), "运行中")

    def test_detail_copy_supports_legacy_rows(self) -> None:
        model = TaskModel()
        long_error = "第一行\n第二行 " + "x" * 200
        model.replace_tasks([
            ("time-0", "video", "h3", "失败", "截断摘要", "failed", "16:9", long_error),
            ("time-1", "image", "minimax", "成功", "旧摘要", "success", "1:1"),
            ("time-2", "audio", "minimax", "成功", "", "success", ""),
        ])
        self.assertEqual(model.index(0, 0).data(model.DetailRole), long_error)
        self.assertEqual(model.index(1, 0).data(model.DetailRole), "旧摘要")
        self.assertEqual(model.index(2, 0).data(model.DetailRole), "")
        detail = model.taskAt(0)
        self.assertEqual(detail["detail"], long_error)
        self.assertEqual(detail["index"], 0)
        self.assertEqual(model.taskAt(9), {})
        self.assertFalse(model.copy_task_to_clipboard(2))
        self.assertFalse(model.copy_task_to_clipboard(9))
        self.app.clipboard().setText("task-clipboard-sentinel")
        self.assertTrue(model.copy_task_to_clipboard(0))
        self.assertEqual(self.app.clipboard().text(), long_error)


class SettingsDraftTests(QtTestCase):
    def setUp(self) -> None:
        self.session = SimpleNamespace(
            settings_finished=Mock(),
            busy_action=None,
            gateway_import_mode="file",
            design_patch_candidate=None,
            gateway_profile_registry=Mock(
                return_value=gateway_profiles.ProfileRegistry(
                    profiles=gateway_profiles.BUILTIN_PROFILES
                )
            ),
        )
        self.draft = SettingsDraft(self.session)

    def test_load_save_and_property_notifications(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-qml-settings-") as directory:
            root = Path(directory)
            settings = replace(
                default_desktop_settings(False),
                output_dir=str(root / "generated"),
                tela_enabled=False,
                tela_root_dir="",
                tela_mode="on_demand",
            )
            notifications: list[None] = []
            multi_notifications: list[None] = []
            relight_notifications: list[None] = []
            storyboard_notifications: list[None] = []
            redraw_notifications: list[None] = []
            erase_notifications: list[None] = []
            outpaint_notifications: list[None] = []
            enhance_notifications: list[None] = []
            remove_background_notifications: list[None] = []
            panorama_notifications: list[None] = []
            layer_notifications: list[None] = []
            tela_notifications: list[None] = []
            tela_root_notifications: list[None] = []
            tela_mode_notifications: list[None] = []
            self.draft.urlsTextChanged.connect(lambda: notifications.append(None))
            self.draft.multiShotLocalChanged.connect(
                lambda: multi_notifications.append(None)
            )
            self.draft.relightLocalChanged.connect(
                lambda: relight_notifications.append(None)
            )
            self.draft.storyboardLocalChanged.connect(
                lambda: storyboard_notifications.append(None)
            )
            self.draft.redrawLocalChanged.connect(
                lambda: redraw_notifications.append(None)
            )
            self.draft.eraseLocalChanged.connect(
                lambda: erase_notifications.append(None)
            )
            self.draft.outpaintLocalChanged.connect(
                lambda: outpaint_notifications.append(None)
            )
            self.draft.enhanceLocalChanged.connect(
                lambda: enhance_notifications.append(None)
            )
            self.draft.removeBackgroundLocalChanged.connect(
                lambda: remove_background_notifications.append(None)
            )
            self.draft.panoramaLocalChanged.connect(
                lambda: panorama_notifications.append(None)
            )
            self.draft.layerLocalChanged.connect(
                lambda: layer_notifications.append(None)
            )
            self.draft.telaEnabledChanged.connect(
                lambda: tela_notifications.append(None)
            )
            self.draft.telaRootDirChanged.connect(
                lambda: tela_root_notifications.append(None)
            )
            self.draft.telaModeChanged.connect(
                lambda: tela_mode_notifications.append(None)
            )
            with patch.object(desktop_controller, "USER_CONFIG_PATH", root / "config.user.yaml"):
                self.draft.load(settings, first_run=True)
                self.assertTrue(self.draft.firstRun)
                self.assertEqual(self.draft.urlsText, "http://127.0.0.1:8188")
                self.assertTrue(self.draft.multiShotLocal)
                self.assertTrue(self.draft.relightLocal)
                self.assertTrue(self.draft.storyboardLocal)
                self.assertTrue(self.draft.redrawLocal)
                self.assertTrue(self.draft.eraseLocal)
                self.assertTrue(self.draft.outpaintLocal)
                self.assertTrue(self.draft.enhanceLocal)
                self.assertTrue(self.draft.removeBackgroundLocal)
                self.assertTrue(self.draft.panoramaLocal)
                self.assertTrue(self.draft.layerLocal)
                self.assertFalse(self.draft.telaEnabled)
                self.assertEqual(self.draft.telaRootDir, "")
                self.assertEqual(self.draft.telaMode, "on_demand")
                self.assertTrue(notifications)

                self.draft.urlsText = "http://127.0.0.1:8188\nhttp://127.0.0.1:8189"
                self.draft.outputDir = settings.output_dir
                self.draft.autoStart = False
                self.draft.multiShotLocal = False
                self.draft.relightLocal = False
                self.draft.storyboardLocal = False
                self.draft.redrawLocal = False
                self.draft.eraseLocal = False
                self.draft.outpaintLocal = False
                self.draft.enhanceLocal = False
                self.draft.removeBackgroundLocal = False
                self.draft.panoramaLocal = False
                self.draft.layerLocal = False
                self.draft.telaEnabled = True
                self.draft.telaRootDir = "D:/Tela-H3-Studio-draft"
                self.draft.telaMode = "resident"
                self.assertTrue(multi_notifications)
                self.assertTrue(relight_notifications)
                self.assertTrue(storyboard_notifications)
                self.assertTrue(redraw_notifications)
                self.assertTrue(erase_notifications)
                self.assertTrue(outpaint_notifications)
                self.assertTrue(enhance_notifications)
                self.assertTrue(remove_background_notifications)
                self.assertTrue(panorama_notifications)
                self.assertTrue(layer_notifications)
                self.assertTrue(tela_notifications)
                self.assertTrue(tela_root_notifications)
                self.assertTrue(tela_mode_notifications)
                self.draft.save()
                self.assertTrue((root / "config.user.yaml").is_file())

            self.session.settings_finished.assert_called_once()
            saved = self.session.settings_finished.call_args.args[0]
            self.assertEqual(saved.comfyui_urls, ("http://127.0.0.1:8188", "http://127.0.0.1:8189"))
            self.assertFalse(saved.multi_shot_local)
            self.assertFalse(saved.relight_local)
            self.assertFalse(saved.storyboard_local)
            self.assertFalse(saved.redraw_local)
            self.assertFalse(saved.erase_local)
            self.assertFalse(saved.outpaint_local)
            self.assertFalse(saved.enhance_local)
            self.assertFalse(saved.remove_background_local)
            self.assertFalse(saved.panorama_local)
            self.assertFalse(saved.layer_local)
            self.assertTrue(saved.tela_enabled)
            self.assertEqual(saved.tela_root_dir, "D:/Tela-H3-Studio-draft")
            self.assertEqual(saved.tela_mode, "resident")
            self.assertIsNone(self.draft._settings)
            self.assertIsNone(self.draft._first_run)

    def test_request_tela_mode_confirms_resident_risk(self) -> None:
        risks: list[tuple[str, str]] = []
        modes: list[None] = []
        self.draft.telaResidentRiskRequested.connect(
            lambda title, message: risks.append((title, message))
        )
        self.draft.telaModeChanged.connect(lambda: modes.append(None))
        self.draft.request_tela_mode("resident")
        self.assertEqual(len(risks), 1)
        self.assertIn("显存", risks[0][1])
        self.assertEqual(self.draft.telaMode, "on_demand")
        self.assertFalse(modes)
        self.draft.cancel_tela_resident()
        self.assertEqual(self.draft.telaMode, "on_demand")
        self.draft.request_tela_mode("resident")
        self.draft.confirm_tela_resident()
        self.assertEqual(self.draft.telaMode, "resident")
        self.assertTrue(modes)
        self.draft.request_tela_mode("on_demand")
        self.assertEqual(self.draft.telaMode, "on_demand")
        self.assertEqual(len(risks), 2)
        self.draft.request_tela_mode("invalid")
        self.assertEqual(self.draft.telaMode, "on_demand")
        self.assertEqual(len(risks), 2)

    def test_invalid_yaml_rebuild_confirmation_and_backup_path_ack(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-qml-rebuild-") as directory:
            config = Path(directory) / "config.user.yaml"
            original = "cloud: {enabled: true}\ncomfyui: [broken\n"
            config.write_text(original, encoding="utf-8")
            confirmations: list[tuple[str, str]] = []
            messages: list[tuple[str, str, str]] = []
            finished: list[bool] = []
            self.draft.configRebuildConfirmationRequested.connect(
                lambda title, message: confirmations.append((title, message))
            )
            self.draft.messageRequested.connect(
                lambda title, message, severity: messages.append((title, message, severity))
            )
            self.draft.finished.connect(lambda result: finished.append(result))
            with patch.object(desktop_controller, "USER_CONFIG_PATH", config):
                self.draft.load(default_desktop_settings(False), first_run=False)
                self.draft.save()
                self.assertEqual(len(confirmations), 1)
                self.assertIn("全部丢失", confirmations[0][1])
                self.assertIn("工作流绑定", confirmations[0][1])
                self.assertEqual(config.read_text(encoding="utf-8"), original)
                self.session.settings_finished.assert_not_called()

                self.draft.cancel_config_rebuild()
                self.assertIsNone(self.draft._pending_rebuild_settings)
                self.draft.save()
                self.assertEqual(len(confirmations), 2)
                self.draft.confirm_config_rebuild()

                backups = list(config.parent.glob(f"{config.name}.invalid-*"))
                self.assertEqual(len(backups), 1)
                self.assertIn(str(backups[0]), messages[-1][1])
                self.assertEqual(finished, [])
                self.session.settings_finished.assert_not_called()
                self.draft.settings_message_closed()
                self.draft.settings_message_closed()

            self.assertEqual(finished, [True])
            self.session.settings_finished.assert_called_once()
            self.assertIsNone(self.draft._completion_after_message)

    def test_gateway_import_preview_confirm_and_save_gate(self) -> None:
        self.session.preview_gateway_import = Mock(return_value=True)
        self.session.commit_gateway_import = Mock(return_value=True)
        self.session.cancel_gateway_import = Mock(return_value=True)
        self.draft.load(default_desktop_settings(False), first_run=False)
        messages: list[tuple[str, str, str]] = []
        self.draft.messageRequested.connect(
            lambda title, message, severity: messages.append((title, message, severity))
        )
        plan = make_import_plan(invalid=True)
        self.session.gateway_import_source = "/tmp/incoming.json"

        self.draft.gateway_import_previewed(True, plan, ["preview"])
        self.assertTrue(self.draft.gatewayImportPending)
        self.assertTrue(self.draft.gatewayImportReplaceInvalid)
        self.draft.request_gateway_profile_remove(0)
        self.assertFalse(self.draft.gatewayRemovePending)
        self.assertIn("bad json", self.draft.gatewayImportPreviewText)
        self.assertIn("a" * 64, self.draft.gatewayImportPreviewText)
        self.assertIn("[新增]", self.draft.gatewayImportPreviewText)

        self.draft.save()
        self.session.settings_finished.assert_not_called()
        self.assertEqual(messages[-1][0], "请先完成档案导入")

        self.draft.confirm_gateway_import()
        self.session.commit_gateway_import.assert_called_once_with()
        self.assertTrue(self.draft.gatewayImportBusy)
        self.draft.gateway_import_committed(True, ["written"])
        self.assertFalse(self.draft.gatewayImportBusy)
        self.assertFalse(self.draft.gatewayImportPending)
        self.assertEqual(messages[-1][0], "网关档案导入完成")
        self.assertEqual(self.session.gateway_profile_registry.call_count, 2)

    def test_gateway_import_cancel_discards_plan_before_settings_close(self) -> None:
        self.session.cancel_gateway_import = Mock(return_value=True)
        self.draft.load(default_desktop_settings(False), first_run=False)
        self.draft.gateway_import_previewed(True, make_import_plan(), ["preview"])
        self.draft.cancel()
        self.session.cancel_gateway_import.assert_called_once_with()
        self.session.settings_finished.assert_called_once_with(None, False)
        self.assertFalse(self.draft.gatewayImportPending)

    def test_gateway_profile_remove_confirmation_busy_and_catalog_refresh(self) -> None:
        local = make_local_profile()
        self.session.gateway_profile_registry.return_value = gateway_profiles.ProfileRegistry(
            profiles=(*gateway_profiles.BUILTIN_PROFILES, local),
            local_profiles=(local,),
            local_digest="digest-a",
        )
        self.session.remove_gateway_profile = Mock(return_value=True)
        self.draft.load(default_desktop_settings(False), first_run=False)
        catalog = self.draft.gatewayProfiles
        entries = [catalog.entry_at(row) for row in range(catalog.rowCount())]
        local_row = next(row for row, entry in enumerate(entries) if entry["key"] == local.key)
        builtin_row = next(
            row for row, entry in enumerate(entries) if entry["key"] not in {local.key}
        )
        self.assertTrue(entries[local_row]["removable"])
        self.assertEqual(entries[local_row]["sourceLabel"], "本地导入")
        self.assertFalse(entries[builtin_row]["removable"])
        self.assertEqual(
            self.draft.gatewayProfileSummary,
            f"内置 {len(gateway_profiles.BUILTIN_PROFILES)} · 本地 1 · 生效 "
            f"{len(gateway_profiles.BUILTIN_PROFILES) + 1}",
        )

        confirmations: list[tuple[str, str]] = []
        self.draft.gatewayRemoveConfirmationRequested.connect(
            lambda title, message: confirmations.append((title, message))
        )
        messages: list[tuple[str, str, str]] = []
        self.draft.messageRequested.connect(
            lambda title, message, severity: messages.append((title, message, severity))
        )
        self.draft.request_gateway_profile_remove(builtin_row)
        self.assertEqual(confirmations, [])
        self.assertFalse(self.draft.gatewayRemovePending)

        self.draft.request_gateway_profile_remove(local_row)
        self.assertEqual(len(confirmations), 1)
        self.assertIn(local.transform_id, confirmations[0][1])
        self.assertTrue(self.draft.gatewayRemovePending)
        self.draft.save()
        self.assertEqual(messages[-1][0], "请先确认档案移除")
        self.session.preview_gateway_import = Mock(return_value=True)
        self.draft.preview_gateway_import("/tmp/incoming.json")
        self.session.preview_gateway_import.assert_not_called()

        self.draft.cancel_gateway_profile_remove()
        self.assertFalse(self.draft.gatewayRemovePending)
        self.draft.request_gateway_profile_remove(local_row)
        self.draft.confirm_gateway_profile_remove()
        self.session.remove_gateway_profile.assert_called_once_with(local.key, "digest-a")
        self.assertTrue(self.draft.gatewayRemoveBusy)
        self.assertFalse(self.draft.gatewayRemovePending)

        self.draft.save()
        self.session.settings_finished.assert_not_called()
        self.draft.cancel()
        self.session.settings_finished.assert_not_called()

        self.session.gateway_profile_registry.return_value = gateway_profiles.ProfileRegistry(
            profiles=gateway_profiles.BUILTIN_PROFILES,
            local_digest="digest-b",
        )
        self.draft.gateway_profile_removed(True, ["removed"])
        self.assertFalse(self.draft.gatewayRemoveBusy)
        self.assertEqual(self.draft.gatewayProfiles.rowCount(), len(gateway_profiles.BUILTIN_PROFILES))
        self.assertEqual(self.session.gateway_profile_registry.call_count, 2)
        self.assertEqual(messages[-1][0], "本地档案条目已移除")

        self.draft.cancel()
        self.session.settings_finished.assert_called_once_with(None, False)

    def test_gateway_catalog_marks_unapplied_local_entry(self) -> None:
        local = make_local_profile()
        self.session.gateway_profile_registry.return_value = gateway_profiles.ProfileRegistry(
            profiles=gateway_profiles.BUILTIN_PROFILES,
            local_profiles=(local,),
            local_error="local conflict",
            local_digest="digest-a",
        )
        self.draft.load(default_desktop_settings(False), first_run=False)
        self.assertEqual(self.draft.gatewayProfileError, "local conflict")
        entries = [
            self.draft.gatewayProfiles.entry_at(row)
            for row in range(self.draft.gatewayProfiles.rowCount())
        ]
        failed = next(entry for entry in entries if entry["key"] == local.key)
        self.assertEqual(failed["sourceLabel"], "本地未生效")
        self.assertEqual(failed["managementLabel"], "删除")
        self.assertTrue(failed["removable"])

    def test_cancel_with_pending_profile_remove_discards_confirmation(self) -> None:
        local = make_local_profile()
        self.session.gateway_profile_registry.return_value = gateway_profiles.ProfileRegistry(
            profiles=(*gateway_profiles.BUILTIN_PROFILES, local),
            local_profiles=(local,),
            local_digest="digest-a",
        )
        self.draft.load(default_desktop_settings(False), first_run=False)
        row = next(
            row
            for row in range(self.draft.gatewayProfiles.rowCount())
            if self.draft.gatewayProfiles.entry_at(row)["key"] == local.key
        )
        self.draft.request_gateway_profile_remove(row)
        self.assertTrue(self.draft.gatewayRemovePending)
        self.draft.cancel()
        self.assertFalse(self.draft.gatewayRemovePending)
        self.session.settings_finished.assert_called_once_with(None, False)

    def test_design_patch_export_default_url_and_replace_confirmation(self) -> None:
        candidate = make_patch_candidate()
        self.session.design_gateway_status = {
            "version": candidate.version,
            "build": candidate.build,
            "file_state": "original_ready",
        }
        self.session.export_design_patch = Mock(return_value=True)
        self.session.prepare_design_patch_replace = Mock(return_value=True)
        self.session.replace_design_patch = Mock(return_value=True)
        self.session.cancel_gateway_import = Mock(return_value=True)
        self.draft.load(default_desktop_settings(False), first_run=False)
        messages: list[tuple[str, str, str]] = []
        self.draft.messageRequested.connect(
            lambda title, message, severity: messages.append((title, message, severity))
        )

        url = self.draft.default_design_patch_url()
        filename = Path(QUrl(url).toLocalFile()).name
        self.assertTrue(filename.endswith(".js"))
        self.assertIn(candidate.build, filename)
        self.draft.export_design_patch("")
        self.draft.export_design_patch(QUrl())
        self.session.export_design_patch.assert_not_called()
        self.draft.export_design_patch(QUrl.fromLocalFile("/tmp/full main.js"))
        self.session.export_design_patch.assert_called_once_with("/tmp/full main.js")
        self.assertTrue(self.draft.gatewayImportBusy)
        self.draft.export_design_patch("/tmp/second.js")
        self.session.export_design_patch.assert_called_once()
        self.draft.design_patch_exported(True, ["saved"], "/tmp/full main.js")
        self.assertFalse(self.draft.gatewayImportBusy)
        self.assertEqual(messages[-1][0], "补丁文件已生成")

        self.draft.prepare_design_patch_replace()
        self.session.prepare_design_patch_replace.assert_called_once_with()
        self.draft.prepare_design_patch_replace()
        self.session.prepare_design_patch_replace.assert_called_once()
        plan = make_import_plan(profile=candidate.profile())
        self.session.gateway_import_mode = "replace"
        self.session.design_patch_candidate = candidate
        self.draft.gateway_import_previewed(True, plan, ["preview"])
        self.assertTrue(self.draft.gatewayImportPending)
        self.assertTrue(self.draft.gatewayReplacePending)
        confirmation = self.draft.gatewayImportPreviewText
        for text in (
            candidate.version,
            candidate.build,
            str(candidate.app),
            str(candidate.executable),
            str(candidate.gateway),
            f"original_sha256：{candidate.original_sha256}",
            f"patched_sha256：{candidate.patched_sha256}",
            "警告",
            "先登记本地档案",
            "备份并原子替换",
        ):
            self.assertIn(text, confirmation)

        self.session.commit_gateway_import = Mock()
        self.draft.confirm_gateway_import()
        self.session.replace_design_patch.assert_called_once_with()
        self.session.commit_gateway_import.assert_not_called()
        self.assertTrue(self.draft.gatewayImportBusy)
        self.session.busy_action = "replace_design_patch"
        self.draft.refresh_import_state()
        self.assertEqual(self.draft.gatewayBusyAction, "replace_design_patch")
        self.draft.confirm_gateway_import()
        self.session.replace_design_patch.assert_called_once()
        self.session.busy_action = None
        self.draft.design_patch_replaced(False, ["replace failed"], True)
        self.assertFalse(self.draft.gatewayImportBusy)
        self.assertFalse(self.draft.gatewayImportPending)
        self.assertFalse(self.draft.gatewayReplacePending)
        self.assertEqual(messages[-1][0], "Design 网关替换未完成")

    def test_late_check_result_is_ignored(self) -> None:
        settings = default_desktop_settings(False)
        self.draft.load(settings, first_run=False)
        with patch.object(desktop_controller.threading, "Thread") as thread_type:
            thread_type.return_value.is_alive.return_value = True
            self.draft.check()
        generation = self.draft._check_generation
        self.assertIsNotNone(generation)
        messages: list[tuple[str, str, str]] = []
        self.draft.messageRequested.connect(
            lambda title, message, severity: messages.append((title, message, severity))
        )

        self.draft._check_queue.put((generation - 1, 0, 1, "迟到结果"))
        self.draft._poll_check()
        self.assertEqual(self.draft._check_generation, generation)
        self.assertEqual(messages, [])

        self.draft._check_queue.put((generation, 1, 1, "当前结果"))
        self.draft._poll_check()
        self.assertIsNone(self.draft._check_generation)
        self.assertEqual(self.draft.checkState, "success")
        self.assertEqual(self.draft.checkText, "当前结果")


class QmlIntegrationTests(QtTestCase):
    def setUp(self) -> None:
        self.controller = DesktopController()
        self.controller.session.settings = default_desktop_settings(False)
        self.controller.session.first_run = False
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("controller", self.controller)
        self.qml_warnings = []
        self.engine.warnings.connect(self.qml_warnings.extend)
        self.engine.load(QUrl.fromLocalFile(str(SRC / "qml" / "Main.qml")))
        self.app.processEvents()
        self.assertTrue(self.engine.rootObjects(), "Main.qml 未创建主窗口")
        self.window = self.engine.rootObjects()[0]
        self.assertEqual(self.qml_warnings, [])

    def tearDown(self) -> None:
        for timer in (
            self.controller._refresh_timer,
            self.controller._event_timer,
            self.controller._instance_timer,
        ):
            timer.stop()
        draft = getattr(self.controller, "_settings_draft", None)
        if draft is not None:
            draft.cancel_check()
        for root_object in self.engine.rootObjects():
            if hasattr(root_object, "hide"):
                root_object.hide()
            root_object.deleteLater()
        self.app.processEvents()
        self.engine.deleteLater()
        self.app.processEvents()
        self.controller.deleteLater()
        self.app.processEvents()

    def test_main_window_sizes_and_compact_state(self) -> None:
        self.assertEqual((self.window.width(), self.window.height()), (1440, 900))
        self.assertEqual(self.window.minimumWidth(), 900)
        self.assertEqual(self.window.minimumHeight(), 560)
        self.assertFalse(self.window.property("compact"))
        self.window.setWidth(1280)
        self.window.setHeight(760)
        self.app.processEvents()
        self.assertFalse(self.window.property("compact"))
        self.window.setWidth(900)
        self.window.setHeight(560)
        self.app.processEvents()
        self.assertTrue(self.window.property("compact"))

    def test_status_panel_keeps_gateway_detail_lines_at_supported_sizes(self) -> None:
        session = self.controller.session
        session.status_text = "● 运行中 · 任务 6 · 活动 1"
        session.detail_text = "ComfyUI 8000、8001、8002 · 负载 0/1/0"
        session.detail_secondary_text = "预检 通过 3 · 检查中 0 · 失败 0 · 完成 2 / 失败 0 / 拒绝 0"
        session.design_status_text = "● 运行中 · 外部启动（命令行）"
        session.design_detail_text = "请完全退出 MiniMax Design 后再通过控制台启动"
        session.design_gateway_status = {
            "version": "4.0.19",
            "build": "4.0.19.176",
            "file_state": "patched_ready",
            "profile_source": "builtin",
            "transform_id": "h3-v1",
            "backup_state": "available",
        }
        self.controller.stateChanged.emit()
        QTest.qWait(20)

        panel = self.window.findChild(QQuickItem, "proxyStatusPanel")
        self.assertIsNotNone(panel)
        cells = [
            panel.findChild(QQuickItem, name)
            for name in (
                "proxyStatusCell",
                "environmentStatusCell",
                "designStatusCell",
                "designHealthCell",
            )
        ]
        self.assertTrue(all(cells))
        for width, height in ((1440, 900), (1280, 760), (900, 560)):
            with self.subTest(width=width):
                self.window.setWidth(width)
                self.window.setHeight(height)
                self.app.processEvents()
                self.assertEqual(panel.height(), 100)
                for cell in cells:
                    primary = cell.findChild(QQuickItem, "primaryText")
                    secondary = cell.findChild(QQuickItem, "secondaryText")
                    self.assertTrue(all((primary, secondary)))
                    self.assertEqual((primary.height(), secondary.height()), (20, 18))
                    self.assertEqual(primary.property("lineCount"), 1)
                    self.assertEqual(secondary.property("lineCount"), 1)
                    self.assertLessEqual(primary.width(), cell.width())
                    self.assertLessEqual(secondary.width(), cell.width())
                health_primary = cells[3].findChild(QQuickItem, "primaryText")
                health_secondary = cells[3].findChild(QQuickItem, "secondaryText")
                self.assertEqual(health_primary.property("lineCount"), 1)
                self.assertEqual(health_secondary.property("lineCount"), 1)
                self.assertIn("4.0.19.176", health_primary.property("text"))
                self.assertIn("备份 可用", health_secondary.property("text"))

        design_secondary = cells[2].findChild(QQuickItem, "secondaryText")
        self.assertTrue(design_secondary.property("truncated"))
        self.assertEqual(
            design_secondary.property("text"),
            "请完全退出 MiniMax Design 后再通过控制台启动",
        )
        session.busy_action = "start_design"
        self.controller.stateChanged.emit()
        self.app.processEvents()
        self.assertEqual(design_secondary.property("text"), "BUSY / start_design")

    def test_backup_directory_button_forwards_action_and_warning_is_exposed(self) -> None:
        session = self.controller.session
        button = self.window.findChild(QQuickItem, "openDesignBackupsButton")
        self.assertIsNotNone(button)
        self.assertTrue(button.property("enabled"))
        with patch.object(session, "open_design_backups") as open_backups:
            button.clicked.emit()
            open_backups.assert_called_once_with()

        session.busy_action = "start_design"
        self.controller.stateChanged.emit()
        self.app.processEvents()
        self.assertFalse(button.property("enabled"))
        session.busy_action = None

        warning = "已阻断旧版本自动恢复，启动记录和旧备份均已保留。"
        session.design_restore_warning = warning
        session.design_gateway_status = {
            "version": "4.0.20",
            "build": "4.0.20.178",
            "file_state": "original_ready",
            "backup_state": "not_needed",
            "errors": [],
        }
        self.controller.stateChanged.emit()
        self.assertIn("旧版自动恢复已阻断", self.controller.designGatewayProfileText)

        messages: list[tuple[str, str, str]] = []
        self.controller.messageRequested.connect(
            lambda title, message, severity: messages.append((title, message, severity))
        )
        self.controller.showDesignGatewayDetails()
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0][0], "Design 网关检测详情")
        self.assertEqual(messages[0][2], "warning")
        self.assertIn(warning, messages[0][1])
        self.assertEqual(self.qml_warnings, [])

    def test_settings_reopen_binds_the_new_draft(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        self.assertIsNotNone(loader)
        settings_window = loader.property("item")
        self.assertIsNotNone(settings_window)
        first_draft = self.controller.settingsDraft
        self.assertIs(settings_window.property("draft"), first_draft)

        first_draft.cancel()
        self.app.processEvents()
        self.assertFalse(settings_window.isVisible())
        self.controller.openSettings()
        self.app.processEvents()
        second_draft = self.controller.settingsDraft
        self.assertIsNot(first_draft, second_draft)
        self.assertIs(settings_window.property("draft"), second_draft)
        self.assertTrue(settings_window.isVisible())

    def test_settings_controls_use_compact_height(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        comfy_content = settings_window.findChild(QQuickItem, "settingsTabContentComfyui")
        tela_content = settings_window.findChild(QQuickItem, "settingsTabContentTela")
        proxy_content = settings_window.findChild(QQuickItem, "settingsTabContentProxy")
        gateway_content = settings_window.findChild(QQuickItem, "settingsTabContentGateway")
        self.assertTrue(all((comfy_content, tela_content, proxy_content, gateway_content)))
        self.assertEqual(settings_window.property("currentTab"), "comfy")
        self.assertTrue(comfy_content.isVisible())
        self.assertFalse(tela_content.isVisible())
        self.assertFalse(proxy_content.isVisible())
        self.assertFalse(gateway_content.isVisible())

        settings_window.setProperty("currentTab", "proxy")
        self.app.processEvents()
        self.assertFalse(comfy_content.isVisible())
        self.assertTrue(proxy_content.isVisible())

        output = settings_window.findChild(QQuickItem, "outputDirectoryField")
        browse = settings_window.findChild(QQuickItem, "browseOutputDirectory")
        save = settings_window.findChild(QQuickItem, "saveSettingsButton")
        control_specs = (
            ("multiShotLocalControl", "multiShotLocal", True),
            ("relightLocalControl", "relightLocal", True),
            ("storyboardLocalControl", "storyboardLocal", True),
            ("redrawLocalControl", "redrawLocal", True),
            ("eraseLocalControl", "eraseLocal", True),
            ("outpaintLocalControl", "outpaintLocal", True),
            ("enhanceLocalControl", "enhanceLocal", True),
            ("removeBackgroundLocalControl", "removeBackgroundLocal", True),
            ("panoramaLocalControl", "panoramaLocal", True),
            ("layerLocalControl", "layerLocal", True),
        )
        controls = []
        for object_name, draft_name, initial in control_specs:
            control = settings_window.findChild(QQuickItem, object_name)
            self.assertIsNotNone(control, object_name)
            self.assertTrue(control.isVisible(), object_name)
            self.assertGreaterEqual(control.height(), 32, object_name)
            self.assertGreaterEqual(control.width(), control.implicitWidth(), object_name)
            self.assertEqual(control.property("checked"), initial, object_name)
            controls.append(control)
        self.assertTrue(all((output, browse, save)))
        self.assertTrue(output.isVisible())
        self.assertTrue(browse.isVisible())
        self.assertTrue(save.isVisible())
        self.assertEqual((output.height(), browse.height(), save.height()), (32, 32, 32))
        self.assertFalse(settings_window.property("syncing"))
        self.assertEqual(self.qml_warnings, [])
        self.assertIs(settings_window.property("draft"), self.controller.settingsDraft)

        for control, (_, draft_name, initial) in zip(controls, control_specs):
            click_point = control.mapToItem(
                settings_window.contentItem(),
                QPointF(10, control.height() / 2),
            ).toPoint()
            QTest.mouseClick(settings_window, Qt.LeftButton, Qt.NoModifier, click_point)
            self.app.processEvents()
            self.assertEqual(control.property("checked"), not initial)
            self.assertEqual(
                getattr(self.controller.settingsDraft, draft_name), not initial
            )
            setattr(self.controller.settingsDraft, draft_name, initial)
            self.app.processEvents()
            self.assertEqual(control.property("checked"), initial)

        self.assertEqual(controls[0].y(), controls[3].y())
        self.assertEqual(controls[0].y(), controls[9].y())
        self.assertLessEqual(
            controls[9].x() + controls[9].width(),
            controls[9].parent().width() + 0.5,
        )
        for narrow_width in (900, 860):
            settings_window.setProperty("width", narrow_width)
            self.app.processEvents()
            self.assertGreater(controls[3].y(), controls[0].y(), narrow_width)
            self.assertEqual(controls[3].x(), controls[0].x(), narrow_width)
            for control in controls:
                self.assertGreaterEqual(
                    control.width(), control.implicitWidth(), narrow_width
                )
        self.assertEqual((output.height(), browse.height(), save.height()), (32, 32, 32))

        settings_window.setProperty("currentTab", "tela")
        self.app.processEvents()
        self.assertFalse(proxy_content.isVisible())
        self.assertTrue(tela_content.isVisible())
        tela_enabled = settings_window.findChild(QQuickItem, "telaEnabledControl")
        tela_root = settings_window.findChild(QQuickItem, "telaRootDirField")
        tela_demand = settings_window.findChild(QQuickItem, "telaModeDemandButton")
        tela_resident = settings_window.findChild(QQuickItem, "telaModeResidentButton")
        tela_status = settings_window.findChild(QQuickItem, "telaServiceStatusText")
        tela_start = settings_window.findChild(QQuickItem, "telaServiceStartButton")
        tela_stop = settings_window.findChild(QQuickItem, "telaServiceStopButton")
        tela_restart = settings_window.findChild(QQuickItem, "telaServiceRestartButton")
        tela_check = settings_window.findChild(QQuickItem, "telaServiceCheckButton")
        self.assertIsNone(
            settings_window.findChild(QQuickItem, "telaImageEditControl")
        )
        self.assertTrue(all((
            tela_enabled, tela_root, tela_demand, tela_resident, tela_status,
            tela_start, tela_stop, tela_restart, tela_check,
        )))
        self.assertTrue(tela_enabled.isVisible())
        self.assertTrue(tela_root.isVisible())
        self.assertTrue(tela_demand.isVisible())
        self.assertTrue(tela_resident.isVisible())
        self.assertTrue(tela_status.isVisible())
        self.assertTrue(tela_start.isVisible())
        self.assertTrue(tela_stop.isVisible())
        self.assertTrue(tela_restart.isVisible())
        self.assertTrue(tela_check.isVisible())
        self.assertEqual(
            tela_enabled.property("checked"),
            self.controller.settingsDraft.telaEnabled,
        )
        self.assertEqual(
            tela_root.property("text"), self.controller.settingsDraft.telaRootDir
        )
        default_tela = self.controller.settingsDraft.telaEnabled
        tela_click = tela_enabled.mapToItem(
            settings_window.contentItem(),
            QPointF(10, tela_enabled.height() / 2),
        ).toPoint()
        QTest.mouseClick(
            settings_window, Qt.LeftButton, Qt.NoModifier, tela_click
        )
        self.app.processEvents()
        self.assertEqual(tela_enabled.property("checked"), not default_tela)
        self.assertEqual(
            self.controller.settingsDraft.telaEnabled, not default_tela
        )
        self.controller.settingsDraft.telaRootDir = "D:/Tela-H3-Studio"
        self.app.processEvents()
        self.assertEqual(
            tela_root.property("text"), "D:/Tela-H3-Studio"
        )
        self.controller.settingsDraft.telaRootDir = ""
        self.controller.settingsDraft.telaEnabled = False
        self.app.processEvents()
        self.assertFalse(tela_enabled.property("checked"))
        self.assertEqual(tela_root.property("text"), "")

        settings_window.setProperty("currentTab", "gateway")
        self.app.processEvents()
        self.assertTrue(gateway_content.isVisible())
        self.assertFalse(save.isVisible())
        cancel_button = settings_window.findChild(QQuickItem, "cancelSettingsButton")
        export_button = settings_window.findChild(QQuickItem, "exportDesignPatchButton")
        self.assertTrue(cancel_button)
        self.assertFalse(cancel_button.isVisible())
        self.assertTrue(export_button.isVisible())
        self.assertEqual(self.qml_warnings, [])

    def test_settings_tab_bar_click_dirty_marks_and_gateway_footer(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        comfy_tab = settings_window.findChild(QQuickItem, "settingsTabComfyui")
        tela_tab = settings_window.findChild(QQuickItem, "settingsTabTela")
        proxy_tab = settings_window.findChild(QQuickItem, "settingsTabProxy")
        gateway_tab = settings_window.findChild(QQuickItem, "settingsTabGateway")
        hint = settings_window.findChild(QQuickItem, "settingsModeHint")
        dirty_mark = settings_window.findChild(QQuickItem, "settingsDraftDirty")
        save = settings_window.findChild(QQuickItem, "saveSettingsButton")
        cancel = settings_window.findChild(QQuickItem, "cancelSettingsButton")
        self.assertTrue(all((comfy_tab, tela_tab, proxy_tab, gateway_tab, hint, dirty_mark, save, cancel)))
        self.assertEqual(hint.property("text"), "草稿模式 · 保存后生效")
        self.assertFalse(settings_window.property("anyDirty"))
        self.assertFalse(dirty_mark.isVisible())

        def click_tab(tab: QQuickItem) -> None:
            point = tab.mapToItem(
                settings_window.contentItem(),
                QPointF(tab.width() / 2, tab.height() / 2),
            ).toPoint()
            QTest.mouseClick(settings_window, Qt.LeftButton, Qt.NoModifier, point)
            self.app.processEvents()

        click_tab(gateway_tab)
        self.assertEqual(settings_window.property("currentTab"), "gateway")
        self.assertTrue(settings_window.findChild(QQuickItem, "settingsTabContentGateway").isVisible())
        self.assertEqual(hint.property("text"), "即时生效 · 不参与保存")
        self.assertFalse(save.isVisible())
        self.assertFalse(cancel.isVisible())
        self.assertTrue(settings_window.findChild(QQuickItem, "exportDesignPatchButton").isVisible())

        click_tab(comfy_tab)
        self.assertEqual(settings_window.property("currentTab"), "comfy")
        self.assertFalse(settings_window.property("comfyDirty"))
        baseline_urls = self.controller.settingsDraft.urlsText
        self.controller.settingsDraft.urlsText = "http://127.0.0.1:9000"
        self.app.processEvents()
        self.assertTrue(settings_window.property("comfyDirty"))
        self.assertTrue(settings_window.property("anyDirty"))
        self.assertTrue(dirty_mark.isVisible())
        self.controller.settingsDraft.urlsText = baseline_urls
        self.app.processEvents()
        self.assertFalse(settings_window.property("anyDirty"))
        self.assertFalse(dirty_mark.isVisible())

        click_tab(tela_tab)
        self.controller.settingsDraft.telaRootDir = "D:/Tela-H3-Studio-draft"
        self.app.processEvents()
        self.assertTrue(settings_window.property("telaDirty"))
        self.assertFalse(settings_window.property("proxyDirty"))
        click_tab(proxy_tab)
        self.assertTrue(settings_window.property("telaDirty"))
        self.assertTrue(settings_window.property("anyDirty"))
        click_tab(tela_tab)
        root_field = settings_window.findChild(QQuickItem, "telaRootDirField")
        self.assertEqual(root_field.property("text"), "D:/Tela-H3-Studio-draft")
        self.assertEqual(self.qml_warnings, [])

    def test_settings_scrolls_when_content_exceeds_window(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        settings_window.setProperty("currentTab", "proxy")
        self.app.processEvents()
        scroll = settings_window.findChild(QObject, "settingsScroll")
        self.assertLessEqual(scroll.property("contentHeight"), scroll.height())
        settings_window.setHeight(1200)
        self.app.processEvents()
        self.assertLessEqual(scroll.property("contentHeight"), scroll.height())
        settings_window.setHeight(600)
        self.app.processEvents()
        self.assertGreater(scroll.property("contentHeight"), scroll.height())

    def test_settings_gateway_import_preview_and_cancel(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        select = settings_window.findChild(QObject, "selectGatewayProfileButton")
        dialog = settings_window.findChild(QObject, "gatewayProfileDialog")
        panel = settings_window.findChild(QQuickItem, "gatewayImportPanel")
        preview = settings_window.findChild(QObject, "gatewayImportPreviewText")
        cancel = settings_window.findChild(QObject, "cancelGatewayImportButton")
        self.assertTrue(all((select, dialog, panel, preview, cancel)))
        self.assertFalse(panel.isVisible())

        draft = self.controller.settingsDraft
        draft.gateway_import_previewed(
            True, make_import_plan(invalid=True), ["preview"]
        )
        self.app.processEvents()
        self.assertTrue(panel.isVisible())
        self.assertEqual(settings_window.property("currentTab"), "gateway")
        confirm = settings_window.findChild(QQuickItem, "confirmGatewayImportButton")
        preview_row = cancel.parent()
        for button in (confirm, cancel):
            self.assertTrue(button.isVisible())
            self.assertGreaterEqual(button.x(), 0)
            self.assertLessEqual(
                button.x() + button.width(), preview_row.width() + 0.5
            )
        self.assertIn("确认后整体替换", panel.property("titleText"))
        self.assertIn("bad json", preview.property("text"))
        self.assertEqual(
            settings_window.findChild(QObject, "confirmGatewayImportButton")
            .property("text"),
            "确认替换并写入",
        )

        cancel.clicked.emit()
        self.app.processEvents()
        self.assertFalse(panel.isVisible())
        self.assertFalse(draft.gatewayImportPending)

    def test_settings_design_patch_dialog_click_and_busy_pending_states(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        export = settings_window.findChild(QQuickItem, "exportDesignPatchButton")
        replace = settings_window.findChild(QQuickItem, "replaceDesignPatchButton")
        dialog = settings_window.findChild(QObject, "designPatchSaveDialog")
        panel = settings_window.findChild(QQuickItem, "gatewayImportPanel")
        confirm = settings_window.findChild(QQuickItem, "confirmGatewayImportButton")
        cancel = settings_window.findChild(QQuickItem, "cancelGatewayImportButton")
        self.assertTrue(all((export, replace, dialog, panel, confirm, cancel)))
        self.assertTrue(export.property("enabled"))
        self.assertTrue(replace.property("enabled"))

        settings_window.setProperty("currentTab", "gateway")
        settings_window.setProperty("width", 860)
        self.app.processEvents()
        action_row = settings_window.findChild(QQuickItem, "gatewayActionRow")
        self.assertIsNotNone(action_row)
        for button in (export, replace):
            self.assertTrue(button.isVisible())
            self.assertGreaterEqual(button.x(), 0)
            self.assertLessEqual(
                button.x() + button.width(), action_row.width() + 0.5
            )
        settings_window.setProperty("width", 1120)
        self.app.processEvents()

        session = self.controller.session
        session.design_gateway_status = {"build": "4.0.19.176"}
        draft = self.controller.settingsDraft
        with patch.object(session, "export_design_patch", return_value=True) as export_path:
            export.clicked.emit()
            self.app.processEvents()
            self.assertEqual(dialog.property("currentFile"), QUrl(draft.default_design_patch_url()))
            selected = QUrl.fromLocalFile("/tmp/qml full main.js")
            dialog.setProperty("currentFile", selected)
            dialog.accepted.emit()
            self.app.processEvents()
            export_path.assert_called_once_with("/tmp/qml full main.js")
        self.assertFalse(export.property("enabled"))
        self.assertFalse(replace.property("enabled"))
        self.assertFalse(confirm.property("enabled"))
        self.assertFalse(cancel.property("enabled"))
        draft.design_patch_exported(True, ["saved"])
        self.app.processEvents()

        with patch.object(
            session, "prepare_design_patch_replace", return_value=True
        ) as prepare:
            replace.clicked.emit()
            prepare.assert_called_once_with()
        self.app.processEvents()
        self.assertFalse(replace.property("enabled"))
        candidate = make_patch_candidate()
        session.gateway_import_mode = "replace"
        session.design_patch_candidate = candidate
        draft.gateway_import_previewed(
            True, make_import_plan(profile=candidate.profile()), ["preview"]
        )
        self.app.processEvents()
        self.assertTrue(panel.isVisible())
        self.assertEqual(confirm.property("text"), "登记并替换")
        self.assertFalse(export.property("enabled"))
        self.assertFalse(replace.property("enabled"))
        self.assertTrue(confirm.property("enabled"))
        self.assertTrue(cancel.property("enabled"))

        session.busy_action = "replace_design_patch"
        draft.refresh_import_state()
        self.app.processEvents()
        self.assertFalse(confirm.property("enabled"))
        self.assertFalse(cancel.property("enabled"))
        self.assertFalse(replace.property("enabled"))
        self.assertTrue(replace.property("busy"))
        session.busy_action = None
        draft.design_patch_replaced(True, ["replaced"])
        self.app.processEvents()
        self.assertFalse(panel.isVisible())

    def test_settings_gateway_profile_catalog_refresh_and_remove_dialog(self) -> None:
        local = make_local_profile()
        registry = gateway_profiles.ProfileRegistry(
            profiles=(*gateway_profiles.BUILTIN_PROFILES, local),
            local_profiles=(local,),
            local_digest="digest-a",
        )
        session = self.controller.session
        session.gateway_profile_registry = Mock(return_value=registry)
        session.remove_gateway_profile = Mock(return_value=True)

        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        settings_window.setHeight(600)
        self.app.processEvents()

        panel = settings_window.findChild(QQuickItem, "gatewayProfileCatalogPanel")
        toggle = settings_window.findChild(QObject, "toggleGatewayProfileCatalogButton")
        refresh = settings_window.findChild(QObject, "refreshGatewayProfilesButton")
        profile_list = settings_window.findChild(QQuickItem, "gatewayProfileList")
        self.assertTrue(all((panel, toggle, refresh, profile_list)))
        self.assertFalse(panel.isVisible())

        toggle.clicked.emit()
        QTest.qWait(50)
        self.assertEqual(settings_window.property("currentTab"), "gateway")
        self.assertTrue(panel.isVisible())
        self.assertEqual(profile_list.property("count"), len(registry.profiles))
        transforms: list[QQuickItem] = []
        pending_items = list(profile_list.childItems())
        while pending_items:
            item = pending_items.pop()
            if item.objectName() == "gatewayProfileTransformText":
                transforms.append(item)
            pending_items.extend(item.childItems())
        self.assertTrue(transforms)
        self.assertTrue(all(item.property("text") for item in transforms))
        flickable = settings_window.findChild(QQuickItem, "settingsScroll").property("contentItem")
        for _ in range(100):
            if flickable.property("contentY") > 0:
                break
            QTest.qWait(10)
        self.assertGreater(flickable.property("contentY"), 0)

        before_refresh = session.gateway_profile_registry.call_count
        refresh.clicked.emit()
        self.assertEqual(session.gateway_profile_registry.call_count, before_refresh + 1)

        draft = self.controller.settingsDraft
        row = next(
            row
            for row in range(draft.gatewayProfiles.rowCount())
            if draft.gatewayProfiles.entry_at(row)["key"] == local.key
        )
        draft.request_gateway_profile_remove(row)
        self.app.processEvents()
        dialog = settings_window.findChild(QObject, "gatewayRemoveDialog")
        self.assertTrue(dialog.property("visible"))
        self.assertIn("删除？", dialog.property("title"))
        self.assertIn(local.transform_id, dialog.property("message"))

        primary = next(
            button
            for button in settings_window.findChildren(QQuickItem, "dialogPrimaryButton")
            if button.isVisible()
        )
        primary.clicked.emit()
        self.app.processEvents()
        session.remove_gateway_profile.assert_called_once_with(local.key, "digest-a")
        self.assertFalse(dialog.property("visible"))

        session.gateway_profile_registry.return_value = gateway_profiles.ProfileRegistry(
            profiles=gateway_profiles.BUILTIN_PROFILES,
            local_digest="digest-b",
        )
        self.controller.gateway_profile_removed(True, ["removed"])
        self.app.processEvents()
        self.assertEqual(
            profile_list.property("count"), len(gateway_profiles.BUILTIN_PROFILES)
        )
        self.assertEqual(self.qml_warnings, [])

    def test_task_table_shows_prompt_and_prefers_error(self) -> None:
        self.controller.taskModel.replace_tasks([
            ("time-0", "image", "minimax", "成功", "蓝色立方体", "success", "1:1 · 2K"),
            ("time-1", "video", "h3", "失败", "明确错误", "failed", "16:9 · 5s"),
            ("time-2", "audio", "minimax", "成功", "", "success", ""),
        ])
        self.app.processEvents()
        table = self.window.findChild(QQuickItem, "taskTable")
        self.assertIsNotNone(table)
        task_list = table.findChild(QQuickItem, "taskList")
        self.assertIsNotNone(task_list)
        self.assertEqual(task_list.property("count"), 3)
        self.assertEqual(self.qml_warnings, [])
        cells = []
        pending = list(task_list.childItems())
        while pending:
            item = pending.pop()
            if item.objectName() == "taskSummaryText":
                cells.append(item)
            pending.extend(item.childItems())
        cells.sort(key=lambda cell: cell.parent().parent().property("index"))
        self.assertEqual(
            [cell.property("text") for cell in cells],
            ["蓝色立方体", "明确错误", "—"],
        )

    def test_task_error_detail_copies_full_error(self) -> None:
        long_error = "请求失败：HTTP 500\n" + "detail " * 60
        self.controller.taskModel.replace_tasks([
            ("time-0", "video", "h3", "失败", "请求失败：HTTP 500 detail...", "failed", "16:9 · 5s", long_error),
            ("time-1", "image", "minimax", "成功", "蓝色立方体", "success", "1:1 · 2K"),
        ])
        self.app.processEvents()
        table = self.window.findChild(QQuickItem, "taskTable")
        self.assertIsNotNone(table)
        self.assertEqual(self.qml_warnings, [])

        QMetaObject.invokeMethod(
            table, "openTaskDetail", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 0)
        )
        self.app.processEvents()
        dialog = table.findChild(QObject, "taskDetailDialog")
        self.assertIsNotNone(dialog)
        self.assertTrue(dialog.property("opened"))
        detail_text = table.findChild(QQuickItem, "taskDetailText")
        self.assertIsNotNone(detail_text)
        self.assertEqual(detail_text.property("text"), long_error)
        self.assertTrue(detail_text.property("readOnly"))
        self.assertTrue(detail_text.property("selectByMouse"))

        self.app.clipboard().setText("task-error-sentinel")
        copy_button = table.findChild(QObject, "taskDetailCopyButton")
        self.assertIsNotNone(copy_button)
        self.assertTrue(copy_button.property("enabled"))
        copy_button.clicked.emit()
        self.app.processEvents()
        self.assertEqual(self.app.clipboard().text(), long_error)
        hint = table.findChild(QObject, "taskDetailCopyHint")
        self.assertIsNotNone(hint)
        self.assertTrue(hint.property("visible"))

        close_button = table.findChild(QObject, "taskDetailCloseButton")
        close_button.clicked.emit()
        self.app.processEvents()
        self.assertFalse(dialog.property("opened"))
        self.assertEqual(self.qml_warnings, [])

    def test_invalid_config_opens_editable_defaults_and_save_repairs_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="h3-invalid-config-") as directory:
            config_path = Path(directory) / "config.user.yaml"
            original = b"comfyui: [unterminated\n"
            config_path.write_bytes(original)
            with (
                patch.object(desktop_runtime, "USER_CONFIG_PATH", config_path),
                patch.object(desktop_controller, "USER_CONFIG_PATH", config_path),
            ):
                session = self.controller.session
                session.first_run = False
                session.desktop_ready = False
                session.settings_error = "invalid yaml"
                self.controller.openSettings()
                self.app.processEvents()

                draft = self.controller.settingsDraft
                defaults = default_desktop_settings(desktop_controller.RUNTIME.paths.packaged)
                self.assertEqual(draft.urlsText, "\n".join(defaults.comfyui_urls))
                self.assertEqual(draft.outputDir, defaults.output_dir)
                self.assertTrue(draft.loadWarning)

                loader = self.window.findChild(QObject, "settingsLoader")
                settings_window = loader.property("item")
                intro = settings_window.findChild(QQuickItem, "settingsIntro")
                urls = settings_window.findChild(QQuickItem, "urlsField")
                self.assertIn("原用户配置无效", intro.property("text"))
                self.assertFalse(urls.property("readOnly"))

                output_dir = Path(directory) / "generated"
                draft.outputDir = str(output_dir)
                draft.autoStart = True
                draft.save()
                self.app.processEvents()
                rebuild_dialog = settings_window.findChild(QObject, "configRebuildDialog")
                self.assertTrue(rebuild_dialog.property("visible"))
                self.assertEqual(rebuild_dialog.property("kind"), "rebuild_config")
                rebuild_primary = rebuild_dialog.findChild(QObject, "dialogPrimaryButton")
                rebuild_primary.clicked.emit()
                self.app.processEvents()

                message_dialog = settings_window.findChild(QObject, "settingsMessageDialog")
                self.assertTrue(message_dialog.property("visible"))
                self.assertIn("实际备份路径", message_dialog.property("message"))
                message_primary = message_dialog.findChild(QObject, "dialogPrimaryButton")
                message_primary.clicked.emit()
                self.app.processEvents()

                self.assertEqual(draft.loadWarning, "")
                self.assertTrue(session.desktop_ready)
                self.assertTrue(session.auto_start_pending)
                self.assertIsNone(session.settings_error)
                repaired = load_desktop_settings(config_path, False)
                self.assertEqual(repaired.output_dir, str(output_dir))
                self.assertTrue(repaired.auto_start)
                backups = list(config_path.parent.glob(f"{config_path.name}.invalid-*"))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_bytes(), original)

    def test_task_and_design_probe_errors_update_qml_state(self) -> None:
        row = ("time", "video", "h3", "运行中", "上次结果", "running", "16:9 · 5s")
        self.controller.tasks_changed([row])
        session = self.controller.session
        session.tasks_error = "tasks unavailable"
        session.design_process_error = "process unavailable"
        self.controller.stateChanged.emit()
        self.app.processEvents()

        table = self.window.findChild(QQuickItem, "taskTable")
        self.assertIsNotNone(table)
        self.assertEqual(table.property("noticeText"), "任务状态未知 · 显示上次成功结果")
        self.assertEqual(table.property("subtitle"), "任务状态未知 · 显示上次成功结果")
        self.assertFalse(self.controller.canStartDesign)

        self.controller.tasks_changed([])
        self.controller.stateChanged.emit()
        self.app.processEvents()
        self.assertEqual(table.property("noticeText"), "任务状态未知")
        self.assertEqual(table.property("emptyText"), "暂时无法获取最近任务，请查看运行日志")

        session.tasks_error = None
        session.design_process_error = None
        session.design_processes = {}
        session.design_gateway_status = {
            "file_state": "original_ready",
            "backup_state": "not_needed",
            "errors": [],
        }
        self.controller.stateChanged.emit()
        self.app.processEvents()
        self.assertEqual(table.property("noticeText"), "")
        self.assertTrue(self.controller.canStartDesign)
        self.assertEqual(self.qml_warnings, [])

    def test_settings_browse_uses_folder_dialog_and_updates_draft(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        button = settings_window.findChild(QObject, "browseOutputDirectory")
        dialog = settings_window.findChild(QObject, "outputDirectoryDialog")
        self.assertIsNotNone(button)
        self.assertIsNotNone(dialog)
        self.assertFalse(dialog.property("visible"))

        button.clicked.emit()
        self.app.processEvents()
        self.assertTrue(dialog.property("visible"))
        dialog.close()
        self.app.processEvents()
        with tempfile.TemporaryDirectory(prefix="h3-qml-output-") as directory:
            self.controller.settingsDraft.select_output_directory(
                QUrl.fromLocalFile(directory)
            )
            # Windows 的 QUrl.toLocalFile() 返回正斜杠路径，按原生路径归一后比较。
            self.assertEqual(
                Path(self.controller.settingsDraft.outputDir), Path(directory)
            )

    def test_settings_minimum_size_scrolls_to_connection_check(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        settings_window.setWidth(860)
        settings_window.setHeight(600)
        self.app.processEvents()

        scroll = settings_window.findChild(QQuickItem, "settingsScroll")
        content = settings_window.findChild(QQuickItem, "settingsContent")
        panel = settings_window.findChild(QQuickItem, "connectionCheckPanel")
        self.assertTrue(all((scroll, content, panel)))
        self.assertGreater(content.height(), scroll.height())
        flickable = next(
            item for item in scroll.findChildren(QQuickItem)
            if item.metaObject().className() == "QQuickFlickable"
        )
        position = scroll.mapToScene(QPointF(scroll.width() / 2, scroll.height() / 2))

        def send_wheel(angle_y: int) -> None:
            event = QWheelEvent(
                position,
                position,
                QPoint(0, 0),
                QPoint(0, angle_y),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.ScrollUpdate,
                False,
            )
            QGuiApplication.sendEvent(settings_window, event)
            self.app.processEvents()

        send_wheel(-2000)
        maximum_y = flickable.property("contentHeight") - flickable.property("height")
        self.assertGreater(maximum_y, 0)
        self.assertEqual(flickable.property("contentY"), maximum_y)
        panel_top = panel.mapToItem(scroll, QPointF(0, 0)).y()
        panel_bottom = panel.mapToItem(scroll, QPointF(0, panel.height())).y()
        self.assertGreaterEqual(panel_top, 0)
        self.assertLessEqual(panel_bottom, scroll.height())

        send_wheel(2000)
        self.assertEqual(flickable.property("contentY"), 0)

    def test_settings_text_area_tab_moves_focus(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        urls = settings_window.findChild(QQuickItem, "urlsField")
        check_button = settings_window.findChild(QQuickItem, "connectionCheckButton")
        output = settings_window.findChild(QQuickItem, "outputDirectoryField")
        browse = settings_window.findChild(QQuickItem, "browseOutputDirectory")
        dialog = settings_window.findChild(QObject, "outputDirectoryDialog")
        save = settings_window.findChild(QQuickItem, "saveSettingsButton")
        self.assertTrue(all((urls, check_button, output, browse, dialog, save)))

        urls.forceActiveFocus()
        QTest.keyClick(settings_window, Qt.Key.Key_Tab)
        self.app.processEvents()
        self.assertTrue(check_button.property("activeFocus"))
        self.assertFalse(urls.property("activeFocus"))

        QTest.keyClick(settings_window, Qt.Key.Key_Tab)
        self.app.processEvents()
        self.assertTrue(save.property("activeFocus"))

        settings_window.setProperty("currentTab", "proxy")
        self.app.processEvents()
        output.forceActiveFocus()
        self.app.processEvents()
        self.assertTrue(output.property("activeFocus"))
        QTest.keyClick(settings_window, Qt.Key.Key_Tab)
        self.app.processEvents()
        self.assertTrue(browse.property("activeFocus"))
        QTest.keyClick(settings_window, Qt.Key.Key_Space)
        self.app.processEvents()
        self.assertTrue(dialog.property("visible"))
        dialog.close()
        settings_window.requestActivate()
        self.app.processEvents()

        browse.forceActiveFocus()
        self.app.processEvents()
        self.assertTrue(browse.property("activeFocus"))
        QTest.keyClick(
            settings_window,
            Qt.Key.Key_Backtab,
            Qt.KeyboardModifier.ShiftModifier,
        )
        self.app.processEvents()
        self.assertTrue(output.property("activeFocus"))

        QTest.keyClick(
            settings_window,
            Qt.Key.Key_Backtab,
            Qt.KeyboardModifier.ShiftModifier,
        )
        self.app.processEvents()
        self.assertTrue(save.property("activeFocus"))

    def test_log_selection_and_copy(self) -> None:
        probe = "qml-selection-copy-probe"
        self.controller.runtimeLogModel.append_text(probe)
        QTest.qWait(50)
        pending = [self.window.contentItem()]
        messages = []
        while pending:
            item = pending.pop()
            pending.extend(item.childItems())
            if item.objectName() == "logMessage":
                messages.append(item)
        message = next(item for item in messages if item.property("text") == probe)
        self.assertIsNotNone(message)
        self.window.requestActivate()
        message.forceActiveFocus()
        self.app.processEvents()
        self.assertTrue(message.property("activeFocus"))
        modifier = Qt.KeyboardModifier.ControlModifier
        QTest.keyClick(self.window, Qt.Key.Key_A, modifier)
        self.app.processEvents()
        self.assertEqual(message.property("selectedText"), probe)
        self.assertGreater(message.property("selectionEnd"), message.property("selectionStart"))

        self.app.clipboard().setText("qml-clipboard-sentinel")
        QTest.keyClick(self.window, Qt.Key.Key_C, modifier)
        self.app.processEvents()
        self.assertEqual(self.app.clipboard().text(), probe)

    def test_log_copy_button_copies_all_lines(self) -> None:
        self.controller.runtimeLogModel.append_text("copy-all-line-1")
        self.controller.runtimeLogModel.append_text("copy-all-line-2")
        QTest.qWait(80)
        buttons = self.window.findChildren(QObject, "logCopyButton")
        self.assertTrue(buttons)
        button = buttons[0]
        self.assertTrue(button.property("enabled"))
        self.app.clipboard().setText("qml-clipboard-sentinel")
        button.clicked.emit()
        self.app.processEvents()
        self.assertEqual(
            self.app.clipboard().text(), "copy-all-line-1\ncopy-all-line-2"
        )

    def test_close_is_intercepted(self) -> None:
        close_requests: list[None] = []
        self.controller.closeRequested.connect(lambda: close_requests.append(None))
        self.window.close()
        self.app.processEvents()
        self.assertEqual(len(close_requests), 1)
        self.assertTrue(self.window.isVisible())

    def test_close_shortcut_is_intercepted(self) -> None:
        close_requests: list[None] = []
        self.controller.closeRequested.connect(lambda: close_requests.append(None))
        QTest.keyClick(
            self.window,
            Qt.Key.Key_W,
            Qt.KeyboardModifier.ControlModifier,
        )
        self.app.processEvents()
        self.assertEqual(len(close_requests), 1)
        self.assertTrue(self.window.isVisible())

    def test_preserve_close_exits_event_loop(self) -> None:
        about_to_quit: list[None] = []
        self.app.aboutToQuit.connect(lambda: about_to_quit.append(None))
        previous_quit_setting = self.app.quitOnLastWindowClosed()
        self.app.setQuitOnLastWindowClosed(False)
        timeout = QTimer(self.controller)
        timeout.setSingleShot(True)
        timeout.timeout.connect(lambda: self.app.exit(99))

        def preserve_close() -> None:
            self.controller.requestClose()
            self.controller.respondClose("preserve")

        self.controller._event_timer.start()
        QTimer.singleShot(0, preserve_close)
        timeout.start(2000)
        try:
            exit_code = self.app.exec()
        finally:
            timeout.stop()
            self.controller._event_timer.stop()
            self.app.setQuitOnLastWindowClosed(previous_quit_setting)

        self.assertEqual(exit_code, 0)
        self.assertTrue(about_to_quit)
        self.assertTrue(self.controller.session.closed)
        self.assertFalse(self.controller._event_timer.isActive())
        self.assertFalse(self.controller._refresh_timer.isActive())
        self.assertFalse(self.controller._instance_timer.isActive())

    def test_close_stop_refusal_keeps_message_and_window_open(self) -> None:
        self.controller.session.health_state = replace(
            self.controller.session.health_state,
            online=True,
            health={"active_tasks": 1},
        )
        self.controller.requestClose()
        self.app.processEvents()
        dialog = self.window.findChild(QObject, "appDialog")
        primary = dialog.findChild(QObject, "dialogPrimaryButton")
        self.assertTrue(dialog.property("visible"))
        self.assertEqual(dialog.property("kind"), "close")

        primary.clicked.emit()
        self.app.processEvents()
        self.assertTrue(dialog.property("visible"))
        self.assertEqual(dialog.property("kind"), "message")
        self.assertEqual(dialog.property("title"), "活动任务仍在运行")
        self.assertIn("当前有 1 个活动任务", dialog.property("message"))
        self.assertTrue(self.window.isVisible())
        self.assertFalse(self.controller.session.close_after_stop)

    def test_busy_close_only_notifies(self) -> None:
        close_requests: list[None] = []
        messages: list[tuple[str, str, str]] = []
        self.controller.closeRequested.connect(lambda: close_requests.append(None))
        self.controller.messageRequested.connect(
            lambda title, message, severity: messages.append((title, message, severity))
        )
        self.controller.session.busy_action = "stop_proxy"
        self.window.close()
        self.app.processEvents()
        self.assertEqual(close_requests, [])
        self.assertEqual(messages[-1][0], "操作正在进行")
        self.assertTrue(self.window.isVisible())

    def test_clear_artifacts_requires_confirmation_and_supports_cancel(self) -> None:
        session = self.controller.session
        session.auto_start_pending = False
        session.health_state = replace(session.health_state, online=False)
        self.controller.stateChanged.emit()
        self.app.processEvents()
        button = self.window.findChild(QObject, "clearArtifactsButton")
        dialog = self.window.findChild(QObject, "appDialog")
        self.assertTrue(button.property("enabled"))

        button.clicked.emit()
        self.app.processEvents()
        self.assertTrue(dialog.property("visible"))
        self.assertEqual(dialog.property("kind"), "clear")
        self.assertEqual(dialog.property("severity"), "error")
        self.assertIn("永久删除", dialog.property("message"))
        cancel = next(
            item
            for item in dialog.findChildren(QObject)
            if item.property("text") == "取消"
        )
        cancel.clicked.emit()
        self.app.processEvents()
        self.assertFalse(session.clear_pending)
        self.assertTrue(session.commands.empty())

        session.respond_clear_artifacts = Mock()
        button.clicked.emit()
        self.app.processEvents()
        primary = dialog.findChild(QObject, "dialogPrimaryButton")
        self.assertEqual(primary.property("text"), "永久清除")
        primary.clicked.emit()
        self.app.processEvents()
        session.respond_clear_artifacts.assert_called_once_with(True)

    def test_tela_service_tab_controls_and_risk_dialogs(self) -> None:
        self.controller.openSettings()
        self.app.processEvents()
        loader = self.window.findChild(QObject, "settingsLoader")
        settings_window = loader.property("item")
        settings_window.setProperty("currentTab", "tela")
        self.app.processEvents()
        draft = self.controller.settingsDraft
        draft.telaEnabled = True
        draft.telaRootDir = ""
        draft.telaMode = "on_demand"
        self.app.processEvents()
        status = settings_window.findChild(QObject, "telaServiceStatusText")
        detail = settings_window.findChild(QObject, "telaServiceDetail")
        resident = settings_window.findChild(QQuickItem, "telaModeResidentButton")
        demand = settings_window.findChild(QQuickItem, "telaModeDemandButton")
        start = settings_window.findChild(QQuickItem, "telaServiceStartButton")
        stop = settings_window.findChild(QQuickItem, "telaServiceStopButton")
        restart = settings_window.findChild(QQuickItem, "telaServiceRestartButton")
        check = settings_window.findChild(QQuickItem, "telaServiceCheckButton")
        offline_hint = settings_window.findChild(QObject, "telaServiceOfflineHint")
        self.assertTrue(all((
            status, detail, resident, demand, start, stop, restart, check,
            offline_hint,
        )))
        self.assertEqual(
            status.property("text"), "代理未运行或尚未返回 tela 服务状态"
        )
        self.assertTrue(offline_hint.property("visible"))
        for button in (start, stop, restart, check):
            self.assertFalse(button.isEnabled())

        def apply_health(service: dict) -> None:
            self.controller.session.health_state = replace(
                self.controller.session.health_state,
                online=True,
                health={
                    "tela": {
                        "enabled": True,
                        "instances": {},
                        "service": service,
                    }
                },
            )
            self.controller.stateChanged.emit()
            self.app.processEvents()

        ready_service = {
            "managed": True,
            "enabled": True,
            "mode": "on_demand",
            "state": "ready",
            "studio_active": False,
            "root_dir": "D:/Tela-H3-Studio",
            "root_setting": "auto",
            "endpoint": "http://127.0.0.1:8765",
            "pid": 4242,
            "log_path": "D:/data/tela/tela-serve.log",
            "last_error": None,
        }
        apply_health(ready_service)
        self.assertEqual(
            status.property("text"), "就绪 · 按需启动 · http://127.0.0.1:8765"
        )
        self.assertIn("根目录 D:/Tela-H3-Studio", detail.property("text"))
        self.assertIn("PID 4242", detail.property("text"))
        self.assertFalse(offline_hint.property("visible"))
        self.assertFalse(start.isEnabled())
        for button in (stop, restart, check):
            self.assertTrue(button.isEnabled())

        settings_dialog = settings_window.findChild(QObject, "controllerMessageDialog")
        main_dialog = self.window.findChild(QObject, "appDialog")
        self.assertTrue(settings_dialog and main_dialog)
        self.controller.messageRequested.emit(
            "tela 服务检查", "tela 服务检查通过：健康", "info"
        )
        self.app.processEvents()
        self.assertTrue(settings_dialog.property("visible"))
        self.assertFalse(main_dialog.property("visible"))
        settings_dialog.close()
        self.app.processEvents()

        apply_health({
            **ready_service,
            "state": "stopped",
            "pid": None,
        })
        self.assertTrue(start.isEnabled())

        risk = settings_window.findChild(QObject, "telaStartRiskDialog")
        self.assertFalse(risk.property("visible"))
        with patch.object(self.controller.session, "tela_service_start") as tela_start:
            start.clicked.emit()
            self.app.processEvents()
            tela_start.assert_called_once_with()
            self.assertFalse(risk.property("visible"))

        resident.clicked.emit()
        self.app.processEvents()
        resident_dialog = settings_window.findChild(QObject, "telaResidentRiskDialog")
        self.assertTrue(resident_dialog.property("visible"))
        self.assertEqual(resident_dialog.property("kind"), "tela_risk")
        self.assertEqual(resident_dialog.property("title"), "启用常驻 tela 服务")
        self.assertIn("显存", resident_dialog.property("message"))
        self.assertEqual(draft.telaMode, "on_demand")
        resident_primary = resident_dialog.findChild(QObject, "dialogPrimaryButton")
        resident_primary.clicked.emit()
        self.app.processEvents()
        self.assertFalse(resident_dialog.property("visible"))
        self.assertEqual(draft.telaMode, "resident")

        demand.clicked.emit()
        self.app.processEvents()
        self.assertEqual(draft.telaMode, "on_demand")
        self.assertFalse(resident_dialog.property("visible"))

        apply_health({
            **ready_service,
            "mode": "resident",
            "state": "stopped",
            "pid": None,
        })
        with patch.object(self.controller.session, "tela_service_start") as tela_start:
            start.clicked.emit()
            self.app.processEvents()
            self.assertTrue(risk.property("visible"))
            self.assertEqual(risk.property("kind"), "tela_risk")
            self.assertEqual(risk.property("title"), "启用常驻 tela 服务")
            tela_start.assert_not_called()
            start_primary = risk.findChild(QObject, "dialogPrimaryButton")
            start_primary.clicked.emit()
            self.app.processEvents()
            tela_start.assert_called_once_with()
            self.assertFalse(risk.property("visible"))

        with patch.object(self.controller.session, "tela_service_stop") as tela_stop:
            stop.clicked.emit()
            self.app.processEvents()
            tela_stop.assert_called_once_with()
        with patch.object(self.controller.session, "tela_service_check") as tela_check:
            check.clicked.emit()
            self.app.processEvents()
            tela_check.assert_called_once_with()
        self.assertEqual(self.qml_warnings, [])

    def test_all_hud_components_instantiate(self) -> None:
        for path in sorted((SRC / "qml" / "components").glob("*.qml")):
            with self.subTest(component=path.name):
                component = QQmlComponent(self.engine, QUrl.fromLocalFile(str(path)))
                self.assertEqual(
                    component.status(),
                    QQmlComponent.Status.Ready,
                    component.errorString(),
                )
                instance = component.create()
                self.assertIsNotNone(instance, component.errorString())
                instance.deleteLater()
        self.app.processEvents()
        self.assertEqual(self.qml_warnings, [])


if __name__ == "__main__":
    unittest.main()

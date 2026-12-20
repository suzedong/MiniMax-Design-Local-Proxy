import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."
import "components"

ApplicationWindow {
    id: root

    width: 1440
    height: 900
    minimumWidth: 900
    minimumHeight: 560
    visible: true
    color: Theme.background
    title: "MiniMax Design · H3 本地代理控制台"

    readonly property bool compact: height < 650

    function showMessage(title, message, severity) {
        appDialog.kind = "message"
        appDialog.title = title
        appDialog.message = message
        appDialog.severity = severity
        appDialog.open()
    }

    function activateSettingsWindow(window) {
        if (!window)
            return
        window.draft = controller.settingsDraft
        window.syncFromDraft()
        window.show()
        window.raise()
        window.requestActivate()
    }

    function presentSettings() {
        if (settingsLoader.item) {
            root.activateSettingsWindow(settingsLoader.item)
        } else if (settingsLoader.status !== Loader.Loading) {
            settingsLoader.setSource("SettingsWindow.qml", {
                "draft": controller.settingsDraft,
                "transientParent": root
            })
        }
    }

    SciFiBackdrop {
        anchors.fill: parent
    }

    ColumnLayout {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.leftMargin: Theme.pageMargin
        anchors.rightMargin: Theme.pageMargin
        anchors.topMargin: 20
        anchors.bottomMargin: 24
        spacing: 12

        BrandBar {
            Layout.fillWidth: true
            Layout.preferredHeight: 64
            versionText: controller.versionText
        }

        OperationBar {
            Layout.fillWidth: true
            Layout.preferredHeight: 60
            canStartProxy: controller.canStartProxy
            canStopProxy: controller.canStopProxy
            canStartDesign: controller.canStartDesign
            canOpenGenerated: controller.canOpenGenerated
            busyAction: controller.busyAction
            onStartProxyRequested: controller.startProxy()
            onStopProxyRequested: controller.stopProxy()
            onStartDesignRequested: controller.startDesign()
            onOpenGeneratedRequested: controller.openGenerated()
        }

        ManagementBar {
            Layout.fillWidth: true
            Layout.preferredHeight: 44
            dataDir: controller.dataDir
            canOpenSettings: controller.canOpenSettings
            canRestoreDesign: controller.canRestoreDesign
            canRecheckDesign: controller.canRecheckDesign
            canShowDesignDetails: controller.canShowDesignGatewayDetails
            canOpenDesignBackups: controller.canOpenDesignBackups
            canExportDiagnostics: controller.canExportDiagnostics
            canClearArtifacts: controller.canClearArtifacts
            busyAction: controller.busyAction
            onSettingsRequested: controller.openSettings()
            onRestoreRequested: controller.restoreDesign()
            onRecheckDesignRequested: controller.recheckDesignGateway()
            onDesignDetailsRequested: controller.showDesignGatewayDetails()
            onOpenDesignBackupsRequested: controller.openDesignBackups()
            onDiagnosticsRequested: controller.exportDiagnostics()
            onClearArtifactsRequested: controller.clearArtifacts()
        }

        ProxyStatusPanel {
            objectName: "proxyStatusPanel"
            Layout.fillWidth: true
            Layout.preferredHeight: 100
            statusText: controller.statusText
            detailText: controller.detailText
            detailSecondaryText: controller.detailSecondaryText
            designStatusText: controller.designStatusText
            designDetailText: controller.designDetailText
            designGatewayFileText: controller.designGatewayFileText
            designGatewayProfileText: controller.designGatewayProfileText
            proxyUrl: controller.proxyUrl
            busyAction: controller.busyAction
        }

        SplitView {
            id: logSplit
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 72
            orientation: Qt.Horizontal

            handle: Rectangle {
                implicitWidth: 12
                color: "transparent"

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.verticalCenter: parent.verticalCenter
                    width: 1
                    height: Math.min(70, parent.height * 0.45)
                    color: SplitHandle.pressed ? Theme.brand
                          : (SplitHandle.hovered ? Theme.borderBright : Theme.divider)
                }
                Column {
                    anchors.centerIn: parent
                    spacing: 6
                    Repeater {
                        model: 3
                        Rectangle {
                            width: 3
                            height: 3
                            radius: 1.5
                            color: SplitHandle.hovered ? Theme.brandText : Theme.muted
                        }
                    }
                }
            }

            LogPanel {
                heading: "运行日志"
                subheading: "控制台事件"
                footerText: "日志持续接收 · 自动滚动到底部"
                logModel: controller.runtimeLogModel
                SplitView.preferredWidth: logSplit.width / 3
                SplitView.minimumWidth: 190
                SplitView.fillHeight: true
            }
            LogPanel {
                heading: "关键代理日志"
                subheading: "接收 / 出站 / 取回 / 下载 / 错误"
                footerText: "仅保留关键事件 · 完整内容写入代理日志"
                logModel: controller.proxyLogModel
                SplitView.minimumWidth: 320
                SplitView.fillWidth: true
                SplitView.fillHeight: true
            }
        }

        TaskTable {
            objectName: "taskTable"
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            compact: root.compact
            taskModel: controller.taskModel
            noticeText: controller.taskNoticeText
            emptyText: controller.taskEmptyText
        }
    }

    Text {
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: Theme.pageMargin
        anchors.bottomMargin: 8
        width: parent.width * 0.64
        height: 14
        text: controller.busyAction.length > 0
              ? "正在执行：" + controller.busyAction + " · 请等待当前操作完成"
              : "退出时可选择停止或保留后台代理；活动任务会阻止停止"
        color: Theme.muted
        font.family: Theme.sansFamily
        font.pixelSize: Theme.fontMicro
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    Text {
        visible: root.width >= 1040
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: Theme.pageMargin
        anchors.bottomMargin: 8
        width: parent.width * 0.30
        height: 14
        horizontalAlignment: Text.AlignRight
        text: "本地免费工作流 · 官方云端能力保持透传"
        color: Theme.muted
        font.family: Theme.sansFamily
        font.pixelSize: Theme.fontMicro
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideLeft
    }

    AppDialog {
        id: appDialog
        objectName: "appDialog"
        onDecision: function(result) {
            if (kind === "close") {
                controller.respondClose(result)
            } else if (kind === "restart") {
                controller.respondRestart(result === "confirm")
            } else if (kind === "restore") {
                controller.respondRestore(result === "confirm")
            } else if (kind === "clear") {
                controller.respondClearArtifacts(result === "confirm")
            }
        }
    }

    Loader {
        id: settingsLoader
        objectName: "settingsLoader"
        asynchronous: false
        onLoaded: root.activateSettingsWindow(settingsLoader.item)
    }

    Connections {
        target: controller

        function onSettingsRequested() {
            root.presentSettings()
        }
        function onMessageRequested(title, message, severity) {
            if (settingsLoader.item && settingsLoader.item.visible)
                return
            root.showMessage(title, message, severity)
        }
        function onRestartRequested() {
            appDialog.kind = "restart"
            appDialog.title = "重启本地代理"
            appDialog.message = "设置已保存。是否立即安全重启代理以应用配置？\n活动任务会阻止停止，不会被静默中断。"
            appDialog.severity = "warning"
            appDialog.open()
        }
        function onRestoreRequested() {
            appDialog.kind = "restore"
            appDialog.title = "恢复 MiniMax Design"
            appDialog.message = "将从安装目录外的备份恢复官方 main.js，并在恢复后复核。\n恢复前请确认 MiniMax Design 已退出；此操作不会删除用户数据。"
            appDialog.severity = "warning"
            appDialog.open()
        }
        function onClearArtifactsRequested() {
            appDialog.kind = "clear"
            appDialog.title = "永久清除本程序运行数据"
            appDialog.message = "将永久删除：\n• 本程序运行日志和已导出诊断\n• 全部本地任务记录\n• 当前输出目录中的本程序生成文件及临时文件\n\n保留配置、客户端备份和输出目录中的其他文件。\n原代理运行中会在安全停止后清理并重新启动；原已停止则保持停止。活动任务会阻止清理。\n\n此操作无法撤销。"
            appDialog.severity = "error"
            appDialog.open()
        }
        function onCloseRequested() {
            appDialog.kind = "close"
            appDialog.title = "关闭控制台"
            appDialog.message = "是否同时停止代理？\n\n停止并退出：检查活动任务后停止并退出。\n保留代理：关闭控制台，后台代理继续运行。\n取消：返回控制台。"
            appDialog.severity = "info"
            appDialog.open()
        }
    }

    Shortcut {
        sequence: "F5"
        context: Qt.WindowShortcut
        onActivated: controller.refresh()
    }
    Shortcut {
        sequence: "Ctrl+,"
        context: Qt.WindowShortcut
        onActivated: controller.openSettings()
    }
    Shortcut {
        sequence: "Ctrl+W"
        context: Qt.WindowShortcut
        onActivated: root.close()
    }

    onClosing: function(close) {
        close.accepted = false
        controller.requestClose()
    }
}

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import ".."

HudPanel {
    id: root

    property string dataDir: ""
    property bool canOpenSettings: false
    property bool canRestoreDesign: false
    property bool canRecheckDesign: false
    property bool canShowDesignDetails: false
    property bool canOpenDesignBackups: false
    property bool canExportDiagnostics: false
    property bool canClearArtifacts: false
    property string busyAction: ""

    signal settingsRequested()
    signal restoreRequested()
    signal recheckDesignRequested()
    signal designDetailsRequested()
    signal openDesignBackupsRequested()
    signal diagnosticsRequested()
    signal clearArtifactsRequested()

    padding: 6
    implicitHeight: 44

    RowLayout {
        anchors.fill: parent
        spacing: 8

        HudButton {
            text: "设置"
            dense: true
            enabled: root.canOpenSettings
            Layout.preferredWidth: 72
            Layout.fillHeight: true
            onClicked: root.settingsRequested()
        }
        HudButton {
            text: "恢复客户端"
            dense: true
            enabled: root.canRestoreDesign
            Layout.preferredWidth: 104
            Layout.fillHeight: true
            onClicked: root.restoreRequested()
        }
        HudButton {
            objectName: "recheckDesignButton"
            text: "重新检测"
            dense: true
            enabled: root.canRecheckDesign
            Layout.preferredWidth: 88
            Layout.fillHeight: true
            onClicked: root.recheckDesignRequested()
        }
        HudButton {
            objectName: "designDetailsButton"
            text: "检测详情"
            dense: true
            enabled: root.canShowDesignDetails
            Layout.preferredWidth: 88
            Layout.fillHeight: true
            onClicked: root.designDetailsRequested()
        }
        HudButton {
            objectName: "openDesignBackupsButton"
            text: "备份目录"
            dense: true
            enabled: root.canOpenDesignBackups
            Layout.preferredWidth: 88
            Layout.fillHeight: true
            onClicked: root.openDesignBackupsRequested()
        }
        HudButton {
            text: "导出诊断"
            dense: true
            enabled: root.canExportDiagnostics
            Layout.preferredWidth: 104
            Layout.fillHeight: true
            onClicked: root.diagnosticsRequested()
        }
        HudButton {
            objectName: "clearArtifactsButton"
            text: "一键清除"
            dense: true
            enabled: root.canClearArtifacts
            busy: root.busyAction === "clear_artifacts"
            Layout.preferredWidth: 104
            Layout.fillHeight: true
            onClicked: root.clearArtifactsRequested()
        }
        Rectangle {
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            Layout.topMargin: 5
            Layout.bottomMargin: 5
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            color: Theme.divider
        }
        Text {
            text: "数据目录"
            color: Theme.muted
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontCaption
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            id: pathText
            text: root.dataDir
            color: Theme.code
            font.family: Theme.monoFamily
            font.pixelSize: Theme.fontCaption
            elide: Text.ElideMiddle
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter

            MouseArea {
                id: pathHover
                anchors.fill: parent
                acceptedButtons: Qt.NoButton
                hoverEnabled: true
            }
            ToolTip.visible: pathHover.containsMouse && pathText.truncated
            ToolTip.text: root.dataDir
            ToolTip.delay: 450
        }
        Text {
            visible: root.width >= 1110
            text: "仅本机监听 · 诊断自动脱敏"
            color: Theme.muted
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontCaption
            Layout.alignment: Qt.AlignVCenter
        }
    }
}

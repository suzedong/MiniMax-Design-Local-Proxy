import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import ".."

Dialog {
    id: root

    property string kind: "message"
    property string message: ""
    property string severity: "info"

    signal decision(string result)

    parent: Overlay.overlay
    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: parent ? Math.round((parent.height - height) / 2) : 0
    width: 560
    padding: 24
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    standardButtons: Dialog.NoButton

    function finish(result) {
        root.close()
        root.decision(result)
    }

    background: HudPanel {
        padding: 0
        cut: 16
        accent: Theme.severityColor(root.severity)
    }

    contentItem: ColumnLayout {
        implicitWidth: 512
        spacing: 14

        Keys.onEscapePressed: function(event) {
            event.accepted = true
            root.finish(root.kind === "message" ? "ok" : "cancel")
        }

        Text {
            Layout.fillWidth: true
            text: root.kind === "close" ? "SESSION / SHUTDOWN"
                : (root.kind === "restart" ? "PROXY / RESTART"
                   : (root.kind === "restore" ? "DESIGN / RESTORE"
                      : (root.kind === "clear" ? "LOCAL DATA / CLEAR"
                         : (root.kind === "remove_profile" ? "GATEWAY / PROFILE"
                            : (root.kind === "rebuild_config" ? "SETTINGS / REBUILD"
                               : (root.kind === "tela_risk" ? "TELA / LOCAL SERVICE"
                                  : "SYSTEM / MESSAGE"))))))
            color: Theme.severityColor(root.severity)
            font.family: Theme.monoFamily
            font.pixelSize: Theme.fontMicro
            font.weight: Font.Medium
        }
        Text {
            Layout.fillWidth: true
            text: root.title
            color: Theme.text
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontTitle
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: Theme.divider
        }
        Text {
            Layout.fillWidth: true
            Layout.preferredWidth: 512
            text: root.message
            color: Theme.body
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontBody
            lineHeight: 1.35
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 8
            spacing: 10

            Item { Layout.fillWidth: true }

            HudButton {
                visible: root.kind === "close"
                text: "保留代理"
                dense: true
                Layout.preferredWidth: 108
                onClicked: root.finish("preserve")
            }
            HudButton {
                visible: root.kind !== "message"
                text: "取消"
                dense: true
                Layout.preferredWidth: 88
                onClicked: root.finish("cancel")
            }
            HudButton {
                id: primaryButton
                objectName: "dialogPrimaryButton"
                text: root.kind === "close" ? "停止并退出"
                    : (root.kind === "restart" ? "确认重启"
                       : (root.kind === "restore" ? "确认恢复"
                          : (root.kind === "clear" ? "永久清除"
                             : (root.kind === "remove_profile" ? "移除条目"
                                : (root.kind === "rebuild_config" ? "备份并重建"
                                   : (root.kind === "tela_risk" ? "确认继续"
                                      : "知道了"))))))
                variant: "primary"
                dense: true
                Layout.preferredWidth: root.kind === "message" ? 96 : 120
                onClicked: root.finish(root.kind === "close" ? "stop"
                                      : (root.kind === "message" ? "ok" : "confirm"))
            }
        }
    }

    onOpened: primaryButton.forceActiveFocus()
}

import QtQuick
import QtQuick.Layouts

HudPanel {
    id: root

    property bool canStartProxy: false
    property bool canStopProxy: false
    property bool canStartDesign: false
    property bool canOpenGenerated: false
    property string busyAction: ""

    signal startProxyRequested()
    signal stopProxyRequested()
    signal startDesignRequested()
    signal openGeneratedRequested()

    padding: 8
    implicitHeight: 60

    RowLayout {
        anchors.fill: parent
        spacing: 8

        HudButton {
            text: "启动代理"
            variant: "primary"
            busy: root.busyAction === "start_proxy"
            enabled: root.canStartProxy
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 110
            onClicked: root.startProxyRequested()
        }
        HudButton {
            text: "停止代理"
            busy: root.busyAction === "stop_proxy"
            enabled: root.canStopProxy
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 104
            onClicked: root.stopProxyRequested()
        }
        HudButton {
            text: "启动 MiniMax Design"
            variant: "design"
            busy: root.busyAction === "start_design"
            enabled: root.canStartDesign
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 184
            onClicked: root.startDesignRequested()
        }
        HudButton {
            text: "打开生成目录"
            busy: root.busyAction === "open_generated"
            enabled: root.canOpenGenerated
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 144
            onClicked: root.openGeneratedRequested()
        }
    }
}

pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import ".."

HudPanel {
    id: root

    property string statusText: ""
    property string detailText: ""
    property string designStatusText: ""
    property string proxyUrl: ""
    property string busyAction: ""

    padding: 14
    implicitHeight: 112

    component StatusCell: ColumnLayout {
        id: statusCell

        property string heading: ""
        property string value: ""
        property string footnote: ""
        property color valueColor: Theme.text

        spacing: 5

        Text {
            Layout.fillWidth: true
            text: "◆  " + statusCell.heading
            color: Theme.brand
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontCaption
            font.weight: Font.Medium
            elide: Text.ElideRight
        }
        Text {
            Layout.fillWidth: true
            Layout.fillHeight: true
            text: statusCell.value.length > 0 ? statusCell.value : "—"
            color: statusCell.valueColor
            font.family: Theme.monoFamily
            font.pixelSize: Theme.fontCaption
            wrapMode: Text.WrapAnywhere
            maximumLineCount: 2
            elide: Text.ElideRight
            verticalAlignment: Text.AlignTop
        }
        Text {
            Layout.fillWidth: true
            text: statusCell.footnote
            color: Theme.muted
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontMicro
            elide: Text.ElideRight
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 12

        StatusCell {
            heading: "代理服务"
            value: root.statusText
            footnote: root.proxyUrl
            valueColor: Theme.text
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
        Rectangle {
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            Layout.topMargin: 4
            Layout.bottomMargin: 4
            color: Theme.border
        }
        StatusCell {
            heading: "运行环境 / 负载 / 预检"
            value: root.detailText
            footnote: "上传、执行与结果下载保持同一实例"
            valueColor: Theme.muted
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
        Rectangle {
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            Layout.topMargin: 4
            Layout.bottomMargin: 4
            color: Theme.border
        }
        StatusCell {
            heading: "MiniMax Design"
            value: root.designStatusText
            footnote: root.busyAction.length > 0 ? "BUSY / " + root.busyAction : "LOCAL HEALTH MONITOR"
            valueColor: Theme.text
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}

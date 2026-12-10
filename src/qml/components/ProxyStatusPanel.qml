pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import ".."

HudPanel {
    id: root

    property string statusText: ""
    property string detailText: ""
    property string detailSecondaryText: ""
    property string designStatusText: ""
    property string designDetailText: ""
    property string designGatewayFileText: ""
    property string designGatewayProfileText: ""
    property string proxyUrl: ""
    property string busyAction: ""

    padding: 14
    implicitHeight: 130

    component StatusCell: ColumnLayout {
        id: statusCell

        property string heading: ""
        property string primaryText: ""
        property string secondaryText: ""
        property color primaryColor: Theme.text
        property bool monoSecondary: true

        spacing: 4

        Text {
            Layout.fillWidth: true
            Layout.preferredHeight: 16
            text: "◆  " + statusCell.heading
            color: Theme.brand
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontCaption
            font.weight: Font.Medium
            elide: Text.ElideRight
        }
        Text {
            id: primaryLine
            objectName: "primaryText"
            Layout.fillWidth: true
            Layout.preferredHeight: 20
            text: statusCell.primaryText.length > 0 ? statusCell.primaryText : "—"
            color: statusCell.primaryColor
            font.family: Theme.monoFamily
            font.pixelSize: Theme.fontBody
            font.weight: Font.Medium
            wrapMode: Text.NoWrap
            maximumLineCount: 1
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter

            MouseArea {
                id: primaryHover
                anchors.fill: parent
                acceptedButtons: Qt.NoButton
                hoverEnabled: true
            }
            ToolTip.visible: primaryHover.containsMouse && primaryLine.truncated
            ToolTip.text: primaryLine.text
            ToolTip.delay: 350
        }
        Text {
            id: secondaryLine
            objectName: "secondaryText"
            Layout.fillWidth: true
            Layout.preferredHeight: 18
            visible: statusCell.secondaryText.length > 0
            text: statusCell.secondaryText
            color: Theme.muted
            font.family: statusCell.monoSecondary ? Theme.monoFamily : Theme.sansFamily
            font.pixelSize: Theme.fontCaption
            wrapMode: Text.NoWrap
            maximumLineCount: 1
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter

            MouseArea {
                id: secondaryHover
                anchors.fill: parent
                acceptedButtons: Qt.NoButton
                hoverEnabled: true
            }
            ToolTip.visible: secondaryHover.containsMouse && secondaryLine.truncated
            ToolTip.text: secondaryLine.text
            ToolTip.delay: 350
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 12

        StatusCell {
            objectName: "proxyStatusCell"
            heading: "代理服务"
            primaryText: root.statusText
            secondaryText: root.proxyUrl
            primaryColor: Theme.text
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 260
        }
        Rectangle {
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            Layout.topMargin: 4
            Layout.bottomMargin: 4
            color: Theme.border
        }
        StatusCell {
            objectName: "environmentStatusCell"
            heading: "运行环境 / 负载 / 预检"
            primaryText: root.detailText
            secondaryText: root.detailSecondaryText
            primaryColor: Theme.body
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 420
        }
        Rectangle {
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            Layout.topMargin: 4
            Layout.bottomMargin: 4
            color: Theme.border
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 520
            spacing: 12

            StatusCell {
                objectName: "designStatusCell"
                heading: "MiniMax Design"
                primaryText: root.designStatusText
                secondaryText: root.busyAction.length > 0 ? "BUSY / " + root.busyAction : root.designDetailText
                primaryColor: Theme.text
                monoSecondary: false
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
                objectName: "designHealthCell"
                heading: "本地健康监测"
                primaryText: root.designGatewayFileText
                secondaryText: root.designGatewayProfileText
                primaryColor: Theme.body
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }
}

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import ".."

HudPanel {
    id: root

    property string heading: "日志"
    property string subheading: ""
    property string footerText: "自动滚动到底部"
    property var logModel: null
    readonly property bool condensed: height < 100

    titleText: root.heading
    subtitle: root.subheading
    padding: 8
    headerHeight: condensed ? 32 : 40

    function scrollToEnd() {
        Qt.callLater(function() {
            if (logView.count > 0)
                logView.positionViewAtEnd()
        })
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: root.condensed ? 0 : 4

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 24

            Rectangle {
                anchors.fill: parent
                color: Theme.inset
                border.color: Theme.divider
                border.width: 1
                radius: 4
            }

            ListView {
                id: logView
                anchors.fill: parent
                anchors.margins: 6
                anchors.rightMargin: 8
                clip: true
                model: root.logModel
                spacing: 0
                reuseItems: true
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height

                delegate: Item {
                    id: logLine
                    required property string text
                    required property color color

                    width: ListView.view ? ListView.view.width : 0
                    height: Math.max(22, message.implicitHeight + 4)

                    TextEdit {
                        id: message
                        objectName: "logMessage"
                        width: parent.width
                        height: parent.height
                        text: logLine.text
                        color: logLine.color
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.fontCaption
                        wrapMode: TextEdit.Wrap
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        selectByMouse: true
                        selectByKeyboard: true
                        persistentSelection: true
                        selectionColor: Theme.borderBright
                        selectedTextColor: Theme.text
                        verticalAlignment: TextEdit.AlignTop
                    }
                }

                onCountChanged: root.scrollToEnd()
                onModelChanged: root.scrollToEnd()

                ScrollBar.vertical: ScrollBar {
                    id: logScrollBar
                    policy: ScrollBar.AsNeeded
                    background: Rectangle {
                        color: Theme.inset
                        radius: 2
                    }
                    contentItem: Rectangle {
                        implicitWidth: 4
                        radius: 2
                        color: logScrollBar.pressed ? Theme.brand
                              : (logScrollBar.hovered ? Theme.borderBright : Theme.raised)
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: logView.count === 0
                text: "暂无日志"
                color: Theme.muted
                font.family: Theme.sansFamily
                font.pixelSize: Theme.fontCaption
            }
        }

        Text {
            visible: !root.condensed
            Layout.fillWidth: true
            text: root.footerText
            color: Theme.muted
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontMicro
            elide: Text.ElideRight
        }
    }
}

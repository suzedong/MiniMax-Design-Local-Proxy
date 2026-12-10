pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import ".."

HudPanel {
    id: root

    property var taskModel: null
    property bool compact: false
    property string noticeText: ""
    property string emptyText: "暂无任务记录"

    titleText: "最近任务"
    subtitle: noticeText || (compact ? "最近 8 条 · 当前视图 1 行" : "最近 8 条 · 当前视图 5 行")
    padding: 8
    headerHeight: 36
    implicitHeight: compact ? 98 : 186

    function columnWidth(index, totalWidth) {
        const timeWidth = Math.max(104, Math.min(140, totalWidth * 0.115))
        const kindWidth = Math.max(58, Math.min(96, totalWidth * 0.07))
        const providerWidth = Math.max(72, Math.min(116, totalWidth * 0.095))
        const statusWidth = Math.max(64, Math.min(96, totalWidth * 0.08))
        const paramsWidth = Math.max(110, Math.min(268, totalWidth * 0.2))
        if (index === 0)
            return timeWidth
        if (index === 1)
            return kindWidth
        if (index === 2)
            return providerWidth
        if (index === 3)
            return paramsWidth
        if (index === 4)
            return statusWidth
        return Math.max(60, totalWidth - timeWidth - kindWidth - providerWidth - paramsWidth - statusWidth)
    }

    component CellText: Text {
        id: cellText

        property bool mono: false
        property bool emphasized: false

        height: parent.height
        verticalAlignment: Text.AlignVCenter
        color: Theme.body
        font.family: cellText.mono ? Theme.monoFamily : Theme.sansFamily
        font.pixelSize: cellText.mono ? Theme.fontCodeSmall : Theme.fontCaption
        font.weight: cellText.emphasized ? Font.Medium : Font.Normal
        elide: Text.ElideRight
        maximumLineCount: 1
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 24
            color: Theme.raised
            radius: 4

            Row {
                anchors.fill: parent
                anchors.leftMargin: 4
                anchors.rightMargin: 4
                spacing: 0

                CellText {
                    width: root.columnWidth(0, parent.width)
                    text: "更新时间"
                    color: Theme.muted
                }
                CellText {
                    width: root.columnWidth(1, parent.width)
                    text: "类型"
                    color: Theme.muted
                }
                CellText {
                    width: root.columnWidth(2, parent.width)
                    text: "提供方"
                    color: Theme.muted
                }
                CellText {
                    width: root.columnWidth(3, parent.width)
                    text: "参数"
                    color: Theme.muted
                }
                CellText {
                    width: root.columnWidth(4, parent.width)
                    text: "状态"
                    color: Theme.muted
                }
                CellText {
                    width: root.columnWidth(5, parent.width)
                    text: "提示 / 错误摘要"
                    color: Theme.muted
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 23

            ListView {
                id: taskView
                objectName: "taskList"
                anchors.fill: parent
                clip: true
                model: root.taskModel
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                reuseItems: true

                delegate: Item {
                    id: taskRow
                    required property int index
                    required property string time
                    required property string kind
                    required property string provider
                    required property string status
                    required property string summary
                    required property string rawStatus
                    required property string params

                    width: ListView.view ? ListView.view.width : 0
                    height: 23

                    Rectangle {
                        anchors.fill: parent
                        color: taskRow.index % 2 === 0 ? Theme.rowAlternate : "transparent"
                    }
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 1
                        color: Theme.divider
                        opacity: 0.55
                    }

                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: 4
                        anchors.rightMargin: 4
                        spacing: 0

                        CellText {
                            width: root.columnWidth(0, parent.width)
                            text: taskRow.time
                            color: Theme.code
                            mono: true
                        }
                        CellText {
                            width: root.columnWidth(1, parent.width)
                            text: taskRow.kind
                        }
                        CellText {
                            width: root.columnWidth(2, parent.width)
                            text: taskRow.provider
                        }
                        CellText {
                            id: paramsText
                            width: root.columnWidth(3, parent.width)
                            text: taskRow.params.length > 0 ? taskRow.params : "—"
                            color: Theme.muted

                            MouseArea {
                                id: paramsHover
                                anchors.fill: parent
                                acceptedButtons: Qt.NoButton
                                hoverEnabled: true
                            }
                            ToolTip.visible: paramsText.truncated && paramsHover.containsMouse
                            ToolTip.text: taskRow.params
                            ToolTip.delay: 450
                        }
                        CellText {
                            width: root.columnWidth(4, parent.width)
                            text: taskRow.status
                            color: Theme.taskStatusColor(taskRow.rawStatus)
                            emphasized: true
                        }
                        CellText {
                            id: summaryText
                            objectName: "taskSummaryText"
                            width: root.columnWidth(5, parent.width)
                            text: taskRow.summary.length > 0 ? taskRow.summary : "—"
                            color: taskRow.rawStatus === "failed" ? Theme.danger : Theme.muted

                            MouseArea {
                                id: summaryHover
                                anchors.fill: parent
                                acceptedButtons: Qt.NoButton
                                hoverEnabled: true
                            }
                            ToolTip.visible: summaryHover.containsMouse && summaryText.truncated
                            ToolTip.text: taskRow.summary
                            ToolTip.delay: 450
                        }
                    }
                }

                ScrollBar.vertical: ScrollBar {
                    id: taskScrollBar
                    policy: ScrollBar.AsNeeded
                    contentItem: Rectangle {
                        implicitWidth: 4
                        radius: 2
                        color: taskScrollBar.pressed ? Theme.brand : Theme.raised
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: taskView.count === 0
                text: root.emptyText
                color: Theme.muted
                font.family: Theme.sansFamily
                font.pixelSize: Theme.fontCaption
            }
        }
    }
}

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
    property var detailTask: null

    titleText: "最近任务"
    subtitle: noticeText || (compact ? "最近 8 条 · 当前视图 1 行" : "最近 8 条 · 单击摘要查看并复制完整内容")
    padding: 8
    headerHeight: 36
    implicitHeight: compact ? 98 : 186

    function columnWidth(index, totalWidth) {
        const timeWidth = Math.max(104, Math.min(140, totalWidth * 0.115))
        const kindWidth = Math.max(58, Math.min(96, totalWidth * 0.07))
        const providerWidth = Math.max(120, Math.min(200, totalWidth * 0.16))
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

    function openTaskDetail(index) {
        if (!root.taskModel || index < 0)
            return
        const task = root.taskModel.taskAt(index)
        if (!task || task.detail === undefined)
            return
        root.detailTask = task
        copiedTimer.stop()
        detailDialog.open()
    }

    function copyTaskDetail() {
        if (!root.taskModel || !root.detailTask || root.detailTask.detail.length === 0)
            return
        if (root.taskModel.copy_task_to_clipboard(Number(root.detailTask.index)))
            copiedTimer.restart()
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
                    text: "执行方 / 服务"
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
                                id: summaryArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: taskRow.summary.length > 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: root.openTaskDetail(taskRow.index)
                            }
                            ToolTip.visible: summaryArea.containsMouse
                            ToolTip.text: taskRow.summary.length > 0
                                          ? taskRow.summary + "\n\n单击查看完整内容并复制"
                                          : ""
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

    Timer {
        id: copiedTimer
        interval: 1500
        repeat: false
    }

    Dialog {
        id: detailDialog
        objectName: "taskDetailDialog"
        parent: Overlay.overlay
        x: parent ? Math.round((parent.width - width) / 2) : 0
        y: parent ? Math.round((parent.height - height) / 2) : 0
        width: 680
        padding: 24
        modal: true
        focus: true
        closePolicy: Popup.NoAutoClose
        standardButtons: Dialog.NoButton

        readonly property var task: root.detailTask || ({})
        readonly property bool hasDetail: task && task.detail !== undefined && task.detail.length > 0

        background: HudPanel {
            padding: 0
            cut: 16
            accent: detailDialog.task && detailDialog.task.rawStatus === "failed"
                    ? Theme.danger : Theme.brand
        }

        contentItem: ColumnLayout {
            implicitWidth: 632
            spacing: 12

            Keys.onEscapePressed: function(event) {
                event.accepted = true
                detailDialog.close()
            }

            Text {
                Layout.fillWidth: true
                text: detailDialog.task && detailDialog.task.rawStatus === "failed"
                      ? "TASK / ERROR DETAIL" : "TASK / DETAIL"
                color: detailDialog.task && detailDialog.task.rawStatus === "failed"
                       ? Theme.danger : Theme.brandText
                font.family: Theme.monoFamily
                font.pixelSize: Theme.fontMicro
                font.weight: Font.Medium
            }
            Text {
                Layout.fillWidth: true
                text: detailDialog.task && detailDialog.task.rawStatus === "failed"
                      ? "任务错误详情" : "任务详情"
                color: Theme.text
                font.family: Theme.sansFamily
                font.pixelSize: Theme.fontTitle
                font.weight: Font.DemiBold
            }
            Text {
                Layout.fillWidth: true
                text: {
                    const task = detailDialog.task
                    if (!task || task.time === undefined)
                        return ""
                    const parts = [task.time, task.kind, task.provider, task.status]
                    if (task.params && task.params.length > 0)
                        parts.push(task.params)
                    return parts.join(" · ")
                }
                color: Theme.muted
                font.family: Theme.monoFamily
                font.pixelSize: Theme.fontMicro
                elide: Text.ElideRight
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: Theme.divider
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 196
                color: Theme.inset
                border.color: Theme.divider
                border.width: 1
                radius: 4

                Flickable {
                    id: detailFlickable
                    anchors.fill: parent
                    anchors.margins: 10
                    clip: true
                    contentWidth: width
                    contentHeight: detailMessage.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds

                    TextEdit {
                        id: detailMessage
                        objectName: "taskDetailText"
                        width: detailFlickable.width
                        text: detailDialog.hasDetail ? String(detailDialog.task.detail) : "（无错误或提示内容）"
                        color: detailDialog.hasDetail ? Theme.body : Theme.muted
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
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 4
                spacing: 10

                Text {
                    objectName: "taskDetailCopyHint"
                    visible: copiedTimer.running
                    text: "已复制"
                    color: Theme.success
                    font.family: Theme.sansFamily
                    font.pixelSize: Theme.fontMicro
                }
                Item { Layout.fillWidth: true }

                HudButton {
                    objectName: "taskDetailCopyButton"
                    dense: true
                    text: "复制"
                    enabled: detailDialog.hasDetail
                    Layout.preferredWidth: 88
                    onClicked: root.copyTaskDetail()
                }
                HudButton {
                    objectName: "taskDetailCloseButton"
                    dense: true
                    variant: "primary"
                    text: "关闭"
                    Layout.preferredWidth: 88
                    onClicked: detailDialog.close()
                }
            }
        }

        onOpened: detailMessage.forceActiveFocus()
    }
}

pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "."
import "components"

ApplicationWindow {
    id: root

    property var draft
    property bool syncing: false

    width: 1120
    height: 820
    minimumWidth: 860
    minimumHeight: 600
    visible: false
    modality: Qt.ApplicationModal
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
    color: Theme.background
    title: draft && draft.firstRun ? "首次设置" : "设置"

    function syncFromDraft() {
        if (!draft)
            return
        syncing = true
        if (urlsField.text !== draft.urlsText)
            urlsField.text = draft.urlsText
        if (outputDirectory.text !== draft.outputDir)
            outputDirectory.text = draft.outputDir
        if (autoStartControl.checked !== draft.autoStart)
            autoStartControl.checked = draft.autoStart
        syncing = false
    }

    component ReadOnlyPath: RowLayout {
        id: pathRow

        property string label: ""
        property string value: ""

        spacing: 10
        Layout.fillWidth: true
        Layout.preferredHeight: 28

        Text {
            Layout.preferredWidth: root.width < 960 ? 112 : 140
            Layout.alignment: Qt.AlignVCenter
            text: pathRow.label
            color: Theme.muted
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontCaption
            elide: Text.ElideRight
        }
        TextField {
            Layout.fillWidth: true
            Layout.fillHeight: true
            readOnly: true
            text: pathRow.value
            selectByMouse: true
            color: Theme.code
            selectionColor: Theme.raised
            selectedTextColor: Theme.text
            font.family: Theme.monoFamily
            font.pixelSize: Theme.fontCodeSmall
            leftPadding: 8
            rightPadding: 8
            topPadding: 2
            bottomPadding: 2
            verticalAlignment: TextInput.AlignVCenter
            background: Rectangle {
                color: Theme.inset
                border.color: Theme.border
                border.width: 1
                radius: 4
            }
        }
    }

    FolderDialog {
        id: outputDirectoryDialog
        objectName: "outputDirectoryDialog"
        title: "选择生成目录"
        currentFolder: root.draft && root.draft.outputDir.length > 0
                       ? "file://" + root.draft.outputDir : ""
        onAccepted: {
            if (root.draft)
                root.draft.select_output_directory(selectedFolder)
        }
    }

    SciFiBackdrop {
        anchors.fill: parent
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.pageMargin
        anchors.rightMargin: Theme.pageMargin
        anchors.topMargin: 20
        anchors.bottomMargin: 20
        spacing: 12

        BrandBar {
            Layout.fillWidth: true
            Layout.preferredHeight: 64
            heading: "MINIMAX DESIGN / SETTINGS"
            subheading: "本地代理运行参数"
            versionText: "LOCAL CONFIG / 8787"
        }

        HudPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 300
            titleText: root.draft && root.draft.firstRun ? "首次设置" : "设置"
            subtitle: "LOCAL RUNTIME / READONLY RESOURCES"
            headerHeight: 64
            padding: 24
            cut: 20

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                ScrollView {
                    id: settingsScroll
                    objectName: "settingsScroll"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 100
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical.policy: ScrollBar.AsNeeded
                    ScrollBar.vertical.interactive: true

                    WheelHandler {
                        readonly property var flickable: settingsScroll.contentItem
                        target: settingsScroll
                        property: ""
                        onWheel: function(event) {
                            const delta = event.pixelDelta.y !== 0
                                          ? event.pixelDelta.y : event.angleDelta.y / 2
                            if (delta === 0)
                                return
                            const maximumY = Math.max(0, flickable.contentHeight - flickable.height)
                            flickable.contentY = Math.max(
                                0, Math.min(maximumY, flickable.contentY - delta))
                        }
                    }

                    ColumnLayout {
                        objectName: "settingsContent"
                        width: Math.max(0, settingsScroll.availableWidth)
                        spacing: 12

                        Item {
                            Layout.fillWidth: true
                            Layout.preferredHeight: introText.implicitHeight
                            Layout.bottomMargin: 2

                            Text {
                                id: introText
                                objectName: "settingsIntro"
                                width: parent.width
                                text: (root.draft && root.draft.loadWarning
                                       ? root.draft.loadWarning + "\n\n"
                                       : "")
                                      + (root.draft && root.draft.firstRun
                                         ? "首次使用：填写 ComfyUI 地址并选择输出目录，保存设置并启动代理后，再启动 MiniMax Design。\n"
                                         : "")
                                      + "地址每行一个，按顺序参与负载选择；保存后沿用原健康检查、预检和实例调度规则。"
                                color: root.draft && root.draft.loadWarning
                                       ? Theme.warning : Theme.muted
                                font.family: Theme.sansFamily
                                font.pixelSize: Theme.fontBody
                                lineHeight: 1.3
                                wrapMode: Text.Wrap
                            }
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: width >= 720 ? 2 : 1
                            columnSpacing: 12
                            rowSpacing: 12

                            HudPanel {
                                Layout.fillWidth: true
                                Layout.preferredWidth: 400
                                Layout.preferredHeight: 176
                                titleText: "01 / COMFYUI 服务地址"
                                subtitle: "ONE URL PER LINE"
                                headerHeight: 36
                                padding: 12
                                surface: Theme.background

                                ColumnLayout {
                                    anchors.fill: parent
                                    spacing: 8

                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 96
                                        color: Theme.inset
                                        border.color: urlsField.activeFocus ? Theme.brand : Theme.inputBorder
                                        border.width: 1
                                        radius: 6

                                        Rectangle {
                                            anchors.left: parent.left
                                            anchors.top: parent.top
                                            anchors.bottom: parent.bottom
                                            width: 3
                                            radius: 1.5
                                            color: Theme.brand
                                        }
                                        TextArea {
                                            id: urlsField
                                            objectName: "urlsField"
                                            anchors.fill: parent
                                            anchors.leftMargin: 14
                                            anchors.rightMargin: 10
                                            anchors.topMargin: 8
                                            anchors.bottomMargin: 8
                                            color: Theme.code
                                            font.family: Theme.monoFamily
                                            font.pixelSize: Theme.fontBody
                                            wrapMode: TextArea.NoWrap
                                            textFormat: TextEdit.PlainText
                                            selectByMouse: true
                                            persistentSelection: true
                                            selectionColor: Theme.raised
                                            selectedTextColor: Theme.text
                                            placeholderText: "http://127.0.0.1:8000"
                                            placeholderTextColor: Theme.disabledText
                                            background: null
                                            Keys.onTabPressed: outputDirectory.forceActiveFocus()
                                            Keys.onBacktabPressed: saveSettingsButton.forceActiveFocus()
                                            onTextEdited: {
                                                if (!root.syncing && root.draft)
                                                    root.draft.urlsText = text
                                            }
                                        }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        text: "每行一个实例 · HTTP(S) · 支持同端口多个工作流"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                }
                            }

                            HudPanel {
                                Layout.fillWidth: true
                                Layout.preferredWidth: 400
                                Layout.preferredHeight: 176
                                titleText: "02 / 生成目录与启动"
                                subtitle: "STORAGE & AUTOSTART"
                                headerHeight: 36
                                padding: 12
                                surface: Theme.background

                                ColumnLayout {
                                    anchors.fill: parent
                                    spacing: 10

                                    Text {
                                        Layout.fillWidth: true
                                        text: "生成文件目录"
                                        color: Theme.text
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                        font.weight: Font.Medium
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 32
                                        Layout.maximumHeight: 32
                                        spacing: 8

                                        TextField {
                                            id: outputDirectory
                                            objectName: "outputDirectoryField"
                                            Layout.fillWidth: true
                                            Layout.fillHeight: true
                                            color: Theme.code
                                            font.family: Theme.monoFamily
                                            font.pixelSize: Theme.fontCaption
                                            selectByMouse: true
                                            selectionColor: Theme.raised
                                            selectedTextColor: Theme.text
                                            placeholderText: "选择生成文件保存目录"
                                            placeholderTextColor: Theme.disabledText
                                            leftPadding: 10
                                            rightPadding: 10
                                            verticalAlignment: TextInput.AlignVCenter
                                            Keys.onTabPressed: browseButton.forceActiveFocus()
                                            Keys.onBacktabPressed: urlsField.forceActiveFocus()
                                            background: Rectangle {
                                                color: Theme.inset
                                                border.color: outputDirectory.activeFocus ? Theme.brand : Theme.inputBorder
                                                border.width: 1
                                                radius: 6
                                            }
                                            onTextEdited: {
                                                if (!root.syncing && root.draft)
                                                    root.draft.outputDir = text
                                            }
                                        }
                                        HudButton {
                                            id: browseButton
                                            objectName: "browseOutputDirectory"
                                            text: "浏览…"
                                            Layout.preferredWidth: 100
                                            Layout.fillHeight: true
                                            Keys.onTabPressed: autoStartControl.forceActiveFocus()
                                            Keys.onBacktabPressed: outputDirectory.forceActiveFocus()
                                            onClicked: outputDirectoryDialog.open()
                                        }
                                    }
                                    CheckBox {
                                        id: autoStartControl
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 34
                                        text: "控制台启动后自动启动或安全接管本实例代理"
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                        spacing: 8
                                        onToggled: {
                                            if (!root.syncing && root.draft)
                                                root.draft.autoStart = checked
                                        }

                                        indicator: Rectangle {
                                            implicitWidth: 20
                                            implicitHeight: 20
                                            x: 0
                                            y: Math.round((autoStartControl.height - height) / 2)
                                            radius: 5
                                            color: autoStartControl.checked ? Theme.raised : Theme.inset
                                            border.color: autoStartControl.activeFocus ? Theme.text
                                                  : (autoStartControl.checked ? Theme.brand : Theme.borderBright)
                                            border.width: autoStartControl.activeFocus ? 2 : 1

                                            Canvas {
                                                anchors.fill: parent
                                                anchors.margins: 3
                                                visible: autoStartControl.checked
                                                onVisibleChanged: requestPaint()
                                                Component.onCompleted: requestPaint()
                                                onPaint: {
                                                    const ctx = getContext("2d")
                                                    ctx.save()
                                                    ctx.clearRect(0, 0, width, height)
                                                    ctx.strokeStyle = Theme.brand
                                                    ctx.lineWidth = 2
                                                    ctx.lineCap = "round"
                                                    ctx.lineJoin = "round"
                                                    ctx.beginPath()
                                                    ctx.moveTo(width * 0.15, height * 0.52)
                                                    ctx.lineTo(width * 0.40, height * 0.76)
                                                    ctx.lineTo(width * 0.88, height * 0.18)
                                                    ctx.stroke()
                                                    ctx.restore()
                                                }
                                            }
                                        }
                                        contentItem: Text {
                                            text: autoStartControl.text
                                            color: Theme.body
                                            font: autoStartControl.font
                                            leftPadding: autoStartControl.indicator.width + autoStartControl.spacing
                                            verticalAlignment: Text.AlignVCenter
                                            wrapMode: Text.Wrap
                                            maximumLineCount: 2
                                            elide: Text.ElideRight
                                        }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        text: "自动启动只执行一次；安全接管前仍核验项目、实例与进程身份。"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                        }

                        HudPanel {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 164
                            titleText: "路径信息"
                            subtitle: "READONLY / USER OVERRIDE / WRITABLE DATA"
                            headerHeight: 36
                            padding: 12

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 4

                                ReadOnlyPath {
                                    label: "只读资源与模板"
                                    value: root.draft ? root.draft.resourceDir : ""
                                }
                                ReadOnlyPath {
                                    label: "应用数据目录"
                                    value: root.draft ? root.draft.dataDir : ""
                                }
                                ReadOnlyPath {
                                    label: "用户配置"
                                    value: root.draft ? root.draft.configPath : ""
                                }
                                Text {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    text: "生产模板保持只读；用户配置、任务数据库、日志与生成结果独立保存。"
                                    color: Theme.muted
                                    font.family: Theme.sansFamily
                                    font.pixelSize: Theme.fontMicro
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        HudPanel {
                            objectName: "connectionCheckPanel"
                            Layout.fillWidth: true
                            Layout.preferredHeight: 96
                            Layout.bottomMargin: 2
                            titleText: "连接检查"
                            subtitle: "PREFLIGHT / NO GENERATION"
                            headerHeight: 36
                            padding: 12

                            RowLayout {
                                anchors.fill: parent
                                spacing: 16

                                HudButton {
                                    text: root.draft && root.draft.checking ? "检查中…" : "检查 ComfyUI 连接"
                                    variant: "primary"
                                    busy: root.draft && root.draft.checking
                                    enabled: !root.draft.checking
                                    Layout.preferredWidth: 188
                                    Layout.preferredHeight: 32
                                    Layout.maximumHeight: 32
                                    Layout.alignment: Qt.AlignVCenter
                                    onClicked: root.draft.check()
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    spacing: 4

                                    Text {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        text: root.draft && root.draft.checkText.length > 0
                                              ? root.draft.checkText
                                              : "尚未检查；检查不会提交生成任务。"
                                        color: Theme.checkStateColor(root.draft ? root.draft.checkState : "idle")
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontBody
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 3
                                        elide: Text.ElideRight
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "逐地址检查 /system_stats；检查失败不会阻止保存。"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                        }
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 72

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: 1
                        color: Theme.divider
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.topMargin: 12
                        spacing: 12

                        Text {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            text: "配置仅用于本机控制台与代理；连接检查不会提交生成任务。"
                            color: Theme.muted
                            font.family: Theme.sansFamily
                            font.pixelSize: Theme.fontCaption
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                        HudButton {
                            text: "取消"
                            Layout.preferredWidth: 104
                            Layout.preferredHeight: 32
                            Layout.maximumHeight: 32
                            Layout.alignment: Qt.AlignVCenter
                            onClicked: root.draft.cancel()
                        }
                        HudButton {
                            id: saveSettingsButton
                            objectName: "saveSettingsButton"
                            text: "保存设置"
                            variant: "primary"
                            Layout.preferredWidth: 112
                            Layout.preferredHeight: 32
                            Layout.maximumHeight: 32
                            Layout.alignment: Qt.AlignVCenter
                            onClicked: root.draft.save()
                        }
                    }
                }
            }
        }
    }

    AppDialog {
        id: settingsMessage
        kind: "message"
    }

    Connections {
        target: root.draft

        function onFinished(saved) {
            root.hide()
        }
        function onMessageRequested(title, message, severity) {
            settingsMessage.title = title
            settingsMessage.message = message
            settingsMessage.severity = severity
            settingsMessage.open()
        }
        function onUrlsTextChanged() {
            if (!root.syncing && root.draft && urlsField.text !== root.draft.urlsText)
                urlsField.text = root.draft.urlsText
        }
        function onOutputDirChanged() {
            if (!root.syncing && root.draft && outputDirectory.text !== root.draft.outputDir)
                outputDirectory.text = root.draft.outputDir
        }
        function onAutoStartChanged() {
            if (!root.syncing && root.draft && autoStartControl.checked !== root.draft.autoStart)
                autoStartControl.checked = root.draft.autoStart
        }
    }

    onVisibleChanged: {
        if (visible) {
            syncFromDraft()
            Qt.callLater(function() { urlsField.forceActiveFocus() })
        }
    }
    Component.onCompleted: syncFromDraft()
    onClosing: function(close) {
        close.accepted = false
        draft.cancel()
    }
}

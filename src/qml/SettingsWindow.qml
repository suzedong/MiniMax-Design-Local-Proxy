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
    property bool catalogExpanded: false
    property bool catalogScrollPending: false

    width: 1120
    height: 900
    minimumWidth: 860
    minimumHeight: 600
    visible: false
    modality: Qt.ApplicationModal
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
    color: Theme.background
    title: draft && draft.firstRun ? "首次设置" : "设置"

    function focusTakeover(index) {
        const controls = [
            multiShotLocalControl,
            relightLocalControl,
            storyboardLocalControl,
            redrawLocalControl,
            eraseLocalControl,
            outpaintLocalControl,
            enhanceLocalControl,
            removeBackgroundLocalControl,
            panoramaLocalControl,
            layerLocalControl,
        ]
        if (index >= 0 && index < controls.length)
            controls[index].forceActiveFocus()
    }

    function syncTakeoverControls() {
        if (!draft)
            return
        const controls = [
            multiShotLocalControl,
            relightLocalControl,
            storyboardLocalControl,
            redrawLocalControl,
            eraseLocalControl,
            outpaintLocalControl,
            enhanceLocalControl,
            removeBackgroundLocalControl,
            panoramaLocalControl,
            layerLocalControl,
        ]
        const keys = [
            "multiShotLocal",
            "relightLocal",
            "storyboardLocal",
            "redrawLocal",
            "eraseLocal",
            "outpaintLocal",
            "enhanceLocal",
            "removeBackgroundLocal",
            "panoramaLocal",
            "layerLocal",
        ]
        for (let index = 0; index < controls.length; ++index) {
            const control = controls[index]
            const value = draft[keys[index]]
            if (control.checked !== value)
                control.checked = value
        }
    }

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
        if (telaEnabledControl.checked !== draft.telaEnabled)
            telaEnabledControl.checked = draft.telaEnabled
        if (telaImageEditControl.checked !== draft.telaImageEditEnabled)
            telaImageEditControl.checked = draft.telaImageEditEnabled
        if (telaUrlsField.text !== draft.telaUrlsText)
            telaUrlsField.text = draft.telaUrlsText
        if (telaModelField.text !== draft.telaModel)
            telaModelField.text = draft.telaModel
        syncTakeoverControls()
        syncing = false
    }

    function revealCatalogAfterLayout() {
        if (!catalogScrollPending || !catalogExpanded)
            return
        const flickable = settingsScroll.contentItem
        if (gatewayProfileCatalogPanel.y <= 0
                || gatewayProfileCatalogPanel.y + gatewayProfileCatalogPanel.height
                   > flickable.contentHeight) {
            return
        }
        const maximumY = Math.max(0, flickable.contentHeight - flickable.height)
        flickable.contentY = Math.max(
            0, Math.min(maximumY, gatewayProfileCatalogPanel.y - 12))
        catalogScrollPending = false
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

    component TakeoverSwitch: CheckBox {
        id: control

        property int index: 0
        property string draftKey: ""
        property var nextFocus: null
        property var previousFocus: null

        spacing: 4
        implicitHeight: 34
        font.family: Theme.sansFamily
        font.pixelSize: Theme.fontCaption

        Keys.onTabPressed: {
            if (nextFocus)
                nextFocus.forceActiveFocus()
            else if (index < 9)
                root.focusTakeover(index + 1)
            else
                saveSettingsButton.forceActiveFocus()
        }
        Keys.onBacktabPressed: {
            if (previousFocus)
                previousFocus.forceActiveFocus()
            else if (index > 0)
                root.focusTakeover(index - 1)
            else
                autoStartControl.forceActiveFocus()
        }

        onToggled: {
            if (!root.syncing && root.draft)
                root.draft[control.draftKey] = checked
        }

        indicator: Rectangle {
            implicitWidth: 20
            implicitHeight: 20
            x: 0
            y: Math.round((control.height - height) / 2)
            radius: 5
            color: control.checked ? Theme.raised : Theme.inset
            border.color: control.activeFocus ? Theme.text
                  : (control.checked ? Theme.brand : Theme.borderBright)
            border.width: control.activeFocus ? 2 : 1

            Canvas {
                anchors.fill: parent
                anchors.margins: 3
                visible: control.checked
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
            text: control.text
            color: Theme.body
            font: control.font
            leftPadding: control.indicator.width + control.spacing
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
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

    FileDialog {
        id: gatewayProfileDialog
        objectName: "gatewayProfileDialog"
        title: "选择 Design 网关版本档案"
        nameFilters: ["JSON 档案 (*.json)", "所有文件 (*)"]
        onAccepted: {
            if (root.draft)
                root.draft.preview_gateway_import(selectedFile)
        }
    }

    FileDialog {
        id: designPatchSaveDialog
        objectName: "designPatchSaveDialog"
        title: "保存完整已补丁 main.js"
        fileMode: FileDialog.SaveFile
        nameFilters: ["JavaScript 文件 (*.js)", "所有文件 (*)"]
        acceptLabel: "保存补丁"
        onAccepted: {
            if (root.draft)
                root.draft.export_design_patch(selectedFile)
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
                    onContentHeightChanged: root.revealCatalogAfterLayout()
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
                                Layout.preferredHeight: root.width >= 1000 ? 170 : 190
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
                                Layout.preferredHeight: root.width >= 1000 ? 170 : 190
                                titleText: "02 / 生成目录与启动"
                                subtitle: "STORAGE & AUTOSTART"
                                headerHeight: 36
                                padding: 12
                                surface: Theme.background

                                ColumnLayout {
                                    anchors.fill: parent
                                    spacing: 8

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
                                        Keys.onTabPressed: telaEnabledControl.forceActiveFocus()
                                        Keys.onBacktabPressed: browseButton.forceActiveFocus()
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
                            id: telaPanel
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.width >= 900 ? 190 : 260
                            titleText: "03 / TELA 本地图片"
                            subtitle: "T2I / REFERENCE EDIT / SEPARATE CAPACITY"
                            headerHeight: 36
                            padding: 12
                            surface: Theme.background

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 8

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 34
                                    spacing: 18

                                    TakeoverSwitch {
                                        id: telaEnabledControl
                                        objectName: "telaEnabledControl"
                                        index: -1
                                        draftKey: "telaEnabled"
                                        text: "启用 tela 普通文生图"
                                        previousFocus: autoStartControl
                                        nextFocus: telaImageEditControl
                                    }
                                    TakeoverSwitch {
                                        id: telaImageEditControl
                                        objectName: "telaImageEditControl"
                                        index: -1
                                        draftKey: "telaImageEditEnabled"
                                        text: "同时接管普通参考图编辑"
                                        previousFocus: telaEnabledControl
                                        nextFocus: telaUrlsField
                                    }
                                    Item { Layout.fillWidth: true }
                                }

                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: root.width >= 900 ? 2 : 1
                                    columnSpacing: 12
                                    rowSpacing: 8

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 1
                                        spacing: 6

                                        Text {
                                            text: "服务地址（每行一个节点）"
                                            color: Theme.body
                                            font.family: Theme.sansFamily
                                            font.pixelSize: Theme.fontCaption
                                            font.weight: Font.Medium
                                        }
                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: 58
                                            color: Theme.inset
                                            border.color: telaUrlsField.activeFocus ? Theme.brand : Theme.inputBorder
                                            border.width: 1
                                            radius: 6

                                            TextArea {
                                                id: telaUrlsField
                                                objectName: "telaUrlsField"
                                                anchors.fill: parent
                                                anchors.leftMargin: 10
                                                anchors.rightMargin: 8
                                                anchors.topMargin: 6
                                                anchors.bottomMargin: 6
                                                color: Theme.code
                                                font.family: Theme.monoFamily
                                                font.pixelSize: Theme.fontCaption
                                                wrapMode: TextArea.NoWrap
                                                textFormat: TextEdit.PlainText
                                                selectByMouse: true
                                                persistentSelection: true
                                                selectionColor: Theme.raised
                                                selectedTextColor: Theme.text
                                                placeholderText: "http://127.0.0.1:8765"
                                                placeholderTextColor: Theme.disabledText
                                                background: null
                                                Keys.onTabPressed: telaModelField.forceActiveFocus()
                                                Keys.onBacktabPressed: telaImageEditControl.forceActiveFocus()
                                                onTextEdited: {
                                                    if (!root.syncing && root.draft)
                                                        root.draft.telaUrlsText = text
                                                }
                                            }
                                        }
                                    }

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 1
                                        spacing: 6

                                        Text {
                                            text: "模型标识（GET /v1/models）"
                                            color: Theme.body
                                            font.family: Theme.sansFamily
                                            font.pixelSize: Theme.fontCaption
                                            font.weight: Font.Medium
                                        }
                                        TextField {
                                            id: telaModelField
                                            objectName: "telaModelField"
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: 34
                                            color: Theme.code
                                            font.family: Theme.monoFamily
                                            font.pixelSize: Theme.fontCaption
                                            selectByMouse: true
                                            selectionColor: Theme.raised
                                            selectedTextColor: Theme.text
                                            placeholderText: "minimax-h3-image-int4.safetensors"
                                            placeholderTextColor: Theme.disabledText
                                            leftPadding: 10
                                            rightPadding: 10
                                            verticalAlignment: TextInput.AlignVCenter
                                            Keys.onTabPressed: multiShotLocalControl.forceActiveFocus()
                                            Keys.onBacktabPressed: telaUrlsField.forceActiveFocus()
                                            background: Rectangle {
                                                color: Theme.inset
                                                border.color: telaModelField.activeFocus ? Theme.brand : Theme.inputBorder
                                                border.width: 1
                                                radius: 6
                                            }
                                            onTextEdited: {
                                                if (!root.syncing && root.draft)
                                                    root.draft.telaModel = text
                                            }
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: "编辑开关仅在总开关开启后生效；api_key、quant 与预检缓存仍由配置文件维护。tela 变更需重启代理。"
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
                        }

                        HudPanel {
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.width >= 1000 ? 118 : 220
                            titleText: "工具启动开关"
                            subtitle: "LOCAL TAKEOVER / CLOUD FALLBACK"
                            headerHeight: 36
                            padding: 12
                            surface: Theme.background

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 8

                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: root.width >= 1000 ? 10 : 3
                                    columnSpacing: 8
                                    rowSpacing: 4

                                    CheckBox {
                                        id: multiShotLocalControl
                                        objectName: "multiShotLocalControl"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                        text: "多角度"
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                        spacing: 4
                                        Keys.onTabPressed: relightLocalControl.forceActiveFocus()
                                        Keys.onBacktabPressed: telaModelField.forceActiveFocus()
                                        onToggled: {
                                            if (!root.syncing && root.draft)
                                                root.draft.multiShotLocal = checked
                                        }

                                        indicator: Rectangle {
                                            implicitWidth: 20
                                            implicitHeight: 20
                                            x: 0
                                            y: Math.round((multiShotLocalControl.height - height) / 2)
                                            radius: 5
                                            color: multiShotLocalControl.checked ? Theme.raised : Theme.inset
                                            border.color: multiShotLocalControl.activeFocus ? Theme.text
                                                  : (multiShotLocalControl.checked ? Theme.brand : Theme.borderBright)
                                            border.width: multiShotLocalControl.activeFocus ? 2 : 1

                                            Canvas {
                                                anchors.fill: parent
                                                anchors.margins: 3
                                                visible: multiShotLocalControl.checked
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
                                            text: multiShotLocalControl.text
                                            color: Theme.body
                                            font: multiShotLocalControl.font
                                            leftPadding: multiShotLocalControl.indicator.width + multiShotLocalControl.spacing
                                            verticalAlignment: Text.AlignVCenter
                                            wrapMode: Text.Wrap
                                            maximumLineCount: 2
                                            elide: Text.ElideRight
                                        }
                                    }
                                    CheckBox {
                                        id: relightLocalControl
                                        objectName: "relightLocalControl"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                        text: "重打光"
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                        spacing: 4
                                        Keys.onTabPressed: storyboardLocalControl.forceActiveFocus()
                                        Keys.onBacktabPressed: multiShotLocalControl.forceActiveFocus()
                                        onToggled: {
                                            if (!root.syncing && root.draft)
                                                root.draft.relightLocal = checked
                                        }

                                        indicator: Rectangle {
                                            implicitWidth: 20
                                            implicitHeight: 20
                                            x: 0
                                            y: Math.round((relightLocalControl.height - height) / 2)
                                            radius: 5
                                            color: relightLocalControl.checked ? Theme.raised : Theme.inset
                                            border.color: relightLocalControl.activeFocus ? Theme.text
                                                  : (relightLocalControl.checked ? Theme.brand : Theme.borderBright)
                                            border.width: relightLocalControl.activeFocus ? 2 : 1

                                            Canvas {
                                                anchors.fill: parent
                                                anchors.margins: 3
                                                visible: relightLocalControl.checked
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
                                            text: relightLocalControl.text
                                            color: Theme.body
                                            font: relightLocalControl.font
                                            leftPadding: relightLocalControl.indicator.width + relightLocalControl.spacing
                                            verticalAlignment: Text.AlignVCenter
                                            wrapMode: Text.Wrap
                                            maximumLineCount: 2
                                            elide: Text.ElideRight
                                        }
                                    }
                                    CheckBox {
                                        id: storyboardLocalControl
                                        objectName: "storyboardLocalControl"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                        text: "故事板"
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                        spacing: 4
                                        Keys.onTabPressed: redrawLocalControl.forceActiveFocus()
                                        Keys.onBacktabPressed: relightLocalControl.forceActiveFocus()
                                        onToggled: {
                                            if (!root.syncing && root.draft)
                                                root.draft.storyboardLocal = checked
                                        }

                                        indicator: Rectangle {
                                            implicitWidth: 20
                                            implicitHeight: 20
                                            x: 0
                                            y: Math.round((storyboardLocalControl.height - height) / 2)
                                            radius: 5
                                            color: storyboardLocalControl.checked ? Theme.raised : Theme.inset
                                            border.color: storyboardLocalControl.activeFocus ? Theme.text
                                                  : (storyboardLocalControl.checked ? Theme.brand : Theme.borderBright)
                                            border.width: storyboardLocalControl.activeFocus ? 2 : 1

                                            Canvas {
                                                anchors.fill: parent
                                                anchors.margins: 3
                                                visible: storyboardLocalControl.checked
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
                                            text: storyboardLocalControl.text
                                            color: Theme.body
                                            font: storyboardLocalControl.font
                                            leftPadding: storyboardLocalControl.indicator.width + storyboardLocalControl.spacing
                                            verticalAlignment: Text.AlignVCenter
                                            wrapMode: Text.Wrap
                                            maximumLineCount: 2
                                            elide: Text.ElideRight
                                        }
                                    }
                                    TakeoverSwitch {
                                        id: redrawLocalControl
                                        objectName: "redrawLocalControl"
                                        index: 3
                                        draftKey: "redrawLocal"
                                        text: "重绘"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                    }
                                    TakeoverSwitch {
                                        id: eraseLocalControl
                                        objectName: "eraseLocalControl"
                                        index: 4
                                        draftKey: "eraseLocal"
                                        text: "擦除"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                    }
                                    TakeoverSwitch {
                                        id: outpaintLocalControl
                                        objectName: "outpaintLocalControl"
                                        index: 5
                                        draftKey: "outpaintLocal"
                                        text: "扩图"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                    }
                                    TakeoverSwitch {
                                        id: enhanceLocalControl
                                        objectName: "enhanceLocalControl"
                                        index: 6
                                        draftKey: "enhanceLocal"
                                        text: "高清"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                    }
                                    TakeoverSwitch {
                                        id: removeBackgroundLocalControl
                                        objectName: "removeBackgroundLocalControl"
                                        index: 7
                                        draftKey: "removeBackgroundLocal"
                                        text: "去背景"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                    }
                                    TakeoverSwitch {
                                        id: panoramaLocalControl
                                        objectName: "panoramaLocalControl"
                                        index: 8
                                        draftKey: "panoramaLocal"
                                        text: "全景"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                    }
                                    TakeoverSwitch {
                                        id: layerLocalControl
                                        objectName: "layerLocalControl"
                                        index: 9
                                        draftKey: "layerLocal"
                                        text: "图层拆分"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        Layout.preferredWidth: 1
                                        Layout.preferredHeight: 34
                                    }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    text: "关闭后新任务走云端；故事板支持 2×2–5×5，按格数自动用 1K/2K/4K 一次出整张；有参考全景需先安装 Qwen-Image-2.1 与全景 LoRA。"
                                    color: Theme.muted
                                    font.family: Theme.sansFamily
                                    font.pixelSize: Theme.fontMicro
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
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

                        HudPanel {
                            id: gatewayProfileCatalogPanel
                            objectName: "gatewayProfileCatalogPanel"
                            visible: root.catalogExpanded
                            Layout.fillWidth: true
                            Layout.preferredHeight: 322
                            Layout.bottomMargin: 2
                            onYChanged: root.revealCatalogAfterLayout()
                            titleText: "04 / DESIGN 网关版本档案"
                            subtitle: "AUTOMATIC BUILD + HASH MATCHING"
                            headerHeight: 36
                            padding: 12
                            surface: Theme.background

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 8

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 28
                                    spacing: 10

                                    Text {
                                        Layout.fillWidth: true
                                        text: root.draft ? root.draft.gatewayProfileSummary : ""
                                        color: Theme.body
                                        font.family: Theme.monoFamily
                                        font.pixelSize: Theme.fontCaption
                                        elide: Text.ElideRight
                                    }
                                    HudButton {
                                        objectName: "refreshGatewayProfilesButton"
                                        text: "刷新目录"
                                        enabled: root.draft && !root.draft.gatewayImportBusy
                                                 && !root.draft.gatewayRemoveBusy
                                        Layout.preferredWidth: 92
                                        Layout.preferredHeight: 28
                                        onClicked: root.draft.refresh_gateway_profiles()
                                    }
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: root.draft && root.draft.gatewayProfileError.length > 0
                                    text: root.draft ? root.draft.gatewayProfileError : ""
                                    color: Theme.warning
                                    font.family: Theme.sansFamily
                                    font.pixelSize: Theme.fontMicro
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    Layout.minimumHeight: 132
                                    color: Theme.inset
                                    border.color: Theme.inputBorder
                                    border.width: 1
                                    radius: 5
                                    clip: true

                                    ListView {
                                        id: gatewayProfileList
                                        objectName: "gatewayProfileList"
                                        anchors.fill: parent
                                        anchors.margins: 1
                                        clip: true
                                        model: root.draft ? root.draft.gatewayProfiles : null
                                        boundsBehavior: Flickable.StopAtBounds
                                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                                        delegate: Rectangle {
                                            id: profileRow
                                            required property int index
                                            required property string platformLabel
                                            required property string version
                                            required property string build
                                            required property string transformId
                                            required property string originalSha256
                                            required property string patchedSha256
                                            required property string sourceLabel
                                            required property string managementLabel
                                            required property bool removable
                                            width: ListView.view.width
                                            height: 72
                                            color: profileRow.index % 2 === 0 ? "transparent" : Theme.background

                                            RowLayout {
                                                anchors.fill: parent
                                                anchors.leftMargin: 10
                                                anchors.rightMargin: 8
                                                anchors.topMargin: 7
                                                anchors.bottomMargin: 7
                                                spacing: 10

                                                ColumnLayout {
                                                    Layout.fillWidth: true
                                                    Layout.fillHeight: true
                                                    spacing: 2

                                                    RowLayout {
                                                        Layout.fillWidth: true
                                                        spacing: 8

                                                        Text {
                                                            text: profileRow.platformLabel + " / " + profileRow.version
                                                            color: Theme.text
                                                            font.family: Theme.sansFamily
                                                            font.pixelSize: Theme.fontCaption
                                                            font.weight: Font.Medium
                                                        }
                                                        Text {
                                                            Layout.fillWidth: true
                                                            text: "Build " + profileRow.build
                                                            color: Theme.muted
                                                            font.family: Theme.monoFamily
                                                            font.pixelSize: Theme.fontMicro
                                                            elide: Text.ElideRight
                                                        }
                                                        Text {
                                                            objectName: "gatewayProfileTransformText"
                                                            text: profileRow.transformId
                                                            color: Theme.muted
                                                            font.family: Theme.monoFamily
                                                            font.pixelSize: Theme.fontMicro
                                                            elide: Text.ElideRight
                                                        }
                                                        Text {
                                                            text: profileRow.sourceLabel
                                                            color: profileRow.removable ? Theme.brand : Theme.muted
                                                            font.family: Theme.sansFamily
                                                            font.pixelSize: Theme.fontMicro
                                                        }
                                                    }
                                                    Text {
                                                        Layout.fillWidth: true
                                                        text: "原版 " + profileRow.originalSha256
                                                        color: Theme.muted
                                                        font.family: Theme.monoFamily
                                                        font.pixelSize: Theme.fontMicro
                                                        elide: Text.ElideMiddle
                                                    }
                                                    Text {
                                                        Layout.fillWidth: true
                                                        text: "补丁 " + profileRow.patchedSha256
                                                        color: Theme.muted
                                                        font.family: Theme.monoFamily
                                                        font.pixelSize: Theme.fontMicro
                                                        elide: Text.ElideMiddle
                                                    }
                                                }

                                                HudButton {
                                                    objectName: "removeGatewayProfileButton"
                                                    text: profileRow.managementLabel
                                                    visible: profileRow.removable
                                                    enabled: root.draft && !root.draft.gatewayImportBusy
                                                             && !root.draft.gatewayRemoveBusy
                                                             && !root.draft.gatewayImportPending
                                                    Layout.preferredWidth: 92
                                                    Layout.preferredHeight: 28
                                                    onClicked: root.draft.request_gateway_profile_remove(profileRow.index)
                                                }
                                            }
                                        }
                                    }

                                    Text {
                                        anchors.centerIn: parent
                                        visible: !gatewayProfileList.count
                                        text: "没有可显示的档案"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                    }
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: "按当前安装 Build 与文件哈希自动匹配；移除本地条目不会修改 Design 或现有备份。"
                                    color: Theme.muted
                                    font.family: Theme.sansFamily
                                    font.pixelSize: Theme.fontMicro
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 2
                                }
                            }
                        }

                        HudPanel {
                            id: gatewayImportPanel
                            objectName: "gatewayImportPanel"
                            visible: root.draft && root.draft.gatewayImportPending
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.draft && root.draft.gatewayReplacePending ? 360 : 236
                            Layout.bottomMargin: 2
                            titleText: root.draft && root.draft.gatewayReplacePending
                                       ? "04 / 确认登记档案并替换当前安装"
                                       : root.draft && root.draft.gatewayImportReplaceInvalid
                                         ? "05 / 现有档案损坏 · 确认后整体替换"
                                         : "05 / DESIGN 网关档案预览"
                            subtitle: "REVIEW TARGET AND HASHES BEFORE ATOMIC WRITE"
                            headerHeight: 36
                            padding: 12
                            surface: Theme.background
                            accent: root.draft && (root.draft.gatewayImportReplaceInvalid
                                    || root.draft.gatewayReplacePending)
                                    ? Theme.warning : Theme.brand

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 8

                                ScrollView {
                                    id: gatewayImportScroll
                                    objectName: "gatewayImportScroll"
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    clip: true
                                    ScrollBar.horizontal.policy: ScrollBar.AsNeeded
                                    ScrollBar.vertical.policy: ScrollBar.AsNeeded

                                    TextArea {
                                        id: gatewayImportPreviewText
                                        objectName: "gatewayImportPreviewText"
                                        width: Math.max(0, gatewayImportScroll.availableWidth)
                                        readOnly: true
                                        selectByMouse: true
                                        text: root.draft ? root.draft.gatewayImportPreviewText : ""
                                        color: root.draft && root.draft.gatewayImportReplaceInvalid
                                               ? Theme.warning : Theme.code
                                        font.family: Theme.monoFamily
                                        font.pixelSize: Theme.fontCodeSmall
                                        wrapMode: TextArea.Wrap
                                        background: Rectangle {
                                            color: Theme.inset
                                            border.color: root.draft && root.draft.gatewayImportReplaceInvalid
                                                          ? Theme.warning : Theme.border
                                            border.width: 1
                                            radius: 4
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 32
                                    spacing: 10

                                    Text {
                                        Layout.fillWidth: true
                                        text: root.draft && root.draft.gatewayImportBusy
                                              ? "正在等待后台操作…"
                                              : root.draft && root.draft.gatewayReplacePending
                                                ? "确认后先登记档案，再备份、原子替换并回读校验。"
                                                : "确认后才会写入用户档案；写入后强制重新检测网关。"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        elide: Text.ElideRight
                                    }
                                    HudButton {
                                        objectName: "cancelGatewayImportButton"
                                        text: "取消预览"
                                        enabled: root.draft && !root.draft.gatewayImportBusy
                                        Layout.preferredWidth: 104
                                        Layout.preferredHeight: 32
                                        onClicked: root.draft.cancel_gateway_import()
                                    }
                                    HudButton {
                                        objectName: "confirmGatewayImportButton"
                                        text: root.draft && root.draft.gatewayReplacePending
                                              ? "登记并替换"
                                              : root.draft && root.draft.gatewayImportReplaceInvalid
                                                ? "确认替换并写入" : "确认写入"
                                        variant: "primary"
                                        busy: root.draft && root.draft.gatewayImportBusy
                                        enabled: root.draft && !root.draft.gatewayImportBusy
                                        Layout.preferredWidth: 148
                                        Layout.preferredHeight: 32
                                        onClicked: root.draft.confirm_gateway_import()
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
                            visible: root.width >= 1000
                            text: "配置仅用于本机控制台与代理；补丁工具只处理当前发现的官方原版网关。"
                            color: Theme.muted
                            font.family: Theme.sansFamily
                            font.pixelSize: Theme.fontCaption
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                        HudButton {
                            objectName: "exportDesignPatchButton"
                            text: root.draft && root.draft.gatewayBusyAction === "export_design_patch"
                                  ? "生成中…" : "生成补丁文件"
                            busy: root.draft && root.draft.gatewayBusyAction === "export_design_patch"
                            enabled: root.draft && !root.draft.gatewayImportBusy
                                     && !root.draft.gatewayRemoveBusy
                                     && !root.draft.gatewayRemovePending
                                     && !root.draft.gatewayImportPending
                            Layout.preferredWidth: 124
                            Layout.preferredHeight: 32
                            Layout.maximumHeight: 32
                            Layout.alignment: Qt.AlignVCenter
                            onClicked: {
                                designPatchSaveDialog.currentFile = root.draft.default_design_patch_url()
                                designPatchSaveDialog.open()
                            }
                        }
                        HudButton {
                            objectName: "replaceDesignPatchButton"
                            text: root.draft && root.draft.gatewayBusyAction === "prepare_design_patch"
                                  ? "准备中…"
                                  : root.draft && root.draft.gatewayBusyAction === "replace_design_patch"
                                    ? "替换中…" : "替换当前安装"
                            busy: root.draft && (root.draft.gatewayBusyAction === "prepare_design_patch"
                                  || root.draft.gatewayBusyAction === "replace_design_patch")
                            enabled: root.draft && !root.draft.gatewayImportBusy
                                     && !root.draft.gatewayRemoveBusy
                                     && !root.draft.gatewayRemovePending
                                     && !root.draft.gatewayImportPending
                            Layout.preferredWidth: 124
                            Layout.preferredHeight: 32
                            Layout.maximumHeight: 32
                            Layout.alignment: Qt.AlignVCenter
                            onClicked: root.draft.prepare_design_patch_replace()
                        }
                        HudButton {
                            objectName: "toggleGatewayProfileCatalogButton"
                            text: root.catalogExpanded ? "收起档案目录" : "档案目录"
                            enabled: root.draft && !root.draft.gatewayRemoveBusy
                            Layout.preferredWidth: 112
                            Layout.preferredHeight: 32
                            Layout.maximumHeight: 32
                            Layout.alignment: Qt.AlignVCenter
                            onClicked: {
                                root.catalogExpanded = !root.catalogExpanded
                                root.catalogScrollPending = root.catalogExpanded
                                if (root.catalogExpanded) {
                                    if (root.draft)
                                        root.draft.refresh_gateway_profiles()
                                    root.revealCatalogAfterLayout()
                                }
                            }
                        }
                        HudButton {
                            objectName: "selectGatewayProfileButton"
                            text: root.draft && root.draft.gatewayImportBusy
                                  ? "正在导入…" : "导入网关档案…"
                            enabled: root.draft && !root.draft.gatewayImportBusy
                                     && !root.draft.gatewayRemoveBusy
                                     && !root.draft.gatewayRemovePending
                            Layout.preferredWidth: 144
                            Layout.preferredHeight: 32
                            Layout.maximumHeight: 32
                            Layout.alignment: Qt.AlignVCenter
                            onClicked: gatewayProfileDialog.open()
                        }
                        HudButton {
                            text: "取消"
                            enabled: root.draft && !root.draft.gatewayImportBusy
                                     && !root.draft.gatewayRemoveBusy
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
                            enabled: root.draft && !root.draft.gatewayImportBusy
                                     && !root.draft.gatewayRemoveBusy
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
        objectName: "settingsMessageDialog"
        kind: "message"
        onDecision: function(result) {
            if (root.draft)
                root.draft.settings_message_closed()
        }
    }

    AppDialog {
        id: configRebuildDialog
        objectName: "configRebuildDialog"
        kind: "rebuild_config"
        severity: "warning"
        onDecision: function(result) {
            if (!root.draft)
                return
            if (result === "confirm")
                root.draft.confirm_config_rebuild()
            else
                root.draft.cancel_config_rebuild()
        }
    }

    AppDialog {
        id: gatewayRemoveDialog
        objectName: "gatewayRemoveDialog"
        kind: "remove_profile"
        severity: "warning"
        onDecision: function(result) {
            if (!root.draft)
                return
            if (result === "confirm")
                root.draft.confirm_gateway_profile_remove()
            else
                root.draft.cancel_gateway_profile_remove()
        }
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
        function onGatewayRemoveConfirmationRequested(title, message) {
            gatewayRemoveDialog.title = title
            gatewayRemoveDialog.message = message
            gatewayRemoveDialog.open()
        }
        function onConfigRebuildConfirmationRequested(title, message) {
            configRebuildDialog.title = title
            configRebuildDialog.message = message
            configRebuildDialog.open()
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
        function onTelaEnabledChanged() {
            if (!root.syncing && root.draft
                    && telaEnabledControl.checked !== root.draft.telaEnabled)
                telaEnabledControl.checked = root.draft.telaEnabled
        }
        function onTelaImageEditEnabledChanged() {
            if (!root.syncing && root.draft
                    && telaImageEditControl.checked !== root.draft.telaImageEditEnabled)
                telaImageEditControl.checked = root.draft.telaImageEditEnabled
        }
        function onTelaUrlsTextChanged() {
            if (!root.syncing && root.draft && telaUrlsField.text !== root.draft.telaUrlsText)
                telaUrlsField.text = root.draft.telaUrlsText
        }
        function onTelaModelChanged() {
            if (!root.syncing && root.draft && telaModelField.text !== root.draft.telaModel)
                telaModelField.text = root.draft.telaModel
        }
        function onMultiShotLocalChanged() {
            if (!root.syncing && root.draft
                    && multiShotLocalControl.checked !== root.draft.multiShotLocal)
                multiShotLocalControl.checked = root.draft.multiShotLocal
        }
        function onRelightLocalChanged() {
            if (!root.syncing && root.draft
                    && relightLocalControl.checked !== root.draft.relightLocal)
                relightLocalControl.checked = root.draft.relightLocal
        }
        function onStoryboardLocalChanged() {
            if (!root.syncing && root.draft
                    && storyboardLocalControl.checked !== root.draft.storyboardLocal)
                storyboardLocalControl.checked = root.draft.storyboardLocal
        }
        function onRedrawLocalChanged() {
            if (!root.syncing && root.draft
                    && redrawLocalControl.checked !== root.draft.redrawLocal)
                redrawLocalControl.checked = root.draft.redrawLocal
        }
        function onEraseLocalChanged() {
            if (!root.syncing && root.draft
                    && eraseLocalControl.checked !== root.draft.eraseLocal)
                eraseLocalControl.checked = root.draft.eraseLocal
        }
        function onOutpaintLocalChanged() {
            if (!root.syncing && root.draft
                    && outpaintLocalControl.checked !== root.draft.outpaintLocal)
                outpaintLocalControl.checked = root.draft.outpaintLocal
        }
        function onEnhanceLocalChanged() {
            if (!root.syncing && root.draft
                    && enhanceLocalControl.checked !== root.draft.enhanceLocal)
                enhanceLocalControl.checked = root.draft.enhanceLocal
        }
        function onRemoveBackgroundLocalChanged() {
            if (!root.syncing && root.draft
                    && removeBackgroundLocalControl.checked !== root.draft.removeBackgroundLocal)
                removeBackgroundLocalControl.checked = root.draft.removeBackgroundLocal
        }
        function onPanoramaLocalChanged() {
            if (!root.syncing && root.draft
                    && panoramaLocalControl.checked !== root.draft.panoramaLocal)
                panoramaLocalControl.checked = root.draft.panoramaLocal
        }
        function onLayerLocalChanged() {
            if (!root.syncing && root.draft
                    && layerLocalControl.checked !== root.draft.layerLocal)
                layerLocalControl.checked = root.draft.layerLocal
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

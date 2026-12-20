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
    property string currentTab: "comfy"
    property var baseline: ({})
    property bool baselineReady: false

    readonly property bool onGatewayTab: currentTab === "gateway"
    readonly property bool comfyDirty: baselineReady && !!draft
                                      && draft.urlsText !== baseline.urlsText
    readonly property bool telaDirty: baselineReady && !!draft
                                     && (draft.telaEnabled !== baseline.telaEnabled
                                         || draft.telaRootDir !== baseline.telaRootDir
                                         || draft.telaMode !== baseline.telaMode)
    readonly property bool proxyDirty: baselineReady && !!draft
                                      && (draft.outputDir !== baseline.outputDir
                                          || draft.autoStart !== baseline.autoStart
                                          || draft.multiShotLocal !== baseline.multiShotLocal
                                          || draft.relightLocal !== baseline.relightLocal
                                          || draft.storyboardLocal !== baseline.storyboardLocal
                                          || draft.redrawLocal !== baseline.redrawLocal
                                          || draft.eraseLocal !== baseline.eraseLocal
                                          || draft.outpaintLocal !== baseline.outpaintLocal
                                          || draft.enhanceLocal !== baseline.enhanceLocal
                                          || draft.removeBackgroundLocal !== baseline.removeBackgroundLocal
                                          || draft.panoramaLocal !== baseline.panoramaLocal
                                          || draft.layerLocal !== baseline.layerLocal)
    readonly property bool anyDirty: comfyDirty || telaDirty || proxyDirty

    width: 1120
    height: 900
    minimumWidth: 860
    minimumHeight: 600
    visible: false
    modality: Qt.ApplicationModal
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
    color: Theme.background
    title: draft && draft.firstRun ? "首次设置" : "设置"

    function selectTab(key) {
        if (currentTab === key)
            return
        currentTab = key
        const flickable = settingsScroll.contentItem
        if (flickable)
            flickable.contentY = 0
    }

    function captureBaseline() {
        if (!draft) {
            baseline = ({})
            baselineReady = false
            return
        }
        baseline = {
            urlsText: draft.urlsText,
            outputDir: draft.outputDir,
            autoStart: draft.autoStart,
            multiShotLocal: draft.multiShotLocal,
            relightLocal: draft.relightLocal,
            storyboardLocal: draft.storyboardLocal,
            redrawLocal: draft.redrawLocal,
            eraseLocal: draft.eraseLocal,
            outpaintLocal: draft.outpaintLocal,
            enhanceLocal: draft.enhanceLocal,
            removeBackgroundLocal: draft.removeBackgroundLocal,
            panoramaLocal: draft.panoramaLocal,
            layerLocal: draft.layerLocal,
            telaEnabled: draft.telaEnabled,
            telaRootDir: draft.telaRootDir,
            telaMode: draft.telaMode,
        }
        baselineReady = true
    }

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
        if (telaRootDirField.text !== draft.telaRootDir)
            telaRootDirField.text = draft.telaRootDir
        syncTakeoverControls()
        syncing = false
        captureBaseline()
    }

    function revealCatalogAfterLayout() {
        if (!catalogScrollPending || !catalogExpanded)
            return
        const flickable = settingsScroll.contentItem
        const top = gatewayProfileCatalogPanel.mapToItem(flickable, 0, 0).y
        if (!Number.isFinite(top) || top <= 0
                || top + gatewayProfileCatalogPanel.height > flickable.contentHeight) {
            return
        }
        const maximumY = Math.max(0, flickable.contentHeight - flickable.height)
        flickable.contentY = Math.max(0, Math.min(maximumY, top - 12))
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

    component SettingsTabButton: Item {
        id: tab

        property string key: ""
        property string label: ""
        property bool active: false
        property bool dot: false
        property int minimumWidth: 96

        signal clicked()

        onActiveChanged: tabCanvas.requestPaint()

        implicitWidth: Math.max(minimumWidth, tabLabel.implicitWidth + 44)
        implicitHeight: 40
        Layout.preferredHeight: 40
        Layout.maximumHeight: 40

        Canvas {
            id: tabCanvas
            anchors.fill: parent
            anchors.margins: -4
            antialiasing: true
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            Component.onCompleted: requestPaint()

            onPaint: {
                const ctx = getContext("2d")
                const w = width
                const h = height
                if (w < 11 || h < 11)
                    return
                ctx.save()
                ctx.clearRect(0, 0, w, h)
                const x = 4.5
                const y = 4.5
                const cut = 8
                const right = w - 4.5
                const bottom = h - 4.5
                ctx.beginPath()
                ctx.moveTo(x + cut, y)
                ctx.lineTo(right - cut, y)
                ctx.lineTo(right, y + cut)
                ctx.lineTo(right, bottom - cut)
                ctx.lineTo(right - cut, bottom)
                ctx.lineTo(x + cut, bottom)
                ctx.lineTo(x, bottom - cut)
                ctx.lineTo(x, y + cut)
                ctx.closePath()

                if (tab.active) {
                    ctx.shadowColor = "#9936F1FF"
                    ctx.shadowBlur = 6
                }
                ctx.fillStyle = tab.active ? "#0C3342" : "#0A1725"
                ctx.fill()
                ctx.shadowBlur = 0
                ctx.shadowColor = "transparent"
                ctx.strokeStyle = tab.active ? Theme.brand : Theme.border
                ctx.lineWidth = 1
                ctx.stroke()
                ctx.restore()
            }
        }
        Rectangle {
            visible: tab.active
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 1
            width: Math.max(0, tab.width - 32)
            height: 2
            radius: 1
            color: Theme.brand
        }
        Text {
            id: tabLabel
            anchors.centerIn: parent
            text: tab.label
            color: tab.active ? Theme.brandText : Theme.muted
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontBody
            font.weight: tab.active ? Font.DemiBold : Font.Medium
        }
        Rectangle {
            visible: tab.dot
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.topMargin: 7
            anchors.rightMargin: 9
            width: 7
            height: 7
            radius: 3.5
            color: Theme.accent
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: tab.clicked()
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
            subheading: "本地代理运行参数与网关档案"
            versionText: "LOCAL CONFIG / 8787"
        }

        HudPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 300
            titleText: root.draft && root.draft.firstRun ? "首次设置" : "设置"
            subtitle: "LOCAL RUNTIME / TABBED SETTINGS"
            headerHeight: 64
            headerDivider: false
            padding: 24
            cut: 20

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                RowLayout {
                    objectName: "settingsTabBar"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 40
                    Layout.bottomMargin: 8
                    spacing: 10

                    SettingsTabButton {
                        objectName: "settingsTabComfyui"
                        key: "comfy"
                        label: "ComfyUI"
                        minimumWidth: 136
                        active: root.currentTab === "comfy"
                        dot: root.comfyDirty
                        onClicked: root.selectTab("comfy")
                    }
                    SettingsTabButton {
                        objectName: "settingsTabTela"
                        key: "tela"
                        label: "tela"
                        minimumWidth: 102
                        active: root.currentTab === "tela"
                        dot: root.telaDirty
                        onClicked: root.selectTab("tela")
                    }
                    SettingsTabButton {
                        objectName: "settingsTabProxy"
                        key: "proxy"
                        label: "本代理"
                        minimumWidth: 124
                        active: root.currentTab === "proxy"
                        dot: root.proxyDirty
                        onClicked: root.selectTab("proxy")
                    }
                    SettingsTabButton {
                        objectName: "settingsTabGateway"
                        key: "gateway"
                        label: "Design 网关"
                        minimumWidth: 164
                        active: root.currentTab === "gateway"
                        onClicked: root.selectTab("gateway")
                    }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        visible: root.width >= 1000
                        Layout.preferredWidth: 244
                        Layout.preferredHeight: 28
                        radius: 14
                        color: Theme.inset
                        border.color: Theme.inputBorder
                        border.width: 1
                        Text {
                            objectName: "settingsModeHint"
                            anchors.centerIn: parent
                            text: root.onGatewayTab
                                  ? "即时生效 · 不参与保存"
                                  : "草稿模式 · 保存后生效"
                            color: root.onGatewayTab ? Theme.brandText : Theme.body
                            font.family: Theme.sansFamily
                            font.pixelSize: Theme.fontCodeSmall
                            font.weight: Font.Medium
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    Layout.bottomMargin: 12
                    color: Theme.divider
                }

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

                        // ---------------- Tab: ComfyUI ----------------
                        ColumnLayout {
                            id: comfyTabContent
                            objectName: "settingsTabContentComfyui"
                            visible: root.currentTab === "comfy"
                            Layout.fillWidth: true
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

                            HudPanel {
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.width >= 1000 ? 212 : 232
                                titleText: "ComfyUI 服务地址"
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
                                            Keys.onTabPressed: connectionCheckButton.forceActiveFocus()
                                            Keys.onBacktabPressed: saveSettingsButton.forceActiveFocus()
                                            onTextEdited: {
                                                if (!root.syncing && root.draft)
                                                    root.draft.urlsText = text
                                            }
                                        }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "每行一个实例 · HTTP(S) · 支持同端口多个工作流"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontCaption
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "地址变更保存后如代理在线，会询问是否安全重启代理。"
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
                                objectName: "connectionCheckPanel"
                                Layout.fillWidth: true
                                Layout.preferredHeight: 104
                                titleText: "连接检查"
                                subtitle: "PREFLIGHT / NO GENERATION"
                                headerHeight: 36
                                padding: 12

                                RowLayout {
                                    anchors.fill: parent
                                    spacing: 16

                                    HudButton {
                                        id: connectionCheckButton
                                        objectName: "connectionCheckButton"
                                        text: root.draft && root.draft.checking ? "检查中…" : "检查 ComfyUI 连接"
                                        variant: "primary"
                                        busy: root.draft && root.draft.checking
                                        enabled: !root.draft.checking
                                        Layout.preferredWidth: 188
                                        Layout.preferredHeight: 32
                                        Layout.maximumHeight: 32
                                        Layout.alignment: Qt.AlignVCenter
                                        Keys.onTabPressed: saveSettingsButton.forceActiveFocus()
                                        Keys.onBacktabPressed: urlsField.forceActiveFocus()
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
                                            text: "逐地址检查 /system_stats；检查失败不会阻止保存；检查即时执行，不写入草稿。"
                                            color: Theme.muted
                                            font.family: Theme.sansFamily
                                            font.pixelSize: Theme.fontMicro
                                            elide: Text.ElideRight
                                        }
                                    }
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                Layout.leftMargin: 2
                                text: "连接检查使用当前草稿中的地址，不要求先保存。"
                                color: Theme.muted
                                font.family: Theme.sansFamily
                                font.pixelSize: Theme.fontMicro
                                elide: Text.ElideRight
                            }
                        }

                        // ---------------- Tab: tela ----------------
                        ColumnLayout {
                            id: telaTabContent
                            objectName: "settingsTabContentTela"
                            visible: root.currentTab === "tela"
                            Layout.fillWidth: true
                            spacing: 12

                            Text {
                                Layout.fillWidth: true
                                text: "tela 由控制台托管：指定 Tela-H3-Studio 根目录，代理按需启动 tela serve；常驻模式可选，启动前提示显存风险，并与 Tela-H3-Studio 互斥。"
                                color: Theme.muted
                                font.family: Theme.sansFamily
                                font.pixelSize: Theme.fontBody
                                lineHeight: 1.3
                                wrapMode: Text.Wrap
                            }

                            HudPanel {
                                id: telaPanel
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.width >= 900 ? 330 : 460
                                titleText: "TELA 本地服务"
                                subtitle: "LOCAL SERVICE / MUTUAL EXCLUSION"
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
                                            text: "允许本代理在兜底时使用 tela"
                                            previousFocus: saveSettingsButton
                                            nextFocus: telaRootDirField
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
                                                text: "Tela-H3-Studio 根目录"
                                                color: Theme.body
                                                font.family: Theme.sansFamily
                                                font.pixelSize: Theme.fontCaption
                                                font.weight: Font.Medium
                                            }
                                            TextField {
                                                id: telaRootDirField
                                                objectName: "telaRootDirField"
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: 34
                                                color: Theme.code
                                                font.family: Theme.monoFamily
                                                font.pixelSize: Theme.fontCaption
                                                selectByMouse: true
                                                selectionColor: Theme.raised
                                                selectedTextColor: Theme.text
                                                placeholderText: "留空自动探测 · 例：D:\\Tela-H3-Studio-v0.4.11"
                                                placeholderTextColor: Theme.disabledText
                                                leftPadding: 10
                                                rightPadding: 10
                                                verticalAlignment: TextInput.AlignVCenter
                                                Keys.onTabPressed: telaModeDemandButton.forceActiveFocus()
                                                Keys.onBacktabPressed: telaEnabledControl.forceActiveFocus()
                                                background: Rectangle {
                                                    color: Theme.inset
                                                    border.color: telaRootDirField.activeFocus ? Theme.brand : Theme.inputBorder
                                                    border.width: 1
                                                    radius: 6
                                                }
                                                onTextEdited: {
                                                    if (!root.syncing && root.draft)
                                                        root.draft.telaRootDir = text
                                                }
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                text: "只读 studio_config.json 的 models_dir；tela serve 固定 127.0.0.1:8765，复用同目录 bin/tela.exe。"
                                                color: Theme.muted
                                                font.family: Theme.sansFamily
                                                font.pixelSize: Theme.fontMicro
                                                wrapMode: Text.Wrap
                                                maximumLineCount: 2
                                                elide: Text.ElideRight
                                            }
                                        }

                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            Layout.preferredWidth: 1
                                            spacing: 6

                                            Text {
                                                text: "启动模式"
                                                color: Theme.body
                                                font.family: Theme.sansFamily
                                                font.pixelSize: Theme.fontCaption
                                                font.weight: Font.Medium
                                            }
                                            RowLayout {
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: 34
                                                spacing: 8

                                                HudButton {
                                                    id: telaModeDemandButton
                                                    objectName: "telaModeDemandButton"
                                                    text: "按需启动（推荐）"
                                                    dense: true
                                                    variant: root.draft && root.draft.telaMode === "on_demand"
                                                             ? "primary" : "ghost"
                                                    Layout.fillWidth: true
                                                    Layout.preferredHeight: 34
                                                    Keys.onTabPressed: telaModeResidentButton.forceActiveFocus()
                                                    Keys.onBacktabPressed: telaRootDirField.forceActiveFocus()
                                                    onClicked: {
                                                        if (root.draft)
                                                            root.draft.request_tela_mode("on_demand")
                                                    }
                                                }
                                                HudButton {
                                                    id: telaModeResidentButton
                                                    objectName: "telaModeResidentButton"
                                                    text: "常驻服务（占用显存）"
                                                    dense: true
                                                    variant: root.draft && root.draft.telaMode === "resident"
                                                             ? "primary" : "ghost"
                                                    Layout.fillWidth: true
                                                    Layout.preferredHeight: 34
                                                    Keys.onTabPressed: telaServiceStartButton.forceActiveFocus()
                                                    Keys.onBacktabPressed: telaModeDemandButton.forceActiveFocus()
                                                    onClicked: {
                                                        if (root.draft)
                                                            root.draft.request_tela_mode("resident")
                                                    }
                                                }
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                text: "按需启动仅在任务需要 tela 兜底时拉起；常驻服务保持就绪但空闲时仍占用显存。"
                                                color: Theme.muted
                                                font.family: Theme.sansFamily
                                                font.pixelSize: Theme.fontMicro
                                                wrapMode: Text.Wrap
                                                maximumLineCount: 2
                                                elide: Text.ElideRight
                                            }
                                        }
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8

                                        Text {
                                            text: "服务状态"
                                            color: Theme.muted
                                            font.family: Theme.sansFamily
                                            font.pixelSize: Theme.fontCaption
                                        }
                                        Text {
                                            objectName: "telaServiceStatusText"
                                            Layout.fillWidth: true
                                            text: controller.telaServiceStatusText
                                            color: controller.telaServiceState === "error"
                                                   ? Theme.warning
                                                   : (controller.telaServiceState === "conflict"
                                                      ? Theme.accent : Theme.body)
                                            font.family: Theme.monoFamily
                                            font.pixelSize: Theme.fontCaption
                                            elide: Text.ElideRight
                                        }
                                    }
                                    Text {
                                        objectName: "telaServiceDetail"
                                        Layout.fillWidth: true
                                        visible: text.length > 0
                                        text: controller.telaServiceDetail
                                        color: Theme.muted
                                        font.family: Theme.monoFamily
                                        font.pixelSize: Theme.fontMicro
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        objectName: "telaServiceOfflineHint"
                                        Layout.fillWidth: true
                                        visible: !controller.proxyOnline
                                        text: "本地代理未运行，服务按钮暂不可用：tela 服务由代理进程托管，请先在主窗口点击“启动代理”，再打开此页启停或检查。"
                                        color: Theme.warning
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        wrapMode: Text.Wrap
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 32
                                        spacing: 8

                                        HudButton {
                                            id: telaServiceStartButton
                                            objectName: "telaServiceStartButton"
                                            text: "启动服务"
                                            dense: true
                                            enabled: controller.proxyOnline && !controller.telaServiceBusy
                                                     && controller.telaServiceState !== "starting"
                                                     && controller.telaServiceState !== "ready"
                                            Layout.preferredWidth: 96
                                            Layout.preferredHeight: 32
                                            onClicked: controller.telaServiceStart()
                                        }
                                        HudButton {
                                            objectName: "telaServiceStopButton"
                                            text: "停止服务"
                                            dense: true
                                            enabled: controller.proxyOnline && !controller.telaServiceBusy
                                            Layout.preferredWidth: 96
                                            Layout.preferredHeight: 32
                                            onClicked: controller.telaServiceStop()
                                        }
                                        HudButton {
                                            objectName: "telaServiceRestartButton"
                                            text: "重启服务"
                                            dense: true
                                            enabled: controller.proxyOnline && !controller.telaServiceBusy
                                            Layout.preferredWidth: 96
                                            Layout.preferredHeight: 32
                                            onClicked: controller.telaServiceRestart()
                                        }
                                        HudButton {
                                            objectName: "telaServiceCheckButton"
                                            text: "检查服务"
                                            dense: true
                                            enabled: controller.proxyOnline && !controller.telaServiceBusy
                                            Layout.preferredWidth: 96
                                            Layout.preferredHeight: 32
                                            onClicked: controller.telaServiceCheck()
                                        }
                                        Item { Layout.fillWidth: true }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: "总开关关闭、Studio 占用或服务未就绪时 tela 视为不可用，按既有规则任务失败；不排队、不等 Studio 退出。"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "根目录或模式变更保存后需重启代理；根目录留空时自动探测本机 Tela-H3-Studio 安装目录。"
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
                                objectName: "telaBoundaryPanel"
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.width >= 960 ? 140 : 168
                                titleText: "边界说明"
                                subtitle: "FALLBACK & ISOLATION"
                                headerHeight: 36
                                padding: 12
                                surface: Theme.background

                                ColumnLayout {
                                    anchors.fill: parent
                                    spacing: 6

                                    Text {
                                        Layout.fillWidth: true
                                        text: "仅在 ComfyUI 全部忙或不可用时由 tela 兜底；Tela-H3-Studio 运行期间代理暂停向 tela 派单，空闲 serve 立即停止让出显存。"
                                        color: Theme.body
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontBody
                                        wrapMode: Text.Wrap
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "常驻服务随代理退出停止，残留子进程在下次启动时清理；tela 提交后失败不回退其他节点，图片任务重启后未完成直接失败。"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        wrapMode: Text.Wrap
                                    }
                                }
                            }
                        }

                        // ---------------- Tab: 本代理 ----------------
                        ColumnLayout {
                            id: proxyTabContent
                            objectName: "settingsTabContentProxy"
                            visible: root.currentTab === "proxy"
                            Layout.fillWidth: true
                            spacing: 12

                            HudPanel {
                                id: storagePanel
                                objectName: "storagePanel"
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.width >= 1000 ? 170 : 190
                                titleText: "生成目录与启动"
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
                                            Keys.onBacktabPressed: saveSettingsButton.forceActiveFocus()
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
                                        Keys.onTabPressed: multiShotLocalControl.forceActiveFocus()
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

                            HudPanel {
                                id: takeoverPanel
                                objectName: "takeoverPanel"
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.width >= 1000 ? 144 : 240
                                titleText: "本地接管开关"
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

                                        TakeoverSwitch {
                                            id: multiShotLocalControl
                                            objectName: "multiShotLocalControl"
                                            index: 0
                                            draftKey: "multiShotLocal"
                                            text: "多角度"
                                            previousFocus: autoStartControl
                                            nextFocus: relightLocalControl
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            Layout.preferredWidth: 1
                                            Layout.preferredHeight: 34
                                        }
                                        TakeoverSwitch {
                                            id: relightLocalControl
                                            objectName: "relightLocalControl"
                                            index: 1
                                            draftKey: "relightLocal"
                                            text: "重打光"
                                            previousFocus: multiShotLocalControl
                                            nextFocus: storyboardLocalControl
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            Layout.preferredWidth: 1
                                            Layout.preferredHeight: 34
                                        }
                                        TakeoverSwitch {
                                            id: storyboardLocalControl
                                            objectName: "storyboardLocalControl"
                                            index: 2
                                            draftKey: "storyboardLocal"
                                            text: "故事板"
                                            previousFocus: relightLocalControl
                                            nextFocus: redrawLocalControl
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            Layout.preferredWidth: 1
                                            Layout.preferredHeight: 34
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
                                        text: "关闭后新任务走云端；保存后对后续新提交即时生效，无需重启，已提交任务不受影响。"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "故事板支持 1–5 行 / 列且至少 2 格，按最大边长选 1K/2K/4K 一次出整张；有参考全景需 Qwen-Image-2.1 与全景 LoRA。"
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
                                id: pathsPanel
                                objectName: "pathsPanel"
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
                        }

                        // ---------------- Tab: Design 网关 ----------------
                        ColumnLayout {
                            id: gatewayTabContent
                            objectName: "settingsTabContentGateway"
                            visible: root.currentTab === "gateway"
                            Layout.fillWidth: true
                            spacing: 12

                            Rectangle {
                                objectName: "gatewayNotice"
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.width >= 1000 ? 56 : 78
                                color: Theme.inset
                                border.color: Theme.inputBorder
                                border.width: 1
                                radius: 6

                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    width: 3
                                    radius: 1.5
                                    color: Theme.accent
                                }
                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 14
                                    anchors.rightMargin: 12
                                    anchors.topMargin: 8
                                    anchors.bottomMargin: 8
                                    spacing: 2

                                    Text {
                                        Layout.fillWidth: true
                                        text: "本页操作即时生效，不参与“保存设置”：刷新目录、导入档案、移除覆盖、生成补丁与替换安装都会立即执行。"
                                        color: Theme.body
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontBody
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "替换当前安装会改写当前 Design 网关并先创建备份；生成补丁文件只导出，不修改当前安装。"
                                        color: Theme.muted
                                        font.family: Theme.sansFamily
                                        font.pixelSize: Theme.fontMicro
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                    }
                                }
                            }

                            RowLayout {
                                id: gatewayActionRow
                                objectName: "gatewayActionRow"
                                Layout.fillWidth: true
                                Layout.preferredHeight: 32
                                spacing: 10

                                HudButton {
                                    objectName: "exportDesignPatchButton"
                                    text: root.draft && root.draft.gatewayBusyAction === "export_design_patch"
                                          ? "生成中…" : "生成补丁文件"
                                    busy: root.draft && root.draft.gatewayBusyAction === "export_design_patch"
                                    enabled: root.draft && !root.draft.gatewayImportBusy
                                             && !root.draft.gatewayRemoveBusy
                                             && !root.draft.gatewayRemovePending
                                             && !root.draft.gatewayImportPending
                                    Layout.preferredWidth: 132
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
                                    Layout.preferredWidth: 132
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
                                        root.selectTab("gateway")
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
                                Item { Layout.fillWidth: true }
                            }

                            HudPanel {
                                id: gatewayProfileCatalogPanel
                                objectName: "gatewayProfileCatalogPanel"
                                visible: root.catalogExpanded
                                Layout.fillWidth: true
                                Layout.preferredHeight: 322
                                Layout.bottomMargin: 2
                                onYChanged: root.revealCatalogAfterLayout()
                                titleText: "DESIGN 网关档案目录"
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
                                           ? "确认登记档案并替换当前安装"
                                           : root.draft && root.draft.gatewayImportReplaceInvalid
                                             ? "现有档案损坏 · 确认后整体替换"
                                             : "DESIGN 网关档案预览"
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
                        visible: !root.onGatewayTab
                        spacing: 12

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: 2

                            Text {
                                Layout.fillWidth: true
                                text: "配置仅用于本机控制台与代理。"
                                color: Theme.muted
                                font.family: Theme.sansFamily
                                font.pixelSize: Theme.fontCaption
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: root.width >= 1000
                                text: "未保存的草稿在切换标签时保留，保存或取消后清空。"
                                color: Theme.muted
                                font.family: Theme.sansFamily
                                font.pixelSize: Theme.fontMicro
                                elide: Text.ElideRight
                            }
                        }
                        RowLayout {
                            visible: root.anyDirty
                            Layout.alignment: Qt.AlignVCenter
                            spacing: 6

                            Text {
                                objectName: "settingsDraftDirty"
                                text: "有未保存更改"
                                color: Theme.accent
                                font.family: Theme.sansFamily
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.Medium
                            }
                            Rectangle {
                                width: 7
                                height: 7
                                radius: 3.5
                                color: Theme.accent
                                Layout.alignment: Qt.AlignVCenter
                            }
                        }
                        HudButton {
                            objectName: "cancelSettingsButton"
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

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.topMargin: 14
                        visible: root.onGatewayTab
                        spacing: 2

                        Text {
                            Layout.fillWidth: true
                            text: "网关档案操作即时生效，不参与保存设置。"
                            color: Theme.body
                            font.family: Theme.sansFamily
                            font.pixelSize: Theme.fontCaption
                            elide: Text.ElideRight
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "补丁工具只处理当前发现的官方原版网关；替换前会校验当前安装并创建备份。"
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

    AppDialog {
        id: telaResidentRiskDialog
        objectName: "telaResidentRiskDialog"
        kind: "tela_risk"
        severity: "warning"
        onDecision: function(result) {
            if (!root.draft)
                return
            if (result === "confirm")
                root.draft.confirm_tela_resident()
            else
                root.draft.cancel_tela_resident()
        }
    }

    AppDialog {
        id: telaStartRiskDialog
        objectName: "telaStartRiskDialog"
        kind: "tela_risk"
        severity: "warning"
        onDecision: function(result) {
            if (result === "confirm")
                controller.confirmTelaStartRisk()
            else
                controller.cancelTelaStartRisk()
        }
    }

    AppDialog {
        id: controllerMessageDialog
        objectName: "controllerMessageDialog"
        kind: "message"
    }

    Connections {
        target: controller

        function onTelaStartRiskRequested(title, message) {
            telaStartRiskDialog.title = title
            telaStartRiskDialog.message = message
            telaStartRiskDialog.open()
        }
        function onMessageRequested(title, message, severity) {
            controllerMessageDialog.title = title
            controllerMessageDialog.message = message
            controllerMessageDialog.severity = severity
            controllerMessageDialog.open()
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
        function onGatewayImportChanged() {
            if (root.draft && root.draft.gatewayImportPending)
                root.selectTab("gateway")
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
        function onTelaRootDirChanged() {
            if (!root.syncing && root.draft
                    && telaRootDirField.text !== root.draft.telaRootDir)
                telaRootDirField.text = root.draft.telaRootDir
        }
        function onTelaResidentRiskRequested(title, message) {
            telaResidentRiskDialog.title = title
            telaResidentRiskDialog.message = message
            telaResidentRiskDialog.open()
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
            root.currentTab = "comfy"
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

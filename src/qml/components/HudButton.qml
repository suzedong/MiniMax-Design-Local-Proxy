import QtQuick
import QtQuick.Controls.Basic
import ".."

Button {
    id: control

    property string variant: "ghost"
    property bool busy: false
    property bool dense: false

    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    implicitWidth: Math.max(dense ? 72 : 96, label.implicitWidth + (busy ? 52 : 32))
    implicitHeight: dense ? 32 : 40
    leftPadding: 16
    rightPadding: 16
    topPadding: 6
    bottomPadding: 6

    function activateFromKeyboard() {
        if (control.enabled)
            control.clicked()
    }

    Keys.onShortcutOverride: function(event) {
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
            event.accepted = true
    }
    Keys.onReturnPressed: function(event) {
        event.accepted = true
        control.activateFromKeyboard()
    }
    Keys.onEnterPressed: function(event) {
        event.accepted = true
        control.activateFromKeyboard()
    }

    contentItem: Item {
        implicitWidth: contentRow.implicitWidth
        implicitHeight: contentRow.implicitHeight

        Row {
            id: contentRow
            anchors.centerIn: parent
            spacing: control.busy ? 8 : 0

            BusyIndicator {
                visible: control.busy
                running: visible
                width: 16
                height: 16
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, Math.max(0, control.width - (control.busy ? 56 : 28)))
                text: control.text
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                color: !control.enabled
                       ? Theme.disabledText
                       : (control.variant === "primary"
                          ? Theme.brandOn
                          : (control.hovered ? (control.variant === "design" ? Theme.designTextHover : Theme.brandText) : Theme.text))
                font.family: Theme.sansFamily
                font.pixelSize: control.dense ? Theme.fontCaption : Theme.fontBody
                font.weight: control.variant === "primary" ? Font.Bold : Font.Medium
            }
        }
    }

    background: Canvas {
        id: buttonCanvas
        antialiasing: true
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Component.onCompleted: requestPaint()

        onPaint: {
            const ctx = getContext("2d")
            const w = width
            const h = height
            if (w < 3 || h < 3)
                return
            ctx.save()
            ctx.clearRect(0, 0, w, h)
            const cut = Math.min(control.dense ? 7 : Theme.buttonCut, h / 3)
            ctx.beginPath()
            ctx.moveTo(cut + 0.5, 0.5)
            ctx.lineTo(w - cut - 0.5, 0.5)
            ctx.lineTo(w - 0.5, cut + 0.5)
            ctx.lineTo(w - 0.5, h - cut - 0.5)
            ctx.lineTo(w - cut - 0.5, h - 0.5)
            ctx.lineTo(cut + 0.5, h - 0.5)
            ctx.lineTo(0.5, h - cut - 0.5)
            ctx.lineTo(0.5, cut + 0.5)
            ctx.closePath()

            let fill = Theme.inset
            if (!control.enabled)
                fill = Theme.disabledBackground
            else if (control.variant === "design")
                fill = control.down || control.hovered ? Theme.designHover : Theme.designSurface
            else if (control.variant !== "primary")
                fill = control.down ? Theme.inset : (control.hovered ? Theme.hover : Theme.ghostSurface)

            if (control.variant === "primary" && control.enabled) {
                const gradient = ctx.createLinearGradient(0, 0, w, h)
                gradient.addColorStop(0, control.down ? Theme.primaryPressed : (control.hovered ? Theme.primaryHover : Theme.primaryStart))
                gradient.addColorStop(1, control.down ? Theme.primaryPressed : Theme.primaryEnd)
                ctx.fillStyle = gradient
            } else {
                ctx.fillStyle = fill
            }
            ctx.fill()

            ctx.strokeStyle = !control.enabled
                    ? Theme.border
                    : (control.activeFocus ? Theme.text
                       : (control.variant === "design" ? Theme.accent
                          : (control.variant === "primary" ? Theme.primaryBorder
                             : (control.hovered ? Theme.brand : Theme.borderBright))))
            ctx.lineWidth = control.activeFocus ? 2 : 1
            ctx.stroke()
            ctx.restore()
        }
    }

    onDownChanged: buttonCanvas.requestPaint()
    onHoveredChanged: buttonCanvas.requestPaint()
    onActiveFocusChanged: buttonCanvas.requestPaint()
    onEnabledChanged: buttonCanvas.requestPaint()
    onVariantChanged: buttonCanvas.requestPaint()
}

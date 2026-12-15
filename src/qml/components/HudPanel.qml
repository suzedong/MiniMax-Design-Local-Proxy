import QtQuick
import ".."

Item {
    id: root

    property string titleText: ""
    property string subtitle: ""
    property color surface: Theme.surface
    property color accent: Theme.brand
    property int padding: 14
    property int headerHeight: 40
    property int cut: Theme.panelCut
    property bool decorated: true
    property bool headerDivider: true
    default property alias contentData: body.data

    implicitWidth: 240
    implicitHeight: 120

    function traceChamfer(ctx, x, y, w, h, amount) {
        const c = Math.max(0, Math.min(amount, w / 2, h / 2))
        ctx.beginPath()
        ctx.moveTo(x + c, y)
        ctx.lineTo(x + w - c, y)
        ctx.lineTo(x + w, y + c)
        ctx.lineTo(x + w, y + h - c)
        ctx.lineTo(x + w - c, y + h)
        ctx.lineTo(x + c, y + h)
        ctx.lineTo(x, y + h - c)
        ctx.lineTo(x, y + c)
        ctx.closePath()
    }

    Canvas {
        id: panelCanvas
        anchors.fill: parent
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

            const fill = ctx.createLinearGradient(0, 0, w, h)
            fill.addColorStop(0, Theme.surfaceTop)
            fill.addColorStop(1, root.surface === Theme.surface ? Theme.surfaceBottom : root.surface)
            root.traceChamfer(ctx, 0.5, 0.5, w - 1, h - 1, root.cut)
            ctx.fillStyle = fill
            ctx.fill()
            ctx.strokeStyle = Theme.border
            ctx.lineWidth = 1
            ctx.stroke()

            if (root.decorated) {
                const c = Math.min(root.cut, w / 4, h / 4)
                ctx.strokeStyle = root.accent
                ctx.lineWidth = 1.4
                ctx.beginPath()
                ctx.moveTo(0.5, Math.min(28, h / 3))
                ctx.lineTo(0.5, c + 0.5)
                ctx.lineTo(c + 0.5, 0.5)
                ctx.lineTo(Math.min(88, w / 4), 0.5)
                ctx.moveTo(w - Math.min(88, w / 4) - 0.5, 0.5)
                ctx.lineTo(w - c - 0.5, 0.5)
                ctx.lineTo(w - 0.5, c + 0.5)
                ctx.lineTo(w - 0.5, Math.min(28, h / 3))
                ctx.moveTo(0.5, h - Math.min(28, h / 3) - 0.5)
                ctx.lineTo(0.5, h - c - 0.5)
                ctx.lineTo(c + 0.5, h - 0.5)
                ctx.lineTo(Math.min(64, w / 4), h - 0.5)
                ctx.moveTo(w - Math.min(88, w / 4) - 0.5, h - 0.5)
                ctx.lineTo(w - c - 0.5, h - 0.5)
                ctx.lineTo(w - 0.5, h - c - 0.5)
                ctx.lineTo(w - 0.5, h - Math.min(28, h / 3) - 0.5)
                ctx.stroke()

                ctx.strokeStyle = Theme.accent
                ctx.beginPath()
                ctx.moveTo(w - Math.min(150, w / 3), h - 0.5)
                ctx.lineTo(w - c - 0.5, h - 0.5)
                ctx.lineTo(w - 0.5, h - c - 0.5)
                ctx.stroke()
            }
            ctx.restore()
        }
    }

    Item {
        visible: root.titleText.length > 0
        x: root.padding
        y: 0
        width: Math.max(0, root.width - root.padding * 2)
        height: visible ? root.headerHeight : 0

        Text {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(0, parent.width * 0.56)
            text: root.titleText
            color: Theme.text
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontSection
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }

        Text {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(0, parent.width * 0.42)
            horizontalAlignment: Text.AlignRight
            text: root.subtitle
            color: Theme.muted
            font.family: Theme.monoFamily
            font.pixelSize: Theme.fontMicro
            elide: Text.ElideRight
        }

        Rectangle {
            visible: root.headerDivider
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.divider
            opacity: 0.78
        }
    }

    Item {
        id: body
        x: root.padding
        y: root.titleText.length > 0 ? root.headerHeight : root.padding
        width: Math.max(0, root.width - root.padding * 2)
        height: Math.max(0, root.height - y - root.padding)
        clip: true
    }

    onAccentChanged: panelCanvas.requestPaint()
    onSurfaceChanged: panelCanvas.requestPaint()
    onCutChanged: panelCanvas.requestPaint()
    onDecoratedChanged: panelCanvas.requestPaint()
}

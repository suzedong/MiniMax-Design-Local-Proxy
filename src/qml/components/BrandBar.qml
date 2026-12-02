import QtQuick
import ".."

HudPanel {
    id: root

    property string heading: "MiniMax Design"
    property string subheading: "H3 本地代理控制台"
    property string versionText: ""

    padding: 0
    cut: 14
    implicitHeight: 64

    Canvas {
        id: brandMark
        x: 20
        y: 14
        width: 48
        height: 36
        antialiasing: true
        Component.onCompleted: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            ctx.save()
            ctx.clearRect(0, 0, width, height)
            const colors = [Theme.accent, Theme.brand, Theme.accent]
            for (let i = 0; i < 3; ++i) {
                const x = i * 14
                ctx.beginPath()
                ctx.moveTo(x + 8, 0)
                ctx.lineTo(x + 16, 0)
                ctx.lineTo(x + 8, 36)
                ctx.lineTo(x, 36)
                ctx.closePath()
                ctx.fillStyle = colors[i]
                ctx.fill()
            }
            ctx.restore()
        }
    }

    Column {
        x: 84
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(0, root.width - x - (versionBadge.visible ? versionBadge.width + 40 : 20))
        spacing: 2

        Text {
            width: parent.width
            text: root.heading
            color: Theme.text
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontBrand
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
        Text {
            width: parent.width
            text: root.subheading
            color: Theme.muted
            font.family: Theme.sansFamily
            font.pixelSize: Theme.fontCaption
            elide: Text.ElideRight
        }
    }

    Rectangle {
        id: versionBadge
        visible: root.width >= 680
        anchors.right: parent.right
        anchors.rightMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        width: 218
        height: 30
        radius: 15
        color: Theme.inset
        border.color: Theme.inputBorder
        border.width: 1

        Text {
            anchors.centerIn: parent
            width: parent.width - 22
            horizontalAlignment: Text.AlignHCenter
            text: root.versionText.length > 0 ? root.versionText : "LOCAL NODE / H3"
            color: Theme.brandText
            font.family: Theme.monoFamily
            font.pixelSize: Theme.fontCaption
            elide: Text.ElideRight
        }
    }
}

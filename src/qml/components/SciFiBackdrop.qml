import QtQuick
import ".."

Item {
    id: root

    Canvas {
        id: canvas
        anchors.fill: parent
        antialiasing: true

        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Component.onCompleted: requestPaint()

        onPaint: {
            const ctx = getContext("2d")
            const w = width
            const h = height
            if (w <= 0 || h <= 0)
                return

            ctx.save()
            ctx.clearRect(0, 0, w, h)

            const background = ctx.createLinearGradient(0, 0, w, h)
            background.addColorStop(0, Theme.backgroundTop)
            background.addColorStop(0.55, Theme.backgroundMiddle)
            background.addColorStop(1, Theme.backgroundBottom)
            ctx.fillStyle = background
            ctx.fillRect(0, 0, w, h)

            ctx.globalAlpha = 0.28
            ctx.strokeStyle = Theme.grid
            ctx.lineWidth = 0.6
            ctx.beginPath()
            for (let x = 0.5; x <= w; x += 32) {
                ctx.moveTo(x, 0)
                ctx.lineTo(x, h)
            }
            for (let y = 0.5; y <= h; y += 32) {
                ctx.moveTo(0, y)
                ctx.lineTo(w, y)
            }
            ctx.stroke()

            ctx.globalAlpha = 0.16
            ctx.fillStyle = Theme.brand
            for (let x = 0; x <= w; x += 32) {
                for (let y = 0; y <= h; y += 32) {
                    ctx.beginPath()
                    ctx.arc(x, y, 0.9, 0, Math.PI * 2)
                    ctx.fill()
                }
            }

            ctx.globalAlpha = 1
            const cyan = ctx.createRadialGradient(w * 0.14, h * 0.10, 0,
                                                  w * 0.14, h * 0.10,
                                                  Math.max(300, w * 0.42))
            cyan.addColorStop(0, Theme.cyanGlow)
            cyan.addColorStop(1, "transparent")
            ctx.fillStyle = cyan
            ctx.fillRect(0, 0, w, h)

            const magenta = ctx.createRadialGradient(w * 0.90, h * 0.88, 0,
                                                     w * 0.90, h * 0.88,
                                                     Math.max(280, w * 0.40))
            magenta.addColorStop(0, Theme.magentaGlow)
            magenta.addColorStop(1, "transparent")
            ctx.fillStyle = magenta
            ctx.fillRect(0, 0, w, h)

            ctx.globalAlpha = 0.07
            ctx.strokeStyle = Theme.brandText
            ctx.lineWidth = 0.5
            ctx.beginPath()
            for (let y = 1.5; y < h; y += 4) {
                ctx.moveTo(0, y)
                ctx.lineTo(w, y)
            }
            ctx.stroke()
            ctx.restore()
        }
    }
}

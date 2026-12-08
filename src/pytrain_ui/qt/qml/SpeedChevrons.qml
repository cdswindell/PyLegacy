import QtQuick

Canvas {
    id: root
    property int count: 0
    property color ink: "#f5f7fa"
    implicitWidth: 92
    implicitHeight: 22
    visible: count > 0
    onCountChanged: requestPaint()
    onInkChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onVisibleChanged: if (visible) requestPaint()
    onAvailableChanged: if (available) requestPaint()

    onPaint: {
        const context = getContext("2d")
        context.reset()
        context.clearRect(0, 0, width, height)
        const count = root.count
        const step = 10
        const scale = Math.min(1, Math.max(0, width - 2) / ((count - 1) * step + 12), height / 22)
        context.translate(width / 2, height / 2)
        context.scale(scale, scale)
        const firstX = -((count - 1) * step + 8) / 2
        context.strokeStyle = root.ink
        context.lineWidth = 4
        context.lineJoin = "miter"
        context.beginPath()
        for (let i = 0; i < count; ++i) {
            const x = firstX + i * step
            context.moveTo(x, -9)
            context.lineTo(x + 8, 0)
            context.lineTo(x, 9)
        }
        context.stroke()
    }
}

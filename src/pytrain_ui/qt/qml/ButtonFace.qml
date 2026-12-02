import QtQuick

Rectangle {
    id: root
    objectName: "buttonBevel"
    property bool beveled: false
    property bool depressed: false
    property bool selected: false
    property bool focused: false
    property color accent: "transparent"
    property color selectedAccent: "transparent"
    property real captionHeight: 0
    readonly property color faceAccent: selected && selectedAccent.a > 0 ? selectedAccent : accent
    readonly property bool tinted: faceAccent.a > 0
    readonly property real pressOffset: beveled && depressed ? 3 : 0
    readonly property real sideBevelWidth: 0
    readonly property real topDepth: beveled ? Math.min(8, height / 10) : 0
    readonly property real lowerDepth: beveled ? Math.max(0, Math.min(height - topDepth - 2,
        captionHeight > 0 ? captionHeight : Math.min(30, height * 0.28))) : 0

    radius: 6
    color: "#0a1926"
    border.width: !beveled && (selected || focused) ? 2 : 1
    border.color: !beveled && (selected || focused) ? "#78bff0" : "#102130"
    clip: true

    Rectangle {
        visible: !root.beveled
        anchors.fill: parent
        anchors.margins: 2
        radius: Math.max(0,root.radius - 2)
        opacity: root.enabled ? 1 : 0.45
        border.color: root.tinted ? Qt.lighter(root.faceAccent,1.35) : "#718a9c"
        gradient: root.selected && !root.tinted ? selectionGradient : flatGradient
        SelectionGradient { id: selectionGradient; selected: true; depressed: root.depressed }
        Gradient {
            id: flatGradient
            GradientStop { position: 0; color: root.tinted ? Qt.lighter(root.faceAccent,1.3) : root.depressed ? "#203444" : "#405667" }
            GradientStop { position: 1; color: root.tinted ? Qt.darker(root.faceAccent,1.3) : "#263b50" }
        }
    }

    Canvas {
        id: bevel
        visible: root.beveled
        anchors.fill: parent
        anchors.margins: root.border.width
        opacity: root.enabled ? 1 : 0.45
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Connections {
            target: root
            function onBeveledChanged() { bevel.requestPaint() }
            function onDepressedChanged() { bevel.requestPaint() }
            function onFaceAccentChanged() { bevel.requestPaint() }
            function onSelectedChanged() { bevel.requestPaint() }
            function onCaptionHeightChanged() { bevel.requestPaint() }
        }
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const top = root.topDepth + root.pressOffset
            const bottom = Math.max(top, height - root.lowerDepth)
            const faceColor = root.tinted ? root.faceAccent : root.selected ? "#17658b" : "#304857"
            const crest = ctx.createLinearGradient(0,0,0,top)
            crest.addColorStop(0,Qt.lighter(faceColor,root.depressed ? 1.15 : 2.1))
            crest.addColorStop(1,Qt.lighter(faceColor,1.25))
            ctx.fillStyle = crest
            ctx.fillRect(0,0,width,top)
            const face = ctx.createLinearGradient(0,top,0,bottom)
            face.addColorStop(0,Qt.lighter(faceColor,1.12))
            face.addColorStop(0.55,faceColor)
            face.addColorStop(1,Qt.darker(faceColor,1.08))
            ctx.fillStyle = face
            ctx.fillRect(0,top,width,bottom-top)
            if (!root.depressed) {
                const glow = ctx.createRadialGradient(width/2,top+(bottom-top)*0.56,0,
                    width/2,top+(bottom-top)*0.56,Math.max(width*0.65,(bottom-top)*0.85))
                glow.addColorStop(0,"#61cfe0eb")
                glow.addColorStop(0.55,"#269fb4c2")
                glow.addColorStop(1,"#080a1925")
                ctx.fillStyle = glow
                ctx.fillRect(0,top,width,bottom-top)
            }
            const lower = ctx.createLinearGradient(0,bottom,0,height)
            lower.addColorStop(0,Qt.darker(faceColor,1.08))
            lower.addColorStop(0.3,Qt.darker(faceColor,1.45))
            lower.addColorStop(1,Qt.darker(faceColor,2.4))
            ctx.fillStyle = lower
            ctx.fillRect(0,bottom,width,height-bottom)
        }
    }

    Item {
        objectName: "raisedButtonSurface"
        x: root.border.width
        y: root.border.width + root.topDepth + root.pressOffset
        width: Math.max(0,parent.width - 2 * root.border.width)
        height: Math.max(0,parent.height - y - root.lowerDepth - root.border.width)
    }
}

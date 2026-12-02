import QtQuick

Rectangle {
    id: root
    objectName: "buttonBevel"
    property bool depressed: false
    property bool selected: false
    property bool focused: false
    property color accent: "transparent"
    property color selectedAccent: "transparent"
    readonly property color faceAccent: selected && selectedAccent.a > 0 ? selectedAccent : accent
    readonly property bool tinted: faceAccent.a > 0
    readonly property real pressOffset: depressed ? 3 : 0
    readonly property real bevelInset: Math.min(6, height / 8)
    readonly property real lowerDepth: depressed ? 3 : Math.min(11, height / 5)

    radius: 7
    color: "#080e15"
    border.width: selected || focused ? 2 : 1
    border.color: selected || focused ? "#78bff0" : "#101820"

    Canvas {
        id: bevel
        anchors.fill: parent
        anchors.margins: 2
        opacity: root.enabled ? 1 : 0.45
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Connections {
            target: root
            function onDepressedChanged() { bevel.requestPaint() }
            function onFaceAccentChanged() { bevel.requestPaint() }
        }
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const inset = root.bevelInset
            const top = inset + root.pressOffset
            const bottom = height - root.lowerDepth
            function facet(points, color) {
                ctx.beginPath()
                ctx.moveTo(points[0][0], points[0][1])
                for (let index = 1; index < points.length; ++index)
                    ctx.lineTo(points[index][0], points[index][1])
                ctx.closePath()
                ctx.fillStyle = color
                ctx.fill()
            }
            facet([[0,0],[width,0],[width-inset,top],[inset,top]],
                root.tinted ? Qt.lighter(root.faceAccent, 1.65) : "#8b9ba7")
            facet([[0,0],[inset,top],[inset,bottom],[0,height]],
                root.tinted ? Qt.lighter(root.faceAccent, 1.15) : "#526572")
            facet([[width,0],[width,height],[width-inset,bottom],[width-inset,top]], "#17232c")
            facet([[0,height],[inset,bottom],[width-inset,bottom],[width,height]], "#0c151e")
        }
    }

    Rectangle {
        objectName: "raisedButtonSurface"
        anchors.fill: parent
        anchors.leftMargin: root.bevelInset + 2
        anchors.rightMargin: root.bevelInset + 2
        anchors.topMargin: root.bevelInset + root.pressOffset + 2
        anchors.bottomMargin: root.lowerDepth + 2
        radius: 3
        border.color: root.tinted ? Qt.lighter(root.faceAccent, 1.35) : "#8495a1"
        opacity: root.enabled ? 1 : 0.45
        gradient: root.selected && root.selectedAccent.a === 0 ? selectionGradient : standardGradient
        SelectionGradient { id: selectionGradient; selected: true; depressed: root.depressed }
        Gradient {
            id: standardGradient
            GradientStop { position: 0; color: root.tinted ? Qt.lighter(root.faceAccent, 1.3) : root.depressed ? "#283846" : "#536777" }
            GradientStop { position: 0.16; color: root.tinted ? root.faceAccent : "#3b5060" }
            GradientStop { position: 0.82; color: root.tinted ? Qt.darker(root.faceAccent, 1.12) : "#2d4152" }
            GradientStop { position: 1; color: root.tinted ? Qt.darker(root.faceAccent, 1.25) : "#263847" }
        }
    }
}

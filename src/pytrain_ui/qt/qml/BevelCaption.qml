import QtQuick

Text {
    id: root
    property bool depressed: false
    property bool onBevel: false
    readonly property real perspectiveTilt: onBevel ? 30 : 0
    readonly property real perspectiveDistance: 220
    readonly property real perspectiveSlope: Math.sin(perspectiveTilt * Math.PI / 180) / perspectiveDistance
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    opacity: onBevel && depressed ? 0.6 : 1
    style: onBevel && !depressed ? Text.Raised : Text.Normal
    styleColor: "#101820"
    transform: [
        Matrix4x4 {
            matrix: Qt.matrix4x4(
                1, root.width / 2 * root.perspectiveSlope, 0, 0,
                0, Math.cos(root.perspectiveTilt * Math.PI / 180), 0, 0,
                0, 0, 1, 0,
                0, root.perspectiveSlope, 0, 1)
        },
        Translate { y: root.depressed ? 2 : 0 }
    ]
}

import QtQuick
import QtQuick.Controls

ScrollBar {
    id: root

    // Apply overflow after the current layout pass. Reading size in a delegate's
    // width binding can re-enter ListView layout during scope/model replacement.
    property int gutterWidth: 0
    property int gutterGap: 6
    function refreshGutter() {
        gutterWidth = policy === ScrollBar.AlwaysOn ||
            (policy === ScrollBar.AsNeeded && size < 1) ? width + gutterGap : 0
    }
    onGutterGapChanged: Qt.callLater(refreshGutter)
    onSizeChanged: Qt.callLater(refreshGutter)
    onPolicyChanged: Qt.callLater(refreshGutter)
    onWidthChanged: Qt.callLater(refreshGutter)
    Component.onCompleted: Qt.callLater(refreshGutter)
    policy: ScrollBar.AsNeeded
    width: 10
    padding: 1
    minimumSize: 0.08

    background: Rectangle {
        radius: width / 2
        color: "#18232e"
    }

    contentItem: Rectangle {
        implicitWidth: 8
        radius: width / 2
        color: root.pressed ? "#78c9ff" : "#87a9c2"
    }
}

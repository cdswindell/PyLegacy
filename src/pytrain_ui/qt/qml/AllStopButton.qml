import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Control {
    id: root
    property bool compact: false
    signal clicked()
    Layout.minimumWidth: compact ? 106 : 132
    Layout.maximumWidth: compact ? 106 : 132
    Layout.preferredWidth: compact ? 106 : 132
    Layout.minimumHeight: compact ? 72 : 88
    Layout.maximumHeight: compact ? 72 : 88
    Layout.preferredHeight: compact ? 72 : 88
    font.pixelSize: compact ? 18 : 22
    font.bold: true
    padding: 0

    // Keep the layout slot in its original header, but present the ordinary key
    // above modal popups. All display profiles use the same pointer and command path.
    function positionKey() {
        const overlay = Overlay.overlay
        if (!overlay || root.width <= 0 || root.height <= 0)
            return
        const origin = root.mapToItem(overlay, 0, 0)
        const edge = root.mapToItem(overlay, root.width, 0)
        key.x = origin.x
        key.y = origin.y
        key.scale = (edge.x - origin.x) / root.width
    }
    onXChanged: positionKey()
    onYChanged: positionKey()
    onWidthChanged: positionKey()
    onHeightChanged: positionKey()
    Component.onCompleted: positionKey()
    Connections {
        target: root.Window.window
        function onAfterAnimating() { root.positionKey() }
    }

    CabButton {
        id: key
        readonly property bool compact: root.compact
        parent: Overlay.overlay
        z: 100000
        objectName: "allStopButton"
        width: root.width
        height: root.height
        visible: root.visible && root.width > 0 && root.height > 0
        // Disabling the underlying editor/roster must never disable emergency halt.
        enabled: true
        // Halt cancels other gestures; this emergency key still tracks its own release.
        cancelOnEmergency: false
        transformOrigin: Item.TopLeft
        beveled: true
        text: "ALL\nSTOP"
        Accessible.name: "ALL STOP"
        font: root.font
        normalColor: "#9d2020"
        pressedColor: "#c62d2d"
        onClicked: root.clicked()
        contentItem: BevelCaption {
            objectName: "cabButtonLabel"
            depressed: key.visualPressed
            text: key.text
            font.family: key.font.family
            font.bold: key.font.bold
            font.pixelSize: root.compact ? 26 : 32
            color: key.enabled ? "#ffffff" : "#7d8591"
            fontSizeMode: Text.Fit
            minimumPixelSize: 18
            lineHeight: 0.8
            bottomPadding: 2
        }
    }
}

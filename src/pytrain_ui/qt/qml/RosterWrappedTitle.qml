import QtQuick

Item {
    id: root

    property string text: ""
    property font font: Qt.font({pixelSize: 36})
    property color color: "#f4f6f8"
    property real obstacleWidth: 0
    property real obstacleHeight: 0
    property real obstacleGap: 12
    property int minimumPixelSize: 22
    property int renderedPixelSize: font.pixelSize
    readonly property bool overflowing: false

    clip: true
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    function refit() {
        if (!visible || width <= 0 || height <= 0) return
        renderedPixelSize = font.pixelSize
        flowingText.forceLayout()
        // A bounded local fit keeps unusually wide 32-character names complete.
        // Ordinary names keep their full Large font size.
        const minimum = Math.min(font.pixelSize, minimumPixelSize)
        while (flowingText.contentHeight > height + 0.5 && renderedPixelSize > minimum) {
            renderedPixelSize--
            flowingText.forceLayout()
        }
    }
    onVisibleChanged: if (visible) Qt.callLater(refit)
    onTextChanged: Qt.callLater(refit)
    onFontChanged: Qt.callLater(refit)
    onWidthChanged: Qt.callLater(refit)
    onHeightChanged: Qt.callLater(refit)
    onObstacleWidthChanged: Qt.callLater(refit)
    onObstacleHeightChanged: Qt.callLater(refit)
    onObstacleGapChanged: Qt.callLater(refit)
    Component.onCompleted: Qt.callLater(refit)

    Text {
        id: flowingText
        objectName: "wrappedRosterText"
        anchors.fill: parent
        text: root.text
        textFormat: Text.PlainText
        font.family: root.font.family
        font.bold: root.font.bold
        font.italic: root.font.italic
        font.letterSpacing: root.font.letterSpacing
        font.pixelSize: root.renderedPixelSize
        color: root.color
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        onLineLaidOut: line => {
            const meetsButtons = line.y + line.height + root.obstacleGap > height - root.obstacleHeight
            line.width = meetsButtons ? Math.max(1, width - root.obstacleWidth - root.obstacleGap) : width
        }
    }
}

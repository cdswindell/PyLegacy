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
    property string detailText: ""
    property string detailObjectName: "wrappedRosterDetails"
    property int detailPixelSize: 13
    property color detailColor: "#b8c0ca"
    property real detailGap: 3
    readonly property real contentHeight: flowingText.contentHeight
        + (details.visible ? detailGap + details.contentHeight : 0)

    function fitLine(line, offset) {
        const meetsButtons = offset + line.y + line.height + obstacleGap > height - obstacleHeight
        line.width = meetsButtons ? Math.max(1, width - obstacleWidth - obstacleGap) : width
    }

    clip: true
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    function refit() {
        if (!visible || width <= 0 || height <= 0) return
        renderedPixelSize = font.pixelSize
        flowingText.forceLayout()
        details.forceLayout()
        // A bounded local fit keeps unusually wide 32-character names complete.
        // Ordinary names keep their full Large font size.
        const minimum = Math.min(font.pixelSize, minimumPixelSize)
        while (contentHeight > height + 0.5 && renderedPixelSize > minimum) {
            renderedPixelSize--
            flowingText.forceLayout()
            details.forceLayout()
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
    onDetailTextChanged: Qt.callLater(refit)
    onDetailPixelSizeChanged: Qt.callLater(refit)
    onDetailGapChanged: Qt.callLater(refit)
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
        onLineLaidOut: line => root.fitLine(line, 0)
    }
    Text {
        id: details
        objectName: root.detailObjectName
        visible: root.detailText.length > 0
        y: flowingText.contentHeight + root.detailGap
        width: root.width
        height: contentHeight
        text: root.detailText
        textFormat: Text.PlainText
        font.family: root.font.family
        font.pixelSize: root.detailPixelSize
        color: root.detailColor
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        onLineLaidOut: line => root.fitLine(line, y)
    }
}

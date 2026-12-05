import QtQuick

FunctionButton {
    id: root
    property string objectPrefix: "deckRoster"
    required property string sortCaption
    objectName: objectPrefix + "SearchSortKey"
    beveled: true
    captionBandHeight: 24
    padding: 0
    leftPadding: 4
    rightPadding: 4
    text: "Search/Sort"
    font.pixelSize: 18
    font.bold: true
    Accessible.name: "Search and sort, " + root.sortCaption
    contentItem: BevelCaption {
        objectName: root.objectPrefix + "SearchSortLabel"
        text: root.text
        font: root.font
        color: "#f5f7fa"
        depressed: root.visualPressed
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 14
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    BevelCaption {
        objectName: root.objectPrefix + "SortCaption"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 3
        height: 18
        onBevel: true
        text: root.sortCaption
        color: "#c7d1dd"
        font.pixelSize: 15
        depressed: root.visualPressed
    }
}

import QtQuick
import QtQuick.Controls

Rectangle {
    id: root

    required property string abbreviation
    required property int tmccId
    property string displayValue: String(tmccId)
    property string roadNumber: ""
    readonly property bool tight: height < 60
    property int numberSize: tight ? 20 : 22
    implicitWidth: 68
    implicitHeight: 64

    radius: 7
    color: "#18232e"
    border.width: 1
    border.color: "#596574"

    Column {
        anchors.centerIn: parent
        width: parent.width - 8
        spacing: root.tight ? 0 : 1
        Label {
            objectName: "rosterBadgeCategory"
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.abbreviation.length > 0
            text: root.abbreviation
            color: "#9ea6b0"
            font.pixelSize: root.tight ? 11 : 12
            font.bold: true
            // Use the intended line box instead of the font's extra leading.
            height: lineHeight
            verticalAlignment: Text.AlignVCenter
            lineHeightMode: Text.FixedHeight
            lineHeight: root.tight ? 12 : 13
        }
        Label {
            objectName: "rosterBadgeId"
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.displayValue
            color: "white"
            font.pixelSize: root.numberSize
            font.bold: true
            // Use the intended line box instead of the font's extra leading.
            height: lineHeight
            verticalAlignment: Text.AlignVCenter
            lineHeightMode: Text.FixedHeight
            lineHeight: root.tight ? 23 : 26
        }
        Label {
            objectName: "rosterBadgeRoadNumber"
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.roadNumber.length > 0
            text: visible ? "#" + root.roadNumber : ""
            color: "#b9c9d9"
            font.pixelSize: root.tight ? 12 : 13
            // Use the intended line box instead of the font's extra leading.
            height: lineHeight
            verticalAlignment: Text.AlignVCenter
            lineHeightMode: Text.FixedHeight
            lineHeight: root.tight ? 13 : 15
        }
    }
}

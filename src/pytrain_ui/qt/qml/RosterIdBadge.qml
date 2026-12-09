import QtQuick
import QtQuick.Controls

Rectangle {
    id: root

    required property string abbreviation
    required property int tmccId
    property string displayValue: String(tmccId)
    property string roadNumber: ""
    readonly property bool tight: height < 60
    property real numberScale: 1
    property real secondaryScale: 1
    property int numberSize: Math.round((tight ? 20 : 22) * numberScale)
    implicitWidth: 68
    implicitHeight: Math.round(26 * numberScale) + Math.round(13 * secondaryScale)
        + Math.round(15 * secondaryScale) + 10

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
            font.pixelSize: Math.round((root.tight ? 11 : 12) * root.secondaryScale)
            font.bold: true
            // Use the intended line box instead of the font's extra leading.
            height: lineHeight
            verticalAlignment: Text.AlignVCenter
            lineHeightMode: Text.FixedHeight
            lineHeight: Math.round((root.tight ? 12 : 13) * root.secondaryScale)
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
            lineHeight: Math.round((root.tight ? 23 : 26) * root.numberScale)
        }
        Label {
            objectName: "rosterBadgeRoadNumber"
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.roadNumber.length > 0
            text: visible ? "#" + root.roadNumber : ""
            color: "#b9c9d9"
            font.pixelSize: Math.round((root.tight ? 12 : 13) * root.secondaryScale)
            // Use the intended line box instead of the font's extra leading.
            height: lineHeight
            verticalAlignment: Text.AlignVCenter
            lineHeightMode: Text.FixedHeight
            lineHeight: Math.round((root.tight ? 13 : 15) * root.secondaryScale)
        }
    }
}

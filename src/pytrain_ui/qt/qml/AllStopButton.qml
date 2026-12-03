import QtQuick
import QtQuick.Layouts

CabButton {
    id: root
    property bool compact: false
    beveled: true
    objectName: "allStopButton"
    Layout.minimumWidth: compact ? 106 : 132
    Layout.maximumWidth: compact ? 106 : 132
    Layout.preferredWidth: compact ? 106 : 132
    Layout.minimumHeight: compact ? 72 : 88
    Layout.maximumHeight: compact ? 72 : 88
    Layout.preferredHeight: compact ? 72 : 88
    text: "ALL\nSTOP"
    Accessible.name: "ALL STOP"
    font.pixelSize: compact ? 18 : 22
    font.bold: true
    normalColor: "#9d2020"
    pressedColor: "#c62d2d"
    contentItem: BevelCaption {
        objectName: "cabButtonLabel"
        depressed: root.visualPressed
        text: root.text
        font.family: root.font.family
        font.bold: root.font.bold
        font.pixelSize: root.compact ? 26 : 32
        color: root.enabled ? "#ffffff" : "#7d8591"
        fontSizeMode: Text.Fit
        minimumPixelSize: 18
        lineHeight: 0.8
        bottomPadding: 2
    }
}

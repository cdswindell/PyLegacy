import QtQuick
import QtQuick.Controls

TabButton {
    id: root
    ButtonHaptics {}
    property real labelPixelSize: 18
    property string subLabel: ""
    property color subLabelColor: contentItem.color
    function escapedCaption(value) {
        return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }
    implicitWidth: 100
    padding: 0
    topInset: 0
    bottomInset: 0

    contentItem: Text {
        text: root.subLabel.length ? root.escapedCaption(root.text)
            + "<br/><span style='font-size:14px; font-weight:normal; color:" + root.subLabelColor + "'>"
            + root.escapedCaption(root.subLabel) + "</span>" : root.text
        textFormat: root.subLabel.length ? Text.RichText : Text.PlainText
        color: root.checked ? "#ffffff" : "#aeb7c2"
        font.pixelSize: root.labelPixelSize
        font.bold: true
        fontSizeMode: root.subLabel.length ? Text.FixedSize : Text.HorizontalFit
        minimumPixelSize: 12
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        onWidthChanged: forceLayout()
    }
    background: Item {
        Rectangle {
            anchors.fill: parent
            anchors.topMargin: root.checked ? 0 : 5
            radius: 10
            color: root.down ? "#263b50" : root.checked ? "#397498" : "#20313e"
            border.width: 1
            border.color: root.checked ? "#9ab2c3" : "#718a9c"
            gradient: root.checked ? selectedTabGradient : inactiveTabGradient
            SelectionGradient {
                id: selectedTabGradient
                selected: true
                depressed: root.down
            }
            Gradient {
                id: inactiveTabGradient
                GradientStop { position: 0; color: root.down ? "#101a25" : "#324553" }
                GradientStop { position: 1; color: root.down ? "#263b50" : "#20313e" }
            }
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.leftMargin: 1
            anchors.rightMargin: 1
            height: 8
            color: root.down ? "#263b50" : root.checked ? "#397498" : "#20313e"
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: root.checked ? "#397498" : "#5275a4"
        }
    }
}

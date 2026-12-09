import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    property string message: ""
    property bool replaced: false
    property bool dismissed: false
    signal reloadRequested()
    onMessageChanged: dismissed = false
    visible: message.length > 0 && !dismissed
    spacing: 4
    Label {
        Layout.fillWidth: true
        text: root.message
        color: "#ffb0b5"
        wrapMode: Text.WordWrap
        font.pixelSize: 15
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 14
        CabButton {
            objectName: "reloadConflictedEdit"
            Layout.fillWidth: true
            implicitHeight: 44
            text: root.replaced ? "Reopen" : "Reload"
            font.pixelSize: 17
            activateOnRelease: true
            onClicked: root.reloadRequested()
        }
        CabButton {
            objectName: "keepConflictedDraft"
            Layout.fillWidth: true
            implicitHeight: 44
            text: "Keep Editing"
            font.pixelSize: 17
            activateOnRelease: true
            onClicked: root.dismissed = true
        }
    }
}

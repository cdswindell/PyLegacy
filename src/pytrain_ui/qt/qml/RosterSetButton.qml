import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Button {
    id: root
    ButtonHaptics {}
    property string entryText: ""
    property int maximumId: 9999
    property bool addressAllowed: true
    property bool showButton: true
    objectName: "rosterSetButton"
    Layout.preferredWidth: 84
    Layout.minimumWidth: 84
    Layout.maximumWidth: 84
    Layout.preferredHeight: 84
    text: "Set"
    focusPolicy: Qt.NoFocus
    Accessible.name: "Select TMCC ID"
    Accessible.ignored: !showButton
    opacity: showButton ? 1 : 0
    enabled: showButton && addressAllowed && /^[0-9]+$/.test(entryText) && Number(entryText) > 0 && Number(entryText) <= maximumId
    contentItem: BevelCaption {
            depressed: root.down
        text: root.text
        color: root.enabled ? "white" : "#7d8591"
        font.pixelSize: 24
        font.bold: true
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: ButtonFace {
        depressed: root.down
        selected: false
        focused: root.activeFocus
    }
}

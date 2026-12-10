import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Button {
    id: root
    ButtonHaptics { holdEnabled: true }
    required property var field
    Timer { id: holdFlash; interval: 250 }
    objectName: "rosterBackspaceButton"
    Layout.preferredWidth: 84
    Layout.minimumWidth: 84
    Layout.maximumWidth: 84
    Layout.preferredHeight: 84
    focusPolicy: Qt.NoFocus
    text: "⌫"
    Accessible.name: "Backspace search text"
    enabled: field && field.text.length > 0
    function finishEdit() {
        field.textEdited()
        field.forceActiveFocus()
    }
    onPressAndHold: {
        holdFlash.restart()
        field.clear()
        finishEdit()
    }
    onClicked: {
        let start = field.selectedText.length ? field.selectionStart : field.cursorPosition
        const end = field.selectedText.length ? field.selectionEnd : field.cursorPosition
        if (start === end) start = Math.max(0, start - 1)
        field.text = field.text.slice(0, start) + field.text.slice(end)
        field.cursorPosition = start
        finishEdit()
    }
    contentItem: BackspaceIcon { opacity: root.enabled ? 1 : 0.45 }
    background: ButtonFace {
        depressed: root.down || holdFlash.running
        selected: false
        focused: root.activeFocus
    }
}

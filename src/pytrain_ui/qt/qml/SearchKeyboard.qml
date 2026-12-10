import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: root
    property Item popupOwner: null
    PanePopupScope { id: paneScope; popup: root; owner: root.popupOwner; saveButton: keyboardSave; cancelButton: keyboardCancel }
    PanelMetrics { id: panelMetrics }
    // Keep fixed metrics independent of child font/layout changes during disposal.
    readonly property int footerKeyHeight: panelMetrics.footerActionHeight(22)
    readonly property real footerGap: panelMetrics.footerOffset(footerKeyHeight, 8)
    objectName: "searchKeyboard"
    property string title: "Search"
    readonly property bool appendToName: paneScope.deckScope && /(?:Road|Route) Name$/.test(title)
    property var saveEntry: null
    property int entryLimit: targetField ? targetField.maximumLength : 32767
    property string errorText: ""
    readonly property alias entryText: entry.text
    property string originalText: ""
    readonly property bool hasUnsavedChanges: visible && entry.text.trim() !== originalText.trim()

    signal finished()

    function finish() {
        if (!saveEntry || saveEntry(entry.text)) {
            close()
            finished()
        }
    }
    property var targetField: null
    property bool upperCase: false
    property bool titleCaseEnabled: false
    property real keyboardInset: 8

    function openFor(field) {
        targetField = field
        openWithText(field.text)
    }
    function openWithText(text) {
        originalText = text
        entry.text = text
        errorText = ""
        open()
        focusEntry()
    }
    function focusEntry() {
        entry.forceActiveFocus(Qt.PopupFocusReason)
        if (targetField && !appendToName) entry.selectAll()
        else {
            entry.deselect()
            entry.cursorPosition = entry.length
        }
    }
    onOpened: if (root.appendToName) Qt.callLater(function() { if (root.visible) root.focusEntry() })
    function publish() {
        if (targetField) {
            targetField.text = entry.text
            targetField.textEdited()
        }
    }
    function clearEntry() {
        entry.clear()
        publish()
    }
    function typeKey(key) {
        if (key === "⇧") {
            upperCase = !upperCase
            return
        }
        let start = entry.selectedText.length ? entry.selectionStart : entry.cursorPosition
        const end = entry.selectedText.length ? entry.selectionEnd : entry.cursorPosition
        if (key === "⌫" && start === end)
            start = Math.max(0, start - 1)
        const inserted = key === "⌫" ? "" : upperCase ? key.toUpperCase() : key
        entry.text = entry.text.slice(0, start) + inserted + entry.text.slice(end)
        entry.cursorPosition = start + inserted.length
        publish()
    }

    parent: Overlay.overlay
    width: Math.min(parent.width - 16, 760)
    x: (parent.width - width) / 2
    y: Math.max(0, parent.height - height - keyboardInset)
    modal: true
    focus: true
    padding: 12
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { color: "#102858"; radius: 12; border.color: "#7094c0" }

    component KeyboardKey: DialogActionButton {
        id: key
        focusPolicy: Qt.NoFocus
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0
        Layout.preferredHeight: 56
        font.bold: true
        font.pixelSize: 22
        contentItem: Item {
            BevelCaption {
                depressed: key.down
                anchors.fill: parent
                visible: key.text !== "⌫"
                text: key.text
                font: key.font
                color: "#ffffff"
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
            BackspaceIcon {
                anchors.fill: parent
                visible: key.text === "⌫"
                opacity: key.enabled ? 1 : 0.45
            }
        }
        background: ButtonFace {
            depressed: key.down
            selected: key.highlighted
            focused: key.activeFocus
        }
    }
    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Label { Layout.fillWidth: true; text: root.title; color: "white"; font.pixelSize: 24; font.bold: true }
            KeyboardKey { Layout.fillWidth: false; Layout.preferredWidth: 64; Layout.preferredHeight: 64; text: "×"; Accessible.name: "Close keyboard"; onClicked: root.close() }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            TextField {
                id: entry
                Binding {
                    target: entry
                    property: "cursorVisible"
                    when: root.appendToName
                    value: root.visible
                    restoreMode: Binding.RestoreBindingOrValue
                }
                objectName: "searchKeyboardEntry"
                Layout.fillWidth: true
                Layout.preferredHeight: 60
                font.pixelSize: 24
                selectByMouse: true
                maximumLength: root.entryLimit
                placeholderText: root.targetField ? root.targetField.placeholderText : ""
                onTextEdited: root.publish()
                onAccepted: root.finish()
            }
            TitleCaseButton {
                visible: root.titleCaseEnabled
                field: entry
                Layout.preferredHeight: entry.Layout.preferredHeight
            }
        }
        Label {
            visible: text.length > 0
            Layout.fillWidth: true
            text: root.errorText
            color: "#ffd4d8"
            wrapMode: Text.WordWrap
        }
        ScrollView {
            id: keyboardBodyScroll
            objectName: "keyboardBodyScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.preferredHeight: keyboardBody.implicitHeight
            Layout.maximumHeight: keyboardBody.implicitHeight
            clip: true
            contentWidth: availableWidth
            contentHeight: keyboardBody.implicitHeight
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical.policy: ScrollBar.AsNeeded

            Binding {
                target: keyboardBodyScroll.contentItem
                property: "interactive"
                value: keyboardBodyScroll.contentHeight > keyboardBodyScroll.availableHeight
            }

            ColumnLayout {
                id: keyboardBody
                width: keyboardBodyScroll.availableWidth
                spacing: 8
                Repeater {
                    model: ["1234567890", "qwertyuiop", "asdfghjkl", "⇧zxcvbnm⌫"]
                    RowLayout {
                        required property string modelData
                        Layout.fillWidth: true
                        spacing: 5
                        Repeater {
                            model: modelData.split("")
                            KeyboardKey {
                                required property string modelData
                                text: root.upperCase ? modelData.toUpperCase() : modelData
                                Accessible.name: modelData === "⌫" ? "Backspace" : modelData === "⇧" ? "Shift" : text
                                activateOnHold: true
                                gestureHoldThreshold: Qt.styleHints.mousePressAndHoldInterval / 1000
                                onGestureHeld: if (modelData === "⌫") root.clearEntry()
                                onClicked: root.typeKey(modelData)
                            }
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 5

                    Repeater {
                        model: ["#", "&", "/", "Space", ",", "-", "+"]
                        KeyboardKey {
                            required property string modelData
                            Layout.preferredWidth: modelData === "Space" ? 280 : 56
                            text: modelData
                            Accessible.name: modelData === "-" ? "Hyphen" : modelData === "/" ? "Slash" : modelData === "," ? "Comma" : modelData
                            onClicked: root.typeKey(modelData === "Space" ? " " : modelData)
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: root.footerGap
            spacing: 8
            KeyboardKey {
                text: "Clear"
                Layout.preferredHeight: root.footerKeyHeight
                onClicked: root.clearEntry()
            }
            KeyboardKey {
                id: keyboardCancel
                text: "Cancel"
                Layout.preferredHeight: root.footerKeyHeight
                onClicked: {
                    if (root.targetField) {
                        entry.text = root.originalText
                        root.publish()
                    }
                    root.close()
                }
            }
            KeyboardKey {
                id: keyboardSave
                text: root.saveEntry ? "Save" : "Done"
                Layout.preferredHeight: root.footerKeyHeight
                highlighted: true
                onClicked: root.finish()
            }
        }
    }
}

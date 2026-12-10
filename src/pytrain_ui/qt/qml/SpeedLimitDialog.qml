import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: root
    property Item popupOwner: null
    PanePopupScope {
        id: paneScope
        popup: root
        owner: root.popupOwner
        sliderControl: limitSlider
    }

    PanelMetrics { id: metrics }
    objectName: "speedLimitDialog"

    property int maximumSpeed: 199
    property string protocol: "Legacy"
    property bool hasExistingLimit: false
    property string targetText: ""
    property alias entryText: speedEntry.text
    readonly property bool acceptableInput: speedEntry.text.length > 0 && speedEntry.acceptableInput
    property string initialEntryText: ""
    readonly property bool hasUnsavedChanges: visible && entryText !== initialEntryText
    signal limitSubmitted(int value)
    signal limitCleared()

    function openFor(currentLimit, protocolMaximum, target, engineMaximum) {
        protocol = protocolMaximum === 31 ? "TMCC" : "Legacy"
        maximumSpeed = Math.min(protocolMaximum, engineMaximum ?? protocolMaximum)
        targetText = target
        hasExistingLimit = currentLimit > 0 && currentLimit !== 255
        initialEntryText = hasExistingLimit ? String(currentLimit) : ""
        speedEntry.text = initialEntryText
        limitSlider.value = hasExistingLimit ? Number(speedEntry.text) : maximumSpeed
        open()
        speedEntry.forceActiveFocus()
        speedEntry.selectAll()
    }

    function syncEntry() {
        if (speedEntry.acceptableInput)
            limitSlider.value = Number(speedEntry.text)
    }

    function enterDigit(digit) {
        if (speedEntry.selectedText.length)
            speedEntry.remove(speedEntry.selectionStart, speedEntry.selectionEnd)
        speedEntry.insert(speedEntry.cursorPosition, digit)
        syncEntry()
    }

    function deleteDigit() {
        if (speedEntry.selectedText.length)
            speedEntry.remove(speedEntry.selectionStart, speedEntry.selectionEnd)
        else if (speedEntry.cursorPosition > 0)
            speedEntry.remove(speedEntry.cursorPosition - 1, speedEntry.cursorPosition)
        syncEntry()
    }

    function commit() {
        if (!acceptableInput)
            return
        limitSubmitted(Number(speedEntry.text))
        close()
    }

    parent: Overlay.overlay
    width: Math.min(parent.width - 24, 440)
    height: Math.min(parent.height - 24, implicitHeight)
    x: (parent.width - width) / 2
    y: (parent.height - height) / 2
    padding: 16
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    component EditorButton: DialogActionButton {
        id: button
        focusPolicy: Qt.NoFocus
        font.bold: true
        font.pixelSize: 22
        contentItem: Item {
            BevelCaption {
                anchors.fill: parent
                visible: button.text !== "⌫"
                text: button.text
                font: button.font
                color: button.enabled ? "#ffffff" : "#7d8591"
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
            BackspaceIcon {
                anchors.fill: parent
                visible: button.text === "⌫"
                opacity: button.enabled ? 1 : 0.45
            }
        }
        background: ButtonFace {
            depressed: button.down
            selected: button.highlighted
            focused: button.activeFocus
        }
    }

    background: Rectangle {
        color: "#102858"
        radius: 14
        border.width: 1
        border.color: "#59616c"
    }

    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: "Set Speed Limit"
                color: "#f4f6f8"
                font.pixelSize: 26
                font.bold: true
            }
            EditorButton {
                Layout.preferredWidth: 64
                Layout.preferredHeight: 64
                text: "×"
                Accessible.name: "Close speed limit"
                onClicked: root.close()
            }
        }
        ScrollView {
            id: speedLimitBodyScroll
            objectName: "speedLimitBodyScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.preferredHeight: speedLimitBody.implicitHeight
            Layout.maximumHeight: speedLimitBody.implicitHeight
            clip: true
            contentWidth: availableWidth
            contentHeight: speedLimitBody.implicitHeight
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical.policy: ScrollBar.AsNeeded

            Binding {
                target: speedLimitBodyScroll.contentItem
                property: "interactive"
                value: speedLimitBodyScroll.contentHeight > speedLimitBodyScroll.availableHeight
            }

            ColumnLayout {
                id: speedLimitBody
                width: speedLimitBodyScroll.availableWidth
                spacing: 6
                Label {
                    Layout.fillWidth: true
                    text: root.targetText
                    color: "#b5bfcb"
                    font.pixelSize: 18
                    elide: Text.ElideRight
                }
                Label {
                    objectName: "speedLimitRange"
                    Layout.fillWidth: true
                    text: root.protocol + " speed limit: 1–" + root.maximumSpeed
                    color: "#b5bfcb"
                    font.pixelSize: 18
                }
                TextField {
                    id: speedEntry
                    objectName: "speedLimitEntry"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 60
                    placeholderText: !root.hasExistingLimit ? "No limit" : "1–" + root.maximumSpeed
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 30
                    maximumLength: Math.max(String(root.maximumSpeed).length, 3)
                    inputMethodHints: Qt.ImhDigitsOnly
                    validator: IntValidator { bottom: 1; top: root.maximumSpeed }
                    selectByMouse: true
                    onTextEdited: root.syncEntry()
                    onAccepted: root.commit()
                }
                CabValueSlider {
                    id: limitSlider
                    caption: "LIMIT"
                    Accessible.name: "Speed limit"
                    objectName: "speedLimitSlider"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 72
                    from: 1
                    to: root.maximumSpeed
                    stepSize: 1
                    snapMode: Slider.SnapAlways
                    onMoved: {
                        speedEntry.text = String(Math.round(value))
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 3
                    rowSpacing: 8
                    columnSpacing: 8
                    Repeater {
                        // The Set delegate becomes available after the Repeater is populated.
                        onItemAdded: (index, item) => { if (item.modelData === "Set") paneScope.saveButton = item }
                        model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "Set"]
                        EditorButton {
                            required property string modelData
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            Layout.preferredWidth: 0
                            Layout.preferredHeight: 58
                            text: modelData
                            font.pixelSize: 26
                            highlighted: modelData === "Set"
                            enabled: modelData !== "Set" || root.acceptableInput
                            Accessible.name: modelData === "⌫" ? "Backspace" : modelData === "Set" ? "Set speed limit" : modelData
                            onClicked: {
                                if (modelData === "⌫") root.deleteDigit()
                                else if (modelData === "Set") root.commit()
                                else root.enterDigit(modelData)
                            }
                        }
                    }
                }
                Label {
                    Layout.fillWidth: true
                    text: speedEntry.text.length && !speedEntry.acceptableInput ?
                          "Enter a speed from 1 to " + root.maximumSpeed : ""
                    color: "#f0a35a"
                    font.pixelSize: 16
                    Layout.preferredHeight: 20
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: metrics.footerOffset(implicitHeight, parent.spacing)
            spacing: 24
            EditorButton {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredWidth: 0
                Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
                text: "Clear"
                font.pixelSize: metrics.editorButtonFontSize
                enabled: root.hasExistingLimit
                onClicked: {
                    root.limitCleared()
                    root.close()
                }
            }
            EditorButton {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredWidth: 0
                Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
                text: "Close"
                font.pixelSize: metrics.editorButtonFontSize
                onClicked: root.close()
            }
        }
    }
}

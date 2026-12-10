import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

Popup {
    id: root
    property Item popupOwner: null
    PanePopupScope { id: paneScope; popup: root; owner: root.popupOwner; boundsOwner: root.boundsItem }

    PanelMetrics { id: metrics }
    // Fixed footer metrics outlive child font/layout invalidations during disposal.
    readonly property int footerKeyHeight: metrics.footerActionHeight(28)

    property string title: "TMCC ID"
    property int minimumId: 1
    property int maximumId: 98
    property bool allowEmpty: false
    property alias entryText: tmccIdEntry.text
    property alias errorText: tmccKeypadError.text
    readonly property bool acceptableInput: tmccIdEntry.acceptableInput || (allowEmpty && !entryText.length)
    property bool showSetAddress: false
    property bool setAddressAllowed: true
    property bool showPowerActions: false
    property bool deckLayout: false
    property Item boundsItem: null
    property rect paneBounds: Qt.rect(0, 0, 0, 0)
    readonly property rect availableBounds: root.deckLayout && root.boundsItem
        ? paneBounds : Qt.rect(0, 0, parent ? parent.width : 0, parent ? parent.height : 0)

    function refreshPaneBounds() {
        if (!root.parent || !root.boundsItem)
            return
        const origin = root.boundsItem.mapToItem(root.parent, 0, 0)
        const extent = root.boundsItem.mapToItem(root.parent, root.boundsItem.width, root.boundsItem.height)
        const bounds = Qt.rect(Math.min(origin.x, extent.x), Math.min(origin.y, extent.y),
            Math.abs(extent.x - origin.x), Math.abs(extent.y - origin.y))
        const left = Math.max(0, bounds.x)
        const top = Math.max(0, bounds.y)
        paneBounds = Qt.rect(left, top,
            Math.max(0, Math.min(root.parent.width, bounds.x + bounds.width) - left),
            Math.max(0, Math.min(root.parent.height, bounds.y + bounds.height) - top))
    }

    // Popup attachment can change its window mapping after AboutToShow.
    // Use the settled frame coordinates, as the overlay All Stop key does.
    onAboutToShow: refreshPaneBounds()
    Connections {
        target: root.visible && root.deckLayout && root.parent ? root.parent.Window.window : null
        function onAfterAnimating() { root.refreshPaneBounds() }
    }
    property var powerCommand: null
    property var pendingPower: null
    property int powerGeneration: 0
    readonly property int keyRows: showPowerActions ? 5 : 4
    // Deck scoping reserves the live All Stop header and its margins. Size keys
    // from that same height so the footer cannot be clipped by the scoped popup.
    readonly property real keypadHeightBudget: paneScope.active
        ? paneScope.availableHeight : availableBounds.height - 72
    readonly property real keyHeight: Math.min(93, Math.max(36, Math.floor((keypadHeightBudget - 2 * padding
        - 64 - 76 - footerKeyHeight - 16 - 30 - (keyRows - 1) * 8
        - (errorText.length ? tmccKeypadError.implicitHeight + 10 : 0)) / keyRows)))
    readonly property real footerButtonWidth: Math.max(145, metrics.footerActionWidth, Math.ceil(closeLabelMetrics.advanceWidth) + 56)
    signal powerCompleted(int tmccId, bool startup)
    signal submitted(int tmccId)
    signal setAddressRequested(int tmccId)

    function openFor(value) {
        pendingPower = null
        ++powerGeneration
        tmccIdEntry.text = /^[0-9]+$/.test(value) && value.length <= String(maximumId).length ? value : ""
        tmccKeypadError.text = ""
        open()
        tmccIdEntry.forceActiveFocus()
        tmccIdEntry.selectAll()
    }

    function requestPower(address, startup, held) {
        if (!powerCommand || !acceptableInput || pendingPower)
            return
        errorText = powerCommand(address, startup, held)
        if (errorText.length)
            return
        pendingPower = {address: address, startup: startup}
        if (!held)
            finishPower()
    }

    function finishPower() {
        const action = pendingPower
        const generation = powerGeneration
        pendingPower = null
        // Finish the pointer release before replacing the popup's underlying cab.
        Qt.callLater(() => {
            if (action && root.visible && generation === root.powerGeneration)
                root.powerCompleted(action.address, action.startup)
        })
    }
    onClosed: { pendingPower = null; ++powerGeneration }

    TextMetrics { id: closeLabelMetrics; text: "Close"; font: closeButton.font }

    component PowerKey: FunctionButton {
        property bool startup: true
        property int pressedAddress: 0
        beveled: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.preferredHeight: root.keyHeight
        font.pixelSize: root.deckLayout ? 18 : metrics.cabActionLabelSize(false)
        font.bold: false
        padding: 6
        topPadding: Math.min(8, height / 10) + 2
        trialIcon: startup ? "power-on" : "power-off"
        stacked: true
        captionVerticalInset: root.deckLayout ? 1 : 5
        iconSize: metrics.cabActionIconSize(height, false)
        lowerBevelHeight: metrics.cabActionBevelHeight(height, false)
        text: startup ? "Start Up" : "Shut Down"
        objectName: startup ? "tmccKeypadStartupButton" : "tmccKeypadShutdownButton"
        visible: root.showPowerActions
        enabled: root.acceptableInput
        deferForHold: true
        additionalHoldAction: true
        holdThreshold: 1000
        onClicked: root.requestPower(keyboardPressed ? Number(root.entryText) : pressedAddress, startup, false)
        onHeld: root.requestPower(pressedAddress, startup, true)
        onPressedChanged: {
            if (pressed)
                pressedAddress = Number(root.entryText)
            else if (root.pendingPower && root.pendingPower.startup === startup && !interactionCanceled)
                root.finishPower()
        }
        onPressCanceled: root.pendingPower = null
    }

    function submitTmccId() {
        if (acceptableInput)
            submitted(Number(tmccIdEntry.text))
    }

    function enterTmccDigit(digit) {
        if (tmccIdEntry.selectedText.length > 0)
            tmccIdEntry.remove(tmccIdEntry.selectionStart, tmccIdEntry.selectionEnd)
        tmccIdEntry.insert(tmccIdEntry.cursorPosition, digit)
        tmccKeypadError.text = ""
    }

    function deleteTmccDigit() {
        if (tmccIdEntry.selectedText.length > 0)
            tmccIdEntry.remove(tmccIdEntry.selectionStart, tmccIdEntry.selectionEnd)
        else if (tmccIdEntry.cursorPosition > 0)
            tmccIdEntry.remove(tmccIdEntry.cursorPosition - 1, tmccIdEntry.cursorPosition)
        tmccKeypadError.text = ""
    }

    parent: Overlay.overlay
    width: Math.max(0, Math.min(availableBounds.width - 24, 692))
    // Restore this binding after a pane-scoped popup releases its height override.
    height: implicitHeight
    x: availableBounds.x + Math.max(0, (availableBounds.width - width) / 2)
    y: availableBounds.y + Math.max(0, (availableBounds.height - height) / 2)
    modal: true
    focus: true
    padding: 16
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    component KeyButton: DialogActionButton {
        id: keyControl
        implicitHeight: 62
        focusPolicy: Qt.NoFocus
        font.bold: true
        font.pixelSize: 28
        topPadding: 8 + keyFace.topDepth
        bottomPadding: 8 + keyFace.lowerDepth

        contentItem: Item {
            BevelCaption {
                depressed: keyControl.down
                anchors.fill: parent
                visible: keyControl.text !== "⌫"
                text: keyControl.text
                font: keyControl.font
                color: keyControl.enabled ? "#ffffff" : "#7d8591"
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            BackspaceIcon {
                anchors.fill: parent
                visible: keyControl.text === "⌫"
                opacity: keyControl.enabled ? 1 : 0.45
            }
        }
        background: ButtonFace {
            id: keyFace
            beveled: keyControl.beveled
            depressed: keyControl.down
            selected: keyControl.highlighted
            focused: keyControl.activeFocus
        }
    }

    background: Rectangle {
        color: "#102858"
        radius: 14
        border.width: 1
        border.color: "#59616c"
    }
    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: root.title
                color: "#f4f6f8"
                font.pixelSize: 26
                font.bold: true
            }
            KeyButton {
                Layout.preferredWidth: 64
                Layout.preferredHeight: 64
                text: "×"
                Accessible.name: "Close keypad"
                onClicked: root.close()
            }
        }
        TextField {
            id: tmccIdEntry
            Layout.fillWidth: true
            Layout.preferredHeight: 76
            placeholderText: root.minimumId + "–" + root.maximumId
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: 28
            maximumLength: String(root.maximumId).length
            inputMethodHints: Qt.ImhDigitsOnly
            validator: IntValidator { bottom: root.minimumId; top: root.maximumId }
            onAccepted: root.submitTmccId()
            onTextEdited: tmccKeypadError.text = ""
        }
        GridLayout {
            Layout.fillWidth: true
            columns: 3
            rowSpacing: 8
            columnSpacing: 8
            Repeater {
                model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "Del", "0", "↵"]
                // Complete the shared pointer gesture on release.
                // Closing a popup on press lets the remaining gesture hit its catalog.
                KeyButton {
                    required property string modelData
                    beveled: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: root.keyHeight
                    text: modelData === "Del" ? "⌫" : modelData
                    font.pixelSize: 35
                    Accessible.name: modelData === "↵" ? "Enter" :
                                     modelData === "Del" ? "Backspace" : modelData
                    highlighted: modelData === "↵"
                    enabled: modelData !== "↵" || root.acceptableInput
                    activateOnHold: true
                    gestureHoldThreshold: Qt.styleHints.mousePressAndHoldInterval / 1000
                    onGestureHeld: {
                        if (modelData === "Del") {
                            tmccIdEntry.clear()
                            tmccKeypadError.text = ""
                        }
                    }
                    onClicked: {
                        if (modelData === "Del")
                            root.deleteTmccDigit()
                        else if (modelData === "↵")
                            root.submitTmccId()
                        else
                            root.enterTmccDigit(modelData)
                    }
                }
            }
            PowerKey { Layout.row: 4; Layout.column: 0; startup: true }
            PowerKey { Layout.row: 4; Layout.column: 2; startup: false }
        }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 16
            spacing: Math.min(72, Math.max(16, root.availableWidth - 2 * root.footerButtonWidth))
            KeyButton {
                id: closeButton
                Layout.preferredWidth: root.footerButtonWidth
                objectName: "tmccKeypadCloseButton"
                Layout.preferredHeight: root.footerKeyHeight
                text: "Close"
                font.pixelSize: 28
                onClicked: root.close()
            }
            KeyButton {
                visible: root.showSetAddress
                Layout.preferredWidth: root.footerButtonWidth
                objectName: "tmccKeypadSetAddressButton"
                Layout.preferredHeight: root.footerKeyHeight
                text: "Set"
                font.pixelSize: 28
                highlighted: true
                enabled: root.setAddressAllowed && root.acceptableInput && Number(root.entryText) !== 99
                onClicked: root.setAddressRequested(Number(root.entryText))
            }
        }
        Label {
            id: tmccKeypadError
            Layout.fillWidth: true
            visible: text.length > 0
            color: "#f0a35a"
            wrapMode: Text.WordWrap
            font.pixelSize: 14
        }
    }
}

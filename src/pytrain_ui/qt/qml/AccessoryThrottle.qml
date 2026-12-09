import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    EmergencyStopGuard { control: root }
    objectName: "tmccAccessoryThrottle"
    required property var controller
    property var accessory: ({})
    property bool deckLayout: false
    property string heldKey: ""
    property int heldAddress: 0
    property int step: 0
    property bool controllerHeld: false
    readonly property int orientation: Qt.Vertical
    readonly property bool shortThrottle: height < 360
    readonly property string accessoryKey: accessory.key || ""
    onAccessoryKeyChanged: releaseHolds()

    function releaseHolds() { endThrottle() }
    function cancelInteraction() { endThrottle() }

    border.color: "#496b9d"
    color: "#102858"
    radius: 10

    // Share the former numeric readout's line height and gap across the three actions.
    FontMetrics {
        id: formerValueMetrics
        font.pixelSize: root.shortThrottle ? 26 : 36
        font.bold: true
    }
    readonly property real actionButtonHeight: (shortThrottle ? 32 : 52)
        + (formerValueMetrics.height + (shortThrottle ? 2 : 6)) / 3

    function command(name, data) {
        root.controller.tmccCommand(root.accessory.key, root.accessory.tmccId, name, data)
    }

    function beginThrottle() {
        controllerHeld = false
        heldKey = root.accessory.key
        heldAddress = root.accessory.tmccId
    }

    function moveThrottle(value) {
        if (!heldAddress)
            return
        step = value
        root.controller.tmccCommand(heldKey, heldAddress, "RELATIVE_SPEED", value)
    }

    function endThrottle() {
        const key = heldKey
        const address = heldAddress
        const sendNeutral = !(root.deckLayout && controllerHeld)
        heldAddress = 0
        heldKey = ""
        step = 0
        controllerHeld = false
        if (address && sendNeutral)
            root.controller.tmccCommand(key, address, "RELATIVE_SPEED", 0)
    }

    function controllerMove(value) {
        if (!value) {
            if (controllerHeld) endThrottle()
            return
        }
        if (!enabled || !visible || (heldAddress && !controllerHeld)) return
        if (controllerHeld && step === value) return
        if (!controllerHeld) {
            beginThrottle()
            controllerHeld = true
        }
        moveThrottle(value)
    }

    onVisibleChanged: if (!visible) releaseHolds()
    onEnabledChanged: if (!enabled) releaseHolds()

    Timer {
        interval: 200
        repeat: true
        running: root.heldAddress > 0 && root.step !== 0
        onTriggered: root.controller.tmccCommand(root.heldKey, root.heldAddress, "RELATIVE_SPEED", root.step)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 8
        spacing: root.shortThrottle ? 2 : 6

        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            color: "#c3d3e4"
            objectName: "accessoryThrottleTitle"
            text: (root.accessory.cabKeyLabels || ({}))["RELATIVE_SPEED"] || "Current Speed"
        }

        CabButton {
            objectName: "accessoryDirectionButton"
            Layout.fillWidth: !root.deckLayout
            Layout.preferredWidth: root.deckLayout ? parent.width * 0.85 : -1
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredHeight: root.actionButtonHeight * (root.deckLayout ? 0.68 : 1)
            font.pixelSize: root.deckLayout ? 16 : 20
            text: "◀ Dir ▶"
            Accessible.name: "Toggle Direction"
            onClicked: root.command("TOGGLE_DIRECTION", 0)
        }

        RelativeStepButton { delta: 1 }

        VerticalThrottle {
            objectName: "tmccAccessoryThrottleSlider"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 70
            minimumValue: -5
            maximumValue: 5
            scaleStep: height < 170 ? 5 : 1
            springReturn: true
            controllerActive: root.controllerHeld
            value: root.step
            onGestureStarted: root.beginThrottle()
            onValueMoved: moved => root.moveThrottle(moved)
            onGestureFinished: root.endThrottle()
        }

        RelativeStepButton { delta: -1 }
    }

    component RelativeStepButton: CabButton {
        id: stepButton
        required property int delta
        objectName: delta > 0 ? "accessoryRelativePlusButton" : "accessoryRelativeMinusButton"
        Layout.fillWidth: !root.deckLayout
        Layout.preferredWidth: root.deckLayout ? parent.width * 0.85 : -1
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredHeight: root.actionButtonHeight * (root.deckLayout ? 0.68 : 1)
        text: delta > 0 ? "+" : "−"
        font.pixelSize: root.deckLayout ? 26 : 32
        onClicked: {
            root.beginThrottle()
            root.moveThrottle(delta)
            if (!isPointerPressed())
                root.endThrottle()
        }
        onReleased: if (root.step === delta) root.endThrottle()
        onPressCanceled: if (root.step === delta) root.endThrottle()
    }
}

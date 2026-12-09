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
    readonly property string heldKey: interaction.active && interaction.capturedTarget
        ? interaction.capturedTarget.key : ""
    readonly property int heldAddress: interaction.active && interaction.capturedTarget
        ? interaction.capturedTarget.address : 0
    property alias step: interaction.pendingValue
    readonly property bool controllerHeld: interaction.controllerHeld
    readonly property int orientation: Qt.Vertical
    readonly property bool shortThrottle: height < 360
    readonly property string accessoryKey: accessory.key || ""

    function releaseHolds() { endThrottle() }
    function cancelInteraction() { interaction.cancel() }

    SliderInteraction {
        id: interaction
        control: root
        minimumValue: -5
        maximumValue: 5
        springReturn: true
        confirmOnRelease: false
        repeatInterval: root.heldAddress > 0 ? 200 : 0
        targetIdentity: root.accessoryKey
        targetData: ({key: root.accessory.key || "", address: root.accessory.tmccId || 0})
        onMoved: (moved, target) => root.sendThrottle(target, moved)
        onRepeated: (repeated, target) => root.sendThrottle(target, repeated)
        onFinished: (target, source) => root.sendNeutral(target, source)
        onCanceled: (target, source, wasActive) => {
            if (wasActive) root.sendNeutral(target, source)
        }
    }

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

    function sendThrottle(target, value) {
        if (target && target.address)
            root.controller.tmccCommand(target.key, target.address, "RELATIVE_SPEED", value)
    }
    function sendNeutral(target, source) {
        if (!(root.deckLayout && source === "controller"))
            sendThrottle(target, 0)
    }
    function beginThrottle() { interaction.begin("pointer") }
    function moveThrottle(value) {
        if (heldAddress) interaction.move(value, true)
    }
    function endThrottle() { interaction.finish() }
    function controllerMove(value) {
        if (!value) {
            interaction.observeControllerNeutral()
            return
        }
        if (interaction.begin("controller")) interaction.move(value)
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

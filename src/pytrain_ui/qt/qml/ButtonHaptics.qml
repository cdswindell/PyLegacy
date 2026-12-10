import QtQuick

// Track pointer ownership; acknowledge only the control's accepted action.
PointHandler {
    id: root
    property bool manual: false
    property bool holdEnabled: false
    property var control: parent
    property bool armed: false
    property bool pulsed: false
    enabled: !manual && parent && parent.enabled && parent.visible
    acceptedButtons: Qt.LeftButton

    function begin(pointer = true) {
        finishTimer.stop()
        armed = pointer && (typeof hapticFeedback === "undefined" || !hapticFeedback ||
            typeof hapticFeedback.pointerFeedbackAllowed !== "function" || hapticFeedback.pointerFeedbackAllowed())
        pulsed = false
    }
    function commit() {
        if (!armed || pulsed) return
        pulsed = true
        if (typeof hapticFeedback !== "undefined" && hapticFeedback)
            hapticFeedback.press()
    }
    function cancel() {
        finishTimer.stop()
        armed = false
    }
    function finish() {
        // Native clicked/activated can follow pointer deactivation in this event.
        finishTimer.restart()
    }
    onActiveChanged: {
        if (active) begin()
        else finish()
    }

    property Timer finishTimer: Timer {
        interval: 0
        onTriggered: root.cancel()
    }
    property Connections acceptedAction: Connections {
        target: root.manual ? null : root.control
        ignoreUnknownSignals: true
        // Native buttons release before clicked callbacks can remove the key.
        function onReleased() { root.commit() }
        function onClicked() { root.commit() }
        function onActivated() { root.commit() }
    }
    property Connections heldAction: Connections {
        target: !root.manual && root.holdEnabled ? root.control : null
        ignoreUnknownSignals: true
        function onPressAndHold() { root.commit() }
    }
    property Connections popupAction: Connections {
        target: !root.manual && root.control && root.control.popup !== undefined
            ? root.control.popup : null
        function onAboutToShow() { root.commit() }
        function onAboutToHide() { root.commit() }
    }
}

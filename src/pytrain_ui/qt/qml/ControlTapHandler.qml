import QtQuick

TapHandler {
    id: root

    property EmergencyStopGuard stopGuard: EmergencyStopGuard { control: root }
    property bool holdEnabled: false
    property bool hapticsEnabled: false
    property TapHaptics feedback: TapHaptics {
        target: root
        enabled: root.hapticsEnabled
        acceptsTap: root.acceptsTap
        holdEnabled: root.holdEnabled
    }
    property bool immediateSingleTap: false
    property var acceptsTap: null
    property bool holdTriggered: false
    property bool interactionCanceled: false
    signal tapAccepted()
    signal tappedOnce()
    signal tappedTwice()
    signal heldGesture()

    acceptedButtons: Qt.LeftButton
    gesturePolicy: TapHandler.DragThreshold

    property DoubleTapWindow tapWindow: DoubleTapWindow {
        immediateSingleTap: root.immediateSingleTap
        onSingleTap: root.tappedOnce()
        onDoubleTap: root.tappedTwice()
    }

    function cancelInteraction() {
        interactionCanceled = true
        cancelPendingTap()
    }
    function cancelPendingTap() {
        tapWindow.stop()
    }

    onEnabledChanged: if (!enabled) cancelPendingTap()
    onCanceled: cancelPendingTap()
    onPressedChanged: if (pressed) {
        holdTriggered = false
        interactionCanceled = false
    }
    onLongPressed: {
        if (interactionCanceled) return
        cancelPendingTap()
        holdTriggered = true
        if (holdEnabled)
            heldGesture()
    }
    onTapped: point => {
        if (interactionCanceled || holdTriggered || (acceptsTap && !acceptsTap(point.position))) {
            cancelPendingTap()
            return
        }
        tapAccepted()
        tapWindow.registerTap()
    }
}

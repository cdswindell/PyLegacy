import QtQuick

// One tap streak and hold gesture for both step keys on a relative throttle.
QtObject {
    id: root
    required property Item control
    property string targetIdentity: ""
    property Item owner: null
    property int direction: 0
    property int tapCount: 0
    property int previousDirection: 0
    property double tapDeadline: 0
    property int holdInterval: 150
    property int tapInterval: 750
    readonly property bool active: owner !== null
    signal started()
    signal moved(int value)
    signal finished()

    function press(button, delta, held) {
        if (active || !control.enabled || !control.visible) return
        if (delta !== previousDirection || Date.now() > tapDeadline) tapCount = 0
        previousDirection = delta
        direction = delta
        owner = button
        started()
        moved(delta)
        holdTimer.restart()
        if (!held) release(button)
    }
    function release(button) {
        if (owner !== button) return
        if (holdTimer.running) {
            tapCount = Math.min(4, tapCount + 1)
            tapDeadline = Date.now() + tapInterval
        }
        holdTimer.stop()
        owner = null
        finished()
    }
    function cancel() {
        const wasActive = active
        holdTimer.stop()
        owner = null
        tapCount = 0
        tapDeadline = 0
        if (wasActive) finished()
    }
    onTargetIdentityChanged: cancel()
    property Timer holdTimer: Timer {
        interval: root.holdInterval
        onTriggered: {
            if (!root.active) return
            const speed = root.direction * Math.min(5, root.tapCount + 1)
            root.tapCount = 0
            root.moved(speed)
        }
    }
    property Connections availability: Connections {
        target: root.control
        function onEnabledChanged() { if (!root.control.enabled) root.cancel() }
        function onVisibleChanged() { if (!root.control.visible) root.cancel() }
    }
}

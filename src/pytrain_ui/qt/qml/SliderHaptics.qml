import QtQuick

// Observe user-movement signals, never state/value notifications or controller echoes.
QtObject {
    id: root
    required property var control
    property bool dragging: false
    property real value: 0
    property bool relative: false
    property int neutral: 0
    property int maximumLevel: 5
    property int lastValue: Math.round(value)
    onDraggingChanged: lastValue = Math.round(value)

    function moved(nextValue) {
        const step = Math.round(nextValue)
        if (!dragging || !control.enabled || !control.visible || step === lastValue)
            return
        lastValue = step
        if (relative && step === neutral) return
        if (typeof hapticFeedback !== "undefined" && hapticFeedback) {
            if (relative) hapticFeedback.pressLevel(Math.abs(step - neutral), maximumLevel)
            else hapticFeedback.press()
        }
    }
    property Connections movement: Connections {
        target: root.control
        ignoreUnknownSignals: true
        function onMoved() { root.moved(root.control.value) }
        function onValueMoved(value) { root.moved(value) }
    }
}

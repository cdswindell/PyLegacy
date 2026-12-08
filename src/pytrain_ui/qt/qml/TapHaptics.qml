import QtQuick

// Observe accepted row gestures without adding another input handler or command path.
Connections {
    id: root
    property var acceptsTap: null
    property bool holdEnabled: false
    property bool held: false

    function pulse(position) {
        if (acceptsTap && !acceptsTap(position))
            return
        if (typeof hapticFeedback !== "undefined" && hapticFeedback)
            hapticFeedback.press()
    }
    function onPressedChanged() {
        if (target && target.pressed)
            held = false
    }
    function onLongPressed() {
        held = true
        if (holdEnabled)
            pulse(target.point.position)
    }
    function onTapped(point) {
        if (!held)
            pulse(point.position)
    }
}

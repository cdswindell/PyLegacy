import QtQuick

// Passive observation leaves all command, hold, double-tap, and drag handling intact.
PointHandler {
    enabled: parent.enabled && parent.visible
    acceptedButtons: Qt.LeftButton
    onActiveChanged: if (active && typeof hapticFeedback !== "undefined" && hapticFeedback)
        hapticFeedback.press()
}

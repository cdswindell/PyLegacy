import QtQuick

// Each input owns its cancellation; no visual-tree traversal or private child lookup.
Connections {
    required property var control
    target: typeof emergencyStopController === "undefined" ? null : emergencyStopController
    function onStopped() { control.cancelInteraction() }
}

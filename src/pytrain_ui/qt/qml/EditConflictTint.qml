import QtQuick

Rectangle {
    // Render inside an existing background without changing the field's geometry.
    required property bool conflicted
    objectName: "externalEditConflictTint"
    anchors.fill: parent
    visible: conflicted
    color: "#a12d37"
    opacity: 0.8
    radius: 4
    border.width: 2
    border.color: "#ffb0b5"
}

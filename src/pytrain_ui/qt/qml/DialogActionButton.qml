import QtQuick

FunctionButton {
    id: root

    // Keep the existing Basic Button skins while sharing input and pointer feedback.
    activateOnRelease: true
    acceptReturnKey: false
    pointerGesturePolicy: TapHandler.ReleaseWithinBounds
    pointerTarget: Item { parent: root; anchors.fill: parent }
    focusPolicy: Qt.platform.os === "osx" ? Qt.TabFocus : Qt.StrongFocus
    property alias highlighted: root.selected
    readonly property bool down: visualPressed

    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
        implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
        implicitContentHeight + topPadding + bottomPadding)
    padding: 6
    spacing: 6
    topPadding: padding
    bottomPadding: padding
    leftPadding: padding + 2
    rightPadding: padding + 2
    Accessible.role: Accessible.Button
}

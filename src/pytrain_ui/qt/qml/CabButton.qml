import QtQuick
import QtQuick.Controls

Control {
    id: root

    property string text: ""
    property bool beveled: false
    property bool selected: false
    property real bevelCaptionHeight: 0
    readonly property real lowerBevelHeight: buttonFace.lowerDepth
    property bool activateOnRelease: false
    property bool activateOnHold: false
    property bool distinguishDoubleClick: false
    property bool holdWithinBounds: false
    property bool mouseHoldEnabled: false
    property bool repeatWhileHeld: false
    property int repeatInterval: 250
    property color normalColor: "transparent"
    property color selectedColor: "#246aa0"
    property color selectedAccent: "transparent"
    property color pressedColor: "#5c9fc6"
    property bool interactionCanceled: false
    property bool commandPressed: false
    property bool destroying: false
    function finishPress() {
        if (commandPressed) {
            commandPressed = false
            released()
        }
    }
    ScrollPressGuard {
        id: pressGuard
        control: root
        onActivated: {
            root.commandPressed = true
            root.clicked()
            // A click handler may synchronously replace this button's delegate.
            if (!root.destroying && !root.isPointerPressed())
                root.finishPress()
        }
    }
    function cancelInteraction() {
        interactionCanceled = true
        doubleTapTimer.stop()
        keyboardPressed = false
        pressGuard.cancel()
        if (commandPressed) {
            commandPressed = false
            pressCanceled()
        }
    }
    readonly property bool pressed: isPointerPressed() && !interactionCanceled

    function isPointerPressed() {
        return tapHandler.pressed || touchHandler.pressed
    }
    property bool keyboardPressed: false
    property bool externalPressed: false
    readonly property bool visualPressed: pressed || keyboardPressed || externalPressed

    onActiveFocusChanged: if (!activeFocus) keyboardPressed = false
    onEnabledChanged: if (!enabled) cancelInteraction()
    onVisibleChanged: if (!visible) cancelInteraction()
    Component.onDestruction: {
        destroying = true
        cancelInteraction()
    }

    DoubleTapWindow {
        id: doubleTapTimer
        onSingleTap: root.clicked()
        onDoubleTap: root.doubleClicked()
    }

    signal clicked()
    signal released()
    signal pressCanceled()
    signal doubleClicked()
    signal gestureHeld()

    implicitHeight: 62
    font.pixelSize: 20
    font.bold: true
    focusPolicy: Qt.StrongFocus
    topPadding: padding + buttonFace.topDepth
    bottomPadding: padding + buttonFace.lowerDepth
    leftPadding: padding + 8
    rightPadding: leftPadding

    contentItem: BevelCaption {
        objectName: "cabButtonLabel"
        depressed: root.visualPressed
        text: root.text
        font: root.font
        color: root.enabled ? "#ffffff" : "#7d8591"
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: Math.max(10, Math.floor(root.font.pixelSize * 0.7))
        elide: Text.ElideRight
    }

    background: ButtonFace {
        id: buttonFace
        beveled: root.beveled
        captionHeight: root.bevelCaptionHeight
        depressed: root.visualPressed
        selected: root.selected
        focused: root.activeFocus
        accent: root.normalColor
        selectedAccent: root.selectedAccent
    }

    component ButtonTapHandler: TapHandler {
        property bool holdTriggered: false
        enabled: root.enabled
        acceptedButtons: Qt.LeftButton
        longPressThreshold: root.holdWithinBounds ? 0.55 : undefined
        onTapped: {
            if (root.interactionCanceled)
                return
            if (root.distinguishDoubleClick && !holdTriggered) {
                doubleTapTimer.registerTap()
            } else if (root.activateOnRelease && !root.distinguishDoubleClick) {
                root.clicked()
            } else if (!root.distinguishDoubleClick) {
                pressGuard.commit()
            }
        }
        onLongPressed: {
            if (root.interactionCanceled)
                return
            if (root.activateOnHold || (root.distinguishDoubleClick &&
                (root.mouseHoldEnabled || point.device.type === PointerDevice.TouchScreen))) {
                holdTriggered = true
                doubleTapTimer.stop()
                root.gestureHeld()
            }
        }
        onPressedChanged: {
            if (pressed) {
                root.interactionCanceled = false
                holdTriggered = false
                if (!root.activateOnRelease && !root.distinguishDoubleClick)
                    pressGuard.begin()
                else
                    pressGuard.prepare()
            } else {
                pressGuard.finish()
                root.finishPress()
            }
        }
        onCanceled: {
            root.cancelInteraction()
        }
    }

    ButtonTapHandler {
        id: tapHandler
        acceptedDevices: root.holdWithinBounds
            ? PointerDevice.AllDevices & ~PointerDevice.TouchScreen : PointerDevice.AllDevices
    }

    ButtonTapHandler {
        id: touchHandler
        enabled: root.enabled && root.holdWithinBounds
        acceptedDevices: PointerDevice.TouchScreen
        gesturePolicy: pressGuard.scrollable ? TapHandler.DragThreshold : TapHandler.DragWithinBounds
    }

    Timer {
        interval: root.repeatInterval
        repeat: true
        running: root.visible && root.enabled && !root.interactionCanceled && root.repeatWhileHeld && root.commandPressed && root.pressed
        onTriggered: root.clicked()
    }

    Keys.onPressed: function(event) {
        if (!root.enabled || event.isAutoRepeat)
            return
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.keyboardPressed = true
            root.clicked()
            event.accepted = true
        }
    }
    Keys.onReleased: function(event) {
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.keyboardPressed = false
            event.accepted = true
        }
    }

}

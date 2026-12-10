import QtQuick

CabButton {
    id: root
    required property int delta
    property QtObject relativeInput: null
    // Finger drift inside a fixed control must not terminate a held rate.
    holdWithinBounds: false
    pointerGesturePolicy: TapHandler.DragThreshold
    boundedPointer: true
    pointerDragThreshold: Math.ceil(Math.sqrt(width * width + height * height))
    onPointerInsideChanged: if (relativeInput && commandPressed && !pointerInside && isPointerPressed()) cancelInteraction()
    onClicked: if (relativeInput)
        relativeInput.press(root, delta, isPointerPressed() || keyboardPressed)
    onReleased: if (relativeInput) relativeInput.release(root)
    onPressCanceled: if (relativeInput) relativeInput.cancel()
}

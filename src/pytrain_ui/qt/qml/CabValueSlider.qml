import QtQuick
import QtQuick.Controls

// Absolute draft control: share the cab grip without the relative throttle's spring return.
Slider {
    id: root
    property string caption: "LEVEL"
    property bool controllerEnabled: true
    property int controllerDirection: 0
    property int controllerRepeatInterval: 100

    implicitWidth: 240
    implicitHeight: 80
    padding: 8
    stepSize: 1
    snapMode: Slider.SnapAlways

    function controllerStep() {
        if (!controllerEnabled || !visible || !enabled || pressed || !controllerDirection) return
        const next = Math.max(from, Math.min(to, Math.round(value) + controllerDirection * stepSize))
        if (next === value) return
        value = next
        moved()
    }
    function controllerMove(direction, repeatInterval) {
        if (!controllerEnabled) direction = 0
        controllerRepeatInterval = Math.max(50, repeatInterval)
        if (controllerDirection === direction) return
        controllerDirection = direction
        controllerStep()
    }
    onControllerEnabledChanged: if (!controllerEnabled) controllerDirection = 0
    onPressedChanged: if (pressed) controllerDirection = 0
    onVisibleChanged: if (!visible) controllerDirection = 0
    onEnabledChanged: if (!enabled) controllerDirection = 0
    Timer {
        objectName: "cabValueRepeat"
        interval: root.controllerRepeatInterval
        repeat: true
        running: root.controllerEnabled && root.visible && root.enabled && root.controllerDirection !== 0 && !root.pressed
        onTriggered: root.controllerStep()
    }
    SliderHaptics {
        control: root
        dragging: root.pressed || root.controllerDirection !== 0
        value: Math.round(root.value)
    }
    background: Rectangle {
        objectName: "cabValueSliderTrough"
        x: root.leftPadding
        y: (root.height - height) / 2
        width: root.availableWidth
        height: 8
        radius: 4
        color: "#141e29"
        border.color: "#536579"
        opacity: root.enabled ? 1 : 0.5
    }
    handle: Item {
        objectName: "cabValueSliderHandle"
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: (root.height - height) / 2
        width: 112
        height: 72
        opacity: root.enabled ? 1 : 0.5
        Rectangle {
            anchors.centerIn: parent
            width: 18
            height: parent.height
            radius: 8
            color: "#111e28"
            border.color: "#698492"
        }
        ThrottleGrip {
            objectName: "cabValueSliderGrip"
            anchors.centerIn: parent
            width: parent.width
            height: 48
            caption: root.caption
            valueText: String(Math.round(root.value))
            largeTouch: true
            pressed: root.pressed || root.controllerDirection !== 0
        }
    }
}

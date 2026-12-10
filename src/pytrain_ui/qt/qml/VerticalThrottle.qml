import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    EmergencyStopGuard { control: root }
    property bool destroying: false
    Component.onDestruction: destroying = true

    property int minimumValue: 0
    property int maximumValue: 199
    property int value: 0
    property int currentSpeed: value
    property alias pendingValue: interaction.pendingValue
    property alias awaitingConfirmation: interaction.awaitingConfirmation
    property bool largeTouch: false
    property real thumbScale: 1
    property real thumbHeightScale: 1
    property bool smoothValueChanges: false
    property real scaleLabelSize: largeTouch ? 14 : 11
    property bool springReturn: false
    property bool controllerActive: false
    property int scaleStep: 20
    property int valueStep: 1
    property string handleCaption: springReturn ? "RELATIVE" : "TARGET"
    property string valueSuffix: ""
    property bool muted: false
    readonly property int scaleCount: Math.floor((maximumValue - minimumValue) / scaleStep) + 1
    readonly property bool dragging: pointer.pressed && !interactionCanceled
    readonly property real activeHeight: Math.max(1, height)
    signal valueCommitted(int value)
    signal gestureStarted()
    signal valueMoved(int value)
    signal gestureFinished()

    SliderHaptics {
        control: root
        dragging: root.springReturn && root.dragging
        value: root.pendingValue
        relative: true
        maximumLevel: Math.max(Math.abs(root.minimumValue), Math.abs(root.maximumValue))
    }

    onSpringReturnChanged: gestureFinished()

    property alias interactionCanceled: interaction.interactionCanceled
    function cancelInteraction() { interaction.cancel() }

    SliderInteraction {
        id: interaction
        control: root
        minimumValue: root.minimumValue
        maximumValue: root.maximumValue
        valueStep: root.valueStep
        value: root.value
        springReturn: root.springReturn
        pointerPressed: pointer.pressed
        externalControllerActive: root.controllerActive
        inverted: true
        onStarted: if (root.springReturn) root.gestureStarted()
        onMoved: moved => root.valueMoved(moved)
        onCommitted: committed => root.valueCommitted(committed)
        onFinished: if (root.springReturn) root.gestureFinished()
        onCanceled: if (root.springReturn) root.gestureFinished()
    }

    implicitWidth: 112
    implicitHeight: 520

    function clamp(v) { return interaction.clamp(v) }
    function displayValue() { return destroying ? (springReturn ? 0 : value) : interaction.displayValue() }
    function commit(v) { interaction.commit(v) }

    function valueToY(v) {
        // Geometry can invalidate while the child's JavaScript context is disposed.
        if (destroying) return 0
        const frac = interaction.valueToFraction(v)
        return rail.y + frac * (rail.height - handle.height)
    }

    function yToValue(y) {
        const travel = Math.max(1, rail.height - handle.height)
        const frac = Math.max(0, Math.min(1, (y - rail.y) / travel))
        return interaction.fractionToValue(frac)
    }

    Rectangle {
        id: trough

        anchors.horizontalCenter: rail.horizontalCenter
        anchors.top: rail.top
        height: rail.height
        width: Math.max(0, Math.min(46, root.width - 8))
        radius: 12
        gradient: Gradient {
            GradientStop { position: 0; color: "#10151c" }
            GradientStop { position: 1; color: "#303a46" }
        }
        border.width: 1
        border.color: "#4e5662"
    }

    Repeater {
        model: root.scaleCount
        Text {
            required property int index
            readonly property int stepValue: root.minimumValue + index * root.scaleStep
            anchors.right: parent.right
            anchors.rightMargin: 3
            y: root.valueToY(stepValue) + handle.height / 2 - height / 2
            text: stepValue
            font.pixelSize: root.scaleLabelSize
            color: "#c1d8eb"
        }
    }

    Rectangle {
        id: rail
        x: Math.round(handle.x + handle.width * 0.35 - width / 2)
        anchors.top: parent.top
        height: root.activeHeight
        width: 8
        radius: 4
        color: "#10151b"
        border.color: "#536170"
    }

    Rectangle {
        id: rampBand
        objectName: "throttleRampBand"

        readonly property real currentY: root.valueToY(root.currentSpeed) + handle.height / 2
        readonly property real targetY: root.valueToY(root.value) + handle.height / 2

        anchors.horizontalCenter: rail.horizontalCenter
        y: Math.min(currentY, targetY)
        width: Math.max(0, trough.width - 2)
        height: Math.abs(targetY - currentY)
        visible: root.enabled && !root.springReturn && height > 0
        color: "#65451f"

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: rail.width
            height: parent.height
            color: "#402d18"
            border.color: "#d4a151"
        }
    }

    Repeater {
        model: root.scaleCount

        Rectangle {
            required property int index
            readonly property int stepValue: root.minimumValue + index * root.scaleStep
            width: root.largeTouch ? 10 : 7
            height: 2
            x: trough.x + trough.width - width / 2
            y: Math.round(root.valueToY(stepValue) + (handle.height - height) / 2)
            color: "#a9bfd3"
        }
    }

    Rectangle {
        anchors.horizontalCenter: rail.horizontalCenter
        width: 18
        height: Math.min(root.height, handle.height + 22)
        y: Math.max(0, Math.min(root.height - height, handle.y - 11))
        radius: 8
        color: "#111e28"
        border.color: "#698492"
    }

    ThrottleGrip {
        id: handle
        objectName: "throttleThumb"
        compactLabel: root.thumbHeightScale < 1
        width: Math.max(0, Math.min((root.largeTouch ? 144 : 96) * root.thumbScale, root.width - (root.largeTouch ? 31 : 24)))
        height: Math.round((root.largeTouch ? 74 : 54) * 0.8) * root.thumbScale * root.thumbHeightScale
        x: 2
        y: root.valueToY(root.displayValue())
        Behavior on y {
            enabled: root.smoothValueChanges && !root.springReturn && !root.dragging
            NumberAnimation { duration: 100; easing.type: Easing.Linear }
        }
        valueText: root.displayValue() + root.valueSuffix
        caption: root.handleCaption
        largeTouch: root.largeTouch
        muted: root.muted
        pressed: pointer.pressed
    }

    MouseArea {
        id: pointer
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        property real grabOffset: 0

        function moveTo(y) {
            const nextValue = root.yToValue(y - grabOffset)
            interaction.move(nextValue)
        }

        onPressed: function(event) {
            const thumbY = root.valueToY(root.displayValue())
            const onThumb = event.x >= handle.x && event.x <= handle.x + handle.width
                && event.y >= thumbY && event.y <= thumbY + handle.height
            grabOffset = onThumb ? event.y - thumbY : handle.height / 2
            interaction.begin("pointer")
            moveTo(event.y)
        }
        onPositionChanged: function(event) {
            if (pressed && !root.interactionCanceled)
                moveTo(event.y)
        }
        onReleased: function(event) {
            if (root.interactionCanceled)
                return
            interaction.finish(true, root.yToValue(event.y - grabOffset))
        }
        onCanceled: root.cancelInteraction()
    }
}

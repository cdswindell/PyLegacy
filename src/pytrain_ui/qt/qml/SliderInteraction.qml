import QtQuick

// State and timing only. Each skin retains its native grabbing and pixel geometry.
QtObject {
    id: root
    required property Item control
    property int minimumValue: 0
    property int maximumValue: 199
    property int valueStep: 1
    property int value: 0
    property int neutral: 0
    property int orientation: Qt.Vertical
    property bool inverted: false
    property bool springReturn: false
    property bool pointerPressed: false
    property bool externalControllerActive: false

    property bool confirmOnRelease: true
    property bool confirmUnchanged: true
    property bool resetDraftOnTimeout: true
    property bool trackRelativeFeedback: true
    property bool resetOnSpringReturnChange: false
    property bool clampDraftOnRangeChange: false
    property bool cancelWhenUnavailable: true
    property bool resetLastForController: true
    property int confirmationInterval: 900
    property int repeatInterval: 0

    property int pendingValue: value
    property bool awaitingConfirmation: false
    property bool interactionCanceled: false
    property string activeSource: ""
    readonly property bool active: activeSource.length > 0
    readonly property bool controllerHeld: activeSource === "controller"
    property string targetIdentity: ""
    property var targetData: null
    property string capturedIdentity: ""
    property var capturedTarget: null
    property int lastSent: neutral

    signal started(var target, string source)
    signal moved(int value, var target, string source)
    signal committed(int value)
    signal finished(var target, string source)
    signal canceled(var target, string source, bool wasActive)
    signal repeated(int value, var target, string source)
    signal draftReset(int value)

    function clamp(v) {
        return Math.max(minimumValue, Math.min(maximumValue, v))
    }
    function valueToFraction(v) {
        const fraction = (clamp(v) - minimumValue) / Math.max(1, maximumValue - minimumValue)
        return inverted ? 1 - fraction : fraction
    }
    function fractionToValue(fraction) {
        const fractionInRange = Math.max(0, Math.min(1, fraction))
        const logicalFraction = inverted ? 1 - fractionInRange : fractionInRange
        return clamp(minimumValue + valueStep * Math.round(
            logicalFraction * (maximumValue - minimumValue) / valueStep))
    }
    function displayValue() {
        if (springReturn)
            return active || externalControllerActive ? pendingValue : neutral
        return active || pointerPressed || awaitingConfirmation ? pendingValue : value
    }
    function stopConfirmation() {
        awaitingConfirmation = false
        confirmationTimer.stop()
    }
    function begin(source, initialValue = springReturn ? neutral : value) {
        if (!control.enabled || !control.visible ||
                (source === "controller" && (pointerPressed || (active && !controllerHeld))))
            return false
        if (source === "controller" && controllerHeld)
            return true
        interactionCanceled = false
        stopConfirmation()
        capturedIdentity = targetIdentity
        capturedTarget = targetData ? Object.assign({}, targetData) : null
        pendingValue = clamp(initialValue)
        if (source !== "controller" || resetLastForController) lastSent = neutral
        activeSource = source
        started(capturedTarget, source)
        return true
    }
    function move(v, force = false) {
        if (!active || interactionCanceled || capturedIdentity !== targetIdentity ||
                !control.enabled || !control.visible)
            return false
        const nextValue = clamp(v)
        if (!force && nextValue === pendingValue)
            return false
        pendingValue = nextValue
        moved(pendingValue, capturedTarget, activeSource)
        return true
    }
    function commit(v) {
        pendingValue = clamp(v)
        awaitingConfirmation = confirmUnchanged || pendingValue !== value
        if (awaitingConfirmation) confirmationTimer.restart()
        else confirmationTimer.stop()
        committed(pendingValue)
    }
    function finish(clearLast = true, finalValue = pendingValue) {
        if (!active || interactionCanceled)
            return
        const target = capturedTarget
        const source = activeSource
        if (springReturn) pendingValue = neutral
        else if (confirmOnRelease) commit(finalValue)
        draftReset(pendingValue)
        activeSource = ""
        if (clearLast) lastSent = neutral
        finished(target, source)
    }
    function reset(clearLast = true) {
        const target = capturedTarget
        const source = activeSource
        stopConfirmation()
        activeSource = ""
        pendingValue = springReturn ? neutral : value
        draftReset(pendingValue)
        if (clearLast) lastSent = neutral
        if (source.length) finished(target, source)
    }
    function cancel() {
        const target = capturedTarget
        const source = activeSource
        interactionCanceled = true
        stopConfirmation()
        activeSource = ""
        pendingValue = springReturn ? neutral : value
        draftReset(pendingValue)
        lastSent = neutral
        canceled(target, source, source.length > 0)
    }
    function observeControllerNeutral() {
        if (controllerHeld) finish()
        interactionCanceled = false
    }
    function acceptsDelivery(v, repeated = false) {
        if (!active || interactionCanceled || capturedIdentity !== targetIdentity ||
                !control.enabled || !control.visible)
            return false
        const nextValue = Math.round(v)
        const accepted = nextValue !== neutral && (repeated || nextValue !== lastSent)
        lastSent = nextValue
        return accepted
    }
    function acceptsTap(v) {
        if (interactionCanceled || capturedIdentity !== targetIdentity ||
                !control.enabled || !control.visible)
            return false
        const nextValue = Math.round(v)
        const accepted = nextValue === neutral || nextValue !== lastSent
        lastSent = nextValue
        return accepted
    }

    onValueChanged: {
        if (pointerPressed) return
        if (awaitingConfirmation) {
            if (value !== pendingValue) return
            stopConfirmation()
        }
        if (!springReturn || trackRelativeFeedback) pendingValue = clamp(value)
    }
    onMaximumValueChanged: if (clampDraftOnRangeChange) pendingValue = clamp(pendingValue)
    onSpringReturnChanged: if (resetOnSpringReturnChange) {
        stopConfirmation()
        pendingValue = springReturn ? neutral : clamp(value)
    }
    onTargetIdentityChanged: reset()

    property Connections availability: Connections {
        target: root.control
        function onEnabledChanged() {
            if (!root.control.enabled) {
                if (root.cancelWhenUnavailable) root.cancel()
                else root.reset()
            }
        }
        function onVisibleChanged() {
            if (!root.control.visible) {
                if (root.cancelWhenUnavailable) root.cancel()
                else root.reset()
            }
        }
    }
    property Timer confirmationTimer: Timer {
        interval: root.confirmationInterval
        onTriggered: {
            root.awaitingConfirmation = false
            if (root.resetDraftOnTimeout) root.pendingValue = root.value
        }
    }
    property Timer repeatTimer: Timer {
        interval: Math.max(1, root.repeatInterval)
        repeat: true
        running: root.repeatInterval > 0 && root.active && !root.interactionCanceled &&
            root.control.enabled && root.control.visible && root.pendingValue !== root.neutral &&
            root.capturedIdentity === root.targetIdentity
        onTriggered: root.repeated(root.pendingValue, root.capturedTarget, root.activeSource)
    }
}

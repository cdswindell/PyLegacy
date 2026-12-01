import QtQuick

QtObject {
    id: root
    required property Item control
    property bool committed: false
    property bool canceled: false
    readonly property bool scrollable: {
        let ancestor = control.parent
        while (ancestor) {
            if (ancestor instanceof Flickable && ancestor.interactive)
                return true
            ancestor = ancestor.parent
        }
        return false
    }
    signal activated()

    // Give the parent Flickable time to claim a drag before sending a press.
    // A completed short tap commits immediately; non-scrolling controls stay immediate.
    property Timer settle: Timer {
        interval: 180
        onTriggered: root.commit()
    }

    function prepare() {
        settle.stop()
        committed = false
        canceled = false
    }
    function begin() {
        prepare()
        if (scrollable)
            settle.start()
        else
            commit()
    }
    function commit() {
        if (committed || canceled || !control.enabled || !control.visible)
            return
        committed = true
        activated()
    }
    function finish() { settle.stop() }
    function cancel() {
        settle.stop()
        canceled = true
    }
}

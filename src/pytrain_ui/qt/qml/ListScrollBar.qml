import QtQuick
import QtQuick.Controls

ScrollBar {
    id: root

    // Apply overflow after the current layout pass. Reading size in a delegate's
    // width binding can re-enter ListView layout during scope/model replacement.
    property int gutterWidth: 0
    property int gutterGap: 6
    property bool hideWhenNotNeeded: false
    readonly property bool needed: policy === ScrollBar.AlwaysOn ||
        (policy === ScrollBar.AsNeeded && size < 1)
    Binding {
        target: root
        property: "visible"
        when: root.hideWhenNotNeeded
        value: root.needed
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root
        property: "gutterWidth"
        value: root.needed ? root.width + root.gutterGap : 0
        delayed: true
    }
    policy: ScrollBar.AsNeeded
    width: 10
    padding: 1
    minimumSize: 0.08

    background: Rectangle {
        radius: width / 2
        color: "#18232e"
    }

    contentItem: Rectangle {
        implicitWidth: 8
        radius: width / 2
        color: root.pressed ? "#78c9ff" : "#87a9c2"
    }
}

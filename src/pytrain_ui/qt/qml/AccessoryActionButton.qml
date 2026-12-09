import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

CabButton {
    id: root

    required property var controller
    required property int tmccId
    required property string deviceKind
    required property string action
    property int heldAddress: 0
    property bool trackingPress: false
    property real iconSize: compact ? 18 : 32
    signal accessoryPressChanged(bool active)

    activateOnRelease: action !== "HOLD"

    contentItem: Item {
        implicitWidth: caption.implicitWidth
        implicitHeight: caption.implicitHeight
        Row {
            id: caption
            objectName: "accessoryActionCaption"
            anchors.centerIn: parent
            spacing: root.compact ? 4 : 6
            PowerIcon {
                visible: root.action === "ON" || root.action === "OFF"
                powerOn: root.action === "ON"
                depressed: root.visualPressed
                opacity: root.enabled ? 1 : 0.5
                width: root.iconSize
                height: width
                anchors.verticalCenter: parent.verticalCenter
            }
            Label {
                text: root.text
                font: root.font
                color: root.enabled ? "#ffffff" : "#7d8591"
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
            }
        }
    }

    Item {
        objectName: "asc2HoldDecoration"
        visible: root.deviceKind === "ASC2" && root.action === "HOLD"
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: root.compact ? 3 : 7
        width: root.compact ? 12 : 17
        height: root.compact ? 12 : 16
        opacity: root.enabled ? 1 : 0.45

        Text {
            anchors.centerIn: parent
            text: "↻"
            color: "#ffffff"
            font.pixelSize: root.compact ? 12 : 18
        }
    }

    function releaseAccessory() {
        if (!heldAddress)
            return
        const address = heldAddress
        heldAddress = 0
        if (controller)
            controller.holdQuickAction(address, false)
    }

    onClicked: {
        if (action === "HOLD" && deviceKind === "ASC2" && !heldAddress) {
            heldAddress = tmccId
            controller.holdQuickAction(heldAddress, true)
        } else if (action !== "HOLD") {
            controller.quickAction(action, tmccId, deviceKind)
        }
    }
    function trackPress(active) {
        if (trackingPress === active)
            return
        trackingPress = active
        accessoryPressChanged(active)
    }

    onPressedChanged: {
        trackPress(pressed)
    }
    onReleased: releaseAccessory()
    onPressCanceled: releaseAccessory()
    onEnabledChanged: if (!enabled) releaseAccessory()
    onVisibleChanged: if (!visible) releaseAccessory()
    Component.onDestruction: {
        releaseAccessory()
        trackPress(false)
    }
}

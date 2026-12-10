import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root

    required property var entry
    required property var controller
    property int heldAddress: 0
    readonly property bool relay: !entry.uncoupler && (entry.kind === "BPC2" || entry.kind === "ASC2")
    readonly property bool operating: entry.kind === "OPERATING"
    readonly property bool sensor: entry.kind === "SENSOR"
    property bool holdActive: false
    property bool stateOn: false
    property bool stateOff: false
    readonly property Item actionPanel: relay ? quickActions : directActions
    readonly property real actionWidth: Math.floor(Math.max(70, Math.min(92,
        (details.width - 64 - 24 * entry.quickActions.length) / Math.max(1, entry.quickActions.length))))
    readonly property string detailText: operating ? entry.stateSummary || "" : sensor
        ? entry.sensorOption || "Not configured" : relay ? entry.lcsAssociations || "" : ""

    signal accessoryRequested(string key)
    signal infoRequested(string key)
    signal editRequested(int tmccId, string kind)
    signal accessoryPressChanged(bool active)
    signal momentaryChanged(var owner, bool active)
    signal actionAccepted()
    signal powerActionTriggered()

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 6
        anchors.rightMargin: 10
        anchors.topMargin: 9
        anchors.bottomMargin: 9
        spacing: 14

        ColumnLayout {
            Layout.minimumWidth: 68
            Layout.maximumWidth: 68
            Layout.preferredWidth: 68
            spacing: 5
            RosterIdBadge {
                objectName: "accessoryIdBadge"
                Layout.preferredWidth: 68
                Layout.preferredHeight: 84
                numberScale: 1.5
                secondaryScale: 1.25
                border.color: root.entry.categoryAccent || "#596574"
                border.width: 2
                abbreviation: root.operating ? "OP" : root.entry.kind === "TMCC" ? "ACC"
                    : root.sensor ? "IRDA" : root.entry.kind
                tmccId: root.entry.primaryTmccId
                roadNumber: root.entry.roadNumber || ""
            }
            Label {
                objectName: "largeAccessoryPowerState"
                visible: root.relay
                Layout.fillWidth: true
                text: root.stateOn ? "On" : root.stateOff ? "Off" : ""
                font.pixelSize: 16
                font.bold: true
                color: root.stateOn ? "#73d38a" : "#ffffff"
                horizontalAlignment: Text.AlignHCenter
            }
        }
        Rectangle {
            objectName: "accessoryRosterArtworkTile"
            visible: root.operating
            Layout.minimumWidth: 109
            Layout.maximumWidth: 109
            Layout.preferredWidth: 109
            Layout.preferredHeight: 84
            color: "#ffffff"
            radius: 3
            border.width: 1
            border.color: "#b8c7d4"
            Image {
                objectName: "accessoryRosterArtwork"
                anchors.fill: parent
                anchors.margins: 4
                visible: root.entry.imageSource.length > 0
                source: visible ? root.entry.imageSource : ""
                fillMode: Image.PreserveAspectFit
                asynchronous: true
            }
        }
        Item {
            id: details
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0

            RosterWrappedTitle {
                visible: root.entry.kind !== "ASC2"
                objectName: visible ? "accessoryRoadNameLabel" : ""
                anchors.fill: parent
                anchors.rightMargin: root.operating ? directActions.width + 8 : 0
                text: root.entry.roadName
                font.pixelSize: 36
                detailText: root.detailText
                detailObjectName: root.operating ? "accessoryStateSummary" : "accessoryAssociations"
                detailPixelSize: root.operating ? 18 : root.sensor ? 20 : 13
                detailColor: root.operating ? "#8fc9ef" : "#b8c0ca"
                obstacleWidth: root.operating ? 0 : root.actionPanel.width
                obstacleHeight: root.operating ? 0 : 64
            }
            ColumnLayout {
                visible: root.entry.kind === "ASC2"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                spacing: 3
                MarqueeLabel {
                    objectName: visible ? "accessoryRoadNameLabel" : ""
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: root.entry.roadName
                    font.pixelSize: 36
                    color: "#f4f6f8"
                }
                Label {
                    objectName: "accessoryAssociations"
                    Layout.fillWidth: true
                    text: root.detailText
                    visible: !!text
                    font.pixelSize: 13
                    color: "#b8c0ca"
                    wrapMode: Text.WordWrap
                }
            }
            RowLayout {
                id: quickActions
                objectName: "accessoryQuickActions"
                visible: root.relay
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                spacing: 24
                Repeater {
                    model: root.entry.quickActions
                    AccessoryActionButton {
                        id: actionKey
                        required property var modelData
                        onHeldAddressChanged: root.momentaryChanged(actionKey, heldAddress !== 0)
                        Connections {
                            target: actionKey
                            function onClicked() {
                                root.actionAccepted()
                                if (actionKey.action !== "HOLD") root.powerActionTriggered()
                            }
                        }
                        controller: root.controller
                        tmccId: root.entry.primaryTmccId
                        deviceKind: root.entry.kind
                        action: modelData.key
                        compact: true
                        iconSize: root.actionWidth >= 88 ? 24 : 18
                        Layout.minimumWidth: root.actionWidth
                        Layout.maximumWidth: root.actionWidth
                        Layout.preferredWidth: root.actionWidth
                        Layout.minimumHeight: 64
                        Layout.maximumHeight: 64
                        Layout.preferredHeight: 64
                        text: modelData.label
                        Accessible.name: modelData.label
                        font.pixelSize: root.actionWidth >= 88 ? 24 : 21
                        font.bold: true
                        feedbackPressed: modelData.key === "HOLD" && root.holdActive
                        selected: modelData.key === "ON" ? root.stateOn : modelData.key === "OFF" ? root.stateOff
                            : modelData.selected || root.heldAddress !== 0 || actionKey.feedbackPressed
                        enabled: modelData.enabled === undefined || modelData.enabled
                        onAccessoryPressChanged: active => root.accessoryPressChanged(active)
                    }
                }
                RosterEditButton {
                    largeRow: true
                    objectName: "accessoryEditButton"
                    Layout.minimumWidth: 64
                    Layout.maximumWidth: 64
                    Layout.preferredWidth: 64
                    Layout.minimumHeight: 64
                    Layout.maximumHeight: 64
                    Layout.preferredHeight: 64
                    onClicked: root.editRequested(root.entry.primaryTmccId, root.entry.kind)
                }
            }
            RowLayout {
                id: directActions
                visible: !root.relay
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.top: root.operating ? parent.top : undefined
                spacing: 24
                CabButton {
                    objectName: "accessoryOpenButton"
                    Layout.preferredWidth: 48
                    Layout.minimumWidth: 48
                    Layout.maximumWidth: 48
                    Layout.preferredHeight: 64
                    Layout.minimumHeight: 64
                    Layout.maximumHeight: 64
                    text: "›"
                    Accessible.name: "Open controls"
                    font.pixelSize: 34
                    activateOnRelease: true
                    onClicked: root.accessoryRequested(root.entry.key)
                }
                RosterEditButton {
                    largeRow: true
                    objectName: root.entry.kind === "TMCC" ? "tmccAccessoryEditButton" : "accessoryEditButton"
                    visible: !root.operating
                    Layout.preferredWidth: 64
                    Layout.minimumWidth: 64
                    Layout.maximumWidth: 64
                    Layout.preferredHeight: 64
                    Layout.minimumHeight: 64
                    Layout.maximumHeight: 64
                    onClicked: root.infoRequested(root.entry.key)
                }
            }
        }
    }
}

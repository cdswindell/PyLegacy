import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    PanelMetrics { id: metrics }

    required property var controller
    required property var accessory
    readonly property string accessoryKey: accessory.key || ""
    property bool motorsSelected: true
    property bool deckLayout: false
    readonly property bool deckMotorLayout: deckLayout && motorsSelected
    readonly property bool compactPowerKeys: deckLayout || compact
    readonly property bool compact: height < 520

    Rectangle {
        anchors.fill: parent
        radius: 8
        color: "#16376b"
        border.color: "#5275a4"
    }

    GridLayout {
        readonly property int defaultGap: 8
        // The original pair occupied the panel width minus two margins and one gap.
        readonly property real motorGap: (root.width - (root.width - 3 * defaultGap) * 0.8) / 3

        anchors.fill: parent
        anchors.leftMargin: root.deckMotorLayout ? defaultGap : columnSpacing
        anchors.rightMargin: anchors.leftMargin
        anchors.bottomMargin: root.deckMotorLayout ? defaultGap
            : root.motorsSelected ? synchronizeButton.height + 24 : defaultGap
        columns: root.deckMotorLayout ? 3 : root.motorsSelected ? 2 : 4
        columnSpacing: root.deckMotorLayout ? defaultGap : root.motorsSelected ? motorGap : defaultGap

        Repeater {
            model: root.visible ? (root.motorsSelected ? 2 : 4) : 0

            delegate: Rectangle {
                id: channel
                required property int index
                readonly property int output: index + 1
                objectName: "amc2Channel" + output
                readonly property var readings: (root.motorsSelected ? root.accessory.motors : root.accessory.lights) || []
                readonly property var observed: readings[index] || ({level: 0, on: false})
                readonly property string label: (root.motorsSelected ? "Motor " : "Light ") + output
                Layout.row: 0
                Layout.column: root.deckMotorLayout ? index * 2 : index
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                Layout.minimumWidth: 0
                radius: 8
                color: observed.on ? "#264c40" : "#51442f"
                border.color: observed.on ? "#567d69" : "#8b7652"

                function setLevel(level) {
                    root.controller.setAmc2Output(root.accessoryKey, root.motorsSelected, output, level)
                }

                function setPower(on) {
                    root.controller.setAmc2Power(root.accessoryKey, root.motorsSelected, output, on)
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 6
                    spacing: 4

                    Label {
                        Layout.alignment: Qt.AlignHCenter
                        text: channel.label
                        color: "white"
                        font.bold: true
                        font.pixelSize: 20
                    }

                    RowLayout {
                        Layout.fillWidth: !root.deckMotorLayout
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 5

                        Repeater {
                            model: [true, false]
                            CabButton {
                                id: powerButton
                                required property bool modelData
                                objectName: "amc2" + (modelData ? "On" : "Off") + channel.output
                                Layout.fillWidth: !root.deckMotorLayout
                                Layout.minimumWidth: root.deckMotorLayout ? 64 : 0
                                Layout.preferredWidth: root.deckMotorLayout ? 64 : 1
                                Layout.preferredHeight: root.deckMotorLayout ? 64
                                    : root.deckLayout ? width : root.compact ? 72 : 144
                                padding: root.deckMotorLayout ? 2 : root.deckLayout ? 4 : root.compact ? 6 : 12
                                text: modelData ? "On" : "Off"
                                selected: channel.observed.on === modelData
                                selectedAccent: modelData ? "#137d59" : "#82571c"
                                distinguishDoubleClick: true
                                contentItem: ColumnLayout {
                                    id: powerContent
                                    spacing: root.deckMotorLayout ? 2 : root.compactPowerKeys ? 4 : 8
                                    PowerIcon {
                                        objectName: "amc2PowerIcon"
                                        Layout.preferredWidth: Math.max(0, Math.min(root.deckMotorLayout ? 28 : root.compact && !root.deckLayout ? 32 : 64,
                                            powerButton.availableWidth, root.deckLayout
                                                ? powerButton.availableHeight - powerLabel.implicitHeight - powerContent.spacing
                                                : Number.POSITIVE_INFINITY))
                                        Layout.preferredHeight: Layout.preferredWidth
                                        Layout.alignment: Qt.AlignHCenter
                                        powerOn: powerButton.modelData
                                    }
                                    Label {
                                        id: powerLabel
                                        objectName: "amc2PowerLabel"
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        text: powerButton.text
                                        color: "white"
                                        font.pixelSize: root.deckMotorLayout ? 16 : root.compactPowerKeys ? 20 : 28
                                        horizontalAlignment: Text.AlignHCenter
                                        fontSizeMode: Text.HorizontalFit
                                        minimumPixelSize: 16
                                    }
                                }
                                onClicked: channel.setPower(modelData)
                                onDoubleClicked: channel.setLevel(modelData ? 100 : 0)
                            }
                        }
                    }

                    VerticalThrottle {
                        objectName: "amc2Slider" + channel.output
                        Layout.fillHeight: true
                        Layout.preferredHeight: 180
                        Layout.minimumHeight: 76
                        Layout.preferredWidth: Math.min(144, channel.width - 12)
                        Layout.alignment: Qt.AlignHCenter
                        minimumValue: 0
                        maximumValue: 100
                        scaleStep: 25
                        thumbScale: 1.25
                        value: channel.observed.level
                        handleCaption: ""
                        valueSuffix: "%"
                        muted: !channel.observed.on
                        opacity: muted ? 0.66 : 1
                        Accessible.name: channel.label + " level"
                        onValueCommitted: level => channel.setLevel(level)
                    }
                }
            }
        }

        Item {
            id: centerSyncSlot
            visible: root.deckMotorLayout
            Layout.row: 0
            Layout.column: 1
            Layout.preferredWidth: 76
            Layout.preferredHeight: 52
            Layout.alignment: Qt.AlignCenter
        }
    }

    Amc2SynchronizeButton {
        id: synchronizeButton
        objectName: "amc2SynchronizeMotors"
        parent: root.deckMotorLayout ? centerSyncSlot : root
        x: root.deckMotorLayout ? 0 : (parent.width - width) / 2
        y: root.deckMotorLayout ? 0 : parent.height - height - 8
        width: root.deckMotorLayout ? parent.width : Math.min(240, parent.width - 16)
        height: root.deckMotorLayout ? parent.height : metrics.footerActionHeight(font.pixelSize)
        text: root.deckMotorLayout ? "Sync" : "Synchronize"
        font.pixelSize: root.deckMotorLayout ? 20 : 22
        visible: root.motorsSelected
        controller: root.controller
        accessoryKey: root.accessoryKey
        motorReadings: root.accessory.motors || []
    }
}

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var controller
    readonly property real controlScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    readonly property real tabWidth: Math.max(120 * controlScale, Math.min(150 * controlScale, (width-12)/3))
    property bool motors: true
    property int lightPage: 0
    // Four columns need room for two touch buttons, the scale, and their insets.
    readonly property bool splitLights: width < 700 * controlScale
    PanelMetrics { id: metrics }
    spacing: metrics.accessoryTabContentGap
    Flickable {
        id: motorTabs
        objectName: "layoutMotorTabs"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: 60 * root.controlScale + (contentWidth > width ? 12 : 0)
        contentWidth: tabButtons.implicitWidth
        contentHeight: 60 * root.controlScale
        clip: true
        flickableDirection: Flickable.HorizontalFlick
        ScrollBar.horizontal: ListScrollBar {
            orientation: Qt.Horizontal
            height: 10
            width: parent.width
            policy: motorTabs.contentWidth > motorTabs.width ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }
        Row {
            id: tabButtons
            spacing: 6
            CabPageTab { text: "Motors"; width: root.tabWidth; height: 60 * root.controlScale; labelPixelSize: 22 * root.controlScale; checked: root.motors; onClicked: root.motors = true }
            CabPageTab {
                objectName: "layoutLightsFirstTab"
                text: root.splitLights ? "Lights 1–2" : "Lights"
                width: root.tabWidth; height: 60 * root.controlScale; labelPixelSize: 22 * root.controlScale
                checked: !root.motors && (!root.splitLights || root.lightPage === 0)
                onClicked: { root.motors = false; root.lightPage = 0 }
            }
            CabPageTab {
                objectName: "layoutLightsSecondTab"
                visible: root.splitLights
                text: "Lights 3–4"
                width: visible ? root.tabWidth : 0; height: 60 * root.controlScale; labelPixelSize: 22 * root.controlScale
                checked: !root.motors && root.lightPage === 1
                onClicked: { root.motors = false; root.lightPage = 1 }
            }
        }
    }
    ComboBox {
        id: boardPicker
        objectName: "layoutMotorBoardPicker"
        visible: root.controller.rows.length > 1
        Layout.fillWidth: true
        Layout.preferredHeight: 48 * root.controlScale
        model: root.controller.rows.map(row => "AMC2 " + row.tmccId + " · " + row.name)
        font.pixelSize: 22 * root.controlScale
    }
    Item {
        id: boards
        objectName: "layoutMotorBoards"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        Label {
            anchors.centerIn: parent
            visible: root.controller.rows.length === 0
            text: "None Found"
            color: "#b0c5db"
            font.pixelSize: 20
        }
        Column {
            id: boardColumn
            width: boards.width
            spacing: 12
            Repeater {
                model: root.controller.rows.length ? [root.controller.rows[Math.max(0, Math.min(boardPicker.currentIndex, root.controller.rows.length - 1))]] : []
                Frame {
                    id: board
                    required property var modelData
                    width: boardColumn.width
                    height: boards.height
                    padding: 8
                    readonly property var reading: { root.controller.detailsRevision; return root.controller.motorView(modelData.key) }
                    background: Rectangle { color: "transparent"; border.color: "#7297b0"; radius: 8 }
                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 6
                        Label { objectName: "layoutMotorBoardTitle"; font.bold: true; Layout.bottomMargin: 12 * root.controlScale; text: "AMC2 " + board.modelData.tmccId + " · " + root.controller.objectLabel(board.modelData.name, String(board.modelData.roadNumber || "")); color: "#b0c5db"; font.pixelSize: 30 * root.controlScale; Layout.fillWidth: true; elide: Text.ElideRight }
                        RowLayout {
                            objectName: "layoutMotorChannels"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: 8
                            Repeater {
                                model: root.motors ? ["M1","M2"] : root.splitLights
                                    ? root.lightPage === 0 ? ["L1","L2"] : ["L3","L4"]
                                    : ["L1","L2","L3","L4"]
                                Rectangle {
                                    id: channel
                                    required property string modelData
                                    readonly property int outputNumber: Number(modelData.slice(1))
                                    readonly property bool motor: modelData.startsWith("M")
                                    readonly property var reading: (motor ? board.reading.motors : board.reading.lights)?.[outputNumber-1] || ({level:0,on:false})
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    Layout.preferredWidth: 1
                                    radius: 8
                                    color: reading.on ? "#264c40" : "#51442f"
                                    border.color: reading.on ? "#567d69" : "#8b7652"
                                    function setPower(on) { root.controller.accessories.setAmc2Power(board.modelData.key, channel.motor, channel.outputNumber, on) }
                                    function setLevel(value) { root.controller.accessories.setAmc2Output(board.modelData.key, channel.motor, channel.outputNumber, value) }
                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: 6
                                        spacing: 5
                                        Label { text: (channel.motor ? "Motor " : "Light ") + channel.outputNumber; color: "white"; font.pixelSize: 24 * root.controlScale; Layout.alignment: Qt.AlignHCenter }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 5
                                            Repeater {
                                                model: [true,false]
                                                CabButton {
                                                    id: powerKey
                                                    required property bool modelData
                                                    objectName: (modelData ? "layoutMotorOn" : "layoutMotorOff") + channel.outputNumber
                                                    Layout.fillWidth: true
                                                    Layout.minimumWidth: 0
                                                    Layout.preferredWidth: 1
                                                    Layout.minimumHeight: 144 * root.controlScale
                                                    Layout.preferredHeight: 144 * root.controlScale
                                                    padding: 12 * root.controlScale
                                                    selected: channel.reading.on === modelData
                                                    selectedAccent: modelData ? "#137d59" : "#82571c"
                                                    distinguishDoubleClick: true
                                                    bevelCaptionHeight: 48 * root.controlScale
                                                    contentItem: Item { PowerIcon { objectName: "layoutMotorPowerIcon"; width: 64 * root.controlScale; height: width; anchors.centerIn: parent; powerOn: powerKey.modelData } }
                                                    BevelCaption {
                                                        anchors.left: parent.left
                                                        anchors.right: parent.right
                                                        anchors.bottom: parent.bottom
                                                        anchors.bottomMargin: 10 * root.controlScale
                                                        height: powerKey.lowerBevelHeight - 16 * root.controlScale
                                                        text: powerKey.modelData ? "On" : "Off"
                                                        color: "white"
                                                        objectName: "layoutMotorPowerLabel"
                                                        font.pixelSize: 28 * root.controlScale
                                                        depressed: powerKey.visualPressed
                                                    }
                                                    onClicked: channel.setPower(modelData)
                                                    onDoubleClicked: channel.setLevel(modelData ? 100 : 0)
                                                }
                                            }
                                        }
                                        VerticalThrottle {
                                            objectName: "layoutMotorSlider" + channel.outputNumber
                                            Layout.fillHeight: true
                                            Layout.minimumHeight: 70
                                            Layout.preferredWidth: Math.min(180 * root.controlScale,channel.width-12)
                                            Layout.alignment: Qt.AlignHCenter
                                            largeTouch: true
                                            thumbScale: root.controlScale
                                            scaleLabelSize: 20 * root.controlScale
                                            minimumValue: 0; maximumValue: 100; scaleStep: 25
                                            value: channel.reading.level
                                            handleCaption: ""
                                            valueSuffix: "%"
                                            muted: !channel.reading.on
                                            onValueCommitted: value => channel.setLevel(value)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

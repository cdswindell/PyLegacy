import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    required property var controller
    readonly property real controlScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    readonly property real controlWidth: 106 * controlScale
    readonly property real controlHeight: 104 * controlScale
    readonly property real launchSize: Math.min(165 * controlScale, root.width * 0.2875)
    readonly property var launch: controller.launch
    readonly property var state: launch.model
    color: "white"
    FontLoader { id: digital; source: root.controller.imageSource("DIGITALDREAM.ttf") }
    component ArtworkKey: CabButton {
        id: artworkKey
        property bool flashing: false
        property bool flashOn: true
        Timer {
            interval: 250
            repeat: true
            running: artworkKey.flashing && artworkKey.visible && artworkKey.enabled && root.visible
            onTriggered: artworkKey.flashOn = !artworkKey.flashOn
            onRunningChanged: if (!running) artworkKey.flashOn = true
        }
        property string artwork: ""
        property string action: ""
        objectName: "layoutLaunchArtwork" + action
        Layout.minimumWidth: 0
        Layout.preferredWidth: root.controlWidth
        Layout.preferredHeight: root.controlHeight
        implicitWidth: root.controlWidth
        implicitHeight: root.controlHeight
        padding: 4
        activateOnRelease: true
        contentItem: Item {
            clip: true
            Image {
                objectName: "launchArtworkImage"
                anchors.fill: parent
                source: artworkKey.flashing && !artworkKey.flashOn
                    ? root.controller.imageSource("red_light_off.jpg") : artworkKey.artwork
                fillMode: Image.PreserveAspectFit
                opacity: parent.parent.enabled ? 1 : 0.4
            }
        }
        background: Rectangle { color: "#eeeeee"; border.color: "#aaaaaa"; border.width: 2 }
        onClicked: root.launch.operate(action)
    }
    component GroupLabel: Label {
        color: "#111111"
        font.family: "Arial"
        font.pixelSize: 24 * root.controlScale
        font.underline: true
        Layout.alignment: Qt.AlignHCenter
    }
    Flickable {
        id: viewport
        objectName: "layoutLaunchViewport"
        anchors.fill: parent
        contentWidth: width
        contentHeight: launchForm.implicitHeight + 20
        clip: true
        flickableDirection: Flickable.VerticalFlick
        ScrollBar.vertical: ListScrollBar { policy: viewport.contentHeight > viewport.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        ColumnLayout {
            id: launchForm
            x: 10; y: 10
            width: viewport.width - 20
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ArtworkKey {
                    objectName: "layoutLaunchButton"
                    Layout.preferredWidth: root.launchSize
                    Layout.preferredHeight: width
                    artwork: root.controller.imageSource("launch.jpg")
                    enabled: root.state.available && root.state.powered && !root.state.running
                    Accessible.name: "Launch"
                    onClicked: root.launch.launch()
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Label { text: root.state.title; font.family: "Arial"; font.pixelSize: root.width < 500 ? 24 : 32; font.bold: true; color: "#111111"; Layout.alignment: Qt.AlignHCenter }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 64
                        color: "#000000"
                        RowLayout {
                            anchors.centerIn: parent
                            spacing: 4
                            Label { text: root.state.prefix; font.family: "Arial"; font.italic: true; font.pixelSize: root.width < 500 ? 12 : 18; color: "white" }
                            Label { objectName: "layoutLaunchCountdown"; text: root.state.countdown; font.family: digital.status === FontLoader.Ready ? digital.name : "monospace"; font.pixelSize: root.width < 500 ? 16 : 23; font.italic: true; color: "white" }
                        }
                    }
                }
                ArtworkKey {
                    Layout.preferredWidth: root.launchSize
                    Layout.preferredHeight: width
                    artwork: root.controller.imageSource("abort.jpg")
                    enabled: root.state.available && root.state.powered
                    Accessible.name: "Abort"
                    onClicked: root.launch.abort()
                }
            }
            Label {
                objectName: "layoutLaunchStatus"
                Layout.fillWidth: true
                Layout.minimumHeight: 52
                Layout.preferredHeight: 52
                Layout.maximumHeight: 52
                wrapMode: Text.WordWrap
                text: root.state.available ? root.state.message : "Launch Pad record not available"
                font.family: "Arial"; font.pixelSize: 20; font.bold: true
                color: text.includes("**") ? "#ba1717" : "#111111"
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
            GridLayout {
                objectName: "layoutLaunchToolbar"
                columns: root.width < 720 ? 2 : root.width > 1000 ? 6 : 5
                rowSpacing: 12
                columnSpacing: 12
                Layout.alignment: Qt.AlignHCenter
                Layout.fillHeight: false
                Layout.maximumHeight: implicitHeight
                ColumnLayout {
                    GroupLabel { text: "Power" }
                    CabButton {
                        objectName: "layoutLaunchPower"
                        Layout.preferredWidth: root.controlWidth; Layout.preferredHeight: root.controlHeight
                        enabled: root.state.available
                        activateOnRelease: true
                        contentItem: PowerIcon { powerOn: !root.state.powered }
                        background: Rectangle { color: "#eeeeee"; border.color: "#aaaaaa"; border.width: 2 }
                        onClicked: root.launch.togglePower()
                    }
                }
                ColumnLayout {
                    GroupLabel { text: "Lights" }
                    CabButton {
                        Layout.preferredWidth: root.controlWidth; Layout.preferredHeight: root.controlHeight
                        enabled: root.state.powered
                        activateOnRelease: true
                        contentItem: PowerIcon { powerOn: !root.state.lights }
                        background: Rectangle { color: "#eeeeee"; border.color: "#aaaaaa"; border.width: 2 }
                        onClicked: root.launch.operate("lights")
                    }
                }
                ColumnLayout { GroupLabel { text: "Siren" } ArtworkKey { enabled: root.state.powered; action: "siren"; flashing: root.state.siren; artwork: root.controller.imageSource(root.state.siren ? "red_light.jpg" : "red_light_off.jpg"); Accessible.name: "Siren" } }
                ColumnLayout { GroupLabel { text: "Klaxon" } ArtworkKey { enabled: root.state.powered; action: "klaxon"; flashing: root.state.klaxon; artwork: root.controller.imageSource(root.state.klaxon ? "red_light.jpg" : "red_light_off.jpg"); Accessible.name: "Klaxon" } }
                ColumnLayout {
                    visible: root.width > 1000
                    GroupLabel { text: "Comms" }
                    RowLayout {
                        ArtworkKey { enabled: root.state.powered; action: "engineer"; artwork: root.controller.imageSource("walkie_talkie.png"); Accessible.name: "Engineer communications" }
                        ArtworkKey { enabled: root.state.powered; action: "tower"; artwork: root.controller.imageSource("tower.png"); Accessible.name: "Tower communications" }
                    }
                }
                ColumnLayout {
                    Layout.columnSpan: root.width < 720 ? 2 : 1
                    Layout.alignment: Qt.AlignHCenter
                    GroupLabel { text: "Gantry" }
                    RowLayout {
                        ArtworkKey { enabled: root.state.powered; action: "left"; artwork: root.controller.imageSource("left_arrow.jpg"); Accessible.name: "Retract gantry" }
                        ArtworkKey { enabled: root.state.powered; action: "right"; artwork: root.controller.imageSource("right_arrow.jpg"); Accessible.name: "Extend gantry" }
                    }
                }
            }
        }
    }
}

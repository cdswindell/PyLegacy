import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var controller
    property bool allNodes: false
    Component.onCompleted: controller.admin.setNetworkVisible(visible)
    onVisibleChanged: controller.admin.setNetworkVisible(visible)
    Component.onDestruction: if (controller) controller.admin.setNetworkVisible(false)
    spacing: 8
    RowLayout {
        Layout.fillWidth: true
        Label { text: root.controller.admin.version; color: "white"; font.pixelSize: 17; Layout.fillWidth: true; elide: Text.ElideRight }
        CheckBox { text: "All nodes"; checked: root.allNodes; onToggled: root.allNodes = checked }
    }
    NetworkCard { Layout.fillWidth: true; reading: root.controller.admin.network.reading }
    Label { text: "Hold for 3 seconds"; color: "#b0c5db"; font.pixelSize: 16 }
    GridLayout {
        Layout.fillWidth: true
        Layout.fillHeight: false
        columns: root.width < 500 ? 2 : 3
        rowSpacing: 8
        columnSpacing: 8
        Repeater {
            model: [{label:"Reload Base 3 State",command:"RESYNC"},{label:"Restart PyTrain",command:"RESTART"},{label:"Update PyTrain",command:"UPDATE"},{label:"Upgrade System",command:"UPGRADE"},{label:"Reboot",command:"REBOOT"},{label:"Shutdown",command:"SHUTDOWN"}]
            FunctionButton {
                required property var modelData
                Layout.fillWidth: true
                Layout.minimumHeight: 64
                Layout.preferredHeight: 64
                Layout.maximumHeight: 64
                Layout.minimumWidth: 0
                Layout.preferredWidth: 1
                text: modelData.label
                font.pixelSize: 16
                wrapLabel: true
                steelFace: true
                holdHint: "Hold for 3 seconds"
                holdThreshold: 3000
                deferForHold: true
                enabled: root.controller.admin.canRun(modelData.command,root.allNodes)
                onHeld: root.controller.admin.run(modelData.command,root.allNodes)
            }
        }
    }
    Label { text: root.controller.admin.status; visible: text.length > 0; color: "#b0c5db"; Layout.fillWidth: true; wrapMode: Text.WordWrap }
    Item { Layout.fillHeight: true }
    Timer { running: root.visible; interval: 1000; repeat: true; onTriggered: root.controller.admin.refresh() }
}

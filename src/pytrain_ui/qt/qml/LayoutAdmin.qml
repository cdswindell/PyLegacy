import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Flickable {
    id: root
    required property var controller
    readonly property real controlScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    contentWidth: width
    contentHeight: form.implicitHeight
    clip: true
    flickableDirection: Flickable.VerticalFlick
    ScrollBar.vertical: ListScrollBar { id: adminScroll; policy: root.contentHeight > root.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
    property bool allNodes: false
    Component.onCompleted: controller.admin.setNetworkVisible(visible)
    onVisibleChanged: controller.admin.setNetworkVisible(visible)
    Component.onDestruction: if (controller) controller.admin.setNetworkVisible(false)
    ColumnLayout {
        id: form
        width: root.width - (adminScroll.visible ? 14 : 0)
        spacing: 24 * root.controlScale
        ColumnLayout {
            Layout.fillWidth: true
            Label { text: root.controller.admin.version; color: "white"; objectName: "layoutAdminVersion"; font.pixelSize: 32 * root.controlScale; Layout.fillWidth: true; wrapMode: Text.WordWrap }
            CheckBox {
                id: allNodesBox
                Layout.alignment: Qt.AlignRight
                objectName: "layoutAllNodes"
                text: "All nodes"
                checked: root.allNodes
                padding: 8 * root.controlScale
                spacing: 12 * root.controlScale
                implicitHeight: 64 * root.controlScale
                indicator: Rectangle {
                    objectName: "layoutAllNodesIndicator"
                    implicitWidth: 44 * root.controlScale
                    implicitHeight: 44 * root.controlScale
                    x: allNodesBox.leftPadding
                    y: (allNodesBox.height-height)/2
                    radius: 4
                    color: allNodesBox.down ? "#246aa0" : "#142631"
                    border.color: "#b5c9db"
                    border.width: 2
                    Text { anchors.centerIn: parent; text: "✓"; visible: allNodesBox.checked; color: "white"; font.pixelSize: 34 * root.controlScale }
                }
                contentItem: Text {
                    text: allNodesBox.text
                    color: "white"
                    font.pixelSize: 26 * root.controlScale
                    leftPadding: allNodesBox.indicator.width + allNodesBox.spacing
                    verticalAlignment: Text.AlignVCenter
                }
                onToggled: root.allNodes = checked
            }
        }
        NetworkCard { Layout.fillWidth: true; textScale: 1.8 * root.controlScale; reading: root.controller.admin.network.reading }
        Label { text: "Hold for 3 seconds"; color: "#b0c5db"; font.pixelSize: 26 * root.controlScale }
        GridLayout {
            objectName: "layoutAdminActions"
            Layout.fillWidth: true
            Layout.fillHeight: false
            columns: 2
            rowSpacing: 12 * root.controlScale
            columnSpacing: 12 * root.controlScale
            Repeater {
                model: [{label:"Reload Base 3 State",command:"RESYNC"},{label:"Restart PyTrain",command:"RESTART"},{label:"Update PyTrain",command:"UPDATE"},{label:"Upgrade System",command:"UPGRADE"},{label:"Reboot",command:"REBOOT"},{label:"Shutdown",command:"SHUTDOWN"},{label:"Quit",command:"QUIT"}]
                FunctionButton {
                    required property var modelData
                    objectName: "layoutAdmin" + modelData.command
                    Layout.fillWidth: true
                    Layout.minimumHeight: 128 * root.controlScale
                    Layout.preferredHeight: 128 * root.controlScale
                    Layout.maximumHeight: 128 * root.controlScale
                    Layout.minimumWidth: 0
                    Layout.preferredWidth: 1
                    text: modelData.label
                    font.pixelSize: 26 * root.controlScale
                    padding: 16 * root.controlScale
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
        Label { text: root.controller.admin.status; font.pixelSize: 24 * root.controlScale; visible: text.length > 0; color: "#b0c5db"; Layout.fillWidth: true; wrapMode: Text.WordWrap }
    }
    Timer { running: root.visible; interval: 1000; repeat: true; onTriggered: root.controller.admin.refresh() }
}

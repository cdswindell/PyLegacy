import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    required property var controller
    readonly property real controlScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    readonly property bool compact: height < 900 * controlScale
    readonly property bool sideBySide: compact && width >= 680 && height < 600 * controlScale
    readonly property real actionHeight: (compact ? (sideBySide ? 64 : 80) : 128) * controlScale
    readonly property real fitScale: Math.min(1, height / Math.max(1, form.implicitHeight))
    clip: true
    property bool allNodes: false
    Component.onCompleted: controller.admin.setNetworkVisible(visible)
    onVisibleChanged: controller.admin.setNetworkVisible(visible)
    Component.onDestruction: if (controller) controller.admin.setNetworkVisible(false)
    GridLayout {
        id: form
        width: root.width
        x: (root.width - width * scale) / 2
        scale: root.fitScale
        transformOrigin: Item.TopLeft
        columns: root.sideBySide ? 2 : 1
        rowSpacing: (root.compact ? 12 : 24) * root.controlScale
        columnSpacing: 20 * root.controlScale
        ColumnLayout {
            Layout.row: 0
            Layout.column: 0
            Layout.rowSpan: root.sideBySide ? 2 : 1
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.maximumWidth: root.sideBySide ? 260 * root.controlScale : Infinity
            Layout.alignment: Qt.AlignTop
            spacing: (root.compact ? 12 : 24) * root.controlScale
            ColumnLayout {
                Layout.fillWidth: true
                Label { text: root.controller.admin.version; color: "white"; objectName: "layoutAdminVersion"; font.pixelSize: (root.compact ? 24 : 32) * root.controlScale; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                CheckBox {
                    id: allNodesBox
                    Layout.alignment: Qt.AlignRight
                    objectName: "layoutAllNodes"
                    text: "All nodes"
                    checked: root.allNodes
                    padding: 8 * root.controlScale
                    spacing: 12 * root.controlScale
                    implicitHeight: (root.compact ? 56 : 64) * root.controlScale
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
                        font.pixelSize: (root.compact ? 24 : 26) * root.controlScale
                        leftPadding: allNodesBox.indicator.width + allNodesBox.spacing
                        verticalAlignment: Text.AlignVCenter
                    }
                    onToggled: root.allNodes = checked
                }
            }
            NetworkCard { Layout.fillWidth: true; textScale: (root.compact ? 1.25 : 1.8) * root.controlScale; reading: root.controller.admin.network.reading }
            Label { text: "Hold for 3 seconds"; color: "#b0c5db"; font.pixelSize: (root.compact ? 22 : 26) * root.controlScale; Layout.fillWidth: true; wrapMode: Text.WordWrap }
        }
        GridLayout {
            objectName: "layoutAdminActions"
            Layout.row: root.sideBySide ? 0 : 1
            Layout.column: root.sideBySide ? 1 : 0
            Layout.fillWidth: true
            Layout.fillHeight: false
            Layout.minimumWidth: 0
            Layout.preferredWidth: root.sideBySide ? root.width * 0.66 : root.width
            Layout.alignment: Qt.AlignTop
            columns: 2
            rowSpacing: (root.compact ? 8 : 12) * root.controlScale
            columnSpacing: 12 * root.controlScale
            Repeater {
                model: [{label:"Reload Base 3 State",command:"RESYNC"},{label:"Restart PyTrain",command:"RESTART"},{label:"Update PyTrain",command:"UPDATE"},{label:"Upgrade System",command:"UPGRADE"},{label:"Reboot",command:"REBOOT"},{label:"Shutdown",command:"SHUTDOWN"},{label:"Quit",command:"QUIT"}]
                FunctionButton {
                    required property var modelData
                    objectName: "layoutAdmin" + modelData.command
                    Layout.fillWidth: true
                    Layout.minimumHeight: root.actionHeight
                    Layout.preferredHeight: root.actionHeight
                    Layout.maximumHeight: root.actionHeight
                    Layout.minimumWidth: 0
                    Layout.preferredWidth: 1
                    text: modelData.label
                    font.pixelSize: (root.compact ? 24 : 26) * root.controlScale
                    padding: (root.compact ? 4 : 16) * root.controlScale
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
        Label {
            objectName: "layoutAdminStatus"
            Layout.row: root.sideBySide ? 1 : 2
            Layout.column: root.sideBySide ? 1 : 0
            text: root.controller.admin.status
            font.pixelSize: (root.compact ? 22 : 24) * root.controlScale
            visible: text.length > 0
            color: "#b0c5db"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
        }
    }
    Timer { running: root.visible; interval: 1000; repeat: true; onTriggered: root.controller.admin.refresh() }
}

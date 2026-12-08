import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root

    property string currentScope: ""
    property bool compactHeight: false
    property var lastScopeTap: null
    readonly property int buttonInset: 4
    implicitHeight: compactHeight ? 64 : 84
    signal scopePressed(string scope, bool showKeypad)

    radius: 9
    color: "#20242a"
    border.width: 1
    border.color: "#3d444f"

    RowLayout {
        anchors.fill: parent
        anchors.margins: root.buttonInset
        spacing: 4

        Repeater {
            model: ["SWITCH", "ACCESSORY", "ROUTE", "TRAIN", "ENGINE"]

            FunctionButton {
                id: scopeButton
                required property string modelData
                objectName: "scopeButton-" + modelData
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
                Layout.minimumHeight: root.implicitHeight - 2 * root.buttonInset
                Layout.maximumHeight: Layout.minimumHeight
                Layout.preferredHeight: Layout.minimumHeight
                readonly property bool activeScope: root.currentScope === modelData
                activateOnRelease: true
                distinguishDoubleClick: true
                immediateSingleTap: true
                activateOnHold: true
                gestureHoldThreshold: 0.45
                topPadding: 0
                bottomPadding: 0
                leftPadding: 0
                rightPadding: 0

                background: Rectangle {
                    radius: 7
                    gradient: SelectionGradient {
                        selected: scopeButton.activeScope
                        depressed: scopeButton.visualPressed
                    }
                    border.width: scopeButton.activeScope ? 2 : 1
                    border.color: scopeButton.activeScope ? "#78bff0" : "#718a9c"

                    ButtonFace {
                        id: scopeFace
                        objectName: "scopeButtonFace-" + scopeButton.modelData
                        anchors.fill: parent
                        beveled: true
                        selected: scopeButton.activeScope
                        depressed: scopeButton.visualPressed
                    }
                }

                contentItem: Item {
                    Label {
                        anchors.centerIn: parent
                        anchors.verticalCenterOffset: -scopeFace.lowerDepth / 2
                        width: parent.width - 6
                        text: scopeButton.modelData === "ACCESSORY" ? "Acc" : scopeButton.modelData.charAt(0) + scopeButton.modelData.slice(1).toLowerCase()
                        color: "#ffffff"
                        horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight
                        wrapMode: Text.NoWrap
                        font.pixelSize: 20
                        font.bold: true
                        fontSizeMode: Text.HorizontalFit
                        minimumPixelSize: 12
                    }
                }

                onPressedChanged: {
                    if (pressed && root.lastScopeTap !== scopeButton) {
                        if (root.lastScopeTap)
                            root.lastScopeTap.cancelPendingTap()
                        root.lastScopeTap = scopeButton
                    }
                }
                onClicked: root.scopePressed(modelData, false)
                onDoubleClicked: root.scopePressed(modelData, true)
                onGestureHeld: root.scopePressed(modelData, true)
            }
        }
    }
}

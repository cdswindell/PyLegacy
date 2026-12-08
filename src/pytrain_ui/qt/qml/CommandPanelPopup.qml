import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: root
    property Item popupOwner: null
    PanePopupScope { popup: root; owner: root.popupOwner }

    PanelMetrics { id: metrics }
    required property var cab
    property string panelKey: ""
    property string panelTitle: ""
    property var actionModel: []
    readonly property var sectionModel: buildSections(actionModel)

    function openFor(key) {
        panelKey = key
        panelTitle = cab.panelTitle(key)
        actionModel = cab.panelModel(key)
        open()
    }

    function buildSections(actions) {
        const sections = []
        for (let i = 0; i < actions.length; ++i) {
            const action = actions[i]
            const name = action.section || "Options"
            let section = null
            for (let j = 0; j < sections.length; ++j) {
                if (sections[j].title === name) {
                    section = sections[j]
                    break
                }
            }
            if (section === null) {
                section = {"title": name, "actions": []}
                sections.push(section)
            }
            section.actions.push(action)
        }
        return sections
    }

    width: Math.min(620, (parent ? parent.width : 680) - 32)
    height: Math.min(700, Math.max(240, (parent ? parent.height : 740) - 48))
    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: parent ? Math.round((parent.height - height) / 2) : 0
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: 0

    background: Rectangle {
        radius: 14
        color: "#102858"
        border.width: 1
        border.color: "#626c79"
    }

    contentItem: ColumnLayout {
        spacing: 10

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 80
            color: "#292f38"
            radius: 14

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 14
                color: parent.color
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 18
                anchors.rightMargin: 10
                spacing: 10

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1

                    Label {
                        Layout.fillWidth: true
                        text: root.panelTitle
                        color: "#f5f7fa"
                        font.pixelSize: 20
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    Label {
                        Layout.fillWidth: true
                        text: root.actionModel.length + (root.actionModel.length === 1 ? " command" : " commands")
                        color: "#aeb6c2"
                        font.pixelSize: 11
                    }
                }

                ToolButton {
                    ButtonHaptics {}
                    Layout.preferredWidth: 64
                    Layout.preferredHeight: 64
                    text: "✕"
                    font.bold: true
                    font.pixelSize: 26
                    onClicked: root.close()

                    contentItem: BevelCaption {
                        text: parent.text
                        color: "#dfe4ea"
                        font: parent.font
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }

                    background: ButtonFace {
                        depressed: parent.down
                        focused: parent.activeFocus
                    }
                }
            }
        }

        ScrollView {
            id: commands
            Layout.minimumHeight: 0
            Layout.preferredHeight: sections.implicitHeight
            Layout.maximumHeight: sections.implicitHeight
            contentWidth: availableWidth
            contentHeight: sections.implicitHeight
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            clip: true

            ColumnLayout {
                id: sections
                width: commands.availableWidth
                spacing: 10

                Repeater {
                    model: root.sectionModel

                    Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredHeight: sectionLayout.implicitHeight + 20
                        radius: 10
                        color: "#282e36"
                        border.width: 1
                        border.color: "#414a56"

                        ColumnLayout {
                            id: sectionLayout
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: 10
                            spacing: 7

                            Label {
                                Layout.fillWidth: true
                                text: modelData.title
                                color: "#aeb8c5"
                                font.pixelSize: 11
                                font.bold: true
                                font.capitalization: Font.AllUppercase
                            }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: width >= 500 ? 3 : width >= 310 ? 2 : 1
                                columnSpacing: 7
                                rowSpacing: 7

                                Repeater {
                                    model: modelData.actions

                                    FunctionButton {
                                        required property var modelData
                                        readonly property string holdCommand: modelData.holdCommand || ""
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 44
                                        compact: true
                                        text: modelData.label
                                        deferForHold: holdCommand.length > 0
                                        holdThreshold: modelData.holdThreshold || 1000
                                        onClicked: root.cab.triggerPanelCommand(modelData.command)
                                        onHeld: root.cab.triggerPanelCommand(holdCommand)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        CabButton {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 160
            Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
            Layout.topMargin: metrics.footerOffset(implicitHeight, parent.spacing)
            Layout.bottomMargin: 12
            text: "Close"
            onClicked: root.close()
        }

        Item {
            Layout.fillHeight: true
            Layout.preferredHeight: 0
        }
    }
}

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    objectName: root.layoutMode ? "layoutManagePyTrainPanel" : "managePyTrainPanel"

    PanelMetrics { id: metrics }
    required property var admin
    required property var cab
    property bool layoutMode: false
    property bool deckLayout: false
    property real controlScale: 1
    property bool allNodes: false
    property int revision: 0
    readonly property bool compact: height < 850 * controlScale
    readonly property int buttonGap: compact ? 16 : 22
    readonly property int buttonColumnGap: buttonGap + 8
    readonly property int buttonHeight: Math.round((compact ? 66 : 70) * controlScale)
    property string refreshStatus: ""
    readonly property bool contentOverflows: adminBody.implicitHeight > scroll.availableHeight + 0.5
    readonly property int sectionGap: compact ? 7 : 11
    signal closeRequested()
    signal accessoriesRequested()
    signal imagesRequested()
    color: "#102858"
    radius: 12

    Component.onCompleted: admin.setNetworkVisible(visible)
    Component.onDestruction: if (admin) admin.setNetworkVisible(false)

    onVisibleChanged: {
        admin.setNetworkVisible(visible)
        if (visible) {
            allNodes = false
            admin.refresh()
        } else {
            refreshStatus = ""
            refreshStatusTimer.stop()
        }
    }

    function scrollByPixels(delta) {
        const view = scroll.contentItem
        view.cancelFlick()
        view.contentY = Math.max(0, Math.min(Math.max(0, view.contentHeight - view.height), view.contentY + delta))
    }

    function showRefreshStatus(message) {
        refreshStatus = message
        refreshStatusTimer.restart()
    }

    Timer {
        id: refreshStatusTimer
        interval: 2400
        onTriggered: root.refreshStatus = ""
    }
    Connections {
        target: root.admin
        function onChanged() { root.revision++ }
    }
    Timer {
        running: root.visible
        interval: 500
        repeat: true
        onTriggered: root.admin.refresh()
    }

    component SectionLabel: Label {
        color: "#bad4ea"
        font.bold: true
        font.pixelSize: 17 * root.controlScale
    }

    component PanelButton: FunctionButton {
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.preferredHeight: root.buttonHeight
        steelFace: true
        font.pixelSize: 20 * root.controlScale
        font.bold: true
        fitLabelWidth: true
    }

    component SelectionButton: PanelButton {
        id: selectionButton
        property bool radio: false
        Accessible.role: radio ? Accessible.RadioButton : Accessible.CheckBox
        Accessible.name: text
        Accessible.checkable: true
        Accessible.checked: selected

        contentItem: Item {
            Row {
                anchors.centerIn: parent
                spacing: 10

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 20
                    height: 20
                    radius: selectionButton.radio ? width / 2 : 3
                    color: "transparent"
                    border.color: selectionButton.enabled ? "#ffffff" : "#858c96"
                    border.width: 2

                    Rectangle {
                        visible: selectionButton.radio && selectionButton.selected
                        anchors.centerIn: parent
                        width: 10
                        height: 10
                        radius: width / 2
                        color: parent.border.color
                    }
                    Text {
                        visible: !selectionButton.radio && selectionButton.selected
                        anchors.centerIn: parent
                        text: "✓"
                        color: parent.border.color
                        font.pixelSize: 17
                        font.bold: true
                    }
                }

                BevelCaption {
                    depressed: selectionButton.visualPressed
                    anchors.verticalCenter: parent.verticalCenter
                    text: selectionButton.text
                    color: selectionButton.enabled ? "#ffffff" : "#858c96"
                    font: selectionButton.font
                }
            }
        }
    }

    component AdminButton: PanelButton {
        required property string command
        objectName: (root.layoutMode ? "layoutAdmin" : "adminCommand-") + command
        enabled: {
            root.revision
            return root.admin.canRun(command, root.allNodes)
        }
        deferForHold: true
        holdThreshold: 3000
        holdWarningFraction: 5 / 6
        onHeld: root.admin.run(command, root.allNodes)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.compact ? 14 : 18
        spacing: root.buttonGap

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(adminStop.visible ? adminStop.height : 0, adminTitle.implicitHeight)

            ColumnLayout {
                id: adminTitle
                anchors.left: parent.left
                anchors.right: root.layoutMode ? parent.right : adminStop.left
                anchors.rightMargin: root.layoutMode ? 0 : 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3
                Label {
                    visible: !root.layoutMode
                    Layout.fillWidth: true
                    text: "Manage PyTrain"
                    color: "#f4f6f8"
                    font.pixelSize: 26
                    font.bold: true
                    elide: Text.ElideRight
                }
                SectionLabel {
                    visible: !root.layoutMode && text.length > 0
                    Layout.fillWidth: true
                    text: root.admin.layoutName
                    elide: Text.ElideRight
                }
                Label {
                    objectName: root.layoutMode ? "layoutAdminVersion" : "managePyTrainVersion"
                    Layout.fillWidth: true
                    text: root.admin.version
                    color: "#bad4ea"
                    font.pixelSize: (root.layoutMode ? 24 : 16) * root.controlScale
                    elide: Text.ElideRight
                }
                Label {
                    objectName: "managePyTrainServerVersion"
                    visible: text.length > 0
                    Layout.fillWidth: true
                    text: root.admin.serverVersion
                    color: "#bad4ea"
                    font.pixelSize: (root.layoutMode ? 24 : 16) * root.controlScale
                    elide: Text.ElideRight
                }
            }
            AllStopButton {
                id: adminStop
                visible: !root.layoutMode
                anchors.right: parent.right
                anchors.top: parent.top
                width: Layout.preferredWidth
                height: Layout.preferredHeight + 2
                compact: root.compact
                onClicked: root.cab.halt()
            }
        }

        ScrollView {
            id: scroll
            objectName: "managePyTrainScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.preferredHeight: adminBody.implicitHeight
            Layout.maximumHeight: adminBody.implicitHeight
            contentWidth: availableWidth
            contentHeight: adminBody.implicitHeight
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical: ListScrollBar {
                objectName: "managePyTrainScrollBar"
                policy: root.deckLayout && root.contentOverflows ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded
                width: root.deckLayout ? 14 : 10
            }
            Binding {
                target: scroll.contentItem
                property: "interactive"
                value: root.contentOverflows
            }
            Binding {
                target: scroll.contentItem
                property: "boundsBehavior"
                value: Flickable.StopAtBounds
            }

            DragHandler {
                enabled: root.deckLayout && root.contentOverflows
                target: null
                acceptedDevices: PointerDevice.Mouse
                acceptedButtons: Qt.LeftButton
                xAxis.enabled: false
                property real initialContentY: 0
                onActiveChanged: if (active) initialContentY = scroll.contentItem.contentY
                onActiveTranslationChanged: if (active)
                    root.scrollByPixels(initialContentY - activeTranslation.y - scroll.contentItem.contentY)
            }

            ColumnLayout {
                id: adminBody
                objectName: "managePyTrainBody"
                x: Math.min(18, scroll.availableWidth * 0.03)
                width: scroll.availableWidth - 2 * x
                spacing: root.compact ? 8 : 10

                NetworkCard {
                    Layout.fillWidth: true
                    reading: root.admin.network.reading
                }
                SectionLabel { text: "Base 3 Database"; Layout.topMargin: root.sectionGap }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.buttonColumnGap
                    Rectangle {
                        id: databaseStatusCard
                        objectName: "managePyTrainDatabaseStatusCard"
                        readonly property bool flashing: root.visible && root.admin.databaseLoading
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 0
                        Layout.preferredHeight: root.buttonHeight
                        radius: 8
                        color: "#16376b"
                        border.color: "#5275a4"
                        SequentialAnimation on color {
                            running: databaseStatusCard.flashing
                            loops: Animation.Infinite
                            ColorAnimation { from: "#16376b"; to: "#2c6c9a"; duration: 350 }
                            ColorAnimation { from: "#2c6c9a"; to: "#16376b"; duration: 350 }
                            onStopped: databaseStatusCard.color = "#16376b"
                        }
                        Label {
                            id: databaseStatus
                            objectName: "managePyTrainDatabaseStatus"
                            anchors.fill: parent
                            anchors.margins: 6
                            text: root.admin.databaseStatus

                            color: "#e2edf9"
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            wrapMode: Text.WordWrap
                            font.pixelSize: 19
                        }
                    }
                    AdminButton {
                        objectName: root.layoutMode ? "layoutAdminRESYNC" : "reloadDatabaseButton"
                        holdThreshold: 1000
                        holdWarningFraction: 1
                        Layout.minimumWidth: 0
                        text: "Reload Database"
                        command: "RESYNC"
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.buttonColumnGap
                    PanelButton {
                        text: "Reload Accessories"
                        onClicked: {
                            root.showRefreshStatus("Reloading accessories…")
                            root.accessoriesRequested()
                        }
                    }
                    PanelButton {
                        text: "Refresh Images"
                        onClicked: {
                            root.showRefreshStatus("Refreshing images…")
                            root.imagesRequested()
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: root.sectionGap
                    SectionLabel { text: "Logging & Debugging" }
                    Label {
                        Layout.fillWidth: true
                        text: root.refreshStatus
                        color: "#bad4ea"
                        horizontalAlignment: Text.AlignRight
                        elide: Text.ElideRight
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.buttonColumnGap
                    SelectionButton {
                        text: "Logging"
                        selected: root.admin.logging
                        onClicked: root.admin.setLogging(!selected)
                    }
                    SelectionButton {
                        text: "Debugging"
                        selected: root.admin.debugging
                        enabled: root.admin.logging
                        onClicked: root.admin.setDebugging(!selected)
                    }
                }

                PanelButton {
                    objectName: "managePyTrainControlsGuide"
                    visible: root.deckLayout && typeof deckController !== "undefined" && !!deckController
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.buttonHeight
                    text: "Controls & Bindings"
                    onClicked: deckController.showControls()
                }

                SectionLabel {
                    objectName: "managePyTrainFeedbackSection"
                    text: "Local Feedback"
                    visible: typeof hapticFeedback !== "undefined" && !!hapticFeedback && hapticFeedback.available
                    Layout.topMargin: root.sectionGap
                }
                SelectionButton {
                    objectName: "buttonHapticsSetting"
                    text: "Button Haptics"
                    visible: typeof hapticFeedback !== "undefined" && !!hapticFeedback && hapticFeedback.available
                    selected: visible && hapticFeedback.enabled
                    onClicked: hapticFeedback.setEnabled(!selected)
                }

                SectionLabel { text: "Maintenance Scope"; Layout.topMargin: root.sectionGap }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.buttonColumnGap
                    SelectionButton { objectName: "managePyTrainScopeLocal"; text: "Local"; radio: true; selected: !root.allNodes; onClicked: root.allNodes = false }
                    SelectionButton { objectName: "managePyTrainScopeAll"; text: "All"; radio: true; selected: root.allNodes; onClicked: root.allNodes = true }
                }
                SectionLabel {
                    objectName: "managePyTrainHoldHint"
                    Layout.fillWidth: true
                    Layout.topMargin: root.sectionGap
                    text: "Hold for 3 Seconds"
                    wrapMode: Text.WordWrap
                }
                GridLayout {
                    objectName: root.layoutMode ? "layoutAdminActions" : "managePyTrainActions"
                    Layout.fillWidth: true
                    columns: 2
                    rowSpacing: root.compact ? 10 : 12
                    columnSpacing: root.buttonColumnGap
                    AdminButton { text: "Restart"; command: "RESTART" }
                    AdminButton { text: "Reboot"; command: "REBOOT" }
                    AdminButton { text: "Update PyTrain"; command: "UPDATE" }
                    AdminButton { text: "Upgrade Pi OS"; command: "UPGRADE" }
                    AdminButton { text: "Quit"; command: "QUIT" }
                    AdminButton { text: "Shutdown"; command: "SHUTDOWN" }
                }
                Label {
                    objectName: root.layoutMode ? "layoutAdminStatus" : "managePyTrainStatus"
                    visible: text.length > 0
                    Layout.fillWidth: true
                    text: root.admin.status
                    wrapMode: Text.WordWrap
                    color: "#f4f6f8"
                }
            }
        }
        Label {
            objectName: "managePyTrainScrollHint"
            readonly property bool moreBelow: scroll.contentItem.contentY
                < Math.max(0, scroll.contentHeight - scroll.availableHeight) - 1
            visible: root.deckLayout && root.contentOverflows
            Layout.fillWidth: true
            Layout.topMargin: -8
            text: moreBelow ? "More below ▼" : "▲ More above"
            color: "#bcd9f0"
            font.pixelSize: 16
            horizontalAlignment: Text.AlignHCenter
        }
        PanelButton {
            objectName: "managePyTrainCloseButton"
            visible: !root.layoutMode
            Layout.topMargin: root.deckLayout ? -8 : metrics.footerOffset(root.buttonHeight, parent.spacing)
            Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
            Layout.fillWidth: false
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 180
            text: "Close"
            onClicked: root.closeRequested()
        }

        Item {
            Layout.fillHeight: true
            Layout.preferredHeight: 0
        }
    }
}

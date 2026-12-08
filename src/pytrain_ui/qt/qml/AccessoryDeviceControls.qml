import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property alias controllerInfo: deviceInfo

    PanelMetrics { id: metrics }
    required property var controller
    property int sensorChoice: -1
    signal sensorSequenceChosen()
    required property var accessory
    required property bool compact
    property bool showTmccTab: true
    property bool deckLayout: false
    signal configureRequested()
    property real tabScale: 1
    property real tabLabelPixelSize: 18
    property real keyContentScale: 1
    property bool fillTmccKeypad: false
    property var infoController
    property bool infoSelected: false
    property bool infoReadOnly: false
    property int controlTabIndex: 0
    readonly property string kind: accessory.kind || ""
    readonly property bool uncoupler: accessory.uncoupler === true
    readonly property int infoTabIndex: uncoupler ? 3 : kind === "AMC2" ? 2 : 1
    readonly property bool infoHasUnsavedChanges: deviceInfo.hasUnsavedChanges
    readonly property bool infoEditorOpen: deviceInfo.editorOpen
    readonly property bool relayHasUnsavedChanges: relayControls.hasUnsavedChanges
    function discardRelayChanges() { relayControls.discardChanges() }
    signal tabRequested(int index)

    function syncTabSelection() {
        deviceTabs.currentIndex = Qt.binding(() => root.infoSelected ? root.infoTabIndex : root.controlTabIndex)
    }
    onInfoSelectedChanged: syncTabSelection()
    onControlTabIndexChanged: syncTabSelection()
    onKindChanged: Qt.callLater(syncTabSelection)

    TabBar {
        id: deviceTabs
        objectName: root.kind === "AMC2" ? "amc2Tabs" : root.kind === "SENSOR" ? "sensorTabs"
            : root.uncoupler ? "uncouplerTabs" : "tmccAccessoryTabs"
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.topMargin: metrics.accessoryTabInset
        visible: root.kind === "AMC2" || root.kind === "SENSOR" || (root.kind === "TMCC" && root.showTmccTab) || root.uncoupler
        width: Math.min(parent.width, parent.width * 2 / 3 * root.tabScale)
        height: 56 * root.tabScale
        spacing: 6
        padding: 0
        currentIndex: root.infoSelected ? root.infoTabIndex : root.controlTabIndex
        background: Item {}
        Repeater {
            id: deviceTabRepeater
            model: root.kind === "AMC2" ? ["Motors", "Lights", "Info"]
                : root.kind === "SENSOR" ? ["Action", "Info"]
                : root.uncoupler ? ["Uncouplers", "Relays", "ACC", "Info"] : ["Controls", "Info"]
            CabPageTab {
                id: deviceTab
                required property int index
                required property string modelData
                objectName: modelData === "Info" ? "accessoryDeviceInfoTab" : "accessoryDeviceControlTab" + index
                width: (deviceTabs.availableWidth - deviceTabs.spacing * (deviceTabs.count - 1)) / deviceTabs.count
                height: deviceTabs.height
                y: 0
                text: modelData
                labelPixelSize: root.tabLabelPixelSize * root.tabScale
                onClicked: {
                    // Navigation owns selection so canceled edits retain their tab and draft.
                    deviceTabs.currentIndex = Qt.binding(() => root.infoSelected ? root.infoTabIndex : root.controlTabIndex)
                    root.tabRequested(index)
                }
            }
        }
    }

    CabButton {
        objectName: "configureAccessoryDeviceInTabs"
        beveled: true
        anchors.right: parent.right
        y: root.contentTop - metrics.accessoryTabContentGap - height
        width: root.compact ? 108 : 132
        height: (root.compact ? 48 : 56) * 1.1
        visible: root.deckLayout && root.kind === "AMC2"
        enabled: !!root.accessory.tmccId
        text: "Configure"
        font.pixelSize: root.compact ? 17 : 20
        onClicked: root.configureRequested()
    }

    readonly property real contentTop: {
        if (!deviceTabs.visible)
            return 0
        const tab = deviceTabRepeater.itemAt(root.infoSelected ? root.infoTabIndex : root.controlTabIndex)
        return metrics.accessoryTabContentGap + (tab && tab.parent
            ? tab.parent.mapToItem(root, 0, tab.y + tab.height).y
            : deviceTabs.y + deviceTabs.height)
    }

    StateInfoView {
        id: deviceInfo
        objectName: "accessoryDeviceStateInfo"
        anchors.fill: parent
        anchors.topMargin: root.contentTop
        visible: root.infoSelected
        controller: root.infoController
        deckLayout: root.deckLayout
        readOnly: root.infoReadOnly
        showCloseButton: false
    }

    UncouplerControls {
        anchors.top: parent.top
        anchors.topMargin: root.contentTop + 8
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width, 480)
        visible: root.uncoupler && root.controlTabIndex === 0 && !root.infoSelected
        controller: root.controller
        accessoryKey: root.accessory.key || ""
        activeMask: root.accessory.uncouplerActiveMask || 0
        compact: root.compact
    }

    Asc2RelayControls {
        id: relayControls
        objectName: "asc2RelayControls"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: root.contentTop + 8
        visible: root.uncoupler && root.controlTabIndex === 1 && !root.infoSelected
        controller: root.controller
        accessory: root.accessory
        compact: root.compact
    }

    ListView {
        id: sensorActions
        objectName: "sensorSequenceList"
        readonly property int sequenceIndex: (root.accessory.sequences || []).findIndex(option => option.value ===
            (root.sensorChoice >= 0 ? root.sensorChoice : root.accessory.sequence))
        function syncSelection() {
            currentIndex = sequenceIndex
            if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
        }
        onSequenceIndexChanged: syncSelection()
        onModelChanged: Qt.callLater(syncSelection)
        onVisibleChanged: if (visible) Qt.callLater(syncSelection)
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: root.contentTop
        anchors.bottom: parent.bottom
        visible: root.kind === "SENSOR" && !root.infoSelected
        spacing: 14
        clip: true
        model: visible ? root.accessory.sequences || [] : []
        ScrollBar.vertical: ListScrollBar { id: sensorScroll }

        delegate: CabButton {
            id: actionButton
            required property var modelData
            width: ListView.view.width - sensorScroll.gutterWidth
            height: 60
            leftPadding: 10
            rightPadding: 10
            readonly property var directions: /^(.*) R➟L[/](.*) L➟R$/.exec(modelData.label)
            readonly property var actionLabels: directions
                ? ["Right ➟ Left: " + directions[1], "Left ➟ Right: " + directions[2]]
                : [modelData.label]
            text: actionLabels.join(". ")
            Accessible.role: Accessible.Button
            Accessible.name: text
            contentItem: Item {
                RowLayout {
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width, 580)
                    spacing: 12
                    Repeater {
                        model: actionButton.actionLabels
                        Text {
                            required property string modelData
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            Layout.preferredWidth: 1
                            Layout.fillHeight: true
                            text: modelData
                            font: actionButton.font
                            color: actionButton.enabled ? "#ffffff" : "#7d8591"
                            horizontalAlignment: actionButton.directions ? Text.AlignLeft : Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                    }
                }
            }
            objectName: "sensorSequence-" + modelData.value
            selected: (root.sensorChoice >= 0 ? root.sensorChoice : root.accessory.sequence) === modelData.value
            activateOnRelease: true
            onClicked: {
                root.controller.setSensorSequence(root.accessory.key, modelData.value)
                root.sensorSequenceChosen()
            }
        }
    }

    Amc2Controls {
        anchors.fill: parent
        anchors.topMargin: root.contentTop
        visible: root.kind === "AMC2" && !root.infoSelected
        controller: root.controller
        accessory: root.accessory
        motorsSelected: root.controlTabIndex === 0
        deckLayout: root.deckLayout
    }

    RowLayout {
        id: tmcc
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: root.contentTop
        anchors.bottom: parent.bottom
        visible: (root.kind === "TMCC" || (root.uncoupler && root.controlTabIndex === 2)) && !root.infoSelected
        spacing: 8
        property string heldKey: ""
        property int heldAddress: 0
        property int step: 0
        readonly property bool shortThrottle: height < 360
        // Share the former numeric readout's line height and gap across the three actions.
        FontMetrics {
            id: formerValueMetrics
            font.pixelSize: tmcc.shortThrottle ? 26 : 36
            font.bold: true
        }
        readonly property real actionButtonHeight: (shortThrottle ? 32 : 52)
            + (formerValueMetrics.height + (shortThrottle ? 2 : 6)) / 3

        function command(name, data) {
            root.controller.tmccCommand(root.accessory.key, root.accessory.tmccId, name, data)
        }

        function beginThrottle() {
            heldKey = root.accessory.key
            heldAddress = root.accessory.tmccId
        }

        function moveThrottle(value) {
            if (!heldAddress)
                return
            step = value
            root.controller.tmccCommand(heldKey, heldAddress, "RELATIVE_SPEED", value)
        }

        function endThrottle() {
            const key = heldKey
            const address = heldAddress
            heldAddress = 0
            heldKey = ""
            step = 0
            if (address)
                root.controller.tmccCommand(key, address, "RELATIVE_SPEED", 0)
        }

        onVisibleChanged: if (!visible) endThrottle()
        onEnabledChanged: if (!enabled) endThrottle()

        Timer {
            interval: 200
            repeat: true
            running: tmcc.heldAddress > 0 && tmcc.step !== 0
            onTriggered: root.controller.tmccCommand(tmcc.heldKey, tmcc.heldAddress, "RELATIVE_SPEED", tmcc.step)
        }

        Item {
            id: keypadViewport
            objectName: "accessoryKeypadViewport"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
            clip: true

            AccessoryCabKeys {
                id: keypad
                contentScale: Math.min(root.keyContentScale, Math.max(1, keyHeight / 196 * 2.5))
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: root.keyContentScale > 1 || root.fillTmccKeypad ? keypadViewport.height
                    : Math.min(keypadViewport.height, rows * metrics.cabActionTileHeight(root.compact) + (rows - 1) * rowSpacing)
                tmccId: root.accessory.tmccId || 0
                accScope: true
                keyLabels: root.accessory.cabKeyLabels || ({})
                compact: root.compact
                onCommandRequested: (name, data) => tmcc.command(name, data)
            }
        }

        Rectangle {
            objectName: "tmccAccessoryThrottle"
            Layout.preferredWidth: Math.max(108, Math.min(164, tmcc.width * 0.22))
            Layout.fillHeight: true
            border.color: "#496b9d"
            color: "#102858"
            radius: 10

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: tmcc.shortThrottle ? 2 : 6

                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    color: "#c3d3e4"
                    objectName: "accessoryThrottleTitle"
                    text: (root.accessory.cabKeyLabels || ({}))["RELATIVE_SPEED"] || "Current Speed"
                }

                CabButton {
                    objectName: "accessoryDirectionButton"
                    Layout.fillWidth: !root.deckLayout
                    Layout.preferredWidth: root.deckLayout ? parent.width * 0.85 : -1
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredHeight: tmcc.actionButtonHeight * (root.deckLayout ? 0.85 : 1)
                    font.pixelSize: root.deckLayout ? 16 : 20
                    text: "◀ Dir ▶"
                    Accessible.name: "Toggle Direction"
                    onClicked: tmcc.command("TOGGLE_DIRECTION", 0)
                }

                RelativeStepButton { delta: 1 }

                VerticalThrottle {
                    objectName: "tmccAccessoryThrottleSlider"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 70
                    minimumValue: -5
                    maximumValue: 5
                    scaleStep: height < 170 ? 5 : 1
                    springReturn: true
                    value: tmcc.step
                    onGestureStarted: tmcc.beginThrottle()
                    onValueMoved: moved => tmcc.moveThrottle(moved)
                    onGestureFinished: tmcc.endThrottle()
                }

                RelativeStepButton { delta: -1 }
            }
        }
    }

    component RelativeStepButton: CabButton {
        id: stepButton
        required property int delta
        objectName: delta > 0 ? "accessoryRelativePlusButton" : "accessoryRelativeMinusButton"
        Layout.fillWidth: !root.deckLayout
        Layout.preferredWidth: root.deckLayout ? parent.width * 0.85 : -1
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredHeight: tmcc.actionButtonHeight * (root.deckLayout ? 0.85 : 1)
        text: delta > 0 ? "+" : "−"
        font.pixelSize: root.deckLayout ? 26 : 32
        onClicked: {
            tmcc.beginThrottle()
            tmcc.moveThrottle(delta)
            if (!isPointerPressed())
                tmcc.endThrottle()
        }
        onReleased: if (tmcc.step === delta) tmcc.endThrottle()
        onPressCanceled: if (tmcc.step === delta) tmcc.endThrottle()
    }
}

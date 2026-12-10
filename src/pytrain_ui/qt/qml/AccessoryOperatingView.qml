import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    readonly property var controllerInfo: deviceControls.controllerInfo

    readonly property var controllerThrottle: fullHeightAccessoryThrottle ? deckAccessoryThrottle
        : accessoryCabSelected ? accessoryCabControls.controllerThrottle
        : kind === "TMCC" && !infoSelected ? deviceControls.controllerThrottle : null
    readonly property var controllerAnalogControl: {
        if (!visible || !enabled || configurationVisible) return null
        if (controllerThrottle && controllerThrottle.visible) return controllerThrottle
        if (operatingTabs.currentIndex !== 0) return null
        for (let i = 0; i < parentRepeater.count; ++i) {
            const slot = parentRepeater.itemAt(i)
            const control = slot ? slot.analogControl : null
            if (control && control.visible && control.enabled) return control
        }
        return null
    }
    readonly property var controllerAnalog: controllerAnalogControl ? ({
        identity: accessoryKey + "/" + (controllerAnalogControl.operationIdentity || "throttle"),
        orientation: controllerAnalogControl.orientation === Qt.Horizontal ? "horizontal" : "vertical",
        direction: controllerAnalogControl === controllerThrottle ? "toggle" : ""
    }) : ({})
    function controllerMoveAnalog(value) {
        if (controllerAnalogControl) controllerAnalogControl.controllerMove(value)
    }
    function controllerAnalogDirection() {
        if (controllerThrottle && controllerThrottle.visible)
            controllerThrottle.command("TOGGLE_DIRECTION", 0)
    }
    function controllerReleaseAnalog() {
        if (controllerAnalogControl) controllerAnalogControl.controllerMove(0)
    }

    PanelMetrics { id: metrics }

    property var controller
    property bool deckLayout: false
    property bool piLayout: false
    property var accessory: ({})
    property int sensorChoice: -1
    signal sensorSequenceChosen()
    property bool configurationVisible: false
    property bool controlsOnly: false
    readonly property bool shortControls: controlsOnly && height < 400
    readonly property real visibleHeaderHeight: controlsOnly ? 0 : cabHeader.height
    readonly property real visibleTabHeight: controlsOnly ? 0 : operatingTabs.height
    readonly property real controlsContentHeight: pageLayout.implicitHeight + (controlsOnly ? 12 : 24)
    property var infoController
    property bool infoSelected: false
    property alias controllerTabIndex: operatingTabs.currentIndex
    property int deviceControlTabIndex: 0
    readonly property int deviceInfoTabIndex: deviceControls.infoTabIndex
    readonly property bool infoHasUnsavedChanges: deviceControls.infoHasUnsavedChanges
    readonly property bool infoEditorOpen: deviceControls.infoEditorOpen
    readonly property bool hasUnsavedRelayChanges: deviceControls.relayHasUnsavedChanges || operatingRelays.hasUnsavedChanges
    property var requestNavigation: function(action) { action() }
    function discardRelayChanges() { deviceControls.discardRelayChanges(); operatingRelays.discardChanges() }
    signal deviceTabRequested(int index)
    property real controlBottomInset: 0
    readonly property bool compact: height < 850
    readonly property bool hasArtwork: (accessory.artworkSource || "").length > 0
    readonly property real editorTop: pageLayout.y + cabHeader.y + cabHeader.height + 8
    readonly property string kind: accessory.kind || ""
    readonly property bool hasAccessoryCab: !controlsOnly && kind === "OPERATING" && (accessory.sharedCommandAddress === true || accessory.uncoupler === true)
    readonly property int infoTabIndex: accessory.uncoupler ? 3 : hasAccessoryCab ? 2 : 1
    readonly property bool fullHeightAccessoryThrottle: deckLayout && hasAccessoryCab
        && !accessory.uncoupler && accessoryCabSelected
    readonly property bool accessoryCabSelected: hasAccessoryCab && operatingTabs.currentIndex === (accessory.uncoupler ? 2 : 1)
    readonly property real accessoryCabArtworkLimit: Math.max(0,
        pageLayout.height - visibleHeaderHeight - visibleTabHeight - 2 * pageLayout.spacing
        - metrics.accessoryTabContentGap - operationFrame.topPadding
        - operationFrame.bottomPadding - 340)
    signal infoRequested(int tmccId)
    signal configureRequested(int tmccId)
    signal closeRequested()
    signal cabMenuRequested()

    color: "#102858"
    radius: 10

    component OperationArtwork: Rectangle {
        id: artwork
        required property string source
        required property bool playback
        readonly property bool animated: source.toLowerCase().endsWith(".gif")
        color: "#11151a"
        radius: 6
        clip: true

        AnimatedImage {
            anchors.fill: parent
            source: artwork.visible && artwork.animated ? artwork.source : ""
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            playing: artwork.visible && artwork.playback
            visible: artwork.animated
        }

        Image {
            anchors.fill: parent
            source: artwork.visible && !artwork.animated ? artwork.source : ""
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            visible: !artwork.animated
        }
    }

    component AnalogStepButton: RelativeStepButton {
        required property var slider
        objectName: "accessoryAnalogStep" + delta + "-" + slider.operationIdentity
        Layout.preferredWidth: root.shortControls ? 44 : 52
        Layout.preferredHeight: root.shortControls ? 48 : 64
        enabled: slider.enabled
        text: delta < 0 ? "←" : "→"
        Accessible.name: delta < 0 ? "Move left one step" : "Move right one step"
        font.pixelSize: 26
        relativeInput: slider.stepInput
    }

    function releaseHolds() {
        if (kind === "OPERATING" && controller)
            controller.releaseConfiguredHolds(accessory.key)
    }

    readonly property string accessoryKey: accessory.key || ""
    onAccessoryKeyChanged: { operatingTabs.currentIndex = 0; deviceControlTabIndex = 0 }
    onVisibleChanged: if (!visible) {
        releaseHolds()
        operatingTabs.currentIndex = 0
    }
    onEnabledChanged: if (!enabled) releaseHolds()

    ColumnLayout {
        id: pageLayout
        anchors.fill: parent
        anchors.margins: 12
        anchors.topMargin: root.controlsOnly ? 0 : 12
        anchors.bottomMargin: root.controlsOnly ? 0 : 12
        anchors.leftMargin: 6
        anchors.rightMargin: anchors.leftMargin
        spacing: 10

        RowLayout {
            id: cabHeader
            visible: !root.controlsOnly
            Layout.fillWidth: true
            Layout.minimumHeight: titleControls.implicitHeight
            Layout.preferredHeight: Math.max(titleControls.implicitHeight, root.compact ? 76 : 96)
            spacing: 8

            CabButton {
                objectName: "accessoryBackButton"
                beveled: true
                Layout.preferredWidth: root.compact ? 106 : 132
                Layout.preferredHeight: root.compact ? 72 : 88
                text: "Back"
                enabled: !root.configurationVisible
                font.pixelSize: root.compact ? 20 : 24
                onClicked: root.closeRequested()
            }

            CabMenuTitle {
                id: titleControls
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                compact: root.compact
                menuEnabled: !root.configurationVisible
                title: root.accessory.title || "Accessory"
                identity: root.accessory.tmccId && !(root.hasAccessoryCab && operatingTabs.currentIndex === root.infoTabIndex)
                    ? "ACC " + root.accessory.tmccId : root.hasAccessoryCab ? " " : ""
                onActivated: root.cabMenuRequested()
            }

            AllStopButton {
                compact: root.compact
                onClicked: root.controller.halt()
            }
        }

        RowLayout {
            id: artworkRow
            Layout.fillWidth: true
            Layout.rightMargin: root.fullHeightAccessoryThrottle ? deckAccessoryThrottle.width + 8 : 0
            spacing: 10
            enabled: !root.configurationVisible
            visible: !(root.deckLayout && ["AMC2", "SENSOR"].includes(root.kind))
                && (root.hasArtwork || (!!root.accessory.tmccId && root.kind !== "TMCC"))
                && (!root.controlsOnly || root.height > operationFrame.implicitHeight + 100)
            Item {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredHeight: root.hasArtwork ? root.fullHeightAccessoryThrottle
                    ? Math.min(140, width / Math.max(1, Number(root.accessory.artworkAspectRatio || 3))) : Math.min(
                    root.hasAccessoryCab ? Math.min(root.height * 0.38, root.accessoryCabArtworkLimit)
                    : root.kind === "OPERATING" ? Math.min(root.height * 0.38, Math.max(0,
                        pageLayout.height - visibleHeaderHeight - visibleTabHeight - operationFrame.implicitHeight
                        - metrics.accessoryTabContentGap - 2 * pageLayout.spacing))
                    : root.kind === "AMC2" && root.infoSelected ? Math.min(root.height * 0.23,
                        Math.max(0, pageLayout.height - visibleHeaderHeight - metrics.accessoryFixedInfoMinimumHeight - 56
                            - metrics.accessoryTabInset - 2 * pageLayout.spacing))
                    : root.height * (root.compact && root.accessory.uncoupler ? 0.14 : 0.23),
                    width / Math.max(1, Number(root.accessory.artworkAspectRatio || 3))
                        * (root.kind === "OPERATING" ? 1.5 : 1)) : 0

                Rectangle {
                    objectName: "accessoryArtwork"
                    anchors.fill: parent
                    visible: root.hasArtwork
                    color: ["AMC2", "SENSOR", "ASC2", "BPC2"].includes(root.kind) ? "#e8ebef" : "#0f1216"
                    radius: 8
                    clip: true

                    Image {
                        anchors.fill: parent
                        source: root.accessory.artworkSource || ""
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                    }

                    ControlTapHandler {
                        enabled: root.hasArtwork
                        holdEnabled: true
                        function showInfo() {
                            if (root.controlsOnly)
                                root.infoRequested(root.accessory.tmccId)
                            else if (root.kind === "OPERATING")
                                operatingTabs.currentIndex = root.infoTabIndex
                            else if (!root.infoSelected)
                                root.infoRequested(root.accessory.tmccId)
                        }
                        onTappedTwice: showInfo()
                        onHeldGesture: showInfo()
                    }
                }
            }

            ColumnLayout {
                visible: root.kind === "AMC2" || root.accessory.uncoupler === true
                Layout.preferredWidth: root.compact ? 108 : 132
                Layout.minimumWidth: Layout.preferredWidth
                Layout.maximumWidth: Layout.preferredWidth
                Layout.alignment: Qt.AlignVCenter
                spacing: 14

                CabButton {
                    objectName: "configureAccessoryDevice"
                    Layout.fillWidth: true
                    Layout.preferredHeight: (root.compact ? 48 : 56) * 1.1
                    text: "Configure"
                    font.pixelSize: root.compact ? 17 : 20
                    visible: root.kind === "AMC2" || root.accessory.uncoupler === true
                    enabled: !!root.accessory.tmccId
                    onClicked: root.configureRequested(root.accessory.tmccId)
                }
            }
        }

        AccessoryDeviceControls {
            id: deviceControls
            Layout.topMargin: root.deckLayout && root.kind === "SENSOR" ? Math.max(0, metrics.sectionGap - 4)
                : root.kind === "AMC2" || root.kind === "SENSOR" || root.accessory.uncoupler
                    ? metrics.sectionGap : 0
            Layout.bottomMargin: !root.deckLayout && !root.infoSelected && root.kind === "TMCC"
                ? Math.max(0, root.controlBottomInset - pageLayout.anchors.bottomMargin) : 0
            enabled: !root.configurationVisible
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.kind !== "" && root.kind !== "OPERATING"
            controller: root.controller
            accessory: root.accessory
            deckLayout: root.deckLayout
            piLayout: root.piLayout
            onConfigureRequested: root.configureRequested(root.accessory.tmccId)
            sensorChoice: root.sensorChoice
            onSensorSequenceChosen: root.sensorSequenceChosen()
            compact: root.compact
            infoController: root.infoController
            infoSelected: root.infoSelected
            controlTabIndex: root.deviceControlTabIndex
            onTabRequested: index => root.deviceTabRequested(index)
        }

        ColumnLayout {
            visible: root.kind === "OPERATING"
            Layout.fillWidth: true
            Layout.fillHeight: root.accessoryCabSelected
            Layout.rightMargin: root.fullHeightAccessoryThrottle ? deckAccessoryThrottle.width + 8 : 0
            Layout.topMargin: Math.max(0, metrics.accessoryTabInset - pageLayout.spacing)
            spacing: metrics.accessoryTabContentGap

            RowLayout {
                id: operatingTabs
                visible: !root.controlsOnly
                objectName: "operatingAccessoryTabs"
                Layout.preferredWidth: root.fullHeightAccessoryThrottle ? parent.width : parent.width * 2 / 3
                Layout.maximumWidth: Layout.preferredWidth
                Layout.preferredHeight: 56
                Layout.maximumHeight: Layout.preferredHeight
                Layout.fillHeight: false
                spacing: 6
                property int currentIndex: 0
                onCurrentIndexChanged: {
                    deckAccessoryThrottle.releaseHolds()
                    if (currentIndex !== 0) root.releaseHolds()
                }

                CabPageTab {
                    objectName: "operatingControlsTab"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 0
                    text: root.accessory.uncoupler ? "Uncouplers" : "Controls"
                    checked: operatingTabs.currentIndex === 0
                    onClicked: root.requestNavigation(() => operatingTabs.currentIndex = 0)
                }
                CabPageTab {
                    objectName: "operatingRelaysTab"
                    visible: root.accessory.uncoupler === true
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 0
                    text: "Relays"
                    checked: visible && operatingTabs.currentIndex === 1
                    onClicked: root.requestNavigation(() => operatingTabs.currentIndex = 1)
                }
                CabPageTab {
                    objectName: "operatingAccTab"
                    visible: root.hasAccessoryCab
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 0
                    text: "ACC"
                    checked: root.accessoryCabSelected
                    onClicked: root.requestNavigation(() => operatingTabs.currentIndex = (root.accessory.uncoupler ? 2 : 1))
                }
                CabPageTab {
                    objectName: "operatingInfoTab"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 0
                    text: "Info"
                    checked: operatingTabs.currentIndex === root.infoTabIndex
                    onClicked: root.requestNavigation(() => operatingTabs.currentIndex = root.infoTabIndex)
                }
            }

            Frame {
                id: operationFrame
                objectName: "accessoryOperationFrame"
                Layout.fillWidth: true
                Layout.fillHeight: root.accessoryCabSelected
                padding: root.shortControls ? 4 : 8
                background: Rectangle {
                    radius: 8
                    color: "#16376b"
                    border.color: "#5275a4"
                }

                contentItem: ColumnLayout {
                GridLayout {
                    id: operationGrid
                    visible: operatingTabs.currentIndex === 0 && !root.accessory.uncoupler
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignHCenter
                    Layout.maximumWidth: hasAnalog ? Infinity : columns * (targetButtonSize + 2 * cardInset)
                        + (columns - 1) * columnSpacing
                    columns: Math.max(1, Math.min(root.controlsOnly ? 4 : 3, buttonCount))
                    rowSpacing: 8
                    columnSpacing: 8

                    readonly property var operations: root.accessory.operations || []
                    readonly property bool hasAnalog: operations.some(operation => operation.analogInput)
                    readonly property int buttonCount: operations.reduce(
                        (count, operation) => count + (operation.analogInput ? 0 : operation.control === "command_pair" ? 2 : 1), 0)
                    readonly property int cardInset: root.shortControls ? 5 : 9
                    readonly property int controlGap: 8
                    readonly property int buttonRows: {
                        let rows = 1, used = 0
                        for (const operation of operations.filter(op => !op.analogInput)) {
                            const span = operation.control === "command_pair" ? Math.min(2, columns) : 1
                            if (used + span > columns) { rows++; used = 0 }
                            used += span
                        }
                        return rows
                    }
                    readonly property int targetButtonSize: root.shortControls
                        ? Math.max(64,Math.min(144,(root.height - (hasAnalog ? 108 : 24) - buttonRows*40)/buttonRows))
                        : 2 * metrics.cabActionTileHeight(root.compact)
                    readonly property real columnWidth: Math.max(0, (width - (columns - 1) * columnSpacing) / columns)

                    Repeater {
                        id: parentRepeater
                        // Keep delegates alive while device feedback refreshes their data.
                        readonly property var orderedOperations: operationGrid.operations.filter(operation => !operation.analogInput)
                            .concat(operationGrid.operations.filter(operation => operation.analogInput))
                        model: orderedOperations.length

                        delegate: Item {
                            id: operationSlot
                            property alias analogControl: analogSlider
                            required property int index
                            readonly property var operation: parentRepeater.orderedOperations[index] || ({})
                            readonly property int span: operation.analogInput ? operationGrid.columns
                                : operation.control === "command_pair" ? Math.min(2, operationGrid.columns) : 1

                            Layout.columnSpan: span
                            Layout.preferredWidth: operationGrid.columnWidth * span + (span - 1) * operationGrid.columnSpacing
                            Layout.preferredHeight: operationRow.height
                            Layout.alignment: Qt.AlignTop | Qt.AlignHCenter

                            Rectangle {
                                id: operationRow
                                EmergencyStopGuard { control: operationRow }
                                readonly property var modelData: operationSlot.operation
                                readonly property var analog: modelData.analogInput || null
                                readonly property bool vertical: analog !== null && analog.orientation === "vertical"
                                readonly property string controlKind: modelData.control || ""
                                readonly property bool pulse: controlKind === "momentary_pulse"
                                readonly property bool operationActive: modelData.held === true || modelData.state === "ON"
                                readonly property bool canOperate: root.visible && root.enabled && operatingTabs.currentIndex === 0 && modelData.enabled === true
                                readonly property bool paired: controlKind === "command_pair"
                                readonly property bool toggles: controlKind === "latch" || controlKind === "command_toggle"
                                readonly property bool powerButton: paired || toggles
                                readonly property bool holding: controlKind === "momentary_hold"
                                property string heldAccessory: ""
                                property string heldOperation: ""
                                readonly property bool playbackRequested: modelData.animationRunning === true
                                readonly property int playbackDuration: modelData.animationDuration || 0
                                readonly property bool artworkActive: pulse || playbackDuration > 0 ? playbackTimer.running : operationActive
                                readonly property string stateArtwork: (artworkActive ? modelData.onImageSource : modelData.offImageSource) || ""
                                readonly property string artworkSource: {
                                    if (stateArtwork && !legacyPowerIcon(stateArtwork) && (!powerButton || stateArtwork.toLowerCase().endsWith(".gif")))
                                        return stateArtwork
                                    const sharedArtwork = modelData.imageSource || ""
                                    return legacyPowerIcon(sharedArtwork) ? "" : sharedArtwork
                                }
                                readonly property bool artworkOnButton: analog === null && !powerButton && artworkSource !== ""
                                readonly property bool playArtwork: root.visible && (pulse || playbackDuration > 0
                                    ? playbackTimer.running : playbackRequested)
                                readonly property real artworkWidth: Math.min(200, operationSlot.width * 0.28)
                                readonly property real artworkSpace: artworkSource && !artworkOnButton ? artworkWidth + 10 : 0
                                readonly property real controlsWidth: width - 2 * operationGrid.cardInset - artworkSpace
                                readonly property string artworkIdentity: (root.accessory.key || "") + "/" + (modelData.key || "")

                                function legacyPowerIcon(source) {
                                    const filename = (source || "").split("/").pop().toLowerCase()
                                    if (filename === "on_button.jpg")
                                        return "power-on"
                                    if (filename === "off_button.jpg")
                                        return "power-off"
                                    return ""
                                }

                                function activate(action) {
                                    if (!canOperate || !root.controller)
                                        return
                                    const accessoryKey = root.accessory.key
                                    const operationKey = modelData.key
                                    if (!root.controller.activateConfiguredOperation(accessoryKey, operationKey, action))
                                        return
                                    if (action === "press") {
                                        heldAccessory = accessoryKey
                                        heldOperation = operationKey
                                    }
                                    if (pulse || playbackDuration > 0)
                                        playbackTimer.restart()
                                }

                                function cancelInteraction() {
                                    playbackTimer.stop()
                                    release()
                                }
                                function release() {
                                    if (!heldAccessory)
                                        return
                                    const accessoryKey = heldAccessory
                                    const operationKey = heldOperation
                                    heldAccessory = ""
                                    heldOperation = ""
                                    if (root.controller)
                                        root.controller.activateConfiguredOperation(accessoryKey, operationKey, "release")
                                }

                                onCanOperateChanged: if (!canOperate) release()
                                Component.onDestruction: release()

                                function startTimedPlayback() {
                                    if (playbackRequested && playbackDuration > 0 && root.visible)
                                        playbackTimer.restart()
                                }

                                Component.onCompleted: startTimedPlayback()
                                onPlaybackRequestedChanged: startTimedPlayback()
                                onArtworkIdentityChanged: {
                                    release()
                                    playbackTimer.stop()
                                    startTimedPlayback()
                                }

                                Timer {
                                    id: playbackTimer
                                    interval: Math.max(1, operationRow.playbackDuration || operationRow.modelData.pulseDuration || 0)
                                }
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: analog !== null ? operationSlot.width : Math.min(operationSlot.width,
                                    2 * operationGrid.cardInset + artworkSpace + operationGrid.targetButtonSize
                                    + (paired ? operationGrid.targetButtonSize + operationGrid.controlGap : 0))
                                height: Math.max(vertical ? 250 : 0, operationContent.implicitHeight + 2 * operationGrid.cardInset)
                                radius: 8
                                color: "#272d35"
                                border.width: 1
                                border.color: "#4b5664"

                                RowLayout {
                                    id: operationContent
                                    anchors.fill: parent
                                    anchors.margins: operationGrid.cardInset
                                    spacing: 10

                                    OperationArtwork {
                                        Layout.preferredWidth: operationRow.artworkWidth
                                        Layout.fillHeight: true
                                        visible: operationRow.artworkSource !== "" && !operationRow.artworkOnButton
                                        source: operationRow.artworkSource
                                        playback: operationRow.playArtwork
                                        opacity: operationRow.canOperate ? 1 : 0.42
                                    }

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        spacing: 4

                                        Label {
                                            Layout.fillWidth: true
                                            text: operationRow.modelData.label || ""
                                            color: "#f4f6f8"
                                            font.pixelSize: 18
                                            font.bold: true
                                            elide: Text.ElideRight
                                        }
                                        RowLayout {
                                            id: operationControls
                                            Layout.alignment: Qt.AlignHCenter
                                            spacing: operationGrid.controlGap
                                            visible: operationRow.analog === null && operationRow.controlKind !== ""
                                            readonly property real buttonSize: Math.max(0, Math.min(operationGrid.targetButtonSize,
                                                operationGrid.columnWidth - 2 * operationGrid.cardInset,
                                                operationRow.paired ? (operationRow.controlsWidth - spacing) / 2 : operationRow.controlsWidth))

                                            Repeater {
                                                model: operationRow.paired ? ["on", "off"] : operationRow.toggles ? ["toggle"] : []

                                                FunctionButton {
                                                    required property string modelData
                                                    readonly property string action: modelData === "toggle"
                                                        ? (operationRow.operationActive ? "off" : "on") : modelData
                                                    objectName: "accessoryOperation-" + (operationRow.modelData.key || "") + "-" + modelData
                                                    Layout.preferredWidth: operationControls.buttonSize
                                                    Layout.preferredHeight: operationControls.buttonSize
                                                    Layout.minimumWidth: operationControls.buttonSize
                                                    Layout.maximumWidth: operationControls.buttonSize
                                                    Layout.minimumHeight: operationControls.buttonSize
                                                    Layout.maximumHeight: operationControls.buttonSize
                                                    enabled: operationRow.canOperate
                                                    text: (operationRow.toggles ? operationRow.modelData.actionLabel : "")
                                                        || (action === "on" ? "On" : "Off")
                                                    readonly property string stateIcon: (action === "on"
                                                        ? operationRow.modelData.onImageSource : operationRow.modelData.offImageSource) || ""
                                                    trialIcon: operationRow.legacyPowerIcon(stateIcon) || (stateIcon ? "" : "power-" + action)
                                                    iconSource: trialIcon ? "" : stateIcon
                                                    stacked: true
                                                    padding: 10
                                                    font.pixelSize: metrics.cabActionLabelSize(root.compact) + 7
                                                    fitLabelWidth: true
                                                    iconSize: Math.max(12,Math.min(operationControls.buttonSize*0.6,
                                                        operationControls.buttonSize - 2*padding - font.pixelSize*1.3 - 6))
                                                    onClicked: operationRow.activate(action)
                                                }
                                            }

                                            CabButton {
                                                id: actionButton
                                                objectName: "accessoryOperation-" + (operationRow.modelData.key || "") + "-" +
                                                    (operationRow.holding ? "press" : "fire")
                                                visible: !operationRow.powerButton
                                                Layout.preferredWidth: operationControls.buttonSize
                                                Layout.preferredHeight: operationControls.buttonSize
                                                Layout.minimumWidth: operationControls.buttonSize
                                                Layout.maximumWidth: operationControls.buttonSize
                                                Layout.minimumHeight: operationControls.buttonSize
                                                Layout.maximumHeight: operationControls.buttonSize
                                                enabled: operationRow.canOperate
                                                Accessible.name: operationRow.modelData.label || ""
                                                text: operationRow.artworkOnButton ? "" : (operationRow.modelData.label || "")
                                                selected: operationRow.modelData.held === true || (operationRow.pulse && playbackTimer.running)
                                                opacity: operationRow.canOperate ? 1 : 0.6
                                                activateOnRelease: !operationRow.holding && !repeatWhileHeld
                                                holdWithinBounds: operationRow.holding
                                                repeatWhileHeld: operationRow.controlKind === "command"
                                                    && operationRow.analog === null && operationRow.modelData.repeat > 0
                                                repeatInterval: operationRow.modelData.repeat || 100
                                                onClicked: operationRow.activate(operationRow.holding ? "press" : "fire")
                                                onReleased: if (operationRow.holding) operationRow.release()
                                                onPressCanceled: if (operationRow.holding) operationRow.release()

                                                OperationArtwork {
                                                    anchors.fill: parent
                                                    anchors.margins: 12
                                                    visible: operationRow.artworkOnButton
                                                    source: operationRow.artworkSource
                                                    playback: operationRow.playArtwork
                                                    opacity: operationRow.canOperate ? 1 : 0.5
                                                }

                                                Rectangle {
                                                    visible: operationRow.holding || actionButton.repeatWhileHeld
                                                    anchors.top: parent.top
                                                    anchors.right: parent.right
                                                    anchors.margins: 8
                                                    width: 25
                                                    height: width
                                                    radius: width / 2
                                                    color: operationRow.artworkOnButton ? "#263b50" : "transparent"

                                                    Text {
                                                        anchors.centerIn: parent
                                                        text: "↻"
                                                        color: "white"
                                                        font.pixelSize: 20
                                                    }
                                                }
                                            }
                                        }

                                        RowLayout {
                                            visible: operationRow.analog !== null
                                            Layout.fillWidth: true
                                            Layout.fillHeight: operationRow.vertical
                                            readonly property bool showStepKeys: !operationRow.vertical
                                                && analogSlider.input && analogSlider.input.springReturn && width >= 240
                                            spacing: 8
                                            Item { visible: operationRow.vertical; Layout.fillWidth: true }
                                            AnalogStepButton {
                                                visible: parent.showStepKeys
                                                slider: analogSlider
                                                delta: -1
                                            }
                                            Slider {
                                                id: analogSlider
                                                EmergencyStopGuard { control: analogSlider }
                                                objectName: "accessoryAnalogSlider-" + (operationRow.modelData.key || "")
                                                Accessible.name: operationRow.modelData.label || ""
                                                SliderHaptics {
                                                    control: analogSlider
                                                    dragging: analogSlider.pressed && !!analogSlider.input?.springReturn
                                                    value: Math.round(analogSlider.value)
                                                    relative: true
                                                    neutral: analogSlider.neutral
                                                    maximumLevel: Math.max(Math.abs(analogSlider.from - neutral),
                                                        Math.abs(analogSlider.to - neutral))
                                                }
                                                readonly property var input: operationRow.analog
                                                readonly property int neutral: input ? input.neutral : 0
                                                readonly property string operationIdentity: (root.accessory.key || "") + "/" +
                                                    (operationRow.modelData.key || "")
                                                readonly property string pressedIdentity: analogInteraction.active
                                                    ? analogInteraction.capturedIdentity : ""
                                                readonly property bool controllerHeld: analogInteraction.controllerHeld
                                                function controllerMove(step) {
                                                    if (!step) {
                                                        analogInteraction.observeControllerNeutral()
                                                        return
                                                    }
                                                    if (haltCanceled || !analogInteraction.begin("controller")) return
                                                    analogInteraction.move(step)
                                                    sendStep(false)
                                                }
                                                property alias lastSent: analogInteraction.lastSent
                                                visible: input !== null
                                                enabled: visible && !root.configurationVisible && operationRow.canOperate
                                                orientation: operationRow.vertical ? Qt.Vertical : Qt.Horizontal
                                                Layout.fillWidth: !operationRow.vertical
                                                Layout.fillHeight: operationRow.vertical
                                                Layout.alignment: Qt.AlignHCenter
                                                readonly property bool shortControl: root.controlsOnly && root.height < 400
                                                Layout.preferredHeight: operationRow.vertical ? -1 : shortControl ? 56 : 80
                                                from: input ? input.minimum : 0
                                                to: input ? input.maximum : 1
                                                stepSize: 1
                                                snapMode: Slider.SnapAlways
                                                value: neutral

                                                background: Rectangle {
                                                    objectName: "accessoryAnalogTrough-" + (operationRow.modelData.key || "")
                                                    x: operationRow.vertical ? (analogSlider.width - width) / 2
                                                        : analogSlider.leftPadding
                                                    y: operationRow.vertical ? analogSlider.topPadding + analogSlider.handle.height / 2 : analogSlider.shortControl ? 6 : 12
                                                    width: operationRow.vertical ? 8
                                                        : Math.max(0, analogSlider.availableWidth)
                                                    height: operationRow.vertical
                                                        ? Math.max(0, analogSlider.availableHeight - analogSlider.handle.height) : 8
                                                    radius: 4
                                                    color: "#141e29"
                                                    border.color: "#536579"
                                                }

                                                handle: Item {
                                                    id: boomThumb
                                                    width: operationRow.vertical ? 34 : 96
                                                    height: operationRow.vertical ? 34 : analogSlider.shortControl ? 40 : 65
                                                    x: operationRow.vertical ? (analogSlider.width - width) / 2
                                                        : analogSlider.leftPadding + analogSlider.visualPosition *
                                                            (analogSlider.availableWidth - width)
                                                    y: operationRow.vertical ? analogSlider.topPadding + analogSlider.visualPosition *
                                                        (analogSlider.availableHeight - height) : analogSlider.shortControl ? 6 : 12
                                                    opacity: analogSlider.enabled ? 1 : 0.5

                                                    Rectangle {
                                                        visible: !operationRow.vertical
                                                        anchors.horizontalCenter: boomGrip.horizontalCenter
                                                        anchors.verticalCenter: boomGrip.verticalCenter
                                                        width: 18
                                                        height: boomGrip.height + 22
                                                        radius: 8
                                                        color: "#111e28"
                                                        border.color: "#698492"
                                                    }
                                                    Rectangle {
                                                        anchors.left: parent.left
                                                        anchors.right: parent.right
                                                        anchors.bottom: parent.bottom
                                                        visible: operationRow.vertical
                                                        height: parent.height
                                                        radius: 6
                                                        border.color: "#829eaf"
                                                        gradient: Gradient {
                                                            GradientStop {
                                                                position: 0
                                                                color: analogSlider.pressed ? "#457c99" : "#698ba0"
                                                            }
                                                            GradientStop { position: 1; color: "#203e52" }
                                                        }
                                                    }
                                                    ThrottleGrip {
                                                        id: boomGrip
                                                        visible: !operationRow.vertical
                                                        anchors.left: parent.left
                                                        anchors.right: parent.right
                                                        anchors.bottom: parent.bottom
                                                        anchors.bottomMargin: analogSlider.shortControl ? 4 : 11
                                                        height: analogSlider.shortControl ? 32 : 43
                                                        caption: "RELATIVE"
                                                        valueText: Math.round(analogSlider.value).toString()
                                                        pressed: analogSlider.pressed
                                                    }
                                                }

                                                property QtObject stepInput: RelativeStepInput {
                                                    control: analogSlider
                                                    targetIdentity: analogSlider.operationIdentity
                                                    onStarted: analogInteraction.begin("step", analogSlider.neutral)
                                                    onMoved: moved => analogInteraction.move(moved, true)
                                                    onFinished: analogInteraction.finish()
                                                }
                                                property alias haltCanceled: analogInteraction.interactionCanceled
                                                function cancelInteraction() { stepInput.cancel(); analogInteraction.cancel() }
                                                SliderInteraction {
                                                    id: analogInteraction
                                                    control: analogSlider
                                                    minimumValue: analogSlider.from
                                                    maximumValue: analogSlider.to
                                                    value: analogSlider.value
                                                    neutral: analogSlider.neutral
                                                    orientation: analogSlider.orientation
                                                    inverted: orientation === Qt.Vertical
                                                    springReturn: analogSlider.input
                                                        ? analogSlider.input.springReturn : false
                                                    pointerPressed: analogSlider.pressed
                                                    confirmOnRelease: false
                                                    trackRelativeFeedback: false
                                                    cancelWhenUnavailable: false
                                                    resetLastForController: false
                                                    repeatInterval: analogSlider.input ? analogSlider.input.repeat : 0
                                                    targetIdentity: analogSlider.operationIdentity
                                                    targetData: ({key: root.accessory.key || "",
                                                        operation: operationRow.modelData.key || ""})
                                                    onPendingValueChanged: {
                                                        if (analogSlider.value !== pendingValue)
                                                            analogSlider.value = pendingValue
                                                    }
                                                    onDraftReset: resetValue => analogSlider.value = resetValue
                                                    onStarted: (target, source) => {
                                                        if (source === "pointer") analogSlider.sendStep(false)
                                                    }
                                                    onMoved: analogSlider.sendStep(false)
                                                    onRepeated: analogSlider.sendStep(true)
                                                }
                                                function sendStep(repeated) {
                                                    if (analogInteraction.acceptsDelivery(value, repeated) && root.controller) {
                                                        const target = analogInteraction.capturedTarget
                                                        root.controller.sendAnalogOperation(target.key, target.operation,
                                                            Math.round(value))
                                                    }
                                                }

                                                function resetGesture(clearLast = true) {
                                                    analogInteraction.reset(clearLast)
                                                }

                                                onPressedChanged: {
                                                    if (!pressed) {
                                                        resetGesture(false)
                                                        return
                                                    }
                                                    analogInteraction.begin("pointer", value)
                                                }
                                                onMoved: analogInteraction.move(value)
                                                TapHandler {
                                                    enabled: analogSlider.enabled
                                                    onTapped: point => {
                                                        if (analogSlider.haltCanceled) return
                                                        const slider = analogSlider
                                                        const horizontal = slider.orientation === Qt.Horizontal
                                                        const size = horizontal ? slider.availableWidth : slider.availableHeight
                                                        const handleSize = horizontal ? slider.handle.width : slider.handle.height
                                                        const position = horizontal ? point.position.x - slider.leftPadding
                                                            : point.position.y - slider.topPadding
                                                        const fraction = Math.max(0, Math.min(1,
                                                            (position - handleSize / 2) / Math.max(1, size - handleSize)))
                                                        const step = analogInteraction.fractionToValue(fraction)
                                                        if (analogInteraction.acceptsTap(step) && root.controller) {
                                                            const target = analogInteraction.capturedTarget
                                                            root.controller.sendAnalogOperation(target.key,
                                                                target.operation, step)
                                                        }
                                                    }
                                                }
                                            }
                                            AnalogStepButton {
                                                visible: parent.showStepKeys
                                                slider: analogSlider
                                                delta: 1
                                            }
                                            Item { visible: operationRow.vertical; Layout.fillWidth: true }
                                        }
                                        Item { Layout.fillHeight: true }


                                    }
                                }
                            }
                        }
                    }
                }

                    UncouplerControls {
                        visible: operatingTabs.currentIndex === 0 && root.accessory.uncoupler === true
                        Layout.fillWidth: true
                        Layout.maximumWidth: 480
                        Layout.alignment: Qt.AlignHCenter
                        controller: root.controller
                        accessoryKey: root.accessoryKey
                        activeMask: root.accessory.uncouplerActiveMask || 0
                        compact: root.compact
                    }

                    Asc2RelayControls {
                        id: operatingRelays
                        objectName: "operatingRelayControls"
                        visible: root.accessory.uncoupler === true && operatingTabs.currentIndex === 1
                        Layout.fillWidth: true
                        controller: root.controller
                        accessory: root.accessory
                        compact: root.compact
                    }

                    AccessoryDeviceControls {
                        id: accessoryCabControls
                        visible: root.accessoryCabSelected
                        enabled: !root.configurationVisible
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        controller: root.controller
                        accessory: ({ kind: "TMCC", key: root.accessoryKey, tmccId: root.accessory.tmccId,
                            cabKeyLabels: root.accessory.cabKeyLabels || ({}) })
                        compact: root.compact
                        deckLayout: root.deckLayout
                        piLayout: root.piLayout
                        showTmccTab: false
                        fillTmccKeypad: true
                        showTmccThrottle: !root.fullHeightAccessoryThrottle
                    }

                    ColumnLayout {
                        id: infoMappings
                        visible: operatingTabs.currentIndex === root.infoTabIndex
                        Layout.fillWidth: true
                        spacing: 4
                        readonly property bool sharedCommandAddress: root.accessory.sharedCommandAddress === true
                        readonly property real operationWidth: width * (sharedCommandAddress ? 0.40 : 0.27)

                        component MappingRow: Rectangle {
                            id: mappingRow
                            required property string operationText
                            required property string mappingText
                            property string keyText: ""
                            property bool heading: false
                            Layout.fillWidth: true
                            implicitHeight: mappingLayout.implicitHeight + 16
                            radius: 5
                            color: heading ? "#23466a" : "#102858"

                            RowLayout {
                                id: mappingLayout
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 12

                                Label {
                                    visible: !infoMappings.sharedCommandAddress
                                    Layout.preferredWidth: infoMappings.width * 0.18
                                    text: mappingRow.keyText
                                    color: mappingRow.heading ? "#aeb7c2" : "white"
                                    font.pixelSize: root.compact ? 16 : 20
                                    font.bold: mappingRow.heading
                                    wrapMode: Text.Wrap
                                }
                                Label {
                                    Layout.preferredWidth: infoMappings.operationWidth
                                    text: mappingRow.operationText
                                    color: mappingRow.heading ? "#aeb7c2" : "white"
                                    font.pixelSize: root.compact ? 16 : 20
                                    font.bold: mappingRow.heading
                                    wrapMode: Text.Wrap
                                }
                                Label {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    text: mappingRow.mappingText
                                    color: mappingRow.heading ? "#aeb7c2" : "white"
                                    font.pixelSize: root.compact ? 16 : 20
                                    font.bold: mappingRow.heading
                                    wrapMode: Text.Wrap
                                }
                            }
                        }

                        Label {
                            visible: infoMappings.sharedCommandAddress
                            Layout.fillWidth: true
                            Layout.margins: 8
                            text: "TMCC ID " + root.accessory.tmccId
                            color: "white"
                            font.pixelSize: root.compact ? 16 : 20
                            font.bold: true
                        }

                        Label {
                            visible: (root.accessory.accessoryTypeName || "").length > 0
                            Layout.fillWidth: true
                            Layout.leftMargin: 8
                            Layout.rightMargin: 8
                            Layout.bottomMargin: 8
                            text: "Type: " + (root.accessory.accessoryTypeName || "")
                            color: "#aeb7c2"
                            font.pixelSize: root.compact ? 16 : 20
                            wrapMode: Text.Wrap
                        }

                        MappingRow {
                            heading: true
                            operationText: "Operation"
                            keyText: "Key"
                            mappingText: infoMappings.sharedCommandAddress ? "Accessory Panel Keys" : "Assignment"
                        }

                        Repeater {
                            model: root.accessory.operations || []
                            delegate: MappingRow {
                                required property var modelData
                                readonly property var assignments: modelData.lcsLabels || []
                                readonly property string keys: modelData.accessoryKeys || ""
                                operationText: modelData.label
                                keyText: modelData.key || ""
                                mappingText: infoMappings.sharedCommandAddress ? keys
                                    : ["TMCC " + modelData.tmccId].concat(assignments).concat(keys ? [keys] : []).join(" · ")
                            }
                        }
                    }
                }
            }
        }

        Item {
            Layout.fillHeight: true
            Layout.preferredHeight: 0
            visible: root.kind === "OPERATING" && !root.accessoryCabSelected
        }
    }

    AccessoryThrottle {
        id: deckAccessoryThrottle
        objectName: "deckAccessoryThrottle"
        visible: root.fullHeightAccessoryThrottle
        enabled: root.enabled && !root.configurationVisible
        x: pageLayout.x + pageLayout.width - width
        y: pageLayout.y + artworkRow.y
        width: Math.max(108, Math.min(164, pageLayout.width * 0.22))
        height: Math.max(0, pageLayout.y + pageLayout.height - y)
        controller: root.controller
        accessory: root.accessory
        deckLayout: true
    }
}

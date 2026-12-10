import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    property alias controllerInfo: stateInfo
    objectName: "operatingCabView"
    PanelMetrics { id: metrics }
    required property var cab
    property var controlCab: cab
    readonly property var keyCab: effectsVisible && !stateInfoVisible ? cab : controlCab
    readonly property string titleRoadNumber: {
        const number = String(keyCab.roadNumber || "").trim()
        return /^[0-9]+$/.test(number) ? number.replace(/^0+(?=[0-9])/, "") : number
    }
    readonly property bool linkedCarSelected: controlCab !== cab
    readonly property bool drivingStandaloneCar: cab.isStandalonePassenger || cab.isStandaloneFreight
    required property var selection
    property bool deckLayout: false
    property bool piLayout: false
    property real stateTilesBottomExtension: 0
    property var trainLinks: null
    signal sidebarEngineRequested(int tmccId)
    signal sidebarTrainRequested(int tmccId)
    signal sidebarCarRequested(int tmccId)
    property var infoController: null
    property bool stateInfoVisible: false
    property bool stateInfoFromRoster: false
    property bool stateInfoFromTab: false
    property string stateInfoIdentity: ""
    readonly property bool stateInfoEditorOpen: stateInfo.editorOpen
    readonly property bool stateInfoHasUnsavedChanges: stateInfo.hasUnsavedChanges
    signal cabMenuRequested()
    signal stateInfoRequested()
    signal stateInfoTabRequested()
    signal controlPageRequested(int index)
    signal stateInfoClosed()
    property bool effectsVisible: false
    readonly property string effectsPageTitle: keyCab.isCrane ? "Sound" : keyCab.isTransformer ? "Speed"
        : keyCab.isElectric ? "Speed & Effects" : "Speed/Vol"
    property string selectedAnalogMode: "Horn"
    readonly property bool dialogPanelOpen: dialogPanel.visible
    readonly property bool editorOpen: speedLimitDialog.visible || stateValueDialog.visible || bellHornPanel.visible || dialogPanelOpen
    readonly property int currentPageIndex: root.stateInfoVisible && !root.stateInfoFromRoster
        ? (keyCab.isAccessoryEngine ? 1 : 2) : root.effectsVisible && !keyCab.isAccessoryEngine ? 1 : 0
    onCurrentPageIndexChanged: {
        cancelTransientPanels()
        pageTabs.currentIndex = currentPageIndex
    }
    readonly property string interactionTarget: targetKey + ":" + controlCab.scope + ":" + controlCab.tmccId
    onInteractionTargetChanged: cancelTransientPanels()

    function cancelHeldControls() {
        function cancelChildren(item) {
            for (const child of item.children || []) {
                if (typeof child.cancelInteraction === "function")
                    child.cancelInteraction()
                cancelChildren(child)
            }
        }
        cancelChildren(root)
        relativeSteps.cancel()
        if (cab) cab.cancelRelativeThrottle()
        if (controlCab && controlCab !== cab) controlCab.cancelRelativeThrottle()
    }

    function selectControlPage(index) {
        effectsVisible = index === 1 && !keyCab.isAccessoryEngine
        pageTabs.currentIndex = currentPageIndex
        actionScroll.contentItem.contentY = 0
    }

    property string requestedDirection: ""
    readonly property string reportedDirection: cab.direction
    readonly property string targetKey: cab.scope + ":" + cab.tmccId
    readonly property string displayedDirection: requestedDirection || reportedDirection

    // A button reflects the operator's request immediately. Delayed snapshots
    // with the old direction must not undo it; fresh direction feedback wins.
    onVisibleChanged: if (!visible) cancelHeldControls()
    onReportedDirectionChanged: requestedDirection = ""
    onTargetKeyChanged: {
        requestedDirection = ""
        if (keyCab.isAccessoryEngine)
            effectsVisible = false
        selectedAnalogMode = "Horn"
        Qt.callLater(root.syncAnalogMode)
        if (actionScroll && actionScroll.contentItem) {
            actionScroll.contentItem.cancelFlick()
            actionScroll.contentItem.contentY = actionScroll.contentItem.originY
        }
        if (speedLimitDialog)
            speedLimitDialog.close()
        if (stateValueDialog)
            stateValueDialog.close()
        if (bellHornPanel)
            bellHornPanel.close()
        if (dialogPanel)
            dialogPanel.close()
    }

    RelativeStepInput {
        id: relativeSteps
        control: root
        targetIdentity: cab ? cab.scope + ":" + cab.tmccId : ""
        onStarted: cab.beginRelativeThrottle(relativeSteps)
        onMoved: moved => cab.moveRelativeThrottle(relativeSteps, moved)
        onFinished: cab.endRelativeThrottle(relativeSteps)
    }

    component SpeedStepButton: RelativeStepButton {
        beveled: root.deckLayout
        id: step
        relativeInput: cab.isCab1 ? relativeSteps : null

        Layout.fillWidth: true
        Layout.minimumHeight: root.sliderButtonHeight
        Layout.maximumHeight: root.sliderButtonHeight
        Layout.preferredHeight: root.sliderButtonHeight
        text: delta > 0 ? "+" : "−"
        font.pixelSize: root.compact ? 32 : 38
        enabled: !root.drivingStandaloneCar && (cab.isCab1 ||
                 ((delta > 0 ? cab.speed < cab.speedMax : cab.speed > 0) && !cab.isCrane && !cab.rampActive))
        repeatWhileHeld: !cab.isCab1
        onClicked: {
            if (!cab.isCab1) cab.stepSpeed(delta)
        }
    }

    function analogModeLabel(mode) {
        return mode === "Horn" && cab.isSteam ? "Whistle" : mode
    }

    function syncAnalogMode() {
        const modes = cab.analogModes
        const preferred = modes.indexOf(selectedAnalogMode)
        const horn = modes.indexOf("Horn")
        analogMode.currentIndex = preferred >= 0 ? preferred : horn >= 0 ? horn : modes.length ? 0 : -1
    }

    function editSpeedLimit() {
        if (cab.supportsSpeedLimit)
            speedLimitDialog.openFor(cab.speedLimit, cab.commandSpeedMax, cab.scope + " " + cab.tmccId,
                                     cab.speedLimitMax)
    }

    function editState(label) {
        if (label === "Speed Lim") {
            editSpeedLimit()
            return
        }
        stateValueDialog.openFor(label, cab.isLegacy && !cab.isAccessoryEngine, cab.stateEditValues[label], cab.scope + " " + cab.tmccId,
                                 label === "Mom" ? cab.mediumMomentum() : 3)
    }

    function requestDirection(direction) {
        cab.setDirection(direction)
        requestedDirection = reportedDirection.indexOf(direction) >= 0 ? "" : direction
    }

    Connections {
        target: root.cab
        function onStateChanged() {
            if (root.requestedDirection && root.reportedDirection.indexOf(root.requestedDirection) >= 0)
                root.requestedDirection = ""
        }
    }
    readonly property bool passengerCar: keyCab.isStandalonePassenger
    readonly property bool freightCar: keyCab.isStandaloneFreight
    readonly property bool standaloneCar: passengerCar || freightCar
    readonly property bool speedPresetsEnabled: keyCab.hasThrottle && !standaloneCar && !keyCab.isCrane && !keyCab.isCab1
    readonly property string analogControlMode: cab.analogModes.length === 1 ? cab.analogModes[0] : analogMode.currentText
    property real operatingEdgeInset: cabLayout.defaultSideMargin
    readonly property bool compact: height < 850
    property bool headerCompact: compact
    readonly property real headerHeight: cabHeader.height
    readonly property int directionFontSize: compact ? 17 : 22
    readonly property int gap: compact ? 6 : 8
    readonly property int preferredTileHeight: deckLayout ? 84 : metrics.cabActionTileHeight(compact)
    readonly property int tileHeight: {
        const heightForSixRows = operatingColumns.height - artwork.y - artwork.height - 6 * gap
        return Math.max(compact ? 52 : 96, Math.min(preferredTileHeight, Math.floor(heightForSixRows / 6)))
    }
    readonly property int sliderButtonHeight: compact ? 52 : 60

    function actionController(action) {
        return action.target === "car" ? controlCab : action.target === "train" ? cab : keyCab
    }

    function handleModelHold(action) {
        if (action.holdKind === "panel") {
            if (action.holdTarget === "bell_horn")
                bellHornPanel.openOptions()
            else if (["crew", "tower", "lights", "conductor", "station", "steward"].includes(action.holdTarget))
                dialogPanel.openFor(action.holdTarget)
            else
                commandPanel.openFor(action.holdTarget)
        } else if (action.holdKind === "analog") {
            const index = analogMode.find(action.holdTarget)
            if (index >= 0) {
                selectedAnalogMode = action.holdTarget
                analogMode.currentIndex = index
            }
        } else {
            actionController(action).triggerHoldAction(action.key)
        }
    }

    function pairedActionRows(actions) {
        const aliases = {
            bell: "signals", horn: "signals",
            brake: "brake_boost", boost: "brake_boost",
            rear_coupler: "couplers", front_coupler: "couplers",
            engineer_chatter: "crew_tower", tower_chatter: "crew_tower",
            conductor: "passenger_announcements", station: "passenger_announcements",
            startup: "power", shutdown: "power",
            acela_startup: "acela_power", acela_shutdown: "acela_power",
            freight_load: "freight_loading", freight_unload: "freight_loading",
            transformer_front_coupler: "transformer_couplers", transformer_rear_coupler: "transformer_couplers"
        }
        const rows = []
        for (const action of actions) {
            const paired = action.key.match(/^(.*)_(up|down|on|off)$/)
            const key = aliases[action.key] || (paired ? "pair:" + paired[1] : "single:" + action.key)
            let row = rows.find(function(item) { return item.key === key })
            if (!row) {
                row = {key: key, actions: []}
                rows.push(row)
            }
            row.actions.push(action)
        }
        return rows.map(function(row) { return row.actions })
    }

    function isDriveUtility(key) {
        return ["startup", "shutdown", "acela_startup", "acela_shutdown", "transformer_on", "transformer_off", "volume_down", "volume_up", "smoke_down", "smoke_up"].indexOf(key) >= 0
    }

    function isEngineSpecificControl(key) {
        return (keyCab.isDiesel && (key === "rpm_up" || key === "rpm_down"))
            || (keyCab.isSteam && (key === "let_off" || key === "water_injector"))
            || ["transformer_rear_coupler", "transformer_front_coupler", "freight_tower"].includes(key)
            || (keyCab.isElectric && ["pantograph_front_up", "pantograph_front_down",
                "pantograph_rear_up", "pantograph_rear_down", "electric_smoke_up", "electric_smoke_down"].includes(key))
    }

    function auxActions() {
        if (root.passengerCar)
            return root.passengerAuxActions()
        const actions = keyCab.secondaryActionModel
        if (keyCab.isAcela)
            return ["sequence", "acela_aux2", "acela_aux3"].map(key => actions.find(action => action.key === key))
        return actions
    }

    function passengerAuxActions() {
        const actions = keyCab.secondaryActionModel
        return ["car_aux1", "car_aux2", "car_aux3"].map((key, index) => {
            const action = actions.find(item => item.key === key)
            return action ? Object.assign({}, action, {label: "Aux " + (index + 1)}) : undefined
        }).filter(action => action !== undefined)
    }

    function carActionRows() {
        const actions = keyCab.primaryActionModel.concat(keyCab.actionModel)
        const byKey = {}
        for (const action of actions)
            byKey[action.key] = action
        const labels = {
            option_one_on: "Rail Clatter On", option_one_off: "Rail Clatter Off",
            option_two_on: "Grind On", option_two_off: "Grind Off"
        }
        const rows = root.freightCar ? [
            ["startup", "shutdown", "freight_load"],
            ["option_one_on", "option_one_off", "freight_unload"],
            ["option_two_on", "option_two_off", "flat_wheel"],
            ["freight_lights_on", "freight_lights_off", "bell"],
            ["front_coupler", "rear_coupler", "freight_special"]
        ] : [
            ["startup", "shutdown", "next_stop"],
            ["option_one_on", "option_one_off", "conductor"],
            ["option_two_on", "option_two_off", "steward"],
            ["car_lights_on", "car_lights_off", "station"],
            ["front_coupler", "rear_coupler"]
        ]
        return rows.map(row => row.map(key => {
            const action = byKey[key]
            if (action && labels[key])
                return Object.assign({}, action, {label: labels[key]})
            return action
        }))
    }

    function driveActionRows() {
        if (root.standaloneCar)
            return root.carActionRows()

        if (keyCab.isCrane || keyCab.isAcela || keyCab.isTransformer) {
            const byKey = {}
            for (const action of keyCab.primaryActionModel.concat(keyCab.actionModel))
                byKey[action.key] = action
            if (keyCab.isTransformer) {
                return [
                    [byKey.transformer_on, byKey.transformer_off, byKey.boost],
                    [byKey.transformer_bell, byKey.transformer_horn, byKey.brake],
                    [undefined, undefined, undefined],
                    [undefined, undefined, undefined],
                    [byKey.transformer_rear_coupler, byKey.transformer_front_coupler, undefined]
                ]
            }
            if (keyCab.isAcela) {
                return [
                    [byKey.acela_startup, byKey.acela_shutdown, byKey.rpm_up],
                    [byKey.bell, byKey.horn, byKey.rpm_down],
                    [byKey.engineer_chatter, byKey.tower_chatter, undefined],
                    [byKey.pantograph_both_down, byKey.pantograph_both_up, byKey.boost],
                    [byKey.volume_down, byKey.volume_up, byKey.brake]
                ]
            }
            return [
                [byKey.startup, byKey.shutdown, byKey.crane_radio],
                [byKey.crane_boom, byKey.crane_main_hook, byKey.crane_aux_hook],
                [byKey.bell, byKey.horn, byKey.crane_outriggers],
                [byKey.crane_rear_lamp, byKey.crane_front_lamp, byKey.boost],
                [byKey.rear_coupler, byKey.front_coupler, byKey.brake]
            ]
        }

        const actions = keyCab.primaryActionModel.concat(keyCab.quickActionModel,
            keyCab.moreActionModel.filter(action => root.isDriveUtility(action.key) || root.isEngineSpecificControl(action.key)))
        const byKey = {}
        const placed = {}
        for (const action of actions)
            byKey[action.key] = action
        if (keyCab.isElectric && !keyCab.isLegacy) {
            for (const action of keyCab.speedSoundActionModel)
                byKey[action.key] = action
        }
        const topControl = keyCab.isSteam ? byKey.let_off : keyCab.isDiesel ? byKey.rpm_up : byKey.volume_up
        const secondControl = keyCab.isSteam ? byKey.water_injector : keyCab.isDiesel ? byKey.rpm_down : byKey.volume_down
        const startup = byKey.startup || byKey.acela_startup || byKey.transformer_on
        const shutdown = byKey.shutdown || byKey.acela_shutdown || byKey.transformer_off
        const rows = keyCab.isElectric ? [
            [startup, shutdown, byKey.horn],
            [keyCab.isLegacy ? byKey.pantograph_front_up : byKey.volume_up,
             keyCab.isLegacy ? byKey.pantograph_rear_up : byKey.electric_rpm_up, byKey.bell]
        ] : [
            [startup, shutdown, topControl],
            [byKey.bell, byKey.horn, secondControl]
        ]
        rows.push(
            [byKey.engineer_chatter, byKey.tower_chatter || byKey.freight_tower],
            keyCab.isElectric
                ? [keyCab.isLegacy ? byKey.pantograph_front_down : byKey.volume_down,
                   keyCab.isLegacy ? byKey.pantograph_rear_down : byKey.electric_rpm_down, byKey.boost]
                : [byKey.smoke_down, byKey.smoke_up, byKey.boost],
            [byKey.rear_coupler || byKey.transformer_rear_coupler,
             byKey.front_coupler || byKey.transformer_front_coupler, byKey.brake]
        )
        for (const row of rows) {
            for (const action of row) {
                if (action)
                    placed[action.key] = true
            }
        }
        // Other equipment keeps its applicable controls after the standard rows.
        return rows.concat(root.pairedActionRows(actions.filter(function(action) { return !placed[action.key] && action.key !== "volume_up" && action.key !== "volume_down"
            && !["electric_smoke_down", "electric_smoke_up"].includes(action.key) })))
    }

    function speedActionRows() {
        const presets = ["Restricted", "Slow", "Medium", "Limited", "Normal", "Highball"].map((label, index) => ({
            key: label.toUpperCase(),
            label: label,
            speedPreset: true,
            hold: !keyCab.isTransformer,
            speedChevrons: index + 1
        }))
        const byKey = {}
        for (const action of keyCab.speedSoundActionModel.concat(keyCab.moreActionModel))
            byKey[action.key] = action
        const carControlKeys = root.freightCar
            ? [].concat(...root.carActionRows()).filter(action => action).map(action => action.key)
            : []
        const otherActions = root.passengerCar ? [] : keyCab.moreActionModel.filter(action =>
            !carControlKeys.includes(action.key) &&
            !root.isDriveUtility(action.key)
                && !root.isEngineSpecificControl(action.key)
                && !action.key.startsWith("momentum_")
                && action.key !== "labor_up" && action.key !== "labor_down")
        const stopAndRoll = [
            {key: "STOP_HOLD", label: "Normal", speedPreset: true, hold: !keyCab.isTransformer},
            {
                key: "ROLL",
                label: "Roll",
                speedPreset: true
            },
            {key: "EMERGENCY_STOP", label: "Emergency", speedPreset: true}
        ]
        if (keyCab.isTransformer && !root.linkedCarSelected)
            return [presets.slice(0, 3), presets.slice(3), stopAndRoll, [undefined, byKey.set_address, undefined]]

        const canLoadWater = !keyCab.isCab1 && !keyCab.isCrane && keyCab.isLegacy && keyCab.isSteam
        const canRefuel = !keyCab.isCab1 && !keyCab.isCrane && keyCab.isLegacy && (keyCab.isDiesel || keyCab.isSteam)
        const gaugesAndSet = [
            keyCab.isElectric ? byKey.electric_smoke_down
                : {key: "fuel", label: keyCab.isSteam ? "Coal" : "Fuel", gauge: "FUEL", hold: canRefuel, disabled: !canRefuel},
            root.linkedCarSelected ? undefined : byKey.set_address,
            keyCab.isElectric ? byKey.electric_smoke_up
                : {key: "water", label: "Water", gauge: "WATER", hold: canLoadWater, disabled: !canLoadWater}
        ]
        if (keyCab.isCrane && !root.linkedCarSelected) {
            return [
                presets.slice(0, 3), presets.slice(3), stopAndRoll, gaugesAndSet,
                [byKey.volume_up, undefined, byKey.crane_sound_on],
                [byKey.volume_down, undefined, byKey.crane_sound_off]
            ]
        }
        const volumeTarget = root.linkedCarSelected ? root.controlCab : keyCab
        const volumeKeys = {}
        for (const action of root.linkedCarSelected ? volumeTarget.volumeActionModel
             : volumeTarget.speedSoundActionModel.concat(volumeTarget.moreActionModel))
            volumeKeys[action.key] = root.linkedCarSelected ? Object.assign({}, action, {target: "car"}) : action
        const volumeUpThird = volumeTarget.isStandalonePassenger && volumeKeys.sound_on
            ? Object.assign({}, volumeKeys.sound_on, {label: "Unmute"})
            : volumeKeys.labor_up || volumeKeys.electric_effort_up
        const volumeDownThird = volumeTarget.isStandalonePassenger && volumeKeys.sound_off
            ? Object.assign({}, volumeKeys.sound_off, {label: "Mute"})
            : volumeKeys.labor_down || volumeKeys.electric_effort_down
        const rows = [
            presets.slice(0, 3), presets.slice(3), stopAndRoll, gaugesAndSet,
            [volumeKeys.master_volume_up, volumeKeys.blend_up, volumeUpThird],
            [volumeKeys.master_volume_down, volumeKeys.blend_down, volumeDownThird]
        ]
        // Keep the six established rows fixed when the car supplies volume controls.
        return root.linkedCarSelected || keyCab.isAcela ? rows : rows.concat(root.pairedActionRows(otherActions))
    }

    component PairedActions: ColumnLayout {
        id: pairedActions
        property var actions: []
        property var rows: root.pairedActionRows(actions)
        property int fittedRowHeight: 0
        Layout.fillWidth: true
        spacing: root.gap
        Repeater {
            model: rows
            RowLayout {
                id: pairedRow
                required property var modelData
                readonly property int cellHeight: pairedActions.fittedRowHeight > 0
                    ? pairedActions.fittedRowHeight : root.compact && modelData.some(action =>
                    action && (action.key === "car_lights_on" || action.key === "car_lights_off"))
                    ? Math.max(68, root.tileHeight) : root.tileHeight
                Layout.fillWidth: true
                spacing: root.gap
                Repeater {
                    model: 3
                    Loader {
                        id: actionCell
                        required property int index
                        readonly property var cellAction: pairedRow.modelData[index]
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 0
                        Layout.minimumHeight: pairedRow.cellHeight
                        Layout.maximumHeight: pairedRow.cellHeight
                        Layout.preferredHeight: pairedRow.cellHeight
                        active: cellAction !== undefined && cellAction !== null
                        sourceComponent: ActionTile {
                            action: actionCell.cellAction
                            availableTileHeight: pairedRow.cellHeight
                        }
                    }
                }
            }
        }
    }

    component ActionTile: FunctionButton {
        id: actionTile
        decoratorScale: root.piLayout ? 7 / 6 : 1
        beveled: true
        required property var action
        readonly property var commandCab: root.actionController(action)
        readonly property bool carTarget: action.target === "car"
        property int availableTileHeight: root.tileHeight
        readonly property bool emergencyStop: action.key === "EMERGENCY_STOP"
        readonly property bool auxiliary: action.group === "secondary"
        readonly property bool signedSpeaker: ["volume", "volume-down", "rpm-up", "rpm-down"].includes(trialIcon)
                                             || trialIcon.startsWith("speaker-")
        auxFace: auxiliary && /^Aux ?[123](?:$| · )/.test(action.label)
        auxFontPointReduction: root.deckLayout ? 4 : 0
        auxFontPointIncrease: root.deckLayout ? 5 : 0
        auxLabelRightInset: root.deckLayout ? 14 : 0
        auxLabelSizingWidth: auxFace && root.deckLayout
            ? Math.max(1, Math.floor((auxGrid.width - 2 * auxGrid.columnSpacing) / 3)
                - leftPadding - rightPadding - 2 * auxLabelRightInset) : 0
        largeLabel: action.key === "set_address"
        subtitle: auxFace ? (action.label.split(" · ")[1] || "") : ""
        trialIcon: ({
            volume_up: "volume", volume_down: "volume-down", bell: "bell", engineer_chatter: "crew",
            master_volume_up: "speaker-master-up", master_volume_down: "speaker-master-down",
            blend_up: "speaker-blend-up", blend_down: "speaker-blend-down",
            labor_up: "speaker-effort-up", labor_down: "speaker-effort-down",
            electric_effort_up: "speaker-effort-up", electric_effort_down: "speaker-effort-down",
            boost: "boost", brake: "brake",
            startup: "power-on", shutdown: "power-off",
            acela_startup: "power-on", acela_shutdown: "power-off",
            transformer_on: "power-on", transformer_off: "power-off",
            transformer_bell: "bell", transformer_horn: "horn",
            transformer_rear_coupler: "coupler-rear", transformer_front_coupler: "coupler-front",
            rpm_up: "rpm-up", rpm_down: "rpm-down",
            electric_rpm_up: "rpm-up", electric_rpm_down: "rpm-down",
            horn: action.label === "Whistle" ? "whistle" : "horn",
            let_off: "let-off", water_injector: "water-inject",
            pantograph_front_up: "panto-up-f", pantograph_front_down: "panto-down-f",
            pantograph_rear_up: "panto-up-r", pantograph_rear_down: "panto-down-r",
            pantograph_both_up: "panto-up-a", pantograph_both_down: "panto-down-a",
            tower_chatter: "tower", ROLL: "roll",
            crane_front_lamp: "crane-front-lamp", crane_rear_lamp: "crane-rear-lamp",
            crane_boom: "crane-boom", crane_outriggers: "crane-outriggers",
            crane_main_hook: "crane-main-hook", crane_aux_hook: "crane-aux-hook",
            crane_radio: "crew", crane_sound_on: "car-sound-on", crane_sound_off: "car-sound-off",
            smoke_down: keyCab.isSteam ? "smoke-steam-down" : "smoke-diesel-down",
            smoke_up: keyCab.isSteam ? "smoke-steam-up" : "smoke-diesel-up",
            rear_coupler: "coupler-rear", front_coupler: "coupler-front",
            option_one_on: "car-clack", option_one_off: "car-clack-off",
            option_two_on: "car-grind", option_two_off: "car-grind-off",
            flat_wheel: "car-flat-wheel",
            sound_on: "car-sound-on",
            sound_off: "car-sound-off",
            conductor: "car-conductor",
            station: "car-station",
            steward: "car-steward",
            next_stop: "car-next-stop",
            car_lights_on: "car-car-lights-on",
            car_lights_off: "car-car-lights-off",
            freight_load: "car-freight-load",
            freight_unload: "car-freight-unload",
            freight_lights_on: "car-freight-lights-on",
            freight_lights_off: "car-freight-lights-off",
            freight_special: "car-freight-special"
        })[action.key] || ""
        objectName: auxiliary ? "auxControl_" + action.key : "actionControl_" + action.key
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0
        Layout.preferredHeight: root.tileHeight
        stacked: true
        wrapLabel: !fitLabelWidth
        fitLabelHeight: root.deckLayout && largeLabel
        fitSpeedChevrons: root.deckLayout
        fitLabelWidth: action.key.endsWith("_coupler")
                       || ["water_injector", "option_one_on", "option_one_off"].includes(action.key)
        labelSideInset: fitLabelWidth ? metrics.cabActionLabelInset : 0
        padding: root.compact ? 4 : 6
        topPadding: root.deckLayout && (hasFaceArtwork || largeLabel) ? 4 : Math.min(8, height / 10) + 2
        wideArtwork: action.key === "car_lights_on" || action.key === "car_lights_off"
        captionBandHeight: metrics.cabActionBevelHeight(height, root.compact)
        captionVerticalInset: root.deckLayout ? 1 : 5
        iconSize: Math.max(12, root.deckLayout ? availableHeight
            : Math.min(metrics.cabActionIconSize(availableTileHeight, root.compact), availableHeight - 2))
        compact: auxiliary
        text: showGauge ? action.label + " " + (gaugeLevel >= 0 ? gaugeLevel + "%" : "—")
              : largeLabel ? "Set Address"
              : auxiliary ? action.label.replace(" · ", "\n") : action.label
        labelChevron: text === "< Smoke" ? -1 : text === "Smoke >" ? 1 : 0
        displayLabel: auxFace ? action.label.slice(0, 3) + " " + action.label.trim().match(/^Aux ?([123])/)[1]
                      : largeLabel ? "Set\nAddress"
                      : signedSpeaker ? text.replace(/ [＋+−-]$/, "")
                      : showGauge ? (gaugeLevel >= 0 ? gaugeLevel + "%" : "—") : labelChevron ? "Smoke" : text
        gaugeLabel: action.gauge ? action.label : ""
        gaugeLevel: action.disabled ? -1
                    : action.gauge === "FUEL" ? keyCab.fuelLevel : action.gauge === "WATER" ? keyCab.waterLevel : -1
        holdHint: auxiliary && action.holdTarget === "lights" ? "Lighting panel" :
                  auxiliary && action.key === "sequence" ? "Repeat sequence" : ""
        iconSource: {
            commandCab.assetRevision
            return action.iconName ? commandCab.assetSource(action.iconName) : action.iconSource || ""
        }
        speedChevrons: action.speedChevrons || 0
        additionalHoldAction: (deferForHold && (showGauge || speedChevrons > 0
                               || ["STOP_HOLD", "horn", "startup", "shutdown", "acela_startup", "acela_shutdown"].includes(action.key)))
        stopSign: emergencyStop || action.key === "STOP_HOLD"
        faceAccent: emergencyStop ? "#9d2020" : "transparent"
        Accessible.name: (stopSign ? text + " Stop" : text)
            + (root.linkedCarSelected ? (commandCab === root.controlCab ? ", Car " + root.controlCab.tmccId : ", Train " + cab.tmccId) : "")
        enabled: !action.disabled && (!action.speedPreset || root.speedPresetsEnabled)
        textColor: emergencyStop ? "#ff9499" : "#f5f7fa"
        pressedColor: emergencyStop ? "#ab1c29" : "#5c9fc6"
        font.pixelSize: root.deckLayout && !action.speedPreset && !largeLabel ? 18 : metrics.cabActionLabelSize(root.compact)
        font.bold: auxFace || largeLabel
        deferForHold: action.hold || false
        holdThreshold: action.holdThreshold || 1000
        repeatWhileHeld: action.repeat || false
        repeatInterval: action.repeatInterval > 0 ? action.repeatInterval : 250
        onClicked: {
            if (action.speedPreset)
                commandCab.setSpeedPreset(action.key, false)
            else if (showGauge)
                commandCab.playDialog("ENGINEER_" + action.gauge + "_LEVEL")
            else if (carTarget)
                commandCab.triggerVolumeAction(action.key)
            else
                commandCab.triggerAction(action.key)
        }
        onHeld: {
            if (action.speedPreset)
                commandCab.setSpeedPreset(action.key, true)
            else if (showGauge)
                commandCab.playDialog("ENGINEER_" + action.gauge + "_REFILLED")
            else
                root.handleModelHold(action)
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: 2
            visible: actionTile.carTarget
            color: "transparent"
            border.width: 1
            border.color: "#b3a0e0"
            radius: 8
        }
        Label {
            objectName: "carTarget_" + actionTile.action.key
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.margins: 7
            visible: actionTile.carTarget
            text: "Car " + root.controlCab.tmccId
            color: "#ded1ff"
            font.pixelSize: root.compact ? 10 : 12
            font.bold: true
            Accessible.ignored: true
        }
    }

    FontLoader {
        id: speedFont
        source: "../../../pytrain/gui/fonts/digital-dream/DIGITALDREAM.ttf"
    }

    color: root.stateInfoVisible && root.stateInfoFromRoster ? "transparent" : "#0d1f58"
    gradient: root.stateInfoVisible && root.stateInfoFromRoster ? null : cabGradient
    Gradient {
        id: cabGradient
        GradientStop { position: 0; color: "#173775" }
        GradientStop { position: 0.5; color: "#0d1f58" }
        GradientStop { position: 1; color: "#09183f" }
    }
    radius: 14

    ColumnLayout {
        id: cabLayout
        readonly property int extraOperatingWidth: 12
        anchors.fill: parent
        anchors.margins: root.compact ? 8 : 12
        readonly property real defaultSideMargin: anchors.margins - extraOperatingWidth / 2
        readonly property real edgeExpansion: defaultSideMargin - root.operatingEdgeInset
        anchors.leftMargin: root.operatingEdgeInset
        anchors.rightMargin: root.operatingEdgeInset
        anchors.topMargin: root.headerCompact ? 8 : 12
        anchors.bottomMargin: metrics.cabStateTilesBottomInset
        spacing: root.gap

        RowLayout {
            id: cabHeader
            visible: !(root.deckLayout && root.stateInfoVisible && root.stateInfoFromRoster)
                && (!root.stateInfoVisible || !stateInfo.addingRecord)
            Layout.fillWidth: true
            Layout.minimumHeight: Layout.preferredHeight
            Layout.preferredHeight: Math.max(titleControls.implicitHeight, root.headerCompact ? 76 : 96)
            Layout.maximumHeight: Layout.preferredHeight
            spacing: 8
            FunctionButton {
                Layout.preferredWidth: root.headerCompact ? 106 : 132
                Layout.preferredHeight: root.headerCompact ? 72 : 88
                objectName: "cabResetButton"
                decoratorScale: root.piLayout ? 7 / 6 : 1
                text: "Reset"
                repeatWhileHeld: true
                repeatInterval: 100
                showRepeatDecorator: true
                beveled: true
                enabled: !bellHornPanel.visible && (!root.stateInfoVisible || !root.stateInfoFromRoster)
                font.pixelSize: root.headerCompact ? 20 : 24
                font.bold: true
                onClicked: keyCab.triggerAction(repeatTriggered ? "reset_only" : "reset")
            }
            CabMenuTitle {
                id: titleControls
                objectName: "cabOperatingTitle"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                compact: root.headerCompact
                menuEnabled: !root.stateInfoVisible || !root.stateInfoFromRoster
                title: root.stateInfoVisible && root.stateInfoFromRoster
                       ? (root.stateInfoIdentity.startsWith("ENGINE") ? "Engine record" : "Train record")
                       : (keyCab.roadName || "PyTrain") + (root.titleRoadNumber ? "  #" + root.titleRoadNumber : "")
                identity: root.linkedCarSelected && keyCab === root.controlCab && !root.stateInfoFromRoster
                    ? "CAR " + controlCab.tmccId + " in TRAIN " + cab.tmccId
                    : keyCab.scope === "ENGINE" && root.selection && root.selection.currentTrainId > 0
                    && (!root.stateInfoVisible || !root.stateInfoFromRoster)
                    ? (keyCab.targetKind === "CAR" ? "CAR " : "Engine ") + keyCab.tmccId
                      + " in TRAIN " + root.selection.currentTrainId
                    : root.stateInfoVisible ? root.stateInfoIdentity
                    : (keyCab.targetKind === "CAR" ? "CAR" : keyCab.scope) + " " + keyCab.tmccId
                identityObjectName: "engineIdentity"
                onActivated: root.cabMenuRequested()
            }
            AllStopButton {
                compact: root.headerCompact
                onClicked: keyCab.halt()
            }
        }

        Item {
            id: drivingArea
            objectName: "drivingArea"
            Layout.leftMargin: cabLayout.edgeExpansion > 0 ? 2 : 0
            enabled: !bellHornPanel.visible && !root.dialogPanelOpen
            visible: !root.stateInfoVisible
            Layout.topMargin: root.deckLayout ? 6 : 16
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0

            Item {
                id: operatingColumns
                objectName: "operatingColumns"
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: drivingArea.width - root.gap - drivingSliders.width
                    - (root.deckLayout ? targetSidebar.width + root.gap : 0)

                Rectangle {
                    anchors.fill: parent
                    anchors.topMargin: pageTabs.height - 1
                    anchors.leftMargin: -2
                    anchors.rightMargin: -2
                    radius: 8
                    color: "#16376b"
                    border.color: "#5275a4"
                }

                TabBar {
                    id: pageTabs
                    parent: root.stateInfoVisible && !root.stateInfoFromRoster ? infoTabSlot : operatingColumns
                    objectName: "cabPageTabs"
                    implicitWidth: 0
                    anchors.left: parent.left
                    width: operatingColumns.width
                    anchors.top: parent.top
                    height: root.deckLayout ? 42 : 56
                    // The tab style can position keys above the TabBar layout box.
                    readonly property real visibleTabTop: count > 0 && itemAt(0)
                        ? contentItem.y + itemAt(0).y : 0
                    currentIndex: root.currentPageIndex
                    spacing: 3
                    padding: 0
                    background: Item {}
                    Repeater {
                        model: keyCab.isAccessoryEngine ? ["Controls", "Info"]
                            : ["Controls", root.effectsPageTitle, "Info"]
                        CabPageTab {
                            required property int index
                            required property string modelData
                            objectName: modelData === "Info" ? "cabInfoTab" : index === 0 ? "driveTab" : "speedTab"
                            width: (pageTabs.availableWidth - pageTabs.spacing * (pageTabs.count - 1)) / pageTabs.count
                            height: pageTabs.height
                            y: 0
                            text: modelData
                            onClicked: {
                                pageTabs.currentIndex = root.currentPageIndex
                                if (modelData === "Info") {
                                    if (!root.stateInfoVisible)
                                        root.stateInfoTabRequested()
                                } else {
                                    root.controlPageRequested(index)
                                }
                            }
                        }
                    }
                }

                Rectangle {
                    id: artwork
                    objectName: "locomotiveArtwork"
                    parent: root.stateInfoVisible && !root.stateInfoFromRoster ? infoTabSlot : operatingColumns
                    anchors.left: parent.left
                    width: operatingColumns.width
                    anchors.top: pageTabs.bottom
                    anchors.topMargin: -8
                    height: root.deckLayout ? 76 : root.compact ? 64 : 120
                    radius: 8
                    color: "#e8ebef"
                    clip: true
                    Image {
                        anchors.fill: parent
                        anchors.margins: 2
                        source: keyCab.artworkSource
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        cache: false
                    }
                    ControlTapHandler {
                        id: artworkTap
                        enabled: !!root.infoController && keyCab.tmccId > 0
                        holdEnabled: true
                        onTappedTwice: root.stateInfoRequested()
                        onHeldGesture: root.stateInfoRequested()
                    }
                    DragHandler {
                        id: artworkDrag
                        target: null
                        xAxis.enabled: true
                        yAxis.enabled: false
                        onActiveChanged: if (active) artworkTap.cancelPendingTap()
                        enabled: keyCab.scope === "ENGINE" && root.selection && root.selection.count > 0
                        onGrabChanged: function(transition, point) {
                            if (transition !== PointerDevice.UngrabExclusive)
                                return
                            const distance = point.scenePosition.x - point.scenePressPosition.x
                            const vertical = point.scenePosition.y - point.scenePressPosition.y
                            if (Math.abs(distance) >= 48 && Math.abs(distance) > Math.abs(vertical))
                                root.selection.selectRelative(distance < 0 ? 1 : -1)
                        }
                    }
                    WheelHandler {
                        id: artworkWheel
                        enabled: artworkDrag.enabled
                        target: null
                        orientation: Qt.Horizontal
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        blocking: false
                        property real distance: 0
                        property bool stepped: false

                        function resetSwipe() {
                            distance = 0
                            stepped = false
                        }

                        onWheel: function(event) {
                            if (event.phase === Qt.ScrollBegin || event.phase === Qt.ScrollEnd) {
                                swipeIdle.stop()
                                resetSwipe()
                            }
                            if (event.phase === Qt.ScrollMomentum || event.phase === Qt.ScrollEnd)
                                return

                            const pixels = event.pixelDelta
                            const angles = event.angleDelta
                            const hasPixels = pixels.x !== 0 || pixels.y !== 0
                            const dx = hasPixels ? pixels.x : angles.x / 3
                            const dy = hasPixels ? pixels.y : angles.y / 3
                            if (Math.abs(dx) <= Math.abs(dy))
                                return

                            if (event.phase === Qt.NoScrollPhase)
                                swipeIdle.restart()
                            if (stepped)
                                return
                            distance += dx
                            if (Math.abs(distance) >= 56) {
                                stepped = true
                                if (!swipeCooldown.running) {
                                    swipeCooldown.start()
                                    root.selection.selectRelative(distance < 0 ? 1 : -1)
                                }
                            }
                        }
                    }

                    Timer {
                        id: swipeIdle
                        interval: 350
                        onTriggered: artworkWheel.resetSwipe()
                    }

                    Timer {
                        // A physical swipe can arrive as several separate scroll sequences.
                        id: swipeCooldown
                        interval: 450
                    }
                }

                AccessoryCabKeys {
                    decoratorScale: root.piLayout ? 7 / 6 : 1
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: artwork.bottom
                    anchors.topMargin: root.gap
                    anchors.bottom: parent.bottom
                    visible: !root.stateInfoVisible && keyCab.isAccessoryEngine
                    tmccId: keyCab.tmccId
                    compact: root.compact
                    onCommandRequested: (command, value) => keyCab.accessoryEngineCommand(command, value)
                }

                ScrollView {
                    id: actionScroll
                    objectName: "cabActionScroll"
                    visible: !root.stateInfoVisible && !keyCab.isAccessoryEngine && !root.effectsVisible
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: artwork.bottom
                    anchors.topMargin: artwork.visible ? root.gap : 0
                    anchors.bottom: auxGrid.top
                    anchors.bottomMargin: root.gap
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical.policy: ScrollBar.AsNeeded

                    PairedActions {
                        width: actionScroll.availableWidth
                        rows: root.driveActionRows()
                    }
                }

                PairedActions {
                    id: speedActions
                    objectName: "cabSpeedActions"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: artwork.bottom
                    anchors.topMargin: root.gap
                    anchors.bottom: parent.bottom
                    visible: !root.stateInfoVisible && !keyCab.isAccessoryEngine && root.effectsVisible
                    rows: root.speedActionRows()
                    fittedRowHeight: Math.max(1, Math.min(root.preferredTileHeight,
                        Math.floor((height - Math.max(0, rows.length - 1) * spacing) / Math.max(1, rows.length))))
                }

                GridLayout {
                    id: auxGrid
                    objectName: "auxiliaryGrid"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    visible: !root.stateInfoVisible && !keyCab.isAccessoryEngine && !root.effectsVisible
                    height: root.stateInfoVisible ? 0 : root.tileHeight
                    y: visible
                        ? Math.min(parent.height - height, artwork.y + artwork.height + root.gap + 5 * (height + root.gap))
                        : 0
                    columns: 3
                    columnSpacing: root.gap
                    Repeater {
                        model: root.auxActions()
                        ActionTile {
                            required property var modelData
                            action: modelData
                            Layout.minimumHeight: root.tileHeight
                            Layout.maximumHeight: root.tileHeight
                        }
                    }
                }
            }

            Rectangle {
                id: drivingSliders
                objectName: "drivingSliders"
                anchors.right: parent.right
                anchors.rightMargin: root.deckLayout ? targetSidebar.width + root.gap : 0
                anchors.top: parent.top
                anchors.topMargin: root.deckLayout ? pageTabs.visibleTabTop : -16
                anchors.bottom: parent.bottom
                readonly property int extraSliderSpacing: cab.analogModes.length > 0 ? 8 : 0
                readonly property int extraSecondaryWidth: cab.analogModes.length > 0 ? 8 + cabLayout.edgeExpansion : 0
                readonly property real originalAreaWidth: cabLayout.width - 2 * cabLayout.edgeExpansion
                width: root.deckLayout ? Math.max(160, (drivingArea.width - targetSidebar.width - 2 * root.gap) * 0.42)
                    : cab.isAccessoryEngine ? Math.max(108, Math.min(164, drivingArea.width * 0.22))
                    : (originalAreaWidth - root.gap - cabLayout.extraOperatingWidth) * 2 / 5 + extraSliderSpacing + extraSecondaryWidth
                radius: 10
                color: "#102858"
                border.color: "#496b9d"

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: root.compact ? 6 : 10
                    Item {
                        id: speedReadoutRow
                        Layout.fillWidth: true
                        Layout.minimumHeight: root.deckLayout ? 60 : root.compact ? 78 : 96
                        Layout.maximumHeight: root.deckLayout ? 60 : root.compact ? 78 : 96
                        Layout.preferredHeight: root.deckLayout ? 60 : root.compact ? 78 : 96
                        ColumnLayout {
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: parent.width
                            spacing: 0
                            Label {
                                Layout.fillWidth: true
                                text: root.linkedCarSelected ? "Train Speed" : "Current Speed"
                                color: "#9aabba"
                                horizontalAlignment: Text.AlignHCenter
                                font.pixelSize: root.compact ? 10 : 15
                            }
                            Label {
                                objectName: "currentSpeedReadout"
                                Layout.fillWidth: true
                                text: cab.isCab1
                                    ? (throttle.displayValue() > 0 ? "+" : "") + throttle.displayValue()
                                    : ("000" + Math.max(0, Math.min(199, Math.round(cab.speed)))).slice(-3)
                                font.family: speedFont.status === FontLoader.Ready ? speedFont.name : "monospace"
                                color: "#e4f6ff"
                                horizontalAlignment: Text.AlignHCenter
                                font.pixelSize: root.compact ? 36 : 46
                                font.bold: true
                            }
                        }
                    }
                    RowLayout {
                        visible: !cab.isCab1 && !cab.isTransformer
                        Layout.fillWidth: true
                        spacing: 5
                        CabButton {
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.compact ? 52 : 64
                            Layout.preferredWidth: 0
                            Layout.minimumWidth: 0
                            id: reverseButton
                            objectName: "reverseDirectionButton"
                            text: "◀ Rev" + (root.requestedDirection === "REVERSE" ? " …" : "")
                            font.pixelSize: root.directionFontSize
                            beveled: root.deckLayout
                            enabled: !root.drivingStandaloneCar
                            selected: root.displayedDirection.indexOf("REVERSE") >= 0
                            onClicked: root.requestDirection("REVERSE")
                        }
                        CabButton {
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.compact ? 52 : 64
                            Layout.preferredWidth: 0
                            Layout.minimumWidth: 0
                            id: forwardButton
                            objectName: "forwardDirectionButton"
                            text: "Fwd ▶" + (root.requestedDirection === "FORWARD" ? " …" : "")
                            font.pixelSize: root.directionFontSize
                            beveled: root.deckLayout
                            enabled: !root.drivingStandaloneCar
                            selected: root.displayedDirection.indexOf("FORWARD") >= 0
                            onClicked: root.requestDirection("FORWARD")
                        }
                    }
                    Item {
                        id: sliderColumns
                        objectName: "sliderColumns"
                        readonly property real laneWidth: (width - 6 - drivingSliders.extraSliderSpacing - drivingSliders.extraSecondaryWidth) / 3
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 0
                        ColumnLayout {
                            visible: cab.analogModes.length > 0
                            objectName: "variableControlLane"
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: sliderColumns.laneWidth + drivingSliders.extraSecondaryWidth
                            spacing: 6
                            Label {
                                objectName: "variableControlLabel"
                                visible: cab.analogModes.length === 1
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                Layout.preferredHeight: root.sliderButtonHeight
                                text: cab.analogModes.length === 1 ? root.analogModeLabel(cab.analogModes[0]) : ""
                                color: "#e9edf2"
                                font.pixelSize: root.compact ? 11 : 18
                                minimumPixelSize: 10
                                fontSizeMode: Text.HorizontalFit
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                            FeedbackComboBox {
                                id: analogMode
                                objectName: "variableControlSelector"
                                visible: cab.analogModes.length > 1
                                Layout.fillWidth: true
                                Layout.minimumHeight: root.sliderButtonHeight
                                Layout.maximumHeight: root.sliderButtonHeight
                                Layout.preferredHeight: root.sliderButtonHeight
                                model: cab.analogModes
                                Component.onCompleted: root.syncAnalogMode()
                                onModelChanged: Qt.callLater(root.syncAnalogMode)
                                onActivated: root.selectedAnalogMode = currentText
                                font.pixelSize: root.compact ? 11 : 18
                                font.bold: true
                                leftPadding: 7
                                rightPadding: 22
                                topPadding: 0
                                bottomPadding: 0
                                indicator: Text {
                                    x: analogMode.width - width - 6
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "▾"
                                    color: "#ffffff"
                                    font.pixelSize: root.compact ? 12 : 16
                                }
                                popup.width: root.compact ? 150 : 220
                                readonly property int optionGap: 5
                                popup.padding: 8
                                popup.height: count * (root.sliderButtonHeight + optionGap)
                                              - optionGap + popup.topPadding + popup.bottomPadding
                                popup.background: Rectangle { color: "#102858"; radius: 8; border.color: "#6385af" }
                                ToolTip.visible: hovered
                                delegate: ItemDelegate {
                                    ButtonHaptics {}
                                    id: modeChoice
                                    required property int index
                                    required property string modelData
                                    width: analogMode.popup.availableWidth
                                    height: root.sliderButtonHeight + bottomInset
                                    bottomInset: index < analogMode.count - 1 ? analogMode.optionGap : 0
                                    text: root.analogModeLabel(modelData)
                                    font: analogMode.font
                                    highlighted: analogMode.highlightedIndex === index
                                    contentItem: BevelCaption {
                                        text: modeChoice.text
                                        font: modeChoice.font
                                        color: "#ffffff"
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                    background: ButtonFace {
                                        selected: analogMode.currentIndex === index
                                        focused: modeChoice.highlighted && modeChoice.visualFocus
                                        depressed: modeChoice.down
                                    }
                                }
                                ToolTip.text: root.analogModeLabel(currentText) + (currentText === "Horn" ? " · 0–15" : " · 0–7")
                                contentItem: BevelCaption {
                                    text: analogMode.currentText === "Momentum" ? "Mom." : root.analogModeLabel(analogMode.displayText)
                                    color: "#e9edf2"
                                    font: analogMode.font
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                    minimumPixelSize: 10
                                    fontSizeMode: Text.HorizontalFit
                                }
                                background: ButtonFace {
                                    depressed: analogMode.down
                                    selected: analogMode.popup.visible
                                    focused: analogMode.activeFocus
                                }
                            }
                            VerticalCabControl {
                                id: analogControl
                                objectName: "variableCabControl"
                                Accessible.name: (root.linkedCarSelected ? "Train " + cab.tmccId + " " : "") + root.analogControlMode
                                enabled: !root.drivingStandaloneCar || cab.isLegacy
                                largeTouch: root.deckLayout || !root.compact
                                fullWidthThumb: root.deckLayout
                                thumbHeightScale: root.deckLayout ? 0.75 : 1
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.minimumHeight: 80
                                momentumMode: root.analogControlMode === "Momentum"
                                presetMomentum: momentumMode && !cab.isLegacy
                                maximumValue: springReturn ? 15 : presetMomentum ? 2 : 7
                                springReturn: root.analogControlMode === "Horn"
                                value: {
                                    if (!momentumMode)
                                        return springReturn ? 0 : cab.trainBrake
                                    return presetMomentum ? (cab.momentum <= 0 ? 0 : cab.momentum >= 7 ? 2 : 1)
                                                          : cab.momentum
                                }
                                onValueMoved: function(v) {
                                    if (root.analogControlMode === "Brake") cab.setTrainBrake(v)
                                    else if (root.analogControlMode === "Horn") cab.setQuillingHorn(v)
                                }
                                onValueCommitted: function(v) {
                                    if (momentumMode) cab.setMomentum(presetMomentum ? [0, 3, 7][v] : v)
                                }
                            }
                            Timer {
                                interval: cab.isCab1 || cab.isCrane ? cab.hornRepeatInterval : 500
                                repeat: true
                                running: root.analogControlMode === "Horn" && analogControl.dragging && analogControl.pendingValue > 0
                                onTriggered: cab.setQuillingHorn(analogControl.pendingValue)
                            }
                        }
                        ColumnLayout {
                            objectName: "throttleLane"
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: cab.analogModes.length > 0 ? sliderColumns.laneWidth * 2 : sliderColumns.width
                            spacing: 6
                            CabButton {
                                objectName: "toggleDirectionButton"
                                visible: cab.isCab1 || cab.isTransformer
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.compact ? 52 : 64
                                text: "◀ Dir ▶"
                                Accessible.name: "Toggle Direction"
                                font.pixelSize: root.directionFontSize + 1
                                selected: true
                                onClicked: cab.toggleDirection()
                            }
                            SpeedStepButton {
                                objectName: "speedStepUp"
                                delta: 1
                            }
                            VerticalThrottle {
                                id: throttle
                                objectName: "targetSpeedThrottle"
                                smoothValueChanges: root.deckLayout
                                thumbHeightScale: root.deckLayout ? 0.75 : 1
                                Accessible.name: root.linkedCarSelected ? "Train " + cab.tmccId + " throttle" : "Throttle"
                                enabled: !root.drivingStandaloneCar
                                muted: !enabled
                                opacity: enabled ? 1 : 0.45
                                largeTouch: root.deckLayout || !root.compact
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.minimumHeight: 80
                                scaleStep: cab.isCab1 ? 1 : cab.isLegacy || cab.isTransformer ? 20 : 5
                                minimumValue: cab.isCab1 ? -5 : 0
                                maximumValue: cab.isCab1 ? 5 : cab.isTransformer ? cab.commandSpeedMax : Math.max(1, cab.speedMax)
                                value: cab.isCab1 ? cab.relativeThrottleSpeed : root.deckLayout ? cab.controllerThrottleSpeed : cab.targetSpeed
                                currentSpeed: cab.speed
                                springReturn: cab.isCab1
                                controllerActive: cab.isCab1 && cab.relativeThrottleActive
                                onGestureStarted: cab.beginRelativeThrottle(throttle)
                                onValueMoved: function(v) { if (springReturn) cab.moveRelativeThrottle(throttle, v) }
                                onGestureFinished: cab.endRelativeThrottle(throttle)
                                onValueCommitted: function(v) { cab.setSpeed(v) }
                            }
                            SpeedStepButton {
                                objectName: "speedStepDown"
                                delta: -1
                            }
                        }
                    }
                }
            }

            DeckTargetSidebar {
                id: targetSidebar
                objectName: "deckTargetSidebar"
                anchors.right: parent.right
                anchors.top: drivingSliders.top
                anchors.bottom: parent.bottom
                anchors.bottomMargin: -(cabStateTiles.height + cabLayout.spacing + cabStateTiles.Layout.topMargin)
                width: root.deckLayout ? Math.max(96, Math.min(108, drivingArea.width * 0.175)) : 0
                visible: root.deckLayout
                selection: root.selection
                links: root.trainLinks
                onEngineRequested: tmccId => root.sidebarEngineRequested(tmccId)
                onTrainRequested: tmccId => root.sidebarTrainRequested(tmccId)
                onCarRequested: tmccId => root.sidebarCarRequested(tmccId)
            }
        }

        Item {
            id: infoTabSlot
            visible: root.stateInfoVisible && !stateInfo.addingRecord
            Layout.fillWidth: true
            Layout.leftMargin: drivingArea.Layout.leftMargin
            Layout.preferredHeight: root.stateInfoFromRoster ? (root.compact ? 80 : 112)
                : pageTabs.height - 8 + artwork.height
            Layout.minimumHeight: Layout.preferredHeight
            Layout.maximumHeight: Layout.preferredHeight
            Layout.topMargin: root.stateInfoFromRoster ? 0 : drivingArea.Layout.topMargin

            ColumnLayout {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: root.stateInfoFromRoster ? parent.width : drivingSliders.width
                spacing: 0
                Label {
                    Layout.fillWidth: true
                    text: root.linkedCarSelected ? "Train Speed" : "Current Speed"
                    color: "#9aabba"
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 15
                }
                Label {
                    objectName: "stateInfoSpeedReadout"
                    Layout.fillWidth: true
                    text: root.stateInfoFromRoster ? "—" : ("000" + Math.max(0, Math.min(199, Math.round(cab.speed)))).slice(-3)
                    font.family: speedFont.status === FontLoader.Ready ? speedFont.name : "monospace"
                    color: "#e4f6ff"
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: root.compact ? 36 : 46
                    font.bold: true
                }
            }
        }

        Item {
            visible: root.stateInfoVisible && stateInfo.addingRecord
            Layout.fillHeight: true
            Layout.preferredHeight: 0
        }

        StateInfoView {
            id: stateInfo
            deckLayout: root.deckLayout
            editorHeightBudget: addingRecord ? cabLayout.height - 2 * cabLayout.spacing : height
            visible: root.stateInfoVisible
            showCloseButton: true
            Layout.fillWidth: true
            Layout.fillHeight: !addingRecord
            Layout.alignment: Qt.AlignHCenter
            Layout.maximumWidth: addingRecord ? Math.max(0, Math.min(620, root.width - 40)) : Infinity
            Layout.preferredHeight: addingRecord ? implicitHeight : -1
            Layout.maximumHeight: addingRecord ? Math.min(implicitHeight, cabLayout.height - 2 * cabLayout.spacing) : Infinity
            Layout.minimumHeight: 0
            controller: root.infoController
            onCloseRequested: root.stateInfoClosed()
        }

        Item {
            visible: root.stateInfoVisible && stateInfo.addingRecord
            Layout.fillHeight: true
            Layout.preferredHeight: 0
        }

        Connections {
            target: stateInfo.visible && root.infoController ? root.keyCab : null
            function onStateChanged() {
                root.infoController.refresh(stateInfo.editorOpen)
            }
        }

        GridLayout {
            id: cabStateTiles
            objectName: "cabStateTiles"
            enabled: !bellHornPanel.visible && !root.dialogPanelOpen
            visible: !root.stateInfoVisible
            Layout.fillWidth: true
            Layout.rightMargin: root.deckLayout ? targetSidebar.width + root.gap : 0
            Layout.topMargin: -4
            Layout.bottomMargin: -root.stateTilesBottomExtension
            columns: 6
            columnSpacing: 4
            Repeater {
                model: cab.infoModel
                FunctionButton {
                    id: stateTile
                    required property var modelData
                    readonly property bool editable: cab.isAccessoryEngine
                        ? ((modelData.label === "Mom" && cab.supportsMomentum)
                           || (modelData.label === "Smoke" && cab.supportsSmoke))
                        : !root.drivingStandaloneCar && !cab.isCrane && !cab.isCab1 && (
                        !cab.isTransformer || modelData.label === "Speed Lim") && (
                        (modelData.label === "Speed Lim" && cab.supportsSpeedLimit) ||
                        (modelData.label === "Mom" && cab.supportsMomentum) ||
                        (modelData.label === "Brake" && cab.supportsTrainBrake) ||
                        (modelData.label === "Smoke" && cab.supportsSmoke) ||
                        (modelData.label === "Effort" && cab.supportsLabor) ||
                        (modelData.label === "RPM" && cab.supportsRpm))
                    objectName: modelData.label === "Speed Lim" ? "speedLimitStateTile" : "stateTile_" + modelData.label
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.preferredHeight: (root.compact ? 38 : 54) + root.stateTilesBottomExtension
                    activateOnRelease: true
                    enabled: editable
                    focusPolicy: editable ? Qt.StrongFocus : Qt.NoFocus
                    topPadding: 0
                    bottomPadding: 0
                    leftPadding: 0
                    rightPadding: 0
                    background: Rectangle {
                        radius: 6
                        color: stateTile.editable ? "#263c50" : "#222a33"
                        border.width: stateTile.editable ? 1 : 0
                        border.color: "#78bff0"
                    }
                    onClicked: root.editState(modelData.label)
                    Accessible.name: (root.linkedCarSelected ? "Train " + cab.tmccId + " · " : "") + (editable ? "Set " + modelData.label : modelData.label)
                    Accessible.role: editable ? Accessible.Button : Accessible.StaticText
                    HoverHandler {
                        enabled: stateTile.editable
                        cursorShape: Qt.PointingHandCursor
                    }
                    contentItem: Item {
                        Column {
                            anchors.centerIn: parent
                            spacing: 2
                            Label {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: modelData.label
                                color: "#9aabba"
                                font.pixelSize: root.compact ? 9 : 15
                            }
                            Label {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: modelData.label === "Speed Lim" && (cab.speedLimit <= 0 || cab.speedLimit === 255) ? "No limit" :
                                      modelData.value === "" ? "—" : modelData.value
                                color: stateTile.editable ? "#f1f5f9" : "#87919e"
                                font.pixelSize: root.compact ? 17 : 22
                                font.bold: true
                            }
                        }
                    }
                }
            }
        }
    }

    readonly property bool hasUnsavedControlChanges:
        speedLimitDialog.hasUnsavedChanges || stateValueDialog.hasUnsavedChanges

    function cancelTransientPanels() {
        cancelHeldControls()
        closeBellHornOptions()
        closeDialogPanel()
        if (commandPanel) commandPanel.close()
        if (speedLimitDialog) speedLimitDialog.close()
        if (stateValueDialog) stateValueDialog.close()
    }

    function closeBellHornOptions() {
        if (bellHornPanel) bellHornPanel.close()
    }

    MouseArea {
        anchors.left: parent.left
        anchors.right: parent.right
        y: cabLayout.y + cabHeader.y + cabHeader.height
        height: root.height - y
        z: 1
        visible: bellHornPanel.visible
        onClicked: root.closeBellHornOptions()
        onWheel: function(event) { event.accepted = true }
    }

    function backDialogPanel() {
        if (dialogPanel) dialogPanel.back()
    }

    function closeDialogPanel() {
        if (dialogPanel) dialogPanel.close()
    }

    CabDialogPanel {
        id: dialogPanel
        deckLayout: root.deckLayout
        z: 2
        cab: root.keyCab
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: cabLayout.anchors.leftMargin
        anchors.rightMargin: cabLayout.anchors.rightMargin
        y: cabLayout.y + drivingArea.y + artwork.y + artwork.height + root.gap
        height: Math.max(0, root.height - y)
    }

    BellHornPopup {
        popupOwner: root
        id: bellHornPanel
        objectName: "cabBellHornPopup"
        parent: Overlay.overlay
        cab: root.keyCab
        operatingButtonWidth: (operatingColumns.width - 2 * root.gap) / 3
        operatingButtonHeight: root.tileHeight
    }

    CommandPanelPopup {
        popupOwner: root
        id: commandPanel
        parent: Overlay.overlay
        cab: root.keyCab
        width: Math.min(Overlay.overlay.width - 24, 620)
        height: Math.min(Overlay.overlay.height - 24, 760)
        x: (Overlay.overlay.width - width) / 2
        y: (Overlay.overlay.height - height) / 2
    }

    StateValueDialog {
        popupOwner: root
        id: stateValueDialog
        onValueSubmitted: function(kind, value) {
            if (kind === "Mom") cab.setMomentumPreset(value)
            else if (kind === "Brake") cab.setTrainBrake(value)
            else if (kind === "Smoke") cab.setSmoke(value)
            else if (kind === "Effort") cab.setLabor(value)
            else if (kind === "RPM") cab.setRpm(value)
        }
    }

    SpeedLimitDialog {
        popupOwner: root
        id: speedLimitDialog
        onLimitSubmitted: function(value) { cab.setSpeedLimit(value) }
        onLimitCleared: cab.clearSpeedLimit()
    }
}

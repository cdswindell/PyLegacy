import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: window
    readonly property QtObject inputBridge: WorkspaceInput {
        workspace: window
        routeView: routeOpsView
        accessoryView: accessoryOperatingView
        catalog: accessoryCatalog
    }
    // Diagnostic compatibility for native tests; handheld routing uses inputBridge.
    function inspectInput(source) { return eval(source) }
    PanelMetrics { id: panelMetrics }
    readonly property bool compactHeader: viewportLayout.height < 850
    property bool inputActive: true
    property bool deckPane: false
    property var cabController
    property var managePyTrainController
    property var stateInfoController
    property var accessoryCatalogController
    property var engineCatalogController
    property var trainLinkController
    property var selectedEngineController
    property var switchOpsController
    property var routeOpsController
    property var lcsConfigController
    property bool showCatalogAtStartup: false
    signal windowSizeRequested(int displayWidth, int displayHeight)
    color: engineScope ? "#09183f" : "#0f1115"
    readonly property string activePanelTitle: {
        if (manageVisible)
            return "Manage PyTrain"
        if (accessoryLcsConfig.visible)
            return "LCS Device Manager"
        if (stateInfoVisible) {
            const model = stateInfoController.model
            if (model.addingAccessory)
                return "Add Accessory"
            if (model.creating)
                return "Add Engine"
            return (model.scopeTitle || stateInfoScope) + " Information"
        }
        if (activeScope === "SWITCH")
            return switchOpsView.activePanelTitle
        if (activeScope === "ROUTE")
            return routeOpsView.activePanelTitle
        if (activeScope === "ACCESSORY")
            return accessoryOperatingVisible ? (activeAccessory.title || "Accessory Controls") : "Accessories"
        if (engineCatalogVisible)
            return activeScope === "TRAIN" ? "Trains" : "Engines"
        return (activeScope === "TRAIN" ? "Train " : "Engine ")
            + (operatingCabView.effectsVisible ? operatingCabView.effectsPageTitle : "Controls")
    }


    property bool manageVisible: false
    property bool engineCatalogVisible: showCatalogAtStartup
    readonly property var activeTarget: {
        if (!cabController || !trainLinkController || !switchOpsController || !routeOpsController)
            return {scope: "", tmccId: 0}
        if (activeScope === "ENGINE" || activeScope === "TRAIN") {
            if (activeScope === "TRAIN" && trainLinkController.selectedId)
                return {scope: "ENGINE", tmccId: trainLinkController.selectedId}
            return {scope: activeScope, tmccId: cabController.scope === activeScope ? cabController.tmccId : 0}
        }
        if (activeScope === "SWITCH")
            return {scope: activeScope, tmccId: switchOpsController.selectedId}
        if (activeScope === "ROUTE")
            return {scope: activeScope, tmccId: routeOpsController.selectedId}
        return {scope: "ACC", tmccId: activeAccessory.tmccId || 0}
    }
    property string activeScope: "ENGINE"
    Component.onCompleted: {
        if (cabController && cabController.scope === "TRAIN") activeScope = "TRAIN"
    }
    property string activeAccessoryKey: ""
    property string lastOperatedAccessoryKey: ""
    property bool lastAccessoryOperationFromRoster: false

    Connections {
        target: accessoryCatalogController
        function onOperated(key, fromRoster) {
            window.lastOperatedAccessoryKey = key
            window.lastAccessoryOperationFromRoster = fromRoster
        }
    }
    property int accessoryRevision: 0
    readonly property var activeAccessory: {
        accessoryRevision
        return activeAccessoryKey ? accessoryCatalogController.operatingView(activeAccessoryKey) : ({})
    }
    property bool accessoryOperatingVisible: false
    property bool stateInfoVisible: false
    property string stateInfoScope: "ENGINE"
    property int stateInfoId: 0
    property bool stateInfoFromRoster: false
    property bool stateInfoFromTab: false

    Connections {
        target: accessoryCatalogController
        function onChanged() { window.accessoryRevision++ }
        function onOperatingChanged() { window.accessoryRevision++ }
    }

    readonly property var controllerRoster: activeScope === "SWITCH" ? switchOpsView :
        activeScope === "ROUTE" ? routeOpsView : activeScope === "ACCESSORY" ? accessoryCatalog : engineCatalog
    readonly property bool controllerCatalogVisible: !manageVisible && !stateInfoVisible &&
        (engineScope ? engineCatalogVisible : activeScope === "ACCESSORY" ? !accessoryOperatingVisible : true)
    readonly property var controllerRows: {
        const rows = engineScope ? engineCatalog.filteredTargets() :
            controllerRoster ? controllerRoster.rosterRows : []
        return Array.isArray(rows) ? rows : []
    }
    readonly property var controllerRow: controllerRoster ? controllerRoster.controllerRow : ({})
    readonly property var controllerInfo: stateInfoScope === "ACC"
        ? (stateInfoFromTab ? accessoryOperatingView.controllerInfo : accessoryInfo)
        : operatingCabView.controllerInfo
    readonly property var controllerLcs: activeScope === "SWITCH" ? switchOpsView.controllerLcs
        : activeScope === "ROUTE" ? routeOpsView.controllerLcs : accessoryLcsConfig
    property var controllerPopupScopes: []
    readonly property var controllerTopPopup: {
        let top = null
        for (const scope of controllerPopupScopes)
            if (scope.active && scope.popup && scope.popup.visible && (!top || scope.popupLayer > top.popupLayer))
                top = scope
        return top
    }
    function controllerAdjustPopup(direction, repeatInterval) {
        if (controllerTopPopup && controllerTopPopup.sliderControl)
            controllerTopPopup.sliderControl.controllerMove(direction, repeatInterval)
    }
    function controllerSavePopup() {
        if (controllerTopPopup) controllerTopPopup.activateSave()
        else if (stateInfoVisible) controllerInfo.controllerSave()
    }
    function controllerBackPopup() {
        if (controllerTopPopup && controllerTopPopup.activateBack()) return
        if (!controllerTopPopup && operatingCabView.dialogPanelOpen) {
            operatingCabView.backDialogPanel()
            return
        }
        controllerClosePopup()
    }
    readonly property bool controllerPanelAvailable: !cabMenu.visible && !discardChanges.visible && !manageVisible
    readonly property var controllerInputState: ({
        chooser: controllerPanelAvailable && stateInfoVisible && controllerInfo.controllerChoiceVisible,
        lcs: controllerPanelAvailable && controllerLcs.visible
            && (!controllerTopPopup || controllerTopPopup.popup === controllerLcs),
        routePicker: controllerPanelAvailable && activeScope === "ROUTE" && routeOpsView.controllerRoutePicker,
        routeBuilder: controllerPanelAvailable && activeScope === "ROUTE" && routeOpsView.controllerRouteBuilder,
        routeList: controllerPanelAvailable && activeScope === "ROUTE" && routeOpsView.controllerRouteList,
        stateSlider: controllerPanelAvailable && controllerTopPopup !== null &&
            controllerTopPopup.sliderControl !== null && controllerTopPopup.sliderControl.visible &&
            controllerTopPopup.sliderControl.enabled,
        scope: activeScope, catalog: controllerCatalogVisible, manage: manageVisible,
        manageScroll: manageVisible && !cabMenu.visible && !discardChanges.visible && !stateInfoVisible,
        blocked: manageVisible || stateInfoVisible || cabMenu.visible || discardChanges.visible || operatingCabView.editorOpen ||
            (controllerRoster && controllerRoster.controllerPopupOpen === true) || accessoryLcsConfig.visible ||
            switchOpsView.activePanelTitle !== "Switches" || routeOpsView.activePanelTitle !== "Routes",
        accessory: accessoryOperatingVisible ? activeAccessory : controllerRow,
        accessoryAnalog: accessoryOperatingVisible ? accessoryOperatingView.controllerAnalog : ({}),
        row: controllerRow
    })

    function controllerScrollAdmin(delta) {
        if (controllerInputState.manageScroll) adminPanel.scrollByPixels(delta)
    }

    function controllerNavigate(delta, edge = 0) {
        const list = controllerRoster ? controllerRoster.inputRoster : null
        if (controllerInputState.blocked || !controllerCatalogVisible || !list || !list.count)
            return
        list.currentIndex = edge < 0 ? 0 : edge > 0 ? list.count - 1 :
            Math.max(0, Math.min(list.count - 1, list.currentIndex + delta))
        list.positionViewAtIndex(list.currentIndex, ListView.Contain)
    }

    function controllerSelect() {
        const row = controllerRow
        if (controllerInputState.blocked || !controllerCatalogVisible || !row)
            return
        if (engineScope && row.tmccId)
            engineCatalog.requestAddress(row.tmccId)
        else if (activeScope === "ACCESSORY" && row.key)
            accessoryCatalog.accessoryRequested(row.key)
        else if (activeScope === "SWITCH" && row.tmccId)
            switchOpsController.operateSwitch(row.tmccId, "THRU")
        else if (activeScope === "ROUTE" && row.tmccId)
            routeOpsController.fireRoute(row.tmccId)
    }

    function controllerEditCatalog() {
        const row = controllerRow
        if (controllerInputState.blocked || !controllerCatalogVisible || !row) return
        if (activeScope === "SWITCH" && row.tmccId)
            switchOpsView.editSwitch(row.tmccId)
        else if (activeScope === "ROUTE" && row.tmccId)
            routeOpsView.editRoute(row.tmccId)
        else if (activeScope === "ACCESSORY" && row.key) {
            if (row.kind === "BPC2" || row.kind === "ASC2")
                accessoryCatalog.editRequested(row.primaryTmccId, row.kind)
            else
                accessoryCatalog.infoRequested(row.key)
        }
    }

    function controllerClosePopup() {
        if (controllerTopPopup) { controllerTopPopup.activateCancel(); return }
        if (activeScope === "ROUTE" && routeOpsView.controllerRoutePicker) {
            routeOpsView.controllerPickerCancel()
            return
        }
        if (discardChanges.visible) {
            discardChanges.close()
            return
        }
        if (manageVisible && !cabMenu.visible) {
            adminPanel.closeRequested()
            return
        }
        if (controllerRoster && controllerRoster.controllerPopupOpen) {
            controllerRoster.controllerClosePopup()
            return
        }
        requestEditorExit(function() { closeOpenPanels(); cabMenu.close(); })
    }

    property int controllerSensorChoice: -1
    property int controllerSensorApplied: -1
    readonly property string controllerSensorKey: accessoryOperatingVisible && activeAccessory.kind === "SENSOR"
        ? activeAccessoryKey : ""
    onControllerSensorKeyChanged: controllerResetSensor()

    function controllerResetSensor() {
        controllerSensorChoice = -1
        controllerSensorApplied = -1
        controllerSensorPending.stop()
    }

    Timer {
        id: controllerSensorPending
        interval: 2000
        onTriggered: window.controllerSensorApplied = -1
    }
    onActiveAccessoryChanged: {
        if (controllerSensorApplied >= 0 && activeAccessory.sequence === controllerSensorApplied) {
            controllerSensorApplied = -1
            controllerSensorPending.stop()
        }
    }

    function controllerStepSensor(delta) {
        if (controllerInputState.blocked || !controllerSensorKey) return
        const values = (activeAccessory.sequences || []).map(option => option.value)
        if (!values.length) return
        const current = controllerSensorChoice >= 0 ? controllerSensorChoice
            : controllerSensorApplied >= 0 ? controllerSensorApplied : activeAccessory.sequence
        const index = values.indexOf(current)
        controllerSensorChoice = values[index < 0 ? 0 : Math.max(0, Math.min(values.length - 1, index + delta))]
    }

    function controllerSelectSensor() {
        if (controllerInputState.blocked || !controllerSensorKey) return
        const selected = controllerSensorChoice >= 0 ? controllerSensorChoice
            : controllerSensorApplied >= 0 ? controllerSensorApplied : activeAccessory.sequence
        if (selected < 0) return
        controllerSensorApplied = selected
        controllerSensorChoice = -1
        controllerSensorPending.restart()
        accessoryCatalogController.setSensorSequence(controllerSensorKey, selected)
        accessoryOperatingView.closeRequested()
    }

    function controllerRevertSensor() {
        if (controllerInputState.blocked || !controllerSensorKey) return
        // Cancel only the uncommitted highlight; never undo an applied selection.
        controllerSensorChoice = -1
        accessoryOperatingView.closeRequested()
    }

    property var controllerAccessoryOptionsReturn: null

    function controllerRestoreAccessoryPanel() {
        const previous = controllerAccessoryOptionsReturn
        controllerAccessoryOptionsReturn = null
        if (!previous || activeScope !== "ACCESSORY" || activeAccessoryKey !== previous.key ||
                !accessoryCatalogController.descriptor(previous.key).key)
            return
        accessoryOperatingVisible = true
        accessoryOperatingView.controllerTabIndex = previous.tab
        accessoryOperatingView.deviceControlTabIndex = previous.deviceTab
        if (previous.info)
            openStateInfo("ACC", activeAccessory.tmccId, false, activeAccessory.kind, true)
    }

    function controllerAccessoryBack() {
        if (!steamDeckLayout || activeScope !== "ACCESSORY" || !controllerPanelAvailable ||
                accessoryLcsConfig.visible || controllerInputState.chooser)
            return false
        if (accessoryCatalog.optionsOpen) {
            accessoryCatalog.closeOptions()
            return true
        }
        if (!accessoryOperatingVisible ||
                (controllerInputState.blocked && !(stateInfoVisible && stateInfoFromTab)))
            return false
        accessoryOperatingView.closeRequested()
        return true
    }

    function controllerToggleRosterOptions() {
        if (!["SWITCH", "ROUTE", "ACCESSORY"].includes(activeScope))
            return
        const roster = controllerRoster
        if (roster.optionsOpen) {
            roster.closeOptions()
            return
        }
        const fromAccessory = steamDeckLayout && activeScope === "ACCESSORY" && accessoryOperatingVisible
        const fromInfo = fromAccessory && stateInfoVisible && stateInfoFromTab && controllerPanelAvailable &&
            !controllerInputState.chooser && !accessoryLcsConfig.visible
        if (controllerInputState.blocked && !fromInfo)
            return
        const scope = activeScope
        requestEditorExit(function() {
            if (window.activeScope !== scope)
                return
            window.controllerAccessoryOptionsReturn = fromAccessory ? ({
                key: window.activeAccessoryKey, tab: accessoryOperatingView.controllerTabIndex,
                deviceTab: accessoryOperatingView.deviceControlTabIndex, info: fromInfo
            }) : null
            if (fromInfo)
                window.closeStateInfo()
            if (scope === "ACCESSORY")
                window.accessoryOperatingVisible = false
            Qt.callLater(function() {
                if (window.controllerRoster === roster && !window.controllerInputState.blocked)
                    roster.openOptions()
                else
                    window.controllerAccessoryOptionsReturn = null
            })
        })
    }

    function controllerToggleRoster() {
        if (controllerCatalogVisible && !controllerInputState.blocked)
            controllerHideRoster()
        else
            controllerShowRoster()
    }

    function controllerShowRoster() {
        requestEditorExit(function() {
            closeOpenPanels()
            cabMenu.close()
            if (engineScope)
                engineCatalogVisible = true
        })
    }

    function controllerHideRoster() {
        if (controllerInputState.blocked) return
        if (engineScope && cabController.restoreScope(activeScope))
            engineCatalogVisible = false
        else if (activeScope === "ACCESSORY" && activeAccessoryKey) {
            accessoryOperatingVisible = true
        }
    }

    function openStateInfo(scope, tmccId, fromRoster, deviceKind = "", fromTab = false) {
        operatingCabView.closeDialogPanel()
        stateInfoScope = scope
        stateInfoId = tmccId
        stateInfoFromRoster = fromRoster
        stateInfoFromTab = fromTab
        stateInfoVisible = true
        stateInfoController.openFor(scope, tmccId, fromRoster, deviceKind)
    }

    function closeStateInfo() {
        stateInfoVisible = false
        stateInfoFromTab = false
        stateInfoController.close()
        if (stateInfoScope === "ACC") accessoryCatalogController.reload()
    }

    function closeEngineTrainInfo() {
        const creating = !!stateInfoController.model.creating
        if (!creating && stateInfoFromRoster) {
            if (!cabController.selectAddress(stateInfoScope, stateInfoId))
                return
            activeScope = stateInfoScope
            if (stateInfoScope === "ENGINE")
                selectedEngineController.selectEngine(stateInfoId)
        }
        closeStateInfo()
        if (!creating) {
            engineCatalogVisible = false
            operatingCabView.selectControlPage(0)
        }
    }

    function requestEditorExit(action) {
        if (discardChanges.pendingAction)
            return
        if (routeOpsView.hasUnsavedRouteChanges || switchOpsView.hasUnsavedSwitchChanges ||
            switchOpsView.hasUnsavedLcsChanges || accessoryLcsConfig.hasUnsavedChanges ||
            operatingCabView.hasUnsavedControlChanges || accessoryOperatingView.hasUnsavedRelayChanges ||
            (stateInfoVisible && (stateInfoScope === "ACC" ? (stateInfoFromTab ? accessoryOperatingView.infoHasUnsavedChanges : accessoryInfo.hasUnsavedChanges) : operatingCabView.stateInfoHasUnsavedChanges))) {
            discardChanges.pendingAction = action
            discardChanges.open()
        } else {
            action()
        }
    }

    function closeOpenPanels() {
        controllerAccessoryOptionsReturn = null
        window.manageVisible = false
        operatingCabView.cancelTransientPanels()
        engineCatalog.cancelTransientPanels()
        if (window.stateInfoVisible)
            window.closeStateInfo()
        switchOpsView.cancelTransientPanels()
        routeOpsView.cancelTransientPanels()
        accessoryCatalog.cancelTransientPanels()
        window.accessoryOperatingVisible = false
    }

    function changeScope(scope, showKeypad) {
        const sameAccessoryScope = scope === "ACCESSORY" && window.activeScope === "ACCESSORY"
        const showAccessoryRoster = sameAccessoryScope && window.accessoryOperatingVisible
        const selectedAccessoryKey = sameAccessoryScope ? window.activeAccessoryKey : ""
        const returnToTrain = scope === "TRAIN" && window.activeScope === "TRAIN"
            && window.trainLinkController && window.trainLinkController.selectedId > 0
        closeOpenPanels()
        if (returnToTrain && !showKeypad) {
            window.trainLinkController.clearSelection()
            window.engineCatalogVisible = false
            operatingCabView.selectControlPage(0)
            return
        }
        if (scope === "SWITCH") {
            switchOpsController.reload()
            window.activeScope = "SWITCH"
            window.engineCatalogVisible = false
        } else if (scope === "ROUTE") {
            routeOpsController.reload()
            window.activeScope = "ROUTE"
            window.engineCatalogVisible = false
        } else if (scope === "ACCESSORY") {
            accessoryCatalogController.reload()
            window.activeScope = "ACCESSORY"
            window.engineCatalogVisible = false
            const key = selectedAccessoryKey || window.lastOperatedAccessoryKey
            if (!showKeypad && key) {
                if (!accessoryCatalogController.descriptor(key).key) {
                    if (window.activeAccessoryKey === key)
                        window.activeAccessoryKey = ""
                    if (window.lastOperatedAccessoryKey === key)
                        window.lastOperatedAccessoryKey = ""
                } else if (showAccessoryRoster ||
                           (!selectedAccessoryKey && window.lastAccessoryOperationFromRoster)) {
                    Qt.callLater(accessoryCatalog.restoreRosterPosition, key)
                } else {
                    window.activeAccessoryKey = key
                    window.accessoryOperatingVisible = true
                }
            }
        } else if (scope === "ENGINE" || scope === "TRAIN") {
            if (showKeypad || (window.activeScope === scope && !window.engineCatalogVisible))
                window.engineCatalogVisible = true
            else
                window.engineCatalogVisible = !cabController.restoreScope(scope)
            window.activeScope = scope
        }

        if (showKeypad) {
            const roster = scope === "SWITCH" ? switchOpsView :
                           scope === "ROUTE" ? routeOpsView :
                           scope === "ACCESSORY" ? accessoryCatalog : engineCatalog
            Qt.callLater(roster.openTmccKeypad)
        }
    }

    function navigateFromMenu(destination) {
        requestEditorExit(() => {
            closeOpenPanels()
            if (destination === "Roster") {
                if (activeScope === "SWITCH")
                    switchOpsView.showRoster()
                else if (activeScope === "ROUTE")
                    routeOpsView.showRoster()
                else if (activeScope === "ACCESSORY")
                    accessoryCatalog.showRoster()
                else
                    engineCatalogVisible = true
            } else if (destination === "Manage PyTrain") {
                manageVisible = true
            } else if (destination === "Route Builder") {
                activeScope = "ROUTE"
                routeOpsController.reload()
                Qt.callLater(routeOpsView.openAddRoute)
            } else if (destination === "LCS Device Manager") {
                activeScope = "SWITCH"
                switchOpsController.reload()
                Qt.callLater(switchOpsView.openLcsConfiguration)
            }
        })
    }

    Connections {
        target: window.trainLinkController
        function onSelectionInvalidated(address) {
            operatingCabView.cancelTransientPanels()
            if (window.activeScope === "TRAIN" && window.stateInfoVisible
                && window.stateInfoScope === "ENGINE" && window.stateInfoId === address) {
                if (operatingCabView.stateInfoHasUnsavedChanges || operatingCabView.stateInfoEditorOpen)
                    stateInfoController.refresh(true)
                else {
                    window.closeStateInfo()
                    discardChanges.close()
                }
            }
        }
        function onTrainUnavailable(address) {
            if (window.activeScope !== "TRAIN" || cabController.tmccId !== address)
                return
            operatingCabView.cancelTransientPanels()
            if (window.stateInfoVisible && window.stateInfoScope === "TRAIN" && window.stateInfoId === address) {
                stateInfoController.refresh(true)
                return
            }
            window.closeStateInfo()
            discardChanges.close()
            window.engineCatalogVisible = true
            engineCatalogController.reload()
        }
    }

    Connections {
        target: stateInfoController
        function onRecordReady(scope, tmccId) {
            if (scope === "ACC") {
                window.closeStateInfo()
                return
            }
            if (!cabController.selectAddress(scope, tmccId))
                return
            if (scope === "ENGINE")
                selectedEngineController.selectEngine(tmccId)
            engineCatalogController.reload()
            window.engineCatalogVisible = false
            window.closeStateInfo()
        }
        function onRecordCleared(scope, tmccId) {
            const editingRecord = window.stateInfoVisible && window.stateInfoScope === scope
                && window.stateInfoId === tmccId
            if (scope === "ACC") {
                const operatingRecord = window.accessoryOperatingVisible
                    && window.activeAccessory.tmccId === tmccId
                if (operatingRecord) {
                    window.accessoryOperatingVisible = false
                    window.activeAccessoryKey = ""
                }
                if (operatingRecord || editingRecord)
                    accessoryCatalog.showRoster()
                if (!editingRecord)
                    accessoryCatalogController.reload()
            } else if (scope === "SWITCH" || scope === "ROUTE") {
                const ops = scope === "SWITCH" ? switchOpsView : routeOpsView
                if (ops.handleRecordDeletion(tmccId))
                    discardChanges.close()
            } else if (scope === "ENGINE" || scope === "TRAIN") {
                const operatingRecord = window.activeScope === scope
                    && cabController.scope === scope && cabController.tmccId === tmccId
                const linkedCarRecord = scope === "ENGINE" && window.activeScope === "TRAIN"
                    && window.trainLinkController && window.trainLinkController.selectedId === tmccId
                if (window.trainLinkController)
                    window.trainLinkController.forgetClearedTarget(scope, tmccId)
                if (operatingRecord || (editingRecord && !linkedCarRecord)) {
                    window.engineCatalogVisible = true
                    operatingCabView.cancelTransientPanels()
                    if (!window.stateInfoVisible)
                        discardChanges.close()
                }
                cabController.forgetClearedTarget(scope, tmccId)
                selectedEngineController.pruneDeleted()
                engineCatalogController.reload()
                cabController.refreshRoster()
            }
            if (editingRecord) {
                discardChanges.close()
                window.closeStateInfo()
            }
        }
    }

    property string previewProfile: ""
    property int previewWidth: 720
    property int previewHeight: 1280
    readonly property bool engineScope: activeScope === "ENGINE" || activeScope === "TRAIN"
    readonly property bool previewControlsAvailable: !deckPane && Qt.platform.os === "osx"
    readonly property bool devicePreviewActive: previewControlsAvailable && previewProfile.length > 0
    readonly property bool steamDeckLayout: deckPane || (devicePreviewActive && previewProfile === "deck")
    readonly property bool piLayout: !steamDeckLayout && (devicePreviewActive
        ? previewProfile === "pi" : Qt.platform.os === "linux")
    readonly property bool compactRosterTabs: steamDeckLayout
    readonly property bool rosterLayoutVisible: !manageVisible && !stateInfoVisible &&
        (engineScope ? engineCatalogVisible : activeScope === "ACCESSORY" ? !accessoryOperatingVisible :
            activeScope === "SWITCH" || activeScope === "ROUTE")
    readonly property int enginePreviewFooterHeight: previewControlsAvailable ? 44 : 0
    readonly property int previewFooterHeight: enginePreviewFooterHeight
    readonly property real previewScale: devicePreviewActive ?
        Math.min(1, width / previewWidth, Math.max(1, height - previewFooterHeight) / previewHeight) : 1

    function resizePreviewWindow() {
        const availableWidth = Math.max(480, Screen.desktopAvailableWidth - 32)
        const availableHeight = Math.max(400, Screen.desktopAvailableHeight - 64)
        const fit = Math.min(1, availableWidth / previewWidth,
                             (availableHeight - previewFooterHeight) / previewHeight)
        windowSizeRequested(Math.max(480, Math.ceil(previewWidth * fit)),
                            Math.max(400, Math.ceil(previewHeight * fit) + previewFooterHeight))
    }

    function selectDevicePreview(key, displayWidth, displayHeight) {
        previewWidth = displayWidth
        previewHeight = displayHeight
        previewProfile = key
        resizePreviewWindow()
    }

    Item {
        id: previewViewport
        objectName: "cabPreviewViewport"
        anchors.top: parent.top
        x: Math.max(0, (window.width - width * scale) / 2)
        width: window.devicePreviewActive ? window.previewWidth : window.width
        height: window.devicePreviewActive ? window.previewHeight : window.height - window.previewFooterHeight
        scale: window.previewScale
        transformOrigin: Item.TopLeft
        clip: true

        ColumnLayout {
            id: viewportLayout
            anchors.fill: parent
            anchors.margins: 8
            anchors.topMargin: window.steamDeckLayout ? 3 : 8
            anchors.bottomMargin: window.steamDeckLayout ? 3 : 8
            spacing: window.rosterLayoutVisible ? 0 : 6

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: window.manageVisible ? 4 : (window.stateInfoVisible && window.stateInfoScope !== "ACC") ? 0 :
                              window.activeScope === "SWITCH" ? 1 :
                              window.activeScope === "ROUTE" ? 2 :
                              window.activeScope === "ACCESSORY" ? 3 : 0

                Item {
                    EngineCatalog {
                        id: engineCatalog
                        informationTitle: window.steamDeckLayout && window.stateInfoVisible && window.stateInfoFromRoster
                            ? (window.stateInfoScope === "TRAIN" ? "Train record" : "Engine record") : ""
                        informationIdentity: informationTitle.length ? window.stateInfoScope + " " + window.stateInfoId : ""
                        deckLayout: window.steamDeckLayout
                        compactTabs: window.compactRosterTabs
                        contentEdgeInset: operatingCabView.operatingEdgeInset
                        contentTopInset: window.compactHeader ? 8 : 12
                        headerHeight: operatingCabView.headerHeight
                        compactHeader: window.compactHeader
                        rowEdgeExpansion: 0
                        anchors.fill: parent
                        visible: window.stateInfoVisible ? window.stateInfoFromRoster : window.engineCatalogVisible
                        enabled: !window.stateInfoVisible
                        opacity: enabled ? 1 : 0.42
                        scope: window.activeScope === "TRAIN" ? "TRAIN" : "ENGINE"
                        cab: cabController
                        catalog: engineCatalogController
                        infoController: stateInfoController
                        selection: selectedEngineController
                        onStateInfoRequested: function(scope, tmccId) {
                            window.engineCatalogVisible = true
                            window.openStateInfo(scope, tmccId, true)
                        }
                        onCabMenuRequested: cabMenu.open()
                        onEngineSelected: {
                            window.engineCatalogVisible = false
                        }
                        onPowerControlsRequested: function(scope) {
                            window.activeScope = scope
                            window.trainLinkController.clearSelection()
                            window.engineCatalogVisible = false
                            operatingCabView.selectControlPage(0)
                        }
                        onVisibleChanged: if (visible && enabled) engineCatalogController.reload()
                        onCloseRequested: {
                            if (cabController.restoreScope(engineCatalog.scope))
                                window.engineCatalogVisible = false
                        }
                    }

                    CabView {
                        id: operatingCabView
                        deckLayout: window.steamDeckLayout
                        piLayout: window.piLayout
                        trainLinks: window.activeScope === "TRAIN" ? window.trainLinkController : null
                        headerCompact: window.compactHeader
                        stateTilesBottomExtension: window.steamDeckLayout
                            ? panelMetrics.cabStateTilesBottomInset + viewportLayout.spacing + scopeBar.buttonInset - 4 : 0
                        operatingEdgeInset: scopeBar.Layout.leftMargin + scopeBar.buttonInset
                        anchors.fill: parent
                        anchors.topMargin: window.steamDeckLayout && window.stateInfoVisible && window.stateInfoFromRoster
                            ? engineCatalog.editorTop : 0
                        visible: window.stateInfoVisible || !window.engineCatalogVisible
                        cab: cabController
                        controlCab: window.activeScope === "TRAIN" && window.trainLinkController && window.trainLinkController.selectedCab
                            ? window.trainLinkController.selectedCab : cabController
                        selection: selectedEngineController
                        onSidebarEngineRequested: tmccId => window.requestEditorExit(() => {
                            window.closeOpenPanels()
                            selectedEngineController.selectEngine(tmccId)
                            window.activeScope = "ENGINE"
                            window.engineCatalogVisible = false
                        })
                        onSidebarTrainRequested: tmccId => window.requestEditorExit(() => {
                            if (selectedEngineController.selectTrain(tmccId)) {
                                window.closeOpenPanels()
                                window.activeScope = "TRAIN"
                                window.engineCatalogVisible = false
                            }
                        })
                        onSidebarCarRequested: tmccId => window.requestEditorExit(() => {
                            operatingCabView.selectControlPage(0)
                            if (window.trainLinkController.selectedId === tmccId)
                                window.trainLinkController.clearSelection()
                            else
                                window.trainLinkController.select(tmccId)
                        })
                        infoController: stateInfoController
                        stateInfoVisible: window.stateInfoVisible
                        stateInfoFromRoster: window.stateInfoFromRoster
                        stateInfoFromTab: window.stateInfoFromTab
                        stateInfoIdentity: window.stateInfoScope + " " + window.stateInfoId
                        onStateInfoRequested: window.requestEditorExit(() =>
                            window.openStateInfo(operatingCabView.controlCab.scope, operatingCabView.controlCab.tmccId, false))
                        onStateInfoTabRequested: window.requestEditorExit(() =>
                            window.openStateInfo(operatingCabView.controlCab.scope, operatingCabView.controlCab.tmccId, false, "", true))
                        onControlPageRequested: index => window.requestEditorExit(() => {
                            if (window.stateInfoVisible)
                                window.closeStateInfo()
                            operatingCabView.selectControlPage(index)
                        })
                        onStateInfoClosed: window.requestEditorExit(window.closeEngineTrainInfo)
                        onCabMenuRequested: cabMenu.open()
                    }
                }

                OpsView {
                    id: switchOpsView
                    deckLayout: window.steamDeckLayout
                    compactTabs: window.compactRosterTabs
                    contentEdgeInset: operatingCabView.operatingEdgeInset
                    contentTopInset: window.compactHeader ? 8 : 12
                    headerHeight: operatingCabView.headerHeight
                    compactHeader: window.compactHeader
                    rowEdgeExpansion: 0
                    controller: switchOpsController
                    onCabMenuRequested: cabMenu.open()
                    lcsController: lcsConfigController
                }

                OpsView {
                    id: routeOpsView
                    deckLayout: window.steamDeckLayout
                    compactTabs: window.compactRosterTabs
                    contentEdgeInset: operatingCabView.operatingEdgeInset
                    contentTopInset: window.compactHeader ? 8 : 12
                    headerHeight: operatingCabView.headerHeight
                    compactHeader: window.compactHeader
                    rowEdgeExpansion: 0
                    controller: routeOpsController
                    editorNavigationPending: cabMenu.visible || !!discardChanges.pendingAction
                    onRouteCloseRequested: window.requestEditorExit(routeOpsView.discardRouteBuilder)
                    onCabMenuRequested: cabMenu.open()
                }

                Item {
                    AccessoryCatalog {
                        id: accessoryCatalog
                        compactRows: window.steamDeckLayout || (window.devicePreviewActive
                            ? window.previewProfile === "pi" : Qt.platform.os === "linux")
                        informationTitle: window.steamDeckLayout && window.stateInfoVisible
                            && window.stateInfoScope === "ACC" && !window.stateInfoFromTab ? accessoryInfoMenuTitle.title : ""
                        informationIdentity: informationTitle.length && window.stateInfoId ? "ACC " + window.stateInfoId : ""
                        deckLayout: window.steamDeckLayout
                        compactTabs: window.compactRosterTabs
                        contentEdgeInset: operatingCabView.operatingEdgeInset
                        contentTopInset: window.compactHeader ? 8 : 12
                        headerHeight: operatingCabView.headerHeight
                        compactHeader: window.compactHeader
                        rowEdgeExpansion: 0
                        anchors.fill: parent
                        visible: !window.accessoryOperatingVisible
                        enabled: !window.stateInfoVisible
                        controller: accessoryCatalogController
                        lcsConfig: accessoryLcsConfig
                        onCabMenuRequested: cabMenu.open()
                        onAccessoryRequested: function(key) {
                            window.activeAccessoryKey = key
                            window.accessoryOperatingVisible = true
                        }
                        onInfoRequested: key => window.requestEditorExit(() => {
                            window.activeAccessoryKey = key
                            window.accessoryOperatingVisible = true
                            window.openStateInfo("ACC", window.activeAccessory.tmccId, false,
                                                 window.activeAccessory.kind || "", true)
                        })
                        onEditRequested: (tmccId, kind) => window.openStateInfo("ACC", tmccId, true, kind)
                        onAddRequested: window.openStateInfo("ACC", 0, true)
                        onLcsRequested: accessoryCatalog.openLcsConfiguration()
                        onOptionsOpenChanged: if (!optionsOpen) window.controllerRestoreAccessoryPanel()
                    }

                    AccessoryOperatingView {
                        id: accessoryOperatingView
                        deckLayout: window.steamDeckLayout
                        piLayout: window.piLayout
                        anchors.fill: parent
                        visible: window.accessoryOperatingVisible
                        enabled: !window.stateInfoVisible || window.stateInfoFromTab
                        controller: accessoryCatalogController
                        infoController: stateInfoController
                        infoSelected: window.stateInfoVisible && window.stateInfoFromTab && window.stateInfoScope === "ACC"
                        accessory: window.activeAccessory
                        sensorChoice: window.controllerSensorChoice >= 0
                            ? window.controllerSensorChoice : window.controllerSensorApplied
                        onSensorSequenceChosen: window.controllerResetSensor()
                        controlBottomInset: {
                            const barSpacing = selectedEngineBar.Layout.topMargin + viewportLayout.spacing
                            const cabHeight = height
                            const compactCab = cabHeight - panelMetrics.selectedEngineBarHeight(true) - barSpacing < 850
                            return panelMetrics.cabStateTilesBottomInset
                                 + panelMetrics.selectedEngineBarHeight(compactCab) + barSpacing
                        }
                        requestNavigation: action => window.requestEditorExit(action)
                        configurationVisible: accessoryLcsConfig.visible
                        onConfigureRequested: tmccId => window.requestEditorExit(() => {
                            if (window.stateInfoVisible) window.closeStateInfo()
                            accessoryLcsConfig.openForModule(window.activeAccessory.uncoupler ? "asc2" : "amc2", tmccId, "ACC")
                        })
                        onInfoRequested: tmccId => window.requestEditorExit(() =>
                            window.openStateInfo("ACC", tmccId, false, window.activeAccessory.kind || "", true))
                        onDeviceTabRequested: index => {
                            const info = index === accessoryOperatingView.deviceInfoTabIndex
                            if (info && accessoryOperatingView.infoSelected)
                                return
                            window.requestEditorExit(() => {
                                if (info) {
                                    window.openStateInfo("ACC", window.activeAccessory.tmccId, false, window.activeAccessory.kind || "", true)
                                } else {
                                    if (window.stateInfoVisible) window.closeStateInfo()
                                    accessoryOperatingView.deviceControlTabIndex = index
                                }
                            })
                        }
                        onCabMenuRequested: cabMenu.open()
                        onCloseRequested: window.requestEditorExit(() => {
                            if (window.stateInfoVisible) window.closeStateInfo()
                            window.accessoryOperatingVisible = false
                        })
                    }

                    LcsConfig {
                        popupOwner: window
                        id: accessoryLcsConfig
                        steamDeckLayout: window.steamDeckLayout
                        controller: lcsConfigController
                        editorTop: window.accessoryOperatingVisible ? accessoryOperatingView.editorTop : accessoryCatalog.editorTop
                    }

                    Rectangle {
                        objectName: "accessoryInformationPanel"
                        anchors.fill: parent
                        anchors.topMargin: window.steamDeckLayout
                            ? (window.accessoryOperatingVisible ? accessoryOperatingView.editorTop : accessoryCatalog.editorTop) : 0
                        visible: window.stateInfoVisible && window.stateInfoScope === "ACC" && !window.stateInfoFromTab
                        color: accessoryInfo.addingAccessory ? "#8009183f" : "#102858"
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: accessoryInfo.addingAccessory ? 0 : 8
                            Item {
                                visible: accessoryInfo.addingAccessory
                                Layout.fillHeight: true
                                Layout.preferredHeight: 0
                            }
                            RowLayout {
                                visible: !accessoryInfo.addingAccessory && !window.steamDeckLayout
                                Layout.fillWidth: true
                                spacing: 8
                                Item { Layout.preferredWidth: accessoryInfoStop.width }
                                CabMenuTitle {
                                    id: accessoryInfoMenuTitle
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    compact: accessoryCatalog.compact
                                    title: {
                                        const name = (accessoryInfo.record.identity || []).find(field => field.key === "name")
                                        const roadName = name && name.value ? String(name.value) : ""
                                        const device = accessoryInfo.record.sensorTrack ? "Sensor Track" :
                                                       (accessoryInfo.record.lcsDeviceType || "")
                                        if (device)
                                            return roadName.toLowerCase().startsWith(device.toLowerCase()) ? roadName :
                                                roadName ? device + " " + roadName : device
                                        if (window.accessoryOperatingVisible && window.activeAccessory.tmccId === window.stateInfoId)
                                            return window.activeAccessory.title
                                        return roadName || "Accessory"
                                    }
                                    identity: window.stateInfoId ? "ACC " + window.stateInfoId : ""
                                    onActivated: cabMenu.open()
                                }
                                AllStopButton {
                                    id: accessoryInfoStop
                                    compact: accessoryCatalog.compact
                                    onClicked: accessoryCatalogController.halt()
                                }
                            }
                            StateInfoView {
                                id: accessoryInfo
                                editorHeightBudget: addingAccessory ? parent.height - 16 : height
                                Layout.fillWidth: true
                                Layout.fillHeight: !addingAccessory
                                Layout.alignment: Qt.AlignHCenter
                                Layout.maximumWidth: addingAccessory ? Math.max(0, Math.min(620, parent.width - 40)) : Infinity
                                Layout.preferredHeight: addingAccessory ? implicitHeight : -1
                                Layout.maximumHeight: addingAccessory ? Math.min(implicitHeight, parent.height - 16) : Infinity
                                Layout.minimumHeight: 0
                                controller: stateInfoController
                                onCloseRequested: window.requestEditorExit(window.closeStateInfo)
                                Timer {
                                    interval: 250
                                    repeat: true
                                    running: accessoryInfo.visible
                                    onTriggered: stateInfoController.refresh(accessoryInfo.editorOpen)
                                }
                            }
                            Item {
                                visible: accessoryInfo.addingAccessory
                                Layout.fillHeight: true
                                Layout.preferredHeight: 0
                            }
                        }
                    }
                }


                ManagePanel {
                    id: adminPanel
                    deckLayout: window.steamDeckLayout
                    admin: managePyTrainController
                    cab: cabController
                    onCloseRequested: window.manageVisible = false
                    onAccessoriesRequested: accessoryCatalogController.reload()
                    onImagesRequested: {
                        cabController.refreshArtwork()
                        accessoryCatalogController.reload()
                    }
                }
            }

            SelectedEngineBar {
                id: selectedEngineBar
                Layout.topMargin: 8
                color: "#0d1f58"
                Layout.fillWidth: true
                Layout.leftMargin: -6
                Layout.rightMargin: -6
                Layout.preferredHeight: visible ? panelMetrics.selectedEngineBarHeight(operatingCabView.compact) + 14 : 0
                visible: !window.steamDeckLayout && !window.manageVisible && !operatingCabView.dialogPanelOpen && !window.stateInfoVisible && window.activeScope === "ENGINE" && !window.engineCatalogVisible && cabController.scope === "ENGINE"
                selection: selectedEngineController
                onTrainSelected: (tmccId) => window.requestEditorExit(() => {
                    if (selectedEngineController.selectTrain(tmccId)) {
                        window.closeOpenPanels()
                        window.activeScope = "TRAIN"
                        window.engineCatalogVisible = false
                    }
                })
            }

            TrainLinkedCarBar {
                Layout.topMargin: 8
                Layout.fillWidth: true
                Layout.leftMargin: -6
                Layout.rightMargin: -6
                Layout.preferredHeight: visible ? panelMetrics.selectedEngineBarHeight(operatingCabView.compact) + 14 : 0
                visible: !window.steamDeckLayout && !window.manageVisible && !operatingCabView.dialogPanelOpen && !window.stateInfoVisible
                    && window.activeScope === "TRAIN" && !window.engineCatalogVisible && cabController.scope === "TRAIN"
                links: window.trainLinkController
                selection: selectedEngineController
                onTrainRequested: (tmccId) => window.requestEditorExit(() => {
                    if (selectedEngineController.selectTrain(tmccId)) {
                        window.closeOpenPanels()
                        window.activeScope = "TRAIN"
                        window.engineCatalogVisible = false
                    }
                })
                onCarRequested: tmccId => window.requestEditorExit(() => {
                    if (window.stateInfoVisible) window.closeStateInfo()
                    operatingCabView.selectControlPage(0)
                    if (window.trainLinkController.selectedId === tmccId)
                        window.trainLinkController.clearSelection()
                    else
                        window.trainLinkController.select(tmccId)
                })
            }

            ScopeBar {
                id: scopeBar
                objectName: "cabScopeBar"
                compactHeight: window.steamDeckLayout
                color: window.engineScope ? "#102858" : "#20242a"
                Layout.fillWidth: true
                Layout.leftMargin: -6
                Layout.rightMargin: -6
                Layout.preferredHeight: implicitHeight
                Layout.minimumHeight: implicitHeight
                Layout.maximumHeight: implicitHeight
                currentScope: window.activeScope
                onScopePressed: (scope, showKeypad) =>
                    window.requestEditorExit(() => window.changeScope(scope, showKeypad))
            }
        }
    }

    DevicePreviewBar {
        objectName: "devicePreviewBar"
        parent: Overlay.overlay
        z: 1000
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        anchors.bottomMargin: 6
        height: 32
        visible: window.previewControlsAvailable && window.visible
        profile: window.previewProfile
        resolutionText: window.devicePreviewActive ?
            window.previewWidth + " × " + window.previewHeight +
            (window.previewScale < 0.995 ? " · " + Math.round(window.previewScale * 100) + "%" : "") : "Current size"
        onProfileSelected: function(key, displayWidth, displayHeight) {
            window.selectDevicePreview(key, displayWidth, displayHeight)
        }
    }

    Popup {
        id: cabMenu
        PanePopupScope { popup: cabMenu; owner: window }
        objectName: "cabNavigationMenu"
        parent: previewViewport
        x: (parent.width - width) / 2
        y: 110
        width: Math.min(420, parent.width - 24)
        padding: 16
        modal: true
        dim: false
        focus: true
        background: Rectangle {
            color: "#102858"
            radius: 12
            border.color: "#6385af"
        }
        contentItem: ColumnLayout {
            spacing: 14
            Repeater {
                model: ["Roster", "Manage PyTrain", "Route Builder", "LCS Device Manager"]
                CabButton {
                    required property string modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 70
                    font.pixelSize: 22
                    text: modelData
                    activateOnRelease: true
                    onClicked: {
                        window.navigateFromMenu(modelData)
                        cabMenu.close()
                    }
                }
            }
            CabButton {
                objectName: "cabNavigationCloseButton"
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 180
                Layout.preferredHeight: 70
                Layout.topMargin: panelMetrics.footerOffset(Layout.preferredHeight, parent.spacing)
                font.pixelSize: 22
                text: "Close"
                Layout.minimumHeight: panelMetrics.footerActionHeight(font.pixelSize)
                activateOnRelease: true
                onClicked: cabMenu.close()
            }
        }
    }

    Popup {
        id: discardChanges
        PanePopupScope { popup: discardChanges; owner: window }
        objectName: "discardChangesConfirmation"
        property var pendingAction: null

        parent: Overlay.overlay
        width: Math.min(parent.width - 24, 520)
        x: (parent.width - width) / 2
        y: Math.max(0, (parent.height - height) / 2)
        padding: 16
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        onClosed: pendingAction = null
        background: Rectangle { color: "#102858"; radius: 12; border.color: "#7094c0" }

        contentItem: ColumnLayout {
            spacing: 12
            Label {
                Layout.fillWidth: true
                text: "Discard Changes?"
                color: "#f4f6f8"
                font.pixelSize: 24
                font.bold: true
            }
            Label {
                Layout.fillWidth: true
                text: "You have unsaved edits."
                color: "#e2edf9"
                font.pixelSize: 18
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: panelMetrics.footerOffset(implicitHeight, parent.spacing)
                spacing: 12
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    text: "Keep Editing"
                    activateOnRelease: true
                    onClicked: discardChanges.close()
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    text: "Discard"
                    normalColor: "#8d313d"
                    activateOnRelease: true
                    onClicked: {
                        const action = discardChanges.pendingAction
                        accessoryOperatingView.discardRelayChanges()
                        if (action)
                            action()
                        discardChanges.close()
                    }
                }
            }
        }
    }

    Shortcut {
        sequence: "Escape"
        enabled: window.inputActive && window.manageVisible
        onActivated: adminPanel.closeRequested()
    }

    Shortcut {
        sequence: "Escape"
        enabled: window.inputActive && window.stateInfoVisible && !(window.stateInfoScope === "ACC" ? (stateInfoFromTab ? accessoryOperatingView.infoEditorOpen : accessoryInfo.editorOpen) : operatingCabView.stateInfoEditorOpen) && !discardChanges.visible
        onActivated: window.requestEditorExit(window.closeStateInfo)
    }

    Shortcut {
        sequence: "Escape"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && window.engineCatalogVisible && engineCatalog.canOpenCab && !engineCatalog.searchSortOpen
        onActivated: engineCatalog.closeRequested()
    }
    Shortcut {
        sequence: "Up"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.changeSpeed(1)
    }
    Shortcut {
        sequence: "Down"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.changeSpeed(-1)
    }
    Shortcut {
        sequence: "Shift+Up"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.changeSpeed(5)
    }
    Shortcut {
        sequence: "Shift+Down"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.changeSpeed(-5)
    }
    Shortcut {
        sequence: "F"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.setDirection("FORWARD")
    }
    Shortcut {
        sequence: "R"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.setDirection("REVERSE")
    }
    Shortcut {
        sequence: "B"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.bell()
    }
    Shortcut {
        sequence: "Space"
        enabled: window.inputActive && !window.manageVisible && !cabMenu.visible && !window.stateInfoVisible && (window.activeScope === "ENGINE" || window.activeScope === "TRAIN") && !window.engineCatalogVisible && !operatingCabView.editorOpen
        onActivated: cabController.stop()
    }
}

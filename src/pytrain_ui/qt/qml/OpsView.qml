import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RosterPanel {
    id: root
    property alias controllerLcs: lcsConfig
    readonly property bool controllerRoutePicker: routePicker.visible && !routeCandidateSearchField.keyboardOpen
    readonly property bool controllerRouteList: (routePicker.visible || routeBuilder.visible)
        && !routeCandidateSearchField.keyboardOpen && !routeNameField.keyboardOpen
        && !routeIdField.keypadOpen && !routeNumberField.keypadOpen
    readonly property bool controllerRouteBuilder: routeBuilder.visible && !routePicker.visible && controllerRouteList
    function controllerEditRoute(action, delta = 0) {
        if (!controllerRouteBuilder) return
        if (action === "close") { root.routeCloseRequested(); return }
        if (!controller.routeComponents.length) return
        let index = controller.routeComponentIndex
        if (action === "select") {
            index = Math.max(0, Math.min(controller.routeComponents.length - 1, index + delta))
            controller.selectRouteComponent(index)
        } else if (action === "move") {
            controller.moveRouteComponent(delta)
        } else if (index >= 0 && controller.routeComponents[index].scope === "SWITCH") {
            if (action === "out" || action === "thru")
                controller.setRouteComponentPosition(action.toUpperCase())
            else if (action === "toggle_out" && controller.routeComponents[index].position === "OUT")
                controller.toggleRouteComponentDirection(index)
        }
        Qt.callLater(function() {
            if (controllerRouteBuilder && controller.routeComponentIndex >= 0)
                routeComponentList.positionViewAtIndex(controller.routeComponentIndex, ListView.Contain)
        })
    }
    property bool controllerPickerActive: false
    function controllerPickerMove(delta) {
        if (!controllerRoutePicker || !routeCandidateList.count) return false
        controllerPickerActive = true
        routeCandidateList.currentIndex = Math.max(0, Math.min(routeCandidateList.count - 1,
            routeCandidateList.currentIndex + delta))
        routeCandidateList.positionViewAtIndex(routeCandidateList.currentIndex, ListView.Contain)
        return true
    }
    function controllerPickerAdd() {
        if (!controllerRoutePicker || routeCandidateList.currentIndex < 0) return
        const row = routeCandidateList.model[routeCandidateList.currentIndex]
        if (!row) return
        const error = controller.addRouteComponent(row.scope, row.tmccId)
        routePickerError.text = error
        if (!error) routePicker.close()
    }
    function controllerPickerClear() {
        if (controllerRoutePicker) controllerPickerActive = false
    }
    function controllerPickerCancel() { routePicker.close() }
    function controllerRouteScroll(delta) {
        if (!controllerRouteList) return
        if (routePicker.visible) {
            routeCandidateList.contentY = Math.max(0, Math.min(
                Math.max(0, routeCandidateList.contentHeight - routeCandidateList.height),
                routeCandidateList.contentY + delta))
        } else {
            routeComponentList.contentX = Math.max(0, Math.min(
                Math.max(0, routeComponentList.contentWidth - routeComponentList.width),
                routeComponentList.contentX + delta))
        }
    }
    readonly property Item inputRoster: roster
    readonly property var controllerRow: rosterFocus.targetFor(rosterRows)
    RosterFocus { id: rosterFocus; view: roster; rows: root.rosterRows; scope: root.controller ? root.controller.scope : ""; category: (root.controller ? root.controller.scope : "") + ":" + (root.controller && root.controller.scope === "SWITCH" ? root.switchStateFilter : root.routeStateFilter) }
    readonly property bool searchSortOpen: deckSearchSort.visible
    readonly property bool rosterToolsEnabled: !!controller && !(lcsConfig.visible || routeBuilder.visible || routePicker.visible)
    readonly property bool controllerPopupOpen: searchSortOpen || tmccKeypad.visible || searchField.keyboardOpen || rosterOptions.optionsOpen

    function controllerClosePopup() {
        if (routePicker.visible) { routePicker.close(); return true }
        if (searchField.keyboardOpen) searchField.closeTouchKeyboard()
        else if (tmccKeypad.visible) tmccKeypad.close()
        else if (deckSearchSort.visible) deckSearchSort.close()
        else if (rosterOptions.optionsOpen) rosterOptions.closeOptions()
        else return false
        return true
    }
    property bool deckLayout: false
    readonly property string deckObjectPrefix: (controller && controller.scope === "SWITCH" ? "deckSwitchRoster" : "deckRouteRoster")
    readonly property bool hasSearch: directTmccId > 0 || searchField.text.trim().length > 0
    readonly property string sortCaption: root.sortKey === "roadName" ? "Name" : root.sortKey === "roadNumber" ? "Road #" : "TMCC ID"

    function openSearchSort() {
        if (deckLayout && rosterToolsEnabled) {
            rosterOptions.closeOptions()
            deckSearchSort.open()
        }
    }

    function clearSearch() {
        directTmccId = 0
        searchField.clear()
    }

    onDeckLayoutChanged: if (!deckLayout) {
        deckSearchSort.close()
        tmccKeypad.close()
        searchField.closeTouchKeyboard()
    }
    onVisibleChanged: if (!visible) deckSearchSort.close()


    PanelMetrics { id: metrics }
    readonly property real editorTop: pageLayout.y + pageAllStop.parent.y + pageAllStop.y + pageAllStop.height + 8

    required property var controller
    readonly property var rowPreferences: typeof rowHeightPreferences === "undefined" ? null : rowHeightPreferences
    readonly property string rowSize: rowPreferences ? rowPreferences.preferredSize : "small"
    readonly property int rowSizeIndex: rowSize === "large" ? 2 : 0
    readonly property bool largeOperationRows: rowSize === "large"
    readonly property int rosterRowHeight: largeOperationRows ? 156 : rowPreferences ? rowPreferences.rowHeight : 76
    readonly property bool narrowRows: width < 600
    readonly property int rowActionWidth: largeOperationRows
        ? (controller && controller.scope === "SWITCH" && narrowRows ? 92 : 108) : 88
    readonly property int rowActionHeight: largeOperationRows ? 64 : rosterRowHeight - 16
    property var lcsController: null
    property bool editorNavigationPending: false
    readonly property string activePanelTitle: lcsConfig.visible ? "LCS Device Manager"
        : routeBuilder.visible ? "Route Builder"
        : addSwitchPopup.visible ? "Add Switch"
        : switchEditor.visible ? "Edit Switch " + editingSwitchId
        : controller && controller.scope === "SWITCH" ? "Switches" : "Routes"
    readonly property bool hasUnsavedRouteChanges: routeBuilder.visible && controller.routeBuilderOpen &&
        (controller.routeBuilderDirty || routeNameField.keyboardDirty ||
         routeIdField.text.trim() !== (controller.routeBuilderId ? String(controller.routeBuilderId) : "") ||
         routeNameField.text.trim() !== controller.routeBuilderName ||
         routeNumberField.text.trim() !== controller.routeBuilderNumber)
    readonly property bool hasUnsavedSwitchChanges:
        (switchEditor.visible && (roadNameField.keyboardDirty ||
            roadNameField.text.trim() !== editingSwitchOriginalName.trim() ||
            roadNumberField.text.trim() !== editingSwitchOriginalNumber.trim())) ||
        (addSwitchPopup.visible && (addSwitchId.text.trim() !== "" || addRoadName.text.trim() !== "" ||
            addRoadNumber.text.trim() !== "" || addRoadName.keyboardDirty || !addCommandControl))
    readonly property bool hasUnsavedLcsChanges: lcsConfig.hasUnsavedChanges
    property int savingRouteId: 0
    property int savingSwitchId: 0
    property int addingSwitchId: 0
    property int programmingSwitchId: 0
    property int clearingRouteId: 0
    property int clearingSwitchId: 0
    signal routeCloseRequested()

    Connections {
        target: controller
        function onEditFinished(kind, tmccId, error) {
            if (kind === "route" && root.savingRouteId === tmccId && routeBuilder.visible) {
                root.savingRouteId = 0
                routeBuilderError.text = error
                if (!error) routeBuilder.close()
            } else if (kind === "identity" && root.savingSwitchId === tmccId && switchEditor.visible) {
                root.savingSwitchId = 0
                switchEditorError.text = error
                if (!error) switchEditor.close()
            } else if ((kind === "add" || kind === "identity") && root.addingSwitchId === tmccId && addSwitchPopup.visible) {
                root.addingSwitchId = 0
                addError.text = error
                if (!error) {
                    overwriteSwitchPopup.close()
                    addSwitchPopup.close()
                }
            } else if (kind === "address" && root.programmingSwitchId === tmccId && tmccKeypad.visible) {
                root.programmingSwitchId = 0
                tmccKeypad.errorText = error
                if (!error) tmccKeypad.close()
            }
        }
        function onClearFinished(tmccId, error) {
            if (root.clearingRouteId === tmccId && routeBuilder.visible) {
                root.clearingRouteId = 0
                routeBuilderError.text = error
                if (!error)
                    routeBuilder.close()
            }
            if (root.clearingSwitchId === tmccId && switchEditor.visible) {
                root.clearingSwitchId = 0
                switchEditorError.text = error
                if (!error)
                    switchEditor.close()
            }
        }
    }

    property string sortKey: "tmccId"
    property string routeStateFilter: "ALL"
    property string switchStateFilter: "ALL"
    property int directTmccId: 0
    property var rightHandSwitches: ({})
    property int editingSwitchId: 0
    property string editingSwitchOriginalName: ""
    property string editingSwitchOriginalNumber: ""
    property int pendingOverwriteSwitchId: 0
    property bool addCommandControl: true
    readonly property var addSwitchIdentity: {
        root.rosterRows
        return controller && addSwitchId.acceptableInput ? controller.switchIdentity(Number(addSwitchId.text)) : ({})
    }
    readonly property bool addingAsc2Switch: !!addSwitchIdentity.asc2Switch
    property string populatedSwitchName: ""
    property string populatedSwitchNumber: ""
    property string populatedRouteNumber: ""
    property bool showInactiveSwitches: false
    property string routeCandidateScope: "SWITCH"
    property string routeCandidateSearch: ""
    property string routeCandidateSortKey: "tmccId"
    property bool showUnnamedRouteSwitches: false
    signal closeRequested()
    signal cabMenuRequested()

    radius: 14

    component IdentityNumberField: TextField {
        id: numberField

        required property string keypadTitle
        property bool address: false
        readonly property bool keypadOpen: keypad.visible
        signal keypadAccepted()

        maximumLength: address ? 2 : 4
        inputMethodHints: Qt.ImhDigitsOnly
        validator: RegularExpressionValidator {
            regularExpression: /[0-9]{0,4}/
        }

        TapHandler {
            enabled: Qt.platform.os === "linux"
            onTapped: keypad.openFor(numberField.text)
        }

        TmccKeypad {
            popupOwner: root
            id: keypad
            title: numberField.keypadTitle
            minimumId: numberField.address ? 1 : 0
            maximumId: numberField.address ? 98 : 9999
            allowEmpty: !numberField.address
            onSubmitted: {
                numberField.text = entryText
                close()
                numberField.keypadAccepted()
            }
        }

        onVisibleChanged: if (!visible) keypad.close()
    }

    function toggleSwitchHandedness(tmccId) {
        rightHandSwitches = Object.assign({}, rightHandSwitches, {[tmccId]: !rightHandSwitches[tmccId]})
    }

    function compareRows(a, b) {
        if (sortKey === "tmccId")
            return a.tmccId - b.tmccId

        let av = sortKey === "roadNumber" ? a.roadNumber : a.roadName
        let bv = sortKey === "roadNumber" ? b.roadNumber : b.roadName
        av = String(av || "").toLowerCase()
        bv = String(bv || "").toLowerCase()
        const result = av.localeCompare(bv, undefined, { numeric: true })
        return result !== 0 ? result : a.tmccId - b.tmccId
    }

    function visibleRows() {
        if (!controller)
            return []
        const query = searchField.text.trim().toLowerCase()
        const result = controller.rows.filter(function(row) {
            if (root.directTmccId > 0)
                return row.tmccId === root.directTmccId
            if (controller.scope === "SWITCH" && row.inactive && !root.showInactiveSwitches)
                return false
            if (controller.scope === "SWITCH" && root.switchStateFilter !== "ALL" && row.stateText !== root.switchStateFilter)
                return false
            if (controller.scope === "ROUTE" && root.routeStateFilter !== "ALL" && row.stateText !== root.routeStateFilter)
                return false
            return !query ||
                   String(row.tmccId).toLowerCase().indexOf(query) >= 0 ||
                   row.roadName.toLowerCase().indexOf(query) >= 0 ||
                   row.roadNumber.toLowerCase().indexOf(query) >= 0 ||
                   row.lcsAssociations.toLowerCase().indexOf(query) >= 0
        })
        result.sort(compareRows)
        return result
    }

    readonly property var rosterRows: visibleRows()
    readonly property bool optionsOpen: rosterOptions.optionsOpen
    function openOptions() { rosterOptions.openOptions() }
    function closeOptions() { rosterOptions.closeOptions() }
    onRosterRowsChanged: {
        if (rosterModel)
            syncRoster()
    }
    Component.onCompleted: syncRoster()

    ListModel {
        id: rosterModel
        dynamicRoles: true
    }

    function syncRoster() {
        const focusedKey = rosterFocus.beginUpdate()
        // Update existing rows in place so feedback preserves delegates, focus, and scrolling.
        for (let index = 0; index < rosterRows.length; ++index) {
            const nextRow = rosterRows[index]
            let existing = index
            while (existing < rosterModel.count && rosterModel.get(existing).tmccId !== nextRow.tmccId)
                ++existing
            if (existing === rosterModel.count)
                rosterModel.insert(index, { tmccId: nextRow.tmccId, rowData: nextRow })
            else {
                if (existing !== index)
                    rosterModel.move(existing, index, 1)
                rosterModel.setProperty(index, "rowData", nextRow)
            }
        }
        if (rosterModel.count > rosterRows.length)
            rosterModel.remove(rosterRows.length, rosterModel.count - rosterRows.length)
        rosterFocus.finishUpdate(focusedKey, rosterRows)
    }

    function canSetSwitchAddress(text) {
        root.rosterRows
        return controller && /^[0-9]+$/.test(text) && controller.canProgramSwitchAddress(Number(text))
    }

    function openTmccKeypad() {
        tmccKeypad.openFor(searchField.text)
    }

    function submitTmccId(fromSearch) {
        if (!fromSearch && !tmccKeypad.acceptableInput)
            return
        const tmccId = Number(fromSearch ? searchField.text : tmccKeypad.entryText)
        if (!controller.rows.some(function(row) { return row.tmccId === tmccId })) {
            if (fromSearch) tmccKeypad.openFor(searchField.text)
            tmccKeypad.errorText = "No " + (controller.scope === "SWITCH" ? "switch" : "route") +
                                  " with TMCC ID " + tmccId + "."
            return
        }
        root.directTmccId = tmccId
        searchField.text = String(tmccId)
        controller.select(tmccId)
        deckSearchSort.close()
        tmccKeypad.close()
        roster.positionViewAtBeginning()
        roster.forceActiveFocus()
    }

    function editSwitch(tmccId) {
        editingSwitchId = tmccId
        controller.beginSwitchEdit(tmccId)
        switchEditorError.text = ""
        roadNameField.text = controller.switchRoadName(tmccId)
        roadNumberField.text = controller.switchRoadNumber(tmccId)
        editingSwitchOriginalName = roadNameField.text
        editingSwitchOriginalNumber = roadNumberField.text
        switchEditor.open()
        roadNameField.forceActiveFocus()
    }

    function openAddSwitch() {
        addSwitchId.text = ""
        addRoadName.text = ""
        addRoadNumber.text = ""
        addCommandControl = true
        addError.text = ""
        pendingOverwriteSwitchId = 0
        populatedSwitchName = ""
        populatedSwitchNumber = ""
        addSwitchPopup.open()
        addSwitchId.forceActiveFocus()
    }

    function completeExistingSwitchIdentity() {
        if (addRoadName.text === populatedSwitchName)
            addRoadName.text = ""
        if (addRoadNumber.text === populatedSwitchNumber)
            addRoadNumber.text = ""
        populatedSwitchName = ""
        populatedSwitchNumber = ""

        const tmccId = Number(addSwitchId.text)
        if (tmccId < 1 || tmccId > 98)
            return
        const identity = controller.switchIdentity(tmccId)
        if ((identity.exists || identity.asc2Switch) && !addRoadName.text.trim()) {
            addRoadName.text = identity.roadName
            populatedSwitchName = identity.roadName
        }
        if (!addRoadNumber.text.trim()) {
            addRoadNumber.text = identity.roadNumber || String(tmccId).padStart(4, "0")
            populatedSwitchNumber = addRoadNumber.text
        }
    }

    function openAddRoute() {
        controller.openNewRouteBuilder()
        routeIdField.text = ""
        routeNameField.text = ""
        routeNumberField.text = ""
        populatedRouteNumber = ""
        routeBuilderError.text = ""
        routeBuilder.open()
        routeIdField.forceActiveFocus()
    }

    function loadRouteBuilder(tmccId) {
        const error = controller.openRouteBuilder(tmccId)
        if (error.length > 0) {
            routeBuilderError.text = error
            return false
        }
        routeIdField.text = String(controller.routeBuilderId)
        routeNameField.text = controller.routeBuilderName
        routeNumberField.text = controller.routeBuilderNumber
        populatedRouteNumber = ""
        routeBuilderError.text = ""
        return true
    }

    function editRoute(tmccId) {
        if (!root.loadRouteBuilder(tmccId))
            return
        routeBuilder.open()
    }

    function routeIdEditingFinished() {
        if (root.editorNavigationPending)
            return
        const text = routeIdField.text.trim()
        if (!text.length)
            return
        const tmccId = Number(text)
        if (tmccId < 1 || tmccId > 98) {
            routeBuilderError.text = "Route ID must be an integer from 1 to 98."
            return
        }
        if (controller.routeExists(tmccId)) {
            if (tmccId !== controller.routeBuilderId)
                root.loadRouteBuilder(tmccId)
        } else {
            const error = controller.assignRouteBuilderId(tmccId)
            if (error) {
                routeBuilderError.text = error
                return
            }
            routeBuilderError.text = ""
            if (!routeNumberField.text.trim() || routeNumberField.text === populatedRouteNumber) {
                populatedRouteNumber = String(tmccId).padStart(4, "0")
                routeNumberField.text = populatedRouteNumber
            }
        }
    }

    function routeCandidateRows() {
        if (!controller || !controller.routeBuilderOpen)
            return []
        const query = routeCandidateSearch.trim().toLowerCase()
        return controller.routeCandidates.filter(function(row) {
            if (row.scope !== routeCandidateScope)
                return false
            if (row.scope === "SWITCH" && !row.userDefined && !showUnnamedRouteSwitches)
                return false
            return !query ||
                   String(row.tmccId).indexOf(query) >= 0 ||
                   row.name.toLowerCase().indexOf(query) >= 0 ||
                   row.roadNumber.toLowerCase().indexOf(query) >= 0
        }).sort(function(a, b) {
            if (routeCandidateSortKey === "tmccId")
                return a.tmccId - b.tmccId
            let av = routeCandidateSortKey === "roadNumber" ? a.roadNumber : a.name
            let bv = routeCandidateSortKey === "roadNumber" ? b.roadNumber : b.name
            av = String(av || "").toLowerCase()
            bv = String(bv || "").toLowerCase()
            const result = av.localeCompare(bv, undefined, { numeric: true })
            return result !== 0 ? result : a.tmccId - b.tmccId
        })
    }

    function openRoutePicker() {
        routeCandidateScope = "SWITCH"
        routeCandidateSearch = ""
        routeCandidateSortKey = "tmccId"
        showUnnamedRouteSwitches = false
        routeCandidateSearchField.text = ""
        routePickerError.text = ""
        controllerPickerActive = false
        routePicker.open()
        routeCandidateList.currentIndex = routeCandidateList.count ? 0 : -1
    }

    function openLcsConfiguration() {
        if (root.lcsController)
            lcsConfig.open()
    }

    function showRoster() {
        cancelTransientPanels()
        directTmccId = 0
        searchField.clear()
        roster.positionViewAtBeginning()
    }

    function handleRecordDeletion(tmccId) {
        const edited = (routeBuilder.visible && controller.routeBuilderId === tmccId)
            || (switchEditor.visible && editingSwitchId === tmccId)
            || (overwriteSwitchPopup.visible && pendingOverwriteSwitchId === tmccId)
        if (edited && (routeBuilder.visible || switchEditor.visible)) {
            // External deletion keeps local fields/components until an explicit reload or exit.
            controller.reload()
            return true
        } else if (edited) {
            showRoster()
        } else if (directTmccId === tmccId) {
            directTmccId = 0
            searchField.clear()
        }
        controller.reload()
        return edited
    }

    function discardRouteBuilder() {
        routePicker.close()
        routeBuilder.close()
        if (controller && controller.scope === "ROUTE" && controller.routeBuilderOpen)
            controller.closeRouteBuilder()
    }

    function cancelTransientPanels() {
        deckSearchSort.close()
        rosterOptions.closeOptions()
        tmccKeypad.close()
        searchField.closeTouchKeyboard()
        discardRouteBuilder()
        addSwitchPopup.close()
        overwriteSwitchPopup.close()
        switchEditor.close()
        lcsConfig.close()
    }

    function submitAddSwitch(overwrite) {
        const tmccId = Number(addSwitchId.text)
        const identity = controller.switchIdentity(tmccId)
        if (identity.exists && !identity.asc2Switch && !overwrite) {
            completeExistingSwitchIdentity()
            pendingOverwriteSwitchId = tmccId
            overwriteSwitchPopup.open()
            return
        }
        if (controller.editBusy) return
        root.addingSwitchId = tmccId
        const error = controller.addSwitch(tmccId,
                                           addRoadName.text,
                                           addRoadNumber.text,
                                           commandControlSwitch.checked,
                                           overwrite)
        if (error.length > 0) {
            root.addingSwitchId = 0
            addError.text = error
        }
    }

    component TouchButton: CabButton {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0
        Layout.preferredHeight: pageAllStop.height
        font.pixelSize: pageAllStop.font.pixelSize
    }

    component IconActionButton: CabButton {
        id: actionButton
        required property string symbol
        property bool rightHand: false
        property int iconSpacing: 8
        property int turnoutIconWidth: 23
        property int turnoutIconHeight: 34
        readonly property bool turnout: symbol === "thru" || symbol === "out"
        selectedAccent: symbol === "thru" ? "#23694c" : symbol === "out" ? "#4b3920" : "transparent"

        Accessible.role: Accessible.Button
        Accessible.name: text
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0

        contentItem: Item {
            RowLayout {
                anchors.centerIn: parent
                width: Math.min(implicitWidth, parent.width)
                spacing: actionButton.iconSpacing

                TurnoutDiagram {
                    visible: actionButton.turnout
                    compact: true
                    rightHand: actionButton.rightHand
                    diverging: actionButton.symbol === "out"
                    opacity: actionButton.enabled ? 1 : 0.55
                    Layout.preferredWidth: actionButton.turnoutIconWidth
                    Layout.preferredHeight: actionButton.turnoutIconHeight
                }

                Canvas {
                    visible: !actionButton.turnout
                    Accessible.ignored: true
                    Layout.preferredWidth: 24
                    Layout.preferredHeight: 24
                    readonly property color ink: actionButton.enabled ? "#ffffff" : "#7d8591"
                    onInkChanged: requestPaint()
                    onPaint: {
                        const ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        ctx.strokeStyle = ink
                        ctx.lineWidth = 1.6
                        ctx.lineCap = "round"
                        ctx.lineJoin = "round"

                        const movesLeft = actionButton.symbol === "left"
                        const movesRight = actionButton.symbol === "right"
                        const moves = movesLeft || movesRight
                        ctx.strokeRect(movesLeft ? 13 : movesRight ? 2 : 5, moves ? 6 : 2,
                                       moves ? 8 : 14, moves ? 12 : 20)
                        ctx.beginPath()
                        if (moves) {
                            const tip = movesLeft ? 2 : 22
                            const head = movesLeft ? 6 : 18
                            ctx.moveTo(movesLeft ? 10 : 14, 12)
                            ctx.lineTo(tip, 12)
                            ctx.moveTo(head, 8)
                            ctx.lineTo(tip, 12)
                            ctx.lineTo(head, 16)
                        } else {
                            ctx.moveTo(8, 12)
                            ctx.lineTo(16, 12)
                            if (actionButton.symbol === "add") {
                                ctx.moveTo(12, 8)
                                ctx.lineTo(12, 16)
                            }
                        }
                        ctx.stroke()
                    }
                }

                BevelCaption {
                    objectName: "operationsActionLabel"
                    depressed: actionButton.visualPressed
                    Layout.minimumWidth: 0
                    Layout.fillWidth: true
                    text: actionButton.text
                    font: actionButton.font
                    color: actionButton.enabled ? "#ffffff" : "#7d8591"
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                    Accessible.ignored: true
                }
            }
        }
    }

    component RosterActionButton: CabButton {
        objectName: "operationsRosterAction"
        activateOnRelease: true
        Layout.preferredWidth: root.rowActionWidth
        Layout.minimumHeight: root.rowActionHeight
        Layout.maximumHeight: root.rowActionHeight
        leftPadding: root.rowSizeIndex && root.narrowRows ? 6 : 8
        rightPadding: leftPadding
        font.pixelSize: 22 + 2 * root.rowSizeIndex
    }

    component RosterTurnoutButton: IconActionButton {
        id: turnoutButton
        objectName: "operationsRosterAction"
        activateOnRelease: true
        Layout.fillWidth: false
        Layout.minimumWidth: Math.ceil(Math.max(thruCaptionMetrics.advanceWidth, thruCaptionMetrics.boundingRect.width,
            outCaptionMetrics.advanceWidth, outCaptionMetrics.boundingRect.width))
            + leftPadding + rightPadding + turnoutIconWidth + iconSpacing + 2
        Layout.preferredWidth: Math.max(root.rowActionWidth, Layout.minimumWidth)
        Layout.minimumHeight: root.rowActionHeight
        Layout.maximumHeight: root.rowActionHeight
        leftPadding: 4
        rightPadding: 4
        iconSpacing: root.rowSizeIndex && root.narrowRows ? 2 : 4
        turnoutIconWidth: root.rowSizeIndex && root.narrowRows ? 16 : 20 + 3 * root.rowSizeIndex
        turnoutIconHeight: 34 + 6 * root.rowSizeIndex
        font.pixelSize: root.narrowRows ? 20 : 20 + 2 * root.rowSizeIndex
        TextMetrics { id: thruCaptionMetrics; font: turnoutButton.font; text: "Thru" }
        TextMetrics { id: outCaptionMetrics; font: turnoutButton.font; text: "Out" }
    }

    ColumnLayout {
        id: pageLayout
        anchors.fill: parent
        anchors.margins: 12
        anchors.leftMargin: root.contentEdgeInset
        anchors.rightMargin: root.contentEdgeInset
        anchors.topMargin: root.contentTopInset
        anchors.bottomMargin: 0
        spacing: 10

        RowLayout {
            id: rosterHeader
            Layout.fillWidth: true
            readonly property real fixedHeight: root.deckLayout ? Math.max(76, root.headerHeight) : root.headerHeight
            Layout.minimumHeight: fixedHeight
            Layout.fillHeight: false
            Layout.preferredHeight: fixedHeight > 0 ? fixedHeight : -1
            Layout.maximumHeight: fixedHeight > 0 ? fixedHeight : Infinity
            spacing: 10
            RosterHeaderActions {
                id: headerActions
                headerWidth: pageLayout.width
                headerSpacing: rosterHeader.spacing
                stopWidth: pageAllStop.Layout.preferredWidth
                titleFont: rosterTitle.titleFont
                paired: switchLcsButton.visible
                TouchButton {
                    objectName: "rosterAddButton"
                    text: "Add…"
                    beveled: true
                    Layout.fillWidth: false
                    Layout.preferredWidth: headerActions.buttonWidth
                    Layout.maximumWidth: headerActions.buttonWidth
                    Layout.alignment: Qt.AlignLeft
                    font.pixelSize: pageAllStop.font.pixelSize
                    enabled: root.rosterToolsEnabled
                    onClicked: {
                        if (controller.scope === "SWITCH")
                            root.openAddSwitch()
                        else
                            root.openAddRoute()
                    }
                }
                TouchButton {
                    id: switchLcsButton
                    objectName: "switchLcsButton"
                    beveled: true
                    visible: !!controller && controller.scope === "SWITCH" && !!root.lcsController
                    text: "LCS…"
                    enabled: !(lcsConfig.visible || routeBuilder.visible || routePicker.visible)
                    onClicked: {
                        const row = root.controllerRow
                        if (row.tmccId && row.lcsAssociations)
                            lcsConfig.openForAddress(row.tmccId, "SWITCH")
                        else lcsConfig.open()
                    }
                }
            }
            RosterSearchTitle {
                id: rosterTitle
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.leftMargin: root.deckLayout ? Math.max(0, deckToolsKey.width + pageAllStop.width + rosterHeader.spacing - headerActions.width) : 0
                Layout.rightMargin: root.deckLayout ? Math.max(0, headerActions.width - deckToolsKey.width - pageAllStop.width - rosterHeader.spacing) : headerActions.titleRightMargin
                deckLayout: root.deckLayout
                objectPrefix: root.deckObjectPrefix
                hasSearch: root.hasSearch
                searchText: root.directTmccId > 0 ? "TMCC ID " + root.directTmccId : searchField.text.trim()
                onSearchRequested: root.openSearchSort()
                onClearRequested: root.clearSearch()
                compact: root.compactHeader
                identity: root.deckLayout ? root.rosterRows.length + (root.rosterRows.length === 1 ? " match" : " matches") : ""
                title: controller && controller.scope === "SWITCH" ? "Switches" : "Routes"
                onActivated: root.cabMenuRequested()
            }
            RosterSearchSortKey {
                id: deckToolsKey
                enabled: root.rosterToolsEnabled
                objectPrefix: root.deckObjectPrefix
                visible: root.deckLayout
                Layout.preferredWidth: pageAllStop.width
                Layout.minimumWidth: pageAllStop.width
                Layout.preferredHeight: pageAllStop.height
                sortCaption: root.sortCaption
                onClicked: root.openSearchSort()
            }
            AllStopButton { id: pageAllStop; compact: root.compactHeader; onClicked: controller.halt() }
        }
        ColumnLayout {
            id: inlineControls
            visible: !root.deckLayout
            Layout.fillWidth: true
            spacing: 10
            ColumnLayout { id: inlineSearchSlot; Layout.fillWidth: true }
            ColumnLayout { id: inlineSortSlot; Layout.fillWidth: true }
            RowLayout {
                parent: root.deckLayout ? deckSearchSort.searchSlot : inlineSearchSlot
                objectName: root.deckObjectPrefix + "SearchControls"
                Layout.fillWidth: true
                spacing: 8
                TouchSearchField {
                    popupOwner: root
                    id: searchField
                    objectName: root.deckObjectPrefix + "SearchField"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.minimumHeight: 54
                    Layout.maximumHeight: 54
                    Layout.preferredHeight: 54
                    Layout.alignment: Qt.AlignVCenter
                    placeholderText: "Name, road #, or TMCC ID"
                    font.pixelSize: 26
                    selectByMouse: true
                    onTextEdited: root.directTmccId = 0
                    onAccepted: if (/^[0-9]+$/.test(text) && Number(text) > 0 && Number(text) <= 98) root.submitTmccId(true)
                }
                RosterBackspaceButton { field: searchField }
                KeypadButton {
                    Layout.preferredWidth: 84
                    Layout.preferredHeight: 84
                    onClicked: root.openTmccKeypad()
                }
                RosterSetButton {
                    showButton: !!controller && controller.scope === "SWITCH"
                    addressAllowed: root.canSetSwitchAddress(entryText)
                    entryText: searchField.text
                    maximumId: 98
                    onClicked: root.submitTmccId(true)
                }
            }
            RosterSortBar {
                parent: root.deckLayout ? deckSearchSort.sortSlot : inlineSortSlot
                objectName: root.deckObjectPrefix + "SortControls"
                roster: roster
                compact: root.height < 850
                selectedKey: root.sortKey
                onSelected: key => root.sortKey = key
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: root.compactTabs ? 4 : 8
            RosterFilterTabs {
                id: rosterFilters
                objectName: controller && controller.scope === "SWITCH" ? "switchFilterTabs" : "routeFilterTabs"
                compact: root.compactTabs
                visible: !!controller
                roster: roster
                selectedKey: controller && controller.scope === "SWITCH" ? root.switchStateFilter : root.routeStateFilter
                model: controller && controller.scope === "SWITCH"
                    ? [{ key: "ALL", label: "All" }, { key: "THRU", label: "Thru" }, { key: "OUT", label: "Out" }]
                    : [{ key: "ALL", label: "All" }, { key: "Aligned", label: "Aligned" }, { key: "Unset", label: "Unset" }]
                onSelected: key => {
                    if (controller.scope === "SWITCH")
                        root.switchStateFilter = key
                    else
                        root.routeStateFilter = key
                }
            }
            RosterOptionsTab {
                id: rosterOptions
                filterTabs: rosterFilters
                roster: roster
                objectPrefix: "operations"
                compact: root.compactTabs
                preferences: root.rowPreferences
                showUnnamedVisible: !!root.controller && root.controller.scope === "SWITCH"
                showUnnamed: root.showInactiveSwitches
                onShowUnnamedToggled: checked => root.showInactiveSwitches = checked
            }
        }
        ListView {
            id: roster
            Layout.topMargin: -5
            objectName: "operationsRoster"
            Label {
                objectName: "operationsNoneFound"
                anchors.centerIn: parent
                visible: roster.count === 0
                text: "None found"
                color: "#b0c5db"
                font.pixelSize: 24
            }
            enabled: !(routeBuilder.visible || routePicker.visible || switchEditor.visible ||
                       addSwitchPopup.visible || overwriteSwitchPopup.visible || lcsConfig.visible || rosterOptions.optionsOpen)
            opacity: enabled ? 1 : 0.42
            Layout.leftMargin: -root.rowEdgeExpansion
            Layout.rightMargin: Layout.leftMargin
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            spacing: 6
            model: rosterModel
            ScrollBar.vertical: ListScrollBar { id: rosterScrollBar; hideWhenNotNeeded: root.deckLayout; gutterGap: root.deckLayout ? 2 : 6 }

            delegate: Rectangle {
                id: row
                objectName: "operationsRosterRow"
                readonly property bool controllerHighlighted: ListView.isCurrentItem
                required property var rowData
                readonly property bool isRoute: root.controller.scope === "ROUTE"
                readonly property bool requestPending: isRoute
                    && (root.controller.pendingRouteIds || []).indexOf(rowData.tmccId) >= 0
                readonly property bool aligned: rowData.stateText === "THRU" || rowData.stateText === "Aligned"
                readonly property bool unaligned: rowData.stateText === "OUT" || rowData.stateText === "Unset"
                width: roster.width - rosterScrollBar.gutterWidth
                height: root.rosterRowHeight
                radius: 8
                color: aligned ? "#264c40" : unaligned ? "#51442f" : "#27343f"
                border.width: controllerHighlighted ? 3 : 1
                border.color: controllerHighlighted ? "#55c7ff" : aligned ? "#567d69" : unaligned ? "#8b7652" : "#5b6c7d"
                Rectangle {
                    objectName: "routePendingGlow-" + row.rowData.tmccId
                    anchors.fill: parent
                    radius: parent.radius
                    visible: row.requestPending
                    color: "#8fd9ff"
                    opacity: 0
                    SequentialAnimation on opacity {
                        running: row.requestPending
                        loops: Animation.Infinite
                        NumberAnimation { from: 0; to: 0.3; duration: 300 }
                        NumberAnimation { from: 0.3; to: 0; duration: 300 }
                    }
                }
                ControlTapHandler {
                    hapticsEnabled: true
                    enabled: roster.enabled && !roster.moving
                    acceptsTap: position => !rowActions.contains(rowActions.mapFromItem(row, position))
                    onTapAccepted: rosterFocus.selectRow(row.rowData)
                    onTappedTwice: {
                        if (row.isRoute)
                            root.controller.fireRoute(row.rowData.tmccId)
                        else
                            root.controller.toggleSwitch(row.rowData.tmccId)
                    }
                }
                GridLayout {
                    id: rowGrid
                    anchors.fill: parent
                    anchors.margins: root.largeOperationRows ? 10 : 6
                    anchors.leftMargin: 6
                    columns: root.largeOperationRows ? 2 : row.isRoute ? 4 : 3
                    columnSpacing: root.largeOperationRows ? 14 : row.isRoute ? 5 : 8
                    rowSpacing: root.largeOperationRows ? 10 : 0

                    ColumnLayout {
                        Layout.row: 0
                        Layout.column: 0
                        Layout.rowSpan: root.largeOperationRows ? 2 : 1
                        Layout.preferredWidth: 68
                        Layout.minimumWidth: 68
                        Layout.maximumWidth: 68
                        spacing: 5
                        RosterIdBadge {
                            objectName: "operationsIdBadge"
                            numberScale: root.largeOperationRows ? 1.5 : 1
                            secondaryScale: root.largeOperationRows ? 1.25 : 1
                            color: row.aligned ? "#23694c" : row.unaligned ? "#4b3920" : "#18232e"
                            border.color: row.aligned ? "#6abb86" : row.unaligned ? "#bd914b" : "#596574"
                            Layout.preferredWidth: implicitWidth
                            Layout.preferredHeight: implicitHeight
                            roadNumber: rowData.roadNumber || ""
                            abbreviation: row.isRoute ? "RTE" : "SW"
                            tmccId: rowData.tmccId
                        }
                        Label {
                            objectName: "largeOperationsAlignment"
                            visible: root.largeOperationRows
                            Layout.fillWidth: true
                            text: row.aligned ? (row.isRoute ? "Aligned" : "Thru")
                                : row.unaligned ? (row.isRoute ? "Unset" : "Out") : ""
                            color: row.aligned ? "#73d38a" : "#ffffff"
                            font.pixelSize: 16
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                    ColumnLayout {
                        id: titleColumn
                        Layout.row: 0
                        Layout.column: 1
                        Layout.fillHeight: root.largeOperationRows
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 2

                        Item {
                            visible: root.largeOperationRows
                            Layout.fillWidth: true
                            Layout.preferredHeight: 43
                        }
                        MarqueeLabel {
                            visible: !root.largeOperationRows
                            objectName: visible ? "operationsRoadName" : ""
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: rowData.roadName || (row.isRoute ? "Route" : "Switch")
                            color: "#f4f6f8"
                            font.pixelSize: root.largeOperationRows ? 36 : 22 + (root.narrowRows ? 4 : 6) * root.rowSizeIndex
                            font.bold: false
                        }
                        Label {
                            visible: root.rowSizeIndex === 0 && !row.isRoute && !!rowData.lcsAssociations
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: rowData.lcsAssociations
                            color: "#aeb5bf"
                            font.pixelSize: 14
                            elide: Text.ElideRight
                        }
                        Label {
                            visible: root.rowSizeIndex > 0 && text.length > 0
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: !row.isRoute ? rowData.lcsAssociations || "" : ""
                            color: "#aeb5bf"
                            font.pixelSize: 17
                            elide: Text.ElideRight
                        }
                    }
                    Label {
                        id: alignmentLabel
                        visible: row.isRoute && !root.largeOperationRows
                        Layout.row: 0
                        Layout.column: 2
                        Layout.preferredWidth: Math.ceil(Math.max(alignedMetrics.advanceWidth, unsetMetrics.advanceWidth))
                                               + leftPadding + rightPadding
                        leftPadding: 6
                        rightPadding: leftPadding
                        TextMetrics {
                            id: alignedMetrics
                            font: alignmentLabel.font
                            text: "Aligned"
                        }
                        TextMetrics {
                            id: unsetMetrics
                            font: alignmentLabel.font
                            text: "Unset"
                        }
                        text: rowData.stateText === "UNKNOWN" ? "" : rowData.stateText
                        color: rowData.stateText === "Aligned" ? "#73d38a" :
                               "#ffffff"
                        font.pixelSize: 16
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                    }
                    RowLayout {
                        id: rowActions
                        Layout.row: root.largeOperationRows ? 1 : 0
                        Layout.column: root.largeOperationRows ? 1 : row.isRoute ? 3 : 2
                        Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                        spacing: root.largeOperationRows ? 24 : 6
                        RosterTurnoutButton {
                            visible: !row.isRoute
                            symbol: "thru"
                            rightHand: !!root.rightHandSwitches[row.rowData.tmccId]
                            text: "Thru"
                            selected: row.rowData.stateText === "THRU"
                            onClicked: { rosterFocus.selectRow(row.rowData); controller.operateSwitch(row.rowData.tmccId, "THRU") }
                        }
                        RosterTurnoutButton {
                            visible: !row.isRoute
                            symbol: "out"
                            rightHand: !!root.rightHandSwitches[row.rowData.tmccId]
                            text: "Out"
                            selected: row.rowData.stateText === "OUT"
                            distinguishDoubleClick: true
                            onDoubleClicked: root.toggleSwitchHandedness(row.rowData.tmccId)
                            onGestureHeld: root.toggleSwitchHandedness(row.rowData.tmccId)
                            onClicked: { rosterFocus.selectRow(row.rowData); controller.operateSwitch(row.rowData.tmccId, "OUT") }
                        }
                        RosterActionButton {
                            visible: row.isRoute
                            text: "Align"
                            normalColor: "#a84418"
                            pressedColor: "#d65a20"
                            onClicked: { rosterFocus.selectRow(row.rowData); controller.fireRoute(row.rowData.tmccId) }
                        }
                        RosterEditButton {
                            largeRow: root.largeOperationRows
                            objectName: "operationsRosterAction"
                            Layout.preferredWidth: row.isRoute ? root.rowActionWidth : Math.min(root.rowActionWidth, root.rowActionHeight)
                            Layout.minimumWidth: 48
                            Layout.minimumHeight: root.rowActionHeight
                            Layout.maximumHeight: root.rowActionHeight
                            onClicked: {
                                rosterFocus.selectRow(row.rowData)
                                if (row.isRoute) root.editRoute(row.rowData.tmccId)
                                else root.editSwitch(row.rowData.tmccId)
                            }
                        }
                    }
                }
                RosterWrappedTitle {
                    objectName: visible ? "operationsRoadName" : ""
                    visible: root.largeOperationRows
                    x: rowGrid.x + titleColumn.x
                    y: rowGrid.y
                    width: titleColumn.width
                    height: rowGrid.height
                    text: rowData.roadName || (row.isRoute ? "Route" : "Switch")
                    obstacleWidth: rowActions.width
                    obstacleHeight: rowActions.height
                }
            }
        }
    }

    RosterSearchSortPanel {
        popupOwner: root
        id: deckSearchSort
        parent: root
        objectPrefix: root.deckObjectPrefix
        headerItem: rosterHeader
        searchInput: searchField
        addressKeypad: tmccKeypad
        edgeInset: root.contentEdgeInset
        matchCount: root.rosterRows.length
        onResetRequested: {
            root.clearSearch()
            root.sortKey = "tmccId"
            root.switchStateFilter = "ALL"
            root.routeStateFilter = "ALL"
        }
    }

    TmccKeypad {
        popupOwner: root
        id: tmccKeypad
        boundsItem: root
        deckLayout: root.deckLayout
        title: (controller && controller.scope === "SWITCH" ? "Switch" : "Route") + " TMCC ID"
        showSetAddress: !!controller && controller.scope === "SWITCH"
        setAddressAllowed: root.canSetSwitchAddress(entryText)
        onClosed: root.programmingSwitchId = 0
        onSetAddressRequested: function(tmccId) {
            if (controller.editBusy) return
            root.programmingSwitchId = tmccId
            const error = controller.programSwitchAddress(tmccId)
            if (error) {
                root.programmingSwitchId = 0
                errorText = error
            }
        }
        onSubmitted: root.submitTmccId()
    }

    Popup {
        id: routeBuilder
        PanePopupScope { popup: routeBuilder; owner: root; saveButton: routeSave; cancelButton: routeCancel }
        objectName: "routeBuilder"
        onClosed: { root.clearingRouteId = 0; root.savingRouteId = 0 }
        readonly property bool compact: height < 920
        readonly property int minimumButtonHeight: compact ? 40 : 58
        readonly property int footerHeight: metrics.footerActionHeight(metrics.editorButtonFontSize)
        readonly property int fieldHeight: compact ? 42 : 87

        function toggleOutHandedness() {
            const index = controller.routeComponentIndex
            if (controller.routeComponents[index].position !== "OUT")
                controller.setRouteComponentPosition("OUT")
            controller.toggleRouteComponentDirection(index)
        }
        x: Math.max(0, (root.width - width) / 2)
        y: root.editorTop
        width: Math.min(root.width - 16, 720)
        height: Math.max(0, root.height - y - 8)
        padding: compact ? 12 : 18
        modal: false
        focus: true
        closePolicy: Popup.NoAutoClose

        background: Rectangle {
            color: "#102858"
            radius: 14
            border.width: 1
            border.color: "#59616c"
        }

        contentItem: ColumnLayout {
            enabled: !controller.clearBusy
            spacing: routeBuilder.compact ? 5 : 9

            RowLayout {
                Layout.fillWidth: true
                Label {
                    Layout.fillWidth: true
                    text: "Route Builder"
                    color: "#f4f6f8"
                    font.pixelSize: routeBuilder.compact ? 24 : 29
                    font.bold: true
                }
                Label {
                    text: (controller ? controller.routeComponents.length : 0) + " of 16 Elements"
                    color: "#aeb5bf"
                    font.pixelSize: 17
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: routeBuilder.compact ? 3 : 1
                columnSpacing: root.deckLayout ? 6 : 12
                rowSpacing: routeBuilder.compact ? 6 : 24
                ColumnLayout {
                    Layout.fillWidth: !root.deckLayout
                    Layout.preferredWidth: root.deckLayout ? Math.ceil(routeIdLabel.implicitWidth) : 1
                    Layout.maximumWidth: root.deckLayout ? Layout.preferredWidth : Infinity
                    spacing: 4
                    Label {
                        id: routeIdLabel
                        text: "TMCC ID (1-98)"
                        font.pixelSize: routeBuilder.compact ? 16 : 23
                        color: "#aeb5bf"
                    }
                    IdentityNumberField {
                        id: routeIdField
                        keypadTitle: "Route TMCC ID"
                        address: true
                        validator: IntValidator { bottom: 1; top: 98 }
                        Layout.fillWidth: true
                        Layout.preferredHeight: routeBuilder.fieldHeight
                        font.pixelSize: routeBuilder.compact ? 20 : 28
                        onEditingFinished: if (Qt.platform.os !== "linux") root.routeIdEditingFinished()
                        onKeypadAccepted: root.routeIdEditingFinished()
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 2
                    spacing: 4
                    Label {
                        text: "Route Name"
                        font.pixelSize: routeBuilder.compact ? 16 : 23
                        color: "#aeb5bf"
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: root.deckLayout ? 4 : 8
                        TouchSearchField {
                            popupOwner: root
                            id: routeNameField
                            objectName: "routeNameField"
                            EditConflictTint { parent: routeNameField.background; conflicted: !!controller.editConflicts.name }
                            titleCaseEnabled: true
                            Layout.minimumWidth: 0
                            keyboardTitle: "Route Name"
                            Layout.fillWidth: true
                            Layout.preferredHeight: routeBuilder.fieldHeight
                            maximumLength: 31
                            font.pixelSize: routeBuilder.compact ? 20 : 28
                            Binding { target: routeNameField; property: "leftPadding"; value: 4; when: root.deckLayout }
                            Binding { target: routeNameField; property: "rightPadding"; value: 4; when: root.deckLayout }
                        }
                        TitleCaseButton {
                            field: routeNameField
                            Layout.preferredHeight: routeNameField.Layout.preferredHeight
                        }
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: !root.deckLayout
                    Layout.preferredWidth: root.deckLayout ? Math.ceil(routeNumberLabel.implicitWidth) : 1
                    Layout.maximumWidth: root.deckLayout ? Layout.preferredWidth : Infinity
                    spacing: 4
                    Label {
                        id: routeNumberLabel
                        text: "Route Number"
                        font.pixelSize: routeBuilder.compact ? 16 : 23
                        color: "#aeb5bf"
                    }
                    IdentityNumberField {
                        id: routeNumberField
                            objectName: "routeNumberField"
                            EditConflictTint { parent: routeNumberField.background; conflicted: !!controller.editConflicts.number }
                        keypadTitle: "Route Number"
                        onTextEdited: root.populatedRouteNumber = ""
                        onKeypadAccepted: root.populatedRouteNumber = ""
                        Layout.fillWidth: true
                        Layout.preferredHeight: routeBuilder.fieldHeight
                        font.pixelSize: routeBuilder.compact ? 20 : 28
                    }
                }
            }

            Label {
                Layout.fillWidth: true
                text: controller && controller.routeComponents.length ?
                          "Select an element to edit or reorder. Double-tap or touch/hold Out to flip turnout left or right." :
                          "No elements yet. Add a switch or nested route."
                color: "#aeb5bf"
                font.pixelSize: routeBuilder.compact ? 14 : 18
                wrapMode: Text.WordWrap
            }

            EditConflictNotice {
                Layout.fillWidth: true
                message: controller.editConflictMessage
                replaced: !!controller.editConflicts.record
                onReloadRequested: root.loadRouteBuilder(controller.routeBuilderId)
            }
            ListView {
                id: routeComponentList
                EditConflictTint { conflicted: !!controller.editConflicts.components }
                objectName: "routeComponentList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: routeBuilder.compact ? 140 : 172
                Layout.preferredHeight: routeBuilder.compact ? 146 : 182
                Layout.maximumHeight: 300
                orientation: ListView.Horizontal
                spacing: 8
                clip: true
                model: controller ? controller.routeComponents : []

                delegate: Rectangle {
                    id: routeElement
                    required property var modelData

                    function flipOutTurnout() {
                        if (modelData.scope === "SWITCH" && modelData.position === "OUT")
                            controller.toggleRouteComponentDirection(modelData.index)
                        else
                            controller.selectRouteComponent(modelData.index)
                    }

                    width: modelData.scope === "SWITCH" ? 132 : 180
                    height: routeComponentList.height - 4
                    radius: 8
                    color: controller && controller.routeComponentIndex === modelData.index ? "#164f70" : "#262b32"
                    border.width: controller && controller.routeComponentIndex === modelData.index ? 2 : 1
                    border.color: controller && controller.routeComponentIndex === modelData.index ? "#55c7ff" : "#444c57"

                    ControlTapHandler {
                        hapticsEnabled: true
                        holdEnabled: !!point.device && point.device.type === PointerDevice.TouchScreen
                        onTappedOnce: controller.selectRouteComponent(modelData.index)
                        onTappedTwice: routeElement.flipOutTurnout()
                        onHeldGesture: routeElement.flipOutTurnout()
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: routeBuilder.compact ? 6 : 10
                        spacing: routeBuilder.compact ? 2 : 5
                        Label {
                            Layout.fillWidth: true
                            text: "Element " + (modelData.index + 1)
                            color: "#aeb5bf"
                            font.pixelSize: routeBuilder.compact ? 11 : 14
                        }
                        Label {
                            Layout.fillWidth: true
                            text: modelData.name
                            color: "#f4f6f8"
                            font.pixelSize: routeBuilder.compact ? 15 : 19
                            font.bold: true
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                        Label {
                            Layout.fillWidth: true
                            text: modelData.scope === "ROUTE" ? "Route " + modelData.tmccId :
                                                               "Switch " + modelData.tmccId
                            color: "#aeb5bf"
                            font.pixelSize: routeBuilder.compact ? 13 : 16
                        }
                        TurnoutDiagram {
                            objectName: "routeSwitchDiagram"
                            visible: modelData.scope === "SWITCH"
                            diverging: modelData.position === "OUT"
                            rightHand: modelData.turnoutDirection === "RIGHT"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: visible ? 32 : 0
                            Layout.maximumHeight: 156
                        }
                        Item {
                            visible: modelData.scope !== "SWITCH"
                            Layout.fillHeight: true
                        }
                        Label {
                            Layout.fillWidth: true
                            text: modelData.turnoutDirection ? "OUT " + modelData.turnoutDirection : modelData.position
                            color: modelData.position === "THRU" ? "#73d38a" :
                                   modelData.position === "OUT" ? "#f0a35a" : "#55c7ff"
                            font.pixelSize: routeBuilder.compact ? 15 : 19
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                IconActionButton {
                    Layout.preferredHeight: routeBuilder.compact ? 42 : 62
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    symbol: "thru"
                    text: "Thru"
                    rightHand: enabled &&
                               controller.routeComponents[controller.routeComponentIndex].turnoutDirection === "RIGHT"
                    enabled: controller && controller.routeComponentIndex >= 0 &&
                             controller.routeComponents[controller.routeComponentIndex].scope === "SWITCH"
                    selected: enabled &&
                              controller.routeComponents[controller.routeComponentIndex].position === "THRU"
                    onClicked: controller.setRouteComponentPosition("THRU")
                }
                IconActionButton {
                    Layout.preferredHeight: routeBuilder.compact ? 42 : 62
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    symbol: "out"
                    text: "Out"
                    rightHand: enabled &&
                               controller.routeComponents[controller.routeComponentIndex].turnoutDirection === "RIGHT"
                    enabled: controller && controller.routeComponentIndex >= 0 &&
                             controller.routeComponents[controller.routeComponentIndex].scope === "SWITCH"
                    selected: enabled &&
                              controller.routeComponents[controller.routeComponentIndex].position === "OUT"
                    distinguishDoubleClick: true
                    holdWithinBounds: true
                    mouseHoldEnabled: Qt.platform.os === "osx"
                    onDoubleClicked: routeBuilder.toggleOutHandedness()
                    onGestureHeld: routeBuilder.toggleOutHandedness()
                    onClicked: controller.setRouteComponentPosition("OUT")
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                IconActionButton {
                    Layout.preferredHeight: routeBuilder.compact ? 42 : 62
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    symbol: "left"
                    text: "Move Left"
                    enabled: controller && controller.routeComponentIndex > 0
                    onClicked: controller.moveRouteComponent(-1)
                }
                IconActionButton {
                    Layout.preferredHeight: routeBuilder.compact ? 42 : 62
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    symbol: "right"
                    text: "Move Right"
                    enabled: controller && controller.routeComponentIndex >= 0 &&
                             controller.routeComponentIndex < controller.routeComponents.length - 1
                    onClicked: controller.moveRouteComponent(1)
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                IconActionButton {
                    Layout.preferredHeight: routeBuilder.compact ? 42 : 62
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    symbol: "add"
                    text: "Add…"
                    objectName: "routeBuilderAddButton"
                    enabled: controller && controller.routeComponents.length < 16
                    onClicked: root.openRoutePicker()
                }
                IconActionButton {
                    Layout.preferredHeight: routeBuilder.compact ? 42 : 62
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    symbol: "remove"
                    text: "Remove"
                    enabled: controller && controller.routeComponentIndex >= 0
                    onClicked: controller.removeRouteComponent()
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: routeBuilder.compact ? 42 : 62
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    text: "Clear All"
                    enabled: controller && controller.routeComponents.length > 0
                    onClicked: controller.clearRouteComponents()
                }
            }

            Label {
                id: routeBuilderError
                Layout.fillWidth: true
                visible: text.length > 0
                color: "#ff7777"
                font.pixelSize: routeBuilder.compact ? 13 : 16
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: metrics.footerOffset(implicitHeight, parent.spacing)
                spacing: 14
                objectName: "routeBuilderFooter"
                ClearRecordButton {
                    Layout.preferredHeight: routeBuilder.footerHeight
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    enabled: {
                        root.rosterRows
                        const id = controller.routeBuilderId
                        return id === Number(routeIdField.text) && controller.canClearRecord(id)
                    }
                    onActivated: {
                        root.clearingRouteId = controller.routeBuilderId
                        const error = controller.clearRecord(root.clearingRouteId)
                        routeBuilderError.text = error || "Clearing route…"
                        if (error)
                            root.clearingRouteId = 0
                    }
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: routeBuilder.footerHeight
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    id: routeCancel
                    text: "Cancel"
                    font.pixelSize: metrics.editorButtonFontSize
                    onClicked: root.routeCloseRequested()
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: routeBuilder.footerHeight
                    Layout.minimumHeight: routeBuilder.minimumButtonHeight
                    activateOnRelease: true
                    id: routeSave
                    text: "Save"
                    font.pixelSize: metrics.editorButtonFontSize
                    font.bold: true
                    enabled: controller && controller.routeBuilderOpen && !controller.editConflictMessage &&
                             Number(routeIdField.text) >= 1 && Number(routeIdField.text) <= 98
                    onClicked: {
                        if (controller.routeBuilderId !== Number(routeIdField.text)) {
                            const idError = controller.assignRouteBuilderId(Number(routeIdField.text))
                            if (idError.length > 0) {
                                routeBuilderError.text = idError
                                return
                            }
                        }
                        if (controller.editBusy) return
                        root.savingRouteId = controller.routeBuilderId
                        const error = controller.saveRouteBuilder(routeNameField.text, routeNumberField.text)
                        if (error.length > 0) {
                            root.savingRouteId = 0
                            routeBuilderError.text = error
                        }
                    }
                }
            }
        }
    }

    Popup {
        id: routePicker
        PanePopupScope { popup: routePicker; owner: root }
        objectName: "routePicker"
        x: Math.max(0, (root.width - width) / 2)
        y: root.editorTop
        width: Math.min(root.width - 24, 640)
        height: Math.max(0, root.height - y - 8)
        modal: false
        focus: true
        closePolicy: Popup.NoAutoClose

        background: Rectangle {
            color: "#102858"
            radius: 14
            border.width: 1
            border.color: "#59616c"
        }

        contentItem: ColumnLayout {
            spacing: 10
            Label {
                Layout.fillWidth: true
                text: "Add to Route"
                color: "#f4f6f8"
                font.pixelSize: 22
                font.bold: true
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: 42
                    text: "Switches"
                    selected: root.routeCandidateScope === "SWITCH"
                    onClicked: root.routeCandidateScope = "SWITCH"
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: 42
                    text: "Routes"
                    selected: root.routeCandidateScope === "ROUTE"
                    onClicked: root.routeCandidateScope = "ROUTE"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Label {
                    text: "Sort:"
                    color: "#aeb5bf"
                    font.pixelSize: 13
                }
                Repeater {
                    model: [
                        { key: "tmccId", label: "TMCC ID" },
                        { key: "roadName", label: "Name" },
                        { key: "roadNumber", label: "Road #" }
                    ]
                    CabButton {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        Layout.preferredHeight: 38
                        text: modelData.label
                        selected: root.routeCandidateSortKey === modelData.key
                        onClicked: root.routeCandidateSortKey = modelData.key
                    }
                }
                CabButton {
                    visible: root.routeCandidateScope === "SWITCH"
                    Layout.preferredWidth: 180
                    Layout.preferredHeight: 38
                    text: root.showUnnamedRouteSwitches ? "Hide Unnamed" : "Show Unnamed"
                    selected: true
                    onClicked: root.showUnnamedRouteSwitches = !root.showUnnamedRouteSwitches
                }
            }
            TouchSearchField {
                popupOwner: root
                id: routeCandidateSearchField
                objectName: "routeCandidateSearch"
                Layout.fillWidth: true
                Layout.preferredHeight: 44
                placeholderText: "Search name, road number, or TMCC ID"
                font.pixelSize: 14
                onTextChanged: root.routeCandidateSearch = text
            }
            ListView {
                id: routeCandidateList
                objectName: "routeCandidateList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 0
                Layout.preferredHeight: contentHeight
                Layout.maximumHeight: contentHeight
                clip: true
                spacing: 5
                model: root.routeCandidateRows()

                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: routeCandidateList.width
                    height: 62
                    radius: 8
                    color: "#262b32"
                    border.width: root.controllerPickerActive && routeCandidateList.currentIndex === index ? 2 : 1
                    border.color: root.controllerPickerActive && routeCandidateList.currentIndex === index ? "#55c7ff" : "#444c57"

                    ControlTapHandler {
                        hapticsEnabled: true
                        onTappedTwice: {
                            const error = controller.addRouteComponent(modelData.scope, modelData.tmccId)
                            if (error.length > 0)
                                routePickerError.text = error
                            else
                                routePicker.close()
                        }
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 8
                        Label {
                            Layout.preferredWidth: 42
                            text: modelData.tmccId
                            color: "#f4f6f8"
                            font.pixelSize: 18
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            MarqueeLabel {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                text: modelData.name
                                color: "#f4f6f8"
                                font.pixelSize: 15
                                font.bold: true
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.scope === "ROUTE" ? "Route" :
                                      (modelData.roadNumber ? "Switch · Road #" + modelData.roadNumber : "Switch")
                                color: "#aeb5bf"
                                font.pixelSize: 12
                            }
                        }
                        CabButton {
                            Layout.preferredWidth: 74
                            Layout.preferredHeight: 42
                            text: "Add"
                            beveled: true
                            onClicked: {
                                const error = controller.addRouteComponent(modelData.scope, modelData.tmccId)
                                if (error.length > 0)
                                    routePickerError.text = error
                                else
                                    routePicker.close()
                            }
                        }
                    }
                }
            }
            Label {
                id: routePickerError
                Layout.fillWidth: true
                visible: text.length > 0
                color: "#ff7777"
                font.pixelSize: 13
                wrapMode: Text.WordWrap
            }
            CabButton {
                Layout.topMargin: metrics.footerOffset(Layout.preferredHeight, parent.spacing)
                Layout.fillWidth: true
                Layout.preferredHeight: 48
                text: "Cancel"
                onClicked: routePicker.close()
            }
            Item {
                Layout.fillHeight: true
                Layout.preferredHeight: 0
            }
        }
    }

    Popup {
        id: addSwitchPopup
        PanePopupScope { popup: addSwitchPopup; owner: root; saveButton: root.addingAsc2Switch ? asc2Save : null }
        readonly property bool roomyEditor: Overlay.overlay.height >= 900
        objectName: "addSwitchDialog"
        x: Math.max(0, (Overlay.overlay.width - width) / 2)
        y: Math.max(0, Math.min(Math.max(76, (root.height - height) / 2), root.height - height - 8))
        width: Math.min(root.width - 40, 620)
        modal: false
        focus: true
        closePolicy: Popup.NoAutoClose

        background: Rectangle {
            color: "#102858"
            radius: 14
            border.width: 1
            border.color: "#59616c"
        }

        contentItem: ColumnLayout {
            spacing: 12

            Label {
                Layout.fillWidth: true
                objectName: "addSwitchTitle"
                text: "Add Switch"
                color: "#f4f6f8"
                font.pixelSize: 26
                font.bold: true
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                FeedbackCheckBox {
                    id: commandControlSwitch
                    enabled: !root.addingAsc2Switch
                    checked: enabled && root.addCommandControl
                    Accessible.name: "Lionel Command Control Switch"
                    onToggled: root.addCommandControl = checked
                }
                Label {
                    Layout.fillWidth: true
                    text: "Lionel Command Control Switch"
                    color: "#f4f6f8"
                    font.pixelSize: 20
                    font.bold: true

                    opacity: commandControlSwitch.enabled ? 1 : 0.5
                    TapHandler {
                        id: commandControlCaptionTap
                        property TapHaptics feedback: TapHaptics { target: commandControlCaptionTap }
                        enabled: commandControlSwitch.enabled
                        onTapped: root.addCommandControl = !root.addCommandControl
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                visible: commandControlSwitch.checked
                text: "Put the Command Control switch into PROGRAM mode before pressing Add Switch."
                color: "#f0c36a"
                font.pixelSize: 18
                wrapMode: Text.WordWrap
            }
            Label {
                text: "TMCC ID (1-98)"
                font.pixelSize: 16
                color: "#aeb5bf"
            }
            IdentityNumberField {
                id: addSwitchId
                objectName: "addSwitchAddress"
                keypadTitle: "Switch TMCC ID"
                address: true
                validator: IntValidator { bottom: 1; top: 98 }
                Layout.fillWidth: true
                Layout.preferredHeight: addSwitchPopup.roomyEditor ? 75 : 50
                font.pixelSize: 22
                onEditingFinished: if (Qt.platform.os !== "linux") root.completeExistingSwitchIdentity()
                onKeypadAccepted: root.completeExistingSwitchIdentity()
            }
            Label {
                text: "Road Name"
                Layout.topMargin: addSwitchPopup.roomyEditor ? 12 : 0
                font.pixelSize: 16
                color: "#aeb5bf"
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TouchSearchField {
                    popupOwner: root
                    id: addRoadName
                    enabled: !controller.editBusy
                    objectName: "addSwitchRoadName"
                    titleCaseEnabled: true
                    Layout.minimumWidth: 0
                    keyboardTitle: "Road Name"
                    Layout.fillWidth: true
                    Layout.preferredHeight: addSwitchPopup.roomyEditor ? 75 : 50
                    maximumLength: 31
                    font.pixelSize: 22
                }
                TitleCaseButton {
                    field: addRoadName
                    font.pixelSize: 24
                    Layout.preferredHeight: addRoadName.Layout.preferredHeight
                }
            }
            Label {
                text: "Road Number"
                Layout.topMargin: addSwitchPopup.roomyEditor ? 12 : 0
                font.pixelSize: 16
                color: "#aeb5bf"
            }
            IdentityNumberField {
                id: addRoadNumber
                    enabled: !controller.editBusy
                objectName: "addSwitchRoadNumber"
                keypadTitle: "Road Number"
                onTextEdited: root.populatedSwitchNumber = ""
                onKeypadAccepted: root.populatedSwitchNumber = ""
                Layout.fillWidth: true
                Layout.preferredHeight: addSwitchPopup.roomyEditor ? 75 : 50
                font.pixelSize: 22
            }
            Label {
                id: addError
                Layout.fillWidth: true
                visible: text.length > 0
                color: "#ff7777"
                font.pixelSize: 16
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.topMargin: metrics.footerOffset(implicitHeight, parent.spacing)
                Layout.fillWidth: true
                spacing: 10
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: metrics.footerActionHeight(22)
                    text: "Cancel"
                    font.pixelSize: 22
                    onClicked: addSwitchPopup.close()
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: metrics.footerActionHeight(22)
                    id: asc2Save
                    text: root.addingAsc2Switch ? "Save" : "Add Switch"
                    font.pixelSize: 22
                    font.bold: true
                    activateOnRelease: true
                    enabled: addSwitchId.acceptableInput && (root.addingAsc2Switch
                             ? (addRoadNumber.text.trim().length === 0 || addRoadNumber.acceptableInput) &&
                               (addRoadName.text.trim() !== root.addSwitchIdentity.roadName ||
                                addRoadNumber.text.trim() !== root.addSwitchIdentity.roadNumber)
                             : addRoadName.text.trim().length > 0 &&
                               addRoadNumber.acceptableInput && addRoadNumber.text.trim().length > 0)
                    onClicked: root.submitAddSwitch(false)
                }
            }
        }
    }

    Popup {
        id: overwriteSwitchPopup
        PanePopupScope { popup: overwriteSwitchPopup; owner: root }
        x: Math.max(0, (Overlay.overlay.width - width) / 2)
        y: Math.max(0, Math.min(Math.max(76, (root.height - height) / 2), root.height - height - 8))
        width: Math.min(root.width - 70, 560)
        modal: false
        focus: true
        closePolicy: Popup.NoAutoClose

        background: Rectangle {
            color: "#102858"
            radius: 14
            border.width: 1
            border.color: "#59616c"
        }

        contentItem: ColumnLayout {
            spacing: 14

            Label {
                Layout.fillWidth: true
                text: "Replace Switch " + root.pendingOverwriteSwitchId + "?"
                color: "#f4f6f8"
                font.pixelSize: 22
                font.bold: true
            }
            Label {
                Layout.fillWidth: true
                text: "A switch with this TMCC ID already exists. Continue and overwrite its configuration?"
                color: "#c8ced6"
                font.pixelSize: 14
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.topMargin: metrics.footerOffset(implicitHeight, parent.spacing)
                Layout.fillWidth: true
                spacing: 10
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: metrics.footerActionHeight(metrics.editorButtonFontSize)
                    text: "Cancel"
                    font.pixelSize: metrics.editorButtonFontSize
                    onClicked: overwriteSwitchPopup.close()
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: metrics.footerActionHeight(metrics.editorButtonFontSize)
                    text: "Replace Switch"
                    font.bold: true
                    onClicked: root.submitAddSwitch(true)
                }
            }
        }
    }

    Popup {
        id: switchEditor
        PanePopupScope { popup: switchEditor; owner: root; saveButton: switchSave; cancelButton: switchCancel }
        readonly property bool roomyEditor: Overlay.overlay.height >= 900
        objectName: "switchEditor"
        onClosed: { root.clearingSwitchId = 0; root.savingSwitchId = 0; controller.endSwitchEdit() }
        x: Math.max(0, (Overlay.overlay.width - width) / 2)
        y: Math.max(0, Math.min(Math.max(76, (root.height - height) / 2), root.height - height - 8))
        width: Math.min(root.width - 16, 540)
        modal: false
        focus: true
        closePolicy: Popup.NoAutoClose

        background: Rectangle {
            color: "#102858"
            radius: 14
            border.width: 1
            border.color: "#59616c"
        }

        contentItem: ColumnLayout {
            enabled: !controller.clearBusy
            spacing: 14

            Label {
                Layout.fillWidth: true
                text: "Edit Switch " + root.editingSwitchId
                color: "#f4f6f8"
                font.pixelSize: 29
                font.bold: true
            }

            Label {
                text: "Road Name"
                color: "#aeb5bf"
                font.pixelSize: 17
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TouchSearchField {
                    popupOwner: root
                    id: roadNameField
                            objectName: "roadNameField"
                            EditConflictTint { parent: roadNameField.background; conflicted: !!controller.editConflicts.name }
                    enabled: !controller.editBusy
                    titleCaseEnabled: true
                    Layout.minimumWidth: 0
                    keyboardTitle: "Road Name"
                    Layout.fillWidth: true
                    Layout.preferredHeight: switchEditor.roomyEditor ? 78 : 52
                    font.pixelSize: 22
                    maximumLength: 31
                    selectByMouse: true
                }
                TitleCaseButton {
                    field: roadNameField
                    Layout.preferredHeight: roadNameField.Layout.preferredHeight
                }
            }

            Label {
                text: "Road Number"
                Layout.topMargin: switchEditor.roomyEditor ? 12 : 0
                color: "#aeb5bf"
                font.pixelSize: 17
            }
            IdentityNumberField {
                id: roadNumberField
                            objectName: "roadNumberField"
                            EditConflictTint { parent: roadNumberField.background; conflicted: !!controller.editConflicts.number }
                    enabled: !controller.editBusy
                keypadTitle: "Road Number"
                Layout.fillWidth: true
                Layout.preferredHeight: switchEditor.roomyEditor ? 78 : 52
                font.pixelSize: 22
                selectByMouse: true
            }

            EditConflictNotice {
                Layout.fillWidth: true
                message: controller.editConflictMessage
                replaced: !!controller.editConflicts.record
                onReloadRequested: root.editSwitch(root.editingSwitchId)
            }
            StateInfoGrid {
                Layout.fillWidth: true
                Layout.topMargin: metrics.sectionGap
                columns: 3
                rows: {
                    root.rosterRows
                    return switchEditor.visible ? controller.lcsBoardDetails(root.editingSwitchId) : []
                }
                visible: rows.length > 0
            }

            Label {
                id: switchEditorError
                Layout.fillWidth: true
                visible: text.length > 0
                color: "#ff7777"
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: metrics.footerOffset(implicitHeight, parent.spacing)
                spacing: 14
                objectName: "switchEditorFooter"

                ClearRecordButton {
                    Layout.preferredHeight: metrics.footerActionHeight(metrics.editorButtonFontSize)
                    enabled: {
                        root.rosterRows
                        return controller.canClearRecord(root.editingSwitchId)
                    }
                    onActivated: {
                        root.clearingSwitchId = root.editingSwitchId
                        const error = controller.clearRecord(root.clearingSwitchId)
                        switchEditorError.text = error || "Clearing switch…"
                        if (error)
                            root.clearingSwitchId = 0
                    }
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: metrics.footerActionHeight(metrics.editorButtonFontSize)
                    id: switchCancel
                    text: "Cancel"
                    font.pixelSize: metrics.editorButtonFontSize
                    onClicked: switchEditor.close()
                }
                CabButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.preferredHeight: metrics.footerActionHeight(metrics.editorButtonFontSize)
                    activateOnRelease: true
                    id: switchSave
                    objectName: "switchEditorSave"
                    text: "Save"
                    font.pixelSize: metrics.editorButtonFontSize
                    font.bold: true
                    enabled: !controller.editConflictMessage && (roadNameField.text !== root.editingSwitchOriginalName ||
                             roadNumberField.text !== root.editingSwitchOriginalNumber)
                    onClicked: {
                        if (controller.editBusy) return
                        root.savingSwitchId = root.editingSwitchId
                        const error = controller.saveSwitchIdentity(root.editingSwitchId,
                                                                    roadNameField.text,
                                                                    roadNumberField.text)
                        if (error) {
                            root.savingSwitchId = 0
                            switchEditorError.text = error
                        }
                    }
                }
            }
        }
    }
    LcsConfig {
        popupOwner: root
        id: lcsConfig
        steamDeckLayout: root.deckLayout
        controller: root.lcsController
        editorTop: root.editorTop
    }

}

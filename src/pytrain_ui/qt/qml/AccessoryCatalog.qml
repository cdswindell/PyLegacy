import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RosterPanel {
    id: root
    readonly property Item inputRoster: listView
    readonly property var controllerRow: rosterFocus.targetFor(rosterRows)
    RosterFocus { id: rosterFocus; view: listView; rows: root.rosterRows; scope: "ACC"; category: root.typeFilter }
    readonly property bool searchSortOpen: deckSearchSort.visible
    readonly property bool controllerPopupOpen: searchSortOpen || tmccKeypad.visible || searchField.keyboardOpen || rosterOptions.optionsOpen

    function controllerClosePopup() {
        if (searchField.keyboardOpen) searchField.closeTouchKeyboard()
        else if (tmccKeypad.visible) tmccKeypad.close()
        else if (deckSearchSort.visible) deckSearchSort.close()
        else if (rosterOptions.optionsOpen) rosterOptions.closeOptions()
        else return false
        return true
    }
    property bool deckLayout: false
    property bool compactRows: deckLayout || Qt.platform.os === "linux"
    property string informationTitle: ""
    property string informationIdentity: ""
    readonly property string deckObjectPrefix: "deckAccessoryRoster"
    readonly property bool hasSearch: directTmccId > 0 || root.searchText.trim().length > 0
    readonly property string sortCaption: root.sortMode === "NAME" ? "Name" : root.sortMode === "ROAD" ? "Road #" : "TMCC ID"

    function openSearchSort() {
        if (deckLayout) {
            rosterOptions.closeOptions()
            deckSearchSort.open()
        }
    }

    function clearSearch() {
        directTmccId = 0
        searchText = ""
        searchField.clear()
    }

    onDeckLayoutChanged: if (!deckLayout) {
        deckSearchSort.close()
        tmccKeypad.close()
        searchField.closeTouchKeyboard()
    }
    onVisibleChanged: if (!visible) {
        deckSearchSort.close()
        momentaryPreviews = ({})
    }

    readonly property real editorTop: pageLayout.y + pageAllStop.parent.y + pageAllStop.y + pageAllStop.height + 8

    property var controller
    readonly property var rowPreferences: typeof rowHeightPreferences === "undefined" ? null : rowHeightPreferences
    readonly property string rowSize: rowPreferences ? rowPreferences.preferredSize : "small"
    readonly property bool largeRows: rowSize === "large"
    readonly property int rowSizeIndex: rowSize === "large" ? 2 : 0
    readonly property real rowScale: 1 + 0.25 * rowSizeIndex
    property var lcsConfig: null
    property string searchText: ""
    property int directTmccId: 0
    property string sortMode: "TMCC"
    property string typeFilter: "ALL"
    readonly property string detectedFilterKinds: {
        const kinds = new Set(eligibleRows().map(row => row.kind))
        return ["OPERATING", "BPC2", "ASC2", "AMC2", "SENSOR", "TMCC"].filter(kind => kinds.has(kind)).join(",")
    }
    readonly property var typeFilters: {
        const kinds = new Set(detectedFilterKinds.split(","))
        return [
            {key: "ALL", label: "All"},
            {key: "OPERATING", label: "Operating"},
            {key: "BPC2", label: "Track Power", subLabel: "BPC2"},
            {key: "ASC2", label: "Accessory", subLabel: "ASC2"},
            {key: "AMC2", label: "Motors", subLabel: "AMC2"},
            {key: "SENSOR", label: "Sensor", subLabel: "IRDA"},
            {key: "TMCC", label: "TMCC"}
        ].filter(filter => filter.key === "ALL" ? detectedFilterKinds.length > 0 :
            kinds.has(filter.key)).map(filter => Object.assign({}, filter, {
                subLabelColor: root.controller.rows.find(row => row.kind === filter.key)?.categoryAccent || ""
            }))
    }
    onTypeFiltersChanged: {
        if (!typeFilters.some(filter => filter.key === typeFilter))
            typeFilter = "ALL"
    }
    property bool showUnnamedAccessories: false
    readonly property bool compact: height < 850
    property int activeQuickActions: 0
    property int powerFeedbackRevision: 0
    property var momentaryPreviews: ({})
    // These are already-captured presentation rows, never live hardware/state reads.
    readonly property var reportedPowerByKey: {
        const result = {}
        for (const entry of root.controller ? root.controller.rows : []) {
            const actions = entry.quickActions || []
            result[entry.key] = actions.some(action => action.key === "ON" && action.selected) ? "on"
                : actions.some(action => action.key === "OFF" && action.selected) ? "off" : "unknown"
        }
        return result
    }
    onReportedPowerByKeyChanged: {
        ++powerFeedbackRevision
        reconcileMomentaryPreviews()
    }

    function powerStateFor(key) {
        const preview = momentaryPreviews[key]
        return preview ? (preview.active ? "on" : "off") : reportedPowerByKey[key] || "unknown"
    }
    function previewMomentary(key, owner, active) {
        const previous = momentaryPreviews[key]
        if (!visible || !Object.prototype.hasOwnProperty.call(reportedPowerByKey, key)
            || (!active && (!previous || previous.owner !== owner))) return
        const next = Object.assign({}, momentaryPreviews)
        next[key] = {owner: owner, active: active,
            sawOn: !!previous?.sawOn || reportedPowerByKey[key] === "on",
            releasedRevision: active ? -1 : powerFeedbackRevision,
            expiresAt: active ? 0 : Date.now() + 1500}
        momentaryPreviews = next
    }
    function clearPendingMomentary(key) {
        if (!momentaryPreviews[key] || momentaryPreviews[key].active) return
        const next = Object.assign({}, momentaryPreviews)
        delete next[key]
        momentaryPreviews = next
    }
    function reconcileMomentaryPreviews() {
        const next = {}
        let changed = false
        for (const key of Object.keys(momentaryPreviews || {})) {
            const preview = momentaryPreviews[key]
            const reported = reportedPowerByKey[key]
            const sawOn = preview.sawOn || reported === "on"
            if (reported === undefined || (!preview.active && sawOn && reported === "off"
                && powerFeedbackRevision > preview.releasedRevision)) {
                changed = true
                continue
            }
            next[key] = sawOn === preview.sawOn ? preview : Object.assign({}, preview, {sawOn: sawOn})
            changed = changed || sawOn !== preview.sawOn
        }
        if (changed) momentaryPreviews = next
    }
    Timer {
        interval: 100
        repeat: true
        running: Object.values(root.momentaryPreviews).some(preview => !preview.active)
        onTriggered: {
            const next = Object.assign({}, root.momentaryPreviews)
            let changed = false
            for (const key of Object.keys(next)) {
                if (!next[key].active && Date.now() >= next[key].expiresAt) {
                    delete next[key]
                    changed = true
                }
            }
            if (changed) root.momentaryPreviews = next
        }
    }
    readonly property var rosterRows: visibleRows()
    readonly property bool optionsOpen: rosterOptions.optionsOpen
    function openOptions() { rosterOptions.openOptions() }
    function closeOptions() { rosterOptions.closeOptions() }
    onRosterRowsChanged: {
        if (listView && activeQuickActions === 0)
            listView.refreshRows()
    }
    onActiveQuickActionsChanged: {
        if (listView && activeQuickActions === 0)
            listView.refreshRows()
    }

    signal accessoryRequested(string key)
    signal infoRequested(string key)
    signal editRequested(int tmccId, string kind)
    signal addRequested()
    signal lcsRequested()
    signal cabMenuRequested()

    function openTmccKeypad() {
        tmccKeypad.openFor(root.searchText)
    }

    function openLcsConfiguration() {
        if (!root.lcsConfig) return
        const row = controllerRow
        if (row.primaryTmccId && row.lcsAssociations)
            lcsConfig.openForAddress(row.primaryTmccId, "ACC", row.kind, row.tmccIds)
        else lcsConfig.open()
    }

    function openDirectControl(tmccId) {
        const rows = root.controller ? root.controller.rows : []
        // Prefer the configured controls over a generic row at the same address.
        const control = rows.find(row => row.primaryTmccId === tmccId && row.kind === "OPERATING")
            ?? rows.find(row => row.primaryTmccId === tmccId &&
                (row.kind === "AMC2" || row.kind === "SENSOR" || row.kind === "TMCC" || row.uncoupler))
        if (!control)
            return false

        root.directTmccId = 0
        root.searchText = ""
        searchField.clear()
        tmccKeypad.close()
        deckSearchSort.close()
        root.accessoryRequested(control.key)
        return true
    }

    function selectTmccId(tmccId, fromSearch, reportMissing = true) {
        if (root.openDirectControl(tmccId))
            return

        const rows = root.controller ? root.controller.rows : []
        if (!rows.some(row => row.primaryTmccId === tmccId || row.tmccIds.includes(tmccId))) {
            if (!reportMissing)
                return
            if (fromSearch) tmccKeypad.openFor(searchField.text)
            tmccKeypad.errorText = "No accessory with TMCC ID " + tmccId + "."
            return
        }
        root.typeFilter = "ALL"
        root.directTmccId = tmccId
        root.searchText = String(tmccId)
        deckSearchSort.close()
        tmccKeypad.close()
    }

    function rosterRowHeight(row) {
        if (root.largeRows) return 156
        if (root.compactRows)
            return (row.kind === "TMCC" ? [62, 86, 112] : [76, 94, 116])[root.rowSizeIndex]
        const baseHeight = !row.uncoupler && (row.kind === "ASC2" || row.kind === "BPC2") ? 146 : 112
        return Math.ceil(baseHeight * rowScale)
    }

    function restoreRosterPosition(key) {
        const target = controller.rows.find(row => row.key === key)
        if (!target || !visible)
            return
        if (!rosterRows.some(row => row.key === key)) {
            directTmccId = 0
            searchText = ""
            searchField.clear()
            typeFilter = "ALL"
            if (!target.userDefined)
                showUnnamedAccessories = true
        }

        listView.refreshRows()
        const index = listView.model.findIndex(row => row.key === key)
        if (index < 0)
            return

        // Reserve only the extra space needed to top-align a row near the end.
        const tail = listView.model.slice(index)
        const tailHeight = tail.reduce((height, row) => height + rosterRowHeight(row), 0)
            + (tail.length - 1) * listView.spacing
        listView.returnSpace = Math.max(0, listView.height - tailHeight)
        listView.currentIndex = index
        listView.forceLayout()
        listView.positionViewAtIndex(index, ListView.Beginning)
    }

    function showRoster() {
        cancelTransientPanels()
        listView.returnSpace = 0
        directTmccId = 0
        searchText = ""
        searchField.clear()
        typeFilter = "ALL"
        listView.positionViewAtBeginning()
    }

    function cancelTransientPanels() {
        deckSearchSort.close()
        rosterOptions.closeOptions()
        tmccKeypad.close()
        searchField.closeTouchKeyboard()
        if (lcsConfig) lcsConfig.close()
    }

    radius: 10

    function compareRoadNumbers(a, b) {
        var an = Number(a)
        var bn = Number(b)
        var aNumeric = a.length > 0 && !isNaN(an)
        var bNumeric = b.length > 0 && !isNaN(bn)
        if (aNumeric && bNumeric)
            return an - bn
        return a.toLowerCase().localeCompare(b.toLowerCase())
    }

    function eligibleRows() {
        if (!controller)
            return []
        var needle = searchText.trim().toLowerCase()
        return controller.rows.filter(function(row) {
            if (root.directTmccId > 0)
                return row.tmccIds.indexOf(root.directTmccId) >= 0
            if (!root.showUnnamedAccessories && !row.userDefined)
                return false
            if (!needle)
                return true
            return row.roadName.toLowerCase().indexOf(needle) >= 0 ||
                   row.roadNumber.toLowerCase().indexOf(needle) >= 0 ||
                   row.tmccIds.some(id => String(id).indexOf(needle) >= 0) ||
                   row.lcsAssociations.toLowerCase().indexOf(needle) >= 0 ||
                   (row.componentNames || "").toLowerCase().indexOf(needle) >= 0
        })
    }

    function visibleRows() {
        var rows = eligibleRows().filter(row => typeFilter === "ALL" || typeFilter === row.kind)
        rows.sort(function(a, b) {
            if (root.typeFilter === "ALL") {
                const aOperating = a.kind === "OPERATING"
                const bOperating = b.kind === "OPERATING"
                if (aOperating !== bOperating)
                    return aOperating ? -1 : 1
                if (aOperating) {
                    const nameOrder = a.roadName.toLowerCase().localeCompare(b.roadName.toLowerCase())
                    return nameOrder || a.primaryTmccId - b.primaryTmccId
                }
            }
            if (sortMode === "TMCC") {
                var idResult = a.primaryTmccId - b.primaryTmccId
                if (idResult !== 0)
                    return idResult
                return a.roadName.toLowerCase().localeCompare(b.roadName.toLowerCase())
            }
            if (sortMode === "ROAD") {
                var result = root.compareRoadNumbers(a.roadNumber, b.roadNumber)
                if (result !== 0)
                    return result
            }
            var result = a.roadName.toLowerCase().localeCompare(b.roadName.toLowerCase())
            return result !== 0 ? result : a.primaryTmccId - b.primaryTmccId
        })
        return rows
    }

    component ChoiceButton: CabButton {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0
        Layout.preferredHeight: pageAllStop.height
        font.pixelSize: pageAllStop.font.pixelSize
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
                ChoiceButton {
                    text: "Add…"
                    beveled: true
                    enabled: !lcsConfig || !lcsConfig.visible
                    onClicked: root.addRequested()
                }
                ChoiceButton {
                    objectName: "accessoryLcsButton"
                    text: "LCS…"
                    beveled: true
                    enabled: !lcsConfig || !lcsConfig.visible
                    onClicked: root.lcsRequested()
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
                searchText: root.directTmccId > 0 ? "TMCC ID " + root.directTmccId : root.searchText.trim()
                onSearchRequested: root.openSearchSort()
                onClearRequested: root.clearSearch()
                compact: root.compactHeader
                identity: root.informationIdentity || (root.deckLayout
                    ? root.rosterRows.length + (root.rosterRows.length === 1 ? " match" : " matches") : "")
                title: root.informationTitle || "Accessories"
                onActivated: root.cabMenuRequested()
            }
            RosterSearchSortKey {
                id: deckToolsKey
                objectPrefix: root.deckObjectPrefix
                visible: root.deckLayout
                Layout.preferredWidth: pageAllStop.width
                Layout.minimumWidth: pageAllStop.width
                Layout.preferredHeight: pageAllStop.height
                sortCaption: root.sortCaption
                onClicked: root.openSearchSort()
            }
            AllStopButton { id: pageAllStop; compact: root.compactHeader; onClicked: root.controller.halt() }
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
                    text: root.searchText
                    onTextEdited: { root.directTmccId = 0; root.searchText = text }
                    onTouchKeyboardFinished: if (/^[0-9]+$/.test(text)) root.selectTmccId(Number(text), true, false)
                    onAccepted: if (/^[0-9]+$/.test(text) && Number(text) > 0 && Number(text) <= 98) root.selectTmccId(Number(text), true)
                }
                RosterBackspaceButton { field: searchField }
                KeypadButton {
                    Layout.preferredWidth: 84
                    Layout.preferredHeight: 84
                    onClicked: root.openTmccKeypad()
                }
                RosterSetButton {
                    entryText: searchField.text
                    maximumId: 98
                    onClicked: root.selectTmccId(Number(searchField.text), true)
                }
            }
            RosterSortBar {
                parent: root.deckLayout ? deckSearchSort.sortSlot : inlineSortSlot
                objectName: root.deckObjectPrefix + "SortControls"
                roster: listView
                compact: root.compact
                keys: ["TMCC", "NAME", "ROAD"]
                selectedKey: root.sortMode
                onSelected: key => root.sortMode = key
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: root.compactTabs ? 4 : 8
            RosterFilterTabs {
                id: rosterFilters
                objectName: "accessoryFilterTabs"
                compact: root.compactTabs
                visible: root.typeFilters.length > 0
                selectedKey: root.typeFilter
                model: root.typeFilters
                onSelected: key => root.typeFilter = key
            }
            Item { Layout.fillWidth: true; visible: root.typeFilters.length === 0 }
            RosterOptionsTab {
                id: rosterOptions
                filterTabs: rosterFilters
                roster: listView
                objectPrefix: "accessory"
                compact: root.compactTabs
                preferences: root.rowPreferences
                showUnnamed: root.showUnnamedAccessories
                onShowUnnamedToggled: checked => root.showUnnamedAccessories = checked
            }
        }
        ListView {
            id: listView
            Layout.topMargin: -5
            enabled: (!lcsConfig || !lcsConfig.visible) && !rosterOptions.optionsOpen
            opacity: enabled ? 1 : 0.42
            objectName: "accessoryRoster"
            property real returnSpace: 0
            footer: Item { height: listView.returnSpace }
            Layout.leftMargin: -root.rowEdgeExpansion
            Layout.rightMargin: Layout.leftMargin
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            spacing: 6
            boundsBehavior: Flickable.StopAtBounds
            flickDeceleration: 1800
            // Refresh after the release click so command feedback cannot replace its delegate mid-gesture.
            function refreshRows() {
                const rows = root.rosterRows
                if (model === rows)
                    return

                // Feedback replaces the array model; retain the controller target by identity.
                const selectedKey = rosterFocus.beginUpdate()
                const previousY = contentY
                // The top of the viewport may fall in the gap between delegates.
                let index = indexAt(width / 2, contentY)
                if (index < 0)
                    index = indexAt(width / 2, contentY + spacing)
                const item = itemAtIndex(index)
                const offset = item ? contentY - item.y : 0
                const anchorIndex = item ? rows.findIndex(entry => entry.key === item.modelData.key) : -1

                model = rows
                const retainedFocus = rosterFocus.finishUpdate(selectedKey, rows)
                forceLayout()
                if (!retainedFocus) return
                if (anchorIndex >= 0) {
                    positionViewAtIndex(anchorIndex, ListView.Beginning)
                    forceLayout()
                    const anchor = itemAtIndex(anchorIndex)
                    if (anchor) {
                        const bottom = originY + Math.max(0, contentHeight - height)
                        contentY = Math.min(bottom, Math.max(originY, anchor.y + offset))
                    }
                } else {
                    const bottom = originY + Math.max(0, contentHeight - height)
                    contentY = Math.min(bottom, Math.max(originY, previousY))
                }
            }
            Component.onCompleted: refreshRows()

            ScrollBar.vertical: ListScrollBar { id: rosterScrollBar; hideWhenNotNeeded: root.deckLayout; gutterGap: root.compactRows ? 2 : 6 }

            delegate: Rectangle {
                id: row
                required property var modelData
                objectName: "accessoryRosterRow-" + modelData.key
                readonly property bool controllerHighlighted: ListView.isCurrentItem
                width: listView.width - rosterScrollBar.gutterWidth
                readonly property real contentInset: root.compactRows
                    ? (modelData.kind === "TMCC" && root.rowSizeIndex === 0 ? 3 : 7 + 4 * root.rowSizeIndex) : 12
                height: root.largeRows ? 156 : Math.max(root.rosterRowHeight(modelData),
                    root.compactRows || modelData.kind === "SENSOR" ? rowContent.implicitHeight + 2 * contentInset : 0)
                radius: 8
                readonly property bool statefulAccessory: modelData.kind === "BPC2" || modelData.kind === "ASC2"
                readonly property bool stateOn: statefulAccessory && root.powerStateFor(modelData.key) === "on"
                readonly property bool stateOff: statefulAccessory && root.powerStateFor(modelData.key) === "off"
                color: statefulAccessory ? (stateOn ? "#264c40" : stateOff ? "#51442f" : "#27343f")
                    : tapHandler.pressed || quickActionTap.pressed ? "#354150" : "#23303d"
                border.width: controllerHighlighted ? 3 : 1
                border.color: controllerHighlighted ? "#55c7ff" : statefulAccessory ? (stateOn ? "#567d69" : stateOff ? "#8b7652" : "#5b6c7d") : "#4b5664"
                property int heldAddress: 0
                readonly property bool canHold: modelData.kind === "ASC2" &&
                    modelData.quickActions.some(action => action.key === "HOLD" && action.enabled !== false)

                readonly property bool quickActionsAvailable: !modelData.uncoupler &&
                    (modelData.kind === "ASC2" || modelData.kind === "BPC2")
                readonly property Item actionPanel: root.largeRows && largeContent.item
                    ? largeContent.item.actionPanel : quickActionsAvailable ? quickActions : tmccEdit

                function acceptsBodyTap(position) {
                    return !actionPanel.visible || !actionPanel.contains(actionPanel.mapFromItem(row, position))
                }

                function beginHold() {
                    if (!canHold || heldAddress ||
                        !quickActionTap.acceptsTap(quickActionTap.point.position))
                        return
                    rosterFocus.selectRow(modelData)
                    heldAddress = modelData.primaryTmccId
                    root.previewMomentary(modelData.key, row, true)
                    ++root.activeQuickActions
                    root.controller.holdQuickAction(heldAddress, true)
                }

                EmergencyStopGuard { control: row }
                function cancelInteraction() { releaseHold() }
                function releaseHold() {
                    if (!heldAddress)
                        return
                    const address = heldAddress
                    heldAddress = 0
                    root.previewMomentary(modelData.key, row, false)
                    root.controller.holdQuickAction(address, false)
                    Qt.callLater(() => --root.activeQuickActions)
                }

                onEnabledChanged: if (!enabled) releaseHold()
                onVisibleChanged: if (!visible) releaseHold()
                Component.onDestruction: releaseHold()

                Loader {
                    id: largeContent
                    anchors.fill: parent
                    active: root.largeRows
                    sourceComponent: AccessoryLargeRosterRow {
                        entry: row.modelData
                        controller: root.controller
                        heldAddress: row.heldAddress
                        holdActive: root.momentaryPreviews[row.modelData.key]?.active === true
                        stateOn: row.stateOn
                        stateOff: row.stateOff
                        onMomentaryChanged: (owner, active) => root.previewMomentary(row.modelData.key, owner, active)
                        onActionAccepted: rosterFocus.selectRow(row.modelData)
                        onPowerActionTriggered: root.clearPendingMomentary(row.modelData.key)
                        onAccessoryRequested: key => { rosterFocus.selectRow(row.modelData); root.accessoryRequested(key) }
                        onInfoRequested: key => { rosterFocus.selectRow(row.modelData); root.infoRequested(key) }
                        onEditRequested: (tmccId, kind) => { rosterFocus.selectRow(row.modelData); root.editRequested(tmccId, kind) }
                        onAccessoryPressChanged: active => {
                            if (active) ++root.activeQuickActions
                            else Qt.callLater(() => --root.activeQuickActions)
                        }
                    }
                }
                ColumnLayout {
                    id: rowContent
                    visible: !root.largeRows
                    anchors.fill: parent
                    anchors.margins: row.contentInset
                    spacing: root.compactRows ? 4 : 8
                    RowLayout {
                        id: identityRow
                        objectName: "accessoryIdentityRow"
                        Layout.fillWidth: true
                        spacing: root.compactRows ? 8 : 10
                        RosterIdBadge {
                            id: accessoryBadge
                            objectName: "accessoryIdBadge"
                            readonly property string kind: row.modelData.kind
                            border.color: row.modelData.categoryAccent || "#596574"
                            border.width: 2
                            Layout.preferredWidth: implicitWidth
                            Layout.preferredHeight: root.compactRows
                                ? (root.rowSizeIndex > 0 ? 64 : kind === "TMCC" ? 56 : 58) : 54 * root.rowScale
                            roadNumber: row.modelData.roadNumber || ""
                            abbreviation: kind === "OPERATING" ? "OP" : kind === "TMCC" ? "ACC" :
                                          kind === "SENSOR" ? "IRDA" : kind
                            tmccId: row.modelData.primaryTmccId
                        }
                        Rectangle {
                            objectName: "accessoryRosterArtworkTile"
                            visible: root.compactRows ? row.modelData.kind === "OPERATING"
                                : row.modelData.imageSource.length > 0
                            Layout.preferredWidth: visible ? (root.compactRows
                                ? Math.round(accessoryBadge.width * 1.6) : 68 + 8 * root.rowSizeIndex) : 0
                            Layout.minimumWidth: root.compactRows && visible ? Layout.preferredWidth : 0
                            Layout.preferredHeight: root.compactRows ? accessoryBadge.height : 54 * root.rowScale
                            color: root.compactRows ? "#ffffff" : "transparent"
                            radius: root.compactRows ? 3 : 0
                            border.width: root.compactRows ? 1 : 0
                            border.color: "#b8c7d4"
                            Image {
                                objectName: "accessoryRosterArtwork"
                                anchors.fill: parent
                                anchors.margins: root.compactRows ? 4 : 0
                                visible: row.modelData.imageSource.length > 0
                                source: visible ? row.modelData.imageSource : ""
                                fillMode: Image.PreserveAspectFit
                                horizontalAlignment: Image.AlignHCenter
                                verticalAlignment: Image.AlignVCenter
                                asynchronous: true
                            }
                        }
                        ColumnLayout {
                            id: identityText
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 2
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                MarqueeLabel {
                                    objectName: "accessoryRoadNameLabel"
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    text: row.modelData.roadName
                                    color: "#f4f6f8"
                                    font.pixelSize: root.compactRows ? 20 : 28 + 4 * root.rowSizeIndex
                                    font.bold: false
                                }
                            }
                            Label {
                                objectName: "accessoryAssociations"
                                Layout.fillWidth: true
                                visible: !!text && row.modelData.kind !== "AMC2" && !(root.compactRows && root.rowSizeIndex === 0 && row.modelData.kind === "OPERATING")
                                text: root.compactRows && row.modelData.kind === "SENSOR"
                                    ? row.modelData.sensorOption || "Not configured" : row.modelData.lcsAssociations
                                color: "#b8c0ca"
                                font.pixelSize: root.compactRows ? (row.modelData.kind === "SENSOR" ? 16 : 14) : 20 + 2 * root.rowSizeIndex
                                wrapMode: root.compactRows && row.modelData.kind === "SENSOR" ? Text.WordWrap : Text.NoWrap
                                maximumLineCount: root.compactRows ? 2 : 1
                                elide: Text.ElideRight
                            }
                        }
                        RosterEditButton {
                            id: tmccEdit
                            objectName: "tmccAccessoryEditButton"
                            visible: row.modelData.kind === "TMCC"
                            Layout.minimumWidth: 70
                            Layout.preferredWidth: root.compactRows ? 70 : 124
                            Layout.minimumHeight: root.compactRows ? 56 : 0
                            Layout.preferredHeight: root.compactRows ? 56 : 60 * root.rowScale
                            onClicked: { rosterFocus.selectRow(row.modelData); root.infoRequested(row.modelData.key) }
                        }
                        Label { visible: !quickActions.visible; text: "›"; color: "#8fc9ef"; font.pixelSize: root.compactRows ? 28 : 42 }
                    }
                    RowLayout {
                        id: quickActions
                        objectName: "accessoryQuickActions"
                        parent: root.compactRows ? identityRow : rowContent
                        Layout.fillWidth: !root.compactRows
                        Layout.minimumWidth: root.compactRows ? implicitWidth : 0
                        visible: row.quickActionsAvailable
                        spacing: root.compactRows ? 10 : 12
                        Repeater {
                            model: row.modelData.quickActions
                            AccessoryActionButton {
                                id: actionKey
                                required property var modelData
                                onHeldAddressChanged: root.previewMomentary(row.modelData.key, actionKey, heldAddress !== 0)
                                Connections {
                                    target: actionKey
                                    function onClicked() {
                                        rosterFocus.selectRow(row.modelData)
                                        if (actionKey.action !== "HOLD") root.clearPendingMomentary(row.modelData.key)
                                    }
                                }
                                controller: root.controller
                                tmccId: row.modelData.primaryTmccId
                                deviceKind: row.modelData.kind
                                action: modelData.key
                                feedbackPressed: modelData.key === "HOLD" &&
                                    root.momentaryPreviews[row.modelData.key]?.active === true
                                onAccessoryPressChanged: active => {
                                    if (active)
                                        ++root.activeQuickActions
                                    else
                                        Qt.callLater(() => --root.activeQuickActions)
                                }
                                compact: root.compactRows
                                Layout.fillWidth: !root.compactRows
                                Layout.minimumWidth: root.compactRows ? 70 : 0
                                Layout.preferredWidth: root.compactRows ? Layout.minimumWidth : 102
                                Layout.minimumHeight: root.compactRows ? 56 : 0
                                Layout.preferredHeight: root.compactRows ? 56 : 60 * root.rowScale
                                text: modelData.label
                                Accessible.name: modelData.label
                                font.pixelSize: root.compactRows ? 16 : 23 + 2 * root.rowSizeIndex
                                font.bold: true
                                selected: modelData.key === "ON" ? row.stateOn : modelData.key === "OFF" ? row.stateOff
                                    : modelData.selected || row.heldAddress !== 0 || actionKey.feedbackPressed
                                enabled: modelData.enabled === undefined || modelData.enabled
                            }
                        }
                        RosterEditButton {
                            objectName: "accessoryEditButton"
                            Layout.fillWidth: !root.compactRows
                            Layout.minimumWidth: 70
                            Layout.preferredWidth: root.compactRows ? 70 : 124
                            Layout.minimumHeight: root.compactRows ? 56 : 0
                            Layout.preferredHeight: root.compactRows ? 56 : 60 * root.rowScale
                            onClicked: { rosterFocus.selectRow(row.modelData); root.editRequested(row.modelData.primaryTmccId, row.modelData.kind) }
                        }
                    }
                    Label {
                        objectName: "accessoryStateSummary"
                        parent: root.compactRows ? identityText : rowContent
                        Layout.fillWidth: true
                        visible: !row.quickActionsAvailable && row.modelData.kind !== "AMC2" && !!text
                        text: root.compactRows && row.modelData.kind === "SENSOR"
                            ? row.modelData.sensorActivity || "" : row.modelData.stateSummary
                        color: "#8fc9ef"
                        font.pixelSize: root.compactRows ? 16 : 22 + 2 * root.rowSizeIndex
                        wrapMode: root.compactRows || row.modelData.kind === "SENSOR" ? Text.WordWrap : Text.NoWrap
                        maximumLineCount: root.compactRows || row.modelData.kind === "SENSOR" ? 2 : 1
                        elide: Text.ElideRight
                    }
                }
                TapHandler {
                    id: tapHandler
                    property TapHaptics feedback: TapHaptics {
                        target: tapHandler
                        acceptsTap: row.acceptsBodyTap
                    }
                    enabled: !row.quickActionsAvailable
                    gesturePolicy: TapHandler.DragThreshold
                    onTapped: point => {
                        if (row.acceptsBodyTap(point.position)) {
                            rosterFocus.selectRow(row.modelData)
                            root.accessoryRequested(row.modelData.key)
                        }
                    }
                }
                ControlTapHandler {
                    id: quickActionTap
                    hapticsEnabled: true
                    enabled: row.quickActionsAvailable && !listView.moving
                    acceptsTap: row.acceptsBodyTap
                    holdEnabled: row.canHold
                    longPressThreshold: 0.55
                    onHeldGesture: row.beginHold()
                    onPressedChanged: if (!pressed) row.releaseHold()
                    onCanceled: row.releaseHold()
                    onEnabledChanged: if (!enabled) row.releaseHold()
                    onTapAccepted: rosterFocus.selectRow(row.modelData)
                    onTappedTwice: {
                        root.clearPendingMomentary(row.modelData.key)
                        const actions = row.modelData.quickActions
                        const supports = key => actions.some(action => action.key === key && action.enabled !== false)
                        if (supports("ON") && supports("OFF"))
                            root.controller.toggleQuickAction(row.modelData.primaryTmccId, row.modelData.kind)
                    }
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
            root.sortMode = "TMCC"
            root.typeFilter = "ALL"
        }
    }

    TmccKeypad {
        popupOwner: root
        id: tmccKeypad
        boundsItem: root
        deckLayout: root.deckLayout
        title: "Accessory TMCC ID"
        onSubmitted: function(tmccId) { root.selectTmccId(tmccId, false) }
    }

}

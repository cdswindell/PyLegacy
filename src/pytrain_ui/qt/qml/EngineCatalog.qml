import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RosterPanel {
    id: root
    readonly property Item inputRoster: listView
    readonly property var controllerRow: rosterFocus.targetFor(rosterRows)
    RosterFocus { id: rosterFocus; view: listView; rows: root.rosterRows; scope: root.scope; category: root.scope + ":" + root.typeFilter }
    property bool deckLayout: false
    property string informationTitle: ""
    property string informationIdentity: ""
    readonly property real editorTop: engineRosterLayout.y + rosterHeader.y + rosterHeader.height + 8
    readonly property bool searchSortOpen: deckSearchSort.visible
    readonly property bool controllerPopupOpen: searchSortOpen || tmccKeypad.visible || searchField.keyboardOpen

    function controllerClosePopup() {
        if (searchField.keyboardOpen) searchField.closeTouchKeyboard()
        else if (tmccKeypad.visible) tmccKeypad.close()
        else if (deckSearchSort.visible) deckSearchSort.close()
        else return false
        return true
    }
    readonly property bool hasSearch: directTmccId > 0 || searchText.trim().length > 0
    readonly property string sortCaption: sortMode === "name" ? "Name" : sortMode === "road" ? "Road #" : "TMCC ID"

    function openSearchSort() {
        if (deckLayout)
            deckSearchSort.open()
    }

    function clearSearch() {
        directTmccId = 0
        searchText = ""
    }

    onDeckLayoutChanged: if (!deckLayout) cancelTransientPanels()
    onVisibleChanged: if (!visible) cancelTransientPanels()


    required property var cab
    required property var catalog
    required property var selection
    readonly property bool canOpenCab: cab.rememberedCabScopes.includes(scope)
    property var infoController: null
    signal cabMenuRequested()
    signal engineSelected()
    signal powerControlsRequested(string scope)
    property string keypadPreviousScope: ""
    property int keypadPreviousId: 0
    signal closeRequested()
    signal engineRequested(int tmccId)
    signal stateInfoRequested(string scope, int tmccId)

    function openTmccKeypad() {
        keypadPreviousScope = cab.scope
        keypadPreviousId = cab.tmccId
        tmccKeypad.openFor(root.searchText)
    }

    function cancelTransientPanels() {
        deckSearchSort.close()
        tmccKeypad.close()
        searchField.closeTouchKeyboard()
    }

    function requestAddress(tmccId) {
        deckSearchSort.close()
        if (scope === "ENGINE" && infoController && infoController.needsEngineRecord(tmccId))
            stateInfoRequested(scope, tmccId)
        else
            engineRequested(tmccId)
    }

    onEngineRequested: function(tmccId) {
        if (!cab.selectAddress(scope, tmccId)) {
            stateInfoRequested(scope, tmccId)
            return
        }
        if (scope === "ENGINE")
            selection.selectEngine(tmccId)
        directTmccId = 0
        searchText = ""
        engineSelected()
    }


    radius: 10

    property string sortMode: "tmcc"
    property string searchText: ""
    property int directTmccId: 0
    property string scope: "ENGINE"
    readonly property var targets: catalog ? (scope === "TRAIN" ? catalog.trains : catalog.engines) : []
    onScopeChanged: {
        searchText = ""
        directTmccId = 0
        cancelTransientPanels()
        if (rosterModel) {
            rosterModel.clear()
            syncRoster()
        }
    }
    property string engineTypeFilter: "ALL"
    property string trainTypeFilter: "ALL"
    readonly property var typeFilters: {
        const availableTypes = new Set(eligibleTargets().map(target => target.engineType))
        return availableTypes.size ? [{ key: "ALL", label: "All" }].concat(catalog
            ? catalog.typeFilters.filter(filter => availableTypes.has(filter.key)) : [])
            : []
    }
    onTypeFiltersChanged: {
        if (scope === "TRAIN" && !typeFilters.some(filter => filter.key === trainTypeFilter))
            trainTypeFilter = "ALL"
        else if (scope === "ENGINE" && !typeFilters.some(filter => filter.key === engineTypeFilter))
            engineTypeFilter = "ALL"
    }
    readonly property string typeFilter: {
        const selected = scope === "TRAIN" ? trainTypeFilter : engineTypeFilter
        return typeFilters.some(filter => filter.key === selected) ? selected : "ALL"
    }


    function compareRoadNumbers(a, b) {
        var an = Number(a)
        var bn = Number(b)
        var aNumeric = a.length > 0 && !isNaN(an)
        var bNumeric = b.length > 0 && !isNaN(bn)
        if (aNumeric && bNumeric)
            return an - bn
        return a.toLowerCase().localeCompare(b.toLowerCase())
    }

    function eligibleTargets() {
        var rows = []
        if (!catalog)
            return rows
        var needle = searchText.trim().toLowerCase()
        for (var i = 0; i < root.targets.length; ++i) {
            var engine = root.targets[i]
            if (directTmccId > 0 && engine.tmccId !== directTmccId)
                continue
            var searchable = (engine.roadName + " " + engine.roadNumber + " " + engine.tmccId + " " +
                              engine.engineType + " " + engine.engineTypeLabel).toLowerCase()
            if (directTmccId === 0 && needle.length && searchable.indexOf(needle) < 0)
                continue
            rows.push(engine)
        }
        return rows
    }

    function filteredTargets() {
        var rows = eligibleTargets().filter(engine => directTmccId > 0 || typeFilter === "ALL"
            || engine.engineType === typeFilter)
        rows.sort(function(a, b) {
            if (sortMode === "tmcc")
                return a.tmccId - b.tmccId
            if (sortMode === "road") {
                var result = root.compareRoadNumbers(a.roadNumber, b.roadNumber)
                if (result !== 0)
                    return result
            }
            var result = a.roadName.toLowerCase().localeCompare(b.roadName.toLowerCase())
            return result !== 0 ? result : a.tmccId - b.tmccId
        })
        return rows
    }

    readonly property var rosterRows: filteredTargets()
    onRosterRowsChanged: if (rosterModel) syncRoster()
    Component.onCompleted: syncRoster()
    ListModel { id: rosterModel; dynamicRoles: true }

    function syncRoster() {
        const focusedKey = rosterFocus.beginUpdate()
        // Update feedback in place so rows retain their viewport position and active gestures.
        for (let index = 0; index < rosterRows.length; ++index) {
            const nextRow = rosterRows[index]
            const key = nextRow.scope + ":" + nextRow.tmccId
            let existing = index
            while (existing < rosterModel.count && rosterModel.get(existing).targetKey !== key)
                ++existing
            if (existing === rosterModel.count)
                rosterModel.insert(index, {targetKey: key, rowData: nextRow})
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

    ColumnLayout {
        id: engineRosterLayout
        anchors.fill: parent
        anchors.margins: 12
        anchors.leftMargin: root.contentEdgeInset
        anchors.rightMargin: root.contentEdgeInset
        anchors.topMargin: root.contentTopInset
        anchors.bottomMargin: 0
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            id: rosterHeader
            readonly property real fixedHeight: root.deckLayout ? Math.max(76, root.headerHeight) : root.headerHeight
            Layout.minimumHeight: fixedHeight
            Layout.fillHeight: false
            Layout.preferredHeight: fixedHeight > 0 ? fixedHeight : -1
            Layout.maximumHeight: fixedHeight > 0 ? fixedHeight : Infinity
            spacing: 10
            CabButton {
                objectName: "rosterCabButton"
                beveled: true
                Layout.preferredWidth: pageAllStop.width
                Layout.preferredHeight: pageAllStop.height
                text: "Cab"
                enabled: root.canOpenCab
                font.pixelSize: 24
                onClicked: root.closeRequested()
            }
            RosterSearchTitle {
                Layout.leftMargin: root.deckLayout ? deckToolsKey.width + rosterHeader.spacing : 0
                compact: pageAllStop.compact
                deckLayout: root.deckLayout
                title: root.informationTitle || (root.scope === "TRAIN" ? "Trains" : "Engines")
                identity: root.informationIdentity || (root.filteredTargets().length + (root.scope === "TRAIN" ? " trains" : " engines"))
                hasSearch: root.hasSearch
                searchText: root.directTmccId > 0 ? "TMCC ID " + root.directTmccId : root.searchText.trim()
                onActivated: root.cabMenuRequested()
                onSearchRequested: root.openSearchSort()
                onClearRequested: root.clearSearch()
            }
            RosterSearchSortKey {
                id: deckToolsKey
                visible: root.deckLayout
                Layout.preferredWidth: pageAllStop.width
                Layout.minimumWidth: pageAllStop.width
                Layout.preferredHeight: pageAllStop.height
                sortCaption: root.sortCaption
                onClicked: root.openSearchSort()
            }
            AllStopButton { id: pageAllStop; compact: root.compactHeader; onClicked: cab.halt() }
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
                objectName: "engineRosterSearchControls"
                Layout.fillWidth: true
                spacing: 8
                TouchSearchField {
                    popupOwner: root
                    id: searchField
                    objectName: "engineRosterSearchField"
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
                    onAccepted: {
                        if (/^[0-9]{1,4}$/.test(text) && Number(text) > 0)
                            root.requestAddress(Number(text))
                    }
                }
                RosterBackspaceButton { field: searchField }
                KeypadButton {
                    Layout.preferredWidth: 84
                    Layout.preferredHeight: 84
                    onClicked: root.openTmccKeypad()
                }
                RosterSetButton {
                    showButton: root.scope === "ENGINE"
                    entryText: searchField.text
                    maximumId: 9999
                    onClicked: root.requestAddress(Number(searchField.text))
                }
            }

            RosterSortBar {
                parent: root.deckLayout ? deckSearchSort.sortSlot : inlineSortSlot
                objectName: "engineRosterSortControls"
                roster: listView
                compact: root.height < 850
                keys: ["tmcc", "name", "road"]
                selectedKey: root.sortMode
                onSelected: key => root.sortMode = key
            }

        }

        RosterFilterTabs {
            objectName: "engineFilterTabs"
            compact: root.compactTabs
            visible: root.typeFilters.length > 0
            selectedKey: root.typeFilter
            model: root.typeFilters
            onSelected: key => {
                if (root.scope === "TRAIN")
                    root.trainTypeFilter = key
                else
                    root.engineTypeFilter = key
            }
        }

        ListView {
            id: listView
            Layout.topMargin: -5
            objectName: "engineRoster"
            Layout.leftMargin: -root.rowEdgeExpansion
            Layout.rightMargin: Layout.leftMargin
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 6
            boundsBehavior: Flickable.StopAtBounds
            flickDeceleration: 1800
            model: rosterModel

            ScrollBar.vertical: ListScrollBar { id: rosterScrollBar; hideWhenNotNeeded: root.deckLayout; gutterGap: root.deckLayout ? 2 : 6 }

            delegate: Rectangle {
                id: row
                objectName: "engineRosterRow"
                readonly property bool controllerHighlighted: ListView.isCurrentItem
                required property var rowData
                readonly property bool activeEntry: rowData.isActive === true
                readonly property var operatingState: root.catalog && root.catalog.operatingStates
                    ? root.catalog.operatingStates[root.scope + ":" + rowData.tmccId] || ({}) : ({})
                width: listView.width - rosterScrollBar.gutterWidth
                height: root.deckLayout ? 64 : 94
                radius: 8
                color: activeEntry ? (tapHandler.pressed ? "#356451" : "#264c40")
                    : tapHandler.pressed ? "#354150" : "#23303d"
                border.width: controllerHighlighted ? 3 : 1
                border.color: controllerHighlighted ? "#55c7ff" : activeEntry ? "#567d69" : "#4b5664"

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: root.deckLayout ? 8 : 14
                    anchors.rightMargin: root.deckLayout ? 8 : 14
                    spacing: root.deckLayout ? 10 : 14
                    RosterIdBadge {
                        objectName: "engineRosterIdBadge"
                        Layout.preferredWidth: implicitWidth
                        Layout.preferredHeight: root.deckLayout ? 58 : 64
                        roadNumber: row.rowData.roadNumber || ""
                        abbreviation: root.scope === "TRAIN" ? "TRN" : "ENG"
                        tmccId: row.rowData.tmccId
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        MarqueeLabel {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            objectName: "engineRosterRoadName"
                            text: row.rowData.roadName || (root.scope === "TRAIN" ? "Train" : "Engine")
                            color: "#f3f5f7"
                            font.pixelSize: root.deckLayout ? 24 : 28
                            font.bold: false
                        }
                        Label {
                            objectName: "engineRosterSubtitle"
                            Layout.fillWidth: true
                            text: (row.operatingState.speed
                                ? "Speed " + row.operatingState.speed + " · " + row.operatingState.direction + " · " : "")
                                + row.rowData.engineTypeLabel
                                + (row.rowData.controlTypeLabel ? " · " + row.rowData.controlTypeLabel : "")
                            color: "#a9b2bd"
                            font.pixelSize: 20
                            elide: Text.ElideRight
                        }
                    }
                    Label { text: "›"; color: "#8fc9ef"; font.pixelSize: 28 }
                }

                TapHandler {
                    id: tapHandler
                    property TapHaptics feedback: TapHaptics { target: tapHandler }
                    gesturePolicy: TapHandler.DragThreshold
                    onTapped: {
                        rosterFocus.selectRow(row.rowData)
                        root.engineRequested(row.rowData.tmccId)
                    }
                }
            }
        }
    }

    RosterSearchSortPanel {
        popupOwner: root
        id: deckSearchSort
        parent: root
        headerItem: rosterHeader
        searchInput: searchField
        addressKeypad: tmccKeypad
        edgeInset: root.contentEdgeInset
        matchCount: root.filteredTargets().length
        onResetRequested: {
            root.clearSearch()
            root.sortMode = "tmcc"
            if (root.scope === "TRAIN")
                root.trainTypeFilter = "ALL"
            else
                root.engineTypeFilter = "ALL"
        }
    }

    TmccKeypad {
        popupOwner: root
        id: tmccKeypad
        boundsItem: root
        objectName: "engineTmccKeypad"
        property int programmingAddress: 0
        onClosed: programmingAddress = 0
        Connections {
            target: root.infoController
            function onActionFinished(kind, error) {
                if (kind !== "address" || !tmccKeypad.visible || !tmccKeypad.programmingAddress) return
                const address = tmccKeypad.programmingAddress
                tmccKeypad.programmingAddress = 0
                if (error) tmccKeypad.errorText = error
                else {
                    tmccKeypad.close()
                    root.requestAddress(address)
                }
            }
        }
        showPowerActions: true
        deckLayout: root.deckLayout
        powerCommand: (tmccId, startup, held) => cab.powerForAddress(root.scope, tmccId, startup, held)
        onPowerCompleted: function(tmccId, startup) {
            close()
            deckSearchSort.close()
            root.clearSearch()
            if (startup) {
                root.engineRequested(tmccId)
                root.powerControlsRequested(root.scope)
            } else {
                if (cab.scope !== root.keypadPreviousScope || cab.tmccId !== root.keypadPreviousId)
                    cab.selectAddress(root.keypadPreviousScope, root.keypadPreviousId)
                root.powerControlsRequested(root.keypadPreviousScope)
            }
        }
        title: (root.scope === "TRAIN" ? "Train" : "Engine") + " TMCC ID"
        maximumId: 9999
        showSetAddress: root.scope === "ENGINE" && !!root.infoController
        onSetAddressRequested: function(tmccId) {
            if (programmingAddress) return
            programmingAddress = tmccId
            const error = root.infoController.programEngineAddress(tmccId)
            if (error) {
                programmingAddress = 0
                errorText = error
            }
        }
        onSubmitted: function(tmccId) {
            close()
            root.requestAddress(tmccId)
        }
    }

}

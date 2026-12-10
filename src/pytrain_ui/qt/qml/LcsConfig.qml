import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: root
    property Item popupOwner: null
    PanePopupScope { popup: root; owner: root.popupOwner }

    PanelMetrics { id: metrics }
    required property var controller
    property bool steamDeckLayout: false
    property real editorTop: 72
    property bool showBoardImage: true
    objectName: "lcsDeviceManager"

    // Popup coordinates are relative to the item that owns the popup. Using
    // Overlay.overlay dimensions here mixed coordinate systems when this popup
    // was opened from another page (for example, Accessories).
    x: 16
    y: editorTop
    width: Math.max(0, (parent ? parent.width : 720) - 32)
    height: Math.max(0, (parent ? parent.height : 1280) - y - 16)
    modal: false
    focus: true
    closePolicy: Popup.NoAutoClose
    property bool showingModules: false
    property string moduleSortKey: "module"
    readonly property var rowPreferences: typeof rowHeightPreferences === "undefined" ? null : rowHeightPreferences
    readonly property int moduleRowSizeIndex: !rowPreferences ? 0
        : rowPreferences.preferredSize === "large" ? 2 : 0
    property int page: 0
    readonly property bool roomyReview: width >= 600 && height >= 900
    readonly property int reviewFooterHeight: metrics.footerActionHeight(24)
    property string configureError: ""
    property var initialAddress: null
    property var entryModules: []
    property string entryContext: ""
    property bool entryResolved: false
    property var initialModule: null
    property string originalConfiguration: ""
    readonly property string draftConfiguration: controller ? JSON.stringify([
        controller.deviceKey, controller.modeKey, baseIdField.text, controller.options
    ]) : ""
    readonly property bool hasUnsavedChanges: visible && draftConfiguration !== originalConfiguration

    property bool controllerActive: false
    property int controllerIndex: 0
    property Item controllerHighlight: null
    property var controllerUndo: null

    component ConfigurationScrollView: ScrollView {
        id: scroll
        readonly property bool overflows: contentHeight > availableHeight + 0.5
        readonly property bool moreBelow: overflows
            && contentItem.contentY < contentHeight - availableHeight - 1
        clip: true
        rightPadding: root.steamDeckLayout && overflows ? 20 : 0
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: root.steamDeckLayout && overflows ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded
        ScrollBar.vertical.width: root.steamDeckLayout ? 14 : ScrollBar.vertical.implicitWidth

        Binding {
            target: scroll.contentItem
            property: "interactive"
            when: root.steamDeckLayout
            value: scroll.overflows
            restoreMode: Binding.RestoreBindingOrValue
        }
        Binding {
            target: scroll.contentItem
            property: "boundsBehavior"
            when: root.steamDeckLayout
            value: Flickable.StopAtBounds
            restoreMode: Binding.RestoreBindingOrValue
        }
        // Support drags delivered as mouse events without replacing native touch
        // flicking, using the same mouse drag path as Admin.
        DragHandler {
            enabled: root.steamDeckLayout && scroll.overflows
            target: null
            acceptedDevices: PointerDevice.Mouse
            acceptedButtons: Qt.LeftButton
            xAxis.enabled: false
            property real initialContentY: 0
            onActiveChanged: if (active) {
                scroll.contentItem.cancelFlick()
                initialContentY = scroll.contentItem.contentY
            }
            onActiveTranslationChanged: if (active)
                scroll.contentItem.contentY = Math.max(0, Math.min(
                    Math.max(0, scroll.contentHeight - scroll.availableHeight), initialContentY - activeTranslation.y))
        }
    }

    function controllerChoices() {
        const result = []
        function collect(item) {
            if (!item.visible || !item.enabled) return
            if (item.controllerChoice === true) result.push(item)
            for (const child of item.children || []) collect(child)
        }
        collect(contentItem)
        return result
    }
    function controllerReveal() {
        const rows = controllerChoices()
        controllerIndex = Math.max(0, Math.min(Math.max(0, rows.length - 1), controllerIndex))
        controllerHighlight = rows.length ? rows[controllerIndex] : null
        const scroll = page === 1 ? detailsScroll : page === 2 ? optionsScroll : null
        if (controllerHighlight && scroll) {
            const point = controllerHighlight.mapToItem(scroll.contentItem, 0, 0)
            const view = scroll.contentItem
            view.contentY = Math.max(0, Math.min(Math.max(0, view.contentHeight - view.height),
                view.contentY + point.y - view.height / 2))
        }
    }
    function controllerMove(delta) {
        controllerActive = true
        if (showingModules) {
            moduleRoster.currentIndex = Math.max(0, Math.min(moduleRoster.count - 1, moduleRoster.currentIndex + delta))
            moduleRoster.positionViewAtIndex(moduleRoster.currentIndex, ListView.Contain)
        } else {
            controllerIndex += delta
            controllerReveal()
        }
    }
    function controllerSnapshot() {
        return JSON.parse(JSON.stringify({device: controller.deviceKey, mode: controller.modeKey,
            base: controller.baseId, options: controller.options, page: page}))
    }
    function controllerMark() {
        controllerActive = true
        if (showingModules) {
            const row = moduleRoster.model[moduleRoster.currentIndex]
            if (row) {
                chooseModule(row)
            }
            return
        }
        controllerReveal()
        if (!controllerHighlight) return
        controllerUndo = controllerSnapshot()
        if (controllerHighlight.controllerToggle === true) controllerHighlight.toggle()
        if (typeof controllerHighlight.clicked === "function") controllerHighlight.clicked()
        else controllerHighlight.forceActiveFocus()
        if (page === 0 && controller.deviceKey.length) nextButton.clicked()
        Qt.callLater(controllerReveal)
    }
    function controllerRevert() {
        if (!controllerUndo) return
        const previous = controllerUndo
        controllerUndo = null
        controller.selectDevice(previous.device)
        controller.selectMode(previous.mode)
        controller.setBaseId(previous.base)
        for (const option of previous.options) {
            if (option.kind === "CHECKBOX") controller.setOptionChecked(option.key, option.checked)
            else for (const choice of option.choices) {
                if (choice.selected) controller.selectOption(option.key, choice.index)
            }
        }
        page = previous.page
        Qt.callLater(controllerReveal)
    }
    function controllerAdvance() {
        if (nextButton.visible && nextButton.enabled) nextButton.clicked()
    }
    function controllerBack() {
        if (showingModules) showingModules = false
        else if (page > 0) backButton.clicked()
    }
    function controllerScroll(delta) {
        controllerActive = true
        const view = showingModules ? moduleRoster : page === 1 ? detailsScroll.contentItem
            : page === 2 ? optionsScroll.contentItem : page === 3 ? reviewScroll.contentItem : null
        if (view) view.contentY = Math.max(0, Math.min(Math.max(0, view.contentHeight - view.height), view.contentY + delta))
    }
    onPageChanged: { controllerIndex = 0; Qt.callLater(controllerReveal) }
    Rectangle {
        // Follow the control through touch flicking and clip with its viewport.
        parent: root.controllerHighlight || root.contentItem.parent
        objectName: "lcsControllerHighlight"
        anchors.fill: parent
        visible: root.controllerActive && !!root.controllerHighlight && !root.showingModules
        color: "transparent"
        border.color: "#55c7ff"
        border.width: 2
        radius: 6
        z: 100
    }

    function openForModule(key, baseId, scope) {
        initialModule = {key: key, baseId: baseId, scope: scope}
        open()
    }
    function cancelAutomaticEntry() {
        initialAddress = null
        entryModules = []
        entryContext = ""
    }
    function chooseDevice(key, advance) {
        cancelAutomaticEntry()
        controller.selectDevice(key)
        if (advance) showDeviceDetails()
    }
    function chooseModule(row) {
        cancelAutomaticEntry()
        controller.selectConfiguredModule(row.deviceKey, row.tmccId, row.scope)
        showDeviceDetails()
        originalConfiguration = draftConfiguration
    }
    function openForAddress(address, scope, kind = "", addresses = []) {
        initialAddress = {address: address, scope: scope, kind: kind, addresses: addresses}
        open()
    }
    function resolveEntry() {
        if (!visible || !initialAddress || entryResolved) return
        let candidates = []
        const addresses = initialAddress.addresses && initialAddress.addresses.length
            ? initialAddress.addresses : [initialAddress.address]
        for (const address of addresses) {
            for (const row of controller.modulesForAddress(address, initialAddress.scope)) {
                if (!candidates.some(entry => entry.deviceKey === row.deviceKey
                    && entry.tmccId === row.tmccId && entry.scope === row.scope)) candidates.push(row)
            }
        }
        const kind = initialAddress.kind === "SENSOR" ? "sensor_track" : initialAddress.kind.toLowerCase()
        const matching = candidates.filter(row => row.deviceKey === kind)
        if (matching.length) candidates = matching
        if (!candidates.length) return
        entryResolved = true
        if (candidates.length === 1) {
            const row = candidates[0]
            controller.selectConfiguredModule(row.deviceKey, row.tmccId, row.scope)
            entryContext = "Opened from " + row.scope + " " + row.selectedId
                + (row.port ? " · Port " + row.port : "") + ". Configuring the entire "
                + row.module + " at " + row.scope + " " + row.tmccId + "."
            showDeviceDetails()
            if (row.deviceKey === "amc2") page = 2
        } else {
            entryModules = candidates
            entryContext = "Several LCS modules serve this tile. Choose the module to configure."
            showingModules = true
        }
        originalConfiguration = draftConfiguration
    }
    Connections {
        target: root.controller
        function onChanged() { root.syncBaseId(false); root.resolveEntry() }
        function onInitialConfigurationLoaded() {
            if (baseIdField.text === root.populatedBaseId)
                root.originalConfiguration = root.draftConfiguration
        }
    }
    property alias baseIdText: baseIdField.text
    property string populatedBaseId: "1"
    property bool syncingBaseId: false

    function syncBaseId(force) {
        if (!controller || (!force && baseIdField.activeFocus && baseIdField.text !== populatedBaseId)) return
        syncingBaseId = true
        populatedBaseId = String(controller.baseId)
        baseIdText = populatedBaseId
        syncingBaseId = false
    }

    function showDeviceDetails() {
        showingModules = false
        page = 1
        syncBaseId(true)
        detailsScroll.contentItem.contentY = 0
    }

    onOpened: {
        controllerActive = false
        controllerHighlight = null
        controllerUndo = null
        showingModules = false
        page = 0
        controller.reset()
        if (initialModule) {
            controller.selectConfiguredModule(initialModule.key, initialModule.baseId, initialModule.scope)
            showDeviceDetails()
            if (initialModule.key === "amc2")
                page = 2
        }
        resolveEntry()
        controller.refreshModules()
        originalConfiguration = draftConfiguration
    }
    onClosed: {
        initialModule = null; initialAddress = null; entryModules = []; entryContext = ""; entryResolved = false
        controllerActive = false; controllerHighlight = null
    }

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
            text: root.page > 0 && !root.showingModules && root.controller && root.controller.deviceLabel
                  ? root.controller.deviceLabel + " Configuration"
                  : "LCS Module Configuration"
            color: "#f4f6f8"
            font.pixelSize: root.page === 3 && root.roomyReview ? 32 : 26
            font.bold: true
        }

        RowLayout {
            objectName: "lcsModulesHeader"
            Layout.fillWidth: true
            visible: root.showingModules || root.page === 0
            spacing: 8
            Label {
                objectName: "lcsModulesTitle"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: root.showingModules ? "My LCS Modules" : "Which module are you configuring?"
                color: root.showingModules ? "#f4f6f8" : "#aeb5bf"
                font.pixelSize: root.showingModules ? 20 : 16
                font.bold: true
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: 16
            }
            RosterRowHeightControl {
                visible: root.showingModules
                objectPrefix: "lcsModules"
                preferences: root.rowPreferences
                labelPixelSize: 18
                pickerWidth: 124
                Layout.alignment: Qt.AlignRight
                Layout.minimumWidth: implicitWidth
            }
        }

        Label {
            objectName: "lcsEntryContext"
            Layout.fillWidth: true
            visible: root.entryContext.length > 0
            text: root.entryContext
            color: "#bcd9f0"
            font.pixelSize: 14
            wrapMode: Text.WordWrap
        }

        Item {
            id: deviceSelection
            objectName: "lcsDeviceSelection"
            Layout.fillWidth: true
            Layout.fillHeight: root.steamDeckLayout
            Layout.minimumHeight: root.steamDeckLayout ? 0 : deviceChoices.implicitHeight
            Layout.preferredHeight: root.steamDeckLayout ? 0 : deviceChoices.implicitHeight
            Layout.maximumHeight: root.steamDeckLayout ? Infinity : deviceChoices.implicitHeight
            visible: !root.showingModules && root.page === 0

            // All five module types fit in the Deck pane. Share the available
            // height instead of reserving a scroll gutter and overflow hint.
            ColumnLayout {
                id: deviceChoices
                width: deviceSelection.width
                height: root.steamDeckLayout ? deviceSelection.height : implicitHeight
                spacing: root.steamDeckLayout ? 10 : 12
                Repeater {
                    model: root.showingModules || root.page !== 0 || !root.controller ? [] : root.controller.devices

                    delegate: CabButton {
                        property bool controllerChoice: true
                        required property var modelData
                        objectName: "lcsDeviceChoice-" + modelData.key
                        Layout.fillWidth: true
                        Layout.fillHeight: root.steamDeckLayout
                        Layout.minimumHeight: root.steamDeckLayout ? 44 : implicitHeight
                        Layout.preferredHeight: 70
                        Layout.maximumHeight: 70
                        selected: root.controller.deviceKey === modelData.key
                        text: modelData.label + (modelData.blurb.length ? "   " + modelData.blurb : "")
                        font.bold: true
                        distinguishDoubleClick: true
                        onClicked: root.chooseDevice(modelData.key, false)
                        onDoubleClicked: root.chooseDevice(modelData.key, true)
                    }
                }

                Label {
                    Layout.fillWidth: true
                    visible: !root.showingModules && root.page === 0 && root.controller && root.controller.deviceKey.length > 0
                        && (!root.steamDeckLayout || text.length > 0)
                    text: {
                        if (!root.controller)
                            return ""
                        const rows = root.controller.devices
                        for (let i = 0; i < rows.length; ++i) {
                            if (rows[i].key === root.controller.deviceKey)
                                return rows[i].warning
                        }
                        return ""
                    }
                    color: "#f0c36a"
                    font.pixelSize: 14
                    wrapMode: Text.WordWrap
                }
            }
        }

        ConfigurationScrollView {
            id: detailsScroll
            objectName: "lcsDeviceDetailsScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.preferredHeight: deviceDetails.implicitHeight
            Layout.maximumHeight: deviceDetails.implicitHeight
            contentHeight: deviceDetails.implicitHeight
            visible: !root.showingModules && root.page === 1

            ColumnLayout {
                id: deviceDetails
                width: parent.width
                spacing: 10

            Image {
                objectName: "lcsDeviceImage"
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: Math.min(480, root.width - 80)
                Layout.preferredHeight: Layout.preferredWidth / 3
                source: root.controller && (root.showBoardImage || root.controller.deviceKey === "sensor_track")
                    ? root.controller.deviceImage : ""
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                visible: source.toString().length > 0
            }

            Label {
                text: "Base TMCC ID (1-" + (root.controller && root.controller.modes.length ? root.controller.modes.find(function(m) { return m.key === root.controller.modeKey }).maxBase : 98) + ")"
                color: "#f4f6f8"
                font.pixelSize: 20
                font.bold: true
            }

            TextField {
                id: baseIdField
                    property bool controllerChoice: true
                objectName: "lcsBaseTmccId"
                Layout.fillWidth: true
                Layout.preferredHeight: 54
                text: "1"
                font.pixelSize: 20
                inputMethodHints: Qt.ImhDigitsOnly
                validator: IntValidator { bottom: 1; top: 98 }
                onTextChanged: {
                    if (!root.syncingBaseId && root.controller && acceptableInput)
                        root.controller.setBaseId(Number(text))
                }
                onEditingFinished: {
                    if (root.controller)
                        root.controller.setBaseId(Number(text))
                    root.syncBaseId(true)
                }
            }

            Label {
                Layout.topMargin: metrics.sectionGap
                text: "Mode"
                color: "#f4f6f8"
                font.pixelSize: 18
                font.bold: true
            }

            Repeater {
                model: root.controller ? root.controller.modes : []
                delegate: CabButton {
                    property bool controllerChoice: true
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 52
                    text: modelData.idsLabel
                    selected: root.controller.modeKey === modelData.key
                    onClicked: root.controller.selectMode(modelData.key)
                }
            }

            Label {
                Layout.fillWidth: true
                visible: root.controller && root.controller.modes.some(function(m) { return m.key === root.controller.modeKey && m.note.length > 0 })
                text: {
                    if (!root.controller)
                        return ""
                    const mode = root.controller.modes.find(function(m) { return m.key === root.controller.modeKey })
                    return mode ? mode.note : ""
                }
                color: "#aeb5bf"
                font.pixelSize: 14
                wrapMode: Text.WordWrap
            }

            Label {
                Layout.fillWidth: true
                Layout.topMargin: metrics.sectionGap
                objectName: "lcsCurrentConfigurationHeading"
                text: "Current Device Configuration"
                color: "#f4f6f8"
                font.pixelSize: 18
                font.bold: true
            }

            Repeater {
                model: root.controller ? root.controller.currentConfiguration : []
                delegate: Label {
                    required property var modelData
                    Layout.fillWidth: true
                    objectName: "lcsCurrentConfigurationLine"
                    text: modelData
                    color: "#aeb5bf"
                    font.pixelSize: 16
                    wrapMode: Text.WordWrap
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: root.controller && root.controller.options.length > 0 && root.controller.options.length <= 2
                spacing: 8

                Label {
                    Layout.topMargin: metrics.sectionGap
                    objectName: "lcsInlineOptionsHeading"
                    text: "Options"
                    color: "#f4f6f8"
                    font.pixelSize: 20
                    font.bold: true
                }

                Repeater {
                    model: root.controller ? root.controller.options : []
                    delegate: ColumnLayout {
                        id: optionRow
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            Layout.fillWidth: true
                            visible: modelData.kind !== "CHECKBOX"
                            text: modelData.label
                            color: "#f4f6f8"
                            font.pixelSize: 18
                            font.bold: true
                            wrapMode: Text.WordWrap
                        }

                        Repeater {
                            model: modelData.choices
                            delegate: CabButton {
                                property bool controllerChoice: true
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredHeight: 48
                                text: modelData.label
                                font.pixelSize: 22
                                selected: modelData.selected
                                onClicked: root.controller.selectOption(optionRow.modelData.key, modelData.index)
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            visible: modelData.kind === "CHECKBOX"
                            spacing: 10

                            FeedbackCheckBox {
                                property bool controllerChoice: true
                                property bool controllerToggle: true
                                id: inlineOptionCheck
                                checked: modelData.checked
                                onClicked: root.controller.setOptionChecked(modelData.key, checked)
                            }

                            Label {
                                Layout.fillWidth: true
                                text: modelData.label
                                color: "#f4f6f8"
                                font.pixelSize: 18
                                wrapMode: Text.WordWrap

                                TapHandler {
                                    id: optionCaptionTap
                                    property TapHaptics feedback: TapHaptics { target: optionCaptionTap }
                                    onTapped: inlineOptionCheck.toggle()
                                }
                            }
                        }

                        Label {
                            Layout.fillWidth: true
                            visible: modelData.note.length > 0
                            text: modelData.note
                            color: "#aeb5bf"
                            font.pixelSize: 16
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }

            Label {
                Layout.fillWidth: true
                objectName: "lcsAssignedHeading"
                text: root.controller && root.controller.assignments.length ? "Currently Assigned" : "Currently Assigned: Unassigned"
                color: root.controller && root.controller.assignments.length ? "#f0c36a" : "#62d98b"
                font.pixelSize: 18
                font.bold: true
            }

            Repeater {
                model: root.controller ? root.controller.assignments : []
                delegate: Label {
                    required property var modelData
                    Layout.fillWidth: true
                    objectName: "lcsAssignedLine"
                    text: modelData.text
                    color: "#f0c36a"
                    font.pixelSize: 16
                }
            }

            Label {
                Layout.fillWidth: true
                visible: root.controller && root.controller.conflicts.length > 0
                text: "Overlaps"
                color: "#f0c36a"
                font.pixelSize: 16
                font.bold: true
            }

            Repeater {
                model: root.controller ? root.controller.conflicts : []
                delegate: Label {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.text
                    color: "#f0c36a"
                    font.pixelSize: 14
                }
            }
            }
        }

        ConfigurationScrollView {
            id: optionsScroll
            objectName: "lcsDeviceOptionsScroll"
            Layout.fillWidth: true
            Layout.fillHeight: root.steamDeckLayout
            Layout.minimumHeight: root.steamDeckLayout ? 0 : optionsPage.implicitHeight
            Layout.preferredHeight: optionsPage.implicitHeight
            Layout.maximumHeight: optionsPage.implicitHeight
            visible: !root.showingModules && root.page === 2
            contentHeight: optionsPage.implicitHeight
            ColumnLayout {
                id: optionsPage
                width: optionsScroll.availableWidth
                spacing: 10

                Label {
                    Layout.topMargin: metrics.sectionGap
                    objectName: "lcsOptionsHeading"
                    text: "Options"
                    color: "#f4f6f8"
                    font.pixelSize: 22
                    font.bold: true
                }

                Repeater {
                    model: root.controller ? root.controller.options : []

                    delegate: ColumnLayout {
                        id: optionRow
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.topMargin: modelData.key === "motor2_mode" ? metrics.sectionGap : 0
                        spacing: 6

                        Label {
                            Layout.fillWidth: true
                            visible: modelData.kind !== "CHECKBOX"
                            text: modelData.label
                            color: "#f4f6f8"
                            font.pixelSize: 18
                            font.bold: true
                            wrapMode: Text.WordWrap
                        }

                        Repeater {
                            model: modelData.choices
                            delegate: CabButton {
                                property bool controllerChoice: true
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredHeight: 48
                                text: modelData.label
                                font.pixelSize: 22
                                selected: modelData.selected
                                onClicked: root.controller.selectOption(optionRow.modelData.key, modelData.index)
                            }
                        }

                        FeedbackCheckBox {
                            property bool controllerChoice: true
                            property bool controllerToggle: true
                            Layout.fillWidth: true
                            visible: modelData.kind === "CHECKBOX"
                            text: modelData.label
                            font.pixelSize: 18
                            font.bold: true
                            checked: modelData.checked
                            onClicked: root.controller.setOptionChecked(modelData.key, checked)
                        }

                        Label {
                            Layout.fillWidth: true
                            visible: modelData.note.length > 0
                            text: modelData.note
                            color: "#aeb5bf"
                            font.pixelSize: 16
                            wrapMode: Text.WordWrap
                        }
                    }
                }

                Label {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: root.controller && root.controller.options.length === 0
                    text: "No additional options are required for this module."
                    color: "#aeb5bf"
                    font.pixelSize: 18
                }
            }
        }

        ConfigurationScrollView {
            id: reviewScroll
            objectName: "lcsDeviceReviewScroll"
            Layout.fillWidth: true
            Layout.fillHeight: root.steamDeckLayout
            Layout.minimumHeight: root.steamDeckLayout ? 0 : reviewPage.implicitHeight
            Layout.preferredHeight: reviewPage.implicitHeight
            Layout.maximumHeight: reviewPage.implicitHeight
            visible: !root.showingModules && root.page === 3
            contentHeight: reviewPage.implicitHeight
            ColumnLayout {
                id: reviewPage
                width: reviewScroll.availableWidth
                spacing: root.roomyReview ? 16 : 10

                Label {
                    objectName: "lcsReviewTitle"
                    text: "Review and Configure"
                    color: "#f4f6f8"
                    font.pixelSize: root.roomyReview ? 28 : 24
                    font.bold: true
                }

                Label {
                    objectName: "lcsProgramInstruction"
                    Layout.fillWidth: true
                    Layout.topMargin: 8
                    Layout.bottomMargin: 10
                    horizontalAlignment: Text.AlignHCenter
                    text: root.controller && root.controller.programInstruction.length > 0
                          ? root.controller.programInstruction + " then press CONFIGURE below"
                          : ""
                    color: "#f0c36a"
                    font.pixelSize: root.roomyReview ? 26 : 22
                    font.bold: true
                    lineHeight: 1.15
                    wrapMode: Text.WordWrap
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: manualSteps.implicitHeight + (root.roomyReview ? 52 : 42)
                    color: "transparent"
                    radius: 8
                    border.width: 1
                    border.color: "#59616c"

                    Label {
                        anchors.left: parent.left
                        anchors.leftMargin: root.roomyReview ? 20 : 14
                        anchors.top: parent.top
                        anchors.topMargin: -implicitHeight / 2
                        Layout.topMargin: metrics.sectionGap
                        text: "Manual Configuration"
                        color: "#f4f6f8"
                        font.pixelSize: root.roomyReview ? 24 : 20
                        font.bold: true

                        background: Rectangle {
                            color: "#102858"
                        }
                    }

                    ColumnLayout {
                        id: manualSteps
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: root.roomyReview ? 20 : 14
                        anchors.topMargin: root.roomyReview ? 32 : 28
                        spacing: root.roomyReview ? 12 : 8

                        Label {
                            objectName: "lcsManualIntroduction"
                            Layout.fillWidth: true
                            text: "These are the Cab-remote steps you would perform manually. Configure sends them automatically."
                            color: "#aeb5bf"
                            font.pixelSize: root.roomyReview ? 22 : 18
                            wrapMode: Text.WordWrap
                        }

                        Repeater {
                            model: root.controller ? root.controller.review : []
                            delegate: Label {
                                objectName: "lcsManualStep"
                                required property var modelData
                                Layout.fillWidth: true
                                text: modelData
                                color: "#f4f6f8"
                                font.pixelSize: root.roomyReview ? 24 : 20
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    visible: root.controller && root.controller.configureStatus.length > 0
                    implicitHeight: configureStatusLabel.implicitHeight + 24
                    radius: 8
                    color: "transparent"
                    border.width: 1
                    border.color: root.controller && root.controller.configureState === "success"
                                  ? "#62d98b"
                                  : (root.controller && root.controller.configureState === "error" ? "#ff9b78" : "#59616c")

                    Label {
                        id: configureStatusLabel
                        objectName: "lcsConfigureStatus"
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.margins: 12
                        text: root.controller ? root.controller.configureStatus : ""
                        textFormat: Text.PlainText
                        color: root.controller && root.controller.configureState === "success"
                               ? "#62d98b"
                               : (root.controller && root.controller.configureState === "error" ? "#ff9b78" : "#f0c36a")
                        font.pixelSize: root.roomyReview ? 22 : 18
                        font.bold: root.controller && root.controller.configureState !== "polling"
                        wrapMode: Text.Wrap
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }

                Label {
                    Layout.fillWidth: true
                    visible: root.configureError.length > 0
                    text: root.configureError
                    color: "#ff9b78"
                    font.pixelSize: root.roomyReview ? 22 : 18
                    wrapMode: Text.WordWrap
                }
            }
        }

        RowLayout {
            objectName: "lcsModuleSortControls"
            Layout.fillWidth: true
            visible: root.showingModules
            spacing: 8

            CabButton {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: 42
                text: "TMCC ID"
                selected: root.moduleSortKey === "tmccId"
                onClicked: root.moduleSortKey = "tmccId"
            }

            CabButton {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: 42
                text: "Module Type"
                selected: root.moduleSortKey === "module"
                onClicked: root.moduleSortKey = "module"
            }

            CabButton {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: 42
                text: "Scope"
                selected: root.moduleSortKey === "scope"
                onClicked: root.moduleSortKey = "scope"
            }
        }

        ListView {
            id: moduleRoster
            objectName: "lcsModuleRoster"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.preferredHeight: contentHeight
            Layout.maximumHeight: contentHeight
            visible: root.showingModules && count > 0
            clip: true
            spacing: 8
            model: {
                if (!root.controller)
                    return []
                const rows = root.controller.modules.filter(row => !root.entryModules.length
                    || root.entryModules.some(entry => entry.deviceKey === row.deviceKey
                        && entry.tmccId === row.tmccId && entry.scope === row.scope))
                rows.sort(function(a, b) {
                    if (root.moduleSortKey === "tmccId")
                        return a.tmccId - b.tmccId || a.module.localeCompare(b.module) || a.scope.localeCompare(b.scope)
                    if (root.moduleSortKey === "scope")
                        return a.scope.localeCompare(b.scope) || a.module.localeCompare(b.module) || a.tmccId - b.tmccId
                    return a.module.localeCompare(b.module) || a.tmccId - b.tmccId
                })
                return rows
            }

            delegate: Rectangle {
                required property var modelData
                objectName: "lcsModuleRow"
                required property int index
                width: ListView.view.width
                height: root.rowPreferences ? root.rowPreferences.rowHeight : 76
                readonly property bool compact: moduleRoster.width < 520
                radius: 8
                color: "#242b33"
                border.width: 1
                border.color: root.controllerActive && root.showingModules && moduleRoster.currentIndex === index ? "#55c7ff" : "#4d5966"

                GridLayout {
                    anchors.fill: parent
                    anchors.margins: parent.compact ? 8 : 12
                    columns: parent.compact ? 3 : 4
                    columnSpacing: 12
                    rowSpacing: 4

                    Label {
                        Layout.preferredWidth: 100
                        text: modelData.module
                        color: "#f4f6f8"
                        font.pixelSize: 18 + 2 * root.moduleRowSizeIndex
                        font.bold: true
                    }

                    Label {
                        Layout.preferredWidth: 70
                        text: "ID " + modelData.tmccId
                        color: "#f4f6f8"
                        font.pixelSize: 16 + 2 * root.moduleRowSizeIndex
                    }

                    Label {
                        Layout.preferredWidth: 70
                        text: modelData.scope
                        color: "#aeb5bf"
                        font.pixelSize: 16 + 2 * root.moduleRowSizeIndex
                    }

                    Label {
                        Layout.fillWidth: true
                        Layout.columnSpan: parent.columns === 3 ? 3 : 1
                        Layout.minimumWidth: 0
                        text: {
                            const parts = []
                            if (modelData.mode.length)
                                parts.push(modelData.mode)
                            if (modelData.ids.length && modelData.ids !== String(modelData.tmccId))
                                parts.push(modelData.scope + " " + modelData.ids)
                            if (modelData.action.length)
                                parts.push("Action: " + modelData.action)
                            return parts.join(" · ")
                        }
                        color: "#aeb5bf"
                        font.pixelSize: 14 + 2 * root.moduleRowSizeIndex
                        wrapMode: Text.WordWrap
                    }
                }

                TapHandler {
                    id: moduleTap
                    property TapHaptics feedback: TapHaptics { target: moduleTap }
                    onTapped: {
                        root.chooseModule(modelData)
                    }
                }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: root.showingModules && root.controller && root.controller.modules.length === 0
            text: "No LCS modules have reported themselves yet."
            color: "#aeb5bf"
            font.pixelSize: 16
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }

        Label {
            objectName: "lcsConfigurationScrollHint"
            readonly property var pageScroll: root.page === 1 ? detailsScroll
                : root.page === 2 ? optionsScroll : root.page === 3 ? reviewScroll : null
            Layout.fillWidth: true
            visible: root.steamDeckLayout && !root.showingModules && pageScroll !== null && pageScroll.overflows
            text: pageScroll && pageScroll.moreBelow ? "More below ▼" : "▲ More above"
            color: "#bcd9f0"
            font.pixelSize: 16
            horizontalAlignment: Text.AlignHCenter
        }

        RowLayout {
            objectName: "lcsConfigurationFooter"
            Layout.topMargin: root.page === 3 ? (root.roomyReview ? 20 : 8)
                : root.steamDeckLayout ? 24 : metrics.footerOffset(implicitHeight, parent.spacing)
            CabButton {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
                font.pixelSize: root.page === 3 ? 24 : 20
                text: !root.showingModules && root.page === 3 ? "Close" : "Cancel"
                onClicked: root.close()
            }

            CabButton {
                visible: !root.showingModules && root.page > 0
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
                font.pixelSize: root.page === 3 ? 24 : 20
                id: backButton
                text: "Back"
                onClicked: {
                    if (root.page === 3 && root.controller && root.controller.options.length <= 2)
                        root.page = 1
                    else
                        root.page = root.page - 1
                }
            }

            Layout.fillWidth: true
            spacing: 10

            CabButton {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
                font.pixelSize: root.page === 3 ? 24 : 20
                visible: root.showingModules || root.page === 0
                text: root.showingModules ? "Back" : "My Modules"
                onClicked: {
                    root.cancelAutomaticEntry()
                    if (root.showingModules) {
                        root.showingModules = false
                    } else {
                        root.controller.refreshModules()
                        root.showingModules = true
                    }
                }
            }

            CabButton {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
                font.pixelSize: root.page === 3 ? 24 : 20
                id: nextButton
                activateOnRelease: true
                text: root.showingModules ? "Close" : (root.page === 3 ? "Configure" : "Next")
                font.bold: true
                enabled: root.showingModules || (root.controller && root.controller.deviceKey.length > 0)
                onClicked: {
                    if (root.showingModules) {
                        root.close()
                    } else if (root.page === 0) {
                        root.showDeviceDetails()
                    } else if (root.page === 1) {
                        if (root.controller.options.length > 2) {
                            root.page = 2
                        } else {
                            root.controller.clearConfigureStatus()
                            root.configureError = ""
                            root.page = 3
                        }
                    } else if (root.page === 2) {
                        root.controller.clearConfigureStatus()
                        root.configureError = ""
                        root.page = 3
                    } else {
                        root.configureError = root.controller.configure()
                        if (!root.configureError)
                            root.originalConfiguration = root.draftConfiguration
                    }
                }
            }
        }

        Item {
            visible: !root.steamDeckLayout || root.page !== 0 || root.showingModules
            Layout.fillHeight: true
            Layout.preferredHeight: 0
        }
    }
}

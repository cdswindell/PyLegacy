import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root

    PanelMetrics { id: metrics }
    // Cache the two fixed field-editor layouts before child contexts are disposed.
    readonly property real fieldFooterGap: metrics.footerOffset(56, 10)
    readonly property real choiceFooterGap: metrics.footerOffset(70, 13)
    required property var controller
    readonly property bool controllerChoiceVisible: fieldEditor.visible && fieldEditor.choice
        && !roadNameKeyboard.visible
    function controllerMoveChoice(delta) {
        if (!controllerChoiceVisible || !picker.count) return
        picker.currentIndex = Math.max(0, Math.min(picker.count - 1, picker.currentIndex + delta))
        if (fieldEditor.scrollChoices) {
            engineTypes.currentIndex = picker.currentIndex
            engineTypes.positionViewAtIndex(picker.currentIndex, ListView.Contain)
        }
    }
    function controllerSave() {
        if (saveAccessoryIdentity.visible && saveAccessoryIdentity.enabled) saveAccessoryIdentity.clicked()
    }
    function controllerSelectChoice() { if (controllerChoiceVisible) fieldEditor.submit() }
    function controllerCancelChoice() { if (controllerChoiceVisible) fieldEditor.close() }
    signal closeRequested()
    property bool showCloseButton: true
    property bool deckLayout: false
    property bool readOnly: false
    readonly property bool fullWidthDeckDetails: deckLayout && !inlineIdentity
    readonly property bool scrollable: false
    readonly property bool fixedCompact: !scrollable && !addingRecord && height < 620
    readonly property bool useTouchKeyboard: Qt.platform.os === "linux"
    readonly property bool editorOpen: fieldEditor.visible || roadNameKeyboard.visible ||
        accessoryName.keyboardOpen || accessoryNumberPad.visible || accessoryIdPad.visible || overwriteAccessory.visible
    readonly property bool inlineIdentity: !!record.inlineIdentity
    readonly property bool amc2Info: record.lcsDeviceType === "AMC2"
    readonly property bool addingAccessory: !!record.addingAccessory
    readonly property bool addingRecord: addingAccessory || !!record.creating
    property real editorHeightBudget: height
    readonly property int baseInputHeight: addingAccessory ? 50 : fixedCompact ? 38 : 52
    readonly property bool roomyEditor: editorHeightBudget >= expandedEditorHeight
    readonly property int identityControlHeight: roomyEditor ? 96 : 64
    readonly property int identityInputHeight: roomyEditor ? Math.round(baseInputHeight * 1.5) : baseInputHeight
    // Measure the expanded Add form without reading the layout that roomyEditor sizes.
    FontMetrics { id: addLabelMetrics; font: accessoryRoadNameLabel.font }
    FontMetrics { id: addHeadingMetrics; font.pixelSize: 26; font.bold: true }
    Text {
        id: expandedAddInstructions
        visible: false
        width: Math.max(1, panelLayout.width)
        text: accessoryInstructions.text
        font: accessoryInstructions.font
        wrapMode: Text.WordWrap
    }
    Text {
        id: expandedAddWarning
        visible: false
        width: expandedAddInstructions.width
        text: accessoryAddressWarning.text
        font: accessoryAddressWarning.font
        wrapMode: Text.WordWrap
    }
    Text {
        id: expandedAddStatus
        visible: false
        width: expandedAddInstructions.width
        text: root.record.status || ""
        font: panelStatus.font
        wrapMode: Text.WordWrap
    }
    readonly property real expandedEditorHeight: {
        if (addingAccessory) {
            const inputHeight = Math.round(baseInputHeight * 1.5)
            const labelHeight = Math.ceil(addLabelMetrics.height)
            const fieldColumn = labelHeight + 12 + inputHeight
            let fieldsHeight = expandedAddInstructions.implicitHeight + labelHeight + inputHeight
                + 2 * fieldColumn + 4 * 24
            if (newAccessoryAddressStatus === "lcs")
                fieldsHeight += expandedAddWarning.implicitHeight + 24
            const statusHeight = expandedAddStatus.text ? expandedAddStatus.implicitHeight + 12 : 0
            return 24 + Math.ceil(addHeadingMetrics.height) + statusHeight + fieldsHeight
                + recordFooter.actionHeight + Math.max(0, recordFooter.actionHeight - 12)
                + 2 * 12 + 16
        }
        const gap = 24
        let identityHeight = 0
        if (inlineIdentity) {
            const inputHeight = Math.round(baseInputHeight * 1.5)
            const nameHeight = accessoryRoadNameLabel.implicitHeight + accessoryFields.spacing + inputHeight
            const numberHeight = accessoryRoadNumberLabel.implicitHeight + accessoryFields.spacing + inputHeight
            if (fixedCompact) {
                identityHeight = Math.max(nameHeight, numberHeight)
            } else {
                identityHeight = nameHeight + numberHeight + gap
            }
        } else {
            const fields = record.identity || []
            const rows = (fields.some(field => field.key === "name") ? 1 : 0)
                + Math.ceil(fields.filter(field => field.key !== "name").length / 2)
            identityHeight = rows * 96 + Math.max(0, rows - 1) * gap
        }
        // Measure the remaining sections independently of the growing identity controls.
        const sections = detailsContent.children.filter(item => item.visible
            && item !== accessoryFields && item !== identityFields)
        const detailsHeight = identityHeight + sections.reduce((sum, item) =>
            sum + item.implicitHeight + item.Layout.topMargin + item.Layout.bottomMargin, 0)
            + Math.max(0, sections.length + (identityHeight > 0 ? 1 : 0) - 1) * detailsContent.spacing
        const headingHeight = panelHeading.visible ? panelHeading.implicitHeight : 0
        const statusHeight = (panelStatus.visible ? panelStatus.implicitHeight : 0)
            + (conflictNotice.visible ? conflictNotice.implicitHeight + panelLayout.spacing : 0)
        const blocks = 1 + (recordFooter.visible ? 1 : 0)
            + (panelHeading.visible ? 1 : 0) + (panelStatus.visible ? 1 : 0)
        return 2 * panelLayout.anchors.margins + headingHeight + statusHeight + detailsHeight
            + (recordFooter.visible ? recordFooter.implicitHeight + recordFooter.Layout.topMargin : 0)
            + detailsSlot.Layout.topMargin
            + (blocks - 1) * panelLayout.spacing + 16
    }
    readonly property bool compactAccessoryIdentity: inlineIdentity && !addingAccessory
        && ["", "ASC2", "BPC2"].includes(record.lcsDeviceType || "")
    readonly property string newAccessoryAddressStatus: {
        root.record
        return addingAccessory && accessoryId.acceptableInput
            ? controller.accessoryAddressStatus(Number(accessoryId.text)) : ""
    }
    property int accessoryDraftId: -1
    property string initialAccessoryName: ""
    property string initialAccessoryNumber: ""
    property string populatedAccessoryNumber: ""
    property var submittedAccessoryIdentity: null
    readonly property bool accessoryIdentityDirty: inlineIdentity && accessoryDraftId === record.tmccId &&
        (accessoryName.text !== initialAccessoryName || accessoryNumber.text !== initialAccessoryNumber)
    readonly property bool hasUnsavedChanges: !!record.unsaved || fieldEditor.hasUnsavedChanges || roadNameKeyboard.hasUnsavedChanges || accessoryIdentityDirty || (addingAccessory && accessoryId.text.length > 0)
    readonly property color fieldLabelColor: "#b5c9e5"
    readonly property var record: controller ? controller.model : ({})
    implicitHeight: panelLayout.implicitHeight + (addingRecord ? 24 : 20)
    color: "#102858"
    radius: 10
    border.color: "#496b9d"

    function completeNewAccessoryAddress() {
        if (addingAccessory && accessoryId.acceptableInput &&
                (!accessoryNumber.text.trim() || accessoryNumber.text === populatedAccessoryNumber)) {
            populatedAccessoryNumber = String(Number(accessoryId.text)).padStart(4, "0")
            accessoryNumber.text = populatedAccessoryNumber
        }
    }

    function loadAccessoryIdentity() {
        const fields = record.identity || []
        const name = fields.find(field => field.key === "name")
        const number = fields.find(field => field.key === "number")
        initialAccessoryName = name && name.value ? String(name.value) : ""
        initialAccessoryNumber = number && number.value ? String(number.value) : ""
        accessoryName.text = initialAccessoryName
        accessoryNumber.text = initialAccessoryNumber
        accessoryDraftId = record.tmccId || 0
    }

    function syncAccessoryIdentity() {
        if (!visible || !inlineIdentity)
            return
        if (accessoryDraftId !== record.tmccId) {
            loadAccessoryIdentity()
            return
        }
        const fields = record.identity || []
        // Let late identity data populate an empty field without replacing an open draft.
        if (!initialAccessoryName && !accessoryName.text) {
            const name = fields.find(field => field.key === "name")
            initialAccessoryName = name && name.value ? String(name.value) : ""
            accessoryName.text = initialAccessoryName
        }
        if (!initialAccessoryNumber && !accessoryNumber.text) {
            const number = fields.find(field => field.key === "number")
            initialAccessoryNumber = number && number.value ? String(number.value) : ""
            accessoryNumber.text = initialAccessoryNumber
        }
    }

    onRecordChanged: Qt.callLater(syncAccessoryIdentity)
    onEditorOpenChanged: if (visible && controller) controller.refresh(editorOpen)

    onVisibleChanged: {
        if (!visible) {
            fieldEditor.close()
            roadNameKeyboard.close()
            accessoryNumberPad.close()
            accessoryIdPad.close()
            overwriteAccessory.close()
            populatedAccessoryNumber = ""
            accessoryId.clear()
            accessoryDraftId = -1
            submittedAccessoryIdentity = null
        } else {
            Qt.callLater(syncAccessoryIdentity)
        }
    }

    Timer {
        interval: 400
        running: root.visible
        repeat: true
        onTriggered: root.controller.refresh(root.editorOpen)
    }

    Connections {
        target: root.visible ? root.controller : null
        function onEditReloaded() {
            fieldEditor.close()
            roadNameKeyboard.close()
            accessoryNumberPad.close()
            accessoryName.closeTouchKeyboard()
            if (root.inlineIdentity) root.loadAccessoryIdentity()
        }
        function onRefreshRequested() {
            root.controller.refresh(root.editorOpen)
        }
        function onActionFinished(kind, error) {
            if (kind === "identity") {
                if (!error) {
                    const submitted = root.submittedAccessoryIdentity
                    if (root.showCloseButton) {
                        root.loadAccessoryIdentity()
                        root.closeRequested()
                    } else if (submitted && submitted.id === root.record.tmccId) {
                        // The worker's refreshed record may arrive after actionFinished.
                        // Keep the accepted values visible and preserve any newer draft.
                        root.initialAccessoryName = submitted.name.trim()
                        root.initialAccessoryNumber = submitted.number ? submitted.number.padStart(4, "0") : ""
                        if (accessoryName.text === submitted.name) accessoryName.text = root.initialAccessoryName
                        if (accessoryNumber.text === submitted.number) accessoryNumber.text = root.initialAccessoryNumber
                    }
                }
                root.submittedAccessoryIdentity = null
            } else if (kind === "field") {
                if (error) {
                    fieldEditor.errorText = error
                    roadNameKeyboard.errorText = error
                } else {
                    fieldEditor.close()
                    roadNameKeyboard.close()
                }
            }
        }
    }

    component InfoButton: DialogActionButton {
        id: button
        property bool singleLine: false
        font.bold: true
        contentItem: BevelCaption {
            depressed: button.down
            text: button.text
            font: button.font
            color: button.enabled ? "#ffffff" : "#9bacbf"
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            wrapMode: button.singleLine ? Text.NoWrap : Text.WordWrap
            maximumLineCount: button.singleLine ? 1 : 2
            fontSizeMode: button.singleLine ? Text.HorizontalFit : Text.FixedSize
            minimumPixelSize: Math.floor(button.font.pixelSize * 0.85)
            elide: Text.ElideRight
        }
        background: ButtonFace {
            beveled: false
            depressed: button.down
            selected: button.selected
            focused: button.activeFocus
        }
    }

    component FooterButton: InfoButton {
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: 0
        Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
        font.pixelSize: 22
    }

    component RecordFooterButton: FooterButton {
        singleLine: true
        Layout.fillWidth: false
        Layout.minimumWidth: recordFooter.actionWidth
        Layout.preferredWidth: recordFooter.actionWidth
        Layout.maximumWidth: recordFooter.actionWidth
        Layout.minimumHeight: recordFooter.actionHeight
        Layout.preferredHeight: recordFooter.actionHeight
        Layout.maximumHeight: recordFooter.actionHeight
    }

    ColumnLayout {
        id: panelLayout
        anchors.fill: parent
        anchors.margins: root.addingRecord ? 12 : root.scrollable ? 10 : 8
        spacing: root.addingRecord ? 12 : root.scrollable ? 10 : 6

        RowLayout {
            id: panelHeading
            visible: !root.fixedCompact
            Layout.fillWidth: true
            Label {
                objectName: "stateInfoTitle"
                text: root.addingAccessory ? "Add Accessory" :
                    root.record.creating ? "Add Engine" : (root.record.scopeTitle || "Engine") + " Information"
                color: "white"
                font.pixelSize: 26
                font.bold: true
            }
            Label {
                Layout.fillWidth: true
                visible: !root.readOnly && !root.inlineIdentity && !root.record.creating && !!root.record.editable
                text: root.useTouchKeyboard ? "Tap to edit" : "Click to edit"
                color: "#b5c9e5"
                font.pixelSize: 18
                wrapMode: Text.WordWrap
            }
            Item { Layout.fillWidth: true; visible: root.inlineIdentity || root.record.creating || !root.record.editable }
            FooterButton {
                objectName: "setEngineAddressButton"
                visible: !!root.record.creating
                Layout.fillWidth: false
                Layout.preferredWidth: 145
                text: "Set Address"
                enabled: !root.record.busy
                onClicked: root.controller.setAddress()
            }
        }

        Label {
            id: panelStatus
            Layout.fillWidth: true
            visible: text.length > 0
            text: root.record.status || ""
            color: "#d0def2"
            wrapMode: Text.WordWrap
            font.pixelSize: root.addingRecord ? 18 : 19
        }

        EditConflictNotice {
            id: conflictNotice
            Layout.fillWidth: true
            message: root.record.conflictMessage || ""
            replaced: !!root.record.conflicts?.record
            onReloadRequested: root.controller.reloadEdit()
        }

        Item {
            id: detailsSlot
            objectName: "stateInfoDetails"
            Layout.topMargin: root.compactAccessoryIdentity
                ? Math.max(0, recordFooter.buttonHeight - panelLayout.spacing
                    - accessoryRoadNameLabel.implicitHeight - accessoryFields.spacing) : 0
            Layout.fillWidth: true
            Layout.preferredHeight: detailsContent.implicitHeight
            Layout.fillHeight: true
            Layout.maximumHeight: detailsContent.implicitHeight
            Layout.minimumHeight: 0
            ColumnLayout {
                id: detailsContent
                width: detailsSlot.width
                // Fixed Info pages must keep every section above the footer.
                // Compact spacing is preferred; fit the remaining content on short panes.
                scale: Math.min(1, detailsSlot.height / Math.max(1, implicitHeight))
                transformOrigin: Item.TopLeft
                x: (detailsSlot.width - width * scale) / 2
                spacing: root.addingRecord ? 12 : root.scrollable ? 8 : 4
                // Keep the vertical fit, but let Engine/Train fields span the Deck pane.
                // Defer the width adjustment until the current layout pass completes.
                Binding {
                    target: detailsContent
                    property: "width"
                    when: root.fullWidthDeckDetails
                    value: detailsSlot.width / Math.max(0.01, detailsContent.scale)
                    delayed: true
                    restoreMode: Binding.RestoreBindingOrValue
                }

                GridLayout {
                    id: accessoryFields
                    visible: root.inlineIdentity
                    Layout.fillWidth: true
                    columns: root.fixedCompact ? 2 : 1
                    property int spacing: root.addingAccessory ? 12 : root.scrollable ? 8 : 4
                    rowSpacing: root.roomyEditor ? 24 : spacing
                    columnSpacing: 8

                    Label {
                        id: accessoryInstructions
                        objectName: "addAccessoryInstructions"
                        Layout.fillWidth: true
                        visible: root.addingAccessory
                        text: "Put the Lionel Command Control accessory into PROGRAM mode before pressing Add Accessory."
                        color: "#f0c36a"
                        font.pixelSize: 18
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        id: accessoryIdLabel
                        visible: root.addingAccessory
                        text: "TMCC ID (1–98)"
                        color: root.fieldLabelColor
                        font.pixelSize: root.addingAccessory ? 16 : 17
                    }
                    TextField {
                        id: accessoryId
                        objectName: "newAccessoryTmccId"
                        visible: root.addingAccessory
                        Layout.fillWidth: true
                        Layout.preferredHeight: root.identityInputHeight
                        maximumLength: 2
                        validator: IntValidator { bottom: 1; top: 98 }
                        font.pixelSize: 22
                        selectByMouse: true
                        inputMethodHints: Qt.ImhDigitsOnly
                        Accessible.name: "Accessory TMCC ID"
                        onEditingFinished: if (!root.useTouchKeyboard) root.completeNewAccessoryAddress()
                        TapHandler {
                            enabled: root.useTouchKeyboard
                            onTapped: accessoryIdPad.openFor(accessoryId.text)
                        }
                    }
                    Label {
                        id: accessoryAddressWarning
                        visible: root.addingAccessory && root.newAccessoryAddressStatus === "lcs"
                        Layout.fillWidth: true
                        text: "This address belongs to an LCS device. Edit its identity from the roster."
                        color: "#f0c36a"
                        wrapMode: Text.WordWrap
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: accessoryFields.spacing
                        Label {
                            id: accessoryRoadNameLabel
                            text: "Road Name"
                            color: root.fieldLabelColor
                            font.pixelSize: root.addingAccessory ? 16 : 17
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 8

                            TouchSearchField {
                                popupOwner: root
                                id: accessoryName
                                objectName: "accessoryRoadName"
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                Layout.preferredHeight: root.identityInputHeight
                                maximumLength: 31
                                titleCaseEnabled: true
                                keyboardTitle: "Road Name"
                                readOnly: root.readOnly || !root.record.editable
                                touchKeyboardEnabled: root.useTouchKeyboard && !readOnly
                                font.pixelSize: 22
                                selectByMouse: true
                                Accessible.name: "Road Name"
                                EditConflictTint { parent: accessoryName.background; conflicted: !!root.record.conflicts?.name }
                            }
                            TitleCaseButton {
                                field: accessoryName
                                Layout.preferredHeight: accessoryName.Layout.preferredHeight
                                visible: !root.readOnly && !!root.record.editable
                            }
                        }

                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: root.fixedCompact ? 100 : -1
                        spacing: accessoryFields.spacing
                        Label {
                            id: accessoryRoadNumberLabel
                            text: "Road Number"
                            color: root.fieldLabelColor
                            font.pixelSize: root.addingAccessory ? 16 : 17
                        }
                        TextField {
                            id: accessoryNumber
                            objectName: "accessoryRoadNumber"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            Layout.preferredWidth: root.fixedCompact ? 100 : -1
                            Layout.preferredHeight: root.identityInputHeight
                            maximumLength: 4
                            validator: RegularExpressionValidator { regularExpression: /[0-9]{0,4}/ }
                            readOnly: root.readOnly || !root.record.editable
                            font.pixelSize: 22
                            selectByMouse: true
                            inputMethodHints: Qt.ImhDigitsOnly
                            Accessible.name: "Road Number"
                            EditConflictTint { parent: accessoryNumber.background; conflicted: !!root.record.conflicts?.number }
                            onTextEdited: root.populatedAccessoryNumber = ""
                            TapHandler {
                                enabled: root.useTouchKeyboard && !accessoryNumber.readOnly
                                onTapped: accessoryNumberPad.openFor(accessoryNumber.text)
                            }
                        }
                    }
                }

                GridLayout {
                    id: identityFields
                    Layout.fillWidth: true
                    visible: !root.inlineIdentity
                    columns: 2
                    columnSpacing: 8
                    rowSpacing: root.roomyEditor ? 24 : root.addingRecord ? 12 : 8
                    Repeater {
                        model: root.record.identity || []
                        delegate: InfoButton {
                            id: identityButton
                            objectName: "stateInfoIdentity-" + modelData.key
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                            Layout.minimumWidth: 0
                            Layout.columnSpan: modelData.key === "name" ? 2 : 1
                            Layout.preferredHeight: root.identityControlHeight
                            text: modelData.label + "\n" + modelData.display
                            font.pixelSize: 20
                            enabled: !root.readOnly && !!root.record.editable
                            contentItem: Item {
                                ColumnLayout {
                                    width: parent.width
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 0
                                    Label {
                                        Layout.fillWidth: true
                                        text: modelData.label
                                        textFormat: Text.PlainText
                                        font: identityButton.font
                                        color: root.fieldLabelColor
                                        horizontalAlignment: Text.AlignHCenter
                                        elide: Text.ElideRight
                                    }
                                    Label {
                                        Layout.fillWidth: true
                                        text: modelData.display
                                        textFormat: Text.PlainText
                                        font: identityButton.font
                                        color: "white"
                                        horizontalAlignment: Text.AlignHCenter
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                            EditConflictTint {
                                parent: identityButton.background
                                conflicted: !!root.record.conflicts?.[identityButton.modelData.key]
                            }
                            onClicked: {
                                if (modelData.key === "name" && root.useTouchKeyboard)
                                    roadNameKeyboard.openWithText(modelData.value || "")
                                else
                                    fieldEditor.openFor(modelData)
                            }
                        }
                    }
                }

                Label {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: {
                        const recordId = root.record.record || ""
                        const bluetooth = root.record.bluetoothId
                        if (!bluetooth)
                            return recordId
                        return (recordId ? recordId + "  ·  " : "") + "Bluetooth ID: " + bluetooth
                    }
                    wrapMode: Text.WordWrap
                    color: "#b5c9e5"
                    font.pixelSize: 19
                }

                Label {
                    visible: !!root.record.lcsDeviceType
                    Layout.topMargin: root.fixedCompact ? 4 : 8
                    text: (root.record.lcsDeviceType || "") + " Configuration"
                    color: "white"
                    font.pixelSize: 23
                    font.bold: true
                }
                StateInfoGrid {
                    id: amc2Device
                    objectName: "lcsDeviceConfiguration"
                    Layout.fillWidth: true
                    columns: 3
                    compact: !root.scrollable
                    tileHeight: root.fixedCompact ? 52 : root.scrollable ? 84 : 64
                    rows: root.amc2Info || root.record.sensorTrack
                        ? root.record.lcsConfiguration.slice(0, 3) : root.record.lcsConfiguration || []
                    visible: rows.length > 0
                }
                StateInfoGrid {
                    id: amc2Motors
                    objectName: "amc2MotorConfiguration"
                    Layout.fillWidth: true
                    columns: 2
                    compact: !root.scrollable
                    tileHeight: amc2Device.tileHeight
                    rows: root.amc2Info ? root.record.lcsConfiguration.slice(3) : []
                    visible: rows.length > 0
                }
                StateInfoGrid {
                    Layout.fillWidth: true
                    columns: 1
                    compact: true
                    tileHeight: amc2Device.tileHeight
                    rows: root.record.sensorTrack ? root.record.lcsConfiguration.slice(3, 4) : []
                    visible: rows.length > 0
                }
                StateInfoGrid {
                    Layout.fillWidth: true
                    columns: 2
                    compact: true
                    tileHeight: amc2Device.tileHeight
                    rows: root.record.sensorTrack ? root.record.lcsConfiguration.slice(4) : []
                    visible: rows.length > 0
                }
                Label {
                    visible: lcsBoard.rows.length > 0
                    Layout.topMargin: root.fixedCompact ? 4 : 8
                    text: "LCS Board Information"
                    color: "white"
                    font.pixelSize: 23
                    font.bold: true
                }
                StateInfoGrid {
                    id: lcsBoard
                    objectName: "lcsBoardInformation"
                    compact: !root.scrollable
                    tileHeight: root.scrollable ? 0 : amc2Device.tileHeight
                    Layout.fillWidth: true
                    columns: 3
                    rows: root.record.lcsBoard || []
                    visible: rows.length > 0
                }
                Label {
                    visible: live.rows.length > 0
                    Layout.topMargin: root.fixedCompact ? 4 : 8
                    text: "Real Time Status"
                    color: "white"
                    font.pixelSize: 23
                    font.bold: true
                }
                StateInfoGrid {
                    id: live
                    compact: root.fixedCompact
                    Layout.fillWidth: true
                    rows: root.record.live || []
                    visible: rows.length > 0
                }
                Label {
                    visible: membership.rows.length > 0
                    Layout.topMargin: root.fixedCompact ? 4 : 8
                    text: "Consist Details"
                    color: "white"
                    font.pixelSize: 23
                    font.bold: true
                }
                StateInfoGrid {
                    id: membership
                    compact: root.fixedCompact
                    objectName: "consistDetails"
                    Layout.fillWidth: true
                    rows: root.record.membership || []
                    visible: rows.length > 0
                }
            }
        }

        RowLayout {
            Layout.fillWidth: root.addingRecord
            visible: !root.readOnly || root.showCloseButton
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: root.fixedCompact && !(root.deckLayout && root.inlineIdentity)
                ? 0 : metrics.footerOffset(buttonHeight, parent.spacing)
            spacing: root.addingRecord ? 10 : 18
            readonly property int buttonHeight: root.addingRecord ? actionHeight
                : root.fixedCompact ? 44 : root.scrollable ? 70 : 52
            readonly property int actionCount: root.record.creating || root.addingAccessory ? 2
                : 1 + (root.showCloseButton ? 1 : 0) + (root.inlineIdentity ? 1 : 0)
            readonly property real actionWidth: Math.max(0, Math.min(
                root.addingRecord ? Infinity : metrics.footerActionWidth,
                (panelLayout.width - spacing * (actionCount - 1)) / actionCount))
            readonly property int actionHeight: metrics.footerActionHeight(22)
            objectName: "stateInfoFooter"
            id: recordFooter

            ClearRecordButton {
                objectName: "stateInfoClearButton"
                visible: !root.readOnly && !root.record.creating && !root.addingAccessory
                enabled: !!root.record.canClear
                Layout.fillWidth: false
                Layout.minimumWidth: recordFooter.actionWidth
                Layout.preferredWidth: recordFooter.actionWidth
                Layout.maximumWidth: recordFooter.actionWidth
                Layout.minimumHeight: recordFooter.actionHeight
                Layout.preferredHeight: recordFooter.actionHeight
                Layout.maximumHeight: recordFooter.actionHeight
                Layout.alignment: Qt.AlignHCenter
                font.pixelSize: 22
                onActivated: root.controller.clear()
            }
            RecordFooterButton {
                objectName: "closeStateInfoButton"
                visible: root.showCloseButton || root.addingAccessory || !!root.record.creating
                text: root.addingAccessory || (root.record.creating && !root.record.busy) ? "Cancel" : "Close"
                onClicked: root.closeRequested()
            }
            RecordFooterButton {
                id: saveAccessoryIdentity
                objectName: "saveAccessoryIdentity"
                visible: !root.readOnly && root.inlineIdentity && !root.addingAccessory
                text: "Save"
                selected: true
                enabled: !!root.record.editable && !root.record.conflictMessage && root.accessoryIdentityDirty && accessoryNumber.acceptableInput
                onClicked: {
                    const edits = {}
                    if (accessoryName.text !== root.initialAccessoryName)
                        edits.name = accessoryName.text
                    if (accessoryNumber.text !== root.initialAccessoryNumber)
                        edits.number = accessoryNumber.text
                    root.submittedAccessoryIdentity = {
                        id: root.record.tmccId, name: accessoryName.text, number: accessoryNumber.text
                    }
                    if (!root.controller.saveAccessoryIdentity(edits)) root.submittedAccessoryIdentity = null
                }
            }
            RecordFooterButton {
                objectName: "addAccessoryButton"
                visible: root.addingAccessory
                text: "Add Accessory"
                selected: true
                enabled: !root.record.busy && accessoryId.acceptableInput && root.newAccessoryAddressStatus !== "lcs" &&
                         accessoryName.text.trim().length > 0 && accessoryNumber.acceptableInput &&
                         accessoryNumber.text.length > 0
                onClicked: {
                    if (root.controller.accessoryAddressStatus(Number(accessoryId.text)) === "existing")
                        overwriteAccessory.open()
                    else
                        root.controller.addAccessory(Number(accessoryId.text), accessoryName.text, accessoryNumber.text, false)
                }
            }
            RecordFooterButton {
                objectName: "addEngineButton"
                visible: !!root.record.creating
                text: "Add Engine"
                enabled: !!root.record.canCreate
                selected: true
                onClicked: root.controller.create()
            }
        }

        Item {
            visible: root.compactAccessoryIdentity
            Layout.fillHeight: true
            Layout.preferredHeight: 0
        }
    }

    MouseArea {
        anchors.fill: parent
        visible: fieldEditor.visible
        onWheel: event => event.accepted = true
    }

    TmccKeypad {
        popupOwner: root
        id: accessoryIdPad
        title: "Accessory TMCC ID"
        onSubmitted: tmccId => {
            accessoryId.text = String(tmccId)
            root.completeNewAccessoryAddress()
            accessoryIdPad.close()
        }
    }

    Dialog {
        id: overwriteAccessory
        PanePopupScope { popup: overwriteAccessory; owner: root }
        objectName: "overwriteAccessory"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(500, parent.width - 24)
        modal: true
        title: "Accessory " + accessoryId.text + " already exists"
        contentItem: Label {
            text: "Replace its identity and program the accessory at this TMCC ID?"
            wrapMode: Text.WordWrap
        }
        footer: RowLayout {
            spacing: 10
            FooterButton {
                text: "Cancel"
                onClicked: overwriteAccessory.close()
            }
            FooterButton {
                text: "Replace Accessory"
                selected: true
                onClicked: {
                    overwriteAccessory.close()
                    root.controller.addAccessory(Number(accessoryId.text), accessoryName.text, accessoryNumber.text, true)
                }
            }
        }
    }

    TmccKeypad {
        popupOwner: root
        id: accessoryNumberPad
        title: "Road Number"
        minimumId: 0
        maximumId: 9999
        allowEmpty: true
        onSubmitted: {
            root.populatedAccessoryNumber = ""
            accessoryNumber.text = entryText
            close()
        }
    }

    SearchKeyboard {
        popupOwner: root
        id: roadNameKeyboard
        title: "Road Name"
        EditConflictTint { parent: roadNameKeyboard.background; conflicted: !!root.record.conflicts?.name }
        titleCaseEnabled: true
        entryLimit: 31
        saveEntry: function(text) {
            if (root.controller.edit("name", text))
                return !root.record.busy
            errorText = root.controller.model.status || "Unable to save the road name."
            return false
        }
    }

    Popup {
        id: fieldEditor
        PanePopupScope { popup: fieldEditor; owner: root; saveButton: fieldSave; cancelButton: fieldCancel }
        objectName: "stateInfoFieldEditor"
        property var field: ({})
        property string errorText: ""
        readonly property bool roadName: field.key === "name"
        readonly property bool numeric: field.key === "number"
        readonly property bool choice: !!field.options && field.options.length > 0
        readonly property bool engineTypeList: choice && field.key === "type"
        readonly property real editorScale: choice ? 1.25 : 1
        readonly property bool roomyEditor: Overlay.overlay.height >= 900
        readonly property int choiceHeight: Math.round(50 * editorScale * (roomyEditor ? 1.5 : 1))
        readonly property int choiceGap: roomyEditor ? 24 : Math.round(10 * editorScale)
        readonly property real choiceBodyHeight: Math.max(choiceHeight, parent.height - 200)
        readonly property bool shortList: choice && !engineTypeList && field.options.length <= 6
            && field.options.length * (choiceHeight + choiceGap) - choiceGap <= choiceBodyHeight
        readonly property bool scrollChoices: choice && (engineTypeList || (!shortList && field.options.length <= 6))
        readonly property string originalValue: field.value === undefined || field.value === null ? "" : String(field.value)
        readonly property bool hasUnsavedChanges: visible && (choice
            ? picker.currentIndex >= 0 && String(picker.currentValue) !== originalValue
            : entry.text.trim() !== originalValue.trim())

        Timer {
            id: revealEngineType
            interval: 60
            onTriggered: {
                if (fieldEditor.visible && picker.currentIndex >= 0) {
                    engineTypes.forceLayout()
                    engineTypes.positionViewAtIndex(picker.currentIndex, ListView.Center)
                }
            }
        }

        component FieldChoice: InfoButton {
            required property int index
            required property var modelData
            text: modelData.label
            font.pixelSize: Math.round(18 * fieldEditor.editorScale)
            selected: picker.currentIndex === index
            Accessible.checkable: true
            Accessible.checked: selected
            onClicked: picker.currentIndex = index
        }

        function openFor(row) {
            field = row
            errorText = ""
            entry.text = row.value === undefined || row.value === null ? "" : String(row.value)
            picker.currentIndex = choice ? picker.indexOfValue(row.value) : -1
            open()
            if (scrollChoices)
                revealEngineType.restart()
            if (!choice) {
                entry.forceActiveFocus()
                entry.cursorPosition = entry.length
            }
        }

        function submit() {
            if (choice && picker.currentIndex < 0)
                return false
            if (root.controller.edit(field.key, choice ? String(picker.currentValue) : entry.text)) {
                if (!root.record.busy) close()
                return true
            }
            errorText = root.controller.model.status || "Unable to save this field."
            return false
        }

        parent: Overlay.overlay
        width: Math.min(parent.width - 24, roadName ? 600 : (numeric ? 560 : 480 * editorScale))
        x: (parent.width - width) / 2
        y: Math.max(12, (parent.height - height) / 2)
        padding: Math.round(16 * editorScale)
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape
        background: Rectangle {
            color: "#102858"; radius: 12; border.color: "#7094c0"
            EditConflictTint { conflicted: !!root.record.conflicts?.[fieldEditor.field.key] }
        }
        contentItem: ColumnLayout {
            spacing: Math.round(10 * fieldEditor.editorScale)
            Label {
                text: fieldEditor.field.label || ""
                color: "white"
                font.pixelSize: Math.round(24 * fieldEditor.editorScale)
                font.bold: true
            }
            FeedbackComboBox {
                id: picker
                visible: fieldEditor.choice && !fieldEditor.shortList && !fieldEditor.scrollChoices
                Layout.fillWidth: true
                Layout.preferredHeight: Math.round(54 * fieldEditor.editorScale * (fieldEditor.roomyEditor ? 1.5 : 1))
                textRole: "label"
                valueRole: "value"
                model: fieldEditor.field.options || []
                font.pixelSize: Math.round(18 * fieldEditor.editorScale)
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: fieldEditor.shortList
                spacing: fieldEditor.choiceGap
                Repeater {
                    model: fieldEditor.shortList ? fieldEditor.field.options : []
                    FieldChoice {
                        Layout.fillWidth: true
                        Layout.preferredHeight: fieldEditor.choiceHeight
                    }
                }
            }
            ListView {
                id: engineTypes
                visible: fieldEditor.scrollChoices
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(fieldEditor.choiceBodyHeight,
                    Math.min(count, 5) * (fieldEditor.choiceHeight + spacing) - (count > 0 ? spacing : 0))
                clip: true
                spacing: fieldEditor.choiceGap
                boundsBehavior: Flickable.StopAtBounds
                model: fieldEditor.scrollChoices ? fieldEditor.field.options : []
                ScrollBar.vertical: ListScrollBar { id: typeScrollBar }
                delegate: FieldChoice {
                    width: engineTypes.width - typeScrollBar.gutterWidth
                    height: fieldEditor.choiceHeight
                }
            }
            RowLayout {
                visible: !fieldEditor.choice
                Layout.fillWidth: true
                TextField {
                    id: entry
                    EditConflictTint { parent: entry.background; conflicted: !!root.record.conflicts?.[fieldEditor.field.key] }
                    objectName: "stateInfoFieldEntry"
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.round((fieldEditor.numeric ? 68 : 52)
                        * (fieldEditor.roomyEditor ? 1.5 : 1))
                    maximumLength: fieldEditor.numeric ? 4 : 31
                    inputMethodHints: fieldEditor.numeric ? Qt.ImhDigitsOnly : Qt.ImhNone
                    selectByMouse: true
                    font.pixelSize: 20
                    onAccepted: fieldEditor.submit()
                }
                TitleCaseButton {
                    visible: fieldEditor.roadName
                    field: entry
                    Layout.preferredHeight: entry.Layout.preferredHeight
                }
                RosterBackspaceButton {
                    visible: fieldEditor.field.key === "name"
                    field: entry
                    Accessible.name: "Backspace road name"
                    Layout.preferredHeight: entry.Layout.preferredHeight
                }
            }
            GridLayout {
                visible: fieldEditor.numeric
                Layout.fillWidth: true
                columns: 3
                rowSpacing: 8
                columnSpacing: 8
                Repeater {
                    model: fieldEditor.numeric ? ["1", "2", "3", "4", "5", "6", "7", "8", "9", "Clear", "0", "⌫"] : []
                    FooterButton {
                        required property string modelData
                        text: modelData
                        Layout.preferredHeight: 74
                        font.pixelSize: 26
                        onClicked: {
                            if (modelData === "Clear") {
                                entry.clear()
                            } else if (modelData === "⌫") {
                                const end = entry.selectionEnd
                                const start = entry.selectedText.length ? entry.selectionStart : Math.max(0, end - 1)
                                entry.remove(start, end)
                            } else {
                                const start = entry.selectionStart
                                entry.remove(start, entry.selectionEnd)
                                entry.insert(start, modelData)
                            }
                        }
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                visible: text.length > 0
                text: fieldEditor.errorText || root.record.conflictMessage || ""
                wrapMode: Text.WordWrap
                color: "#ffd4d8"
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: fieldEditor.choice ? root.choiceFooterGap : root.fieldFooterGap
                spacing: 18
                FooterButton {
                    id: fieldCancel
                    text: fieldEditor.choice || fieldEditor.roadName ? "Cancel" : "Close"
                    Layout.preferredHeight: Math.round(56 * fieldEditor.editorScale)
                    font.pixelSize: Math.round(18 * fieldEditor.editorScale)
                    onClicked: fieldEditor.close()
                }
                FooterButton {
                    id: fieldSave
                    text: fieldEditor.roadName ? "Save" : "Apply"
                    Layout.preferredHeight: Math.round(56 * fieldEditor.editorScale)
                    font.pixelSize: Math.round(18 * fieldEditor.editorScale)
                    selected: true
                    enabled: !root.record.conflictMessage && (fieldEditor.choice ? picker.currentIndex >= 0 :
                             !root.record.creating || entry.text.trim().length > 0)
                    onClicked: fieldEditor.submit()
                }
            }
        }
    }
}

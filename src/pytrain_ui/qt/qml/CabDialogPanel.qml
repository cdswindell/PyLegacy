import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root

    PanelMetrics { id: metrics }
    required property var cab
    property bool deckLayout: false
    property string panelKey: ""
    property string title: ""
    property string category: ""
    property var actions: []
    readonly property bool threeColumnChoices: category === "Arrive/Depart" ||
        (panelKey === "crew" && category === "Acknowledge")
    readonly property bool passengerPanel: ["conductor", "station", "steward"].includes(panelKey)
    readonly property var categories: {
        if (panelKey === "lights")
            return Array.from(new Set(actions.map(action => action.section)))
                .sort((first, second) => first.localeCompare(second))
        const order = panelKey === "crew"
            ? ["Acknowledge", "Conductor", "Arrive/Depart", "Station", "Status", "Steward", "General", "Etc"]
            : ["Arrive/Depart", "General", "Speed"]
        return order.filter(name => actions.some(action => action.section === name))
    }

    readonly property int choiceHeight: 74
    readonly property int choiceSpacing: deckLayout ? 8 : 18
    readonly property int sectionGap: deckLayout ? 8 : metrics.sectionGap
    readonly property bool contentOverflows: choicesView.contentHeight > choicesView.availableHeight + 1
    readonly property real scrollOffset: choicesView.contentItem ? choicesView.contentItem.contentY : 0
    property real lastScrollY: 0
    property int scrollDirection: 1
    readonly property string scrollHint: scrollOffset <= 1 ? "↓ More Below"
        : scrollOffset >= choicesView.contentHeight - choicesView.availableHeight - 1 ? "↑ More Above"
        : scrollDirection > 0 ? "↓ More Below" : "↑ More Above"
    onScrollOffsetChanged: {
        if (scrollOffset > lastScrollY + 0.5) scrollDirection = 1
        else if (scrollOffset < lastScrollY - 0.5) scrollDirection = -1
        lastScrollY = scrollOffset
    }
    readonly property int sectionHeadingHeight: 26
    readonly property var speedOrder: ["STOP_HOLD", "RESTRICTED", "SLOW", "MEDIUM", "LIMITED", "NORMAL", "HIGHBALL"]
    readonly property var inlineSections: {
        if (panelKey === "conductor") {
            return ["Dialogs", "Actions"].map(name => ({
                name, commands: sortedActions(name), columns: 2, buttonHeight: choiceHeight
            })).filter(section => section.commands.length > 0)
        }
        if (category || passengerPanel)
            return []

        const candidates = panelKey === "lights"
            ? ["Rule 17", "Marker Lights", "Tender Lights", "Ditch Lights"]
            : panelKey === "tower" ? ["General", "Speed"] : ["General"]
        const sections = []
        let sectionsHeight = 0
        for (const name of candidates) {
            const commands = sortedActions(name)
            if (!commands.length)
                continue

            const ditchLights = name === "Ditch Lights"
            if (ditchLights && choicesView.availableWidth < 540)
                continue
            const centered = panelKey === "tower" && name === "General"
            const columns = centered ? 2 : ditchLights ? 4 : 3
            const buttonHeight = ditchLights ? 86 : choiceHeight
            const rows = Math.ceil(commands.length / columns)
            const categoryRows = Math.ceil((categories.length - sections.length - 1) / 2)
            const sectionGap = categoryRows || sections.length ? root.sectionGap : 0
            const sectionHeight = sectionHeadingHeight + rows * (buttonHeight + choiceSpacing) + sectionGap
            const categoriesHeight = categoryRows * (choiceHeight + choiceSpacing)
            if (categoriesHeight + sectionsHeight + sectionHeight <= choicesView.availableHeight) {
                sections.push({name, commands, columns, buttonHeight, centered})
                sectionsHeight += sectionHeight + choiceSpacing
            }
        }
        return sections
    }

    readonly property var choices: panelKey === "conductor" ? []
        : passengerPanel
        ? sortedActions()
        : category ? sortedActions(category)
        : categories.filter(name => !inlineSections.some(section => section.name === name))
            .map(name => ({label: name, command: ""}))

    function speedRank(command) {
        const match = /^(TOWER|ENGINEER)_SPEED_(.+)$/.exec(command)
        return match ? speedOrder.indexOf(match[2]) : -1
    }

    function sortedActions(section) {
        const commands = actions.filter(action => !section || action.section === section)
        if (panelKey === "tower" && section === "Speed")
            return commands.sort((first, second) => {
                const firstRank = speedRank(first.command) || speedOrder.length
                const secondRank = speedRank(second.command) || speedOrder.length
                return firstRank - secondRank
            })
        if (panelKey === "crew" && section === "Acknowledge") {
            const rank = action => {
                if (action.command.startsWith("ENGINEER_ACK_CLEAR"))
                    return 0
                const speed = speedRank(action.command)
                if (speed > 0)
                    return speed
                return speed === 0 ? speedOrder.length + 1 : speedOrder.length
            }
            return commands.sort((first, second) => rank(first) - rank(second) ||
                                 first.label.localeCompare(second.label))
        }
        if (panelKey === "crew" && (section === "Etc" || section === "Station"))
            return commands
        if (panelKey === "crew" && section === "Status") {
            const order = ["Fuel Level", "Fuel Refilled", "Water Level", "Water Refilled", "Current Speed"]
            return commands.sort((first, second) => order.indexOf(first.label) - order.indexOf(second.label))
        }
        if (section === "Arrive/Depart") {
            const order = ["All Clear", "Arriving", "Arrived", "Depart Ok", "Depart Denied", "Departed"]
            return commands.sort((first, second) => order.indexOf(first.label) - order.indexOf(second.label))
        }
        if (panelKey === "tower" && section === "General") {
            const order = ["Start Up", "Shut Down", "Contextual", "Emergency"]
            return commands.sort((first, second) => order.indexOf(first.label) - order.indexOf(second.label))
        }
        return commands.sort((first, second) => first.label.localeCompare(second.label))
    }

    function resetScroll() {
        if (choicesView.contentItem) choicesView.contentItem.contentY = 0
        lastScrollY = 0
        scrollDirection = 1
    }
    onCategoryChanged: resetScroll()
    onPanelKeyChanged: resetScroll()

    function openFor(key) {
        title = cab.panelTitle(key)
        actions = cab.panelModel(key)
        category = ""
        panelKey = key
        choicesView.contentItem.contentY = 0
    }

    function back() {
        if (category) category = ""
        else close()
    }

    function close() {
        panelKey = ""
        category = ""
    }

    visible: panelKey.length > 0
    clip: true
    color: "#102858"
    radius: 12
    border.color: "#617f9f"

    // Keep taps and scrolling in the panel from reaching controls it covers.
    MouseArea {
        anchors.fill: parent
        onWheel: function(event) { event.accepted = true }
    }

    Shortcut {
        sequence: "Escape"
        enabled: root.visible
        onActivated: root.close()
    }

    component DialogButton: DialogActionButton {
        id: button
        property bool navigates: false
        padding: 10
        font.pixelSize: 24
        font.bold: true
        rightPadding: navigates ? 36 : padding
        contentItem: BevelCaption {
            depressed: button.down
            text: button.text
            font: button.font
            color: "#f5f7fa"
            wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        Text {
            visible: button.navigates
            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: "›"
            font.pixelSize: 32
            color: "#a4d8ff"
        }
        background: ButtonFace {
            depressed: button.down
            selected: button.navigates
            focused: button.activeFocus
        }
    }

    component ChoiceButton: DialogButton {
        id: choice
        required property var modelData
        readonly property bool opensCategory: !modelData.command
        speedChevrons: Math.max(0, root.speedRank(modelData.command))
        topPadding: speedChevrons > 0 ? 32 : padding

        SpeedChevrons {
            anchors.top: parent.top
            anchors.topMargin: 8
            anchors.horizontalCenter: parent.horizontalCenter
            width: implicitWidth
            height: implicitHeight
            count: choice.speedChevrons
        }
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0
        Layout.preferredHeight: Math.max(root.choiceHeight, implicitHeight)
        text: {
            if (root.cab.isSteam && modelData.section === "Status") {
                if (modelData.command === "ENGINEER_FUEL_LEVEL")
                    return "Coal Level"
                if (modelData.command === "ENGINEER_FUEL_REFILLED")
                    return "Coal Refilled"
            }
            return modelData.label === "Depart Ok" ? "Depart OK" : modelData.label
        }
        navigates: opensCategory
        onClicked: {
            if (opensCategory) {
                root.category = modelData.label
            } else if (root.panelKey === "lights" || root.passengerPanel) {
                root.cab.triggerPanelCommand(modelData.command)
            } else {
                root.cab.playDialog(modelData.command)
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: root.deckLayout ? 8 : 16

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            DialogButton {
                visible: root.category !== ""
                Layout.preferredWidth: 124
                Layout.preferredHeight: 58
                text: "Back"
                onClicked: root.back()
            }
            Label {
                Layout.fillWidth: true
                text: root.category || root.title
                font.pixelSize: 24
                font.bold: true
                color: "#f5f7fa"
                wrapMode: Text.WordWrap
            }
        }

        ScrollView {
            id: choicesView
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.preferredHeight: choicesGrid.implicitHeight
            Layout.maximumHeight: root.deckLayout ? Infinity : choicesGrid.implicitHeight
            contentWidth: availableWidth
            contentHeight: choicesGrid.implicitHeight
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical: ScrollBar {
                id: choicesScrollBar
                policy: ScrollBar.AsNeeded
                Binding { target: choicesScrollBar; property: "parent"; when: root.deckLayout; value: choicesView; restoreMode: Binding.RestoreBindingOrValue }
                Binding { target: choicesScrollBar; property: "x"; when: root.deckLayout; value: choicesView.availableWidth - choicesScrollBar.width; restoreMode: Binding.RestoreBindingOrValue }
                Binding { target: choicesScrollBar; property: "y"; when: root.deckLayout; value: choicesView.topPadding; restoreMode: Binding.RestoreBindingOrValue }
                Binding { target: choicesScrollBar; property: "height"; when: root.deckLayout; value: choicesView.availableHeight; restoreMode: Binding.RestoreBindingOrValue }
                Binding {
                    target: choicesScrollBar
                    property: "visible"
                    when: root.deckLayout
                    value: root.contentOverflows
                    restoreMode: Binding.RestoreBindingOrValue
                }
            }

            GridLayout {
                width: choicesView.availableWidth
                id: choicesGrid
                Binding {
                    target: choicesGrid
                    property: "width"
                    when: root.deckLayout
                    value: Math.max(0, choicesView.availableWidth
                        - (root.contentOverflows ? choicesScrollBar.width + 6 : 0))
                    delayed: true
                    restoreMode: Binding.RestoreBindingOrValue
                }
                columns: root.threeColumnChoices ? 3 : 2
                rowSpacing: root.choiceSpacing
                columnSpacing: root.choiceSpacing

                Label {
                    visible: root.actions.length === 0
                    Layout.columnSpan: choicesGrid.columns
                    Layout.fillWidth: true
                    text: root.panelKey === "lights" ? "No lighting commands available" : "No dialogs available"
                    font.pixelSize: 20
                    color: "#bad4ea"
                    wrapMode: Text.WordWrap
                }

                Repeater {
                    model: root.choices
                    ChoiceButton {
                        readonly property bool centeredStatus: root.category === "Status" &&
                                                               modelData.command === "ENGINEER_SPEED"
                        Layout.fillHeight: root.threeColumnChoices
                        Layout.columnSpan: centeredStatus ? 2 : 1
                        Layout.alignment: centeredStatus ? Qt.AlignHCenter : Qt.AlignVCenter
                        Layout.maximumWidth: centeredStatus ? (choicesGrid.width - root.choiceSpacing) / 2 : -1
                    }
                }

                Repeater {
                    model: root.inlineSections
                    ColumnLayout {
                        id: inlineSection
                        required property int index
                        required property var modelData
                        Layout.topMargin: index > 0 || root.choices.length > 0 ? root.sectionGap : 0
                        Layout.columnSpan: choicesGrid.columns
                        Layout.fillWidth: true
                        spacing: root.choiceSpacing

                        Label {
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.sectionHeadingHeight
                            text: inlineSection.modelData.name === "General" ? "General Dialogs" : inlineSection.modelData.name
                            font.pixelSize: 20
                            font.bold: true
                            color: "#bad4ea"
                        }

                        GridLayout {
                            Layout.fillWidth: !inlineSection.modelData.centered
                            Layout.alignment: Qt.AlignHCenter
                            Layout.preferredWidth: inlineSection.modelData.centered
                                ? (2 * inlineSection.width - root.choiceSpacing) / 3 : -1
                            columns: inlineSection.modelData.columns
                            rowSpacing: root.choiceSpacing
                            columnSpacing: root.choiceSpacing

                            Repeater {
                                model: inlineSection.modelData.commands
                                ChoiceButton {
                                    required property int index
                                    Layout.row: Math.floor(index / inlineSection.modelData.columns)
                                    Layout.column: inlineSection.modelData.name === "Speed" &&
                                                   speedChevrons === 0 && modelData.command.endsWith("_STOP_HOLD")
                                                   ? 1 : index % inlineSection.modelData.columns
                                    Layout.preferredHeight: Math.max(inlineSection.modelData.buttonHeight, implicitHeight)
                                }
                            }
                        }
                    }
                }
            }
        }

        Label {
            objectName: "cabDialogScrollHint"
            visible: root.deckLayout && root.contentOverflows
            Layout.fillWidth: true
            text: root.scrollHint
            color: "#bcd9f0"
            font.pixelSize: 16
            horizontalAlignment: Text.AlignHCenter
        }

        RowLayout {
            id: footer
            Layout.topMargin: root.deckLayout ? 0 : metrics.footerOffset(implicitHeight, parent.spacing)
            readonly property bool lightsPanel: root.panelKey === "lights"
            readonly property int buttonHeight: metrics.footerActionHeight(24)
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: lightsPanel
            Layout.preferredWidth: lightsPanel ? -1 : 160
            spacing: root.choiceSpacing

            DialogButton {
                visible: footer.lightsPanel
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: footer.buttonHeight
                text: "Aux 2"
                onClicked: root.cab.triggerPanelCommand("AUX2_OPTION_ONE")
            }

            DialogButton {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: footer.buttonHeight
                text: "Close"
                onClicked: root.close()
            }

            DialogButton {
                visible: footer.lightsPanel && root.cab.isLegacy
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.preferredHeight: footer.buttonHeight
                text: "Cab"
                onClicked: root.cab.triggerPanelCommand("CAB_AUTO")
            }
        }

        Item {
            visible: !root.deckLayout
            Layout.fillHeight: true
            Layout.preferredHeight: 0
        }
    }
}

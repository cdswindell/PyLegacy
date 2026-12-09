import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: root
    objectName: "deckControlsHelp"
    required property var controller
    required property Item workspace
    property var sections: controller.controlsGuide
    property int selectedIndex: 0
    readonly property var section: sections.length ? sections[Math.max(0, Math.min(selectedIndex, sections.length - 1))] : null
    readonly property string sectionId: section ? section.id : ""
    readonly property bool overflowing: helpScroll.contentHeight > helpScroll.height + 1
    property real lastScrollY: 0
    property int scrollDirection: 1
    property var stickScrolls: ({})
    readonly property real stickScroll: Object.values(stickScrolls).reduce(
        (current, value) => Math.abs(value) > Math.abs(current) ? value : current, 0)
    readonly property string scrollHint: helpScroll.contentY <= 1 ? "↓ More Below"
        : helpScroll.contentY >= helpScroll.contentHeight - helpScroll.height - 1 ? "↑ More Above"
        : scrollDirection > 0 ? "↓ More Below" : "↑ More Above"
    PanePopupScope { popup: root; owner: root.workspace; paneScoped: false; fillBounds: true; margin: 8 }
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: parent ? parent.width - 16 : 960
    height: parent ? parent.height - 16 : 640
    padding: 16
    modal: true
    visible: controller.controlsVisible
    closePolicy: Popup.CloseOnEscape
    onClosed: {
        stickScrolls = ({})
        if (controller.controlsVisible) controller.closeControls()
    }
    onOpened: {
        stickScrolls = ({})
        Qt.callLater(selectOpeningSection)
    }
    function selectOpeningSection() {
        if (!visible) return
        let openingIndex = 0
        for (let index = 0; index < sections.length; ++index) {
            if (sections[index].id === controller.controlsCategory) {
                openingIndex = index
                break
            }
        }
        selectSection(openingIndex)
    }

    function resetScroll() {
        helpScroll.cancelFlick()
        helpScroll.contentY = 0
        lastScrollY = 0
        scrollDirection = 1
        Qt.callLater(function() {
            helpScroll.contentY = 0
            lastScrollY = 0
            scrollDirection = 1
        })
    }
    function selectSection(index) {
        selectedIndex = Math.max(0, Math.min(sections.length - 1, index))
        if (categoryTabs.currentIndex !== selectedIndex) categoryTabs.currentIndex = selectedIndex
        resetScroll()
    }
    function scrollByPixels(delta) {
        helpScroll.cancelFlick()
        helpScroll.contentY = Math.max(0, Math.min(Math.max(0, helpScroll.contentHeight - helpScroll.height),
            helpScroll.contentY + delta))
    }

    background: Rectangle { color: "#0a2952"; border.color: "#527ca0"; radius: 10 }
    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            Label { text: "Controls & Bindings"; color: "#ffffff"; font.pixelSize: 28; font.bold: true }
            Label { text: "Active Controller Profile"; color: "#b4cfe6"; font.pixelSize: 16 }
            Item { Layout.fillWidth: true }
            Label {
                text: "Opened From: " + root.controller.controlsContextTitle
                color: "#b4cfe6"
                font.pixelSize: 16
            }
        }
        TabBar {
            id: categoryTabs
            objectName: "deckControlsTabs"
            readonly property bool overflowing: tabList.contentWidth > tabList.width + 0.5
            implicitWidth: 0
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            contentHeight: 58
            Layout.preferredHeight: contentHeight + (overflowing ? 12 : 0)
            padding: 0
            spacing: 7
            currentIndex: root.selectedIndex
            onCurrentIndexChanged: if (currentIndex >= 0 && currentIndex !== root.selectedIndex)
                root.selectSection(currentIndex)
            background: Item {}
            contentItem: ListView {
                id: tabList
                objectName: "deckControlsTabList"
                model: categoryTabs.contentModel
                currentIndex: categoryTabs.currentIndex
                orientation: ListView.Horizontal
                spacing: categoryTabs.spacing
                clip: true
                interactive: contentWidth > width
                boundsBehavior: Flickable.StopAtBounds
                function revealSelected() {
                    if (currentIndex >= 0 && currentIndex < count) {
                        forceLayout()
                        positionViewAtIndex(currentIndex, ListView.Contain)
                    }
                }
                onCurrentIndexChanged: Qt.callLater(revealSelected)
                onWidthChanged: Qt.callLater(revealSelected)
                ScrollBar.horizontal: ListScrollBar {
                    objectName: "deckControlsTabScrollBar"
                    visible: categoryTabs.overflowing
                    width: tabList.width
                    height: 10
                }
            }
            Repeater {
                model: root.sections
                delegate: CabPageTab {
                    required property var modelData
                    objectName: "deckControlsCategory-" + modelData.id
                    width: Math.max(170, Math.floor((root.width - root.leftPadding - root.rightPadding
                        - categoryTabs.spacing * Math.max(0, root.sections.length - 1)) / Math.max(1, root.sections.length)))
                    height: 58
                    labelPixelSize: 20
                    text: modelData.title
                }
            }
        }
        Rectangle {
            objectName: "deckControlsBody"
            Layout.topMargin: -8
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            color: "#0b2b55"
            border.color: "#426f96"
            radius: 7
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 14
                    Label { text: root.section ? root.section.title : ""; color: "#ffffff"; font.pixelSize: 24; font.bold: true }
                    Label {
                        Layout.fillWidth: true
                        text: root.section ? root.section.description : ""
                        color: "#b4cfe6"
                        font.pixelSize: 16
                        wrapMode: Text.WordWrap
                    }
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 0
                    Flickable {
                        id: helpScroll
                        objectName: "deckControlsScroll"
                        anchors.fill: parent
                        clip: true
                        contentWidth: width
                        contentHeight: columns.implicitHeight + 20
                        flickableDirection: Flickable.VerticalFlick
                        boundsBehavior: Flickable.StopAtBounds
                        onContentYChanged: {
                            if (Math.abs(contentY - root.lastScrollY) > 0.5)
                                root.scrollDirection = contentY > root.lastScrollY ? 1 : -1
                            root.lastScrollY = contentY
                        }
                        ScrollBar.vertical: ListScrollBar { id: guideScrollBar; objectName: "deckControlsScrollBar" }
                        Row {
                            id: columns
                            width: Math.max(0, helpScroll.width - guideScrollBar.gutterWidth)
                            y: 10
                            spacing: 32
                            Repeater {
                                model: 2
                                delegate: DeckControlsColumn {
                                    required property int index
                                    objectName: "deckControlsColumn" + index
                                    width: Math.max(0, (columns.width - columns.spacing) / 2)
                                    groups: root.section && root.section.columns[index] ? root.section.columns[index].groups : []
                                }
                            }
                        }
                    }
                    Rectangle {
                        objectName: "deckControlsDivider"
                        x: columns.width / 2
                        y: 8
                        width: 1
                        height: Math.max(0, parent.height - 16)
                        color: "#7893ab"
                        opacity: 0.45
                    }
                }
                Label {
                    objectName: "deckControlsScrollHint"
                    Layout.fillWidth: true
                    visible: root.overflowing
                    text: root.scrollHint
                    color: "#bcd9f0"
                    font.pixelSize: 16
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 20
            Label {
                Layout.fillWidth: true
                text: root.controller.controlsNavigationHint
                color: "#b4cfe6"
                font.pixelSize: 16
                wrapMode: Text.WordWrap
            }
            FunctionButton {
                objectName: "deckControlsClose"
                Layout.preferredWidth: 200
                Layout.preferredHeight: 54
                text: (root.controller.controlsCloseKey.length ? root.controller.controlsCloseKey + "  " : "") + "Close"
                font.pixelSize: 22
                fitLabelWidth: true
                normalColor: "#29495d"
                activateOnRelease: true
                onClicked: root.controller.closeControls()
            }
        }
    }
    Timer {
        interval: 20
        repeat: true
        running: root.visible && Math.abs(root.stickScroll) > 0
        onTriggered: root.scrollByPixels(-root.stickScroll * 360 * interval / 1000)
    }
    Connections {
        target: root.controller
        function onHelpPageRequested(direction) { root.scrollByPixels(direction * helpScroll.height / 2) }
        function onHelpTabRequested(direction) { root.selectSection(root.selectedIndex + direction) }
        function onHelpInputReset() { root.stickScrolls = ({}) }
        function onHelpScrollRequested(stick, value) {
            if (root.visible) root.stickScrolls = Object.assign({}, root.stickScrolls, {[stick]: value})
        }
    }
}

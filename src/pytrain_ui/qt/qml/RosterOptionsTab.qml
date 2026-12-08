import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

CabPageTab {
    id: root
    PanelMetrics { id: metrics }
    required property ListView roster
    required property var filterTabs
    property string previousFilterKey: ""
    property var preferences: null
    property string objectPrefix: "roster"
    property bool showUnnamedVisible: true
    property bool showUnnamed: false
    property bool compact: false
    readonly property int tabWidth: compact ? 92 : 112
    readonly property bool optionsOpen: options.visible
    signal showUnnamedToggled(bool checked)
    function openOptions() {
        if (enabled && visible && !options.visible) {
            previousFilterKey = filterTabs ? filterTabs.selectedKey : ""
            options.open()
        }
    }
    function closeOptions() { options.close() }

    objectName: objectPrefix + "OptionsTab"
    text: "Options"
    checkable: false
    autoExclusive: false
    checked: options.visible
    Layout.preferredWidth: tabWidth
    Layout.minimumWidth: tabWidth
    Layout.maximumWidth: tabWidth
    Layout.preferredHeight: 60
    Layout.minimumHeight: 60
    Layout.maximumHeight: 60
    Layout.alignment: Qt.AlignTop | Qt.AlignRight
    onClicked: openOptions()
    onVisibleChanged: if (!visible) options.close()

    Popup {
        id: options
        PanePopupScope { popup: options; owner: root; centerPopup: false }
        objectName: root.objectPrefix + "OptionsPanel"
        parent: root.roster.parent
        x: Math.max(0, (parent.width - width) / 2)
        y: root.roster.y
        width: Math.min(400, parent.width)
        padding: 16
        modal: true
        dim: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: root.roster.cancelFlick()
        onClosed: {
            if (root.filterTabs) {
                const filters = root.filterTabs.model || []
                const key = filters.some(filter => filter.key === root.previousFilterKey)
                    ? root.previousFilterKey : "ALL"
                root.filterTabs.selected(key)
            }
        }
        background: Rectangle {
            color: "#102858"
            radius: 10
            border.width: 1
            border.color: "#7094c0"
        }
        contentItem: ColumnLayout {
            spacing: 8
            Label {
                text: "Options"
                color: "#f4f6f8"
                font.pixelSize: 28
                font.bold: true
            }
            RosterDisplayControls {
                objectPrefix: root.objectPrefix
                preferences: root.preferences
                showUnnamedVisible: root.showUnnamedVisible
                showUnnamed: root.showUnnamed
                onShowUnnamedToggled: checked => root.showUnnamedToggled(checked)
            }
            CabButton {
                objectName: root.objectPrefix + "OptionsCloseButton"
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 40
                Layout.preferredWidth: 145
                Layout.preferredHeight: metrics.footerActionHeight(font.pixelSize)
                font.pixelSize: 26
                text: "Close"
                activateOnRelease: true
                onClicked: options.close()
            }
        }
    }
}

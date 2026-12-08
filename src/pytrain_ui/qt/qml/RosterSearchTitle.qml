import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property string title
    property string identity: ""
    property bool compact: false
    property bool deckLayout: false
    property bool hasSearch: false
    property string searchText: ""
    property string objectPrefix: "deckRoster"
    readonly property font titleFont: menuTitle.titleFont
    signal activated()
    signal searchRequested()
    signal clearRequested()
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    spacing: 0
    CabMenuTitle {
        id: menuTitle
        fitTitleToWidth: root.deckLayout
        rosterTitle: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        compact: root.compact
        title: root.title
        identity: root.deckLayout && root.hasSearch ? "" : root.identity
        onActivated: root.activated()
    }
    RowLayout {
        visible: root.deckLayout && root.hasSearch
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 4
        Button {
            ButtonHaptics {}
            objectName: root.objectPrefix + "SearchFilter"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: 44
            flat: true
            text: root.searchText
            Accessible.name: "Edit search: " + text
            contentItem: Label {
                text: parent.text
                color: "#c7d1dd"
                font.pixelSize: 16
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            onClicked: root.searchRequested()
        }
        CabButton {
            objectName: root.objectPrefix + "ClearSearch"
            Layout.preferredWidth: 44
            Layout.preferredHeight: 44
            text: "×"
            font.pixelSize: 24
            Accessible.name: "Clear search"
            onClicked: root.clearRequested()
        }
    }
}

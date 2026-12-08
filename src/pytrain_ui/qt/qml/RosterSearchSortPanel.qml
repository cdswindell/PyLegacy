import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: root
    property Item popupOwner: null
    PanePopupScope { popup: root; owner: root.popupOwner; centerPopup: false }
    property string objectPrefix: "deckRoster"
    required property Item headerItem
    required property var searchInput
    required property var addressKeypad
    required property int matchCount
    property real edgeInset: 12
    readonly property Item searchSlot: deckSearchSlot
    readonly property Item sortSlot: deckSortSlot
    signal resetRequested()
    objectName: objectPrefix + "SearchSortPopup"
    x: root.edgeInset
    y: root.headerItem.y + root.headerItem.height + 6
    width: Math.max(0, parent.width - 2 * root.edgeInset)
    padding: 12
    modal: true
    dim: false
    focus: true
    closePolicy: root.searchInput.keyboardOpen || root.addressKeypad.visible ? Popup.NoAutoClose :
        Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onOpened: Qt.callLater(() => {
        if (visible)
            contentItem.forceActiveFocus()
    })
    onClosed: root.searchInput.closeTouchKeyboard()
    background: Rectangle {
        color: "#102858"
        radius: 10
        border.width: 1
        border.color: "#7bacc8"
    }
    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: "Search & Sort"
                font.pixelSize: 24
                font.bold: true
                color: "#f4f6f8"
            }
            CabButton {
                objectName: root.objectPrefix + "SearchSortDone"
                Layout.preferredWidth: 96
                Layout.preferredHeight: 54
                text: "Done"
                font.pixelSize: 20
                onClicked: root.close()
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 12
            ColumnLayout { id: deckSearchSlot; Layout.fillWidth: true }
            ColumnLayout { id: deckSortSlot; Layout.fillWidth: true }
        }
        RowLayout {
            Layout.fillWidth: true
            Label {
                objectName: root.objectPrefix + "SearchMatches"
                Layout.fillWidth: true
                text: root.matchCount + (root.matchCount === 1 ? " match" : " matches")
                color: "#c7d1dd"
                font.pixelSize: 16
            }
            CabButton {
                objectName: root.objectPrefix + "SearchReset"
                Layout.preferredWidth: 96
                Layout.preferredHeight: 54
                text: "Reset"
                font.pixelSize: 20
                onClicked: root.resetRequested()
            }
        }
    }
}

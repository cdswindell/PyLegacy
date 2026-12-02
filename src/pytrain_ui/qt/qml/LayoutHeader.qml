import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GridLayout {
    id: root
    required property var controller
    readonly property real controlScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    property var navigate: function(action) { action() }
    columns: 3
    columnSpacing: 24
    rowSpacing: 6
    readonly property int stopWidth: width < 440 ? 64 : 106
    implicitHeight: Math.max(108 * controlScale, titleLabel.implicitHeight + 64 * controlScale + rowSpacing)

    Item {
        Layout.row: 0; Layout.column: 0; Layout.rowSpan: 2
        Layout.minimumWidth: root.stopWidth
        Layout.preferredWidth: root.stopWidth
        Layout.maximumWidth: root.stopWidth
    }
    Label {
        id: titleLabel
        objectName: "layoutTitle"
        Layout.row: 0; Layout.column: 1
        Layout.fillWidth: true
        text: root.controller.layoutName
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: "#f4f6f8"
        font.pixelSize: (root.width < 440 ? 26 : 32) * root.controlScale
        font.bold: true
    }
    ComboBox {
        id: choiceBox
        objectName: "layoutPanelChooser"
        Layout.row: 1; Layout.column: 1
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.maximumWidth: 420 * root.controlScale
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredHeight: 64 * root.controlScale
        model: root.controller.choices
        textRole: "label"
        valueRole: "key"
        currentIndex: model.findIndex(choice => choice.key === root.controller.panel)
        enabled: count > 1
        Accessible.name: "Choose control panel"
        leftPadding: 0
        rightPadding: 0
        contentItem: Text {
            text: choiceBox.displayText
            font.pixelSize: (root.width < 440 ? 22 : 26) * root.controlScale
            color: "#ffffff"
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.WordWrap
            leftPadding: 28
            rightPadding: 28
        }
        background: Rectangle { color: "#1c3c51"; radius: 7; border.color: "#7c9daa" }
        delegate: ItemDelegate {
            required property var modelData
            required property int index
            objectName: "layoutPanelOption" + modelData.key
            text: modelData.label
            width: choiceBox.popup.width - 2
            height: 64
            highlighted: choiceBox.highlightedIndex === index
            contentItem: Text {
                text: parent.text
                color: "#ffffff"
                font.pixelSize: 24
                font.bold: parent.highlighted
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            leftPadding: 16
            rightPadding: 16
            background: Rectangle { color: parent.highlighted ? "#1b6e96" : "#102858" }
        }
        popup: Popup {
            parent: Overlay.overlay
            x: Math.max(12,Math.min(choiceBox.mapToItem(parent,choiceBox.width/2,0).x-width/2,parent.width-width-12))
            y: Math.max(12,Math.min(choiceBox.mapToItem(parent,0,choiceBox.height).y,parent.height-height-12))
            width: Math.min(360,root.width,parent.width-24)
            height: Math.min(contentItem.implicitHeight + topPadding + bottomPadding,parent.height-24)
            padding: 1
            contentItem: ListView {
                objectName: "layoutPanelOptions"
                implicitHeight: contentHeight
                clip: true
                model: choiceBox.popup.visible ? choiceBox.delegateModel : null
                currentIndex: choiceBox.highlightedIndex
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ListScrollBar { policy: ScrollBar.AsNeeded }
            }
            background: Rectangle { color: "#102858"; border.color: "#7c9daa"; radius: 7 }
        }
        onActivated: index => {
            const panel = model[index].key
            currentIndex = Qt.binding(() => model.findIndex(choice => choice.key === root.controller.panel))
            root.navigate(() => root.controller.selectPanel(panel))
        }
    }
    CabButton {
        objectName: "layoutAllStop"
        Layout.row: 0; Layout.column: 2; Layout.rowSpan: 2
        Layout.preferredWidth: root.stopWidth
        Layout.fillHeight: true
        Layout.minimumHeight: 86
        text: "ALL STOP"
        font.pixelSize: root.stopWidth < 76 ? 12 : root.stopWidth < 100 ? 14 : 18
        normalColor: "#9d2020"
        pressedColor: "#c62d2d"
        activateOnRelease: true
        onClicked: root.controller.halt()
    }
}

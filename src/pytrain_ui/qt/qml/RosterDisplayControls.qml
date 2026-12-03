import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    property var preferences: null
    property string objectPrefix: "roster"
    property bool showUnnamedVisible: true
    property bool showUnnamed: false
    readonly property int selectedIndex: !preferences ? 0
        : preferences.preferredSize === "large" ? 2 : preferences.preferredSize === "medium" ? 1 : 0
    signal showUnnamedToggled(bool checked)

    objectName: objectPrefix + "DisplayControls"
    Layout.fillWidth: true
    spacing: 8

    CheckBox {
        objectName: root.objectPrefix + "ShowUnnamed"
        visible: root.showUnnamedVisible
        Layout.alignment: Qt.AlignLeft
        Layout.preferredHeight: 48
        text: "Show Unnamed"
        leftPadding: 0
        font.pixelSize: 22
        checked: root.showUnnamed
        onToggled: root.showUnnamedToggled(checked)
    }
    RowLayout {
        objectName: root.objectPrefix + "RowHeightControls"
        Layout.alignment: Qt.AlignLeft
        Layout.preferredHeight: 48
        spacing: 8
        Label {
            text: "Row Height"
            color: "white"
            font.pixelSize: 22
        }
        ComboBox {
            id: picker
            objectName: root.objectPrefix + "RowHeightPicker"
            Layout.preferredWidth: 132
            Layout.preferredHeight: 48
            model: ["Small", "Medium", "Large"]
            font.pixelSize: 20
            currentIndex: root.selectedIndex
            enabled: !!root.preferences
            Accessible.name: "Roster row height"
            delegate: ItemDelegate {
                required property string modelData
                objectName: root.objectPrefix + "RowHeightOption" + modelData
                width: picker.popup.width
                height: 48
                text: modelData
                font.pixelSize: 20
            }
            onActivated: index => {
                if (root.preferences)
                    root.preferences.setPreferredSize(model[index].toLowerCase())
                currentIndex = Qt.binding(() => root.selectedIndex)
            }
        }
    }
}

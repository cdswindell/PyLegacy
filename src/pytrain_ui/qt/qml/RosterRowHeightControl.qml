import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: root
    property var preferences: null
    property string objectPrefix: "roster"
    property int labelPixelSize: 22
    property int pickerPixelSize: 20
    property int pickerWidth: 132
    readonly property int selectedIndex: !preferences ? 0
        : preferences.preferredSize === "large" ? 2 : preferences.preferredSize === "medium" ? 1 : 0

    objectName: objectPrefix + "RowHeightControls"
    Layout.alignment: Qt.AlignLeft
    Layout.preferredHeight: 48
    spacing: 8
    Label {
        text: "Row Height"
        color: "white"
        font.pixelSize: root.labelPixelSize
    }
    ComboBox {
        id: picker
        objectName: root.objectPrefix + "RowHeightPicker"
        Layout.preferredWidth: root.pickerWidth
        Layout.minimumWidth: Math.max(root.pickerWidth,
            Math.ceil(Math.max(captionMetrics.advanceWidth, captionMetrics.boundingRect.width))
            + leftPadding + rightPadding + (contentItem ? contentItem.leftPadding || 0 : 0)
            + (contentItem ? contentItem.rightPadding || 0 : 0) + 12)
        Layout.preferredHeight: 48
        model: ["Small", "Medium", "Large"]
        font.pixelSize: root.pickerPixelSize
        currentIndex: root.selectedIndex
        enabled: !!root.preferences
        Accessible.name: "Roster row height"
        delegate: ItemDelegate {
            required property string modelData
            objectName: root.objectPrefix + "RowHeightOption" + modelData
            width: picker.popup.width
            height: 48
            text: modelData
            font.pixelSize: root.pickerPixelSize
        }
        onActivated: index => {
            if (root.preferences)
                root.preferences.setPreferredSize(model[index].toLowerCase())
            currentIndex = Qt.binding(() => root.selectedIndex)
        }
    }
    TextMetrics {
        id: captionMetrics
        font: picker.font
        text: "Medium"
    }
}

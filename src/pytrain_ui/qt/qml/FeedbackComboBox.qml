import QtQuick
import QtQuick.Controls

ComboBox {
    id: root
    ButtonHaptics {}
    // Retain the Basic style's delegate appearance and native selection behavior.
    delegate: ItemDelegate {
        required property var model
        required property int index
        width: ListView.view.width
        text: model[root.textRole]
        palette.text: root.palette.text
        palette.highlightedText: root.palette.highlightedText
        font.weight: root.currentIndex === index ? Font.DemiBold : Font.Normal
        highlighted: root.highlightedIndex === index
        hoverEnabled: root.hoverEnabled
        ButtonHaptics {}
    }
}

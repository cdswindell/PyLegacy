import QtQuick
import QtQuick.Layouts

RosterFilterList {
    id: root

    readonly property int tabHeight: 60
    property bool compact: false
    property ListView roster: null

    signal selected(string key)

    function compactCaption(label) {
        if (captionMetrics.advanceWidth(label) <= 68)
            return label
        const words = label.split(" ")
        let caption = label
        let bestWidth = captionMetrics.advanceWidth(label)
        for (let index = 1; index < words.length; ++index) {
            const first = words.slice(0, index).join(" ")
            const second = words.slice(index).join(" ")
            const width = Math.max(captionMetrics.advanceWidth(first), captionMetrics.advanceWidth(second))
            if (width < bestWidth) {
                bestWidth = width
                caption = first + "\n" + second
            }
        }
        return caption
    }

    FontMetrics {
        id: captionMetrics
        font.bold: true
        font.pixelSize: 18
    }

    function selectAndScrollToTop(key) {
        selected(key)
        Qt.callLater(() => {
            if (roster) {
                roster.cancelFlick()
                roster.forceLayout()
                roster.positionViewAtBeginning()
            }
        })
    }

    Layout.fillWidth: true
    Layout.preferredHeight: tabHeight + (contentWidth > width ? 12 : 0)
    spacing: compact ? 4 : 8

    delegate: CabPageTab {
        required property var modelData
        readonly property string caption: root.compact && !modelData.subLabel
            ? root.compactCaption(modelData.label) : modelData.label
        width: Math.max(root.compact ? 84 : 150,
            labelMetrics.advanceWidth + (root.compact ? 16 : 24),
            subLabelMetrics.advanceWidth + (root.compact ? 16 : 24))
        height: root.tabHeight
        text: caption
        subLabel: modelData.subLabel || ""
        subLabelColor: modelData.subLabelColor || contentItem.color
        autoExclusive: true
        checked: root.selectedKey === modelData.key
        onClicked: root.selected(modelData.key)

        ControlTapHandler {
            enabled: root.roster !== null
            holdEnabled: true
            onTappedTwice: root.selectAndScrollToTop(modelData.key)
            onHeldGesture: root.selectAndScrollToTop(modelData.key)
        }

        TextMetrics {
            id: labelMetrics
            text: caption.split("\n")[0]
            font.bold: true
            font.pixelSize: 18
        }
        TextMetrics {
            id: subLabelMetrics
            text: modelData.subLabel || caption.split("\n")[1] || ""
            font.bold: !modelData.subLabel
            font.pixelSize: modelData.subLabel ? 14 : 18
        }
    }
}

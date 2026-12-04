import QtQuick
import QtQuick.Layouts

RosterFilterList {
    id: root

    readonly property int tabHeight: 60
    property bool compact: false
    property ListView roster: null

    signal selected(string key)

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
        width: Math.max(root.compact ? 84 : 150,
            labelMetrics.advanceWidth + (root.compact ? 16 : 24),
            subLabelMetrics.advanceWidth + (root.compact ? 16 : 24))
        height: root.tabHeight
        text: modelData.label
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
            text: modelData.label
            font.bold: true
            font.pixelSize: 18
        }
        TextMetrics {
            id: subLabelMetrics
            text: modelData.subLabel || ""
            font.pixelSize: 14
        }
    }
}

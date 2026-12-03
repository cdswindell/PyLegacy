import QtQml

QtObject {
    // Extra separation beyond the regular spacing within a button group.
    readonly property int sectionGap: 12
    readonly property int accessoryTabInset: 10
    readonly property int accessoryTabContentGap: 4
    readonly property int accessoryFixedInfoMinimumHeight: 480
    readonly property int cabStateTilesBottomInset: 4
    function selectedEngineBarHeight(compact) {
        return compact ? 74 : 86
    }
    function footerOffset(rowHeight, layoutSpacing) {
        return Math.max(0, rowHeight - layoutSpacing)
    }
    readonly property int footerActionWidth: 145
    function footerActionHeight(labelSize) {
        return Math.ceil(3 * labelSize)
    }
    function cabActionTileHeight(compact) {
        return compact ? 72 : 112
    }
    function cabActionBevelHeight(tileHeight, compact) {
        return Math.max(compact ? 22 : 28, Math.min(compact ? 26 : 34, Math.round(tileHeight * 0.3)))
    }
    readonly property int cabActionLabelInset: 4
    function cabActionLabelSize(compact) {
        return compact ? 13 : 17
    }
    function cabActionIconSize(tileHeight, compact) {
        // Reserve the same space for the label and padding at both sizes.
        return Math.max(12, Math.min(compact ? 40 : 72, tileHeight - (compact ? 32 : 40)))
    }
    readonly property int editorButtonFontSize: 20
}

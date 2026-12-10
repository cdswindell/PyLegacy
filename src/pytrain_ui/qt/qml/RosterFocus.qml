import QtQuick

QtObject {
    id: root
    required property Item view
    required property var rows
    property string scope: ""
    property bool updating: false
    property string category: ""
    property bool defaultPending: true
    onCategoryChanged: {
        defaultPending = true
        Qt.callLater(ensureCategoryFocus)
    }

    function key(row) {
        return !row ? "" : row.targetKey || row.key || (scope + ":" + row.tmccId)
    }
    function selectRow(row) {
        const identity = key(row)
        if (!view || !identity || !rows.some(candidate => key(candidate) === identity)) return false
        for (let index = 0; index < view.count; ++index) {
            if (key(modelRow(index)) === identity) {
                view.currentIndex = index
                defaultPending = false
                return true
            }
        }
        return false
    }
    function modelRow(index) {
        if (!view || index < 0 || !view.model) return null
        const model = view.model
        const count = typeof model.get === "function" ? model.count : model.length
        if (index >= count) return null
        return typeof model.get === "function" ? model.get(index) : model[index]
    }
    function targetFor(eligibleRows) {
        const selected = modelRow(view ? view.currentIndex : -1)
        const identity = key(selected)
        return identity ? eligibleRows.find(row => key(row) === identity) || ({}) : ({})
    }
    // Filtering may precede a deferred delegate refresh during a held touch.
    // Never expose that old model entry as a valid physical-control target.
    onRowsChanged: {
        if (!updating && view) {
            const identity = key(modelRow(view.currentIndex))
            if (!rows.some(row => key(row) === identity)) view.currentIndex = -1
        }
    }
    function ensureCategoryFocus() {
        if (!defaultPending || !view || !rows.length) return
        const identity = key(modelRow(view.currentIndex))
        if (rows.some(row => key(row) === identity)) defaultPending = false
        else if (key(modelRow(0)) === key(rows[0])) {
            view.currentIndex = 0
            defaultPending = false
            view.positionViewAtBeginning()
        }
    }
    function beginUpdate() {
        updating = true
        return key(modelRow(view.currentIndex))
    }
    function finishUpdate(previousKey, nextRows) {
        const index = previousKey ? nextRows.findIndex(row => key(row) === previousKey) : -1
        view.currentIndex = index >= 0 ? index : defaultPending && nextRows.length ? 0 : -1
        if (nextRows.length) defaultPending = false
        updating = false
        if (index < 0 && view.currentIndex >= 0) {
            view.forceLayout()
            view.positionViewAtBeginning()
        }
        return index >= 0
    }
}

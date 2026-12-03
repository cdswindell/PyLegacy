import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var controller
    readonly property real sizeScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    property string sortKey: "tmccId"
    property int stateFilter: -2
    property bool showUnnamed: false
    readonly property string panel: controller.panel
    readonly property bool supportsUnnamed: ["power", "switches", "accessories"].includes(panel)
    readonly property var filters: panel === "power" ? ["All", "On", "Off"]
        : panel === "switches" ? ["All", "Thru", "Out"]
        : panel === "routes" ? ["All", "Aligned", "Unset"] : []
    readonly property var rows: controller.rows.filter(row =>
        (panel === "operating" || supportsUnnamed && showUnnamed || row.name && !row.inactive) && (stateFilter === -2 || row.state === stateFilter)
    ).slice().sort((a,b) => sortKey === "tmccId" ? a.tmccId - b.tmccId || a.scope.localeCompare(b.scope)
        : String(a[sortKey] || "").localeCompare(String(b[sortKey] || ""), undefined, {numeric: true}) || a.tmccId - b.tmccId)
    onRowsChanged: if (tileModel) syncTiles()
    Component.onCompleted: syncTiles()
    ListModel { id: tileModel; dynamicRoles: true }
    function syncTiles() {
        // Preserve delegates and the viewport when authoritative state changes.
        for (let index = 0; index < rows.length; ++index) {
            const nextRow = rows[index]
            let existing = index
            while (existing < tileModel.count && tileModel.get(existing).tileKey !== nextRow.key)
                ++existing
            if (existing === tileModel.count)
                tileModel.insert(index, {tileKey: nextRow.key, rowData: nextRow})
            else {
                if (existing !== index)
                    tileModel.move(existing, index, 1)
                tileModel.setProperty(index, "rowData", nextRow)
            }
        }
        if (tileModel.count > rows.length)
            tileModel.remove(rows.length, tileModel.count - rows.length)
    }
    FontMetrics { id: baseNameMetrics; font.pixelSize: 22 * root.sizeScale }
    FontMetrics { id: nameMetrics; font.pixelSize: root.roadNameSize }
    FontMetrics { id: badgeNumberMetrics; font.pixelSize: 38 * root.sizeScale; font.bold: true }
    FontMetrics { id: badgeScopeMetrics; font.pixelSize: 18 * root.sizeScale }
    readonly property var badgeStates: panel === "routes" ? ["Aligned", "Unset", "Unknown"]
        : panel === "switches" ? ["Thru", "Out", "Unknown"] : ["On", "Off", "Unknown"]
    readonly property real badgeWidth: Math.max(80 * sizeScale,
        Math.max(...badgeStates.map(text => badgeScopeMetrics.advanceWidth(text))) + 12 * sizeScale,
        controller.rows.length ? Math.max(...controller.rows.map(row => badgeNumberMetrics.advanceWidth(String(row.tmccId)))) + 16 * sizeScale : 0)
    FontMetrics { id: stateMetrics; font.pixelSize: root.stateLabelSize }
    readonly property bool thumbnails: ["accessories", "operating"].includes(panel)
        && controller.rows.some(row => !!row.imageSource)
    readonly property real measuredNameWidth: controller.rows.length
        ? Math.max(...controller.rows.map(row => baseNameMetrics.advanceWidth((row.name || "Unnamed").slice(0,32) + " #9999")))
        : baseNameMetrics.advanceWidth("North Passenger Terminal to Yard #9999")
    readonly property real minimumTileWidth: measuredNameWidth / 2 + badgeWidth + 20 * sizeScale + 9
    // Calculate capacity and text metrics with a possible gutter, avoiding overflow feedback loops.
    readonly property int maximumColumns: Math.min(width < 900 * sizeScale ? 2 : 4,
        Math.max(1, Math.floor((width - 14) / (minimumTileWidth + 6))))
    readonly property int columnCount: Math.min(controller.tileView.preferredColumns, maximumColumns)
    readonly property real nominalTileWidth: (width - 14) / columnCount - 6
    readonly property bool stackedThumbnails: thumbnails && columnCount > 1
    readonly property real readability: Math.max(0, Math.min(1, (nominalTileWidth / sizeScale - 340) / 280))
    readonly property int roadNameSize: Math.round((22 + 16.5 * readability) * sizeScale)
    readonly property int stateLabelSize: Math.round((18 + 6 * readability) * sizeScale)
    readonly property real nameTextHeight: 2 * Math.ceil(nameMetrics.height) + 2 * sizeScale
    readonly property real stateTextHeight: Math.ceil(stateMetrics.height)
    readonly property real badgeContentHeight: Math.ceil(badgeScopeMetrics.height)
        + Math.ceil(badgeNumberMetrics.height) + stateTextHeight + 18 * sizeScale
    Item {
        id: summaryMeasurements
        visible: false
        Repeater {
            model: root.rows.filter(row => row.kind === "SENSOR")
            Text {
                required property var modelData
                width: Math.max(1, root.nominalTileWidth - 20 * root.sizeScale)
                text: modelData.stateSummary || ""
                font.pixelSize: root.stateLabelSize
                wrapMode: Text.Wrap
            }
        }
    }
    readonly property real summaryTextHeight: Math.max(0,
        ...Array.from(summaryMeasurements.children).map(item => item.implicitHeight))
    readonly property real tileCellHeight: Math.ceil(Math.max(106 * sizeScale,
        Math.max(nameTextHeight + (stackedThumbnails ? 56 * sizeScale : 0), badgeContentHeight) + 26 * sizeScale)
        + (summaryTextHeight > 0 ? summaryTextHeight + 6 * sizeScale : 0))
    readonly property bool contentOverflows: Math.ceil(rows.length / columnCount) * tileCellHeight
        - 6 * sizeScale > list.height + 0.5
    onColumnCountChanged: if (list) list.positionViewAtBeginning()
    onPanelChanged: { stateFilter = -2; list.positionViewAtBeginning() }
    spacing: 4
    RowLayout {
        objectName: "layoutSortRow"
        Layout.fillWidth: true
        Repeater {
            model: [{key:"tmccId", label:"TMCC ID"},{key:"name",label:"Name"},{key:"roadNumber",label:"Road #"}]
            CabButton {
                required property var modelData
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredWidth: 1
                Layout.preferredHeight: 56 * root.sizeScale
                text: modelData.label
                font.pixelSize: 20 * root.sizeScale
                selected: root.sortKey === modelData.key
                activateOnRelease: true
                onClicked: root.sortKey = modelData.key
            }
        }
    }
    GridLayout {
        Layout.fillWidth: true
        Layout.topMargin: 12 * root.sizeScale
        Layout.bottomMargin: 8 * root.sizeScale
        columns: root.width < 480 * root.sizeScale ? 2 : 4
        columnSpacing: 12 * root.sizeScale
        rowSpacing: 8 * root.sizeScale
        CheckBox {
            objectName: "layoutShowUnnamed"
            text: "Show Unnamed"
            visible: root.supportsUnnamed
            Layout.columnSpan: parent.columns === 2 ? 2 : 1
            Layout.minimumHeight: 48 * root.sizeScale
            font.pixelSize: 20 * root.sizeScale
            checked: root.showUnnamed
            onToggled: root.showUnnamed = checked
        }
        Item { visible: parent.columns === 4; Layout.fillWidth: true }
        Label {
            visible: root.maximumColumns > 1 || root.panel === "operating"
            text: "Columns"
            color: "white"
            font.pixelSize: 20 * root.sizeScale
        }
        ComboBox {
            id: columnPicker
            objectName: "layoutColumnPicker"
            visible: root.maximumColumns > 1 || root.panel === "operating"
            Layout.preferredWidth: 88 * root.sizeScale
            Layout.preferredHeight: 48 * root.sizeScale
            font.pixelSize: 20 * root.sizeScale
            model: Array.from({length: root.maximumColumns}, (_, index) => index + 1)
            currentIndex: root.columnCount - 1
            Accessible.name: "Tile columns"
            delegate: ItemDelegate {
                required property var modelData
                objectName: "layoutColumnOption" + modelData
                width: columnPicker.popup.width
                height: 48 * root.sizeScale
                text: String(modelData)
                font.pixelSize: 20 * root.sizeScale
            }
            onActivated: index => {
                root.controller.tileView.setPreferredColumns(index + 1)
                currentIndex = Qt.binding(() => root.columnCount - 1)
            }
        }
    }
    Flickable {
        id: filterBar
        objectName: "layoutFilterBar"
        Layout.topMargin: visible ? 12 * root.sizeScale : 0
        visible: root.filters.length > 0
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: visible ? 60 * root.sizeScale + (contentWidth > width ? 12 : 0) : 0
        contentWidth: filterButtons.implicitWidth
        contentHeight: 60 * root.sizeScale
        clip: true
        flickableDirection: Flickable.HorizontalFlick
        ScrollBar.horizontal: ListScrollBar { orientation: Qt.Horizontal; height: 10; width: parent.width; policy: filterBar.contentWidth > filterBar.width ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        Row {
            id: filterButtons
            spacing: 6
            Repeater {
                model: root.filters
                CabPageTab {
                    required property string modelData
                    required property int index
                    objectName: "layoutFilter" + modelData
                    width: 120 * root.sizeScale; height: 60 * root.sizeScale; text: modelData
                    labelPixelSize: 22 * root.sizeScale
                    checked: root.stateFilter === (index === 0 ? -2 : index === 1 ? 1 : 0)
                    onClicked: root.stateFilter = index === 0 ? -2 : index === 1 ? 1 : 0
                }
            }
        }
    }
    GridView {
        id: list
        objectName: "layoutTileGrid"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        interactive: root.contentOverflows
        readonly property int columns: root.columnCount
        cellWidth: (width - (root.contentOverflows ? 14 : 0)) / columns
        cellHeight: root.tileCellHeight
        model: tileModel
        Label {
            objectName: "layoutNoneFound"
            anchors.centerIn: parent
            visible: list.count === 0
            text: "None Found"
            color: "#b0c5db"
            font.pixelSize: 20
        }
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ListScrollBar {
            objectName: "layoutTileScrollBar"
            policy: root.contentOverflows ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }
        delegate: Rectangle {
            id: tile
            required property var rowData
            readonly property var modelData: rowData
            objectName: "layoutTile:" + modelData.scope + ":" + modelData.tmccId
            width: list.cellWidth-6
            height: list.cellHeight - 6 * root.sizeScale
            radius: 8
            color: modelData.state === 1 ? "#264c40" : modelData.state === 0 ? "#51442f" : "#27343f"
            border.color: modelData.state === 1 ? "#567d69" : modelData.state === 0 ? "#8b7652" : "#5b6c7d"
            readonly property string stateText: modelData.state < 0 ? "Unknown" : root.panel === "switches"
                ? modelData.state ? "Thru" : "Out" : root.panel === "routes"
                ? modelData.state ? "Aligned" : "Unset" : modelData.state ? "On" : "Off"
            Accessible.role: Accessible.Button
            Accessible.name: modelData.scope + " " + modelData.tmccId + " " + root.controller.objectLabel(modelData.name, String(modelData.roadNumber || "")) + (modelData.showState === false ? "" : " " + stateText)
                + (modelData.kind === "SENSOR" && modelData.stateSummary ? " " + modelData.stateSummary : "")
            GridLayout {
                columns: 3
                rowSpacing: 6 * root.sizeScale
                columnSpacing: 9
                anchors.fill: parent
                anchors.margins: 10 * root.sizeScale
                Rectangle {
                    objectName: "layoutTileBadge:" + tile.modelData.key
                    Layout.row: 0
                    Layout.column: 0
                    Layout.rowSpan: root.stackedThumbnails ? 2 : 1
                    Layout.preferredWidth: root.badgeWidth
                    Layout.fillHeight: true
                    radius: 6
                    color: tile.modelData.state === 1 ? "#116947" : tile.modelData.state === 0 ? "#79511c" : "#142631"
                    border.color: "#91a7b5"
                    Column {
                        anchors.top: parent.top
                        anchors.topMargin: 6 * root.sizeScale
                        anchors.horizontalCenter: parent.horizontalCenter
                        Text { anchors.horizontalCenter: parent.horizontalCenter; text: tile.modelData.scope === "SWITCH" ? "SW" : tile.modelData.scope === "ROUTE" ? "RTE" : tile.modelData.scope === "TRAIN" ? "TRN" : "ACC"; color: "#c0d2e0"; font.pixelSize: 18 * root.sizeScale }
                        Text { objectName: "layoutTileNumber:" + tile.modelData.key; anchors.horizontalCenter: parent.horizontalCenter; text: tile.modelData.tmccId; color: "#ffffff"; font.pixelSize: 38 * root.sizeScale; font.bold: true }
                    }
                    Text {
                        objectName: "layoutTileStatus:" + tile.modelData.key
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.margins: 6 * root.sizeScale
                        height: root.stateTextHeight
                        visible: tile.modelData.showState !== false
                        text: tile.stateText
                        color: "#d4e3ee"
                        font.pixelSize: root.stateLabelSize
                        fontSizeMode: Text.HorizontalFit
                        minimumPixelSize: Math.round(18 * root.sizeScale)
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
                Image {
                    objectName: "layoutThumbnail:" + tile.modelData.key
                    visible: ["accessories","operating"].includes(root.panel) && !!tile.modelData.imageSource
                    Layout.row: 0
                    Layout.column: 1
                    Layout.columnSpan: root.stackedThumbnails ? 2 : 1
                    Layout.alignment: Qt.AlignLeft
                    source: visible ? tile.modelData.imageSource : ""
                    Layout.preferredWidth: visible ? 64 * root.sizeScale : 0
                    Layout.preferredHeight: 50 * root.sizeScale
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                }
                Label {
                    objectName: "layoutRoadName:" + tile.modelData.key
                    Layout.row: root.stackedThumbnails ? 1 : 0
                    Layout.column: root.stackedThumbnails ? 1 : 2
                    Layout.columnSpan: root.stackedThumbnails ? 2 : 1
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 0
                    Layout.minimumHeight: root.nameTextHeight
                    text: root.controller.objectLabel(tile.modelData.name, String(tile.modelData.roadNumber || ""))
                    color: "white"
                    font.pixelSize: root.roadNameSize
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }
                Label {
                    objectName: "layoutTileSummary:" + tile.modelData.key
                    Layout.row: root.stackedThumbnails ? 2 : 1
                    Layout.column: 0
                    Layout.columnSpan: 3
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    visible: text.length > 0
                    text: tile.modelData.kind === "SENSOR" ? tile.modelData.stateSummary || "" : ""
                    color: "#78c9f0"
                    font.pixelSize: root.stateLabelSize
                    wrapMode: Text.Wrap
                }
            }
            TapHandler {
                acceptedButtons: Qt.LeftButton
                gesturePolicy: TapHandler.DragThreshold
                property bool holdTriggered: false
                property bool held: false
                function release() { if (held) { held = false; root.controller.hold(tile.modelData.key,false) } }
                onPressedChanged: { if (pressed) holdTriggered = false; else release() }
                onLongPressed: {
                    if (tile.modelData.kind === "ASC2" && !tile.modelData.uncoupler) {
                        holdTriggered = true
                        held = true
                        root.controller.hold(tile.modelData.key,true)
                    }
                }
                onCanceled: release()
                Component.onDestruction: release()
                onTapped: if (!holdTriggered) root.controller.activate(tile.modelData.key)
            }
            Keys.onReturnPressed: root.controller.activate(modelData.key)
            Keys.onSpacePressed: root.controller.activate(modelData.key)
            activeFocusOnTab: true
        }
    }
}

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var controller
    property string sortKey: "tmccId"
    property int stateFilter: -2
    property bool showUnnamed: false
    readonly property string panel: controller.panel
    readonly property var filters: panel === "power" ? ["All", "On", "Off"]
        : panel === "switches" ? ["All", "Thru", "Out"]
        : panel === "routes" ? ["All", "Aligned", "Unaligned"] : []
    readonly property var rows: controller.rows.filter(row =>
        (showUnnamed || row.name && !row.inactive) && (stateFilter === -2 || row.state === stateFilter)
    ).slice().sort((a,b) => sortKey === "tmccId" ? a.tmccId - b.tmccId || a.scope.localeCompare(b.scope)
        : String(a[sortKey] || "").localeCompare(String(b[sortKey] || ""), undefined, {numeric: true}) || a.tmccId - b.tmccId)
    onPanelChanged: { stateFilter = -2; list.positionViewAtBeginning() }
    spacing: 4
    RowLayout {
        Layout.fillWidth: true
        Repeater {
            model: [{key:"tmccId", label:"TMCC ID"},{key:"name",label:"Name"},{key:"roadNumber",label:"Road #"}]
            CabButton {
                required property var modelData
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredWidth: 1
                Layout.preferredHeight: 44
                text: modelData.label
                font.pixelSize: 16
                selected: root.sortKey === modelData.key
                activateOnRelease: true
                onClicked: root.sortKey = modelData.key
            }
        }
        CheckBox { text: "Unnamed"; checked: root.showUnnamed; onToggled: root.showUnnamed = checked }
    }
    Flickable {
        id: filterBar
        visible: root.filters.length > 0
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: visible ? 44 + (contentWidth > width ? 12 : 0) : 0
        contentWidth: filterButtons.implicitWidth
        contentHeight: 44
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
                    width: 120; height: 44; text: modelData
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
        readonly property int columns: Math.min(3, Math.max(1, Math.floor((width-14)/210)))
        cellWidth: (width-14)/columns
        cellHeight: 74
        model: root.rows
        Label {
            objectName: "layoutNoneFound"
            anchors.centerIn: parent
            visible: list.count === 0
            text: "None Found"
            color: "#b0c5db"
            font.pixelSize: 20
        }
        ScrollBar.vertical: ListScrollBar { policy: ScrollBar.AlwaysOn }
        delegate: Rectangle {
            id: tile
            required property var modelData
            objectName: "layoutTile:" + modelData.scope + ":" + modelData.tmccId
            width: list.cellWidth-6
            height: 68
            radius: 8
            color: modelData.state === 1 ? "#264c40" : modelData.state === 0 ? "#51442f" : "#27343f"
            border.color: modelData.state === 1 ? "#567d69" : modelData.state === 0 ? "#8b7652" : "#5b6c7d"
            Accessible.role: Accessible.Button
            Accessible.name: modelData.scope + " " + modelData.tmccId + " " + root.controller.objectLabel(modelData.name, String(modelData.roadNumber || ""))
            RowLayout {
                anchors.fill: parent
                anchors.margins: 7
                spacing: 9
                Rectangle {
                    Layout.preferredWidth: 40
                    Layout.fillHeight: true
                    radius: 6
                    color: tile.modelData.state === 1 ? "#116947" : tile.modelData.state === 0 ? "#79511c" : "#142631"
                    border.color: "#91a7b5"
                    Column {
                        anchors.centerIn: parent
                        Text { anchors.horizontalCenter: parent.horizontalCenter; text: tile.modelData.scope === "SWITCH" ? "SW" : tile.modelData.scope === "ROUTE" ? "RTE" : tile.modelData.scope === "TRAIN" ? "TRN" : "ACC"; color: "#c0d2e0"; font.pixelSize: 11 }
                        Text { anchors.horizontalCenter: parent.horizontalCenter; text: tile.modelData.tmccId; color: "#ffffff"; font.pixelSize: 20; font.bold: true }
                    }
                }
                Image {
                    objectName: "layoutThumbnail:" + tile.modelData.key
                    visible: ["accessories","operating"].includes(root.panel) && !!tile.modelData.imageSource
                    source: visible ? tile.modelData.imageSource : ""
                    Layout.preferredWidth: visible ? 64 : 0
                    Layout.preferredHeight: 50
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 3
                    MarqueeLabel { Layout.fillWidth: true; Layout.preferredHeight: 22; text: root.controller.objectLabel(tile.modelData.name, String(tile.modelData.roadNumber || "")); color: "white"; font.pixelSize: 17 }
                    Label {
                        Layout.fillWidth: true
                        text: tile.modelData.state < 0 ? "Unknown" : root.panel === "switches" ? tile.modelData.state ? "Thru" : "Out"
                            : root.panel === "routes" ? tile.modelData.state ? "Aligned" : "Unaligned" : tile.modelData.state ? "On" : "Off"
                        color: "#b5c9db"
                        font.pixelSize: 14
                    }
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

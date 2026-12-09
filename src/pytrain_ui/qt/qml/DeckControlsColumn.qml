import QtQuick

Column {
    id: root
    property var groups: []
    spacing: 20

    function escaped(value) {
        return String(value || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }

    Repeater {
        model: root.groups
        delegate: Column {
            id: group
            required property var modelData
            width: root.width
            spacing: 5
            Text {
                width: parent.width
                text: group.modelData.title
                textFormat: Text.PlainText
                color: "#8cdbf8"
                font.pixelSize: 20
                font.bold: true
                wrapMode: Text.WordWrap
            }
            Repeater {
                model: group.modelData.rows
                delegate: Column {
                    id: bindingRow
                    required property var modelData
                    required property int index
                    readonly property var rowData: modelData
                    objectName: "deckControlBinding"
                    width: root.width
                    spacing: 8
                    topPadding: 8
                    Accessible.role: Accessible.StaticText
                    Accessible.name: rowData.control + ": " + rowData.action + ". " + rowData.target + ". " + rowData.note
                    Row {
                        width: parent.width
                        spacing: 12
                        Text {
                            width: Math.min(142, parent.width * 0.28)
                            text: bindingRow.rowData.control
                            textFormat: Text.PlainText
                            color: "#ffffff"
                            font.pixelSize: 20
                            font.bold: true
                            wrapMode: Text.WordWrap
                        }
                        Column {
                            width: parent.width - Math.min(142, parent.width * 0.28) - parent.spacing
                            spacing: 4
                            Text {
                                width: parent.width
                                text: root.escaped(bindingRow.rowData.action)
                                    + (bindingRow.rowData.target.length ? " <span style='font-size:16px;color:#b4cfe6'>· "
                                        + root.escaped(bindingRow.rowData.target) + "</span>" : "")
                                textFormat: Text.RichText
                                color: "#f6f9ff"
                                font.pixelSize: 20
                                wrapMode: Text.WordWrap
                            }
                            Text {
                                visible: text.length > 0
                                width: parent.width
                                text: bindingRow.rowData.note
                                textFormat: Text.PlainText
                                color: "#b4cfe6"
                                font.pixelSize: 16
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                    Rectangle {
                        width: parent.width
                        height: 1
                        color: "#294c70"
                        visible: bindingRow.index < group.modelData.rows.length - 1
                    }
                }
            }
        }
    }
}

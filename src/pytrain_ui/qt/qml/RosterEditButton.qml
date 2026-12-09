import QtQuick

CabButton {
    property bool largeRow: false
    text: "✎"
    Accessible.name: "Edit"
    font.pixelSize: largeRow ? 36 : 24
    activateOnRelease: true
}

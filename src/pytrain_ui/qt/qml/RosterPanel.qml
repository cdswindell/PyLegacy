import QtQuick

Rectangle {
    property real contentEdgeInset: 12
    property real contentTopInset: 12
    property real headerHeight: 0
    property bool compactHeader: height < 850
    property bool compactTabs: false
    property real rowEdgeExpansion: 6
    gradient: Gradient {
        GradientStop { position: 0; color: "#173775" }
        GradientStop { position: 0.5; color: "#0d1f58" }
        GradientStop { position: 1; color: "#09183f" }
    }
}

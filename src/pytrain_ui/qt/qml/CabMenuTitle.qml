import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

FunctionButton {
    id: root

    required property string title
    property string identity: ""
    property string identityObjectName: ""
    property bool fitTitleToWidth: false
    property bool rosterTitle: false
    property bool menuEnabled: true
    readonly property font titleFont: titleLabel.font
    readonly property var numberedEnding: title.match(/(\S+)\s+(#\S+)$/)
    readonly property string menuDecorator: menuEnabled ? "\u00a0\u00a0▾" : ""
    readonly property string numberedTail: numberedEnding
        ? numberedEnding[1] + "\u00a0" + numberedEnding[2] + menuDecorator : ""
    readonly property string displayTitle: {
        if (!numberedEnding || endingMetrics.advanceWidth(numberedTail) > width)
            return title + (menuEnabled ? "  ▾" : "")
        return title.slice(0, title.length - numberedEnding[0].length) + numberedTail
    }
    signal activated()

    activateOnRelease: true
    enabled: menuEnabled
    focusPolicy: menuEnabled ? Qt.StrongFocus : Qt.NoFocus
    implicitWidth: contentItem.implicitWidth
    implicitHeight: contentItem.implicitHeight
    topPadding: 0
    bottomPadding: 0
    leftPadding: 0
    rightPadding: 0
    background: null
    onClicked: activated()
    Accessible.role: Accessible.Button
    Accessible.name: "Cab menu"
    Accessible.onPressAction: if (menuEnabled) activated()

    FontMetrics {
        id: endingMetrics
        font: titleLabel.font
    }

    contentItem: ColumnLayout {
        spacing: 2
        Label {
            id: titleLabel
            objectName: "cabMenuTitleLabel"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: root.displayTitle
            color: "#f4f6f8"
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            wrapMode: root.fitTitleToWidth ? Text.NoWrap : Text.WordWrap
            fontSizeMode: root.fitTitleToWidth ? Text.HorizontalFit : Text.FixedSize
            minimumPixelSize: 18
            maximumLineCount: 2
            font.pixelSize: (root.compact ? 20 : 24) + (root.rosterTitle ? 4 : 0)
            font.bold: true
        }

        Label {
            objectName: root.identityObjectName
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: root.identity
            visible: text.length > 0
            color: "#c7d1dd"
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: root.compact ? 16 : 20
        }
    }
}

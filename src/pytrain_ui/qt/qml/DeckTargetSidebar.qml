import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    required property var selection
    property var links: null
    signal engineRequested(int tmccId)
    signal trainRequested(int tmccId)
    signal carRequested(int tmccId)

    readonly property var targets: {
        if (links)
            return links.rows.map(car => Object.assign({}, car, {linkedCar: true, scope: "ENGINE"}))
                .concat(selection ? selection.activeTrains : [])
        return selection ? selection.selectedEngines.filter(row => row.scope === "ENGINE") : []
    }
    color: "#102858"
    radius: 8
    border.color: "#5275a4"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 4
        spacing: 4
        Label {
            Layout.fillWidth: true
            Layout.preferredHeight: 30
            text: root.links ? "Active Cars" : "Active"
            color: "#bad4ea"
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        ListView {
            id: targets
            objectName: "deckTargetList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            spacing: 4
            boundsBehavior: Flickable.StopAtBounds
            model: root.targets
            readonly property bool overflow: contentHeight > height + 1
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            delegate: Rectangle {
                id: card
                required property var modelData
                objectName: "deckTarget-" + (modelData.linkedCar ? "CAR" : modelData.scope) + "-" + modelData.tmccId
                width: targets.width - (targets.overflow ? 8 : 0)
                height: Math.max(88, cardContents.implicitHeight + 8)
                radius: 6
                readonly property bool train: modelData.scope === "TRAIN"
                readonly property bool current: modelData.linkedCar ? root.links.selectedId === modelData.tmccId : modelData.current === true
                color: current ? "#246aa0" : train ? "#37334e" : "#263c50"
                border.width: current ? 2 : 1
                border.color: current ? "#78bff0" : train ? "#b3a0e0" : "#5275a4"

                ColumnLayout {
                    id: cardContents
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 4
                    spacing: 2
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Label {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: (card.modelData.linkedCar ? "CAR" : card.modelData.kind || (card.train ? "TRN" : "ENG"))
                                + " " + card.modelData.tmccId
                            color: "#d6e8f6"
                            font.pixelSize: 12
                            font.bold: true
                            minimumPixelSize: 10
                            fontSizeMode: Text.HorizontalFit
                        }
                        CabButton {
                            id: dismiss
                            objectName: "deckDismiss-" + card.modelData.scope + "-" + card.modelData.tmccId
                            visible: !card.modelData.linkedCar
                            Layout.preferredWidth: 44
                            Layout.preferredHeight: 44
                            padding: 0
                            activateOnRelease: true
                            text: "×"
                            Accessible.name: "Dismiss " + card.modelData.scope + " " + card.modelData.tmccId
                            onClicked: {
                                if (card.train)
                                    root.selection.dismissTrain(card.modelData.tmccId)
                                else
                                    root.selection.dismissEngine(card.modelData.tmccId)
                            }
                        }
                    }
                    Label {
                        objectName: "activeTargetName"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: (card.modelData.roadName || (card.train ? "Train" : "Engine"))
                            + (card.modelData.roadNumber ? " #" + card.modelData.roadNumber : "")
                        color: "#f4f6f8"
                        font.pixelSize: 13
                        wrapMode: Text.Wrap
                        elide: Text.ElideRight
                        maximumLineCount: 2
                    }
                    Label {
                        objectName: "activeTargetState"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: card.modelData.linkedCar ? card.modelData.engineType
                            : card.modelData.direction + " · " + card.modelData.speed
                        color: "#c1d8eb"
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                }
                TapHandler {
                    id: cardTap
                    // Pulse before navigation can replace this delegate and its handlers.
                    property TapHaptics feedback: TapHaptics { target: null }
                    gesturePolicy: TapHandler.DragThreshold
                    onTapped: eventPoint => {
                        const point = dismiss.mapFromItem(card, eventPoint.position.x, eventPoint.position.y)
                        if (dismiss.visible && point.x >= 0 && point.y >= 0
                            && point.x <= dismiss.width && point.y <= dismiss.height)
                            return
                        cardTap.feedback.pulse(eventPoint.position)
                        if (card.modelData.linkedCar)
                            root.carRequested(card.modelData.tmccId)
                        else if (card.train)
                            root.trainRequested(card.modelData.tmccId)
                        else
                            root.engineRequested(card.modelData.tmccId)
                    }
                }
            }
        }
    }
}

import QtQuick

CabButton {
    id: root
    required property var controller
    required property string accessoryKey
    property var motorReadings: []
    readonly property var runningSpeeds: [0, 1].map(index => {
        const reading = motorReadings[index]
        return reading && reading.on ? reading.level : 0
    })
    PanelMetrics { id: metrics }
    enabled: motorReadings.length === 2 && runningSpeeds[0] !== runningSpeeds[1]
    text: "Synchronize"
    font.pixelSize: 22
    implicitWidth: 240
    implicitHeight: metrics.footerActionHeight(font.pixelSize)
    activateOnRelease: true
    onClicked: controller.synchronizeAmc2Motors(accessoryKey)
}

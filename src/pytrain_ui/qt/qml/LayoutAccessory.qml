import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var controller
    readonly property real controlScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    readonly property var accessory: controller.detail
    property int page: 0
    readonly property bool device: accessory.kind !== "OPERATING" || accessory.uncoupler === true
    readonly property bool hasUnsavedChanges: device ? deviceControls.infoHasUnsavedChanges || deviceControls.relayHasUnsavedChanges : information.hasUnsavedChanges
    property var navigate: function(action) { action() }
    signal configureRequested(int address)
    onAccessoryChanged: if (!accessory.key) page = 0
    function discardChanges() { deviceControls.discardRelayChanges() }
    FontMetrics { id: accessoryTitleMetrics; font: accessoryTitle.font }
    spacing: 4
    Timer {
        running: root.visible && (root.device ? deviceControls.infoSelected : root.page === 2)
        interval: 300
        repeat: true
        onTriggered: root.controller.info.refresh(root.device ? deviceControls.infoEditorOpen : information.editorOpen)
    }
    RowLayout {
        objectName: "layoutAccessoryHeader"
        spacing: 16
        Layout.fillWidth: true
        Layout.minimumHeight: 56 * root.controlScale
        Layout.preferredHeight: 56 * root.controlScale
        Layout.maximumHeight: 56 * root.controlScale
        Item { visible: configureButton.visible; Layout.preferredWidth: configureButton.Layout.preferredWidth }
        Item {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: 40 * root.controlScale
            MarqueeLabel {
                id: accessoryTitle
                objectName: "layoutAccessoryTitle"
                anchors.centerIn: parent
                width: Math.min(parent.width, accessoryTitleMetrics.advanceWidth(text))
                height: parent.height
                text: root.controller.objectLabel(root.accessory.title || "Accessory", String(root.accessory.roadNumber || ""))
                color: "white"
                font.pixelSize: 28 * root.controlScale
            }
        }
        CabButton { id: configureButton; visible: root.accessory.kind === "AMC2" || root.accessory.uncoupler === true; text: "Configure"; Layout.preferredHeight: 56 * root.controlScale; Layout.preferredWidth: 132 * root.controlScale; font.pixelSize: 22 * root.controlScale; activateOnRelease: true; onClicked: root.navigate(() => root.configureRequested(root.accessory.tmccId)) }
    }
    AccessoryDeviceControls {
        id: deviceControls
        infoReadOnly: true
        visible: root.device
        Layout.fillWidth: true
        Layout.fillHeight: true
        controller: root.controller.accessories
        accessory: root.accessory
        compact: true
        keyContentScale: 2.5 * root.controlScale
        tabScale: root.controlScale
        tabLabelPixelSize: 22
        infoController: root.controller.info
        controlTabIndex: root.page
        infoSelected: root.page === infoTabIndex
        onTabRequested: index => root.navigate(() => {
            root.page = index
            if (index === infoTabIndex) root.controller.info.openFor("ACC",root.accessory.tmccId,false,root.accessory.kind)
        })
    }
    Flickable {
        id: accessoryTabs
        objectName: "layoutAccessoryTabs"
        visible: !root.device
        Layout.fillWidth: true
        Layout.topMargin: 8
        Layout.preferredHeight: 46 * root.controlScale + (contentWidth > width ? 12 : 0)
        Layout.minimumHeight: Layout.preferredHeight
        Layout.maximumHeight: Layout.preferredHeight
        contentWidth: accessoryTabButtons.implicitWidth
        contentHeight: 46 * root.controlScale
        clip: true
        flickableDirection: Flickable.HorizontalFlick
        ScrollBar.horizontal: ListScrollBar {
            orientation: Qt.Horizontal
            height: 10
            width: parent.width
            policy: accessoryTabs.contentWidth > accessoryTabs.width ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }
        Row {
            id: accessoryTabButtons
            spacing: 6
            Repeater {
                model: ["Controls","ACC","Info"]
                CabPageTab {
                    required property string modelData
                    required property int index
                    width: 110 * root.controlScale; height: 46 * root.controlScale; text: modelData
                    labelPixelSize: 22 * root.controlScale
                    checked: root.page === index
                    onClicked: root.navigate(() => {
                        root.page = index
                        if (index === 2) root.controller.info.openFor("ACC",root.accessory.tmccId,false,"OPERATING")
                    })
                }
            }
        }
    }
    AccessoryOperatingView {
        id: operatingControls
        objectName: "layoutOperatingControls"
        visible: !root.device && root.page === 0
        Layout.fillWidth: true
        Layout.fillHeight: true
        controlsOnly: true
        controller: root.controller.accessories
        accessory: root.accessory
        infoController: root.controller.info
        requestNavigation: root.navigate
        onInfoRequested: root.navigate(() => {
            root.page = 2
            root.controller.info.openFor("ACC",root.accessory.tmccId,false,"OPERATING")
        })
    }
    AccessoryDeviceControls {
        objectName: "layoutOperatingAcc"
        visible: !root.device && root.page === 1
        Layout.fillWidth: true
        Layout.fillHeight: true
        controller: root.controller.accessories
        accessory: ({ kind: "TMCC", key: root.accessory.key || "", tmccId: root.accessory.tmccId || 0,
            cabKeyLabels: root.accessory.cabKeyLabels || ({}) })
        compact: true
        keyContentScale: 2.5 * root.controlScale
        tabScale: root.controlScale
        tabLabelPixelSize: 22
        showTmccTab: false
        fillTmccKeypad: true
    }
    StateInfoView {
        id: information
        readOnly: true
        visible: !root.device && root.page === 2
        Layout.fillWidth: true
        Layout.fillHeight: true
        controller: root.controller.info
        showCloseButton: false
    }
    onVisibleChanged: if (!visible && root.accessory.key) controller.accessories.releaseConfiguredHolds(root.accessory.key)
    Component.onDestruction: if (controller && accessory.key) controller.accessories.releaseConfiguredHolds(accessory.key)
}

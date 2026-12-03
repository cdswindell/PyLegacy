import QtQuick

ManagePanel {
    id: root
    required property var controller
    layoutMode: true
    controlScale: typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    admin: controller.admin
    cab: controller.cab
    onAccessoriesRequested: controller.accessories.reload()
    onImagesRequested: {
        controller.cab.refreshArtwork()
        controller.accessories.reload()
    }
}

import QtQuick
import QtQuick.Controls
import QtQuick.Window

Item {
    id: root
    width: 0
    height: 0
    visible: false

    property Item sliderControl: null
    property Item saveButton: null
    property Item cancelButton: null
    property Item backButton: null
    function activateSave() {
        if (saveButton && saveButton.visible && saveButton.enabled) saveButton.clicked()
    }
    function activateBack() {
        if (!backButton || !backButton.visible) return false
        if (backButton.enabled) backButton.clicked()
        return true
    }
    function activateCancel() {
        if (cancelButton) {
            if (cancelButton.visible && cancelButton.enabled) cancelButton.clicked()
        } else if (popup) popup.close()
    }

    property QtObject popup: null
    property Item owner: null
    property Item boundsOwner: null
    property bool centerPopup: true
    property bool paneScoped: true
    property bool fillBounds: false
    property real margin: 12
    readonly property Item workspace: findWorkspace(owner)
    readonly property Item overlay: owner ? owner.Overlay.overlay : null
    readonly property bool deckScope: workspace !== null && workspace.steamDeckLayout === true
    readonly property bool active: engaged && deckScope && popup !== null && overlay !== null
    readonly property real availableWidth: Math.max(0, popupBounds.width - 2 * margin)
    readonly property real availableHeight: Math.max(0, popupBounds.height - 2 * margin)
    property bool engaged: false
    property rect contentBounds: Qt.rect(0, 0, 0, 0)
    property bool geometryReady: false
    readonly property bool geometryActive: engaged && geometryReady && popup !== null && overlay !== null
    property bool anchorReady: false
    property rect paneBounds: Qt.rect(0, 0, 0, 0)
    property rect popupBounds: Qt.rect(0, 0, 0, 0)
    property Item originalParent: null
    property Item originalAnchor: null
    property real requestedWidth: 0
    property real requestedHeight: 0
    property bool tracksImplicitHeight: false
    property real requestedX: 0
    property real requestedY: 0
    property int originalClosePolicy: Popup.NoAutoClose
    property bool originalDim: false
    property real popupLayer: 1000
    readonly property real scopedWidth: fillBounds ? availableWidth : Math.min(requestedWidth, availableWidth)
    readonly property real scopedHeight: fillBounds ? availableHeight : Math.min(
        tracksImplicitHeight && popup ? popup.implicitHeight : requestedHeight, availableHeight)
    property point requestedOrigin: Qt.point(0, 0)
    readonly property real scopedX: centerPopup
        ? popupBounds.x + (popupBounds.width - scopedWidth) / 2
        : Math.max(popupBounds.x + margin,
            Math.min(requestedOrigin.x, popupBounds.x + popupBounds.width - margin - scopedWidth))
    readonly property real scopedY: centerPopup
        ? popupBounds.y + (popupBounds.height - scopedHeight) / 2
        : Math.max(popupBounds.y + margin,
            Math.min(requestedOrigin.y, popupBounds.y + popupBounds.height - margin - scopedHeight))

    function findWorkspace(item) {
        while (item) {
            if (item.deckPane !== undefined && item.steamDeckLayout !== undefined)
                return item
            item = item.parent
        }
        return null
    }

    function refreshBounds() {
        if (!workspace || !overlay)
            return
        const first = workspace.mapToItem(overlay, 0, 0)
        const last = workspace.mapToItem(overlay, workspace.width, workspace.height)
        const left = Math.max(0, Math.min(first.x, last.x))
        const top = Math.max(0, Math.min(first.y, last.y))
        const right = Math.min(overlay.width, Math.max(first.x, last.x))
        const bottom = Math.min(overlay.height, Math.max(first.y, last.y))
        const bounds = paneScoped
            ? Qt.rect(left, top, Math.max(0, right - left), Math.max(0, bottom - top))
            : Qt.rect(0, 0, overlay.width, overlay.height)
        if (paneBounds.x !== bounds.x || paneBounds.y !== bounds.y
            || paneBounds.width !== bounds.width || paneBounds.height !== bounds.height)
            paneBounds = bounds
        let popupArea = bounds
        if (boundsOwner) {
            const start = boundsOwner.mapToItem(overlay, 0, 0)
            const end = boundsOwner.mapToItem(overlay, boundsOwner.width, boundsOwner.height)
            const x = Math.max(bounds.x, Math.min(start.x, end.x))
            const y = Math.max(bounds.y, Math.min(start.y, end.y))
            const edgeX = Math.min(bounds.x + bounds.width, Math.max(start.x, end.x))
            const edgeY = Math.min(bounds.y + bounds.height, Math.max(start.y, end.y))
            popupArea = Qt.rect(x, y, Math.max(0, edgeX - x), Math.max(0, edgeY - y))
        }
        // Keep the existing header key outside every Deck popup, including
        // nested keyboards. The overlay key remains the same ordinary button.
        let clearTop = popupArea.y
        for (const child of overlay.children) {
            if (child.objectName !== "allStopButton" || !child.visible)
                continue
            const start = child.mapToItem(overlay, 0, 0)
            const end = child.mapToItem(overlay, child.width, child.height)
            const stop = Qt.rect(start.x, start.y, end.x - start.x, end.y - start.y)
            if (stop.x < bounds.x + bounds.width && stop.x + stop.width > bounds.x
                && stop.y < bounds.y + bounds.height && stop.y + stop.height > bounds.y)
                clearTop = Math.max(clearTop, stop.y + stop.height)
        }
        popupArea = Qt.rect(popupArea.x, clearTop, popupArea.width,
            Math.max(0, popupArea.y + popupArea.height - clearTop))
        if (popupBounds.x !== popupArea.x || popupBounds.y !== popupArea.y
            || popupBounds.width !== popupArea.width || popupBounds.height !== popupArea.height)
            popupBounds = popupArea
        if (popup && popup.contentItem) {
            const content = popup.contentItem
            const origin = content.mapToItem(overlay, 0, 0)
            const edge = content.mapToItem(overlay, content.width, content.height)
            const area = Qt.rect(origin.x, origin.y, edge.x - origin.x, edge.y - origin.y)
            if (contentBounds.x !== area.x || contentBounds.y !== area.y
                || contentBounds.width !== area.width || contentBounds.height !== area.height)
                contentBounds = area
        }
        if (originalAnchor || originalParent) {
            const center = originalAnchor
                ? originalAnchor.mapToItem(overlay, originalAnchor.width / 2, originalAnchor.height / 2) : null
            const origin = center ? Qt.point(center.x - requestedWidth / 2, center.y - requestedHeight / 2)
                : originalParent.mapToItem(overlay, requestedX, requestedY)
            if (requestedOrigin.x !== origin.x || requestedOrigin.y !== origin.y)
                requestedOrigin = origin
        }
    }

    function beginScope() {
        if (engaged || !deckScope || !popup || !overlay)
            return
        originalParent = popup.parent
        geometryReady = false
        originalClosePolicy = popup.closePolicy
        originalDim = popup.dim
        popupLayer = Math.max(1000, Math.min(99000, popup.z))
        // Each active scope leaves its shield immediately below its popup.
        // Later editors/keyboards in the same pane sit above earlier ones.
        for (const child of overlay.children) {
            const scope = child.panePopupScope
            if (scope && scope !== root && scope.active && scope.workspace === workspace)
                popupLayer = Math.min(99000, Math.max(popupLayer, scope.popupLayer + 2))
        }
        refreshBounds()
        engaged = true
        if (workspace.controllerPopupScopes !== undefined)
            workspace.controllerPopupScopes = workspace.controllerPopupScopes.concat([root])
    }

    function captureGeometry() {
        if (!active || geometryReady || popup.width <= 0 || popup.height <= 0)
            return
        // Keep the caller's geometry bindings alive through all frame callbacks.
        // Keypads and other panels can derive their initial size there.
        originalParent = popup.parent
        originalAnchor = popup.anchors.centerIn
        requestedWidth = popup.width
        requestedHeight = popup.height
        tracksImplicitHeight = Math.abs(popup.height - popup.implicitHeight) < 1
        requestedX = popup.x
        requestedY = popup.y
        refreshBounds()
        geometryReady = true
        anchorReady = originalAnchor !== null
    }

    function endScope() {
        // Restore the anchor while its temporary parent is still valid, then
        // restore the parent. No x/y setter ever touches an anchored popup.
        anchorReady = false
        if (workspace && workspace.controllerPopupScopes !== undefined)
            workspace.controllerPopupScopes = workspace.controllerPopupScopes.filter(scope => scope !== root)
        engaged = false
        geometryReady = false
        originalParent = null
        originalAnchor = null
    }

    function outsideOriginalParent(point) {
        if (!originalParent)
            return true
        const mapped = shield.mapToItem(originalParent, point.x, point.y)
        return mapped.x < 0 || mapped.y < 0 || mapped.x >= originalParent.width || mapped.y >= originalParent.height
    }

    function outsidePressed(point) {
        if (originalClosePolicy & Popup.CloseOnPressOutside
            || (originalClosePolicy & Popup.CloseOnPressOutsideParent && outsideOriginalParent(point)))
            popup.close()
    }

    function outsideReleased(point) {
        if (originalClosePolicy & Popup.CloseOnReleaseOutside
            || (originalClosePolicy & Popup.CloseOnReleaseOutsideParent && outsideOriginalParent(point)))
            popup.close()
    }

    Connections {
        target: root.popup
        function onAboutToShow() { root.beginScope() }
        function onClosed() {
            if (root.sliderControl) root.sliderControl.controllerMove(0, 100)
            root.endScope()
        }
    }
    Connections {
        target: root.active && root.overlay ? root.overlay.Window.window : null
        function onAfterAnimating() {
            if (root.active) {
                root.refreshBounds()
                if (!root.geometryReady)
                    Qt.callLater(root.captureGeometry)
            }
        }
    }
    Binding {
        target: root.sliderControl
        property: "controllerEnabled"
        when: root.sliderControl !== null && root.workspace !== null
        value: root.active && root.workspace.controllerTopPopup === root &&
            root.workspace.controllerPanelAvailable !== false &&
            !(typeof deckController !== "undefined" && deckController.controlsVisible)
        restoreMode: Binding.RestoreBindingOrValue
    }
    onDeckScopeChanged: {
        if (deckScope && popup && popup.visible)
            beginScope()
        else if (!deckScope)
            endScope()
    }
    Component.onCompleted: if (popup && popup.visible) beginScope()

    Binding {
        target: root.popup
        property: "parent"
        when: root.geometryActive
        value: root.originalAnchor ? anchorParent : root.overlay
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "modal"
        when: root.active && root.paneScoped
        value: false
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "dim"
        when: root.active && root.paneScoped
        value: false
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "clip"
        when: root.geometryActive
        value: true
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "popupType"
        when: root.active
        value: Popup.Item
        restoreMode: Binding.RestoreBindingOrValue
    }

    Binding {
        target: root.popup
        property: "width"
        when: root.geometryActive
        value: root.scopedWidth
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "height"
        when: root.geometryActive
        value: root.scopedHeight
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "x"
        when: root.geometryActive && !root.originalAnchor
        value: root.scopedX
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "y"
        when: root.geometryActive && !root.originalAnchor
        value: root.scopedY
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "anchors.centerIn"
        when: root.anchorReady && root.popup !== null
        value: anchorParent
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "z"
        when: root.active
        value: root.popupLayer
        restoreMode: Binding.RestoreBindingOrValue
    }
    Binding {
        target: root.popup
        property: "closePolicy"
        when: root.active
        value: root.originalClosePolicy & Popup.CloseOnEscape
        restoreMode: Binding.RestoreBindingOrValue
    }

    Item {
        id: anchorParent
        parent: root.overlay
        x: root.scopedX
        y: root.scopedY
        width: root.scopedWidth
        height: root.scopedHeight
        visible: root.geometryActive
        z: root.popupLayer - 2
    }

    // Observe just above the popup's content: native Qt buttons can accept a
    // press before an ancestor handler sees it. This passive surface never grabs
    // exclusively or participates in the content's Column/Layout geometry.
    Item {
        parent: root.overlay
        x: root.contentBounds.x
        y: root.contentBounds.y
        width: root.contentBounds.width
        height: root.contentBounds.height
        z: root.popupLayer + 0.25
        visible: root.geometryActive && root.paneScoped && root.workspace && root.workspace.deckPane
        PointHandler {
            acceptedButtons: Qt.LeftButton
            onActiveChanged: {
                if (active && typeof deckController !== "undefined" && deckController)
                    deckController.focusPane(root.workspace.objectName === "leftWorkspace" ? "left" : "right")
            }
        }
    }

    Rectangle {
        id: shield
        property var panePopupScope: root
        parent: root.overlay
        x: root.paneBounds.x
        y: root.paneBounds.y
        width: root.paneBounds.width
        height: root.paneBounds.height
        z: root.popupLayer - 1
        visible: root.active && root.paneScoped
        color: root.originalDim ? "#66000000" : "transparent"
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            onPressed: mouse => { mouse.accepted = true; root.outsidePressed(mouse) }
            onReleased: mouse => { mouse.accepted = true; root.outsideReleased(mouse) }
            onWheel: wheel => { wheel.accepted = true }
        }
    }
}

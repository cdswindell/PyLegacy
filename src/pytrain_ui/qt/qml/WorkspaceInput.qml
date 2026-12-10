import QtQuick

QtObject {
    id: root

    // Device-neutral presentation/actions contract. Profile routing stays in Python.
    readonly property int apiVersion: 1
    required property Item workspace
    required property Item routeView
    required property Item accessoryView
    required property Item catalog

    function snapshot() {
        const roster = workspace.controllerRoster ? workspace.controllerRoster.inputRoster : null
        const stride = roster && roster.currentItem ? roster.currentItem.height + roster.spacing : 70
        return Object.assign({}, workspace.controllerInputState, {rosterStride: stride})
    }

    function closePopup() { workspace.controllerClosePopup() }
    function adjustPopup(direction, repeatInterval) { workspace.controllerAdjustPopup(direction, repeatInterval) }
    function savePopup() { workspace.controllerSavePopup() }
    function backPopup() { workspace.controllerBackPopup() }
    function moveChooser(delta) { workspace.controllerInfo.controllerMoveChoice(delta) }
    function selectChooser() { workspace.controllerInfo.controllerSelectChoice() }
    function cancelChooser() { workspace.controllerInfo.controllerCancelChoice() }
    function moveLcs(delta) { workspace.controllerLcs.controllerMove(delta) }
    function markLcs() { workspace.controllerLcs.controllerMark() }
    function revertLcs() { workspace.controllerLcs.controllerRevert() }
    function advanceLcs() { workspace.controllerLcs.controllerAdvance() }
    function backLcs() { workspace.controllerLcs.controllerBack() }
    function scrollLcs(pixels) { workspace.controllerLcs.controllerScroll(pixels) }
    function editRoute(action, delta) { routeView.controllerEditRoute(action, delta) }
    function moveRoutePicker(delta) { return routeView.controllerPickerMove(delta) }
    function addRoutePicker() { routeView.controllerPickerAdd() }
    function clearRoutePicker() { routeView.controllerPickerClear() }
    function cancelRoutePicker() { routeView.controllerPickerCancel() }
    function toggleRosterOptions() { workspace.controllerToggleRosterOptions() }
    function toggleRoster() { workspace.controllerToggleRoster() }
    function hideRoster() { workspace.controllerHideRoster() }
    function scrollRoute(pixels) { routeView.controllerRouteScroll(pixels) }
    function scrollAdmin(pixels) { workspace.controllerScrollAdmin(pixels) }
    function navigateRoster(delta, edge) { workspace.controllerNavigate(delta, edge) }
    function selectRoster() { workspace.controllerSelect() }
    function editRoster() { workspace.controllerEditCatalog() }
    function moveAnalog(step) { accessoryView.controllerMoveAnalog(step) }
    function analogDirection() { accessoryView.controllerAnalogDirection() }
    function releaseAnalog() { accessoryView.controllerReleaseAnalog() }
    function clearMomentary(key) { catalog.clearPendingMomentary(key) }
    function previewMomentary(key, active) { catalog.previewMomentary(key, catalog, active) }
    function stepSensor(delta) { workspace.controllerStepSensor(delta) }
    function selectSensor() { workspace.controllerSelectSensor() }
    function revertSensor() { workspace.controllerRevertSensor() }
    function accessoryBack() { return workspace.controllerAccessoryBack() }
}

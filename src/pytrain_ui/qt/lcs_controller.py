"""Qt-facing controller for LCS module configuration."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
import logging
from typing import Callable

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from pytrain.pdi.lcs_req import LcsReq
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.utils.path_utils import find_file

from pytrain.gui.controller.lcs_config_panel import (
    PRESS_DELAY,
    READBACK_TIMEOUT_MSEC,
    SCOPE_LABEL,
    VERIFY_DELAY,
    VERIFY_POLL_DELAY,
)
from pytrain.gui.controller.lcs_device_registry import (
    MAX_TMCC_ID,
    SENSOR_TRACK_ACTION,
    configurable_devices,
    enabled_modes,
    programmed_options,
    reported_mode,
)
from pytrain.gui.controller.lcs_sequence_builder import LcsProgram, build_program
from pytrain.gui.controller.lcs_id_map import occupants, occupants_of, overlaps, train_overlaps, trains_of

from .asset_cache import AssetCache
from .command_sender import QueuedCommandSender
from .lcs_snapshot import LcsAddressSnapshot
from .snapshot_loader import SnapshotLoader
from .retirement import retirements

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _ConfigurationDelivery:
    requests: tuple[tuple[CommandReq | PdiReq, float], ...]
    completed: Callable[[str], None]

    def send(self) -> None:
        error = ""
        try:
            for request, delay in self.requests:
                request.send(delay=delay)
        except Exception as exc:
            log.exception("Error delivering LCS configuration")
            error = str(exc) or type(exc).__name__
        self.completed(error)


class LcsConfigController(QObject):
    """Expose the toolkit-neutral LCS registry to Qt Quick."""

    changed = Signal()
    initialConfigurationLoaded = Signal()
    readbackReceived = Signal(int, object)
    configurationDelivered = Signal(int, str)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        command_sender: QueuedCommandSender | None = None,
        background_refresh: bool = False,
    ) -> None:
        super().__init__(parent)
        self._closed = False
        self._address_snapshot = LcsAddressSnapshot() if background_refresh else None
        self._address_loader = (
            SnapshotLoader(LcsAddressSnapshot, self, publish_intermediate=True) if background_refresh else None
        )
        if self._address_loader is not None:
            self._address_loader.ready.connect(self._apply_addresses)
        self._edit_revision = 0
        self._reported_seed = None
        self._pending_reported = None
        self._assets = AssetCache(self)
        self._assets.ready.connect(lambda _key: self.changed.emit())
        self._command_sender = command_sender
        self._device_key = ""
        self._mode_key = ""
        self._base_id = 1
        self._options: dict[str, object] = {}
        self._configure_status = ""
        self._configure_state = ""
        self._configure_generation = 0
        self._unsubscribe_readback: Callable[[], None] | None = None
        self._sent_program: LcsProgram | None = None
        self.readbackReceived.connect(self._on_readback_received, Qt.ConnectionType.QueuedConnection)
        self.configurationDelivered.connect(self._on_configuration_delivered, Qt.ConnectionType.QueuedConnection)

    def _occupants_at(self, address, *, scope):
        if self._address_snapshot is not None:
            return self._address_snapshot.occupants_of(address, scope=scope)
        return occupants_of(address, scope=scope)

    def _overlaps(self, address, ports, *, scope):
        if self._address_snapshot is not None:
            return self._address_snapshot.overlaps(address, ports, scope=scope)
        return overlaps(address, ports, scope=scope)

    def _trains_at(self, address):
        return self._address_snapshot.trains_of(address) if self._address_snapshot is not None else trains_of(address)

    def _train_overlaps(self, address, ports):
        return (
            self._address_snapshot.train_overlaps(address, ports)
            if self._address_snapshot is not None
            else train_overlaps(address, ports)
        )

    def _user_edited(self):
        self._edit_revision += 1
        self._pending_reported = None

    @Slot(object)
    def _apply_addresses(self, snapshot):
        if self._closed:
            return
        changed = self._address_snapshot is None or snapshot.signature != self._address_snapshot.signature
        self._address_snapshot = snapshot
        before = dict(self._options)
        pending = self._pending_reported
        hydrated = False
        if pending is not None and pending[3] == self._edit_revision:
            hydrated = self._select_reported_module(*pending[:3], refresh=False)
            if hydrated:
                self._pending_reported = None
                self._reported_seed = None
        elif self._reported_seed == (self._device_key, self._mode_key, self._base_id, self._edit_revision):
            if self._load_reported_options(refresh=False):
                self._reported_seed = None
        if changed or before != self._options:
            self.changed.emit()
        if hydrated:
            self.initialConfigurationLoaded.emit()

    @Slot(object)
    def applyStateChanges(self, changes):
        if self._address_loader is not None and any(
            change.scope.name in {"ACCESSORY", "ACC", "SWITCH", "TRAIN", "IRDA", "SYNC"} for change in changes
        ):
            self.refreshModules()

    @Property("QVariantList", notify=changed)
    def devices(self) -> list[dict]:
        return [
            {
                "key": device.key,
                "label": device.label,
                "blurb": device.blurb,
                "warning": device.warning or "",
                "modes": [
                    {
                        "key": mode.key,
                        "name": mode.name,
                        "scope": mode.scope.name,
                        "ports": mode.ports,
                        "note": mode.note or "",
                    }
                    for mode in enabled_modes(device)
                ],
            }
            for device in configurable_devices()
        ]

    @Property(str, notify=changed)
    def deviceKey(self) -> str:
        return self._device_key

    def _device(self):
        return next((device for device in configurable_devices() if device.key == self._device_key), None)

    def _mode(self):
        device = self._device()
        if device is None:
            return None
        modes = enabled_modes(device)
        return next((mode for mode in modes if mode.key == self._mode_key), modes[0] if modes else None)

    @Property(str, notify=changed)
    def deviceLabel(self) -> str:
        device = self._device()
        return device.label if device is not None else ""

    @Property(str, notify=changed)
    def deviceImage(self) -> str:
        images = {
            "amc2": "LCS-AMC2-6-81641.jpg",
            "asc2": "LCS-ASC2-6-81639.jpg",
            "bpc2": "LCS-BPC2-6-81640.jpg",
            "sensor_track": "LCS-Sensor-Track-6-81294.jpg",
        }
        filename = images.get(self._device_key)
        if not filename:
            return ""
        return self._assets.image(filename, resolver=find_file)

    @Property(str, notify=changed)
    def modeKey(self) -> str:
        mode = self._mode()
        return mode.key if mode is not None else ""

    @Property(int, notify=changed)
    def baseId(self) -> int:
        return self._base_id

    @Property("QVariantList", notify=changed)
    def modes(self) -> list[dict]:
        device = self._device()
        if device is None:
            return []
        return [
            {
                "key": mode.key,
                "name": mode.name,
                "scope": SCOPE_LABEL.get(mode.scope, mode.scope.name),
                "ports": mode.ports,
                "maxBase": mode.max_base,
                "idsLabel": mode.ids_label(min(self._base_id, mode.max_base)),
                "note": mode.note or "",
            }
            for mode in enabled_modes(device)
        ]

    @Property("QVariantList", notify=changed)
    def options(self) -> list[dict]:
        device = self._device()
        mode = self._mode()
        if device is None or mode is None:
            return []
        rows = []
        for option in programmed_options(device, mode):
            choices = [
                {"index": index, "label": label, "selected": self._options.get(option.key, option.default) == value}
                for index, (label, value) in enumerate(option.choices)
            ]
            rows.append(
                {
                    "key": option.key,
                    "label": option.label,
                    "kind": option.kind.name,
                    "checked": bool(self._options.get(option.key, option.default)),
                    "choices": choices,
                    "note": option.note or "",
                }
            )
        return rows

    def _reported_occupant(self):
        device = self._device()
        mode = self._mode()
        if device is None or mode is None:
            return None
        return next(
            (
                item
                for item in self._occupants_at(self._base_id, scope=mode.scope)
                if item.device is device and item.base_id == self._base_id
            ),
            None,
        )

    def _load_reported_options(self, *, refresh=True) -> bool:
        device = self._device()
        mode = self._mode()
        occupant = self._reported_occupant()
        self._options = {}
        self._reported_seed = (self._device_key, self._mode_key, self._base_id, self._edit_revision)
        if refresh and self._address_loader is not None:
            self._address_loader.refresh()
        if device is None or mode is None or occupant is None or occupant.config is None:
            return False
        for option in programmed_options(device, mode):
            value = option.reported_by(occupant.config)
            if value is not None:
                self._options[option.key] = value
        return True

    @Property("QVariantList", notify=changed)
    def currentConfiguration(self) -> list[str]:
        """Describe the reported configuration at the address being edited."""
        occupant = self._reported_occupant()
        if occupant is None:
            return ["No matching configured module reported at this address."]
        scope = SCOPE_LABEL.get(occupant.effective_scope, occupant.effective_scope.name)
        mode = occupant.mode
        rows = [
            f"Module: {occupant.device.label}",
            f"TMCC ID: {occupant.base_id}",
            f"Scope: {scope}",
            f"Mode: {mode.name if mode is not None else scope}",
        ]
        device = self._device()
        selected_mode = self._mode()
        if device is not None and selected_mode is not None:
            for option in programmed_options(device, selected_mode):
                value = option.reported_by(occupant.config)
                if value is None:
                    continue
                if option.kind.name == "CHECKBOX":
                    display = "On" if bool(value) else "Off"
                else:
                    display = next((label for label, choice in option.choices if choice == value), str(value))
                rows.append(f"{option.label}: {display}")
        return rows

    @Property("QVariantList", notify=changed)
    def review(self) -> list[str]:
        device = self._device()
        mode = self._mode()
        if device is None or mode is None:
            return []
        try:
            return build_program(device, mode, self._base_id, self._options).display
        except ValueError:
            return []

    @Property(str, notify=changed)
    def programInstruction(self) -> str:
        device = self._device()
        mode = self._mode()
        if device is None or mode is None:
            return ""
        try:
            return build_program(device, mode, self._base_id, self._options).program_instruction
        except ValueError:
            return ""

    @Slot(str, int)
    def selectOption(self, key: str, index: int) -> None:
        device = self._device()
        if device is None:
            return
        try:
            option = device.option(key)
        except ValueError:
            return
        if not 0 <= index < len(option.choices):
            return
        self._user_edited()
        self._options[key] = option.choices[index][1]
        self.changed.emit()

    @Slot(str, bool)
    def setOptionChecked(self, key: str, checked: bool) -> None:
        self._user_edited()
        self._options[key] = checked
        self.changed.emit()

    @Slot()
    def clearConfigureStatus(self) -> None:
        """Clear feedback from an earlier configuration attempt."""
        self._configure_generation += 1
        self._stop_readback()
        self._sent_program = None
        self._set_configure_status("", "")

    @Property(str, notify=changed)
    def configureStatus(self) -> str:
        return self._configure_status

    @Property(str, notify=changed)
    def configureState(self) -> str:
        return self._configure_state

    def _set_configure_status(self, state: str, text: str) -> None:
        self._configure_state = state
        self._configure_status = text
        self.changed.emit()

    def _stop_readback(self) -> None:
        unsubscribe, self._unsubscribe_readback = self._unsubscribe_readback, None
        if unsubscribe is not None:
            if self._address_loader is not None:
                retirements.retire(unsubscribe, unsubscribe)
            else:
                try:
                    unsubscribe()
                except Exception:
                    log.exception("Unable to remove LCS readback subscription; retaining it for retry")
                    retirements.retire(unsubscribe, unsubscribe)

    def _listen_for_readback(self, program: LcsProgram, generation: int) -> None:
        if not PdiDispatcher.is_built():
            return
        dispatcher = PdiDispatcher.get()
        command = program.device.pdi_device.value.rx
        action = program.verify[0].action

        def receive(reply: LcsReq) -> None:
            if not self._closed and reply.tmcc_id == program.base_id and not reply.is_error:
                try:
                    self.readbackReceived.emit(generation, reply)
                except RuntimeError:
                    log.debug("Discarding LCS readback after Qt shutdown")

        dispatcher.subscribe(receive, command, action=action)
        self._unsubscribe_readback = partial(dispatcher.unsubscribe, receive, command, command=action)

    @Slot(int, object)
    def _on_readback_received(self, generation: int, reply: LcsReq) -> None:
        if generation != self._configure_generation or self._configure_state != "polling":
            return
        program = self._sent_program
        if program is None:
            return
        mode = program.device.mode_for_pdi_mode(reported_mode(program.device, reply))
        if mode is None or mode.scope != program.mode.scope:
            return
        differs = []
        if mode is not program.mode:
            differs.append("Mode")
        for option in programmed_options(program.device, program.mode):
            reported = option.reported_by(reply)
            expected = program.options.get(option.key)
            if reported is not None and reported != expected:
                differs.append(option.label)
        self._stop_readback()
        if differs:
            detail = ", ".join(dict.fromkeys(differs))
            self._set_configure_status(
                "error",
                f"Unsuccessful - not set as sent: {detail}. "
                f"Hold the {program.device.label}'s {program.device.program_button} button and try again.",
            )
        else:
            self._set_configure_status("success", "Success - the module reported the requested configuration.")

    def _readback_timeout(self, generation: int) -> None:
        if generation != self._configure_generation or self._configure_state != "polling":
            return
        self._stop_readback()
        program = self._sent_program
        if program is None:
            return
        self._set_configure_status(
            "error",
            f"Unsuccessful - no configuration reported. "
            f"Hold the {program.device.label}'s {program.device.program_button} button and try again.",
        )

    @Slot(result=str)
    def configure(self) -> str:
        if self._closed:
            return "The configurator is closed."
        device = self._device()
        mode = self._mode()
        if device is None or mode is None:
            return "Select a module and mode first."
        # Configure commits the displayed draft. A later read must not reseed it.
        self._user_edited()
        try:
            program = build_program(device, mode, self._base_id, self._options)
        except ValueError as exc:
            return str(exc)

        self._configure_generation += 1
        generation = self._configure_generation
        self._stop_readback()
        self._sent_program = program
        self._listen_for_readback(program, generation)
        self._set_configure_status(
            "polling",
            f"Configuration request sent.\nPolling the {device.label} to verify its configuration "
            "matches what was sent...",
        )

        requests = [(request, index * PRESS_DELAY) for index, request in enumerate(program.presses)]
        requests.extend(
            (request, at + index * PRESS_DELAY)
            for at in self._verify_times(len(program.presses))
            for index, request in enumerate(program.verify)
        )
        completed = (
            self.configurationDelivered.emit if self._command_sender is not None else self._on_configuration_delivered
        )
        delivery = _ConfigurationDelivery(tuple(requests), partial(completed, generation))
        if self._command_sender is None:
            delivery.send()
        else:
            self._command_sender.submit(delivery)
        return ""

    @Slot(int, str)
    def _on_configuration_delivered(self, generation: int, error: str) -> None:
        if generation != self._configure_generation or self._configure_state != "polling":
            return
        if error:
            self._stop_readback()
            self._set_configure_status("error", f"Unable to send configuration: {error}")
        else:
            # Start the response budget after transport has scheduled the program,
            # rather than expiring it while its first acknowledgment is blocked.
            QTimer.singleShot(READBACK_TIMEOUT_MSEC, lambda: self._readback_timeout(generation))

    def close(self) -> None:
        self._closed = True
        cleanup = [("LCS assets", self._assets.close), ("LCS readback", self.clearConfigureStatus)]
        if self._address_loader is not None:
            cleanup.insert(0, ("LCS address reader", self._address_loader.close))
        if self._command_sender is not None:
            cleanup.append(("LCS command sender", self._command_sender.close))
        cleanup.append(("LCS subscription retirement", retirements.retry))
        for name, close in cleanup:
            try:
                close()
            except Exception:
                # Keep the resource on this controller for a later explicit retry.
                log.exception("Unable to close %s; continuing shutdown", name)

    @staticmethod
    def _verify_times(presses: int) -> list[float]:
        """Return the same post-programming verification schedule as the legacy LCS tool."""
        after_presses = presses * PRESS_DELAY + VERIFY_DELAY
        budget = READBACK_TIMEOUT_MSEC / 1000 - after_presses
        asks = max(1, int(budget / VERIFY_POLL_DELAY) + 1)
        return [after_presses + ask * VERIFY_POLL_DELAY for ask in range(asks)]

    @Property("QVariantList", notify=changed)
    def assignments(self) -> list[dict]:
        mode = self._mode()
        if mode is None:
            return []
        rows = []
        for occupant in self._occupants_at(self._base_id, scope=mode.scope):
            rows.append(
                {
                    "text": (
                        f"{occupant.device.label} {SCOPE_LABEL.get(occupant.effective_scope, '')} "
                        f"{occupant.base_id} - {occupant.last_id}"
                    )
                }
            )
        if mode.scope.name == "TRAIN":
            rows.extend({"text": f"Train {train.base_id}: {train.name}"} for train in self._trains_at(self._base_id))
        return rows

    @Property("QVariantList", notify=changed)
    def conflicts(self) -> list[dict]:
        mode = self._mode()
        if mode is None:
            return []
        rows = []
        assigned = {
            (occupant.device.key, occupant.base_id, occupant.last_id, occupant.effective_scope)
            for occupant in self._occupants_at(self._base_id, scope=mode.scope)
        }
        for occupant in self._overlaps(self._base_id, mode.ports, scope=mode.scope):
            identity = (occupant.device.key, occupant.base_id, occupant.last_id, occupant.effective_scope)
            if identity in assigned:
                continue
            rows.append(
                {
                    "text": (
                        f"{occupant.device.label} {SCOPE_LABEL.get(occupant.effective_scope, '')} "
                        f"{occupant.base_id} - {occupant.last_id}"
                    )
                }
            )
        if mode.scope.name == "TRAIN":
            rows.extend(
                {"text": f"Train {train.base_id}: {train.name}"}
                for train in self._train_overlaps(self._base_id, mode.ports)
            )
        return rows

    @Slot(str)
    def selectMode(self, key: str) -> None:
        device = self._device()
        if device is None:
            return
        mode = next((item for item in enabled_modes(device) if item.key == key), None)
        if mode is None:
            return
        self._user_edited()
        self._mode_key = mode.key
        self._base_id = min(self._base_id, mode.max_base)
        self._load_reported_options()
        self.changed.emit()

    @Slot(int)
    def setBaseId(self, value: int) -> None:
        mode = self._mode()
        maximum = mode.max_base if mode is not None else MAX_TMCC_ID
        value = min(max(int(value), 1), maximum)
        if value != self._base_id:
            self._user_edited()
            self._base_id = value
            self._load_reported_options()
            self.changed.emit()

    @Property("QVariantList", notify=changed)
    def modules(self) -> list[dict]:
        """Return the LCS modules currently reported by the layout."""
        rows = []
        for occupant in self._address_snapshot.modules if self._address_snapshot is not None else occupants():
            mode = occupant.mode
            scope = SCOPE_LABEL.get(occupant.effective_scope, "")
            action = ""
            if occupant.device.key == "sensor_track":
                value = SENSOR_TRACK_ACTION.reported_by(occupant.config)
                if value is not None:
                    action = next(
                        (label for label, choice in SENSOR_TRACK_ACTION.choices if choice == value),
                        str(getattr(value, "name", value)),
                    )
            rows.append(
                {
                    "deviceKey": occupant.device.key,
                    "module": "IR" if occupant.device.key == "sensor_track" else occupant.device.label,
                    "tmccId": occupant.base_id,
                    "scope": scope,
                    "mode": mode.name if mode is not None and mode.name != scope else "",
                    "ids": (
                        str(occupant.base_id)
                        if occupant.last_id == occupant.base_id
                        else f"{occupant.base_id} - {occupant.last_id}"
                    ),
                    "action": action,
                }
            )
        return rows

    @Slot(int, str, result="QVariantList")
    def modulesForAddress(self, address: int, scope: str) -> list[dict]:
        """Resolve a roster port to its owning module using the captured address map."""
        namespace = {
            "ACC": CommandScope.ACC,
            "ACCESSORY": CommandScope.ACC,
            "SWITCH": CommandScope.SWITCH,
            "SW": CommandScope.SWITCH,
            "IRDA": CommandScope.IRDA,
            "TRAIN": CommandScope.TRAIN,
        }.get(scope.upper())
        if namespace is None:
            return []
        return [
            {
                "deviceKey": item.device.key,
                "module": item.device.label,
                "tmccId": item.base_id,
                "scope": SCOPE_LABEL.get(item.effective_scope, ""),
                "port": item.port_index or 0,
                "selectedId": address,
            }
            for item in self._occupants_at(address, scope=namespace)
        ]

    @Slot(str, int, str)
    def selectConfiguredModule(self, key: str, base_id: int, scope: str) -> None:
        """Load a module, then reconcile its reported settings without overwriting edits."""
        self._user_edited()
        self._select_reported_module(key, base_id, scope)
        if self._address_loader is not None:
            self._pending_reported = (key, base_id, scope, self._edit_revision)
            self._address_loader.refresh()

    def _select_reported_module(self, key, base_id, scope, *, refresh=True):
        previous = (self._device_key, self._mode_key, self._base_id, dict(self._options))
        device = next((item for item in configurable_devices() if item.key == key), None)
        if device is None:
            return False
        modes = enabled_modes(device)
        mode = next(
            (item for item in modes if SCOPE_LABEL.get(item.scope, item.scope.name) == scope),
            modes[0] if modes else None,
        )
        if mode is not None:
            reported = next(
                (
                    item
                    for item in self._occupants_at(base_id, scope=mode.scope)
                    if item.device is device and item.base_id == base_id and item.mode is not None
                ),
                None,
            )
            if reported is not None:
                mode = next((item for item in modes if item.key == reported.mode.key), mode)
        self._device_key = key
        self._mode_key = mode.key if mode is not None else ""
        maximum = mode.max_base if mode is not None else MAX_TMCC_ID
        self._base_id = min(max(int(base_id), 1), maximum)
        loaded = self._load_reported_options(refresh=refresh)
        if previous != (self._device_key, self._mode_key, self._base_id, self._options):
            self.changed.emit()
        return loaded

    @Slot(str)
    def selectDevice(self, key: str) -> None:
        if key == self._device_key:
            return
        if key and key not in {device.key for device in configurable_devices()}:
            return
        self._user_edited()
        self._device_key = key
        device = self._device()
        modes = enabled_modes(device) if device is not None else ()
        self._mode_key = modes[0].key if modes else ""
        self._options = {}
        if modes:
            self._base_id = min(self._base_id, modes[0].max_base)
            self._load_reported_options()
        self.changed.emit()

    @Slot()
    def refreshModules(self) -> None:
        if self._closed:
            return
        if self._address_loader is not None:
            self._address_loader.refresh()
        else:
            self.changed.emit()

    @Slot()
    def reset(self) -> None:
        self._user_edited()
        self._device_key = ""
        self._mode_key = ""
        self._base_id = 1
        self._options = {}
        self.changed.emit()

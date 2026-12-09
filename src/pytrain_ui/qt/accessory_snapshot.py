"""Detached accessory feedback and LCS capability lookups for live controls."""

from __future__ import annotations

from time import monotonic

from pytrain.db.accessory_state import AccessoryState
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.gui.accessories.accessory_registry import OperationAssets, PortBehavior
from pytrain.gui.accessories.configured_accessory import ConfiguredAccessory
from pytrain.gui.accessories.accessory_type import AccessoryType
from pytrain.gui.controller.lcs_id_map import occupants
from pytrain.protocol.constants import CommandScope

from ..accessory_contracts import AccessoryPowerState
from .state_snapshot import detached_state


class AccessoryStateReader:
    """Shared calculations over explicit state and occupant lookup boundaries."""

    def __init__(self, state_lookup, occupants_lookup):
        self.state = state_lookup
        self.occupants_of = occupants_lookup

    def lcs_labels(self, tmcc_ids: tuple[int, ...]) -> tuple[str, ...]:
        labels: list[str] = []
        seen: set[tuple[str, int, int | None]] = set()
        for tmcc_id in tmcc_ids:
            for occupant in self.occupants_of(tmcc_id):
                identity = (occupant.device.key, occupant.base_id, occupant.port_index)
                if identity in seen:
                    continue
                seen.add(identity)
                label = f"{occupant.device.label} {occupant.base_id}"
                if occupant.port_index is not None:
                    label += f" Port {occupant.port_index}"
                labels.append(label)
        return tuple(labels)

    def supports_relay(self, tmcc_id: int, kind: str) -> bool:
        matches = [occupant for occupant in self.occupants_of(tmcc_id) if occupant.device.label == kind]
        if matches:
            return any(occupant.mode.key == "acc_8" if occupant.mode else kind == "BPC2" for occupant in matches)
        state = self.state(tmcc_id)
        return bool(
            state
            and (
                (kind == "BPC2" and state.is_bpc2 and state.mode in (2, "NA", None))
                or (kind == "ASC2" and state.is_asc2 and state.mode == 0)
            )
        )

    def uncoupler_address(self, descriptor) -> int:
        configured = descriptor.configured_accessory
        if configured is not None:
            if configured.accessory_type != AccessoryType.UNCOUPLER:
                return 0
            address = configured.tmcc_id_for("uncouple")
        elif descriptor.kind == "ASC2":
            address = descriptor.primary_tmcc_id
        else:
            return 0
        state = self.state(address)
        if state is not None and state.is_deleted:
            return 0
        matches = [item for item in self.occupants_of(address) if item.device.label == "ASC2"]
        if matches:
            return (
                address
                if all(item.mode and item.mode.key == "acc_1" and item.base_id == address for item in matches)
                else 0
            )
        state = self.state(address)
        return address if state and not state.is_deleted and state.is_asc2 and state.mode == 1 else 0

    def relay_feedback(self, tmcc_id: int) -> AccessoryState | None:
        # The ACC state is shared if multiple modules occupy the same address.
        if len(self.lcs_labels((tmcc_id,))) > 1:
            return None
        return self.state(tmcc_id)

    def operation_feedback(self, operation: OperationAssets, address: int) -> tuple[AccessoryPowerState, bool]:
        if operation.behavior != PortBehavior.COMMAND:
            return self.power_state(self.relay_feedback(address))
        state = self.state(address)
        if state is None:
            return AccessoryPowerState.UNKNOWN, False

        def matches(binding):
            if callable(binding):
                return bool(binding(state))
            return binding is not None and binding in (state.aux_state, state.aux1_state, state.aux2_state)

        armed, disarmed = matches(operation.armed), matches(operation.disarmed)
        if armed != disarmed:
            return (AccessoryPowerState.ON if armed else AccessoryPowerState.OFF), False
        return AccessoryPowerState.UNKNOWN, False

    def gate_open(self, configured: ConfiguredAccessory, operation: OperationAssets) -> bool:
        operations = {item.key.strip().lower(): item for item in configured.operation_assets}
        while operation.gated_by is not None:
            operation = operations[operation.gated_by.strip().lower()]
            if self.operation_feedback(operation, configured.tmcc_id_for(operation.key))[0] != AccessoryPowerState.ON:
                return False
        return True

    @staticmethod
    def power_state(state: AccessoryState | None) -> tuple[AccessoryPowerState, bool]:
        if state is None or not state.is_known:
            return AccessoryPowerState.UNKNOWN, False
        if state.is_aux_on:
            value = AccessoryPowerState.ON
        elif state.is_aux_off:
            value = AccessoryPowerState.OFF
        else:
            value = AccessoryPowerState.UNKNOWN
        # LCS proxy state is authoritative once PDI control/config traffic has
        # populated it. Generic TMCC state remains useful but is command-inferred.
        authoritative = bool(getattr(state, "_pdi_source", False))
        return value, authoritative


class AccessoryStateSnapshot(AccessoryStateReader):
    """Capture under component locks in a worker; use only owned data afterward."""

    def __init__(self):
        self.captured_at = monotonic()
        self._states = {
            scope: {state.tmcc_id: detached_state(state) for state in ComponentStateStore.get().get_all(scope)}
            for scope in (CommandScope.ACC, CommandScope.IRDA)
        }
        captured_occupants = tuple(occupants(scope=CommandScope.ACC))
        super().__init__(
            self._accessory,
            lambda address: [item.at(address) for item in captured_occupants if item.claims(address)],
        )

    def _accessory(self, address):
        state = self._states[CommandScope.ACC].get(address)
        return state if isinstance(state, AccessoryState) else None

    def sensor(self, address):
        return self._states[CommandScope.IRDA].get(address)

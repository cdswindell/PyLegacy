"""Captured LCS modules and trains for configurator address and option queries."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.gui.controller.lcs_id_map import occupants, trains
from pytrain.gui.controller.lcs_device_registry import programmed_options
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.constants import CommandScope

from .state_snapshot import detached_state


class LcsAddressSnapshot:
    """Use existing registry discovery on detached inputs, then answer in memory."""

    def __init__(self):
        states, copies = {}, {}
        if ComponentStateStore.is_built():
            source = ComponentStateStore.get()
            for scope in (CommandScope.ACC, CommandScope.SWITCH, CommandScope.TRAIN, CommandScope.IRDA):
                for state in source.get_all(scope):
                    states[scope, state.tmcc_id] = detached_state(state, copies)
        store = SimpleNamespace(
            get_all=lambda scope: [state for (namespace, _address), state in states.items() if namespace == scope],
            get_state=lambda scope, address, _create=False: states.get((scope, address)),
        )
        configs = {}
        if PdiStateStore.is_built():
            source = PdiStateStore.get()
            configs = {key: deepcopy(source.get_all(key)) for key in source.keys()}
        pdi_store = SimpleNamespace(keys=lambda: list(configs), get_all=lambda key: configs.get(key, []))
        self.modules = tuple(occupants(store=store, pdi_store=pdi_store))
        self.trains = tuple(replace(train, state=None) for train in trains(store=store))
        self.signature = (
            tuple(
                (
                    item.device.key,
                    item.base_id,
                    item.effective_scope,
                    item.ports,
                    item.mode.key if item.mode else "",
                    bytes(item.config.as_bytes) if item.config else b"",
                    tuple(
                        (option.key, option.reported_by(item.config))
                        for option in programmed_options(item.device, item.mode)
                    )
                    if item.mode is not None
                    else (),
                )
                for item in self.modules
            ),
            self.trains,
        )

    def occupants_of(self, address, *, scope):
        return [item.at(address) for item in self.modules if item.effective_scope == scope and item.claims(address)]

    def overlaps(self, address, ports, *, scope):
        last = address + max(ports, 1) - 1
        return [
            item
            for item in self.modules
            if item.effective_scope == scope and item.base_id <= last and address <= item.last_id
        ]

    def trains_of(self, address):
        return [item for item in self.trains if item.claims(address)]

    def train_overlaps(self, address, ports):
        last = address + max(ports, 1) - 1
        return [item for item in self.trains if address <= item.base_id <= last]

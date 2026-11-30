#
#  PyTrain: a library for controlling Lionel Legacy engines, trains, switches, and accessories.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
#

from __future__ import annotations

import threading
from typing import List, TypeVar, overload

from ..pdi.pdi_device import PdiDevice, PdiDeviceConfig, SystemDeviceDict
from ..pdi.pdi_req import PdiReq

T = TypeVar("T", bound=PdiReq)


class PdiStateStore:
    _instance: PdiStateStore | None = None
    _lock = threading.RLock()

    def __new__(cls, *args, **kwargs):
        """
        Provides singleton functionality. We only want one instance
        of this class in a process
        """
        with cls._lock:
            if not PdiStateStore._instance:
                PdiStateStore._instance = super(PdiStateStore, cls).__new__(cls)
                PdiStateStore._instance._initialized = False
            return PdiStateStore._instance

    @classmethod
    def is_built(cls) -> bool:
        """
        True once some process has built the store; asking it anything before that raises.
        """
        return cls._instance is not None

    @classmethod
    def get(cls) -> PdiStateStore:
        if cls._instance is None:
            raise AttributeError("PdiStateStore not built")
        return cls._instance

    @classmethod
    def store(cls) -> SystemDeviceDict:
        if cls._instance is None:
            raise AttributeError("PdiStateStore not built")
        return cls._instance._pdi_devices

    @classmethod
    def get_config(cls, scope: PdiDevice, address: int, create: bool = False) -> PdiDeviceConfig | None:
        if cls._instance is None:
            raise AttributeError("PdiStateStore not built")
        if create:
            return cls._instance._pdi_devices[scope][address]
        else:
            return cls._instance.query(scope, address)

    def __init__(self) -> None:
        if self._initialized:
            return
        else:
            self._initialized = True
        self._pdi_devices = SystemDeviceDict()

    def __contains__(self, scope: PdiDevice) -> bool:
        return scope in self._pdi_devices

    def register_pdi_device(self, cmd: PdiReq) -> List[T] | None:
        return self._pdi_devices.register_pdi_device(cmd)

    def keys(self, scope: PdiDevice | None = None) -> List[PdiDevice] | List[int]:
        if scope is None:
            li = list(self._pdi_devices.keys())
            li.sort(key=lambda x: x.label)
        elif scope in self._pdi_devices:
            states = self.get_all(scope)
            li = list(s.tmcc_id for s in states)
            li.sort()
        else:
            li = []
        return li

    @overload
    def query(self, scope: PdiDevice, address: int) -> PdiDeviceConfig | None: ...

    @overload
    def query(self, scope: PdiDevice, address: None = None) -> List[PdiDeviceConfig] | None: ...

    def query(self, scope: PdiDevice, address: int | None = None) -> PdiDeviceConfig | List[PdiDeviceConfig] | None:
        """Return registered configuration objects, rather than the requests they emit."""
        if scope in self._pdi_devices:
            if address is None:
                return self.get_all(scope)
            elif address in self._pdi_devices[scope]:
                return self._pdi_devices[scope][address]
        return None

    def get_all(self, scope: PdiDevice) -> List[PdiDeviceConfig]:
        if scope in self._pdi_devices:
            # ignore dups where we store an entry for the item's road number
            valids = {v.tmcc_id for k, v in self._pdi_devices[scope].items()}
            devices = [v for k, v in self._pdi_devices[scope].items() if k in valids]
            devices.sort(key=lambda x: x.tmcc_id)
            return devices
        else:
            return []

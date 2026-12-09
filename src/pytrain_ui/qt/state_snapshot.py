"""Detached, read-only component views captured without holding cross-state locks."""

from __future__ import annotations

from copy import copy, deepcopy
from threading import Condition

from pytrain.db.component_state import ComponentState


def detached_state(state: ComponentState | None, copies: dict | None = None):
    """Copy one component under its lock; related parents are captured afterward.

    These objects are presentation inputs only. Delivery and edits must resolve
    the live target separately. Copied component data owns its nested records;
    no shared state lock is held while resolving a related component.
    """
    if state is None:
        return None
    copies = {} if copies is None else copies
    key = id(state)
    if key in copies:
        return copies[key]
    with state.synchronizer:
        result = copies[key] = copy(state)
        # ComponentState and CompDataMixin store these fields directly. The view
        # must not share the live Condition or mutable nested Base record data.
        result._cv = Condition()
        result._comp_data = deepcopy(state.comp_data)
        if hasattr(state, "_config_req"):
            result._config_req = deepcopy(state._config_req)
        for field in ("_signature", "_current_state"):
            if hasattr(state, field):
                setattr(result, field, deepcopy(getattr(state, field)))
        parent = getattr(state, "_parent", None)
    if parent is not None:
        result._parent = detached_state(parent, copies)
    return result

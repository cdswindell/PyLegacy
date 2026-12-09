"""Compare editable record values without consulting live state on Qt's thread."""

from dataclasses import dataclass, field


CONFLICT_MESSAGE = (
    "This record changed while you were editing. Your changes have not been saved. "
    "Reload the current values to review them, or keep your draft."
)
REPLACED_MESSAGE = (
    "This record was deleted or replaced while you were editing. Your draft has been kept. "
    "Reopen the current record before saving."
)


class EditConflict(ValueError):
    """A captured editor no longer matches its intended record."""


@dataclass
class EditBaseline:
    """Keep object identity separate from immutable editable values and own echoes."""

    record: object
    values: dict
    pending: dict = field(default_factory=dict)

    @staticmethod
    def comparison_value(key, value):
        if key == "number":
            text = str(value or "")
            return text.zfill(4) if text.strip("0") else ""
        return value

    def __post_init__(self):
        self.values = {key: self.comparison_value(key, value) for key, value in self.values.items()}

    def snapshot(self):
        """Give a save worker its own baseline while retaining the captured record identity."""
        return EditBaseline(self.record, dict(self.values), dict(self.pending))

    def conflicts(self, record, values):
        if record is not self.record:
            return dict.fromkeys((*self.values, "record"), True)
        result = {}
        for key, original in tuple(self.values.items()):
            current = self.comparison_value(key, values.get(key))
            accepted = self.pending.get(key)
            if accepted is not None:
                allowed, expected = accepted
                if current == expected:
                    self.values[key] = current
                    self.pending.pop(key, None)
                elif current not in allowed:
                    result[key] = True
            elif current != original:
                result[key] = True
        return result

    def require_current(self, record, values):
        conflicts = self.conflicts(record, values)
        if conflicts:
            raise EditConflict(REPLACED_MESSAGE if "record" in conflicts else CONFLICT_MESSAGE)

    def accept(self, changes, *, created_record=None):
        if created_record is not None and self.record is None:
            self.record = created_record
        for key, value in changes.items():
            value = self.comparison_value(key, value)
            if key not in self.values:
                continue
            allowed = self.pending.get(key, ((self.values[key],), None))[0]
            self.pending[key] = (tuple(dict.fromkeys((*allowed, value))), value)

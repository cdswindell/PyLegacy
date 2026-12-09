"""Application-wide cancellation of queued delivery and active GUI gestures."""

from PySide6.QtCore import QObject, Signal

from .command_sender import CommandDeliveryGroup


class EmergencyStopController(QObject):
    stopped = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.delivery_group = CommandDeliveryGroup(on_halt=self.stopped.emit)

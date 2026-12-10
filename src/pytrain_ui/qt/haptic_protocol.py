"""Small, bounded messages shared by the GUI and its output-only helper."""

import struct

REQUEST = struct.Struct("!dbB")
BUTTON_GAIN = 127
MIN_LEVEL_GAIN = -15
MAX_LEVEL_GAIN = 5
BOTH_PADS = 2


def gain_for_level(level: int, maximum: int) -> int:
    """Map a discrete level to signed gain without changing the Click waveform."""
    if type(level) is not int or type(maximum) is not int or not 1 <= maximum <= 255 or not 0 <= level <= maximum:
        raise ValueError("Haptic level must be within its bounded integer range")
    return round(MIN_LEVEL_GAIN + (MAX_LEVEL_GAIN - MIN_LEVEL_GAIN) * level / maximum)


def valid_request_gain(gain: int, selector: int) -> bool:
    return selector in (0, 1, BOTH_PADS) and (gain == BUTTON_GAIN or MIN_LEVEL_GAIN <= gain <= MAX_LEVEL_GAIN)

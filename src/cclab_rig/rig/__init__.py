"""Rig hardware: config parsing, digital IO, reward, joystick, event codes.

Backends implement the Protocols in :mod:`cclab_rig.rig.base` and are selected
from the parsed config rather than chosen by the caller, so dummy mode is a
config file rather than a code edit (P12).
"""

from __future__ import annotations

__all__: list[str] = []

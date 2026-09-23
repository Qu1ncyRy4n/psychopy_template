"""Eye tracking, behind one Protocol.

The tracker is injected, not imported: ``tracker="eyelink"`` by default,
``"mouse"`` for off-rig work, ``"eyna"`` declared but unimplemented. A task
file names a string; which object appears is decided once, at session
construction (P10, P12).

``eyna`` refuses at *construction* rather than at first ``gaze()`` (P16), so a
session cannot start and then die twenty trials in. Its stubs carry the
signatures EYNA will need, taken from ``RoSE_Task_Code``'s ``eyna_utils.py``,
so the file documents the future rather than merely refusing.
"""

from __future__ import annotations

__all__: list[str] = []

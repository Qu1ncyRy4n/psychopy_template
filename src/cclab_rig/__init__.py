"""cclab-rig — experiment stack for the UC Davis Cognitive Control Lab.

A Python/PsychoPy replacement for the lab's MATLAB/Psychtoolbox stack,
structured as a library plus experiment templates.

The core imports nothing outside the standard library, so it can be developed
and tested on any machine. Hardware backends live behind Protocols and are
selected from the rig config at session construction (P10, P12).

Start at ``spec/API.md``.
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.0.1"

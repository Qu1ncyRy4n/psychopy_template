"""Domain types.

A ``float`` meaning milliseconds and a ``float`` meaning seconds are the same
type to a checker and a five-hour debugging session to a human. In the code
this library replaces, ``cclabPulse`` takes milliseconds and ``WaitSecs`` takes
seconds, ten lines apart.

Every quantity that has a unit gets a ``NewType``, so passing one where another
is expected is a static error. See ``spec/TOOLCHAIN.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, NewType, override

__all__ = [
    "DEFAULT_GAP_MS",
    "DEFAULT_MARGIN_MS",
    "DEFAULT_PULSE_MS",
    "REWARD_RATE_HZ",
    "REWARD_VOLTS",
    "Degrees",
    "EventCode",
    "JoystickPos",
    "LineSet",
    "Millis",
    "Pixels",
    "Seconds",
    "TrialIndex",
    "Volts",
]

#: Monotonic seconds, origin at an arbitrary point. Never wall-clock (P2).
Seconds = NewType("Seconds", float)

#: Milliseconds. Pulse widths and valve-open durations are specified this way
#: because that is what the existing rig config and lab vocabulary use.
Millis = NewType("Millis", float)

#: Volts, as read from or written to an analog channel.
Volts = NewType("Volts", float)

#: Degrees of visual angle.
Degrees = NewType("Degrees", float)

#: Screen pixels.
Pixels = NewType("Pixels", float)

#: An integer event code as recorded by the neural acquisition system.
EventCode = NewType("EventCode", int)

#: Zero-based trial index within a session.
TrialIndex = NewType("TrialIndex", int)

#: One joystick axis, thresholded against its calibration voltages.
#: Matches ``cclabJoystickPos()``, which returns one of 1, 0, -1.
AxisPos = Literal[-1, 0, 1]

#: Default TTL pulse width, matching ``cclabPulse``'s own default of 1 ms.
#: A module-level constant rather than an inline ``Millis(1.0)`` default,
#: because a constructor call in a default argument is evaluated once at
#: definition time and shared (ruff B008).
DEFAULT_PULSE_MS: Final[Millis] = Millis(1.0)

#: Silence between repeated reward deliveries. This is **50, not 0**:
#: ``cclabReward(msec, n=1, gap=50)``. An earlier draft of this library assumed
#: 0, which would have run the pump continuously across repeats and delivered
#: n times the intended volume in one unbroken pour.
DEFAULT_GAP_MS: Final[Millis] = Millis(50.0)

#: Leading and trailing 0 V padding on the reward waveform.
#: ``addParameter(p, 'margin', 50)`` in ``cclabReward.m``.
DEFAULT_MARGIN_MS: Final[Millis] = Millis(50.0)

#: The buffered analog output rate for the reward waveform.
REWARD_RATE_HZ: Final[float] = 5000.0

#: Full scale reward output; ``write(g_dio.reward.daq, 5*s)``.
REWARD_VOLTS: Final[Volts] = Volts(5.0)


@dataclass(frozen=True, slots=True)
class JoystickPos:
    """Thresholded joystick displacement.

    Attributes:
        h: Horizontal axis, one of -1, 0, 1.
        v: Vertical axis, one of -1, 0, 1. Zero on rigs with a single axis.
    """

    h: AxisPos
    v: AxisPos


@dataclass(frozen=True, slots=True)
class LineSet:
    """A set of digital output lines to assert simultaneously.

    ``cclabPulse.m`` takes its ``which`` argument as a string and iterates it
    character by character, building one sample vector written atomically --
    so ``cclabPulse('AC')`` raises A and C together. ``dio-ni-win.md`` states
    it outright: "Multiple lines can be pulsed simultaneously."

    Construct through :meth:`RigConfig.lines`, which validates that every label
    names a channel the loaded config actually configured. Constructing one
    directly bypasses that check.

    Attributes:
        labels: BNC labels, e.g. ``("A", "C")``. Order is not significant;
            it is normalised on construction.
    """

    labels: tuple[str, ...]

    def __post_init__(self) -> None:
        """Normalise label order so equality and logging are stable."""
        object.__setattr__(self, "labels", tuple(sorted(set(self.labels))))

    @override
    def __str__(self) -> str:
        """Render as the concatenated label string, matching ``cclabPulse``."""
        return "".join(self.labels)

    def __bool__(self) -> bool:
        """True when at least one line is named."""
        return bool(self.labels)

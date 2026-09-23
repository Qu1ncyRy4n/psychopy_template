"""Dummy digital IO: the full code path, no hardware (P12).

Selected automatically when every line in the rig config has ``device = none``,
which is what ``cfg/dummy.txt`` provides. Dummy mode is therefore a config file,
never a code edit -- if making something run off-rig required commenting out
lines, the abstraction would have failed.

``dio-ni-win.md`` records the same intent for the MATLAB layer: *"I've created a
dummy mode, where all the reward, digout, and joystick functions work, and don't
require that you comment out pieces of code to allow yourself to do development
somewhere other than the rig itself."* We inherit the idea and add a call log,
so a test can assert what a task *would* have done to the hardware.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from cclab_rig.clock import now
from cclab_rig.errors import RigConfigError
from cclab_rig.rig.base import reward_waveform
from cclab_rig.rig.config import RigConfig
from cclab_rig.types import (
    DEFAULT_GAP_MS,
    DEFAULT_MARGIN_MS,
    DEFAULT_PULSE_MS,
    JoystickPos,
    LineSet,
    Millis,
    Seconds,
    Volts,
)

__all__ = ["Call", "DummyDigitalIO"]


@dataclass(frozen=True, slots=True)
class Call:
    """One recorded hardware call.

    Attributes:
        kind: ``pulse``, ``reward``, ``joystick`` or ``close``.
        t: Measured time the call returned.
        detail: Human-readable arguments, e.g. ``"AC @1.0ms"``.
    """

    kind: str
    t: Seconds
    detail: str


@dataclass(slots=True)
class DummyDigitalIO:
    """Records what would have been done to the rig.

    Timestamps are real: :func:`cclab_rig.clock.now` is called exactly where the
    NI backend calls it, so timing tests exercise the same code path and a dummy
    session produces a plausibly-shaped event log.

    What is *not* simulated: the pulse does not block for ``width_ms`` and the
    reward does not block for the pump. A dummy session therefore runs faster
    than a real one, which is the point -- but it means dummy mode cannot be
    used to estimate session duration.

    Attributes:
        config: The parsed rig config, used to validate lines and thresholds.
        calls: Every call made, in order.
        waveforms: The reward waveform built for each :meth:`reward` call, so a
            test can assert the delivered shape without a DAQ card.
        joystick_reading: What :meth:`joystick` returns. Tests set it directly;
            there is no hardware to read.
    """

    config: RigConfig
    # `list[Call]` rather than bare `list`: the parameterised alias is callable
    # and carries its element type, which pyright needs to avoid inferring
    # `list[Unknown]`. Same below and in codes.py.
    calls: list[Call] = field(default_factory=list[Call])
    waveforms: list[list[float]] = field(default_factory=list[list[float]])
    joystick_reading: JoystickPos = field(default_factory=lambda: JoystickPos(h=0, v=0))
    _closed: bool = False

    def pulse(self, lines: LineSet, width_ms: Millis = DEFAULT_PULSE_MS) -> Seconds:
        """Record a pulse. See :meth:`DigitalIO.pulse`."""
        self._check_open()
        if not lines:
            msg = "pulse() called with an empty line set"
            raise RigConfigError(msg)
        t = now()
        self.calls.append(Call("pulse", t, f"{lines} @{width_ms}ms"))
        return t

    def reward(
        self,
        msec: Millis,
        n: int = 1,
        gap_ms: Millis = DEFAULT_GAP_MS,
        margin_ms: Millis = DEFAULT_MARGIN_MS,
    ) -> Seconds:
        """Record a reward. See :meth:`DigitalIO.reward`.

        Builds the real waveform even though nothing is written, so a dummy run
        rejects exactly what the rig would reject and the delivered shape can be
        asserted off-rig. ``cclabReward`` validates ``msec > 0``, ``n > 0``,
        ``gap > 0``, ``margin > 0``; :func:`reward_waveform` enforces the same.

        Raises:
            ValueError: If any argument is not positive.
        """
        self._check_open()
        self.waveforms.append(reward_waveform(msec, n, gap_ms, margin_ms))
        t = now()
        self.calls.append(
            Call("reward", t, f"{msec}ms x{n} gap={gap_ms}ms margin={margin_ms}ms")
        )
        return t

    def joystick(self) -> JoystickPos:
        """Return :attr:`joystick_reading`, recording the read."""
        self._check_open()
        self.calls.append(Call("joystick", now(), str(self.joystick_reading)))
        return self.joystick_reading

    def joystick_volts(self) -> tuple[Volts, ...]:
        """Return a zero voltage per configured joystick axis."""
        self._check_open()
        return tuple(Volts(0.0) for _ in self.config.of_kind("joystick"))

    def close(self) -> None:
        """Mark closed. Safe to call twice (P14)."""
        if not self._closed:
            self.calls.append(Call("close", now(), ""))
            self._closed = True

    def _check_open(self) -> None:
        if self._closed:
            msg = "digital IO used after close()"
            raise RigConfigError(msg)

    def of_kind(self, kind: str) -> list[Call]:
        """Return recorded calls of one kind, for assertions in tests."""
        return [c for c in self.calls if c.kind == kind]

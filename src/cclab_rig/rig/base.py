"""Hardware interfaces (P10).

A task file never imports ``nidaqmx``. It holds a :class:`DigitalIO` and calls
``pulse`` / ``reward`` / ``joystick``; which object is behind that is decided
once, at session construction, by what the rig config names.

The whole hardware surface of the existing MATLAB task is four calls --
``cclabInitDIO``, ``cclabPulse``, ``cclabReward``, ``cclabCloseDIO``. Init is
the constructor; the rest are below. This is a port, not a redesign.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from cclab_rig.types import (
    DEFAULT_GAP_MS,
    DEFAULT_MARGIN_MS,
    DEFAULT_PULSE_MS,
    REWARD_RATE_HZ,
    EventCode,
    JoystickPos,
    LineSet,
    Millis,
    Seconds,
    Volts,
)

__all__ = ["DigitalIO", "EventCodeEmitter", "reward_waveform"]


@runtime_checkable
class DigitalIO(Protocol):
    """Digital output, reward delivery, and analog input for one rig."""

    def pulse(self, lines: LineSet, width_ms: Millis = DEFAULT_PULSE_MS) -> Seconds:
        """Assert every line in ``lines`` simultaneously, then clear.

        Takes a *set* of lines, not one, because ``cclabPulse.m`` already does:
        it iterates its ``which`` argument character by character and writes one
        atomic sample, and ``dio-ni-win.md`` states it outright -- "Multiple
        lines can be pulsed simultaneously." A single-label signature would be
        a regression against the stack being replaced.

        Blocking, like ``cclabPulse``: only one pulse can be in flight.

        Args:
            lines: Validated line set, from :meth:`RigConfig.lines`.
            width_ms: Pulse width. The MATLAB default is 1 ms.

        Returns:
            The **measured** time the call returned (P3). Callers record it as
            ``t_pulse``; ``t_pulse - t`` is the software-side sync error and is
            logged every trial, not only during validation.

        Raises:
            HardwareError: If the write fails.
        """
        ...

    def reward(
        self,
        msec: Millis,
        n: int = 1,
        gap_ms: Millis = DEFAULT_GAP_MS,
        margin_ms: Millis = DEFAULT_MARGIN_MS,
    ) -> Seconds:
        """Deliver juice.

        Reward is a *gate*, not a pulse. ``cclabReward`` writes a sample array
        to ``ao0`` at 5 kHz: ``margin_ms`` of 0 V, then ``n`` blocks of 5 V
        lasting ``msec`` each separated by ``gap_ms``, then ``margin_ms`` of
        0 V. While the line is high the pump motor runs and juice flows, so
        ``msec`` is valve-open duration, i.e. volume.

        Pump mechanical latency is ~170 ms (measured in ``rewardtiming.md``),
        identical in any language, and **irrelevant to the 5 ms budget** -- that
        budget is stimulus-onset to TTL to neural clock only. Do not let the two
        be conflated.

        Args:
            msec: Valve-open time per block.
            n: Number of blocks.
            gap_ms: Silence between blocks. Defaults to 50 ms, matching
                ``cclabReward``. Zero would pour n blocks continuously.
            margin_ms: Leading and trailing 0 V padding.

        Returns:
            The measured time the call returned.

        Raises:
            HardwareError: If the write fails.
        """
        ...

    def joystick(self) -> JoystickPos:
        """Return the thresholded joystick position.

        Matches ``cclabJoystickPos()``, which returns one of 1, 0, -1 per axis
        by comparing against the calibration voltages in the rig config -- not
        raw volts. Use :meth:`joystick_volts` for calibration work.

        Returns:
            Per-axis displacement. ``v`` is 0 on rigs with a single axis.
        """
        ...

    def joystick_volts(self) -> tuple[Volts, ...]:
        """Return raw joystick voltages, in config order.

        For calibration only. A task should use :meth:`joystick`, so that
        changing a threshold is a config edit rather than a code edit.
        """
        ...

    def close(self) -> None:
        """Release the hardware.

        Must be safe to call twice: the session's ``try/finally`` may run after
        an error that already closed things (P14).
        """
        ...


@runtime_checkable
class EventCodeEmitter(Protocol):
    """How an integer event code physically reaches the neural system.

    Reading ``cclab-matlab-tools`` established that a strobed word already
    exists in the current stack:

    - ``cclabPulse.m`` builds one sample vector across all configured digout
      lines and writes it atomically, so lines assert simultaneously;
    - its MCC branch computes the integer directly:
      ``v = bitor(v, sum(2.^(A-1)))``;
    - ``cclabInitDIO.m:125`` -- *"First channel will be lowest order bit."*
    - ``CCLabDataOrg`` consumes codes ``4`` and ``1``; under this scheme
      ``1`` is line A alone and ``4`` is line C alone, which is consistent.

    What remains open is whether the acquisition system latches those parallel
    lines itself or records per-line edges -- there is no strobe/data-valid line
    anywhere in the MATLAB layer. That question decides which implementation is
    the default, so the rest of the library is written against this Protocol and
    answering it is a one-line change at session construction.
    """

    def emit(self, code: EventCode) -> Seconds | None:
        """Emit ``code``.

        Args:
            code: The integer the neural system should record.

        Returns:
            The measured emission time, or None when this route does not emit
            from the task at all -- the acquisition software produces the code
            itself, and the event log records the code with no ``t_pulse``.

        Raises:
            ValueError: If ``code`` exceeds :attr:`max_code`.
            HardwareError: If the emission fails.
        """
        ...

    @property
    def max_code(self) -> int:
        """Largest representable code. 0 means unbounded."""
        ...


def reward_waveform(
    msec: Millis,
    n: int = 1,
    gap_ms: Millis = DEFAULT_GAP_MS,
    margin_ms: Millis = DEFAULT_MARGIN_MS,
    rate_hz: float = REWARD_RATE_HZ,
) -> list[float]:
    """Build the normalised reward waveform, 0.0 to 1.0.

    A port of the sample-array construction in ``cclabReward.m``, kept as a
    pure function so the delivered shape can be asserted without a DAQ card.
    The backend multiplies by ``REWARD_VOLTS`` and writes it.

    Layout is ``margin`` zeros, then ``n`` blocks of ones separated by ``gap``
    zeros, then ``margin`` zeros.

    One deliberate divergence from the MATLAB: there, ``s(1:nmargin) = 0``
    zeroes ``nmargin`` samples while ``s(end-nmargin:end) = 0`` zeroes
    ``nmargin + 1``, so the trailing pad is one sample longer than the leading
    one. At 5 kHz that is 0.2 ms of extra silence after the valve has already
    closed, so it changes no delivered volume. We write symmetric padding
    rather than reproduce the off-by-one.

    Args:
        msec: Valve-open duration per delivery.
        n: Number of deliveries.
        gap_ms: Silence between deliveries.
        margin_ms: Leading and trailing padding.
        rate_hz: Output sample rate.

    Returns:
        Sample values in 0.0 to 1.0.

    Raises:
        ValueError: If a duration is not positive or ``n`` is below 1. The
            MATLAB validators demand the same (``x > 0`` on every argument),
            so this rejects what the existing stack rejects.
    """
    if msec <= 0:
        msg = f"reward duration must be positive, got {msec}"
        raise ValueError(msg)
    if n < 1:
        msg = f"reward count must be at least 1, got {n}"
        raise ValueError(msg)
    if gap_ms <= 0 or margin_ms <= 0:
        msg = f"gap and margin must be positive, got gap={gap_ms} margin={margin_ms}"
        raise ValueError(msg)

    n_margin = int(margin_ms / 1000.0 * rate_hz)
    n_reward = int(msec / 1000.0 * rate_hz)
    n_gap = int(gap_ms / 1000.0 * rate_hz)

    samples: list[float] = [0.0] * n_margin
    for i in range(n):
        if i:
            samples.extend([0.0] * n_gap)
        samples.extend([1.0] * n_reward)
    samples.extend([0.0] * n_margin)
    return samples

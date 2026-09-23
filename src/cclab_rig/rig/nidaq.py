"""NI PCIe-6351 backend.

``nidaqmx`` wraps the same NI-DAQmx C driver that MATLAB's Data Acquisition
Toolbox drives, so this is a port of ``cclabInitDIO`` / ``cclabPulse`` /
``cclabReward`` / ``cclabJoystickPos``, not a redesign.

**What is verifiable off-rig and what is not.** Everything below imports,
constructs its task objects lazily, and type checks on any machine. None of it
is *exercised* without the card: there is no NI simulator in this project, and
a mock would only assert that we call the API we already decided to call. The
honest position is that this module is checked by the compiler and by review,
and validated on the rig by ``mat_vs_py_bench`` -- which is the whole reason
that repo exists and is a dependency of nothing.

``nidaqmx`` is an optional extra (``uv sync --extra rig``). The import is
deferred into the constructor so that importing :mod:`cclab_rig` on a laptop
does not require the driver.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from time import sleep
from typing import TYPE_CHECKING, Self

from cclab_rig.clock import now
from cclab_rig.errors import HardwareError, StartupError
from cclab_rig.rig._nidaqmx import NidaqmxModule, Task, load_nidaqmx
from cclab_rig.rig.base import reward_waveform
from cclab_rig.rig.config import RigConfig
from cclab_rig.types import (
    DEFAULT_GAP_MS,
    DEFAULT_MARGIN_MS,
    DEFAULT_PULSE_MS,
    REWARD_RATE_HZ,
    REWARD_VOLTS,
    AxisPos,
    JoystickPos,
    LineSet,
    Millis,
    Seconds,
    Volts,
)

if TYPE_CHECKING:  # pragma: no cover - import-time typing only
    from types import TracebackType

__all__ = ["NiDigitalIO"]

#: ``ao0`` is hardcoded in cclabInitDIO.m (~line 70) rather than configured,
#: which is why the reward line in cfg/*.txt carries no channel. Recorded in
#: SPEC.md under "Answered, kept for the record" -- do not invent a config key.
REWARD_CHANNEL = "ao0"


@dataclass(slots=True)
class NiDigitalIO:
    """Digital IO, reward and joystick on an NI card.

    Attributes:
        config: The parsed wiring map. Channel names come from here so a
            rewired breakout box is a config edit, never a code edit.
        device_name: NI device identifier, e.g. ``Dev1``.
    """

    config: RigConfig
    device_name: str = "Dev1"

    # nidaqmx objects are untyped from our perspective; `object` keeps
    # disallow_any_explicit satisfied without pretending we know the shape.
    _digital: Task | None = field(default=None, init=False)
    _analog_in: Task | None = field(default=None, init=False)
    # Held so the reward path can open a task per call without re-importing.
    # The reward buffer length varies with msec/n, and NI wants the sample
    # clock configured for that length, so the task is not long-lived like the
    # other two.
    _module: NidaqmxModule | None = field(default=None, init=False)
    _closed: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        """Open the DAQ tasks.

        Raises:
            StartupError: If ``nidaqmx`` is unavailable or the device is not
                present. Fails here rather than at first pulse (P16).
        """
        if self.config.device != "ni":
            msg = (
                f"{self.config.path}: NiDigitalIO requires device `ni`, got "
                f"`{self.config.device}`."
            )
            raise StartupError(msg)

        module = load_nidaqmx()
        self._module = module
        self._open_tasks(module)

    def _open_tasks(self, nidaqmx: NidaqmxModule) -> None:
        """Create and configure the DAQ tasks.

        Takes the module through :class:`NidaqmxModule`, the typed seam in
        :mod:`cclab_rig.rig._nidaqmx`. That module declares the eight methods
        this library actually calls, so the backend type checks strictly
        without an explicit ``Any`` and without scattered ignores.

        Args:
            nidaqmx: The loaded driver module.

        Raises:
            StartupError: If any channel cannot be added.
        """
        try:  # pragma: no cover - needs a rig
            digital = nidaqmx.Task("cclab_digout")
            for channel in self.config.of_kind("digout"):
                digital.do_channels.add_do_chan(f"{self.device_name}/{channel.channel}")
            self._digital = digital

            joysticks = self.config.of_kind("joystick")
            if joysticks:
                analog = nidaqmx.Task("cclab_joystick")
                for channel in joysticks:
                    analog.ai_channels.add_ai_voltage_chan(
                        f"{self.device_name}/{channel.channel}"
                    )
                self._analog_in = analog
        except Exception as exc:  # pragma: no cover - needs a rig
            msg = f"failed to open NI tasks on {self.device_name}: {exc}"
            raise StartupError(msg) from exc

    def pulse(self, lines: LineSet, width_ms: Millis = DEFAULT_PULSE_MS) -> Seconds:
        """Assert ``lines`` together, hold, then clear. See `DigitalIO.pulse`.

        The sample vector spans every configured digout line and is written
        atomically, exactly as ``cclabPulse`` does -- the lines rise together
        rather than in sequence, which is what makes a multi-bit event code
        meaningful.

        Returns:
            The measured time the call returned (P3).

        Raises:
            HardwareError: If the write fails.
        """
        self._require_open()
        task = self._digital
        if task is None:
            msg = "digital task is not open"
            raise HardwareError(msg)

        labels = [c.label for c in self.config.of_kind("digout")]
        asserted = set(lines.labels)
        high = [label in asserted for label in labels]
        low = [False] * len(labels)

        try:  # pragma: no cover - needs a rig
            task.write(high)
            sleep(width_ms / 1000.0)
            task.write(low)
        except Exception as exc:  # pragma: no cover - needs a rig
            msg = f"digital write failed for lines {lines}: {exc}"
            raise HardwareError(msg) from exc
        return now()

    def reward(
        self,
        msec: Millis,
        n: int = 1,
        gap_ms: Millis = DEFAULT_GAP_MS,
        margin_ms: Millis = DEFAULT_MARGIN_MS,
    ) -> Seconds:
        """Deliver juice on ``ao0``. See :meth:`DigitalIO.reward`.

        Builds the waveform with :func:`reward_waveform`, scales it to
        :data:`REWARD_VOLTS`, and writes it as one buffered analog output at
        :data:`REWARD_RATE_HZ`.

        Returns:
            The measured time the call returned.

        Raises:
            HardwareError: If the write fails.
            ValueError: If a duration is not positive.
        """
        self._require_open()
        samples = [
            v * REWARD_VOLTS
            for v in reward_waveform(msec, n, gap_ms, margin_ms, REWARD_RATE_HZ)
        ]

        module = self._module
        if module is None:  # pragma: no cover - unreachable once constructed
            msg = "NI module not loaded; construction did not complete"
            raise HardwareError(msg)

        try:  # pragma: no cover - needs a rig
            with module.Task("cclab_reward") as task:
                task.ao_channels.add_ao_voltage_chan(
                    f"{self.device_name}/{REWARD_CHANNEL}"
                )
                task.timing.cfg_samp_clk_timing(
                    rate=REWARD_RATE_HZ, samps_per_chan=len(samples)
                )
                task.write(samples, auto_start=True)
                task.wait_until_done()
        except Exception as exc:  # pragma: no cover - needs a rig
            msg = f"reward write failed ({msec}ms x{n}): {exc}"
            raise HardwareError(msg) from exc
        return now()

    def joystick(self) -> JoystickPos:
        """Read and threshold the joystick. See :meth:`DigitalIO.joystick`.

        Returns:
            Per-axis displacement. Axes the rig lacks read 0.

        Raises:
            HardwareError: If the read fails.
            RigConfigError: If a configured axis lacks its calibration pair.
        """
        volts = self.joystick_volts()
        axes = self.config.of_kind("joystick")
        positions: dict[str, AxisPos] = {
            channel.label: channel.threshold(v)
            for channel, v in zip(axes, volts, strict=True)
        }
        return JoystickPos(
            h=positions.get("H", 0),
            v=positions.get("V", 0),
        )

    def joystick_volts(self) -> tuple[Volts, ...]:
        """Read raw joystick voltages. See :meth:`DigitalIO.joystick_volts`.

        Returns:
            One voltage per configured axis, in config order.

        Raises:
            HardwareError: If the read fails.
        """
        self._require_open()
        if self._analog_in is None:
            return ()
        try:  # pragma: no cover - needs a rig
            reading = self._analog_in.read()
        except Exception as exc:  # pragma: no cover - needs a rig
            msg = f"joystick read failed: {exc}"
            raise HardwareError(msg) from exc
        values = reading if isinstance(reading, list) else [reading]
        return tuple(Volts(float(v)) for v in values)

    def close(self) -> None:
        """Close both tasks. Safe to call twice (P14)."""
        if self._closed:
            return
        self._closed = True
        for task in (self._digital, self._analog_in):
            if task is None:
                continue
            # Cleanup runs on the error path too (P14). A failure to close must
            # not mask the exception that brought us here, and there is nothing
            # useful left to do about it.
            with contextlib.suppress(Exception):  # pragma: no cover - needs a rig
                task.close()

    def __enter__(self) -> Self:
        """Enter a context that guarantees :meth:`close`."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close on the way out, however we got here."""
        self.close()

    def _require_open(self) -> None:
        """Raise if the backend has been closed.

        Raises:
            HardwareError: If used after :meth:`close`.
        """
        if self._closed:
            msg = "NI digital IO used after close()"
            raise HardwareError(msg)

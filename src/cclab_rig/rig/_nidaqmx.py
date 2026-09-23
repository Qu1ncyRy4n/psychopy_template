"""The typed seam onto ``nidaqmx``.

``nidaqmx`` ships no type information, so every attribute reached through it is
``Unknown`` to a strict checker. There are three ways to live with that and only
one of them is honest:

1. relax ``disallow_any_explicit`` for the backend -- which silently drops the
   bar on the one module that drives a juice pump;
2. scatter ``# type: ignore`` -- which hides the same problem in more places;
3. declare the surface we actually call, and cast once, here.

This module is (3). The Protocols below are not a description of ``nidaqmx``;
they are a description of **our dependency on it** -- the eight methods and four
attributes this library touches, and nothing else. That makes the dependency
greppable, reviewable, and small enough to check against NI's documentation by
eye. If the driver changes under us the failure is still at runtime, but what we
expected is written down instead of implied.

The cast is deliberately the only one in the package.
"""

from __future__ import annotations

import importlib
from typing import Protocol, Self, cast, runtime_checkable

from cclab_rig.errors import StartupError

__all__ = ["NidaqmxModule", "Task", "load_nidaqmx"]


class ChannelCollection(Protocol):
    """The three channel collections hanging off a task."""

    def add_do_chan(self, lines: str) -> object:
        """Add digital output lines, e.g. ``Dev1/port0/line4``."""
        ...

    def add_ao_voltage_chan(self, physical_channel: str) -> object:
        """Add an analog voltage output, e.g. ``Dev1/ao0``."""
        ...

    def add_ai_voltage_chan(
        self,
        physical_channel: str,
        min_val: float = ...,
        max_val: float = ...,
    ) -> object:
        """Add an analog voltage input, e.g. ``Dev1/ai0``."""
        ...


class Timing(Protocol):
    """Sample-clock configuration for a buffered task."""

    def cfg_samp_clk_timing(
        self,
        rate: float,
        samps_per_chan: int = ...,
    ) -> object:
        """Configure the sample clock."""
        ...


@runtime_checkable
class Task(Protocol):
    """A DAQmx task.

    Only the members this library uses are declared. ``do_channels``,
    ``ao_channels`` and ``ai_channels`` are separate attributes on the real
    object; they share a Protocol here because we only ever call the one
    ``add_*`` method appropriate to each.
    """

    @property
    def do_channels(self) -> ChannelCollection:
        """Digital output channels."""
        ...

    @property
    def ao_channels(self) -> ChannelCollection:
        """Analog output channels."""
        ...

    @property
    def ai_channels(self) -> ChannelCollection:
        """Analog input channels."""
        ...

    @property
    def timing(self) -> Timing:
        """Sample-clock configuration."""
        ...

    def write(self, data: object, *, auto_start: bool = ...) -> object:
        """Write samples to the task.

        ``auto_start`` is keyword-only here although NI accepts it
        positionally: a bare ``True`` at a call site that drives a juice pump
        says nothing about what it enables.
        """
        ...

    def read(self) -> float | list[float]:
        """Read one sample per channel.

        A single-channel task returns a bare float; a multi-channel task
        returns a list. That asymmetry is NI's, not ours, and the backend
        normalises it.
        """
        ...

    def start(self) -> None:
        """Start a task that was written with ``auto_start=False``."""
        ...

    def stop(self) -> None:
        """Stop a running task."""
        ...

    def wait_until_done(self, timeout: float = ...) -> None:
        """Block until a buffered write has finished."""
        ...

    def close(self) -> None:
        """Release the task."""
        ...

    def __enter__(self) -> Self:
        """Tasks are context managers; the reward path uses that."""
        ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: object,
    ) -> bool | None:
        """Close the task on exit."""
        ...


class Device(Protocol):
    """One DAQ device as reported by the driver."""

    @property
    def name(self) -> str:
        """Device identifier, e.g. ``Dev1``."""
        ...


class NidaqmxModule(Protocol):
    """The ``nidaqmx`` module surface this library uses."""

    def Task(self, new_task_name: str = ...) -> Task:  # noqa: N802 - NI's name
        """Create a task."""
        ...


class _System(Protocol):
    """``nidaqmx.system.System``, reached only during device discovery."""

    @classmethod
    def local(cls) -> Self:
        """Return the local DAQ system."""
        ...

    @property
    def devices(self) -> list[Device]:
        """Every device the driver reports."""
        ...


class _SystemModule(Protocol):
    """The ``nidaqmx.system`` submodule."""

    @property
    def System(self) -> type[_System]:  # noqa: N802 - NI's name
        """The system class."""
        ...


def load_nidaqmx() -> NidaqmxModule:
    """Import ``nidaqmx`` and present it through :class:`NidaqmxModule`.

    Imported by name rather than with a plain ``import`` statement so that a
    checker on a machine without the rig extra does not report an unresolved
    import -- the dependency is genuinely optional, and a laptop is a supported
    place to run everything except this backend.

    Returns:
        The module, typed.

    Raises:
        StartupError: If the package or its driver is unavailable. Raised at
            construction rather than at first pulse (P16).
    """
    try:
        module = importlib.import_module("nidaqmx")
    except ImportError as exc:  # pragma: no cover - needs a machine without it
        msg = (
            "nidaqmx is not installed. On the rig: `uv sync --extra rig`, plus "
            "the NI-DAQmx driver, which is a separate vendor install. Off-rig, "
            "use a config whose device is `none` (cfg/dummy.txt) -- every code "
            "path except this backend runs there."
        )
        raise StartupError(msg) from exc
    # The one cast in the package. See the module docstring for why it is here
    # and why it is not repeated.
    return cast("NidaqmxModule", module)


def device_names() -> list[str]:
    """Return the DAQ device identifiers the driver reports.

    Reaches ``nidaqmx.system.System.local().devices``, which is outside the
    declared Protocol because it is touched exactly once and only during
    discovery. Kept in this module so the untyped access stays contained.

    Takes no module argument: it imports ``nidaqmx.system`` itself, and a
    parameter that was only decorative would misstate the dependency.

    Returns:
        Device names such as ``["Dev1"]``, possibly empty.

    Raises:
        StartupError: If the driver cannot be queried.
    """
    try:
        system = cast("_SystemModule", importlib.import_module("nidaqmx.system"))
        return [d.name for d in system.System.local().devices]
    except Exception as exc:  # pragma: no cover - driver-specific
        msg = f"could not enumerate NI devices: {exc}"
        raise StartupError(msg) from exc

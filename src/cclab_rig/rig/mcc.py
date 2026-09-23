"""Measurement Computing backend. **Declared stub** (P11).

``cfg/mcc.txt`` exists and ``cclab-matlab-tools`` has a working MCC path, so
this is real hardware the lab has used -- it is simply not hardware we can
test against, and shipping an untested DAQ backend is worse than shipping
none.

What the MATLAB does, recorded so this stub is documentation rather than a
refusal:

- digout writes a *bitmask* to a whole port at once,
  ``v = bitor(v, sum(2.^(A-1)))`` then ``DaqDOut(daq, port, v)``. The port is
  configured globally (``g_dio.digout.port = 0``), which is why MCC digout
  lines in ``cfg/mcc.txt`` carry no channel of their own.
- reward is degraded on purpose. The buffered ``DaqAOutScan`` path is
  commented out in ``cclabReward.m`` with the note *"Doesn't seem to work
  right on windows or linux. No time to decipher/fix"*, replaced by
  ``DaqAOut(daq, 0, 1); WaitSecs(msec/1000); DaqAOut(daq, 0, 0)``. That
  compromise **respects only the reward duration and ignores n and gap
  entirely**, so an MCC rig cannot deliver repeated rewards. Anyone reviving
  this backend needs to know that before matching the NI behaviour.
- joystick reads one channel at a time with ``DaqAIn`` and thresholds with the
  same ``getJoyPos`` helper the NI path uses.

If an MCC rig comes back into service, this is where it goes, and
``reward_waveform`` plus ``Channel.threshold`` are already shared.
"""

from __future__ import annotations

from dataclasses import dataclass

from cclab_rig.errors import UnsupportedBackendError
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

__all__ = ["MccDigitalIO"]


@dataclass(slots=True)
class MccDigitalIO:
    """Refuses at construction, with the reason (P11, P16).

    Attributes:
        config: The parsed wiring map, accepted so the signature matches the
            other backends and a future implementation needs no call-site
            change.
        device_index: MCC device index, ``g_dio.digout.daq`` in the MATLAB.
    """

    config: RigConfig
    device_index: int = 0

    def __post_init__(self) -> None:
        """Refuse immediately rather than at first use.

        Raises:
            UnsupportedBackendError: Always.
        """
        msg = (
            "MccDigitalIO is a declared stub -- see this module's docstring "
            "and spec/API.md. The lab's MCC path exists in "
            "cclab-matlab-tools but cannot be tested here, and its reward "
            "implementation silently ignores n and gap. Use an `ni` or "
            "`none` config."
        )
        raise UnsupportedBackendError(msg)

    def pulse(self, lines: LineSet, width_ms: Millis = DEFAULT_PULSE_MS) -> Seconds:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def reward(
        self,
        msec: Millis,
        n: int = 1,
        gap_ms: Millis = DEFAULT_GAP_MS,
        margin_ms: Millis = DEFAULT_MARGIN_MS,
    ) -> Seconds:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def joystick(self) -> JoystickPos:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def joystick_volts(self) -> tuple[Volts, ...]:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def close(self) -> None:
        """Nothing to close; construction never succeeds."""

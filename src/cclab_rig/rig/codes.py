"""Event-code emission routes -- the three candidate answers to Q4.

``CCLabDataOrg`` consumes ``sync_event_codes.npy`` with integer codes, but the
MATLAB layer pulses named lines. Reading the code established that a strobed
word already exists (see :class:`LineWordCodes`), and left exactly one question
open: whether the acquisition system latches the parallel lines itself, or
records per-line edges.

Rather than guess, each candidate answer is an implementation of
:class:`EventCodeEmitter`. The rest of the library is written against the
Protocol, so answering Q4 swaps one line at session construction and touches no
task file.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from cclab_rig.clock import now
from cclab_rig.errors import UnsupportedBackendError
from cclab_rig.rig.base import DigitalIO
from cclab_rig.rig.config import RigConfig
from cclab_rig.types import DEFAULT_PULSE_MS, EventCode, Millis, Seconds

__all__ = ["ExternalCodes", "LineWordCodes", "SerialCodes"]


@dataclass(slots=True)
class LineWordCodes:
    """Emit a code as a bit pattern across digout lines, asserted together.

    This is what the MATLAB stack already does. ``cclabPulse('AC')`` raises A
    and C in one atomic write, and the MCC branch computes the integer
    explicitly as ``bitor(v, sum(2.^(A-1)))``. Bit order comes from
    ``cclabInitDIO.m:125`` -- *"First channel will be lowest order bit."*

    **The hazard:** bit position follows a line's order of appearance in the
    config file, not its pin number. Reordering ``cfg/rig-right.txt`` silently
    renumbers every event code in the session. The table is therefore resolved
    once, recorded in ``session.json``, and printed by ``cclab config show`` so
    it can be checked against the acquisition side before a recording.

    Attributes:
        io: The backend to pulse through.
        config: Source of the bit table.
        width_ms: Pulse width for the whole word.
    """

    io: DigitalIO
    config: RigConfig
    width_ms: Millis = DEFAULT_PULSE_MS
    _table: dict[str, int] = field(init=False, default_factory=dict[str, int])

    def __post_init__(self) -> None:
        """Resolve and cache the bit table once."""
        self._table = self.config.code_table()

    @property
    def table(self) -> dict[str, int]:
        """Label to bit value, e.g. ``{"A": 1, "B": 2, "C": 4, "D": 8}``."""
        return dict(self._table)

    @property
    def max_code(self) -> int:
        """Largest representable code, ``2**n_lines - 1``."""
        return (1 << len(self._table)) - 1

    def emit(self, code: EventCode) -> Seconds:
        """Assert the lines whose bits are set in ``code``.

        Args:
            code: The code to emit. Must be in ``1..max_code``; zero would
                assert nothing and is rejected rather than silently no-oping.

        Returns:
            The measured time the underlying pulse returned.

        Raises:
            ValueError: If ``code`` is outside the representable range.
        """
        if not 1 <= code <= self.max_code:
            msg = (
                f"event code {code} outside 1..{self.max_code} for "
                f"{len(self._table)} digout line(s) in {self.config.path}"
            )
            raise ValueError(msg)

        labels = "".join(label for label, bit in self._table.items() if code & bit)
        return self.io.pulse(self.config.lines(labels), self.width_ms)


@dataclass(slots=True)
class ExternalCodes:
    """The acquisition software produces codes; the task does not emit them.

    ``emit()`` records the code and returns None, so the event log still carries
    ``event_code`` for downstream joins but carries no ``t_pulse`` -- because no
    pulse happened and inventing a timestamp would violate P3.

    Attributes:
        emitted: Codes passed to :meth:`emit`, in order, with the time the call
            was made. Kept so a session can still be verified end to end even
            though nothing reaches the wire.
    """

    emitted: list[tuple[EventCode, Seconds]] = field(
        default_factory=list[tuple[EventCode, Seconds]]
    )

    @property
    def max_code(self) -> int:
        """Unbounded: the limit belongs to the acquisition system."""
        return 0

    def emit(self, code: EventCode) -> None:
        """Record ``code`` without touching hardware.

        Returns:
            None, always -- see the class docstring.
        """
        self.emitted.append((code, now()))


@dataclass(slots=True)
class SerialCodes:
    """Codes over a dedicated serial route. **Declared stub** (P11).

    Nothing in ``cclab-matlab-tools`` suggests this route exists, but it is one
    of the three plausible answers to Q4 and naming it is cheaper than
    rediscovering the possibility later. If it turns out to be the real answer,
    this is where it goes.
    """

    port: str
    baud: int = 115200

    def __post_init__(self) -> None:
        """Refuse at construction, not at first use (P16).

        Raises:
            UnsupportedBackendError: Always.
        """
        msg = (
            "SerialCodes is a declared stub -- see spec/API.md "
            "'Event codes - the Q4 seam'. No serial route is known to exist; "
            "use LineWordCodes or ExternalCodes."
        )
        raise UnsupportedBackendError(msg)

    @property
    def max_code(self) -> int:
        """Unreachable: construction always raises."""
        return 0

    def emit(self, code: EventCode) -> Seconds | None:
        """Unreachable: construction always raises."""
        raise NotImplementedError

"""The discrete-event stream and its single choke point (P8).

Every discrete occurrence in a session -- a state transition, a reward, a key
press, an experimenter note -- enters through one function and lands in one
table. Nothing else in the codebase is permitted to append to it.

That constraint is what makes the timestamping improvable: change how ``t`` is
derived here and every experiment in the lab improves at once, rather than
fourteen task files drifting apart. ``tests/test_principles.py`` asserts no
other module imports the writer.

Columns are fixed by ``spec/DATA_CONTRACT.md``. ``pulse``, ``event_code`` and
``t_pulse`` answer three different questions and none substitutes for another:

- ``pulse`` is *which wire* -- the BNC label, e.g. ``"A"`` or ``"AC"``.
- ``event_code`` is *what the neural system will record* -- the integer that
  downstream alignment joins on.
- ``t_pulse`` is *when it actually happened*, measured after the call returned.

``t_pulse - t`` is the software-side sync error. It is written every trial of
every session rather than only during validation, so drift shows up in the data
instead of as a surprise six months later.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, Self, TextIO

from cclab_rig.types import EventCode, LineSet, Seconds, TrialIndex

if TYPE_CHECKING:  # pragma: no cover - typing only
    from types import TracebackType

__all__ = ["COLUMNS", "CsvEventSink", "Event", "EventSink", "MemoryEventSink"]

#: Column order for ``events.csv``. Fixed by the data contract; downstream
#: readers index by name, but a stable order keeps diffs and eyeballing sane.
COLUMNS: tuple[str, ...] = (
    "trial",
    "kind",
    "from_state",
    "to_state",
    "what",
    "t",
    "pulse",
    "event_code",
    "t_pulse",
)

EventKind = Literal["transition", "mark"]


@dataclass(frozen=True, slots=True)
class Event:
    """One discrete occurrence.

    Attributes:
        trial: Trial index this belongs to.
        kind: ``transition`` for a state change, ``mark`` for anything else.
        from_state: State departed. Empty for a mark.
        to_state: State entered. Empty for a mark.
        what: Label for a mark, e.g. ``"reward"``. Empty for a transition.
        t: Measured time. Flip-derived where the event is visual (P2).
        pulse: Lines asserted, or None.
        event_code: Integer sent to the neural system, or None.
        t_pulse: When the emitting call returned, or None. None is meaningful:
            with ``ExternalCodes`` no pulse happens, and inventing a timestamp
            would violate P3.
        fields: Extra per-event detail from ``Trial.mark``. Serialised as a
            compact ``k=v`` string rather than widening the schema, because a
            paradigm-specific column would make every other task's table
            sparser.
    """

    trial: TrialIndex
    kind: EventKind
    t: Seconds
    from_state: str = ""
    to_state: str = ""
    what: str = ""
    pulse: LineSet | None = None
    event_code: EventCode | None = None
    t_pulse: Seconds | None = None
    fields: dict[str, object] = field(default_factory=dict[str, object])

    @property
    def sync_error(self) -> Seconds | None:
        """``t_pulse - t``, or None when nothing was emitted.

        The number the timing benchmarks exist to bound. Positive means the
        TTL landed after the event it marks.
        """
        if self.t_pulse is None:
            return None
        return Seconds(self.t_pulse - self.t)

    def as_row(self) -> dict[str, str]:
        """Render as strings for CSV.

        Absent values are written as the empty string rather than ``nan``:
        ``nan`` asserts a number that could not be computed, whereas these are
        genuinely inapplicable. The distinction matters downstream and is the
        same argument the data contract makes about ``t_go``.
        """
        extra = " ".join(f"{k}={v}" for k, v in sorted(self.fields.items()))
        return {
            "trial": str(self.trial),
            "kind": self.kind,
            "from_state": self.from_state,
            "to_state": self.to_state,
            "what": self.what if not extra else f"{self.what} {extra}".strip(),
            "t": f"{self.t:.9f}",
            "pulse": str(self.pulse) if self.pulse else "",
            "event_code": "" if self.event_code is None else str(self.event_code),
            "t_pulse": "" if self.t_pulse is None else f"{self.t_pulse:.9f}",
        }


class EventSink(Protocol):
    """Where events go. One ``write``, one ``flush``, nothing else."""

    def write(self, event: Event) -> None:
        """Record ``event``.

        Must not touch the disk: P1 forbids IO inside the trial loop. Buffer
        and let :meth:`flush` do it between trials.
        """
        ...

    def flush(self) -> None:
        """Persist everything buffered so far.

        Called between trials, when no timing matters. After it returns, at
        most the in-progress trial can be lost (P14).
        """
        ...


@dataclass(slots=True)
class MemoryEventSink:
    """Keeps events in a list. For tests and dummy sessions.

    Attributes:
        events: Everything written, in order.
        flushes: How many times :meth:`flush` was called, so a test can assert
            the per-trial flush discipline rather than trusting it.
    """

    events: list[Event] = field(default_factory=list[Event])
    flushes: int = 0

    def write(self, event: Event) -> None:
        """Append ``event``."""
        self.events.append(event)

    def flush(self) -> None:
        """Count the flush. Nothing to persist."""
        self.flushes += 1

    def of_trial(self, trial: TrialIndex) -> list[Event]:
        """Return the events of one trial, for assertions."""
        return [e for e in self.events if e.trial == trial]


@dataclass(slots=True)
class CsvEventSink:
    """Appends events to ``events.csv``.

    Opens once and appends (P15): a file rewritten in place loses everything on
    a crash mid-write, not just the tail. Buffers in memory and writes on
    :meth:`flush`, so nothing touches the disk inside the trial loop (P1).

    Attributes:
        path: Destination file. Its parent must exist; a session creates it.
    """

    path: Path
    _buffer: list[Event] = field(default_factory=list[Event], init=False)
    _handle: TextIO | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        """Open the file and write the header if it is new.

        Done at construction rather than on first write so an unwritable path
        fails before the animal is in the chair (P16).

        Raises:
            OSError: If the file cannot be opened.
        """
        is_new = not self.path.exists() or self.path.stat().st_size == 0
        handle = self.path.open("a", newline="", encoding="utf-8")
        self._handle = handle
        if is_new:
            csv.DictWriter(handle, fieldnames=COLUMNS).writeheader()
            handle.flush()

    def write(self, event: Event) -> None:
        """Buffer ``event``. No disk IO (P1)."""
        self._buffer.append(event)

    def flush(self) -> None:
        """Write buffered events and push them to the OS."""
        handle = self._handle
        if handle is None or not self._buffer:
            return
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        for event in self._buffer:
            writer.writerow(event.as_row())
        handle.flush()
        self._buffer.clear()

    def close(self) -> None:
        """Flush and close. Safe to call twice (P14)."""
        handle = self._handle
        if handle is None:
            return
        self.flush()
        handle.close()
        self._handle = None

    def __enter__(self) -> Self:
        """Return self."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Flush and close on any exit path (P14)."""
        self.close()

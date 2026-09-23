"""The trial state machine, and the event-log choke point (P8).

A port of ``statemgr.m``, which already does the important part: record when
each state started, and let the caller supply that time. That second detail is
exactly the ``t=win.flip()`` hook, so this is a faithful port rather than a
redesign.

The addition is that :meth:`Trial.to` is *also* where events enter the log. The
task file says what changed; this handles timestamping, logging and the TTL:

    if trial.state is FreeView.HOLD_FIX and held_long_enough:
        trial.to(FreeView.MOVIE, t=win.flip(), pulse=cfg.lines("A"))

Because there is one call site, every experiment in the lab logs identically,
one analysis script reads all of them, and improving the timestamp improves it
everywhere.

**States are an enum, never a string.** That is the single largest correctness
win over the code being replaced: ``statemgr.m`` and ``RoSE``'s
``trial_runner.py`` both dispatch on bare strings, where a typo or a forgotten
branch is a silent no-op at 3am on a rig. With an enum and ``assert_never``,
adding a state breaks the build until every handler covers it::

    match trial.state:
        case FreeView.TRIAL_START: ...
        case FreeView.MOVIE: ...
        case _ as unreachable:
            assert_never(unreachable)

Add ``FreeView.REWARD`` without a branch and both checkers report the specific
unhandled member by name.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from cclab_rig.errors import CclabRigError
from cclab_rig.events import Event
from cclab_rig.types import EventCode, LineSet, Seconds, TrialIndex

if TYPE_CHECKING:  # pragma: no cover - typing only
    from cclab_rig.events import EventSink
    from cclab_rig.rig.base import EventCodeEmitter

__all__ = ["Trial", "TrialStateError"]


class TrialStateError(CclabRigError):
    """A transition that does not make sense."""


class Trial[S: StrEnum]:
    """One trial's state, generic over that paradigm's state enum.

    Generic so the checker knows which states exist. ``Trial[FreeView]`` cannot
    be moved to an ``MgsState`` member, and a ``match`` over ``trial.state`` is
    checked for exhaustiveness.

    Args:
        index: Zero-based trial index.
        initial: Starting state.
        events: Where events go. The only sink this object writes to.
        t: Time the trial started, measured by the caller.
        codes: Optional event-code route. When given, a transition carrying a
            ``code`` emits it and records the measured emission time.

    Attributes:
        index: The trial index.
    """

    __slots__ = ("_codes", "_events", "_started_at", "_state", "index")

    def __init__(
        self,
        index: TrialIndex,
        initial: S,
        events: EventSink,
        t: Seconds,
        codes: EventCodeEmitter | None = None,
    ) -> None:
        """Start a trial in ``initial``, recording ``t`` as its entry time.

        Args:
            index: Zero-based trial index within the session.
            initial: Starting state. No event is written for entering it --
                the transition into a trial is the trial, not a state change
                within it.
            events: The one sink every event goes through (P8).
            t: Measured entry time (P2/P3).
            codes: Route for integer event codes, or None when the task emits
                line pulses only.
        """
        self.index = index
        self._state: S = initial
        self._started_at: Seconds = t
        self._events = events
        self._codes = codes

    @property
    def state(self) -> S:
        """The current state."""
        return self._state

    @property
    def started_at(self) -> Seconds:
        """When the current state was entered."""
        return self._started_at

    def elapsed(self, t: Seconds) -> Seconds:
        """Return time spent in the current state as of ``t``.

        Takes ``t`` rather than reading the clock so a frame loop measures
        once per frame and uses the same value for every comparison -- two
        calls to ``now()`` in one frame give two different answers and make
        state durations irreproducible.

        Args:
            t: A time from :func:`cclab_rig.clock.now` or a flip.

        Returns:
            ``t - started_at``.
        """
        return Seconds(t - self._started_at)

    def to(
        self,
        new: S,
        *,
        t: Seconds,
        pulse: LineSet | None = None,
        code: EventCode | None = None,
        t_pulse: Seconds | None = None,
    ) -> None:
        """Enter ``new``, logging the transition. The choke point (P8).

        ``t`` must be *measured*: the value ``win.flip()`` returned for a
        visual change, or :func:`cclab_rig.clock.now` otherwise. Never a time
        the caller intended (P2, P3).

        Args:
            new: State to enter.
            t: Measured time of the change.
            pulse: Lines the caller asserted. This method does **not** fire
                them -- it records what happened. Pass ``t_pulse`` with it, or
                the log will claim a TTL with no time, which reads downstream
                as a pulse that never reached the neural record.
            code: Event code to emit through the configured route.
            t_pulse: Measured return time of a pulse the caller fired. Ignored
                when ``code`` is given, since the route reports its own.

        Raises:
            TrialStateError: If ``new`` is the current state. A self
                transition would reset ``started_at`` and silently corrupt
                every duration measured from it, so it is rejected rather than
                quietly allowed -- use :meth:`mark` for something that happens
                *within* a state.
        """
        if new == self._state:
            msg = (
                f"trial {self.index}: already in state {self._state!r}. "
                f"A self-transition would reset started_at and corrupt every "
                f"duration measured from it; use mark() for an event within a "
                f"state."
            )
            raise TrialStateError(msg)

        if code is not None and self._codes is not None:
            t_pulse = self._codes.emit(code)

        self._events.write(
            Event(
                trial=self.index,
                kind="transition",
                from_state=str(self._state),
                to_state=str(new),
                t=t,
                pulse=pulse,
                event_code=code,
                t_pulse=t_pulse,
            )
        )
        self._state = new
        self._started_at = t

    def mark(
        self,
        what: str,
        *,
        t: Seconds,
        pulse: LineSet | None = None,
        code: EventCode | None = None,
        **fields: object,
    ) -> None:
        """Log something discrete that is not a state change.

        A reward delivered mid-state, a manual key press, an experimenter
        note. Same choke point, same table, no state change -- which is why
        the state machine does not have to grow a state for every event worth
        recording.

        Args:
            what: Short label, e.g. ``"reward"``.
            t: Measured time.
            pulse: Lines asserted, if any.
            code: Event code to emit through the configured route.
            **fields: Extra detail, e.g. ``volume=200``.
        """
        t_pulse: Seconds | None = None
        if code is not None and self._codes is not None:
            t_pulse = self._codes.emit(code)

        self._events.write(
            Event(
                trial=self.index,
                kind="mark",
                what=what,
                t=t,
                pulse=pulse,
                event_code=code,
                t_pulse=t_pulse,
                fields=dict(fields),
            )
        )

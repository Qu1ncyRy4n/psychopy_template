"""Mouse-driven dummy tracker (P12).

The position source is *injected* rather than read from PsychoPy directly, so
this module imports nothing outside the standard library and is testable by
feeding it a scripted sequence. ``open_session`` supplies a real mouse reader
when a window exists; a test supplies a list.

This is the difference between a dummy you can develop against and a dummy you
can only run. ``cclabUIJoystick`` in the MATLAB layer takes the same approach
for the joystick.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from cclab_rig.clock import now
from cclab_rig.eye.base import Gaze
from cclab_rig.types import Degrees, Seconds

__all__ = ["MouseTracker", "PositionSource", "fixed_position", "scripted_positions"]

#: Returns the current pointer position in degrees, or None if unavailable.
PositionSource = Callable[[], tuple[Degrees, Degrees] | None]


def fixed_position(x: float = 0.0, y: float = 0.0) -> PositionSource:
    """Build a source that always reports the same point.

    Args:
        x: Horizontal position in degrees.
        y: Vertical position in degrees.

    Returns:
        A position source. Useful for a headless run that should always be
        "fixating", e.g. ``DebugConfig.mock_eyetracker``.
    """

    def source() -> tuple[Degrees, Degrees] | None:
        return (Degrees(x), Degrees(y))

    return source


def scripted_positions(
    points: list[tuple[float, float] | None],
) -> PositionSource:
    """Build a source that replays ``points``, then repeats the last one.

    Args:
        points: Positions in degrees. A ``None`` entry simulates a dropped
            sample or a blink, which is the case callers most often forget.

    Returns:
        A position source that advances one step per call.
    """
    remaining = list(points)
    last: tuple[Degrees, Degrees] | None = None

    def source() -> tuple[Degrees, Degrees] | None:
        nonlocal last
        if remaining:
            point = remaining.pop(0)
            last = None if point is None else (Degrees(point[0]), Degrees(point[1]))
        return last

    return source


@dataclass(slots=True)
class MouseTracker:
    """Reports the pointer as gaze, and records its messages.

    What this does *not* simulate: saccade dynamics, blinks other than the
    ``None`` entries a script supplies, drift, or calibration error. It is for
    exercising task logic off-rig, never for anything resembling a timing or
    behavioural result.

    Attributes:
        source: Where positions come from.
        messages: Messages passed to :meth:`message`, in order. A real tracker
            writes these into its own file; here they are kept so a test can
            assert the task emitted the alignment markers the data contract
            requires.
        pupil: Reported pupil size. None by default, because a mouse has none
            and returning a plausible number would invite it into an analysis.
    """

    source: PositionSource
    messages: list[tuple[str, Seconds]] = field(
        default_factory=list[tuple[str, Seconds]]
    )
    pupil: float | None = None
    _recording: bool = field(default=False, init=False)
    _closed: bool = field(default=False, init=False)

    def start(self) -> None:
        """Begin 'recording'."""
        self._recording = True

    def stop(self) -> None:
        """Stop 'recording'. Safe when not recording."""
        self._recording = False

    def gaze(self) -> Gaze | None:
        """Return the pointer as a gaze sample, or None.

        Returns:
            None when not recording, or when the source reports no position --
            so a task that forgets :meth:`start` sees the same no-sample path
            it would see on a real tracker that was never started.
        """
        if not self._recording or self._closed:
            return None
        point = self.source()
        if point is None:
            return None
        x, y = point
        return Gaze(x=x, y=y, pupil=self.pupil, t=now())

    def message(self, msg: str) -> None:
        """Record a message with the time it was sent."""
        self.messages.append((msg, now()))

    def calibrate(self) -> None:
        """No-op: there is nothing to calibrate."""

    def close(self) -> None:
        """Stop and mark closed. Safe to call twice (P14)."""
        self._recording = False
        self._closed = True

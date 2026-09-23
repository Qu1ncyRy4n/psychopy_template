"""Eye-tracker interface.

One Protocol, three backends: EyeLink on the NHP rigs, a mouse-driven dummy for
laptop development, and EYNA as a declared stub. Selection is an argument to
``open_session`` -- ``tracker="eyelink"`` by default -- so swapping hardware is
never a code edit in a task file (P10, P12).

``gaze()`` returns ``Gaze | None`` rather than a sentinel on purpose. With
``strict_optional`` the checker forces every caller to handle the no-sample
case, and that is exactly the case which otherwise produces a confidently wrong
answer: a stale or absent sample silently treated as a real fixation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from cclab_rig.types import Degrees, Seconds

__all__ = ["EyeTracker", "Gaze"]


@dataclass(frozen=True, slots=True)
class Gaze:
    """One gaze sample, in degrees of visual angle from screen centre.

    Degrees rather than pixels because the science is in degrees and the
    conversion depends on screen geometry that the tracker does not know.
    Backends convert on the way out, so a task never sees a pixel.

    Attributes:
        x: Horizontal position; positive is right.
        y: Vertical position; positive is up.
        pupil: Pupil size in tracker units, or None if unavailable. Units are
            not comparable across trackers or across calibrations.
        t: Measured time of the sample (P2/P3).
    """

    x: Degrees
    y: Degrees
    pupil: float | None
    t: Seconds

    def within(self, cx: Degrees, cy: Degrees, radius: Degrees) -> bool:
        """Whether this sample lies inside a circular window.

        Args:
            cx: Window centre, horizontal.
            cy: Window centre, vertical.
            radius: Window radius.

        Returns:
            True if the sample is inside or exactly on the boundary.
        """
        dx = self.x - cx
        dy = self.y - cy
        return dx * dx + dy * dy <= radius * radius


@runtime_checkable
class EyeTracker(Protocol):
    """What a task needs from an eye tracker, and nothing more."""

    def start(self) -> None:
        """Begin recording.

        Raises:
            HardwareError: If recording cannot start.
        """
        ...

    def stop(self) -> None:
        """Stop recording. Safe to call when not recording."""
        ...

    def gaze(self) -> Gaze | None:
        """Return the newest sample.

        Returns:
            The sample, or None when no fresh one is available. None is
            ordinary -- it happens during a blink, a dropped sample, or
            between polls -- and callers must handle it rather than treat it
            as an error.
        """
        ...

    def message(self, msg: str) -> None:
        """Write a message into the tracker's own data file.

        This is how the tracker's clock is aligned with ours in analysis, so
        the message text is part of the data contract, not a log line.
        """
        ...

    def calibrate(self) -> None:
        """Run the tracker's calibration routine.

        Blocks, and typically takes over the display. Call before the first
        trial, never inside one.

        Raises:
            HardwareError: If calibration fails or is aborted.
        """
        ...

    def close(self) -> None:
        """Release the tracker and close its data file.

        Must be safe to call twice: the session's ``try/finally`` may run after
        an error path already did (P14).
        """
        ...

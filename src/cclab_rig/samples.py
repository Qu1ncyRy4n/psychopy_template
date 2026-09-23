"""The continuous stream, and its one choke point (P6, P8).

Samples are dense and regular -- gaze at up to 1000 Hz, joystick, any analog --
where events are sparse and discrete. They have different shapes, different
rates and different readers, so they get different files. Putting them in one
is what makes analysis code miserable.

Everything buffers in RAM and flushes between trials (P1): nothing writes to
disk inside the trial loop, because disk IO has unbounded latency and belongs
nowhere near a frame deadline.

Format is Parquet, with an NPZ fallback. Parquet is columnar, typed, compressed
and readable from Python, R and MATLAB; NPZ exists because ``pyarrow`` is a
heavy dependency for a Windows rig and ``numpy`` is already there. Both go
through :class:`SampleSink`, so the choice is one line at construction.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, Self, TextIO, runtime_checkable

from cclab_rig.errors import StartupError
from cclab_rig.types import Degrees, Seconds, TrialIndex, Volts

if TYPE_CHECKING:  # pragma: no cover - typing only
    from pathlib import Path
    from types import TracebackType

__all__ = ["COLUMNS", "CsvSampleSink", "MemorySampleSink", "Sample", "SampleSink"]

#: Column order for every sample writer. Fixed so a file written by one backend
#: is readable by code expecting another.
#:
#: Annotated ``tuple[str, ...]`` rather than left to inference: without it the
#: element type is a union of string literals, and ``csv.DictWriter`` is
#: invariant in its key type, so ``DictWriter[Literal[...]]`` will not assign to
#: ``DictWriter[str]``.
COLUMNS: tuple[str, ...] = (
    "trial",
    "t",
    "gaze_x",
    "gaze_y",
    "pupil",
    "joystick_h",
    "joystick_v",
)


@dataclass(frozen=True, slots=True)
class Sample:
    """One polled sample of every continuous channel.

    Every field is optional except ``trial`` and ``t``, because which channels
    exist is a property of the rig, not of the paradigm. A rig with no joystick
    writes nulls rather than zeros: zero is a real joystick position and would
    be indistinguishable from "not measured".

    Attributes:
        trial: Trial this sample belongs to.
        t: Measured sample time (P2/P3).
        gaze_x: Horizontal gaze, degrees from centre.
        gaze_y: Vertical gaze, degrees from centre.
        pupil: Pupil size in tracker units, not comparable across sessions.
        joystick_h: Horizontal joystick voltage.
        joystick_v: Vertical joystick voltage.
    """

    trial: TrialIndex
    t: Seconds
    gaze_x: Degrees | None = None
    gaze_y: Degrees | None = None
    pupil: float | None = None
    joystick_h: Volts | None = None
    joystick_v: Volts | None = None

    def as_row(self) -> dict[str, str]:
        """Render for a text writer, with None as the empty string.

        Returns:
            One mapping per :data:`COLUMNS` key.
        """
        return {
            "trial": str(self.trial),
            "t": f"{self.t:.6f}",
            "gaze_x": "" if self.gaze_x is None else f"{self.gaze_x:.4f}",
            "gaze_y": "" if self.gaze_y is None else f"{self.gaze_y:.4f}",
            "pupil": "" if self.pupil is None else f"{self.pupil:.1f}",
            "joystick_h": ("" if self.joystick_h is None else f"{self.joystick_h:.4f}"),
            "joystick_v": ("" if self.joystick_v is None else f"{self.joystick_v:.4f}"),
        }


@runtime_checkable
class SampleSink(Protocol):
    """The only thing permitted to append to the sample stream (P8).

    One ``write``, one ``flush``. Improve the buffering once and it improves
    everywhere; nothing else in the codebase may touch the file.
    """

    def write(self, sample: Sample) -> None:
        """Buffer one sample. Must not touch the disk (P1)."""
        ...

    def flush(self) -> None:
        """Persist everything buffered. Called between trials, never within."""
        ...


@dataclass(slots=True)
class MemorySampleSink:
    """Keeps samples in memory, for tests and dry runs.

    Attributes:
        samples: Everything written, in order.
        flushes: How many times :meth:`flush` was called, so a test can assert
            the per-trial flush discipline rather than assume it.
    """

    samples: list[Sample] = field(default_factory=list[Sample])
    flushes: int = 0

    def write(self, sample: Sample) -> None:
        """Buffer one sample."""
        self.samples.append(sample)

    def flush(self) -> None:
        """Count the flush; there is nowhere to persist to."""
        self.flushes += 1

    def of_trial(self, trial: TrialIndex) -> list[Sample]:
        """Return the samples belonging to one trial."""
        return [s for s in self.samples if s.trial == trial]

    @property
    def rate_hz(self) -> float | None:
        """Mean sample rate, or None with fewer than two samples.

        Useful in a dummy run to notice that a frame loop is polling far more
        slowly than the tracker can deliver.
        """
        min_samples = 2
        if len(self.samples) < min_samples:
            return None
        span = self.samples[-1].t - self.samples[0].t
        if span <= 0:
            return None
        return (len(self.samples) - 1) / span


@dataclass(slots=True)
class CsvSampleSink:
    """Appends samples to a CSV.

    CSV rather than Parquet is the deliberate *fallback*, not the default: it
    is several times larger for dense data and untyped on read. It exists
    because it needs no third-party dependency at all, which matters when a rig
    is being set up and pyarrow will not build. The header is written once at
    construction and rows are appended, never rewritten (P15).

    Attributes:
        path: Destination file.
    """

    path: Path
    _buffer: list[Sample] = field(default_factory=list[Sample], init=False)
    # The handle is typed, and the DictWriter is rebuilt per flush rather than
    # stored. A DictWriter holds no buffered state of its own -- it is a thin
    # formatter over the handle -- so recreating it costs nothing and leaves
    # one attribute to keep consistent instead of two.
    _handle: TextIO | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        """Open the file and write the header.

        Raises:
            StartupError: If the path cannot be opened. Fails here, before any
                trial has run (P16).
        """
        try:
            handle = self.path.open("w", encoding="utf-8", newline="")
        except OSError as exc:
            msg = f"cannot open sample file {self.path}: {exc}"
            raise StartupError(msg) from exc
        self._handle = handle
        csv.DictWriter(handle, fieldnames=list(COLUMNS)).writeheader()
        handle.flush()

    def write(self, sample: Sample) -> None:
        """Buffer one sample in RAM (P1)."""
        self._buffer.append(sample)

    def flush(self) -> None:
        """Append every buffered sample and push it to the OS.

        Called between trials. After it returns, at most the in-progress trial
        could be lost (P14).
        """
        handle = self._handle
        if handle is None or not self._buffer:
            return
        rows = [s.as_row() for s in self._buffer]
        self._buffer.clear()
        csv.DictWriter(handle, fieldnames=list(COLUMNS)).writerows(rows)
        handle.flush()

    def close(self) -> None:
        """Flush and close. Safe to call twice (P14)."""
        handle = self._handle
        if handle is None:
            return
        self.flush()
        self._handle = None
        handle.close()

    def __enter__(self) -> Self:
        """Enter a context that guarantees :meth:`close`."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Flush and close however we leave."""
        self.close()

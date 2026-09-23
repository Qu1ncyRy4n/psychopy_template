"""Session lifecycle: what gets injected, and what happens when it ends.

Two jobs.

**Injection.** :class:`Session` holds everything a task needs and nothing it
does not. It is frozen and explicit, following ``RoSE_Task_Code``'s
``ExperimentContext``, whose own docstring makes the argument better than a
restatement would: *"Passing ctx as an explicit argument makes every function's
dependencies visible. Compare to the old approach where win_stim/win_gui were
module-level globals -- with globals you cannot tell which functions depend on
which state without reading every line."* That lesson is already paid for; we
inherit it.

Backends are chosen from the rig config rather than by the caller, so dummy
mode is a config file and never a code edit (P12). The eye tracker *is* named
by the caller, because which tracker is on a rig is not something the wiring
map knows.

**Teardown.** :func:`open_session` is a context manager, so P14 is structural
rather than remembered: a normal return, a ``KeyboardInterrupt``, an EyeLink
timeout and an unhandled exception all land in the same cleanup path -- flush
both sinks, close both files, release the DAQ and the tracker. Worst case loses
the trial in progress.

The PsychoPy window is deliberately *not* here. It would drag ``psychopy`` into
the import graph of a core that currently imports nothing outside the standard
library, which is what lets every module above be tested on any machine. A task
holds its display alongside the session.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from cclab_rig import __version__
from cclab_rig.clock import now
from cclab_rig.errors import StartupError
from cclab_rig.events import CsvEventSink, EventSink, MemoryEventSink
from cclab_rig.eye.base import EyeTracker
from cclab_rig.eye.eyelink import ScreenGeometry
from cclab_rig.eye.mouse import MouseTracker, fixed_position
from cclab_rig.fsm import Trial
from cclab_rig.rig.base import DigitalIO, EventCodeEmitter
from cclab_rig.rig.codes import ExternalCodes, LineWordCodes
from cclab_rig.rig.config import RigConfig, load_rig_config
from cclab_rig.rig.dummy import DummyDigitalIO
from cclab_rig.samples import CsvSampleSink, MemorySampleSink, SampleSink
from cclab_rig.types import Degrees, Seconds, TrialIndex

if TYPE_CHECKING:  # pragma: no cover - typing only
    from enum import StrEnum

__all__ = [
    "DebugConfig",
    "Session",
    "SessionPaths",
    "close_session",
    "open_session",
]

TrackerName = Literal["eyelink", "mouse", "eyna"]
CodeRoute = Literal["lines", "external"]


@dataclass(frozen=True, slots=True)
class DebugConfig:
    """Development switches, in one place.

    Lifted from ``RoSE_Task_Code``'s ``DebugConfig`` because those flags are a
    real inventory of what someone actually needs while building a task,
    arrived at by building several. Keeping them together means turning debug
    mode on is one line, not a hunt through module globals.

    Attributes:
        enabled: Master switch for the debug behaviours below.
        dev_run: Write to a throwaway output directory. Independent of
            ``enabled`` -- an isolated output directory is often wanted during
            a genuine run, and verbose logging during a real participant's.
        skip_instructions: Skip instruction screens.
        auto_keypress: Inject a keypress instead of waiting.
        skip_to_step: Jump partway in; earlier stages are skipped.
        mock_tracker: Force the mouse tracker regardless of ``tracker``.
    """

    enabled: bool = False
    dev_run: bool = False
    skip_instructions: bool = False
    auto_keypress: bool = False
    skip_to_step: str | None = None
    mock_tracker: bool = False


@dataclass(frozen=True, slots=True)
class SessionPaths:
    """Where a session's files land.

    One leaf of ``CCLabDataOrg``'s tree and nothing else -- we write
    ``raw/behavior/`` and ``raw/eyelink/``, and no other directory. See
    ``spec/DATA_CONTRACT.md``.

    Attributes:
        root: The task block directory.
        behavior: ``raw/behavior/``, holding our three tables.
        eyelink: ``raw/eyelink/``, holding the EDF.
    """

    root: Path
    behavior: Path
    eyelink: Path

    @classmethod
    def under(cls, root: Path) -> SessionPaths:
        """Build the standard layout under ``root``, creating directories.

        Args:
            root: The task block directory.

        Returns:
            The resolved paths, with directories created.

        Raises:
            StartupError: If a directory cannot be created. Raised here so an
                unwritable path fails before the animal is in the chair (P16).
        """
        behavior = root / "raw" / "behavior"
        eyelink = root / "raw" / "eyelink"
        try:
            behavior.mkdir(parents=True, exist_ok=True)
            eyelink.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            msg = f"cannot create session directories under {root}: {exc}"
            raise StartupError(msg) from exc
        return cls(root=root, behavior=behavior, eyelink=eyelink)

    @property
    def events_csv(self) -> Path:
        """``events.csv``."""
        return self.behavior / "events.csv"

    @property
    def samples_csv(self) -> Path:
        """``samples.csv``."""
        return self.behavior / "samples.csv"

    @property
    def session_json(self) -> Path:
        """``session.json``, the metadata sidecar."""
        return self.behavior / "session.json"


@dataclass(frozen=True, slots=True)
class Session:
    """Everything a task needs, passed explicitly.

    Attributes:
        rig: Digital IO, reward, joystick.
        tracker: The eye tracker.
        codes: How integer event codes reach the neural system.
        events: The discrete-event choke point (P8).
        samples: The continuous-sample choke point (P8).
        config: The parsed wiring map.
        paths: Where files land. None for an in-memory session.
        subject: Animal or participant identifier.
        task: Task token, from the controlled vocabulary.
        debug: Development switches.
    """

    rig: DigitalIO
    tracker: EyeTracker
    codes: EventCodeEmitter
    events: EventSink
    samples: SampleSink
    config: RigConfig
    subject: str
    task: str
    paths: SessionPaths | None = None
    debug: DebugConfig = field(default_factory=DebugConfig)
    _trials: list[TrialIndex] = field(default_factory=list[TrialIndex])

    def trial[S: StrEnum](self, initial: S, t: Seconds | None = None) -> Trial[S]:
        """Begin a trial and return its state machine.

        Args:
            initial: The paradigm's starting state.
            t: Measured start time. Defaults to :func:`cclab_rig.clock.now`.

        Returns:
            A :class:`Trial` bound to this session's event sink and code route.
        """
        index = TrialIndex(len(self._trials))
        self._trials.append(index)
        return Trial(
            index, initial, self.events, t if t is not None else now(), self.codes
        )

    def end_trial(self) -> None:
        """Flush both streams between trials.

        The only place either sink is flushed. Called when no timing matters,
        which is exactly what P1 requires and what bounds loss to one trial
        under P14.
        """
        self.events.flush()
        self.samples.flush()

    @property
    def n_trials(self) -> int:
        """How many trials have been started."""
        return len(self._trials)

    def metadata(self) -> dict[str, object]:
        """Build the ``session.json`` payload.

        Records the resolved event-code table, which is the mitigation for the
        bit-order hazard: bit position follows a line's order of appearance in
        the config, so a reordered file silently renumbers every code. Writing
        the table per session means a recording can always be decoded against
        what was actually in force.

        Returns:
            A JSON-serialisable mapping.
        """
        codes = self.codes
        table = codes.table if isinstance(codes, LineWordCodes) else {}
        return {
            "subject": self.subject,
            "task": self.task,
            "library_version": __version__,
            # The one datetime in the package. It is a label for humans; no
            # measurement depends on it (P2).
            "started_utc": datetime.now(UTC).isoformat(),
            "rig_config": str(self.config.path),
            "rig_device": self.config.device,
            "event_code_table": table,
            "event_code_route": type(codes).__name__,
            "n_trials": self.n_trials,
            "debug": self.debug.enabled,
        }

    def write_metadata(self) -> None:
        """Write ``session.json``, if this session has paths."""
        if self.paths is None:
            return
        self.paths.session_json.write_text(
            json.dumps(self.metadata(), indent=2) + "\n", encoding="utf-8"
        )


#: EyeLink firmware caps the EDF filename at 8 characters plus extension.
_EDF_STEM_MAX = 8


def _make_tracker(
    name: TrackerName,
    debug: DebugConfig,
    geometry: ScreenGeometry | None,
    subject: str,
) -> EyeTracker:
    """Resolve a tracker name to an implementation.

    ``eyna`` raises at construction rather than at first ``gaze()`` (P16), so a
    session cannot start and then die twenty trials in.

    Args:
        name: Which tracker.
        debug: Consulted for ``mock_tracker``.
        geometry: Screen geometry, required by the EyeLink for its
            pixel-to-degree conversion.
        subject: Used as the EDF filename stem.

    Returns:
        The tracker.

    Raises:
        UnsupportedBackendError: For ``eyna``.
        StartupError: If the EyeLink was asked for without geometry, or cannot
            be reached.
    """
    if debug.mock_tracker or name == "mouse":
        # Centre of the screen, held. A script is injected by tests that need
        # movement; a default that wandered would make task logic look flaky.
        return MouseTracker(source=fixed_position(Degrees(0.0), Degrees(0.0)))

    match name:
        case "eyelink":
            if geometry is None:
                msg = (
                    "tracker='eyelink' needs `geometry`: gaze arrives in "
                    "pixels and fixation windows are specified in degrees, so "
                    "screen size and viewing distance are required to convert. "
                    "Pass ScreenGeometry(...), or tracker='mouse' off-rig."
                )
                raise StartupError(msg)
            from cclab_rig.eye.eyelink import EyeLinkTracker  # noqa: PLC0415

            return EyeLinkTracker(
                geometry=geometry,
                edf_name=f"{subject[:_EDF_STEM_MAX]}.edf",
            )
        case "eyna":
            from cclab_rig.eye.eyna import EynaTracker  # noqa: PLC0415

            return EynaTracker()


def _make_rig(config: RigConfig) -> DigitalIO:
    """Select the digital-IO backend from the config (P12).

    Args:
        config: The parsed wiring map.

    Returns:
        The backend the config implies.

    Raises:
        UnsupportedBackendError: For an ``mcc`` config.
        StartupError: If an NI config cannot be opened.
    """
    match config.device:
        case "none":
            return DummyDigitalIO(config=config)
        case "ni":
            from cclab_rig.rig.nidaq import NiDigitalIO  # noqa: PLC0415

            return NiDigitalIO(config=config)
        case "mcc":
            from cclab_rig.rig.mcc import MccDigitalIO  # noqa: PLC0415

            return MccDigitalIO(config=config)


@contextmanager
def open_session(  # noqa: PLR0913 - every parameter is keyword-only and names
    # one injected dependency; collapsing them into a config object would only
    # move the same arity behind an extra type.
    *,
    subject: str,
    task: str,
    config: str | Path | RigConfig | None = None,
    tracker: TrackerName = "eyelink",
    codes: CodeRoute = "lines",
    root: Path | None = None,
    geometry: ScreenGeometry | None = None,
    debug: DebugConfig | None = None,
) -> Generator[Session]:
    """Open a session, guaranteeing teardown.

    Args:
        subject: Animal or participant identifier.
        task: Task token from ``CCLabDataOrg``'s controlled vocabulary.
        config: Rig config path, an already-parsed config, or None to resolve
            from ``$CCLAB_RIG_CONFIG`` and then the built-in default.
        tracker: ``eyelink`` (default), ``mouse`` off-rig, or ``eyna``
            (declared, unimplemented).
        codes: ``lines`` strobes a word across the digout lines, matching what
            ``cclabPulse`` already does. ``external`` records codes without
            emitting, for when the acquisition software produces them. Which
            is correct is the open half of Q4.
        root: Task block directory. None keeps everything in memory, which is
            what tests and dry runs want.
        geometry: Screen size and viewing distance. Required for ``eyelink``,
            which reports gaze in pixels while fixation windows are specified
            in degrees.
        debug: Development switches.

    Yields:
        The session.

    Raises:
        StartupError: For any problem that should stop a session before it
            begins -- unreadable config, missing driver, unwritable path (P16).
    """
    debug = debug or DebugConfig()
    rig_config = config if isinstance(config, RigConfig) else load_rig_config(config)

    paths = SessionPaths.under(root) if root is not None else None

    rig = _make_rig(rig_config)
    tracker_impl = _make_tracker(tracker, debug, geometry, subject)

    emitter: EventCodeEmitter = (
        LineWordCodes(rig, rig_config) if codes == "lines" else ExternalCodes()
    )

    event_sink: EventSink
    sample_sink: SampleSink
    if paths is None:
        event_sink = MemoryEventSink()
        sample_sink = MemorySampleSink()
    else:
        event_sink = CsvEventSink(paths.events_csv)
        sample_sink = CsvSampleSink(paths.samples_csv)

    session = Session(
        rig=rig,
        tracker=tracker_impl,
        codes=emitter,
        events=event_sink,
        samples=sample_sink,
        config=rig_config,
        subject=subject,
        task=task,
        paths=paths,
        debug=debug,
    )

    try:
        tracker_impl.start()
        yield session
    finally:
        # Every exit path runs this: normal return, KeyboardInterrupt, an
        # EyeLink timeout, an unhandled error (P14). Each step is independent
        # so one failure cannot prevent the others -- a tracker that will not
        # stop must not cost us the event file.
        close_session(session)


def close_session(session: Session) -> None:
    """Flush and release everything, never raising.

    Public because :class:`Session` is: a caller that builds one directly --
    which tests and any future alternative runner do -- needs the same
    teardown guarantee that :func:`open_session` provides automatically.
    Calling it twice is safe.

    Ordering is deliberate: flush the data first, then release hardware. If
    releasing throws, the data is already safe.
    """
    errors: list[str] = []

    for step, action in (
        ("flush events", session.events.flush),
        ("flush samples", session.samples.flush),
        ("write metadata", session.write_metadata),
        ("stop tracker", session.tracker.stop),
        ("close tracker", session.tracker.close),
        ("close rig", session.rig.close),
    ):
        try:
            action()
        except Exception as exc:  # noqa: BLE001 - see below
            # Teardown never raises. It runs while an exception may already be
            # propagating, and replacing that exception with a cleanup failure
            # would hide the real cause. Failures are collected and reported.
            errors.append(f"{step}: {exc}")

    for sink in (session.events, session.samples):
        closer = getattr(sink, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception as exc:  # noqa: BLE001 - as above
                errors.append(f"close sink: {exc}")

    if errors:  # pragma: no cover - needs a failing backend
        import warnings  # noqa: PLC0415

        warnings.warn(
            "session teardown had problems: " + "; ".join(errors),
            RuntimeWarning,
            stacklevel=2,
        )

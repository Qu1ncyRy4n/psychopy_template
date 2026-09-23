"""Session construction, injection, and the teardown guarantee.

The teardown tests are the point of this file. P14 says at most one trial may
ever be lost, and that is only true if the cleanup path runs on *every* exit --
a normal return, a KeyboardInterrupt, an unhandled error. Asserting it here is
cheaper than discovering it after a session.
"""

from __future__ import annotations

import csv
import json
from contextlib import AbstractContextManager
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from cclab_rig.errors import StartupError, UnsupportedBackendError
from cclab_rig.events import MemoryEventSink
from cclab_rig.eye.mouse import MouseTracker, fixed_position
from cclab_rig.rig.codes import ExternalCodes, LineWordCodes
from cclab_rig.rig.config import parse_rig_config
from cclab_rig.rig.dummy import DummyDigitalIO
from cclab_rig.samples import MemorySampleSink
from cclab_rig.session import (
    DebugConfig,
    Session,
    SessionPaths,
    close_session,
    open_session,
)
from cclab_rig.types import Degrees, Seconds

if TYPE_CHECKING:
    from cclab_rig.rig.config import RigConfig


class Demo(StrEnum):
    """The smallest state set with a beginning, a middle and an end."""

    START = "start"
    GO = "go"
    DONE = "done"


DUMMY_CFG = (
    "j\treward\tnone\t\n"
    "A\tdigout\tnone\tport0/line4\n"
    "B\tdigout\tnone\tport0/line3\n"
    "C\tdigout\tnone\tport0/line5\n"
    "D\tdigout\tnone\tport0/line7\n"
)
NI_CFG = "j\treward\tni\t\nA\tdigout\tni\tport0/line4\n"


def dummy_config() -> RigConfig:
    return parse_rig_config(DUMMY_CFG, source="dummy.txt")


def a_session(**kw: object) -> AbstractContextManager[Session]:
    defaults: dict[str, object] = {
        "subject": "isaac",
        "task": "freeview",
        "config": dummy_config(),
        "tracker": "mouse",
    }
    return open_session(**{**defaults, **kw})  # type: ignore[arg-type]


# --------------------------------------------------------------------------
# Injection: the config picks the backend, never the caller (P12).
# --------------------------------------------------------------------------


def test_dummy_config_selects_the_dummy_backend() -> None:
    with a_session() as s:
        assert isinstance(s.rig, DummyDigitalIO)
        assert isinstance(s.tracker, MouseTracker)


def test_in_memory_session_uses_memory_sinks() -> None:
    with a_session() as s:
        assert isinstance(s.events, MemoryEventSink)
        assert isinstance(s.samples, MemorySampleSink)
        assert s.paths is None


def test_code_route_is_selectable() -> None:
    with a_session(codes="lines") as s:
        assert isinstance(s.codes, LineWordCodes)
    with a_session(codes="external") as s:
        assert isinstance(s.codes, ExternalCodes)


def test_mock_tracker_overrides_the_named_tracker() -> None:
    """debug.mock_tracker must win, so a debug run never touches hardware."""
    with a_session(
        tracker="eyelink", debug=DebugConfig(enabled=True, mock_tracker=True)
    ) as s:
        assert isinstance(s.tracker, MouseTracker)


def test_eyelink_without_geometry_refuses_with_a_reason() -> None:
    """Gaze arrives in pixels; fixation windows are in degrees."""
    with (
        pytest.raises(StartupError, match=r"needs `geometry`"),
        a_session(tracker="eyelink"),
    ):
        pass  # pragma: no cover - construction raises


def test_eyna_refuses_at_construction() -> None:
    """P16: a declared stub must not let a session start and die later."""
    with pytest.raises(UnsupportedBackendError), a_session(tracker="eyna"):
        pass  # pragma: no cover - construction raises


def test_mcc_config_refuses_at_construction() -> None:
    cfg = parse_rig_config("j\treward\tmcc\t\nA\tdigout\tmcc\n", source="mcc.txt")
    with pytest.raises(UnsupportedBackendError), a_session(config=cfg):
        pass  # pragma: no cover - construction raises


# --------------------------------------------------------------------------
# Trials
# --------------------------------------------------------------------------


def test_trials_are_numbered_from_zero() -> None:
    with a_session() as s:
        first = s.trial(Demo.START, t=Seconds(0.0))
        second = s.trial(Demo.START, t=Seconds(1.0))
        assert (first.index, second.index) == (0, 1)
        assert s.n_trials == 2


def test_trial_events_reach_the_session_sink() -> None:
    with a_session() as s:
        trial = s.trial(Demo.START, t=Seconds(0.0))
        trial.to(Demo.GO, t=Seconds(1.0))
        assert isinstance(s.events, MemoryEventSink)
        assert len(s.events.events) == 1


def test_end_trial_flushes_both_streams() -> None:
    with a_session() as s:
        assert isinstance(s.events, MemoryEventSink)
        assert isinstance(s.samples, MemorySampleSink)
        s.trial(Demo.START, t=Seconds(0.0))
        s.end_trial()
        assert s.events.flushes == 1
        assert s.samples.flushes == 1


# --------------------------------------------------------------------------
# Teardown. P14: at most one trial may ever be lost.
# --------------------------------------------------------------------------


def test_teardown_runs_on_the_normal_path(tmp_path: Path) -> None:
    with a_session(root=tmp_path) as s:
        trial = s.trial(Demo.START, t=Seconds(0.0))
        trial.to(Demo.GO, t=Seconds(1.0))

    rows = list(csv.DictReader((tmp_path / "raw/behavior/events.csv").open()))
    assert len(rows) == 1
    assert rows[0]["to_state"] == "go"


class BoomError(Exception):
    """Stands in for any unhandled failure inside a running session."""


def run_one_trial_then_raise(root: Path, exc: type[BaseException]) -> None:
    """Run and flush one complete trial, then fail the way ``exc`` says."""
    with a_session(root=root) as s:
        trial = s.trial(Demo.START, t=Seconds(0.0))
        trial.to(Demo.GO, t=Seconds(1.0))
        s.end_trial()
        raise exc


@pytest.mark.parametrize("exc", [BoomError, KeyboardInterrupt])
def test_a_completed_trial_survives_an_abrupt_end(
    tmp_path: Path, exc: type[BaseException]
) -> None:
    """P14, the case that matters.

    An unhandled error and a Ctrl-C take different paths out of a ``with``
    block, and both must reach the same cleanup. KeyboardInterrupt is tested
    explicitly because it is the most common way a session actually ends and
    because it is a BaseException, which a bare ``except Exception`` would
    miss.
    """
    with pytest.raises(exc):
        run_one_trial_then_raise(tmp_path, exc)

    rows = list(csv.DictReader((tmp_path / "raw/behavior/events.csv").open()))
    assert len(rows) == 1, "a completed, flushed trial must survive"


def test_teardown_closes_the_rig(tmp_path: Path) -> None:
    with a_session(root=tmp_path) as s:
        rig = s.rig
    assert isinstance(rig, DummyDigitalIO)
    assert rig.of_kind("close"), "the DAQ must be released"


class ExplodingEventSink:
    """An event sink whose flush always fails, e.g. a full disk."""

    def write(self, event: object) -> None:  # noqa: ARG002 - Protocol shape
        return

    def flush(self) -> None:
        msg = "no space left on device"
        raise OSError(msg)


def test_a_failing_teardown_step_does_not_block_the_others() -> None:
    """One broken cleanup step must not prevent the rest.

    Teardown collects failures and warns rather than raising: it runs while a
    real exception may already be propagating, and replacing that with a
    cleanup error would hide the cause.

    Driving ``close_session`` directly is deliberate. The failure has to come from
    a component, and every backend is a slots dataclass whose methods cannot be
    monkeypatched -- which is itself a small argument that the design is hard
    to misuse.
    """
    cfg = dummy_config()
    rig = DummyDigitalIO(config=cfg)
    session = Session(
        rig=rig,
        tracker=MouseTracker(source=fixed_position(Degrees(0.0), Degrees(0.0))),
        codes=LineWordCodes(rig, cfg),
        events=ExplodingEventSink(),
        samples=MemorySampleSink(),
        config=cfg,
        subject="isaac",
        task="freeview",
    )

    with pytest.warns(RuntimeWarning, match=r"teardown had problems"):
        close_session(session)

    assert rig.of_kind("close"), "a failed flush must not cost the DAQ release"


# --------------------------------------------------------------------------
# Paths and metadata
# --------------------------------------------------------------------------


def test_session_writes_only_its_two_leaves(tmp_path: Path) -> None:
    """We write raw/behavior and raw/eyelink, and nothing else."""
    with a_session(root=tmp_path):
        pass
    created = {
        p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_dir()
    }
    assert created == {"raw", "raw/behavior", "raw/eyelink"}


def test_metadata_records_the_resolved_code_table(tmp_path: Path) -> None:
    """The mitigation for the bit-order hazard.

    Bit position follows config file order, so a recording can only be decoded
    against the table that was actually in force. Writing it per session means
    a later config edit cannot silently invalidate old data.
    """
    with a_session(root=tmp_path):
        pass
    meta = json.loads((tmp_path / "raw/behavior/session.json").read_text())
    assert meta["event_code_table"] == {"A": 1, "B": 2, "C": 4, "D": 8}
    assert meta["event_code_route"] == "LineWordCodes"
    assert meta["subject"] == "isaac"
    assert meta["rig_device"] == "none"


def test_unwritable_root_fails_before_any_trial(tmp_path: Path) -> None:
    """P16: fail loudly at startup, not with an animal in the chair."""
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory")
    with pytest.raises(StartupError, match=r"cannot create session directories"):
        SessionPaths.under(blocker)

"""The state machine and the event choke point.

The exhaustiveness test at the bottom is the one that justifies the whole
enum-over-string decision, so it invokes mypy for real rather than asserting
the property in prose.
"""

from __future__ import annotations

import subprocess
import sys
from enum import StrEnum
from pathlib import Path

import pytest

from cclab_rig.clock import now
from cclab_rig.errors import RigConfigError
from cclab_rig.events import MemoryEventSink
from cclab_rig.fsm import Trial, TrialStateError
from cclab_rig.rig.codes import ExternalCodes, LineWordCodes
from cclab_rig.rig.config import parse_rig_config
from cclab_rig.rig.dummy import DummyDigitalIO
from cclab_rig.types import EventCode, Seconds, TrialIndex

DUMMY_CFG = (
    "j\treward\tnone\t\n"
    "A\tdigout\tnone\tport0/line4\n"
    "B\tdigout\tnone\tport0/line3\n"
    "C\tdigout\tnone\tport0/line5\n"
    "D\tdigout\tnone\tport0/line7\n"
)


class FreeView(StrEnum):
    """A toy paradigm's states."""

    TRIAL_START = "trial_start"
    WAIT_FIX = "wait_fix"
    HOLD_FIX = "hold_fix"
    MOVIE = "movie"
    ITI = "iti"


@pytest.fixture
def sink() -> MemoryEventSink:
    return MemoryEventSink()


@pytest.fixture
def trial(sink: MemoryEventSink) -> Trial[FreeView]:
    return Trial(TrialIndex(0), FreeView.TRIAL_START, sink, t=Seconds(0.0))


# --------------------------------------------------------------------------
# Transitions
# --------------------------------------------------------------------------


def test_starts_in_the_initial_state(trial: Trial[FreeView]) -> None:
    assert trial.state is FreeView.TRIAL_START
    assert trial.started_at == 0.0


def test_transition_records_both_ends(
    trial: Trial[FreeView], sink: MemoryEventSink
) -> None:
    trial.to(FreeView.WAIT_FIX, t=Seconds(1.5))
    (event,) = sink.events
    assert event.from_state == "trial_start"
    assert event.to_state == "wait_fix"
    assert event.kind == "transition"
    assert event.t == 1.5


def test_transition_moves_the_clock(trial: Trial[FreeView]) -> None:
    """started_at becomes the supplied time, not the time of the call."""
    trial.to(FreeView.WAIT_FIX, t=Seconds(2.0))
    assert trial.state is FreeView.WAIT_FIX
    assert trial.started_at == 2.0
    assert trial.elapsed(Seconds(3.25)) == pytest.approx(1.25)


def test_elapsed_uses_the_caller_s_time(trial: Trial[FreeView]) -> None:
    """One clock read per frame; two would give two different answers."""
    t = now()
    assert trial.elapsed(t) == pytest.approx(t - 0.0)


def test_self_transition_is_rejected(trial: Trial[FreeView]) -> None:
    """It would silently reset started_at and corrupt every duration."""
    with pytest.raises(TrialStateError, match=r"already in state"):
        trial.to(FreeView.TRIAL_START, t=Seconds(1.0))


def test_self_transition_error_points_at_mark(trial: Trial[FreeView]) -> None:
    with pytest.raises(TrialStateError, match=r"use mark\(\)"):
        trial.to(FreeView.TRIAL_START, t=Seconds(1.0))


# --------------------------------------------------------------------------
# The three columns that answer three different questions.
# --------------------------------------------------------------------------


def test_pulse_records_which_wire(
    trial: Trial[FreeView], sink: MemoryEventSink
) -> None:
    cfg = parse_rig_config(DUMMY_CFG, source="dummy.txt")
    trial.to(FreeView.MOVIE, t=Seconds(1.0), pulse=cfg.lines("AC"))
    (event,) = sink.events
    assert str(event.pulse) == "AC"


def test_code_is_emitted_and_its_time_recorded(sink: MemoryEventSink) -> None:
    """t_pulse is measured, never assumed (P3)."""
    cfg = parse_rig_config(DUMMY_CFG, source="dummy.txt")
    io = DummyDigitalIO(config=cfg)
    codes = LineWordCodes(io, cfg)
    trial = Trial(TrialIndex(0), FreeView.TRIAL_START, sink, Seconds(0.0), codes)

    trial.to(FreeView.MOVIE, t=Seconds(1.0), code=EventCode(5))

    (event,) = sink.events
    assert event.event_code == 5
    assert event.t_pulse is not None
    assert io.of_kind("pulse")[0].detail.startswith("AC ")


def test_external_codes_record_the_code_with_no_timestamp(
    sink: MemoryEventSink,
) -> None:
    """No pulse happened, so inventing a t_pulse would violate P3."""
    trial = Trial(
        TrialIndex(0), FreeView.TRIAL_START, sink, Seconds(0.0), ExternalCodes()
    )
    trial.to(FreeView.MOVIE, t=Seconds(1.0), code=EventCode(4))

    (event,) = sink.events
    assert event.event_code == 4
    assert event.t_pulse is None
    assert event.sync_error is None


def test_sync_error_is_the_difference(sink: MemoryEventSink) -> None:
    cfg = parse_rig_config(DUMMY_CFG, source="dummy.txt")
    codes = LineWordCodes(DummyDigitalIO(config=cfg), cfg)
    trial = Trial(TrialIndex(0), FreeView.TRIAL_START, sink, Seconds(0.0), codes)
    trial.to(FreeView.MOVIE, t=Seconds(0.0), code=EventCode(1))

    (event,) = sink.events
    assert event.sync_error == pytest.approx(event.t_pulse)


def test_a_code_too_large_for_the_wiring_is_rejected(
    sink: MemoryEventSink,
) -> None:
    cfg = parse_rig_config(DUMMY_CFG, source="dummy.txt")
    codes = LineWordCodes(DummyDigitalIO(config=cfg), cfg)
    trial = Trial(TrialIndex(0), FreeView.TRIAL_START, sink, Seconds(0.0), codes)
    with pytest.raises(ValueError, match=r"outside 1\.\.15"):
        trial.to(FreeView.MOVIE, t=Seconds(1.0), code=EventCode(99))


def test_lines_must_be_digout(trial: Trial[FreeView]) -> None:
    cfg = parse_rig_config(DUMMY_CFG, source="dummy.txt")
    with pytest.raises(RigConfigError, match=r"not digout"):
        trial.to(FreeView.MOVIE, t=Seconds(1.0), pulse=cfg.lines("j"))


# --------------------------------------------------------------------------
# Marks: discrete events that are not state changes
# --------------------------------------------------------------------------


def test_mark_does_not_change_state(
    trial: Trial[FreeView], sink: MemoryEventSink
) -> None:
    trial.to(FreeView.MOVIE, t=Seconds(1.0))
    trial.mark("reward", t=Seconds(1.5), volume=200)

    assert trial.state is FreeView.MOVIE
    assert trial.started_at == 1.0, "a mark must not move the state clock"
    assert sink.events[-1].kind == "mark"


def test_mark_carries_extra_fields(
    trial: Trial[FreeView], sink: MemoryEventSink
) -> None:
    trial.mark("reward", t=Seconds(1.0), volume=200, kind_of="juice")
    row = sink.events[-1].as_row()
    assert "volume=200" in row["what"]
    assert "kind_of=juice" in row["what"]


# --------------------------------------------------------------------------
# Every event goes through the one choke point (P8).
# --------------------------------------------------------------------------


def test_all_events_land_in_one_ordered_stream(
    trial: Trial[FreeView], sink: MemoryEventSink
) -> None:
    trial.to(FreeView.WAIT_FIX, t=Seconds(1.0))
    trial.to(FreeView.HOLD_FIX, t=Seconds(2.0))
    trial.mark("note", t=Seconds(2.5))
    trial.to(FreeView.MOVIE, t=Seconds(3.0))

    assert [e.t for e in sink.events] == [1.0, 2.0, 2.5, 3.0]
    assert [e.kind for e in sink.events] == [
        "transition",
        "transition",
        "mark",
        "transition",
    ]


def test_events_are_tagged_with_their_trial(sink: MemoryEventSink) -> None:
    for i in range(3):
        t = Trial(TrialIndex(i), FreeView.TRIAL_START, sink, Seconds(0.0))
        t.to(FreeView.MOVIE, t=Seconds(1.0))
    assert [e.trial for e in sink.events] == [0, 1, 2]
    assert len(sink.of_trial(TrialIndex(1))) == 1


# --------------------------------------------------------------------------
# Exhaustiveness. The argument for enums over strings, actually checked.
# --------------------------------------------------------------------------

_EXHAUSTIVE_CASE = """
from enum import StrEnum
from typing import assert_never


class S(StrEnum):
    A = "a"
    B = "b"
    C = "c"


def handle(s: S) -> str:
    match s:
        case S.A:
            return "a"
        case S.B:
            return "b"
        case _ as unreachable:
            assert_never(unreachable)
"""


@pytest.mark.parametrize("checker", ["mypy"])
def test_a_missing_state_handler_fails_the_type_checker(
    tmp_path: Path, checker: str
) -> None:
    """Omitting a state must break the build, naming the state.

    This is the whole reason states are an enum rather than a string. If this
    test ever fails, the exhaustiveness guarantee in spec/TOOLCHAIN.md is no
    longer real and the claim should be removed from the document rather than
    left standing.

    ``S.C`` has no branch, so ``assert_never`` receives ``Literal[S.C]``
    instead of ``Never``.
    """
    case = tmp_path / "case.py"
    case.write_text(_EXHAUSTIVE_CASE)

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", checker, "--strict", str(case)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0, "a missing state handler must not type check"
    assert "S.C" in result.stdout, (
        f"the error should name the unhandled state; got:\n{result.stdout}"
    )


def test_the_exhaustive_version_type_checks(tmp_path: Path) -> None:
    """The same file with every state handled must pass.

    Without this, the test above would still pass if mypy were simply broken.
    """
    missing = '        case S.B:\n            return "b"\n'
    complete = missing + '        case S.C:\n            return "c"\n'
    case = tmp_path / "ok.py"
    case.write_text(_EXHAUSTIVE_CASE.replace(missing, complete))

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "mypy", "--strict", str(case)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout

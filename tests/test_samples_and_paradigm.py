"""The sample stream and the paradigm projection.

The sample tests are mostly about discipline that cannot be seen by reading:
that nothing touches the disk between flushes (P1), and that a missing channel
is null rather than zero. The paradigm tests are about the DATA_CONTRACT.md
resolution -- absent is not NaN.
"""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import override

import pytest

from cclab_rig.events import Event
from cclab_rig.paradigm import (
    STANDARD_EVENT_TIMES,
    project_standard_times,
)
from cclab_rig.samples import (
    COLUMNS,
    CsvSampleSink,
    MemorySampleSink,
    Sample,
    SampleSink,
)
from cclab_rig.types import Degrees, Seconds, TrialIndex, Volts


def sample(trial: int = 0, t: float = 0.0, **kw: object) -> Sample:
    return Sample(trial=TrialIndex(trial), t=Seconds(t), **kw)  # type: ignore[arg-type]


# --------------------------------------------------------------------------
# Sample
# --------------------------------------------------------------------------


def test_memory_sink_satisfies_the_protocol() -> None:
    assert isinstance(MemorySampleSink(), SampleSink)


def test_absent_channel_is_null_not_zero() -> None:
    """Zero is a real joystick position; nulls keep them distinguishable."""
    row = sample().as_row()
    assert row["joystick_h"] == ""
    assert row["gaze_x"] == ""

    centred = sample(joystick_h=Volts(0.0), gaze_x=Degrees(0.0)).as_row()
    assert centred["joystick_h"] == "0.0000"
    assert centred["gaze_x"] == "0.0000"


def test_row_has_exactly_the_declared_columns() -> None:
    assert tuple(sample().as_row()) == COLUMNS


def test_samples_are_grouped_by_trial() -> None:
    sink = MemorySampleSink()
    for trial in (0, 0, 1):
        sink.write(sample(trial=trial))
    assert len(sink.of_trial(TrialIndex(0))) == 2
    assert len(sink.of_trial(TrialIndex(1))) == 1


def test_rate_needs_two_samples_and_a_positive_span() -> None:
    sink = MemorySampleSink()
    assert sink.rate_hz is None
    sink.write(sample(t=0.0))
    assert sink.rate_hz is None
    sink.write(sample(t=1.0))
    assert sink.rate_hz == pytest.approx(1.0)


def test_rate_is_computed_over_the_span() -> None:
    sink = MemorySampleSink()
    for i in range(1001):
        sink.write(sample(t=i / 1000.0))
    assert sink.rate_hz == pytest.approx(1000.0)


# --------------------------------------------------------------------------
# P1: nothing reaches the disk inside the trial loop
# --------------------------------------------------------------------------


def test_writes_do_not_touch_the_disk_until_flush(tmp_path: Path) -> None:
    """The whole point of the buffer. Asserted by reading the file back.

    If this regresses, the failure on a rig is a dropped frame at an arbitrary
    moment -- unreproducible, and easy to blame on anything else.
    """
    path = tmp_path / "samples.csv"
    sink = CsvSampleSink(path=path)

    for i in range(500):
        sink.write(sample(t=i / 1000.0, gaze_x=Degrees(1.0)))

    assert path.read_text().strip() == ",".join(COLUMNS), "header only, no rows"

    sink.flush()
    rows = list(csv.DictReader(path.read_text().splitlines()))
    assert len(rows) == 500
    sink.close()


def test_flush_is_incremental_and_append_only(tmp_path: Path) -> None:
    """P15: the file is appended to, never rewritten."""
    path = tmp_path / "samples.csv"
    sink = CsvSampleSink(path=path)

    sink.write(sample(trial=0))
    sink.flush()
    after_first = path.read_text()

    sink.write(sample(trial=1))
    sink.flush()
    after_second = path.read_text()

    assert after_second.startswith(after_first), "earlier rows are untouched"
    sink.close()


def test_close_flushes_what_is_buffered(tmp_path: Path) -> None:
    """P14: at most the in-progress trial is lost, never a buffered one."""
    path = tmp_path / "samples.csv"
    with CsvSampleSink(path=path) as sink:
        sink.write(sample())
    assert len(list(csv.DictReader(path.read_text().splitlines()))) == 1


def test_close_is_idempotent(tmp_path: Path) -> None:
    sink = CsvSampleSink(path=tmp_path / "s.csv")
    sink.close()
    sink.close()


def test_exception_inside_the_context_still_flushes(tmp_path: Path) -> None:
    """A crash mid-session keeps everything already buffered (P14)."""
    path = tmp_path / "samples.csv"

    def crash_mid_session() -> None:
        with CsvSampleSink(path=path) as sink:
            sink.write(sample())
            msg = "simulated crash"
            raise RuntimeError(msg)

    with pytest.raises(RuntimeError, match="simulated crash"):
        crash_mid_session()

    assert len(list(csv.DictReader(path.read_text().splitlines()))) == 1


# --------------------------------------------------------------------------
# Paradigm projection -- the DATA_CONTRACT.md resolution
# --------------------------------------------------------------------------


class MgsState(StrEnum):
    FIX = "fix"
    CUE = "cue"
    GO = "go"


class FreeViewState(StrEnum):
    FIX = "fix"
    MOVIE = "movie"


class FakeMgs:
    """Emits the full section 5.4 field set, as an MGS task would."""

    name = "mgs"
    states = MgsState
    emits = frozenset(STANDARD_EVENT_TIMES)

    def standard_times(self, events: Sequence[Event]) -> Mapping[str, Seconds]:
        del events
        return {f: Seconds(0.0) for f in STANDARD_EVENT_TIMES}


class FakeFreeView:
    """Has fixation and reward; cue, delay and go do not apply."""

    name = "freeview"
    states = FreeViewState
    emits = frozenset({"t_fix_on", "t_reward"})

    def standard_times(self, events: Sequence[Event]) -> Mapping[str, Seconds]:
        del events
        return {"t_fix_on": Seconds(0.1), "t_reward": Seconds(9.9)}


class FakeAborting(FakeFreeView):
    """A trial that ended before reward."""

    @override
    def standard_times(self, events: Sequence[Event]) -> Mapping[str, Seconds]:
        del events
        return {"t_fix_on": Seconds(0.1)}


def test_mgs_emits_the_whole_standard_set() -> None:
    out = project_standard_times(FakeMgs(), [])
    assert set(out) == set(STANDARD_EVENT_TIMES)


def test_free_viewing_omits_inapplicable_fields_entirely() -> None:
    """Absent, not NaN. This is the point of DATA_CONTRACT.md.

    A NaN in t_go would assert the trial had a go signal at an unknown time.
    The truth is the concept does not apply to free viewing at all, and
    downstream code must be able to tell those apart.
    """
    out = project_standard_times(FakeFreeView(), [])
    assert set(out) == {"t_fix_on", "t_reward"}
    assert "t_go" not in out
    assert "t_delay_on" not in out


def test_an_aborted_trial_is_none_not_absent() -> None:
    """The other half of the distinction.

    t_reward applies to free viewing, so it is present as a key; this
    particular trial just never reached it. That is None, and it is a
    different fact from t_go not applying.
    """
    out = project_standard_times(FakeAborting(), [])
    assert set(out) == {"t_fix_on", "t_reward"}
    assert out["t_reward"] is None
    assert out["t_fix_on"] is not None


def test_a_non_standard_declared_field_is_rejected() -> None:
    class Bogus(FakeFreeView):
        emits = frozenset({"t_fix_on", "t_segment_cut"})

    with pytest.raises(ValueError, match=r"non-standard event time"):
        project_standard_times(Bogus(), [])


def test_an_undeclared_produced_field_is_rejected() -> None:
    """A column that appears without warning is how a schema stops being one."""

    class Sneaky(FakeFreeView):
        emits = frozenset({"t_fix_on"})

        @override
        def standard_times(self, events: Sequence[Event]) -> Mapping[str, Seconds]:
            del events
            return {"t_fix_on": Seconds(0.1), "t_reward": Seconds(9.9)}

    with pytest.raises(ValueError, match=r"does not declare them in `emits`"):
        project_standard_times(Sneaky(), [])

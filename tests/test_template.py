"""The template task, run end to end with no hardware.

This is the test of the claim in SPEC.md: a working task in roughly 150 lines
that runs off-rig and writes a contract-valid session. It runs the real
`main()` rather than importing pieces of it, because the thing being checked is
that the whole path works from a command line on a laptop.

Trials are kept short by monkeypatching the durations: the point is the shape
of the output, and a faithful 2.3 s per trial would make the suite slow for no
extra information.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from cclab_rig.types import Seconds

if TYPE_CHECKING:
    from types import ModuleType

REPO = Path(__file__).resolve().parents[1]
DUMMY_CFG = str(REPO / "cfg" / "dummy.txt")


def _load_template() -> ModuleType:
    """Import the template by path.

    ``templates/`` is deliberately not a package -- these are runnable scripts,
    which is the point -- so a normal import does not reach it. Loaded by path
    rather than through ``importorskip`` because a template that cannot be
    imported is a failure, not a reason to skip: a silently skipped suite is
    how this stops being verified at all.
    """
    path = REPO / "templates" / "minimal_fixation.py"
    spec = importlib.util.spec_from_file_location("minimal_fixation", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        msg = f"could not load the template at {path}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


template = _load_template()


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shrink the trial so the suite stays fast.

    monkeypatch undoes these itself at teardown, so the fixture has nothing to
    clean up and returns rather than yielding.
    """
    monkeypatch.setattr(template, "T_HOLD_FIX", Seconds(0.02))
    monkeypatch.setattr(template, "T_ITI", Seconds(0.02))
    monkeypatch.setattr(template, "FRAME_S", 0.002)


def run_session(root: Path, trials: int = 3) -> int:
    """Run the template, returning its exit status."""
    status: int = template.main(
        [
            "--dummy",
            "--trials",
            str(trials),
            "--root",
            str(root),
            "--config",
            DUMMY_CFG,
        ]
    )
    return status


@pytest.mark.usefixtures("fast")
def test_runs_headless_and_rewards_every_trial(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The mocked tracker always fixates, so every trial should be rewarded."""
    assert run_session(tmp_path) == 0
    assert "3/3 trials rewarded" in capsys.readouterr().out


def test_writes_the_three_contract_files(tmp_path: Path) -> None:
    """One leaf of CCLabDataOrg's tree: raw/behavior/, and nothing else."""
    run_session(tmp_path)
    behavior = tmp_path / "raw" / "behavior"
    assert (behavior / "events.csv").is_file()
    assert (behavior / "samples.csv").is_file()
    assert (behavior / "session.json").is_file()
    assert (tmp_path / "raw" / "eyelink").is_dir()


@pytest.mark.usefixtures("fast")
def test_every_recorded_pulse_carries_a_measured_time(tmp_path: Path) -> None:
    """The defect this test exists for.

    An event row with `pulse` set but `t_pulse` empty claims a TTL that cannot
    be timestamped, which downstream reads as a pulse missing from the neural
    record. `t_pulse - t` is the software-side sync error and must be present
    on every pulsed row, in every session, not only during validation (P3).
    """
    run_session(tmp_path)
    rows = _events(tmp_path)

    pulsed = [r for r in rows if r["pulse"]]
    assert pulsed, "the task should pulse on fixation acquisition"
    for row in pulsed:
        assert row["t_pulse"], f"pulse {row['pulse']} recorded with no t_pulse"
        sync_error = float(row["t_pulse"]) - float(row["t"])
        assert 0 <= sync_error < 0.05, f"implausible sync error {sync_error}"


@pytest.mark.usefixtures("fast")
def test_state_sequence_is_what_the_paradigm_describes(tmp_path: Path) -> None:
    """Every trial: wait_fix -> hold_fix -> reward -> iti, plus a reward mark."""
    run_session(tmp_path)
    rows = _events(tmp_path)

    for trial in ("0", "1", "2"):
        transitions = [
            (r["from_state"], r["to_state"])
            for r in rows
            if r["trial"] == trial and r["kind"] == "transition"
        ]
        assert transitions == [
            ("wait_fix", "hold_fix"),
            ("hold_fix", "reward"),
            ("reward", "iti"),
        ]

        marks = [r for r in rows if r["trial"] == trial and r["kind"] == "mark"]
        assert len(marks) == 1
        assert "reward" in marks[0]["what"]


def test_event_times_increase_within_a_trial(tmp_path: Path) -> None:
    """Monotonic, because every timestamp comes from perf_counter (P2)."""
    run_session(tmp_path)
    times = [float(r["t"]) for r in _events(tmp_path)]
    assert times == sorted(times)


def test_samples_are_written_for_every_trial(tmp_path: Path) -> None:
    """Polling is unconditional, so no trial may be missing samples (P6)."""
    run_session(tmp_path)
    rows = list(
        csv.DictReader(
            (tmp_path / "raw" / "behavior" / "samples.csv").read_text().splitlines()
        )
    )
    assert {r["trial"] for r in rows} == {"0", "1", "2"}


def test_metadata_records_the_event_code_table(tmp_path: Path) -> None:
    """The bit-order mitigation, recorded per session.

    A recording can be decoded against the table that was actually in force,
    even if someone reorders the config file later.
    """
    run_session(tmp_path)
    meta = json.loads((tmp_path / "raw" / "behavior" / "session.json").read_text())
    assert meta["task"] == "fixation"
    assert meta["event_code_table"] == {"A": 1, "B": 2, "C": 4, "D": 8}
    assert meta["rig_device"] == "none"
    assert meta["n_trials"] == 3


@pytest.mark.usefixtures("fast")
def test_dummy_flag_alone_is_enough(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P12: dummy mode is a flag, never a second flag and a code edit.

    With no --config and no CCLAB_RIG_CONFIG, --dummy must still resolve to the
    bundled dummy wiring map rather than falling through to a rig default that
    does not exist off-rig.
    """
    monkeypatch.delenv("CCLAB_RIG_CONFIG", raising=False)
    status = template.main(["--dummy", "--trials", "1", "--root", str(tmp_path)])
    assert status == 0


def _events(root: Path) -> list[dict[str, str]]:
    text = (root / "raw" / "behavior" / "events.csv").read_text()
    return list(csv.DictReader(text.splitlines()))

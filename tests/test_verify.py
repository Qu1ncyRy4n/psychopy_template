"""Session verification.

Each test corrupts one thing in an otherwise valid session and asserts the
checker notices. That shape matters: a verifier is only worth having if it
fails on bad input, and the easy mistake is to write one that passes on
everything.

The valid session is produced by actually running the template, not by
hand-writing files, so the checker is reading what the writers really emit.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from cclab_rig.cli import main
from cclab_rig.verify import verify_session

REPO = Path(__file__).resolve().parents[1]
DUMMY_CFG = str(REPO / "cfg" / "dummy.txt")


def _load_template() -> ModuleType:
    path = REPO / "templates" / "minimal_fixation.py"
    spec = importlib.util.spec_from_file_location("minimal_fixation_v", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        msg = f"could not load {path}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


template = _load_template()


@pytest.fixture
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A real, valid session, produced by running the template."""
    monkeypatch.setattr(template, "T_HOLD_FIX", 0.01)
    monkeypatch.setattr(template, "T_ITI", 0.01)
    monkeypatch.setattr(template, "FRAME_S", 0.002)
    root = tmp_path / "block"
    status = template.main(
        ["--dummy", "--trials", "2", "--root", str(root), "--config", DUMMY_CFG]
    )
    assert status == 0
    return root


def events_path(root: Path) -> Path:
    return root / "raw" / "behavior" / "events.csv"


def rewrite_events(root: Path, rows: list[dict[str, str]]) -> None:
    """Write ``rows`` back, preserving the real writer's column order."""
    path = events_path(root)
    fieldnames = list(
        csv.DictReader(path.read_text(encoding="utf-8").splitlines()).fieldnames or []
    )
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def read_events(root: Path) -> list[dict[str, str]]:
    text = events_path(root).read_text(encoding="utf-8")
    return list(csv.DictReader(text.splitlines()))


# --------------------------------------------------------------------------
# The happy path
# --------------------------------------------------------------------------


def test_a_real_session_verifies_clean(session: Path) -> None:
    report = verify_session(session)
    assert report.ok, [p.what for p in report.problems]
    assert report.problems == []
    assert report.n_trials == 2
    assert report.n_events > 0
    assert report.n_samples > 0


def test_a_directory_that_is_not_a_session_says_so(tmp_path: Path) -> None:
    report = verify_session(tmp_path)
    assert not report.ok
    assert "is this a session root" in report.problems[0].what


# --------------------------------------------------------------------------
# The defect this checker exists for
# --------------------------------------------------------------------------


def test_a_pulse_without_a_time_is_fatal(session: Path) -> None:
    """The bug found by running the template, now caught automatically.

    A row naming a line with no t_pulse claims a TTL that cannot be aligned to
    the neural clock. It looks like data, which is what makes it worse than a
    missing row.
    """
    rows = read_events(session)
    for row in rows:
        if row["pulse"]:
            row["t_pulse"] = ""
    rewrite_events(session, rows)

    report = verify_session(session)
    assert not report.ok
    assert any("no t_pulse" in p.what for p in report.problems)


def test_an_event_code_without_a_time_is_only_a_warning(session: Path) -> None:
    """Legitimate for an external code route, where acquisition timestamps it.

    So it is surfaced rather than failed -- the report says to check
    session.json's event_code_route.
    """
    rows = read_events(session)
    rows[0]["event_code"] = "4"
    rows[0]["t_pulse"] = ""
    rows[0]["pulse"] = ""
    rewrite_events(session, rows)

    report = verify_session(session)
    assert report.ok, "an external code route is valid, not a failure"
    assert any("event_code_route" in p.what for p in report.problems)


# --------------------------------------------------------------------------
# Structural corruption
# --------------------------------------------------------------------------


def test_time_going_backwards_is_caught(session: Path) -> None:
    """Every timestamp comes from one monotonic clock, so this cannot happen.

    If it does, two clocks got mixed, and every duration in the session is
    suspect.
    """
    rows = read_events(session)
    rows[-1]["t"] = "0.0"
    rewrite_events(session, rows)

    report = verify_session(session)
    assert not report.ok
    assert any("backwards" in p.what for p in report.problems)


def test_missing_columns_are_caught(session: Path) -> None:
    rows = read_events(session)
    for row in rows:
        del row["t_pulse"]
    path = events_path(session)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    report = verify_session(session)
    assert not report.ok
    assert any("columns differ" in p.what for p in report.problems)


@pytest.mark.parametrize("filename", ["events.csv", "samples.csv", "session.json"])
def test_each_missing_file_is_reported(session: Path, filename: str) -> None:
    (session / "raw" / "behavior" / filename).unlink()
    report = verify_session(session)
    assert not report.ok
    assert any(p.where == filename for p in report.problems)


def test_metadata_missing_a_required_key_is_fatal(session: Path) -> None:
    path = session / "raw" / "behavior" / "session.json"
    meta = json.loads(path.read_text())
    del meta["rig_config"]
    path.write_text(json.dumps(meta))

    report = verify_session(session)
    assert not report.ok
    assert any("rig_config" in p.what for p in report.problems)


def test_an_empty_code_table_is_a_warning_not_a_failure(session: Path) -> None:
    """Without it a reordered config makes every code ambiguous.

    Still only a warning: the behavioural data is intact and a session is
    expensive, so "imperfect" must not be reported as "unusable".
    """
    path = session / "raw" / "behavior" / "session.json"
    meta = json.loads(path.read_text())
    meta["event_code_table"] = {}
    path.write_text(json.dumps(meta))

    report = verify_session(session)
    assert report.ok
    assert any("ambiguous" in p.what for p in report.problems)


# --------------------------------------------------------------------------
# Through the CLI
# --------------------------------------------------------------------------


def test_cli_reports_ok_and_exits_zero(
    session: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(["session", "verify", str(session)])
    assert status == 0
    assert "ok" in capsys.readouterr().out


def test_cli_exits_nonzero_on_a_fatal_problem(
    session: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = read_events(session)
    for row in rows:
        if row["pulse"]:
            row["t_pulse"] = ""
    rewrite_events(session, rows)

    status = main(["session", "verify", str(session)])
    assert status == 1
    assert "FAIL" in capsys.readouterr().err


def test_strict_turns_warnings_into_failures(
    session: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """--strict is for CI, where the trade between noise and rigour flips."""
    path = session / "raw" / "behavior" / "session.json"
    meta = json.loads(path.read_text())
    meta["event_code_table"] = {}
    path.write_text(json.dumps(meta))

    assert main(["session", "verify", str(session)]) == 0
    capsys.readouterr()
    assert main(["session", "verify", str(session), "--strict"]) == 1

"""Check a written session against the contract in ``spec/DATA_CONTRACT.md``.

Separate from the writers on purpose. A reader that shares code with the writer
agrees with it by construction and so checks nothing; this module parses the
files as an outside consumer would, which is the only way the check has content.

It runs after acquisition, never during. Losing a session to a schema complaint
would be the worst possible trade, so nothing here is called from the trial
loop (P16: fail loudly at startup, gracefully at runtime -- and a verification
failure is neither, it is a report).
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from cclab_rig.events import COLUMNS as EVENT_COLUMNS
from cclab_rig.samples import COLUMNS as SAMPLE_COLUMNS

__all__ = ["Problem", "VerifyReport", "verify_session"]

#: Keys `session.json` must carry for a recording to be interpretable later.
#: `event_code_table` is here because without it a reordered config makes every
#: code in the file ambiguous, and nothing else records what was in force.
REQUIRED_METADATA = (
    "subject",
    "task",
    "library_version",
    "rig_config",
    "rig_device",
    "event_code_table",
    "event_code_route",
    "n_trials",
)


@dataclass(frozen=True, slots=True)
class Problem:
    """One thing wrong with a session.

    Attributes:
        where: The file, relative to the session root.
        what: What is wrong, phrased so the reader knows what to do.
        fatal: True if the session cannot be analysed, False if it can be but
            something is off. The distinction matters because a real session is
            expensive and "imperfect" must not be confused with "useless".
    """

    where: str
    what: str
    fatal: bool = True


@dataclass(slots=True)
class VerifyReport:
    """The outcome of checking one session."""

    root: Path
    problems: list[Problem] = field(default_factory=list[Problem])
    n_trials: int = 0
    n_events: int = 0
    n_samples: int = 0

    @property
    def ok(self) -> bool:
        """True when nothing fatal was found."""
        return not any(p.fatal for p in self.problems)

    def add(self, where: str, what: str, *, fatal: bool = True) -> None:
        """Record a problem."""
        self.problems.append(Problem(where, what, fatal))


def verify_session(root: Path) -> VerifyReport:
    """Check the session under ``root``.

    Args:
        root: A task block directory -- the one containing ``raw/``.

    Returns:
        A report. Its ``ok`` property is what an exit status should follow.
    """
    report = VerifyReport(root=root)
    behavior = root / "raw" / "behavior"

    if not behavior.is_dir():
        report.add("raw/behavior", "directory missing; is this a session root?")
        return report

    _check_metadata(behavior / "session.json", report)
    events = _check_events(behavior / "events.csv", report)
    _check_samples(behavior / "samples.csv", report, events)
    return report


def _read_rows(path: Path, report: VerifyReport) -> list[dict[str, str]] | None:
    """Read a CSV, reporting rather than raising if it cannot be read."""
    if not path.is_file():
        report.add(path.name, "missing")
        return None
    try:
        return list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    except (OSError, UnicodeDecodeError) as exc:
        report.add(path.name, f"unreadable: {exc}")
        return None


def _check_metadata(path: Path, report: VerifyReport) -> None:
    """Validate ``session.json``."""
    if not path.is_file():
        report.add("session.json", "missing")
        return
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report.add("session.json", f"unreadable: {exc}")
        return

    missing = [k for k in REQUIRED_METADATA if k not in meta]
    if missing:
        report.add("session.json", f"missing key(s): {', '.join(missing)}")

    if not meta.get("event_code_table"):
        report.add(
            "session.json",
            "event_code_table is empty; without it a reordered rig config "
            "makes every event code in this session ambiguous",
            fatal=False,
        )
    report.n_trials = int(meta.get("n_trials", 0))


def _check_events(path: Path, report: VerifyReport) -> list[dict[str, str]]:
    """Validate ``events.csv`` and return its rows."""
    rows = _read_rows(path, report)
    if rows is None:
        return []
    report.n_events = len(rows)

    if rows and set(rows[0]) != set(EVENT_COLUMNS):
        missing = sorted(set(EVENT_COLUMNS) - set(rows[0]))
        extra = sorted(set(rows[0]) - set(EVENT_COLUMNS))
        report.add("events.csv", f"columns differ: missing {missing}, extra {extra}")
        return rows

    # The defect that motivated this check existing. A row naming a line but
    # carrying no t_pulse claims a TTL that cannot be timestamped, which reads
    # downstream as a pulse missing from the neural record -- worse than not
    # logging it, because it looks like data.
    untimed = [r for r in rows if r.get("pulse") and not r.get("t_pulse")]
    if untimed:
        report.add(
            "events.csv",
            f"{len(untimed)} row(s) record a pulse with no t_pulse. "
            f"t_pulse - t is the software-side sync error; without it the "
            f"TTL cannot be aligned to the neural clock",
        )

    codes_without_time = [
        r for r in rows if r.get("event_code") and not r.get("t_pulse")
    ]
    if codes_without_time:
        report.add(
            "events.csv",
            f"{len(codes_without_time)} row(s) carry an event_code with no "
            f"t_pulse. That is correct only for an external code route, where "
            f"the acquisition system timestamps it -- check session.json's "
            f"event_code_route says so",
            fatal=False,
        )

    _check_monotonic(rows, report)
    return rows


def _check_monotonic(rows: list[dict[str, str]], report: VerifyReport) -> None:
    """Event times must not go backwards; they come from a monotonic clock."""
    previous = float("-inf")
    for i, row in enumerate(rows):
        try:
            t = float(row["t"])
        except (KeyError, ValueError):
            report.add("events.csv", f"row {i}: unparseable time {row.get('t')!r}")
            return
        if t < previous:
            report.add(
                "events.csv",
                f"row {i}: time goes backwards ({t} after {previous}). "
                f"Every timestamp should come from one monotonic clock (P2)",
            )
            return
        previous = t


def _check_samples(
    path: Path, report: VerifyReport, events: list[dict[str, str]]
) -> None:
    """Validate ``samples.csv`` against the trials seen in the event log."""
    rows = _read_rows(path, report)
    if rows is None:
        return
    report.n_samples = len(rows)

    if rows and set(rows[0]) != set(SAMPLE_COLUMNS):
        missing = sorted(set(SAMPLE_COLUMNS) - set(rows[0]))
        extra = sorted(set(rows[0]) - set(SAMPLE_COLUMNS))
        report.add("samples.csv", f"columns differ: missing {missing}, extra {extra}")
        return

    if not rows:
        report.add(
            "samples.csv",
            "no samples. Polling is unconditional, so an empty stream means "
            "the frame loop never called the sample sink (P6)",
        )
        return

    event_trials = {r["trial"] for r in events if r.get("trial")}
    sample_trials = {r["trial"] for r in rows if r.get("trial")}
    silent = sorted(event_trials - sample_trials, key=_as_int)
    if silent:
        report.add(
            "samples.csv",
            f"trial(s) {silent} appear in events.csv but have no samples",
            fatal=False,
        )


def _as_int(value: str) -> int:
    """Sort key that tolerates a non-numeric trial label."""
    try:
        return int(value)
    except ValueError:
        return -1

"""Run the whole off-rig check battery and write a report.

This is `docs/TESTING.md` tiers 0-2 as a script, so a run on a new machine is
one command and produces one file to hand back.

All the logic lives here rather than in the PowerShell launcher, deliberately:
this file can be tested on any platform, the launcher cannot. `run-checks.ps1`
and `run-checks.bat` are thin wrappers that do nothing but invoke it.

Nothing here touches hardware. ``--rig`` adds checks that do, and they are
skipped by default precisely because someone will run this on the rig machine
by accident.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import socket
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, sleep

REPO = Path(__file__).resolve().parents[1]

#: Wall-clock seconds any single check may take before it is killed. Generous:
#: a cold `uv sync` on a rig with a slow disk is legitimately slow.
TIMEOUT_S = 600

#: Below this fraction of the Linux sample count, flag it as coarse timing.
LOW_SAMPLE_RATIO = 0.8

#: Reference numbers measured on Linux, printed beside the Windows result so
#: the comparison needs no second document.
LINUX_REFERENCE = {
    "sleep_120hz_ms": 8.35,
    "sleep_60hz_ms": 16.69,
    "sleep_1ms_ms": 1.01,
    "samples_5_trials": 1372,
}


@dataclass
class Result:
    """One check and what happened."""

    name: str
    status: str  # PASS | FAIL | SKIP | INFO
    detail: str = ""
    output: str = ""

    @property
    def icon(self) -> str:
        """A marker that survives a terminal with no unicode."""
        return {"PASS": "ok  ", "FAIL": "FAIL", "SKIP": "skip", "INFO": "--  "}[
            self.status
        ]


@dataclass
class Report:
    """Everything the run found."""

    results: list[Result] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)

    def add(self, name: str, status: str, detail: str = "", output: str = "") -> Result:
        """Record a result and echo it as it happens."""
        result = Result(name, status, detail, output)
        self.results.append(result)
        line = f"  [{result.icon}] {name}"
        if detail:
            line += f" -- {detail}"
        print(line, flush=True)
        return result

    @property
    def failed(self) -> list[Result]:
        return [r for r in self.results if r.status == "FAIL"]

    @property
    def counts(self) -> dict[str, int]:
        counts = {"PASS": 0, "FAIL": 0, "SKIP": 0, "INFO": 0}
        for r in self.results:
            counts[r.status] += 1
        return counts


def run(
    *args: str, cwd: Path | None = None, env_extra: dict[str, str] | None = None
) -> tuple[int, str]:
    """Run a command, returning its status and combined output.

    Args:
        args: The command and its arguments.
        cwd: Working directory; defaults to the repo root.
        env_extra: Environment variables to add.

    Returns:
        Exit status and combined stdout+stderr. A status of -1 means the
        command timed out; -2 means it was not found.
    """
    import os  # noqa: PLC0415

    env = {**os.environ, **(env_extra or {})}
    try:
        proc = subprocess.run(  # noqa: S603
            args,
            cwd=cwd or REPO,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return -1, f"timed out after {TIMEOUT_S}s"
    except FileNotFoundError:
        return -2, f"command not found: {args[0]}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def py(*args: str, env_extra: dict[str, str] | None = None) -> tuple[int, str]:
    """Run something with the *current* interpreter.

    Using ``sys.executable`` rather than ``uv run`` keeps every check inside
    the environment this script was launched in, so the report describes one
    environment rather than two.
    """
    return run(sys.executable, *args, env_extra=env_extra)


def cclab(*args: str, config: str | None = None) -> tuple[int, str]:
    """Invoke the CLI as a module, with the dummy wiring map by default."""
    cfg = config or str(REPO / "cfg" / "dummy.txt")
    return py("-m", "cclab_rig.cli", *args, "--config", cfg)


# --------------------------------------------------------------------------
# Tier 0 -- environment
# --------------------------------------------------------------------------


def check_environment(report: Report) -> None:
    """Record what machine this is. Never fails; the facts are the point."""
    print("\nTier 0 -- environment")

    report.env = {
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_exe": sys.executable,
        "hostname": socket.gethostname(),
        "repo": str(REPO),
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }

    # WSL reports Linux but is not native Windows, and the distinction decides
    # whether the NI card is reachable at all.
    release = platform.release().lower()
    is_wsl = "microsoft" in release or "wsl" in release
    report.env["wsl"] = str(is_wsl)
    if is_wsl:
        report.add(
            "native windows",
            "INFO",
            "running under WSL -- the NI card is NOT reachable here",
        )

    for key, value in report.env.items():
        print(f"    {key:12} {value}")

    status, out = run("git", "rev-parse", "--short", "HEAD")
    commit = out.strip() if status == 0 else "unknown"
    report.env["commit"] = commit
    report.add("git commit", "INFO", commit)

    status, out = run("git", "status", "--porcelain")
    dirty = bool(out.strip())
    report.add(
        "working tree",
        "INFO",
        "dirty -- results describe uncommitted code" if dirty else "clean",
        out,
    )

    status, out = run("git", "config", "core.autocrlf")
    setting = out.strip() or "(unset)"
    report.add(
        "core.autocrlf",
        "INFO",
        f"{setting} (.gitattributes pins the fixtures regardless)",
    )

    status, out = run("uv", "--version")
    if status == 0:
        report.add("uv present", "PASS", out.strip())
    else:
        report.add("uv present", "FAIL", "uv not found on PATH", out)


# --------------------------------------------------------------------------
# Tier 1 -- the pure-Python core
# --------------------------------------------------------------------------


def check_core(report: Report, *, skip_types: bool) -> None:
    """Tests and static analysis. Identical on every platform, or it is a bug."""
    print("\nTier 1 -- core suite and static analysis")

    # No -q here: pyproject already sets addopts = "-q", and a second one
    # makes it -qq, which suppresses the "N passed" summary line entirely --
    # leaving only progress dots to report.
    status, out = py("-m", "pytest")
    # The last line is a row of progress dots; the line worth reporting is the
    # one carrying the counts.
    summary_lines = [
        line.strip()
        for line in out.splitlines()
        if "passed" in line or "failed" in line or "error" in line
    ]
    tail = summary_lines[-1] if summary_lines else out.strip()[-200:]
    report.add(
        "pytest",
        "PASS" if status == 0 else "FAIL",
        tail,
        out if status != 0 else tail,
    )

    for label, args in (
        ("ruff format --check", ("-m", "ruff", "format", "--check", ".")),
        ("ruff check", ("-m", "ruff", "check", ".")),
    ):
        status, out = py(*args)
        report.add(label, "PASS" if status == 0 else "FAIL", "", out if status else "")

    if skip_types:
        report.add("mypy", "SKIP", "--skip-types")
        report.add("pyright", "SKIP", "--skip-types")
        return

    status, out = py("-m", "mypy")
    report.add("mypy", "PASS" if status == 0 else "FAIL", "", out if status else "")

    # pyright is the second opinion, not the gate. It comes from Nix on the
    # Linux box because the PyPI package bootstraps Node and fails in a
    # sandbox; on Windows it may well install cleanly. Either way its absence
    # is information, not a failure.
    status, out = run("pyright", "--version")
    if status < 0:
        report.add(
            "pyright",
            "SKIP",
            "not installed -- try `uv tool install pyright`; not a blocker",
        )
        return
    status, out = run("pyright")
    report.add("pyright", "PASS" if status == 0 else "FAIL", "", out if status else "")


# --------------------------------------------------------------------------
# Tier 2 -- the CLI and a real session
# --------------------------------------------------------------------------


def check_cli(report: Report) -> None:
    """Every command against the dummy backend."""
    print("\nTier 2a -- CLI against cfg/dummy.txt")

    status, out = cclab("config", "show")
    wanted = ["A = 1", "B = 2", "C = 4", "D = 8", "NOT pin number"]
    missing = [w for w in wanted if w not in out]
    report.add(
        "config show + code table",
        "PASS" if status == 0 and not missing else "FAIL",
        f"missing: {missing}" if missing else "A=1 B=2 C=4 D=8, hazard stated",
        out,
    )

    status, out = cclab("config", "check")
    report.add("config check", "PASS" if status == 0 else "FAIL", out.strip(), out)

    status, out = cclab("pulse", "AC")
    report.add(
        "pulse AC",
        "PASS" if status == 0 and "pulsed AC" in out else "FAIL",
        out.strip(),
        out,
    )

    status, out = cclab("code", "5")
    ok = status == 0 and "as lines AC" in out
    report.add(
        "code 5 -> lines AC",
        "PASS" if ok else "FAIL",
        out.strip(),
        out,
    )

    # The over-reward check. gap must default to 50, not 0.
    status, out = cclab("reward", "200", "-n", "3")
    ok = status == 0 and "600.0 ms open total" in out and "gap 50.0 ms" in out
    report.add(
        "reward 200 x3 (gap must be 50)",
        "PASS" if ok else "FAIL",
        out.strip(),
        out,
    )

    status, out = cclab("joystick")
    report.add(
        "joystick",
        "PASS" if status == 0 and "position:" in out else "FAIL",
        out.strip().replace("\n", " | "),
        out,
    )

    print("\nTier 2a -- error paths must be one line, not a traceback")
    for label, args, expect in (
        ("code 99 rejected", ("code", "99"), "outside 1..15"),
        ("reward 0 rejected", ("reward", "0"), "must be positive"),
        ("pulse Z rejected", ("pulse", "Z"), "no channel labelled 'Z'"),
    ):
        status, out = cclab(*args)
        ok = status == 1 and expect in out and "Traceback" not in out
        report.add(label, "PASS" if ok else "FAIL", out.strip().split("\n")[0], out)


def check_session(report: Report) -> None:
    """Run the template, verify the session, inspect t_pulse."""
    print("\nTier 2c -- a real session, no hardware")

    with tempfile.TemporaryDirectory(prefix="cclab-selfcheck-") as tmp:
        root = Path(tmp) / "block"
        status, out = py(
            str(REPO / "templates" / "minimal_fixation.py"),
            "--dummy",
            "--trials",
            "5",
            "--root",
            str(root),
            "--config",
            str(REPO / "cfg" / "dummy.txt"),
        )
        ok = status == 0 and "5/5 trials rewarded" in out
        report.add(
            "template runs 5 trials",
            "PASS" if ok else "FAIL",
            out.strip(),
            out,
        )
        if not ok:
            return

        status, out = py("-m", "cclab_rig.cli", "session", "verify", str(root))
        report.add(
            "session verify",
            "PASS" if status == 0 else "FAIL",
            " | ".join(out.strip().splitlines()[:2]),
            out,
        )

        _check_sample_rate(report, root, out)
        _check_pulses_are_timed(report, root)


def _check_sample_rate(report: Report, root: Path, verify_out: str) -> None:
    """Compare the sample count against the Linux reference.

    This is the number most likely to differ on Windows, because the dummy
    frame loop is paced by ``time.sleep`` and Windows timer granularity has
    historically been ~15.6 ms.
    """
    samples_csv = root / "raw" / "behavior" / "samples.csv"
    if not samples_csv.is_file():
        report.add("sample count", "FAIL", "samples.csv missing")
        return

    n = sum(1 for _ in samples_csv.open(encoding="utf-8")) - 1
    reference = LINUX_REFERENCE["samples_5_trials"]
    ratio = n / reference if reference else 0.0
    detail = f"{n} samples vs {reference} on Linux ({ratio:.0%})"

    # Not a pass/fail: a low count is a real and expected Windows finding, not
    # a broken library. Flagging it as FAIL would train someone to ignore it.
    status = "INFO" if ratio < LOW_SAMPLE_RATIO else "PASS"
    if status == "INFO":
        detail += " -- LOW: likely coarse timer granularity, see the sleep test"
    report.add("sample count", status, detail, verify_out)


def _check_pulses_are_timed(report: Report, root: Path) -> None:
    """Every row naming a pulse must carry a measured t_pulse.

    An empty t_pulse claims a TTL that cannot be aligned to the neural clock.
    This is the defect the verifier was built for, checked here directly so
    the report carries the actual sync-error numbers.
    """
    import csv  # noqa: PLC0415

    events = root / "raw" / "behavior" / "events.csv"
    if not events.is_file():
        report.add("t_pulse present", "FAIL", "events.csv missing")
        return

    rows = list(csv.DictReader(events.read_text(encoding="utf-8").splitlines()))
    pulsed = [r for r in rows if r.get("pulse")]
    if not pulsed:
        report.add("t_pulse present", "FAIL", "no pulsed rows -- expected 5")
        return

    untimed = [r for r in pulsed if not r.get("t_pulse")]
    errors_us = [
        (float(r["t_pulse"]) - float(r["t"])) * 1e6 for r in pulsed if r.get("t_pulse")
    ]
    if untimed:
        report.add(
            "t_pulse present",
            "FAIL",
            f"{len(untimed)} of {len(pulsed)} pulsed rows have no t_pulse",
        )
        return

    lo, hi = min(errors_us), max(errors_us)
    mean = sum(errors_us) / len(errors_us)
    report.add(
        "t_pulse present on every pulse",
        "PASS",
        f"{len(pulsed)} pulses; sync error {lo:.0f}-{hi:.0f} us (mean {mean:.0f})",
    )


# --------------------------------------------------------------------------
# Tier 2b -- timer granularity. The reason to run this on Windows.
# --------------------------------------------------------------------------


def check_timer(report: Report) -> None:
    """Measure what ``time.sleep`` actually delivers.

    The dummy frame loop asks for 1/120 s. On Linux that measured 8.35 ms.
    Windows has historically had ~15.6 ms granularity, which would deliver
    ~64 Hz instead of 120. Python 3.11+ improved this; nobody has measured it
    here, and the frame loop is the one place it matters.

    A poor result does not condemn the design -- a real rig is paced by
    ``win.flip()``, which blocks on retrace and never calls ``sleep`` -- but it
    means timing intuition built off-rig is misleading.
    """
    print("\nTier 2b -- timer granularity (the Windows question)")

    measured: dict[str, float] = {}
    for label, requested, ref_key in (
        ("120 Hz", 1 / 120, "sleep_120hz_ms"),
        ("60 Hz", 1 / 60, "sleep_60hz_ms"),
        ("1 ms", 0.001, "sleep_1ms_ms"),
    ):
        reps = 100
        t0 = perf_counter()
        for _ in range(reps):
            sleep(requested)
        actual_ms = (perf_counter() - t0) / reps * 1000
        measured[ref_key] = round(actual_ms, 3)

        reference = LINUX_REFERENCE[ref_key]
        hz = 1000 / actual_ms if actual_ms else 0
        detail = (
            f"asked {requested * 1000:.2f} ms, got {actual_ms:.2f} ms "
            f"({hz:.1f} Hz); Linux got {reference:.2f} ms"
        )
        # INFO not FAIL: this measures the platform, not the code.
        status = "INFO" if actual_ms > reference * 1.5 else "PASS"
        if status == "INFO":
            detail += "  <-- COARSE"
        report.add(f"sleep {label}", status, detail)

    report.env["timer_ms"] = json.dumps(measured)


# --------------------------------------------------------------------------
# Tier 3 -- the rig. Opt in.
# --------------------------------------------------------------------------


def check_rig(report: Report, config: str) -> None:
    """Non-destructive rig checks. Does not pulse, does not reward.

    Deliberately stops short of driving any line. Firing a TTL or opening a
    valve needs a person watching the hardware, so those stay manual steps in
    `docs/TESTING.md` tier 3c/3d rather than something a script does while
    nobody is looking.
    """
    print("\nTier 3 -- rig config and driver presence (nothing is driven)")

    status, out = py("-m", "cclab_rig.cli", "doctor", "--config", config)
    report.add(
        "doctor against the rig config",
        "PASS" if status == 0 else "FAIL",
        "",
        out,
    )
    for package in ("nidaqmx", "pylink", "psychopy"):
        present = f"present   {package}" in out
        report.add(
            f"{package} installed",
            "INFO",
            "present" if present else "absent",
        )

    status, out = cclab("config", "check", config=config)
    report.add(
        "rig config parses",
        "PASS" if status == 0 else "FAIL",
        out.strip(),
        out,
    )

    status, out = cclab("config", "show", config=config)
    # Match only the "  A = 1" rows. A substring test on " = " also
    # catches the header, which reads "bit order = order of appearance".
    table = [
        line.strip() for line in out.splitlines() if re.fullmatch(r"\s+\w+ = \d+", line)
    ]
    report.add(
        "rig event-code table",
        "INFO",
        " ".join(table) or "(none)",
        out,
    )
    print(
        "\n    >> Compare that table against what the acquisition system\n"
        "       expects BEFORE recording. Bit order follows the line's order\n"
        "       of appearance in the cfg file, not its pin number."
    )


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def write_report(report: Report, out_dir: Path) -> Path:
    """Write the markdown report and return its path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    host = report.env.get("hostname", "unknown").replace(" ", "-")
    system = report.env.get("system", "unknown")
    path = out_dir / f"selfcheck-{system}-{host}-{stamp}.md"

    counts = report.counts
    summary = (
        f"**{counts['PASS']} passed, {counts['FAIL']} failed, "
        f"{counts['SKIP']} skipped, {counts['INFO']} informational.**"
    )
    lines = [
        f"# Self-check — {system} / {host}",
        "",
        f"`{report.env.get('utc', '')}` · commit `{report.env.get('commit', '?')}`",
        "",
        summary,
        "",
        "## Environment",
        "",
        "| key | value |",
        "|---|---|",
    ]
    lines += [f"| `{k}` | `{v}` |" for k, v in report.env.items()]

    lines += ["", "## Results", "", "| | check | detail |", "|---|---|---|"]
    for r in report.results:
        detail = r.detail.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{r.status}` | {r.name} | {detail} |")

    if report.failed:
        lines += ["", "## Failures, in full", ""]
        for r in report.failed:
            lines += [
                f"### {r.name}",
                "",
                "```",
                r.output.strip() or "(no output)",
                "```",
                "",
            ]

    lines += [
        "",
        "## What to do with this",
        "",
        "Commit it and push, or paste it back. The numbers that matter most",
        "are the `sleep` measurements and the sample count — those are the",
        "Windows timing question and they are not covered by any test.",
        "",
    ]

    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    """Run the battery and write the report."""
    parser = argparse.ArgumentParser(
        description="Run the off-rig check battery and write a report."
    )
    parser.add_argument(
        "--rig",
        metavar="CONFIG",
        default=None,
        help="also run non-destructive rig checks against this cfg/*.txt",
    )
    parser.add_argument(
        "--skip-types",
        action="store_true",
        help="skip mypy and pyright (faster; they are platform-independent)",
    )
    parser.add_argument(
        "--out",
        default=str(REPO / "reports"),
        help="where to write the report (default: reports/)",
    )
    args = parser.parse_args(argv)

    print("=" * 66)
    print(" cclab-rig self-check")
    print(" docs/TESTING.md tiers 0-2, plus the timer measurement")
    print("=" * 66)

    report = Report()
    check_environment(report)
    check_core(report, skip_types=args.skip_types)
    check_cli(report)
    check_session(report)
    check_timer(report)
    if args.rig:
        check_rig(report, args.rig)

    path = write_report(report, Path(args.out))
    counts = report.counts

    print("\n" + "=" * 66)
    print(
        f" {counts['PASS']} passed · {counts['FAIL']} failed · "
        f"{counts['SKIP']} skipped · {counts['INFO']} info"
    )
    print(f" report: {path}")
    print("=" * 66)

    if report.failed:
        print("\nFailed:")
        for r in report.failed:
            print(f"  - {r.name}: {r.detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

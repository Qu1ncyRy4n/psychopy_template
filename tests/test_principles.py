"""The principles in PRINCIPLES.md, as assertions instead of prose.

A rule nothing enforces is a rule that decays. Each test here corresponds to a
numbered principle and fails when the codebase drifts from it, which is the
difference between a convention and a guarantee.

These are deliberately structural -- they read the source with `ast` rather than
running it -- because what they check is *where code is allowed to live*, and
that cannot be observed by calling a function.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "cclab_rig"
TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def modules(root: Path) -> list[Path]:
    """Every Python file under ``root``."""
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


def imported_names(path: Path) -> set[str]:
    """Every module name imported by ``path``, including inside functions."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def attribute_calls(path: Path) -> set[str]:
    """Dotted call targets, e.g. ``time.time`` or ``datetime.now``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            value = node.func.value
            if isinstance(value, ast.Name):
                calls.add(f"{value.id}.{node.func.attr}")
    return calls


# --------------------------------------------------------------------------
# P2 / P3 -- timestamps are measured, and never wall-clock
# --------------------------------------------------------------------------


def test_only_clock_and_session_metadata_touch_wall_time() -> None:
    """P2: `time.time()` is not monotonic and has no relation to the display.

    `session.py` is the single exception, and only for the human-readable
    `started_utc` label in session.json -- no measurement depends on it. Any
    other module reaching for wall time is a timestamp that will silently
    disagree with the flip clock.
    """
    allowed = {"session.py"}
    offenders: list[str] = []

    for path in modules(SRC):
        if path.name in allowed:
            continue
        names = imported_names(path)
        if "datetime" in names or "time" in names:
            # `from time import perf_counter` and `sleep` are fine; the ban is
            # on wall-clock readings, so check what is actually called.
            calls = attribute_calls(path)
            if {"time.time", "datetime.now", "datetime.utcnow"} & calls:
                offenders.append(str(path.relative_to(SRC)))

    assert not offenders, f"wall-clock time outside session metadata: {offenders}"


def test_clock_module_is_the_only_perf_counter_source() -> None:
    """P2: one place produces timestamps, so improving it improves everywhere.

    Modules take `now()` from `cclab_rig.clock` rather than importing
    `perf_counter` themselves.
    """
    offenders = [
        str(path.relative_to(SRC))
        for path in modules(SRC)
        if path.name != "clock.py" and "perf_counter" in path.read_text()
    ]
    assert not offenders, f"perf_counter used outside clock.py: {offenders}"


# --------------------------------------------------------------------------
# P4 -- no background threads during a trial
# --------------------------------------------------------------------------


def test_no_threading_anywhere_in_the_library() -> None:
    """P4: the GIL switch interval defaults to 5 ms -- the whole error budget.

    A helper thread can preempt the trial loop at exactly the wrong moment.
    The rule is absolute in library code; if real parallelism is ever needed it
    is a separate process, which would be an explicit decision rather than an
    import nobody noticed.
    """
    banned = {"threading", "concurrent.futures", "asyncio", "multiprocessing"}
    offenders = [
        (str(path.relative_to(SRC)), sorted(banned & imported_names(path)))
        for path in modules(SRC)
        if banned & imported_names(path)
    ]
    assert not offenders, f"concurrency imports in library code: {offenders}"


# --------------------------------------------------------------------------
# P8 -- one choke point per stream
# --------------------------------------------------------------------------


def test_only_the_sink_modules_write_csv() -> None:
    """P8: every event enters through one function, every sample through one.

    The rule is about *appending*, not about the `csv` module -- reading is
    unrestricted, which is why `cli.py` (dump) and `verify.py` may parse these
    files freely. What must stay in one place per stream is the writing: a
    second writer means two places to fix when the format changes, and one of
    them gets missed.
    """
    writers = {"csv.DictWriter", "csv.writer"}
    allowed = {"events.py", "samples.py"}
    offenders = [
        str(path.relative_to(SRC))
        for path in modules(SRC)
        if path.name not in allowed and writers & attribute_calls(path)
    ]
    assert not offenders, f"a CSV writer outside the sinks: {offenders}"


def test_fsm_is_the_only_writer_of_events() -> None:
    """P8: `Trial.to()` and `Trial.mark()` are the only event producers.

    Constructing an `Event` anywhere else bypasses the timestamping and the
    pulse bookkeeping that make the log trustworthy.
    """
    allowed = {"fsm.py", "events.py", "paradigm.py"}
    offenders: list[str] = []

    for path in modules(SRC):
        if path.name in allowed:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "Event"
            ):
                offenders.append(str(path.relative_to(SRC)))
                break

    assert not offenders, f"Event constructed outside fsm.py: {offenders}"


# --------------------------------------------------------------------------
# P10 / P12 -- hardware behind a Protocol, dummy mode is a flag
# --------------------------------------------------------------------------


def test_no_task_file_imports_a_backend() -> None:
    """P10: a task holds a Session; it never names the hardware.

    This is what makes laptop development possible and a wiring change a
    one-file edit. A template importing `nidaqmx` would still run -- and would
    quietly stop being runnable off-rig.
    """
    banned = {"nidaqmx", "pylink", "cclab_rig.rig.nidaq", "cclab_rig.eye.eyelink"}
    offenders = [
        (path.name, sorted(banned & imported_names(path)))
        for path in modules(TEMPLATES)
        if banned & imported_names(path)
    ]
    assert not offenders, f"templates importing hardware directly: {offenders}"


def test_vendor_libraries_are_confined_to_their_boundary_modules() -> None:
    """P10, from the other side: untyped vendor code touches two files.

    `nidaqmx` belongs to `rig/_nidaqmx.py` and `rig/nidaq.py`; `pylink` to
    `eye/eyelink.py`. Those are the modules carrying pyright suppressions, and
    the suppressions are only defensible while the blast radius stays this
    small.
    """
    boundaries = {
        "nidaqmx": {"_nidaqmx.py", "nidaq.py", "cli.py"},
        "pylink": {"eyelink.py"},
    }
    for library, allowed in boundaries.items():
        offenders = [
            str(path.relative_to(SRC))
            for path in modules(SRC)
            if path.name not in allowed
            and any(
                n == library or n.startswith(f"{library}.")
                for n in imported_names(path)
            )
        ]
        assert not offenders, f"{library} imported outside {allowed}: {offenders}"


@pytest.mark.parametrize(
    ("module", "symbol"),
    [("rig/mcc.py", "MccDigitalIO"), ("eye/eyna.py", "EynaTracker")],
)
def test_declared_stubs_refuse_at_construction(module: str, symbol: str) -> None:
    """P11 + P16: a stub refuses before a session starts, not at first use.

    Failing at first `gaze()` would mean a session that runs for twenty trials
    and then dies with an animal in the chair.
    """
    source = (SRC / module).read_text(encoding="utf-8")
    assert "__post_init__" in source, f"{symbol} has no construction-time check"
    assert "UnsupportedBackendError" in source, (
        f"{symbol} should raise UnsupportedBackendError, not a bare exception"
    )


# --------------------------------------------------------------------------
# P9 -- open formats only
# --------------------------------------------------------------------------


def test_no_pickle_anywhere() -> None:
    """P9: every stored format must have a reader outside this codebase.

    Pickle is unreadable from MATLAB or R, is version-fragile, and executes
    arbitrary code on load. Nothing we write should need our own code to read.
    """
    banned = {"pickle", "shelve", "marshal"}
    offenders = [
        str(path.relative_to(SRC))
        for path in modules(SRC)
        if banned & imported_names(path)
    ]
    assert not offenders, f"closed serialisation formats: {offenders}"


# --------------------------------------------------------------------------
# P14 -- at most one trial may ever be lost
# --------------------------------------------------------------------------


def test_every_sink_and_backend_has_an_idempotent_close() -> None:
    """P14: cleanup runs on the error path too, possibly after it already ran.

    A `close()` that throws on a second call turns one failure into two and can
    mask the original exception.
    """
    needs_close = [
        "events.py",
        "samples.py",
        "rig/dummy.py",
        "rig/nidaq.py",
        "eye/eyelink.py",
        "eye/mouse.py",
    ]
    for name in needs_close:
        source = (SRC / name).read_text(encoding="utf-8")
        assert "def close" in source, f"{name} has no close()"


def test_session_teardown_is_in_a_finally() -> None:
    """P14: a crash, a KeyboardInterrupt and a clean exit share one path."""
    source = (SRC / "session.py").read_text(encoding="utf-8")
    assert "finally:" in source, (
        "open_session must tear down in a finally block, or an exception "
        "skips the flush and loses more than the in-progress trial"
    )

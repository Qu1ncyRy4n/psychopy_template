"""``cclab`` -- the command line over the library.

Every command here is a thin adapter: it parses arguments, calls the API, and
prints. None contains logic of its own, so nothing can be true of the CLI that
is not true of the library.

The point of ``pulse``, ``code``, ``reward`` and ``joystick`` existing as
commands is that hardware becomes debuggable without writing a task. That is
what makes a booked rig day productive, and -- under ``cfg/dummy.txt`` -- it is
what lets an agent or a CI job verify behaviour headlessly, since every one of
them runs on a laptop and prints what it would have done.

``config show`` printing the event-code table is how the bit-order hazard gets
caught by a person before it silently corrupts a session: bit position follows
a line's order of appearance in the config file, not its pin number.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from cclab_rig import __version__
from cclab_rig.errors import CclabRigError
from cclab_rig.rig.codes import LineWordCodes
from cclab_rig.rig.config import ENV_VAR, RigConfig, load_rig_config
from cclab_rig.rig.dummy import DummyDigitalIO
from cclab_rig.types import DEFAULT_GAP_MS, DEFAULT_MARGIN_MS, EventCode, Millis
from cclab_rig.verify import verify_session

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Sequence

    from cclab_rig.rig.base import DigitalIO

__all__ = ["main"]

_OK = 0
_FAILED = 1


def _open_rig(config: RigConfig) -> DigitalIO:
    """Build a backend for ``config``.

    Args:
        config: The parsed wiring map.

    Returns:
        A dummy backend for a ``none`` config, otherwise the real one.

    Raises:
        CclabRigError: If the backend cannot be opened.
    """
    if config.device == "none":
        return DummyDigitalIO(config)
    from cclab_rig.rig.nidaq import NiDigitalIO  # noqa: PLC0415

    return NiDigitalIO(config)


def _cmd_config_show(args: argparse.Namespace) -> int:
    """Print the parsed wiring map and the resulting event-code table."""
    config = load_rig_config(args.config)
    print(f"config: {config.path}")
    print(f"device: {config.device}")
    print()
    print(f"{'label':<7}{'kind':<11}{'channel':<16}calibration")
    for channel in config.channels.values():
        calib = " ".join(f"{v:g}" for v in channel.calib) or "-"
        print(
            f"{channel.label:<7}{channel.kind:<11}{channel.channel or '-':<16}{calib}"
        )

    table = config.code_table()
    print()
    print("event-code table (bit order = order of appearance in the file,")
    print("NOT pin number -- reordering the config renumbers every code):")
    for label, bit in table.items():
        print(f"  {label} = {bit}")
    if table:
        print(f"  representable codes: 1..{(1 << len(table)) - 1}")
    return _OK


def _cmd_config_check(args: argparse.Namespace) -> int:
    """Validate a wiring map, exiting nonzero on any problem."""
    config = load_rig_config(args.config)
    _ = config.device  # raises on a mixed-device file
    digout = config.of_kind("digout")
    if not digout:
        print(f"{config.path}: no digout lines; nothing can be pulsed", file=sys.stderr)
        return _FAILED

    for channel in config.of_kind("joystick"):
        expected_calib = 2
        if channel.calib and len(channel.calib) != expected_calib:
            print(
                f"{config.path}: joystick {channel.label} has "
                f"{len(channel.calib)} calibration value(s), expected 2 or 0",
                file=sys.stderr,
            )
            return _FAILED

    print(f"{config.path}: ok ({len(digout)} digout, device={config.device})")
    return _OK


def _cmd_pulse(args: argparse.Namespace) -> int:
    """Fire a TTL on one or more lines."""
    config = load_rig_config(args.config)
    rig = _open_rig(config)
    try:
        lines = config.lines(args.lines)
        t = rig.pulse(lines, Millis(args.width_ms))
        print(f"pulsed {lines} for {args.width_ms} ms (returned at t={t:.6f})")
    finally:
        rig.close()
    return _OK


def _cmd_code(args: argparse.Namespace) -> int:
    """Emit an integer event code through the configured route."""
    config = load_rig_config(args.config)
    rig = _open_rig(config)
    try:
        emitter = LineWordCodes(rig, config)
        t = emitter.emit(EventCode(args.code))
        labels = [label for label, bit in emitter.table.items() if args.code & bit]
        print(
            f"emitted code {args.code} as lines {''.join(labels)} "
            f"(max {emitter.max_code}, returned at t={t:.6f})"
        )
    finally:
        rig.close()
    return _OK


def _cmd_reward(args: argparse.Namespace) -> int:
    """Deliver juice."""
    config = load_rig_config(args.config)
    rig = _open_rig(config)
    try:
        t = rig.reward(
            Millis(args.msec),
            args.n,
            Millis(args.gap_ms),
            Millis(args.margin_ms),
        )
        total = args.msec * args.n
        print(
            f"delivered {args.msec} ms x{args.n} "
            f"(gap {args.gap_ms} ms, {total} ms open total, t={t:.6f})"
        )
    finally:
        rig.close()
    return _OK


def _cmd_joystick(args: argparse.Namespace) -> int:
    """Read the joystick once."""
    config = load_rig_config(args.config)
    rig = _open_rig(config)
    try:
        volts = rig.joystick_volts()
        pos = rig.joystick()
        print(f"position: h={pos.h:+d} v={pos.v:+d}")
        print(f"volts:    {', '.join(f'{v:.4f}' for v in volts) or '-'}")
    finally:
        rig.close()
    return _OK


def _cmd_doctor(args: argparse.Namespace) -> int:
    """Report the environment, before anything depends on it."""
    import importlib.util  # noqa: PLC0415

    print(f"cclab-rig {__version__}")
    print(f"python    {sys.version.split()[0]}")
    # Report the environment, not the flag: someone running `doctor` wants to
    # know what a *later* command with no --config would pick up.
    env_value = os.environ.get(ENV_VAR)
    print(f"{ENV_VAR}={env_value or '(unset)'}")
    if args.config:
        print(f"--config  {Path(args.config).as_posix()}")
    print()

    for package in ("nidaqmx", "pylink", "psychopy", "pyarrow", "beartype"):
        found = importlib.util.find_spec(package) is not None
        print(f"  {'present' if found else 'absent ':<9} {package}")

    print()
    try:
        config = load_rig_config(args.config)
    except CclabRigError as exc:
        print(f"rig config: NOT LOADED -- {exc}")
        return _OK if args.off_rig else _FAILED

    print(f"rig config: {config.path} (device={config.device})")
    print(f"  digout   {len(config.of_kind('digout'))}")
    print(f"  joystick {len(config.of_kind('joystick'))}")
    return _OK


def _cmd_dump(args: argparse.Namespace) -> int:
    """Print a written data file, for people who would rather not learn duckdb."""
    path = Path(args.path)
    if not path.is_file():
        print(f"no such file: {path}", file=sys.stderr)
        return _FAILED

    if path.suffix == ".json":
        print(json.dumps(json.loads(path.read_text(encoding="utf-8")), indent=2))
        return _OK

    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    if not rows:
        print("(no rows)")
        return _OK

    limited = rows[: args.limit] if args.limit else rows
    headers = list(limited[0])
    widths = [max(len(h), *(len(r.get(h, "")) for r in limited)) for h in headers]
    print("  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)))
    for row in limited:
        print(
            "  ".join(
                row.get(h, "").ljust(w) for h, w in zip(headers, widths, strict=True)
            )
        )
    if args.limit and len(rows) > args.limit:
        print(f"... {len(rows) - args.limit} more row(s)")
    return _OK


def _cmd_session_verify(args: argparse.Namespace) -> int:
    """Check a written session against the data contract."""
    report = verify_session(Path(args.root))

    print(f"session: {report.root}")
    print(
        f"  {report.n_trials} trial(s), {report.n_events} event(s), "
        f"{report.n_samples} sample(s)"
    )

    if not report.problems:
        print("ok")
        return _OK

    print()
    # Fatal problems go to stderr so a pipeline can separate them, but stdout
    # must be flushed first or the two streams interleave and the report reads
    # bottom-up in a terminal.
    sys.stdout.flush()
    for problem in report.problems:
        label = "FAIL" if problem.fatal else "warn"
        stream = sys.stderr if problem.fatal else sys.stdout
        print(f"  {label}  {problem.where}: {problem.what}", file=stream)

    # Warnings are not failures by default. A real session is expensive, and
    # conflating "imperfect" with "unusable" would push someone to ignore the
    # tool entirely. --strict is there for CI, where the trade is reversed.
    failed = not report.ok or (args.strict and report.problems)
    return _FAILED if failed else _OK


def _build_parser() -> argparse.ArgumentParser:
    """Assemble the argument parser."""
    parser = argparse.ArgumentParser(
        prog="cclab",
        description="Rig control and data inspection for the Cognitive Control Lab.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    def with_config(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument(
            "--config",
            default=None,
            help=f"rig config path (default: ${ENV_VAR}, then cfg/rig-right.txt)",
        )
        return p

    config_cmd = sub.add_parser("config", help="inspect or validate a wiring map")
    config_sub = config_cmd.add_subparsers(dest="config_command", required=True)
    with_config(config_sub.add_parser("show", help="print the map and code table"))
    with_config(config_sub.add_parser("check", help="validate; nonzero on problems"))

    pulse = with_config(sub.add_parser("pulse", help="fire a TTL"))
    pulse.add_argument("lines", help="BNC labels, e.g. A or AC")
    pulse.add_argument("--width-ms", type=float, default=1.0)

    code = with_config(sub.add_parser("code", help="emit an integer event code"))
    code.add_argument("code", type=int)

    reward = with_config(sub.add_parser("reward", help="deliver juice"))
    reward.add_argument("msec", type=float, help="valve-open time per delivery")
    reward.add_argument("-n", type=int, default=1)
    reward.add_argument("--gap-ms", type=float, default=float(DEFAULT_GAP_MS))
    reward.add_argument("--margin-ms", type=float, default=float(DEFAULT_MARGIN_MS))

    with_config(sub.add_parser("joystick", help="read the joystick once"))

    doctor = with_config(sub.add_parser("doctor", help="report the environment"))
    doctor.add_argument(
        "--off-rig",
        action="store_true",
        help="do not fail when the rig config is unavailable",
    )

    dump = sub.add_parser("dump", help="print a CSV or JSON data file")
    dump.add_argument("path")
    dump.add_argument("--limit", type=int, default=20, help="0 for all rows")

    session_cmd = sub.add_parser("session", help="inspect a written session")
    session_sub = session_cmd.add_subparsers(dest="session_command", required=True)
    verify = session_sub.add_parser(
        "verify", help="check a session against the data contract"
    )
    verify.add_argument("root", help="the task block directory, containing raw/")
    verify.add_argument(
        "--strict",
        action="store_true",
        help="treat warnings as failures too",
    )

    return parser


_COMMANDS = {
    ("config", "show"): _cmd_config_show,
    ("config", "check"): _cmd_config_check,
    ("pulse", None): _cmd_pulse,
    ("code", None): _cmd_code,
    ("reward", None): _cmd_reward,
    ("joystick", None): _cmd_joystick,
    ("doctor", None): _cmd_doctor,
    ("dump", None): _cmd_dump,
    ("session", "verify"): _cmd_session_verify,
}


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI.

    Args:
        argv: Arguments, or None to read ``sys.argv``.

    Returns:
        A process exit status. Every :class:`CclabRigError` becomes a message
        on stderr and a nonzero status rather than a traceback: the audience
        for this is someone at a rig, and a stack trace is not an instruction.
    """
    args = _build_parser().parse_args(argv)
    # Each group's sub-parser stores its choice under `<group>_command`, so the
    # lookup is derived rather than enumerated. Hard-coding one group's
    # attribute here is what made `session verify` a KeyError rather than a
    # command.
    sub = getattr(args, f"{args.command}_command", None)
    handler = _COMMANDS[args.command, sub]
    try:
        return handler(args)
    except (CclabRigError, ValueError) as exc:
        # ValueError as well as our own hierarchy: the API raises it for an
        # out-of-range event code or a non-positive reward, which at a command
        # line is bad input, not a bug. Both become one line on stderr.
        print(f"error: {exc}", file=sys.stderr)
        return _FAILED
    except KeyboardInterrupt:  # pragma: no cover - interactive only
        print("interrupted", file=sys.stderr)
        return _FAILED


if __name__ == "__main__":  # pragma: no cover - module entry point
    sys.exit(main())

"""CLI usage tests.

Everything here runs headless against ``cfg/dummy.txt``, which is the property
that makes the CLI useful to an agent or a CI job as well as to a person at a
rig: every command exercises the real code path and prints what it would have
done to the hardware.

The commands are thin adapters, so these tests assert on *output and exit
status* rather than on internals. If a command grows logic of its own, that is
a design problem, not a gap in this file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cclab_rig.cli import main

FIXTURES = Path(__file__).parent / "fixtures" / "cfg"
DUMMY = str(FIXTURES / "dummy.txt")
RIG_RIGHT = str(FIXTURES / "rig-right.txt")


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    """Run the CLI and capture everything it produced."""
    status = main(argv)
    captured = capsys.readouterr()
    return status, captured.out, captured.err


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------


def test_config_show_lists_every_channel(capsys: pytest.CaptureFixture[str]) -> None:
    status, out, _ = run(capsys, "config", "show", "--config", DUMMY)
    assert status == 0
    for label in ("j", "A", "B", "C", "D", "H", "V"):
        assert f"\n{label} " in out or out.startswith(f"{label} ")
    assert "device: none" in out


def test_config_show_prints_the_code_table_with_its_warning(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The bit-order hazard must be visible to a person before a recording.

    Bit position follows order of appearance in the file, not pin number, so
    reordering the config silently renumbers every event code. Printing the
    resolved table is how that gets caught.
    """
    status, out, _ = run(capsys, "config", "show", "--config", RIG_RIGHT)
    assert status == 0
    assert "A = 1" in out
    assert "B = 2" in out
    assert "C = 4" in out
    assert "D = 8" in out
    assert "representable codes: 1..15" in out
    assert "NOT pin number" in out, "the hazard is stated, not just implied"


def test_config_check_passes_on_every_real_wiring_map(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in ("dummy.txt", "rig-left.txt", "rig-right.txt", "mcc.txt"):
        status, out, _ = run(
            capsys, "config", "check", "--config", str(FIXTURES / name)
        )
        assert status == 0, f"{name} failed to validate"
        assert ": ok (" in out


def test_config_check_rejects_a_mixed_device_file(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """cclabInitDIO.m refuses this too; we refuse it at startup (P16)."""
    bad = tmp_path / "mixed.txt"
    bad.write_text("A\tdigout\tni\tport0/line4\nB\tdigout\tnone\tport0/line3\n")
    status, _, err = run(capsys, "config", "check", "--config", str(bad))
    assert status == 1
    assert "cannot mix device types" in err


def test_a_missing_config_is_a_message_not_a_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The audience is someone at a rig. A stack trace is not an instruction."""
    status, _, err = run(capsys, "config", "show", "--config", "/nope/missing.txt")
    assert status == 1
    assert err.startswith("error: ")
    assert "Traceback" not in err
    assert "CCLAB_RIG_CONFIG" in err, "the message names the fix"


# --------------------------------------------------------------------------
# Hardware commands, against the dummy backend
# --------------------------------------------------------------------------


def test_pulse_reports_the_lines_and_width(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, out, _ = run(capsys, "pulse", "AC", "--config", DUMMY)
    assert status == 0
    assert "pulsed AC" in out


def test_pulse_rejects_a_line_that_is_not_configured(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, _, err = run(capsys, "pulse", "Z", "--config", DUMMY)
    assert status == 1
    assert "no channel labelled 'Z'" in err


def test_pulse_rejects_a_non_digout_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`j` is the reward line. Pulsing it would be a wiring mistake."""
    status, _, err = run(capsys, "pulse", "j", "--config", DUMMY)
    assert status == 1
    assert "not digout" in err


@pytest.mark.parametrize(
    ("code", "lines"),
    [(1, "A"), (2, "B"), (4, "C"), (5, "AC"), (15, "ABCD")],
)
def test_code_maps_to_the_expected_lines(
    capsys: pytest.CaptureFixture[str], code: int, lines: str
) -> None:
    """The bitmask, end to end through the CLI."""
    status, out, _ = run(capsys, "code", str(code), "--config", DUMMY)
    assert status == 0
    assert f"emitted code {code} as lines {lines}" in out


def test_out_of_range_code_says_the_range(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, _, err = run(capsys, "code", "99", "--config", DUMMY)
    assert status == 1
    assert "outside 1..15" in err
    assert "Traceback" not in err


def test_reward_reports_total_open_time(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Total valve-open time is volume; showing it makes an over-reward obvious."""
    status, out, _ = run(capsys, "reward", "200", "-n", "3", "--config", DUMMY)
    assert status == 0
    assert "600.0 ms open total" in out
    assert "gap 50.0 ms" in out, "the default gap is 50, matching cclabReward"


def test_non_positive_reward_is_rejected(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, _, err = run(capsys, "reward", "0", "--config", DUMMY)
    assert status == 1
    assert "must be positive" in err


def test_joystick_prints_position_and_volts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, out, _ = run(capsys, "joystick", "--config", DUMMY)
    assert status == 0
    assert "position:" in out
    assert "volts:" in out


# --------------------------------------------------------------------------
# doctor and dump
# --------------------------------------------------------------------------


def test_doctor_reports_packages_and_config(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, out, _ = run(capsys, "doctor", "--off-rig", "--config", DUMMY)
    assert status == 0
    assert "cclab-rig" in out
    for package in ("nidaqmx", "pylink", "psychopy"):
        assert package in out
    assert "device=none" in out


def test_doctor_off_rig_tolerates_a_missing_config(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Off-rig the config is legitimately absent; on-rig it is a blocker."""
    ok, _, _ = run(capsys, "doctor", "--off-rig", "--config", "/nope/x.txt")
    assert ok == 0

    failed, _, _ = run(capsys, "doctor", "--config", "/nope/x.txt")
    assert failed == 1


def test_dump_renders_a_csv(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    path = tmp_path / "events.csv"
    path.write_text("trial,t\n0,1.5\n1,2.5\n")
    status, out, _ = run(capsys, "dump", str(path))
    assert status == 0
    assert "trial" in out
    assert "1.5" in out


def test_dump_limits_rows_and_says_so(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "samples.csv"
    rows = "\n".join(f"{i},{i / 1000:.3f}" for i in range(100))
    path.write_text(f"trial,t\n{rows}\n")
    status, out, _ = run(capsys, "dump", str(path), "--limit", "5")
    assert status == 0
    assert "95 more row(s)" in out


def test_dump_pretty_prints_json(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "session.json"
    path.write_text('{"subject":"isaac","task":"freeview"}')
    status, out, _ = run(capsys, "dump", str(path))
    assert status == 0
    assert '"subject": "isaac"' in out


def test_dump_of_a_missing_file_fails_cleanly(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status, _, err = run(capsys, "dump", "/nope/missing.csv")
    assert status == 1
    assert "no such file" in err

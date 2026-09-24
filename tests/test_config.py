"""Rig config parser, exercised against the lab's real wiring maps.

The fixtures in ``tests/fixtures/cfg/`` are byte copies of
``archive-ref/cclab-matlab-tools/cfg/``. They are vendored rather than read
from that checkout so the suite runs anywhere, and pinned on purpose: if
upstream changes a wiring map we want a failing test, not a silent difference.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cclab_rig.errors import RigConfigError
from cclab_rig.rig.config import RigConfig, parse_rig_config

FIXTURES = Path(__file__).parent / "fixtures" / "cfg"


def load(name: str) -> RigConfig:
    return parse_rig_config((FIXTURES / name).read_text(), source=FIXTURES / name)


# --------------------------------------------------------------------------
# The real files must parse. Each assertion below is a fact about the rig,
# not a fact about the parser.
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["rig-right.txt", "rig-left.txt", "dummy.txt", "mcc.txt"]
)
def test_real_configs_parse(name: str) -> None:
    cfg = load(name)
    assert cfg.channels, f"{name} parsed to an empty config"


def test_rig_right_shape() -> None:
    """rig-right has one joystick axis, calibrated -- not two, as SPEC.md said."""
    cfg = load("rig-right.txt")
    assert list(cfg.channels) == ["j", "A", "B", "C", "D", "H"]
    assert cfg["A"].channel == "port0/line4"
    assert cfg["A"].kind == "digout"

    joysticks = cfg.of_kind("joystick")
    assert len(joysticks) == 1
    assert joysticks[0].label == "H"
    assert joysticks[0].calib == (3.8, 1.2)


def test_reward_line_has_no_channel() -> None:
    """ao0 is hardcoded in cclabInitDIO.m, not configured."""
    cfg = load("rig-right.txt")
    assert cfg["j"].kind == "reward"
    assert cfg["j"].channel is None


def test_dummy_joysticks_have_no_calibration() -> None:
    """Calibration cannot be required: the real dummy.txt omits it entirely."""
    cfg = load("dummy.txt")
    joysticks = cfg.of_kind("joystick")
    assert [j.label for j in joysticks] == ["H", "V"]
    assert all(j.calib == () for j in joysticks)
    assert cfg.device == "none"
    assert all(c.is_dummy for c in cfg.channels.values())


def test_mcc_digout_needs_no_channel() -> None:
    """MCC configures the port globally, so its digout lines carry no channel."""
    cfg = load("mcc.txt")
    assert cfg["A"].kind == "digout"
    assert cfg["A"].channel is None
    assert cfg["V"].calib == (3.8, 1.2)
    assert cfg.device == "mcc"


# --------------------------------------------------------------------------
# The bit-order hazard. This is the test that matters most in this file.
# --------------------------------------------------------------------------


def test_code_table_follows_file_order() -> None:
    """Bit order follows cclabInitDIO.m:125, 'First channel is lowest bit'."""
    cfg = load("rig-right.txt")
    assert cfg.code_table() == {"A": 1, "B": 2, "C": 4, "D": 8}


def test_reordering_the_config_silently_renumbers_codes() -> None:
    """The hazard, asserted.

    Bit position follows order of appearance, not pin number. Swapping two
    lines in the file changes every event code, with nothing to warn you --
    which is why session.json records the resolved table and `cclab config
    show` prints it.
    """
    swapped = parse_rig_config(
        "j\treward\tni\t\n"
        "C\tdigout\tni\tport0/line5\n"  # C now first
        "A\tdigout\tni\tport0/line4\n"
        "B\tdigout\tni\tport0/line3\n"
        "D\tdigout\tni\tport0/line7\n",
        source="swapped.txt",
    )
    assert swapped.code_table() == {"C": 1, "A": 2, "B": 4, "D": 8}
    assert swapped.code_table() != load("rig-right.txt").code_table()
    # The pins are identical; only the ordering moved.
    assert swapped["A"].channel == "port0/line4"


# --------------------------------------------------------------------------
# Malformed input fails loudly, with file:line (P16).
# --------------------------------------------------------------------------


def test_unknown_kind_names_the_line() -> None:
    with pytest.raises(RigConfigError, match=r"bad\.txt:2: unknown kind 'wat'"):
        parse_rig_config(
            "A\tdigout\tni\tport0/line4\nB\twat\tni\tport0/line3\n", source="bad.txt"
        )


def test_unknown_device_names_the_line() -> None:
    with pytest.raises(RigConfigError, match=r"unknown device 'usb'"):
        parse_rig_config("A\tdigout\tusb\tport0/line4\n", source="bad.txt")


def test_duplicate_label_rejected() -> None:
    with pytest.raises(RigConfigError, match=r"duplicate label 'A'"):
        parse_rig_config(
            "A\tdigout\tni\tport0/line4\nA\tdigout\tni\tport0/line3\n",
            source="bad.txt",
        )


def test_ni_digout_without_channel_rejected() -> None:
    with pytest.raises(RigConfigError, match=r"needs a channel"):
        parse_rig_config("A\tdigout\tni\n", source="bad.txt")


def test_non_numeric_calibration_rejected() -> None:
    with pytest.raises(RigConfigError, match=r"must be numbers"):
        parse_rig_config("H\tjoystick\tni\tai0\thigh\tlow\n", source="bad.txt")


def test_empty_config_rejected() -> None:
    with pytest.raises(RigConfigError, match=r"no channels defined"):
        parse_rig_config("# only a comment\n\n", source="bad.txt")


def test_mixed_devices_rejected_like_matlab() -> None:
    """cclabInitDIO.m: 'Cannot mix ni and none type io ports'."""
    cfg = parse_rig_config(
        "A\tdigout\tni\tport0/line4\nB\tdigout\tnone\tport0/line3\n",
        source="mixed.txt",
    )
    with pytest.raises(RigConfigError, match=r"cannot mix device types"):
        _ = cfg.device


# --------------------------------------------------------------------------
# Lookup and validation helpers.
# --------------------------------------------------------------------------


def test_missing_label_lists_what_is_present() -> None:
    cfg = load("rig-right.txt")
    with pytest.raises(RigConfigError, match=r"Known: j, A, B, C, D, H"):
        _ = cfg["Z"]


def test_require_names_every_missing_label() -> None:
    cfg = load("rig-right.txt")
    with pytest.raises(RigConfigError, match=r"missing required channel\(s\) X, Y"):
        cfg.require("A", "X", "Y")


def test_lines_builds_a_validated_set() -> None:
    cfg = load("rig-right.txt")
    assert str(cfg.lines("AC")) == "AC"
    assert str(cfg.lines("CA")) == "AC", "order is normalised"


def test_lines_rejects_a_non_digout_line() -> None:
    cfg = load("rig-right.txt")
    with pytest.raises(RigConfigError, match=r"not digout"):
        cfg.lines("j")


def test_comments_and_blank_lines_ignored() -> None:
    cfg = parse_rig_config(
        "# wiring for the left rig\n\nA\tdigout\tni\tport0/line4   # sync to neural\n",
        source="commented.txt",
    )
    assert list(cfg.channels) == ["A"]


# --------------------------------------------------------------------------
# Cross-platform input
# --------------------------------------------------------------------------


def test_crlf_line_endings_parse_identically() -> None:
    r"""A config edited on Windows arrives with CRLF.

    Notepad, a Git checkout with core.autocrlf=true, or a file copied off the
    rig can all deliver \\r\\n. The parser strips per line so this works, but it
    works by accident unless something pins it -- and the failure mode would be
    a trailing \\r inside a channel name, which reads as "no channel labelled
    'ai0\\r'" and sends someone hunting through the wrong file.
    """
    body = (
        "j\treward\tni\t\nA\tdigout\tni\tport0/line4\nH\tjoystick\tni\tai0\t3.8\t1.2\n"
    )
    unix = parse_rig_config(body, source="unix.txt")
    windows = parse_rig_config(body.replace("\n", "\r\n"), source="win.txt")

    assert list(unix.channels) == list(windows.channels)
    assert unix["A"].channel == windows["A"].channel == "port0/line4"
    assert unix["H"].calib == windows["H"].calib == (3.8, 1.2)
    assert unix.code_table() == windows.code_table()

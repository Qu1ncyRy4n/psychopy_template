"""Reward waveform and joystick thresholding, against cclab-matlab-tools.

Both are ports of MATLAB whose behaviour is load-bearing and easy to get
subtly wrong. The reward default in particular: ``cclabReward(msec, n=1,
gap=50)`` -- an earlier draft of this library assumed a zero gap, which would
have poured ``n`` deliveries as one unbroken volume.
"""

from __future__ import annotations

import pytest

from cclab_rig.rig.base import reward_waveform
from cclab_rig.rig.config import parse_rig_config
from cclab_rig.types import DEFAULT_GAP_MS, DEFAULT_MARGIN_MS, Millis, Volts

RATE = 5000.0


# --------------------------------------------------------------------------
# Reward waveform
# --------------------------------------------------------------------------


def test_single_reward_is_margin_pulse_margin() -> None:
    """The basic shape: 50 ms of 0 V, the delivery, 50 ms of 0 V."""
    w = reward_waveform(Millis(200.0), rate_hz=RATE)
    n_margin = int(50.0 / 1000.0 * RATE)  # 250
    n_reward = int(200.0 / 1000.0 * RATE)  # 1000

    assert len(w) == 2 * n_margin + n_reward
    assert w[:n_margin] == [0.0] * n_margin
    assert w[n_margin : n_margin + n_reward] == [1.0] * n_reward
    assert w[-n_margin:] == [0.0] * n_margin


def test_valve_open_time_is_volume() -> None:
    """Msec is valve-open duration, so twice the time is twice the samples."""
    short = reward_waveform(Millis(100.0), rate_hz=RATE)
    long = reward_waveform(Millis(200.0), rate_hz=RATE)
    assert sum(long) == 2 * sum(short)


def test_repeats_are_separated_by_the_gap() -> None:
    """N blocks of ones with n-1 gaps of zeros between them."""
    w = reward_waveform(Millis(100.0), n=3, gap_ms=Millis(50.0), rate_hz=RATE)
    n_margin, n_reward, n_gap = 250, 500, 250

    assert len(w) == 2 * n_margin + 3 * n_reward + 2 * n_gap
    assert sum(w) == 3 * n_reward, "three deliveries' worth of open valve"

    # The gap between delivery one and two really is silent.
    first_gap = w[n_margin + n_reward : n_margin + n_reward + n_gap]
    assert first_gap == [0.0] * n_gap


def test_default_gap_is_fifty_not_zero() -> None:
    """The bug this file exists to prevent.

    cclabReward's signature is `cclabReward(msec, n=1, gap=50)`. With a zero
    gap the three deliveries below would merge into one unbroken pour, and the
    animal would receive a single triple-volume reward with no way to tell from
    the event log.
    """
    assert DEFAULT_GAP_MS == 50.0
    assert DEFAULT_MARGIN_MS == 50.0

    defaulted = reward_waveform(Millis(100.0), n=3, rate_hz=RATE)
    merged = reward_waveform(
        Millis(100.0), n=3, gap_ms=Millis(0.001), margin_ms=Millis(50.0), rate_hz=RATE
    )
    assert len(defaulted) > len(merged)

    # With the real default there are three separate runs of ones.
    runs = _count_runs_of_ones(defaulted)
    assert runs == 3
    assert _count_runs_of_ones(merged) == 1, "a vanishing gap merges the deliveries"


def test_padding_is_symmetric_unlike_the_matlab() -> None:
    """We do not reproduce cclabReward's trailing off-by-one.

    There, `s(1:nmargin)=0` zeroes nmargin samples but
    `s(end-nmargin:end)=0` zeroes nmargin+1. At 5 kHz that is 0.2 ms of extra
    silence after the valve has closed -- harmless, but no reason to copy.
    """
    w = reward_waveform(Millis(100.0), rate_hz=RATE)
    n_margin = 250
    assert w[:n_margin] == w[-n_margin:]
    assert w[n_margin] == 1.0, "delivery starts immediately after the pad"
    assert w[-n_margin - 1] == 1.0, "and ends immediately before it"


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"msec": Millis(0.0)}, "duration must be positive"),
        ({"msec": Millis(-1.0)}, "duration must be positive"),
        ({"msec": Millis(100.0), "n": 0}, "at least 1"),
        ({"msec": Millis(100.0), "gap_ms": Millis(0.0)}, "must be positive"),
        ({"msec": Millis(100.0), "margin_ms": Millis(0.0)}, "must be positive"),
    ],
)
def test_invalid_parameters_rejected(kwargs: dict[str, object], match: str) -> None:
    """CclabReward validates x > 0 on every argument; so do we."""
    with pytest.raises(ValueError, match=match):
        reward_waveform(**kwargs)  # type: ignore[arg-type]


def _count_runs_of_ones(samples: list[float]) -> int:
    runs, prev = 0, 0.0
    for s in samples:
        if s == 1.0 and prev != 1.0:
            runs += 1
        prev = s
    return runs


@pytest.mark.parametrize("n", [1, 2, 3, 5])
def test_n_deliveries_produce_n_separated_runs(n: int) -> None:
    """The gap must actually break the waveform into ``n`` distinct pours.

    This is the assertion that would have caught the zero-gap default: with
    ``gap_ms = 0`` every delivery merges into one continuous run, so the animal
    receives ``n`` times the intended volume in a single unbroken pour while
    the call still looks correct from the outside.
    """
    wave = reward_waveform(Millis(100.0), n=n, rate_hz=RATE)
    assert _count_runs_of_ones(wave) == n


# --------------------------------------------------------------------------
# Joystick thresholding -- a port of getJoyPos in cclabJoystickPos.m
# --------------------------------------------------------------------------


def test_threshold_uses_the_real_rig_calibration() -> None:
    """rig-right's H axis is calibrated 3.8 / 1.2."""
    cfg = parse_rig_config(
        "H\tjoystick\tni\tai0\t3.8\t1.2\n", source="rig-right-ish.txt"
    )
    h = cfg["H"]
    assert h.threshold(Volts(4.0)) == 1, "at or above the high threshold"
    assert h.threshold(Volts(3.8)) == 1, "the boundary is inclusive"
    assert h.threshold(Volts(2.5)) == 0, "between the thresholds is centre"
    assert h.threshold(Volts(1.2)) == 0, "low boundary is still centre"
    assert h.threshold(Volts(0.5)) == -1, "below the low threshold"


def test_calibration_order_encodes_the_sign() -> None:
    """If the second calibration value exceeds the first, the axis inverts.

    This is the `S` variable in getJoyPos, and it is the only thing that tells
    the code which physical direction is positive.
    """
    normal = parse_rig_config("H\tjoystick\tni\tai0\t3.8\t1.2\n", source="n.txt")["H"]
    inverted = parse_rig_config("H\tjoystick\tni\tai0\t1.2\t3.8\n", source="i.txt")["H"]

    assert normal.threshold(Volts(4.0)) == 1
    assert inverted.threshold(Volts(4.0)) == -1, "same voltage, opposite meaning"

    assert normal.threshold(Volts(0.5)) == -1
    assert inverted.threshold(Volts(0.5)) == 1

    # The centre band is unaffected by orientation.
    assert normal.threshold(Volts(2.5)) == 0
    assert inverted.threshold(Volts(2.5)) == 0


def test_uncalibrated_axis_refuses_rather_than_guessing() -> None:
    """The real dummy.txt ships joystick lines with no calibration at all.

    Returning 0, or inventing a default threshold, would be a silently wrong
    answer about an animal's behaviour. It raises instead.
    """
    cfg = parse_rig_config("H\tjoystick\tnone\tai0\n", source="dummy-ish.txt")
    with pytest.raises(Exception, match="calibration value"):
        cfg["H"].threshold(Volts(2.0))

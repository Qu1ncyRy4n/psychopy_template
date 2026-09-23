"""Dummy backend and event-code emission.

The emitter tests are the ones that matter: they pin the bit-order behaviour
inherited from ``cclabInitDIO.m`` and assert the hazard that follows from it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cclab_rig.errors import RigConfigError, UnsupportedBackendError
from cclab_rig.rig.base import DigitalIO, EventCodeEmitter, reward_waveform
from cclab_rig.rig.codes import ExternalCodes, LineWordCodes, SerialCodes
from cclab_rig.rig.config import RigConfig, parse_rig_config
from cclab_rig.rig.dummy import DummyDigitalIO
from cclab_rig.types import DEFAULT_GAP_MS, EventCode, JoystickPos, Millis

FIXTURES = Path(__file__).parent / "fixtures" / "cfg"


def load(name: str) -> RigConfig:
    return parse_rig_config((FIXTURES / name).read_text(), source=FIXTURES / name)


@pytest.fixture
def io() -> DummyDigitalIO:
    return DummyDigitalIO(config=load("dummy.txt"))


# --------------------------------------------------------------------------
# The dummy backend satisfies the Protocol and records what it was told.
# --------------------------------------------------------------------------


def test_dummy_satisfies_the_protocol(io: DummyDigitalIO) -> None:
    assert isinstance(io, DigitalIO)


def test_pulse_records_lines_and_width(io: DummyDigitalIO) -> None:
    t = io.pulse(io.config.lines("AC"), Millis(0.5))
    (call,) = io.of_kind("pulse")
    assert call.detail == "AC @0.5ms"
    assert call.t == t


def test_pulse_timestamps_are_measured_and_monotonic(io: DummyDigitalIO) -> None:
    """P3: the returned time is real, not a placeholder."""
    first = io.pulse(io.config.lines("A"))
    second = io.pulse(io.config.lines("B"))
    assert second >= first


def test_empty_line_set_is_rejected(io: DummyDigitalIO) -> None:
    """A pulse that asserts nothing is a bug, not a no-op."""
    with pytest.raises(RigConfigError, match=r"empty line set"):
        io.pulse(io.config.lines(""))


def test_reward_records_its_shape(io: DummyDigitalIO) -> None:
    io.reward(Millis(200.0), n=2, gap_ms=Millis(50.0))
    (call,) = io.of_kind("reward")
    assert call.detail == "200.0ms x2 gap=50.0ms margin=50.0ms"


def test_reward_gap_defaults_to_fifty_not_zero() -> None:
    """The default must match ``cclabReward(msec, n=1, gap=50)``.

    A zero default would run the pump unbroken across repeats and deliver n
    times the intended volume as one pour. MATLAB's own validator is ``x > 0``,
    so zero is not even expressible there.
    """
    assert DEFAULT_GAP_MS == 50.0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"msec": Millis(0.0)},
        {"msec": Millis(-1.0)},
        {"msec": Millis(100.0), "n": 0},
        {"msec": Millis(100.0), "gap_ms": Millis(0.0)},
        {"msec": Millis(100.0), "margin_ms": Millis(0.0)},
    ],
)
def test_non_positive_reward_arguments_rejected(
    io: DummyDigitalIO, kwargs: dict[str, object]
) -> None:
    """Rejected off-rig, so an over-delivery bug never reaches an animal."""
    with pytest.raises(ValueError, match=r"must be (positive|at least)"):
        io.reward(**kwargs)  # type: ignore[arg-type]


def test_reward_waveform_has_the_matlab_layout() -> None:
    """Margin zeros, n blocks of ones separated by gap zeros, margin zeros."""
    # 1 ms at 5 kHz = 5 samples, so the arithmetic is checkable by hand.
    wave = reward_waveform(
        Millis(1.0), n=2, gap_ms=Millis(1.0), margin_ms=Millis(1.0), rate_hz=5000.0
    )
    assert wave == [0] * 5 + [1] * 5 + [0] * 5 + [1] * 5 + [0] * 5


def test_reward_waveform_volume_scales_with_duration_not_count() -> None:
    """``msec`` is valve-open time, i.e. volume; the gap delivers nothing."""
    one = reward_waveform(Millis(100.0), n=1)
    two = reward_waveform(Millis(100.0), n=2)
    assert sum(two) == pytest.approx(2 * sum(one))


def test_joystick_returns_what_was_set(io: DummyDigitalIO) -> None:
    io.joystick_reading = JoystickPos(h=-1, v=1)
    assert io.joystick() == JoystickPos(h=-1, v=1)


def test_joystick_volts_has_one_entry_per_configured_axis(
    io: DummyDigitalIO,
) -> None:
    assert len(io.joystick_volts()) == 2  # dummy.txt has H and V


def test_close_is_idempotent(io: DummyDigitalIO) -> None:
    """P14: cleanup may run after an error that already closed things."""
    io.close()
    io.close()
    assert len(io.of_kind("close")) == 1


def test_use_after_close_is_an_error(io: DummyDigitalIO) -> None:
    io.close()
    with pytest.raises(RigConfigError, match=r"after close"):
        io.pulse(io.config.lines("A"))


# --------------------------------------------------------------------------
# LineWordCodes -- the behaviour inherited from cclabPulse / cclabInitDIO.
# --------------------------------------------------------------------------


def test_emitter_satisfies_the_protocol(io: DummyDigitalIO) -> None:
    assert isinstance(LineWordCodes(io, io.config), EventCodeEmitter)


def test_four_lines_give_sixteen_codes(io: DummyDigitalIO) -> None:
    assert LineWordCodes(io, io.config).max_code == 15


def test_code_five_asserts_a_and_c_together(io: DummyDigitalIO) -> None:
    """5 = 0b0101 = bits 0 and 2 = lines A and C, in ONE atomic pulse.

    This is exactly ``cclabPulse('AC')``. The single-call assertion is the
    point: two sequential pulses would be a different physical signal.
    """
    codes = LineWordCodes(io, io.config)
    codes.emit(EventCode(5))

    pulses = io.of_kind("pulse")
    assert len(pulses) == 1, "a code must be one atomic write, not one per line"
    assert pulses[0].detail.startswith("AC ")


@pytest.mark.parametrize(
    ("code", "expected"),
    [(1, "A"), (2, "B"), (4, "C"), (8, "D"), (5, "AC"), (15, "ABCD")],
)
def test_code_to_line_mapping(io: DummyDigitalIO, code: int, expected: str) -> None:
    """Consistency check against CCLabDataOrg, which reads codes 1 and 4."""
    codes = LineWordCodes(io, io.config)
    codes.emit(EventCode(code))
    assert io.of_kind("pulse")[0].detail.startswith(f"{expected} ")


def test_emit_returns_the_measured_pulse_time(io: DummyDigitalIO) -> None:
    codes = LineWordCodes(io, io.config)
    t = codes.emit(EventCode(3))
    assert t == io.of_kind("pulse")[0].t


@pytest.mark.parametrize("bad", [0, 16, -1, 999])
def test_out_of_range_codes_are_rejected(io: DummyDigitalIO, bad: int) -> None:
    """Zero included: it would assert nothing and silently record an event."""
    codes = LineWordCodes(io, io.config)
    with pytest.raises(ValueError, match=r"outside 1\.\.15"):
        codes.emit(EventCode(bad))


def test_bit_table_follows_config_order_not_pin_number(
    io: DummyDigitalIO,
) -> None:
    """The hazard, asserted at the emitter as well as the config.

    Same pins, different file order, different wire behaviour for the same
    code. Nothing in the system warns about this, which is why the resolved
    table is recorded per session.
    """
    swapped = parse_rig_config(
        "C\tdigout\tnone\tport0/line5\n"
        "A\tdigout\tnone\tport0/line4\n"
        "B\tdigout\tnone\tport0/line3\n"
        "D\tdigout\tnone\tport0/line7\n",
        source="swapped.txt",
    )
    swapped_io = DummyDigitalIO(config=swapped)
    LineWordCodes(swapped_io, swapped).emit(EventCode(1))
    assert swapped_io.of_kind("pulse")[0].detail.startswith("C ")

    LineWordCodes(io, io.config).emit(EventCode(1))
    assert io.of_kind("pulse")[0].detail.startswith("A ")


def test_table_is_exposed_for_the_session_record(io: DummyDigitalIO) -> None:
    assert LineWordCodes(io, io.config).table == {"A": 1, "B": 2, "C": 4, "D": 8}


def test_table_is_a_copy(io: DummyDigitalIO) -> None:
    """Callers write it to session.json; they must not be able to mutate it."""
    codes = LineWordCodes(io, io.config)
    codes.table["A"] = 99
    assert codes.table["A"] == 1


# --------------------------------------------------------------------------
# The other two routes.
# --------------------------------------------------------------------------


def test_external_codes_emit_nothing_and_timestamp_nothing() -> None:
    """P3: no pulse happened, so there is no t_pulse to invent.

    ``emit`` is typed as returning None, so the absence of a timestamp is a
    static fact rather than something a test has to check at runtime.
    """
    codes = ExternalCodes()
    codes.emit(EventCode(4))
    assert codes.max_code == 0
    assert [c for c, _ in codes.emitted] == [EventCode(4)]


def test_external_codes_satisfy_the_protocol() -> None:
    assert isinstance(ExternalCodes(), EventCodeEmitter)


def test_serial_codes_refuse_at_construction() -> None:
    """P11/P16: a declared stub fails before a session starts, not mid-run."""
    with pytest.raises(UnsupportedBackendError, match=r"declared stub"):
        SerialCodes(port="COM3")

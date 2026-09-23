"""Backend selection and the declared stubs.

What is testable off-rig is the *selection* logic and the refusals. The NI
backend's actual DAQ calls are not exercised here and cannot be: there is no
simulator, and a mock would only assert that we call the API we chose to call.
That gap is real and is closed on the rig by ``mat_vs_py_bench``, not by a
test in this file pretending otherwise.
"""

from __future__ import annotations

import importlib.util

import pytest

from cclab_rig.errors import StartupError, UnsupportedBackendError
from cclab_rig.rig.base import DigitalIO
from cclab_rig.rig.config import parse_rig_config
from cclab_rig.rig.mcc import MccDigitalIO
from cclab_rig.rig.nidaq import NiDigitalIO

NI_CONFIG = (
    "j\treward\tni\t\n"
    "A\tdigout\tni\tport0/line4\n"
    "B\tdigout\tni\tport0/line3\n"
    "H\tjoystick\tni\tai0\t3.8\t1.2\n"
)
MCC_CONFIG = "j\treward\tmcc\t\nA\tdigout\tmcc\n"
DUMMY_CONFIG = "j\treward\tnone\t\nA\tdigout\tnone\tport0/line4\n"


def test_ni_backend_refuses_a_dummy_config() -> None:
    """Selection follows the config, so a mismatch is caught at startup (P16).

    This check runs before the nidaqmx import path matters, so it is the one
    piece of NiDigitalIO that is genuinely verifiable without a card.
    """
    cfg = parse_rig_config(DUMMY_CONFIG, source="dummy.txt")
    with pytest.raises(StartupError, match=r"requires device `ni`, got `none`"):
        NiDigitalIO(cfg)


def test_ni_backend_without_the_driver_says_what_to_do() -> None:
    """Off-rig, the failure must name the fix rather than surfacing ImportError.

    Skipped rather than inverted if nidaqmx happens to be installed: on a rig
    this test's premise is false, and a test that only passes on laptops is
    worse than one that says so.
    """
    # find_spec rather than a real import: the package is genuinely absent
    # off-rig, so importing it would be an unresolvable import to a type
    # checker for no benefit -- we only need to know whether it is there.
    if importlib.util.find_spec("nidaqmx") is not None:  # pragma: no cover
        pytest.skip("nidaqmx is installed; this asserts the off-rig message")

    cfg = parse_rig_config(NI_CONFIG, source="rig.txt")
    with pytest.raises(StartupError, match=r"uv sync --extra rig"):
        NiDigitalIO(cfg)


def test_mcc_backend_refuses_at_construction() -> None:
    """P11/P16: a declared stub fails before a session can start."""
    cfg = parse_rig_config(MCC_CONFIG, source="mcc.txt")
    with pytest.raises(UnsupportedBackendError, match=r"declared stub"):
        MccDigitalIO(cfg)


def test_mcc_refusal_explains_the_reward_hazard() -> None:
    """The message must carry why, not just that.

    cclabReward's MCC path silently ignores n and gap -- it delivers once and
    waits. Anyone reviving this backend needs that fact before they match the
    NI behaviour, so it lives in the refusal rather than only in a docstring.
    """
    cfg = parse_rig_config(MCC_CONFIG, source="mcc.txt")
    with pytest.raises(UnsupportedBackendError, match=r"ignores n and gap"):
        MccDigitalIO(cfg)


def test_backends_satisfy_the_protocol_structurally() -> None:
    """All three backends are interchangeable at the type level (P10).

    Checked against the class rather than an instance because two of the three
    refuse to construct. This is what lets a task file hold a DigitalIO and
    never know which one it has.
    """
    for backend in (NiDigitalIO, MccDigitalIO):
        for method in ("pulse", "reward", "joystick", "joystick_volts", "close"):
            assert hasattr(backend, method), f"{backend.__name__} lacks {method}"


def test_dummy_backend_is_a_runtime_digital_io() -> None:
    """The one backend that constructs anywhere really satisfies the Protocol."""
    from cclab_rig.rig.dummy import DummyDigitalIO  # noqa: PLC0415

    cfg = parse_rig_config(DUMMY_CONFIG, source="dummy.txt")
    assert isinstance(DummyDigitalIO(cfg), DigitalIO)

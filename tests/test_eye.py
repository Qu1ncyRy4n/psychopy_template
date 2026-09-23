"""Eye tracking: the dummy backend, the geometry, and the stub's refusal.

The EyeLink backend's link calls are not exercised -- no tracker here. What
*is* testable, and matters more than it looks, is the pixel-to-degree
conversion: fixation windows are specified in degrees, so an error there
silently changes what counts as a fixation in every task.
"""

from __future__ import annotations

import pytest

from cclab_rig.errors import StartupError, UnsupportedBackendError
from cclab_rig.eye.base import EyeTracker, Gaze
from cclab_rig.eye.eyelink import EyeLinkTracker, ScreenGeometry
from cclab_rig.eye.eyna import EynaTracker
from cclab_rig.eye.mouse import MouseTracker, fixed_position, scripted_positions
from cclab_rig.types import Degrees, Pixels, Seconds

# The lab's rig: 60 cm wide, viewed from 80 cm (CONFI_exp01_transitions.m).
RIG = ScreenGeometry(
    width_px=Pixels(1920), height_px=Pixels(1080), width_cm=60.0, distance_cm=80.0
)


# --------------------------------------------------------------------------
# Gaze
# --------------------------------------------------------------------------


def test_gaze_window_is_circular_and_inclusive() -> None:
    centre = Gaze(x=Degrees(0), y=Degrees(0), pupil=None, t=Seconds(0))
    assert centre.within(Degrees(0), Degrees(0), Degrees(3))

    edge = Gaze(x=Degrees(3), y=Degrees(0), pupil=None, t=Seconds(0))
    assert edge.within(Degrees(0), Degrees(0), Degrees(3)), "boundary counts as in"

    corner = Gaze(x=Degrees(3), y=Degrees(3), pupil=None, t=Seconds(0))
    assert not corner.within(Degrees(0), Degrees(0), Degrees(3)), (
        "the window is a circle, not a square -- (3,3) is 4.24 deg away"
    )


def test_gaze_window_respects_an_offset_centre() -> None:
    g = Gaze(x=Degrees(10), y=Degrees(0), pupil=None, t=Seconds(0))
    assert g.within(Degrees(10), Degrees(0), Degrees(1))
    assert not g.within(Degrees(0), Degrees(0), Degrees(1))


# --------------------------------------------------------------------------
# Pixel to degree conversion
# --------------------------------------------------------------------------


def test_screen_centre_is_the_origin() -> None:
    x, y = RIG.to_degrees(1920 / 2, 1080 / 2)
    assert x == pytest.approx(0.0)
    assert y == pytest.approx(0.0)


def test_vertical_axis_is_flipped_from_screen_coordinates() -> None:
    """Screen y grows downward; visual angle grows upward.

    Getting this backwards inverts every vertical fixation window and is not
    visible in a centred task, which is exactly why it needs a test.
    """
    _, above = RIG.to_degrees(960, 1080 / 2 - 100)
    _, below = RIG.to_degrees(960, 1080 / 2 + 100)
    assert above > 0
    assert below < 0
    assert above == pytest.approx(-below)


def test_horizontal_conversion_matches_hand_computation() -> None:
    """One worked example, so the formula is pinned rather than self-consistent.

    480 px right of centre on a 1920 px / 60 cm screen is 15 cm. At 80 cm,
    atan(15/80) = 10.62 deg.
    """
    x, _ = RIG.to_degrees(960 + 480, 540)
    assert x == pytest.approx(10.6197, abs=1e-3)


def test_conversion_is_nonlinear_at_the_edges() -> None:
    """atan2, not the small-angle approximation.

    The linear approximation would give exactly double at double the offset.
    It does not, and at the screen edge the difference is several percent --
    enough to move a 3 degree fixation window.
    """
    near, _ = RIG.to_degrees(960 + 240, 540)
    far, _ = RIG.to_degrees(960 + 480, 540)
    assert far < 2 * near, "tangent compresses with distance from centre"


# --------------------------------------------------------------------------
# Mouse tracker
# --------------------------------------------------------------------------


def test_mouse_tracker_satisfies_the_protocol() -> None:
    assert isinstance(MouseTracker(fixed_position()), EyeTracker)


def test_no_samples_before_start() -> None:
    """A task that forgets start() sees the same no-sample path as on a rig."""
    tracker = MouseTracker(fixed_position(1.0, 2.0))
    assert tracker.gaze() is None
    tracker.start()
    sample = tracker.gaze()
    assert sample is not None
    assert (sample.x, sample.y) == (1.0, 2.0)


def test_scripted_positions_replay_then_hold() -> None:
    tracker = MouseTracker(scripted_positions([(0.0, 0.0), (5.0, 5.0)]))
    tracker.start()

    first = tracker.gaze()
    second = tracker.gaze()
    third = tracker.gaze()

    assert first is not None
    assert second is not None
    assert third is not None
    assert (first.x, first.y) == (0.0, 0.0)
    assert (second.x, second.y) == (5.0, 5.0)
    assert (third.x, third.y) == (5.0, 5.0), "holds the last position"


def test_a_scripted_none_is_a_dropped_sample() -> None:
    """None entries simulate a blink -- the case callers forget to handle."""
    tracker = MouseTracker(scripted_positions([(1.0, 1.0), None, (2.0, 2.0)]))
    tracker.start()
    assert tracker.gaze() is not None
    assert tracker.gaze() is None, "blink"
    assert tracker.gaze() is not None


def test_pupil_is_none_rather_than_plausible() -> None:
    """A mouse has no pupil; inventing a number invites it into an analysis."""
    tracker = MouseTracker(fixed_position())
    tracker.start()
    sample = tracker.gaze()
    assert sample is not None
    assert sample.pupil is None


def test_messages_are_recorded_with_their_time() -> None:
    """Messages are data: they align the tracker clock with ours."""
    tracker = MouseTracker(fixed_position())
    tracker.message("TrialStart_1")
    tracker.message("SegOn_1_1")
    assert [m for m, _ in tracker.messages] == ["TrialStart_1", "SegOn_1_1"]
    times = [t for _, t in tracker.messages]
    assert times == sorted(times)


def test_close_is_idempotent_and_stops_samples() -> None:
    tracker = MouseTracker(fixed_position())
    tracker.start()
    assert tracker.gaze() is not None
    tracker.close()
    tracker.close()
    assert tracker.gaze() is None


# --------------------------------------------------------------------------
# Declared stubs and startup validation
# --------------------------------------------------------------------------


def test_eyna_refuses_at_construction_and_points_at_the_reference() -> None:
    """P11/P16: refuse before a session starts, and say where the real one is."""
    with pytest.raises(UnsupportedBackendError, match=r"eyna_utils\.py"):
        EynaTracker()


def test_eyna_names_the_working_alternatives() -> None:
    with pytest.raises(UnsupportedBackendError, match=r"tracker='mouse'"):
        EynaTracker()


@pytest.mark.parametrize(
    "bad_name",
    ["waytoolongname.edf", "has space.edf", "under_score.edf"],
)
def test_edf_name_validated_before_connecting(bad_name: str) -> None:
    """The Host PC allows 8 alphanumeric characters; check before connecting.

    Failing here rather than at `openDataFile` means the error arrives before
    anyone has set up an animal, and names the real constraint.
    """
    with pytest.raises(StartupError, match=r"at most 8 alphanumeric"):
        EyeLinkTracker(geometry=RIG, edf_name=bad_name)


def test_missing_pylink_names_the_fix() -> None:
    """Off-rig this must explain itself, not surface a bare ImportError."""
    import importlib.util  # noqa: PLC0415

    if importlib.util.find_spec("pylink") is not None:  # pragma: no cover
        pytest.skip("pylink is installed; this asserts the off-rig message")

    with pytest.raises(StartupError, match=r"EyeLink Developers Kit"):
        EyeLinkTracker(geometry=RIG, edf_name="isaac01.edf")

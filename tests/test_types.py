"""Domain types.

The unit-confusion guarantee these exist for is a *static* property, so it
cannot be asserted at runtime -- passing ``Millis`` where ``Seconds`` is
expected runs fine and is caught by mypy and pyright instead. What is testable
is the behaviour built on top: ``LineSet`` normalisation and rendering.

See ``spec/TOOLCHAIN.md`` for the checker evidence that the static half holds.
"""

from __future__ import annotations

from cclab_rig.types import JoystickPos, LineSet


def test_lineset_renders_as_matlab_concatenation() -> None:
    """str(LineSet) matches the argument cclabPulse would have taken."""
    assert str(LineSet(("A", "C"))) == "AC"
    assert str(LineSet(("A",))) == "A"


def test_lineset_order_is_normalised() -> None:
    """Order is not significant: the lines are written as one atomic sample."""
    assert LineSet(("C", "A")) == LineSet(("A", "C"))
    assert str(LineSet(("D", "B", "A"))) == "ABD"


def test_lineset_deduplicates() -> None:
    """A line named twice is still one line."""
    assert LineSet(("A", "A", "C")) == LineSet(("A", "C"))


def test_empty_lineset_is_falsy() -> None:
    """So `if pulse:` reads correctly when no line is configured."""
    assert not LineSet(())
    assert LineSet(("A",))


def test_lineset_is_hashable_and_frozen() -> None:
    """Frozen so it can key a dict and cannot be mutated after validation."""
    assert len({LineSet(("A", "C")), LineSet(("C", "A"))}) == 1


def test_joystick_pos_holds_three_level_values() -> None:
    """Matches cclabJoystickPos(), which returns one of 1, 0, -1."""
    pos = JoystickPos(h=-1, v=0)
    assert pos.h == -1
    assert pos.v == 0
    assert pos == JoystickPos(h=-1, v=0)

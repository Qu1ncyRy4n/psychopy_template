"""Counterbalanced ordering.

The balance property is the entire point, so it is asserted directly rather
than inferred from the construction: every ordered pair occurs exactly once,
for several alphabet sizes, including the 3-symbol case exp_01 actually uses.
"""

from __future__ import annotations

import random
from itertools import product

import pytest

from cclab_rig.sequence import (
    balanced_cycle,
    de_bruijn,
    ordered_pairs,
    transition_counts,
)


@pytest.mark.parametrize("k", [2, 3, 4, 5])
def test_every_ordered_pair_occurs_exactly_once(k: int) -> None:
    """First-order counterbalancing, which is what the design rests on.

    Every condition is preceded equally often by every condition, itself
    included, so a carryover effect cannot masquerade as a condition effect.
    """
    counts = transition_counts(de_bruijn(k, 2))
    expected = dict.fromkeys(product(range(k), repeat=2), 1)
    assert counts == expected


@pytest.mark.parametrize(("k", "n"), [(2, 3), (3, 3), (2, 4)])
def test_higher_orders_balance_too(k: int, n: int) -> None:
    """Order 3 balances pairs *and* triples -- second-order carryover."""
    sequence = de_bruijn(k, n)
    assert len(sequence) == k**n

    seen: list[tuple[int, ...]] = [
        tuple(sequence[(i + j) % len(sequence)] for j in range(n))
        for i in range(len(sequence))
    ]
    assert sorted(seen) == sorted(product(range(k), repeat=n))


def test_the_three_symbol_cycle_matches_the_matlab() -> None:
    """exp_01's case: 3 categories, 9 clips, every N/D/U pair once."""
    sequence = de_bruijn(3, 2)
    assert len(sequence) == 9
    assert sorted(transition_counts(sequence).values()) == [1] * 9


def test_length_is_k_to_the_n() -> None:
    for k in (2, 3, 4):
        for n in (1, 2, 3):
            assert len(de_bruijn(k, n)) == k**n


def test_a_single_symbol_alphabet_degenerates_cleanly() -> None:
    """k=1 has one possible tuple; the sequence is it, repeated."""
    assert de_bruijn(1, 2) == [0, 0]
    assert de_bruijn(1, 1) == [0]


@pytest.mark.parametrize(("k", "n"), [(0, 2), (3, 0), (-1, 2), (3, -1)])
def test_degenerate_parameters_are_rejected(k: int, n: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        de_bruijn(k, n)


# --------------------------------------------------------------------------
# Relabelling and rotation
# --------------------------------------------------------------------------


def test_relabel_and_rotate_preserve_balance() -> None:
    """The reason sessions may be shuffled at all.

    Relabelling is a bijection on symbols and rotation is a property of
    reading cyclically, so neither can disturb the counts. If that were not
    true, varying the order between sessions would quietly cost the design its
    counterbalancing.
    """
    for seed in range(25):
        cycle = balanced_cycle(3, random.Random(seed))
        assert len(cycle) == 9
        assert sorted(transition_counts(cycle).values()) == [1] * 9


def test_sessions_differ() -> None:
    """A fixed sequence would run identically every session."""
    cycles = {tuple(balanced_cycle(3, random.Random(s))) for s in range(30)}
    assert len(cycles) > 1, "relabel and rotate produced one order every time"


def test_a_seeded_generator_is_reproducible() -> None:
    """So a session's condition order can be regenerated from its metadata."""
    assert balanced_cycle(3, random.Random(7)) == balanced_cycle(3, random.Random(7))


# --------------------------------------------------------------------------
# Reading pairs
# --------------------------------------------------------------------------


def test_pairs_are_read_cyclically() -> None:
    """The wrap-around pair is real: the cycle repeats across trials.

    exp_01 runs the de Bruijn cycle *across* trial boundaries for exactly this
    reason, which is why its first segment per trial is tagged trial_start and
    dropped from transition analyses.
    """
    assert ordered_pairs([0, 1, 2]) == [(0, 1), (1, 2), (2, 0)]


def test_dropping_the_wrap_would_unbalance_it() -> None:
    """Stated as a test so the cyclic reading is not 'simplified' away later."""
    sequence = de_bruijn(3, 2)
    linear = [(sequence[i], sequence[i + 1]) for i in range(len(sequence) - 1)]
    assert len(linear) == 8
    assert len(set(linear)) == 8, "one pair is lost without the wrap"

"""Counterbalanced condition ordering.

A de Bruijn sequence of order *n* over *k* symbols contains every ordered
*n*-tuple exactly once when read cyclically. For experiment design that is
first-order counterbalancing for free: with order 2, every condition is
preceded equally often by every condition, including itself, so a carryover
effect cannot masquerade as a condition effect.

This is the mechanism behind `cclab_movie_project`'s exp_01. Its
`buildSequence.m` hardcodes the 9-element cycle for 3 symbols with a note --
*"Write a Hierholzer walk only if the alphabet ever grows past 3 symbols"* --
which is a reasonable call for MATLAB and an unnecessary one here: the general
construction is about fifteen lines, and it removes a constraint that would
otherwise be discovered by whoever first wants a fourth condition.

Nothing here touches hardware or the clock, so it is entirely testable, and the
balance property is asserted rather than assumed.
"""

from __future__ import annotations

import random
from collections import defaultdict
from itertools import product

__all__ = ["balanced_cycle", "de_bruijn", "ordered_pairs", "transition_counts"]


def de_bruijn(k: int, n: int) -> list[int]:
    """Return an order-``n`` de Bruijn sequence over ``k`` symbols.

    Built as an Eulerian circuit (Hierholzer) through the graph whose nodes are
    (n-1)-tuples and whose edges are n-tuples. The circuit visits every edge
    once, so reading the sequence cyclically yields every ordered n-tuple
    exactly once.

    Args:
        k: Alphabet size, at least 1. Symbols are ``0 .. k-1``.
        n: Tuple length to balance. ``n = 2`` is first-order counterbalancing.

    Returns:
        A list of ``k ** n`` symbols, to be read cyclically.

    Raises:
        ValueError: If ``k`` or ``n`` is below 1.
    """
    if k < 1:
        msg = f"alphabet size must be at least 1, got {k}"
        raise ValueError(msg)
    if n < 1:
        msg = f"tuple length must be at least 1, got {n}"
        raise ValueError(msg)
    if k == 1:
        return [0] * n if n else []

    # Edges out of each (n-1)-tuple node, consumed as the walk uses them.
    out: dict[tuple[int, ...], list[int]] = defaultdict(list)
    for node in product(range(k), repeat=n - 1):
        out[node] = list(range(k))

    start: tuple[int, ...] = (0,) * (n - 1)
    stack: list[tuple[int, ...]] = [start]
    sequence: list[int] = []

    # Iterative Hierholzer: descend while edges remain, emit on the way back
    # up. Iterative rather than recursive because k**n grows quickly and a
    # recursion limit is a silly way to lose a session's condition order.
    while stack:
        node = stack[-1]
        if out[node]:
            symbol = out[node].pop()
            stack.append((*node[1:], symbol))
        else:
            stack.pop()
            if stack:
                sequence.append(node[-1] if n > 1 else 0)

    sequence.reverse()
    return sequence


def balanced_cycle(k: int, rng: random.Random | None = None) -> list[int]:
    """Return a first-order counterbalanced cycle over ``k`` symbols.

    The sequence itself is fixed by ``k``, so every session would otherwise run
    the same condition order. It is randomly relabelled and rotated, which
    preserves the balance property exactly -- relabelling is a bijection on
    symbols and rotation is a property of reading it cyclically -- while making
    sessions differ. `buildSequence.m` does the same, for the same reason.

    Args:
        k: Number of conditions.
        rng: Source of randomness. Pass a seeded ``random.Random`` to make a
            session reproducible; the default is the module-level generator.

    Returns:
        ``k ** 2`` symbols containing every ordered pair exactly once.
    """
    generator = rng if rng is not None else random
    sequence = de_bruijn(k, 2)

    relabel = list(range(k))
    generator.shuffle(relabel)
    relabelled = [relabel[s] for s in sequence]

    offset = generator.randrange(len(relabelled))
    return relabelled[offset:] + relabelled[:offset]


def ordered_pairs(sequence: list[int]) -> list[tuple[int, int]]:
    """Return the ordered pairs in ``sequence``, read cyclically.

    Cyclic because that is what makes the balance exact: the pair spanning the
    end and the start of the sequence is a real transition when the cycle
    repeats, and dropping it would leave one condition under-sampled.

    Args:
        sequence: A symbol sequence.

    Returns:
        One pair per element.
    """
    return [
        (sequence[i], sequence[(i + 1) % len(sequence)]) for i in range(len(sequence))
    ]


def transition_counts(sequence: list[int]) -> dict[tuple[int, int], int]:
    """Count each ordered pair in ``sequence``, read cyclically.

    Useful for asserting balance over several concatenated cycles, and for
    checking a hand-built order before trusting it.

    Args:
        sequence: A symbol sequence.

    Returns:
        Pair to number of occurrences.
    """
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for pair in ordered_pairs(sequence):
        counts[pair] += 1
    return dict(counts)

"""The one place a timestamp is produced.

P2: never wall-clock. ``time.time()`` is not monotonic and has no defined
relationship to the display. P3: a timestamp that was not measured is not a
timestamp -- record when a call *returned*, not when you meant to make it.

Visual events are the exception that proves the rule: their timestamp must be
the value ``win.flip()`` returns, which is the measured photon time. That
number enters the record through ``Trial.to(..., t=...)``. This module covers
everything else.

``datetime`` appears nowhere in this package except when writing the
``session.json`` sidecar, where a human-readable date is the point and no
measurement depends on it.
"""

from __future__ import annotations

from time import perf_counter

from cclab_rig.types import Seconds

__all__ = ["elapsed_since", "now"]


def now() -> Seconds:
    """Return monotonic seconds from an arbitrary origin.

    Returns:
        The current value of :func:`time.perf_counter`, typed.
    """
    return Seconds(perf_counter())


def elapsed_since(t0: Seconds) -> Seconds:
    """Return seconds elapsed since ``t0``.

    Args:
        t0: An earlier timestamp, which must have come from :func:`now`.

    Returns:
        The difference, which is negative only if ``t0`` came from elsewhere.
    """
    return Seconds(perf_counter() - t0)

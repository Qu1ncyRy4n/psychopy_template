"""How a paradigm declares itself, and how it maps onto the lab standard.

This is the resolution of the divergence in ``spec/DATA_CONTRACT.md``.
``CCLabDataOrg`` section 5.4 fixes eight per-trial event times::

    t_fix_on  t_cue_on  t_cue_off  t_delay_on  t_delay_off
    t_go  t_sacc_onset  t_reward

That is a memory-guided saccade task flattened to one row per trial, and it is
a good design *for MGS*. A free-viewing movie task has no cue, no delay and no
go signal, and its interesting events -- segment cuts -- happen several times
per trial, which a one-row-per-trial schema cannot hold at all.

So: **the event log is the truth, and per-trial event-time columns are a
declared projection of it.** An MGS paradigm maps all eight fields and writes
them natively, so ``BuildRecordingMeta.m`` reads it with no converter. A
free-viewing paradigm maps the two it has and declares the rest *absent*.

Absent is not NaN. A NaN in ``t_go`` asserts the trial had a go signal at an
unknown time; the truth is that the concept does not apply, and downstream code
must be able to tell those apart.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Protocol

from cclab_rig.events import Event
from cclab_rig.types import Seconds

__all__ = ["STANDARD_EVENT_TIMES", "Paradigm", "project_standard_times"]

#: The per-trial event-time fields of CCLabDataOrg section 5.4, in its order.
#: Named here so a paradigm's claim to emit them is checkable rather than
#: aspirational, and so a typo becomes an error instead of a missing column.
STANDARD_EVENT_TIMES = (
    "t_fix_on",
    "t_cue_on",
    "t_cue_off",
    "t_delay_on",
    "t_delay_off",
    "t_go",
    "t_sacc_onset",
    "t_reward",
)


class Paradigm(Protocol):
    """What a task must declare about itself.

    A Protocol rather than a convention because the whole argument of
    ``spec/TOOLCHAIN.md`` is that declarations should be checkable. A paradigm
    that claims to emit ``t_go`` and does not is then a type error, not a
    column of surprises six months later.
    """

    @property
    def name(self) -> str:
        """Task token for the output path, e.g. ``freeview``.

        Should come from the CCLabDataOrg controlled vocabulary where one
        exists. Note that vocabulary currently disagrees with its own builder
        -- see DATA_CONTRACT.md, divergence 2.
        """
        ...

    @property
    def states(self) -> type[StrEnum]:
        """The paradigm's state enum.

        An enum rather than strings is what buys exhaustiveness: a ``match``
        over these ending in ``assert_never`` fails to type check the moment a
        state is added without a handler.
        """
        ...

    @property
    def emits(self) -> frozenset[str]:
        """Which :data:`STANDARD_EVENT_TIMES` this paradigm actually has.

        Everything not named here is *absent* for this paradigm -- not missing,
        not NaN. The set is declared rather than inferred so that a paradigm
        which simply failed to record ``t_go`` on one trial is distinguishable
        from one for which ``t_go`` has no meaning.
        """
        ...

    def standard_times(self, events: Sequence[Event]) -> Mapping[str, Seconds]:
        """Project one trial's events onto the standard field names.

        Args:
            events: Every event of one trial, in order.

        Returns:
            A mapping whose keys are a subset of :attr:`emits`. A key may be
            absent when the trial ended early -- an aborted trial genuinely has
            no ``t_reward`` -- which is different from the field not applying
            to the paradigm at all.
        """
        ...


def project_standard_times(
    paradigm: Paradigm, events: Sequence[Event]
) -> dict[str, Seconds | None]:
    """Project a trial and check the paradigm kept its own declaration.

    Args:
        paradigm: The paradigm to project through.
        events: One trial's events, in order.

    Returns:
        One key per field in ``paradigm.emits``, with None where this
        particular trial did not reach that event. Fields outside ``emits``
        are omitted entirely rather than set to None, which is what keeps
        "does not apply" distinct from "did not happen".

    Raises:
        ValueError: If the paradigm declares a field outside the standard, or
            returns one it never declared. Both are bugs in the paradigm and
            both produce a column nobody expects.
    """
    unknown = paradigm.emits - set(STANDARD_EVENT_TIMES)
    if unknown:
        msg = (
            f"paradigm {paradigm.name!r} declares non-standard event time(s) "
            f"{sorted(unknown)}. Standard fields are {list(STANDARD_EVENT_TIMES)}; "
            f"anything else belongs in the event log, not the trials table."
        )
        raise ValueError(msg)

    produced = paradigm.standard_times(events)
    undeclared = set(produced) - paradigm.emits
    if undeclared:
        msg = (
            f"paradigm {paradigm.name!r} produced {sorted(undeclared)} but does "
            f"not declare them in `emits`. Add them to the declaration or stop "
            f"emitting them -- a column that appears without warning is how a "
            f"schema stops being a contract."
        )
        raise ValueError(msg)

    return {field: produced.get(field) for field in paradigm.emits}

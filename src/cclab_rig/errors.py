"""Exception hierarchy.

Rust puts fallibility in the signature; Python hides it in exceptions that no
checker tracks. We do not simulate ``Result`` -- an ``Either`` type in Python is
a costume, not a guarantee. What we do instead:

- every failure this library raises descends from :class:`CclabRigError`, so a
  caller can distinguish "the rig broke" from "the code broke",
- ruff's ``TRY``/``BLE``/``EM`` rules ban bare ``except:`` and swallowed errors,
- every public function documents what it raises, and that docstring is the
  contract.

P16 splits the two regimes: fail loudly at startup, degrade gracefully at
runtime. :class:`StartupError` and its subclasses are the loud half -- they
should surface before an animal is in the chair.
"""

from __future__ import annotations

__all__ = [
    "CclabRigError",
    "ContractError",
    "HardwareError",
    "RigConfigError",
    "StartupError",
    "UnsupportedBackendError",
]


class CclabRigError(Exception):
    """Base for every error this library raises deliberately."""


class StartupError(CclabRigError):
    """A problem that must stop the session before it begins (P16).

    Missing hardware, missing stimuli, an unwritable output path, a config that
    does not parse. Raising this late is a bug: the check belongs at startup.
    """


class RigConfigError(StartupError):
    """The rig wiring map is missing, malformed, or lacks a required channel."""


class UnsupportedBackendError(StartupError):
    """A backend was requested that exists only as a declared stub (P11).

    Raised at construction rather than at first use, so a session cannot start
    and then die twenty trials in.
    """


class HardwareError(CclabRigError):
    """A hardware call failed at runtime.

    Distinct from :class:`StartupError`: by the time this is raised the session
    is live, so the caller's obligation is to log and degrade, not to abort
    (P16), and the ``try/finally`` in the session wrapper still guarantees
    flush and release (P14).
    """


class ContractError(CclabRigError):
    """Written data does not satisfy the contract in ``spec/DATA_CONTRACT.md``.

    Raised by verification, never during acquisition -- losing a session to a
    schema complaint would be the worst possible trade.
    """

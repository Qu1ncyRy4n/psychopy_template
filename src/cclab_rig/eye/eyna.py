"""EYNA tracker. **Declared stub** (P11).

EYNA is in active use on the human side of the lab -- ``RoSE_Task_Code`` drives
it through a 243-line ``eyna_utils.py`` against ``eyna`` installed from
``/opt/eyna`` as an editable path dependency. None of that is available here,
and none of it has been exercised against an NHP rig.

The signatures below are taken from that working integration so this file
documents the future shape rather than merely refusing. What ``eyna_utils``
does that this Protocol will have to accommodate:

- **Setup is two-phase.** A tracker object is created, then a separate
  calibration/validation pass runs before recording. Our :meth:`calibrate`
  covers the second; the first belongs in the constructor.
- **A `VerifyCheck` object is carried alongside the tracker** through the whole
  session (it is a field on RoSE's ``ExperimentContext``). If that turns out to
  be load-bearing rather than incidental, :class:`EyeTracker` needs a concept
  for it -- which is a Protocol change, not an implementation detail.
- **Data lands in EYNA's own file**, written in parallel with the behavioural
  CSVs and reconciled afterwards on an absolute trial counter. That is the same
  job :meth:`message` does for EyeLink, so the contract should hold.

Constructing this raises immediately (P16): a session must not start and then
die twenty trials in because a backend was a placeholder.
"""

from __future__ import annotations

from dataclasses import dataclass

from cclab_rig.errors import UnsupportedBackendError
from cclab_rig.eye.base import Gaze

__all__ = ["EynaTracker"]


@dataclass(slots=True)
class EynaTracker:
    """Refuses at construction, with the reason and a pointer to the reference.

    Attributes:
        data_file: Where EYNA would write its own timing log.
        mock: Whether a hardware-free mode was requested. Accepted so the
            argument exists at the call site the day this is implemented.
    """

    data_file: str = "eyna.log"
    mock: bool = False

    def __post_init__(self) -> None:
        """Refuse immediately rather than at first sample.

        Raises:
            UnsupportedBackendError: Always.
        """
        msg = (
            "EynaTracker is a declared stub -- see this module's docstring and "
            "spec/API.md 'Eye tracking'. A working integration exists in "
            "archive-ref/RoSE_Task_Code/session_1_task_code/2_dst_er_EYNA/"
            "eyna_utils.py, but the `eyna` package (installed from /opt/eyna) "
            "is not available here and has never been run against an NHP rig. "
            "Use tracker='eyelink' on the rig or tracker='mouse' off it."
        )
        raise UnsupportedBackendError(msg)

    def start(self) -> None:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def stop(self) -> None:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def gaze(self) -> Gaze | None:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def message(self, msg: str) -> None:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def calibrate(self) -> None:
        """Unreachable: construction always raises.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError

    def close(self) -> None:
        """Nothing to close; construction never succeeds."""

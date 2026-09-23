"""EyeLink backend, via ``pylink``.

``pylink`` ships with the EyeLink Developers Kit and is not on PyPI, so it
cannot be pinned in ``uv.lock`` and is not installed off-rig. The import is
deferred into the constructor and a missing package becomes a
:class:`StartupError` naming the fix (P16).

**Not exercised off-rig.** Like the NI backend, this type checks anywhere and
runs only on a rig. The EDF file it opens is half of the session's raw output
per the data contract, so a silent failure here loses the eye data for a
session -- which is why every failure path raises rather than degrading.

Screen geometry is injected rather than discovered: degrees-per-pixel depends
on viewing distance and physical screen width, which the tracker does not know
and must not guess.
"""

# `pylink` ships with the vendor SDK, is absent off-rig, and carries no type
# information. Scoped to this boundary module only; the module's own signatures
# stay strict. Same rationale as rig/nidaq.py.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingImports=false

from __future__ import annotations

import contextlib
import importlib
import importlib.util
from dataclasses import dataclass, field
from math import atan2, degrees

from cclab_rig.clock import now
from cclab_rig.errors import HardwareError, StartupError
from cclab_rig.eye.base import Gaze
from cclab_rig.types import Degrees, Pixels

__all__ = ["EyeLinkTracker", "ScreenGeometry"]

#: EyeLink reports a missing sample as this value rather than as an absence.
#: Treating it as a coordinate puts gaze far off-screen and silently fails
#: every fixation window instead of reporting "no sample".
EYELINK_MISSING = -32768.0


@dataclass(frozen=True, slots=True)
class ScreenGeometry:
    """Everything needed to turn pixels into degrees of visual angle.

    Attributes:
        width_px: Horizontal resolution.
        height_px: Vertical resolution.
        width_cm: Physical display width.
        distance_cm: Eye-to-screen distance.
    """

    width_px: Pixels
    height_px: Pixels
    width_cm: float
    distance_cm: float

    def to_degrees(self, x_px: float, y_px: float) -> tuple[Degrees, Degrees]:
        """Convert screen pixels to degrees from centre.

        Uses ``atan2`` rather than the small-angle approximation: at the edge
        of a 60 cm screen viewed from 80 cm the linear approximation is off by
        several percent, and fixation windows are specified in degrees.

        Args:
            x_px: Horizontal pixel coordinate, origin top-left.
            y_px: Vertical pixel coordinate, origin top-left.

        Returns:
            Degrees from screen centre; positive x is right, positive y is up.
        """
        cm_per_px = self.width_cm / self.width_px
        dx_cm = (x_px - self.width_px / 2.0) * cm_per_px
        # Screen y grows downward, visual-angle y grows upward.
        dy_cm = (self.height_px / 2.0 - y_px) * cm_per_px
        return (
            Degrees(degrees(atan2(dx_cm, self.distance_cm))),
            Degrees(degrees(atan2(dy_cm, self.distance_cm))),
        )


@dataclass(slots=True)
class EyeLinkTracker:
    """Records gaze to an EDF file on the EyeLink Host PC.

    Attributes:
        geometry: Screen geometry for the pixel-to-degree conversion.
        edf_name: EDF filename on the Host PC. The EyeLink firmware limits
            this to 8 characters plus extension, which is why session code
            passes the subject ID here.
        eye: Which eye to read: ``"left"``, ``"right"``, or ``"auto"`` to use
            whichever the tracker reports it is recording.
    """

    geometry: ScreenGeometry
    edf_name: str = "session.edf"
    eye: str = "auto"

    _link: object | None = field(default=None, init=False)
    _eye_index: int | None = field(default=None, init=False)
    _closed: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        """Connect to the tracker and open the EDF file.

        Raises:
            StartupError: If ``pylink`` is missing, the tracker is
                unreachable, or the EDF cannot be opened.
        """
        stem = self.edf_name.removesuffix(".edf")
        if len(stem) > 8 or not stem.isalnum():  # noqa: PLR2004
            msg = (
                f"EDF name {self.edf_name!r} is invalid: the EyeLink Host PC "
                f"allows at most 8 alphanumeric characters before '.edf'."
            )
            raise StartupError(msg)

        if importlib.util.find_spec("pylink") is None:
            msg = (
                "pylink is not installed. It ships with the EyeLink Developers "
                "Kit rather than PyPI, so it cannot be pinned in uv.lock -- "
                "install the SDK on the rig. Off-rig, use tracker='mouse'."
            )
            raise StartupError(msg)

        try:  # pragma: no cover - needs a tracker
            pylink = importlib.import_module("pylink")
            link = pylink.EyeLink()
            link.openDataFile(self.edf_name)
            link.sendCommand(
                f"screen_pixel_coords = 0 0 "
                f"{int(self.geometry.width_px) - 1} "
                f"{int(self.geometry.height_px) - 1}"
            )
            self._link = link
        except Exception as exc:  # pragma: no cover - needs a tracker
            msg = f"could not connect to the EyeLink or open {self.edf_name}: {exc}"
            raise StartupError(msg) from exc

    def start(self) -> None:
        """Begin recording samples and events to the EDF.

        Raises:
            HardwareError: If recording cannot start.
        """
        link = self._require_link()
        try:  # pragma: no cover - needs a tracker
            # startRecording(file_samples, file_events, link_samples,
            # link_events): all four on, because we need both the EDF record
            # and live samples over the link. It returns 0 on success and an
            # error code otherwise -- it does not raise.
            status = link.startRecording(1, 1, 1, 1)  # type: ignore[attr-defined]
        except Exception as exc:  # pragma: no cover - needs a tracker
            msg = f"could not start EyeLink recording: {exc}"
            raise HardwareError(msg) from exc

        if status:  # pragma: no cover - needs a tracker
            msg = f"EyeLink refused to start recording (code {status})"
            raise HardwareError(msg)
        self._eye_index = self._resolve_eye(link)

    def _resolve_eye(self, link: object) -> int:
        """Return the sample index for the configured eye.

        Args:
            link: The connected tracker.

        Returns:
            0 for the left eye, 1 for the right.
        """
        if self.eye == "left":
            return 0
        if self.eye == "right":
            return 1
        reported = link.eyeAvailable()  # type: ignore[attr-defined]  # pragma: no cover
        # eyeAvailable returns 0 left, 1 right, 2 binocular; prefer the right
        # eye when both are present, matching the lab's existing MATLAB tasks.
        return 1 if reported in (1, 2) else 0

    def stop(self) -> None:
        """Stop recording. Safe when not recording."""
        if self._link is None or self._closed:
            return
        with contextlib.suppress(Exception):  # pragma: no cover - needs a tracker
            self._link.stopRecording()  # type: ignore[attr-defined]

    def gaze(self) -> Gaze | None:
        """Return the newest sample, or None.

        Returns:
            None when no fresh sample is available, or when the tracker reports
            the configured eye as missing -- a blink, or a sample the tracker
            could not resolve. None is ordinary and must be handled.

        Raises:
            HardwareError: If the link itself fails.
        """
        link = self._require_link()
        try:  # pragma: no cover - needs a tracker
            sample = link.getNewestSample()  # type: ignore[attr-defined]
            if sample is None:
                return None
            eye_data = sample.getRightEye() if self._eye_index else sample.getLeftEye()
            if eye_data is None:
                return None
            x_px, y_px = eye_data.getGaze()
            if x_px <= EYELINK_MISSING or y_px <= EYELINK_MISSING:
                return None
            pupil = eye_data.getPupilSize()
        except Exception as exc:  # pragma: no cover - needs a tracker
            msg = f"EyeLink sample read failed: {exc}"
            raise HardwareError(msg) from exc

        x_deg, y_deg = self.geometry.to_degrees(x_px, y_px)
        return Gaze(x=x_deg, y=y_deg, pupil=pupil, t=now())

    def message(self, msg: str) -> None:
        """Write ``msg`` into the EDF.

        These messages are how the tracker clock is aligned with ours in
        analysis, so they are data. A failure to write one is logged by the
        caller rather than raised: losing an alignment marker is bad, losing
        the session because of it is worse (P16, degrade at runtime).
        """
        if self._link is None or self._closed:
            return
        with contextlib.suppress(Exception):  # pragma: no cover - needs a tracker
            self._link.sendMessage(msg)  # type: ignore[attr-defined]

    def calibrate(self) -> None:
        """Run the tracker's calibration. Blocks and takes over the display.

        Raises:
            HardwareError: If calibration fails or is aborted.
        """
        link = self._require_link()
        try:  # pragma: no cover - needs a tracker
            link.doTrackerSetup()  # type: ignore[attr-defined]
        except Exception as exc:  # pragma: no cover - needs a tracker
            msg = f"EyeLink calibration failed or was aborted: {exc}"
            raise HardwareError(msg) from exc

    def close(self) -> None:
        """Stop, close the EDF, retrieve it, and disconnect. Idempotent (P14).

        The EDF lives on the Host PC until it is transferred, so this does the
        transfer. Each step is suppressed independently: a failure to fetch the
        file must not prevent the disconnect, or the tracker is left recording.
        """
        if self._closed:
            return
        self._closed = True
        link = self._link
        if link is None:
            return
        for step in ("stopRecording", "closeDataFile"):
            with contextlib.suppress(Exception):  # pragma: no cover
                getattr(link, step)()
        with contextlib.suppress(Exception):  # pragma: no cover
            link.receiveDataFile(self.edf_name, self.edf_name)  # type: ignore[attr-defined]
        with contextlib.suppress(Exception):  # pragma: no cover
            link.close()  # type: ignore[attr-defined]

    def _require_link(self) -> object:
        """Return the live link.

        Returns:
            The connected tracker object.

        Raises:
            HardwareError: If the tracker is closed or was never opened.
        """
        if self._closed or self._link is None:
            msg = "EyeLink used after close(), or never connected"
            raise HardwareError(msg)
        return self._link

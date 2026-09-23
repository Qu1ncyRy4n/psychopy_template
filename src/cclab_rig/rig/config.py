r"""Parser for the lab's existing ``cfg/*.txt`` rig wiring map.

This format is not ours and we do not convert it. Both the MATLAB stack and
this one read the same file during the transition, so they cannot disagree
about which BNC is which. One file, one truth.

Tab-separated, one line per channel, ``#`` for comments -- matching the
``textscan(fid, "%s\t%s\t%s\t%s\t%s\t%s", 'CommentStyle', '#')`` in
``cclabLoadIOConfig.m``::

    j   reward      ni
    A   digout      ni   port0/line4
    B   digout      ni   port0/line3
    H   joystick    ni   ai0   3.8   1.2

Columns are ``label``, ``kind``, ``device``, optional ``channel``, then for
joystick axes the measured calibration voltages.

The real files differ from what earlier drafts of ``SPEC.md`` described, and the
differences matter:

- ``rig-right.txt`` has **one** joystick axis (``H``), calibrated ``3.8 1.2``.
- ``dummy.txt`` has **two** joystick axes (``H``, ``V``) with **no** calibration
  at all, so calibration cannot be required.
- the reward line ``j`` carries no channel: ``ao0`` is hardcoded in
  ``cclabInitDIO.m`` (~line 70), not configured.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cclab_rig.errors import RigConfigError
from cclab_rig.types import AxisPos, LineSet, Volts

__all__ = [
    "ENV_VAR",
    "Channel",
    "Device",
    "Kind",
    "RigConfig",
    "load_rig_config",
    "parse_rig_config",
]

Kind = Literal["digout", "reward", "joystick", "digin", "analogin"]
Device = Literal["ni", "mcc", "none"]

_KINDS: frozenset[str] = frozenset(
    {"digout", "reward", "joystick", "digin", "analogin"}
)
_DEVICES: frozenset[str] = frozenset({"ni", "mcc", "none"})

#: Environment variable naming the rig config. Shared with ``mat_vs_py_bench``
#: so one exported variable configures both.
ENV_VAR = "CCLAB_RIG_CONFIG"

_MIN_FIELDS = 3

#: A calibrated joystick axis carries exactly two measured voltages.
_CALIB_VALUES = 2


@dataclass(frozen=True, slots=True)
class Channel:
    """One line of the wiring map.

    Attributes:
        label: The BNC label physically printed on the breakout box.
        kind: What the line is for.
        device: Backing hardware, or ``none`` for dummy mode.
        channel: Device-specific channel name, e.g. ``port0/line4``, ``ai0``.
        calib: Measured calibration voltages, for joystick axes. Someone moved
            the stick to the threshold displacement and read a voltmeter;
            these are physical facts about one specific joystick and must
            never be retyped by hand.
    """

    label: str
    kind: Kind
    device: Device
    channel: str | None = None
    calib: tuple[Volts, ...] = ()

    @property
    def is_dummy(self) -> bool:
        """Whether this line is configured for dummy mode (P12)."""
        return self.device == "none"

    def threshold(self, volts: Volts) -> AxisPos:
        """Threshold a joystick voltage to one of 1, 0, -1.

        A faithful port of ``getJoyPos`` in ``cclabJoystickPos.m``, including
        its sign convention: the *order* of the two calibration values encodes
        which direction is positive. If the second value exceeds the first the
        axis is inverted. The lab's comment is "return L=1, C=0, or R=-1".

        Args:
            volts: The measured voltage on this axis.

        Returns:
            1 or -1 past either calibration threshold, 0 between them.

        Raises:
            RigConfigError: If this channel has no calibration pair. The real
                ``dummy.txt`` ships joystick lines with none, so callers must
                not assume every joystick axis is calibrated.
        """
        if len(self.calib) != _CALIB_VALUES:
            msg = (
                f"channel {self.label!r} has {len(self.calib)} calibration "
                f"value(s); thresholding needs exactly {_CALIB_VALUES}. "
                f"Measure them on the rig -- they are physical facts, not "
                f"defaults."
            )
            raise RigConfigError(msg)
        first, second = self.calib
        sign: AxisPos = -1 if second > first else 1
        hi, lo = max(first, second), min(first, second)
        if volts >= hi:
            return sign
        if volts >= lo:
            return 0
        return -1 if sign == 1 else 1


@dataclass(frozen=True, slots=True)
class RigConfig:
    """The parsed wiring map, addressed by label.

    Attributes:
        path: Where the map was read from, used in error messages.
        channels: Label to channel, in file order. Order is significant --
            see :meth:`code_table`.
    """

    path: Path
    channels: dict[str, Channel]

    def __getitem__(self, label: str) -> Channel:
        """Return the channel with ``label``.

        Raises:
            RigConfigError: If no such label was configured.
        """
        try:
            return self.channels[label]
        except KeyError:
            known = ", ".join(self.channels) or "(none)"
            msg = f"no channel labelled {label!r} in {self.path}. Known: {known}"
            raise RigConfigError(msg) from None

    def __contains__(self, label: str) -> bool:
        """Whether ``label`` names a configured channel."""
        return label in self.channels

    def of_kind(self, kind: Kind) -> list[Channel]:
        """Return every channel of ``kind``, in file order."""
        return [c for c in self.channels.values() if c.kind == kind]

    @property
    def device(self) -> Device:
        """The single backing device for this config.

        ``cclabInitDIO.m`` errors on mixing ``ni`` and ``none`` in one file; we
        reject the same thing at startup (P16), so a config has exactly one
        device and the backend follows from it rather than from an argument.

        Raises:
            RigConfigError: If the file mixes device types.
        """
        devices: set[Device] = {c.device for c in self.channels.values()}
        if len(devices) > 1:
            listed = ", ".join(sorted(devices))
            msg = (
                f"{self.path}: cannot mix device types in one config "
                f"(found {listed}). cclabInitDIO.m rejects this too."
            )
            raise RigConfigError(msg)
        for device in devices:
            return device
        return "none"

    def lines(self, labels: str) -> LineSet:
        """Build a validated :class:`LineSet` from concatenated labels.

        Mirrors ``cclabPulse('AC')``, which iterates its argument character by
        character.

        Args:
            labels: Concatenated BNC labels, e.g. ``"A"`` or ``"AC"``.

        Returns:
            The validated set.

        Raises:
            RigConfigError: If any label is not a configured digout line.
        """
        for label in labels:
            channel = self[label]
            if channel.kind != "digout":
                msg = (
                    f"{self.path}: line {label!r} is kind {channel.kind!r}, "
                    f"not digout; it cannot be pulsed."
                )
                raise RigConfigError(msg)
        return LineSet(tuple(labels))

    def require(self, *labels: str) -> None:
        """Fail loudly at startup if an expected label is absent (P16).

        Raises:
            RigConfigError: If any of ``labels`` is missing.
        """
        missing = [label for label in labels if label not in self.channels]
        if missing:
            present = ", ".join(self.channels) or "(none)"
            msg = (
                f"{self.path}: missing required channel(s) "
                f"{', '.join(missing)}. Present: {present}"
            )
            raise RigConfigError(msg)

    def code_table(self) -> dict[str, int]:
        """Map each digout label to its bit value in an event code word.

        Bit position is the line's **order of appearance in the config file**,
        not its pin number. ``cclabInitDIO.m:125``: *"First channel will be
        lowest order bit."*

        This is a hazard worth stating twice: reordering lines in the config
        silently renumbers every event code in the session. ``cclab config
        show`` prints this table so it can be checked against the acquisition
        side before a recording.

        Returns:
            Label to bit value, e.g. ``{"A": 1, "B": 2, "C": 4, "D": 8}``.
        """
        return {
            channel.label: 1 << i for i, channel in enumerate(self.of_kind("digout"))
        }


def parse_rig_config(text: str, source: Path | str = "<string>") -> RigConfig:
    """Parse a wiring map.

    Blank lines and ``#`` comments are skipped. Fields split on any run of
    whitespace rather than a literal tab: the checked-in files are tab
    separated, but a file that has been through an editor should still load.

    Args:
        text: The file contents.
        source: Path used in error messages.

    Returns:
        The parsed config.

    Raises:
        RigConfigError: On any malformed line, duplicate label, or empty file.
    """
    src = Path(source)
    channels: dict[str, Channel] = {}

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        channel = _parse_line(line, src, lineno)
        if channel.label in channels:
            msg = f"{src}:{lineno}: duplicate label {channel.label!r}"
            raise RigConfigError(msg)
        channels[channel.label] = channel

    if not channels:
        msg = f"{src}: no channels defined"
        raise RigConfigError(msg)

    return RigConfig(path=src, channels=channels)


def _parse_line(line: str, src: Path, lineno: int) -> Channel:
    """Parse one non-empty, comment-stripped config line.

    Args:
        line: The line contents.
        src: Source path, for error messages.
        lineno: Line number, for error messages.

    Returns:
        The parsed channel.

    Raises:
        RigConfigError: If the line is malformed.
    """
    fields = line.split()
    if len(fields) < _MIN_FIELDS:
        msg = f"{src}:{lineno}: expected at least label, kind, device; got {line!r}"
        raise RigConfigError(msg)

    label, kind, device, *rest = fields

    if kind not in _KINDS:
        known = ", ".join(sorted(_KINDS))
        msg = f"{src}:{lineno}: unknown kind {kind!r} (expected {known})"
        raise RigConfigError(msg)
    if device not in _DEVICES:
        known = ", ".join(sorted(_DEVICES))
        msg = f"{src}:{lineno}: unknown device {device!r} (expected {known})"
        raise RigConfigError(msg)

    channel: str | None = None
    calib: tuple[Volts, ...] = ()
    if rest:
        channel = rest[0]
        try:
            calib = tuple(Volts(float(v)) for v in rest[1:])
        except ValueError as exc:
            msg = (
                f"{src}:{lineno}: calibration values must be numbers; got {rest[1:]!r}"
            )
            raise RigConfigError(msg) from exc

    # A channel is required only for a non-reward line on an *ni* device.
    # Three exceptions, all of them real files in tests/fixtures/cfg:
    #   - reward never has one: ao0 is hardcoded in cclabInitDIO.m (~L70).
    #   - mcc digout lines have none: the port is configured globally
    #     (`g_dio.digout.port = 0`), not per line. See mcc.txt.
    #   - device `none` is dummy mode and configures nothing.
    # Calibration is separately optional -- dummy.txt ships joystick lines
    # with no calibration at all.
    if kind != "reward" and device == "ni" and channel is None:
        msg = (
            f"{src}:{lineno}: {kind} on device {device!r} needs a channel "
            f"(e.g. port0/line4, ai0)"
        )
        raise RigConfigError(msg)

    return Channel(
        label=label,
        # Narrowed by the _KINDS / _DEVICES membership checks above, which the
        # checker cannot follow through a frozenset of str.
        kind=kind,  # type: ignore[arg-type]
        device=device,  # type: ignore[arg-type]
        channel=channel,
        calib=calib,
    )


def _default_config_path() -> Path:
    """Return the built-in default config path."""
    return Path(__file__).resolve().parents[3] / "cfg" / "rig-right.txt"


def load_rig_config(path: str | Path | None = None) -> RigConfig:
    """Load the wiring map from ``path``, ``$CCLAB_RIG_CONFIG``, or the default.

    Resolution order matches ``mat_vs_py_bench``, so one exported variable
    configures both.

    Args:
        path: Explicit path, or None to fall back to the environment and then
            to ``cfg/rig-right.txt``.

    Returns:
        The parsed config.

    Raises:
        RigConfigError: If the file does not exist or does not parse.
    """
    if path is None:
        env = os.environ.get(ENV_VAR)
        path = Path(env) if env else _default_config_path()

    p = Path(path)
    if not p.is_file():
        msg = (
            f"rig config not found: {p}\n"
            f"Set ${ENV_VAR}, pass --config, or use cfg/dummy.txt off-rig."
        )
        raise RigConfigError(msg)
    return parse_rig_config(p.read_text(encoding="utf-8"), source=p)

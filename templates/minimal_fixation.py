"""Minimal fixation task: acquire fixation, hold it, get juice, repeat.

This is the template a new paradigm starts from, and the test of the claim that
a working task should be readable top to bottom by a first-year grad student.
Everything hardware-specific is behind the session; there is no `nidaqmx`, no
`pylink` and no backend import anywhere below (P10).

Run it off-rig, with no hardware at all:

    uv run python templates/minimal_fixation.py --dummy --trials 5

On a rig:

    export CCLAB_RIG_CONFIG=/path/to/cfg/rig-right.txt
    uv run python templates/minimal_fixation.py --subject isaac --trials 200

The structure to copy: one state enum, one dispatch per state, and a `match`
that ends in `assert_never`. Add a state and both type checkers fail until
every branch handles it -- which is the single largest correctness difference
from the MATLAB tasks this replaces, where states were bare strings.
"""

from __future__ import annotations

import argparse
import sys
from enum import StrEnum
from pathlib import Path
from time import sleep
from typing import assert_never

from cclab_rig.clock import elapsed_since, now
from cclab_rig.errors import CclabRigError
from cclab_rig.eye.base import EyeTracker
from cclab_rig.fsm import Trial
from cclab_rig.samples import Sample
from cclab_rig.session import DebugConfig, Session, open_session
from cclab_rig.types import Degrees, Millis, Seconds

# --- Task parameters ------------------------------------------------------
# Defaults follow CONFI_freeviewingTraining_movie.m so behaviour is comparable
# with the task being replaced.

FIX_X = Degrees(0.0)
FIX_Y = Degrees(0.0)
WINDOW = Degrees(3.0)  # acceptance window radius
T_WAIT_FIX = Seconds(5.0)  # max time to acquire fixation
T_HOLD_FIX = Seconds(0.8)  # required continuous hold
T_ITI = Seconds(1.5)
REWARD_MS = Millis(600.0)

# On a rig the loop is paced by `win.flip()`, which blocks until the next
# vertical retrace. There is no display here, so without an explicit pace the
# loop free-runs: a five-trial dummy session produced 5.6 million sample rows,
# which is both a meaningless sample rate and a 300 MB file. 120 Hz matches the
# fastest lab monitor, so a dummy run produces a plausibly-shaped dataset.
FRAME_S = 1.0 / 120.0


class State(StrEnum):
    """The whole task. Adding a member here breaks `run_trial` until handled."""

    WAIT_FIX = "wait_fix"
    HOLD_FIX = "hold_fix"
    REWARD = "reward"
    ITI = "iti"
    ABORT = "abort"


def looking_at_target(tracker: EyeTracker) -> bool:
    """Whether gaze is currently inside the fixation window.

    A missing sample counts as *not* looking. That is the conservative reading:
    treating an absent sample as a held fixation would reward a blink.
    """
    gaze = tracker.gaze()
    return gaze is not None and gaze.within(FIX_X, FIX_Y, WINDOW)


def poll(session: Session, trial: Trial[State]) -> None:
    """Record one sample of every continuous channel.

    Called every pass of the loop regardless of state: continuous data is not
    conditional on transitions (P6). This is the only place samples are
    produced, and it goes through the session's sink (P8).
    """
    gaze = session.tracker.gaze()
    session.samples.write(
        Sample(
            trial=trial.index,
            t=now(),
            gaze_x=None if gaze is None else gaze.x,
            gaze_y=None if gaze is None else gaze.y,
            pupil=None if gaze is None else gaze.pupil,
        )
    )


def run_trial(session: Session) -> bool:
    """Run one trial to completion.

    Returns:
        True if the animal earned a reward, False if the trial aborted.
    """
    trial = session.trial(State.WAIT_FIX)
    session.tracker.message(f"TrialStart_{trial.index}")

    while True:
        # Stands in for `win.flip()`, which is what paces a real task and
        # returns the measured photon time. Replace this line, and take `t`
        # from the flip, when this template grows a display.
        sleep(FRAME_S)

        poll(session, trial)
        t = now()
        held = elapsed_since(trial.started_at)

        match trial.state:
            case State.WAIT_FIX:
                if looking_at_target(session.tracker):
                    # Fixation acquired. Fire the TTL, then hand `to()` the time
                    # the call actually returned. The event log must never claim
                    # a pulse it cannot timestamp: `t_pulse - t` is the
                    # software-side sync error, and an empty t_pulse reads
                    # downstream as a TTL missing from the neural record (P3).
                    line_a = session.config.lines("A")
                    t_pulse = session.rig.pulse(line_a)
                    trial.to(State.HOLD_FIX, t=t, pulse=line_a, t_pulse=t_pulse)
                    session.tracker.message(f"FixInFP_{trial.index}")
                elif held >= T_WAIT_FIX:
                    trial.to(State.ABORT, t=t)

            case State.HOLD_FIX:
                if not looking_at_target(session.tracker):
                    trial.to(State.ABORT, t=t)
                elif held >= T_HOLD_FIX:
                    trial.to(State.REWARD, t=t)

            case State.REWARD:
                t_reward = session.rig.reward(REWARD_MS)
                trial.mark("reward", t=t_reward, volume_ms=float(REWARD_MS))
                session.tracker.message(f"Reward_{trial.index}")
                trial.to(State.ITI, t=now())

            case State.ITI:
                if held >= T_ITI:
                    return True

            case State.ABORT:
                if held >= T_ITI:
                    return False

            case _ as unreachable:
                assert_never(unreachable)


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, run the session, report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--subject", default="test")
    parser.add_argument("--trials", type=int, default=10)
    parser.add_argument("--config", default=None)
    parser.add_argument("--root", default=None, help="session output directory")
    parser.add_argument(
        "--dummy",
        action="store_true",
        help="no hardware: dummy IO and a mocked tracker that always fixates",
    )
    args = parser.parse_args(argv)

    debug = DebugConfig(enabled=args.dummy, mock_tracker=args.dummy)

    # --dummy must select the dummy *wiring map* as well as the tracker.
    # Without this it falls through to the rig default, which does not exist
    # off-rig -- and a dummy flag that still needs a second flag to work is
    # the "dummy mode is never a code edit" promise (P12) only half kept.
    config = args.config
    if config is None and args.dummy:
        config = Path(__file__).resolve().parents[1] / "cfg" / "dummy.txt"

    try:
        with open_session(
            subject=args.subject,
            task="fixation",
            config=config,
            tracker="mouse" if args.dummy else "eyelink",
            root=Path(args.root) if args.root else None,
            debug=debug,
        ) as session:
            session.tracker.start()
            rewarded = 0
            for _ in range(args.trials):
                if run_trial(session):
                    rewarded += 1
                # Between trials, where no timing matters (P1/P14).
                session.end_trial()
            session.write_metadata()
    except CclabRigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"{rewarded}/{args.trials} trials rewarded")
    return 0


if __name__ == "__main__":
    sys.exit(main())

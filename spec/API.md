# API design — stage 1

Status: **proposed, awaiting approval.** 2026-09-22. Decision level: interface.

Per `AGENTS.md` staged interface development, this document is the API stage:
proposed interface and expected behaviour, before implementation. The CLI stage
is at the bottom and is deliberately thinner — it is designed, not yet
specified in full, because CLI shape should follow from what the API turns out
to need.

Nothing here is built. `src/cclab_rig/` currently holds three files written
against the old prose spec and they will be rewritten to match whatever this
document settles.

---

## Principles this encodes

From `PRINCIPLES.md` and `TOOLCHAIN.md`, the ones with visible API consequences:

- **P8** one choke point per stream → `EventSink` / `SampleSink` are the only
  things that append.
- **P10** hardware behind a Protocol → a task file imports no backend.
- **P12** dummy mode is a flag → backend selection is a string argument.
- **Exhaustiveness** → states are an enum, never a string.
- **P2/P3** timestamps are measured → every call that causes a physical event
  *returns* the measured time; nothing is recorded that was not measured.

---

## Units are types, not comments

```python
Seconds = NewType("Seconds", float)  # monotonic, perf_counter origin
Millis = NewType("Millis", float)
Volts = NewType("Volts", float)
Degrees = NewType("Degrees", float)  # visual angle
Pixels = NewType("Pixels", float)
EventCode = NewType("EventCode", int)
TrialIndex = NewType("TrialIndex", int)
```

(`NewType` is a constructor, not a type alias, so it is a plain assignment —
the 3.12 `type` statement makes a *transparent* alias, which would defeat the
whole purpose by making `Millis` and `Seconds` interchangeable again.)

A `float` that means milliseconds and a `float` that means seconds are the same
type to a checker and a five-hour debugging session to a human. `cclabPulse`
takes milliseconds and `WaitSecs` takes seconds, ten lines apart, in the code we
are replacing.

`LineSet` is a frozen dataclass rather than an alias — it must name channels the
loaded `RigConfig` actually configured, so it is constructed through
`RigConfig.lines()` and never by hand.

---

## Rig IO

```python
class DigitalIO(Protocol):
    def pulse(self, lines: LineSet, width_ms: Millis = Millis(1.0)) -> Seconds: ...
    def reward(
        self, msec: Millis, n: int = 1, gap_ms: Millis = Millis(0.0)
    ) -> Seconds: ...
    def joystick(self) -> JoystickPos: ...
    def close(self) -> None: ...
```

**`pulse` takes a set of lines, not one.** This is not a generalisation we
invented — `cclabPulse.m` already iterates its `which` argument character by
character and writes one atomic sample, and `dio-ni-win.md:81` documents it:
*"Multiple lines can be pulsed simultaneously."* Taking a single label would
have been a regression against the stack we are replacing.

Returns the **measured** time the call returned (P3). Callers write it to the
event log as `t_pulse`; `t_pulse - t` is the software-side sync error and is
recorded every trial forever, not only during validation.

`joystick()` returns `JoystickPos(h: Literal[-1, 0, 1], v: Literal[-1, 0, 1])`,
matching `cclabJoystickPos()`, which thresholds against the calibration voltages
and returns a three-level value. Raw volts are available separately as
`joystick_volts()` for calibration work only.

### Backends

| Backend | Selected when | Notes |
|---|---|---|
| `NiDigitalIO` | any channel has `device = ni` | `nidaqmx`, same C driver as MATLAB's DAQ Toolbox |
| `DummyDigitalIO` | all channels `device = none` | records calls with timestamps; what `cfg/dummy.txt` gives you |
| `MccDigitalIO` | `device = mcc` | **stub**, `NotImplementedError` — hardware exists in the MATLAB layer, unavailable to us |

Selection is a function of the parsed config, not an argument. `cclabInitDIO.m`
errors on mixing `ni` and `none` in one file; we do the same, at startup (P16).

---

## Event codes — the Q4 seam

Reading `cclab-matlab-tools` answered most of Q4. The evidence, recorded because
the spec previously guessed wrong:

- `cclabPulse.m` builds one `sample` vector across all configured digout lines
  and writes it atomically, so multiple lines assert simultaneously.
- the MCC branch computes the integer directly: `v = bitor(v, sum(2.^(A-1)))`.
- `cclabInitDIO.m:125` — *"First channel will be lowest order bit."*
- `CCLabDataOrg` consumes codes `4` and `1`; under this scheme `1` = bit 0 =
  line A alone, `4` = bit 2 = line C alone. Consistent.

So a strobed word already exists. `rig-right.txt` configures A–D → codes 0–15.

```python
class EventCodeEmitter(Protocol):
    def emit(self, code: EventCode) -> Seconds | None: ...
    @property
    def max_code(self) -> int: ...
```

| Implementation | Behaviour |
|---|---|
| `LineWordCodes(io, order)` | asserts the bit pattern across digout lines in one `pulse()`. `order` comes from cfg file order, **not** pin number |
| `ExternalCodes()` | acquisition software produces the codes; `emit()` records the code and returns `None`, so the event log carries `event_code` with no `t_pulse` |
| `SerialCodes()` | **stub**, `NotImplementedError` |

**The bit-order hazard, stated loudly:** bit position is the line's order of
appearance in the cfg file. Reordering lines in `cfg/rig-right.txt` silently
renumbers every event code in the session. `LineWordCodes` therefore takes the
order explicitly and `cclab config check` prints the resulting code table so it
can be eyeballed against the acquisition side.

**Still open (Q4 residue):** there is no strobe / data-valid line. Does the
acquisition system latch the parallel lines itself, or is it logging per-line
edges and the "codes" are per-line? One sentence to Brinda. Until answered,
`LineWordCodes` is the default and `ExternalCodes` is a one-line swap.

---

## Eye tracking

```python
class EyeTracker(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def gaze(self) -> Gaze | None: ...  # None: no fresh sample
    def message(self, msg: str) -> None: ...
    def calibrate(self) -> None: ...
    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class Gaze:
    x: Degrees
    y: Degrees
    pupil: float | None
    t: Seconds
```

Selection is a plain argument, as requested:

```python
open_session(..., tracker="eyelink")  # default
open_session(..., tracker="mouse")  # dummy: mouse position as gaze
open_session(..., tracker="eyna")  # raises NotImplementedError at construction
```

`eyna` fails at **construction**, not at first `gaze()` — P16, and it means a
session cannot start and then die twenty trials in. The stub methods carry the
signature EYNA will need, taken from `RoSE_Task_Code`'s `eyna_utils.py`, so the
file documents the future rather than merely refusing.

`gaze()` returning `Gaze | None` rather than a sentinel is deliberate: with
`strict_optional` the checker forces every caller to handle the no-sample case,
which is the case that produces a silent wrong answer in the current stack.

---

## The state machine

Generic over a paradigm's own state enum, which is what buys exhaustiveness:

```python
class Trial[S: StrEnum]:
    state: S
    index: TrialIndex

    def to(
        self,
        new: S,
        *,
        t: Seconds,
        pulse: LineSet | None = None,
        code: EventCode | None = None,
    ) -> None: ...

    def mark(self, what: str, *, t: Seconds, **fields: object) -> None: ...

    def elapsed(self, t: Seconds) -> Seconds: ...
```

Ported from `statemgr.m`, which already records when each state started and
already accepts a caller-supplied start time — that parameter is exactly the
`t=win.flip()` hook, so the port is faithful rather than inventive. The addition
is that `to()` is also the event-log choke point (P8).

Usage:

```python
class FreeView(StrEnum):
    TRIAL_START = "trial_start"
    WAIT_FIX = "wait_fix"
    HOLD_FIX = "hold_fix"
    MOVIE = "movie"
    REWARD = "reward"
    ITI = "iti"


if trial.state is FreeView.HOLD_FIX and held_long_enough:
    trial.to(FreeView.MOVIE, t=win.flip(), pulse=cfg.line("A"))
```

and the dispatch ends:

```python
match trial.state:
    case FreeView.TRIAL_START: ...
    ...
    case _ as unreachable:
        assert_never(unreachable)
```

Add a state without a handler and both checkers fail. This is the single
largest correctness win over `statemgr.m` and `RoSE`'s `trial_runner.py`, both
of which dispatch on bare strings.

`mark()` exists so a reward delivered mid-state, a manual key press, or an
experimenter note reaches the same table without inventing a state transition.

---

## Session — the injection point

```python
@dataclass(frozen=True, slots=True)
class Session:
    rig: DigitalIO
    tracker: EyeTracker
    codes: EventCodeEmitter
    events: EventSink
    samples: SampleSink
    paths: SessionPaths
    config: RigConfig
    debug: DebugConfig
```

Frozen and explicit, following `RoSE`'s `ExperimentContext` — whose own
docstring makes the argument better than I would: *"Passing ctx as an explicit
argument makes every function's dependencies visible. Compare to the old
approach where win_stim/win_gui were module-level globals — with globals you
cannot tell which functions depend on which state without reading every line."*
That lesson is already paid for; we inherit it rather than relearn it.

`DebugConfig` is lifted from the same file (`dev_run`, `skip_instructions`,
`auto_keypress`, `skip_to_step`, `mock_eyetracker`) because those five flags are
a real inventory of what a person actually needs while developing a task.

Constructed by a context manager so P14 is structural, not remembered:

```python
with open_session(
    task="freeview",
    subject="isaac",
    tracker="eyelink",
    config=None,
) as sess:
    ...
```

`__exit__` flushes both sinks, closes files, releases the DAQ and the tracker,
and runs on the normal path, on `KeyboardInterrupt`, and on any exception
identically. Worst case loses the in-progress trial.

**Open:** whether the PsychoPy `Window` belongs in `Session`. It is shared state
by the same argument as everything else, but it would drag `psychopy` into the
import graph of the core, which currently imports nothing outside stdlib and is
therefore testable on any machine. Leaning toward a separate `Display` object
the task holds alongside the session. Flagged for the interface decision.

---

## Data sinks

```python
class EventSink(Protocol):
    def write(self, e: Event) -> None: ...
    def flush(self) -> None: ...
```

One `write`, one `flush`. Called by `Trial.to()` / `Trial.mark()` and by nothing
else — a test asserts no other module imports the concrete writer.

`SampleSink` is the same shape at tracker rate, buffered in RAM and flushed per
trial (P1: nothing writes to disk inside the trial loop).

Columns are in `DATA_CONTRACT.md`, along with where they diverge from
`CCLabDataOrg` and what we propose about it.

---

## CLI — stage 2, designed not specified

Every command is a thin adapter over the API above; none contains logic of its
own. Shown here for shape approval; full usage/output spec comes after the API
is built, per the staged workflow.

```
cclab config show     [--config PATH]      parsed wiring map + resulting code table
cclab config check    [--config PATH]      validate; nonzero exit on any problem
cclab doctor          [--off-rig]          interpreter, deps, driver, tracker, screens
cclab preflight       [--off-rig]          port of mat_vs_py_bench/preflight.py
cclab pulse   <LINES> [--width-ms 1.0]     e.g. `cclab pulse AC`
cclab code    <N>                          emit an event code through the configured route
cclab reward  <MS>    [-n 1] [--gap-ms 0]
cclab joystick        [--watch]
cclab dump    <FILE>                       events.csv / samples.parquet to stdout
cclab session verify  <DIR>                check a session against the data contract
```

The point of `pulse`, `code`, `reward` and `joystick` existing as commands is
that hardware becomes debuggable without writing a task — which is what makes a
rig day productive and what lets an agent verify behaviour headlessly. Under
`cfg/dummy.txt` every one of them runs on a laptop and prints what it would have
done.

`cclab config show` printing the code table is how the Q4 bit-order hazard gets
caught by a human before it silently corrupts a session.

---

## Open interface decisions

1. **`Window` in `Session` or beside it?** (above) — leaning beside.
2. **Does `Trial` own the sample polling, or the frame loop?** The loop polls
   every frame regardless of state, so it is not the state machine's job; but
   something must associate a sample with a trial index. Proposal: the loop
   polls, `Session.samples` stamps with `trial.index`.
3. **Is `Paradigm` a Protocol or a plain module convention?** `DATA_CONTRACT.md`
   needs each paradigm to declare how its states map to the standard's event
   times. A Protocol makes that checkable; a convention is lighter. Leaning
   Protocol, because "checkable" is the whole argument of `TOOLCHAIN.md`.
4. **Python 3.12 vs 3.11.** `TOOLCHAIN.md` proposes 3.12 for `type` aliases and
   better `assert_never` inference. Confirm PsychoPy on the rig permits it.

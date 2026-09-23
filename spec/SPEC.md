# cclab-rig — specification

Status: **the library is built; the rig claim is not.** Everything in
`src/cclab_rig/` exists, passes ruff + mypy + pyright strict, and is covered by
tests that run headless. What remains unproven is the thing this whole repo is
contingent on -- that PsychoPy timing matches Psychtoolbox on the actual rig.
That is measured by `../mat_vs_py_bench` (a sibling checkout), which depends on
nothing here, and until it passes none of this should collect real data.

## Purpose

A Python/PsychoPy replacement for the lab's MATLAB/Psychtoolbox experiment
stack, structured as an installable library plus experiment templates.

Two things must be true for this to be worth doing:

1. **Timing is as good as the MATLAB stack.** Unproven until the benchmarks run
   on the rig. Everything else is contingent on this. See
   `../mat_vs_py_bench/README.md`.
2. **A new experiment is easier to write than the MATLAB equivalent.** Target:
   a working task in ~150 lines that a first-year grad student can read
   top-to-bottom and understand.
3. **Output drops into the lab's existing data standard unchanged.** We are not
   proposing a parallel convention. See *Lab data standard* below.

## Hardware inventory

Established by reading `cclab_movie_project/Code/cclab-matlab-tools/`.

| Function | Hardware | MATLAB | Python |
|---|---|---|---|
| DAQ | **NI PCIe-6351** (X-series) | DAQ Toolbox | `nidaqmx` (same NI-DAQmx C driver) |
| TTL sync | digital out `port0/line3,4,5,7` | `cclabPulse('A')` | `nidaqmx` DO task |
| Reward | analog out `ao0`, 5V @ 5kHz → NE-4000 syringe pump | `cclabReward(msec,n,gap)` | `nidaqmx` AO buffered write |
| Joystick | analog in `ai0`/`ai1`, 3-level threshold | `cclabJoystickPos()` | `nidaqmx` AI task |
| Eye | EyeLink | `Eyelink()` mex | `pylink` |
| Display | PTB `Screen()` | Psychtoolbox | PsychoPy |

Two rigs, `rig-left` and `rig-right`, near-identical. Wiring differences are
captured in config (see below), not in code.

### Reward is a gate, not a pulse

`cclabReward` writes a sample array to `ao0` at 5kHz: 50ms of 0V, then `n`
blocks of 5V lasting `msec` each separated by `gap` ms, then 50ms of 0V. While
the line is high the pump motor runs and juice flows. `msec` is valve-open
duration, i.e. volume.

`cclab-matlab-tools/rewardtiming.md` measures reward onset at **~170ms after the
preceding TTL falls** — that is syringe-pump mechanical latency, identical in any
language, and irrelevant to the 5ms budget. The 5ms budget is about
*stimulus onset ↔ TTL ↔ neural clock* only. Do not let these be conflated.

### Config: `cfg/*.txt`

The lab already has a wiring map, and we keep reading it rather than inventing a
new format. It is tab-separated, one line per channel, with `#` comments. This
is `cfg/rig-right.txt` verbatim:

```
j	reward	ni
A	digout	ni	port0/line4
B	digout	ni	port0/line3
C	digout	ni	port0/line5
D	digout	ni	port0/line7
H	joystick	ni	ai0	3.8	1.2
```

Columns: **label**, **kind**, **device**, **channel**, then for joystick axes two
**calibration voltages**.

Three corrections to what an earlier draft of this section claimed, all found by
vendoring the real files as test fixtures. They matter because code was written
against the wrong version:

- `rig-right.txt` has **one** joystick axis, not two, calibrated `3.8 / 1.2`.
  (An earlier draft invented `2.901 / 2.092`.)
- the real `cfg/dummy.txt` ships joystick lines with **no calibration at all**,
  so calibration cannot be a required field.
- `cfg/mcc.txt` has digout lines with **no channel**, because MCC configures the
  port globally (`g_dio.digout.port = 0`). A parser that required a channel on
  every non-reward line would reject the lab's own config.

What it is for, concretely:

- **`A` → `port0/line4`** is a *wiring map*. The BNC connector on the breakout
  box is physically labelled "A". Code says `pulse("A")`; this file is the only
  place that knows "A" means pin `port0/line4`. Rewire the box, edit one line.
- **`3.8` / `1.2`** are *measured joystick calibration voltages*. Someone
  physically moved the joystick to the threshold displacement, read the
  voltmeter, and wrote them down. These are physical facts about one specific
  joystick. Their **order** is load-bearing: `getJoyPos` derives the sign from
  it, so swapping them inverts the axis.
- **`device`** is `ni`, `mcc`, or `none`. `none` is dummy mode — same code path,
  no hardware. This is how off-rig development works today and it already
  satisfies P12. `cclabInitDIO.m` refuses to mix `ni` and `none` in one file,
  and so do we, at startup (P16).

We parse this format directly in Python. No conversion, no TOML port. Reasons:
the calibration numbers are measured values that must not be retyped; and during
the transition both MATLAB and Python have to run on the same rig and must agree
about which BNC is which. One file, one truth.

## Architecture

As built. Two names changed from the original proposal and the code is now the
authority: the hardware package is `rig/` rather than `io/`, and the state
machine is `fsm.py` rather than `trial.py`.

```
src/cclab_rig/
  types.py          NewType per united quantity; LineSet, JoystickPos
  errors.py         CclabRigError; StartupError vs HardwareError (P16)
  clock.py          the only timestamp source, monotonic (P2/P3)
  rig/config.py     cfg/*.txt parser, code_table(), joystick thresholding
  rig/base.py       Protocols: DigitalIO, EventCodeEmitter; reward_waveform()
  rig/dummy.py      records calls, no hardware
  rig/nidaq.py      nidaqmx backend
  rig/_nidaqmx.py   typed seam over the untyped driver
  rig/mcc.py        declared stub (P11)
  rig/codes.py      LineWordCodes | ExternalCodes | SerialCodes -- the Q4 seam
  eye/base.py       Protocol: start, stop, gaze, message, calibrate
  eye/eyelink.py    pylink backend; ScreenGeometry does deg<->pix
  eye/mouse.py      dummy backend, injected position source
  eye/eyna.py       declared stub (P11)
  fsm.py            Trial[S: StrEnum]; the event choke point (P8)
  events.py         Event, EventSink, CSV writer
  samples.py        Sample, SampleSink, CSV writer
  paradigm.py       Paradigm Protocol; projection onto CCLabDataOrg 5.4
  session.py        Session, open_session(), SessionPaths, DebugConfig
  cli.py            uv run cclab ...
templates/          runnable example experiments
spec/               this
```

Deliberately absent, not forgotten: `display.py` (a PsychoPy window -- deg<->pix
already lives in `eye/eyelink.py` as `ScreenGeometry`, and a window belongs with
the first task that needs one) and `log.py` (JSONL diagnostics, P7).

Build order is **benchmarks first, library extracted from them**.
`../mat_vs_py_bench` deliberately does not depend on this repo -- only on `nidaqmx`,
`psychopy`, `numpy` -- so it can be run and published on its own. Whatever it
needed twice is what the library should expose; designing the library first
means guessing.

## Lab data standard — where we fit

The lab already has a drafted standard: **`CCLabDataOrg`**
(`~/dev/research/research_infra/CCLabDataOrg`), covering directory hierarchy,
controlled vocabulary, a master `sessions.csv` index, and a per-task `task.mat`
"grab-and-go" metafile built by `BuildRecordingMeta.m` from Kilosort output,
synced event codes, and a behavioural `.mat`.

**We are one leaf of that tree, not a competing convention.** A `cclab-rig`
session produces exactly two things inside a task block:

```
<probe>/<animal>/<animal>_<YYYYMMDD>_<area>/<task>/
  raw/
    behavior/   <- us: trials + events
    eyelink/    <- us: the EDF
  processed/    <- someone else (kilosort, phy, lfp, events, eye)
  derivatives/  <- projects
  task.mat      <- BuildRecordingMeta.m assembles this from all of the above
```

Scoping it this way is deliberate. "Here is a lab-wide data standard" invites an
argument with work someone is already invested in; "here is a task that writes
directly into the standard you drafted" does not.

### Field mapping

Our tables map onto `meta` without a translation layer:

| ours | theirs |
|---|---|
| `trials.csv` | `meta.trials` |
| `events.csv` | `meta.events` (`event_codes`, `event_times_s`) |
| `samples.parquet` | `processed/eye/` |

The mapping for events is close to exact. `CCLabDataOrg` §5.4 specifies these
per-trial event times:

```
t_fix_on  t_cue_on  t_cue_off  t_delay_on  t_delay_off  t_go  t_sacc_onset  t_reward
```

That is a state-transition table flattened to one row per trial. Our event log
pivots straight into it, so the template emits the standard's fields natively
rather than needing a converter. This is strong independent support for the
state machine being the single event choke point (P8) — the lab's own standard
already assumes the data has that shape.

Note what this implies about scope: the standard says *"Every `spikes_by_trial`
alignment is derived from these event times."* Those timestamps are load-bearing
for all downstream neural analysis. The timing benchmarks are not only about
whether we hit 5ms — they are about the quality of the numbers this entire
standard rests on.

### Open question the standard already asks

`CCLabDataOrg` §3 poses, unprompted:

> should this be a `.mat` file, or a `.txt` file each lab member can plug into
> their programming language of choice?

This is the opening for the open-formats argument, and it matters that it is
*their* question rather than our imposition. The answer we would give: CSV for
tables, Parquet for dense arrays, JSON for metadata — each with a native MATLAB
reader (`readtable`, `parquetread`, `jsondecode`), so nobody loses an existing
workflow.

The honest caveat, which should be stated rather than hand-waved:
`meta.spikes.spike_times_cell` is a ragged cell array (variable-length spike
trains per unit). That is the one structure `.mat` genuinely handles well and
flat CSV handles badly. Parquet does it with list columns, but that part of the
proposal needs real care, not assertion.

### Divergences between their doc and their code

Recorded here because they affect what we build against, and because they are
small enough to be useful first contributions rather than criticism:

- **`session_id`.** Doc §2.2 specifies `<animal>_<YYYYMMDD>_<area>`
  (`venni_20250731_SEF`). `BuildRecordingMeta.m` builds
  `sprintf('%s_%s_%s', subject, date, task)` → `Venni_040825_MGSDiffDir`: wrong
  case, `MMDDYY` (the format the doc argues against), and task where area
  belongs. The doc's own primary-key rule — identical across folder, table row,
  and metafile — is broken by the builder.
- **Vocabulary drift.** Doc says `venni`; code says `Venni`. Doc's task list has
  `mgs`/`mgsVarDelay`; the code and the example tree use
  `MGSDiffDir`/`mgsDiffDir`, which is not in the vocabulary.
- **Duplicated trial fields.** Doc §5.3 lists `trial_success`, `x_sp`, `y_sp`,
  `reward_amount`, `trial_start_times` under `meta.spikes`, but those are
  trial-level and already in `meta.trials`. Two copies will diverge. `loadSpikes`
  does not actually do this — here the doc is wrong and the code is right.
- **Documented but unbuilt.** `spikes_by_trial` gets a NOTE in §5.3 but is
  neither listed nor built; same for `peak_channel`, `layer`, `resp_type`,
  `ei_type`, `timescale_tau`. Reasonable as forward declarations, but nothing
  marks them as not-yet-implemented (P11).
- **Machine-specific paths.** `BuildRecordingMeta.m` has
  `addpath('C:\Users\tphamel\Desktop\Taylor\...')` in the function body plus
  absolute `cfg` paths. Runs on one machine. Least contentious thing to fix and
  the natural wedge for the reproducible-environment argument.

Already good practice there, worth matching rather than reinventing:
`loadBehavior` hard-errors on a behavioural/neural trial-count mismatch instead
of silently truncating. That is our P16.

## The two data streams

Per P6, discrete and continuous data are separate from the start.

### Events — `events.csv`

One row per discrete occurrence. Written by exactly one function.

| column | meaning |
|---|---|
| `trial` | trial index |
| `from_state` | state departed |
| `to_state` | state entered |
| `t` | transition time (flip-derived where visual) |
| `pulse` | TTL line label fired, or empty |
| `event_code` | integer code sent to the neural system, or empty |
| `t_pulse` | when the TTL call actually returned |

`pulse`, `event_code`, and `t_pulse` answer three different questions.

`pulse` is *which wire* — the label `"A"`, matching the BNC on the breakout box.

`event_code` is *what the neural system will record*. `CCLabDataOrg` reads
`sync_event_codes.npy`, whose column 2 is milliseconds on the neural clock, and
whose codes are integers (`4` = trial start, `1` = trial attempt). Those codes,
not line labels, are what downstream alignment joins on, so the event log has to
carry them.

`t_pulse` is *when it actually happened*, measured after the call returned, not
assumed. `t_pulse - t` is the software-side sync error, and it should be logged
every trial forever rather than only during validation, so drift shows up in the
data instead of as a surprise six months later.

**Unresolved and blocking the `pulse()` signature:** how a multi-bit event code
is physically emitted. `cfg/rig-right.txt` configures four digital lines (A–D),
which would give 16 codes if strobed as a word — but `cclabPulse` pulses lines
individually and nothing in `cclab-matlab-tools` obviously assembles a code. It
may be that codes reach the neural system by another route entirely. This must
be answered before `pulse()` is designed; see *Open questions*.

### Samples — `samples.parquet`

One row per sample, at tracker rate. Gaze x/y/pupil, joystick, any analog. Fed
by a separate choke point, buffered in RAM, flushed per trial.

### Behaviour

Trial-level behavioural data is a third, small table: `trials.csv`, one row per
trial. It is not the event log — the event log is temporal, this is categorical.
Joined on `trial`.

Columns follow `CCLabDataOrg` §5.4 rather than being invented: `trial_success`,
`x_sp`, `y_sp`, `reward_amount`, `target_group`, `target_angle_deg`, `block`,
`delay_ms`, plus the per-trial event times pivoted out of the event log. New
paradigms add columns; they do not rename these.

## Format decisions

| Use | Format | Why |
|---|---|---|
| Events, trials | CSV | Small, `cat`-able, universal |
| Samples | Parquet | Columnar, typed, compressed, native readers in Python/R/MATLAB |
| Metadata | JSON | Machine-written sidecar |
| Config | existing `cfg/*.txt` | Already exists, shared with MATLAB |
| Diagnostics | JSONL | Queryable with duckdb instead of grep |

Escape hatch, no code required:

```
uvx duckdb -c "select * from 'samples.parquet' limit 10"
```

Plus `cclab dump samples.parquet` for people who would rather not learn duckdb.

### On npy and NWB

`.npy` is nearly free — numpy is already a dependency, `np.save` is one line.
Adding it as an alternate sample writer costs almost nothing, so it goes in as a
fallback if Parquet ever fights us on the rig machine.

**NWB is deferred, deliberately.** It is the real neuroscience standard and it
is probably where this ends up, but writing valid NWB means committing to a
full metadata schema — subject, session, electrode geometry, device
descriptions — that we do not have settled and that would be guessed. Guessing
it now produces NWB files that are technically valid and scientifically wrong,
which is worse than not having them.

The mitigation is cheap: sample and event writing already go through a choke
point (P8). Adding an NWB writer later is one new class implementing one
interface, converting data we already have. Nothing about today's design blocks
it. It is on the timeline for after the first dataset exists, when the metadata
is known rather than invented.

## State machine

Ported from `cclab-matlab-tools/statemgr.m`, which already does the important
part: record when each state started.

The addition is that the transition function is also the event-log choke point.
The task file says what changed; the machinery handles timestamping, logging,
and TTL:

```python
if trial.state == "fixate" and in_window(gaze, fix_win):
    trial.to("movie", t=win.flip(), pulse="A")
```

`t=win.flip()` matters: the timestamp is the actual photon time the flip
returned, not whenever a logging line happened to execute. Because there is one
call site, every experiment in the lab logs identically, one analysis script
reads all of them, and improving the timestamp improves it everywhere.

### On flexibility

The state machine is the choke point for *discrete events*. It is deliberately
not the path for everything:

- **Continuous data** (gaze, joystick, future analog) goes through the sample
  stream, polled every frame regardless of state. Not conditional on transitions.
- **Non-transition events** (a reward delivered mid-state, a manual key press,
  an experimenter note) call `trial.mark("reward", t=..., volume=...)` — same
  choke point, same table, no state change required.
- **New input devices** implement a Protocol and get polled in the frame loop.
  Adding a lick sensor or a second analog channel does not touch the state
  machine at all.

So the pattern is: one function for "something discrete happened", one for
"here is a sample", and the frame loop drives both. A transition is just the
most common kind of discrete event, not the only one.

## Failure handling

Per P14/P15. Session wrapped in `try/finally`. Files opened once, appended to,
flushed after every trial. `KeyboardInterrupt`, hardware exception, or crash all
land in the same cleanup path: flush buffers, close files, release DAQ and
tracker. Worst case loses the in-progress trial only.

## Open questions

Ordered by what they block.

**Blocks the `pulse()` API design:**

- **How are integer event codes physically emitted?** `CCLabDataOrg` consumes
  `sync_event_codes.npy` with codes like `4` (trial start) and `1` (attempt),
  but `cclabPulse` pulses named lines one at a time. Are codes strobed as a word
  across A–D (16 values), sent over a separate serial/digital route, or produced
  by the acquisition software rather than the task? Everything about the event
  API depends on this and it is cheap to answer by asking.

**Blocks a clean benchmark run:**

- Is a photodiode available in the lab? Blocks T2, the decisive test. **Confirm
  before booking rig time** — without it the day is largely wasted.
- Rig PC specs: Windows version, GPU, monitor model and refresh rate. The
  numbers are not interpretable without these recorded alongside.
- Can both MATLAB and Python arms run in one session without re-cabling? If the
  BNC has to move between arms, the comparison weakens and the change must be
  noted in the results.
- Neural acquisition system and how it timestamps TTL input. Neuropixels implies
  SpikeGLX or OpenEphys; the obligation is the same either way (emit, log), but
  the sync channel wiring needs confirming.

**Blocks writing into the lab tree:**

- Which `session_id` convention wins in practice — the doc's
  `<animal>_<YYYYMMDD>_<area>` or the builder's `<Subject>_<MMDDYY>_<Task>`?
  We should write whatever `BuildRecordingMeta.m` actually consumes, then help
  fix the divergence rather than picking a side unilaterally.
- Is `mgsDiffDir` / `MGSDiffDir` an accepted task token? It appears in the tree
  and the builder but not the controlled vocabulary.
- Where does behavioural output actually land today — `raw/behavior/<trials>.mat`
  per the doc, or wherever the current PTB task happens to write? Match reality
  first, standard second.

**Answered, kept for the record:**

- Reward line `j` has no channel in `cfg/rig-right.txt`: `ao0` is hardcoded in
  `cclabInitDIO.m` (~line 70), not configured.

# cclab-rig — current state

Rolling state note. Supersedes the old scratch pickup file.
Written 2026-08-25.

---

## Where things are

```
research_infra/
  psychopy_template/          <- this repo (cclab-rig)
    spec/PRINCIPLES.md        16 rules, each with the problem it prevents
    spec/SPEC.md              hardware, architecture, data contract, open questions
    spec/TIMELINE.md          the pre-registered criterion; why infra is timeboxed
    cclab_movie_project/      submodule, read-only, source of hardware truth
      Code/cclab-matlab-tools/  the DAQ layer we are replacing
    RoSE_Task_Code/           submodule, read-only, source of task structure
    init_todo.md              original brainstorm, superseded by spec/
  mat_vs_py_bench/            <- benchmarks, moved out, NOT yet a git repo

~/dev/research/research_infra/CCLabDataOrg  <- lab data standard, someone else's, 2 commits
```

`spec/` is committed. `mat_vs_py_bench/` is a real repo with an org remote and a
clean tree.

**Partly superseded, 2026-09-23.** This note was written before any code
existed, and a few statements below have expired — most visibly the claim that
nothing in `src/cclab_rig/` should be written yet. Stages 0–2 of `TODO.md` are
now complete and green under ruff + mypy + pyright strict with 190 headless
tests; `TODO.md` carries live status and `SPEC.md`'s architecture section is the
authority on layout.

What has **not** changed is the part that matters most, so the reasoning below
stands as written: no NI card, no EyeLink, no animal, and no timing measurement.
The rig work is still timeboxed and still gated on `mat_vs_py_bench`.

---

## The one-paragraph state

The lab runs MATLAB/Psychtoolbox on NHP rigs with an **NI PCIe-6351** for TTL
sync and juice reward, EyeLink for gaze, Neuropixels for spikes. The plan is a
Python/PsychoPy replacement, structured as a library plus templates. **The whole
thing is contingent on one unproven claim: that PsychoPy's stimulus timing is as
good as Psychtoolbox's.** `mat_vs_py_bench` exists to settle that, and nothing in
`cclab-rig` should be built until it does.

Separately, the paper deadline (preprint before grad apps, early December) runs
through a *reanalysis* that needs none of this. So the infra is deliberately
timeboxed: one rig day to answer the timing question, then go do the science.

---

## What was established, so it isn't re-derived

**Hardware migration is low-risk and small.** The entire hardware surface of the
existing task is four calls: `cclabInitDIO`, `cclabPulse`, `cclabReward`,
`cclabCloseDIO`. The card is an NI PCIe-6351 driven through MATLAB's DAQ
Toolbox; Python's `nidaqmx` wraps the *same* NI-DAQmx C driver. Not a rewrite.

**Reward is analog, not digital.** `ao0`, 5V buffered waveform at 5kHz into an
NE-4000 syringe pump. High = motor running = juice. `msec` is valve-open time,
i.e. volume. Pump mechanical latency is ~170ms (measured in their
`rewardtiming.md`) and is **irrelevant to the 5ms budget** — that budget is
stimulus↔TTL↔neural only. Do not let those get conflated in conversation.

**`cfg/*.txt` is the wiring map, and we keep reading it.** It maps BNC labels to
pins (`A` → `port0/line4`) and holds measured joystick calibration voltages.
Earlier plan was to port it to TOML; that was dropped. Reasons: the voltages are
measured physical facts that must not be retyped, and during the transition both
stacks run on the same rig and must agree about which BNC is which.

**Timing risk is not Python.** Ranked jitter sources: display/vsync (ms) > OS
scheduling (100s of µs) > GC pause (rare, multi-ms) > DAQ driver (10s of µs) >
interpreter (10s of ns). The interpreter is last by four orders of magnitude.
The real failure mode is **dropped frames under load**, which is code discipline
— which is what `spec/PRINCIPLES.md` exists to enforce.

**The criterion, and why it is phrased that way.** A *constant* offset is not an
error: a reliable 8ms lag is subtracted in analysis at zero cost. Jitter is what
destroys a PSTH, because its value on any given trial is unknown. So: SD < 1ms,
p01–p99 within 5ms, median offset reported and subtracted, PsychoPy within 2× of
PTB. **Agree this with Xiaomo before measuring** — agreed after the fact, any
result is arguable.

**The lab standard already exists** (`CCLabDataOrg`), and we scope ourselves to
one leaf of its tree rather than proposing a parallel convention. Its
`meta.trials` event-time fields are literally a state-transition table flattened
per trial, which independently validates the FSM-as-choke-point design. Its §3
asks, unprompted, whether the metafile should be `.mat` or something
language-neutral — that is the FOSS opening, arriving as *their* question.

---

## Decisions already made — do not relitigate

| Decision | Why |
|---|---|
| Windows, indefinitely | rigs are Windows; NI + EyeLink + PsychoPy best-tested there |
| `uv` as runner and lockfile | deterministic, native on Windows, no bash |
| CSV events/trials, Parquet samples | open, typed, native MATLAB readers |
| NWB deferred | valid NWB needs a metadata schema we would be guessing |
| No Rust yet | only justified if measured DIO jitter exceeds budget |
| No background threads | GIL switch interval defaults to 5ms = the whole budget |
| Benchmarks in their own repo | standalone, publishable, no dependency on this |
| Build benchmarks before library | library gets *extracted* from them, not guessed |
| Parse `cfg/*.txt`, no converter | shared truth with MATLAB during transition |
| `trial.to(...)` not `fsm.to(...)` | reads as English at the call site |
| Two streams: events + samples | different shapes, rates, readers |
| Three tables: events, trials, samples | temporal / categorical / continuous |

---

## Open, in priority order

**Blocks the `pulse()` API — cheapest to resolve, just ask:**

- How are integer event codes physically emitted to the neural system?
  `CCLabDataOrg` reads codes like `4` (trial start) and `1` (attempt) from
  `sync_event_codes.npy`, but `cclabPulse` pulses named lines one at a time.
  Strobed word across A–D? Separate serial route? Produced by acquisition
  software rather than the task? The event API depends on the answer.

**Blocks a clean benchmark day:**

- **Does the lab have a photodiode?** Blocks T2, the only decisive test.
  Confirm *before* booking, or the day is largely wasted.
- Rig PC specs: Windows version, GPU, monitor model, refresh rate.
- Can both arms run in one session without re-cabling?
- Which neural system receives the TTL and how it timestamps input.

**Blocks writing into the lab tree:**

- Which `session_id` convention actually wins — the doc's
  `<animal>_<YYYYMMDD>_<area>` or the builder's `<Subject>_<MMDDYY>_<Task>`?
  Write what `BuildRecordingMeta.m` consumes; raise the divergence separately.
- Where does behavioural output land today, really?

---

## Next actions

1. ~~Init `mat_vs_py_bench` as a git repo and push.~~ **Done** — remote is
   `UCDavis-CognitiveControlLab/mat_vs_py_bench`, 2 commits, tree clean.
2. **Confirm the photodiode exists.** Everything else on the rig day depends on it.
3. **Agree the criterion with Xiaomo**, in advance, in writing.
4. Book the rig. Run `preflight.py` first, then T0/T1/T2/T4 both arms.
5. Write T3 (load test) — deliberately deferred until T1/T2 show where the
   margin actually is.
6. Then stop, and go do the reanalysis.

`src/cclab_rig/` is written (2026-09-23) — that half of this item is done.
`README.md` is still unwritten, and still correctly so: it is `TODO.md` item
3.4, to be written last, describing what exists rather than what is intended.

---

## Unresolved threads from conversation

- Analysis work goes in a **separate repo** (different lifecycle, heavy deps).
  Resolved 2026-08-25: that repo is `CogCtrlLab/ethological_salience_MM`, and
  its README carries the cross-project plan and dependency tree. Analysis comes
  *before* this repo in the ordering; nothing here is on the paper's critical
  path.
- Whether to offer the `CCLabDataOrg` doc/code divergence fixes as a first
  contribution. Listed in `spec/SPEC.md`; low cost, good will, no rush.
- `assignGroupMGS`'s 6-position branch uses keys `[45 0 -45 -135 180 135]` —
  8-direction minus the verticals rather than 6 evenly spaced. Probably
  intentional; worth confirming, not a bug report.

---

## Tone note for the proposal, when it happens

Lead with the photodiode histogram against a pre-agreed criterion. Do **not**
lead with the language microbenchmark (T4) — it wins an argument nobody is
having and makes the case look naive. T4 is one ruling-out slide, no more.

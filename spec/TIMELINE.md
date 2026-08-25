# Timeline

Anchor: **preprint submitted before grad applications, early December 2026.**

## The load-bearing observation

The template is **not on the critical path to the preprint.**

The paper is a reanalysis: existing data, meaning maps recast as concept maps
for ethological salience. That path needs no new data collection and no
PsychoPy. It runs entirely through the analysis repo.

What the rig work *is* on the critical path for:
- knowing whether a Python stack is viable at all, before designing a paradigm
  around it (an unrecoverable hole if answered late)
- new data collection, **if** the reanalysis turns out to need it
- the lab-org / FOSS proposal, which is a supporting artifact

So the infra is timeboxed. A preprint beats a framework in a grad application;
a framework with real timing numbers and one real task behind it is a strong
second artifact, and a framework with neither is a liability.

## Now — validation (target: one booked rig day)

| | |
|---|---|
| Agree the criterion with Xiaomo **in advance** | see below |
| Confirm a photodiode exists in the lab | blocks T2 |
| Write T0, T1, T4 in `../mat_vs_py_bench` | runnable off-rig |
| Book rig-right, run T0–T3, both arms | one day |
| Produce the one-slide result | histogram + table |

Then **stop and go do the reanalysis.**

### The criterion, stated before measuring

Pre-registering this matters more than the number itself. Agreed after the fact,
any result is arguable; agreed in advance, the measurement decides.

The key distinction to raise with Xiaomo: **a constant offset is not an error.**
If PsychoPy's stimulus onset is reliably 8ms after the TTL, every trial, that is
a number you subtract in analysis and it costs you nothing. What actually
destroys a PSTH is *jitter* — the trial-to-trial variability, which cannot be
corrected because you do not know its value on any given trial.

So "mean + SD under 5ms" is close but measures slightly the wrong thing.
Proposed instead:

- **Jitter (SD) of flip-to-TTL offset < 1ms.** This is the real requirement.
- **99th percentile within 5ms of the median.** Catches rare bad frames, which
  a mean and SD hide.
- **Median offset: any stable value, reported and subtracted.**
- **PsychoPy's jitter within 2× Psychtoolbox's**, measured same rig, same day.

Is SD < 1ms realistic? Yes — a vsync-locked display path is typically well under
0.5ms SD, because flips are quantised to the refresh clock. The failure mode is
not gradual degradation, it is *dropped frames*: a whole 16.7ms miss, occasional
and load-dependent. That is why the percentile bound is there and why T3 runs
the test under realistic load. Expect the answer to be "excellent, plus N
dropped frames per 10k" — and then the work is driving N to zero, which is code
discipline, not language choice.

## Next — reanalysis (the paper)

Runs in the analysis repo, not here. Rig work resumes only if it produces a
blocker or the reanalysis turns out to need new collection.

## Then — template, incrementally

Grown from the actual memory-guided-saccade or freeviewing task, not built
speculatively. Order:

1. `io/` — extracted from what the benchmarks needed
2. `trial.py` + `samples.py` — the two choke points
3. `eye/eyelink.py` + `eye/mouse.py`
4. First real task on top of it
5. `templates/` — generalised from that task once it works
6. Lab-org proposal, with timing numbers attached

Written as small commits, read line by line. The point of starting with the benchmarks
is that it is small enough to fully understand, and you cannot defend the
numbers in lab meeting otherwise.

## In parallel — the lab standard

`CCLabDataOrg` (`~/dev/research/CogCtrlLab/CCLabDataOrg`) is being drafted now
by someone else in lab. Two commits so far. This changes the lab-org proposal
from "here is a standard I wrote" to "here is a contribution to the standard you
are writing", which is a much better position and costs nothing.

It is also **not on the critical path** and should not become a project. The
useful moves, in order of cost:

1. **Read it and align to it.** Done — `spec/SPEC.md` now maps our tables onto
   `meta.trials` / `meta.events` and scopes us to one leaf of their tree.
2. **Answer the open question they already asked.** §3 asks whether the metafile
   should be `.mat` or something language-neutral. Answering that with CSV /
   Parquet / JSON — each with a native MATLAB reader — is the entire FOSS pitch,
   delivered as a reply rather than a proposal. Include the ragged
   `spike_times_cell` caveat honestly.
3. **Offer the small doc/code divergence fixes** listed in `spec/SPEC.md`
   (`session_id` format, vocabulary case, duplicated trial fields, the hardcoded
   `C:\Users\tphamel\...` path). Small, concrete, useful, and they establish
   that we read the thing carefully.

Timebox this the same way as the infra. It is a relationship-building activity
with a real technical payoff, not a deliverable with a deadline.

## Deferred, with triggers

| Thing | Build when |
|---|---|
| NWB writer | first dataset exists and metadata schema is known |
| Eyna backend | a project actually needs it |
| Rust DAQ daemon | measured DIO jitter exceeds budget — **not before** |
| Joystick support | a task needs it |
| Linux / RHEL rigs | Windows stack is proven and boring |
| Video paradigms | static-image paradigm is running |
| Writing `task.mat` directly | `BuildRecordingMeta.m` proves insufficient — until then, feed it, do not replace it |

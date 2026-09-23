# Data contract, and where it conflicts with the lab standard

Status: **proposed**, 2026-09-22. Decision level: interface.

Two jobs. First, define what a `cclab-rig` session writes. Second — and the
developer asked for this explicitly — **make the conflicts with
`CCLabDataOrg` loud** rather than quietly absorbing them, and record what the
standard could gain from resolving them.

`CCLabDataOrg` lives at `research_infra/CCLabDataOrg/`, not
`CogCtrlLab/CCLabDataOrg` as `SPEC.md` and `STATE.md` still say. Those need
correcting.

Nothing here is a criticism of a document that is openly a draft and is being
written by someone else while we build against it. Divergences are recorded so
that they are *discussable* — several of them are the kind of thing that is
free to fix now and expensive to fix after two years of recordings.

---

## What we write

Three tables plus a metadata sidecar, per `PRINCIPLES.md` P6/P7/P9.

### `events.csv` — discrete, one row per occurrence

| column | meaning |
|---|---|
| `trial` | trial index |
| `from_state` | state departed (enum value) |
| `to_state` | state entered, or `""` for a `mark()` |
| `kind` | `transition` \| `mark` |
| `what` | mark label, or `""` |
| `t` | measured time; flip-derived where visual |
| `pulse` | line set asserted, e.g. `"A"`, `"AC"`, or `""` |
| `event_code` | integer emitted to the neural system, or `""` |
| `t_pulse` | when the emitting call returned, or `""` |

`t_pulse - t` is the software-side sync error. It is written every trial in
every session, not only during validation, so drift appears in the data rather
than as a surprise six months later.

### `trials.csv` — categorical, one row per trial

Columns follow `CCLabDataOrg` §5.4 where the paradigm has the concept, plus the
paradigm's own. See *The MGS-shape problem* below for how "where the paradigm
has the concept" is decided.

### `samples.parquet` — continuous, one row per sample

Gaze x/y/pupil, joystick, any analog, stamped with `trial` and `t`.

### `session.json` — metadata sidecar

Subject, task, `session_id`, rig config path and its hash, library version,
git commit, screen geometry, interpreter and dependency versions, and the
**event-code table** (see the bit-order hazard, below).

---

## The MGS-shape problem — our main divergence

`CCLabDataOrg` §5.4 specifies these per-trial event times:

```
t_fix_on  t_cue_on  t_cue_off  t_delay_on  t_delay_off  t_go  t_sacc_onset  t_reward
```

That is a memory-guided saccade task flattened to one row per trial. It is a
good design *for MGS*. The standard's own §5.3 note makes it load-bearing:
*"Every `spikes_by_trial` alignment is derived from these event times."*

**A free-viewing movie task has no cue, no delay, and no go signal.**
`cclab_movie_project`'s exp_01 has trial start, fixation acquired, fixation
held, segment onsets and offsets (up to eight per trial), reward, and ITI. The
scientifically interesting event — a cut between video segments — has no
representation in §5.4 at all, and there are several of them per trial, so it
cannot have one: the schema is one row per trial and the events are many per
trial.

This is not a movie-task quirk. Any paradigm with a variable number of within-
trial events (RSVP, naturalistic viewing, self-paced reading, foraging) has it.

### Our resolution

**The event log is the truth; per-trial event-time columns are a projection of
it.** Each paradigm declares how its states map onto standard field names:

```python
class Paradigm(Protocol):
    name: str
    states: type[StrEnum]

    def standard_times(self, events: Sequence[Event]) -> Mapping[str, Seconds]: ...
```

- An MGS paradigm maps its states onto all eight §5.4 fields and emits them
  natively. `BuildRecordingMeta.m` reads it with no converter.
- A free-viewing paradigm maps `t_fix_on` and `t_reward`, declares the other six
  **absent**, and carries its many-per-trial segment events in `events.csv`
  where they belong.

Absent, not `NaN`. A `NaN` in `t_go` asserts that the trial had a go signal
whose time is unknown; the truth is that the concept does not apply. Six columns
of `NaN` on every trial of every free-viewing session is a schema lying about
its own applicability, and downstream code cannot distinguish "missing" from
"inapplicable".

### What we propose to the standard

Offered as a question, not a demand, and only after we have a working session to
point at:

> §5.4 is currently MGS-shaped. Could the mandatory core be the *event log*
> (`event_codes`, `event_times_s`, already in §5.5) with the per-trial event-time
> columns defined as a documented per-task projection of it? Tasks that have
> cue/delay/go keep exactly today's columns. Tasks that do not, or that have a
> variable number of within-trial events, stay representable without either
> inventing `NaN` columns or falling outside the standard.

The standard already contains the machinery for this — §5.5's `event_codes` /
`event_times_s` is the general form, and §5.4 is one projection of it. The
proposal is to say so, not to add anything.

---

## Other divergences, recorded

### 1. `session_id`: the doc and the builder disagree

| Source | Format | Example |
|---|---|---|
| Doc §2.2 | `<animal>_<YYYYMMDD>_<area>` | `venni_20250731_SEF` |
| `BuildRecordingMeta.m:78` | `<Subject>_<MMDDYY>_<Task>` | `Venni_040825_MGSDiffDir` |

Three conflicts in one field: capitalisation, `MMDDYY` (the format §2.2 argues
against by name, because it does not sort chronologically), and *task* where
*area* belongs. The doc's own design principle 0 — *"one primary key, identical
across the folder name, the master table row, and the metafile"* — is broken by
the builder.

**Impact on us:** we cannot name an output directory without picking a side.
**Our decision (P13):** write what the *code* consumes, so data loads today;
raise the divergence separately. **Still needs an answer** before we write into
the lab tree — this is Q7.

**Worth saying to the lab:** this one gets more expensive every recording. It is
a rename now and a migration script plus a provenance footnote later.

### 2. Vocabulary drift

Doc says `venni`; code emits `Venni`. Doc's task list has `mgs` / `mgsVarDelay`;
the example tree and the builder use `MGSDiffDir` / `mgsDiffDir`, which is not
in the controlled vocabulary at all. A controlled vocabulary with two spellings
is two vocabularies.

**Cheap fix worth proposing:** a `vocabulary.json` (or `.csv`) in the repo that
both the MATLAB builder and any Python tool read, instead of the list living in
prose in a `.md`. That makes the vocabulary executable and testable — you can
assert a `session_id` against it — and it is the natural first contribution.

### 3. Duplicated trial-level fields

§5.3 lists `trial_success`, `x_sp`, `y_sp`, `reward_amount`, `trial_start_times`
under `meta.spikes`, but those are trial-level and already in `meta.trials`. Two
copies of the same fact diverge; it is only a matter of which script updates
which.

Here the **doc is wrong and the code is right** — `loadSpikes` does not actually
duplicate them. Proposal: delete them from §5.3.

### 4. Documented but unbuilt, with nothing marking it

`spikes_by_trial` gets a NOTE in §5.3 but is neither listed in the field table
nor built. Same for `peak_channel`, `layer`, `resp_type`, `ei_type`,
`timescale_tau`. Forward declarations are reasonable; unmarked ones are a
person writing analysis against a field that does not exist. This is our P11
(*unimplemented is explicit*) applied to a document.

Proposal: a `status` column, or a `(planned)` marker.

### 5. Machine-specific paths in the builder

`BuildRecordingMeta.m` carries `addpath('C:\Users\tphamel\Desktop\Taylor\...')`
in the function body, plus absolute `cfg` paths. It runs on one machine.

This is the least contentious thing in the list to fix and it is the natural
wedge for the reproducible-environment argument, because the fix is small,
obviously good, and costs its author nothing.

### 6. `.mat` vs open formats — their question, not ours

§3 asks, unprompted: *"should this be a `.mat` file, or a `.txt` file each lab
member can plug into their programming language of choice?"*

Our answer: CSV for tables, Parquet for dense arrays, JSON for metadata — each
with a native MATLAB reader (`readtable`, `parquetread`, `jsondecode`), so
nobody loses a workflow.

**The honest caveat, which must be stated rather than hand-waved:**
`meta.spikes.spike_times_cell` is a ragged cell array — variable-length spike
trains per unit. That is the one structure `.mat` genuinely handles well and
flat CSV handles badly. Parquet does it with list columns, and MATLAB's
`parquetread` does not read those cleanly. So the honest recommendation is
*mixed*: open formats for trials/events/eye/LFP, and `.mat` or NPZ for ragged
spike data until someone has actually tested the round trip. Proposing "open
formats everywhere" without having tried `parquetread` on a list column is how
a good argument loses on a detail.

### 7. Practice already worth copying

`loadBehavior` hard-errors on a behavioural/neural trial-count mismatch instead
of silently truncating. That is our P16, arrived at independently. Worth saying
out loud when the conversation happens — the standard is not only a thing we
have notes about.

---

## The bit-order hazard, again, because it belongs in both documents

Event-code bit position is a digout line's **order of appearance in
`cfg/*.txt`**, not its pin number (`cclabInitDIO.m:125`: *"First channel will be
lowest order bit."*). Reordering lines in the config silently renumbers every
event code.

Mitigations, all of them cheap:

- `session.json` records the resolved code table for every session.
- `cclab config show` prints it for eyeballing before a run.
- `cclab config check` fails if the table changed against a recorded baseline.

**Unresolved (Q4 residue):** there is no strobe / data-valid line anywhere in
`cclab-matlab-tools`. Either the acquisition system latches the parallel lines
itself, or it records per-line edges and "codes" are per-line. One sentence to
Brinda decides which, and it decides whether `LineWordCodes` or `ExternalCodes`
is the default.

---

## Where a session lands

```
<probe>/<animal>/<session_id>/<task>/
  raw/
    behavior/    events.csv  trials.csv  session.json   <- us
    eyelink/     <session>.edf                          <- us
  processed/                                            <- someone else
  derivatives/                                          <- projects
  task.mat                                              <- BuildRecordingMeta.m
```

We write two leaves of someone else's tree and nothing else. That scoping is
deliberate: *"here is a lab-wide data standard"* invites an argument with work
someone is already invested in; *"here is a task that writes directly into the
standard you drafted"* does not.

**Open (Q-new):** where does behavioural output actually land today — the doc
says `raw/behavior/<trials>.mat`, but the current PTB tasks write to
`Output_exp01_transitions/<subID>_<timestamp>/` relative to the MATLAB working
directory. Match reality first, standard second. Needs one look at a real
session folder on the NAS.

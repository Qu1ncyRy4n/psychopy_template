# Pickup — cclab-rig

State of play as of **2026-09-24**, written so another machine (or another
person) can continue without the conversation that produced it.

Companion to `spec/TODO.md`, which is the task list. This file is the
orientation: what exists, what is proven, what is not, and how to check.

---

## Where things stand

`src/cclab_rig/` is a complete, strictly-typed experiment library with a CLI, a
runnable task, and a session verifier. **Stages 0, 1 and 2 of `spec/TODO.md`
are done; stage 3 has its first template.** Everything is committed and pushed.

The gate is green on Linux: `ruff format --check`, `ruff check` with
`select = ["ALL"]`, `mypy --strict` with `disallow_any_explicit`, `pyright`
strict, and **236 tests in ~2.2 s**.

### What green does *not* mean

Read it as **"no failure remains that static analysis could have caught"** —
which is exactly what `spec/TOOLCHAIN.md` claims, and no more.

Nothing here has touched an NI card, an EyeLink, or an animal:

- `rig/nidaq.py` is type-checked and reviewed, **never executed**. There is no
  NI simulator, and a mock would only assert that we call the API we already
  decided to call.
- `eye/eyelink.py` likewise — `pylink` is not installed off-rig.
- The premise the whole repo rests on — that PsychoPy's stimulus timing matches
  Psychtoolbox's — is **still unmeasured**. That is `../mat_vs_py_bench`'s job,
  and until it passes, nothing here should collect real data.

**Nothing in this library has run on Windows yet.** That is the single biggest
gap, and the checklist below is mostly about closing it.

---

## The two machines, and which to use

| | Mac (over SSH or local) | Windows lab box |
|---|---|---|
| Core library + tests | ✅ everything | ✅ everything |
| `ruff`, `mypy`, `pytest` | ✅ via `uv` | ✅ via `uv` |
| `pyright` | ⚠️ see below | ⚠️ see below |
| `nidaqmx`, the NI card | ❌ | ✅ **only here** |
| `pylink`, the EyeLink | ❌ | ✅ **only here** |
| PsychoPy window | possible | ✅ the one that matters |

**Prefer Windows.** The rig is Windows, the two backends that have never
executed are Windows-only, and the timing question is a Windows question. The
Mac is useful for a fast second opinion on the pure-Python core, nothing more.

**WSL is not a substitute for native Windows here.** WSL cannot see the NI
card, so `rig/nidaq.py` stays unexercised there. Use WSL only if native Windows
Python is being difficult, and treat a WSL pass as equivalent to a Mac pass.

---

## Getting it

The remote uses an SSH alias, `github-qu1ncy`, that is **home-manager-managed
and will not exist on the Mac or the Windows box.** It resolves to
`github.com` with the `id_ed25519_qu1ncy` key. On a new machine, clone with the
plain URL instead:

```bash
git clone git@github.com:Qu1ncyRy4n/psychopy_template.git
# or, if the key is not set up there:
git clone https://github.com/Qu1ncyRy4n/psychopy_template.git
```

Then:

```bash
cd psychopy_template
uv sync                 # creates .venv, installs from the committed lock
```

`uv` is the only prerequisite. It fetches its own Python 3.12; nothing else
needs installing for the core suite.

---

## The one Windows hazard already handled

Git for Windows defaults to `core.autocrlf=true`, which rewrites LF to CRLF on
checkout. `tests/fixtures/cfg/*.txt` are **byte copies** of the lab's own
wiring maps and a test says so, so a silent rewrite would make that claim
false. A `.gitattributes` now pins those (and the source files) to LF.

The parser itself tolerates CRLF — it strips per line — and there is now a test
asserting a CRLF config parses identically to an LF one. That mattered because
the failure mode is ugly: a trailing `\r` inside a channel name reads as
`no channel labelled 'ai0\r'`, which sends you hunting through the wrong file.

---

## What is worth knowing before you touch it

### The event-code bit-order hazard

Bit position in an event code follows a digout line's **order of appearance in
`cfg/*.txt`**, not its pin number (`cclabInitDIO.m:125` — *"First channel will
be lowest order bit"*). Reordering the config silently renumbers every event
code in every subsequent session.

Mitigations, all already in place: `cclab config show` prints the resolved
table, every session records it in `session.json`, and a test asserts that
reordering really does renumber.

### Four defects found by running rather than reasoning

Worth reading because they are the argument for the checklist below:

1. `gap_ms` defaulted to `0` where `cclabReward(msec, n=1, gap=50)` defaults to
   50. That would have poured `n` rewards as **one unbroken delivery** — n× the
   intended volume, with nothing in the log to distinguish it.
2. A transition carrying a `pulse` recorded no `t_pulse`, which downstream
   reads as a TTL missing from the neural record. `cclab session verify` now
   fails on it.
3. `--dummy` did not select the dummy wiring map, so the flag needed a second
   flag to work (P12 half-kept).
4. The frame loop free-ran off-rig, writing 5.6 M sample rows for five trials.

### Things deliberately absent

`display.py` (no PsychoPy here), `templates/freeview_movie.py` (needs a
display, and exp_01's clip duration is still undecided), `cclab preflight`,
Parquet samples, NWB. Each is in `spec/TODO.md` with what it waits on.

---

## Open questions that need a person, not a keyboard

These gate work that is otherwise ready. `spec/TODO.md` §Blocked has the full
text; in priority order:

1. **Is there a strobe / data-valid line?** Reading `cclab-matlab-tools`
   established that a strobed word already exists — `cclabPulse('AC')` raises
   both lines in one atomic write. What is unresolved is whether the
   acquisition system *latches* those parallel lines or records per-line edges.
   That decides whether `LineWordCodes` or `ExternalCodes` is the default;
   both are implemented and swapping them is one line. → **Brinda**
2. **Which `session_id` wins?** `CCLabDataOrg`'s document says
   `venni_20250731_SEF`; its own `BuildRecordingMeta.m` emits
   `Venni_040825_MGSDiffDir`. Three conflicts in one field. We cannot name an
   output directory without an answer. → **Orhan / the standard's author**
3. **Where does behavioural output actually land today?** The document says
   `raw/behavior/`; the PTB tasks write beside the MATLAB working directory.
   One look at a real NAS session settles it.
4. **Does a photodiode exist in the lab?** Blocks T2 in `mat_vs_py_bench`, the
   only decisive timing test. Confirm *before* booking rig time.
5. **Agree the acceptance criterion with Xiaomo, in writing, in advance:**
   SD < 1 ms, p01–p99 within 5 ms, median offset reported and subtracted,
   PsychoPy within 2× PTB. Agreed afterwards, any result is arguable.

---

## Map of what is where

| path | what it is |
|---|---|
| `README.md` | start here; what exists and how to run it |
| `spec/TODO.md` | the task list, with what each open item waits on |
| `spec/TOOLCHAIN.md` | the strictness bar, and what Python cannot give you |
| `spec/API.md` | the interface and why each shape is what it is |
| `spec/DATA_CONTRACT.md` | what a session writes; divergences from `CCLabDataOrg` |
| `spec/PRINCIPLES.md` | 16 rules; `tests/test_principles.py` enforces 12 |
| `spec/REFERENCES.md` | the read-only repos and what each settled |
| `templates/minimal_fixation.py` | the task to copy |
| `../mat_vs_py_bench/` | the timing question; depends on nothing here |
| `../../archive-ref/cclab-matlab-tools/` | the DAQ layer being replaced |

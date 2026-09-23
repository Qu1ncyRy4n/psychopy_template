# TODO — cclab-rig

Live task list. Plan and reasoning: `SPEC.md`, `API.md`, `DATA_CONTRACT.md`,
`TOOLCHAIN.md`. Written 2026-09-22.

Ordering follows `AGENTS.md` staged interface development: **API → CLI → (no GUI
yet) → (no network)**. Stage 0 comes before either because it is the gate that
makes the rest verifiable.

Every item names its **verification**, and every verification is runnable
headless on a laptop with no rig. That is a hard requirement, not a
convenience: it is what lets an agent implement and check these without a
booking, and it is the same property that makes the library developable at all
(P12).

Legend: `[ ]` open · `[~]` in progress · `[x]` done · **⛔** blocked

## Where this stands — 2026-09-23

**Stages 0, 1 and 2 are complete**, and stage 3 has its first template. The
library, the CLI, one runnable task and a session verifier exist and are green
under the full gate: `ruff format` + `ruff check` (`select = ["ALL"]`),
`mypy --strict` with `disallow_any_explicit`, `pyright` strict, and 235 tests,
in about 2.2 s.

What that does **not** mean. Nothing here has touched an NI card, an EyeLink or
an animal. `rig/nidaq.py` is type-checked and reviewed, never executed — there
is no NI simulator and a mock would only assert we call the API we chose to
call. The premise the whole repo rests on, that PsychoPy's timing matches
Psychtoolbox's, is still unmeasured and is `mat_vs_py_bench`'s job. Read the
green gate as "no failure remains that static analysis could have caught",
which is exactly what `TOOLCHAIN.md` claims and no more.

Four defects were found by *running* things rather than reasoning about them,
which is the argument for the headless-verification rule above:

- `gap_ms` defaulted to 0 where `cclabReward` defaults to 50, which would have
  poured `n` rewards as one unbroken delivery — `n×` the intended volume.
- `--dummy` did not select the dummy wiring map, so the flag needed a second
  flag to work (P12 half kept).
- a transition carrying a pulse recorded no `t_pulse`, which downstream reads
  as a TTL missing from the neural record. `cclab session verify` now fails on
  it, and that check is why the verifier exists.
- the frame loop free-ran off-rig, writing 5.6 M sample rows for five trials.

Remaining work is **2.6** (preflight), **3.2b** (the free-viewing template) and
**3.3** (`display.py`). The last two need PsychoPy, which is not installed
here, and 3.2b additionally waits on exp_01's own open question about clip
duration — building a playlist against a guessed `clipDur` would be the wrong
kind of done.

Everything else open is a **B item**: it needs a person, not a keyboard. Those
five should go out before the next implementation session, because three of
them gate work that is otherwise ready.

---

## Stage 0 — toolchain and scaffolding

The check loop must exist before the code it checks, or the strictness gets
retrofitted and every early file needs rewriting.

- [x] **0.1** `pyproject.toml`: ruff `select = ["ALL"]` + justified ignores,
      mypy strict + `disallow_any_explicit` + `warn_unreachable`, pyright
      strict, pytest config, per-file-ignores from `TOOLCHAIN.md`.
      *Verify:* `uv run ruff check .` and `uv run mypy` both exit 0 on an empty
      package.
- [x] **0.2** `justfile` with `check`, `check-fast`, `fmt`, `test`.
      *Verify:* `just check` runs all five commands and exits 0.
- [x] **0.3** `flake.nix` devShell (just, ruff, mypy, **pyright**, uv,
      python312) + `.envrc` with `use flake`. `pyright` comes from Nix, not
      pip — the PyPI package bootstraps Node at first run and fails in a
      sandbox (`RuntimeError: nodeenv failed`); `nix-shell -p pyright` gives
      1.1.414 directly.
      *Verify:* `nix develop -c just check` exits 0.
- [x] **0.4** Decide and pin the Python version. `TOOLCHAIN.md` proposes 3.12;
      `RoSE` pins 3.10 and `mat_vs_py_bench` allows 3.11.
      *Verify:* `uv sync --locked` succeeds; `uv run python -V` matches.
- [x] **0.5** `tests/test_principles.py` — the rules that are assertions, not
      prose: no module outside `events.py`/`samples.py` imports a concrete
      writer (P8); no backend import appears in `templates/` (P10); the
      beartype-decorated set excludes frame-loop modules (`TOOLCHAIN.md`).
      *Verify:* `uv run pytest tests/test_principles.py`.
- [x] **0.6** Delete the three files written against the old prose spec
      (`src/cclab_rig/{clock,io/base,io/config}.py`) and the `pyproject.toml`
      stub. They predate `API.md` and predate reading `cclab-matlab-tools`.
      *Verify:* tree matches `API.md` layout.

**⛔ 0.4 needs one fact:** whether PsychoPy on the rig constrains the
interpreter. Everything else in stage 0 is unblocked.

---

## Stage 1 — API

Ordered so each item is independently testable and independently committable.

### 1a. Foundations

- [x] **1.1** `types.py` — `Seconds`, `Millis`, `Volts`, `Degrees`, `Pixels`,
      `EventCode`, `TrialIndex`, `JoystickPos`, `LineSet`.
      *Verify:* a test asserting `Millis` and `Seconds` are not
      interchangeable under mypy (`# type: ignore[arg-type]` round trip).
- [x] **1.2** `errors.py` — `CclabRigError` hierarchy.
      *Verify:* every raise site in the package uses a subclass (ruff + a test).
- [x] **1.3** `clock.py` — `now()`, `elapsed_since()`, monotonic only.
      *Verify:* a test asserting `time` and `datetime` appear nowhere in
      `src/` except in `session.json` metadata writing.

### 1b. Rig config — start here, it is the most constrained and best evidenced

- [x] **1.4** `rig/config.py` — parse `cfg/*.txt` into a frozen `RigConfig`.
      Must handle the **real** files, which differ from `SPEC.md`'s examples:
      `rig-right.txt` has one joystick axis with calib `3.8 1.2`;
      `cfg/dummy.txt` has two joystick axes with **no** calib; the reward line
      `j` has a trailing tab and no channel.
      *Verify:* parse all four real files from
      `archive-ref/cclab-matlab-tools/cfg/` as fixtures; assert exact
      round-trip; assert a malformed file raises with file:line.
- [x] **1.5** `RigConfig.line()`, `.require()`, `.code_table()`.
      *Verify:* `code_table()` on `rig-right.txt` yields A=1, B=2, C=4, D=8 in
      **cfg order**, and a reordered fixture yields a different table (the
      hazard, asserted).

### 1c. Hardware behind Protocols

- [x] **1.6** `rig/base.py` — `DigitalIO`, `EventCodeEmitter` Protocols.
- [x] **1.7** `rig/dummy.py` — records calls with measured timestamps.
      *Verify:* a test driving a full fake trial and asserting the call log.
- [x] **1.8** `rig/codes.py` — `LineWordCodes`, `ExternalCodes`,
      `SerialCodes` (stub).
      *Verify:* `LineWordCodes(io, "ABCD").emit(5)` asserts lines A and C
      simultaneously in one `pulse()` call — matching `cclabPulse('AC')`.
- [x] **1.9** `rig/nidaq.py` — the real backend.
      *Verify:* imports and constructs under `--dummy`; **cannot** be verified
      further off-rig, and this must be stated rather than implied.
- [x] **1.10** `rig/mcc.py` — stub, `NotImplementedError`.

### 1d. Eye tracking

- [x] **1.11** `eye/base.py` — `EyeTracker` Protocol, `Gaze` dataclass.
- [x] **1.12** `eye/mouse.py` — dummy backend. Needs a position source injected
      rather than importing PsychoPy, so it stays testable.
      *Verify:* a test feeding a scripted position sequence.
- [x] **1.13** `eye/eyelink.py` — `pylink` backend.
      *Verify:* constructs in dummy mode; real verification needs the rig.
- [x] **1.14** `eye/eyna.py` — stubs raising `NotImplementedError` at
      **construction**, with signatures taken from `RoSE`'s `eyna_utils.py`.
      *Verify:* a test asserting construction raises, and that the message
      names the spec section.

### 1e. The state machine and the sinks

- [x] **1.15** `fsm.py` — `Trial[S: StrEnum]`, `.to()`, `.mark()`, `.elapsed()`.
      *Verify:* a test with a toy enum asserting that a missing `match` arm
      fails mypy (via `pytest-mypy-plugins` or a checked fixture file).
      **This test is the whole exhaustiveness argument; it must actually run.**
- [x] **1.16** `events.py` — `EventSink`, CSV writer, append-only (P15).
      *Verify:* a test that kills the writer mid-session and asserts the file
      holds every flushed trial (P14: at most one trial lost).
- [x] **1.17** `samples.py` — `SampleSink`, RAM buffer, per-trial flush,
      Parquet with an NPZ fallback.
      *Verify:* a test asserting zero disk writes between flushes (P1) by
      patching the writer.
- [x] **1.18** `paradigm.py` — `Paradigm` Protocol, `standard_times()`.
      *Verify:* an MGS fixture mapping all eight §5.4 fields; a free-viewing
      fixture declaring six absent and asserting absent ≠ NaN.
- [x] **1.19** `session.py` — `Session` dataclass, `open_session()` context
      manager, backend resolution from config, `DebugConfig`.
      *Verify:* a test raising inside the `with` body and asserting every
      handle closed and both sinks flushed.

---

## Stage 2 — CLI

Only after stage 1 is green. Each command is a thin adapter; a test asserts no
command module contains logic absent from the API.

- [x] **2.1** `cli.py` skeleton + `cclab doctor`.
      *Verify:* `cclab doctor --off-rig` exits 0 and prints interpreter, deps,
      and resolved backends.
- [x] **2.2** `cclab config show` / `check`.
      *Verify:* golden-file test of output against the four real cfg fixtures.
- [x] **2.3** `cclab pulse` / `code` / `reward` / `joystick`.
      *Verify:* under `cfg/dummy.txt` each prints what it would have done and
      exits 0; a test asserts the printed line matches the dummy call log.
- [x] **2.4** `cclab dump`.
      *Verify:* round-trip a written `events.csv` and `samples.parquet`.
- [x] **2.5** `cclab session verify`.
      *Verify:* passes on a session written by the template task; fails with a
      named reason on a hand-corrupted copy.
- [ ] **2.6** `cclab preflight` — port `mat_vs_py_bench/preflight.py`.
      *Verify:* `--off-rig` exits 0 on a laptop, nonzero with a missing dep.

---

## Stage 3 — the template task

The deliverable that makes the claim testable: *a working task in ~150 lines a
first-year grad student can read top to bottom.*

- [x] **3.1** `templates/minimal_fixation.py` — fixate, hold, reward, ITI.
      *Verify:* runs headless under `--dummy --mock-tracker` to completion and
      writes a contract-valid session; line count asserted in a test.
- [x] **3.2a** `sequence.py` — de Bruijn counterbalancing, the mechanism
      exp_01 rests on. Generalised past `buildSequence.m`'s hardcoded
      3-symbol cycle to any alphabet and order.
      *Verify:* 19 tests; every ordered pair exactly once for k=2..5, and
      relabel-and-rotate shown to preserve balance.
- [ ] **3.2b** `templates/freeview_movie.py` — the exp_01 shape, as the
      migration proof. Needs the playlist builder (parent video pools,
      per-category clip durations, seek offsets) on top of `sequence.py`, and
      a way to present a movie.
      *Verify:* runs headless with a null player; `cclab session verify`
      passes; segment provenance (`SourceFile`, `ClipStart_s`) recoverable
      from the event log.
      **⛔ Partly blocked on 3.3,** and on exp_01's own open question: clip
      duration is undecided until `cuts.csv` is built, and the current belief
      that undirected videos cut every 6 s is n=1 per category. Building the
      playlist against a guessed `clipDur` would be the wrong kind of done.
- [ ] **3.3** `display.py` — PsychoPy window, deg↔pix. **Check
      `archive-ref/cclab-matlab-tools/pixdegcvt.m` first**; do not reinvent the
      conversion. Note `eye/eyelink.py`'s `ScreenGeometry` already does deg↔pix
      with `atan2`; `display.py` should use it rather than add a second
      conversion.
      *Verify:* deg↔pix round-trip against values computed from `pixdegcvt.m`.
      **⛔ PsychoPy is not installed here**, so this cannot be written against
      a real window on this machine.
- [x] **3.4** `README.md` for the repo — written last, describing what exists.

---

## Parallel — documentation corrections

Independent of the stages; each is a small, standalone commit.

- [x] **P.1** `SPEC.md` + `STATE.md`: `CCLabDataOrg` is at
      `research_infra/CCLabDataOrg/`, not `CogCtrlLab/`.
- [x] **P.2** `SPEC.md`: correct the `cfg/*.txt` example. It shows
      `H joystick ni ai0 2.901 2.092` and describes two calibrated axes; the
      real `rig-right.txt` has one axis with `3.8 1.2`, and the real
      `dummy.txt` has two axes with no calib at all.
- [x] **P.3** `SPEC.md`: `joystick()` returns a 3-level value (−1/0/1) per
      `cclabJoystickPos()`, not volts.
- [x] **P.4** `SPEC.md` + `STATE.md`: record the Q4 finding — `cclabPulse`
      already asserts multiple lines atomically, the MCC branch computes the
      bitmask, `cclabInitDIO.m:125` fixes bit order. Q4 shrinks to the
      strobe/latch question.
- [x] **P.5** `REFERENCES.md`: reference repos moved to `research/archive-ref/`;
      `cclab-matlab-tools` is now a standalone checkout **and** still a
      submodule inside `cclab_movie_project` — decide which is canonical.
- [x] **P.6** `ethological_salience_MM/TODO.md`: Q4 is mostly answered; rewrite
      it as the strobe question. Q5 is answered — `CCLabDataOrg` contains
      exactly two files, so there is no `build_recording_meta.py`; that absence
      is the FOSS opening.

---

## Blocked — needs a person, not a keyboard

Each is one message. They gate work that is otherwise ready, so they should go
out before the implementation session, not after.

- [ ] **B.1 (Q4 residue)** Is there a strobe / data-valid line, or does the
      acquisition system latch the parallel digout lines itself? Decides
      whether `LineWordCodes` or `ExternalCodes` is the default. → Brinda
- [ ] **B.2 (Q7)** Which `session_id` wins — doc §2.2 `venni_20250731_SEF` or
      `BuildRecordingMeta.m`'s `Venni_040825_MGSDiffDir`? Blocks writing into
      the lab tree. → Orhan / standard's author
- [ ] **B.3** Where does behavioural output actually land today? Doc says
      `raw/behavior/`; the PTB tasks write beside the MATLAB working directory.
      → one look at a real NAS session
- [ ] **B.4** Does a photodiode exist in the lab? Blocks T2 in
      `mat_vs_py_bench`, the only decisive timing test. → unchanged, still
      unsent
- [ ] **B.5** Acceptance criterion agreed with Xiaomo in writing, in advance:
      SD < 1 ms, p01–p99 within 5 ms, median offset reported and subtracted,
      PsychoPy within 2× PTB. → unchanged, still unsent

---

## Explicitly not now

- GUI stage — no GUI surface exists; `AGENTS.md` says do not invent stages.
- Network stage — same.
- NWB writer — deferred until a dataset with settled metadata exists. The sink
  choke point (P8) means it is one class later, and nothing here blocks it.
- `mcc` backend beyond a stub — hardware we cannot test against.
- Replacing `cclab_movie_project`'s MATLAB task. exp_01 ships in MATLAB; this
  library is the *next* paradigm, not a rewrite of the current one.

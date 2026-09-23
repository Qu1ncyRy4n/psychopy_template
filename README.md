# cclab-rig

A Python/PsychoPy experiment stack for the UC Davis Cognitive Control Lab,
replacing the MATLAB/Psychtoolbox one. Library plus runnable templates.

**Status: the library works; the claim it rests on is unproven.** Everything in
`src/cclab_rig/` is built, strictly type checked, and covered by tests that run
on a laptop with no hardware. What has *not* been shown is that PsychoPy's
stimulus timing matches Psychtoolbox's on the actual rig. That is measured by
[`../mat_vs_py_bench`](../mat_vs_py_bench), which depends on nothing here, and
until it passes, nothing here should collect real data.

## Try it without a rig

```bash
uv sync
export CCLAB_RIG_CONFIG=$PWD/cfg/dummy.txt

uv run cclab config show              # wiring map + event-code table
uv run cclab pulse AC                 # fire two TTL lines together
uv run cclab code 5                   # emit event code 5 (= lines A and C)
uv run cclab reward 200 -n 3          # three deliveries, 50 ms apart
uv run cclab doctor --off-rig         # what is installed, what is not

uv run python templates/minimal_fixation.py --dummy --trials 5 --root /tmp/demo
uv run cclab session verify /tmp/demo   # check it against the data contract
```

The last two run a complete session — writing `events.csv`, `samples.csv` and
`session.json` — and then check it as an outside consumer would. `verify` is
separate from the writers on purpose: a reader sharing code with the writer
agrees with it by construction and so checks nothing. Every command above exercises the real code path; `cfg/dummy.txt`
selects backends that record what they would have done instead of touching
hardware. Dummy mode is a config file, never a code edit (P12).

## Where to start reading

| File | What it is |
|---|---|
| [`spec/SPEC.md`](spec/SPEC.md) | hardware inventory, architecture, where we fit in the lab's data standard |
| [`spec/PRINCIPLES.md`](spec/PRINCIPLES.md) | 16 rules, each with the specific problem it prevents |
| [`spec/TOOLCHAIN.md`](spec/TOOLCHAIN.md) | the strictness bar, and an honest account of what Python cannot give you |
| [`spec/DATA_CONTRACT.md`](spec/DATA_CONTRACT.md) | what a session writes, and where it diverges from `CCLabDataOrg` |
| [`spec/API.md`](spec/API.md) | the interface, and why each shape is what it is |
| [`spec/TODO.md`](spec/TODO.md) | what is left, including what needs a person rather than a keyboard |
| [`templates/minimal_fixation.py`](templates/minimal_fixation.py) | the task to copy |

## Writing a task

Copy `templates/minimal_fixation.py`. The shape to keep:

```python
class State(StrEnum):
    WAIT_FIX = "wait_fix"
    HOLD_FIX = "hold_fix"
    REWARD = "reward"

match trial.state:
    case State.WAIT_FIX: ...
    case State.HOLD_FIX: ...
    case State.REWARD: ...
    case _ as unreachable:
        assert_never(unreachable)
```

States are an enum and the dispatch ends in `assert_never`, so **adding a state
fails the build until every branch handles it**. The MATLAB tasks and the lab's
PsychoPy tasks both dispatch on bare strings, where the same mistake is a silent
no-op at 3 a.m. on a rig. This is the single biggest correctness difference.

A task file imports no backend — no `nidaqmx`, no `pylink` (P10). It holds a
`Session` and calls through it.

## The check loop

```bash
just check-fast   # ruff + mypy + pytest
just check        # adds pyright; run before any interface change
```

Two type checkers because they disagree usefully. Building this, pyright caught
two real defects mypy passed: a `str` returned where a `Literal` union was
declared, and a `csv.DictWriter` invariance violation.

`pyright` comes from `flake.nix`, not from `uv` — the PyPI package bootstraps
Node at first run and fails in a sandbox.

## Running on a rig

```bash
uv sync --locked --extra rig --extra display --extra eyelink
export CCLAB_RIG_CONFIG=/path/to/cclab-matlab-tools/cfg/rig-right.txt
uv run cclab config check
uv run cclab doctor
```

`cclab config check` must pass before anything else. Note that `cclab config
show` prints the **event-code table**: bit position follows a line's order of
appearance in the config file, not its pin number, so reordering that file
silently renumbers every event code. Check it against the acquisition side
before recording. Each session records the table it actually used in
`session.json`, so a recording stays decodable afterwards.

`pylink` ships with the EyeLink Developers Kit rather than PyPI, so it cannot be
pinned in `uv.lock` and is installed separately on the rig.

## What is not here

- **A display.** `display.py` does not exist; deg↔pix lives in
  `eye/eyelink.py` as `ScreenGeometry`. A window belongs with the first task
  that needs one.
- **Parquet samples.** The sink writes CSV. Parquet is the intended default and
  the choke point (P8) means it is one class to add.
- **NWB.** Deferred until a dataset with settled metadata exists. Writing valid
  NWB against guessed metadata produces files that are technically valid and
  scientifically wrong.
- **An MCC backend, and EYNA.** Both are declared stubs that refuse at
  construction with the reason (P11, P16). Real hardware, untestable here.

## Open questions that gate real use

In [`spec/TODO.md`](spec/TODO.md) under *Blocked*. The two that matter most:

- **Is there a strobe line?** Reading `cclab-matlab-tools` established that a
  strobed word already exists — `cclabPulse('AC')` raises both lines in one
  atomic write, and `cclabInitDIO.m:125` fixes bit order. What is unresolved is
  whether the acquisition system latches those parallel lines or records
  per-line edges. That decides the default event-code route.
- **Which `session_id` wins?** The standard's document and its own builder
  disagree about format, capitalisation, and whether the third field is area or
  task. We cannot name an output directory without an answer.

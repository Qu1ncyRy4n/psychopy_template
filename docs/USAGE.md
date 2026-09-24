# Usage

Everything below runs through `uv`. Nothing else needs installing — `uv`
fetches its own Python 3.12 and installs from the committed lock.

If you are just checking the repo works on a new machine, skip to
[Running the checks](#running-the-checks) and come back.

---

## Setup

```powershell
cd path\to\psychopy_template
uv sync
```

On a rig, prefer `uv sync --locked`: it refuses to silently re-resolve, so the
environment matches the one that was tested. If it fails because the lock does
not cover this platform, that is worth knowing rather than working around.

### Telling it which rig it is on

Every command needs a wiring map. Three ways, in order of convenience:

```powershell
# 1. Environment variable -- set once per terminal
$env:CCLAB_RIG_CONFIG = "$PWD\cfg\dummy.txt"

# 2. Per command
uv run cclab config show --config cfg\dummy.txt

# 3. Neither -- falls back to cfg\rig-right.txt, which only exists on a rig
```

Other shells:

```bash
export CCLAB_RIG_CONFIG=$PWD/cfg/dummy.txt     # bash, zsh, WSL
```
```cmd
set CCLAB_RIG_CONFIG=%CD%\cfg\dummy.txt        :: cmd.exe
```

`cfg/dummy.txt` selects backends that record what they *would* have done
instead of touching hardware. **Dummy mode is a config file, never a code
edit** — that is principle P12 and the reason every command below works on a
laptop.

---

## Running the checks

One command, writes one file:

```powershell
.\scripts\run-checks.bat
```

That launcher exists because Windows blocks unsigned `.ps1` files by default;
it bypasses the policy for that invocation only. If your policy already allows
scripts, `.\scripts\run-checks.ps1` is the same thing.

| flag | effect |
|---|---|
| `-SkipTypes` | skip mypy and pyright; they are platform-independent |
| `-NoSync` | skip `uv sync` when the environment is known good |
| `-Rig <path>` | add non-destructive rig checks against a real cfg |

The report lands in `reports\`. See `reports/README.md` for what to look at.

On Mac, WSL, or Linux the same battery runs directly:

```bash
uv run python scripts/selfcheck.py
```

---

## The CLI

`cclab` is a thin adapter over the library — it parses arguments, calls the
API, and prints. Nothing is true of the CLI that is not true of the library.

### Inspecting a rig

```powershell
uv run cclab config show      # the wiring map and the event-code table
uv run cclab config check     # validate; nonzero exit on any problem
uv run cclab doctor           # interpreter, drivers, resolved config
```

`config show` prints the **event-code table**, and reading it is not optional
before a recording:

```
event-code table (bit order = order of appearance in the file,
NOT pin number -- reordering the config renumbers every code):
  A = 1
  B = 2
  C = 4
  D = 8
  representable codes: 1..15
```

Bit position follows a line's order of appearance in `cfg/*.txt`, not its pin
number (`cclabInitDIO.m:125`). Reorder that file and every event code in every
later session changes, silently. Each session records the table it used in
`session.json`, so a recording stays decodable — but check it against the
acquisition side *before* you record, not after.

### Driving hardware by hand

The point of these existing is that the rig becomes debuggable without writing
a task, which is what makes a booked rig day productive.

```powershell
uv run cclab pulse A              # one TTL, 1 ms
uv run cclab pulse AC             # two lines, one atomic write
uv run cclab code 5               # an event code -> lines A and C
uv run cclab reward 200           # 200 ms of valve-open
uv run cclab reward 200 -n 3      # three deliveries, 50 ms apart
uv run cclab joystick             # read position and raw volts
```

⚠ **`reward 200 -n 3` must produce three separate blocks, not one 600 ms
block.** `cclabReward`'s gap defaults to 50 ms; a zero gap pours `n`
deliveries as one unbroken volume. Check this on a scope with the pump
disconnected before it is ever connected.

### Inspecting data

```powershell
uv run cclab dump .\demo\raw\behavior\events.csv
uv run cclab dump .\demo\raw\behavior\events.csv --limit 0   # all rows
uv run cclab dump .\demo\raw\behavior\session.json
uv run cclab session verify .\demo
uv run cclab session verify .\demo --strict                  # warnings fail too
```

`session verify` reads a session as an outside consumer would, separately from
the code that wrote it. It is what catches an event row naming a TTL with no
`t_pulse` — a pulse that cannot be aligned to the neural clock, which looks
like data and is worse than a missing row.

---

## Running a task

```powershell
uv run python templates\minimal_fixation.py --dummy --trials 5 --root .\demo
```

| flag | meaning |
|---|---|
| `--dummy` | no hardware: dummy IO, a mocked tracker that always fixates, and the dummy wiring map |
| `--trials N` | how many trials |
| `--root DIR` | where the session lands |
| `--subject ID` | animal or participant identifier |
| `--config PATH` | wiring map, overriding `CCLAB_RIG_CONFIG` |

On a rig, drop `--dummy` and point `--config` at the real file.

A session writes one leaf of `CCLabDataOrg`'s tree and nothing else:

```
<root>/raw/behavior/events.csv      one row per discrete occurrence
<root>/raw/behavior/samples.csv     one row per polled sample
<root>/raw/behavior/session.json    metadata, including the code table
<root>/raw/eyelink/                 the EDF, on a real tracker
```

---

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

States are an enum and the dispatch ends in `assert_never`, so **adding a
state fails the type check until every branch handles it**. The MATLAB tasks
and the lab's PsychoPy tasks both dispatch on bare strings, where the same
mistake is a silent no-op at 3 a.m. on a rig.

Three rules that are not obvious and are easy to get wrong:

**A task imports no backend.** No `nidaqmx`, no `pylink`. It holds a `Session`
and calls through it. A test enforces this.

**Fire the pulse, then record the time it returned.**

```python
line_a = session.config.lines("A")
t_pulse = session.rig.pulse(line_a)
trial.to(State.HOLD_FIX, t=t, pulse=line_a, t_pulse=t_pulse)
```

`trial.to(pulse=...)` *records* which lines were asserted; it does not fire
them. Passing `pulse=` without `t_pulse=` writes a TTL into the log with no
time, which downstream reads as a pulse missing from the neural record.

**Flush between trials, never inside one.**

```python
for _ in range(n_trials):
    run_trial(session)
    session.end_trial()      # the only place either stream is flushed
```

Disk IO has unbounded latency and belongs nowhere near a frame deadline. The
buffers make at most the in-progress trial losable.

---

## Editing the code

Edit wherever is convenient — the repo is the same on Windows, WSL and the
Mac. `.gitattributes` pins line endings so the wiring-map fixtures stay byte
copies of the lab's originals regardless of `core.autocrlf`.

Before committing:

```powershell
uv run ruff format .
uv run ruff check .
uv run mypy
uv run pytest
```

Or, if `just` is installed, `just check-fast` runs exactly those four.

`just check` adds `pyright`, a second type checker that has caught two real
defects mypy passed. It comes from the Nix devShell on Linux because the PyPI
package bootstraps Node and fails in a sandbox — on Windows,
`uv tool install pyright` will probably just work. If it does not, it is not a
blocker; the four commands above are the portable gate.

---

## Where to look next

| | |
|---|---|
| `docs/PICKUP.md` | orientation: what is proven, what is not, what is blocked |
| `docs/TESTING.md` | the manual checklist, including the rig tier |
| `reports/README.md` | where check output lands and what to read in it |
| `spec/TODO.md` | the task list |
| `README.md` | the short version of this file |

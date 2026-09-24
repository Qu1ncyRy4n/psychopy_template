# Testing checklist

Ordered so that each tier is cheap and each failure is informative before you
spend the next tier's effort. **Tiers 0–2 need no hardware.** Tier 3 needs the
rig. Do not skip ahead: a tier-3 failure is expensive to diagnose if tier 1 was
never run on that machine.

Record results as you go. Where a step says *record*, the number matters later
and there is nowhere else it is written down.

---

## Tier 0 — the environment (5 min, any machine)

```bash
git clone git@github.com:Qu1ncyRy4n/psychopy_template.git
cd psychopy_template
uv sync
```

- [ ] `uv sync` completes without resolving anything new.
      If it *does* re-resolve, the lock is out of date for this platform —
      note it, because `uv sync --locked` is what the rig should use.
- [ ] `uv run python -V` → **3.12.x**
- [ ] `uv run cclab --version` → `0.0.1`

```bash
uv run cclab doctor --off-rig
```

- [ ] Runs, exits 0.
- [ ] **Record which of `nidaqmx` / `pylink` / `psychopy` / `pyarrow` it
      reports present.** On the Mac all four should be absent; on the Windows
      rig `nidaqmx` and `psychopy` should eventually be present. This is the
      fastest way to tell which machine you are actually on.

**⚠ Windows note on line endings.** Before anything else:

```bash
git config core.autocrlf
```

`.gitattributes` pins the important files to LF regardless, but if this
returns `true` and you cloned *before* that file existed, re-clone rather than
debug it.

---

## Tier 1 — the pure-Python core (2 min, any machine)

This is the whole library minus hardware. It should pass identically on the
Mac, in WSL, and on native Windows. **A difference between platforms here is a
real finding** — write it down rather than working around it.

```bash
uv run pytest -q
```

- [ ] **236 passed**, in roughly 2–4 s.
- [ ] Any failure: capture the full output. Do not proceed.

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy
```

- [ ] All three clean.

### pyright — expect friction on Windows and the Mac

`pyright` comes from the Nix devShell on the Linux box, deliberately: the PyPI
package is a bootstrapper that downloads Node at first run, and that **failed
in the Nix sandbox** with `RuntimeError: nodeenv failed`.

That failure was sandbox-specific. On Windows or macOS it will probably just
work, because there is no sandbox and Node can be fetched:

```bash
uv tool install pyright
pyright
```

- [ ] If it installs: **0 errors**. Record that it worked — it means the
      Windows contributor path does not need Nix.
- [ ] If it fails to install: **not a blocker.** `just check-fast`
      (ruff + mypy + pytest) is the portable gate; pyright is the second
      opinion and can stay a Linux-only step. Record the error verbatim.

### If `just` is not installed

`just` is a convenience, not a dependency. The raw equivalents:

```bash
uv run ruff format --check .   # just fmt-check
uv run ruff check .            # just lint
uv run mypy                    # just types-mypy
uv run pytest                  # just test
```

---

## Tier 2 — the CLI and a real session, still no hardware (10 min)

Everything below runs against `cfg/dummy.txt`, which selects backends that
record what they *would* have done.

**Set the config.** The syntax differs per shell — this is the step people get
wrong:

```bash
export CCLAB_RIG_CONFIG=$PWD/cfg/dummy.txt        # bash / zsh / WSL
```
```powershell
$env:CCLAB_RIG_CONFIG = "$PWD\cfg\dummy.txt"      # PowerShell
```
```cmd
set CCLAB_RIG_CONFIG=%CD%\cfg\dummy.txt           :: cmd.exe
```

Or skip the variable entirely and pass `--config cfg/dummy.txt` to each
command.

### 2a. Config and the code table

```bash
uv run cclab config show
```

- [ ] Lists `j A B C D H V`, `device: none`.
- [ ] Prints the event-code table: **A = 1, B = 2, C = 4, D = 8**,
      `representable codes: 1..15`.
- [ ] Prints the warning containing **"NOT pin number"**.

```bash
uv run cclab config check
```

- [ ] `ok (4 digout, device=none)`, exit 0.

### 2b. Hardware commands against the dummy backend

```bash
uv run cclab pulse AC
uv run cclab code 5
uv run cclab reward 200 -n 3
uv run cclab joystick
```

- [ ] `pulse AC` reports pulsing **AC**.
- [ ] `code 5` reports **"as lines AC"** — this is the bitmask end to end.
- [ ] `reward 200 -n 3` reports **600.0 ms open total** and **gap 50.0 ms**.
      The 50 is the one that matters: a 0 there would be an over-reward bug.
- [ ] `joystick` prints a position and volts.

Error paths — these should be **one line on stderr, no traceback**:

```bash
uv run cclab code 99      # expect: outside 1..15
uv run cclab reward 0     # expect: must be positive
uv run cclab pulse Z      # expect: no channel labelled 'Z'
```

- [ ] All three exit 1 with a readable message. A traceback here is a
      regression — the audience is someone at a rig.

### 2c. Run a session and verify it

```bash
uv run python templates/minimal_fixation.py --dummy --trials 5 --root ./demo
uv run cclab session verify ./demo
```

- [ ] Template prints **5/5 trials rewarded**.
- [ ] `verify` prints `ok` and exits 0.
- [ ] **Record the sample count** `verify` reports. On Linux this was
      **~1372 for 5 trials** (≈277/trial at 120 Hz over ~2.3 s).
      **This is the number most likely to differ on Windows — see below.**

```bash
uv run cclab dump ./demo/raw/behavior/events.csv
uv run cclab dump ./demo/raw/behavior/session.json
```

- [ ] Every row with `pulse` set also has a **non-empty `t_pulse`**.
      `t_pulse - t` should be tens of microseconds. An empty one is the defect
      `verify` exists to catch.
- [ ] `session.json` contains `event_code_table` with A/B/C/D, and
      `event_code_route: LineWordCodes`.

---

## ⚠ Tier 2b — the Windows timing question (15 min, Windows only)

**This is the most valuable thing you can do on the Windows box short of
touching the rig**, and it is not covered by any test.

`templates/minimal_fixation.py` paces its loop with `time.sleep(1/120)`. On
Linux that measured 8.35 ms → 119.7 Hz, essentially exact. **Windows has
historically had ~15.6 ms timer granularity**, which would make a 120 Hz
request deliver ~64 Hz. Python 3.11+ improved this on Windows, but *we have
never measured it here*, and the frame loop is the one place it matters.

```bash
uv run python -c "
from time import perf_counter, sleep
for req in (1/120, 1/60, 0.001):
    t0 = perf_counter()
    for _ in range(100): sleep(req)
    actual = (perf_counter() - t0) / 100
    print(f'requested {req*1000:6.2f} ms -> actual {actual*1000:6.2f} ms ({1/actual:6.1f} Hz)')
"
```

- [ ] **Record all three numbers.**
- [ ] Linux reference: `8.33 → 8.35 (119.7 Hz)`, `16.67 → 16.69 (59.9 Hz)`,
      `1.00 → 1.01 (988 Hz)`.

Then cross-check against the session:

- [ ] Re-run the tier-2c session on Windows and compare its sample count to
      the ~1372 recorded above. A large shortfall confirms coarse granularity.

**Why it matters and why it is not fatal:** on a real rig the loop is paced by
`win.flip()`, which blocks on vertical retrace and does not use `sleep` at all.
So a poor result here does **not** condemn the design — it means the dummy
path needs a better pacing primitive (`time.perf_counter` spin, or
`timeBeginPeriod`), and it means any timing intuition built off-rig is
misleading. Record it either way; it belongs in `mat_vs_py_bench`'s writeup.

---

## Tier 3 — the rig (needs hardware; do tiers 0–2 first)

**Nothing below has ever run.** `rig/nidaq.py` and `eye/eyelink.py` are
type-checked and reviewed and have never been executed. Expect to find things.

### 3a. Before touching anything

- [ ] `mat_vs_py_bench/preflight.py` passes. That repo depends on nothing here
      and is the gate for the whole migration.
- [ ] **Confirm the photodiode exists** (blocks the only decisive timing test).
- [ ] **Criterion agreed with Xiaomo in writing** before measuring.

### 3b. Point at the real wiring map

```powershell
$env:CCLAB_RIG_CONFIG = "C:\path\to\cclab-matlab-tools\cfg\rig-right.txt"
uv run cclab config check
uv run cclab config show
```

- [ ] `config check` passes on the real file.
- [ ] **Compare the printed code table against what the acquisition system
      expects.** This is the bit-order hazard; check it before recording, not
      after.
- [ ] `cclab doctor` now reports `nidaqmx` **present**.

### 3c. First contact with the NI card

⚠ **Nothing should be connected to an animal.** Watch the BNC lines on a
scope or the acquisition system's input.

```powershell
uv run cclab pulse A
```

- [ ] A pulse appears on the line physically labelled **A**, ~1 ms wide.
- [ ] `uv run cclab pulse AC` raises **both** lines **simultaneously**, not in
      sequence. This is the claim the whole event-code design rests on.
- [ ] `uv run cclab code 5` produces the same pattern as `pulse AC`.

### 3d. Reward — with the line disconnected from the pump first

- [ ] `uv run cclab reward 200` drives `ao0` high for 200 ms, 5 V.
- [ ] `uv run cclab reward 200 -n 3` gives **three** separate 200 ms blocks
      with 50 ms gaps — *not* one 600 ms block. If it is one block, stop: that
      is the over-reward bug and it means the waveform is wrong.
- [ ] Only then reconnect the pump.

### 3e. EyeLink

- [ ] A session with `tracker="eyelink"` connects and opens an EDF.
- [ ] The EDF name is ≤ 8 alphanumeric characters (the library rejects longer
      ones *before* connecting — confirm that error is the friendly one).
- [ ] `gaze()` returns sane degrees; a blink returns `None` rather than a
      wild coordinate. (EyeLink reports missing as `-32768`; the library maps
      it to `None`. Confirm on a real blink.)

### 3f. A real session, then verify it

- [ ] Run `templates/minimal_fixation.py` without `--dummy`.
- [ ] `cclab session verify <root>` passes.
- [ ] `t_pulse - t` in `events.csv` — **record the distribution.** This is the
      software-side sync error and it is the number the whole timing argument
      is about.

---

## Reporting back

For anything that fails, the useful minimum is:

1. Which tier and which checkbox.
2. The exact command and its full output.
3. `uv run cclab doctor` output from that machine.
4. `uv run python -V`, and whether native Windows or WSL.

For the timing measurement, the three numbers and the session's sample count
are the whole result.

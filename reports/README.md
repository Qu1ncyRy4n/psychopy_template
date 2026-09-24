# reports/

Where `scripts/selfcheck.py` writes its output. **These are tracked in git on
purpose** — a report from the Windows rig is the only record that anything here
ran outside Linux, and committing it is the simplest way to get it back to
whoever is working on the library.

Filenames are `selfcheck-<system>-<hostname>-<UTC timestamp>.md`, so reports
from different machines never collide and the newest sorts last.

## Getting one

```powershell
.\scripts\run-checks.bat
```

## Getting it back

```bash
git add reports/
git commit -m "report: selfcheck on the Windows rig"
git push
```

If pushing is awkward, the file is plain markdown — paste it.

## What to look at first

Two numbers are not covered by any test and are the reason to run this on
Windows at all:

1. **The `sleep` measurements.** The dummy frame loop asks for 1/120 s. Linux
   delivered 8.35 ms (119.7 Hz). Windows has historically had ~15.6 ms timer
   granularity, which would give ~64 Hz instead. Python 3.11+ improved it,
   but nobody has measured it here.
2. **The sample count.** A five-trial dummy session wrote 1372 samples on
   Linux. A large shortfall confirms the same thing from the other direction.

Both are reported as `INFO` rather than `FAIL` when they look poor, because
they measure the platform rather than the code — and because a real rig is
paced by `win.flip()`, which blocks on vertical retrace and never calls
`sleep`. A bad result does not condemn the design; it means timing intuition
built off-rig is misleading, and it belongs in `mat_vs_py_bench`'s writeup.

Everything else in the report *should* be identical to Linux. A difference
there is a genuine finding, not something to work around.

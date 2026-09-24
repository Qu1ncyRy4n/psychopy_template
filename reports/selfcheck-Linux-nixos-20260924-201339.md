# Self-check — Linux / nixos

`2026-09-24T20:13:22+00:00` · commit `35cb209`

**21 passed, 0 failed, 1 skipped, 3 informational.**

## Environment

| key | value |
|---|---|
| `platform` | `Linux-6.18.52-x86_64-with-glibc2.42` |
| `system` | `Linux` |
| `machine` | `x86_64` |
| `python` | `3.12.13` |
| `python_exe` | `/home/qix/dev/research/research_infra/psychopy_template/.venv/bin/python` |
| `hostname` | `nixos` |
| `repo` | `/home/qix/dev/research/research_infra/psychopy_template` |
| `utc` | `2026-09-24T20:13:22+00:00` |
| `wsl` | `False` |
| `commit` | `35cb209` |
| `timer_ms` | `{"sleep_120hz_ms": 8.424, "sleep_60hz_ms": 16.768, "sleep_1ms_ms": 1.068}` |

## Results

| | check | detail |
|---|---|---|
| `INFO` | git commit | 35cb209 |
| `INFO` | working tree | dirty -- results describe uncommitted code |
| `INFO` | core.autocrlf | (unset) (.gitattributes pins the fixtures regardless) |
| `PASS` | uv present | uv 0.12.17 (x86_64-unknown-linux-gnu) |
| `PASS` | pytest | 236 passed in 2.26s |
| `PASS` | ruff format --check |  |
| `PASS` | ruff check |  |
| `PASS` | mypy |  |
| `SKIP` | pyright | not installed -- try `uv tool install pyright`; not a blocker |
| `PASS` | config show + code table | A=1 B=2 C=4 D=8, hazard stated |
| `PASS` | config check | /home/qix/dev/research/research_infra/psychopy_template/cfg/dummy.txt: ok (4 digout, device=none) |
| `PASS` | pulse AC | pulsed AC for 1.0 ms (returned at t=1608.481092) |
| `PASS` | code 5 -> lines AC | emitted code 5 as lines AC (max 15, returned at t=1608.518061) |
| `PASS` | reward 200 x3 (gap must be 50) | delivered 200.0 ms x3 (gap 50.0 ms, 600.0 ms open total, t=1608.554830) |
| `PASS` | joystick | position: h=+0 v=+0 \| volts:    0.0000, 0.0000 |
| `PASS` | code 99 rejected | error: event code 99 outside 1..15 for 4 digout line(s) in /home/qix/dev/research/research_infra/psychopy_template/cfg/dummy.txt |
| `PASS` | reward 0 rejected | error: reward duration must be positive, got 0.0 |
| `PASS` | pulse Z rejected | error: no channel labelled 'Z' in /home/qix/dev/research/research_infra/psychopy_template/cfg/dummy.txt. Known: j, A, B, C, D, H, V |
| `PASS` | template runs 5 trials | 5/5 trials rewarded |
| `PASS` | session verify | session: /tmp/cclab-selfcheck-cynjilqu/block \|   5 trial(s), 20 event(s), 1375 sample(s) |
| `PASS` | sample count | 1375 samples vs 1372 on Linux (100%) |
| `PASS` | t_pulse present on every pulse | 5 pulses; sync error 17-53 us (mean 35) |
| `PASS` | sleep 120 Hz | asked 8.33 ms, got 8.42 ms (118.7 Hz); Linux got 8.35 ms |
| `PASS` | sleep 60 Hz | asked 16.67 ms, got 16.77 ms (59.6 Hz); Linux got 16.69 ms |
| `PASS` | sleep 1 ms | asked 1.00 ms, got 1.07 ms (936.3 Hz); Linux got 1.01 ms |

## What to do with this

Commit it and push, or paste it back. The numbers that matter most
are the `sleep` measurements and the sample count — those are the
Windows timing question and they are not covered by any test.

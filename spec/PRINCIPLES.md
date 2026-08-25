# Code principles

Rules that are cheap to follow now and expensive to retrofit. Each one exists
because violating it caused a specific, known problem.

## Timing

**P1. Nothing writes to disk inside the trial loop.**
Events and samples append to in-memory lists. Flush once per trial, between
trials, when no timing matters. Disk IO is unbounded-latency and belongs
nowhere near a frame deadline.

**P2. Never timestamp with wall-clock time.**
`time.time()` is not monotonic and has no defined relationship to the display.
Use the timestamp `win.flip()` returns for anything visual, `time.perf_counter()`
for everything else. A timestamp that was not measured is not a timestamp.

**P3. Timestamps are measured, never assumed.**
If you fire a TTL, record when the call returned. Do not record when you
intended to fire it. The difference between those two numbers is the entire
subject of the timing benchmarks in `../mat_vs_py_bench`.

**P4. No background threads during a trial.**
Python's GIL switch interval defaults to 5ms — the same size as our whole error
budget. A helper thread can preempt the trial loop at exactly the wrong moment.
Buffer in RAM, flush between trials. If you genuinely need parallelism, use a
separate process.

**P5. Preload everything before the loop.**
All images, movies, and textures constructed before the first flip. Then
`gc.collect(); gc.freeze(); gc.disable()`. Re-enable between blocks.

## Data

**P6. Two streams, never mixed: events and samples.**
*Events* are discrete and sparse — state transitions, TTLs, responses, rewards.
One row per thing that happened. CSV.
*Samples* are continuous and dense — gaze at 1000Hz, joystick, analog.
One row per sample. Parquet.
They have different shapes, different rates, and different readers. Keeping them
in one file is what makes analysis code miserable.

**P7. Two logs, never mixed: data and diagnostics.**
The event log is *data* — typed columns, no prose, read by analysis.
The debug log is *diagnostics* — structured JSONL, read by a human debugging.
A line that contains both a measurement and an English sentence is serving
neither purpose. This is the single biggest source of mess in the prior codebase.

**P8. One choke point per stream.**
Every event enters through exactly one function. Every sample enters through
exactly one function. Improve timestamping once, and it improves everywhere.
Nothing else in the codebase is permitted to append to a data stream.

**P9. Open formats only.**
CSV for events, Parquet for samples, JSON for metadata. Every one of these has
a native reader in Python, R, and MATLAB, plus a command-line dump. No format
that requires our own code to read.

## Structure

**P10. Hardware lives behind a Protocol.**
`pulse()`, `reward()`, `gaze()` are interfaces. Real, dummy, and future backends
implement them. A task file never imports `nidaqmx` or `pylink`. This is what
makes laptop development possible and what makes a wiring change a one-file edit.

**P11. Unimplemented is explicit.**
`raise NotImplementedError("eyna: gaze() — see spec/SPEC.md §Eye")` beats a
missing method or a silent wrong answer. Stubs are documentation.

**P12. Dummy mode is never a code edit.**
It is a flag. If making something run off-rig requires commenting out lines,
the abstraction has failed.

**P13. Match the lab's conventions before inventing our own.**
Names, session IDs, directory layout, and field names come from `CCLabDataOrg`
where it has an answer. Where its doc and its code disagree, write what the
*code* consumes and raise the divergence separately — the goal is data that
loads, not a point proved. A convention we invent is one more thing to defend;
a convention we adopt is one fewer.

## Failure

**P14. At most one trial may ever be lost.**
Flush after every trial. Wrap the session in `try/finally` so a crash, a
`KeyboardInterrupt`, or an EyeLink timeout still closes files and releases
hardware. Partial data is data; a zero-byte file is a lost session.

**P15. Append, never rewrite.**
Files open once and are appended to. Never rewrite a data file in place — a
crash mid-rewrite loses everything, not just the tail.

**P16. Fail loudly at startup, gracefully at runtime.**
Missing hardware, missing stimuli, unwritable paths: crash immediately, before
the animal is in the chair. Once the session is running, degrade and log rather
than abort.

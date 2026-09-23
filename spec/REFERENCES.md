# External reference code

Read-only repos this template was built *from*. They were submodules until
2026-08-25; they are now independent checkouts, referenced by path and URL
rather than pinned.

**All are temporary.** They are the code being replaced. Once `src/cclab_rig/`
is mature they stop being references and these entries get deleted.

| Repo | Clone URL | Local path |
|---|---|---|
| `cclab-matlab-tools` | `git@github.com:Qu1ncyRy4n/cclab-matlab-tools` | `../../archive-ref/cclab-matlab-tools` |
| `RoSE_Task_Code` | `git@github.com:Qu1ncyRy4n/RoSE_Task_Code.git` | `../../archive-ref/RoSE_Task_Code` |
| `cclab_movie_project` | `git@github.com:Qu1ncyRy4n/cclab_movie_project.git` | `../../CogCtrlLab/cclab_movie_project` |
| `CCLabDataOrg` | lab org repo | `../CCLabDataOrg` |

Most now live under `research/archive-ref/`, not `research/CogCtrlLab/` as this
file previously said. `CCLabDataOrg` is under `research_infra/`, beside this
repo.

⚠ **`cclab-matlab-tools` exists twice.** It is a standalone checkout in
`archive-ref/`, and it is *also* a live submodule at
`CogCtrlLab/cclab_movie_project/Code/cclab-matlab-tools`, pinned at `a511cdc`.
Two copies of read-only reference code will drift, and the submodule is the one
the MATLAB task actually loads via `addpath`. **Unresolved:** which is
canonical. Until that is decided, this repo's test fixtures are byte copies
taken from `archive-ref/` (see `tests/fixtures/cfg/`), pinned deliberately so
an upstream change surfaces as a failing test rather than a silent difference.

To get them by hand:

```bash
cd ~/dev/research/archive-ref
git clone git@github.com:Qu1ncyRy4n/cclab-matlab-tools
git clone git@github.com:Qu1ncyRy4n/RoSE_Task_Code.git
```

## Why not submodules

They were, and it was wrong twice over.

**It was broken.** `.gitmodules` used relative URLs (`./cclab_movie_project`),
which resolve against the *superproject* remote — so a fresh
`git submodule update --init` looked for
`Qu1ncyRy4n/psychopy_template/cclab_movie_project` and 404'd. It only worked
here because both had been cloned by hand. This template is meant to be
publicly cloneable by the lab; a template nobody else can clone is not one.

**It was the wrong shape anyway.** A submodule pins a commit, which is what you
want for a dependency you build against and must reproduce. These are neither:
they are prior-art we read for hardware facts and task structure, and they are
scheduled for deletion. Pinning a commit of something you are actively replacing
buys nothing and adds clone friction for every user of the template.

## What each is for

**`cclab-matlab-tools`** — the source of hardware truth, and the single most
load-bearing reference here. It is the DAQ layer being replaced: `cclabInitDIO`,
`cclabPulse`, `cclabReward`, `cclabCloseDIO`, `cclabJoystickPos`, `statemgr.m`,
plus `cfg/*.txt` and the `dio-ni-win.md` / `rewardtiming.md` notes.

Reading it rather than the prose spec corrected four things that had already
been coded wrong:

- `cclabPulse` takes a *string* of line labels and writes one atomic sample, so
  multiple lines assert together. That is a strobed word, and it largely
  answers Q4 — with `cclabInitDIO.m:125` fixing bit order as "first channel is
  lowest order bit".
- `cclabReward`'s gap defaults to **50 ms, not 0**, and it takes a `margin`
  parameter. A zero gap pours `n` deliveries as one unbroken volume.
- `cclabJoystickPos` returns 1/0/-1, not volts, and `getJoyPos` derives the
  axis sign from the *order* of the calibration pair.
- the real `cfg/*.txt` files differ from the spec's example in three ways; see
  `SPEC.md` §Config.

It also contains more than `SPEC.md` accounted for — `eyetracker.m`,
`imageset.m`, `responder.m`, `preamble.m`, `pixdegcvt.m`, `FixationPoint.m`,
`AnimMgr.m` — several of which overlap work this repo would otherwise reinvent.
`pixdegcvt.m` in particular should be read before `display.py` is written.

**`cclab_movie_project`** — the retired free-viewing task, and the source of the
default timings in `templates/minimal_fixation.py`. Its `Code/exp01_transitions/`
is the paradigm `templates/freeview_movie.py` is meant to reproduce.

**`RoSE_Task_Code`** — source of task structure, and a working PsychoPy codebase
with EYNA integration. The useful body is `session_1_task_code/2_dst_er_EYNA/`.
`context.py` is the standout: its `ExperimentContext` argues the explicit
dependency-injection case against module globals, and `Session` here follows it
directly, including lifting `DebugConfig` wholesale. `eyna_utils.py` is the
reference `eye/eyna.py` points at. Read for paradigm shape, not for paradigms to
copy; the interface is explicitly up for reconsideration.

**`CCLabDataOrg`** — the lab's data standard, which we write into rather than
compete with. Divergences are recorded in `DATA_CONTRACT.md`.

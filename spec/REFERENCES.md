# External reference code

Two read-only repos this template is being built *from*. They were submodules
until 2026-08-25; they are now independent checkouts, referenced by path and URL
rather than pinned.

**Both are temporary.** They are the code being replaced. Once `src/cclab_rig/`
is mature they stop being dependencies and these entries get deleted.

| Repo | Clone URL | Expected local path |
|---|---|---|
| `cclab_movie_project` | `git@github.com:Qu1ncyRy4n/cclab_movie_project.git` | `../../CogCtrlLab/cclab_movie_project` |
| `RoSE_Task_Code` | `git@github.com:Qu1ncyRy4n/RoSE_Task_Code.git` | `../../CogCtrlLab/RoSE_Task_Code` |

Both live under `research/CogCtrlLab/`. `cclab_movie_project` is declared in the
user's nix manifest, so `dev-sync` guarantees it is present; `RoSE_Task_Code`
should be declared alongside it.

To get them by hand:

```bash
git clone git@github.com:Qu1ncyRy4n/cclab_movie_project.git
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

**`cclab_movie_project`** — source of hardware truth. `Code/cclab-matlab-tools/`
is the DAQ layer being replaced: `cclabInitDIO`, `cclabPulse`, `cclabReward`,
`cclabCloseDIO`, plus `cfg/*.txt` (the BNC-to-pin wiring map and measured
joystick calibration voltages) and `rewardtiming.md`. `spec/SPEC.md` was written
by reading this. The task itself is retired.

**`RoSE_Task_Code`** — source of task structure. The useful body is
`session_1_task_code/2_dst_er_EYNA/`. Read for paradigm shape, not for
paradigms to copy; the interface is explicitly up for reconsideration.

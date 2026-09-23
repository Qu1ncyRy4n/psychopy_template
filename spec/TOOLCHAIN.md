# Toolchain and quality bar

The posture of `~/dev/nix-config/docs/rust-toolchain.md`, translated to Python.

Status: **proposed**, 2026-09-22. Decision level: interface.

## The goal, stated honestly

The developer's framing: *get the compile-time guarantees of Rust — no
undefined behaviour, no unchecked casts, reduced errors and crashes. Compile
once, see every error. Compile again, it is correct and fully defined.*

Python cannot deliver that, and a document that pretends otherwise is worse
than useless because it produces false confidence on a rig with an animal in
the chair. What follows is the honest mapping: what transfers, what partially
transfers, and what does not transfer at all — with the mitigation for each.

The operational target is narrower than Rust's and achievable: **when `just
check` passes, no failure remains that static analysis could have caught.**
Everything the checker cannot see is pushed to a boundary, and that boundary is
checked at runtime.

## What transfers

| Rust guarantee | Python mechanism | Enforced by |
|---|---|---|
| Exhaustive `match` | `StrEnum` states + `assert_never()` in dispatch | mypy, pyright |
| `Option<T>` is explicit | `X \| None`, no implicit optional | `strict_optional`, `no_implicit_optional` |
| No implicit coercion | no `Any`, no bare `cast()` | `disallow_any_explicit`, ruff `ANN401` |
| Immutable by default | `@dataclass(frozen=True, slots=True)`, `Final` | ruff, mypy |
| `&[T]` over `&mut Vec<T>` | `Sequence`/`Mapping` in signatures, never `list`/`dict` | review + ruff |
| Deny `unwrap`/`expect` | ban bare `assert` in production, ban unexplained `# type: ignore` | ruff `S101`, mypy `enable_error_code = ignore-without-code` |
| Deny `todo!`/`unimplemented!` | `NotImplementedError` permitted **only** in declared-stub modules | ruff per-file-ignores |
| RAII / `Drop` | context managers, `try/finally` on every hardware handle | review + P14 tests |

The exhaustiveness row is the most valuable one and it is worth stating plainly:
because every state is an enum member and every dispatch ends in
`assert_never(state)`, **adding a state breaks the build until every handler
covers it.** `statemgr.m` and `RoSE`'s `trial_runner.py` both dispatch on bare
strings, where the same mistake is a silent no-op at 3 a.m. on a rig.

## What partially transfers

**Errors as values.** Rust puts fallibility in the signature (`Result<T, E>`,
`?`). Python hides it in exceptions, which no checker tracks. We do not
simulate `Result` — an `Either` type in Python is a costume, not a guarantee.
Instead:

- a typed exception hierarchy rooted at `CclabRigError` (see `errors.py`),
- ruff `TRY`, `BLE`, `EM` deny bare `except:` and swallowed exceptions,
- every public function documents what it raises, and that docstring is the
  contract,
- P16 splits the two regimes: **fail loudly at startup, gracefully at runtime.**

**Resource safety.** No borrow checker, but the failure we actually care about
is a DAQ task or EDF handle left open after a crash. Context managers plus the
`try/finally` session wrapper cover it, and a test asserts that an exception
mid-trial still closes every handle.

## What does not transfer, and the mitigation

| Rust | Reality | Mitigation |
|---|---|---|
| Types checked by the compiler | annotations are erased at runtime | `beartype` at boundaries (below) |
| Memory safety | GC'd already; not our failure mode | n/a |
| `indexing_slicing` deny | no equivalent lint exists | review; prefer `.get()` and unpacking |
| `as_conversions` deny | no equivalent lint exists | no bare `int()`/`float()` on external input; parse in one place and return a typed value |
| Data-race freedom | GIL, and P4 bans threads in a trial anyway | P4 is the rule; a test asserts no thread is spawned during a trial |

### beartype, and where it is banned

Static checking proves things about code it can see. It proves nothing about a
value that arrived from `cfg/rig-right.txt`, a PsychoPy dialog, a `.mat` file,
or an EyeLink sample — which is where every value in this library comes from.
`beartype` closes that gap by validating annotations at the call boundary.

**Applied to:** the public API surface, `rig/config.py`, the eye-tracker
backends, and the event/sample writers.

**Banned from:** anything called inside the frame loop. It is fast (O(1), it
samples containers rather than walking them) but "fast" is not "free", and P1/P4
exist because the frame deadline has no slack to lend. The loop is checked
statically and covered by tests; it is not decorated.

This split is a rule, not a preference, and `tests/test_principles.py` asserts
it by inspecting the decorated set.

## The check loop

```sh
just check
```

which is exactly:

```sh
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pyright
uv run pytest
```

Two type checkers because they disagree, and the disagreements are load-bearing:
pyright's narrowing and `Protocol` variance checking are stronger, mypy's plugin
and `--strict` ergonomics are better. A change that satisfies both is
meaningfully more constrained than one satisfying either. This is not "compiling
twice" for its own sake; it is two partial oracles over the same property.

`just check-fast` (ruff + mypy) is the inner-loop command. `just check` is what
CI runs and what gates any commit that touches an interface.

## Lint profile

Deny-by-default, in the spirit of the Rust clippy profile. In `pyproject.toml`:

```toml
[tool.ruff.lint]
select = ["ALL"]
ignore = [
    "D203", "D213",   # docstring style conflicts, pick one side
    "COM812",         # conflicts with the formatter
    "ISC001",         # conflicts with the formatter
    "CPY001",         # requires a copyright header on every file
]
```

`select = ["ALL"]` is deliberately the opposite of the Rust doc's advice against
enabling `clippy::pedantic` wholesale — because ruff's `ALL` is curated and
per-rule suppression is cheap, whereas clippy's restriction group is not. Rules
are removed from `ignore` only with a comment saying why, which keeps the
exception list readable.

Per-file exceptions, each justified:

```toml
[tool.ruff.lint.per-file-ignores]
"tests/*"                  = ["S101", "PLR2004", "ANN"]   # asserts and magic numbers are the point
"src/cclab_rig/eye/eyna.py" = ["ARG002"]                   # declared stubs; args document the future signature
"templates/*"              = ["INP001", "T201"]            # runnable scripts, printing is the interface
```

## Type-checker configuration

```toml
[tool.mypy]
strict = true
warn_unreachable = true
disallow_any_explicit = true
enable_error_code = ["ignore-without-code", "redundant-expr", "truthy-bool"]

[tool.pyright]
typeCheckingMode = "strict"
reportUnnecessaryTypeIgnoreComment = "error"
reportImplicitOverride = "error"
```

`ignore-without-code` matters more than it looks: it turns `# type: ignore` from
an escape hatch into a documented, greppable exception with a named rule.

## Verified, not assumed

Every claim above was probed on 2026-09-22 before being written down
(`/tmp/cclab-toolchain-probe`). Results:

| Claim | Result |
|---|---|
| `select = ["ALL"]` is workable | passes on clean code once `CPY001` is ignored — that was the only rule needing suppression |
| unit types are not interchangeable | `takes_seconds(Millis(5.0))` → `error: incompatible type "Millis"; expected "Seconds" [arg-type]` |
| raw floats cannot slip in | `takes_seconds(5.0)` → same error against `float` |
| adding a state breaks the build | adding `REWARD` without a `match` arm → `error: Argument 1 to "assert_never" has incompatible type "Literal[State.REWARD]"; expected "Never"` |
| beartype catches boundary violations | `BeartypeCallHintParamViolation` on a `str` passed to a `Seconds` parameter — it validates `NewType`, which was the open question |
| beartype is cheap enough for boundaries | **127 ns/call** measured overhead (33 → 160 ns). Fine at a session boundary, not fine 60× per second inside a frame loop — which is why the ban stands |

The exhaustiveness result is the one worth re-reading: the error names the
specific unhandled member. That is the Rust experience, in Python, for free.

**pyright must come from Nix, not pip.** The PyPI `pyright` package is a
bootstrapper that downloads Node at first run, and it fails in a sandbox:
`RuntimeError: nodeenv failed`. `nix-shell -p pyright` gives 1.1.414 directly.
This is not a workaround — it is the Rust doc's rule arriving on schedule: the
toolchain belongs to the project's declared environment, not to a dependency
list. `pyright` therefore appears in `flake.nix` and **not** in
`[dependency-groups] dev`.

## Environment

Two runners, because the machines differ and neither can be dropped:

- **Nix flake `devShell`** on development machines, per the Rust doc's rule that
  the toolchain belongs to the project rather than the user. `.envrc` with `use
  flake` activates it. This is where `just`, both type checkers, and the linters
  come from.
- **`uv` + a committed lockfile** on the rig. Rigs are Windows, there is no Nix,
  and `uv` is native there with no bash dependency. This is already the decision
  recorded in `STATE.md` and it does not change.

The flake provides the *tools*; `uv.lock` pins the *dependencies*. A rig runs
`uv sync --locked` and gets a byte-identical environment without Nix ever being
involved.

**Open:** whether CI runs the Nix path, the uv path, or both. Deferred until
there is CI.

## Python version

`>=3.12`. `RoSE_Task_Code` pins `~=3.10` and `mat_vs_py_bench` allows `>=3.11`,
so this is a divergence and it is deliberate: 3.12 gives `type` statement
aliases, better `assert_never` inference, and `@override`, all of which the
exhaustiveness argument above depends on. The rig installs its own interpreter
via `uv`, so this costs nothing operationally.

If PsychoPy on the rig turns out to constrain the interpreter, that is a real
constraint and this line changes — confirm during the benchmark day.

## What this does not claim

- It does not prevent a dropped frame. That is timing discipline (`PRINCIPLES.md`
  P1–P5) and it is measured, not proved.
- It does not prevent a scientifically wrong experiment. A well-typed task can
  still show the wrong stimulus.
- It does not make Python memory-safe in Rust's sense, because that was never
  the failure mode here.

The claim is narrow and worth making: **no crash on the rig from a class of
error a checker could have seen.**

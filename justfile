# Task runner for cclab-rig. See spec/TOOLCHAIN.md.
#
# `check` is the gate: when it passes, no failure remains that static analysis
# could have caught. It is what CI runs and what gates any interface change.

default: check-fast

# Inner loop: fast enough to run on every save.
check-fast: fmt-check lint types-mypy test

# Full gate. Adds the second type checker, which comes from the Nix devShell.
check: fmt-check lint types-mypy types-pyright test

fmt:
    uv run ruff format .

fmt-check:
    uv run ruff format --check .

lint:
    uv run ruff check .

lint-fix:
    uv run ruff check --fix .

types-mypy:
    uv run mypy

# pyright is provided by flake.nix, not by uv -- the PyPI package bootstraps
# Node at first run and fails in a sandbox.
types-pyright:
    pyright

test:
    uv run pytest

# Everything the rig needs, with no dev tooling.
sync-rig:
    uv sync --locked --extra rig --extra display --extra eyelink

sync:
    uv sync --all-extras

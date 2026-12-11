#!/bin/sh
# Rebuild the simulator's AMY engine with the fixes in bench/amy-patches/, at the commit uv.lock pins.
# Usage: scripts/sim-engine.sh, after `uv sync --dev`. Then run tests with `uv run --no-sync pytest`:
# a plain `uv run` re-syncs to the lock and puts the unpatched engine back.
# Why: AMY 9cdf615 never initializes an osc's portamento history (msynth last_logfreq), so a gliding
# osc's first block starts from whatever malloc returned. On Linux that changes from run to run and
# made the simulator tests flaky; with the patch the engine reads no uninitialized memory (valgrind).
set -e
cd "$(dirname "$0")/.."
REV=$(sed -n 's/^amy = { git = "[^"]*", rev = "\([0-9a-f]*\)" }$/\1/p' pyproject.toml)
[ -n "$REV" ] || { echo "no amy rev in pyproject.toml" >&2; exit 1; }
SRC=$(mktemp -d)
trap 'rm -rf "$SRC"' EXIT
git clone -q https://github.com/shorepine/amy "$SRC/amy"
git -C "$SRC/amy" checkout -q "$REV"
for p in bench/amy-patches/*.patch; do git -C "$SRC/amy" apply "$PWD/$p"; done
uv pip install -q --reinstall --no-deps "$SRC/amy"
echo "simulator engine: AMY ${REV%"${REV#???????}"} + $(ls bench/amy-patches/*.patch | wc -l | tr -d ' ') patch(es)"

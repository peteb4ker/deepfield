#!/bin/sh
# Install the simulator's AMY engine with the fixes in bench/amy-patches/, at the commit pyproject.toml pins.
# Usage: scripts/sim-engine.sh, after `uv sync --dev`. Then run tools with `uv run --no-sync`:
# a plain `uv run` re-syncs to the lock and puts the unpatched engine back.
# The patched engine is built once into build/sim-engine/, named by the Python version, the commit
# and a hash of the patches, so later runs only reinstall that wheel (about a second).
# Why: AMY 9cdf615 never initializes an osc's portamento history (msynth last_logfreq), so a gliding
# osc's first block starts from whatever malloc returned. On Linux that changes from run to run and
# made the simulator tests flaky; with the patch the engine reads no uninitialized memory (valgrind).
set -e
cd "$(dirname "$0")/.."
REV=$(sed -n 's/^amy = { git = "[^"]*", rev = "\([0-9a-f]*\)" }$/\1/p' pyproject.toml)
[ -n "$REV" ] || { echo "no amy rev in pyproject.toml" >&2; exit 1; }
SUM=$(cat bench/amy-patches/*.patch | git hash-object --stdin | cut -c1-12)
PYTHON=$(uv run --no-sync python -c 'import sys; print(sys.executable)')
PY=$("$PYTHON" -c 'import sys; print(sys.implementation.cache_tag)')
OUT=build/sim-engine/$PY-$(echo "$REV" | cut -c1-12)-$SUM
if ! ls "$OUT"/*.whl >/dev/null 2>&1; then
    SRC=$(mktemp -d)
    trap 'rm -rf "$SRC"' EXIT
    git clone -q https://github.com/shorepine/amy "$SRC/amy"
    git -C "$SRC/amy" checkout -q "$REV"
    for p in bench/amy-patches/*.patch; do git -C "$SRC/amy" apply "$PWD/$p"; done
    rm -rf "$OUT"
    uv build -q --wheel --python "$PYTHON" --out-dir "$OUT" "$SRC/amy"
fi
uv pip install -q --reinstall --no-deps "$OUT"/*.whl
echo "simulator engine: AMY $(echo "$REV" | cut -c1-7) + $(ls bench/amy-patches/*.patch | wc -l | tr -d ' ') patch(es)"

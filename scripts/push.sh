#!/bin/sh
# Push the sketch (sketch.py and sketch_parts/, bundled into one file) and ui.py (the front panel) to the
# AMYboard, compiled, and restart the sketch.
# Usage: scripts/push.sh
# The board gets sketch_core.mpy and ui.mpy (compiled here with mpy-cross, bytecode v6.3 like
# the firmware) and board/sketch.py, a small loader the firmware imports. Compiling ~58 KB of
# source on the board needed a ~45 KB block and failed on restarts once the heap fragmented.
set -e
cd "$(dirname "$0")/.."
DEST=/user/current
scripts/sim-engine.sh                      # the simulator tests run on AMY with bench/amy-patches/
uv run --no-sync pytest -q tests           # unit tests: a sketch that crashes at boot gets replaced on the board
# While the sequencer plays, the panel's redraws starve the USB link and big transfers time out
# (board, 2026-12-10: 1 of 4 copies got through, taking 36 s; 12 s with the test rig's OXI stopped). So the
# sketch's timer work (panel and tempo) is skipped for the push (push_quiet). The restart at the
# end clears it; this trap does if the push stops partway. (Timer.deinit() doesn't stop it.)
PAUSE_PANEL="import sys
sk = sys.modules.get('sketch')
if sk and hasattr(sk, 'push_quiet'):
    sk.push_quiet[0] = True"
RESUME_PANEL="import sys
sk = sys.modules.get('sketch')
if sk and hasattr(sk, 'push_quiet'):
    sk.push_quiet[0] = False"
uv run mpremote resume exec "$PAUSE_PANEL"
restarted=
trap '[ -n "$restarted" ] || uv run mpremote resume exec "$RESUME_PANEL" || true' EXIT
mkdir -p build
uv run mpy-cross -o build/ui.mpy ui.py
uv run --no-sync python -m bench.bundle build/sketch_core.py   # sketch.py + sketch_parts/: one file
uv run mpy-cross -o build/sketch_core.mpy build/sketch_core.py
# ui is guarded in the sketch (a failing import just means no panel), so it can go first; a
# ui.py left on the board would win over ui.mpy, so it goes. Then dry run the compiled sketch
# against it under another name (it builds every message and starts nothing) before the live
# sketch is replaced.
uv run mpremote resume fs cp build/ui.mpy :$DEST/ui.mpy
uv run mpremote resume fs cp wavetables/*.wav :$DEST/   # mpremote skips the ones the board already has
DRY_RUN="import sys, os
for f in ('ui.py', 'sketch_dry.mpy'):
    if f in os.listdir('$DEST'):
        os.remove('$DEST/' + f)
sys.modules.pop('ui', None)
sys.modules.pop('sketch_dry', None)
'$DEST' in sys.path or sys.path.insert(0, '$DEST')"
uv run mpremote resume exec "$DRY_RUN"
uv run mpremote resume fs cp build/sketch_core.mpy :$DEST/sketch_dry.mpy
uv run mpremote resume exec "import sys, os
try:
    import sketch_dry
finally:
    sys.modules.pop('sketch_dry', None)
    os.remove('$DEST/sketch_dry.mpy')"
uv run mpremote resume fs cp build/sketch_core.mpy :$DEST/sketch_core.mpy
uv run mpremote resume fs cp board/sketch.py :$DEST/sketch.py
# Free memory first: many restarts without a reboot fragment the heap, and a restart that
# runs out of memory leaves the board with no sketch. If it fails anyway, reboot the board.
out=$(uv run mpremote resume exec "import gc, amyboard; gc.collect(); amyboard.restart_sketch()" 2>&1) || true   # a failure is caught by the check below
restarted=1
echo "$out"
# A restart can fail without saying so here: after many restarts the heap is too fragmented
# to load the sketch (board, 2026-12-10: MemoryError, the firmware's sound left playing). So
# check that the new version is running, and reboot (a fresh heap) if it isn't.
want=$(sed -n "s/^VERSION = '\(.*\)'.*/\1/p" sketch.py)
sleep 2
got=$(uv run mpremote resume exec "import sys; print(sys.modules['sketch'].VERSION if 'sketch' in sys.modules else 'none')" 2>&1 | tail -1 | tr -d '\r')
if [ "$got" != "$want" ]; then
    echo "running: $got, want $want: rebooting the board"
    uv run mpremote reset || true
    sleep 12
    got=$(uv run mpremote resume exec "import sys; print(sys.modules['sketch'].VERSION if 'sketch' in sys.modules else 'none')" 2>&1 | tail -1 | tr -d '\r')
fi
echo "running: $got"
[ "$got" = "$want" ]
# It runs, so keep it as the last good sketch: if a later sketch_core won't load (a heap too
# fragmented, a bad push), the loader falls back to this copy rather than the board losing our
# sketch to the firmware's factory one. Copied on the board (no USB transfer), then renamed over
# the old copy, so there is always a whole one.
uv run mpremote resume exec "import os
with open('$DEST/sketch_core.mpy', 'rb') as src:
    with open('$DEST/sketch_good.tmp', 'wb') as dst:
        while True:
            chunk = src.read(4096)
            if not chunk:
                break
            dst.write(chunk)
os.rename('$DEST/sketch_good.tmp', '$DEST/sketch_good.mpy')
print('last good:', '$want', os.stat('$DEST/sketch_good.mpy')[6], 'B')"

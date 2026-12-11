# AMYboard sketch loader. The sketch itself is sketch_core.mpy: the repo's sketch.py and
# sketch_parts/, bundled into one file and compiled by scripts/push.sh. Loading compiled code takes far less memory than compiling ~58 KB of
# source on the board, which failed on restarts once the heap fragmented (2026-12-10). Don't
# edit this on the board: edit the repo's sketch and push.
#
# This file must never raise. If importing it fails, the firmware overwrites it with its
# factory sketch, and every boot after that plays the factory sound until the next push.
# So a sketch that fails to load is tried once more (a collection often frees the block a
# fragmented heap lacked), then the last version a push saw running (sketch_good.mpy) takes
# over. If neither loads, the loader stays and the next boot tries again.
import sys
import gc


def _load(name):
    sys.modules.pop(name, None)     # a restart, or a failed try, loads it afresh
    gc.collect()
    try:
        return __import__(name)
    except Exception as e:
        sys.modules.pop(name, None)
        print('sketch loader: %s failed: %s: %s' % (name, type(e).__name__, e))
        return None


core = _load('sketch_core') or _load('sketch_core') or _load('sketch_good')
if core is None:
    def loop(tick):
        pass
else:
    sys.modules['sketch'] = core     # tools (push.sh, bench) find the sketch's state under 'sketch'
    loop = core.loop                 # the firmware calls sketch.loop(tick)

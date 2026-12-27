"""Load sketch.py, with its parts (bench/bundle.py), on the desktop.

The sketch's contract: module-level PADS, LEADS, PAD_SOUND and LEAD_SOUND, and
boot_messages(pad, lead) returning the amy.send() keyword dicts boot sends.
Firmware-only modules (amyboard, midi, tulip, sequencer) are stubbed, and `gc` is
MicroPython's (MicroGC: mem_free() and a counting collect()). `amy` is
either a recording stub, whose constants such as amy.SAW_DOWN come back as their
own names, or the real AMY Python module, so boot plays into the engine.
"""
import sys
import types
from pathlib import Path

from bench import bundle

FIRMWARE_MODULES = ('amyboard', 'midi', 'tulip', 'sequencer')


class Anything:
    """Stands in for any firmware module or attribute the sketch touches."""
    def __getattr__(self, name):
        return Anything()

    def __call__(self, *a, **k):
        return Anything()

    def __iter__(self):
        return iter(())


class AmyStub(types.ModuleType):
    """A fake `amy` that records sends and names its constants."""
    def __init__(self):
        super().__init__('amy')
        self.sent = []
        self.ticks = 0      # what sequencer_ticks() reads; tests set it

    def send(self, **kw):
        self.sent.append(kw)

    def sequencer_ticks(self):
        return self.ticks

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return name if name.isupper() else Anything()


class MicroGC(types.ModuleType):
    """MicroPython's `gc` as the sketch uses it: mem_free() reads `free` (bytes), collect()
    counts in `collects`."""
    def __init__(self, free=4_500_000):
        super().__init__('gc')
        self.free, self.collects = free, 0

    def mem_free(self):
        return self.free

    def collect(self):
        self.collects += 1


def load(path, amy=None, name='sketch'):
    """Execute the sketch at `path`; return it as a module.

    With no `amy`, boot's sends land in module.amy.sent. Pass the real `amy`
    module to boot into a running engine. sys.modules is restored afterwards.
    `name` is the module name the firmware imports it under ('sketch_good': the loader's
    fallback).
    """
    path = str(path)
    amy = AmyStub() if amy is None else amy
    names = ('amy', 'gc') + FIRMWARE_MODULES
    saved = {k: sys.modules.get(k) for k in names}
    sys.modules['amy'] = amy
    sys.modules['gc'] = MicroGC()
    for k in FIRMWARE_MODULES:
        sys.modules[k] = Anything()
    module = types.ModuleType(name)
    module.__file__ = path
    module.DESK_TABLE_DIR = str(Path(__file__).resolve().parents[1] / 'wavetables')   # load_tables(): the board's are in /user/current
    try:
        # sketch.py, then its parts (bench/bundle.py), each run in the one namespace in turn:
        # what the bundle the board compiles does, with tracebacks naming the part's own file.
        for piece, text in bundle.pieces(path):
            exec(compile(text, str(piece), 'exec'), module.__dict__)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return module

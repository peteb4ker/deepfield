"""The front panel's cost per timer call, on the desktop: Python time and allocations.

    uv run python -m bench.panel_perf [--calls N] [--only NAME ...]

Runs sketch.py's own timer callback, `service()`, against fake hardware (bench/oled.py:
FakeEncoder, and a display whose drawing calls do nothing), on a simulated clock: a call
every PANEL_PERIOD_MS, the sequencer ticking at 124 BPM, CV and CPU readings with a
little seeded jitter like the board's ADC. Each scenario boots the panel with the
sketch's real `start_panel()`, lets it settle for SETTLE_S (the splash, and any cache
warm-up), then measures CALLS calls.

What the numbers mean for the board:
- **us/call** is the panel's own Python (ui.py and the glue in sketch_parts/panel.py). The drawing
  calls do nothing here; on the board they run in C, and the I2C reads (~12 ms a call)
  and show() (~5-17 ms) come on top. Compare before/after, not against the board.
- **peak B/call** is tracemalloc's peak above the start of the call: the most memory a
  call holds at once. **net B** is what ui.py and the sketch still hold at the end of the
  run that they didn't after its first call (caches growing, leaks). CPython
  frees most temporaries at once and recycles floats, so these understate MicroPython,
  where every float, tuple, dict and string stays on the heap until the next ~300 ms
  collection. bench/panel_board.py measures the exact bytes a call allocates on the board.
- **pixel/redraw** and **blit/redraw** count the drawing calls per redraw. On the board a
  pixel() is a Python-to-C call each, a blit one call for a whole sprite.
- **boot ms** is the Python time of the first SETTLE_S of calls (splash, first draws,
  warm-up), **max ms** the slowest single call in it.
"""
import argparse
import contextlib
import io
import random
import sys
import time
import tracemalloc
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import bundle  # noqa: E402
from bench.loader import load  # noqa: E402
from bench.oled import FakeDisplay, FakeEncoder, FakeFrameBuffer, NullDisplay, NullFrameBuffer  # noqa: E402

PERIOD_MS = 66                 # the sketch's PANEL_PERIOD_MS
TICKS_PER_MS = 124 * 48 / 60000.0   # the sequencer at 124 BPM, 48 PPQ
TICKS_PER_LOOP = 6             # loop(tick) sees every 6th tick
SETTLE_S = 10                  # boot, splash and warm-up before measuring
CALLS = 600                    # measured calls per scenario (~40 s)
BEAT_MS = 484                  # a lead note every beat at 124 BPM
NOTE_MS = 200                  # and its length


class Board:
    """The amyboard module and amy.render_load: CV and CPU with seeded jitter."""
    PRESS, HELD = 1, 2

    def __init__(self, seed, cpu=0.55, cv=(2.5, 1.2), cv_jitter=0.004, cpu_jitter=0.01, pixels=False):
        self.rng = random.Random(seed)
        self.cpu, self.cv = cpu, list(cv)
        self.cv_jitter, self.cpu_jitter = cv_jitter, cpu_jitter
        self.display = FakeDisplay() if pixels else NullDisplay()
        self.enc = FakeEncoder()

    def cv_in(self, channel=0):
        return self.cv[channel] + self.rng.uniform(-self.cv_jitter, self.cv_jitter)

    def render_load(self):
        return self.cpu + self.rng.uniform(-self.cpu_jitter, self.cpu_jitter)

    def encoder(self):
        return self.enc


def framebuf_module(pixels=False):
    """MicroPython's framebuf, as far as start_panel() uses it: sprites are null framebufs,
    or with `pixels` real ones."""
    fb = types.ModuleType('framebuf')
    fb.GS4_HMSB = 2
    kind = FakeFrameBuffer if pixels else NullFrameBuffer
    fb.FrameBuffer = lambda buf, w, h, fmt: kind(w, h)
    return fb


class Rig:
    """sketch.py booted against the fakes, on a simulated clock. With `pixels` the display
    and sprites draw real pixels (bench/panel_movie.py); otherwise they only count calls."""

    def __init__(self, seed=1, pixels=False):
        with contextlib.redirect_stdout(io.StringIO()):   # its import-time boot() finds no timer
            self.sk = sk = load(ROOT / 'sketch.py')
        self.board = Board(seed, pixels=pixels)
        sk.amyboard = self.board
        sk.amy.render_load = self.board.render_load
        self.now = 0
        sk.now_ms = lambda: self.now
        saved = sys.modules.get('framebuf')
        sys.modules['framebuf'] = framebuf_module(pixels)
        try:
            sk.rig[0] = sk.start_panel()
        finally:
            if saved is None:
                sys.modules.pop('framebuf', None)
            else:
                sys.modules['framebuf'] = saved
        assert sk.rig[0] is not None, 'the panel did not start'
        self.enc, self.disp = self.board.enc, self.board.display
        self.lead_on = None

    def advance(self):
        """One timer period: the clock moves on, loop() saw the latest 32nd."""
        self.now += PERIOD_MS
        tick = int(self.now * TICKS_PER_MS) // TICKS_PER_LOOP * TICKS_PER_LOOP
        self.sk.last_tick[0], self.sk.last_tick[1] = tick, self.now

    def call(self):
        self.sk.service()

    def midi(self, *msg):
        self.sk.on_midi(bytes(msg))

    def play(self):
        """A lead note every beat; the pad holds a chord."""
        if self.now % BEAT_MS < PERIOD_MS:
            self.midi(0x91, 72, 100)
            self.lead_on = self.now
        elif self.lead_on is not None and self.now - self.lead_on >= NOTE_MS:
            self.midi(0x81, 72, 0)
            self.lead_on = None


# ---- Scenarios: (setup(rig), per_call(rig, i)) ----

def chord(rig):
    for n in (60, 64, 67):
        rig.midi(0x90, n, 90)


def idle_setup(rig):
    pass


def idle_call(rig, i):
    pass


def playing_setup(rig):
    chord(rig)


def playing_call(rig, i):
    rig.play()


def turning_setup(rig):
    chord(rig)
    rig.enc.pos += 5                      # focus grit
    rig.call()
    rig.enc.events.append((0, rig.board.PRESS))   # edit it
    rig.call()


def turning_call(rig, i):
    rig.play()
    rig.enc.pos += 1 if (i // 40) % 2 == 0 else -1   # a detent a call, back and forth


def saver_setup(rig):
    chord(rig)
    rig.sk.rig[0].panel.last_input = rig.now - rig.sk.ui.SAVER_MS - 1


def cpu_high_setup(rig):
    chord(rig)
    rig.board.cpu = 0.88


def redraw_call(rig, i):
    rig.play()
    rig.sk.rig[0].panel.dirty = True      # force a full redraw every call


SCENARIOS = {
    'idle': ('awake, sequencer running, nothing played', idle_setup, idle_call),
    'playing': ('a held pad chord, a lead note a beat', playing_setup, playing_call),
    'turning': ('playing, and a macro turned a detent a call', turning_setup, turning_call),
    'saver': ('playing, screensaver on (the usual stage state)', saver_setup, playing_call),
    'cpu_high': ('playing at CPU ~88% (the LED blinks; home shows no CPU)', cpu_high_setup, playing_call),
    'redraw': ('playing, a full redraw forced every call', playing_setup, redraw_call),
}


def boot(seed):
    """A rig after SETTLE_S of calls; returns it with the boot phase's time per call."""
    rig = Rig(seed)
    times = []
    for _ in range(SETTLE_S * 1000 // PERIOD_MS):
        rig.advance()
        t0 = time.perf_counter_ns()
        rig.call()
        times.append(time.perf_counter_ns() - t0)
    return rig, times


def panel_memory():
    """Bytes tracemalloc holds that ui.py or the sketch allocated (not the benchmark's own)."""
    snap = tracemalloc.take_snapshot().filter_traces(
        [tracemalloc.Filter(True, str(p)) for p in [ROOT / 'ui.py'] + bundle.pieces_paths(ROOT / 'sketch.py')])
    return sum(t.size for t in snap.traces)


def run(name, calls, seed=1):
    _, setup, per_call = SCENARIOS[name]
    out = {}
    # time
    rig, boot_times = boot(seed)
    out['boot_ms'] = sum(boot_times) / 1e6
    out['boot_max_ms'] = max(boot_times) / 1e6
    setup(rig)
    times, shows = [], rig.disp.shows
    for i in range(calls):
        rig.advance()
        per_call(rig, i)
        t0 = time.perf_counter_ns()
        rig.call()
        times.append(time.perf_counter_ns() - t0)
    out['us_call'] = sum(times) / len(times) / 1e3
    out['max_ms'] = max(times) / 1e6
    out['redraws'] = rig.disp.shows - shows
    # drawing calls per redraw
    rig, _ = boot(seed)
    setup(rig)
    NullFrameBuffer.calls.clear()
    shows = rig.disp.shows
    for i in range(calls):
        rig.advance()
        per_call(rig, i)
        rig.call()
    redraws = max(1, rig.disp.shows - shows)
    out['pixel_redraw'] = NullFrameBuffer.calls.get('pixel', 0) / redraws
    out['blit_redraw'] = NullFrameBuffer.calls.get('blit', 0) / redraws
    # allocations
    rig, _ = boot(seed)
    setup(rig)
    tracemalloc.start()
    peaks = [0] * calls
    for i in range(calls):
        rig.advance()
        per_call(rig, i)
        del rig.sk.amy.sent[:]            # the stub amy's record of sends: not the panel's
        tracemalloc.reset_peak()
        before = tracemalloc.get_traced_memory()[0]
        rig.call()
        peaks[i] = tracemalloc.get_traced_memory()[1] - before
        if i == 0:
            start = panel_memory()
    out['peak_b'] = sum(peaks) / len(peaks)
    out['peak_max_b'] = max(peaks)
    out['net_b'] = panel_memory() - start
    tracemalloc.stop()
    return out


COLUMNS = (('us/call', 'us_call', '%8.0f'), ('max ms', 'max_ms', '%7.2f'), ('redraws', 'redraws', '%7d'),
           ('pixel/redraw', 'pixel_redraw', '%12.0f'), ('blit/redraw', 'blit_redraw', '%11.1f'),
           ('peak B/call', 'peak_b', '%11.0f'), ('peak max B', 'peak_max_b', '%10d'), ('net B', 'net_b', '%7d'),
           ('boot ms', 'boot_ms', '%8.0f'), ('boot max ms', 'boot_max_ms', '%11.1f'))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m bench.panel_perf', description=__doc__.split('\n')[0])
    ap.add_argument('--calls', type=int, default=CALLS)
    ap.add_argument('--only', nargs='*', choices=list(SCENARIOS))
    args = ap.parse_args(argv)
    names = args.only or list(SCENARIOS)
    print('%d calls per scenario, %d ms apart, after %d s of boot and settling.' % (args.calls, PERIOD_MS, SETTLE_S))
    print('%-9s' % 'scenario' + ''.join(' %s' % c[0] for c in COLUMNS))
    results = {}
    for name in names:
        r = results[name] = run(name, args.calls)
        print('%-9s' % name + ''.join(' ' + (fmt % r[key]).rjust(len(label)) for label, key, fmt in COLUMNS))
    print()
    for name in names:
        print('  %-9s %s' % (name, SCENARIOS[name][0]))
    return results


if __name__ == '__main__':
    main()

"""Simulate the sketch's MIDI clock follower against noisy clocks: how soon the shown
tempo locks after Start or a tempo change, and whether it flickers when steady.

    uv run python -m bench.clock_sim

The model (board, 2026-12-10): the timer calls service() every PANEL_PERIOD_MS, sometimes
late (a redraw, ~25 ms) and now and then very late (a GC, 150-300 ms). Each clock byte
lands 0-5 ms late (AMY's render task outranks MIDI), and adds 2 ticks at once."""
import random
from pathlib import Path

from bench.loader import load

SKETCH = Path(__file__).resolve().parents[1] / 'sketch.py'


class Clock:
    """Tick counts over time for a run of (start_ms, bpm) segments; bpm 0 = stopped."""

    def __init__(self, segments, rng, ext=True):
        self.ticks = []        # (ms, count) at each step of the count
        count = 0
        for k, (start, bpm) in enumerate(segments):
            end = segments[k + 1][0] if k + 1 < len(segments) else start + 10 ** 6
            if bpm <= 0:
                continue
            if bpm < 0:
                count = 0
            step = 2 if ext else 1
            period = 60000.0 / (bpm * 48) * step
            t = start
            while t < end:
                count += step
                self.ticks.append((t + (rng.uniform(0, 5) if ext else rng.uniform(0, 5.8)), count))
                t += period
        self.ticks.sort()

    def count_at(self, ms):
        lo, hi = 0, len(self.ticks)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.ticks[mid][0] <= ms:
                lo = mid + 1
            else:
                hi = mid
        return self.ticks[lo - 1][1] if lo else 0


def run(segments, seconds, seed=0, ext=True):
    """The shown tempo after each timer call, as [(ms, bpm, source)]."""
    rng = random.Random(seed)
    sk = load(SKETCH)
    clock = Clock(segments, rng, ext)
    t = 0.0
    out = []
    period = sk.PANEL_PERIOD_MS
    while t < seconds * 1000:
        late = rng.uniform(0, 3)
        r = rng.random()
        if r < 0.25:
            late += rng.uniform(5, 25)        # a redraw
        elif r < 0.25 + 0.066 / 7:
            late += rng.uniform(150, 300)     # a GC, every ~7 s
        t += period + late
        sk.amy.ticks = clock.count_at(t)
        sk.now_ms = lambda: int(t)
        sk.service()
        out.append((t, sk.tempo[0], sk.clock_source[0]))
    return out


def lock_time(out, after_ms, bpm):
    """ms from after_ms until the shown tempo is bpm and stays bpm, or None."""
    locked = None
    for t, shown, _ in out:
        if t < after_ms:
            continue
        if shown == bpm:
            if locked is None:
                locked = t
        else:
            locked = None
    return None if locked is None else locked - after_ms


def changes(out, after_ms):
    """How many times the shown tempo changed after after_ms."""
    shown = [b for t, b, _ in out if t >= after_ms]
    return sum(1 for a, b in zip(shown, shown[1:]) if a != b)


def main():
    print('start from stopped (ext): lock ms, by tempo')
    for bpm in (60, 100, 124, 136, 180):
        times = [lock_time(run([(0, 0), (500, bpm)], 6, seed), 500, bpm) for seed in range(20)]
        ok = [x for x in times if x is not None]
        print('  %3d BPM: median %s  worst %s  failed %d' % (
            bpm, sorted(ok)[len(ok) // 2] if ok else '-', max(ok) if ok else '-', len(times) - len(ok)))
    print('tempo change while running (ext): lock ms')
    for a, b in ((124, 136), (136, 100), (124, 125), (124, 128), (60, 61), (180, 60)):
        times = [lock_time(run([(0, a), (6000, b)], 12, seed), 6000, b) for seed in range(20)]
        ok = [x for x in times if x is not None]
        print('  %3d -> %3d: median %s  worst %s  failed %d' % (
            a, b, sorted(ok)[len(ok) // 2] if ok else '-', max(ok) if ok else '-', len(times) - len(ok)))
    print('steady for 60 s: shown changes after lock (want 0)')
    for bpm in (60, 123, 124, 136, 180):
        flick = [changes(run([(0, bpm)], 60, seed), 3000) for seed in range(10)]
        print('  %3d BPM: %s' % (bpm, flick))
    out = run([(0, 124)], 10, 1, ext=False)
    print('board clock (INT): source', out[-1][2], 'tempo', out[-1][1])


if __name__ == '__main__':
    main()

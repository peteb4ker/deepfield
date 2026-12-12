"""The front panel as a short loop: the sketch's own panel code, played and turned.

    uv run python -m bench.panel_movie [OUT.webp] [--scale N]

Boots sketch.py against the fake panel hardware (bench/panel_perf.py's Rig, drawing
real pixels), holds a pad chord and plays a lead note a beat, and works the knob
through TOUR: focus a macro, turn it up and hold to put it back, browse the pad bank
and back out, open the System page and close it. Every timer call's screen is a frame
(PERIOD_MS apart, about 15 a second). The loop ends where it began, so it repeats
cleanly. The project page's hero is this loop (web/build_site.py).
"""
import argparse
import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import panel_perf as pp      # noqa: E402
from bench.oled import oled_image       # noqa: E402

LOOP_S = 24                # the loop's length, seconds
SETTLE_S = 3               # boot and splash before the first frame

# (second, action): 'turn+' / 'turn-' one detent, 'press', 'hold'. From home with PAD
# focused, four detents reach Brightness (ui.FOCUS: pad, cutoff, drift, lead, brightness, ...).
TOUR = (
    (4.5, 'turn+'), (5.0, 'turn+'), (5.5, 'turn+'), (6.0, 'turn+'),   # focus walks to Brightness
    (7.0, 'press'),                                          # edit it
) + tuple((7.6 + 0.12 * i, 'turn+') for i in range(14)) + (  # turn it up
    (10.4, 'hold'),                                          # hold: put it back
    (11.2, 'turn-'), (11.6, 'turn-'), (12.0, 'turn-'), (12.4, 'turn-'),   # focus back to PAD
    (13.2, 'press'),                                         # browse the pad bank
    (14.2, 'turn+'), (15.2, 'turn+'),
    (16.4, 'hold'),                                          # hold: cancel the browse
    (17.4, 'hold'),                                          # hold: the System page
    (20.2, 'hold'),                                          # and back home
)


def frames(loop_s=LOOP_S, tour=TOUR, seed=1, log=None):
    """[(pixels, ms)]: each distinct screen in order and how long it shows. A `log` list
    gets each call's (page, editing, focus, ccs) after it, for tests."""
    with contextlib.redirect_stdout(io.StringIO()):
        rig = pp.Rig(seed, pixels=True)
    pp.chord(rig)
    for _ in range(SETTLE_S * 1000 // pp.PERIOD_MS):
        rig.advance()
        rig.play()
        rig.call()
    steps = [(round(t * 1000 / pp.PERIOD_MS), what) for t, what in tour]
    out = []
    for i in range(loop_s * 1000 // pp.PERIOD_MS):
        for _, what in (s for s in steps if s[0] == i):
            act(rig, what)
        rig.advance()
        rig.play()
        rig.call()
        if log is not None:
            p = rig.sk.rig[0].panel
            log.append((p.page, p.editing, p.focus, dict(rig.sk.ccs)))
        px = rig.disp.px
        if out and (out[-1][0] == px).all():
            out[-1][1] += pp.PERIOD_MS
        else:
            out.append([px.copy(), pp.PERIOD_MS])
    return [(px, ms) for px, ms in out]


def act(rig, what):
    if what == 'turn+':
        rig.enc.pos += 1
    elif what == 'turn-':
        rig.enc.pos -= 1
    else:
        rig.enc.events.append((0, rig.board.PRESS if what == 'press' else rig.board.HELD))


def save_webp(path, scale=3, **kw):
    """Write the loop as an animated WebP with the OLED look; returns the frame count."""
    shots = frames(**kw)
    images = [oled_image(px, scale) for px, _ in shots]
    images[0].save(path, save_all=True, append_images=images[1:], duration=[ms for _, ms in shots],
                   loop=0, lossless=False, quality=80, method=6)
    return len(images)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m bench.panel_movie', description=__doc__.split('\n')[0])
    ap.add_argument('out', nargs='?', default='printouts/panel.webp')
    ap.add_argument('--scale', type=int, default=3)
    args = ap.parse_args(argv)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    n = save_webp(args.out, args.scale)
    print('%s: %d frames, %d s, %d KB' % (args.out, n, LOOP_S, Path(args.out).stat().st_size // 1024))


if __name__ == '__main__':
    main()

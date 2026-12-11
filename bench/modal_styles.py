"""Mockups of the edit modal in the panel's theme, to pick from.

    uv run python -m bench.modal_styles [--out printouts/ui/modal-styles]

Each style replaces ui.modal and ui.modal_patch for the render only (ui.py is untouched).
Writes a PNG per screen and one sheet: a row per style, the current v0.28 box first."""
import argparse
import math
from pathlib import Path

import ui
from bench.labels import ROOT, sheet, state
from bench.loader import load
from bench.oled import FakeFrameBuffer
from ui import BLACK, DIM, HI, MID, RULE, SOFT

# (file name, caption, focus, CC value or None for a browse)
SCREENS = (('drift', 'drift 101', 76, 101),
           ('bright', 'bright -34', 74, 30),
           ('echo', 'echo 127', 75, 127),
           ('grit', 'grit 64', 77, 64),
           ('pad', 'browsing pads', 'pad', None),
           ('lead', 'browsing leads', 'lead', None))


# ---- shared bits ----

def dither_shadow(fb, x, y, w, h, d, col):
    """A checkered drop shadow, like the dunes' dithered fill."""
    for yy in range(y + d, y + h + d):
        for xx in range(x + d, x + w + d):
            if (xx + yy) % 2 == 0 and (xx >= x + w or yy >= y + h):
                fb.pixel(xx, yy, col)


def signed_value(fb, cc, state, cx, y, scale=3):
    """The value as the v0.28 modal shows it: bright signed around 0, the rest 0..127."""
    value = ui.macro_value(state, cc)
    shown = value - 64 if cc in ui.BIPOLAR else value
    mag = -shown if shown < 0 else shown
    sign = '-' if shown < 0 else '+' if (shown and cc in ui.BIPOLAR) else ''
    step = 6 * scale
    vw = (len(sign) + ui.digit_count(mag)) * step - scale
    vx = cx - vw // 2
    if sign:
        ui.text(fb, sign, vx, y, HI, scale)
        vx += step
    ui.number(fb, mag, vx, y, HI, scale)


def frac_and_zero(cc, state):
    value = ui.macro_value(state, cc)
    return value / 127.0, (0.5 if cc in ui.BIPOLAR else 0.0), cc in state['ccs']


def label_2x(fb, cc, cx, y, col):
    parts = ui._label_parts(cc, True)
    lx = cx - ui._parts_w(parts, 2) // 2
    for key, bits in parts:
        ui.bitmap(fb, key, bits, lx, y, col, 2)
        lx += len(bits[0]) * 2 + 4


def segments(fb, x, y, w, h, frac, zero, live, seg=4):
    """A segmented meter lit from `zero` (a fraction) to `frac`, with a tick at zero."""
    n = w // seg
    a, b = sorted((int(zero * n + 0.5), int(frac * n + 0.5)))
    for i in range(n):
        lit = a <= i < b or (a == b and i == a and False)
        fb.fill_rect(x + i * seg, y, seg - 1, h, (HI if live else MID) if lit else RULE)
    zx = x + int(zero * n + 0.5) * seg - 1
    fb.vline(max(x, zx), y - 2, h + 4, SOFT)


def bank_dots(fb, cx, y, bank, name, playing, moon=False):
    step = 11
    x = cx - ((len(bank) - 1) * step + 5) // 2
    for i, p in enumerate(bank):
        col = HI if p == name else MID if p == playing else RULE
        if moon:                                 # a moon, like the pad's: a rounded 5x7
            fb.fill_rect(x + i * step, y + 1, 5, 5, col)
            fb.fill_rect(x + i * step + 1, y, 3, 7, col)
        else:
            fb.fill_rect(x + i * step, y, 5, 5, col)


def browse_middle(fb, x, y, w, name, playing, ny, nowy):
    ui.text(fb, '<', x + 5, ny + 1, SOFT, 2)
    ui.text(fb, '>', x + w - 16, ny + 1, SOFT, 2)
    ui.text_center(fb, name, x + w // 2, ny, HI, 2, shadow=RULE)
    ui.text_center(fb, 'NOW ' + playing, x + w // 2, nowy, MID)


# ---- A: night card. The panel's focus look (an inverse plate) for the title, a dithered
# shadow like the dunes' fill, the System page's segmented meter, moons for the bank. ----

def a_box(fb):
    x, y, w, h = ui.MODAL_X, ui.MODAL_Y, ui.MODAL_W, ui.MODAL_H
    dither_shadow(fb, x, y, w, h, 3, MID)
    fb.fill_rect(x, y, w, h, BLACK)
    ui.frame(fb, x, y, w, h, HI)
    fb.fill_rect(x + 1, y + 1, w - 2, 24, HI)        # the title plate
    return x, y, w, h


def a_modal(fb, cc, state):
    x, y, w, h = a_box(fb)
    label_2x(fb, cc, x + w // 2, y + 4, BLACK)
    signed_value(fb, cc, state, x + w // 2, y + 32)
    frac, zero, live = frac_and_zero(cc, state)
    segments(fb, x + 10, y + h - 16, w - 20, 7, frac, zero, live)


def a_patch(fb, part, name, playing, bank):
    x, y, w, h = a_box(fb)
    ui.text_center(fb, part.upper(), x + w // 2, y + 5, BLACK, 2)
    browse_middle(fb, x, y, w, name, playing, y + 32, y + 52)
    bank_dots(fb, x + w // 2, y + h - 15, bank, name, playing, moon=True)


# ---- B: in its world. The box keeps v0.28's frame and shadow but carries its part's world:
# a pad item's meter is a dune along the box's floor (lit up to the value); a lead item has
# the creature standing on the box's top edge, glowing with bright and growing grit's spikes,
# its meter the dotted ground it walks on. ----

def b_box(fb):
    return ui.modal_box(fb)


def b_dune_meter(fb, x, y, w, frac, zero, live):
    """A dune line across the box floor: lit from zero to the value, with a 0 tick."""
    a, b = sorted((x + int(zero * (w - 1)), x + int(frac * (w - 1))))
    for xx in range(x, x + w):
        yy = y + 2 + int(-2 * math.sin(2 * math.pi * (xx - x) / 32.0))
        on = a <= xx <= b and frac != zero
        fb.pixel(xx, yy, (HI if live else MID) if on else DIM)
        if on:
            fb.pixel(xx, yy + 1, HI if live else MID)
        for fy in range(yy + 2 + (xx % 2), y + 9, 2):   # the dithered sand below
            fb.pixel(xx, fy, RULE)
    zx = x + int(zero * (w - 1))
    fb.vline(zx, y - 3, 5, SOFT)


def b_ground_meter(fb, x, y, w, frac, zero, live):
    """The lead's dotted ground: solid from zero to the value, with a 0 tick."""
    a, b = sorted((x + int(zero * (w - 1)), x + int(frac * (w - 1))))
    for xx in range(x, x + w):
        on = a <= xx <= b and frac != zero
        if on:
            fb.fill_rect(xx, y, 1, 3, HI if live else MID)
        elif xx % 3 == 0:
            fb.pixel(xx, y + 1, MID)
    fb.vline(x + int(zero * (w - 1)), y - 3, 9, SOFT)


def b_creature_on_box(fb, state, x, y):
    col = ui._brt_look(ui.macro_value(state, 74))[1]
    spikes = (ui.macro_value(state, 77) + 16) // 32
    ui.critter(fb, x, y - 16, col, spikes, True)


def b_modal(fb, cc, state):
    x, y, w, h = b_box(fb)
    lead = ui.PART_OF[cc] == 'lead'
    label_2x(fb, cc, x + w // 2 - (10 if lead else 0), y + 7, HI)
    signed_value(fb, cc, state, x + w // 2, y + 31)
    frac, zero, live = frac_and_zero(cc, state)
    if lead:
        b_ground_meter(fb, x + 8, y + h - 14, w - 16, frac, zero, live)
        b_creature_on_box(fb, state, x + w - 26, y)
    else:
        b_dune_meter(fb, x + 2, y + h - 14, w - 4, frac, zero, live)


def b_patch(fb, part, name, playing, bank):
    x, y, w, h = b_box(fb)
    ui.text_center(fb, part.upper(), x + w // 2 - (10 if part == 'lead' else 0), y + 7, HI, 2)
    browse_middle(fb, x, y, w, name, playing, y + 28, y + 48)
    bank_dots(fb, x + w // 2, y + h - 14, bank, name, playing, moon=(part == 'pad'))
    if part == 'lead':
        b_creature_on_box(fb, state({}), x + w - 26, y)
    else:                                       # a moon over the pad's box
        fb.fill_rect(x + w - 16, y - 7, 7, 9, HI)
        fb.fill_rect(x + w - 17, y - 6, 9, 7, HI)
        fb.pixel(x + w - 14, y - 4, SOFT)


# ---- C: pocket LCD. Square corners and a double frame, a hard solid shadow, an inverse title
# strip with the word in caps and the CC number, chunky segments and a 0 marker. ----

def c_box(fb):
    x, y, w, h = ui.MODAL_X, ui.MODAL_Y, ui.MODAL_W, ui.MODAL_H
    fb.fill_rect(x + 3, y + 3, w, h, DIM)
    fb.fill_rect(x, y, w, h, BLACK)
    fb.rect(x, y, w, h, HI)
    fb.rect(x + 2, y + 2, w - 4, h - 4, MID)
    fb.fill_rect(x + 2, y + 2, w - 4, 13, HI)          # the title strip
    return x, y, w, h


def c_modal(fb, cc, state):
    x, y, w, h = c_box(fb)
    parts = ui._label_parts(cc, False)
    for key, bits in parts:
        ui.bitmap(fb, key, bits, x + 6, y + 5, BLACK)
    ui.text(fb, ui.WORDS[cc].upper(), x + 19, y + 5, BLACK)
    ui.text_right(fb, 'CC%d' % cc, x + w - 6, y + 5, BLACK)
    signed_value(fb, cc, state, x + w // 2, y + 24)
    frac, zero, live = frac_and_zero(cc, state)
    sx, sw, sy = x + 9, w - 18, y + h - 22
    segments(fb, sx, sy, sw, 9, frac, zero, live, seg=6)
    zx = sx + int(zero * (sw // 6) + 0.5) * 6 - 1
    for i in range(4):                                  # a 0 marker under the meter
        fb.hline(max(sx, zx) - i, sy + 12 + i, 1 + 2 * i, SOFT)


def c_patch(fb, part, name, playing, bank):
    x, y, w, h = c_box(fb)
    ui.text(fb, part.upper(), x + 6, y + 5, BLACK)
    i = bank.index(name) + 1 if name in bank else 0
    ui.text_right(fb, '%d/%d' % (i, len(bank)), x + w - 6, y + 5, BLACK)
    browse_middle(fb, x, y, w, name, playing, y + 26, y + 46)
    n = len(bank)
    sw = 18
    sx = x + (w - n * (sw + 3) + 3) // 2
    for k, p in enumerate(bank):
        col = HI if p == name else MID if p == playing else RULE
        fb.fill_rect(sx + k * (sw + 3), y + h - 18, sw, 7, col)


STYLES = (('now', 'v0.28 (now)', ui.modal, ui.modal_patch),
          ('a', 'A night card', a_modal, a_patch),
          ('b', 'B in its world', b_modal, b_patch),
          ('c', 'C pocket LCD', c_modal, c_patch))


def render(sk, focus, value):
    p = ui.Panel(sk.PAD_BANK, sk.LEAD_BANK)
    ccs = {74: 92, 75: 70, 76: 80, 77: 50}
    if value is not None:
        ccs[focus] = value
    st = state(ccs)
    p.focus = focus
    p.press(st, 0)
    if value is None:
        p.browse = 2
    fb = FakeFrameBuffer()
    p.draw(fb, st, 0)
    return fb


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--out', default=str(ROOT / 'printouts' / 'ui' / 'modal-styles'))
    out = Path(a.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    sk = load(ROOT / 'sketch.py')
    keep = ui.modal, ui.modal_patch
    paths, captions = [], []
    try:
        for key, title, m, mp in STYLES:
            ui.modal, ui.modal_patch = m, mp
            for fname, caption, focus, value in SCREENS:
                path = out / ('%s-%s.png' % (key, fname))
                render(sk, focus, value).save_png(path)
                paths.append(path)
                captions.append('%s: %s' % (title, caption))
    finally:
        ui.modal, ui.modal_patch = keep
    sheet(paths, captions, out / 'sheet.png', per_row=len(SCREENS))
    print('wrote', out)


if __name__ == '__main__':
    main()

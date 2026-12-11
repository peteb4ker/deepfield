"""Whole pages: cover, one per patch, the drawing board, the live controls."""
import math

from reportlab.pdfbase.pdfmetrics import stringWidth

from .draw import paper, spaced, stamp, text
from .panels import PANEL_LAYOUT
from .textutil import clean, wrap
from .theme import (CARD, CARD_RULE, CARD_RULE_STAB, GOLD, INK, KIND_ACCENT, KIND_CH,
                    KIND_LABEL, LEFT, M, MONO, MONO_B, ON_INK, PAGE_H, PAGE_W, PAPER, RIGHT,
                    RULE, SANS, SANS_B, SANS_I, SOFT)


def footer(c, page, info):
    c.setStrokeColor(RULE)
    c.setLineWidth(0.6)
    c.line(M, 22, PAGE_W - M, 22)
    spaced(c, M, 11, 'AMYboard patch book  ·  sketch %s  ·  %s' % (info.version, info.sha), size=5.5,
           color=SOFT, tracking=1.0)
    text(c, PAGE_W - M, 11, str(page), SANS_B, 7, SOFT, 'right')


def saw_band(version, n=14, steps=900):
    """The cover's field of detuned saws: [(index, [(u, level -1..1), ...])], u from 0 to 1."""
    seed = sum(ord(ch) for ch in version)
    waves = []
    for i in range(n):
        detune = (i - (n - 1) / 2) * 0.012
        phase = ((seed * (i + 3)) % 97) / 97
        cycles = 7.5 * (1 + detune)
        pts = []
        for s in range(steps + 1):
            u = s / steps
            frac = (u * cycles + phase) % 1.0
            pts.append((u, (1 - 2 * frac) * (0.55 + 0.45 * math.sin(math.pi * u))))
        waves.append((i, pts))
    return waves


def cover(c, info, toc, white):
    paper(c, white)
    band_y, band_h = 84, 120
    for i, pts in saw_band(info.version):
        path = c.beginPath()
        for s, (u, level) in enumerate(pts):
            xy = (M + (PAGE_W - 2 * M) * u, band_y + band_h / 2 + (band_h / 2) * level)
            (path.moveTo if s == 0 else path.lineTo)(*xy)
        c.setStrokeColor(LEFT if i % 2 == 0 else RIGHT)
        c.setStrokeAlpha(0.22)
        c.setLineWidth(0.9)
        c.drawPath(path, stroke=1, fill=0)
    c.setStrokeAlpha(1)
    # sun rings, upper right
    for k in range(9):
        c.setStrokeColor(LEFT if k % 2 else GOLD)
        c.setLineWidth(1.2)
        c.circle(PAGE_W - 150, PAGE_H - 175, 40 + k * 13, stroke=1, fill=0)
    c.setFillColor(INK)
    c.circle(PAGE_W - 150, PAGE_H - 175, 34, stroke=0, fill=1)
    text(c, PAGE_W - 150, PAGE_H - 179, info.version, MONO_B, 12, PAPER, 'center')
    spaced(c, M + 4, PAGE_H - 70, 'Eurorack · 10HP · ESP32-S3 · AMY', size=8, color=SOFT, tracking=2)
    text(c, M, PAGE_H - 140, 'AMYboard', SANS_B, 64)
    text(c, M + 2, PAGE_H - 190, 'Patch Book', SANS_I, 40, LEFT)
    text(c, M + 4, PAGE_H - 222, 'Stereo poly voices for melodic techno and deep house', SANS, 12, INK)
    ty = PAGE_H - 270
    spaced(c, M + 4, ty, 'Contents', size=7, color=SOFT, tracking=2)
    ty -= 16
    for page, label, note in toc:
        text(c, M + 4, ty, label, SANS_B, 10)
        text(c, M + 190, ty, note, SANS, 9, SOFT)
        text(c, M + 330, ty, str(page), MONO_B, 10, LEFT, 'right')
        ty -= 14
    status = 'working copy (uncommitted)' if info.dirty else 'commit %s' % info.sha
    text(c, M + 4, 52, 'Printed %s  ·  %s' % (info.date, status), MONO, 8, SOFT)
    text(c, M + 4, 40, 'Boots with: %s pad + %s lead' % (info.boot_pad.title(), info.boot_lead.title()),
         MONO, 8, SOFT)


def panel_grid(top=PAGE_H - 140, bottom=34, gap=12):
    """Boxes (x, y, w, h) for the 2 x 3 module grid of a patch page, row by row."""
    mw = (PAGE_W - 2 * M - 2 * gap) / 3
    mh = (top - bottom - gap) / 2
    return [[(M + col * (mw + gap), top - (row + 1) * mh - row * gap, mw, mh) for col in range(3)]
            for row in range(2)]


def patch_page(c, p, page, info, white):
    paper(c, white)
    tag = '%s  ·  ch %d  ·  pc %s' % (KIND_LABEL[p.kind], KIND_CH[p.kind], p.pc)
    spaced(c, M, PAGE_H - 44, tag, size=8, color=LEFT if p.kind == 'pad' else RIGHT, tracking=2)
    text(c, M - 2, PAGE_H - 92, p.name, SANS_B, 46)
    nx = M + stringWidth(clean(p.name), SANS_B, 46) + 14
    if p.refs:
        text(c, nx, PAGE_H - 74, 'after', SANS_I, 8, SOFT)
        text(c, nx, PAGE_H - 88, p.refs, SANS_B, 11, INK)
    by = PAGE_H - 108
    for line in wrap(p.blurb, MONO, 8, 380)[:3]:
        text(c, M, by, line, MONO, 8, SOFT)
        by -= 10
    if info.dirty:
        stamp(c, PAGE_W - 120, PAGE_H - 62, 'DRAFT', LEFT)
    if p.key in (info.boot_pad, info.boot_lead):
        stamp(c, PAGE_W - 250, PAGE_H - 70, 'BOOTS', RIGHT, angle=5, size=11)
    for drawers, boxes in zip(PANEL_LAYOUT, panel_grid()):
        for draw, (x, y, w, h) in zip(drawers, boxes):
            draw(c, x, y, w, h, p)
    footer(c, page, info)


CARD_COLS, CARD_GAP, CARD_H, CARD_LINE = 3, 14, 128, 12
MAX_CARDS = 9


def card_box(i, top=PAGE_H - 130):
    """(x, y, w, h) of index card `i` on the drawing board, filled row by row."""
    cw = (PAGE_W - 2 * M - (CARD_COLS - 1) * CARD_GAP) / CARD_COLS
    col, row = i % CARD_COLS, i // CARD_COLS
    return M + col * (cw + CARD_GAP), top - (row + 1) * CARD_H - row * CARD_GAP, cw, CARD_H


def drawing_board(c, ideas, page, info, white):
    paper(c, white)
    spaced(c, M, PAGE_H - 44, 'Proposed, not built', size=8, color=SOFT, tracking=2)
    text(c, M - 2, PAGE_H - 88, 'On the drawing board', SANS_B, 38)
    for i, idea in enumerate(ideas[:MAX_CARDS]):
        x, y, cw, ch = card_box(i)
        accent = KIND_ACCENT[idea['kind']]
        c.setFillColor(CARD)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.8)
        c.rect(x, y, cw, ch, stroke=1, fill=1)
        c.setStrokeColor(accent)
        c.setLineWidth(2)
        c.line(x, y + ch - 34, x + cw, y + ch - 34)
        c.setStrokeColor(CARD_RULE_STAB if idea['kind'] == 'stab' else CARD_RULE)
        c.setLineWidth(0.4)
        for k in range(1, 8):
            ly = y + ch - 34 - k * CARD_LINE
            if ly > y + 6:
                c.line(x + 6, ly, x + cw - 6, ly)
        spaced(c, x + 10, y + ch - 14, '%s · ch %d' % (KIND_LABEL[idea['kind']], KIND_CH[idea['kind']]),
               size=6, color=accent, tracking=1.2)
        text(c, x + 10, y + ch - 29, idea['name'], SANS_B, 14)
        text(c, x + cw - 10, y + ch - 29, idea['refs'], SANS_I, 7, SOFT, 'right')
        ly = y + ch - 45
        for line in wrap(idea['recipe'], MONO, 7, cw - 20)[:int((ch - 52) / CARD_LINE)]:
            text(c, x + 10, ly, line, MONO, 7, INK)
            ly -= CARD_LINE
    footer(c, page, info)


CONTROL_COLS, CONTROL_GAP = 2, 24
CONTROLS_BOTTOM = 72  # lowest baseline inside the controls panel, clear of its edge and the footer


def controls_page(c, controls, page, info, white):
    """The MIDI and CV table from docs/control-map.md, flowed down two columns on an ink panel."""
    paper(c, white)
    spaced(c, M, PAGE_H - 44, 'MIDI and CV, from the control map', size=8, color=SOFT, tracking=2)
    text(c, M - 2, PAGE_H - 88, 'Live controls', SANS_B, 38)
    top, bottom = PAGE_H - 112, 60
    c.setFillColor(INK)
    c.roundRect(M, bottom, PAGE_W - 2 * M, top - bottom, 8, stroke=0, fill=1)
    cw = (PAGE_W - 2 * M - 28 - (CONTROL_COLS - 1) * CONTROL_GAP) / CONTROL_COLS
    col, y = 0, top - 24
    for inp, target, rng in controls:
        lines = wrap(rng, SANS, 7, cw)[:6]
        need = 22 + 9 * len(lines)
        if y - need < CONTROLS_BOTTOM:
            col += 1
            y = top - 24
            if col == CONTROL_COLS:
                break   # more rows than fit: the rest stay in the doc
        x = M + 14 + col * (cw + CONTROL_GAP)
        text(c, x, y, inp, MONO_B, 8, PAPER)
        y -= 11
        text(c, x, y, target, SANS_B, 8.5, GOLD)
        y -= 11
        for line in lines:
            text(c, x, y, line, SANS, 7, ON_INK)
            y -= 9
        y -= 9
    footer(c, page, info)

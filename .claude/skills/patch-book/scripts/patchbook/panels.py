"""The six synth-panel modules on a patch page. Each draws one Patch into a box."""
import math

from . import model
from .draw import knob, module, polyline, spaced, text
from .textutil import fmt_hz, nums
from .theme import (CV_LABEL, GOLD, INK, LEFT, MONO, MONO_B, PAPER, PLUM, RIGHT, RULE,
                    SANS_B, SANS_I, SOFT)


def draw_oscillators(c, x, y, w, h, p):
    module(c, x, y, w, h, 'Oscillators')
    sides = [model.unison_copies(u) for u in p.unison]
    intervals = sorted({iv for side in sides for iv, _ in side}, reverse=True)
    maxc = max([abs(cents) for side in sides for _, cents in side] + [5]) * 1.25
    px, pw = x + 46, w - 62
    top, bottom = y + h - 26, y + 34
    lane_h = (top - bottom) / max(1, len(intervals))
    pair = p.voice == 'pair'   # a mono chain: saws A and B, not a left and a right
    colors = (INK, PLUM) if pair else (LEFT, RIGHT)
    for i, iv in enumerate(intervals):
        ly = top - lane_h * (i + 0.5)
        spaced(c, x + 10, ly - 2, model.lane_label(iv), size=5.5, color=SOFT, tracking=0.8)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
        c.line(px, ly, px + pw, ly)
        for side, color in zip(sides, colors):
            for civ, cents in side:
                if civ != iv:
                    continue
                cx = px + pw / 2 + cents / maxc * pw / 2
                c.setStrokeColor(color)
                c.setLineWidth(1.2)
                # a tiny saw tooth standing on the lane: one copy of the oscillator
                polyline(c, [(cx - 4, ly), (cx + 4, ly + 9), (cx + 4, ly)])
                c.setFillColor(color)
                c.circle(cx, ly, 1.8, stroke=0, fill=1)
    # cents axis
    c.setStrokeColor(SOFT)
    c.setLineWidth(0.5)
    c.line(px + pw / 2, bottom - 4, px + pw / 2, top + 4)
    for frac in (-1, 1):
        text(c, px + pw / 2 + frac * pw / 2 * 0.8, bottom - 12,
             '%+d c' % round(frac * maxc * 0.8), MONO, 6.5, SOFT, 'center')
    n = sum(len(s) for s in sides)
    text(c, x + 12, y + 10, '%d %ss per voice  ·  %s' % (
        n, model.wave_name(p.wave),
        'mono chain' if pair else '%d voice%s' % (p.voices, '' if p.voices == 1 else 's')), MONO_B, 7.5)
    for label, color, dx in zip(('A', 'B') if pair else ('L', 'R'), colors, (62, 40)):
        spaced(c, x + w - dx, y + 10, label, size=7, color=color)


def draw_stereo(c, x, y, w, h, p):
    module(c, x, y, w, h, 'Stereo field')
    cx, cy = x + w / 2, y + 30
    r = min(w / 2 - 22, h - 58)
    for k in range(4, 0, -1):  # concentric listening arcs
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
        rr = r * k / 4
        c.arc(cx - rr, cy - rr, cx + rr, cy + rr, 0, 180)
    c.setStrokeColor(SOFT)
    c.line(cx - r - 6, cy, cx + r + 6, cy)
    spaced(c, cx - r - 10, cy - 12, 'L', size=7, color=LEFT)
    spaced(c, cx + r + 5, cy - 12, 'R', size=7, color=RIGHT)
    c.setFillColor(INK)
    c.circle(cx, cy, 3, stroke=0, fill=1)
    for (pan, swing), color in zip(p.pans, (LEFT, RIGHT)):
        lo, hi = model.pan_range(pan, swing)
        if hi > lo:
            c.setStrokeColor(color)
            c.setStrokeAlpha(0.35)
            c.setLineWidth(9)
            c.arc(cx - r, cy - r, cx + r, cy + r, 180 * (1 - hi), 180 * (hi - lo))
            c.setStrokeAlpha(1)
        ang = math.pi * (1 - pan)
        mx, my = cx + r * math.cos(ang), cy + r * math.sin(ang)
        c.setStrokeColor(color)
        c.setLineWidth(1)
        c.setDash([2, 2])
        c.line(cx, cy, mx, my)
        c.setDash()
        c.setFillColor(color)
        c.circle(mx, my, 5, stroke=0, fill=1)
    width = abs(p.pans[1][0] - p.pans[0][0])
    swing = max(abs(s) for _, s in p.pans)
    lfo = p.lfos.get(3)
    note = 'width %.2f' % width + ('  ·  drift ±%.2f @ %s Hz' % (swing, lfo) if swing and lfo else '')
    text(c, cx, y + 10, note, MONO, 7, INK, 'center')


FILTER_PLOT_HZ = (30.0, 16000.0)
FILTER_PLOT_DB = (-42, 14)
FILTER_GRID_HZ = (50, 100, 200, 500, 1000, 2000, 5000, 10000)


def draw_filter(c, x, y, w, h, p):
    module(c, x, y, w, h, 'Filter · LPF 24')
    px, pw = x + 14, w - 28
    top, bottom = y + h - 30, y + 46
    fmin, fmax = FILTER_PLOT_HZ
    dbmin, dbmax = FILTER_PLOT_DB

    def fx(f):
        f = max(fmin, min(fmax, f))
        return px + pw * math.log(f / fmin) / math.log(fmax / fmin)

    def dby(db):
        db = max(dbmin, min(dbmax, db))
        return bottom + (db - dbmin) / (dbmax - dbmin) * (top - bottom)

    for f in FILTER_GRID_HZ:
        c.setStrokeColor(RULE)
        c.setLineWidth(0.5)
        c.line(fx(f), bottom, fx(f), top)
        text(c, fx(f), bottom - 9, ('%dk' % (f // 1000)) if f >= 1000 else str(f), MONO, 6, SOFT, 'center')
    if p.ext0:  # CV1 sweep band, 0-5 V
        lo, hi = model.cv_band(p.cutoff_0v, p.ext0)
        c.setFillColor(GOLD)
        c.setFillAlpha(0.28)
        c.rect(fx(lo), bottom, fx(hi) - fx(lo), top - bottom, stroke=0, fill=1)
        c.setFillAlpha(1)
        text(c, fx(lo) + 2, top - 8, 'CV1 0-5 V', SANS_B, 6, CV_LABEL)
    # a ghost where the envelope takes the cutoff, then the response at the nominal cutoff
    for fc, color, lw, dash in ((p.cutoff * 2 ** p.eg1, SOFT, 0.8, [3, 2]),
                                (p.cutoff, INK, 1.8, None)):
        pts = []
        for i in range(121):
            f = fmin * (fmax / fmin) ** (i / 120)
            pts.append((fx(f), dby(model.lowpass_db(f, fc, p.resonance))))
        c.setStrokeColor(color)
        c.setLineWidth(lw)
        c.setDash(dash) if dash else c.setDash()
        polyline(c, pts)
    c.setDash()
    if p.lfo_oct:  # LFO drift bracket around the cutoff
        lo, hi = p.cutoff / 2 ** p.lfo_oct, p.cutoff * 2 ** p.lfo_oct
        yy = dby(-36)
        c.setStrokeColor(PLUM)
        c.setLineWidth(1.2)
        c.line(fx(lo), yy, fx(hi), yy)
        c.line(fx(lo), yy - 3, fx(lo), yy + 3)
        c.line(fx(hi), yy - 3, fx(hi), yy + 3)
        text(c, fx(hi) + 3, yy - 2, 'drift', SANS_I, 6, PLUM)
    c.setFillColor(LEFT)
    c.circle(fx(p.cutoff), dby(0), 3, stroke=0, fill=1)
    text(c, x + 12, y + 24, 'cutoff %s  ·  res %.1f' % (fmt_hz(p.cutoff), p.resonance), MONO_B, 7.5)
    if p.lfo_oct:
        extra = 'drift ±%.2f oct' % p.lfo_oct
    elif p.ext0:
        extra = 'CV1 %.1f oct/V' % p.ext0
    else:
        extra = 'key track 0.5'
    text(c, x + 12, y + 12, 'env +%.1f oct  ·  %s' % (p.eg1, extra), MONO, 7, SOFT)


def draw_envelopes(c, x, y, w, h, p):
    module(c, x, y, w, h, 'Envelopes')
    px, pw = x + 14, w - 28
    top, bottom = y + h - 28, y + 34
    styles = [(e, color, label, fill) for e, color, label, fill in (
        (p.amp_env, LEFT, 'AMP', True), (p.filt_env, RIGHT, 'FILTER', False)) if e]
    if not styles:
        return
    note_off, total, curves = model.envelope_layout([e for e, *_ in styles])

    def tx(t):
        return px + pw * t / total

    def at(t, v):
        return tx(t), bottom + v * (top - bottom)

    c.setStrokeColor(RULE)
    c.setLineWidth(0.6)
    c.setDash([2, 3])
    c.line(tx(note_off), bottom, tx(note_off), top)
    c.setDash()
    text(c, tx(note_off) + 3, top - 6, 'note off', SANS_I, 6, SOFT)
    for pts, (_, color, _label, fill) in zip(curves, styles):
        outline = [(tx(0), bottom)] + [at(t, v) for t, v in pts]
        if fill:
            path = c.beginPath()
            path.moveTo(*outline[0])
            for xy in outline[1:]:
                path.lineTo(*xy)
            path.lineTo(tx(pts[-1][0]), bottom)
            path.close()
            c.setFillColor(color)
            c.setFillAlpha(0.18)
            c.drawPath(path, stroke=0, fill=1)
            c.setFillAlpha(1)
        c.setStrokeColor(color)
        c.setLineWidth(1.6)
        polyline(c, outline)
    c.setStrokeColor(SOFT)
    c.setLineWidth(0.5)
    c.line(px, bottom, px + pw, bottom)
    segments, release = model.parse_env(styles[0][0])
    text(c, x + 12, y + 20, 'attack %d ms  ·  release %d ms' % (
        segments[0][0] if segments else 0, release[0]), MONO_B, 7.5)
    lx = x + 12
    for _, color, label, _f in styles:
        c.setFillColor(color)
        c.rect(lx, y + 8, 8, 5, stroke=0, fill=1)
        lx = spaced(c, lx + 11, y + 8, label, size=5.5, color=SOFT, tracking=0.9) + 10


def _pad_movement(c, x, y, px, pw, mid, amp, p):
    window = 2 / min(r for r in p.lfos.values() if r)
    curves = []
    f2, f3 = p.lfos.get(2), p.lfos.get(3)
    if p.lfo_oct and f2:
        curves += [(f2, 1, LEFT, 1.6, None), (f2, -1, RIGHT, 1.6, None)]
    if f3:
        curves.append((f3, 0.55, PLUM, 1.0, [3, 2]))
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.line(px, mid, px + pw, mid)
    for f, a, color, lw, dash in curves:
        times = [window * i / 160 for i in range(161)]
        pts = [(px + pw * i / 160, mid + a * amp * math.sin(2 * math.pi * f * t))
               for i, t in enumerate(times)]
        c.setStrokeColor(color)
        c.setLineWidth(lw)
        c.setDash(dash) if dash else c.setDash()
        polyline(c, pts)
    c.setDash()
    text(c, px + pw, mid - amp - 12, '%d s' % round(window), MONO, 6, SOFT, 'right')
    text(c, px, mid - amp - 12, '0', MONO, 6, SOFT)
    if f2:
        text(c, x + 12, y + 20, 'filter drift %.2f Hz (%d s), L vs R opposed' % (f2, round(1 / f2)), MONO_B, 7)
    if f3:
        text(c, x + 12, y + 9, 'pan drift %.2f Hz (%d s)' % (f3, round(1 / f3)), MONO, 7, PLUM)


def _lead_movement(c, x, y, px, pw, mid, amp, p):
    """Vibrato wiggling into a glide: pitch over 600 ms."""
    f = p.lfos.get(2, 5)
    pts = []
    for i in range(241):
        t = 0.6 * i / 240
        pts.append((px + pw * i / 240, mid - amp * 0.7 + model.glide_pitch(t, p.glide) * amp * 1.4
                    + (amp * 0.12) * math.sin(2 * math.pi * f * t)))
    c.setStrokeColor(LEFT)
    c.setLineWidth(1.6)
    polyline(c, pts)
    text(c, px + pw * 0.2 + 8, mid - amp * 0.35, '<- glide %d ms' % p.glide, SANS_I, 6.5, SOFT)
    text(c, x + 12, y + 20, 'vibrato %.1f Hz  ·  ±%.1f cents' % (f, p.vibrato * 1200), MONO_B, 7)
    text(c, x + 12, y + 9, 'drive %s' % ('%.1f (soft clip)' % p.drive if p.drive else 'off'),
         MONO, 7, PLUM if p.drive else SOFT)


def _pair_movement(c, x, y, px, pw, mid, amp, p):
    """The LFO pushing saws A and B apart and back: pitch over two LFO cycles."""
    f = next(iter(p.lfos.values()))
    window = 2 / f
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.line(px, mid, px + pw, mid)
    for sign, color, dash in ((1, INK, None), (-1, PLUM, [3, 2])):
        pts = [(px + pw * i / 160, mid + sign * amp * 0.8 * math.sin(2 * math.pi * f * window * i / 160))
               for i in range(161)]
        c.setStrokeColor(color)
        c.setLineWidth(1.6)
        c.setDash(dash) if dash else c.setDash()
        polyline(c, pts)
    c.setDash()
    text(c, px + pw, mid - amp - 12, '%d ms' % round(window * 1000), MONO, 6, SOFT, 'right')
    text(c, px, mid - amp - 12, '0', MONO, 6, SOFT)
    text(c, x + 12, y + 20, 'detune LFO %.1f Hz  ·  A/B ±%d cents, opposed' % (f, round(p.detune_cents)), MONO_B, 7)
    top = p.drive * 2 ** p.drive_vel
    text(c, x + 12, y + 9, 'drive %.1f -> %.1f with velocity (soft clip)' % (p.drive, top) if p.drive else 'drive off',
         MONO, 7, PLUM if p.drive else SOFT)


def draw_movement(c, x, y, w, h, p):
    module(c, x, y, w, h, 'Movement')
    px, pw = x + 14, w - 28
    mid, amp = y + h / 2 + 8, (h - 70) / 2
    if not any(p.lfos.values()):
        text(c, x + w / 2, mid, 'static', SANS_I, 9, SOFT, 'center')
    elif p.kind == 'pad':
        _pad_movement(c, x, y, px, pw, mid, amp, p)
    elif p.voice == 'pair':
        _pair_movement(c, x, y, px, pw, mid, amp, p)
    else:
        _lead_movement(c, x, y, px, pw, mid, amp, p)


def _wire(fx, name, default='0'):
    return nums(fx.get(name, default)) + [None] * 5


def draw_effects(c, x, y, w, h, p):
    module(c, x, y, w, h, 'The space · shared by both parts')
    ch, rv, ec = _wire(p.fx, 'chorus'), _wire(p.fx, 'reverb'), _wire(p.fx, 'echo')
    eq = nums(p.fx.get('eq', '0,0,0'))
    row1, row2 = y + h - 48, y + h - 104
    cols = [x + 26 + i * (w - 40) / 4 for i in range(5)]
    ch_on, rv_on, ec_on = (ch[0] or 0) > 0, (rv[0] or 0) > 0, (ec[0] or 0) > 0
    knob(c, cols[0], row1, ch[0], 'chorus', 'rate %s' % (ch[2] if ch[2] else '-'),
         color=GOLD, off=not ch_on)
    knob(c, cols[1], row1, rv[0], 'reverb', 'level', color=RIGHT, off=not rv_on)
    knob(c, cols[2], row1, rv[1] or 0, 'size', 'liveness', color=RIGHT, off=not rv_on)
    knob(c, cols[3], row1, 1 - rv[2] if rv[2] is not None else 0, 'air',
         '1 - damping', color=RIGHT, off=not rv_on)
    knob(c, cols[0], row2, ec[0], 'echo', '%s ms' % (int(ec[1]) if ec[1] else '-'),
         color=LEFT, off=not ec_on)
    knob(c, cols[1], row2, ec[3] or 0, 'repeats', 'feedback', color=LEFT, off=not ec_on)
    # EQ as three little faders, +/-15 dB
    bx = cols[2] - 10
    for i, (band, val) in enumerate(zip(('LO', 'MID', 'HI'), (eq + [0, 0, 0])[:3])):
        fxp = bx + i * 22
        c.setStrokeColor(RULE)
        c.setLineWidth(3)
        c.line(fxp, row2 - 14, fxp, row2 + 14)
        v = (val or 0) / 15
        c.setFillColor(INK)
        c.roundRect(fxp - 6, row2 + v * 14 - 2.5, 12, 5, 1.5, stroke=0, fill=1)
        text(c, fxp, row2 - 24, band, SANS_B, 5.5, SOFT, 'center')
        if val:
            text(c, fxp, row2 + 17, '%+g' % val, MONO, 6, INK, 'center')
    text(c, x + 12, y + 9, 'synth level %.2f  ·  vel sens %.2f' % (p.level, p.vel_sens), MONO, 7, SOFT)


PANEL_LAYOUT = (
    (draw_oscillators, draw_stereo, draw_filter),
    (draw_envelopes, draw_movement, draw_effects),
)

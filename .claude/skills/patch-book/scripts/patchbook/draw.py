"""Drawing primitives shared by every page."""
import math

from reportlab.pdfbase.pdfmetrics import stringWidth

from .textutil import clean
from .theme import INK, PAGE_H, PAGE_W, PAPER, RULE, SANS, SANS_B, SOFT, MONO, LEFT


def paper(c, white):
    if not white:
        c.setFillColor(PAPER)
        c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)


def text(c, x, y, s, font=SANS, size=9, color=INK, align='left'):
    c.setFont(font, size)
    c.setFillColor(color)
    s = clean(s)
    {'left': c.drawString, 'center': c.drawCentredString, 'right': c.drawRightString}[align](x, y, s)


def spaced(c, x, y, s, font=SANS_B, size=7, color=INK, tracking=1.6):
    """Letter-spaced small caps, like screen-printed panel legends. Returns the end x."""
    c.setFont(font, size)
    c.setFillColor(color)
    for ch in clean(s).upper():
        c.drawString(x, y, ch)
        x += stringWidth(ch, font, size) + tracking
    return x


def module(c, x, y, w, h, title):
    """A panel section: rounded outline with a navy title tab."""
    c.setStrokeColor(INK)
    c.setLineWidth(1.1)
    c.roundRect(x, y, w, h, 6, stroke=1, fill=0)
    tw = stringWidth(title.upper(), SANS_B, 7) + len(title) * 1.6 + 14
    c.setFillColor(INK)
    c.roundRect(x + 10, y + h - 7, tw, 14, 3, stroke=0, fill=1)
    spaced(c, x + 17, y + h - 2.5, title, size=7, color=PAPER)


def stamp(c, x, y, label, color, angle=-8, size=13):
    """A rubber stamp, slightly rotated, centered on (x, y)."""
    c.saveState()
    c.translate(x, y)
    c.rotate(angle)
    w = stringWidth(label, SANS_B, size) + len(label) * 1.2 + 18
    c.setStrokeColor(color)
    c.setStrokeAlpha(0.85)
    c.setLineWidth(2)
    c.roundRect(-w / 2, -size * 0.65, w, size * 1.7, 4, stroke=1, fill=0)
    c.setLineWidth(0.6)
    c.roundRect(-w / 2 + 3, -size * 0.65 + 3, w - 6, size * 1.7 - 6, 2, stroke=1, fill=0)
    spaced(c, -w / 2 + 9, 0, label, font=SANS_B, size=size, color=color, tracking=1.2)
    c.restoreState()


def knob(c, cx, cy, value, label, sub='', r=13, color=LEFT, off=False):
    """A panel dial: 270 degree track, filled arc to `value` (0-1), pointer."""
    c.setLineWidth(2.2)
    c.setStrokeColor(RULE)
    c.arc(cx - r, cy - r, cx + r, cy + r, -45, 270)
    v = max(0.0, min(1.0, value or 0))
    if not off and v > 0:
        c.setStrokeColor(color)
        c.arc(cx - r, cy - r, cx + r, cy + r, 225 - 270 * v, 270 * v)
    c.setFillColor(INK if not off else RULE)
    c.circle(cx, cy, r - 5, stroke=0, fill=1)
    ang = math.radians(225 - 270 * v)
    c.setStrokeColor(PAPER)
    c.setLineWidth(1.5)
    c.line(cx, cy, cx + (r - 6) * math.cos(ang), cy + (r - 6) * math.sin(ang))
    spaced(c, cx - (stringWidth(label.upper(), SANS_B, 5.5) + len(label) * 1.0) / 2,
           cy - r - 9, label, size=5.5, color=SOFT if off else INK, tracking=1.0)
    if sub:
        text(c, cx, cy - r - 17, sub, MONO, 6.5, SOFT, 'center')


def polyline(c, points, stroke=1, fill=0):
    path = c.beginPath()
    for i, (x, y) in enumerate(points):
        (path.moveTo if i == 0 else path.lineTo)(x, y)
    c.drawPath(path, stroke=stroke, fill=fill)

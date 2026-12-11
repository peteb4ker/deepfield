"""Desktop stand-ins for the front panel's hardware, for tests, mockups and benchmarks.

FakeFrameBuffer is the board's 128x128 GS4 framebuf: it implements the drawing calls
ui.py uses (fill, fill_rect, pixel, hline, vline, line, rect, blit) with the same
clipping as MicroPython's framebuf, and saves PNGs that look like the OLED: lit pixels
glow on a black glass. FakeDisplay adds show(); FakeEncoder is the push encoder.
NullFrameBuffer draws nothing and counts the calls (bench/panel_perf.py).
"""
import numpy as np


class FakeFrameBuffer:
    def __init__(self, w=128, h=128):
        self.w, self.h = w, h
        self.px = np.zeros((h, w), dtype=np.uint8)
        self.calls = 0

    def _col(self, c):
        return max(0, min(15, int(c)))

    def fill(self, c):
        self.px[:] = self._col(c)

    def fill_rect(self, x, y, w, h, c):
        self.calls += 1
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.w, x + w), min(self.h, y + h)
        if x1 > x0 and y1 > y0:
            self.px[y0:y1, x0:x1] = self._col(c)

    def pixel(self, x, y, c=None):
        if not (0 <= x < self.w and 0 <= y < self.h):
            return None
        if c is None:
            return int(self.px[y, x])
        self.px[y, x] = self._col(c)

    def hline(self, x, y, w, c):
        self.fill_rect(x, y, w, 1, c)

    def vline(self, x, y, h, c):
        self.fill_rect(x, y, 1, h, c)

    def rect(self, x, y, w, h, c):
        self.hline(x, y, w, c)
        self.hline(x, y + h - 1, w, c)
        self.vline(x, y, h, c)
        self.vline(x + w - 1, y, h, c)

    def blit(self, src, x, y, key=-1, palette=None):
        """Copy `src` onto this buffer at (x, y), like MicroPython's framebuf: with `palette`
        (a 1-row buffer) each source gray is looked up in it first; pixels equal to `key`
        (after the lookup) are transparent."""
        h, w = src.px.shape
        sx0, sy0 = max(0, -x), max(0, -y)
        sx1, sy1 = min(w, self.w - x), min(h, self.h - y)
        if sx1 <= sx0 or sy1 <= sy0:
            return
        v = src.px[sy0:sy1, sx0:sx1]
        if palette is not None:
            v = palette.px[0, v]
        dst = self.px[y + sy0:y + sy1, x + sx0:x + sx1]
        keep = v != key
        dst[keep] = v[keep]

    def line(self, x1, y1, x2, y2, c):
        n = max(abs(x2 - x1), abs(y2 - y1), 1)
        for i in range(n + 1):
            self.pixel(round(x1 + (x2 - x1) * i / n), round(y1 + (y2 - y1) * i / n), c)

    def save_png(self, path, scale=4, tint=(235, 245, 255)):
        """The screen as an OLED photo: each pixel a lit square with a hairline gap and a soft glow."""
        oled_image(self.px, scale, tint).save(path)


def oled_image(px, scale=4, tint=(235, 245, 255)):
    """A PIL image of 4-bit gray pixels `px` (0-15) as the OLED looks: lit squares with a
    hairline gap and a soft glow, on black glass."""
    from PIL import Image, ImageFilter
    lum = (px.astype(np.float32) / 15.0) ** 1.4
    big = np.kron(lum, np.ones((scale, scale), dtype=np.float32))
    if scale >= 3:
        big[scale - 1::scale, :] *= 0.55
        big[:, scale - 1::scale] *= 0.55
    rgb = np.stack([big * t for t in tint], axis=-1)
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    glow = img.filter(ImageFilter.GaussianBlur(scale * 0.9))
    out = Image.fromarray(np.clip(np.asarray(img, dtype=np.float32) + 0.45 * np.asarray(glow, dtype=np.float32), 0, 255).astype(np.uint8))
    pad = scale * 4
    canvas = Image.new('RGB', (out.width + 2 * pad, out.height + 2 * pad), (10, 11, 13))
    canvas.paste(out, (pad, pad))
    return canvas


class FakeDisplay(FakeFrameBuffer):
    """amyboard.display: a framebuf with show()."""
    available = True

    def __init__(self):
        super().__init__()
        self.shows = 0

    def show(self, full=False):
        self.shows += 1


class FakeEncoder:
    """amyboard.encoder(): one knob with a push button and an LED. Set `pos` to turn it and
    append (0, amyboard.PRESS or HELD) to `events` to press it."""

    def __init__(self):
        self.encoders, self.leds = 1, 1
        self.pos, self.events, self.lit = 0, [], []
        self.polls = 0

    def read(self, i=0):
        return self.pos

    def poll_button_events(self):
        self.polls += 1

    def button_event(self, encoder=None):
        return self.events.pop(0) if self.events else None

    def led(self, i, r, g, b):
        self.lit.append((r, g, b))


class NullFrameBuffer:
    """A framebuf that draws nothing and counts its calls by name in `calls` (shared by
    every instance, so sprites count too). On the board these calls run in C; what the
    benchmark times around them is the panel's own Python."""
    calls = {}

    def __init__(self, w=128, h=128):
        self.w, self.h = w, h

    def _count(self, name):
        self.calls[name] = self.calls.get(name, 0) + 1

    def fill(self, c):
        self._count('fill')

    def fill_rect(self, x, y, w, h, c):
        self._count('fill_rect')

    def pixel(self, x, y, c=None):
        self._count('pixel')
        return 0 if c is None else None

    def hline(self, x, y, w, c):
        self._count('hline')

    def vline(self, x, y, h, c):
        self._count('vline')

    def rect(self, x, y, w, h, c):
        self._count('rect')

    def line(self, x1, y1, x2, y2, c):
        self._count('line')

    def blit(self, src, x, y, key=-1, palette=None):
        self._count('blit')


class NullDisplay(NullFrameBuffer):
    available = True

    def __init__(self):
        super().__init__()
        self.shows = 0

    def show(self, full=False):
        self.shows += 1

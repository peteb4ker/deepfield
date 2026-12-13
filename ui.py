# ui.py: the AMYboard front panel. A 128x128 SSD1327 OLED (16 grays) and one push
# encoder (Adafruit 5880, with one RGB LED). Runs on the board's MicroPython and on
# the desktop (tests, mockups), so it touches no hardware: the sketch feeds it a state
# dict and input events, draws it onto any framebuf-like object, and carries out the
# actions it returns.
#
# Controls (one knob):
#   turn            move the focus along the rail, row by row: pad, cutoff, drift (length on
#                   a chord stab), lead, cutoff, grit, then the space's chorus, echo, reverb
#                   (the order of the effects chain).
#   press           edit the focused item. A patch: turn to browse, press to load (pressing
#                   on the patch that's already playing just closes). A macro: a modal box
#                   opens over the dimmed screen; turn to set it live (faster turns take
#                   bigger steps), press when done.
#   hold            back or undo: cancels a browse, puts a macro back where the edit began,
#                   or opens the menu.
# The menu (2026-12-12, #39): two pages under a SYS | CV tab strip, the System page (CPU, CV
# in, notes, tempo) and the CV page. Press goes in a level; hold goes home (2026-12-11, #41):
#   tabs   turn picks the page, shown whole; press on CV goes into its cells, on SYS goes
#          home; hold goes home.
#   cells  the CV targets as a tree by part, by CV1 and CV2, each cell an attenuverter's
#          amount and offset drawn as where it puts the target. Turn moves the cursor, press
#          opens a cell (turn sets amount, press, turn sets offset, press closes), hold goes
#          home; in an open cell hold puts it back and closes it, and the next hold goes home.
# The home screen (2026-12-11, #43) is one scene over a rail of three zones, in the spirit of
# the Pocket Operators. The scene:
#   pad    dunes that scroll with the tempo and rise and fall with the drift (CC 76 sets
#          how far), a moon per held note, stars that thin as the filter closes.
#   lead   a creature on the front dune that hops on each note, with echo ghosts hopping
#          after it (echo, CC 75); it glows with its cutoff (CC 74), grows spikes with grit
#          (CC 77) and closes its eyes when no note is held.
#   space  a dithered haze over the sky (reverb, CC 91), and each moon doubled (chorus, CC 93).
# The rail: a row per zone, its name (a part's patch, its focus target; SPACE) and its macro
# tags. A tag is a pictogram; with focus it opens to pictogram and word. Its value is a thin
# line under the tag; editing it opens a modal box (a drop shadow over the dimmed, still
# screen) with pictogram, word and value, big, and a meter.
# Focus is an inverse plate, the same on every item.
# After SAVER_MS untouched the screen goes dark but for a thin band of drifting stars (OLED
# burn-in: nothing lit stays put); the first touch only wakes it. The encoder's LED
# shows the focused zone's color while the knob is in use, flashes purple on a load and blinks red
# near CPU overload; otherwise it's dark.
# Nothing here is needed to play: MIDI and CV work the same with no panel fitted.
import math

W = H = 128
# Gray levels (0-15)
BLACK, RULE, DIM, MID, SOFT, HI = 0, 2, 4, 8, 11, 15

EDIT_TIMEOUT_MS = 8000     # an unconfirmed browse or edit closes after this long untouched
# The screensaver (2026-12-10): after a minute untouched the screen goes dark but for stars
# that keep moving (OLED burn-in), at the least update cost. A few stars drifting left, all inside one 8-row band, the strip the sketch sends whole
# when anything in it changes. So a frame sends one strip (512 B), not the whole screen
# (8 KB, which a field of stars spread over every strip cost). Each minute the band moves to
# another strip, visiting all 16 in turn. Two bands, half a screen apart so they never share
# a strip: two strips (1 KB) a frame.
SAVER_MS = 60 * 1000       # the screensaver starts after this long without input (OLED burn-in)
SAVER_FRAME_MS = 250       # it moves the stars at most this often (~4 frames a second)
SAVER_BAND_MS = 60 * 1000  # the band of stars moves to another strip this often
SAVER_BAND_ROWS = 8        # px: the band's height, the sketch's SHOW_STRIP_ROWS
SAVER_BAND_STEP = 7        # strips the bands jump each move (coprime with 16: each visits every strip)
SAVER_BAND_GAP = 8         # strips between the two bands: half the screen
# Each band's stars: (x, row in the band, gray, px per second leftward, a cross or a dot); near
# stars bright and fast
SAVER_BANDS = (((10, 3, HI, 4, True), (52, 1, DIM, 1, False), (77, 5, MID, 2, False),
                (101, 2, DIM, 1, False), (118, 6, MID, 2, False)),
               ((30, 2, DIM, 1, False), (66, 4, HI, 3, True), (89, 6, DIM, 1, False),
                (124, 1, MID, 2, False)))
SPLASH_MS = 1200           # the boot screen stays up this long
LED_PART_MS = EDIT_TIMEOUT_MS  # after a knob touch the LED shows the focused part this long
CPU_WARN = 0.85            # from here the LED blinks red and the System page's CPU turns bright (home shows no CPU, 2026-12-10)
BLINK_MS = 300             # warning blink half-period
ANIM_MS = 66               # mid-hop, the creature redraws this often (at most once a panel call)
# While an edit is open (a macro's value, a patch browse) the picture holds still: the screen
# redraws only for the knob, so dialling in a value is snappy (2026-12-10). What holds:
# the dunes' phase, the moons (held pad notes), the creature's eyes (held lead notes) and its hop.
STILL_KEYS = ('drift_phase', 'pad_notes', 'lead_notes')
LED_LOAD = (90, 0, 120)    # purple: a patch just loaded
LED_WARN = (120, 0, 0)     # red: CPU near overload
ACCEL_WINDOW_MS = 200      # macro acceleration counts the detents turned in this window
ACCEL_STEPS = ((2, 1), (4, 2), (7, 4))  # (up to this many detents in the window, CC step)
ACCEL_MAX_STEP = 8         # CC step for a hard spin: a full 0-127 sweep in about 16 detents

# Classic 5x7 glyphs, one byte per column, LSB at the top.
FONT = {
    ' ': b'\x00\x00\x00\x00\x00', '%': b'\x23\x13\x08\x64\x62', '(': b'\x00\x1c\x22\x41\x00',
    ')': b'\x00\x41\x22\x1c\x00', '+': b'\x08\x08\x3e\x08\x08', '-': b'\x08\x08\x08\x08\x08',
    '.': b'\x00\x60\x60\x00\x00', '/': b'\x20\x10\x08\x04\x02', ':': b'\x00\x36\x36\x00\x00',
    '<': b'\x08\x14\x22\x41\x00', '>': b'\x00\x41\x22\x14\x08', '=': b'\x14\x14\x14\x14\x14',
    '#': b'\x14\x7f\x14\x7f\x14',
    '0': b'\x3e\x51\x49\x45\x3e', '1': b'\x00\x42\x7f\x40\x00', '2': b'\x42\x61\x51\x49\x46',
    '3': b'\x21\x41\x45\x4b\x31', '4': b'\x18\x14\x12\x7f\x10', '5': b'\x27\x45\x45\x45\x39',
    '6': b'\x3c\x4a\x49\x49\x30', '7': b'\x01\x71\x09\x05\x03', '8': b'\x36\x49\x49\x49\x36',
    '9': b'\x06\x49\x49\x29\x1e',
    'A': b'\x7e\x11\x11\x11\x7e', 'B': b'\x7f\x49\x49\x49\x36', 'C': b'\x3e\x41\x41\x41\x22',
    'D': b'\x7f\x41\x41\x22\x1c', 'E': b'\x7f\x49\x49\x49\x41', 'F': b'\x7f\x09\x09\x09\x01',
    'G': b'\x3e\x41\x49\x49\x7a', 'H': b'\x7f\x08\x08\x08\x7f', 'I': b'\x00\x41\x7f\x41\x00',
    'J': b'\x20\x40\x41\x3f\x01', 'K': b'\x7f\x08\x14\x22\x41', 'L': b'\x7f\x40\x40\x40\x40',
    'M': b'\x7f\x02\x0c\x02\x7f', 'N': b'\x7f\x04\x08\x10\x7f', 'O': b'\x3e\x41\x41\x41\x3e',
    'P': b'\x7f\x09\x09\x09\x06', 'Q': b'\x3e\x41\x51\x21\x5e', 'R': b'\x7f\x09\x19\x29\x46',
    'S': b'\x46\x49\x49\x49\x31', 'T': b'\x01\x01\x7f\x01\x01', 'U': b'\x3f\x40\x40\x40\x3f',
    'V': b'\x1f\x20\x40\x20\x1f', 'W': b'\x3f\x40\x38\x40\x3f', 'X': b'\x63\x14\x08\x14\x63',
    'Y': b'\x07\x08\x70\x08\x07', 'Z': b'\x61\x51\x49\x45\x43',
}


# ---- Drawing primitives ----

# Two fonts share one baseline (2026-12-11, #43): FONT, 5x7 capitals, digits and signs, and
# LOWER (below), a proportional lowercase with ascenders and descenders, for names and labels.
# A string may mix them ('cc71', '2.50v'). A space is SPACE_W columns.
SPACE_W = 3


def char_w(ch):
    """A character's width in columns at 1x (its gap after it not counted)."""
    rows = LOWER.get(ch)
    if rows is not None:
        return len(rows[0])
    return SPACE_W if ch == ' ' else 5


def text_width(s, scale=1):
    w = 0
    for ch in s:
        w += char_w(ch) + 1
    return (w - 1) * scale if s else 0


def _glyph_bits(ch):
    """A glyph as a grid of 0/1: 7 rows x 5 columns from FONT, 9 rows from LOWER."""
    rows = LOWER.get(ch)
    if rows is not None:
        return [[1 if c == '#' else 0 for c in row] for row in rows]
    cols = FONT.get(ch, FONT[' '])
    return [[(cols[c] >> r) & 1 for c in range(5)] for r in range(7)]


_SMOOTH = {}


def _smooth_glyph(ch):
    """The glyph at 2x, smoothed with EPX: [(x, y, full)] where full=False marks a soft edge.

    EPX fills the inner corners of diagonals and trims the outer ones; those pixels
    are drawn half-bright, so diagonals and curves read as anti-aliased."""
    g = _SMOOTH.get(ch)
    if g is not None:
        return g
    out = _SMOOTH[ch] = _epx(_glyph_bits(ch))
    return out


def _epx(b):
    """A grid of 0/1 (a glyph or a label bitmap) at 2x, smoothed: [(x, y, full)]."""
    h, w = len(b), len(b[0])

    def at(r, c):
        return b[r][c] if 0 <= r < h and 0 <= c < w else 0
    out = []
    for r in range(h):
        for c in range(w):
            p, a, rt, lf, dn = b[r][c], at(r - 1, c), at(r, c + 1), at(r, c - 1), at(r + 1, c)
            quads = [p, p, p, p]   # top-left, top-right, bottom-left, bottom-right
            if lf == a and lf != dn and a != rt:
                quads[0] = a
            if a == rt and a != lf and rt != dn:
                quads[1] = rt
            if dn == lf and dn != rt and lf != a:
                quads[2] = lf
            if rt == dn and rt != a and dn != lf:
                quads[3] = dn
            for q in range(4):
                if quads[q] or p:
                    out.append((c * 2 + (q & 1), r * 2 + (q >> 1), bool(quads[q] and p)))
    return out


# Text is slow to draw pixel by pixel in MicroPython, so it's drawn once into small sprites
# and then blitted (framebuf.blit runs in C). The sketch sets MAKE_SPRITE to a function
# (w, h) -> blank GS4 framebuf; without it, text is drawn directly.
# Two kinds of sprite, both kept in _sprites[style][string]:
#   whole strings  every fixed string the panel draws (names, tags, labels), made ahead
#                  of time by warm(); one blit each.
#   glyphs         one character; any other string (a value that changes, like the CPU
#                  or a macro's readout) is drawn from these, a blit a character, so a new
#                  value makes no new string or sprite. Made the first time they're needed.
# A style is a gray, scale and shadow packed into one int (no tuple to build per call).
# Characters never overlap their neighbors (the 1 px gap covers the shadow), so a string
# drawn a glyph at a time is the same picture as drawn whole.
MAKE_SPRITE = None
GLYPH_CACHE_SIZE = 400     # glyph sprites made on the fly at most; past this, text is drawn directly
INK_KEY = 1                # black text sits on this gray in its sprite, which blit leaves out
_sprites = {}              # style -> {string: sprite}
_made = [0]                # glyph sprites made on the fly, against GLYPH_CACHE_SIZE
_DIGITS = ('0', '1', '2', '3', '4', '5', '6', '7', '8', '9')


def _style(col, scale, shadow):
    return col | scale << 4 | (shadow + 1) << 8


def _new_sprite(s, col, scale, shadow):
    """A sprite with `s` drawn in its top-left corner, blitted with key `0 if col else INK_KEY`."""
    spr = MAKE_SPRITE(text_width(s, scale) + 2, 9 * scale + 2)
    spr.fill(0 if col else INK_KEY)
    _draw_text(spr, s, 0, 0, col, scale, shadow)
    return spr


def text(fb, s, x, y, col, scale=1, shadow=-1):
    """Draw `s` (capitals and digits from FONT, lowercase from LOWER): 1x, smoothed at 2x,
    blocky above that.

    `shadow` >= 0 adds a drop shadow in that gray."""
    if MAKE_SPRITE is not None and (col or shadow < 0) and hasattr(fb, 'blit'):
        style = col | scale << 4 | (shadow + 1) << 8
        cache = _sprites.get(style)
        if cache is None:
            cache = _sprites[style] = {}
        spr = cache.get(s)
        if spr is not None:
            fb.blit(spr, x, y, 0 if col else INK_KEY)
            return
        _glyph_text(fb, s, x, y, col, scale, shadow, cache)
        return
    _draw_text(fb, s, x, y, col, scale, shadow)


def _glyph_text(fb, s, x, y, col, scale, shadow, cache):
    """`s` a character at a time from glyph sprites (made here the first time)."""
    key = 0 if col else INK_KEY
    for ch in s:
        if ch != ' ':
            spr = cache.get(ch)
            if spr is None:
                if _made[0] >= GLYPH_CACHE_SIZE:
                    _draw_text(fb, ch, x, y, col, scale, shadow)
                    x += (char_w(ch) + 1) * scale
                    continue
                spr = cache[ch] = _new_sprite(ch, col, scale, shadow)
                _made[0] += 1
            fb.blit(spr, x, y, key)
        x += (char_w(ch) + 1) * scale


def digit_count(v):
    """How many characters '%d' % v has, for an int v >= 0."""
    n = 1
    while v >= 10:
        v //= 10
        n += 1
    return n


def number(fb, v, x, y, col, scale=1):
    """'%d' % v for an int v >= 0 at (x, y): a digit at a time from glyph sprites, so a changing value makes
    no new string. Returns the width drawn."""
    n = digit_count(v)
    step = 6 * scale
    x += (n - 1) * step
    while True:
        text(fb, _DIGITS[v % 10], x, y, col, scale)
        v //= 10
        if not v:
            break
        x -= step
    return n * step - scale


def _draw_text(fb, s, x, y, col, scale, shadow):
    if shadow >= 0:
        _draw_text(fb, s, x + 1, y + 1, shadow, scale, -1)
    soft = col // 2
    for ch in s:
        if scale == 2:
            for gx, gy, full in _smooth_glyph(ch):
                fb.pixel(x + gx, y + gy, col if full else soft)
        elif ch in LOWER:
            rows = LOWER[ch]
            for r in range(9):
                row = rows[r]
                for c in range(len(row)):
                    if row[c] == '#':
                        fb.fill_rect(x + c * scale, y + r * scale, scale, scale, col)
        else:
            cols = FONT.get(ch, FONT[' '])
            for cx in range(5):
                bits = cols[cx]
                row = 0
                while bits:
                    if bits & 1:
                        if scale == 1:
                            fb.pixel(x + cx, y + row, col)
                        else:
                            fb.fill_rect(x + cx * scale, y + row * scale, scale, scale, col)
                    bits >>= 1
                    row += 1
        x += (char_w(ch) + 1) * scale


def text_right(fb, s, right, y, col, scale=1):
    text(fb, s, right - text_width(s, scale), y, col, scale)


def text_center(fb, s, cx, y, col, scale=1, shadow=-1):
    text(fb, s, cx - text_width(s, scale) // 2, y, col, scale, shadow)


def frame(fb, x, y, w, h, col):
    """A rectangle with clipped corners."""
    fb.hline(x + 1, y, w - 2, col)
    fb.hline(x + 1, y + h - 1, w - 2, col)
    fb.vline(x, y + 1, h - 2, col)
    fb.vline(x + w - 1, y + 1, h - 2, col)


def dotted_vline(fb, x, y, h, col):
    for yy in range(y, y + h, 2):
        fb.pixel(x, yy, col)


# ---- The panel ----

BIPOLAR = (71, 74)         # macros whose 0 is in the middle (64 = as designed), shown -64..+63: the pad's and lead's cutoff
DESIGNED = {71: 64, 74: 64, 76: 64}   # where a macro sits as designed, before any CC: the cutoffs, drift (0 = still)
LENGTH = 176               # CC 76's label on a chord stab, where it sets length and sweep (#43)
PART_OF = {'pad': 'pad', 71: 'pad', 76: 'pad', 'lead': 'lead', 74: 'lead', 77: 'lead',
           75: 'space', 91: 'space', 93: 'space'}
# The rail (#43): each zone's macros, left to right. The knob walks it top to bottom: each
# part's patch, then its macros; then the space's.
PAD_MACROS = (71, 76)
LEAD_MACROS = (74, 77)
SPACE_MACROS = (93, 75, 91)   # chorus, echo, reverb: the order of AMY's effects chain (2026-12-11)
FOCUS = ('pad',) + PAD_MACROS + ('lead',) + LEAD_MACROS + SPACE_MACROS
SIGNATURE_SIZE = 3             # values in Panel.signature()
# The encoder LED's colors (r, g, b 0-255), made once so a call builds no tuple
LED_OFF = (0, 0, 0)
LED_PAD = (0, 40, 50)          # teal: the pad's, while the knob is in use
LED_LEAD = (60, 30, 0)         # amber: the lead's
LED_SPACE = (0, 10, 60)        # cold blue: the space's (#43)
LED_EDIT = 3                   # editing: the part's color this many times brighter
LED_PAD_EDIT = (LED_PAD[0] * LED_EDIT, LED_PAD[1] * LED_EDIT, LED_PAD[2] * LED_EDIT)
LED_LEAD_EDIT = (LED_LEAD[0] * LED_EDIT, LED_LEAD[1] * LED_EDIT, LED_LEAD[2] * LED_EDIT)
LED_SPACE_EDIT = (LED_SPACE[0] * LED_EDIT, LED_SPACE[1] * LED_EDIT, LED_SPACE[2] * LED_EDIT)


# The CV page: the sketch's CV_TARGETS, each a row, by CV1 and CV2; a cell holds an amount and
# an offset, -CV_MAX_UI..+CV_MAX_UI % in steps of CV_STEP_UI (the sketch's CV_PCT_MAX, CV_PCT_STEP).
# The rows are grouped by part; CV_VISIBLE of them fit, and the page scrolls with the cursor.
CV_ROWS = (('cutoff', 'pad', 'cutoff'), ('drift', 'pad', 'drift'), ('bright', 'lead', 'cutoff'),
           ('grit', 'lead', 'grit'), ('chorus', 'space', 'chorus'), ('echo', 'space', 'echo'),
           ('reverb', 'space', 'reverb'))
CV_VISIBLE = 4                 # rows on screen at once: they fit under three part headers
CV_CELLS = 2 * len(CV_ROWS)    # row-major: a row's CV1 cell, then its CV2 cell
CV_JACK_CELLS = 2              # before the cells, the cursor's stops on the CV1 and CV2 jacks (cells -2, -1)
CV_MAX_UI = 100
CV_STEP_UI = 5
CV_FIELDS = ('amount', 'offset')
_NO_ROUTE = (0, 0, 0, 0)
_NO_INPUTS = (False, False)


def cv_route(state, target):
    """The target's [CV1 amount, CV1 offset, CV2 amount, CV2 offset] in %."""
    return state.get('cv_routing', {}).get(target) or _NO_ROUTE


def cv_inputs(state):
    """CV1 and CV2 on (patched in) or off."""
    return state.get('cv_inputs', _NO_INPUTS)


def focus_ring(state):
    """The knob's loop: every macro, always (#43; on a chord stab 76 is its length)."""
    return FOCUS


def macro_key(cc, state):
    """The label a macro shows: CC 76 is drift, or length on a chord stab."""
    if cc == 76 and state.get('pad_voice') == 'chord':
        return LENGTH
    return cc


class Panel:
    """What the knob has done: the page, focus and any edit in progress. Draws the state."""

    def __init__(self, pad_bank, lead_bank, now=0):
        self.banks = {'pad': tuple(pad_bank), 'lead': tuple(lead_bank)}
        self.page = 'home'
        self.focus = 'pad'        # an item of FOCUS
        self.editing = False
        self.browse = 0           # bank index while browsing a patch
        self.undo = None          # a macro's value when its edit began: hold puts it back
        self.turns = []           # time, detents, time, ... of recent macro turns, for acceleration
        self.last_input = now
        self.still_now = 0        # while an edit holds the picture: the time the creature is drawn at...
        self.still = None         # ...and STILL_KEYS' values (taken at the edit's first redraw)
        self.backdrop = False     # a macro edit's dimmed picture is in _dim[2] (made at its first redraw)
        self.live = [None] * len(STILL_KEYS)   # the state's own values, put back after a still redraw
        self.flash_until = 0      # the "loaded" flash after a patch change
        self.cv_in = False        # the menu's focus is in the CV page's cells (else on the tabs)
        self.cv_cell = 0          # the CV page's cell (0..CV_CELLS-1), or a jack (-2: CV1, -1: CV2)
        self.cv_top = 0           # the CV page's first row on screen
        self.cv_field = 0         # an open cell's field: 0 amount, 1 offset
        self.cv_undo = None       # an open cell's (amount, offset) when it opened: hold puts them back
        self.dirty = True

    # -- input: each returns a list of actions for the sketch --
    # ('load', part, name)   switch a part to a patch
    # ('cc', number, value)  set an expression macro
    # ('cv', target, slot, value)  set a CV route's value (slot 0-3: CV1 amount, offset, CV2 amount, offset)

    def _touch(self, now):
        self.last_input = now
        self.dirty = True

    def _wake(self, now):
        """True if this input only woke the screensaver."""
        if self.asleep(now):
            self._touch(now)
            return True
        return False

    def _settle(self, state):
        """Focus on an item that's gone (drift after a program change loads Dub) goes back to PAD."""
        if self.page == 'home' and self.focus not in focus_ring(state):
            self.focus = 'pad'
            self.editing = False
            self.dirty = True
            return True
        return False

    def _step(self, delta, now):
        """The CC step for this turn: 1 for a slow turn, up to ACCEL_MAX_STEP for a hard spin."""
        turns = self.turns          # flat: time, detents, time, detents... (no tuple per turn)
        rate = kept = 0
        for i in range(0, len(turns), 2):
            if now - turns[i] < ACCEL_WINDOW_MS:     # still in the window: keep, in order
                turns[kept] = turns[i]
                turns[kept + 1] = turns[i + 1]
                rate += turns[i + 1]
                kept += 2
        while len(turns) > kept:
            turns.pop()
        turns.append(now)
        turns.append(abs(delta))
        rate += abs(delta)
        for limit, step in ACCEL_STEPS:
            if rate <= limit:
                return step
        return ACCEL_MAX_STEP

    def _cv_slot(self):
        """The open cell's (target, slot in the route)."""
        return CV_ROWS[self.cv_cell // 2][0], 2 * (self.cv_cell % 2) + self.cv_field

    def _turn_cv(self, delta, state, now):
        if not self.editing:
            cell = self.cv_cell + delta
            self.cv_cell = (-CV_JACK_CELLS if cell < -CV_JACK_CELLS else cell if cell < CV_CELLS
                            else CV_CELLS - 1)
            row = self.cv_cell // 2 if self.cv_cell >= 0 else 0
            if row < self.cv_top:
                self.cv_top = row
            elif row >= self.cv_top + CV_VISIBLE:
                self.cv_top = row - CV_VISIBLE + 1
            return []
        target, slot = self._cv_slot()
        value = cv_route(state, target)[slot] + delta * self._step(delta, now) * CV_STEP_UI
        value = -CV_MAX_UI if value < -CV_MAX_UI else CV_MAX_UI if value > CV_MAX_UI else value
        return [('cv', target, slot, value)]

    def turn(self, delta, state, now):
        if self._wake(now):
            return []
        self._touch(now)
        if not delta:
            return []
        if self.page != 'home' and not self.cv_in:
            self.page = MENU[0] if delta < 0 else MENU[-1]     # on the tabs: turn picks the page
            return []
        if self.page == 'cv':
            return self._turn_cv(delta, state, now)
        if self._settle(state):
            return []           # a focus that had gone reappears on PAD first
        item = self.focus
        if not self.editing:
            ring = focus_ring(state)
            self.focus = ring[(ring.index(item) + delta) % len(ring)]
            return []
        if item in ('pad', 'lead'):
            n = len(self.banks[item])
            self.browse = (self.browse + delta) % n
            return []
        value = macro_value(state, item) + delta * self._step(delta, now)
        value = 0 if value < 0 else 127 if value > 127 else value
        return [('cc', item, value)]

    def press(self, state, now):
        if self._wake(now):
            return []
        self._touch(now)
        self._settle(state)
        if self.page == 'cv' and not self.cv_in:
            self.cv_in = True           # into the cells, the cursor where it was left
            return []
        if self.page == 'cv':
            if self.cv_cell < 0:        # a jack: turn its input on or off (#48)
                j = self.cv_cell + CV_JACK_CELLS
                return [('cv_input', j, not cv_inputs(state)[j])]
            if not self.editing:
                r = cv_route(state, CV_ROWS[self.cv_cell // 2][0])
                k = 2 * (self.cv_cell % 2)
                self.editing = True
                self.cv_field = 0
                self.cv_undo = (r[k], r[k + 1])
                self.turns = []
            elif self.cv_field == 0:
                self.cv_field = 1
                self.turns = []
            else:
                self.editing = False
            return []
        if self.page != 'home':
            self.page = 'home'
            return []
        item = self.focus
        if not self.editing:
            self.editing = True
            if item in ('pad', 'lead'):
                self.browse = self.banks[item].index(state[item])
            else:
                self.undo = macro_value(state, item)
                self.turns = []
            return []
        self.editing = False
        if item in ('pad', 'lead'):
            name = self.banks[item][self.browse]
            if name == state[item]:
                return []           # already playing: reloading would only cut its notes
            self.flash_until = now + 600
            return [('load', item, name)]
        return []

    def hold(self, state, now):
        """Back or undo: put an open cell or a macro back, cancel a browse; anywhere else in the
        menu go home (#41); on home, open the menu."""
        if self._wake(now):
            return []
        self._touch(now)
        self._settle(state)
        if self.page == 'cv' and self.editing:
            self.editing = False
            target = CV_ROWS[self.cv_cell // 2][0]
            r = cv_route(state, target)
            k = 2 * (self.cv_cell % 2)
            return [('cv', target, k + i, self.cv_undo[i]) for i in (0, 1) if r[k + i] != self.cv_undo[i]]
        if self.editing:
            self.editing = False
            item = self.focus
            if item not in ('pad', 'lead') and self.undo is not None \
                    and macro_value(state, item) != self.undo:
                return [('cc', item, self.undo)]
            return []
        self.page = MENU[0] if self.page == 'home' else 'home'     # the menu opens on SYS
        self.cv_in = False
        return []

    def tick(self, now):
        """Time passing: close a forgotten edit. Returns True when the screen should redraw."""
        if self.editing and now - self.last_input > EDIT_TIMEOUT_MS:
            self.editing = False
            self.dirty = True
        return self.dirty

    def asleep(self, now):
        return now - self.last_input > SAVER_MS

    def saver_frame(self, now):
        """The screensaver's frame number (-1 while awake)."""
        if not self.asleep(now):
            return -1
        return now // SAVER_FRAME_MS

    def signature(self, state, now):
        """What changes the picture besides the state: the screensaver's frame, the dunes'
        frame and, mid-hop, the creature's."""
        out = [0] * SIGNATURE_SIZE
        self.signature_into(state, now, out, 0)
        return tuple(out)

    def signature_into(self, state, now, out, i):
        """signature(), written into out[i:i + SIGNATURE_SIZE]: the sketch compares it every
        few calls, so it builds no tuple. While the knob is in use the dunes' and creature's
        frames don't count: they only move when the knob's own redraws happen."""
        out[i] = self.saver_frame(now)
        if out[i] >= 0:                    # the screensaver: only its stars move
            out[i + 1] = out[i + 2] = -3
            return
        if self.editing:
            out[i + 1] = out[i + 2] = -2
            return
        out[i + 1] = drift_frame(state)
        out[i + 2] = now // ANIM_MS if lead_animating(state, now) else -1


    def animating(self, state, now):
        """True while something is mid-move: the sketch then redraws more often (not while
        the knob is in use)."""
        return not self.editing and not self.asleep(now) and lead_animating(state, now)

    # -- LED: (r, g, b) 0-255 for the encoder's pixel --

    def led(self, state, now):
        if now < self.flash_until:
            return LED_LOAD
        if state.get('cpu', 0) >= CPU_WARN:
            return LED_WARN if (now // BLINK_MS) % 2 == 0 else LED_OFF
        if self.editing or now - self.last_input < LED_PART_MS:
            if self.page == 'cv' and self.cv_in:
                zone = CV_ROWS[self.cv_cell // 2][1] if self.cv_cell >= 0 else 'cv'   # a jack: the lead's color
            else:
                zone = PART_OF[self.focus]
            if zone == 'pad':
                return LED_PAD_EDIT if self.editing else LED_PAD
            if zone == 'space':
                return LED_SPACE_EDIT if self.editing else LED_SPACE
            return LED_LEAD_EDIT if self.editing else LED_LEAD
        return LED_OFF            # idle: dark (a beat pulse wasn't useful)

    # -- drawing --

    def draw(self, fb, state, now):
        self._settle(state)
        fb.fill(BLACK)
        if self.asleep(now):
            draw_saver(fb, now)
        elif self.page == 'info':
            draw_info(fb, state)
            draw_tabs(fb, 'info', True)
        elif self.page == 'cv':
            draw_cv(fb, state, self.cv_cell if self.cv_in else None, self.editing, self.cv_top)
            draw_tabs(fb, 'cv', not self.cv_in)
            if self.editing:
                row = CV_ROWS[self.cv_cell // 2]
                j = self.cv_cell % 2
                cv_modal(fb, row, j, cv_route(state, row[0]), self.cv_field, state.get('cv', (0.0, 0.0))[j])
        elif self.editing:
            # an edit: a modal box over the screen as it was when the edit opened, dimmed.
            # The dimmed picture is made once; each turn blits it and draws the box.
            if not self.backdrop:
                buf = dim_begin(fb)
                self._draw_still(buf, state, now)
                if buf is fb:              # no sprites (desktop): dim in place, every redraw
                    dim_end(fb, fb, 0, 0)
                else:
                    _dim[2].blit(buf, 0, 0, -1, _dim[1])
                    self.backdrop = True
            if self.backdrop:
                fb.blit(_dim[2], 0, 0)
            if self.focus in WORDS:
                modal(fb, self.focus, state)
            else:
                bank = self.banks[self.focus]
                modal_patch(fb, self.focus, bank[self.browse], state[self.focus], bank)
        else:
            self.still = None
            self.draw_home(fb, state, now)
        if not self.editing or self.page != 'home':
            self.backdrop = False
        self.dirty = False

    def _draw_still(self, fb, state, now):
        """The home screen as it was when the edit opened (STILL_KEYS and its time), focus
        showing: an edit's backdrop."""
        live = self.live
        for k in range(len(STILL_KEYS)):
            live[k] = state.get(STILL_KEYS[k], 0)
        if self.still is None:
            self.still = list(live)
            self.still_now = now
        for k in range(len(STILL_KEYS)):
            state[STILL_KEYS[k]] = self.still[k]
        self.draw_home(fb, state, self.still_now)
        for k in range(len(STILL_KEYS)):
            state[STILL_KEYS[k]] = live[k]

    def draw_home(self, fb, state, now):
        """The scene, the rail and the header (an edit's modal draws over them)."""
        look = _look              # one dict, refilled: a redraw builds none
        look['focus'] = self.focus
        look['now'] = now
        draw_scene(fb, state, now)
        draw_rail(fb, state, look)
        draw_header(fb, state, now)


_look = {'focus': None, 'now': 0}   # draw_home's look, refilled each redraw
_dim = [None, None, None]   # the off-screen buffer, the half-gray palette, a macro edit's dimmed backdrop


def draw_dimmed(fb, draw, dx, dy):
    """The screensaver: `draw` paints the normal screen off-screen, which lands on `fb` at half
    gray, shifted by (dx, dy). On the board that's one palette blit (~11 ms)."""
    buf = dim_begin(fb)
    draw(buf)
    dim_end(fb, buf, dx, dy)


def _dim_buffers():
    if _dim[0] is None:
        _dim[0] = MAKE_SPRITE(W, H)
        _dim[1] = MAKE_SPRITE(16, 1)
        for g in range(16):
            _dim[1].pixel(g, 0, g // 2)
        _dim[2] = MAKE_SPRITE(W, H)


def dim_begin(fb):
    """Where to draw the screen that will be dimmed: the off-screen buffer, cleared (or `fb`
    itself without sprites)."""
    if MAKE_SPRITE is not None and hasattr(fb, 'blit'):
        _dim_buffers()
        buf = _dim[0]
        buf.fill(BLACK)
        return buf
    return fb


def dim_end(fb, buf, dx, dy):
    """Put what dim_begin's buffer holds on `fb` at half gray, shifted by (dx, dy)."""
    if buf is not fb:
        fb.blit(buf, dx, dy, -1, _dim[1])
        return
    rows = [[fb.pixel(x, y) for x in range(W)] for y in range(H)]
    fb.fill(BLACK)
    for y in range(H):
        for x in range(W):
            g = rows[y][x]
            if g and 0 <= x + dx < W and 0 <= y + dy < H:
                fb.pixel(x + dx, y + dy, g // 2)


def macro_value(state, cc):
    """The macro's CC value, or where the patch sits as designed if no CC has arrived."""
    if cc in state['ccs']:
        return state['ccs'][cc]
    return DESIGNED.get(cc, 0)


def plate(fb, label, x, y):
    """An inverse label: white plate, dark text. The one look for focus, everywhere."""
    w = text_width(label) + 4
    fb.fill_rect(x, y, w, 9, HI)
    text(fb, label, x + 2, y + 1, BLACK)
    return w


HEADER_RULE = 10           # px: the rule under the header's one line


def draw_header(fb, state, now):
    """One line (2026-12-11, #43): the tempo, BPM, and where it comes from (an EXT plate
    while MIDI clock drives the board, INT when it runs on its own), and the MIDI-in light.
    No CPU: it was a distraction there, and its changes cost redraws (2026-12-10); it's on
    the System page."""
    x = 2 + number(fb, state.get('bpm', 124), 2, 2, HI) + 4
    text(fb, 'BPM', x, 2, MID)
    x += text_width('BPM') + 5
    if state.get('clock') == 'ext':
        plate(fb, 'EXT', x - 2, 1)
    else:
        text(fb, 'INT', x, 2, SOFT)
    fb.fill_rect(W - 17, 4, 3, 3, HI if state.get('midi_flash') else RULE)   # left of the fallback icon
    if state.get('fallback'):
        fallback_icon(fb, W - 7, 1)
    fb.hline(0, HEADER_RULE, W, RULE)


FALLBACK_ICON_W, FALLBACK_ICON_H = 9, 8   # px: the warning triangle


def fallback_icon(fb, cx, y):
    """The board is running the last good sketch because the pushed one wouldn't load (the
    loader's fallback): a warning triangle with a '!', apex at (cx, y), in the header's top
    corner (2026-12-10)."""
    for r in range(FALLBACK_ICON_H):
        half = (r + 1) // 2
        fb.hline(cx - half, y + r, 2 * half + 1, HI)
    fb.vline(cx, y + 2, 3, BLACK)
    fb.pixel(cx, y + 6, BLACK)


# An edit's modal box (2026-12-10): it should be evident that a value is set in a modal
# window, so a big box with a shadow over the dimmed screen, for macros and patch browses
# alike, in style C, "pocket LCD" (picked from three mockups, bench/modal_styles.py): a square
# double frame with a hard shadow, an inverse title strip, the value big, chunky segments.
MODAL_X, MODAL_Y, MODAL_W, MODAL_H = 6, 24, 113, 80   # px: the box, under the header
MODAL_SHADOW = 3           # px: the hard drop shadow's offset, right and down
MODAL_SHADOW_COL = DIM     # its gray: darker than the frame, light enough to show on the black sky
MODAL_TITLE_H = 13         # px: the inverse title strip inside the double frame
MODAL_SEGS = 14            # the meter's segments (even, so a bipolar 0 sits on a gap)...
MODAL_SEG = 6              # ...px apart (5 lit, 1 gap)...
MODAL_SEG_H = 9            # ...and tall
MODAL_BLOCK_W = 18         # px: a browse's block per bank patch, narrower when a bank's blocks would not fit the box
_cc_tags = {}              # cc -> 'CC74', made once
_slots = {}                # (part, bank index) -> 'CH1 PC3', made once
MIDI_CHANNEL = {'pad': 1, 'lead': 2}   # the sketch's PAD_CHANNEL and LEAD_CHANNEL
FIRST_PROGRAM_UI = 1       # the sketch's FIRST_PROGRAM: the program change for a bank's first patch


def modal_box(fb):
    """The double frame, its hard shadow and the inverse title strip. Returns (x, y, w, h)."""
    x, y, w, h = MODAL_X, MODAL_Y, MODAL_W, MODAL_H
    fb.fill_rect(x + MODAL_SHADOW, y + MODAL_SHADOW, w, h, MODAL_SHADOW_COL)
    fb.fill_rect(x, y, w, h, BLACK)
    fb.rect(x, y, w, h, HI)
    fb.rect(x + 2, y + 2, w - 4, h - 4, MID)
    fb.fill_rect(x + 2, y + 2, w - 4, MODAL_TITLE_H, HI)
    return x, y, w, h


def modal(fb, cc, state):
    """Setting a macro: the title strip (pictogram, word, CC number), the value at 3x and a
    segmented meter with a 0 marker (2026-12-10): at the left for unipolar macros; in
    the center for bipolar ones, whose value shows signed (-64..+63)."""
    x, y, w, h = modal_box(fb)
    label = macro_key(cc, state)
    bipolar = cc in BIPOLAR or label == LENGTH
    for key, bits in _label_parts(label, False):
        bitmap(fb, key, bits, x + 6, y + 5, BLACK)
    text(fb, WORDS[label], x + 19, y + 5, BLACK)
    tag = _cc_tags.get(cc)
    if tag is None:
        tag = _cc_tags[cc] = 'cc%d' % cc
    text_right(fb, tag, x + w - 6, y + 5, BLACK)
    value = macro_value(state, cc)
    shown = value - 64 if bipolar else value
    mag = -shown if shown < 0 else shown
    signed = bipolar and shown != 0
    vx = x + (w - ((digit_count(mag) + signed) * 18 - 3)) // 2
    if signed:
        text(fb, '-' if shown < 0 else '+', vx, y + 24, HI, 3)
        vx += 18
    number(fb, mag, vx, y + 24, HI, 3)
    n = MODAL_SEGS
    sx = x + (w - n * MODAL_SEG) // 2
    sy = y + h - 22
    zero = n // 2 if bipolar else 0
    lit = (value * n + 63) // 127
    lo, hi = (zero, lit) if lit >= zero else (lit, zero)
    col = HI if cc in state['ccs'] else MID          # MID: no CC yet, the patch as designed
    for i in range(n):
        fb.fill_rect(sx + i * MODAL_SEG, sy, MODAL_SEG - 1, MODAL_SEG_H, col if lo <= i < hi else RULE)
    zx = sx + zero * MODAL_SEG - 1                     # the 0 marker: a little triangle under the gap
    for i in range(4):
        fb.hline(zx - i, sy + MODAL_SEG_H + 3 + i, 1 + 2 * i, SOFT)


def slot_tag(part, i):
    """'ch1 pc3': the part's MIDI channel and the program change that loads bank patch i."""
    tag = _slots.get((part, i))
    if tag is None:
        tag = _slots[(part, i)] = 'ch%d pc%d' % (MIDI_CHANNEL[part], i + FIRST_PROGRAM_UI)
    return tag


def modal_patch(fb, part, name, playing, bank):
    """Browsing a part's patches: the part, its MIDI channel and the browsed patch's program
    change on the title strip (2026-12-10), the patch big between arrows, what's still playing, and a block per bank
    patch (the browsed one bright, the playing one gray)."""
    x, y, w, h = modal_box(fb)
    text(fb, part, x + 6, y + 5, BLACK)
    n = len(bank)
    i = bank.index(name) + 1
    text_right(fb, slot_tag(part, i - 1), x + w - 6, y + 5, BLACK)
    text(fb, '<', x + 5, y + 27, SOFT, 2)
    text(fb, '>', x + w - 16, y + 27, SOFT, 2)
    text_center(fb, name, x + w // 2, y + 26, HI, 2, shadow=RULE)
    # text_center(fb, 'now ' + playing, ...), drawn in two parts: no string to build
    nx = x + w // 2 - (text_width('now') + SPACE_W + 2 + text_width(playing)) // 2
    text(fb, 'now', nx, y + 46, MID)
    text(fb, playing, nx + text_width('now') + SPACE_W + 2, y + 46, MID)
    bw = block_w(n)
    bx = x + (w - n * (bw + 3) + 3) // 2
    for k in range(n):
        p = bank[k]
        fb.fill_rect(bx + k * (bw + 3), y + h - 18, bw, 7,
                     HI if p == name else MID if p == playing else RULE)


def block_w(n):
    """A browse block's width for a bank of `n`: MODAL_BLOCK_W, or less so all `n` fit the box."""
    return min(MODAL_BLOCK_W, (MODAL_W - 8 + 3) // n - 3)


# ---- Macro labels: a pictogram, and a word on focus (option C of four mockups) ----
# At rest each macro is a 9x7 pictogram; the focused macro's plate opens to pictogram and
# word, and its readout shows both at 2x. Each label is a bitmap drawn once into a sprite
# (warmed at boot) and blitted: a tag costs one or two blits, like a text tag.
WORDS = {71: 'cutoff', 76: 'drift', LENGTH: 'length', 74: 'cutoff', 77: 'grit', 75: 'echo',
         91: 'reverb', 93: 'chorus'}

# Lowercase, proportional: 9 rows (0-1 ascender, 2-6 x-height, 7-8 descender), 1 px apart.
LOWER = {
    'b': ('#...', '#...', '###.', '#..#', '#..#', '#..#', '###.', '....', '....'),
    'c': ('....', '....', '.###', '#...', '#...', '#...', '.###', '....', '....'),
    'd': ('...#', '...#', '.###', '#..#', '#..#', '#..#', '.###', '....', '....'),
    'e': ('....', '....', '.##.', '#..#', '####', '#...', '.###', '....', '....'),
    'f': ('.##', '#..', '###', '#..', '#..', '#..', '#..', '...', '...'),
    'g': ('....', '....', '.###', '#..#', '#..#', '#..#', '.###', '...#', '###.'),
    'h': ('#...', '#...', '###.', '#..#', '#..#', '#..#', '#..#', '....', '....'),
    'i': ('#', '.', '#', '#', '#', '#', '#', '.', '.'),
    'o': ('....', '....', '.##.', '#..#', '#..#', '#..#', '.##.', '....', '....'),
    'r': ('....', '....', '#.##', '##..', '#...', '#...', '#...', '....', '....'),
    't': ('...', '#..', '###', '#..', '#..', '#..', '.##', '...', '...'),
    'l': ('#.', '#.', '#.', '#.', '#.', '#.', '.#', '..', '..'),
    'n': ('....', '....', '###.', '#..#', '#..#', '#..#', '#..#', '....', '....'),
    's': ('....', '....', '.###', '#...', '.##.', '...#', '###.', '....', '....'),
    'u': ('....', '....', '#..#', '#..#', '#..#', '#..#', '.###', '....', '....'),
    'v': ('.....', '.....', '#...#', '#...#', '.#.#.', '.#.#.', '..#..', '.....', '.....'),
    'a': ('....', '....', '.##.', '...#', '.###', '#..#', '.###', '....', '....'),
    'k': ('#...', '#...', '#..#', '#.#.', '##..', '#.#.', '#..#', '....', '....'),
    'm': ('.....', '.....', '##.#.', '#.#.#', '#.#.#', '#.#.#', '#.#.#', '.....', '.....'),
    'p': ('....', '....', '###.', '#..#', '#..#', '#..#', '###.', '#...', '#...'),
    'w': ('.....', '.....', '#...#', '#...#', '#.#.#', '#.#.#', '.#.#.', '.....', '.....'),
    'y': ('....', '....', '#..#', '#..#', '#..#', '#..#', '.###', '...#', '###.'),
    'x': ('.....', '.....', '#...#', '.#.#.', '..#..', '.#.#.', '#...#', '.....', '.....'),
    'z': ('....', '....', '####', '...#', '..#.', '.#..', '####', '....', '....'),
    'j': ('..#', '...', '..#', '..#', '..#', '..#', '..#', '..#', '##.'),
    'q': ('....', '....', '.###', '#..#', '#..#', '#..#', '.###', '...#', '...#'),
}

# Pictograms, 9 x 7 (the text's cap height).
ICONS = {
    76: ('.........',       # drift: a slow wave
         '.##......',
         '#..#.....',
         '....#....',
         '.....#..#',
         '......##.',
         '.........'),
    75: ('#........',       # echo: taps dying away
         '#........',
         '#.#......',
         '#.#......',
         '#.#.#....',
         '#.#.#.#..',
         '#.#.#.#.#'),
    77: ('..#...#..',       # grit: teeth
         '..#...#..',
         '.#.#.#.#.',
         '.#.#.#.#.',
         '#...#...#',
         '#...#...#',
         '.........'),
    71: ('#####....',       # cutoff: a low-pass slope
         '.....#...',
         '......#..',
         '......#..',
         '.......#.',
         '.......#.',
         '........#'),
    LENGTH: ('#........',   # length: a stab's envelope, decaying
             '##.......',
             '#.##.....',
             '#...##...',
             '#.....##.',
             '#.......#',
             '#########'),
    91: ('#.#.#.#..',       # reverb: a wash thinning out
         '.#.#.#...',
         '#.#.#.#..',
         '.#.#.#.#.',
         '#.#.#....',
         '.#.#.#...',
         '#.#......'),
    93: ('.##...##.',       # chorus: two waves a little apart
         '#..#.#..#',
         '....#....',
         '.........',
         '.##...##.',
         '..##...##',
         '....#....'),
}


def word_bits(s):
    """A lowercase word as one 9-row bitmap: rows of 0/1."""
    g = [[] for _ in range(9)]
    for i in range(len(s)):
        rows = LOWER[s[i]]
        for r in range(9):
            if i:
                g[r].append(0)
            for ch in rows[r]:
                g[r].append(1 if ch == '#' else 0)
    return g


def icon_bits(cc):
    return [[1 if ch == '#' else 0 for ch in row] for row in ICONS[cc]]


def _draw_bitmap(fb, bits, x, y, col, scale):
    """A label bitmap: 1x pixel for pixel, 2x smoothed like the big text."""
    if scale == 2:
        soft = col // 2
        for gx, gy, full in _epx(bits):
            fb.pixel(x + gx, y + gy, col if full else soft)
        return
    for r in range(len(bits)):
        row = bits[r]
        for c in range(len(row)):
            if row[c]:
                fb.pixel(x + c, y + r, col)


def _bitmap_sprite(key, bits, col, scale):
    """The sprite for a label bitmap, made the first time. It's kept with the text sprites
    under a key no text uses (text is upper case; the keys are '@n' and lowercase words)."""
    style = _style(col, scale, -1)
    cache = _sprites.get(style)
    if cache is None:
        cache = _sprites[style] = {}
    spr = cache.get(key)
    if spr is None:
        spr = cache[key] = MAKE_SPRITE(len(bits[0]) * scale + 1, len(bits) * scale + 1)
        spr.fill(0 if col else INK_KEY)
        _draw_bitmap(spr, bits, 0, 0, col, scale)
    return spr


def bitmap(fb, key, bits, x, y, col, scale=1):
    """Draw a label bitmap: one blit of its sprite."""
    if MAKE_SPRITE is not None and hasattr(fb, 'blit'):
        fb.blit(_bitmap_sprite(key, bits, col, scale), x, y, 0 if col else INK_KEY)
        return
    _draw_bitmap(fb, bits, x, y, col, scale)


_parts = {}                # cc << 1 | focused -> that label's parts, made once


def _label_parts(cc, focused):
    """What a macro's label shows: [(sprite key, bits)], left to right, 2 px apart: the
    pictogram, and the word when focused. Made once per look, so a redraw builds nothing."""
    k = cc << 1 | (1 if focused else 0)
    parts = _parts.get(k)
    if parts is None:
        parts = [('@%d' % cc, icon_bits(cc))]
        if focused:
            parts.append((WORDS[cc], word_bits(WORDS[cc])))
        _parts[k] = parts
    return parts


def _parts_w(parts, scale):
    w = 0
    for _, bits in parts:
        w += len(bits[0]) * scale + 2 * scale
    return w - 2 * scale


def label_warm_jobs():
    """A job per pictogram sprite: dark at 1x (the modal's title strip), and at 2x at rest
    and on a focused slot's plate (the rail)."""
    jobs = []
    for cc in WORDS:
        key, bits = _label_parts(cc, False)[0]
        for col, scale in ((BLACK, 1), (SOFT, 2), (BLACK, 2)):
            jobs.append((WARM_LABEL, key, bits, col, scale))
    return jobs


def rail_name(fb, y, name, focused, col):
    """A rail row's name: the part's patch (its focus target, on the inverse plate when
    focused), the space's label, or the focused macro's word."""
    if focused:
        fb.fill_rect(1, y + 4, text_width(name) + 4, 13, HI)
        text(fb, name, 3, y + 6, BLACK)
    else:
        text(fb, name, 3, y + 6, col)


def macro_slot(fb, cc, x, y, state, focused):
    """A macro in its rail slot: its pictogram at 2x (on the inverse plate when focused) and
    its value as a meter under it; bipolar macros grow from a center tick (their 0)."""
    w = RAIL_SLOT_W - 2
    key, bits = _label_parts(macro_key(cc, state), False)[0]
    col = SOFT
    if focused:
        fb.fill_rect(x, y, w, SLOT_PLATE_H, HI)
        col = BLACK
    bitmap(fb, key, bits, x + (w - 2 * len(bits[0])) // 2, y + 2, col, 2)
    value = macro_value(state, cc)
    line = y + SLOT_METER_Y
    fb.hline(x, line, w, RULE)
    ink = HI if cc in state['ccs'] else MID
    pos = x + (value * (w - 1) + 63) // 127
    if cc in BIPOLAR or key == '@%d' % LENGTH:
        mid = x + w // 2
        lo, hi = (mid, pos) if pos >= mid else (pos, mid)
        fb.hline(lo, line, hi - lo + 1, ink)
        fb.pixel(mid, line + 1, SOFT)
    elif value > 0:
        fb.hline(x, line, pos - x + 1, ink)


# ---- The home screen (#43): one scene on top, a rail of three zones below ----
# The scene: the pad's stars, moons and dunes, the lead's creature hopping on the front dune
# with its echo ghosts, and the space's haze (reverb) and doubled moons (chorus) (2026-12-11).
# The rail: PAD, LEAD and SPACE rows, each its name and its macros' tags.

# The split (2026-12-11, #43): the scene 46 px, the rail 70 px, under a one-line header.
SCENE_TOP, SCENE_BOTTOM = HEADER_RULE + 1, 56   # the scene, y (SCENE_BOTTOM: the creature's ground)
RAIL_TOP = 58                      # the rail's first row, y (a rule just above)
RAIL_ROW_H = 23                    # px: a rail row (a 2x pictogram, its plate and its meter)
RAIL_SLOTS_X = 44                  # where a row's macro slots start, clear of the longest word
RAIL_SLOT_W = (W - 1 - RAIL_SLOTS_X) // 3   # px: a macro's slot, three to a row
SLOT_PLATE_H = 18                  # px: a focused slot's plate
SLOT_METER_Y = 19                  # px below a row's top: the slot's value meter
FRAMES_PER_BAR = 8                 # the dunes move this many times a bar
DRIFT_BARS_UI = 8                  # bars per drift cycle (the sketch's DRIFT_BARS): drift_phase covers these
DUNES = ((64, 2, MID, 4, 36, 10, False),    # (period px, height px, gray, bars per period,
         (48, 3, SOFT, 2, 41, 10, False),   #  top y, strip height, dithered fill below)
         (32, 3, HI, 1, 46, 11, True))
DRIFT_RISE = 3                     # px the dunes rise and fall at full drift
STAR_MAX = 24                      # stars with the pad filter wide open
MOONS = 6                          # moons drawn at most (one per held pad note)
_SIN = [math.sin(2 * math.pi * i / 64) for i in range(64)]
_STARS = tuple(((i * 37 + 11) % 124 + 2, SCENE_TOP + 2 + (i * 23 + 5) % 22) for i in range(STAR_MAX))
_LOG2 = math.log(2)
_dunes = {}                        # layer index -> its sprite
_rise = [None, 0]                  # pad_drift_oct, and the dunes' rise in px it gives


def drift_frame(state):
    """Which frame of the drift cycle the dunes and stars are on."""
    return int(state.get('drift_phase', 0.0) * DRIFT_BARS_UI * FRAMES_PER_BAR)


def _dune_strip(fb, x0, y0, period, amp, h, col, fill):
    for x in range(W + period):
        y = y0 + amp + int(-amp * _SIN[(x * 64 // period) % 64])
        fb.pixel(x0 + x, y, col)
        if fill:
            for yy in range(y + 2 - (x % 2), y0 + h, 2):
                fb.pixel(x0 + x, yy, RULE)


def _dune_sprite(i):
    spr = _dunes.get(i)
    if spr is None:
        period, amp, col, _, _, h, fill = DUNES[i]
        spr = MAKE_SPRITE(W + period, h)
        spr.fill(0)
        _dune_strip(spr, 0, 0, period, amp, h, col, fill)
        _dunes[i] = spr
    return spr


def dunes(fb, state):
    """Three layers of dunes scrolling with the tempo (the front one a period a bar), the whole
    field rising and falling with the pad's drift. Each layer is one sprite, blitted."""
    if state.get('pad_voice') == 'chord':
        rise = 0
    else:
        drift = state.get('pad_drift_oct', 0.0)
        if _rise[0] is not drift:           # worked out once per drift depth, not per redraw
            _rise[0], _rise[1] = drift, min(DRIFT_RISE, int(DRIFT_RISE * drift + 0.5))
        rise = _rise[1]
    # no rise, no sine: -int(round(0 * sin)) is 0
    dy = -int(round(rise * math.sin(2 * math.pi * state.get('drift_phase', 0.0)))) if rise else 0
    frames = drift_frame(state)
    sprites = MAKE_SPRITE is not None and hasattr(fb, 'blit')
    for i in range(len(DUNES)):
        period, amp, col, per_bars, top, h, fill = DUNES[i]
        frame_n = frames % (per_bars * FRAMES_PER_BAR)
        off = frame_n * period // (per_bars * FRAMES_PER_BAR)
        if sprites:
            fb.blit(_dune_sprite(i), -off, top + dy, 0)
        else:
            _dune_strip(fb, -off, top + dy, period, amp, h, col, fill)


def star_count(fc):
    """How many stars show for a pad cutoff in Hz: four per octave above 100 Hz."""
    n = int(4 * math.log(max(fc, 1.0) / 100.0) / _LOG2)
    return 0 if n < 0 else STAR_MAX if n > STAR_MAX else n


def moon(fb, mx, my, col, shade):
    fb.fill_rect(mx - 2, my - 3, 5, 7, col)
    fb.fill_rect(mx - 3, my - 2, 7, 5, col)
    fb.pixel(mx - 1, my - 1, shade)


def stars_and_moons(fb, state, frame_n):
    """Stars thin as the pad filter closes; a moon for each held pad note, doubled by the
    chorus (a fainter copy to its left, further with more chorus)."""
    n = star_count(state.get('pad_cutoff', 800.0))
    for i in range(n):
        x, y = _STARS[i]
        fb.pixel(x, y, HI if (i + frame_n) % 5 else MID)
    dx = chorus_shift(state)
    for m in range(min(MOONS, state.get('pad_notes', 0))):
        mx, my = W - 6 - m * 9, SCENE_TOP + 6 + (m % 2) * 3
        if dx:
            moon(fb, mx - dx, my, MID, DIM)
        moon(fb, mx, my, HI, SOFT)


# ---- The space over the scene: reverb's haze and chorus's doubling ----

HAZE_STEPS = 4                     # haze densities: reverb 0 shows none, THROW_REVERB_UI shows all
THROW_REVERB_UI = 0.8              # reverb level at CC 91 = 127 (the sketch's THROW_REVERB_LEVEL)
THROW_CHORUS_UI = 1.0              # chorus level at CC 93 = 127 (the sketch's THROW_CHORUS_LEVEL)
CHORUS_SHIFT_MAX = 3               # px the chorus's copy sits aside at a full chorus
HAZE_TOP, HAZE_BOTTOM = SCENE_TOP + 1, 44   # the sky the haze fills, y
_BAYER = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)   # 4x4 ordered dither
HAZE_WARM_STEPS = 2                # the haze the warm-up makes: the space as built (reverb 0.35)
_haze = [None, -1]                 # the haze sprite, and the density it holds


def haze_steps(state):
    level = state.get('reverb_level', 0.0)
    n = int(HAZE_STEPS * level / THROW_REVERB_UI + 0.5)
    return HAZE_STEPS if n > HAZE_STEPS else n


def chorus_shift(state):
    level = state.get('chorus_level', 0.0)
    n = int(CHORUS_SHIFT_MAX * level / THROW_CHORUS_UI + 0.5)
    return CHORUS_SHIFT_MAX if n > CHORUS_SHIFT_MAX else n


def _draw_haze(fb, steps, oy):
    lim = steps * 2                # of 16: 2/16 of the sky's pixels per step at most
    for y in range(HAZE_TOP, HAZE_BOTTOM):
        fade = (y - HAZE_TOP) * 4 // (HAZE_BOTTOM - HAZE_TOP)    # thicker toward the dunes
        row = (y & 3) * 4
        for x in range(W):
            if _BAYER[row + (x & 3)] < lim + fade - 2:
                fb.pixel(x, y - oy, RULE)


def haze(fb, state):
    """Reverb: a faint dithered haze in the sky, thicker with more reverb and toward the
    dunes. One sprite per density, blitted."""
    steps = haze_steps(state)
    if not steps:
        return
    if MAKE_SPRITE is not None and hasattr(fb, 'blit'):
        fb.blit(_haze_sprite(steps), 0, HAZE_TOP, 0)
        return
    _draw_haze(fb, steps, 0)


def _haze_sprite(steps):
    if _haze[1] != steps:
        _haze[0] = None                # let the old one go before the new one is made
        spr = MAKE_SPRITE(W, HAZE_BOTTOM - HAZE_TOP)
        spr.fill(0)
        _draw_haze(spr, steps, HAZE_TOP)
        _haze[0], _haze[1] = spr, steps
    return _haze[0]


# ---- The lead's world: a creature that hops on each note ----

CRITTER = ('..XXXXX..', '.XXXXXXX.', 'XX.XXX.XX', 'XXXXXXXXX', 'XXXXXXXXX', '.XXXXXXX.',
           '..X...X..', '.XX...XX.')
CRITTER_X = 106          # where the creature stands (drawn at 2x: 18 x 16 px)
GHOST_GAP = 20           # px between the creature and each ghost trailing to its left
HOP_MS = 280             # a hop lasts this long
HOP_PX = 10              # and goes this high
ECHO_GHOSTS = 5          # ghosts at a full echo throw (CC 75)
THROW_TOP = 0.7          # echo level that shows every ghost (CC 75 = 127 reaches this)
CRITTER_CACHE_SIZE = 48  # creature sprites kept: 3 grays x 5 spike counts x eyes open/shut, and the ghosts' grays
RAY_CACHE_SIZE = 24      # bright's ray sprites kept: one per hop height and ray length in use
RAY_IN = 12              # px from the creature's middle where its bright rays start
RAY_OUT = 13             # px where they end at bright just over 0.1; each sixth of bright above that adds 1 px


def _hop(t):
    u = t / float(HOP_MS)
    return int(4 * HOP_PX * u * (1 - u) + 0.5)


_HOPS = []               # _hop(t) for each ms of a hop, filled by warm()


def hop(t):
    """Height of a hop `t` ms after it started (0 outside it)."""
    if t < 0 or t >= HOP_MS:
        return 0
    if _HOPS and isinstance(t, int):
        return _HOPS[t]
    return _hop(t)


_critters = {}           # gray | spikes << 4 | eyes open << 8 -> sprite
_rays = {}               # middle y << 8 | ray steps -> sprite
_RAYS = tuple((math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)) for k in range(8))
_ghosts = [None, 0]      # echo_level, and the ghost count it gives
_ghost_looks = [None, None, None]   # echo_feedback, each ghost's gray, each ghost's drop per hop px
_brt = {}                # CC 74 value -> (ray steps or -1, the creature's gray)


def _draw_critter(fb, x, y, col, spikes, awake):
    for r in range(8):
        row = CRITTER[r]
        for c in range(9):
            if row[c] == 'X' or (r == 2 and not awake):
                fb.fill_rect(x + 2 * c, y + 2 * r, 2, 2, col)
    for i in range(spikes):              # grit: spikes along its back
        sx = x + 3 + i * 3
        fb.vline(sx, y - 2 - (i % 2), 2 + (i % 2), col)


def _critter_sprite(col, spikes, awake):
    key = col | spikes << 4 | (256 if awake else 0)
    spr = _critters.get(key)
    if spr is None:
        if len(_critters) >= CRITTER_CACHE_SIZE:
            _critters.clear()
        spr = MAKE_SPRITE(18, 19)
        spr.fill(0)
        _draw_critter(spr, 0, 3, col, spikes, awake)
        _critters[key] = spr
    return spr


def critter(fb, x, y, col, spikes=0, awake=True):
    """The creature at 2x, body top-left at (x, y); each look is drawn once and blitted."""
    if MAKE_SPRITE is not None and hasattr(fb, 'blit') and 0 <= spikes < 16:
        fb.blit(_critter_sprite(col, spikes, awake), x, y - 3, 0)
        return
    _draw_critter(fb, x, y, col, spikes, awake)


def ghost_count(state):
    level = state.get('echo_level', 0.0)
    g = _ghosts
    if g[0] is not level:                # worked out once per echo level, not per call
        n = int(ECHO_GHOSTS * level / THROW_TOP + 0.5)
        g[0], g[1] = level, ECHO_GHOSTS if n > ECHO_GHOSTS else n
    return g[1]


def _ghost_look(feedback):
    """At this echo feedback: [feedback, [each ghost's gray], [[int(h * level) for each hop
    height h] for each ghost]], ghost 0 unused. Worked out once per feedback, not per redraw."""
    g = _ghost_looks
    if g[0] is not feedback:
        cols, drops = [0], [None]
        for i in range(1, ECHO_GHOSTS + 1):
            level = feedback ** i
            cols.append(int(SOFT * level + 0.5))
            drops.append([int(h * level) for h in range(HOP_PX + 1)])
        g[0], g[1], g[2] = feedback, cols, drops
    return g


def _brt_look(value):
    """(ray steps, or -1 for no rays; the creature's gray) at CC 74 = `value`."""
    look = _brt.get(value)
    if look is None:
        brt = (value - 64) / 63.0
        look = _brt[value] = (int(brt * 6) if brt > 0.1 else -1,
                              HI if brt > -0.4 else SOFT if brt > -0.8 else MID)
    return look


def lead_animating(state, now):
    """True while the creature or its ghosts are mid-hop."""
    t = now - state.get('lead_note_ms', -10 ** 9)
    return 0 <= t < HOP_MS + ghost_count(state) * state.get('echo_ms', 360)


def _draw_rays(fb, cy, steps, ox, oy, ground):
    cx = CRITTER_X + 9
    for dx, dy in _RAYS:
        for r in range(RAY_IN, RAY_OUT + steps):
            px, py = int(cx + r * dx), int(cy + r * dy)
            if SCENE_TOP < py < ground:
                fb.pixel(px - ox, py - oy, MID)


def rays(fb, cy, steps, ground):
    """Bright's rays round the creature's middle (CRITTER_X + 9, cy): one sprite per height."""
    if MAKE_SPRITE is not None and hasattr(fb, 'blit') and 0 <= steps < 256 and 0 <= cy < 256:
        reach = RAY_OUT + steps              # every ray pixel is less than this from the middle
        ox, oy = CRITTER_X + 9 - reach, cy - reach
        key = cy << 8 | steps
        spr = _rays.get(key)
        if spr is None:
            if len(_rays) >= RAY_CACHE_SIZE:
                _rays.clear()
            spr = _rays[key] = MAKE_SPRITE(2 * reach + 1, 2 * reach + 1)
            spr.fill(0)
            _draw_rays(spr, cy, steps, ox, oy, ground)
        fb.blit(spr, ox, oy, 0)
        return
    _draw_rays(fb, cy, steps, 0, 0, ground)


def creature(fb, state, now):
    """The lead: hops on each note; its echo ghosts hop after it, one echo time apart, fainter
    and lower with the feedback (echo); it glows with bright and grows spikes with grit; its eyes
    close when no lead note is held."""
    ground = SCENE_BOTTOM
    t = now - state.get('lead_note_ms', -10 ** 9)
    echo_ms = state.get('echo_ms', 360)
    n = ghost_count(state)
    if n:
        g = _ghost_look(state.get('echo_feedback', 0.45))
        cols, drops = g[1], g[2]
        for i in range(n, 0, -1):
            col = cols[i]
            if col >= RULE:
                critter(fb, CRITTER_X - GHOST_GAP * i, ground - 16 - drops[i][hop(t - i * echo_ms)], col)
    steps, col = _brt_look(macro_value(state, 74))
    y = ground - 16 - hop(t)
    if steps >= 0:                       # bright up: rays
        rays(fb, y + 8, steps, ground)
    critter(fb, CRITTER_X, y, col, (macro_value(state, 77) + 16) // 32, state.get('lead_notes', 0) > 0)


def draw_scene(fb, state, now):
    dunes(fb, state)
    haze(fb, state)
    stars_and_moons(fb, state, drift_frame(state))
    creature(fb, state, now)


RAIL = (('pad', PAD_MACROS), ('lead', LEAD_MACROS), ('space', SPACE_MACROS))


def draw_rail(fb, state, look):
    """Pad, lead and space rows: each its name (a part's playing patch, or space) and its
    macros' slots. While one of a row's macros has the focus, its word takes the name's
    place (2026-12-11, #43)."""
    focus = look['focus']
    fb.fill_rect(0, RAIL_TOP - 1, W, H - RAIL_TOP + 1, BLACK)
    fb.hline(0, RAIL_TOP - 1, W, RULE)
    for i in range(len(RAIL)):
        zone, macros = RAIL[i]
        y = RAIL_TOP + i * RAIL_ROW_H
        if focus in macros:
            rail_name(fb, y, WORDS[macro_key(focus, state)], False, HI)
        else:
            rail_name(fb, y, state[zone] if zone != 'space' else 'space', focus == zone, SOFT)
        for k in range(len(macros)):
            cc = macros[k]
            macro_slot(fb, cc, RAIL_SLOTS_X + k * RAIL_SLOT_W, y, state, focus == cc)


# The menu's pages, in tab order, and their tabs' labels and x (2026-12-12, #39)
MENU = ('info', 'cv')
MENU_TABS = (('sys', 2), ('cv', 24))
MENU_TAB_H = 10            # px: a tab's height, down to the header rule


def draw_tabs(fb, page, focused):
    """The menu's tab strip over the header rule. The page's tab is the inverse plate while
    the focus is on the tabs; with the focus inside the page it's a folder tab open into it."""
    for i in range(len(MENU)):
        label, x = MENU_TABS[i]
        w = text_width(label) + 6
        if MENU[i] != page:
            text(fb, label, x + 3, 1, MID)
        elif focused:
            fb.fill_rect(x, 0, w, MENU_TAB_H, HI)
            text(fb, label, x + 3, 1, BLACK)
        else:
            fb.hline(x, 0, w, MID)
            fb.vline(x, 0, MENU_TAB_H + 1, MID)
            fb.vline(x + w - 1, 0, MENU_TAB_H + 1, MID)
            fb.hline(x + 1, MENU_TAB_H, w - 2, BLACK)    # open into the page
            text(fb, label, x + 3, 1, HI)


def draw_info(fb, state):
    """The System page, in the CV page's grammar: under the tabs, CPU with its warning mark,
    each CV in by its jack (filled while on, empty and reading `off` while off), held notes
    and the tempo; the version in the footer."""
    fb.hline(0, CV_HEAD_RULE, W, RULE)
    cpu = state.get('cpu', 0)
    text(fb, 'cpu', 2, 14, MID)
    text_right(fb, '%d%%' % int(round(cpu * 100)), W - 2, 14, HI if cpu >= CPU_WARN else SOFT)
    meter(fb, 2, 24, W - 4, 5, cpu, CPU_WARN)
    for i in range(2):
        v = state.get('cv', (0, 0))[i]
        on = cv_inputs(state)[i]
        y = 36 + i * 18
        cv_jack(fb, 5, y, i, False, on)
        if on:
            text_right(fb, '%.2fv' % v, W - 2, y, SOFT)
        else:
            text_right(fb, 'off', W - 2, y, MID)
        meter(fb, 2, y + 10, W - 4, 3, max(0.0, min(1.0, v / 5.0)) if on else 0.0, None)
    text(fb, 'notes', 2, 74, MID)
    text_right(fb, 'pad %d  lead %d' % (state.get('pad_notes', 0), state.get('lead_notes', 0)), W - 2, 74, SOFT)
    text(fb, 'tempo', 2, 86, MID)
    text_right(fb, '%d bpm %s' % (state.get('bpm', 124), state.get('clock', 'int')),
               W - 2, 86, SOFT)
    fb.hline(0, CV_FOOT_RULE, W, RULE)
    text(fb, state.get('version', ''), 2, CV_FOOT_RULE + 5, MID)


# The CV page (option D, 2026-12-12): the targets hang under their part on tree lines, CV1 and
# CV2 are columns headed by jacks, and each cell draws where its target goes. A footer names the
# route under the cursor.
CV_HEAD_RULE = 10          # px: the rule under the title and the jacks
CV_CELL_CX = (79, 112)     # px: the CV1 and CV2 cells' centers (the target's MIDI value)
CV_CELL_HALF = 14          # px either side of a cell's center: +/-100 % of the target's range
CV_ROW_H = 12              # px: a target's row
CV_PART_H = 10             # px: a part's header row
CV_FOOT_RULE = 97          # px: the rule over the footer
CV_FOOT_AMT_R = 44         # px: the footer's amount, right-aligned here (after 'amt')
CV_FOOT_OFS_R = 89         # px: its offset (after 'ofs'); then '=' and what the route adds, at the right
ICONS[74] = ICONS[71]      # the lead's cutoff: the same low-pass slope as the pad's (2026-12-11)
CV_ICON = {'cutoff': ('@71', ICONS[71]), 'drift': ('@76', ICONS[76]), 'bright': ('@74', ICONS[74]),
           'echo': ('@75', ICONS[75]), 'grit': ('@77', ICONS[77]), 'reverb': ('@91', ICONS[91]),
           'chorus': ('@93', ICONS[93])}   # the same pictograms as the home screen's tags (#43)
CV_ICON_BITS = {t: (k, [[1 if ch == '#' else 0 for ch in row] for row in rows])
                for t, (k, rows) in CV_ICON.items()}


def signed(fb, v, right, y, col, scale=1):
    """A signed int (+5, -100; 0 plain), right-aligned at `right`, drawn without building a string."""
    if not v:
        text(fb, '0', right - 5 * scale, y, col, scale)
        return 5 * scale
    mag = -v if v < 0 else v
    w = (digit_count(mag) + 1) * 6 * scale - scale
    x = right - w
    text(fb, '-' if v < 0 else '+', x, y, col, scale)
    number(fb, mag, x + 6 * scale, y, col, scale)
    return w


def cv_jack(fb, cx, y, j, lit, on=True, cursor=False):
    """An input's jack in the column head and its number: a filled circle while the input is
    on, an empty one while it's off (#48). On the inverse plate under the cursor (the jack is
    its input's switch)."""
    if cursor:
        fb.fill_rect(cx - 5, y - 1, 18, 9, HI)
        col = BLACK
    else:
        col = HI if lit else MID
    fb.hline(cx - 1, y, 3, col)               # a 7 px circle
    fb.hline(cx - 1, y + 6, 3, col)
    fb.vline(cx - 3, y + 2, 3, col)
    fb.vline(cx + 3, y + 2, 3, col)
    for dx, dy in ((-2, 1), (2, 1), (-2, 5), (2, 5)):
        fb.pixel(cx + dx, y + dy, col)
    if on:
        fb.fill_rect(cx - 2, y + 2, 5, 3, col)
        fb.hline(cx - 1, y + 1, 3, col)
        fb.hline(cx - 1, y + 5, 3, col)
    text(fb, _DIGITS[j + 1], cx + 6, y, col)


def volts_right(fb, tenths, right, y, col):
    """A voltage in tenths of a volt (14: 1.4v, -43: -4.3v; from 10 V whole volts, -100: -10v),
    right-aligned at `right`, drawn a character at a time (no string per value)."""
    mag = -tenths if tenths < 0 else tenths
    x = right - text_width('v')
    text(fb, 'v', x, y, col)
    if mag >= 100:
        whole = (mag + 5) // 10
    else:
        x -= 6
        text(fb, _DIGITS[mag % 10], x, y, col)
        x -= text_width('.') + 1
        text(fb, '.', x, y, col)
        whole = mag // 10
    x -= digit_count(whole) * 6
    number(fb, whole, x, y, col)
    if tenths < 0:
        text(fb, '-', x - 6, y, col)


def cv_tenths(v):
    """Volts to the tenths the CV page shows."""
    return int(v * 10 + (0.5 if v >= 0 else -0.5))


def cv_adds(amount, offset, tenths):
    """What a route adds to its target, in % of its range, at the shown voltage: amount x
    volts / 5 V + offset (the sketch's CV_FULL_SCALE_V)."""
    v = offset * 50 + amount * tenths     # in 1/50 %
    return (v + 25) // 50 if v >= 0 else -((25 - v) // 50)


def cv_span(fb, x0, x1, y, amount, offset, volts, ink, thin):
    """Where a route puts its target, over x0..x1 (+/-100 % of its range, the MIDI value in the
    middle): a thin line from the middle to the offset, a thick span over what 0-5 V adds,
    and a tick where `volts` puts it now (none with `volts` None: the input is off). An offset
    alone is a block at the offset."""
    cx = (x0 + x1) // 2
    half = (x1 - x0) // 2
    a = cx + offset * half // CV_MAX_UI
    b = cx + (offset + amount) * half // CV_MAX_UI
    a = x0 if a < x0 else x1 if a > x1 else a
    b = x0 if b < x0 else x1 if b > x1 else b
    if offset:
        fb.hline(cx if cx < a else a, y + 3, (a - cx if a > cx else cx - a) + 1, thin)
    if amount:
        lo, hi = (a, b) if a < b else (b, a)
        fb.fill_rect(lo, y + 2, hi - lo + 1, 3, ink)
        if volts is not None:
            n = cx + int((offset + amount * volts / 5.0) * half / CV_MAX_UI)
            fb.vline(x0 if n < x0 else x1 if n > x1 else n, y, 7, ink)
    else:
        fb.fill_rect(a - 1, y + 1, 3, 5, ink)
    return a, b


def draw_cv(fb, state, cell, editing, top=0):
    """The CV page: each part a header, its targets on tree lines under it (pictogram and
    word), by CV1 and CV2. CV_VISIBLE rows from row `top` show, a part's header over the
    first of its rows on screen, with a scroll bar on the left edge. The cursor's cell is the
    inverse plate; its row's word and its column's jack light up; the footer names the route
    with its amount and offset, and while its input is on, the input's voltage and what the
    route adds at it. The jacks are their inputs' switches (cells -2 and -1): an input that's
    off is dimmed, its column too. Under an open cell only the jacks show. With `cell` None (the
    menu's focus on the tabs) nothing has the cursor and the footer is empty. The menu's tabs
    go over the header's left (draw_tabs)."""
    on_in = cv_inputs(state)
    jack = cell + CV_JACK_CELLS if cell is not None and cell < 0 else -1
    cur_row, cur_col = (cell // 2, cell % 2) if cell is not None and cell >= 0 else (-1, -1)
    for j in range(2):
        cv_jack(fb, CV_CELL_CX[j] - 3, 1, j, j == cur_col, on_in[j], j == jack)
    fb.hline(0, CV_HEAD_RULE, W, RULE)
    if editing:
        return                 # under an open cell's box: the title and the jacks only
    cv = state.get('cv', (0.0, 0.0))
    rows = len(CV_ROWS)
    end = top + CV_VISIBLE if top + CV_VISIBLE < rows else rows
    if rows > CV_VISIBLE:      # the scroll bar, on the left edge
        span = CV_FOOT_RULE - CV_HEAD_RULE - 4
        fb.vline(0, CV_HEAD_RULE + 2 + span * top // rows, span * CV_VISIBLE // rows, MID)
    y = CV_HEAD_RULE + 3
    for i in range(top, end):
        target, part, word = CV_ROWS[i]
        first = i == top or CV_ROWS[i - 1][1] != part
        last = i == end - 1 or CV_ROWS[i + 1][1] != part
        if first:
            if i > top:
                y += 1
            text(fb, part, 2, y, MID)
            px = 2 + text_width(part) + 3
            fb.hline(px, y + 3, CV_CELL_CX[0] - CV_CELL_HALF - 4 - px, RULE)
            y += CV_PART_H
        on_row = i == cur_row
        fb.vline(4, y - 3, 7 if last else CV_ROW_H, RULE)      # the tree
        fb.hline(5, y + 3, 3, RULE)
        key, bits = CV_ICON_BITS[target]
        bitmap(fb, key, bits, 10, y, HI if on_row else SOFT)
        text(fb, word, 22, y, HI if on_row else SOFT)
        r = cv_route(state, target)
        for j in range(2):
            cx = CV_CELL_CX[j]
            x0, x1 = cx - CV_CELL_HALF, cx + CV_CELL_HALF
            on = on_row and j == cur_col
            if on:
                fb.fill_rect(x0 - 1, y - 2, x1 - x0 + 3, 11, HI)
            amount, offset = r[2 * j], r[2 * j + 1]
            if amount or offset:
                fb.pixel(cx, y + 6, BLACK if on else MID if on_in[j] else RULE)
                if on:
                    ink, thin = BLACK, BLACK
                else:
                    ink, thin = (SOFT, MID) if on_in[j] else (RULE, RULE)
                cv_span(fb, x0, x1, y, amount, offset, cv[j] if on_in[j] else None, ink, thin)
            else:
                fb.pixel(cx, y + 3, BLACK if on else RULE)
        y += CV_ROW_H
    fb.hline(0, CV_FOOT_RULE, W, RULE)
    fy = CV_FOOT_RULE + 5
    if jack >= 0:              # a jack: its input, on or off, and its voltage while on
        text(fb, 'cv1' if jack == 0 else 'cv2', 2, fy, HI)
        text(fb, 'on' if on_in[jack] else 'off', 22, fy, HI if on_in[jack] else MID)
        if on_in[jack]:
            volts_right(fb, cv_tenths(cv[jack]), W - 2, fy, SOFT)
        return
    if cur_row < 0:
        return
    target, part, word = CV_ROWS[cur_row]
    r = cv_route(state, target)
    text(fb, 'cv1' if cur_col == 0 else 'cv2', 2, fy, HI)
    text(fb, '>', 22, fy, MID)
    text(fb, part, 32, fy, HI)
    text(fb, word, 32 + text_width(part) + 6, fy, HI)
    amount, offset = r[2 * cur_col], r[2 * cur_col + 1]
    text(fb, 'amt', 2, fy + 13, MID)
    signed(fb, amount, CV_FOOT_AMT_R, fy + 13, SOFT)
    text(fb, 'ofs', CV_FOOT_AMT_R + 5, fy + 13, MID)
    signed(fb, offset, CV_FOOT_OFS_R, fy + 13, SOFT)
    if on_in[cur_col]:         # the input's voltage, and what the route adds at it
        tenths = cv_tenths(cv[cur_col])
        volts_right(fb, tenths, W - 2, fy, SOFT)
        text(fb, '=', CV_FOOT_OFS_R + 4, fy + 13, MID)
        signed(fb, cv_adds(amount, offset, tenths), W - 2, fy + 13, HI)
    else:
        text_right(fb, 'off', W - 2, fy, MID)


def cv_modal(fb, row, j, r, field, volts):
    """An open CV cell: the route on the title strip (CV1 > PAD CUTOFF), its amount and
    offset (the field the knob sets lit), and the span it sweeps, large, 0 V and 5 V marked."""
    target, part, word = row
    x, y, w, h = modal_box(fb)
    text(fb, 'cv1' if j == 0 else 'cv2', x + 6, y + 5, BLACK)
    text(fb, '>', x + 26, y + 5, BLACK)
    right = x + w - 6
    text_right(fb, word, right, y + 5, BLACK)
    text_right(fb, part, right - text_width(word) - 6, y + 5, BLACK)
    for f in range(2):
        v = r[2 * j + f]
        fy = y + 20 + f * 12
        on = f == field
        if on:
            fb.fill_rect(x + 4, fy - 2, w - 8, 11, DIM)
        col = HI if on else MID
        text(fb, CV_FIELDS[f], x + 8, fy, col)
        text(fb, '%', x + w - 13, fy, col)
        signed(fb, v, x + w - 15, fy, col)
    x0, x1 = x + 10, x + w - 11
    cx = (x0 + x1) // 2
    sy = y + h - 26
    fb.hline(x0, sy + 3, x1 - x0 + 1, RULE)
    fb.vline(x0, sy + 1, 5, RULE)
    fb.vline(x1, sy + 1, 5, RULE)
    fb.vline(cx, sy - 3, 2, MID)              # the MIDI value, above the span
    a, b = cv_span(fb, x0, x1, sy, r[2 * j], r[2 * j + 1], volts, HI, SOFT)
    if r[2 * j]:
        text(fb, '0v', a - 5, sy + 11, MID)
        text(fb, '5v', b - 5, sy + 11, MID)


def meter(fb, x, y, w, h, frac, warn):
    """A segmented bar; segments past `warn` (a fraction) light brighter, with a tick at `warn`."""
    segs = w // 4
    lit = int(frac * segs + 0.5)
    for s in range(segs):
        sx = x + s * 4
        if s < lit:
            col = HI if warn is not None and s >= warn * segs else SOFT
            fb.fill_rect(sx, y, 3, h, col)
        else:
            fb.fill_rect(sx, y, 3, h, RULE)
    if warn is not None:
        fb.vline(x + int(warn * segs) * 4 - 1, y - 2, h + 4, MID)


def saver_band(now, k=0):
    """Screensaver band k's top row."""
    strips = H // SAVER_BAND_ROWS
    return (now // SAVER_BAND_MS * SAVER_BAND_STEP + k * SAVER_BAND_GAP) % strips * SAVER_BAND_ROWS


def draw_saver(fb, now):
    """The screensaver: black, and the bands' stars where `now` puts them (on a cleared fb)."""
    lap = now % (W * 1000)        # 128 s: every star is back where it started (whole px/s speeds)
    for k in range(len(SAVER_BANDS)):          # and lap * speed stays a small int (no allocation)
        _draw_band(fb, SAVER_BANDS[k], saver_band(now, k), lap)


def _draw_band(fb, stars, top, lap):
    for x, row, col, speed, cross in stars:
        sx, sy = (x - lap * speed // 1000) % W, top + row
        fb.pixel(sx, sy, col)
        if cross:
            fb.pixel((sx - 1) % W, sy, MID)
            fb.pixel((sx + 1) % W, sy, MID)
            fb.pixel(sx, sy - 1, MID)
            fb.pixel(sx, sy + 1, MID)


def draw_splash(fb, version, phase=0.0):
    """The boot screen: name, a wave, the version."""
    fb.fill(BLACK)
    for x in range(W):
        y = 72 + int(10 * math.sin(x / 9.0 + phase) * math.sin(x / 41.0 + 0.4))
        fb.vline(x, y, 128 - y, RULE)
        fb.pixel(x, y, MID)
    text_center(fb, 'AMY', W // 2, 20, HI, 3, shadow=RULE)
    text_center(fb, 'BOARD', W // 2, 45, SOFT, 2, shadow=RULE)
    text_center(fb, version, W // 2, 110, MID)


# ---- Warm-up: every cached picture, made ahead of time ----
# Making a sprite the first time it's drawn is slow on the board (a first 2x name took
# 1.7 s, smoothing its glyphs). The sketch asks for warm_jobs() at boot and runs a few
# with warm() on each timer call until they're done, so a first browse, readout or CPU
# warning on stage finds its sprites ready.

WARM_HOPS, WARM_SMOOTH, WARM_TEXT, WARM_CRITTER, WARM_DUNES, WARM_HAZE, WARM_DIM, WARM_LABEL = range(8)


def warm_jobs(pad_bank, lead_bank, version=''):
    """The jobs for warm(), soonest needed first: the hop table, each 2x glyph's smoothing,
    a sprite for every fixed string in every look the panel draws it in (and the glyphs
    its changing values are drawn from), the creature's looks, the dunes, the space's haze
    and the dimmed screen's buffer. A list of small tuples, made once."""
    texts = []

    def add(s, col, scale=1, shadow=-1):
        job = (WARM_TEXT, s, col, scale, shadow)
        if job not in texts:
            texts.append(job)

    def digits(col, scale=1):
        for d in _DIGITS:
            add(d, col, scale)
    # the header: tempo, its source, CPU (plain, high, and the blinking plate)
    digits(HI)
    add('BPM', MID)
    add('EXT', BLACK)
    add('INT', SOFT)
    for col in (SOFT, HI, BLACK):
        add('CPU', col)
        digits(col)
    # the rail's names (unfocused, on the focus plate), each patch browsed, and now under a
    # browse
    for bank in (pad_bank, lead_bank):
        for name in bank:
            for col in (SOFT, BLACK):
                add(name, col)
            add(name, HI, 2, RULE)
            add(name, MID)
    add('space', SOFT)
    add('now', MID)
    add('<', SOFT, 2)
    add('>', SOFT, 2)
    digits(HI, 3)                        # a macro edit's value, and bright's sign
    add('+', HI, 3)
    add('-', HI, 3)
    for s in ('pad', 'lead'):
        add(s, BLACK)                    # the modal's title strip
    for cc in PAD_MACROS + LEAD_MACROS + SPACE_MACROS:
        add('cc%d' % cc, BLACK)
    for w in WORDS.values():
        add(w, BLACK)                    # the modal's title strip
        add(w, HI)                       # a rail row's name while its macro has the focus
    for part, bank in (('pad', pad_bank), ('lead', lead_bank)):
        for i in range(len(bank)):
            add(slot_tag(part, i), BLACK)
    # the system page
    for label, x in MENU_TABS:                       # the menu's tabs: plain, focused, open
        for col in (MID, BLACK, HI):
            add(label, col)
    add(version, MID)
    for s in ('cpu', 'notes', 'tempo'):
        add(s, MID)
    for col in (HI, SOFT):
        digits(col)
        add('%', col)
    # the CV page (title, jacks, part headers, rows, footer) and an open cell
    for t, col in (('pad', MID), ('lead', MID), ('>', MID), ('amt', MID),
                   ('ofs', MID), ('cv1', HI), ('cv2', HI), ('pad', HI), ('lead', HI), ('0v', MID),
                   ('5v', MID), ('cv1', BLACK), ('cv2', BLACK), ('>', BLACK), ('pad', BLACK),
                   ('lead', BLACK), ('space', MID), ('space', HI), ('space', BLACK)):
        add(t, col)
    for t, col in (('on', HI), ('off', MID), ('=', MID), ('1', RULE), ('2', RULE), ('1', BLACK),
                   ('2', BLACK)):     # the jacks' switches (#48)
        add(t, col)
    for row in CV_ROWS:
        for col in (SOFT, HI, BLACK):
            add(row[2], col)
    for col in (HI, MID, SOFT):
        digits(col)
        add('+', col)
        add('-', col)
    for col in (HI, MID):
        add('%', col)
        for t in CV_FIELDS:
            add(t, col)
    for ch in '.-vpadlebmoxint':
        add(ch, SOFT)
    smooth = []
    for job in texts:
        if job[3] == 2:
            for ch in job[1]:
                if (WARM_SMOOTH, ch) not in smooth:
                    smooth.append((WARM_SMOOTH, ch))
    critters = []
    for col in (HI, SOFT, MID):          # the creature: its grays at each bright, spikes, eyes
        for spikes in range(5):
            for awake in (True, False):
                critters.append((WARM_CRITTER, col, spikes, awake))
    for col in range(RULE, SOFT + 1):    # its ghosts
        if (WARM_CRITTER, col, 0, True) not in critters:
            critters.append((WARM_CRITTER, col, 0, True))
    labels = label_warm_jobs()
    for key, bits in CV_ICON_BITS.values():          # the CV page's pictograms, at rest and lit
        for col in (SOFT, HI):
            labels.append((WARM_LABEL, key, bits, col, 1))
    return ([(WARM_HOPS,)] + smooth + texts + labels + critters
            + [(WARM_DUNES, i) for i in range(len(DUNES))] + [(WARM_HAZE,), (WARM_DIM,)])


def warm(job):
    """Do one job from warm_jobs(). Sprite jobs need MAKE_SPRITE (they're skipped without)."""
    kind = job[0]
    if kind == WARM_HOPS:
        if not _HOPS:
            _HOPS.extend([_hop(t) for t in range(HOP_MS)])
    elif kind == WARM_SMOOTH:
        _smooth_glyph(job[1])
    elif MAKE_SPRITE is None:
        return
    elif kind == WARM_TEXT:
        _, s, col, scale, shadow = job
        style = _style(col, scale, shadow)
        cache = _sprites.get(style)
        if cache is None:
            cache = _sprites[style] = {}
        if s not in cache:
            cache[s] = _new_sprite(s, col, scale, shadow)
    elif kind == WARM_CRITTER:
        _critter_sprite(job[1], job[2], job[3])
    elif kind == WARM_DUNES:
        _dune_sprite(job[1])
    elif kind == WARM_HAZE:
        _haze_sprite(HAZE_WARM_STEPS)
    elif kind == WARM_DIM:
        _dim_buffers()
    elif kind == WARM_LABEL:
        _bitmap_sprite(job[1], job[2], job[3], job[4])


def clear_caches():
    """Forget every sprite (tests switch MAKE_SPRITE between runs)."""
    _sprites.clear()
    _made[0] = 0
    _dunes.clear()
    _critters.clear()
    _rays.clear()
    _haze[0], _haze[1] = None, -1
    _dim[0] = _dim[1] = _dim[2] = None
    _parts.clear()

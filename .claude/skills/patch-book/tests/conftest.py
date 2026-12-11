"""Fixtures: a miniature repo (sketch + docs) and a canvas that records text placement."""
import datetime
import textwrap

import pytest
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from patchbook import book as book_mod

MINI_SKETCH = textwrap.dedent('''\
    # AMYboard sketch v9.9: a fixture that follows the patch book's contract.
    import amy
    import amyboard

    PAD_SOUND = 'warm'
    LEAD_SOUND = 'zap'
    CV_FILTER_CENTER_V = 2.5

    PADS = {
        # Warm: a test pad,
        # over two lines.
        'warm': dict(cutoff_hz=800, lfo_hz=0.1),
        'cold': dict(cutoff_hz=300, lfo_hz=0.05),
    }
    LEADS = {
        'zap': dict(cutoff_hz=1200),
    }


    def pad_messages(p):
        msgs = [dict(synth=1, num_voices=0), dict(synth=1, num_voices=6, oscs_per_voice=4, bus=0),
                dict(synth=1, osc=2, wave=amy.SINE, freq=p['lfo_hz']),
                dict(synth=1, osc=3, wave=amy.SINE, freq=0.05)]
        for osc, sign in ((0, 1), (1, -1)):
            msgs.append(dict(synth=1, osc=osc, wave=amy.SAW_DOWN,
                             unison=[3, 0.01, -0.01 + 0.005 * osc, 1, 2, 1.0],
                             amp={'const': 0.7, 'vel': 0.2},
                             bp0='1000,1,2000,0.8,3000,0', bp1='2000,1,4000,0.6,3000,0',
                             resonance=1.4))
            msgs.append(dict(synth=1, osc=osc, filter_freq={
                'const': p['cutoff_hz'] / 2 ** 2, 'eg1': 1.5, 'mod0': sign * 0.3, 'ext0': 0.8}))
            msgs.append(dict(synth=1, osc=osc, pan={'const': 0.5 - sign * 0.4, 'mod1': sign * 0.2}))
        msgs += [dict(synth=1, synth_level=1.0), dict(bus=0, chorus='0.5,,0.2,0.5'),
                 dict(bus=0, reverb='0.5,0.9,0.4'), dict(bus=0, eq='2,0,-1'), dict(bus=0, echo='0')]
        return msgs


    def lead_messages(p):
        msgs = [dict(synth=2, num_voices=0), dict(synth=2, num_voices=1, oscs_per_voice=3, bus=1),
                dict(synth=2, osc=2, wave=amy.SINE, freq=5.0)]
        for osc in (0, 1):
            msgs.append(dict(synth=2, osc=osc, wave=amy.SAW_DOWN, pan=0.1 + 0.8 * osc,
                             unison=[2, 0.01, -0.005 + 0.005 * osc, 1, 1, 0.0],
                             amp={'const': 0.7, 'vel': 0.25},
                             bp0='5,1,300,0.8,250,0', bp1='0,1,300,0.4,250,0',
                             filter_freq={'const': p['cutoff_hz'], 'eg1': 3.0},
                             freq={'mod0': 0.004}, dist_clip=1, dist_drive=1.5))
        msgs += [dict(synth=2, portamento=40), dict(synth=2, synth_level=0.9),
                 dict(bus=1, chorus='0'), dict(bus=1, echo='0.3,375,600,0.4,0.2'),
                 dict(bus=1, reverb='0.2,0.7,0.5')]
        return msgs


    def boot_messages(pad=PAD_SOUND, lead=LEAD_SOUND):
        return pad_messages(PADS[pad]) + lead_messages(LEADS[lead])


    for m in boot_messages():
        amy.send(**m)
    amyboard.restart_sketch  # firmware attributes resolve to stubs


    def loop(tick):
        pass
    ''')

PATCHES_MD = textwrap.dedent('''\
    # Patch bank

    The bank and the ideas.

    ## In the bank

    | Part | PC | Name | Voice | Aiming at | Character |
    |---|---|---|---|---|---|
    | Pad | 0 | **Warm** | unison | [Lane 8](sound.md) | Saws. |
    | Pad | 1 | **Cold** | unison | Afterlife | Darker → slower. |
    | Lead | 0 | **Zap** | unison | General | Saw lead. |

    ## Ideas

    | Part | Name | Aiming at | Recipe |
    |---|---|---|---|
    | Pad | **Glass** | Leger | Triangles, very wide, octave and fifth layers, a gentle high-pass. |
    | Chord stab | **Drone** | Dub techno | Minor 7th from unison groups. |
    ''')

CONTROL_MD = textwrap.dedent('''\
    # Control map

    ## MIDI and CV

    | Input | Target | Range / behavior |
    |---|---|---|
    | MIDI ch 1 notes | Pad | 6 voices |
    | CV1 (0–5 V) | Pad cutoff | 0.8 oct/V |

    ## Front panel

    | Input | Target | Range |
    |---|---|---|
    | Turn | Focus | later |
    ''')


@pytest.fixture
def mini_repo(tmp_path):
    (tmp_path / 'sketch.py').write_text(MINI_SKETCH)
    docs = tmp_path / 'docs'
    docs.mkdir()
    (docs / 'patches.md').write_text(PATCHES_MD)
    (docs / 'control-map.md').write_text(CONTROL_MD)
    return tmp_path


def fake_git(root):
    return 'abc1234', True


@pytest.fixture
def mini_book(mini_repo):
    return book_mod.collect(mini_repo, today=datetime.date(2026, 12, 1), git=fake_git)


class RecordingCanvas(canvas.Canvas):
    """A Canvas that also records where each string lands, in page coordinates.

    Translations (as stamps use) are tracked; small rotations are ignored.
    """
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.strings = []   # (page, x0, x1, y, text, font, size)
        self._offsets = [(0.0, 0.0)]
        self.page_no = 1

    def translate(self, dx, dy):
        ox, oy = self._offsets[-1]
        self._offsets[-1] = (ox + dx, oy + dy)
        super().translate(dx, dy)

    def saveState(self):
        self._offsets.append(self._offsets[-1])
        super().saveState()

    def restoreState(self):
        self._offsets.pop()
        super().restoreState()

    def showPage(self):
        self.page_no += 1
        super().showPage()

    def _record(self, x, y, s, anchor):
        w = stringWidth(s, self._fontname, self._fontsize)
        x0 = {'left': x, 'center': x - w / 2, 'right': x - w}[anchor]
        ox, oy = self._offsets[-1]
        self.strings.append((self.page_no, x0 + ox, x0 + w + ox, y + oy, s, self._fontname, self._fontsize))

    def drawString(self, x, y, s, *a, **k):
        self._record(x, y, s, 'left')
        return super().drawString(x, y, s, *a, **k)

    def drawCentredString(self, x, y, s, *a, **k):
        self._record(x, y, s, 'center')
        return super().drawCentredString(x, y, s, *a, **k)

    def drawRightString(self, x, y, s, *a, **k):
        self._record(x, y, s, 'right')
        return super().drawRightString(x, y, s, *a, **k)

    def words(self, page=None):
        return [s for p, *_rest, s, _f, _z in self.strings if page in (None, p)]

    def text_on(self, page):
        """Concatenated text of one page (letter-spaced legends come out one char at a time)."""
        return ''.join(s for p, _x0, _x1, _y, s, _f, _z in self.strings if p == page)


@pytest.fixture
def recording_canvas(tmp_path):
    from patchbook.theme import PAGE_H, PAGE_W
    return RecordingCanvas(str(tmp_path / 'scratch.pdf'), pagesize=(PAGE_W, PAGE_H))


def outside(strings, x, y, w, h, tol=0.5):
    """Strings whose box (x0..x1, baseline y to y + size*0.75) leaves the rectangle."""
    bad = []
    for page, x0, x1, sy, s, _font, size in strings:
        if (x0 < x - tol or x1 > x + w + tol or sy < y - tol
                or sy + size * 0.75 > y + h + tol):
            bad.append((s, round(x0, 1), round(x1, 1), round(sy, 1)))
    return bad


@pytest.fixture(name='outside')
def outside_fixture():
    return outside


@pytest.fixture
def recording_canvas_class():
    return RecordingCanvas

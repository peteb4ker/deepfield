"""Layout checks: render onto a canvas that records every string, and make sure
text stays inside its panel, card or page, including for extreme patches."""
import dataclasses

import pytest

from patchbook import pages, panels
from patchbook.model import Patch
from patchbook.theme import PAGE_H, PAGE_W

BOX = (30, 40, 236, 200)  # about the size of a module on a patch page
TAB = 8                   # the title tab straddles the module's top border on purpose

PAD = Patch(kind='pad', key='warm', name='Warm', voices=6,
            unison=[[6, 0.01, -0.01, 1, 2, 1.0], [6, 0.01, -0.005, 1, 2, 1.0]],
            pans=[(0.15, 0.3), (0.85, -0.3)], amp_env='1400,1,2500,0.85,2800,0',
            filt_env='2800,1,4000,0.7,2800,0', cutoff=900, cutoff_0v=225, ext0=0.8, eg1=2,
            lfo_oct=0.45, resonance=1.2, lfos={2: 0.1, 3: 0.09}, vel_sens=0.2,
            fx={'chorus': '0.7,,0.25,0.7', 'reverb': '0.45,0.9,0.25', 'eq': '0,1,3', 'echo': '0'})
LEAD = Patch(kind='lead', key='zap', name='Zap', voices=1, glide=60,
             unison=[[2, 0.01, -0.005], [2, 0.01, 0]], pans=[(0.1, 0), (0.9, 0)],
             amp_env='8,1,400,0.8,300,0', filt_env='0,1,600,0.35,400,0', cutoff=350, cutoff_0v=350,
             eg1=3.5, resonance=1.8, vibrato=0.004, lfos={2: 5.2}, drive=2.0, bus=1, vel_sens=0.25,
             fx={'chorus': '0', 'echo': '0.25,362,600,0.4,0.3', 'reverb': '0.2,0.7,0.5'})
PAIR = Patch(kind='lead', key='sirens', name='Sirens', voices=1, voice='pair',
             unison=[[1, 0, 35 / 1200], [1, 0, -35 / 1200]], pans=[(0.5, 0), (0.5, 0)],
             amp_env='8,1,220,0.45,150,0', filt_env='0,1,200,0.3,150,0', cutoff=500, cutoff_0v=500,
             eg1=0.5, lfos={3: 2.5}, detune_cents=35, drive=0.6, drive_vel=3.0, bus=1, vel_sens=0.25,
             fx={'chorus': '0', 'echo': '0.35,362,600,0.5,0.4', 'reverb': '0.3,0.85,0.5', 'eq': '4,3,3'})
EXTREMES = {
    'bare': Patch(kind='pad', key='bare', name='Bare'),
    'huge chord': dataclasses.replace(PAD, unison=[[16, 0.003, -0.025, 1, 4, 3 / 12, 7 / 12, 10 / 12]] * 2),
    'very bright': dataclasses.replace(PAD, cutoff=12000, cutoff_0v=3000, eg1=4, lfo_oct=2, resonance=8),
    'very dark': dataclasses.replace(PAD, cutoff=40, cutoff_0v=10, eg1=0, lfo_oct=0),
    'slow drift': dataclasses.replace(PAD, lfos={2: 0.01, 3: 0.013}),
    'no envelopes': dataclasses.replace(PAD, amp_env='', filt_env=''),
    'long envelopes': dataclasses.replace(PAD, amp_env='10000,1,0,1,15000,0'),
    'all effects max': dataclasses.replace(PAD, fx={'chorus': '1,,9.5,1', 'reverb': '1,1,0',
                                                    'echo': '1,2000,2000,1,1', 'eq': '15,-15,15'}),
    'no fx strings': dataclasses.replace(LEAD, fx={}),
    'still lead': dataclasses.replace(LEAD, lfos={}, glide=0, drive=0),
    'wild pair': dataclasses.replace(PAIR, detune_cents=100, unison=[[1, 0, 1 / 12], [1, 0, -1 / 12]],
                                     lfos={3: 20}, drive=16, drive_vel=0),
    'slow pair, no drive': dataclasses.replace(PAIR, lfos={3: 0.05}, drive=0),
}


def drawers():
    return [d for row in panels.PANEL_LAYOUT for d in row]


@pytest.mark.parametrize('draw', drawers(), ids=lambda d: d.__name__)
@pytest.mark.parametrize('patch', [PAD, LEAD, PAIR, *EXTREMES.values()],
                         ids=['pad', 'lead', 'pair', *EXTREMES])
def test_panel_text_stays_in_its_box(recording_canvas, outside, draw, patch):
    draw(recording_canvas, *BOX, patch)
    assert recording_canvas.strings, 'every module at least draws its title'
    x, y, w, h = BOX
    assert outside(recording_canvas.strings, x, y, w, h + TAB) == []


def test_panels_say_what_they_show(recording_canvas):
    for draw in drawers():
        draw(recording_canvas, *BOX, PAD)
    text = ' '.join(recording_canvas.words())
    for snippet in ('12 saws per voice', '6 voices', 'width 0.70', 'cutoff 900 Hz', 'res 1.2',
                    'drift ±0.45 oct', 'attack 1400 ms', 'release 2800 ms', 'filter drift 0.10 Hz',
                    'pan drift 0.09 Hz', 'vel sens 0.20', '+1', '+3', 'CV1 0-5 V'):
        assert snippet in text, snippet


def test_lead_panels(recording_canvas):
    for draw in drawers():
        draw(recording_canvas, *BOX, LEAD)
    text = ' '.join(recording_canvas.words())
    for snippet in ('4 saws per voice', '1 voice ', 'vibrato 5.2 Hz', '±4.8 cents', 'glide 60 ms',
                    'drive 2.0 (soft clip)', '362 ms', 'key track 0.5'):
        assert snippet in text, snippet


def test_pair_panels(recording_canvas):
    for draw in drawers():
        draw(recording_canvas, *BOX, PAIR)
    text = ' '.join(recording_canvas.words())
    for snippet in ('2 saws per voice', 'mono chain', 'detune LFO 2.5 Hz', '±35 cents, opposed',
                    'drive 0.6 -> 4.8 with velocity', '+4', '800 ms'):
        assert snippet in text, snippet
    assert 'vibrato' not in text and 'glide' not in text


def test_static_patch_says_so(recording_canvas):
    panels.draw_movement(recording_canvas, *BOX, EXTREMES['bare'])
    assert 'static' in recording_canvas.words()


def test_panel_grid_fills_the_page_without_overlap():
    rows = pages.panel_grid()
    boxes = [b for row in rows for b in row]
    assert len(boxes) == 6
    for x, y, w, h in boxes:
        assert x >= 0 and x + w <= PAGE_W and y >= 30 and y + h <= PAGE_H - 130
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
                    or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])


def test_cards_stay_above_the_footer():
    for i in range(pages.MAX_CARDS):
        x, y, w, h = pages.card_box(i)
        assert y > 30 and x + w <= PAGE_W - 29


def page_strings(canvas):
    return [s for s in canvas.strings]


def test_whole_book_text_stays_on_the_page(mini_book, recording_canvas_class, outside, tmp_path):
    from patchbook.render import render
    holder = {}

    def make(*a, **k):
        holder['c'] = recording_canvas_class(*a, **k)
        return holder['c']

    render(mini_book, tmp_path / 'b.pdf', canvas_class=make)
    assert outside(holder['c'].strings, 0, 0, PAGE_W, PAGE_H) == []


def test_drawing_board_cards_hold_their_text(mini_book, recording_canvas, outside):
    long = 'Pulse unison with PWM: each side swept by an LFO in opposite directions. ' * 6
    ideas = [dict(kind=k, pc=str(i), name='Idea %d' % i, refs='Someone', recipe=long)
             for i, k in enumerate(['pad', 'lead', 'stab'] * 4)]   # more than fit
    pages.drawing_board(recording_canvas, ideas, 6, mini_book.info, False)
    names = [s for s in recording_canvas.words() if s.startswith('Idea')]
    assert names == ['Idea %d' % i for i in range(pages.MAX_CARDS)]
    for i in range(pages.MAX_CARDS):
        box = pages.card_box(i)
        mine = [s for s in recording_canvas.strings if box[0] <= s[1] < box[0] + box[2]
                and box[1] <= s[3] <= box[1] + box[3]]
        assert mine and outside(mine, *box) == []


def test_controls_page_stays_inside_its_panel(mini_book, recording_canvas):
    controls = [['CC %d' % n, 'Target %d' % n, 'A long range that wraps ' * 20] for n in range(40)]
    pages.controls_page(recording_canvas, controls, 7, mini_book.info, False)
    body = [s for s in recording_canvas.strings if s[3] > 22]   # above the footer rule
    assert min(s[3] for s in body) >= pages.CONTROLS_BOTTOM
    assert max(s[1] for s in body) < pages.PAGE_W - pages.M

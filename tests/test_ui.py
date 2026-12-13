"""The front panel (ui.py) and its glue in sketch_parts/panel.py, off the board: a fake OLED
framebuffer and a fake encoder stand in for the hardware."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import ui
from bench.loader import load
from bench.oled import FakeDisplay, FakeEncoder, FakeFrameBuffer

ROOT = Path(__file__).resolve().parents[1]
SK = load(ROOT / 'sketch.py')
PADS, LEADS = list(SK.PAD_BANK), list(SK.LEAD_BANK)


def state(**kw):
    s = dict(pad='abyss', lead='hook', ccs={}, pad_notes=2, lead_notes=0, cpu=0.5,
             midi_flash=False, pad_cutoff=400.0, pad_q=1.5, lead_cutoff=700.0, lead_q=1.0,
             cv=(2.5, 1.41), cv_inputs=(True, True), version='V0.9', bpm=124, stab='dub',
             stab_notes=0)
    s.update(kw)
    return s


def panel():
    return ui.Panel(SK.PAD_BANK, SK.LEAD_BANK)


def test_compiles_with_micropython_cross_compiler(tmp_path):
    exe = Path(sys.executable).with_name('mpy-cross')
    if not exe.exists():
        pytest.skip('mpy-cross not installed (uv sync --dev)')
    result = subprocess.run([str(exe), '-o', str(tmp_path / 'ui.mpy'), str(ROOT / 'ui.py')],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# ---- Text ----

def test_every_character_the_panel_draws_has_a_glyph():
    used = set(''.join(PADS + LEADS).upper()) | set('PADLEACPUSYTMVHOGBRK0123456789%.<>')
    assert used <= set(ui.FONT)


@pytest.mark.parametrize('name', PADS + LEADS)
def test_patch_names_fit_the_big_font_with_browse_arrows(name):
    assert ui.text_width(name.upper(), 2) <= ui.W - 2 * 12


def test_smoothed_glyphs_stay_in_their_2x_cell():
    for ch in ui.FONT:
        for x, y, _ in ui._smooth_glyph(ch):
            assert 0 <= x < 10 and 0 <= y < 14


def test_text_draws_pixels_in_its_colour():
    fb = FakeFrameBuffer()
    ui.text(fb, 'A', 0, 0, ui.HI)
    assert set(np.unique(fb.px)) == {0, ui.HI}


# ---- Controller ----

def test_turn_moves_the_focus_around_and_wraps():
    p = panel()
    seen = []
    for _ in range(len(ui.FOCUS)):
        seen.append(p.focus)
        assert p.turn(1, state(), 0) == []
    assert seen == ['pad', 71, 76, 'lead', 74, 77, 93, 75, 91]   # the rail, row by row (#43)
    assert p.focus == 'pad'
    p.turn(-1, state(), 0)
    assert p.focus == 91


def test_on_a_chord_stab_76_stays_on_the_loop_as_length():
    p = panel()
    dub = state(pad_voice='chord')
    p.turn(2, dub, 0)
    assert p.focus == 76
    assert ui.macro_key(76, dub) == ui.LENGTH and ui.macro_key(76, state()) == 76
    assert ui.WORDS[ui.LENGTH] == 'length'


def test_browsing_a_patch_loads_only_on_press():
    p = panel()
    p.turn(ui.FOCUS.index('lead'), state(), 0)
    assert p.press(state(), 0) == []            # start browsing at the playing patch
    assert p.browse == LEADS.index('hook')
    assert p.turn(1, state(), 0) == []          # browse: nothing loads yet
    assert p.press(state(), 0) == [('load', 'lead', LEADS[(LEADS.index('hook') + 1) % len(LEADS)])]
    assert not p.editing


def test_hold_cancels_a_browse():
    p = panel()
    p.press(state(), 0)
    p.turn(1, state(), 0)
    assert p.hold(state(), 0) == []
    assert not p.editing and p.page == 'home'


def test_a_macro_edit_sends_ccs_live_and_clamps():
    p = panel()
    p.turn(ui.FOCUS.index(74), state(), 0)
    p.press(state(), 0)
    assert p.turn(1, state(), 0) == [('cc', 74, 65)]          # from 64, as designed
    assert p.turn(2, state(ccs={74: 126}), 0) == [('cc', 74, 127)]
    assert p.turn(-1, state(ccs={74: 0}), 5000) == [('cc', 74, 0)]
    assert p.press(state(), 0) == []


def test_unipolar_macros_start_from_zero():
    assert ui.macro_value(state(), 75) == 0 and ui.macro_value(state(), 77) == 0
    assert ui.macro_value(state(), 74) == 64 and ui.macro_value(state(), 76) == 64
    assert ui.macro_value(state(ccs={77: 9}), 77) == 9


def test_hold_opens_the_system_tab_and_press_returns():
    p = panel()
    p.hold(state(), 0)
    assert p.page == 'info'
    assert p.turn(-1, state(), 0) == [] and p.focus == 'pad' and p.page == 'info'
    p.press(state(), 0)
    assert p.page == 'home'


def test_a_forgotten_edit_closes():
    p = panel()
    p.press(state(), 0)
    p.dirty = False
    assert not p.tick(ui.EDIT_TIMEOUT_MS - 1) and p.editing
    assert p.tick(ui.EDIT_TIMEOUT_MS + 1) and not p.editing


def test_led_colours():
    p = panel()
    assert p.led(state(), 0) == (0, 40, 50)                 # pad: teal
    p.turn(ui.FOCUS.index(76), state(), 0)
    assert p.led(state(), 0) == (0, 40, 50)                 # drift is the pad's: teal
    p.turn(1, state(), 0)
    assert p.led(state(), 0) == (60, 30, 0)                 # lead: amber
    p.turn(ui.FOCUS.index(75) - ui.FOCUS.index('lead'), state(), 0)
    assert p.led(state(), 0) == (0, 10, 60)                 # the space's echo: cold blue
    p.turn(ui.FOCUS.index('lead') - ui.FOCUS.index(75), state(), 0)
    assert p.led(state(cpu=0.9), 0) == (120, 0, 0)          # CPU warning
    p.press(state(), 0)
    p.turn(1, state(), 0)
    p.press(state(), 0)                                     # a load
    assert p.led(state(), 100) == ui.LED_LOAD
    later = ui.LED_PART_MS + 1000
    assert p.led(state(), later) == (0, 0, 0)               # knob idle: dark, no beat pulse
    assert p.led(state(cpu=0.9), later) == ui.LED_WARN       # warnings still show


def test_the_led_shows_the_part_only_while_the_knob_is_in_use():
    p = panel()
    p.turn(ui.FOCUS.index('lead'), state(), 0)
    assert p.led(state(), ui.LED_PART_MS - 1) == (60, 30, 0)
    assert p.led(state(), ui.LED_PART_MS + 1) == (0, 0, 0)


# ---- The CV page ----

def test_the_menu_tabs_turn_between_system_and_cv():
    p = panel()
    p.hold(state(), 0)
    assert (p.page, p.cv_in) == ('info', False)              # the menu opens on SYS
    assert p.turn(1, state(), 0) == [] and (p.page, p.cv_in) == ('cv', False)
    p.turn(5, state(), 0)
    assert p.page == 'cv'                                    # the last tab stops it
    p.turn(-1, state(), 0)
    assert p.page == 'info'
    p.turn(-3, state(), 0)
    assert p.page == 'info'


def test_press_goes_in_a_level_and_hold_goes_home():
    p = panel()
    st = state(cv_routing={'cutoff': [20, 0, 0, 0]})
    p.hold(st, 0)
    p.turn(1, st, 0)
    p.press(st, 0)
    assert (p.page, p.cv_in, p.editing) == ('cv', True, False)          # into the cells
    p.turn(3, st, 0)
    assert p.cv_cell == 3 and p.page == 'cv'                            # turn moves the cursor
    p.press(st, 0)
    assert p.editing                                                     # a cell opens
    p.hold(st, 0)
    assert (p.page, p.cv_in, p.editing) == ('cv', True, False)          # the cell closes
    p.hold(st, 0)
    assert (p.page, p.cv_in) == ('home', False)                         # one more hold: home
    p.hold(st, 0)
    assert (p.page, p.cv_in) == ('info', False)                         # SYS, not the last tab
    p.turn(1, st, 0)
    p.press(st, 0)
    assert p.cv_cell == 3                                                # the cursor where it was left


def test_the_cv_cursor_runs_from_the_cv1_jack_to_the_last_cell():
    p = cv_page(cell=0)
    p.turn(-1, state(), 0)
    assert (p.page, p.cv_in, p.cv_cell) == ('cv', True, -1)          # the CV2 jack
    p.turn(-5, state(), 0)
    assert (p.cv_cell, p.cv_top) == (-2, 0)                          # the CV1 jack, the list at its top
    p.turn(50, state(), 0)
    assert p.cv_cell == ui.CV_CELLS - 1


def test_a_cv_cell_sets_amount_then_offset_in_steps():
    p = cv_page(cell=3)                                      # drift, CV2
    st = state(cv_routing={'drift': [0, 0, 10, -20]})
    p.press(st, 0)
    assert p.editing and p.cv_field == 0
    assert p.turn(1, st, 0) == [('cv', 'drift', 2, 15)]
    assert p.turn(-1, st, 1000) == [('cv', 'drift', 2, 5)]
    p.press(st, 2000)
    assert p.cv_field == 1
    assert p.turn(1, st, 3000) == [('cv', 'drift', 3, -15)]
    p.press(st, 4000)
    assert not p.editing and p.page == 'cv'


def test_a_cv_amount_stops_at_100_percent():
    p = cv_page(cell=0, editing=True)
    assert p.turn(30, state(cv_routing={'cutoff': [95, 0, 0, 0]}), 0) == [('cv', 'cutoff', 0, 100)]
    assert p.turn(-30, state(cv_routing={'cutoff': [-95, 0, 0, 0]}), 500) == [('cv', 'cutoff', 0, -100)]


def test_a_fast_turn_takes_bigger_cv_steps():
    p = cv_page(cell=0, editing=True)
    st = state()
    p.turn(1, st, 0)
    p.turn(1, st, 10)
    p.turn(1, st, 20)
    assert p.turn(1, st, 30)[0][3] == 2 * ui.CV_STEP_UI


def test_one_hold_goes_home_from_the_cv_cells_and_the_tabs():
    st = state()
    p = cv_page(cell=5)
    p.cv_in = True
    assert p.hold(st, 0) == [] and (p.page, p.cv_in, p.editing) == ('home', False, False)
    p.hold(st, 0)                                            # home: open the menu, on SYS
    p.turn(1, st, 0)                                         # the CV tab
    assert (p.page, p.cv_in) == ('cv', False)
    p.hold(st, 0)
    assert p.page == 'home'
    p.hold(st, 0)
    p.turn(1, st, 0)
    p.press(st, 0)
    assert p.cv_in and p.cv_cell == 5                        # back in, the cursor where it was left


def test_hold_puts_an_open_cv_cell_back():
    p = cv_page(cell=1)
    p.press(state(cv_routing={'cutoff': [0, 0, 40, 10]}), 0)
    moved = state(cv_routing={'cutoff': [0, 0, 70, -5]})
    assert p.hold(moved, 0) == [('cv', 'cutoff', 2, 40), ('cv', 'cutoff', 3, 10)]
    assert not p.editing and p.page == 'cv'
    p.press(moved, 0)
    assert p.hold(moved, 0) == []                            # nothing changed since it opened


def test_a_forgotten_cv_cell_closes():
    p = cv_page(cell=0)
    p.press(state(), 0)
    p.tick(ui.EDIT_TIMEOUT_MS + 1)
    assert not p.editing and p.page == 'cv'


def test_the_cv_page_lists_the_sketchs_targets_and_ranges():
    assert tuple(t for t, _, _ in ui.CV_ROWS) == SK.CV_TARGETS
    assert (ui.CV_MAX_UI, ui.CV_STEP_UI) == (SK.CV_PCT_MAX, SK.CV_PCT_STEP)
    assert {t for t, part, _ in ui.CV_ROWS if part == 'pad'} == {'cutoff', 'drift'}


def test_the_cv_page_groups_its_rows_pad_lead_space():
    parts = [part for _, part, _ in ui.CV_ROWS]
    assert parts == sorted(parts, key=('pad', 'lead', 'space').index)
    assert {t for t, part, _ in ui.CV_ROWS if part == 'space'} == {'echo', 'reverb', 'chorus'}


def test_the_cv_page_scrolls_with_the_cursor():
    p = cv_page()
    for _ in range(ui.CV_CELLS - 1):
        p.turn(1, state(), 0)
        row = p.cv_cell // 2
        assert p.cv_top <= row < p.cv_top + ui.CV_VISIBLE
    assert p.cv_cell == ui.CV_CELLS - 1 and p.cv_top == len(ui.CV_ROWS) - ui.CV_VISIBLE
    fb = FakeFrameBuffer()
    p.draw(fb, state(cv_routing=ROUTED), 0)
    x = ui.CV_CELL_CX[1] - ui.CV_CELL_HALF - 1
    lit = [y for y in range(ui.CV_HEAD_RULE + 1, ui.CV_FOOT_RULE) if fb.px[y, x] == ui.HI]
    assert lit, 'the last row is on screen, under the cursor'
    for _ in range(ui.CV_CELLS - 1):
        p.turn(-1, state(), 0)
    assert (p.cv_cell, p.cv_top) == (0, 0)


def test_a_dub_load_does_not_close_an_open_cv_cell():
    p = cv_page(cell=2, editing=True)                       # drift, which Dub doesn't have
    p.draw(FakeFrameBuffer(), state(pad='dub', pad_voice='chord'), 0)
    assert p.editing and p.page == 'cv'


def cv_rows_y(top=0):
    """Each CV row on screen's top, by row, as draw_cv lays them out from row `top`."""
    ys, y = {}, ui.CV_HEAD_RULE + 3
    for i in range(top, min(top + ui.CV_VISIBLE, len(ui.CV_ROWS))):
        part = ui.CV_ROWS[i][1]
        if i == top or ui.CV_ROWS[i - 1][1] != part:
            y += (1 if i > top else 0) + ui.CV_PART_H
        ys[i] = y
        y += ui.CV_ROW_H
    return ys


def cv_row(target):
    return [t for t, _, _ in ui.CV_ROWS].index(target)


def test_the_cv_cursor_is_the_inverse_plate():
    fb = FakeFrameBuffer()
    cv_page(cell=4).draw(fb, state(cv_routing=ROUTED), 0)          # bright, CV1
    y = cv_rows_y()[2]
    left = ui.CV_CELL_CX[0] - ui.CV_CELL_HALF
    assert fb.px[y - 2, left] == ui.HI
    assert fb.px[y - 2, ui.CV_CELL_CX[1] - ui.CV_CELL_HALF] == ui.BLACK
    for top in range(len(ui.CV_ROWS) - ui.CV_VISIBLE + 1):        # the rows clear the footer
        assert max(cv_rows_y(top).values()) + 9 < ui.CV_FOOT_RULE


def cell_px(fb, row, j, top=0):
    y = cv_rows_y(top)[row]
    cx = ui.CV_CELL_CX[j]
    return fb.px[y:y + 7, cx - ui.CV_CELL_HALF:cx + ui.CV_CELL_HALF + 1]


def test_a_cell_draws_where_its_route_puts_the_target():
    fb = FakeFrameBuffer()
    st = state(cv_routing={'echo': [100, -50, 0, 0], 'grit': [0, 0, 0, 40]}, cv=(5.0, 0.0))
    p = cv_page(cell=0)
    p.cv_top = top = len(ui.CV_ROWS) - ui.CV_VISIBLE
    p.draw(fb, st, 0)
    echo = cell_px(fb, cv_row('echo'), 0, top)
    half = ui.CV_CELL_HALF
    lit = np.nonzero((echo[3] >= ui.SOFT))[0]
    assert lit.min() == half - half // 2 and lit.max() == half + half // 2    # -50 % .. +50 %
    assert (echo[:, half + half // 2] >= ui.SOFT).all()                       # the live tick at 5 V
    grit = cell_px(fb, cv_row('grit'), 1, top)                                                # an offset alone: a block
    assert (grit[2:5, half + (40 * half) // 100] == ui.SOFT).all()
    assert (cell_px(fb, cv_row('reverb'), 0, top) > ui.RULE).sum() == 0                          # nothing routed: a dim dot


def test_the_cursor_lights_its_row_and_jack_and_the_footer_names_the_route():
    a, b = FakeFrameBuffer(), FakeFrameBuffer()
    cv_page(cell=0).draw(a, state(), 0)
    cv_page(cell=3).draw(b, state(), 0)
    jack = lambda fb, j: fb.px[1:8, ui.CV_CELL_CX[j] - 6:ui.CV_CELL_CX[j] + 1].max()
    assert (jack(a, 0), jack(a, 1)) == (ui.HI, ui.MID)
    assert (jack(b, 0), jack(b, 1)) == (ui.MID, ui.HI)
    words = lambda fb, row: fb.px[cv_rows_y()[row]:cv_rows_y()[row] + 7, 22:60].max()
    assert (words(a, 0), words(a, 1)) == (ui.HI, ui.SOFT)
    assert (a.px[ui.CV_FOOT_RULE + 1:] != b.px[ui.CV_FOOT_RULE + 1:]).any()


def test_the_cv_page_redraws_as_cv_moves(rigged):
    sk, enc, disp = rigged
    sk.routing['cutoff'] = [100, 0, 0, 0]
    volts = [1.0, 0.0]
    sk.amyboard.cv_in = lambda channel=0: volts[channel]
    sk.rig[0].panel.page = 'cv'
    sk.rig[0].panel.cv_in = True
    read_and_service(sk, 0)
    first = disp.shows
    volts[0] = 3.0
    for t in range(100, 100 + sk.PANEL_REDRAW_TICKS):
        read_and_service(sk, t)
    assert disp.shows == first + 1


def test_pressing_a_jack_turns_its_input_on_or_off():
    p = cv_page(cell=-2)
    assert p.press(state(cv_inputs=(False, True)), 0) == [('cv_input', 0, True)]
    p.cv_cell = -1
    assert p.press(state(cv_inputs=(False, True)), 0) == [('cv_input', 1, False)]
    assert not p.editing


def test_an_input_thats_off_is_dimmed_with_its_column():
    st = state(cv_routing={'cutoff': [100, -50, 100, -50]}, cv=(5.0, 0.0), cv_inputs=(False, True))
    fb = FakeFrameBuffer()
    cv_page(cell=7).draw(fb, st, 0)               # the cursor on another row, in CV2's column
    center = lambda j: fb.px[4, ui.CV_CELL_CX[j] - 3]
    ring = lambda j: fb.px[1, ui.CV_CELL_CX[j] - 3]
    assert (ring(0), center(0)) == (ui.MID, ui.BLACK)         # off: an empty circle
    assert (ring(1), center(1)) == (ui.HI, ui.HI)             # on: a filled one (lit: the cursor's column)
    off, on = cell_px(fb, 0, 0), cell_px(fb, 0, 1)
    assert off.max() == ui.RULE                               # the route, dimmed, and no live tick
    assert on.max() == ui.SOFT and (on[:, :] >= ui.SOFT).all(axis=0).any()   # CV2: the tick


def test_a_jack_under_the_cursor_is_a_plate_and_the_footer_says_on_or_off():
    a, b = FakeFrameBuffer(), FakeFrameBuffer()
    cv_page(cell=-2).draw(a, state(cv_inputs=(True, False)), 0)
    cv_page(cell=-2).draw(b, state(cv_inputs=(False, False)), 0)
    cx = ui.CV_CELL_CX[0] - 3
    assert (a.px[0:8, cx - 5:cx + 13] != ui.BLACK).mean() > 0.5
    foot = lambda fb: fb.px[ui.CV_FOOT_RULE + 1:]
    assert (foot(a) != foot(b)).any()
    assert foot(b)[:, 90:].max() == ui.BLACK        # off: no voltage


def test_the_footer_shows_the_inputs_voltage_and_what_the_route_adds():
    st = state(cv_routing={'cutoff': [100, -50, 0, 0]}, cv=(1.41, 0.0))
    fb, off = FakeFrameBuffer(), FakeFrameBuffer()
    cv_page(cell=0).draw(fb, st, 0)
    cv_page(cell=0).draw(off, dict(st, cv_inputs=(False, True)), 0)
    fy = ui.CV_FOOT_RULE + 5
    want = FakeFrameBuffer()
    ui.text_right(want, '1.4v', ui.W - 2, fy, ui.SOFT)
    ui.signed(want, -22, ui.W - 2, fy + 13, ui.HI)               # 100 % x 1.4 V / 5 V - 50 %
    region = (slice(fy, fy + 22), slice(100, ui.W))
    assert (fb.px[region] == want.px[region]).all()
    assert (off.px[fy + 13:fy + 22, ui.CV_FOOT_OFS_R + 2:] == ui.BLACK).all()   # off: nothing added


@pytest.mark.parametrize('volts', [0.0, 1.41, 0.04, -0.06, 6.3, -4.32, -10.0, 9.99])
def test_volts_draw_to_a_tenth_without_building_strings(volts):
    a, b = FakeFrameBuffer(), FakeFrameBuffer()
    t = ui.cv_tenths(volts)
    ui.volts_right(a, t, 120, 5, ui.SOFT)
    ui.text_right(b, ('%.1fv' % (t / 10)) if abs(t) < 100 else '%dv' % round(t / 10), 120, 5, ui.SOFT)
    assert (a.px == b.px).all()


def test_what_a_route_adds_rounds_to_a_whole_percent():
    assert ui.cv_adds(100, 0, 14) == 28
    assert ui.cv_adds(100, -50, 14) == -22
    assert ui.cv_adds(-35, 20, 43) == -10            # -30.1 + 20
    assert ui.cv_adds(5, 0, -5) == -1                # -0.5 rounds away from zero
    assert ui.cv_adds(-100, -100, 100) == -300


def test_the_footer_fits_the_widest_values():
    widest = 4 * 6 - 1                               # '+100', '-300'
    assert ui.CV_FOOT_AMT_R - widest > 2 + ui.text_width('amt')
    assert ui.CV_FOOT_OFS_R - widest > ui.CV_FOOT_AMT_R + 5 + ui.text_width('ofs')
    assert ui.W - 2 - widest > ui.CV_FOOT_OFS_R + 4 + ui.text_width('=')
    volts = max(ui.text_width(s) for s in ('-9.9v', '-10v'))
    for target, part, word in ui.CV_ROWS:
        assert 32 + ui.text_width(part) + 6 + ui.text_width(word) < ui.W - 2 - volts


def test_the_led_shows_the_cv_cells_part():
    p = cv_page(cell=0)
    p.last_input = 0
    assert p.led(state(), 1) == ui.LED_PAD
    p.cv_cell = 4
    assert p.led(state(), 1) == ui.LED_LEAD


# ---- Drawing ----

ROUTED = {'cutoff': [100, -50, 0, 0], 'drift': [0, 0, -35, 20], 'echo': [5, 0, 0, -100], 'grit': [0, 100, 0, 0]}


def cv_page(cell=0, editing=False, field=0):
    p = panel()
    p.page, p.cv_in, p.cv_cell, p.editing, p.cv_field = 'cv', True, cell, editing, field
    return p


def every_screen():
    for pad in PADS:
        for lead in LEADS:
            yield 'home', panel(), state(pad=pad, lead=lead)
    p = panel(); p.press(state(), 0); p.turn(1, state(), 0)
    yield 'browse pad', p, state()
    p = panel()
    for _ in range(5):
        p.turn(1, state(), 0)
    p.press(state(), 0)
    yield 'edit grit', p, state(ccs={74: 0, 75: 127, 76: 127, 77: 50})
    p = panel(); p.hold(state(), 0)
    yield 'info', p, state(cpu=0.95, cv=(6.3, -1.0))
    yield 'cv page', cv_page(), state(cv_routing=ROUTED)
    p = panel(); p.hold(state(), 0); p.turn(1, state(), 0)
    yield 'cv tab', p, state(cv_routing=ROUTED)
    yield 'cv page, nothing routed', cv_page(), state()
    yield 'cv cell open', cv_page(cell=3, editing=True, field=1), state(cv_routing=ROUTED)
    yield 'extremes', panel(), state(pad_cutoff=20.0, lead_cutoff=20000.0, pad_notes=9, lead_notes=3)


@pytest.mark.parametrize('name,p,st', list(every_screen()), ids=lambda v: v if isinstance(v, str) else '')
def test_every_screen_draws_inside_the_display(name, p, st):
    fb = FakeFrameBuffer()
    p.draw(fb, st, 0)
    assert fb.px.max() == ui.HI and not p.dirty


def saver(now, **kw):
    fb = FakeFrameBuffer()
    panel().draw(fb, state(**kw), now)
    return fb


def test_the_saver_starts_after_a_minute():
    assert ui.SAVER_MS == 60 * 1000                        # decided 2026-12-10
    p = panel()
    assert not p.asleep(ui.SAVER_MS) and p.asleep(ui.SAVER_MS + 1)


def test_the_saver_is_dark_but_for_a_few_stars():
    asleep = saver(ui.SAVER_MS + 1)
    lit = asleep.px[asleep.px > 0]
    assert 0 < len(lit) <= 24 and lit.max() == ui.HI


def test_the_saver_lights_only_two_screen_strips(sk):
    """The sketch sends whole 8-row strips that changed: two bands, each in one strip, cost
    two strips (1 KB) a frame, not the whole screen."""
    assert ui.SAVER_BAND_ROWS == sk.SHOW_STRIP_ROWS and len(ui.SAVER_BANDS) == 2
    for t in range(ui.SAVER_MS + 1, ui.SAVER_MS + 1 + 20 * ui.SAVER_BAND_MS, 3001):
        ys = np.nonzero(saver(t).px)[0]
        assert len(set((ys // ui.SAVER_BAND_ROWS).tolist())) == 2, t


def test_the_stars_drift_left():
    t = ui.SAVER_MS + 1
    a, b = saver(t), saver(t + 1000)
    x, row, col, speed, cross = ui.SAVER_BANDS[0][0]
    top = ui.saver_band(t)
    xa = (x - (t % 128000) * speed // 1000) % ui.W
    assert a.px[top + row, xa] == col and b.px[top + row, (xa - speed) % ui.W] == col


def test_the_band_visits_every_strip():
    """Burn-in: each minute the band moves to another strip, all 16 in turn."""
    minutes = [ui.SAVER_MS + 1 + m * ui.SAVER_BAND_MS for m in range(ui.H // ui.SAVER_BAND_ROWS)]
    for k in range(len(ui.SAVER_BANDS)):
        assert {ui.saver_band(t, k) for t in minutes} == set(range(0, ui.H, ui.SAVER_BAND_ROWS))
    assert all(ui.saver_band(t, 0) != ui.saver_band(t, 1) for t in minutes)


def test_the_saver_redraws_only_for_its_stars():
    """Asleep, the signature is the star frame alone: the dunes and creature don't redraw it,
    and nothing counts as animating (no fast redraws)."""
    p = panel()
    st = state(lead_notes=1, lead_note_ms=ui.SAVER_MS)
    t = ui.SAVER_MS + 1
    s1, s2 = p.signature(st, t), p.signature(st, t + ui.SAVER_FRAME_MS)
    assert s1[0] >= 0 and s1[1:] == s2[1:] and s1[0] != s2[0]
    assert not p.animating(st, t)


def test_the_first_touch_only_wakes_the_saver():
    p = panel()
    asleep = ui.SAVER_MS + 1
    assert p.saver_frame(asleep) >= 0
    assert p.turn(1, state(), asleep) == [] and p.focus == 'pad'
    assert p.saver_frame(asleep) == -1
    p2 = panel()
    assert p2.press(state(), asleep) == [] and not p2.editing
    p3 = panel()
    assert p3.hold(state(), asleep) == [] and p3.page == 'home'


# ---- The UX audit's fixes (2026-12-09) ----

def test_pressing_on_the_playing_patch_only_closes_the_browse():
    p = panel()
    p.press(state(), 0)                                   # browse the pad (focus at boot)
    assert p.press(state(), 10) == [] and not p.editing   # no reload: held notes survive
    p.press(state(), 20)
    p.turn(len(PADS), state(), 30)                        # wraps all the way round
    assert p.press(state(), 40) == []


def test_hold_puts_a_macro_back_where_the_edit_began():
    p = panel()
    p.turn(ui.FOCUS.index(75), state(), 0)                # echo
    p.press(state(ccs={75: 20}), 10)
    p.turn(5, state(ccs={75: 20}), 20)
    assert p.hold(state(ccs={75: 40}), 30) == [('cc', 75, 20)] and not p.editing
    p.press(state(ccs={75: 20}), 40)
    assert p.hold(state(ccs={75: 20}), 50) == []          # nothing changed: nothing to send


def test_slow_turns_step_by_one_and_a_spin_sweeps_fast():
    p = panel()
    p.turn(ui.FOCUS.index(75), state(), 0)
    p.press(state(), 0)
    assert p.turn(1, state(ccs={75: 10}), 1000) == [('cc', 75, 11)]
    assert p.turn(1, state(ccs={75: 11}), 1500) == [('cc', 75, 12)]
    value, detents, now = 0, 0, 2000
    while value < 127:                                    # a hard spin: 3 detents per poll
        value = p.turn(3, state(ccs={75: value}), now)[0][2]
        detents += 3
        now += 66
    assert detents <= 24


def test_focus_on_76_stays_when_a_program_change_loads_dub():
    p = panel()
    p.turn(ui.FOCUS.index(76), state(), 0)
    dub = state(pad='dub', pad_voice='chord')
    p.draw(FakeFrameBuffer(), dub, 10)
    assert p.focus == 76                                  # drift's stop is length's on a stab


def header(p, st, now=0):
    fb = FakeFrameBuffer()
    p.draw(fb, st, now)
    return fb.px[0:9, :]


def test_an_open_edit_leaves_the_header_alone():
    """2026-12-10: no PRESS/HOLD hint bar; a click sets the value."""
    p = panel()
    p.press(state(), 0)
    assert p.editing and (header(p, state()) == ui.HI).mean() < 0.2   # browsing: dimmed, no bar
    p.press(state(), 0)
    p.turn(4, state(), 0)
    p.press(state(), 0)
    assert p.editing and (header(p, state()) == ui.HI).mean() < 0.2   # editing echo: dimmed, no bar


def test_the_home_screen_shows_no_cpu_but_the_led_still_warns():
    """2026-12-10: the CPU on the main screen is a distraction and costs redraws."""
    p = panel()
    calm = header(p, state(cpu=0.2))
    for cpu in (0.5, 0.75, 0.9, 1.27):
        for now in (0, ui.BLINK_MS):
            assert (header(p, state(cpu=cpu), now) == calm).all()
    assert p.led(state(cpu=0.9), 0) == ui.LED_WARN and p.led(state(cpu=0.9), ui.BLINK_MS) == (0, 0, 0)


def test_the_header_shows_the_tempo_and_its_source():
    p = panel()
    ext, own = header(p, state(clock='ext')), header(p, state(clock='int'))
    assert (ext != own).any()
    assert (ext == ui.HI).sum() > (own == ui.HI).sum()    # EXT is a plate, INT plain text


def test_the_screen_draws_no_text_below_mid_gray():
    """Text that means something is at least gray 8; lower grays are only rules and fills."""
    import inspect
    src = inspect.getsource(ui)
    import re
    assert not re.search(r"text(_right|_center)?\(fb, [^\n]*, (DIM|RULE)[,)]", src)


def test_stars_thin_as_cv1_closes_the_pad_filter():
    def stars(fc):
        fb = FakeFrameBuffer()
        panel().draw(fb, state(pad_cutoff=fc, pad_notes=0), 0)
        return int((fb.px[ui.SCENE_TOP:ui.HAZE_BOTTOM, :90] >= ui.MID).sum())
    assert stars(150) < stars(800) < stars(6000)


def test_a_moon_for_each_held_pad_note():
    moons = lambda n: int((home(pad_notes=n, pad_cutoff=100.0).px[ui.SCENE_TOP:ui.SCENE_TOP + 14, 70:] == ui.HI).sum())
    assert moons(0) < moons(1) < moons(3)


@pytest.mark.parametrize('name,p,st', list(every_screen())[-4:], ids=lambda v: v if isinstance(v, str) else '')
def test_sprite_text_draws_the_same_picture(name, p, st, monkeypatch):
    direct = FakeFrameBuffer()
    p.draw(direct, st, 0)
    monkeypatch.setattr(ui, 'MAKE_SPRITE', FakeFrameBuffer)
    ui.clear_caches()
    cached = FakeFrameBuffer()
    p.draw(cached, st, 0)
    assert ui._sprites                                   # the cache was used
    assert (cached.px == direct.px).all()
    ui.clear_caches()


def sprite_count():
    return sum(len(c) for c in ui._sprites.values())


def test_the_sprite_cache_stays_bounded(monkeypatch):
    """A changing value is drawn from glyph sprites: a hundred numbers make ten sprites."""
    monkeypatch.setattr(ui, 'MAKE_SPRITE', FakeFrameBuffer)
    ui.clear_caches()
    fb = FakeFrameBuffer()
    for i in range(100):
        ui.text(fb, '%d' % i, 0, 0, ui.HI)
    assert sprite_count() == 10
    ui.clear_caches()


def test_splash_draws():
    fb = FakeFrameBuffer()
    ui.draw_splash(fb, 'V0.9')
    assert fb.px.max() == ui.HI


# ---- Glue in sketch_parts/panel.py ----

@pytest.fixture
def rigged(fresh):
    fresh.amyboard.PRESS, fresh.amyboard.HELD = 'press', 'held'
    enc, disp = FakeEncoder(), FakeDisplay()
    fresh.rig[0] = fresh.PanelRig(disp, enc, 0)
    fresh.rig[0].splash_until = 0                 # skip the boot screen's hold
    fresh.cv_inputs[:] = [True, True]             # both inputs patched in (#48)
    fresh.amy.sent.clear()
    return fresh, enc, disp


def test_the_splash_stays_up_before_the_first_draw(rigged):
    sk, enc, disp = rigged
    sk.rig[0].splash_until = ui.SPLASH_MS
    sk.rig[0].service(0, 0)
    assert disp.shows == 0
    sk.rig[0].service(0, ui.SPLASH_MS)
    assert disp.shows == 1


def test_the_knob_loads_a_patch_like_a_program_change(rigged):
    sk, enc, disp = rigged
    sk.ccs[74] = 30
    enc.pos = ui.FOCUS.index('lead')              # focus LEAD
    sk.rig[0].service(0, 0)
    enc.events = [(0, 'press')]                   # browse
    sk.rig[0].service(6, 10)
    enc.pos = ui.FOCUS.index('lead') + 1          # next lead after Hook: Sirens
    sk.rig[0].service(12, 20)
    sk.amy.sent.clear()
    enc.events = [(0, 'press')]                   # load
    sk.rig[0].service(18, 30)
    assert sk.playing['lead'] == 'sirens'
    assert sk.amy.sent == (sk.lead_messages(sk.LEADS['sirens']) + sk.space_messages()
                           + sk.cc_messages(74, 30, sk.playing))


def test_the_knob_sets_a_macro_like_a_cc(rigged):
    sk, enc, disp = rigged
    enc.pos = 5                                   # grit
    sk.rig[0].service(0, 0)
    enc.events = [(0, 'press')]
    sk.rig[0].service(6, 10)
    enc.pos = 8                                   # 3 detents in one poll: a step of 2
    sk.rig[0].service(12, 20)
    assert sk.ccs == {77: 3 * 2}
    assert sk.amy.sent == sk.cc_messages(77, 6, sk.playing)


def test_the_screen_redraws_on_input_and_not_when_nothing_changed(rigged):
    sk, enc, disp = rigged
    sk.rig[0].service(0, 0)
    first = disp.shows
    assert first == 1
    for t in range(1, 9):
        sk.rig[0].service(0, t)                   # same everything
    assert disp.shows == first
    enc.pos = 1
    sk.rig[0].service(0, 100)
    assert disp.shows == first + 1


def read_and_service(sk, t):
    """One timer call's CV read (the sketch's service() does it), then the panel's."""
    sk.read_cv()
    sk.rig[0].service(0, t)


def test_cv_noise_does_not_redraw_the_home_screen(rigged):
    sk, enc, disp = rigged
    sk.routing['cutoff'] = [100, 0, 0, 0]          # CV1 into the pad cutoff
    volts = [1.00, 0.30]
    sk.amyboard.cv_in = lambda channel=0: volts[channel]
    sk.amy.render_load = lambda: 0.5
    read_and_service(sk, 0)
    first = disp.shows
    for t in range(1, 40):                       # a few mV of wobble on both CV ins
        volts[0] = 1.00 + (0.004 if t % 2 else -0.004)
        volts[1] = 0.30 + (0.004 if t % 3 else -0.004)
        read_and_service(sk, t)
    assert disp.shows == first
    volts[0] = 3.0                                # CV1 opens the pad filter: more stars
    for t in range(100, 100 + sk.PANEL_REDRAW_TICKS):
        read_and_service(sk, t)
    assert disp.shows == first + 1


def test_an_open_edit_holds_the_animation_and_moving_the_focus_does_not(rigged):
    """2026-12-10: animation while moving between items; an edit is a modal that holds
    it, so dialling in a value is snappy."""
    sk, enc, disp = rigged
    p = sk.rig[0].panel
    sk.rig[0].service(0, 0)
    enc.pos = 1                                   # focus drift: moving between items
    sk.rig[0].service(0, 100)
    assert not p.editing
    sk.lead_note_ms[0] = 120                      # a lead note: the creature hops, and that redraws
    shows = disp.shows
    for t in range(166, 166 + 66 * 6, 66):
        sk.rig[0].service(0, t)
    assert disp.shows > shows
    enc.events = [(0, 'press')]                   # open drift's edit
    sk.rig[0].service(0, 1000)
    assert p.editing
    sk.lead_note_ms[0] = 1010                     # another hop, and the MIDI light...
    sk.last_midi_ms[0] = 1010
    shows = disp.shows
    for t in range(1066, 1066 + 66 * 10, 66):
        sk.rig[0].service(0, t)
    assert disp.shows == shows                    # ...don't redraw while the edit is open
    enc.pos = 2                                   # but each turn does, at once
    sk.rig[0].service(0, 2000)
    assert disp.shows == shows + 1


def test_an_edit_shows_a_still_picture():
    """2026-12-10: no animation while the knob is in use (the dunes, the hop, the moons): an
    edit's redraws show the picture as it was when the edit opened."""
    p = panel()
    st = state(lead_note_ms=5000, echo_ms=360, drift_phase=0.1, pad_drift_oct=0.4)
    p.turn(1, st, 5000)                                    # focus drift
    p.press(st, 5000)                                      # open its edit, mid-hop
    first = FakeFrameBuffer(); p.draw(first, st, 5000)
    st['drift_phase'] = 0.6                                # the dunes have moved on,
    st['pad_notes'], st['lead_notes'] = 5, 1               # a chord came in (moons), a lead note held (eyes)
    later = FakeFrameBuffer(); p.draw(later, st, 5150)     # and the hop with them
    assert (first.px == later.px).all()
    assert st['drift_phase'] == 0.6 and st['pad_notes'] == 5   # the state is left as it was
    p.press(st, 5200)                                      # done: the edit closes
    after = FakeFrameBuffer(); p.draw(after, st, 5200)
    assert (after.px != later.px).any()                    # and it moves again at once


def test_the_animation_frames_hold_only_while_editing():
    p = panel()
    st = state(lead_note_ms=0, echo_ms=360, echo_level=0.5, echo_feedback=0.5, drift_phase=0.1)
    p.turn(1, st, 0)                              # moving between items: frames count
    assert p.signature(st, 10) != p.signature(dict(st, drift_phase=0.6), 200)
    p.press(st, 0)                                # an edit open: they don't
    assert p.signature(st, 10) == p.signature(dict(st, drift_phase=0.6), 200)


def test_there_is_no_focus_bar_at_the_left_edge():
    """2026-12-10: the highlight is enough to show the focus."""
    edges = set()
    for focus in ui.FOCUS:                        # the left edge looks the same wherever the focus is
        p = panel(); p.focus = focus
        fb = FakeFrameBuffer(); p.draw(fb, state(), 0)
        edges.add(fb.px[ui.SCENE_TOP:, 0:1].tobytes())
    assert len(edges) == 1


def test_cpu_changes_do_not_redraw_the_home_screen(rigged):
    sk, enc, disp = rigged
    loads = [0.30]
    sk.amy.render_load = lambda: loads[0]
    sk.rig[0].service(0, 0)
    first = disp.shows
    for t in range(1, 40):
        loads[0] = 0.30 + 0.02 * t
        sk.rig[0].service(0, t)
    assert disp.shows == first


def test_cv_changes_redraw_the_info_page(rigged):
    sk, enc, disp = rigged
    volts = [1.00, 0.30]
    sk.amyboard.cv_in = lambda channel=0: volts[channel]
    sk.amy.render_load = lambda: 0.5
    sk.rig[0].panel.page = 'info'
    read_and_service(sk, 0)
    first = disp.shows
    volts[1] = 0.50                               # CV2 only shows on the info page
    for t in range(100, 100 + sk.PANEL_REDRAW_TICKS):
        read_and_service(sk, t)
    assert disp.shows == first + 1


def test_the_led_follows_the_focus(rigged):
    sk, enc, disp = rigged
    sk.rig[0].service(0, 0)
    enc.pos = ui.FOCUS.index('lead')
    sk.rig[0].service(0, 10)
    half = lambda c: tuple(int(v * sk.LED_LEVEL) for v in c)
    assert enc.lit == [half((0, 40, 50)), half((60, 30, 0))]


def test_the_sketch_tells_the_panel_where_the_tempo_comes_from(fresh):
    assert fresh.panel_state(0, 0)['clock'] == 'int'
    fresh.follow_tempo((136, 'ext'))
    fresh.follow_tempo((136, 'ext'))
    st = fresh.panel_state(0, 0)
    assert st['clock'] == 'ext' and st['bpm'] == 136

class FakeSSD1327:
    """The firmware's SSD1327 driver, as show_strips() uses it: records the window and bytes."""

    def __init__(self):
        self.width, self.col_addr, self.row_addr = 128, (0, 63), (0, 127)
        self.buffer = bytearray(64 * 128)
        self._shadow = bytearray(64 * 128)
        self._shadow_valid = True
        self.cmds, self.sent, self.full = [], [], 0

    def write_cmd(self, c):
        self.cmds.append(c)

    def write_data(self, data):
        self.sent.append((self.cmds[-2], self.cmds[-1], bytes(data)))

    def show(self, full=False):
        self.full += 1
        self._shadow[:] = self.buffer
        self._shadow_valid = True


class StripDisplay:
    _bg = False
    _last_bg_err = 0


def test_only_the_strips_that_changed_go_to_the_screen(fresh):
    hw = FakeSSD1327()
    fresh.show_strips(StripDisplay(), hw)
    assert hw.sent == [] and hw.full == 0                  # nothing changed, nothing sent
    hw.buffer[12 * 64 + 61] = 0xF0                          # the MIDI light (row 12)...
    hw.buffer[100 * 64 + 10] = 0x0F                         # ...and the creature (row 100)
    hw.buffer[103 * 64 + 10] = 0x0F
    fresh.show_strips(StripDisplay(), hw)
    assert [(a, b) for a, b, _ in hw.sent] == [(8, 15), (96, 103)]   # two strips, not rows 12-103
    assert hw.sent[0][2] == bytes(hw.buffer[8 * 64:16 * 64])
    assert hw._shadow == hw.buffer
    hw.sent.clear()
    hw.buffer[0:64 * 32] = b'\x11' * (64 * 32)               # a run of strips goes as one window
    fresh.show_strips(StripDisplay(), hw)
    assert [(a, b) for a, b, _ in hw.sent] == [(0, 31)]
    hw._shadow_valid = False                                # after a failed write: everything
    fresh.show_strips(StripDisplay(), hw)
    assert hw.full == 1


def test_a_failing_display_is_switched_off_and_the_knob_still_works(rigged):
    sk, enc, disp = rigged
    def boom(*a):
        raise OSError('i2c')
    disp.show = boom
    sk.rig[0].service(0, 0)
    assert sk.rig[0].fb is None
    enc.pos = 5
    sk.rig[0].service(0, 10)
    enc.events = [(0, 'press')]
    sk.rig[0].service(0, 20)
    enc.pos = 6
    sk.rig[0].service(0, 30)
    assert sk.ccs == {77: 1}


def test_a_failing_encoder_is_switched_off(rigged):
    sk, enc, disp = rigged
    def boom(*a):
        raise OSError('i2c')
    enc.read = boom
    sk.rig[0].service(0, 0)
    assert sk.rig[0].enc is None and disp.shows == 1


def test_loop_survives_a_panel_crash(fresh):
    class Broken:
        def service(self, tick, now):
            raise RuntimeError('boom')
    fresh.rig[0] = Broken()
    fresh.loop(0)                                 # must not raise


def test_notes_are_counted_per_part(fresh):
    fresh.on_midi(bytes([0x90, 60, 100]))
    fresh.on_midi(bytes([0x90, 64, 100]))
    fresh.on_midi(bytes([0x91, 72, 100]))
    fresh.on_midi(bytes([0x90, 60, 0]))           # note-on at velocity 0 = off
    assert fresh.held == {1: {64}, 2: {72}}
    fresh.on_midi(bytes([0x81, 72, 0]))
    fresh.on_midi(bytes([0xB0, 123, 0]))          # all notes off
    assert fresh.held == {1: set(), 2: set()}


def test_a_program_change_clears_that_parts_notes(fresh):
    fresh.on_midi(bytes([0x90, 60, 100]))
    fresh.on_midi(bytes([0x91, 72, 100]))
    fresh.on_midi(bytes([0xC0, 1]))
    assert fresh.held == {1: set(), 2: {72}}


def test_panel_state_reads_the_sounds(fresh):
    fresh.ccs[74] = 127
    st = fresh.panel_state(0, 0)
    assert st['lead_cutoff'] == pytest.approx(fresh.LEADS['hook']['cutoff_hz'] * 4)
    assert st['pad'] == 'abyss' and st['pad_q'] == fresh.PADS['abyss']['resonance']


def info_fb(**kw):
    p = panel(); p.hold(state(), 0)
    fb = FakeFrameBuffer()
    p.draw(fb, state(**kw), 0)
    return fb


def test_info_page_new_rows_stay_clear_of_the_rule():
    fb = info_fb(bpm=200, pad_notes=9, lead_notes=9, stab_notes=9, cv=(5.0, 5.0), cpu=1.0)
    foot = ui.CV_FOOT_RULE
    assert fb.px[95:foot, :].max() == 0                  # gap between tempo (its descenders) and the rule
    assert fb.px[foot, :].min() > 0                      # the rule is intact
    assert fb.px[86:93, :].max() > 0 and fb.px[74:81, :].max() > 0
    assert fb.px[67:74, :].max() == 0                    # clear of the CV2 meter (64-66)
    assert fb.px[83:86, :].max() == 0                    # under notes' descenders
    assert fb.px[ui.CV_HEAD_RULE, 60:].min() > 0         # the header rule, right of the tabs
    assert ui.text_width('pad 9  lead 9', 1) + ui.text_width('notes', 1) + 4 < 128
    assert ui.text_width('200 bpm ext', 1) + ui.text_width('tempo', 1) + 4 < 128
    for ch in 'notespadlbmxi0123456789 ':
        assert ch in ui.FONT or ch in ui.LOWER


def test_info_page_works_with_old_state_dicts():
    p = panel(); p.hold(state(), 0)
    old = state()
    for k in ('bpm', 'stab', 'stab_notes'):
        del old[k]
    fb = FakeFrameBuffer()
    p.draw(fb, old, 0)
    assert fb.px[100:107, :].max() > 0


# ---- The macros inside each half (2026-12-09 redesign) ----

def home(focus=None, editing=False, now=0, **kw):
    p = panel()
    st = state(**kw)
    if focus is not None:
        p.focus = focus
        p.editing = editing
    fb = FakeFrameBuffer()
    p.draw(fb, st, now)
    return fb


@pytest.mark.parametrize('focus', ui.FOCUS)
@pytest.mark.parametrize('value', (0, 64, 127))
def test_every_macro_draws_focused_and_editing_at_any_value(focus, value):
    ccs = {74: value, 75: value, 76: value, 77: value}
    for editing in (False, True):
        fb = home(focus, editing, ccs=ccs, pad_drift_oct=0.4 * value / 64.0, drift_phase=value / 127.0,
                  echo_level=0.7 * value / 127.0, echo_feedback=0.4 + 0.35 * value / 127.0,
                  grit_drive=0.7 + 5.3 * value / 127.0)
        assert fb.px.max() == ui.HI


def test_dub_draws_with_no_drift_and_says_chord():
    fb = home(pad='dub', pad_voice='chord', pad_voices=2, pad_drift_oct=0.0)
    assert fb.px[11:20, :].max() > 0


def region(fb, y0, y1, x0=0, x1=128):
    return fb.px[y0:y1, x0:x1]


DUNES = (slice(ui.DUNES[0][4] - 4, ui.SCENE_BOTTOM + 1), slice(0, 128))
CREATURE = (slice(ui.SCENE_BOTTOM - 24, ui.SCENE_BOTTOM + 1), slice(0, 128))


def test_the_dunes_scroll_with_the_tempo_and_rise_with_the_drift():
    bar = 1.0 / ui.DRIFT_BARS_UI
    assert (home(drift_phase=0.0).px[DUNES] != home(drift_phase=bar / 2).px[DUNES]).any(), 'they scroll'
    still = lambda oct: home(pad_drift_oct=oct, drift_phase=0.25).px[DUNES]
    assert (still(0.0) != still(0.8)).any(), 'drift moves them up and down'


def test_the_creature_hops_on_a_lead_note_and_its_ghosts_follow():
    at = lambda now: home(lead_note_ms=0, echo_level=0.7, echo_ms=300, now=now).px[CREATURE]
    rest = home(lead_note_ms=-10 ** 6, echo_level=0.7).px[CREATURE]
    assert (at(ui.HOP_MS // 2) != rest).any(), 'it hops'
    assert (at(300 + ui.HOP_MS // 2) != at(ui.HOP_MS // 2)).any(), 'the first ghost hops an echo later'
    assert ui.hop(ui.HOP_MS // 2) == ui.HOP_PX and ui.hop(-1) == ui.hop(ui.HOP_MS) == 0


def test_thr_brings_more_ghosts():
    assert ui.ghost_count(state(echo_level=0.0)) == 0
    assert ui.ghost_count(state(echo_level=0.7)) == ui.ECHO_GHOSTS
    lit = lambda fb: int((fb.px[CREATURE] > 0).sum())
    assert lit(home(echo_level=0.1)) < lit(home(echo_level=0.7))


def test_brt_makes_the_creature_glow_and_grt_grows_spikes():
    plain = home(ccs={74: 64, 77: 0}).px[CREATURE]
    assert (home(ccs={74: 127, 77: 0}).px[CREATURE] != plain).any()
    assert (home(ccs={74: 64, 77: 127}).px[CREATURE] != plain).any()


def test_the_lead_animates_only_while_hopping():
    p = panel()
    st = state(lead_note_ms=1000, echo_level=0.7, echo_ms=300)
    assert not p.animating(st, 900) and p.animating(st, 1100)
    assert p.animating(st, 1000 + ui.HOP_MS + 300) and not p.animating(st, 1000 + ui.HOP_MS + 300 * ui.ECHO_GHOSTS)


def test_panel_state_feeds_the_macro_pictures(fresh):
    fresh.ccs.update({75: 127, 76: 127, 77: 127})
    st = fresh.panel_state(fresh.DRIFT_BARS * 32 * fresh.TICKS_PER_32ND // 4, 0)
    assert st['echo_level'] == pytest.approx(fresh.THROW_ECHO_LEVEL)
    assert st['echo_feedback'] == pytest.approx(fresh.THROW_ECHO_FEEDBACK)
    assert st['grit_drive'] == pytest.approx(fresh.GRIT_MAX_DRIVE)
    assert st['pad_drift_oct'] == pytest.approx(fresh.PADS['abyss']['lfo_oct'] * fresh.MOVEMENT_MAX)
    assert st['drift_phase'] == pytest.approx(0.25) and st['pad_voices'] == fresh.PAD_VOICES
    fresh.on_midi(bytes([0xC0, 3]))                       # Dub
    st = fresh.panel_state(0, 0)
    assert st['pad_voice'] == 'chord' and st['pad_drift_oct'] == 0 and st['pad_voices'] == fresh.CHORD_VOICES


def test_the_sketch_tells_the_creature_when_to_hop(fresh):
    before = fresh.lead_note_ms[0]
    fresh.on_midi(bytes([0x90, 60, 100]))                 # a pad note: no hop
    assert fresh.lead_note_ms[0] == before
    fresh.on_midi(bytes([0x91, 72, 100]))                 # a lead note
    st = fresh.panel_state(0, fresh.lead_note_ms[0])
    assert st['lead_note_ms'] == fresh.lead_note_ms[0] > before
    assert st['echo_ms'] == fresh.echo_ms(fresh.SPACE_ECHO_DIV, fresh.tempo[0])


# ---- Allocation-light drawing and the warm-up (2026-12-09) ----

@pytest.fixture
def sprites(monkeypatch):
    monkeypatch.setattr(ui, 'MAKE_SPRITE', FakeFrameBuffer)
    ui.clear_caches()
    yield
    ui.clear_caches()


def warmed():
    for job in ui.warm_jobs(SK.PAD_BANK, SK.LEAD_BANK, state()['version']):
        ui.warm(job)


def screens_on_stage():
    """Every screen a set can show: each patch pair, every focus, browsing every patch, each
    macro's readout at every value, any CPU, both clocks, the saver."""
    yield from every_screen()
    for focus in ui.FOCUS:
        for editing in (False, True):
            p = panel(); p.focus, p.editing = focus, editing
            for browse in range(3):
                p.browse = browse
                yield 'focus', p, state(clock='ext')
    for cc in (74, 75, 76, 77):
        for value in range(128):
            p = panel(); p.focus, p.editing = cc, True
            yield 'readout', p, state(ccs={cc: value})
    for cpu in (0.70, 0.84, 0.85, 0.99, 1.0, 1.27):
        yield 'cpu', panel(), state(cpu=cpu)
    for bpm in (60, 99, 124, 200):
        yield 'bpm', panel(), state(bpm=bpm, clock='int')
    p = panel(); p.hold(state(), 0)
    yield 'info', p, state(cpu=0.42, cv=(-0.5, 5.0), pad_notes=3, lead_notes=1, bpm=136, clock='ext')
    for value in range(-100, 101, 5):
        routing = {t: [value, -value, value, value] for t, _, _ in ui.CV_ROWS}
        for cell in range(ui.CV_CELLS):
            for editing, field in ((False, 0), (True, 0), (True, 1)):
                yield 'cv', cv_page(cell, editing, field), state(cv_routing=routing)


def test_after_the_warm_up_no_screen_makes_a_sprite(sprites):
    warmed()
    made = sum(len(c) for c in ui._sprites.values()), len(ui._critters), len(ui._dunes)
    for name, p, st in screens_on_stage():
        for now in (0, ui.BLINK_MS, ui.SAVER_MS + 1):
            p.draw(FakeFrameBuffer(), st, now)
    assert ui._made[0] == 0, 'a glyph sprite was made on stage'
    assert (sum(len(c) for c in ui._sprites.values()), len(ui._critters), len(ui._dunes)) == made


def test_warmed_sprites_draw_the_same_picture(sprites):
    shots = list(screens_on_stage())
    warmed()
    for name, p, st in shots[::7]:
        for now in (0, ui.BLINK_MS, ui.SAVER_MS + 1):
            cached = FakeFrameBuffer()
            p.draw(cached, st, now)
            ui.MAKE_SPRITE = None
            direct = FakeFrameBuffer()
            p.draw(direct, st, now)
            ui.MAKE_SPRITE = FakeFrameBuffer
            assert (cached.px == direct.px).all(), name


def test_black_text_on_a_plate_is_a_sprite_too(sprites):
    fb = FakeFrameBuffer()
    fb.fill(ui.HI)
    ui.text(fb, 'EXT', 3, 2, ui.BLACK)
    assert ui._sprites                                   # not drawn pixel by pixel
    direct = FakeFrameBuffer()
    direct.fill(ui.HI)
    ui._draw_text(direct, 'EXT', 3, 2, ui.BLACK, 1, -1)
    assert (fb.px == direct.px).all()


@pytest.mark.parametrize('scale', (1, 2))
def test_numbers_draw_like_their_text(scale, sprites):
    for v in (0, 7, 10, 99, 100, 127, 4096):
        a, b = FakeFrameBuffer(), FakeFrameBuffer()
        w = ui.number(a, v, 3, 4, ui.HI, scale)
        ui.text(b, '%d' % v, 3, 4, ui.HI, scale)
        assert (a.px == b.px).all() and w == ui.text_width('%d' % v, scale)


def test_the_hop_table_is_the_hop():
    ui.warm((ui.WARM_HOPS,))
    assert len(ui._HOPS) == ui.HOP_MS
    assert all(ui.hop(t) == ui._hop(t) for t in range(ui.HOP_MS))
    assert ui.hop(-1) == ui.hop(ui.HOP_MS) == 0


def test_the_led_colors_are_made_once():
    p = panel()
    p.turn(1, state(), 0)
    assert p.led(state(), 0) is p.led(state(), 1) is ui.LED_PAD
    p.press(state(), 0)
    assert p.led(state(), 0) is ui.LED_PAD_EDIT == (0, 120, 150)


def test_the_signature_fills_a_list_in_place():
    p = panel()
    out = ['x'] * (2 + ui.SIGNATURE_SIZE)
    st = state(cpu=0.9, drift_phase=0.3, lead_note_ms=0, echo_level=0.7, echo_ms=300)
    p.signature_into(st, 100, out, 2)
    assert out[:2] == ['x', 'x'] and tuple(out[2:]) == p.signature(st, 100)


# ---- The glue reuses its state and looks (2026-12-09) ----

def test_panel_state_is_one_dict_refilled(fresh):
    st = fresh.panel_state(0, 0)
    assert fresh.panel_state(6, 66) is st and st['cv'] is fresh.panel_state(12, 132)['cv']
    fresh.on_midi(bytes([0xB1, 75, 127]))                   # a CC: the derived values follow
    fresh.on_midi(bytes([0xC0, 3]))                         # Dub
    fresh.follow_tempo((136, 'ext'))
    fresh.follow_tempo((136, 'ext'))
    fresh.on_midi(bytes([0x91, 72, 100]))
    assert fresh.panel_state(18, 200) is st
    lead = fresh.LEADS[st['lead']]
    assert st['pad'] == 'dub' and st['pad_voice'] == 'chord' and st['pad_drift_oct'] == 0.0
    assert st['bpm'] == 136 and st['clock'] == 'ext' and st['lead_notes'] == 1
    assert st['echo_ms'] == fresh.echo_ms(fresh.SPACE_ECHO_DIV, 136)
    assert (st['echo_level'], st['echo_feedback']) == fresh.throw_echo(127)


def test_the_panel_follows_the_space_ccs(fresh):
    st = fresh.panel_state(0, 0)
    assert st['reverb_level'] == fresh.reverb_level(0) and st['chorus_level'] == fresh.chorus_level(0)
    fresh.on_midi(bytes([0xB1, 91, 127]))
    fresh.on_midi(bytes([0xB1, 93, 64]))
    fresh.panel_state(6, 66)
    assert st['reverb_level'] == fresh.THROW_REVERB_LEVEL and st['chorus_level'] == fresh.chorus_level(64)
    assert ui.THROW_REVERB_UI == fresh.THROW_REVERB_LEVEL and ui.THROW_CHORUS_UI == fresh.THROW_CHORUS_LEVEL


def test_a_call_that_draws_nothing_swaps_no_lists(rigged):
    sk, enc, disp = rigged
    r = sk.rig[0]
    r.service(0, 0)
    look, shown = r.look, r.shown
    for t in range(1, 9):
        r.service(0, t)
    assert disp.shows == 1 and (r.look, r.shown) == (look, shown)
    enc.pos = 1
    r.service(0, 100)
    assert disp.shows == 2 and (r.look, r.shown) == (shown, look)


def test_the_rig_warms_the_sprites_then_asks_for_a_collection(rigged, monkeypatch):
    sk, enc, disp = rigged
    monkeypatch.setattr(sk.ui, 'MAKE_SPRITE', FakeFrameBuffer)
    sk.ui.clear_caches()
    r = sk.PanelRig(disp, enc, 0)                 # the boot screen holds, so it warms
    jobs = len(r.warm)
    clock = [0]
    sk.now_ms = lambda: clock[0]
    real = sk.ui.warm                             # every job "takes" half a call's budget

    def slow(job):
        clock[0] += sk.PANEL_WARM_MS // 2
        real(job)
    monkeypatch.setattr(sk.ui, 'warm', slow)
    calls = 0
    while r.warm:
        r.service(0, 0)
        calls += 1
    assert calls == (jobs + 1) // 2 and r.warm_next == jobs and sk.gc_wanted == [True]
    assert sk.ui._sprites and sk.ui._critters and sk.ui._dunes and sk.ui._dim[0] is not None
    sk.ui.clear_caches()


# ---- Macro labels: a pictogram, and a word on focus (2026-12-10) ----

def test_every_letter_of_the_macro_words_has_a_glyph():
    for word in ui.WORDS.values():
        assert set(word) <= set(ui.LOWER)
        assert len(ui.word_bits(word)) == 9
    for cc in (74, 75, 76, 77):
        assert len(ui.icon_bits(cc)) == 7 and all(len(r) == len(ui.ICONS[cc][0]) for r in ui.ICONS[cc])


def test_a_macro_shows_its_pictogram_at_rest_and_its_word_with_focus():
    for cc in (74, 75, 76, 77):
        assert [key for key, _ in ui._label_parts(cc, False)] == ['@%d' % cc]
        assert [key for key, _ in ui._label_parts(cc, True)] == ['@%d' % cc, ui.WORDS[cc]]


def rail_y(zone):
    return ui.RAIL_TOP + [z for z, _ in ui.RAIL].index(zone) * ui.RAIL_ROW_H


NAME_PLATE = 13             # px: the focus plate behind a rail row's name


def test_the_patch_name_is_the_parts_focus_target():
    """2026-12-10: no PAD 2 / LEAD 2 tags; the patch name is the navigation selector. Since
    #43 it heads its rail row."""
    for part in ('pad', 'lead'):
        y = rail_y(part) + 4
        p = panel()
        p.focus = part
        fb = FakeFrameBuffer()
        p.draw(fb, state(), 0)
        w = ui.text_width(state()[part])
        assert (fb.px[y:y + NAME_PLATE, 1] == ui.HI).all()          # the plate's left edge
        assert (fb.px[y:y + NAME_PLATE, 2:2 + w + 2] == ui.BLACK).any()   # the name cut out
        p.focus = ui.PAD_MACROS[0] if part == 'pad' else ui.LEAD_MACROS[0]   # a macro of the part:
        other = FakeFrameBuffer()
        p.draw(other, state(), 0)
        assert not (other.px[y:y + NAME_PLATE, 1] == ui.HI).all()     # no plate on the name


def word_drawn(fb, word, y):
    """Whether the rail row at y shows `word` where its name goes."""
    ref = FakeFrameBuffer()
    ui.text(ref, word, 3, y + 6, ui.HI)
    return (fb.px[y:y + ui.RAIL_ROW_H, :ui.RAIL_SLOTS_X] == ref.px[y:y + ui.RAIL_ROW_H, :ui.RAIL_SLOTS_X]).all()


def test_each_zones_macros_sit_in_its_rail_row_and_name_it_while_focused():
    """2026-12-11 (#43): a slot each, three to a row; the focused one is the inverse plate,
    and its word takes the row's name's place."""
    for zone, macros in ui.RAIL:
        y = rail_y(zone)
        for k in range(len(macros)):
            cc = macros[k]
            p = panel()
            p.focus = cc
            fb = FakeFrameBuffer()
            p.draw(fb, state(), 0)
            x = ui.RAIL_SLOTS_X + k * ui.RAIL_SLOT_W
            assert (fb.px[y:y + ui.SLOT_PLATE_H, x:x + ui.RAIL_SLOT_W - 2] != ui.BLACK).mean() > 0.6, (zone, cc)
            assert word_drawn(fb, ui.WORDS[cc], y), (zone, cc)
    assert 75 in ui.SPACE_MACROS and 75 not in ui.LEAD_MACROS     # echo is the space's


def test_on_a_chord_stab_the_pad_row_names_length():
    p = panel()
    p.focus = 76
    fb = FakeFrameBuffer()
    st = state(pad='dub', pad_voice='chord')
    p.draw(fb, st, 0)
    assert word_drawn(fb, 'length', rail_y('pad'))


def test_the_rail_fits_the_longest_names_and_words():
    longest = max(PADS + LEADS + ['space'] + list(ui.WORDS.values()), key=ui.text_width)
    assert 3 + ui.text_width(longest) + 2 < ui.RAIL_SLOTS_X
    assert ui.RAIL_SLOTS_X + 3 * ui.RAIL_SLOT_W <= ui.W
    for cc in ui.WORDS:
        assert 2 * len(ui._label_parts(cc, False)[0][1][0]) <= ui.RAIL_SLOT_W - 2
    assert ui.RAIL_TOP + len(ui.RAIL) * ui.RAIL_ROW_H <= ui.H
    assert ui.SLOT_METER_Y < ui.RAIL_ROW_H - 1


def test_a_slots_meter_shows_its_value():
    """Unipolar from the left; bipolar (cutoff, bright, drift, length) from a center tick."""
    def meter(cc, value):
        fb = FakeFrameBuffer()
        st = state()
        st['ccs'][cc] = value
        ui.draw_rail(fb, st, {'focus': None})
        zone = ui.PART_OF[cc]
        k = dict(ui.RAIL)[zone].index(cc)
        x = ui.RAIL_SLOTS_X + k * ui.RAIL_SLOT_W
        return fb.px[rail_y(zone) + ui.SLOT_METER_Y, x:x + ui.RAIL_SLOT_W - 2]
    lit = lambda row: int((row == ui.HI).sum())
    assert lit(meter(91, 127)) > lit(meter(91, 40)) > lit(meter(91, 0))
    assert lit(meter(91, 0)) == 0
    assert lit(meter(71, 64)) <= 1 < lit(meter(71, 0))
    assert lit(meter(71, 127)) > 1


def test_the_scene_sits_above_the_rail():
    assert ui.SCENE_BOTTOM < ui.RAIL_TOP - 1
    assert max(top + h for _, _, _, _, top, h, _ in ui.DUNES) <= ui.SCENE_BOTTOM + 1
    assert ui.SCENE_BOTTOM + 1 - ui.SCENE_TOP == 46 and ui.H - ui.RAIL_TOP == 70   # 2026-12-11


def test_reverb_hazes_the_sky_and_chorus_doubles_the_moons():
    sky = (slice(ui.HAZE_TOP, ui.HAZE_BOTTOM), slice(0, 80))
    dim = lambda fb: int((fb.px[sky] == ui.RULE).sum())
    assert dim(home(reverb_level=0.0)) < dim(home(reverb_level=0.35)) < dim(home(reverb_level=0.8))
    moons = (slice(ui.SCENE_TOP, ui.SCENE_TOP + 14), slice(70, 128))
    plain = home(pad_notes=3, chorus_level=0.0).px[moons]
    assert (home(pad_notes=3, chorus_level=1.0).px[moons] != plain).any()
    assert (home(chorus_level=1.0).px[CREATURE] == home(chorus_level=0.0).px[CREATURE]).all()   # moons only


@pytest.mark.parametrize('cc', (74, 75, 76, 77))
def test_every_modal_fits_its_box(cc):
    for value in (0, 9, 99, 127):
        assert ui._parts_w(ui._label_parts(cc, True), 2) + 8 <= ui.MODAL_W
        assert ui.digit_count(value) * 18 - 3 + 8 <= ui.MODAL_W
    assert ui.MODAL_X + ui.MODAL_W + ui.MODAL_SHADOW <= ui.W
    assert ui.MODAL_Y + ui.MODAL_H + ui.MODAL_SHADOW <= ui.H


def edit_screen(cc, value, sprites=False):
    p = panel()
    st = state(ccs={cc: value})
    p.focus = cc
    p.press(st, 0)
    fb = FakeFrameBuffer()
    p.draw(fb, st, 0)
    return p, st, fb


@pytest.mark.parametrize('cc', (76, 74))
def test_a_macro_edit_is_a_modal_box_with_a_shadow_over_the_dimmed_screen(cc):
    """2026-12-10: it should be evident that a value is set in a modal window: a big box with a
    shadow."""
    p, st, fb = edit_screen(cc, 100)
    x, y, w, h, d = ui.MODAL_X, ui.MODAL_Y, ui.MODAL_W, ui.MODAL_H, ui.MODAL_SHADOW
    assert (fb.px[y + 1:y + h - 1, x] == ui.HI).all()               # the frame
    assert (fb.px[y + h:y + h + d, x + d + 2:x + w] == ui.MODAL_SHADOW_COL).all()   # the shadow below
    assert (fb.px[y + d + 2:y + h, x + w:x + w + d] == ui.MODAL_SHADOW_COL).all()   # and to the right
    assert w * h > ui.W * ui.H // 2                                 # more than half the screen
    outside = np.concatenate([fb.px[:y, :].ravel(), fb.px[y + h + d:, :].ravel()])
    assert outside.max() <= ui.HI // 2                              # the rest is dimmed
    closed = FakeFrameBuffer()
    p.press(st, 10)
    p.draw(closed, st, 10)
    assert closed.px.max() == ui.HI and (closed.px != fb.px).any()  # it closes on a press


def segs(fb):
    """The meter's segments, lit or not: their grays left to right."""
    n, seg = ui.MODAL_SEGS, ui.MODAL_SEG
    sx = ui.MODAL_X + (ui.MODAL_W - n * seg) // 2
    sy = ui.MODAL_Y + ui.MODAL_H - 22
    return [int(fb.px[sy + 4, sx + i * seg + 2]) for i in range(n)]


def zero_tick(fb):
    """Which segment boundary the 0 marker points at."""
    n, seg = ui.MODAL_SEGS, ui.MODAL_SEG
    sx = ui.MODAL_X + (ui.MODAL_W - n * seg) // 2
    tip = ui.MODAL_Y + ui.MODAL_H - 22 + ui.MODAL_SEG_H + 3
    cols = np.flatnonzero(fb.px[tip, :] == ui.SOFT)
    assert len(cols) == 1
    return (int(cols[0]) + 1 - sx) // seg


def test_the_meters_tick_marks_zero():
    """2026-12-10: a unipolar macro's 0 is at the left, a bipolar one's in the center. Drift (0 = still) is unipolar; bright (64 = as designed) is bipolar."""
    n = ui.MODAL_SEGS
    for cc in (76, 75, 77):
        p, st, fb = edit_screen(cc, 100)
        assert zero_tick(fb) == 0, cc
        lit = segs(fb)
        assert lit[0] == ui.HI and lit[-1] == ui.RULE           # filled from the left
    p, st, fb = edit_screen(74, 100)
    assert zero_tick(fb) == n // 2
    lit = segs(fb)
    assert lit[:n // 2] == [ui.RULE] * (n // 2) and lit[n // 2] == ui.HI   # from the center up
    p, st, fb = edit_screen(74, 30)
    assert segs(fb)[n // 2 - 1] == ui.HI and segs(fb)[n // 2] == ui.RULE  # and down


def test_bright_shows_signed_with_zero_as_designed():
    shots = {v: edit_screen(74, v)[2] for v in (64, 100, 28)}
    y = ui.MODAL_Y + 24
    def lit_cols(fb):
        return np.flatnonzero(fb.px[y:y + 21, ui.MODAL_X + 4:ui.MODAL_X + ui.MODAL_W - 4].max(axis=0))
    zero, plus, minus = lit_cols(shots[64]), lit_cols(shots[100]), lit_cols(shots[28])
    assert zero[-1] - zero[0] < 18                                # '0': one digit
    assert plus[-1] - plus[0] > 3 * 18 - 6                        # '+36': sign and two digits
    assert minus[-1] - minus[0] > 3 * 18 - 6                      # '-36'
    assert not (shots[100].px[y:y + 21] == shots[28].px[y:y + 21]).all()


def test_the_patch_browse_is_the_same_modal():
    """2026-12-10: the patch browse uses the same modal box."""
    p = panel()
    st = state()
    p.press(st, 0)                                                # browse the pad
    p.turn(1, st, 10)
    fb = FakeFrameBuffer()
    p.draw(fb, st, 10)
    x, y, w, h, d = ui.MODAL_X, ui.MODAL_Y, ui.MODAL_W, ui.MODAL_H, ui.MODAL_SHADOW
    assert (fb.px[y + 1:y + h - 1, x] == ui.HI).all()
    assert (fb.px[y + h:y + h + d, x + d + 2:x + w] == ui.MODAL_SHADOW_COL).all()
    blocks = fb.px[y + h - 15, x + 4:x + w - 4]
    bw = ui.block_w(len(SK.PAD_BANK))
    assert bw <= ui.MODAL_BLOCK_W
    assert (blocks == ui.HI).sum() == bw                          # the browsed patch
    assert (blocks == ui.MID).sum() == bw                         # the one playing
    assert (blocks == ui.RULE).sum() == bw * (len(SK.PAD_BANK) - 2)


def test_the_browse_strip_shows_channel_and_program_change():
    """2026-12-10: the browse shows the MIDI channel and program change, not n/3."""
    assert ui.MIDI_CHANNEL == {'pad': SK.PAD_CHANNEL, 'lead': SK.LEAD_CHANNEL}
    assert ui.FIRST_PROGRAM_UI == SK.FIRST_PROGRAM
    for part, bank in (('pad', SK.PAD_BANK), ('lead', SK.LEAD_BANK)):
        for i, name in enumerate(bank):
            channel, program = ui.MIDI_CHANNEL[part], i + SK.FIRST_PROGRAM
            assert ui.slot_tag(part, i) == 'ch%d pc%d' % (channel, program)
            assert SK.program_change(channel, program, {'pad': 'glow', 'lead': 'saw'})[0][part] == name


def test_the_modal_shows_the_value_as_it_turns():
    p, st, fb = edit_screen(75, 20)
    for cmd, cc, value in p.turn(1, st, 10):      # the sketch applies the CC
        st['ccs'][cc] = value
    after = FakeFrameBuffer()
    p.draw(after, st, 10)
    y, h = ui.MODAL_Y, ui.MODAL_H
    assert st['ccs'][75] > 20
    assert (after.px[y + 20:y + h - 4] != fb.px[y + 20:y + h - 4]).any()   # number and meter moved
    assert (after.px[:y] == fb.px[:y]).all()                             # nothing above the box did


def test_the_modals_backdrop_is_made_once_per_edit(sprites):
    warmed()
    p, st, fb = edit_screen(74, 50)
    assert p.backdrop
    calls = []
    p.draw_home = lambda *a, **k: calls.append(a)
    for t in range(1, 6):
        for cmd, cc, value in p.turn(1, st, t):
            st['ccs'][cc] = value
        p.draw(FakeFrameBuffer(), st, t)
    assert calls == []                                              # each turn reuses the dimmed picture
    del p.draw_home
    p.press(st, 10)
    p.draw(FakeFrameBuffer(), st, 10)
    assert not p.backdrop                                           # a closed edit forgets it


def test_a_focused_rail_name_is_a_plate_tall_enough_for_its_descenders():
    p = panel()
    p.focus = 'lead'
    fb = FakeFrameBuffer()
    p.draw(fb, state(lead='sirens'), 0)
    y = rail_y('lead') + 4
    assert (fb.px[y:y + NAME_PLATE, 1] == ui.HI).all()
    ref = FakeFrameBuffer()
    ui.text(ref, 'sirens', 3, y + 2, ui.HI)
    ink = [r for r in range(ui.H) if ref.px[r].any()]
    assert y < ink[0] and ink[-1] < y + NAME_PLATE


def test_the_fallback_shows_an_icon_in_the_top_corner():
    """Running the last good sketch (the loader's fallback) puts a warning triangle in the
    header's top-right corner; the normal sketch leaves the corner dark."""
    def corner(fallback):
        fb = FakeFrameBuffer()
        ui.draw_header(fb, dict(bpm=124, clock='ext', fallback=fallback), 0)
        return [[fb.pixel(x, y) for x in range(ui.W - 12, ui.W)] for y in range(0, 10)]
    lit = sum(1 for row in corner(True) for c in row if c)
    assert lit >= 30 and not any(c for row in corner(False) for c in row)
    fb = FakeFrameBuffer()
    ui.draw_header(fb, dict(bpm=124, clock='ext', fallback=True), 0)
    cx = ui.W - 7
    assert fb.pixel(cx, 1) == ui.HI and fb.pixel(cx, 3) == ui.BLACK and fb.pixel(cx, 7) == ui.BLACK
    assert fb.pixel(cx - 4, 8) == ui.HI and fb.pixel(cx + 4, 8) == ui.HI      # the base, 9 px wide


def test_the_tab_shows_where_the_focus_is():
    """On the tabs, the page's tab is the inverse plate and no cell has the cursor; in the
    cells, the tab is open into the page and the cursor plate is on a cell."""
    st = state(cv_routing=ROUTED)
    p = panel(); p.hold(st, 0); p.turn(1, st, 0)
    x, w = ui.MENU_TABS[1][1], ui.text_width('CV') + 6
    fb = FakeFrameBuffer(); p.draw(fb, st, 0)
    assert fb.px[0, x + 1] == ui.HI and fb.px[ui.MENU_TAB_H - 1, x + 1] == ui.HI
    cell_x = ui.CV_CELL_CX[0] - ui.CV_CELL_HALF - 1
    assert ui.HI not in fb.px[ui.CV_HEAD_RULE + 1:ui.CV_FOOT_RULE, cell_x]
    assert fb.px[ui.CV_FOOT_RULE + 1:, :].max() == 0                 # no footer on the tabs
    p.press(st, 0)
    fb = FakeFrameBuffer(); p.draw(fb, st, 0)
    assert fb.px[ui.MENU_TAB_H - 1, x + 1] == ui.BLACK               # a frame, not a plate
    assert fb.px[ui.MENU_TAB_H, x + w // 2] == ui.BLACK              # open into the page
    assert fb.px[ui.MENU_TAB_H, x + w + 4] == ui.RULE
    assert ui.HI in fb.px[ui.CV_HEAD_RULE + 1:ui.CV_FOOT_RULE, cell_x]


def test_both_menu_pages_share_the_header_and_footer_rules():
    p = panel(); p.hold(state(), 0)
    for turn in (0, 1):
        p.turn(turn, state(), 0)
        fb = FakeFrameBuffer(); p.draw(fb, state(), 0)
        assert fb.px[ui.CV_HEAD_RULE, 60:70].min() == ui.RULE, p.page
        assert fb.px[ui.CV_FOOT_RULE, :].min() == ui.RULE, p.page


def test_both_parts_cutoffs_read_cutoff_and_the_space_runs_in_chain_order():
    """2026-12-11 (#43): CC 71 and CC 74 are each part's filter cutoff, named and drawn alike;
    the space's macros sit in AMY's effects order, chorus, echo, reverb."""
    assert ui.WORDS[71] == ui.WORDS[74] == 'cutoff'
    assert ui.ICONS[71] == ui.ICONS[74]
    assert ui.SPACE_MACROS == (93, 75, 91)
    assert [t for t, part, _ in ui.CV_ROWS if part == 'space'] == ['chorus', 'echo', 'reverb']
    assert dict((t, w) for t, _, w in ui.CV_ROWS)['bright'] == 'cutoff'

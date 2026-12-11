"""The project page's animated panel (bench/panel_movie.py): the sketch's own panel code,
toured through its screens, ending where it began so it loops cleanly."""
from bench import panel_movie as pm
from bench import panel_perf as pp
import ui

LOG = []
FRAMES = pm.frames(log=LOG)


def test_the_loop_lasts_its_length_and_moves():
    assert sum(ms for _, ms in FRAMES) == len(LOG) * pp.PERIOD_MS
    assert len(LOG) == pm.LOOP_S * 1000 // pp.PERIOD_MS
    assert len(FRAMES) > 50
    assert all(px.shape == (128, 128) and px.max() <= 15 for px, _ in FRAMES)


def test_the_tour_shows_a_macro_edit_a_bank_browse_and_the_system_page():
    seen = {(page, editing, focus) for page, editing, focus, _ in LOG}
    assert ('home', True, 74) in seen          # editing Brightness
    assert ('home', True, 'pad') in seen       # browsing the pad bank
    assert any(page == 'info' for page, _, _ in seen)


def test_the_loop_ends_where_it_began():
    first, last = LOG[0], LOG[-1]
    assert last[:3] == first[:3] == ('home', False, 'pad')
    def bright(ccs):
        return ui.macro_value({'ccs': ccs}, 74)
    assert bright(last[3]) == bright(first[3])          # hold put the macro back
    assert max(bright(cc) for *_, cc in LOG) > bright(first[3])   # after turning it up

"""CV routing (#26): CV1 and CV2 add to the pad's cutoff and drift and the lead's bright, echo
and grit through an attenuverter per target and input (amount and offset), set on the panel's
CV page and saved on the board."""
import sys

import pytest

from tests.conftest import SKETCH
from bench.loader import load

ROUTED = {'cutoff': [100, -50, 0, 0], 'bright': [0, 0, -50, 25], 'echo': [50, 0, 0, 10]}


def osc_filters(msgs, synth, osc):
    ff = {}
    for m in msgs:
        if m.get('synth') == synth and m.get('osc') == osc and 'filter_freq' in m:
            ff.update(m['filter_freq'])
    return ff


# ---- The model ----

def test_with_nothing_routed_cv_does_nothing(sk):
    msgs = sk.boot_messages()
    for synth, osc in ((sk.PAD_SYNTH, sk.OSC_L), (sk.PAD_SYNTH, sk.OSC_R)) + sk.lead_filter_oscs(
            sk.LEADS[sk.LEAD_SOUND]):
        ff = osc_filters(msgs, synth, osc)
        assert ff['ext0'] == ff['ext1'] == 0
    assert osc_filters(msgs, sk.PAD_SYNTH, sk.OSC_L)['const'] == sk.designed_cutoff(sk.PADS[sk.PAD_SOUND])


def test_zero_volts_adds_nothing(sk):
    r = [100, 0, -100, 0]
    assert sk.cv_shift(r, (0.0, 0.0)) == 0
    assert sk.cv_shift(r, (5.0, 0.0)) == pytest.approx(1.0)        # 100 %: 5 V is the full range
    assert sk.cv_shift(r, (0.0, 2.5)) == pytest.approx(-0.5)       # -100 %: it subtracts


def test_offsets_add_with_or_without_cv(sk):
    assert sk.cv_shift([0, 25, 0, -10], (3.0, 4.0)) == pytest.approx(0.15)
    assert sk.cv_shift([50, 20, 0, 0], (2.0, 0.0)) == pytest.approx(0.2 + 0.2)


def test_an_all_zero_route_is_no_route(sk):
    assert sk.route({'cutoff': [0, 0, 0, 0]}, 'cutoff') is None
    assert sk.route({}, 'cutoff') is None and sk.route(None, 'cutoff') is None


def test_pad_cutoff_at_100_percent_is_0_8_octaves_a_volt(sk):
    p = sk.PADS['glow']
    ff = osc_filters(sk.pad_messages(p, routing={'cutoff': [100, 0, 0, 0]}), sk.PAD_SYNTH, sk.OSC_L)
    assert ff['ext0'] == pytest.approx(0.8) and ff['ext1'] == 0
    assert ff['const'] == sk.designed_cutoff(p)


def test_the_old_cv1_sweep_is_cutoff_at_100_with_offset_minus_50(sk):
    """Before routing, CV1 swept the pad cutoff at 0.8 oct/V, centered at 2.5 V."""
    p = sk.PADS['abyss']
    ff = osc_filters(sk.pad_messages(p, routing={'cutoff': [100, -50, 0, 0]}), sk.PAD_SYNTH, sk.OSC_R)
    assert ff['const'] * 2 ** (ff['ext0'] * 2.5) == pytest.approx(sk.designed_cutoff(p))
    assert ff['const'] * 2 ** (ff['ext0'] * 5) == pytest.approx(sk.designed_cutoff(p) * 4)


@pytest.mark.parametrize('lead', ['saw', 'hook', 'sirens'])
def test_bright_takes_cv_on_every_lead_filter(sk, lead):
    p = sk.LEADS[lead]
    msgs = sk.lead_messages(p, routing={'bright': [0, 25, 100, 0]})
    k = 2 * sk.BRIGHTNESS_OCT / sk.CV_FULL_SCALE_V
    for synth, osc in sk.lead_filter_oscs(p):
        ff = osc_filters(msgs, synth, osc)
        assert (ff['ext0'], ff['ext1']) == (0, pytest.approx(k))
        assert ff['const'] == pytest.approx(sk.designed_cutoff(p) * 2 ** (0.25 * 2 * sk.BRIGHTNESS_OCT))


def test_bright_cc_keeps_the_offset(sk):
    playing = {'pad': 'abyss', 'lead': 'hook'}
    (m, _) = sk.cc_messages(sk.CC_BRIGHTNESS, 127, playing, {'bright': [0, -50, 0, 0]})
    lead = sk.LEADS['hook']
    assert m['filter_freq']['const'] == pytest.approx(
        sk.designed_cutoff(lead) * 2 ** (sk.BRIGHTNESS_OCT * 1.0 - sk.BRIGHTNESS_OCT))


def test_a_cc_moved_by_cv_clamps_to_the_cc_range(sk):
    routing = {'echo': [100, 0, 0, 0], 'drift': [0, -100, 0, 0]}
    assert sk.routed_value(sk.CC_ECHO_THROW, {75: 100}, routing, (5.0, 0.0)) == 127
    assert sk.routed_value(sk.CC_ECHO_THROW, {75: 10}, routing, (1.0, 0.0)) == pytest.approx(10 + 127 / 5)
    assert sk.routed_value(sk.CC_MOVEMENT, {}, routing, (0.0, 0.0)) == 0           # from 64, as designed
    assert sk.routed_value(sk.CC_GRIT, {77: 30}, routing, (5.0, 5.0)) == 30         # grit isn't routed


def test_a_program_change_rebuilds_with_the_routing(sk):
    playing, msgs = sk.program_change(sk.PAD_CHANNEL, 1, {'pad': 'abyss', 'lead': 'hook'}, routing=ROUTED)
    assert osc_filters(msgs, sk.PAD_SYNTH, sk.OSC_L)['ext0'] == pytest.approx(0.8)


def test_expression_messages_send_routed_ccs_that_never_arrived(sk):
    playing = {'pad': 'abyss', 'lead': 'hook'}
    msgs = sk.expression_messages({}, playing, {'echo': [0, 50, 0, 0]}, (0.0, 0.0))
    assert msgs == sk.cc_messages(sk.CC_ECHO_THROW, 64, playing)


# ---- The routing file ----

def test_the_routing_file_round_trips(sk):
    text = sk.routing_text(ROUTED)
    assert text == 'cutoff 100 -50 0 0\nbright 0 0 -50 25\necho 50 0 0 10\n'
    assert sk.parse_routing(text) == ROUTED
    assert sk.routing_text({'grit': [0, 0, 0, 0]}) == ''


@pytest.mark.parametrize('text', ['pitch 5 0 0 0', 'cutoff 5 0 0', 'cutoff 7 0 0 0', 'cutoff 105 0 0 0',
                                  'cutoff x 0 0 0', 'cutoff 5 0 0 0\ncutoff 10 0 0 0'])
def test_a_bad_routing_file_is_refused(sk, text):
    with pytest.raises(ValueError):
        sk.parse_routing(text)


def test_the_inputs_save_on_their_own_line_only_while_one_is_on(sk):
    assert sk.routing_text(ROUTED, [False, False]) == sk.routing_text(ROUTED)
    text = sk.routing_text(ROUTED, [True, False])
    assert text.startswith('inputs 1 0\n')
    assert sk.parse_inputs(text) == [True, False]
    assert sk.parse_routing(text) == ROUTED
    assert sk.parse_inputs(sk.routing_text(ROUTED)) == [False, False]


@pytest.mark.parametrize('text', ['inputs 1', 'inputs 1 2', 'inputs on off'])
def test_a_bad_inputs_line_is_refused(sk, text):
    with pytest.raises(ValueError):
        sk.parse_inputs(text)


def test_both_inputs_start_off(sk):
    assert sk.CV_INPUTS_DEFAULT == (False, False)


@pytest.fixture
def board(tmp_path):
    """The sketch with its routing file in a temporary folder."""
    module = load(SKETCH)
    module.CV_ROUTING_FILE = str(tmp_path / 'cv_routing.txt')
    return module


def test_no_routing_file_means_no_routing(board):
    assert board.load_routing() == {}


def test_a_saved_routing_loads_back(board, tmp_path):
    board.routing.update(ROUTED)
    board.save_routing()
    assert (tmp_path / 'cv_routing.txt').read_text() == board.routing_text(ROUTED)
    assert not (tmp_path / 'cv_routing.txt.new').exists()
    assert board.load_routing() == ROUTED


def test_an_unreadable_routing_file_is_ignored(board, tmp_path, capsys):
    (tmp_path / 'cv_routing.txt').write_text('cutoff 3 0 0 0\n')
    assert board.load_routing() == {}
    assert 'CV routing file ignored' in capsys.readouterr().out


def test_boot_plays_the_saved_routing(board, tmp_path, monkeypatch):
    from bench.loader import Anything
    monkeypatch.setitem(sys.modules, 'tulip', Anything())
    (tmp_path / 'cv_routing.txt').write_text('cutoff 100 0 0 0\n')
    board.amy.sent.clear()
    board.boot()
    assert board.routing == {'cutoff': [100, 0, 0, 0]}
    assert osc_filters(board.amy.sent, board.PAD_SYNTH, board.OSC_L)['ext0'] == pytest.approx(0.8)


class CvLocal:
    """A stand-in for the firmware's tulip.cv_local, recording each call."""
    def __init__(self):
        self.calls = []

    def cv_local(self, *args):
        self.calls.append(args)

    def __getattr__(self, name):          # the rest of tulip: does nothing
        return lambda *args, **kw: None


def test_boot_turns_the_saved_inputs_on_and_the_rest_off(board, tmp_path, monkeypatch):
    tulip = CvLocal()
    monkeypatch.setitem(sys.modules, 'tulip', tulip)
    (tmp_path / 'cv_routing.txt').write_text('inputs 0 1\ncutoff 100 0 0 0\n')
    board.boot()
    assert board.cv_inputs == [False, True]
    assert tulip.calls[:2] == [(0, 0.0), (1,)]


def test_with_no_saved_inputs_boot_turns_both_off(board, monkeypatch):
    tulip = CvLocal()
    monkeypatch.setitem(sys.modules, 'tulip', tulip)
    board.boot()
    assert board.cv_inputs == [False, False]
    assert tulip.calls[:2] == [(0, 0.0), (1, 0.0)]


def test_a_bad_inputs_line_keeps_both_off_and_the_routing(board, tmp_path, capsys):
    (tmp_path / 'cv_routing.txt').write_text('inputs 1 x\ncutoff 100 0 0 0\n')
    assert board.load_inputs() == [False, False]
    assert board.load_routing() == {'cutoff': [100, 0, 0, 0]}
    assert 'CV inputs ignored' in capsys.readouterr().out


def test_a_failed_save_keeps_playing(board, capsys):
    board.CV_ROUTING_FILE = '/no/such/folder/cv_routing.txt'
    board.routing.update(ROUTED)
    board.save_routing()
    assert 'CV routing not saved' in capsys.readouterr().out


# ---- The engine ----

def test_setting_a_filter_route_updates_the_filter_in_place(fresh):
    fresh.amy.sent.clear()
    fresh.set_route('cutoff', 0, 50)
    assert fresh.routing['cutoff'] == [50, 0, 0, 0] and fresh.routing_dirty[0]
    assert fresh.amy.sent == fresh.route_messages('cutoff', fresh.playing, fresh.routing, fresh.ccs)
    assert fresh.amy.sent[0]['filter_freq']['ext0'] == pytest.approx(0.4)


def test_cv_moves_echo_from_the_timer_once_it_moves_a_cc_step(fresh):
    volts = [0.0, 0.0]
    fresh.amyboard.cv_in = lambda channel=0: volts[channel]
    fresh.cv_inputs[0] = True
    fresh.set_route('echo', 0, 100)
    fresh.amy.sent.clear()
    fresh.read_cv()
    fresh.follow_cv()
    assert fresh.amy.sent == fresh.cc_messages(fresh.CC_ECHO_THROW, 0, fresh.playing)
    fresh.amy.sent.clear()
    volts[0] = 0.02                               # CV noise: a fraction of a CC step
    fresh.read_cv()
    fresh.follow_cv()
    assert fresh.amy.sent == []
    volts[0] = 2.5
    fresh.read_cv()
    fresh.follow_cv()
    assert fresh.amy.sent == fresh.cc_messages(fresh.CC_ECHO_THROW, 64, fresh.playing)


def test_a_cc_from_midi_adds_to_the_cv(fresh):
    fresh.amyboard.cv_in = lambda channel=0: 1.0 if channel == 1 else 0.0
    fresh.cv_inputs[1] = True
    fresh.set_route('grit', 2, 100)
    fresh.read_cv()
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0xB1, fresh.CC_GRIT, 40]))
    assert fresh.amy.sent == fresh.cc_messages(fresh.CC_GRIT, 65, fresh.playing)   # 40 + 127/5
    assert fresh.ccs[fresh.CC_GRIT] == 40


def test_unrouting_puts_the_cc_back(fresh):
    fresh.amyboard.cv_in = lambda channel=0: 5.0
    fresh.on_midi(bytes([0xB0, fresh.CC_MOVEMENT, 30]))
    fresh.set_route('drift', 0, 100)
    fresh.amy.sent.clear()
    fresh.set_route('drift', 0, 0)
    assert fresh.amy.sent == fresh.cc_messages(fresh.CC_MOVEMENT, 30, fresh.playing)


def test_an_input_thats_off_moves_nothing(fresh, monkeypatch):
    tulip = CvLocal()
    monkeypatch.setitem(sys.modules, 'tulip', tulip)
    fresh.amyboard.cv_in = lambda channel=0: 1.41        # an empty jack
    fresh.on_midi(bytes([0xB0, fresh.CC_MOVEMENT, 30]))
    fresh.set_route('drift', 0, 100)
    fresh.read_cv()
    fresh.amy.sent.clear()
    fresh.follow_cv()
    assert fresh.cv_now == [0.0, 0.0]
    assert fresh.amy.sent == fresh.cc_messages(fresh.CC_MOVEMENT, 30, fresh.playing)
    fresh.set_cv_input(0, True)                          # patched in: the 1.41 V adds 28 %
    assert tulip.calls == [(0,)] and fresh.routing_dirty[0]
    fresh.read_cv()
    fresh.amy.sent.clear()
    fresh.follow_cv()
    assert fresh.amy.sent == fresh.cc_messages(fresh.CC_MOVEMENT, 66, fresh.playing)
    fresh.set_cv_input(0, False)
    assert tulip.calls[-1] == (0, 0.0)


def test_a_program_change_keeps_the_routing(fresh):
    fresh.set_route('cutoff', 2, -100)
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0xC0, 1]))               # Glow
    ff = osc_filters(fresh.amy.sent, fresh.PAD_SYNTH, fresh.OSC_L)
    assert ff['ext1'] == pytest.approx(-0.8)


def test_the_panel_routes_and_saves_when_the_cell_closes(fresh, tmp_path):
    from bench.oled import FakeDisplay, FakeEncoder
    fresh.CV_ROUTING_FILE = str(tmp_path / 'cv_routing.txt')
    fresh.amyboard.PRESS, fresh.amyboard.HELD = 'press', 'held'
    enc = FakeEncoder()
    fresh.rig[0] = fresh.PanelRig(FakeDisplay(), enc, 0)
    fresh.rig[0].splash_until = 0
    panel = fresh.rig[0].panel
    panel.page, panel.cv_in, panel.cv_cell = 'cv', True, 0
    panel.last_input = fresh.now_ms()             # awake: a first touch only wakes the screensaver
    enc.events.append((0, 'press'))               # open cutoff, CV1
    fresh.service()
    enc.pos += 2
    fresh.service()
    assert fresh.routing['cutoff'] == [10, 0, 0, 0]
    assert not (tmp_path / 'cv_routing.txt').exists(), 'saved only once the cell closes'
    enc.events.append((0, 'press'))
    enc.events.append((0, 'press'))
    fresh.service()
    assert (tmp_path / 'cv_routing.txt').read_text() == 'cutoff 10 0 0 0\n'


def test_the_panels_jack_turns_its_input_on_and_saves_it(fresh, tmp_path, monkeypatch):
    from bench.oled import FakeDisplay, FakeEncoder
    tulip = CvLocal()
    monkeypatch.setitem(sys.modules, 'tulip', tulip)
    fresh.CV_ROUTING_FILE = str(tmp_path / 'cv_routing.txt')
    fresh.amyboard.PRESS, fresh.amyboard.HELD = 'press', 'held'
    enc = FakeEncoder()
    fresh.rig[0] = fresh.PanelRig(FakeDisplay(), enc, 0)
    fresh.rig[0].splash_until = 0
    panel = fresh.rig[0].panel
    panel.page, panel.cv_in, panel.cv_cell = 'cv', True, -1      # the CV2 jack
    panel.last_input = fresh.now_ms()
    enc.events.append((0, 'press'))
    fresh.service()
    assert fresh.cv_inputs == [False, True] and tulip.calls == [(1,)]
    assert (tmp_path / 'cv_routing.txt').read_text() == 'inputs 0 1\n'

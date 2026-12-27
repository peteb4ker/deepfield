"""Unit tests for sketch.py's builders, its sound banks and its boot sequence."""
import itertools
import math
import subprocess
import sys
import types
from pathlib import Path

import pytest

SKETCH = Path(__file__).resolve().parents[1] / "sketch.py"
from bench import bundle
from bench.loader import load

sk_static = load(SKETCH)  # for parametrizing over the banks
PAD_KEYS = list(sk_static.PADS)
UNISON_PAD_KEYS = [k for k, v in sk_static.PADS.items() if v['voice'] in ('unison', 'wavetable')]
CHORD_KEYS = [k for k, v in sk_static.PADS.items() if v['voice'] == 'chord']
LEAD_KEYS = list(sk_static.LEADS)


def by_synth(messages, synth):
    return [m for m in messages if m.get('synth') == synth]


def osc_msgs(messages, synth, osc):
    return [m for m in by_synth(messages, synth) if m.get('osc') == osc]


def bus_msgs(messages, bus):
    return [m for m in messages if 'synth' not in m and m.get('bus') == bus]


def merged(messages, key):
    """Final value of a CtrlCoef dict across messages (later keys win)."""
    out = {}
    for m in messages:
        if isinstance(m.get(key), dict):
            out.update(m[key])
    return out


def wire(s):
    return [float(t) if t.strip() else None for t in s.split(',')]


# ---- Compiles for the board ----

def test_compiles_with_micropython_cross_compiler(tmp_path):
    """CPython accepts syntax MicroPython doesn't (e.g. {**a}); mpy-cross is the real parser.
    It compiles the bundle, as push.sh does."""
    exe = Path(sys.executable).with_name('mpy-cross')
    if not exe.exists():
        pytest.skip('mpy-cross not installed (uv sync --dev)')
    src = tmp_path / 'sketch_core.py'
    bundle.main([str(src), '--sketch', str(SKETCH)])
    result = subprocess.run([str(exe), '-o', str(tmp_path / 'sketch_core.mpy'), str(src)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# ---- One file for the board ----

def test_the_bundle_is_sketch_py_then_every_part_in_order():
    folder = SKETCH.parent / bundle.PARTS_DIR
    assert sorted(p.name for p in folder.glob('*.py')) == sorted(bundle.PARTS)
    text = bundle.source(SKETCH)
    marks = [line for line in text.splitlines() if line.startswith('# ==== ')]
    assert marks == ['# ==== sketch.py ===='] + ['# ==== %s/%s ====' % (bundle.PARTS_DIR, p) for p in bundle.PARTS]
    for path, piece in bundle.pieces(SKETCH):
        assert piece in text


def test_the_parts_import_nothing_at_module_level():
    """Every import is sketch.py's, so the bundle has one set; a part shares its names."""
    for path in bundle.parts(SKETCH):
        for line in path.read_text().splitlines():
            assert not line.startswith(('import ', 'from ')), (path.name, line)


def test_the_bundle_runs_as_the_loader_runs_the_parts():
    """The tests load the parts one after another (bench/loader.py); the board runs their
    joined text. Both must boot alike."""
    import builtins
    from bench import loader
    amy = loader.AmyStub()
    names = ('amy', 'gc') + loader.FIRMWARE_MODULES
    saved = {k: sys.modules.get(k) for k in names}
    sys.modules['amy'] = amy
    sys.modules['gc'] = loader.MicroGC()
    for k in loader.FIRMWARE_MODULES:
        sys.modules[k] = loader.Anything()
    g = {'__name__': 'sketch', '__builtins__': builtins}
    try:
        exec(compile(bundle.source(SKETCH), 'sketch_core.py', 'exec'), g)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    assert amy.sent == load(SKETCH).amy.sent


# ---- Boot ----

def test_boot_sends_exactly_boot_messages(sk):
    assert sk.amy.sent == sk.boot_messages()


def test_boot_sounds_exist(sk):
    assert sk.PAD_SOUND in sk.PADS
    assert sk.LEAD_SOUND in sk.LEADS


def test_boot_first_frees_the_firmwares_drum_kit(sk):
    """2026-12-09: nothing the firmware sets up stays allocated unless our patches use it.
    Freeing it first also frees its voice number, so the two lead sides get neighboring ones."""
    cleanup = sk.cleanup_messages()
    assert cleanup == [{'synth': sk.FIRMWARE_DRUM_SYNTH, 'num_voices': 0}] and sk.FIRMWARE_DRUM_SYNTH == 10
    assert sk.amy.sent[:len(cleanup)] == cleanup
    for pad, lead in itertools.product(PAD_KEYS, LEAD_KEYS):
        assert sk.boot_messages(pad, lead)[:len(cleanup)] == cleanup
    assert not [m for m in sk.boot_messages()[len(cleanup):] if m.get('synth') == sk.FIRMWARE_DRUM_SYNTH]


def test_boot_clears_each_synth_before_configuring_it(sk):
    for synth in (sk.PAD_SYNTH, sk.LEAD_SYNTH, sk.LEAD_R_SYNTH):
        msgs = by_synth(sk.amy.sent, synth)
        assert msgs[0] == {'synth': synth, 'num_voices': 0}
        assert 'oscs_per_voice' in msgs[1]


def test_boot_sets_the_space_after_both_parts_are_built(sk):
    """Building a synth can rewrite bus effects, so the space follows both parts."""
    sent = sk.amy.sent
    built = max(i for i, m in enumerate(sent) if 'oscs_per_voice' in m)
    fx = [i for i, m in enumerate(sent) if 'synth' not in m and m.get('bus') == sk.SPACE_BUS]
    assert fx and min(fx) > built


def test_every_part_plays_into_the_space(sk):
    """One shared reverb: both parts on the one bus (docs/decisions.md)."""
    assert {m['bus'] for m in sk.amy.sent if 'bus' in m} == {sk.SPACE_BUS}


def test_boot_ends_with_volumes_then_cv(sk):
    sent = sk.amy.sent
    vol = [i for i, m in enumerate(sent) if 'volume' in m]
    cv = [i for i, m in enumerate(sent) if 'cv_trigger' in m]
    assert [sent[i]['bus'] for i in vol] == [sk.SPACE_BUS]
    assert max(vol) < min(cv) == len(sent) - len(cv)


@pytest.mark.parametrize('pad,lead', list(itertools.product(PAD_KEYS, LEAD_KEYS)))
def test_every_sound_combination_boots(sk, pad, lead):
    msgs = sk.boot_messages(pad, lead)
    assert by_synth(msgs, sk.PAD_SYNTH)[0] == {'synth': sk.PAD_SYNTH, 'num_voices': 0}
    assert by_synth(msgs, sk.LEAD_SYNTH)[0] == {'synth': sk.LEAD_SYNTH, 'num_voices': 0}


def test_loop_without_a_panel_does_nothing(sk):
    assert sk.rig == [None]       # the stub firmware has no screen or encoder
    assert sk.loop(0) is None


# ---- Sound banks: a bad entry crashes boot, and the board then self-heals to the factory sketch ----

def test_pads_of_one_voice_share_one_schema(sk):
    by_voice = {}
    for k, v in sk.PADS.items():
        by_voice.setdefault(v['voice'], set()).add(frozenset(v))
    assert set(by_voice) <= {'unison', 'wavetable', 'chord'}
    for voice, schemas in by_voice.items():
        assert len(schemas) == 1, (voice, schemas)


def test_leads_of_one_voice_share_one_schema(sk):
    by_voice = {}
    for k, v in sk.LEADS.items():
        by_voice.setdefault(v['voice'], set()).add(frozenset(v))
    assert set(by_voice) <= {'unison', 'wavetable', 'pair'}
    for voice, schemas in by_voice.items():
        assert len(schemas) == 1, (voice, schemas)


SHARED_LEAD_KEYS = {'voice', 'level', 'glide_ms', 'cutoff_hz', 'resonance', 'filter_env_oct',
                    'amp_env', 'filter_env', 'drive', 'vel_oct', 'close_oct'}
SPACE_KEYS = {'chorus', 'reverb', 'eq', 'echo', 'echo_div'}   # the space's, never a patch's


@pytest.mark.parametrize('key', list(PAD_KEYS) + list(LEAD_KEYS))
def test_no_patch_sets_the_space(sk, key):
    p = sk.PADS[key] if key in sk.PADS else sk.LEADS[key]
    assert not SPACE_KEYS & set(p)


def test_the_space_values_are_in_range(sk):
    assert len(wire(sk.SPACE_CHORUS)) == 4 and len(wire(sk.SPACE_REVERB)) == 3
    assert len(wire(sk.SPACE_EQ)) == 3 and all(-15 <= v <= 15 for v in wire(sk.SPACE_EQ))
    level, _, max_ms, feedback, _ = wire(sk.SPACE_ECHO)
    assert 0 <= level < sk.THROW_ECHO_LEVEL <= 1 and 0 <= feedback < sk.THROW_ECHO_FEEDBACK < 1
    assert wire(sk.SPACE_REVERB)[0] < sk.THROW_REVERB_LEVEL <= 1
    assert wire(sk.SPACE_CHORUS)[0] < sk.THROW_CHORUS_LEVEL <= 1
    assert sk.echo_ms(sk.SPACE_ECHO_DIV, sk.TEMPO_RANGE[0]) <= max_ms, 'AMY cannot delay past max_ms'


@pytest.mark.parametrize('key', LEAD_KEYS)
def test_every_lead_has_the_keys_lead_messages_reads(sk, key):
    assert SHARED_LEAD_KEYS <= set(sk.LEADS[key])


def check_voice_ranges(p):
    assert isinstance(p['copies'], int) and 2 <= p['copies'] <= 16
    assert p['layers'] in (1, 2, 3, 4)
    assert -2 <= p['layer_oct'] <= 2
    assert 0 < p['cents'] <= 50
    assert 0 < p['width'] <= 1
    assert 0 < p['level'] <= 2
    assert 20 <= p['cutoff_hz'] <= 16000
    assert 0.5 <= p['resonance'] <= 8


@pytest.mark.parametrize('key', UNISON_PAD_KEYS)
def test_pad_values_in_range(sk, key):
    p = sk.PADS[key]
    check_voice_ranges(p)
    assert 0 < p['attack_ms'] <= 10000 and 0 < p['release_ms'] <= 15000
    assert 0 <= p['lfo_oct'] <= 2
    assert 0 <= p['pan_lfo_depth'] <= 0.5
    assert 0 <= p['filter_sustain'] <= 1


@pytest.mark.parametrize('key', LEAD_KEYS)
def test_lead_values_in_range(sk, key):
    p = sk.LEADS[key]
    if p['voice'] in ('unison', 'wavetable'):
        check_voice_ranges(p)
    else:
        assert 0 < p['level'] <= 2
        assert 20 <= p['cutoff_hz'] <= 16000 and 0.5 <= p['resonance'] <= 8
        assert 0 < p['detune_lfo_hz'] <= 20 and 0 <= p['detune_cents'] <= 100
        assert 0 < p['drive'] <= 16 and 0 <= p['drive_vel'] <= 5
        assert p['drive'] * 2 ** p['drive_vel'] <= 16, 'AMY caps drive at 16 (DIST_MAX_DRIVE)'
    assert 0 <= p['glide_ms'] <= 1000
    for env in (p['amp_env'], p['filter_env']):
        values = wire(env)
        assert len(values) % 2 == 0 and None not in values, env
        assert all(0 <= lvl <= 1 for lvl in values[1::2]), env
    assert 0 <= p['drive'] <= 10


# ---- unison_grid / stereo_unison ----

def side_detunes(sk, copies, cents):
    n_left, n_right, l_sp, r_sp, l_off, r_off = sk.unison_grid(copies, cents)
    return [l_off + i * l_sp for i in range(n_left)], [r_off + i * r_sp for i in range(n_right)]


@pytest.mark.parametrize('copies', range(2, 17))
@pytest.mark.parametrize('cents', [5, 12, 18, 25])
def test_unison_grid_spreads_unevenly_within_the_detune(sk, copies, cents):
    n_left, n_right, *_ = sk.unison_grid(copies, cents)
    assert n_left + n_right == copies and n_left - n_right in (0, 1)
    left, right = side_detunes(sk, copies, cents)
    d = cents / 1200
    assert min(left) == pytest.approx(-d) and max(left + right) <= d + 1e-12
    assert all(abs(x) <= d + 1e-12 for x in left + right)
    detunes = sorted(left + right)
    assert all(b - a > 1e-6 for a, b in zip(detunes, detunes[1:])), 'no two copies line up'
    if n_right > 1:
        steps = {round(b - a, 9) for a, b in zip(detunes, detunes[1:])}
        assert len(steps) > 1, 'uneven: the gaps between copies differ'


def test_unison_grid_single_copy_has_no_spacing(sk):
    assert sk.unison_grid(1, 10) == (1, 0, 0, 0, -10 / 1200, 10 / 1200)


def test_two_copies_sit_at_the_spread_edges(sk):
    left, right = side_detunes(sk, 2, 6)
    assert left == pytest.approx([-6 / 1200]) and right == pytest.approx([6 / 1200])


def test_stereo_unison_builds_a_panned_pair(sk):
    msgs = sk.stereo_unison(5, 6, 12, 0.8, 0.7, 0.2, layers=2, layer_oct=-1.0, resonance=1.5)
    left, right = msgs
    assert (left['osc'], right['osc']) == (sk.OSC_L, sk.OSC_R)
    assert left['pan'] == pytest.approx(0.1) and right['pan'] == pytest.approx(0.9)
    n_left, n_right, l_sp, r_sp, left_off, right_off = sk.unison_grid(6, 12)
    assert left['unison'] == [n_left * 2, l_sp, left_off, 1, 2, -1.0]
    assert right['unison'] == [n_right * 2, r_sp, right_off, 1, 2, -1.0]
    for m in msgs:
        assert m['synth'] == 5
        assert m['wave'] == 'SAW_DOWN'
        assert m['amp'] == {'const': 0.7, 'vel': 0.2}
        assert m['resonance'] == 1.5


def test_stereo_unison_defaults_to_one_layer(sk):
    left, _ = sk.stereo_unison(1, 4, 7, 1.0, 0.7, 0)
    assert left['unison'][0] == 2 and left['unison'][4:] == [1, 0.0]
    assert left['pan'] == 0


# ---- Pad ----

@pytest.fixture
def pad(sk):
    return sk.PADS[sk.PAD_SOUND]


def test_pad_builds_voices_on_its_bus(sk, pad):
    msgs = sk.pad_messages(pad)
    assert msgs[1] == {'synth': sk.PAD_SYNTH, 'num_voices': sk.PAD_VOICES, 'oscs_per_voice': 4,
                       'bus': sk.SPACE_BUS}
    assert {'synth': sk.PAD_SYNTH, 'synth_level': pad['level']} in msgs


def test_pad_lfos(sk, pad):
    msgs = sk.pad_messages(pad)
    (lfo,) = osc_msgs(msgs, sk.PAD_SYNTH, sk.OSC_LFO)
    (lfo2,) = osc_msgs(msgs, sk.PAD_SYNTH, sk.OSC_LFO2)
    assert (lfo['wave'], lfo['freq']) == ('SINE', sk.drift_hz(sk.TEMPO_BPM))
    assert (lfo2['wave'], lfo2['freq']) == ('SINE', sk.drift_hz(sk.TEMPO_BPM))
    assert lfo2['phase'] == sk.PAN_DRIFT_PHASE
    for osc in (sk.OSC_L, sk.OSC_R):
        (base,) = [m for m in osc_msgs(msgs, sk.PAD_SYNTH, osc) if 'unison' in m]
        assert base['mod_source'] == [sk.OSC_LFO, sk.OSC_LFO2]


def test_pad_envelopes(sk, pad):
    left = [m for m in osc_msgs(sk.pad_messages(pad), sk.PAD_SYNTH, sk.OSC_L) if 'bp0' in m][0]
    assert wire(left['bp0']) == [pad['attack_ms'], 1, sk.PAD_DECAY_MS, sk.PAD_SUSTAIN,
                                 pad['release_ms'], 0]
    assert wire(left['bp1']) == [pad['attack_ms'] * 2, 1, sk.PAD_FILTER_DECAY_MS,
                                 pytest.approx(pad['filter_sustain']), pad['release_ms'], 0]


def test_pad_filter_and_pan_move_the_sides_against_each_other(sk, pad):
    msgs = sk.pad_messages(pad)
    ff = {o: merged(osc_msgs(msgs, sk.PAD_SYNTH, o), 'filter_freq') for o in (sk.OSC_L, sk.OSC_R)}
    pan = {o: merged(osc_msgs(msgs, sk.PAD_SYNTH, o), 'pan') for o in (sk.OSC_L, sk.OSC_R)}
    assert ff[sk.OSC_L]['mod0'] == pad['lfo_oct'] == -ff[sk.OSC_R]['mod0']
    assert pan[sk.OSC_L]['mod1'] == pad['pan_lfo_depth'] == -pan[sk.OSC_R]['mod1']
    assert pan[sk.OSC_L]['const'] == pytest.approx(0.5 - pad['width'] / 2)
    assert pan[sk.OSC_R]['const'] == pytest.approx(0.5 + pad['width'] / 2)
    for o in (sk.OSC_L, sk.OSC_R):
        assert ff[o]['ext0'] == ff[o]['ext1'] == 0            # no CV routed: CV does nothing
        assert ff[o]['const'] == sk.designed_cutoff(pad) and ff[o]['vel'] == pad['vel_oct']
        assert ff[o]['note'] == sk.FILTER_KEY_TRACK
        assert ff[o]['eg1'] == pad['filter_env_oct']


def test_a_part_leaves_the_space_alone(sk, pad, lead):
    assert not [m for m in sk.pad_messages(pad) + sk.lead_messages(lead) if 'synth' not in m]


def test_the_space_is_its_constants_with_the_echo_at_the_tempo(sk):
    fx = {}
    for m in sk.space_messages(120):
        assert m['bus'] == sk.SPACE_BUS
        fx.update(m)
    assert (fx['chorus'], fx['reverb'], fx['eq']) == (sk.SPACE_CHORUS, sk.SPACE_REVERB, sk.SPACE_EQ)
    assert wire(fx['echo'])[1] == sk.echo_ms(sk.SPACE_ECHO_DIV, 120)


# ---- Lead ----

@pytest.fixture
def lead(sk):
    return dict(sk.LEADS[sk.LEAD_SOUND])


@pytest.mark.parametrize('div,bpm,ms', [(0.75, 124, 362), (0.75, 120, 375), (1, 120, 500), (0.5, 128, 234)])
def test_echo_ms(sk, div, bpm, ms):
    assert sk.echo_ms(div, bpm) == ms


def test_echo_wire_fills_in_the_time(sk):
    assert sk.echo_wire('0.25,,600,0.4,0.3', 362) == '0.25,362,600,0.4,0.3'


def test_echo_wire_rejects_a_short_string(sk):
    with pytest.raises(ValueError):
        sk.echo_wire('0.25,,600', 362)


SIDES = (sk_static.LEAD_SYNTH, sk_static.LEAD_R_SYNTH)


def test_unison_lead_is_two_sides_on_its_bus(sk, lead):
    """Each stereo side is its own synth, so AMY renders the two on different cores. Built with one
    voice each, then resized, their voice numbers interleave (tests/test_sim.py)."""
    msgs = sk.lead_messages(lead)
    assert msgs[:6] == [{'synth': s, 'num_voices': 0} for s in SIDES] + [
        {'synth': s, 'num_voices': n, 'oscs_per_voice': 2, 'bus': sk.SPACE_BUS}
        for n in (1, sk.LEAD_VOICES) for s in SIDES]
    assert sk.lead_synths(lead) == SIDES
    for s in SIDES:
        assert {'synth': s, 'portamento': lead['glide_ms']} in msgs
        assert {'synth': s, 'synth_level': lead['level']} in msgs
    assert sk.LEAD_R_SYNTH > 16, 'no MIDI channel may reach the right side directly'


def test_lead_voice(sk, lead):
    msgs = sk.lead_messages(lead)
    sides = []
    for s in SIDES:
        (vib,) = osc_msgs(msgs, s, sk.LEAD_VIBRATO)
        assert vib['freq'] == lead['vibrato_hz'] and vib['wave'] == sk.amy.SINE
        (m,) = osc_msgs(msgs, s, sk.LEAD_SAW)
        assert m['bp0'] == lead['amp_env'] and m['bp1'] == lead['filter_env']
        assert m['filter_freq'] == {'const': sk.designed_cutoff(lead), 'note': sk.FILTER_KEY_TRACK, 'vel': lead['vel_oct'],
                                    'eg1': lead['filter_env_oct'], 'ext0': 0, 'ext1': 0}
        assert m['freq'] == {'mod0': lead['vibrato_oct']}
        assert m['mod_source'] == sk.LEAD_VIBRATO
        sides.append(m)
    # the same stereo pair the one-synth lead had: left on synth 2, right on the other side
    pair = sk.stereo_unison(sk.LEAD_SYNTH, lead['copies'], lead['cents'], lead['width'], sk.OSC_AMP,
                            sk.LEAD_VEL_SENS, layers=lead['layers'], layer_oct=lead['layer_oct'])
    for m, ref in zip(sides, pair):
        assert (m['unison'], m['pan'], m['amp']) == (ref['unison'], ref['pan'], ref['amp'])
    assert sides[0]['pan'] < 0.5 < sides[1]['pan']


def test_ch_2_notes_and_the_pedal_reach_both_lead_sides(sk, lead):
    msgs = sk.lead_messages(lead)
    maps = [m for m in msgs if 'midi_note_cmd' in m or 'midi_cc' in m]
    assert maps == sk.lead_link_messages()
    assert all(m['synth'] == sk.LEAD_SYNTH for m in maps)
    (notes,) = [m['midi_note_cmd'] for m in maps if 'midi_note_cmd' in m]
    assert notes == '-1,0,0,1,0,i2n%nl%vZi18n%nl%v'
    assert [m['midi_cc'] for m in maps if 'midi_cc' in m] == ['64,0,0,127,0,i18ip%V']
    # the maps come after the rebuild, which clears synth 2's old ones
    built = max(i for i, m in enumerate(msgs) if m.get('num_voices'))
    assert min(msgs.index(m) for m in maps) > built


@pytest.mark.parametrize('drive', [0, 2.0])
def test_a_unison_lead_voice_has_its_own_soft_clip(sk, lead, drive):
    """Grit drives it, so it's always there: the patch's drive, or the clean drive for 0."""
    lead['drive'] = drive
    for s in SIDES:
        (m,) = osc_msgs(sk.lead_messages(lead), s, sk.LEAD_SAW)
        assert (m['dist_clip'], m['dist_drive']) == (1, drive or sk.GRIT_CLEAN_DRIVE)


# ---- Output and CV ----

def test_output_messages_put_a_soft_clipper_before_the_bus_volume(sk):
    assert sk.output_messages(3.0, 0.5) == [
        {'bus': sk.SPACE_BUS, 'dist_clip': 1, 'dist_drive': 0.5, 'dist_mix': 1},
        {'bus': sk.SPACE_BUS, 'volume': 3.0}]


def test_output_messages_default_to_the_named_constants(sk):
    msgs = sk.output_messages()
    assert [m['volume'] for m in msgs if 'volume' in m] == [sk.OUTPUT_VOLUME]
    assert [m['dist_drive'] for m in msgs if 'dist_drive' in m] == [sk.SOFT_CLIP_DRIVE]


def test_zero_drive_turns_the_clipper_off(sk):
    msgs = sk.output_messages(3.0, 0)
    assert [m for m in msgs if 'dist_clip' in m] == [{'bus': sk.SPACE_BUS, 'dist_clip': 0}]


def test_soft_clip_drive_is_in_amys_range(sk):
    assert 0 < sk.SOFT_CLIP_DRIVE <= 16   # amy.DIST_MAX_DRIVE


def test_cv_messages_clear_triggers_when_cv1_drives_the_filter(sk):
    assert sk.cv_messages(False) == [{'cv_trigger': '0'}]


def test_cv_messages_lead_gate(sk):
    msgs = sk.cv_messages(True)
    assert msgs[0] == {'cv_trigger': '0'}
    offset = (sk.ZERO_VOLT_NOTE - 69) / 12.0
    assert msgs[1] == {'cv_trigger': '0,2.5,1.0,1,1.0,%.4f,i2l1n%%v' % offset}
    assert msgs[2] == {'cv_trigger': '0,1.0,2.5,i2l0'}


def test_send_all_sends_in_order(sk):
    before = len(sk.amy.sent)
    sk.send_all([{'bus': 3, 'volume': 1}, {'bus': 3, 'volume': 2}])
    assert sk.amy.sent[before:] == [{'bus': 3, 'volume': 1}, {'bus': 3, 'volume': 2}]
    del sk.amy.sent[before:]


# ---- The 'pair' lead voice (Sirens) ----

PAIR_KEYS = [k for k in LEAD_KEYS if sk_static.LEADS[k]['voice'] == 'pair']


@pytest.fixture(params=PAIR_KEYS)
def pair(sk, request):
    return dict(sk.LEADS[request.param])


def test_there_is_a_pair_lead():
    assert PAIR_KEYS, 'Sirens (decided 2026-12-02) should be in the bank'


def test_pair_voice_is_one_mono_chain(sk, pair):
    msgs = sk.lead_messages(pair)
    assert msgs[:3] == [{'synth': sk.LEAD_SYNTH, 'num_voices': 0}, {'synth': sk.LEAD_R_SYNTH, 'num_voices': 0},
                        {'synth': sk.LEAD_SYNTH, 'num_voices': sk.LEAD_VOICES, 'oscs_per_voice': 4, 'bus': sk.SPACE_BUS}]
    assert sk.lead_synths(pair) == (sk.LEAD_SYNTH,)
    assert not by_synth(msgs, sk.LEAD_R_SYNTH)[1:], 'a mono chain has no right side'
    assert not [m for m in msgs if 'midi_note_cmd' in m or 'midi_cc' in m], 'ch 2 plays synth 2 directly'
    (head,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_HEAD)
    (a,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_A)
    (b,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_B)
    assert head['wave'] == sk.amy.SILENT and head['chained_osc'] == sk.PAIR_A and a['chained_osc'] == sk.PAIR_B
    assert 'chained_osc' not in b, 'the chain ends at the second saw'
    assert head['pan'] == 0.5


def test_pair_head_shapes_and_saturates_the_whole_voice(sk, pair):
    (head,) = osc_msgs(sk.lead_messages(pair), sk.LEAD_SYNTH, sk.PAIR_HEAD)
    assert head['bp0'] == pair['amp_env']
    assert head['amp'] == {'const': 1, 'vel': sk.LEAD_VEL_SENS}
    assert head['dist_clip'] == 1
    assert head['dist_drive'] == {'const': pair['drive'], 'vel': pair['drive_vel']}


def test_pair_filter_sits_on_the_sum_of_the_saws(sk, pair):
    msgs = sk.lead_messages(pair)
    (a,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_A)
    (b,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_B)
    assert a['filter_type'] == sk.amy.FILTER_LPF24 and a['bp1'] == pair['filter_env']
    assert a['filter_freq'] == {'const': sk.designed_cutoff(pair), 'note': sk.FILTER_KEY_TRACK, 'vel': pair['vel_oct'],
                                'eg1': pair['filter_env_oct'], 'ext0': 0, 'ext1': 0}
    assert 'filter_type' not in b, 'a second filter would double the slope'


def test_pair_lfo_detunes_the_saws_in_opposite_directions(sk, pair):
    msgs = sk.lead_messages(pair)
    (lfo,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_LFO)
    assert lfo['wave'] == sk.amy.SINE and lfo['freq'] == pair['detune_lfo_hz']
    (a,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_A)
    (b,) = osc_msgs(msgs, sk.LEAD_SYNTH, sk.PAIR_B)
    d = pair['detune_cents'] / 1200
    assert a['freq'] == {'mod0': d} and b['freq'] == {'mod0': -d}
    assert a['mod_source'] == b['mod_source'] == sk.PAIR_LFO
    assert a['wave'] == b['wave'] == sk.amy.SAW_DOWN


def test_pair_saws_ignore_velocity_so_only_the_head_responds(sk, pair):
    msgs = sk.lead_messages(pair)
    for osc in (sk.PAIR_A, sk.PAIR_B):
        (m,) = osc_msgs(msgs, sk.LEAD_SYNTH, osc)
        assert m['amp'] == {'const': sk.OSC_AMP, 'vel': 0}


# ---- Program changes ----

BOOTED = {'pad': 'abyss', 'lead': 'hook'}


def test_every_bank_entry_is_a_built_sound(sk):
    assert set(sk.PAD_BANK) == set(sk.PADS)
    assert set(sk.LEAD_BANK) == set(sk.LEADS)


def test_programs_count_from_one(sk):
    assert sk.FIRST_PROGRAM == 1


@pytest.mark.parametrize('n', range(len(PAD_KEYS)))
def test_pc_on_the_pad_channel_rebuilds_that_pad(sk, n):
    playing, msgs = sk.program_change(sk.PAD_CHANNEL, n + 1, BOOTED)
    name = sk.PAD_BANK[n]
    assert playing == {'pad': name, 'lead': 'hook'}
    assert msgs == sk.pad_messages(sk.PADS[name]) + sk.space_messages()


@pytest.mark.parametrize('n', range(len(LEAD_KEYS)))
def test_pc_on_the_lead_channel_rebuilds_that_lead(sk, n):
    playing, msgs = sk.program_change(sk.LEAD_CHANNEL, n + 1, BOOTED)
    name = sk.LEAD_BANK[n]
    assert playing == {'pad': 'abyss', 'lead': name}
    assert msgs == sk.lead_messages(sk.LEADS[name]) + sk.space_messages()


@pytest.mark.parametrize('channel,program', [(1, 0), (1, 10), (1, 127), (2, 0), (2, 6), (2, 127)])
def test_pc_past_the_bank_keeps_the_sound_but_still_rebuilds_it(sk, channel, program):
    """AMY has already loaded its own preset, so 'keep' means rebuild what was playing."""
    playing, msgs = sk.program_change(channel, program, BOOTED)
    assert playing == BOOTED
    expected = sk.pad_messages(sk.PADS['abyss']) if channel == 1 else sk.lead_messages(sk.LEADS['hook'])
    assert msgs == expected + sk.space_messages(), 'the preset rewrote the chorus and EQ: the space goes back'


def test_pc_on_another_channel_does_nothing(sk):
    assert sk.program_change(10, 1, BOOTED) == (BOOTED, [])


def test_program_change_does_not_change_its_argument(sk):
    before = dict(BOOTED)
    sk.program_change(sk.PAD_CHANNEL, 1, BOOTED)
    assert BOOTED == before


class FakeMidi:
    def __init__(self):
        self.MIDI_CALLBACKS = set()

    def add_callback(self, fn):
        self.MIDI_CALLBACKS.add(fn)

    def remove_callback(self, fn):
        self.MIDI_CALLBACKS.remove(fn)


def test_boot_listens_for_program_changes_once_across_restarts(fresh):
    """restart_sketch re-runs the sketch in the same firmware: replace the old handler, don't stack."""
    fake = FakeMidi()
    fresh.midi = fake
    fresh.listen_for_program_changes()
    fresh.listen_for_program_changes()
    assert fake.MIDI_CALLBACKS == {fresh.on_midi}


def test_on_midi_switches_and_tracks_the_playing_sound(fresh):
    fresh.amy.sent.clear()
    fresh.playing = dict(BOOTED)
    fresh.on_midi(bytes([0xC0, 1]))                  # ch 1, PC 1
    assert fresh.playing['pad'] == fresh.PAD_BANK[0]
    assert fresh.amy.sent == fresh.pad_messages(fresh.PADS[fresh.PAD_BANK[0]]) + fresh.space_messages()
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0xC1, 3]))                  # ch 2, PC 3
    assert fresh.playing == {'pad': fresh.PAD_BANK[0], 'lead': fresh.LEAD_BANK[2]}
    assert fresh.amy.sent == fresh.lead_messages(fresh.LEADS[fresh.LEAD_BANK[2]]) + fresh.space_messages()


@pytest.mark.parametrize('message', [b'\x90\x3c\x64', b'\xb0\x0a\x10', b'\xb0\x40\x7f',
                                     b'\xb2\x4a\x10', b'\xb0\x4a', b'\xf8', b'\xc0'])
def test_on_midi_ignores_everything_but_program_changes_and_expression_ccs(fresh, message):
    """Notes, other CCs (incl. the sustain pedal), expression CCs on ch 3, short messages, clock."""
    fresh.amy.sent.clear()
    fresh.on_midi(message)
    assert fresh.amy.sent == []


def test_on_midi_survives_a_failing_rebuild(fresh, monkeypatch):
    def boom(*a):
        raise RuntimeError('boom')
    monkeypatch.setattr(fresh, 'program_change', boom)
    fresh.on_midi(bytes([0xC0, 1]))                  # must not raise


# ---- Expression CCs ----

def merged_coef(messages, synth, osc, key):
    out = {}
    for m in messages:
        if m.get('synth') == synth and m.get('osc') == osc and key in m:
            out = dict(out, **m[key]) if isinstance(m[key], dict) else {'const': m[key]}
    return out


def test_the_expression_ccs_are_a_fixed_set_per_part(sk):
    assert sk.EXPRESSION_CCS == (71, 74, 75, 76, 77, 91, 93)


@pytest.mark.parametrize('cc,level,top', [(91, 'SPACE_REVERB', 'THROW_REVERB_LEVEL'),
                                          (93, 'SPACE_CHORUS', 'THROW_CHORUS_LEVEL')])
def test_a_space_cc_runs_its_level_from_the_space_as_built_to_the_top(sk, cc, level, top):
    name = {91: 'reverb', 93: 'chorus'}[cc]
    def sent(v):
        (m,) = sk.cc_messages(cc, v, {'pad': 'abyss', 'lead': 'hook'})
        assert m['bus'] == sk.SPACE_BUS and set(m) == {'bus', name}
        assert ',' not in m[name], 'only the level: the rest of the effect stays as built'
        return float(m[name])
    assert sent(0) == pytest.approx(wire(getattr(sk, level))[0], abs=1e-3)
    assert sent(127) == pytest.approx(getattr(sk, top), abs=1e-3)
    assert sent(0) < sent(64) < sent(127)


@pytest.mark.parametrize('pad', UNISON_PAD_KEYS + CHORD_KEYS)
def test_cc_71_moves_the_pad_cutoff_two_octaves_either_way(sk, pad):
    p = sk.PADS[pad]
    def cutoff(v):
        msgs = sk.cc_messages(71, v, {'pad': pad, 'lead': 'hook'})
        assert [(m['synth'], m['osc']) for m in msgs] == [(sk.PAD_SYNTH, sk.OSC_L), (sk.PAD_SYNTH, sk.OSC_R)]
        return msgs[0]['filter_freq']['const']
    assert cutoff(64) == pytest.approx(sk.designed_cutoff(p), rel=0.02)
    assert cutoff(0) == pytest.approx(sk.designed_cutoff(p) / 2 ** sk.PAD_CUTOFF_OCT, rel=0.02)
    assert cutoff(127) == pytest.approx(sk.designed_cutoff(p) * 2 ** sk.PAD_CUTOFF_OCT, rel=0.02)


def test_cc_71_keeps_the_cv_routing(sk):
    routing = {'cutoff': [100, -50, 0, 0]}
    (m, _) = sk.cc_messages(71, 64, {'pad': 'glow', 'lead': 'hook'}, routing)
    built = osc_msgs(sk.pad_messages(sk.PADS['glow'], routing=routing), sk.PAD_SYNTH, sk.OSC_L)
    (base,) = [b for b in built if 'filter_freq' in b]
    assert m['filter_freq']['const'] == pytest.approx(base['filter_freq']['const'])


@pytest.mark.parametrize('value,expected', [(0, -1), (64, 0), (127, 1), (32, -0.5)])
def test_centered(sk, value, expected):
    assert sk.centered(value) == pytest.approx(expected)


@pytest.mark.parametrize('lead', LEAD_KEYS)
@pytest.mark.parametrize('value', [0, 64, 127])
def test_brightness_moves_the_lead_cutoff_around_the_patch(sk, lead, value):
    p = sk.LEADS[lead]
    octaves = {0: -p['close_oct'], 64: 0, 127: sk.BRIGHTNESS_OCT}[value]
    msgs = sk.cc_messages(74, value, {'pad': 'abyss', 'lead': lead})
    oscs = sk.lead_filter_oscs(p)
    assert [(m['synth'], m['osc']) for m in msgs] == list(oscs)
    assert [m['synth'] for m in msgs] == list(sk.lead_synths(p))
    for m in msgs:
        assert m['filter_freq'] == {'const': pytest.approx(sk.designed_cutoff(p) * 2 ** octaves)}


@pytest.mark.parametrize('lead', LEAD_KEYS)
def test_brightness_at_64_matches_the_built_lead(sk, lead):
    built = sk.lead_messages(sk.LEADS[lead])
    for m in sk.cc_messages(74, 64, {'pad': 'abyss', 'lead': lead}):
        assert merged_coef(built, m['synth'], m['osc'], 'filter_freq')['const'] == pytest.approx(m['filter_freq']['const'])


@pytest.mark.parametrize('lead', LEAD_KEYS)
def test_echo_throw_runs_from_the_space_echo_to_the_throw(sk, lead):
    level, _, _, feedback, _ = sk.SPACE_ECHO.split(',')
    def echo(v):
        (m,) = sk.cc_messages(75, v, {'pad': 'abyss', 'lead': lead})
        assert m['bus'] == sk.SPACE_BUS
        f = m['echo'].split(',')
        assert f[1] == f[2] == f[4] == ''          # time, buffer and filter untouched
        return float(f[0]), float(f[3])
    assert echo(0) == (pytest.approx(float(level), abs=1e-3), pytest.approx(float(feedback), abs=1e-3))
    assert echo(127) == (pytest.approx(sk.THROW_ECHO_LEVEL), pytest.approx(sk.THROW_ECHO_FEEDBACK))
    assert sk.THROW_ECHO_FEEDBACK < 0.85   # the tail must die away


@pytest.mark.parametrize('pad', UNISON_PAD_KEYS)
@pytest.mark.parametrize('value,depth', [(0, 0), (64, 1), (127, 2)])
def test_movement_scales_the_pad_drift(sk, pad, value, depth):
    p = sk.PADS[pad]
    msgs = sk.cc_messages(76, value, {'pad': pad, 'lead': 'hook'})
    for osc, sign in ((sk.OSC_L, 1), (sk.OSC_R, -1)):
        assert merged_coef(msgs, sk.PAD_SYNTH, osc, 'filter_freq') == {'mod0': pytest.approx(sign * p['lfo_oct'] * depth)}
        assert merged_coef(msgs, sk.PAD_SYNTH, osc, 'pan') == {'mod1': pytest.approx(sign * p['pan_lfo_depth'] * depth)}


@pytest.mark.parametrize('pad', UNISON_PAD_KEYS)
def test_movement_at_64_matches_the_built_pad(sk, pad):
    built = sk.pad_messages(sk.PADS[pad])
    msgs = sk.cc_messages(76, 64, {'pad': pad, 'lead': 'hook'})
    for osc in (sk.OSC_L, sk.OSC_R):
        assert merged_coef(built, sk.PAD_SYNTH, osc, 'filter_freq')['mod0'] == pytest.approx(merged_coef(msgs, sk.PAD_SYNTH, osc, 'filter_freq')['mod0'])
        assert merged_coef(built, sk.PAD_SYNTH, osc, 'pan')['mod1'] == pytest.approx(merged_coef(msgs, sk.PAD_SYNTH, osc, 'pan')['mod1'])


@pytest.mark.parametrize('lead', LEAD_KEYS)
@pytest.mark.parametrize('value', [0, 127])
def test_grit_drives_the_lead_voice_clip_and_turns_the_lead_down(sk, lead, value):
    """Grit is the lead's own: it never touches the shared bus (the pad stays clean)."""
    p = sk.LEADS[lead]
    msgs = sk.cc_messages(77, value, {'pad': 'abyss', 'lead': lead})
    assert not [m for m in msgs if 'bus' in m]
    expected = (p['drive'] or sk.GRIT_CLEAN_DRIVE) if value == 0 else sk.GRIT_MAX_DRIVE
    drives = [m['dist_drive'] for m in msgs if 'dist_drive' in m]
    assert drives and all((d['const'] if isinstance(d, dict) else d) == pytest.approx(expected) for d in drives)
    levels = [m['synth_level'] for m in msgs if 'synth_level' in m]
    assert len(levels) == len(sk.lead_synths(p))
    if value == 0:
        assert levels[0] == pytest.approx(p['level'])   # clean = exactly the patch as built
    else:
        assert 0.2 * p['level'] < levels[0] < p['level']
    assert sk.GRIT_MAX_DRIVE <= 16   # AMY's cap


def test_grit_keeps_the_sirens_velocity_drive(sk):
    (head,) = [m for m in sk.cc_messages(77, 100, {'pad': 'abyss', 'lead': 'sirens'}) if 'dist_drive' in m]
    assert head['osc'] == sk.PAIR_HEAD and head['dist_drive']['vel'] == sk.LEADS['sirens']['drive_vel']


def test_soft_clip_matches_amys_curve(sk):
    assert sk.soft_clip(0.5) == pytest.approx(0.5 - 0.125 / 3)
    assert sk.soft_clip(1.0) == sk.soft_clip(3.0) == pytest.approx(2 / 3)


def test_expression_messages_reapply_every_cc_in_order(sk):
    playing = {'pad': 'glow', 'lead': 'sirens'}
    ccs = {77: 10, 74: 100}
    assert sk.expression_messages(ccs, playing) == sk.cc_messages(74, 100, playing) + sk.cc_messages(77, 10, playing)
    assert sk.expression_messages({}, playing) == []


@pytest.mark.parametrize('status', [0xB0, 0xB1])   # ch 1 or 2
def test_on_midi_applies_an_expression_cc_and_remembers_it(fresh, status):
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([status, 74, 100]))
    assert fresh.ccs == {74: 100}
    assert fresh.amy.sent == fresh.cc_messages(74, 100, fresh.playing)


def test_a_program_change_keeps_the_ccs(fresh):
    fresh.on_midi(bytes([0xB1, 74, 20]))
    fresh.on_midi(bytes([0xB0, 76, 0]))
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0xC1, 3]))              # ch 2: Sirens
    playing = fresh.playing
    assert fresh.amy.sent == (fresh.lead_messages(fresh.LEADS['sirens']) + fresh.space_messages()
                              + fresh.cc_messages(74, 20, playing) + fresh.cc_messages(76, 0, playing))


def test_until_a_cc_arrives_a_program_change_sends_only_the_patch(fresh):
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0xC0, 1]))
    assert fresh.amy.sent == fresh.pad_messages(fresh.PADS[fresh.PAD_BANK[0]]) + fresh.space_messages()


# ---- Dub, the chord pad (a pad-bank sound with voice='chord') ----



def test_new_patches_take_the_next_program_number(sk):
    assert sk.PAD_BANK == ('glow', 'abyss', 'dub', 'pluck', 'organ', 'keys', 'strings', 'bend', 'vowel')
    assert sk.LEAD_BANK == ('saw', 'hook', 'sirens', 'soft', 'vox')
    assert {sk.PADS[k]['voice'] for k in sk.PADS} == {'unison', 'wavetable', 'chord'}


def test_there_are_only_two_parts(sk):
    assert not [n for n in dir(sk) if n.startswith('STAB')]
    assert (sk.PAD_SYNTH, sk.LEAD_SYNTH, sk.SPACE_BUS) == (1, 2, 0)
    assert sorted(sk.held) == [sk.PAD_CHANNEL, sk.LEAD_CHANNEL]


@pytest.mark.parametrize('key', CHORD_KEYS)
def test_chord_pad_values_in_range(sk, key):
    p = sk.PADS[key]
    assert 1 <= len(p['chord']) <= 3 and all(0 < s < 24 for s in p['chord'])
    assert 2 <= p['copies'] and p['copies'] // 2 * (1 + len(p['chord'])) <= 8, 'AMY renders at most 8 copies an osc'
    # level up to 2: a sparse stack (Organ: 6 triangle copies, Dub 16 saws) needs more gain to match
    assert 0 <= p['cents'] <= 50 and 0 <= p['width'] <= 1 and 0 < p['level'] <= 2
    assert 20 <= p['cutoff_hz'] <= 8000 and 0.5 <= p['resonance'] <= 8
    for env in (p['amp_env'], p['filter_env']):
        values = wire(env)
        assert len(values) % 2 == 0 and None not in values and all(0 <= v <= 1 for v in values[1::2]), env


@pytest.mark.parametrize('key', CHORD_KEYS)
def test_a_chord_voice_is_a_whole_chord_on_the_stereo_pair(sk, key):
    p = sk.PADS[key]
    msgs = sk.pad_messages(p)
    assert msgs == sk.chord_pad_messages(p)
    assert msgs[0] == {'synth': sk.PAD_SYNTH, 'num_voices': 0}
    assert msgs[1] == {'synth': sk.PAD_SYNTH, 'num_voices': sk.CHORD_VOICES, 'oscs_per_voice': 2,
                       'bus': sk.SPACE_BUS}
    assert not [m for m in msgs if m.get('osc') in (sk.OSC_LFO, sk.OSC_LFO2)], 'no drift LFOs on a chord voice'
    groups = 1 + len(p['chord'])
    pans = []
    for osc in (sk.OSC_L, sk.OSC_R):
        (base,) = [m for m in osc_msgs(msgs, sk.PAD_SYNTH, osc) if 'unison' in m]
        count, spacing, offset, blend, n_groups = base['unison'][:5]
        assert n_groups == groups and count == groups * (p['copies'] // 2)
        assert base['unison'][5:] == [s / 12.0 for s in p['chord']]
        assert base['filter_type'] == sk.amy.FILTER_LPF24 and base['bp1'] == p['filter_env']
        assert base['amp']['vel'] == sk.CHORD_VEL_SENS
        pans.append(base['pan'])
    assert pans[0] < 0.5 < pans[1]


@pytest.mark.parametrize('key', CHORD_KEYS)
def test_cv_reaches_a_chord_pads_cutoff_like_every_pad(sk, key):
    p = sk.PADS[key]
    msgs = sk.pad_messages(p, routing={'cutoff': [100, -50, -40, 0]})
    k = sk.CV_CUTOFF_RANGE_OCT / sk.CV_FULL_SCALE_V
    for osc in (sk.OSC_L, sk.OSC_R):
        assert merged(osc_msgs(msgs, sk.PAD_SYNTH, osc), 'filter_freq') == {
            'const': pytest.approx(sk.designed_cutoff(p) / 2 ** (sk.CV_CUTOFF_RANGE_OCT / 2)), 'note': sk.FILTER_KEY_TRACK, 'vel': p['vel_oct'],
            'eg1': p['filter_env_oct'], 'ext0': pytest.approx(k), 'ext1': pytest.approx(-0.4 * k)}


def test_stereo_unison_without_a_chord_is_unchanged(sk):
    (left, right) = sk.stereo_unison(1, 6, 14, 0.7, 0.7, 0.2, layers=2, layer_oct=1.0)
    assert left['unison'][4:] == [2, 1.0]


def test_a_program_change_on_channel_1_loads_dub(sk):
    playing = {'pad': 'abyss', 'lead': 'hook'}
    new, msgs = sk.program_change(sk.PAD_CHANNEL, 3, playing)
    assert new == {'pad': 'dub', 'lead': 'hook'}
    assert msgs == sk.chord_pad_messages(sk.PADS['dub']) + sk.space_messages()
    new, msgs = sk.program_change(sk.PAD_CHANNEL, 1, new)
    assert new['pad'] == 'glow' and msgs == sk.pad_messages(sk.PADS['glow']) + sk.space_messages()


def test_boot_builds_the_pad_before_the_lead(sk):
    msgs = sk.boot_messages('dub', 'hook')
    assert msgs[len(sk.cleanup_messages())] == {'synth': sk.PAD_SYNTH, 'num_voices': 0}
    assert msgs.index({'synth': sk.LEAD_SYNTH, 'num_voices': 0}) > max(
        i for i, m in enumerate(msgs) if m.get('synth') == sk.PAD_SYNTH)


def test_boot_messages_still_take_pad_and_lead_positionally(sk):
    """The patch-book skill calls boot_messages(pad, lead)."""
    assert sk.boot_messages('glow', 'saw') == sk.boot_messages(pad='glow', lead='saw')
    assert sk.boot_messages('dub', 'saw', 100) == sk.boot_messages('dub', 'saw', tempo_bpm=100)


@pytest.mark.parametrize('key', CHORD_KEYS)
def test_cc_76_sets_a_chord_stabs_length_and_filter_sweep_together(sk, key):
    p = sk.PADS[key]
    def shape(v):
        msgs = sk.cc_messages(sk.CC_MOVEMENT, v, {'pad': key, 'lead': 'hook'})
        assert [m['osc'] for m in msgs] == [sk.OSC_L, sk.OSC_R]
        m = msgs[0]
        return wire(m['bp0']), wire(m['bp1']), m['filter_freq']['eg1']
    amp, flt, eg = shape(64)
    assert (amp, flt, eg) == (wire(p['amp_env']), wire(p['filter_env']), pytest.approx(p['filter_env_oct']))
    long_amp, _, long_eg = shape(127)
    short_amp, _, short_eg = shape(0)
    assert long_amp[0] == short_amp[0] == amp[0], 'the attack stays as designed'
    assert long_amp[2] == pytest.approx(amp[2] * sk.CHORD_LENGTH_MAX, abs=1)
    assert short_amp[2] == pytest.approx(amp[2] / sk.CHORD_LENGTH_MAX, abs=1)
    assert long_eg == pytest.approx(p['filter_env_oct'] * sk.CHORD_SWEEP_MAX)
    assert short_eg == pytest.approx(p['filter_env_oct'] / sk.CHORD_SWEEP_MAX)
    assert long_amp[1::2] == amp[1::2], 'levels stay as designed'


def test_cc_76_on_a_drifting_pad_is_still_movement(sk):
    msgs = sk.cc_messages(sk.CC_MOVEMENT, 127, {'pad': 'glow', 'lead': 'hook'})
    assert msgs and not [m for m in msgs if 'bp0' in m]


def test_the_other_expression_ccs_still_work_with_dub_playing(sk):
    playing = {'pad': 'dub', 'lead': 'hook'}
    for cc in (sk.CC_BRIGHTNESS, sk.CC_ECHO_THROW, sk.CC_GRIT, sk.CC_REVERB, sk.CC_CHORUS):
        assert sk.cc_messages(cc, 100, playing) == sk.cc_messages(cc, 100, {'pad': 'glow', 'lead': 'hook'})


def test_panel_state_says_which_voice_the_pad_is(fresh):
    assert fresh.panel_state(0, 0)['pad_voice'] == 'unison'     # boots on Abyss
    fresh.on_midi(bytes([0xC0, 3]))
    state = fresh.panel_state(0, 0)
    assert (state['pad'], state['pad_voice']) == ('dub', 'chord')
    assert not [k for k in state if k.startswith('stab')]


# ---- MIDI clock (v0.10) ----

def test_drift_is_one_cycle_per_drift_bars(sk):
    assert sk.drift_hz(120) == pytest.approx(1 / (sk.DRIFT_BARS * 2.0))   # a bar at 120 BPM is 2 s


def test_echo_time_follows_the_tempo_but_stays_inside_its_buffer(sk):
    assert sk.echo_wire('0.3,,600,0.45,0.2', 363) == '0.3,363,600,0.45,0.2'
    assert sk.echo_wire('0.3,,600,0.45,0.2', 900) == '0.3,600,600,0.45,0.2'
    assert sk.echo_time_wire('0.3,,600,0.45,0.2', 0.75, 124) == ',362,,,'
    assert sk.echo_time_wire('0.3,,600,0.45,0.2', 0.75, 60) == ',600,,,'


def test_tempo_messages_retime_in_place(sk):
    playing = {'pad': 'glow', 'lead': 'hook'}
    msgs = sk.tempo_messages(100, playing)
    assert {'synth': sk.PAD_SYNTH, 'osc': sk.OSC_LFO, 'freq': sk.drift_hz(100)} in msgs
    assert {'synth': sk.PAD_SYNTH, 'osc': sk.OSC_LFO2, 'freq': sk.drift_hz(100)} in msgs
    assert [m for m in msgs if 'bus' in m] == [{'bus': sk.SPACE_BUS, 'echo': ',450,,,'}], 'one echo to retime'
    assert not any('num_voices' in m or 'wave' in m for m in msgs), 'nothing is rebuilt'


def test_tempo_retimes_only_the_space_echo_under_a_chord_stab(sk):
    msgs = sk.tempo_messages(100, {'pad': 'dub', 'lead': 'hook'})
    assert msgs == [{'bus': sk.SPACE_BUS, 'echo': ',450,,,'}]
    assert not [m for m in msgs if 'osc' in m], 'a chord pad has no drift LFOs'
    assert not any('num_voices' in m or 'wave' in m for m in msgs), 'nothing is rebuilt'


def test_a_tempo_reading_retimes_the_sounds_once(fresh):
    fresh.amy.sent.clear()
    fresh.follow_tempo((118, 'ext'))
    assert fresh.tempo == [118] and fresh.clock_source == ['ext']
    assert fresh.amy.sent == fresh.tempo_messages(118, fresh.playing)
    fresh.amy.sent.clear()
    fresh.follow_tempo((118, 'ext'))
    assert fresh.amy.sent == []                                       # no change, nothing sent
    fresh.follow_tempo((400, 'ext'))
    assert fresh.tempo == [118]                                       # outside TEMPO_RANGE: ignored


def test_a_program_change_uses_the_followed_tempo(fresh):
    fresh.follow_tempo((100, 'ext'))
    fresh.follow_tempo((100, 'ext'))
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0xC0, 1]))              # Glow: its drift follows the clock
    (lfo,) = [m for m in fresh.amy.sent if m.get('osc') == fresh.OSC_LFO and 'freq' in m]
    assert lfo['freq'] == pytest.approx(fresh.drift_hz(100))
    (echo,) = [m['echo'] for m in fresh.amy.sent if m.get('bus') == fresh.SPACE_BUS and 'echo' in m]
    assert echo.split(',')[1] == '450'          # the space echo, put back at the followed tempo


def test_channel_3_is_ignored(fresh):
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0x92, 57, 100]))
    assert fresh.held == {1: set(), 2: set()}
    fresh.on_midi(bytes([0xC2, 1]))
    assert fresh.amy.sent == [] and fresh.playing == {'pad': fresh.PAD_SOUND, 'lead': fresh.LEAD_SOUND}


def test_ccs_on_channel_3_leave_the_sounds_alone(fresh):
    fresh.amy.sent.clear()
    fresh.on_midi(bytes([0xB2, 74, 127]))
    assert fresh.amy.sent == [] and fresh.ccs == {}


def test_the_service_samples_the_sequencer_and_runs_the_panel(fresh):
    seen = []

    class Rig:
        def service(self, tick, now):
            seen.append(tick)
    fresh.rig[0] = Rig()
    fresh.timer[0] = object()          # a running timer: loop() only notes the tick
    fresh.loop(48)
    fresh.amy.ticks = 51               # the sequencer has moved on since loop() ran
    fresh.now_ms = lambda: 12345
    fresh.service()
    assert seen == [48]                                              # the panel's beat is loop()'s tick
    last = (fresh.clock_state[0] - 1) % fresh.TEMPO_RING
    assert (fresh.clock_ticks[last], fresh.clock_ms[last]) == (51, 12345)   # read together, every call


def run_service(fresh, seconds, ticks_at):
    """Call service() every PANEL_PERIOD_MS for `seconds` more, with the sequencer at ticks_at(ms)."""
    if not hasattr(fresh, 'clock'):
        fresh.clock = [0]
    clock = fresh.clock
    fresh.now_ms = lambda: clock[0]
    for _ in range(int(seconds * 1000 / fresh.PANEL_PERIOD_MS)):
        clock[0] += fresh.PANEL_PERIOD_MS
        fresh.amy.ticks = ticks_at(clock[0])
        fresh.service()


@pytest.mark.parametrize('bpm', [60, 123, 124, 136, 174])
def test_the_service_follows_the_sequencers_tempo(fresh, bpm):
    per_ms = bpm * fresh.SEQ_TICKS_PER_BEAT / 60000.0
    run_service(fresh, 15, lambda ms: 2 * int(per_ms * ms / 2))      # ticks arrive in pairs, one per clock byte
    assert fresh.tempo == [bpm] and fresh.clock_source == ['ext']
    stopped_at = fresh.amy.ticks
    run_service(fresh, 10, lambda ms: stopped_at)                    # stopped: the tick count holds
    assert fresh.tempo == [bpm] and fresh.clock_source == ['ext']
    restart = fresh.clock[0]
    run_service(fresh, 15, lambda ms: 2 * int(per_ms * (ms - restart) / 2))   # Start: counts again from 0
    assert fresh.tempo == [bpm] and fresh.clock_source == ['ext']


def first_shown(fresh, after_ms, bpm, seconds, ticks_at):
    """Run the service; ms after after_ms when the shown tempo first reads bpm (or None)."""
    clock = fresh.clock
    for _ in range(int(seconds * 1000 / fresh.PANEL_PERIOD_MS)):
        clock[0] += fresh.PANEL_PERIOD_MS
        fresh.amy.ticks = ticks_at(clock[0])
        fresh.service()
        if clock[0] >= after_ms and fresh.tempo[0] == bpm:
            return clock[0] - after_ms
    return None


@pytest.mark.parametrize('bpm', [60, 100, 136, 180])
def test_the_tempo_locks_within_about_a_second_of_start(fresh, bpm):
    fresh.clock = [0]
    fresh.now_ms = lambda: fresh.clock[0]
    per_ms = bpm * fresh.SEQ_TICKS_PER_BEAT / 60000.0
    took = first_shown(fresh, 0, bpm, 5, lambda ms: 2 * int(per_ms * ms / 2))
    assert took is not None and took <= 1500


@pytest.mark.parametrize('a, b, within_ms', [(124, 136, 2500), (136, 100, 2500), (124, 125, 3500)])
def test_a_tempo_change_shows_within_a_few_seconds(fresh, a, b, within_ms):
    fresh.clock = [0]
    fresh.now_ms = lambda: fresh.clock[0]
    pa, pb = a * 48 / 60000.0, b * 48 / 60000.0
    at = 6000
    took = first_shown(fresh, at, b, 8, lambda ms: 2 * int((pa * ms if ms < at else pa * at + pb * (ms - at)) / 2))
    assert took is not None and took <= within_ms


def test_the_tempo_survives_the_millisecond_clock_wrapping(fresh):
    fresh.clock = [fresh.MS_MASK - 2000]                              # ticks_ms() wraps 2 s in
    fresh.now_ms = lambda: fresh.clock[0] & fresh.MS_MASK
    per_ms = 136 * 48 / 60000.0
    start = fresh.clock[0]
    assert first_shown(fresh, start, 136, 2, lambda ms: 2 * int(per_ms * (ms - start) / 2)) is not None
    first_shown(fresh, start, 0, 6, lambda ms: 2 * int(per_ms * (ms - start) / 2))
    assert fresh.tempo == [136]


@pytest.mark.parametrize('a, b', [(124, 136), (136, 100), (100, 124)])
def test_a_tempo_jump_shows_no_step_on_the_way(fresh, a, b):
    """Board, V0.14 first try: 124 -> 136 showed 125 first, then 136 (and retimed twice)."""
    fresh.clock = [0]
    fresh.now_ms = lambda: fresh.clock[0]
    pa, pb = a * 48 / 60000.0, b * 48 / 60000.0
    at = 6000
    shown = []
    clock = fresh.clock
    for _ in range(int(10000 / fresh.PANEL_PERIOD_MS)):
        clock[0] += fresh.PANEL_PERIOD_MS
        ms = clock[0]
        fresh.amy.ticks = 2 * int((pa * ms if ms < at else pa * at + pb * (ms - at)) / 2)
        fresh.service()
        if not shown or shown[-1] != fresh.tempo[0]:
            shown.append(fresh.tempo[0])
    assert shown == [a, b] or shown == [fresh.TEMPO_BPM, a, b]


@pytest.mark.parametrize('bpm', [124, 180])
def test_a_steady_noisy_clock_does_not_flicker(bpm):
    from bench import clock_sim
    out = clock_sim.run([(0, bpm)], 40, seed=3)
    assert clock_sim.lock_time(out, 0, bpm) is not None and clock_sim.changes(out, 3000) == 0


def test_the_service_reads_the_boards_own_clock_as_int(fresh):
    fresh.follow_tempo((136, 'ext'))
    per_ms = fresh.TEMPO_BPM * fresh.SEQ_TICKS_PER_BEAT / 60000.0
    run_service(fresh, 10, lambda ms: int(per_ms * ms))
    assert fresh.tempo == [fresh.TEMPO_BPM] and fresh.clock_source == ['int']


def test_without_a_timer_loop_runs_the_service(fresh):
    calls = []
    fresh.timer[0] = None
    fresh.service = lambda *a: calls.append(1)
    fresh.loop(6)
    assert calls == [1] and fresh.last_tick[0] == 6


@pytest.mark.parametrize('name', ['__main__', 'sketch_dry'])
def test_a_dry_run_builds_everything_and_starts_nothing(capsys, name):
    """push.sh imports the compiled sketch as sketch_dry beside the live one (and `mpremote run`
    runs it as __main__): it must not touch AMY, the panel, the timer or MIDI (v0.10's first
    push ran two panels at once)."""
    import types
    from bench import loader
    amy = loader.AmyStub()
    names = ('amy',) + loader.FIRMWARE_MODULES
    saved = {k: sys.modules.get(k) for k in names}
    sys.modules['amy'] = amy
    for k in loader.FIRMWARE_MODULES:
        sys.modules[k] = loader.Anything()
    g = {'__name__': name, '__file__': str(SKETCH)}
    try:
        exec(compile(bundle.source(SKETCH), str(SKETCH), 'exec'), g)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    assert amy.sent == []
    assert g['rig'] == [None] and g['timer'] == [None]
    assert 'dry run ok' in capsys.readouterr().out


def test_a_push_quiets_the_timer(fresh):
    seen = []

    class Rig:
        def service(self, tick, now):
            seen.append(tick)
    fresh.rig[0] = Rig()
    fresh.push_quiet[0] = True
    fresh.service()
    assert seen == [] and fresh.service_calls[0] == 0
    fresh.push_quiet[0] = False
    fresh.service()
    assert len(seen) == 1


def test_the_sketch_takes_over_the_failsafe_handler(fresh, monkeypatch):
    import types
    got = []
    tulip = types.SimpleNamespace(amy_overload_callback=got.append)
    monkeypatch.setitem(__import__('sys').modules, 'tulip', tulip)
    fresh.listen_for_overload()
    assert got == [fresh.on_overload]


def test_after_a_failsafe_the_sounds_are_rebuilt_once_the_tones_end(fresh):
    fresh.switch_part(fresh.LEAD_CHANNEL, fresh.FIRST_PROGRAM + fresh.LEAD_BANK.index('sirens'))
    fresh.set_cc(74, 90)
    fresh.held[fresh.PAD_CHANNEL].update({48, 55})
    clock = [5000]
    fresh.now_ms = lambda: clock[0]
    fresh.on_overload(99)
    assert fresh.overloads[0] == 1
    fresh.amy.sent.clear()
    clock[0] += fresh.REBUILD_AFTER_MS - 100
    fresh.service()
    assert fresh.amy.sent == []                                       # the warning tones are still playing
    clock[0] += 200
    fresh.service()
    assert fresh.amy.sent == fresh.rebuild_messages(fresh.playing, fresh.ccs, fresh.tempo[0])
    assert fresh.playing['lead'] == 'sirens'                          # the sounds that were playing, not the defaults
    assert {'synth': fresh.PAD_SYNTH, 'num_voices': fresh.PAD_VOICES, 'oscs_per_voice': 4,
            'bus': fresh.SPACE_BUS} in fresh.amy.sent or fresh.playing['pad'] == 'dub'
    assert fresh.held[fresh.PAD_CHANNEL] == set()
    fresh.amy.sent.clear()
    clock[0] += 5000
    fresh.service()
    assert fresh.amy.sent == []                                       # once


def test_the_rebuild_reapplies_the_ccs(sk):
    msgs = sk.rebuild_messages({'pad': 'glow', 'lead': 'hook'}, {74: 90}, 124)
    assert msgs[:len(sk.boot_messages('glow', 'hook', 124))] == sk.boot_messages('glow', 'hook', 124)
    assert msgs[len(sk.boot_messages('glow', 'hook', 124)):] == sk.expression_messages({74: 90}, {'pad': 'glow', 'lead': 'hook'})


def test_a_failsafe_just_before_the_clock_wraps_still_rebuilds(fresh):
    clock = [fresh.MS_MASK - 200]
    fresh.now_ms = lambda: clock[0] & fresh.MS_MASK
    fresh.on_overload(98)
    fresh.amy.sent.clear()
    clock[0] += fresh.REBUILD_AFTER_MS + 100
    fresh.service()
    assert fresh.amy.sent and fresh.overloads[1] is None


def test_a_panel_that_keeps_failing_is_switched_off(fresh, capsys):
    class Broken:
        def service(self, tick, now):
            raise RuntimeError('boom')
    fresh.rig[0] = Broken()
    for _ in range(fresh.PANEL_MAX_FAILS - 1):
        fresh.service()
    assert fresh.rig[0] is not None and capsys.readouterr().out == ''     # quiet while it might recover
    fresh.service()
    assert fresh.rig[0] is None and 'panel off' in capsys.readouterr().out
    fresh.service()                                                        # and the service carries on


# ---- Garbage collection at chosen moments (2026-12-09) ----

def gc_checks(sk, n=1):
    for _ in range(n * sk.GC_CHECK_CALLS):
        sk.service()


def test_plenty_of_heap_means_no_collection(fresh):
    gc_checks(fresh, 3)
    assert fresh.gc.collects == 0


def test_a_filling_heap_is_collected_once_the_midi_is_quiet(fresh):
    gc_checks(fresh)                                   # the first check learns what's playing
    fresh.gc.free = fresh.GC_HEADROOM - 1
    fresh.on_midi(bytes([0xB1, 74, 100]))              # a CC since the last check: not now
    gc_checks(fresh)
    assert fresh.gc.collects == 0
    gc_checks(fresh)                                   # a quiet interval: now
    assert fresh.gc.collects == 1


def test_a_busy_interval_does_not_even_read_the_heap(fresh):
    gc_checks(fresh)
    reads = []
    fresh.gc.mem_free = lambda: reads.append(1) or 0   # an empty heap, but reading it costs ~48 ms
    fresh.on_midi(bytes([0xC1, 1]))                    # Saw: a change since the last check
    gc_checks(fresh)
    assert reads == [] and fresh.gc.collects == 0      # MicroPython collects by itself if it must
    gc_checks(fresh)
    assert reads == [1] and fresh.gc.collects == 1


def test_a_requested_collection_waits_for_quiet(fresh):
    gc_checks(fresh)
    fresh.gc_wanted[0] = True
    fresh.on_midi(bytes([0xC0, 1]))                    # Glow
    gc_checks(fresh)
    assert fresh.gc.collects == 0 and fresh.gc_wanted == [True]
    gc_checks(fresh)
    assert fresh.gc.collects == 1 and fresh.gc_wanted == [False]


def run_board_loader(monkeypatch, modules):
    """Run board/sketch.py as the firmware does. modules maps a name to the module its import
    gives, or to an exception it raises (a name not in it doesn't exist). Returns the loader's
    globals and the names it tried, in order."""
    import importlib.abc, importlib.util
    tried = []
    monkeypatch.setitem(sys.modules, 'sketch_core', types.ModuleType('sketch_core'))  # left by the last run

    class Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, name, path, target=None):
            if name.startswith('sketch_'):
                tried.append(name)
                if name in modules:
                    return importlib.util.spec_from_loader(name, self)
                raise ImportError('no module named ' + name)
            return None

        def create_module(self, spec):
            got = modules[spec.name]
            if isinstance(got, BaseException):
                raise got
            return got

        def exec_module(self, module):
            pass
    finder = Finder()
    sys.meta_path.insert(0, finder)
    try:
        g = {'__name__': 'sketch'}
        stub = SKETCH.parent / 'board' / 'sketch.py'
        exec(compile(stub.read_text(), str(stub), 'exec'), g)
    finally:
        sys.meta_path.remove(finder)
        for name in ('sketch', 'sketch_good'):
            sys.modules.pop(name, None)
    return g, tried


def core_module(name):
    m = types.ModuleType(name)
    m.loop = lambda tick: name
    return m


def test_the_board_loader_hands_over_to_the_compiled_sketch(monkeypatch):
    """board/sketch.py is what the firmware imports: it loads sketch_core afresh, files it
    under 'sketch' for the tools, and gives the firmware its loop."""
    core = core_module('sketch_core')
    g, tried = run_board_loader(monkeypatch, {'sketch_core': core})
    assert tried == ['sketch_core'] and sys.modules['sketch_core'] is core
    assert g['loop'] is core.loop and g['core'] is core


def test_the_board_loader_tries_the_sketch_twice(monkeypatch):
    """A fragmented heap: the first load runs out of memory, the second (after a collection) works."""
    core = core_module('sketch_core')
    attempts = []

    class Flaky(dict):
        def __getitem__(self, name):
            attempts.append(name)
            return MemoryError('memory allocation failed') if len(attempts) == 1 else core
    g, tried = run_board_loader(monkeypatch, Flaky(sketch_core=None))
    assert tried == ['sketch_core', 'sketch_core'] and g['loop'] is core.loop


@pytest.mark.parametrize('failure', [MemoryError('memory allocation failed'), ValueError('bad message'), None])
def test_a_sketch_that_will_not_load_falls_back_to_the_last_good_one(monkeypatch, failure):
    """Never raise: the firmware would replace the loader with its factory sketch for good."""
    good = core_module('sketch_good')
    modules = {'sketch_good': good}
    if failure is not None:          # None: sketch_core.mpy is missing
        modules['sketch_core'] = failure
    g, tried = run_board_loader(monkeypatch, modules)
    assert tried == ['sketch_core', 'sketch_core', 'sketch_good']
    assert g['loop'] is good.loop and 'sketch_core' not in sys.modules


def test_with_nothing_to_load_the_loader_stays_and_does_nothing(monkeypatch):
    g, tried = run_board_loader(monkeypatch, {'sketch_core': MemoryError('memory allocation failed')})
    assert tried == ['sketch_core', 'sketch_core', 'sketch_good']
    assert g['core'] is None and g['loop'](0) is None


def test_the_last_good_sketch_boots_under_its_own_name():
    """The fallback copy must boot, not dry run."""
    assert "if __name__ in ('sketch', 'sketch_core', 'sketch_good'):" in bundle.source(SKETCH)


def test_the_board_loader_is_valid_micropython():
    exe = Path(sys.executable).with_name('mpy-cross')
    if not exe.exists():
        pytest.skip('mpy-cross not installed (uv sync --dev)')
    import subprocess, tempfile
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / 'sketch.mpy'
        r = subprocess.run([str(exe), '-o', str(out), str(SKETCH.parent / 'board' / 'sketch.py')], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_pluck_has_a_saw_on_the_left_and_a_pulse_on_the_right(sk):
    msgs = sk.pad_messages(sk.PADS['pluck'])
    sides = {m['osc']: m for m in msgs if m.get('synth') == sk.PAD_SYNTH and 'unison' in m}
    assert sides[sk.OSC_L]['wave'] == sk.amy.SAW_DOWN and 'duty' not in sides[sk.OSC_L]
    assert sides[sk.OSC_R]['wave'] == sk.amy.PULSE and sides[sk.OSC_R]['duty'] == 0.35
    assert sides[sk.OSC_L]['unison'][4] == 4                    # root + three chord tones


def test_the_panel_knows_when_the_fallback_is_running(sk):
    """The panel's top-corner icon: on only when the loader fell back to sketch_good."""
    assert sk.FALLBACK is False and sk.panel_values['fallback'] is False
    good = load(SKETCH, name='sketch_good')
    assert good.FALLBACK is True and good.panel_values['fallback'] is True
    assert good.amy.sent, 'the fallback boots, not dry runs'


def test_organ_is_triangles_at_the_root_octave_and_twelfth(sk):
    msgs = sk.pad_messages(sk.PADS['organ'])
    sides = {m['osc']: m for m in msgs if m.get('synth') == sk.PAD_SYNTH and 'unison' in m}
    for osc in (sk.OSC_L, sk.OSC_R):
        u = sides[osc]['unison']
        assert sides[osc]['wave'] == sk.amy.TRIANGLE and 'duty' not in sides[osc]
        assert u[0] == 3 and u[4] == 3                      # one copy in each of 3 groups
        assert u[5:] == [1.0, 19 / 12.0]                     # the octave and the twelfth


def test_a_lead_that_glides_holds_one_note(sk):
    """Portamento runs per voice, so a second voice would glide from its own last note."""
    for key in LEAD_KEYS:
        for glide, notes in ((0, sk.LEAD_VOICES), (120, 1)):
            msgs = sk.lead_messages(dict(sk.LEADS[key], glide_ms=glide))
            last = {m['synth']: m['num_voices'] for m in msgs if m.get('num_voices')}
            assert set(last.values()) == {notes}

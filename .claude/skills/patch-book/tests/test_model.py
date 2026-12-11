import math

import pytest

from patchbook import model
from patchbook.model import Patch


# ---- synth_state ----

def test_synth_state_folds_messages():
    msgs = [
        dict(synth=1, num_voices=0),
        dict(synth=1, num_voices=6, bus=2),
        dict(synth=1, osc=0, wave='SAW_DOWN', filter_freq={'const': 100, 'eg1': 1}),
        dict(synth=1, osc=0, filter_freq={'mod0': 0.3}),   # merges into the CtrlCoef dict
        dict(synth=1, osc=0, pan=0.2),
        dict(synth=1, osc=0, pan={'const': 0.1}),          # replaces a plain value
        dict(synth=2, osc=0, wave='SINE'),                  # another synth
        dict(bus=2, reverb='0.5,0.9,0.4'),
        dict(bus=2, reverb='0.6,0.9,0.4', eq='1,0,0'),
        dict(bus=0, echo='0.3'),                            # another bus
    ]
    oscs, params, fx = model.synth_state(msgs, 1)
    assert params == {'num_voices': 6, 'bus': 2}
    assert oscs == {0: {'wave': 'SAW_DOWN', 'filter_freq': {'const': 100, 'eg1': 1, 'mod0': 0.3},
                        'pan': {'const': 0.1}}}
    assert fx == {'reverb': '0.6,0.9,0.4', 'eq': '1,0,0'}


def test_synth_state_unknown_synth_is_empty():
    assert model.synth_state([dict(synth=1, osc=0)], 9) == ({}, {}, {})


# ---- build_patch ----

PAD_MSGS = [
    dict(synth=1, num_voices=6, bus=0),
    dict(synth=1, osc=2, freq=0.1), dict(synth=1, osc=3, freq=0.05),
    dict(synth=1, osc=0, wave='SAW_DOWN', unison=[6, 0.01, -0.01, 1, 2, 1.0], amp={'const': 0.7, 'vel': 0.2},
         bp0='1000,1,0,0', bp1='2000,1,0,0', resonance=1.5,
         filter_freq={'const': 100, 'eg1': 2, 'mod0': 0.4, 'ext0': 0.8}, pan={'const': 0.15, 'mod1': 0.3}),
    dict(synth=1, osc=1, wave='SAW_DOWN', unison=[6, 0.01, -0.005, 1, 2, 1.0],
         filter_freq={'const': 100, 'mod0': -0.4}, pan={'const': 0.85, 'mod1': -0.3}),
    dict(synth=1, synth_level=0.9),
    dict(bus=0, chorus='0.7,,0.25,0.7'),
]


def test_build_patch_pad():
    p = model.build_patch('pad', 'warm', PAD_MSGS, blurb='b', cv_center_v=2.5,
                          plan={'warm': dict(name='Warm', pc='3', refs='Lane 8')})
    assert (p.name, p.pc, p.refs, p.blurb) == ('Warm', '3', 'Lane 8', 'b')
    assert (p.voices, p.level, p.bus, p.wave) == (6, 0.9, 0, 'SAW_DOWN')
    assert p.cutoff_0v == 100 and p.cutoff == pytest.approx(100 * 2 ** 2)
    assert (p.ext0, p.eg1, p.lfo_oct, p.resonance) == (0.8, 2, 0.4, 1.5)
    assert p.pans == [(0.15, 0.3), (0.85, -0.3)]
    assert p.lfos == {2: 0.1, 3: 0.05}
    assert p.vel_sens == 0.2 and p.drive == 0 and p.vibrato == 0
    assert p.unison[1] == [6, 0.01, -0.005, 1, 2, 1.0]
    assert p.fx == {'chorus': '0.7,,0.25,0.7'}


def test_build_patch_lead_defaults():
    msgs = [dict(synth=2, num_voices=1, bus=1, portamento=40),
            dict(synth=2, osc=0, filter_freq={'const': 700}, freq={'mod0': 0.003},
                 dist_clip=1, dist_drive=2.0, amp=0.5, pan=0.1),
            dict(synth=2, osc=2, freq=5.5)]
    p = model.build_patch('lead', 'hook', msgs)
    assert p.name == 'Hook' and p.pc == '-' and p.refs == ''
    assert p.cutoff == p.cutoff_0v == 700, 'no CV1 means no center-voltage shift'
    assert (p.glide, p.vibrato, p.drive, p.vel_sens) == (40, 0.003, 2.0, 1)
    assert p.pans == [(0.1, 0), (0.5, 0)]
    assert p.lfos == {2: 5.5}


def test_build_patch_lead_split_into_one_synth_per_side():
    """The sketch's unison lead: synth 2 is the left side, synth 18 the right, each a saw plus its LFO."""
    side = dict(wave='SAW_DOWN', filter_freq={'const': 700}, freq={'mod0': 0.003}, mod_source=1, amp=0.5)
    msgs = [dict(synth=s, num_voices=1, oscs_per_voice=2, bus=1) for s in (2, 18)]
    msgs += [dict(synth=s, osc=1, freq=5.5) for s in (2, 18)]
    msgs += [dict(side, synth=2, osc=0, unison=[8, 0.01, -0.015], pan=0.0),
             dict(side, synth=18, osc=0, unison=[8, 0.01, -0.01], pan=1.0),
             dict(synth=2, portamento=30), dict(synth=18, portamento=30)]
    p = model.build_patch('lead', 'hook', msgs, right_synth=18)
    assert p.unison == [[8, 0.01, -0.015], [8, 0.01, -0.01]]
    assert p.pans == [(0.0, 0), (1.0, 0)]
    assert p.lfos == {2: 5.5} and p.vibrato == 0.003 and p.glide == 30
    assert model.build_patch('lead', 'hook', msgs).unison[1] == [1], 'without right_synth only synth 2 is read'


def test_build_patch_pair_voice_reads_the_chain():
    msgs = [dict(synth=2, num_voices=1, oscs_per_voice=4, bus=1),
            dict(synth=2, osc=3, freq=2.5, amp=1),
            dict(synth=2, osc=0, chained_osc=1, pan=0.5, bp0='8,1,220,0.45,150,0',
                 amp={'const': 1, 'vel': 0.25}, dist_clip=1, dist_drive={'const': 0.6, 'vel': 3.0}),
            dict(synth=2, osc=1, chained_osc=2, wave='SAW_DOWN', freq={'mod0': 0.035}, mod_source=3,
                 bp1='0,1,200,0.3,150,0', resonance=0.7,
                 filter_freq={'const': 500, 'note': 0.5, 'eg1': 0.5}),
            dict(synth=2, osc=2, wave='SAW_DOWN', freq={'mod0': -0.035}, mod_source=3),
            dict(synth=2, synth_level=1.0), dict(bus=1, eq='4,3,3')]
    p = model.build_patch('lead', 'sirens', msgs)
    assert p.voice == 'pair' and p.wave == 'SAW_DOWN'
    assert p.detune_cents == pytest.approx(42) and p.lfos == {3: 2.5}
    assert model.unison_copies(p.unison[0]) == [(0.0, pytest.approx(42))]
    assert model.unison_copies(p.unison[1]) == [(0.0, pytest.approx(-42))]
    assert p.pans == [(0.5, 0), (0.5, 0)]
    assert (p.cutoff, p.eg1, p.resonance) == (500, 0.5, 0.7)
    assert p.amp_env == '8,1,220,0.45,150,0' and p.filt_env == '0,1,200,0.3,150,0'
    assert (p.drive, p.drive_vel, p.vel_sens) == (0.6, 3.0, 0.25)
    assert p.vibrato == 0 and p.fx == {'eq': '4,3,3'}


def test_build_patch_drive_needs_dist_clip():
    p = model.build_patch('lead', 'x', [dict(synth=2, osc=0, dist_drive=3)])
    assert p.drive == 0


def test_build_patch_falls_back_to_the_sound_cutoff():
    assert model.build_patch('pad', 'x', [], cutoff_hz=555).cutoff == 555


# ---- oscillators ----

def test_unison_copies_one_group():
    copies = model.unison_copies([3, 0.01, -0.01])
    assert [iv for iv, _ in copies] == [0.0] * 3
    assert [c for _, c in copies] == pytest.approx([-12, 0, 12])


def test_unison_copies_deals_copies_to_groups():
    copies = model.unison_copies([5, 0.01, 0, 1, 2, -1.0])
    assert [iv for iv, _ in copies] == [0.0, 0.0, 0.0, -1.0, -1.0]


def test_unison_copies_chord_groups():
    copies = model.unison_copies([4, 0, 0, 1, 4, 3 / 12, 7 / 12, 10 / 12])
    assert [iv for iv, _ in copies] == pytest.approx([0, 0.25, 7 / 12, 10 / 12])


def test_unison_copies_no_unison():
    assert model.unison_copies([1]) == [(0.0, 0)]
    assert model.unison_copies([0]) == [(0.0, 0)]


@pytest.mark.parametrize('iv,label', [(0, 'ROOT'), (1.0, '+1 OCT'), (-1.0, '-1 OCT'), (2, '+2 OCT'),
                                      (7 / 12, '+7 ST'), (-5 / 12, '-5 ST')])
def test_lane_label(iv, label):
    assert model.lane_label(iv) == label


def test_wave_name():
    assert model.wave_name('SAW_DOWN') == 'saw'
    assert model.wave_name('PULSE') == 'pulse'
    assert model.wave_name('KS') == 'ks'


# ---- stereo ----

@pytest.mark.parametrize('pan,swing,expected', [(0.1, 0.3, (0, 0.4)), (0.9, -0.3, (0.6, 1)),
                                                (0.5, 0, (0.5, 0.5))])
def test_pan_range_clamps_to_the_field(pan, swing, expected):
    assert model.pan_range(pan, swing) == pytest.approx(expected)


# ---- filter ----

def test_lowpass_is_flat_well_below_cutoff():
    assert model.lowpass_db(20, 2000, 0.7) == pytest.approx(0, abs=0.1)


def test_lowpass_resonance_peaks_near_cutoff():
    assert model.lowpass_db(1000, 1000, 4) > model.lowpass_db(1000, 1000, 0.7) + 6


def test_lowpass_falls_24_db_per_octave():
    a, b = model.lowpass_db(8000, 1000, 0.7), model.lowpass_db(16000, 1000, 0.7)
    assert a - b == pytest.approx(24, abs=0.5)


def test_lowpass_tolerates_tiny_q():
    assert math.isfinite(model.lowpass_db(1000, 1000, 0))


def test_cv_band():
    assert model.cv_band(225, 0.8) == pytest.approx((225, 225 * 16))
    assert model.cv_band(225, 0) == (225, 225)


# ---- envelopes ----

def test_parse_env():
    assert model.parse_env('8,1,400,0.8,300,0') == ([(8, 1), (400, 0.8)], (300, 0))
    assert model.parse_env('0,1,,0.5,250,0') == ([(0, 1), (0, 0.5)], (250, 0))
    assert model.parse_env('') == ([], (0, 0))
    assert model.parse_env('100,1') == ([], (100, 1))


def test_envelope_layout_shares_one_axis():
    note_off, total, (amp, filt) = model.envelope_layout(['10,1,1000,0.5,300,0', '0,1,2000,0.2,800,0'])
    gate = 2000
    assert note_off == gate + max(model.MIN_HOLD_MS, gate * 0.35)
    assert total == note_off + 800
    assert amp == [(0, 0), (10, 1), (1010, 0.5), (note_off, 0.5), (note_off + 300, 0)]
    assert filt[-1] == (note_off + 800, 0)


def test_envelope_layout_long_gate_holds_longer():
    note_off, _, _ = model.envelope_layout(['5000,1,5000,0.5,100,0'])
    assert note_off == pytest.approx(10000 * 1.35)


def test_envelope_layout_empty():
    assert model.envelope_layout([]) == (0, 0, [])


# ---- movement ----

def test_glide_starts_from_zero_at_the_note():
    assert model.glide_pitch(0.1, 60) == 0
    assert model.glide_pitch(0.12, 60) == 0
    assert model.glide_pitch(0.12 + 0.06, 60) == pytest.approx(1 - math.exp(-1))
    assert model.glide_pitch(0.6, 60) == pytest.approx(1, abs=1e-3)


def test_glide_of_zero_is_a_step():
    assert model.glide_pitch(0.13, 0) == pytest.approx(1, abs=1e-4)


def test_patch_defaults_are_independent():
    a, b = Patch('pad', 'a', 'A'), Patch('pad', 'b', 'B')
    a.lfos[2] = 1
    assert b.lfos == {}

"""The wavetable voices: the tables, how the builders use them, and that a missing table never stops the board."""
import wave
from pathlib import Path

import numpy as np
import pytest

from bench import analysis, scores, wavetables
from bench.loader import load
from bench.sim import Sim, available

ROOT = Path(__file__).resolve().parents[1]
SKETCH = ROOT / 'sketch.py'
SK = load(SKETCH)
SR = 44100
PATCHES = [('pad', k, p) for k, p in SK.PADS.items() if p['voice'] == 'wavetable'] + [
    ('lead', k, p) for k, p in SK.LEADS.items() if p['voice'] == 'wavetable']
IDS = ['%s-%s' % (kind, key) for kind, key, _ in PATCHES]
engine = pytest.mark.skipif(not available(), reason='AMY engine not built (uv sync --dev)')


@pytest.fixture
def sk():
    return load(SKETCH)


def samples(name):
    with wave.open(str(ROOT / 'wavetables' / (name + '.wav'))) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, SR)
        return np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, wavetables.POINTS)


# ---- the files ----

@pytest.mark.parametrize('name', SK.TABLES)
def test_the_files_are_what_the_generator_computes(name):
    rows = samples(name)
    assert rows.shape == (wavetables.FRAMES, wavetables.POINTS)
    assert np.abs(rows.astype(int) - wavetables.table(name)).max() <= 1, 'run python -m bench.wavetables'


@pytest.mark.parametrize('name', SK.TABLES)
def test_a_table_keeps_only_harmonics_its_top_note_can_play(name):
    spectrum = np.abs(np.fft.rfft(samples(name).astype(float), axis=1))
    keep = int(wavetables.TOP_HZ / wavetables.TABLES[name][1])
    assert spectrum[:, keep + 2:].max() < spectrum.max() * 1e-3


def test_every_table_is_used_and_every_patch_has_one():
    assert set(SK.TABLES) == set(wavetables.TABLES) == {p['table'] for _, _, p in PATCHES}
    assert len(set(SK.TABLES.values())) == len(SK.TABLES)
    assert all(392 <= n for n in SK.TABLES.values()), "AMY's own samples are presets 0-391"


# ---- the builders ----

def build(sk, kind, p):
    return sk.pad_messages(p) if kind == 'pad' else sk.lead_messages(p)


@pytest.mark.parametrize('kind,key,p', PATCHES, ids=IDS)
def test_the_sides_read_the_table_and_move_apart(sk, kind, key, p):
    left, right = [m for m in build(sk, kind, p) if 'unison' in m]
    assert left['wave'] == right['wave'] == 'WAVETABLE'
    assert left['preset'] == right['preset'] == sk.TABLES[p['table']]
    assert left['duty'] == {'const': p['position'], 'eg1': p['position_env'], 'mod0': p['position_lfo']}
    assert right['duty']['mod0'] == -p['position_lfo']


@pytest.mark.parametrize('kind,key,p', PATCHES, ids=IDS)
def test_every_allocated_osc_is_set(sk, kind, key, p):
    """An osc nobody sets plays AMY's default: a full-level sine at the note."""
    messages = build(sk, kind, p)
    sizes = {m['synth']: m['oscs_per_voice'] for m in messages if 'oscs_per_voice' in m}
    for synth, n in sizes.items():
        assert {m['osc'] for m in messages if m.get('synth') == synth and 'wave' in m} == set(range(n))


@pytest.mark.parametrize('kind,key,p', PATCHES, ids=IDS)
def test_position_stays_mostly_inside_the_table(kind, key, p):
    assert 0 <= p['position'] <= 1 and p['position_lfo'] >= 0
    assert p['position'] - p['position_lfo'] >= -0.1
    assert p['position'] + p['position_env'] + p['position_lfo'] <= 1.0


def test_movement_scales_the_position_sweep(sk):
    playing = {'pad': 'bend', 'lead': 'hook'}
    for value, depth in ((0, 0), (64, 1), (127, sk.MOVEMENT_MAX)):
        sweeps = [m['duty']['mod0'] for m in sk.cc_messages(sk.CC_MOVEMENT, value, playing) if 'duty' in m]
        d = sk.PADS['bend']['position_lfo'] * depth
        assert sweeps == pytest.approx([d, -d])
    assert not [m for m in sk.cc_messages(sk.CC_MOVEMENT, 64, {'pad': 'glow', 'lead': 'hook'}) if 'duty' in m]


# ---- loading ----

def test_a_table_that_fails_to_load_leaves_its_patches_on_a_saw(sk, monkeypatch):
    def load_sample(path, preset):
        if 'bend' in path:
            raise OSError('no file')
    monkeypatch.setattr(sk.amy, 'load_sample', load_sample, raising=False)
    sk.load_tables()
    assert sk.missing_tables == {'bend'}
    sides = [m for m in sk.pad_messages(sk.PADS['bend']) if 'unison' in m]
    assert [m['wave'] for m in sides] == ['SAW_DOWN', 'SAW_DOWN'] and not any('preset' in m for m in sides)
    assert not [m for m in sk.cc_messages(sk.CC_MOVEMENT, 100, {'pad': 'bend', 'lead': 'hook'}) if 'duty' in m]
    assert [m for m in sk.pad_messages(sk.PADS['vowel']) if m.get('wave') == 'WAVETABLE']
    monkeypatch.setattr(sk.amy, 'load_sample', lambda path, preset: None, raising=False)
    sk.load_tables()
    assert not sk.missing_tables


def test_push_copies_the_tables():
    assert 'wavetables/*.wav :$DEST/' in (ROOT / 'scripts' / 'push.sh').read_text()
    assert SK.TABLE_DIR == '/user/current'


@engine
@pytest.mark.parametrize('kind,key,p', PATCHES, ids=IDS)
def test_the_timbre_moves_while_a_note_is_held(kind, key, p):
    s = Sim(SKETCH, **{kind: key})
    s.note_on(1 if kind == 'pad' else 2, 57 if kind == 'pad' else 69)
    x = s.render(5)
    c = [analysis.spectral_centroid(x[int(t * SR):int((t + 0.3) * SR)], SR) for t in np.arange(0.2, 4.6, 0.4)]
    assert max(c) > min(c) * 1.15


@engine
def test_the_tables_come_back_after_the_cpu_failsafe():
    """The failsafe's reset empties AMY's sample memory, so the rebuild loads the tables again."""
    import amy
    s = Sim(SKETCH, pad='bend')
    s.sketch.playing = {'pad': 'bend', 'lead': 'hook'}
    amy.send(reset=amy.RESET_ALL_OSCS)
    s.render(0.1)
    s.sketch.overloads[1] = 0
    s.sketch.rebuild_after_overload(s.sketch.REBUILD_AFTER_MS + 1)
    s.note_on(1, 57)
    assert analysis.rms_dbfs(s.render(2)[SR:]) > -30


@engine
@pytest.mark.parametrize('pad', [k for kind, k, _ in PATCHES if kind == 'pad'])
def test_a_wavetable_pad_has_weight_an_octave_below_the_note(pad):
    """Its sine sits an octave under the pair, close in level to the note itself."""
    x = Sim(SKETCH, pad=pad).play(scores.pad_chord(notes=(57,), hold=3, tail=0))[SR:3 * SR].mean(axis=1)
    spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    hz = np.fft.rfftfreq(len(x), 1 / SR)
    below, note = (spectrum[np.abs(hz - f) < 5].max() for f in (110, 220))
    assert below > note / 4

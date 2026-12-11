import math
from pathlib import Path

import pytest

from bench import audition
from bench.sim import available

SKETCH = Path(__file__).resolve().parents[1] / 'sketch.py'
needs_engine = pytest.mark.skipif(not available(), reason='AMY engine not built')


def result(kind, patch, score, rms, clipped=0.0, corr=0.5):
    return audition.Result(kind, patch, score, None, dict(peak_dbfs=-1.0, clipped_pct=clipped, rms_dbfs=rms,
                                                          lr_corr=corr, centroid_hz=900.0))


def test_bank_lists_every_sound():
    from bench.loader import load
    sk = load(SKETCH)
    assert audition.bank(SKETCH) == [('pad', k) for k in sk.PADS] + [('lead', k) for k in sk.LEADS]


def test_report_table_and_level_spread():
    text = audition.report([result('pad', 'glow', 'chord', -13.0), result('pad', 'abyss', 'chord', -11.3),
                            result('lead', 'saw', 'phrase', -25.0)])
    lines = text.splitlines()
    assert lines[0].split()[:3] == ['kind', 'patch', 'score']
    assert 'glow' in lines[1] and '-13.0' in lines[1]
    assert 'pad chord: 1.7 dB' in text
    assert 'lead phrase' not in text.split('spread')[1], 'a single patch has no spread'
    assert 'Clipping' not in text


def test_report_flags_clipping_and_blank_correlation():
    text = audition.report([result('pad', 'glow', 'chord', -10.0, clipped=0.5, corr=math.nan)])
    assert 'Clipping' in text
    assert text.splitlines()[1].split()[6] == '-'


def test_write_wav_clips_instead_of_wrapping(tmp_path):
    import numpy as np
    import soundfile
    path = tmp_path / 'sub' / 'x.wav'
    audition.write_wav(path, np.array([[1.0, -1.0], [0.5, 0.0]]), 44100)
    data, sr = soundfile.read(str(path), dtype='int16')
    assert sr == 44100 and data[0].tolist() == [32767, -32768] and data[1][0] == 16384


@needs_engine
def test_audition_one_patch_writes_wavs(tmp_path):
    import soundfile
    results = audition.audition_all(SKETCH, tmp_path, only=['abyss'])
    assert [(r.kind, r.patch, r.score) for r in results] == [('pad', 'abyss', 'chord'), ('pad', 'abyss', 'sweep')]
    for r in results:
        info = soundfile.info(str(r.path))
        assert (info.samplerate, info.channels, info.subtype) == (44100, 2, 'PCM_16')
        assert info.duration > 10
        assert set(r.metrics) == {'peak_dbfs', 'clipped_pct', 'rms_dbfs', 'lr_corr', 'centroid_hz'}
    assert results[1].metrics['centroid_hz'] > results[0].metrics['centroid_hz'], 'the CV sweep opens the filter'


@needs_engine
def test_audition_without_an_output_folder():
    from bench import scores
    r = audition.audition(SKETCH, 'lead', 'hook', scores.lead_ping())
    assert r.path is None and r.metrics['rms_dbfs'] > -60

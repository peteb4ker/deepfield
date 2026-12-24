import json
from pathlib import Path

import numpy as np
import pytest

from bench import groove
from bench.loader import load
from bench.sim import available

SKETCH = Path(__file__).resolve().parents[1] / 'sketch.py'


def test_the_parts_fit_the_loop_and_use_soft_and_hard_notes():
    for notes in (groove.pad_notes('unison'), groove.pad_notes('chord'), groove.LEAD_LINE):
        assert all(0 <= b and b + length <= groove.BEATS for b, length, _, _ in notes)
        vels = [v for *_, v in notes]
        assert min(vels) <= 0.4 and max(vels) == 1.0


def test_the_lead_line_has_overlapping_notes():
    line = groove.LEAD_LINE
    assert any(b + length > after[0] for (b, length, _, _), after in zip(line, line[1:]))


def test_loop_score_plays_two_rounds_and_releases_every_note():
    s = groove.loop_score([(0, 1, 60, 1.0), (31, 0.5, 62, 0.5)], 1, 120)
    ons = [t for t, a, _ in s.events if a == 'on']
    assert ons == [0.0, 15.5, 16.0, 31.5, 32.0]
    assert len(ons) == sum(a == 'off' for _, a, _ in s.events)
    assert max(t for t, _, _ in s.events) <= s.duration


def test_cut_loop_continues_across_the_seam():
    n = 20000
    ramp = np.arange(3 * n, dtype=float)[:, None] * [1, 1]
    loop = groove.cut_loop(ramp, n)
    assert len(loop) == n
    assert loop[0, 0] == pytest.approx(2 * n)      # what follows the loop's last sample
    assert loop[-1, 0] == 2 * n - 1


def test_loop_lufs_reads_a_full_scale_sine_as_the_standard_does():
    t = np.arange(groove.SR) / groove.SR
    x = np.sin(2 * np.pi * 997 * t)
    assert groove.loop_lufs(np.stack([x, np.zeros_like(x)], axis=1)) == pytest.approx(-3.01, abs=0.05)


def test_every_banked_patch_has_a_character_line():
    sk = load(SKETCH)
    text = groove.characters(SKETCH.parent / 'docs' / 'patches.md')
    assert set(sk.PAD_BANK + sk.LEAD_BANK) <= set(text)


@pytest.mark.skipif(not available(), reason='AMY engine not built')
def test_build_writes_the_page_and_matched_stems(tmp_path, monkeypatch):
    import soundfile
    monkeypatch.setattr(groove, 'load', lambda path: small)
    small = load(SKETCH)
    small.PAD_BANK, small.LEAD_BANK = ('dub', 'organ'), ('hook',)
    m = groove.build(SKETCH, tmp_path)
    assert (tmp_path / 'index.html').read_text() and json.loads((tmp_path / 'stems.json').read_text()) == m
    assert [s['key'] for s in m['stems']] == ['drums', 'bass', 'dub', 'organ', 'hook']
    e, n = int(groove.EDGE_S * groove.SR), groove.loop_samples(m['tempo'])
    for s in m['stems']:
        x, _ = soundfile.read(str(tmp_path / s['file']))
        assert len(x) == n + 2 * e
        assert groove.loop_lufs(x[e:e + n]) == pytest.approx(groove.TARGET_LUFS[s['kind']], abs=0.5)


@pytest.mark.skipif(not available(), reason='AMY engine not built')
def test_build_adds_the_patches_an_earlier_version_shares(tmp_path, monkeypatch):
    now, before = load(SKETCH), load(SKETCH)
    now.PAD_BANK, now.LEAD_BANK = ('organ', 'dub'), ('soft',)
    before.PAD_BANK, before.LEAD_BANK, before.VERSION = ('dub',), ('soft',), 'V0.1'
    monkeypatch.setattr(groove, 'load', lambda path: before if path == 'before' else now)
    monkeypatch.setattr(groove, 'patch_loop', lambda path, kind, key: (groove.bass_loop(120), []))
    m = groove.build(SKETCH, tmp_path, 'before')
    assert m['versions'] == ['v0.1', m['version']]
    old = [(s['key'], s['file']) for s in m['stems'] if s['version'] == 'v0.1']
    assert old == [('dub', 'pad-dub-v0.1.mp3'), ('soft', 'lead-soft-v0.1.mp3')]
    assert all((tmp_path / s['file']).exists() for s in m['stems'])

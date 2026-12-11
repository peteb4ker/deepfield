from pathlib import Path

import pytest

from patchbook import book as book_mod
from patchbook.sketch import load

ROOT = Path(__file__).resolve().parents[4]


def test_collect_info(mini_book):
    info = mini_book.info
    assert (info.version, info.sha, info.dirty, info.date) == ('v9.9', 'abc1234', True, '2026-12-01')
    assert (info.boot_pad, info.boot_lead) == ('warm', 'zap')


def test_collect_patches(mini_book):
    assert [(p.kind, p.key, p.name, p.pc) for p in mini_book.patches] == [
        ('pad', 'warm', 'Warm', '0'), ('pad', 'cold', 'Cold', '1'), ('lead', 'zap', 'Zap', '0')]
    warm, cold, zap = mini_book.patches
    assert warm.blurb == 'Warm: a test pad, over two lines.'
    assert cold.blurb == ''
    assert warm.cutoff == pytest.approx(800) and cold.cutoff == pytest.approx(300)
    assert warm.lfos == {2: 0.1, 3: 0.05} and cold.lfos[2] == 0.05
    assert zap.refs == 'General' and zap.drive == 1.5 and zap.glide == 40


def test_collect_ideas_are_the_unbuilt_rows(mini_book):
    assert [i['name'] for i in mini_book.ideas] == ['Glass', 'Drone']
    assert [i['kind'] for i in mini_book.ideas] == ['pad', 'stab']


def test_collect_log(mini_book):
    assert len(mini_book.controls) == 2


def test_toc(mini_book):
    assert mini_book.toc() == [
        (2, 'Warm', 'pad · ch 1'), (3, 'Cold', 'pad · ch 1'), (4, 'Zap', 'lead · ch 2'),
        (5, 'On the drawing board', '2 proposed'), (6, 'Live controls', 'MIDI and CV')]
    assert mini_book.page_count == 6


def test_toc_without_ideas(mini_book):
    mini_book.ideas = []
    assert mini_book.toc()[-1] == (5, 'Live controls', 'MIDI and CV')


def test_collect_without_docs(mini_repo):
    for doc in (mini_repo / 'docs').iterdir():
        doc.unlink()
    book = book_mod.collect(mini_repo, git=lambda root: ('no-git', False))
    assert [p.name for p in book.patches] == ['Warm', 'Cold', 'Zap']
    assert book.ideas == book.controls == []


def test_unbuilt_matches_by_key_or_name(mini_book):
    plan = {'warm': {}, 'zap': {}, 'other': {'name': 'Other'}}
    assert book_mod.unbuilt(plan, mini_book.patches) == [{'name': 'Other'}]


def test_sketch_patches_builds_each_part_with_the_other_at_boot(mini_repo):
    calls = []
    module = load(mini_repo / 'sketch.py')
    real = module.boot_messages
    module.boot_messages = lambda pad, lead: calls.append((pad, lead)) or real(pad, lead)
    book_mod.sketch_patches(module, {}, {})
    assert calls == [('warm', 'zap'), ('cold', 'zap'), ('warm', 'zap')]


def test_this_repos_sketch_meets_the_contract():
    """Every sound in the real sketch.py becomes a page."""
    module = load(ROOT / 'sketch.py')
    patches, boot_pad, boot_lead = book_mod.sketch_patches(module, {}, {})
    assert {p.key for p in patches} == set(module.PADS) | set(module.LEADS)
    assert boot_pad == module.PAD_SOUND and boot_lead == module.LEAD_SOUND
    for p in patches:
        assert p.voices >= 1 and p.amp_env and p.unison[0][0] >= 1
        if p.voice == 'unison':
            assert p.unison[1][0] >= 1 and p.pans[0][0] < 0.5 < p.pans[1][0], 'both stereo sides drawn'
        if p.kind == 'lead' and p.voice == 'unison':
            assert p.lfos == {2: module.LEADS[p.key]['vibrato_hz']}

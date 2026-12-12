"""The docs checker: each rule fires on a bad doc, a clean doc set passes, and so does the repo."""
from pathlib import Path

import pytest

import check_docs

REPO = Path(__file__).resolve().parents[4]

PLAIN = '# Title\n\nWhat this file holds.\n\n## Section\n\nA fact.\n'
GOOD = {
    'CHANGELOG.md': '# Changelog\n\nWhat changed in each version.\n\n## v0.2 (2026-12-02)\n\n- B.\n\n## v0.1 (2026-12-01)\n\n- A.\n',
    'docs/amy-notes.md': '# AMY notes\n\nVerified facts.\n\n## Voices\n\n- A fact. [board 2026-12-10]\n  More of it.\n\nA paragraph. [sim AMY 9cdf615]\n\n| A | B |\n|---|---|\n| 1 | 2 |\n',
    'docs/board-notes.md': '# Board notes\n\nVerified facts.\n\n## Timers\n\n- A fact. [source tulipcc f80b9c8d]\n',
    'docs/decisions.md': '# Decisions\n\nIn force.\n\n## Sound\n\n| Since | Decision |\n|---|---|\n| 2026-12-10 | **Stereo first.** |\n',
    'docs/patches.md': '# Patches\n\nThe bank.\n\n## In the bank\n\n| Part | PC | Name | Voice | Character |\n|---|---|---|---|---|\n| Pad | 1 | Glow | unison | y |\n\n## Ideas\n\n| Part | Name | Recipe |\n|---|---|---|\n| Pad | Air | y |\n',
    'docs/control-map.md': '# Control map\n\nThe interface. See [patches](patches.md).\n\n## Playing it\n\nYou play it from MIDI.\n\n### Pad\n\nThe pad plays on channel 1.\n\n| Control | MIDI |\n|---|---|\n| Cutoff | CC 71 |\n\n### Lead\n\nThe lead plays on channel 2.\n\n| Control | MIDI |\n|---|---|\n| Grit | CC 77 |\n\n### Space\n\nBoth parts share it.\n\n| Control | MIDI |\n|---|---|\n| Echo | CC 75 |\n\n## MIDI and CV\n\n| Input | Target | Range / behavior |\n|---|---|---|\n| CV1 | Pad cutoff | 0.8 oct/V |\n',
}


@pytest.fixture
def root(tmp_path):
    for rel in check_docs.DOCS:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(GOOD.get(rel, PLAIN))
    return tmp_path


def findings(root, rel, text):
    (root / rel).write_text(text)
    return [msg for path, n, msg in check_docs.check(root) if path == rel]


def test_a_clean_doc_set_passes(root):
    assert check_docs.check(root) == []


def test_the_repo_docs_pass():
    found = check_docs.check(REPO)
    assert found == [], '\n'.join('%s:%d: %s' % f for f in found)


def test_missing_and_unlisted_docs(root):
    (root / 'docs' / 'sound.md').unlink()
    (root / 'docs' / 'notes.md').write_text(PLAIN)
    found = {(p, m) for p, n, m in check_docs.check(root)}
    assert ('docs/sound.md', 'missing') in found
    assert any(p == 'docs/notes.md' and 'not in the doc set' in m for p, m in found)


@pytest.mark.parametrize('text', ['No title.\n', '# Title\n## Section\n', '# Title\n\n'])
def test_a_title_and_scope_are_required(root, text):
    assert findings(root, 'docs/sound.md', text)


@pytest.mark.parametrize('sentence, what', [
    ('The pad sounds good.', 'verdict'),
    ('The knob feels faster.', 'verdict'),
    ('Verdicts are below.', 'verdict'),
    ('I think the pad is dark.', 'opinion'),
    ('A great pad.', 'opinion'),
    ('Maybe add a fifth.', 'hedging'),
    ('Hear it tomorrow.', 'transient'),
    ('TODO: add this.', 'transient'),
    ('It used to run at 4.', 'history'),
    ('The pad was originally 6 voices.', 'history'),
    ('My rack has room.', 'first person'),
    ('He listens on the left.', 'person'),
    ('Since V0.33 it falls back.', 'version style'),
    ('The user said "make it much brighter".', 'quoted'),
])
def test_wording_rules(root, sentence, what):
    found = findings(root, 'docs/sound.md', PLAIN + sentence + '\n')
    assert any(what in m for m in found), found


@pytest.mark.parametrize('sentence', [
    'Run `amy.send(volume="1,1")` to see it fail.',
    'The `TODO` marker is grep-able.',
    'The modal is "pocket LCD".',
    'I2C at 0x36.',
    'Feedback rises with the echo.',
    '[file](great-loves-tomorrow.md) is linked.',
])
def test_code_short_terms_and_lookalikes_pass(root, sentence):
    found = findings(root, 'docs/sound.md', PLAIN + sentence + '\n')
    assert not any('verdict' in m or 'opinion' in m or 'transient' in m or 'first person' in m
                   or 'quoted' in m for m in found), found


def test_a_paragraph_before_the_first_section_needs_no_tag(root):
    assert not findings(root, 'docs/amy-notes.md', '# AMY notes\n\nScope.\n\nMore scope.\n\n## A\n\n- x [board 2026-12-01]\n')


def test_versions_stay_out_of_headings(root):
    assert any('heading' in m for m in findings(root, 'docs/sound.md', PLAIN + '## Today (v0.7)\n\nx\n'))
    assert not findings(root, 'docs/sound.md', PLAIN + 'Since v0.33 it falls back.\n')


def test_links_must_resolve(root):
    found = findings(root, 'docs/sound.md', PLAIN + 'See [gone](gone.md) and [web](https://x.org).\n')
    assert found == ['link to a missing file: gone.md']


def test_fact_docs_need_source_tags(root):
    text = GOOD['docs/amy-notes.md'] + '\n- Untagged.\n\nAlso untagged.\n\n- Tagged [board 2026-12-01].\n'
    found = findings(root, 'docs/amy-notes.md', text)
    assert len(found) == 2 and 'source tag' in found[0] and 'paragraph' in found[1]


@pytest.mark.parametrize('tag', ['[board 2026-12]', '[sim 9cdf615]', '[source AMY]', '(board, 2026-12-10)'])
def test_malformed_tags_dont_count(root, tag):
    assert findings(root, 'docs/board-notes.md', GOOD['docs/board-notes.md'] + '\n- A fact. %s\n' % tag)


def test_changelog_shape(root):
    assert findings(root, 'CHANGELOG.md', '# Changelog\n\nx\n\n## Version 1\n\n- a\n')
    assert any('newest first' in m for m in findings(
        root, 'CHANGELOG.md', '# Changelog\n\nx\n\n## v0.1 (2026-12-01)\n\n- a\n\n## v0.2 (2026-12-02)\n\n- b\n'))


def test_decisions_shape(root):
    assert any('date' in m for m in findings(
        root, 'docs/decisions.md', GOOD['docs/decisions.md'] + '| Later | **Undated.** |\n'))
    assert any('no decisions table' in m for m in findings(
        root, 'docs/decisions.md', GOOD['docs/decisions.md'] + '\n## Panel\n\nProse only.\n'))


@pytest.mark.parametrize('rel, old, new', [
    ('docs/patches.md', '## Ideas', '## On the drawing board'),
    ('docs/patches.md', '| Part | Name |', '| Name | Part |'),
    ('docs/control-map.md', '## MIDI and CV', '## Live now'),
    ('docs/control-map.md', '| Control | MIDI |\n|---|---|\n| Cutoff', '| Name | CC |\n|---|---|\n| Cutoff'),
])
def test_patch_book_tables_keep_their_shape(root, rel, old, new):
    assert findings(root, rel, GOOD[rel].replace(old, new))


@pytest.mark.parametrize('sentence, what', [
    ('This comes from the control map.', 'where the text comes from'),
    ('No menus, no lists, just two knobs.', "what it isn't"),
    ('A near-limitless module.', 'dramatic'),
    ('An opinionated bank.', 'dramatic'),
    ('It would be a disaster on stage.', 'dramatic'),
    ('This file is the source of truth.', 'dramatic'),
    ('The bank has **pads** and leads.', 'bold in the middle'),
    ('The loop runs row by row: nine stops.', 'payoff'),
    ('The panel is optional: everything works\nwithout it.', 'payoff'),
])
def test_voice_rules(root, sentence, what):
    found = findings(root, 'docs/sound.md', PLAIN + sentence + '\n')
    assert any(what in m for m in found), found


@pytest.mark.parametrize('text', [
    '- **Two parts.** A pad and a lead.\n',
    '- **Expression:** pad CC 71 and CC 76, lead CC 74 and CC 77.\n',
    'The space has three effects: chorus, echo and reverb.\n',
    'Deploy with this:\n\n```bash\nscripts/push.sh\n```\n',
    'Set each bus on its own: `amy.send(bus=1)`.\n',
    '| Name | What |\n|---|---|\n| **Glow** | A pad. |\n',
    'The echo runs per block, not per sample.\n',
])
def test_voice_rules_leave_plain_prose_alone(root, text):
    found = findings(root, 'docs/sound.md', PLAIN + text)
    assert not [m for m in found if 'voice' in m], found

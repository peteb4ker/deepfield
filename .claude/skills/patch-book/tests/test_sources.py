import subprocess
import textwrap

import pytest

from patchbook import sources


def test_sketch_version():
    assert sources.sketch_version('# AMYboard sketch v0.12: pads') == 'v0.12'
    assert sources.sketch_version('print(1)') == 'v?'


def test_bank_blurbs_reads_comments_above_each_key():
    src = textwrap.dedent('''\
        PADS = {
            # First line,
            # second line.
            'a': dict(x=1),
            'b': dict(x=2),
            # c's comment
            'c': dict(x=3),
        }
        OTHER = {
            # not a bank
            'z': 1,
        }
        LEADS = {'d': dict(x=4)}
        ''')
    assert sources.bank_blurbs(src) == {'a': 'First line, second line.', 'b': '', 'c': "c's comment",
                                        'd': ''}


def test_bank_blurbs_ignores_computed_banks():
    assert sources.bank_blurbs('PADS = make_pads()\n') == {}


def test_md_tables_tracks_sections_and_skips_separators():
    text = textwrap.dedent('''\
        # Top
        | a | b |
        |---|:-:|
        | 1 | 2 |
        ## Next
        not a table
        | 3 | 4 |
        ''')
    assert list(sources.md_tables(text)) == [('Top', ['a', 'b']), ('Top', ['1', '2']),
                                             ('Next', ['3', '4'])]


def test_patch_plan(mini_repo):
    plan = sources.patch_plan((mini_repo / 'docs' / 'patches.md').read_text())
    assert set(plan) == {'warm', 'cold', 'glass', 'zap', 'drone'}
    assert plan['warm'] == dict(kind='pad', pc='0', name='Warm', refs='Lane 8', recipe='Saws.')
    assert plan['cold']['recipe'] == 'Darker -> slower.'
    assert plan['zap']['kind'] == 'lead'
    assert plan['glass']['pc'] == '-'
    assert plan['drone']['kind'] == 'stab'


def test_patch_plan_ignores_unknown_sections_parts_and_short_rows():
    text = ('## Things\n| Pad | 0 | A | unison | b | c |\n'
            '## In the bank\n| Pad | 0 | B |\n| Bass | 1 | C | unison | d | e |\n'
            '## Ideas\n| Pad | D |\n')
    assert sources.patch_plan(text) == {}


def test_live_controls(mini_repo):
    controls = sources.live_controls((mini_repo / 'docs' / 'control-map.md').read_text())
    assert [c[0] for c in controls] == ['MIDI ch 1 notes', 'CV1 (0–5 V)']


def test_read_doc_missing_is_empty(tmp_path):
    assert sources.read_doc(tmp_path, 'nope.md') == ''


class FakeRun:
    def __init__(self, outputs=None, error=None):
        self.outputs, self.error, self.calls = outputs or {}, error, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(cmd, 0, stdout=self.outputs.get(cmd[3], ''), stderr='')


def test_git_info_clean_and_dirty():
    assert sources.git_info('/r', run=FakeRun({'rev-parse': 'abc1234\n', 'status': ''})) == ('abc1234', False)
    assert sources.git_info('/r', run=FakeRun({'rev-parse': 'abc1234', 'status': ' M sketch.py'})) == ('abc1234', True)


@pytest.mark.parametrize('error', [OSError('no git'), subprocess.TimeoutExpired('git', 10)])
def test_git_info_without_git(error):
    assert sources.git_info('/r', run=FakeRun(error=error)) == ('no-git', False)


def test_git_info_on_this_repo():
    sha, dirty = sources.git_info('.')
    assert sha and isinstance(dirty, bool)

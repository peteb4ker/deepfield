"""The project page's generated parts, off the network and without ffmpeg."""
from pathlib import Path

import numpy as np
import pytest

import build_site
import check_docs
from bench.loader import load

ROOT = Path(__file__).resolve().parents[2]
SK = load(ROOT / 'sketch.py')


def test_inline_markdown_renders_code_bold_and_links_to_github():
    out = build_site.md_inline('**Hook** at `0.7` <b>, see [notes](amy-notes.md) and [AMY](https://x.org)')
    assert '<strong>Hook</strong>' in out and '<code>0.7</code>' in out and '&lt;b&gt;' in out
    assert 'href="%s/blob/main/docs/amy-notes.md"' % build_site.REPO in out
    assert 'href="https://x.org"' in out


def test_relative_links_resolve_from_the_doc_folder():
    assert build_site._resolve('docs/', '../CHANGELOG.md') == 'CHANGELOG.md'
    assert build_site._resolve('docs/', '../board_snapshot/default_sketch.py') == 'board_snapshot/default_sketch.py'


def test_the_bank_lists_every_patch_the_sketch_plays_in_order():
    names = [e['name'].lower() for e in build_site.bank()]
    assert names == list(SK.PAD_BANK) + list(SK.LEAD_BANK)
    assert all(e['pc'] != '-' and e['recipe'] for e in build_site.bank())


def test_playing_it_comes_from_the_control_map():
    note, groups, after = build_site.playing()
    assert note.startswith('Deepfield is controlled with its rotary knob')
    assert [g[0] for g in groups] == ['Pad', 'Lead', 'Space']
    assert all(rows and all(len(r) == 2 for r in rows) for _, _, rows in groups)
    assert ['Cutoff', 'CC 71'] in groups[0][2] and 'CV page' in after


def test_the_docs_index_covers_the_doc_set_but_the_readme_and_agent_brief():
    index = build_site.docs_index()
    assert [path for _, path, _ in index] == [d for d in check_docs.DOCS if d not in ('README.md', 'CLAUDE.md')]
    assert all(title and scope.endswith('.') for title, _, scope in index)


def test_getting_started_has_the_readme_commands():
    assert build_site.getting_started() == ['uv sync --dev', 'uv run pytest',
                                            'uv run python -m bench audition', 'scripts/push.sh']


def test_the_waveform_is_a_closed_path_across_the_full_width():
    x = np.sin(np.linspace(0, 200, 44100))[:, None] * np.linspace(0, 1, 44100)[:, None] * [1, 1]
    path = build_site.waveform_path(x, points=10)
    assert path.startswith('M0,') and path.endswith('Z') and 'L9,' in path


def test_the_panel_screens_are_drawn_by_ui(tmp_path):
    shots = build_site.render_screens(tmp_path)
    assert [Path(s).stem for s, _ in shots] == ['home', 'browse', 'macro', 'system', 'cv-tab', 'cv', 'cv-jack', 'cv-cell', 'saver']
    for src, caption in shots:
        w, h = build_site.png_size(tmp_path / src)
        assert w == h > 128 and caption


@pytest.mark.parametrize('text, first', [
    ('# T\n\nOne. Two.\n\n## S\n', 'One.'),
    ('# T\n\nA line\nwrapped here. More.\n', 'A line wrapped here.'),
])
def test_a_docs_scope_line_is_its_first_sentence(text, first):
    assert build_site.scope_line(text) == first


def test_the_hero_is_the_panel_loop_at_the_screens_size(tmp_path):
    from PIL import Image
    shots = build_site.render_screens(tmp_path)
    movie = build_site.render_movie(tmp_path)
    with Image.open(tmp_path / movie) as im:
        assert im.format == 'WEBP' and im.is_animated and im.n_frames > 50
        assert im.size == build_site.png_size(tmp_path / shots[0][0])


def test_the_readme_says_contributions_are_welcome():
    assert build_site.readme_contributing().startswith('Contributions are welcome.')


def test_the_header_links_the_issues_and_welcomes_contributions(tmp_path):
    shots = build_site.render_screens(tmp_path)
    html = build_site.page(build_site.project_info(), [], build_site.bank(), shots, build_site.playing(),
                           build_site.docs_index(), build_site.getting_started(), 'book.pdf', tmp_path)
    header = html.split('<header', 1)[1].split('</header>', 1)[0]
    assert '<a class="button" href="%s/issues">Ideas and issues</a>' % build_site.REPO in header
    assert '<p class="contribute">Contributions are welcome.' in header
    assert header.index('Ideas and issues') < header.index('class="contribute"')


def test_the_page_says_why_deepfield_exists_from_the_readme(tmp_path):
    why = build_site.readme_section('Why it exists')
    assert len(why) == 2 and why[0].startswith('Eurorack is infinitely configurable')
    shots = build_site.render_screens(tmp_path)
    html = build_site.page(build_site.project_info(), [], build_site.bank(), shots, build_site.playing(),
                           build_site.docs_index(), build_site.getting_started(), 'book.pdf', tmp_path)
    section = html.split('<section id="why"', 1)[1].split('</section>', 1)[0]
    assert all(p in section for p in why)
    assert html.index('id="why"') < html.index('id="listen"')

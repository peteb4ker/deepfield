import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader

from patchbook import cli
from patchbook.render import render

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'patch_book.py'
PAPER_FILL = b'.960784 .941176 .901961 rg\nn 0 0 792 612 re f'   # theme.PAPER over the whole page


def pdf_text(path):
    return [page.extract_text() for page in PdfReader(str(path)).pages]


def test_render_writes_every_page(mini_book, tmp_path):
    out = tmp_path / 'nested' / 'book.pdf'
    assert render(mini_book, out) == mini_book.page_count == 6
    text = pdf_text(out)
    assert len(text) == 6
    assert 'Patch Book' in text[0] and 'Warm' in text[0] and 'Live controls' in text[0]
    assert 'Warm' in text[1] and 'Cold' in text[2] and 'Zap' in text[3]
    assert 'On the drawing board' in text[4] and 'Glass' in text[4]
    assert 'Live controls' in text[5] and 'Pad cutoff' in text[5]
    meta = PdfReader(str(out)).metadata
    assert meta.title == 'AMYboard Patch Book v9.9'


def test_render_skips_the_drawing_board_when_everything_is_built(mini_book, tmp_path):
    mini_book.ideas = []
    out = tmp_path / 'book.pdf'
    assert render(mini_book, out) == 5
    assert not any('On the drawing board' in t for t in pdf_text(out)[1:])


def test_render_marks_draft_and_boot_patches(mini_book, tmp_path):
    out = tmp_path / 'book.pdf'
    render(mini_book, out)
    text = pdf_text(out)
    squash = [t.replace(' ', '') for t in text]
    assert 'DRAFT' in squash[1] and 'BOOTS' in squash[1]       # Warm boots
    assert 'DRAFT' in squash[2] and 'BOOTS' not in squash[2]   # Cold doesn't
    mini_book.info.dirty = False
    render(mini_book, out)
    assert 'DRAFT' not in pdf_text(out)[1].replace(' ', '')


def test_white_paper_skips_the_cream_fill(mini_book, tmp_path):
    cream, white = tmp_path / 'cream.pdf', tmp_path / 'white.pdf'
    render(mini_book, cream)
    render(mini_book, white, white=True)
    cream_page = PdfReader(str(cream)).pages[1].get_contents().get_data()
    white_page = PdfReader(str(white)).pages[1].get_contents().get_data()
    assert PAPER_FILL in cream_page and PAPER_FILL not in white_page


def test_cli_main(mini_repo, tmp_path, capsys):
    out = cli.main(['--repo', str(mini_repo), '--out', str(tmp_path / 'x.pdf')])
    assert out.exists()
    assert '(6 pages: 3 patches, 2 proposed)' in capsys.readouterr().out


def test_cli_default_output_path(mini_repo):
    out = cli.main(['--repo', str(mini_repo)])
    assert out == mini_repo / 'printouts' / 'patch-book-v9.9.pdf' and out.exists()


def test_cli_needs_a_sketch(tmp_path):
    with pytest.raises(SystemExit, match='no sketch.py'):
        cli.main(['--repo', str(tmp_path)])


def test_parse_args_defaults():
    args = cli.parse_args([])
    assert (args.repo, args.out, args.white) == ('.', None, False)


def test_script_runs_as_documented(mini_repo, tmp_path):
    """The SKILL.md command: run the script by path, from the repo root."""
    out = tmp_path / 'y.pdf'
    result = subprocess.run([sys.executable, str(SCRIPT), '--out', str(out)], cwd=mini_repo,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert out.exists() and 'patches' in result.stdout

"""docs/screens/ is what ui.py draws (the docs-sync skill redraws it)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('docs_sync', ROOT / '.claude/skills/docs-sync/scripts/docs_sync.py')
docs_sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs_sync)


def test_the_docs_screens_match_what_ui_draws():
    assert docs_sync.stale_screens() == [], 'run: uv run python .claude/skills/docs-sync/scripts/docs_sync.py screens'


def test_the_control_map_shows_every_screen():
    text = (ROOT / 'docs' / 'control-map.md').read_text()
    for png in sorted((ROOT / 'docs' / 'screens').glob('*.png')):
        assert '](screens/%s)' % png.name in text, png.name

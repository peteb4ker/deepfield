"""The commit gate (.claude/hooks/docs_gate.py) and the docs-sync plan, on a scratch repo."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


gate = module('docs_gate', ROOT / '.claude/hooks/docs_gate.py')
sync = module('docs_sync', ROOT / '.claude/skills/docs-sync/scripts/docs_sync.py')


@pytest.fixture
def repo(tmp_path):
    def git(*a):
        subprocess.run(('git',) + a, cwd=tmp_path, check=True, capture_output=True)
    git('init', '-q')
    git('config', 'user.email', 'test@example.com')
    git('config', 'user.name', 'test')
    (tmp_path / 'README.md').write_text('x\n')
    git('add', '.')
    git('commit', '-qm', 'start')
    return tmp_path, git


def stage_code(path, git):
    (path / 'ui.py').write_text('x = 1\n')
    git('add', 'ui.py')


@pytest.mark.parametrize('command', [
    'git status', 'git log --oneline', 'echo commit', 'git commit-tree x',
    "cat > t.py <<'EOF'\nrun('git commit -am x')\nEOF\nuv run pytest",      # a heredoc's text isn't a command
    'cat > m.txt <<EOF\n  git commit -m x\nEOF',
])
def test_other_commands_pass(repo, command):
    path, git = repo
    stage_code(path, git)
    assert gate.gate(command, str(path)) is None


def test_docs_and_tests_alone_pass(repo):
    path, git = repo
    (path / 'docs').mkdir()
    (path / 'docs' / 'a.md').write_text('# A\n')
    (path / 'tests').mkdir()
    (path / 'tests' / 'test_a.py').write_text('\n')
    git('add', '.')
    assert gate.gate('git commit -m "docs"', str(path)) is None


@pytest.mark.parametrize('command', ['git commit -m "x"', 'cd /a && git commit -F msg', 'git -C . commit -q -F -'])
def test_a_code_commit_waits_for_the_sign_off(repo, command):
    path, git = repo
    stage_code(path, git)
    reason = gate.gate(command, str(path))
    assert reason and 'docs-sync' in reason and 'ui.py' in reason


def test_the_sign_off_covers_exactly_what_is_staged(repo):
    path, git = repo
    stage_code(path, git)
    tree = subprocess.run(['git', 'write-tree'], cwd=path, capture_output=True, text=True).stdout.strip()
    (path / '.git' / 'docs-sync').write_text(tree + '\n')
    assert gate.gate('git commit -m x', str(path)) is None
    (path / 'sketch.py').write_text('y = 2\n')
    git('add', 'sketch.py')
    assert gate.gate('git commit -m x', str(path))            # staged more since the sign-off


@pytest.mark.parametrize('command', ['git add -A && git commit -m x', "git add ui.py && git commit -q -F - <<'EOF'\nm\nEOF",
                                     'git rm a; git commit -m x', 'git -C . add . && git -C . commit -m x'])
def test_staging_and_committing_in_one_command_stops(repo, command):
    # The hook runs before the command, so it would check the index before the add: nothing staged yet.
    path, _ = repo
    reason = gate.gate(command, str(path))
    assert reason and 'one go' in reason


@pytest.mark.parametrize('command', ['git commit -am x', 'git commit -a -m x', 'git commit --all -m x'])
def test_commit_all_always_stops(repo, command):
    path, _ = repo
    assert '-a' in gate.gate(command, str(path))


def test_the_hook_stops_with_exit_2_and_says_why(repo):
    path, git = repo
    stage_code(path, git)
    r = subprocess.run([sys.executable, str(ROOT / '.claude/hooks/docs_gate.py')], capture_output=True, text=True,
                       input=json.dumps({'tool_input': {'command': 'git commit -m x'}, 'cwd': str(path)}))
    assert r.returncode == 2 and 'docs-sync' in r.stderr


def test_the_settings_run_the_gate_before_bash():
    settings = json.loads((ROOT / '.claude' / 'settings.json').read_text())
    (entry,) = [e for e in settings['hooks']['PreToolUse'] if e['matcher'] == 'Bash']
    assert entry['hooks'][0]['command'].endswith('.claude/hooks/docs_gate.py"')


@pytest.mark.parametrize('path,doc', [('ui.py', 'docs/screens/'), ('sketch.py', 'CHANGELOG.md'),
                                      ('sketch_parts/engine.py', 'docs/architecture.md'),
                                      ('bench/sim.py', 'docs/simulator.md'), ('board/sketch.py', 'docs/hardware.md')])
def test_the_plan_maps_code_to_its_docs(path, doc):
    assert doc in sync.docs_for(path)[0]


def test_every_path_the_gate_stops_has_docs_in_the_plan():
    for prefix in gate.FEATURE:
        probe = prefix + 'x.py' if prefix.endswith('/') else prefix
        assert sync.docs_for(probe)[1] != 'not mapped: check the doc set table in project-docs', prefix


def test_screens_leaves_unchanged_screens_alone(capsys):
    before = {p.name: p.stat().st_mtime_ns for p in sync.DOCS_SCREENS.glob('*.png')}
    assert sync.stale_screens() == [], 'run docs_sync.py screens first'
    sync.screens()
    assert 'redrawn' not in capsys.readouterr().out
    assert {p.name: p.stat().st_mtime_ns for p in sync.DOCS_SCREENS.glob('*.png')} == before

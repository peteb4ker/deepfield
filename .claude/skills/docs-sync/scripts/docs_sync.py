"""docs-sync: bring the docs up to date with a change before it is committed.

    uv run python .claude/skills/docs-sync/scripts/docs_sync.py plan [BASE]
    uv run python .claude/skills/docs-sync/scripts/docs_sync.py screens
    uv run python .claude/skills/docs-sync/scripts/docs_sync.py check
    uv run python .claude/skills/docs-sync/scripts/docs_sync.py mark

plan     the files the change touches (against BASE, default the merge base with origin/main,
         plus anything staged or not) and, for each, the docs to check.
screens  redraw docs/screens/ from ui.py with the sketch's own state.
check    the project-docs checker, and the screens against a fresh render.
mark     check, then sign off the staged change: the commit gate (.claude/hooks/docs_gate.py)
         lets a commit of exactly this staged tree through.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DOCS_SCREENS = ROOT / 'docs' / 'screens'
SCREEN_SCALE = 2          # PNG pixels per OLED pixel in the docs (the project page uses its own)

# Where a change lands in the docs: (path prefix, docs to check, what to look for). First match
# wins per file, so the specific prefixes come first.
MAP = (
    ('ui.py', ('docs/control-map.md', 'docs/screens/', 'docs/decisions.md', 'CHANGELOG.md'),
     'panel behavior, screens and their decisions'),
    ('sketch_parts/panel.py', ('docs/control-map.md', 'docs/screens/', 'docs/architecture.md', 'CHANGELOG.md'),
     'the panel glue: what the panel shows and when it redraws'),
    ('sketch.py', ('CHANGELOG.md', 'docs/patches.md', 'docs/control-map.md', 'docs/architecture.md',
                   'docs/decisions.md', 'README.md', 'docs/screens/'),
     'constants, banks and the version: bump it, then patches, ranges and defaults'),
    ('sketch_parts/', ('CHANGELOG.md', 'docs/control-map.md', 'docs/architecture.md', 'docs/decisions.md'),
     'builders, engine and boot: behavior, structure and boot order'),
    ('board/', ('docs/hardware.md', 'docs/architecture.md'), 'the loader: boot, fallback and recovery'),
    ('scripts/', ('docs/hardware.md', 'docs/architecture.md', 'CLAUDE.md'), 'deploying and tooling'),
    ('bench/', ('docs/simulator.md',), 'the simulator and bench tools'),
    ('web/', ('README.md',), 'the project page: it is generated, so change the docs it reads'),
    ('.claude/skills/', ('CLAUDE.md', 'the skill\'s own SKILL.md'), 'skills and their rules'),
    ('.claude/', ('CLAUDE.md',), 'agent settings and hooks'),
    ('.github/', ('README.md', 'CLAUDE.md'), 'CI and deploys'),
    ('pyproject.toml', ('README.md', 'CLAUDE.md', 'docs/simulator.md'), 'dependencies and test paths'),
    ('tests/', (), 'tests: no doc, unless a test records a decision'),
    ('docs/', (), 'docs: the checker covers them'),
)
DOC_FILES = ('README.md', 'CHANGELOG.md', 'CLAUDE.md')


def git(*args):
    return subprocess.run(('git',) + args, cwd=ROOT, check=True, capture_output=True, text=True).stdout


def changed(base=None):
    """Every file the change touches: committed since `base`, staged, unstaged or new."""
    if base is None:
        try:
            base = git('merge-base', 'HEAD', 'origin/main').strip()
        except subprocess.CalledProcessError:
            base = 'HEAD'
    files = set(git('diff', '--name-only', base).split())
    files |= set(git('diff', '--name-only', '--cached').split())
    files |= set(git('ls-files', '--others', '--exclude-standard').split())
    return sorted(files)


def docs_for(path):
    for prefix, docs, why in MAP:
        if path == prefix or path.startswith(prefix):
            return docs, why
    if path in DOC_FILES:
        return (), 'a doc: the checker covers it'
    return ('README.md',), 'not mapped: check the doc set table in project-docs'


def plan(base=None):
    files = changed(base)
    if not files:
        print('Nothing changed.')
        return 0
    todo = {}
    for f in files:
        docs, why = docs_for(f)
        print('%-44s %s' % (f, why))
        for d in docs:
            todo.setdefault(d, []).append(f)
    print('\nDocs to check:')
    touched = set(files)
    for d, by in sorted(todo.items()):
        mark = 'changed' if d in touched or (d.endswith('/') and any(t.startswith(d) for t in touched)) else '-'
        print('  %-36s %-8s for %s' % (d, mark, ', '.join(sorted(set(by)))))
    return 0


def render(out):
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'web'))
    import build_site
    return build_site.render_screens(Path(out), scale=SCREEN_SCALE)


def screens():
    """Redraw docs/screens/: write the screens whose pixels changed and the new ones, remove
    the ones that went away, and print each. An unchanged screen keeps its file."""
    import shutil
    with tempfile.TemporaryDirectory() as tmp:
        shots = render(tmp)
        fresh = {p.name: p for p in (Path(tmp) / 'screens').glob('*.png')}
        have = {p.name: p for p in DOCS_SCREENS.glob('*.png')}
        changed = set(stale_between(fresh, have))
        DOCS_SCREENS.mkdir(parents=True, exist_ok=True)
        for name in sorted(changed):
            if name not in fresh:
                have[name].unlink()
                print('removed  docs/screens/%s' % name)
            else:
                shutil.copyfile(fresh[name], DOCS_SCREENS / name)
                print('%s docs/screens/%s' % ('added   ' if name not in have else 'redrawn ', name))
    print('%d screens in docs/screens/' % len(shots))
    return 0


def stale_between(fresh, have):
    """The names in either {name: path} whose image is missing from the other or differs in pixels."""
    import numpy as np
    from PIL import Image
    stale = sorted(set(fresh) ^ set(have))
    for name in sorted(set(fresh) & set(have)):
        if not np.array_equal(np.asarray(Image.open(fresh[name])), np.asarray(Image.open(have[name]))):
            stale.append(name)
    return stale


def stale_screens():
    """The docs' screens that differ from a fresh render (compared pixel by pixel)."""
    with tempfile.TemporaryDirectory() as tmp:
        render(tmp)
        fresh = {p.name: p for p in (Path(tmp) / 'screens').glob('*.png')}
        return stale_between(fresh, {p.name: p for p in DOCS_SCREENS.glob('*.png')})


def check():
    ok = True
    r = subprocess.run([sys.executable, str(ROOT / '.claude/skills/project-docs/scripts/check_docs.py')], cwd=ROOT)
    ok &= r.returncode == 0
    stale = stale_screens()
    if stale:
        print('docs/screens/ is stale (run `docs_sync.py screens`): %s' % ', '.join(stale))
        ok = False
    else:
        print('docs/screens/ matches ui.py')
    return 0 if ok else 1


def marker():
    return ROOT / git('rev-parse', '--git-path', 'docs-sync').strip()


def mark():
    """Check, then record the staged tree as signed off for the commit gate."""
    if check():
        print('Not signed off: fix the above first.')
        return 1
    unstaged = [f for f in git('diff', '--name-only').split() + git('ls-files', '--others', '--exclude-standard').split()
                if f.startswith('docs/') or f in DOC_FILES]
    if unstaged:
        print('Not signed off: doc changes are not staged: %s' % ', '.join(unstaged))
        return 1
    tree = git('write-tree').strip()
    marker().write_text(tree + '\n')
    print('Signed off the staged change (%s): commit it as it is staged.' % tree[:12])
    return 0


def main(argv):
    cmd = argv[0] if argv else 'plan'
    if cmd == 'plan':
        return plan(argv[1] if len(argv) > 1 else None)
    if cmd in ('screens', 'check', 'mark'):
        return {'screens': screens, 'check': check, 'mark': mark}[cmd]()
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

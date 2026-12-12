"""Claude Code PreToolUse hook (Bash): a `git commit` that carries code waits for the docs-sync
skill's sign-off of exactly what is staged (.claude/skills/docs-sync). Commits of docs or
tests alone pass. Reads the hook's JSON on stdin; exit 2 stops the command and shows stderr."""
import json
import re
import subprocess
import sys

# Staged paths that need the docs pass: the sketch, the panel, the loader, tooling, the
# simulator, the project page, skills and hooks, CI and dependencies.
FEATURE = ('sketch.py', 'sketch_parts/', 'ui.py', 'board/', 'scripts/', 'bench/', 'web/',
           '.claude/', '.github/', 'pyproject.toml')
COMMIT = re.compile(r'(^|[;&|(]\s*|\s)git(\s+-C\s+\S+)?\s+commit(?![-\w])')
ALL = re.compile(r'\bcommit\b[^;&|]*\s(-[a-zA-Z]*a[a-zA-Z]*|--all)\b')

SKILL = ('Run the docs-sync skill (.claude/skills/docs-sync/SKILL.md) on this change: it updates '
         'the docs and screens, then signs off the staged tree with '
         '`uv run python .claude/skills/docs-sync/scripts/docs_sync.py mark`.')


HEREDOC = re.compile(r'<<-?\s*([\'"]?)(\w+)\1')


def without_heredocs(command):
    """The command with every heredoc's body taken out: text written to a file or piped to a
    program (a commit message, a test) isn't a command."""
    out, end = [], None
    for line in command.split('\n'):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        out.append(line)
        m = HEREDOC.search(line)
        if m:
            end = m.group(2)
    return '\n'.join(out)


def git(*args, cwd=None):
    return subprocess.run(('git',) + args, cwd=cwd, capture_output=True, text=True).stdout.strip()


# Anything in the same command that changes the index runs after this check,
# so the check would see the wrong staged set.
STAGES = re.compile(r'\bgit(\s+-C\s+\S+)?\s+(add|rm|mv|restore|reset|stash|checkout|apply|cherry-pick|merge|pull)\b')


def gate(command, cwd=None):
    """None to let it through, or the reason it's stopped."""
    command = without_heredocs(command)
    if not COMMIT.search(command):
        return None
    if ALL.search(command):
        return ('Commit gate: `git commit -a` stages files the docs pass hasn\'t seen. Stage with '
                '`git add`, then commit without -a. ' + SKILL)
    if STAGES.search(command):
        return ('Commit gate: this command changes what is staged and commits in one go, so the '
                'gate can\'t see what the commit will hold. Stage in one command, sign off, then '
                'commit in another. ' + SKILL)
    staged = git('diff', '--cached', '--name-only', cwd=cwd).split()
    code = [f for f in staged if f.startswith(FEATURE)]
    if not code:
        return None
    path = git('rev-parse', '--git-path', 'docs-sync', cwd=cwd)
    try:
        with open(path if cwd is None or path.startswith('/') else '%s/%s' % (cwd, path)) as f:
            signed = f.read().strip()
    except OSError:
        signed = ''
    if signed and signed == git('write-tree', cwd=cwd):
        return None
    return ('Commit gate: this commit changes %s, and the docs pass hasn\'t signed off what is '
            'staged now. ' % ', '.join(code[:4] + (['...'] if len(code) > 4 else [])) + SKILL)


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    reason = gate(data.get('tool_input', {}).get('command', ''), data.get('cwd'))
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())

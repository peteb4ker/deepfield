"""Read the repo's docs, the sketch's comments, and git state."""
import ast
import re
import subprocess
from pathlib import Path

from .textutil import clean

_SEPARATOR = re.compile(r'^\|[\s\-|:]+\|$')


def sketch_version(src):
    m = re.search(r'sketch (v[\d.]+)', src)
    return m.group(1) if m else 'v?'


def bank_blurbs(src, banks=('PADS', 'LEADS')):
    """{sound key: the comment lines directly above it} for the named bank dicts."""
    lines = src.splitlines()
    blurbs = {}
    for node in ast.parse(src).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id in banks
                and isinstance(node.value, ast.Dict)):
            continue
        for key in node.value.keys:
            if not isinstance(key, ast.Constant):
                continue
            comment, i = [], key.lineno - 2
            while i >= 0 and lines[i].strip().startswith('#'):
                comment.insert(0, lines[i].strip().lstrip('#').strip())
                i -= 1
            blurbs[key.value] = ' '.join(comment)
    return blurbs


def md_tables(text):
    """Yield (section heading, cells) for every markdown table row, header rows included."""
    section = ''
    for line in text.splitlines():
        if line.startswith('#'):
            section = line.lstrip('#').strip()
        elif line.startswith('|') and not _SEPARATOR.match(line):
            yield section, [c.strip() for c in line.strip().strip('|').split('|')]


def _read(path):
    path = Path(path)
    return path.read_text() if path.exists() else ''


_KINDS = {'pad': 'pad', 'lead': 'lead', 'chord stab': 'stab', 'stab': 'stab'}


def patch_plan(text):
    """docs/patches.md -> {lower name: entry} from "In the bank" and "Ideas".

    In the bank: | Part | PC | Name | Voice | Aiming at | Character |
    Ideas:       | Part | Name | Aiming at | Recipe |
    """
    plan = {}
    for section, cells in md_tables(text):
        heading = section.lower()
        if heading.startswith('in the bank') and len(cells) == 6 and cells[0] != 'Part':
            part, pc, name, _voice, refs, recipe = cells
        elif heading.startswith('ideas') and len(cells) == 4 and cells[0] != 'Part':
            part, name, refs, recipe = cells
            pc = '-'
        else:
            continue
        kind = _KINDS.get(clean(part).strip().lower())
        if not kind:
            continue
        name = clean(name).strip()
        plan[name.lower()] = dict(kind=kind, pc=pc, name=name, refs=clean(refs), recipe=clean(recipe))
    return plan


def table_rows(text, section_prefix, width, header_first_cell):
    """Body rows of the table(s) under headings starting with `section_prefix`."""
    return [cells for section, cells in md_tables(text)
            if section.lower().startswith(section_prefix) and len(cells) == width
            and cells[0] != header_first_cell]


def live_controls(text):
    """docs/control-map.md "MIDI and CV": [input, target, range] rows."""
    return table_rows(text, 'midi and cv', 3, 'Input')


def read_doc(root, name):
    return _read(Path(root) / 'docs' / name)


def git_info(root, run=subprocess.run):
    """(short sha or 'no-git', whether sketch.py has uncommitted changes)."""
    def git(*args):
        try:
            return run(['git', '-C', str(root), *args], capture_output=True,
                       text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ''
    return git('rev-parse', '--short', 'HEAD') or 'no-git', bool(git('status', '--porcelain', 'sketch.py'))

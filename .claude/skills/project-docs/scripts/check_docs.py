"""Check deepfield's docs against the project-docs skill's rules.

    uv run python .claude/skills/project-docs/scripts/check_docs.py [repo root]

Prints one line per finding (path:line: message) and exits 1 if there are any.
"""
import re
import sys
from pathlib import Path

DOCS = (
    'README.md', 'CLAUDE.md', 'CHANGELOG.md',
    'docs/hardware.md', 'docs/control-map.md', 'docs/architecture.md',
    'docs/patches.md', 'docs/sound.md', 'docs/amy-notes.md', 'docs/board-notes.md',
    'docs/simulator.md', 'docs/decisions.md',
)
FACT_DOCS = ('docs/amy-notes.md', 'docs/board-notes.md')

TAG = re.compile(r'\[(?:board \d{4}-\d{2}-\d{2}|sim AMY [0-9a-f]{7,}|source [\w.-]+ [0-9a-f]{7,})\]')

# (pattern, what it is). Checked on prose only: code, link targets and comments are removed first.
WORDING = [
    (re.compile(r'\b(?:looks?|sounds?|feels?|felt|seems?) (?:good|great|right|fine|better|nice|okay|ok)\b', re.I), 'a verdict'),
    (re.compile(r'\b(?:feels?|felt)\b', re.I), 'a verdict (how it felt)'),
    (re.compile(r'\bverdicts?\b', re.I), 'a verdict'),
    (re.compile(r'\b(?:i think|we think|in my opinion|imo|i guess)\b', re.I), 'an opinion'),
    (re.compile(r'\b(?:nice|awesome|love|loved|hate|cool|great)\b', re.I), 'an opinion'),
    (re.compile(r'\b(?:maybe|perhaps|probably|hopefully)\b', re.I), 'hedging: state it or leave it out'),
    (re.compile(r'\b(?:tomorrow|yesterday|today|tonight|for now|next session|this week|right now)\b', re.I), 'a transient note'),
    (re.compile(r'\b(?:TODO|FIXME|TBD|XXX)\b'), 'a transient note'),
    (re.compile(r'\b(?:used to|originally|previously|at first|first had)\b', re.I), 'history: describe what is'),
    (re.compile(r"\b(?:I|I'm|I've|I'd|[Mm]e|[Mm]y|[Mm]ine)\b"), 'first person'),
    (re.compile(r'\b(?:he|she|him|his|her|hers)\b', re.I), 'a person: write "the user" or rephrase'),
    (re.compile(r'\bV\d+\.\d+'), 'version style: write v0.N'),
    # Voice (#45): say what a thing is and does, plainly.
    (re.compile(r'\bno [\w -]+, no [\w -]+,? (?:and )?(?:just|only)\b', re.I), "voice: a list of what it isn't; say what it is"),
    (re.compile(r'\b(?:near-limitless|limitless|opinionated|disaster|lush|punchy|stunning|seamless(?:ly)?|robust|'
                r'powerful|crucial(?:ly)?|effortless(?:ly)?|simply|truly|source of truth)\b', re.I),
     'voice: a dramatic or salesy word; name the effect'),
    (re.compile(r'\b(?:this|it|these) (?:comes?|is taken|are taken|is generated|are generated) from\b', re.I),
     'voice: narrates where the text comes from; say what the reader finds there'),
]
BOLD = re.compile(r'\*\*[^*]+\*\*')
LIST_MARK = re.compile(r'^\s*(?:[-*]|\d+\.)\s+')
SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=[A-Z`*(])')
PAYOFF_WORDS = 7           # a colon followed by this few words, with no list in them, is a payoff
QUOTE = re.compile(r'"([^"\n]+)"')
LINK = re.compile(r'\[[^\]]*\]\(([^)\s]+)\)')
VERSION_IN_HEADING = re.compile(r'\bv\d+\.\d+', re.I)
ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
CHANGELOG_HEADING = re.compile(r'^## v(\d+)\.(\d+) \((\d{4}-\d{2}-\d{2})\)$')

TABLE_SHAPES = {
    'docs/patches.md': {
        'In the bank': '| Part | PC | Name | Voice | Character |',
        'Ideas': '| Part | Name | Recipe |',
    },
    'docs/control-map.md': {
        'Playing it': '| You want to | Send |',
        'MIDI and CV': '| Input | Target | Range / behavior |',
    },
}


def prose_lines(text):
    """[(line number, prose)]: fenced code dropped, inline code, link targets and comments blanked."""
    text = re.sub(r'<!--.*?-->', lambda m: '\n' * m.group().count('\n'), text, flags=re.S)
    out, fenced = [], False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith('```'):
            fenced = not fenced
            continue
        if fenced:
            continue
        line = re.sub(r'`[^`]*`', '``', line)
        line = re.sub(r'\]\([^)]*\)', ']()', line)
        out.append((n, line))
    return out


def blocks(text):
    """[(first line number, [lines])] separated by blank lines, fenced code skipped."""
    result, current, start, fenced = [], [], 0, False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith('```'):
            fenced = not fenced
            continue
        if fenced:
            continue
        if line.strip():
            if not current:
                start = n
            current.append(line)
        elif current:
            result.append((start, current))
            current = []
    if current:
        result.append((start, current))
    return result


def check_scope(rel, text):
    lines = text.splitlines()
    if not lines or not lines[0].startswith('# '):
        return [(rel, 1, 'starts without an H1 title')]
    for line in lines[1:]:
        if line.startswith('#'):
            return [(rel, 1, 'no scope paragraph between the title and the first section')]
        if line.strip():
            return []
    return [(rel, 1, 'no scope paragraph after the title')]


def check_wording(rel, text):
    found = []
    for n, line in prose_lines(text):
        for pattern, what in WORDING:
            m = pattern.search(line)
            if m:
                found.append((rel, n, '%s: %r' % (what, m.group())))
        for m in QUOTE.finditer(line):
            if len(m.group(1).split()) >= 3:
                found.append((rel, n, 'a quoted passage (quote no one; put labels in backticks): %r' % m.group()))
        if rel != 'CHANGELOG.md' and line.startswith('#') and VERSION_IN_HEADING.search(line):
            found.append((rel, n, 'a version number in a heading'))
    return found


def bold_mid_sentence(line):
    """Whether `line` has bold anywhere but at the start of a bullet, a table cell or a line."""
    cells = line.strip().strip('|').split('|') if line.startswith('|') else [LIST_MARK.sub('', line)]
    for cell in cells:
        cell = cell.strip()
        for m in BOLD.finditer(cell):
            if m.start() > 0:
                return True
    return False


def colon_payoffs(block):
    """The sentences in a block of prose where a colon leads to a short payoff, not a list."""
    text = ' '.join(re.sub(r'`[^`]*`', '``', line.strip()) for line in block)
    text = re.sub(r'\]\([^)]*\)', ']()', text)
    found = []
    for sentence in SENTENCE_END.split(text):
        sentence = BOLD.sub('', LIST_MARK.sub('', sentence)).strip()
        if ': ' not in sentence or sentence.endswith(':'):
            continue
        after = sentence.rsplit(': ', 1)[1].rstrip('.!? ')
        if not re.sub(r'``|[\s().,]', '', TAG.sub('', after)):
            continue           # the colon introduces code
        if (after and len(after.split()) <= PAYOFF_WORDS and ',' not in after
                and not re.search(r'\b(?:and|or)\b', after)):
            found.append(sentence)
    return found


def check_voice(rel, text):
    """The voice rules a checker can see: bold mid-sentence, and a colon used for a payoff."""
    found = []
    for n, line in prose_lines(text):
        if not line.startswith('#') and bold_mid_sentence(line):
            found.append((rel, n, 'voice: bold in the middle of a sentence'))
    for start, lines in blocks(text):
        if lines[0].startswith(('#', '|')):
            continue
        for n, item in bullet_items(enumerate(lines, start)) or [(start, ' '.join(lines))]:
            for sentence in colon_payoffs([item]):
                found.append((rel, n, 'voice: a colon leading to a payoff, not a list: %r' % sentence[:60]))
    return found


def check_links(root, rel, text):
    found = []
    base = (root / rel).parent
    for n, line in enumerate(text.splitlines(), 1):
        for target in LINK.findall(line):
            if re.match(r'^(?:[a-z]+:|#)', target):
                continue
            if not (base / target.split('#')[0]).exists():
                found.append((rel, n, 'link to a missing file: %s' % target))
    return found


def bullet_items(numbered_lines):
    """[(line number, text)] of each top-level bullet with its continuation lines.

    A continuation is indented, or follows the item with no blank line between.
    """
    items, open_item, blank = [], None, False
    for n, line in numbered_lines:
        if line.startswith('- '):
            open_item = [n, line]
            items.append(open_item)
        elif not line.strip():
            blank = True
            continue
        elif open_item and (line.startswith(' ') or not blank) and not line.startswith(('#', '|')):
            open_item[1] += ' ' + line.strip()
        else:
            open_item = None
        blank = False
    return [tuple(i) for i in items]


def check_tags(rel, text):
    """Every top-level bullet and paragraph after the scope carries a source tag."""
    found, seen_section = [], False
    for start, lines in blocks(text):
        if lines[0].startswith('#'):
            seen_section = seen_section or lines[0].startswith('## ')
            continue
        if not seen_section or lines[0].startswith('|'):
            continue
        if lines[0].startswith('- '):
            for n, item in bullet_items(enumerate(lines, start)):
                if not TAG.search(item):
                    found.append((rel, n, 'a fact without a source tag ([board date], [sim AMY commit], [source repo commit])'))
        elif not TAG.search(' '.join(lines)):
            found.append((rel, start, 'a paragraph without a source tag'))
    return found


def sections(text):
    """{H2 heading: [(line number, line)]}."""
    result, current = {}, None
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith('## '):
            current = line[3:].strip()
            result[current] = []
        elif current is not None:
            result[current].append((n, line))
    return result


def table_rows(lines):
    return [(n, [c.strip() for c in line.strip().strip('|').split('|')])
            for n, line in lines if line.startswith('|') and not re.match(r'^\|[\s\-|:]+\|$', line)]


def check_changelog(rel, text):
    found, last = [], None
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith('## '):
            m = CHANGELOG_HEADING.match(line)
            if not m:
                found.append((rel, n, 'a changelog heading must read "## v0.N (YYYY-MM-DD)"'))
                continue
            version = (int(m.group(1)), int(m.group(2)))
            if last and version >= last:
                found.append((rel, n, 'versions must run newest first'))
            last = version
    return found


def check_decisions(rel, text):
    found = []
    for name, lines in sections(text).items():
        rows = table_rows(lines)
        if not rows:
            found.append((rel, lines[0][0] if lines else 1, 'section %r has no decisions table' % name))
            continue
        if rows[0][1][:2] != ['Since', 'Decision']:
            found.append((rel, rows[0][0], 'a decisions table must read | Since | Decision |'))
        for n, cells in rows[1:]:
            if not ISO_DATE.match(cells[0]):
                found.append((rel, n, 'a decision must start with its YYYY-MM-DD date'))
    return found


def check_tables(rel, text, shapes):
    found, secs = [], sections(text)
    for name, header in shapes.items():
        if name not in secs:
            found.append((rel, 1, 'missing the %r section (the patch book reads it)' % name))
            continue
        first = next((line for n, line in secs[name] if line.startswith('|')), None)
        if first != header:
            found.append((rel, 1, 'the %r table must start %s' % (name, header)))
    return found


def check(root):
    root = Path(root)
    found = []
    present = {str(p.relative_to(root)) for p in (root / 'docs').glob('*.md')}
    for rel in sorted(present - set(DOCS)):
        found.append((rel, 1, 'not in the doc set: add it to the skill and DOCS, or fold it into a listed doc'))
    for rel in DOCS:
        path = root / rel
        if not path.exists():
            found.append((rel, 1, 'missing'))
            continue
        text = path.read_text()
        found += check_scope(rel, text)
        found += check_wording(rel, text)
        found += check_voice(rel, text)
        found += check_links(root, rel, text)
        if rel in FACT_DOCS:
            found += check_tags(rel, text)
        if rel in TABLE_SHAPES:
            found += check_tables(rel, text, TABLE_SHAPES[rel])
        if rel == 'CHANGELOG.md':
            found += check_changelog(rel, text)
        elif rel == 'docs/decisions.md':
            found += check_decisions(rel, text)
    return found


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    found = check(root)
    for rel, n, message in found:
        print('%s:%d: %s' % (rel, n, message))
    print('%d finding%s' % (len(found), '' if len(found) == 1 else 's'))
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

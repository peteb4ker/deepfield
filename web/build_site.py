"""Build the deepfield project page from the code and docs.

    uv run python web/build_site.py [--out _site]

Everything on the page is generated: each patch's audio is rendered by the
desktop simulator from the current sketch, the panel screens and the hero's
animated panel (bench/panel_movie.py) are drawn by ui.py, and the bank, controls and docs index are read from the docs. Needs
ffmpeg for the MP3s. GitHub Actions runs it on every push to main
(.github/workflows/pages.yml).
"""
import argparse
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = 'https://github.com/peteb4ker/deepfield'
sys.path[:0] = [str(ROOT), str(ROOT / '.claude' / 'skills' / 'patch-book' / 'scripts'),
                str(ROOT / '.claude' / 'skills' / 'project-docs' / 'scripts')]

import numpy as np                      # noqa: E402

import check_docs                       # noqa: E402
import ui                               # noqa: E402
from bench import scores                # noqa: E402
from bench.audition import write_wav    # noqa: E402
from bench.loader import load           # noqa: E402
from bench.oled import FakeFrameBuffer  # noqa: E402
from bench.panel_movie import save_webp  # noqa: E402
from bench.sim import Sim               # noqa: E402
from patchbook import sources           # noqa: E402

HERE = Path(__file__).resolve().parent
WAVE_POINTS = 96          # columns in each patch's waveform drawing
SCREEN_SCALE = 3          # OLED pixels to PNG pixels
SCREEN_MS = 5000          # the panel clock for the screens: awake, mid-animation
KIND_TITLE = {'pad': 'Pads', 'stab': 'Chord stabs', 'lead': 'Leads'}
KIND_NOTE = {
    'pad': 'MIDI channel 1. A held Am7 chord with its slow attack and drift, then the tail.',
    'stab': 'MIDI channel 1. Each note plays a whole chord, here in off-beat sixteenths, then the echo.',
    'lead': 'MIDI channel 2. An eighth-note phrase that glides, a held note, then the echo.',
}


# ---- Markdown, just enough for table cells and scope lines ----

def md_inline(text, base='docs/'):
    """Escape, then render `code`, **bold** and [links]; relative links point at GitHub."""
    out, pos = [], 0
    for m in re.finditer(r'`([^`]+)`', text):
        out.append(_md_text(text[pos:m.start()], base))
        out.append('<code>%s</code>' % html.escape(m.group(1)))
        pos = m.end()
    out.append(_md_text(text[pos:], base))
    return ''.join(out)


def _md_text(text, base):
    text = html.escape(text, quote=False)
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)

    def link(m):
        label, target = m.group(1), m.group(2)
        if not re.match(r'^[a-z]+:', target):
            target = '%s/blob/main/%s' % (REPO, _resolve(base, target))
        return '<a href="%s">%s</a>' % (html.escape(target), label)
    return re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', link, text)


def _resolve(base, target):
    parts = [p for p in (base + target).split('/') if p not in ('', '.')]
    stack = []
    for p in parts:
        if p == '..':
            stack.pop()
        else:
            stack.append(p)
    return '/'.join(stack)


def strip_md(text):
    return re.sub(r'<[^>]+>', '', md_inline(text))


# ---- What the docs say ----

def bank(root=ROOT):
    """The "In the bank" rows of docs/patches.md, in order: {name, kind, pc, recipe}."""
    plan = sources.patch_plan(sources.read_doc(root, 'patches.md'))
    return [e for e in plan.values() if e['pc'] != '-']


def playing(root=ROOT):
    """docs/control-map.md "Playing it": (opening paragraph, [(part, its paragraph, [(control, MIDI)])],
    closing paragraph)."""
    text = sources.read_doc(root, 'control-map.md')
    section = text.split('\n## Playing it\n', 1)[1].split('\n## ', 1)[0]
    head, *parts = section.split('\n### ')
    groups, closing = [], ''
    for part in parts:
        title, body = part.split('\n', 1)
        paras = [' '.join(p.split()) for p in body.strip().split('\n\n')]
        rows = [[c.strip() for c in line.strip().strip('|').split('|')]
                for line in body.splitlines() if line.startswith('|')]
        rows = [r for r in rows[2:] if len(r) == 2]       # past the header and its rule
        groups.append((title.strip(), paras[0], rows))
        if not paras[-1].startswith('|'):
            closing = paras[-1]
    return ' '.join(head.split()), groups, closing


def scope_line(text):
    """A doc's first scope sentence: the first paragraph after its H1, up to the first full stop."""
    para = []
    for line in text.splitlines()[1:]:
        if line.startswith('#'):
            break
        if line.strip():
            para.append(line.strip())
        elif para:
            break
    joined = ' '.join(para)
    m = re.match(r'(.+?\.)(\s|$)', joined)
    return m.group(1) if m else joined


def docs_index(root=ROOT):
    """[(title, path, first scope sentence)] for every doc in the doc set."""
    entries = []
    for rel in check_docs.DOCS:
        if rel in ('README.md', 'CLAUDE.md'):     # the page itself, and the agent brief
            continue
        text = (Path(root) / rel).read_text()
        title = text.splitlines()[0].lstrip('# ').strip()
        entries.append((title, rel, scope_line(text)))
    return entries


def readme_intro(root=ROOT):
    """The README's first paragraph."""
    return scope_line_paragraph((Path(root) / 'README.md').read_text())


def readme_section(title, root=ROOT):
    """The paragraphs of a README section, each joined onto one line."""
    text = (Path(root) / 'README.md').read_text()
    section = text.split('\n## %s\n' % title, 1)[1].split('\n## ', 1)[0]
    return [' '.join(p.split()) for p in section.strip().split('\n\n')]


def readme_contributing(root=ROOT):
    """The first paragraph of the README's "Contributing" section."""
    return readme_section('Contributing', root)[0]


def scope_line_paragraph(text):
    para = []
    for line in text.splitlines()[1:]:
        if line.strip():
            para.append(line.strip())
        elif para:
            break
    return ' '.join(para)


def getting_started(root=ROOT):
    """The bash commands in the README's "Getting started" section, in order."""
    text = (Path(root) / 'README.md').read_text()
    section = text.split('## Getting started', 1)[1].split('\n## ', 1)[0]
    return re.findall(r'```bash\n(.+?)\n```', section, flags=re.S)


# ---- Generated media ----

def waveform_path(x, points=WAVE_POINTS, height=40):
    """An SVG path of the signal's peak envelope, mirrored about the middle."""
    mono = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    buckets = np.array_split(mono, points)
    peaks = np.array([b.max() if len(b) else 0.0 for b in buckets])
    peaks = peaks / (peaks.max() or 1.0)
    mid = height / 2
    top = ['%s%d,%.1f' % ('M' if i == 0 else 'L', i, mid - p * (mid - 1)) for i, p in enumerate(peaks)]
    bottom = ['L%d,%.1f' % (i, mid + p * (mid - 1)) for i, p in reversed(list(enumerate(peaks)))]
    return ' '.join(top + bottom) + ' Z'


def render_audio(out, sketch_path=ROOT / 'sketch.py'):
    """Render each bank patch's first audition score to MP3; return one dict per patch."""
    sk = load(sketch_path)
    tracks = []
    with tempfile.TemporaryDirectory() as tmp:
        for kind, keys, sounds in (('pad', sk.PAD_BANK, sk.PADS), ('lead', sk.LEAD_BANK, sk.LEADS)):
            for key in keys:
                voice = sounds[key]['voice']
                score = scores.scores_for(kind, sk.TEMPO_BPM, voice)[0]
                sim = Sim(sketch_path, **{kind: key})
                x = sim.play(score)
                wav = Path(tmp) / ('%s.wav' % key)
                write_wav(wav, x, sim.sample_rate)
                mp3 = out / 'audio' / ('%s.mp3' % key)
                mp3.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(wav),
                                '-codec:a', 'libmp3lame', '-q:a', '4', str(mp3)], check=True)
                tracks.append(dict(key=key, kind='stab' if voice == 'chord' else kind,
                                   seconds=len(x) / sim.sample_rate, wave=waveform_path(x),
                                   src='audio/%s.mp3' % key))
    return tracks


# The CV routing the screenshots show (the board starts with none): CV1 sweeps the pad cutoff
# around the patch's own, and CV2 adds echo.
SCREEN_ROUTING = {'cutoff': [100, -50, 0, 0], 'echo': [0, 0, 60, 0]}


def render_screens(out, sketch_path=ROOT / 'sketch.py', scale=SCREEN_SCALE):
    """Draw the panel's screens with the sketch's own state into out/screens/, `scale` PNG
    pixels per OLED pixel; return [(file, caption)]. The docs' screens (docs/screens/) are these."""
    sk = load(sketch_path)
    sk.ccs.update({sk.CC_BRIGHTNESS: 88, sk.CC_ECHO_THROW: 40, sk.CC_MOVEMENT: 64})
    sk.routing.update(SCREEN_ROUTING)
    sk.cv_now[0], sk.cv_now[1] = 2.5, 1.41
    sk.cv_inputs[:] = [True, False]       # CV1 patched in, CV2 off
    sk.panel_read(SCREEN_MS)
    sk.panel_read_screen(SCREEN_MS)
    state = dict(sk.panel_values, pad_notes=3, lead_notes=1, cpu=0.42, cv=(2.5, 1.41))
    (out / 'screens').mkdir(parents=True, exist_ok=True)
    shots = []

    def shot(name, caption, panel, now=SCREEN_MS):
        fb = FakeFrameBuffer()
        panel.draw(fb, state, now)
        fb.save_png(out / 'screens' / ('%s.png' % name), scale=scale)
        shots.append(('screens/%s.png' % name, caption))

    p = ui.Panel(sk.PAD_BANK, sk.LEAD_BANK, now=0)
    p.tick(SCREEN_MS)
    shot('home', 'The home screen, with the scene of dunes, moons, the creature and its echo ghosts above the pad, lead and space controls', p)
    p.press(state, SCREEN_MS)
    p.turn(1, state, SCREEN_MS)
    shot('browse', 'Browsing the pad bank, with the channel and program change in the title strip', p)
    p.hold(state, SCREEN_MS)
    p.turn(3, state, SCREEN_MS)
    p.press(state, SCREEN_MS)
    shot('macro', 'Setting a macro, with its value and a meter that marks 0', p)
    p.hold(state, SCREEN_MS)
    p.hold(state, SCREEN_MS)
    shot('system', 'The System tab, showing CPU, both CV inputs, held notes and the tempo', p)
    p.turn(1, state, SCREEN_MS)
    shot('cv-tab', 'The CV tab, showing every route before you go in', p)
    p.press(state, SCREEN_MS)
    shot('cv', 'Inside the CV page, each part\'s targets against CV1 and CV2, each cell drawn where its route puts the target, with CV1\'s voltage and what the route adds at it', p)
    p.turn(-1, state, SCREEN_MS)
    shot('cv-jack', 'The CV2 jack under the cursor. CV2 is off, so its column is dimmed and a press turns it on', p)
    p.turn(8, state, SCREEN_MS)
    p.press(state, SCREEN_MS)
    shot('cv-cell', 'Setting a CV route\'s amount and offset, and the sweep they make', p)
    shot('saver', 'The screensaver after a minute untouched, with two bands of drifting stars',
         ui.Panel(sk.PAD_BANK, sk.LEAD_BANK, now=0), ui.SAVER_MS * 3)
    return shots


def render_patch_book(out):
    path = out / 'deepfield-patch-book.pdf'
    subprocess.run([sys.executable, str(ROOT / '.claude/skills/patch-book/scripts/patch_book.py'),
                    '--out', str(path)], check=True, cwd=ROOT)
    return path.name


# ---- The page ----

def _tracks_html(tracks, entries):
    by_name = {e['name'].lower(): e for e in entries}
    groups = []
    for kind in ('pad', 'stab', 'lead'):
        cards = []
        for t in (t for t in tracks if t['kind'] == kind):
            e = by_name.get(t['key'], {})
            name = e.get('name', t['key'].title())
            cards.append('''
      <article class="patch {kind}">
        <header>
          <span class="tag">{part} · PC {pc}</span>
          <h3>{name}</h3>
        </header>
        <button class="play" type="button" aria-label="Play {name}" data-src="{src}">
          <svg viewBox="0 0 {w} 40" preserveAspectRatio="none" aria-hidden="true"><path d="{wave}"/></svg>
          <span class="time">{secs:.0f} s</span>
        </button>
        <p class="character">{character}</p>
      </article>'''.format(kind=kind, part='Pad' if kind != 'lead' else 'Lead', pc=e.get('pc', '?'),
                           name=html.escape(name),
                           src=t['src'], w=WAVE_POINTS - 1, wave=t['wave'], secs=t['seconds'],
                           character=md_inline(e.get('recipe', ''))))
        groups.append('''
    <section class="group">
      <h2 class="group-title {kind}">{title}</h2>
      <p class="group-note">{note}</p>
      <div class="patches">{cards}
      </div>
    </section>'''.format(kind=kind, title=KIND_TITLE[kind], note=KIND_NOTE[kind], cards=''.join(cards)))
    return ''.join(groups)


def render_movie(out):
    """The hero: the panel played and turned, as an animated WebP. Returns its file."""
    (out / 'screens').mkdir(parents=True, exist_ok=True)
    save_webp(out / 'screens' / 'panel.webp', scale=SCREEN_SCALE)
    return 'screens/panel.webp'


def png_size(path):
    """(width, height) from a PNG's IHDR chunk."""
    data = Path(path).read_bytes()[16:24]
    return int.from_bytes(data[:4], 'big'), int.from_bytes(data[4:], 'big')


def page(info, tracks, entries, shots, rows, docs, commands, book, out, movie=None):
    screens = ''.join('''
        <figure><img src="{src}" width="{w}" height="{h}" alt="{alt}" loading="lazy"><figcaption>{cap}</figcaption></figure>'''
                      .format(src=src, w=png_size(out / src)[0], h=png_size(out / src)[1],
                              alt=html.escape(cap), cap=html.escape(cap))
                      for src, cap in shots)
    hero_w, hero_h = png_size(out / shots[0][0])
    play_note, play_groups, play_after = rows
    table = ''.join(
        '<div class="part"><h3>{}</h3><p>{}</p><div class="table-wrap"><table class="controls"><thead><tr>'
        '<th scope="col">Control</th><th scope="col">MIDI</th></tr></thead><tbody>{}</tbody></table></div></div>'.format(
            html.escape(title), md_inline(note),
            ''.join('<tr><th scope="row">{}</th><td>{}</td></tr>'.format(md_inline(c), md_inline(m)) for c, m in rws))
        for title, note, rws in play_groups)
    doc_list = ''.join('<li><a href="{repo}/blob/main/{path}">{title}</a><span>{scope}</span></li>'.format(
        repo=REPO, path=path, title=html.escape(title), scope=html.escape(strip_md(scope)))
        for title, path, scope in docs)
    steps = ''.join('<pre><code>%s</code></pre>' % html.escape(c) for c in commands)
    hero_shot = shots[0][0]
    hero_img = '<img src="{src}" width="%d" height="%d" alt="{alt}">' % (hero_w, hero_h)
    if movie:
        # The loop, or the still home screen for anyone who asks for less motion.
        hero = ('<picture><source media="(prefers-reduced-motion: reduce)" srcset="%s">' % hero_shot
                + hero_img.format(src=movie, alt="The deepfield front panel playing: the sketch's own panel code, "
                                  "turned through a macro, the pad bank and the System page") + '</picture>')
    else:
        hero = hero_img.format(src=hero_shot, alt="The deepfield front panel's home screen, drawn by ui.py")
    return '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>deepfield: a stereo poly voice for the AMYboard</title>
<meta name="description" content="{desc}">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="hero">
  <div class="wrap hero-grid">
    <div class="hero-text">
      <p class="eyebrow">Eurorack · 10HP · AMYboard · {version}</p>
      <h1>deepfield</h1>
      <p class="lede">{intro}</p>
      <nav class="actions" aria-label="Sections">
        <a class="button primary" href="#listen">Listen</a>
        <a class="button" href="{book}">Patch book (PDF)</a>
        <a class="button" href="{repo}">Source on GitHub</a>
        <a class="button" href="{repo}/issues">Ideas and issues</a>
      </nav>
      <p class="contribute">{contributing}</p>
    </div>
    <div class="bezel">{hero}</div>
  </div>
</header>

<main>
  <section id="why" class="wrap">
    <h2 class="section-title">Why it exists</h2>
    {why}
  </section>

  <section id="listen" class="wrap">
    <h2 class="section-title">Listen</h2>
    <p class="section-note">Every patch in the bank, rendered from the current <code>sketch.py</code> by the desktop AMY engine at the same commit the board runs. Nothing is mixed or mastered. Tap a waveform to play it.</p>
    {groups}
  </section>

  <section id="panel" class="band">
    <div class="wrap">
      <h2 class="section-title">The panel</h2>
      <p class="section-note">A 128×128 OLED and a rotary knob. Turn the knob to move the focus, press to edit, and hold to go back. The panel's own code drew these screens.</p>
      <div class="screens">{screens}
      </div>
    </div>
  </section>

  <section id="play" class="wrap">
    <h2 class="section-title">Playing it</h2>
    <p class="section-note">{play_note}</p>
    <div class="parts">{table}</div>
    <p class="section-note after">{play_after}</p>
  </section>

  <section id="build" class="band">
    <div class="wrap two-col">
      <div>
        <h2 class="section-title">Getting started</h2>
        <p class="section-note">The tooling runs in a <a href="https://docs.astral.sh/uv/">uv</a> environment. These commands install it, run the tests, render the patches, and deploy to a board over USB.</p>
        {steps}
      </div>
      <div>
        <h2 class="section-title">Documentation</h2>
        <ul class="docs">{docs}</ul>
      </div>
    </div>
  </section>
</main>

<footer class="wrap footer">
  <p>deepfield {version} · built from <a href="{repo}/commit/{sha}">{short}</a> · <a href="{repo}/blob/main/LICENSE">MIT</a> · <a href="{repo}/issues">Issues</a></p>
  <p>Built on <a href="https://github.com/shorepine/amy">AMY</a> and the <a href="https://github.com/shorepine/tulipcc">Tulip / AMYboard</a> firmware.</p>
</footer>
<script>
(() => {{
  let current = null, audio = new Audio();
  audio.preload = 'none';
  audio.addEventListener('ended', () => current && current.classList.remove('playing'));
  document.querySelectorAll('button.play').forEach(btn => btn.addEventListener('click', () => {{
    if (current === btn && !audio.paused) {{ audio.pause(); btn.classList.remove('playing'); return; }}
    if (current) current.classList.remove('playing');
    current = btn;
    audio.src = btn.dataset.src;
    audio.play();
    btn.classList.add('playing');
  }}));
}})();
</script>
</body>
</html>
'''.format(desc=html.escape(info['description']), version=html.escape(info['version']),
           intro=md_inline(info['intro'], base=''),
           contributing=md_inline(info['contributing'], base=''),
           why=''.join('<p class="section-note">%s</p>' % md_inline(p, base='') for p in info['why']), book=book, repo=REPO, hero=hero,
           groups=_tracks_html(tracks, entries), screens=screens, table=table, play_note=md_inline(play_note),
           play_after=md_inline(play_after), steps=steps,
           docs=doc_list, sha=info['sha'], short=info['sha'][:7])


def project_info(root=ROOT):
    pyproject = (Path(root) / 'pyproject.toml').read_text()
    sketch = (Path(root) / 'sketch.py').read_text()
    sha = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], capture_output=True,
                         text=True).stdout.strip() or 'main'
    return dict(description=re.search(r'^description = "(.+)"$', pyproject, re.M).group(1),
                version=sources.sketch_version(sketch), intro=readme_intro(root),
                contributing=readme_contributing(root),
                why=readme_section('Why it exists', root), sha=sha)


def build(out):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copy(HERE / 'style.css', out / 'style.css')
    (out / '.nojekyll').write_text('')
    tracks = render_audio(out)
    shots = render_screens(out)
    movie = render_movie(out)
    book = render_patch_book(out)
    (out / 'index.html').write_text(page(project_info(), tracks, bank(), shots, playing(),
                                         docs_index(), getting_started(), book, out, movie))
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('--out', default=str(ROOT / '_site'))
    out = build(a.parse_args(argv).out)
    print('%s  (%d files)' % (out / 'index.html', sum(1 for p in out.rglob('*') if p.is_file())))


if __name__ == '__main__':
    main()

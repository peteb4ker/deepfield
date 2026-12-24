"""The listening page: every patch in one looping groove, for comparing by ear.

    uv run --no-sync python -m bench listen

Renders each patch in an 8-bar loop on the simulator, makes a kick, hats and a bass in
numpy to play it against, matches the loudness, and writes a folder with one page
(bench/listen.html) and an MP3 per stem. The drums and bass are only for listening: they
aren't part of deepfield.
"""
import json
import math
import re
import shutil
from pathlib import Path

import numpy as np

from . import analysis
from .loader import load
from .scores import LEAD_SYNTH, PAD_SYNTH, Score
from .sim import Sim

SR = 44100
BEATS = 32                 # 8 bars of 4/4: Am, Am, Dm, Em, two bars each
EDGE_S = 0.15              # each file runs this far past both loop points, so an MP3 decoder's delay can't open a gap
SEAM_S = 0.03              # the crossfade that closes the loop: a detuned stack doesn't repeat exactly
TARGET_LUFS = {'drums': -19.0, 'bass': -22.0, 'pad': -21.0, 'lead': -20.0}   # each stem's loudness in the mix
MP3_QUALITY = 0.2          # libsndfile's compression level, 0 (best) to 1

# Notes are (beat, length in beats, note, velocity). Soft and hard hits show what velocity does.
CHORDS = ((0, (57, 60, 64, 67), 0.9), (8, (57, 60, 64, 67), 0.4), (16, (57, 60, 62, 65), 0.7), (24, (55, 59, 62, 64), 1.0))
CHORD_BEATS = 7.5
STAB_ROOTS = (57, 57, 62, 64)                                          # a stab plays its chord from one note
STAB_BAR = ((0.75, 0.25, 0.9), (1.5, 0.25, 0.4), (2.75, 0.25, 1.0), (3.5, 0.5, 0.55))
LEAD_LINE = (
    (0, 1.4, 69, 0.9), (1.5, 0.4, 72, 0.4), (2, 1.4, 76, 1.0), (3.5, 0.4, 74, 0.45), (4, 2.5, 72, 0.8), (7, 0.8, 71, 0.35),
    (8, 0.25, 69, 0.35), (8.5, 0.25, 69, 0.6), (9, 0.25, 69, 1.0), (9.5, 0.25, 72, 0.35), (10, 0.5, 76, 1.0),
    (10.75, 0.25, 74, 0.4), (11.25, 0.6, 72, 0.7), (12, 3, 69, 0.5),
    (16, 1.5, 74, 0.9), (17, 1.5, 77, 0.9), (18, 1.75, 81, 1.0), (19.5, 2, 77, 0.7), (21, 2.5, 74, 0.8),   # each overlaps the next
    (24, 2.8, 71, 0.4), (27, 0.5, 74, 0.6), (28, 3.5, 76, 1.0),
)
BASS_ROOTS = (33, 33, 38, 40)


def pad_notes(voice):
    """The pad's part: held chords for a drifting pad, off-beat stabs for a chord stab."""
    if voice != 'chord':
        return [(b, CHORD_BEATS, n, v) for b, notes, v in CHORDS for n in notes]
    return [(bar * 4 + b, length, STAB_ROOTS[bar // 2], v) for bar in range(BEATS // 4) for b, length, v in STAB_BAR]


def loop_score(notes, synth, tempo_bpm):
    """`notes` played round twice and into a third time: the second round is the loop, with the
    first round's tails in it, and the start of the third closes the seam."""
    beat, events = 60.0 / tempo_bpm, []
    end = (2 * BEATS + 1) * beat
    for rep in range(3):
        for b, length, note, vel in notes:
            t = (rep * BEATS + b) * beat
            if t < end:
                events.append((t, 'on', (synth, note, vel)))
                events.append((min(t + length * beat, end), 'off', (synth, note)))
    return Score('groove', end, events)


def loop_samples(tempo_bpm):
    return int(round(BEATS * 60.0 / tempo_bpm * SR))


def cut_loop(x, n):
    """The second `n` samples of `x`, its start crossfaded from what follows its end."""
    seam = int(SEAM_S * SR)
    out = x[n:2 * n].copy()
    fade = np.linspace(0, 1, seam)[:, None]
    out[:seam] = out[:seam] * fade + x[2 * n:2 * n + seam] * (1 - fade)
    return out


def with_edges(x):
    """The loop with EDGE_S of itself wrapped on at both ends."""
    e = int(EDGE_S * SR)
    return np.concatenate([x[-e:], x, x[:e]])


def loop_lufs(x):
    """K-weighted loudness of a loop (BS.1770, ungated), filtered in the frequency domain, where
    the loop wraps round as it does when it plays."""
    z = np.exp(-2j * math.pi * np.fft.rfftfreq(len(x)))
    h = np.ones(len(z), complex)
    for b, a in analysis.k_weighting(SR):
        h *= (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    power = sum(float(np.mean(np.fft.irfft(np.fft.rfft(x[:, c]) * h, len(x)) ** 2)) for c in range(x.shape[1]))
    return -0.691 + 10 * math.log10(power) if power > 0 else -math.inf


def place(out, start, sound):
    """Add `sound` into the loop `out` at sample `start`, wrapping past its end."""
    np.add.at(out, (start + np.arange(len(sound))) % len(out), sound)


def drum_loop(tempo_bpm):
    """A kick on every beat and an off-beat hat, made from a swept sine and noise."""
    n, beat = loop_samples(tempo_bpm), 60.0 / tempo_bpm
    t = np.arange(int(0.32 * SR)) / SR
    kick = np.sin(2 * math.pi * (48 * t + 6.0 * (1 - np.exp(-t * 32)))) * np.exp(-t * 11) * np.minimum(1, (0.32 - t) * 50)
    t = np.arange(int(0.09 * SR)) / SR
    noise = np.random.default_rng(1).standard_normal(len(t) + 1)
    hat = np.diff(noise) * np.exp(-t * 60) * 0.1
    out = np.zeros(n)
    for b in range(BEATS):
        place(out, int(b * beat * SR), kick)
        place(out, int((b + 0.5) * beat * SR), hat)
    return np.stack([out, out], axis=1)


def bass_loop(tempo_bpm):
    """A plain off-beat bass on the chord roots: a few harmonics with a short decay."""
    n, beat = loop_samples(tempo_bpm), 60.0 / tempo_bpm
    out = np.zeros(n)
    t = np.arange(int(0.42 * beat * SR)) / SR
    shape = np.minimum(1, t * 250) * np.exp(-t * 5) * np.minimum(1, (t[-1] - t) * 100)
    for b in range(BEATS):
        hz = 440 * 2 ** ((BASS_ROOTS[b // 8] - 69) / 12)
        note = sum(np.sin(2 * math.pi * hz * k * t) * 0.8 ** k / k for k in range(1, 7)) * shape
        place(out, int((b + 0.5) * beat * SR), note)
    return np.stack([out, out], axis=1)


def patch_loop(sketch_path, kind, key):
    """(the patch's loop, its notes)"""
    sim = Sim(sketch_path, **{kind: key})
    sk = sim.sketch
    notes = pad_notes(sk.PADS[key]['voice']) if kind == 'pad' else LEAD_LINE
    x = sim.play(loop_score(notes, PAD_SYNTH if kind == 'pad' else LEAD_SYNTH, sk.TEMPO_BPM))
    return cut_loop(x, loop_samples(sk.TEMPO_BPM)), notes


def characters(patches_md):
    """{patch key: its Character text} from docs/patches.md's bank table."""
    rows = re.findall(r'^\| (?:Pad|Lead) \| \d+ \| \*\*(.+?)\*\* \| \w+ \| (.+?) \|$', Path(patches_md).read_text(), re.M)
    return {name.lower(): text for name, text in rows}


def build(sketch_path, out_dir, before=None, patches_md=Path(__file__).resolve().parents[1] / 'docs' / 'patches.md'):
    """Render every stem and write the page. `before` is another version's sketch, for hearing the
    same patches in both. Returns the manifest the page reads."""
    import soundfile
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sk = load(sketch_path)
    tempo, text = sk.TEMPO_BPM, characters(patches_md)
    stems = [('drums', 'drums', '', drum_loop(tempo), []), ('bass', 'bass', '', bass_loop(tempo), [])]
    versions = {}
    for path in (sketch_path, before) if before else (sketch_path,):
        other = load(path)
        version = other.VERSION.lower()
        if version in versions:
            raise ValueError('both sketches are %s' % version)
        versions[version] = other
        for kind, bank, theirs in (('pad', sk.PAD_BANK, other.PAD_BANK), ('lead', sk.LEAD_BANK, other.LEAD_BANK)):
            stems += [(kind, key, version) + patch_loop(path, kind, key) for key in bank if key in theirs]
    loud = {(kind, key, version): loop_lufs(x) for kind, key, version, x, _ in stems}
    manifest = dict(version=sk.VERSION.lower(), versions=sorted(versions, key=lambda v: v == sk.VERSION.lower()), tempo=tempo, beats=BEATS, loop=loop_samples(tempo) / SR, edge=EDGE_S, stems=[])
    peaks = {}
    for kind, key, version, x, notes in stems:
        middle = float(np.median([v for (k, _, of), v in loud.items() if (k, of) == (kind, version)]))
        x = x * 10 ** ((TARGET_LUFS[kind] - loud[kind, key, version]) / 20)     # files are loudness-matched
        peaks[kind] = max(peaks.get(kind, 0), float(np.abs(x).max()))
        name = '-'.join([kind, key] + ([version] if version not in ('', manifest['version']) else [])) + '.mp3'
        soundfile.write(str(out / name), with_edges(x), SR, format='MP3', compression_level=MP3_QUALITY)
        bank = {'pad': sk.PAD_BANK, 'lead': sk.LEAD_BANK}.get(kind, ())
        manifest['stems'].append(dict(
            kind=kind, key=key, version=version, file=name, pc=bank.index(key) + 1 if key in bank else 0,
            board_db=round(loud[kind, key, version] - middle, 1),               # added back for "as on the board"
            stab=kind == 'pad' and sk.PADS[key]['voice'] == 'chord',
            text=text.get(key, ''), notes=[list(n) for n in notes]))
    manifest['headroom'] = round(min(1.0, 0.9 / sum(peaks.values())), 3)   # a gain that can't clip, whatever is playing
    (out / 'stems.json').write_text(json.dumps(manifest))
    shutil.copy(Path(__file__).with_name('listen.html'), out / 'index.html')
    return manifest

"""Compute the wavetables in wavetables/ that the 'wavetable' voices play.

    uv run --no-sync python -m bench.wavetables

Each table is FRAMES single cycles of POINTS samples, worked out from formulas, in a mono
16-bit WAV. AMY blends between neighboring frames, so a patch sweeps the sound by moving
its position through the table. AMY plays the same cycles at every pitch, so each table keeps
only the harmonics that stay under TOP_HZ at its highest intended note.
"""
import wave
from pathlib import Path

import numpy as np

FRAMES, POINTS = 64, 256     # AMY's wavetable layout
FINE = 4096                  # points a cycle is computed at before its harmonics are cut
TOP_HZ = 20000               # the highest harmonic allowed at a table's top note
PEAK = 32000                 # 16-bit peak
OUT = Path(__file__).resolve().parents[1] / 'wavetables'


def bend(t, p):
    """A saw at 0, turning into a pulse whose edges bend toward the middle of the cycle at 1."""
    e = 1 + 5 * p
    b = np.where(t < 0.5, 0.5 * (2 * t) ** e, 1 - 0.5 * (2 - 2 * t) ** e)
    return (1 - p) * (1 - 2 * t) + p * np.sign(np.sin(2 * np.pi * b)) + p * 0.5 * np.sin(6 * np.pi * b)


VOWELS = ((4, 9, 20), (3, 14, 22), (2, 17, 24), (3, 6, 19), (2, 5, 18))   # each vowel's three formants, as harmonic numbers
FORMANTS = ((1.3, 1.0), (1.8, 0.6), (2.5, 0.35))                          # each formant's width in harmonics, and level


def vowel(t, p):
    """Three formants gliding through VOWELS over a soft harmonic series."""
    x = p * (len(VOWELS) - 1)
    i = min(int(x), len(VOWELS) - 2)
    centers = [a + (b - a) * (x - i) for a, b in zip(VOWELS[i], VOWELS[i + 1])]
    y = np.zeros_like(t)
    for h in range(1, 41):
        gain = 0.25 / h + sum(a * np.exp(-((h - c) / w) ** 2) for c, (w, a) in zip(centers, FORMANTS))
        y += gain * np.sin(2 * np.pi * h * t + h * h * 0.13)
    return y


# name: (formula, the highest note in Hz it plays without folding)
TABLES = {
    'bend': (bend, 523.0),            # pad range: C5
    'vowel': (vowel, 523.0),
    'vowel_high': (vowel, 900.0),     # lead range: A5
}


def table(name):
    """The table's samples: FRAMES rows of POINTS 16-bit values, every frame at the same RMS."""
    formula, top = TABLES[name]
    keep = int(min(POINTS // 2 - 1, TOP_HZ / top))
    t = np.arange(FINE) / FINE
    k = np.arange(FINE // 2 + 1)
    # flat to three quarters of `keep`, then a straight fade to nothing just past it
    fade = np.where(k > keep * 0.75, np.clip((keep + 1 - k) / (keep * 0.25 + 1), 0, 1), 1)
    rows = []
    for i in range(FRAMES):
        y = np.fft.irfft(np.fft.rfft(formula(t, i / (FRAMES - 1))) * fade * (k > 0), FINE)[::FINE // POINTS]
        rows.append(y / np.sqrt(np.mean(y ** 2)))
    rows = np.array(rows)
    return np.round(rows / np.abs(rows).max() * PEAK).astype('<i2')


def write(out=OUT):
    Path(out).mkdir(parents=True, exist_ok=True)
    for name in TABLES:
        with wave.open(str(Path(out) / (name + '.wav')), 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(44100)
            w.writeframes(table(name).tobytes())


if __name__ == '__main__':
    write()
    print('wrote', ', '.join(sorted(TABLES)), 'to', OUT)

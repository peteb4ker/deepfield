"""Measurements on rendered audio. `x` is an (n, 2) float array, full scale = 1.0."""
import math

import numpy as np

FULL_SCALE = 32767 / 32768   # the largest int16 sample, as a float


def _db(v):
    return 20 * math.log10(v) if v > 0 else -math.inf


def mono(x):
    return x.mean(axis=1) if x.ndim == 2 else x


def peak_dbfs(x):
    return _db(float(np.abs(x).max())) if x.size else -math.inf


def rms_dbfs(x):
    return _db(math.sqrt(float((x ** 2).mean()))) if x.size else -math.inf


def clipped_fraction(x):
    """Share of samples sitting at digital full scale (int16 clipping)."""
    return float((np.abs(x) >= FULL_SCALE).mean()) if x.size else 0.0


def lr_correlation(x):
    """Pearson correlation of L and R: 1 = mono, 0 = unrelated, -1 = out of phase. NaN if silent."""
    left, right = x[:, 0], x[:, 1]
    if left.std() == 0 or right.std() == 0:
        return math.nan
    return float(np.corrcoef(left, right)[0, 1])


def spectral_centroid(x, sr):
    """Brightness: the amplitude-weighted mean frequency of the mono mix, in Hz. Hann-windowed:
    unwindowed, a dark sound's leakage spreads over every bin and outweighs its harmonics."""
    m = mono(x) * np.hanning(len(mono(x)))
    spec = np.abs(np.fft.rfft(m))
    if spec.sum() == 0:
        return 0.0
    return float((spec * np.fft.rfftfreq(len(m), 1 / sr)).sum() / spec.sum())


def dominant_hz(x, sr, fmin=20.0, fmax=5000.0):
    """The strongest frequency between fmin and fmax (Hann window, parabolic peak)."""
    m = mono(x) * np.hanning(len(mono(x)))
    spec = np.abs(np.fft.rfft(m))
    freqs = np.fft.rfftfreq(len(m), 1 / sr)
    band = np.where((freqs >= fmin) & (freqs <= fmax))[0]
    i = band[np.argmax(spec[band])]
    if 0 < i < len(spec) - 1:
        a, b, c = np.log(spec[i - 1] + 1e-12), np.log(spec[i] + 1e-12), np.log(spec[i + 1] + 1e-12)
        shift = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0
        return float(freqs[i] + shift * (freqs[1] - freqs[0]))
    return float(freqs[i])


def envelope_db(x, sr, window_s=0.01):
    """RMS level in dBFS for consecutive windows; returns (times in s, levels)."""
    n = max(1, int(window_s * sr))
    m = mono(x)
    count = len(m) // n
    frames = m[:count * n].reshape(count, n)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    with np.errstate(divide='ignore'):
        levels = 20 * np.log10(rms)
    return np.arange(count) * n / sr, levels


def decay_time(x, sr, start_s, floor_db=-60.0):
    """Seconds after `start_s` until the level stays below `floor_db`; inf if it never does."""
    times, levels = envelope_db(x, sr)
    after = times >= start_s
    loud = np.where(after & (levels > floor_db))[0]
    if len(loud) == 0:
        return 0.0
    last = loud[-1]
    if last == len(times) - 1:
        return math.inf
    return float(times[last + 1] - start_s)


def onset_between(x, sr, lo_s, hi_s, within_db=6.0, window_s=0.005):
    """Time (s) where an echo repeat starts between lo_s and hi_s: of the windows within
    `within_db` of the band's loudest, the one with the steepest 10 ms rise into it.

    A detuned unison beats, so one repeat can have two near-equal humps. The loudest window
    can land on either, and which one wins changes with the platform's float math; the
    repeat's sharp leading edge doesn't move. Requiring the window to be loud keeps a rise
    out of a beat's dip, well below the repeat, from counting."""
    times, levels = envelope_db(x, sr, window_s)
    back = max(1, int(round(0.01 / window_s)))
    band = np.where((times >= lo_s) & (times <= hi_s) & (np.arange(len(times)) >= back))[0]
    loud = band[levels[band] >= levels[band].max() - within_db]
    with np.errstate(invalid='ignore'):
        rise = levels[loud] - levels[loud - back]
    return float(times[loud[np.argmax(rise)]])


def _biquad(x, b, a):
    """Direct-form I biquad over a 1-D array (a[0] normalized to 1)."""
    y = [0.0] * len(x)
    x1 = x2 = y1 = y2 = 0.0
    b0, b1, b2 = b
    _, a1, a2 = a
    for i, xi in enumerate(x.tolist()):
        yi = b0 * xi + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, xi, y1, yi
        y[i] = yi
    return np.array(y)


def k_weighting(sr):
    """ITU-R BS.1770 K-weighting at sample rate `sr`: [(b, a) shelf, (b, a) high-pass].

    Brecht De Man's bilinear design, which reproduces the standard's 48 kHz
    coefficients and adapts them to other rates.
    """
    gain_db, q, fc = 3.999843853973347, 0.7071752369554196, 1681.974450955533
    k = math.tan(math.pi * fc / sr)
    vh = 10 ** (gain_db / 20)
    vb = vh ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf = ([(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0],
             [1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0])
    q, fc = 0.5003270373238773, 38.13547087602444
    k = math.tan(math.pi * fc / sr)
    a0 = 1 + k / q + k * k
    hp = ([1.0, -2.0, 1.0], [1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0])
    return [shelf, hp]


def loudness_lufs(x, sr):
    """K-weighted loudness of a steady stretch, in LUFS (BS.1770 without gating).

    Compare patches on the same kind of segment (a held chord, a held note):
    without gating, silence in the stretch pulls the number down.
    """
    x = x if x.ndim == 2 else x[:, None]
    stages = k_weighting(sr)
    power = 0.0
    for c in range(x.shape[1]):
        y = x[:, c]
        for b, a in stages:
            y = _biquad(y, b, a)
        power += float(np.mean(y ** 2))
    return -0.691 + 10 * math.log10(power) if power > 0 else -math.inf

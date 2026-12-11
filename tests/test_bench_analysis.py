"""Measurements on synthetic signals (no AMY needed)."""
import math

import numpy as np
import pytest

from bench import analysis

SR = 44100


def tone(hz, secs=0.5, amp=0.5, right=None):
    t = np.arange(int(secs * SR)) / SR
    left = amp * np.sin(2 * math.pi * hz * t)
    return np.stack([left, left if right is None else right(t)], axis=1)


def test_peak_and_rms():
    x = tone(440, amp=0.5)
    assert analysis.peak_dbfs(x) == pytest.approx(20 * math.log10(0.5), abs=0.01)
    assert analysis.rms_dbfs(x) == pytest.approx(20 * math.log10(0.5 / math.sqrt(2)), abs=0.05)


def test_silence():
    x = np.zeros((1000, 2))
    assert analysis.peak_dbfs(x) == analysis.rms_dbfs(x) == -math.inf
    assert math.isnan(analysis.lr_correlation(x))
    assert analysis.spectral_centroid(x, SR) == 0.0
    assert analysis.peak_dbfs(np.zeros((0, 2))) == -math.inf


def test_clipped_fraction():
    x = np.zeros((100, 2))
    x[:10] = 1.0
    x[10:15] = -analysis.FULL_SCALE
    assert analysis.clipped_fraction(x) == pytest.approx(0.15)
    assert analysis.clipped_fraction(tone(100, amp=0.99)) == 0


def test_lr_correlation():
    assert analysis.lr_correlation(tone(440)) == pytest.approx(1)
    assert analysis.lr_correlation(tone(440, right=lambda t: -0.5 * np.sin(2 * math.pi * 440 * t))) == pytest.approx(-1)
    assert abs(analysis.lr_correlation(tone(440, right=lambda t: 0.5 * np.sin(2 * math.pi * 1000 * t)))) < 0.05


def test_spectral_centroid_tracks_brightness():
    assert analysis.spectral_centroid(tone(1000), SR) == pytest.approx(1000, rel=0.02)
    assert analysis.spectral_centroid(tone(200), SR) < analysis.spectral_centroid(tone(2000), SR)


@pytest.mark.parametrize('hz', [110, 261.6, 440, 987.8])
def test_dominant_hz(hz):
    assert analysis.dominant_hz(tone(hz, secs=0.2), SR) == pytest.approx(hz, rel=0.005)


def test_dominant_hz_respects_the_band():
    x = tone(100) + tone(1000, amp=0.1)
    assert analysis.dominant_hz(x, SR, fmin=500) == pytest.approx(1000, rel=0.01)


def test_envelope_db():
    x = np.concatenate([tone(440, 0.1), np.zeros((4410, 2))])
    times, levels = analysis.envelope_db(x, SR, 0.01)
    assert len(times) == 20 and times[1] == pytest.approx(0.01)
    assert levels[0] == pytest.approx(analysis.rms_dbfs(tone(440, 0.01)), abs=0.5)
    assert levels[-1] == -math.inf


def test_decay_time():
    t = np.arange(SR * 3) / SR
    env = np.where(t < 1, 1.0, np.exp(-(t - 1) * 5))   # -43 dB per second after 1 s
    x = np.stack([env * np.sin(2 * math.pi * 440 * t)] * 2, axis=1)
    assert analysis.decay_time(x, SR, 1.0, -40) == pytest.approx(0.84, abs=0.05)
    assert analysis.decay_time(x, SR, 1.0, -200) == math.inf   # never gets that quiet in 3 s
    assert analysis.decay_time(np.zeros((SR, 2)), SR, 0.0) == 0.0


def test_onset_between():
    x = np.zeros((SR, 2))
    x[int(0.3 * SR):int(0.31 * SR)] = 0.5
    x[int(0.7 * SR):int(0.71 * SR)] = 0.2
    assert analysis.onset_between(x, SR, 0.1, 0.5) == pytest.approx(0.3, abs=0.006)
    assert analysis.onset_between(x, SR, 0.5, 0.9) == pytest.approx(0.7, abs=0.006)


def test_onset_between_takes_a_beating_repeats_leading_edge():
    """Two near-equal humps (a detuned unison's beat): the onset is the first edge, whichever
    hump is louder, and a decaying tail at the band's start doesn't count as a rise."""
    for second_hump in (0.3, 0.32):   # the second hump just quieter, then just louder
        x = np.full((SR, 2), 0.01)   # a low floor, so every rise is finite
        x[:int(0.1 * SR)] = 0.2 * np.linspace(1, 0.5, int(0.1 * SR))[:, None]   # the last repeat's tail
        x[int(0.3 * SR):int(0.35 * SR)] = 0.31
        x[int(0.35 * SR):int(0.37 * SR)] = 0.15
        x[int(0.37 * SR):int(0.42 * SR)] = second_hump
        assert analysis.onset_between(x, SR, 0.05, 0.5) == pytest.approx(0.3, abs=0.006)


# ---- loudness ----

def _sine(freq, sr, seconds=1.0, dbfs=-20.0):
    t = np.arange(int(sr * seconds)) / sr
    return np.sin(2 * math.pi * freq * t) * 10 ** (dbfs / 20)


@pytest.mark.parametrize('sr', [44100, 48000])
def test_loudness_matches_the_bs1770_reference_tone(sr):
    """BS.1770: a 997 Hz sine in one channel reads its level minus 3.01 dB."""
    s = _sine(997, sr)
    x = np.stack([s, np.zeros_like(s)], axis=1)
    assert analysis.loudness_lufs(x, sr) == pytest.approx(-23.01, abs=0.02)


def test_loudness_of_both_channels_adds_3_db():
    s = _sine(997, 48000)
    one = analysis.loudness_lufs(np.stack([s, 0 * s], axis=1), 48000)
    both = analysis.loudness_lufs(np.stack([s, s], axis=1), 48000)
    assert both - one == pytest.approx(3.01, abs=0.02)


def test_loudness_accepts_a_single_channel():
    assert analysis.loudness_lufs(_sine(997, 48000), 48000) == pytest.approx(-23.01, abs=0.02)


def test_loudness_weights_out_the_low_end():
    sr = 48000
    low = analysis.loudness_lufs(_sine(20, sr, seconds=2.0), sr)
    mid = analysis.loudness_lufs(_sine(997, sr), sr)
    assert low < mid - 10


def test_loudness_of_silence_is_minus_infinity():
    assert analysis.loudness_lufs(np.zeros((1000, 2)), 48000) == -math.inf


def test_k_weighting_reproduces_the_standards_48k_coefficients():
    (sb, sa), (hb, ha) = analysis.k_weighting(48000)
    assert sb == pytest.approx([1.53512485958697, -2.69169618940638, 1.19839281085285], abs=1e-9)
    assert sa == pytest.approx([1.0, -1.69065929318241, 0.73248077421585], abs=1e-9)
    assert hb == [1.0, -2.0, 1.0]
    assert ha == pytest.approx([1.0, -1.99004745483398, 0.99007225036621], abs=1e-9)

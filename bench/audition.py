"""Render every patch's audition scores to WAV and measure them."""
import math
from dataclasses import dataclass, field
from pathlib import Path

from . import analysis, scores
from .loader import load
from .sim import CV1_CUTOFF, Sim


@dataclass
class Result:
    kind: str
    patch: str
    score: str
    path: Path = None
    metrics: dict = field(default_factory=dict)


def measure(x, sr):
    return dict(peak_dbfs=analysis.peak_dbfs(x), clipped_pct=100 * analysis.clipped_fraction(x),
                rms_dbfs=analysis.rms_dbfs(x), lr_corr=analysis.lr_correlation(x),
                centroid_hz=analysis.spectral_centroid(x, sr))


def bank(sketch_path):
    """[(kind, key)] for every sound in the sketch."""
    sk = load(sketch_path)
    return [('pad', k) for k in sk.PADS] + [('lead', k) for k in sk.LEADS]


def write_wav(path, x, sr):
    import soundfile
    path.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(str(path), x.clip(-1, analysis.FULL_SCALE), sr, subtype='PCM_16')


def audition(sketch_path, kind, key, score, out_dir=None):
    sim = Sim(sketch_path, routing=CV1_CUTOFF, cv_volts=2.5, **{kind: key})   # CV1 sweeps the pad cutoff; 2.5 V: as designed
    x = sim.play(score)
    path = None
    if out_dir is not None:
        path = Path(out_dir) / ('%s-%s.wav' % (key, score.name))
        write_wav(path, x, sim.sample_rate)
    return Result(kind, key, score.name, path, measure(x, sim.sample_rate))


def audition_all(sketch_path, out_dir=None, only=None):
    sk = load(sketch_path)
    results = []
    for kind, key in bank(sketch_path):
        if only and key not in only:
            continue
        for score in scores.scores_for(kind, sk.TEMPO_BPM, (sk.PADS if kind == 'pad' else sk.LEADS)[key]['voice']):
            results.append(audition(sketch_path, kind, key, score, out_dir))
    return results


def _fmt(v, spec):
    return '-' if v is None or (isinstance(v, float) and math.isnan(v)) else spec % v


def report(results):
    """A plain-text table, plus each score's level spread across the bank."""
    lines = ['%-6s %-8s %-7s %8s %8s %8s %6s %9s' % (
        'kind', 'patch', 'score', 'peak dB', 'clip %', 'rms dB', 'L/R', 'bright Hz')]
    for r in results:
        m = r.metrics
        lines.append('%-6s %-8s %-7s %8s %8s %8s %6s %9s' % (
            r.kind, r.patch, r.score, _fmt(m['peak_dbfs'], '%.1f'), _fmt(m['clipped_pct'], '%.2f'),
            _fmt(m['rms_dbfs'], '%.1f'), _fmt(m['lr_corr'], '%.2f'), _fmt(m['centroid_hz'], '%.0f')))
    groups = {}
    for r in results:
        groups.setdefault((r.kind, r.score), []).append(r.metrics['rms_dbfs'])
    spreads = ['%s %s: %.1f dB' % (kind, score, max(v) - min(v))
               for (kind, score), v in groups.items() if len(v) > 1]
    if spreads:
        lines.append('')
        lines.append('Level spread across the bank (rms): ' + ', '.join(spreads))
    if any(r.metrics['clipped_pct'] > 0 for r in results):
        lines.append('Clipping: some renders hit digital full scale (see clip %).')
    return '\n'.join(lines)

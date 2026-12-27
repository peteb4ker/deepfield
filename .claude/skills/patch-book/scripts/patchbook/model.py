"""What a patch is, derived from the messages the sketch would send, plus the
pure maths behind each drawing (no reportlab here)."""
import math
from dataclasses import dataclass, field

KIND_SYNTH = {'pad': 1, 'lead': 2}
OSC_L, OSC_R = 0, 1
LFO_OSCS = (2, 3)


@dataclass
class Patch:
    kind: str
    key: str
    name: str
    blurb: str = ''
    pc: str = '-'
    voices: int = 1
    glide: float = 0
    level: float = 1.0
    wave: str = 'SAW_DOWN'
    unison: list = field(default_factory=lambda: [[1], [1]])  # L, R unison lists
    pans: list = field(default_factory=lambda: [(0.5, 0), (0.5, 0)])  # (pan, LFO swing)
    amp_env: str = ''
    filt_env: str = ''
    cutoff: float = 1000.0      # with CV1 at the sketch's center voltage
    cutoff_0v: float = 1000.0   # the filter const (CV1 at 0 V)
    ext0: float = 0             # CV1 oct/V into the filter
    eg1: float = 0              # filter envelope depth, octaves
    lfo_oct: float = 0          # filter LFO depth, octaves
    resonance: float = 0.7
    vibrato: float = 0          # pitch LFO depth, octaves
    lfos: dict = field(default_factory=dict)  # LFO osc -> rate Hz
    drive: float = 0
    vel_sens: float = 1
    fx: dict = field(default_factory=dict)    # bus effect wire strings
    bus: int = 0
    voice: str = 'unison'       # 'pair': a mono chain of two LFO-detuned saws (the Sirens lead)
    detune_cents: float = 0     # pair: how far the LFO pushes each saw, in opposite directions
    drive_vel: float = 0        # pair: how many times the drive doubles from velocity 0 to 1


def synth_state(messages, synth):
    """Fold amy.send() dicts into the final state of one synth.

    Returns (oscs {osc: params}, synth params, effects of the synth's bus).
    Later messages win; CtrlCoef dicts merge key by key, as AMY does.
    """
    oscs, params, buses = {}, {}, {}
    for m in messages:
        if 'synth' not in m and 'bus' in m and 'osc' not in m:
            buses.setdefault(m['bus'], {}).update({k: v for k, v in m.items() if k != 'bus'})
            continue
        if m.get('synth') != synth:
            continue
        if 'osc' in m:
            st = oscs.setdefault(m['osc'], {})
            for k, v in m.items():
                if k in ('synth', 'osc'):
                    continue
                if isinstance(v, dict) and isinstance(st.get(k), dict):
                    st[k] = dict(st[k], **v)
                else:
                    st[k] = v
        else:
            params.update({k: v for k, v in m.items() if k != 'synth'})
    return oscs, params, buses.get(params.get('bus', 0), {})


def _coefs(value):
    return value if isinstance(value, dict) else {}


def _pan(st):
    p = st.get('pan', 0.5)
    if isinstance(p, dict):
        return p.get('const', 0.5), p.get('mod1', 0) or 0
    return p, 0


VEL_DESIGNED = 100 / 127   # the sketch's: velocity moves the cutoff around this one


def _designed_cutoff(ff, default):
    """The filter's cutoff at velocity VEL_DESIGNED: its const plus what velocity adds, in octaves."""
    return ff.get('const', default) * 2 ** ((ff.get('vel', 0) or 0) * VEL_DESIGNED)


def build_patch(kind, key, messages, blurb='', plan=None, cv_center_v=2.5, cutoff_hz=1000, right_synth=None):
    """A Patch from the messages that build it. `plan` adds name and PC.

    `right_synth`: the synth that carries the right side when a part is split into one synth
    per stereo side (the sketch's unison lead, LEAD_R_SYNTH). Each side is then a saw at osc 0
    with its LFO at osc 1, drawn as the usual pair with that LFO in the first LFO slot.
    """
    oscs, params, fx = synth_state(messages, KIND_SYNTH[kind])
    if 'chained_osc' in oscs.get(OSC_L, {}):
        return _build_pair_patch(kind, key, oscs, params, fx, blurb, plan, cutoff_hz)
    right_oscs = synth_state(messages, right_synth)[0] if right_synth is not None else {}
    if OSC_L in right_oscs:
        left, right = oscs.get(OSC_L, {}), right_oscs[OSC_L]
        lfos = {LFO_OSCS[0]: oscs[1].get('freq')} if 1 in oscs else {}
    else:
        left, right = oscs.get(OSC_L, {}), oscs.get(OSC_R, {})
        lfos = {o: oscs[o].get('freq') for o in LFO_OSCS if o in oscs}
    ff = _coefs(left.get('filter_freq'))
    ext0 = ff.get('ext0', 0) or 0
    cutoff_0v = _designed_cutoff(ff, cutoff_hz)
    entry = (plan or {}).get(key.lower(), {})
    return Patch(
        kind=kind, key=key, name=entry.get('name', key.title()), blurb=blurb,
        pc=entry.get('pc', '-'),
        voices=params.get('num_voices', 1), glide=params.get('portamento', 0),
        level=params.get('synth_level', 1.0), wave=str(left.get('wave', 'SAW_DOWN')),
        unison=[left.get('unison', [1]), right.get('unison', [1])],
        pans=[_pan(left), _pan(right)],
        amp_env=left.get('bp0', ''), filt_env=left.get('bp1', ''),
        cutoff=cutoff_0v * 2 ** (ext0 * cv_center_v) if ext0 else cutoff_0v,
        cutoff_0v=cutoff_0v, ext0=ext0, eg1=ff.get('eg1', 0) or 0,
        lfo_oct=abs(ff.get('mod0', 0) or 0), resonance=left.get('resonance', 0.7),
        vibrato=_coefs(left.get('freq')).get('mod0', 0),
        lfos=lfos,
        drive=left.get('dist_drive', 0) if left.get('dist_clip') else 0,
        vel_sens=_coefs(left.get('amp')).get('vel', 1) if isinstance(left.get('amp'), dict) else 1,
        fx=fx, bus=params.get('bus', 0),
    )


def _build_pair_patch(kind, key, oscs, params, fx, blurb, plan, cutoff_hz):
    """The chained 'pair' voice: a silent head (amp envelope, drive) over saws A -> B.

    The two saws are drawn as unison copies at the ends of their LFO swing, and
    both sit at the head's pan: the chain is mono at the source.
    """
    head = oscs.get(OSC_L, {})
    a = oscs.get(head.get('chained_osc'), {})
    b = oscs.get(a.get('chained_osc'), {})
    lfo = a.get('mod_source')
    swing = abs(_coefs(a.get('freq')).get('mod0', 0) or 0)   # octaves
    ff = _coefs(a.get('filter_freq'))
    drive = _coefs(head.get('dist_drive'))
    pan = head.get('pan', 0.5)
    entry = (plan or {}).get(key.lower(), {})
    return Patch(
        kind=kind, key=key, name=entry.get('name', key.title()), blurb=blurb,
        pc=entry.get('pc', '-'), voice='pair',
        voices=params.get('num_voices', 1), glide=params.get('portamento', 0),
        level=params.get('synth_level', 1.0), wave=str(a.get('wave', 'SAW_DOWN')),
        unison=[[1, 0, swing], [1, 0, -swing]] if b else [[1, 0, swing]],
        pans=[(pan, 0), (pan, 0)],
        amp_env=head.get('bp0', ''), filt_env=a.get('bp1', ''),
        cutoff=_designed_cutoff(ff, cutoff_hz), cutoff_0v=_designed_cutoff(ff, cutoff_hz), ext0=0,
        eg1=ff.get('eg1', 0) or 0, resonance=a.get('resonance', 0.7),
        lfos={lfo: oscs[lfo].get('freq')} if lfo in oscs else {},
        detune_cents=swing * 1200,
        drive=drive.get('const', 0) if head.get('dist_clip') else 0,
        drive_vel=drive.get('vel', 0) or 0,
        vel_sens=_coefs(head.get('amp')).get('vel', 1),
        fx=fx, bus=params.get('bus', 0),
    )


# ---- Oscillators ----

def unison_copies(u):
    """AMY unison list -> [(layer interval in octaves, detune in cents)], one per copy.

    u = [count, spacing, offset, blend, groups, interval1, interval2, interval3];
    copies are dealt to groups as evenly as possible, the first groups first.
    """
    u = list(u) + [0] * 9
    count, spacing, offset = int(u[0] or 1), u[1] or 0, u[2] or 0
    groups = max(1, int(u[4] or 1))
    intervals = [0.0, u[5] or 0, u[6] or 0, u[7] or 0]
    copies = []
    for g in range(groups):
        size = count // groups + (1 if g < count % groups else 0)
        for j in range(size):
            copies.append((intervals[g], (offset + j * spacing) * 1200))
    return copies


def lane_label(interval_oct):
    if interval_oct == 0:
        return 'ROOT'
    if abs(interval_oct) in (1, 2):
        return '%+g OCT' % interval_oct
    return '%+d ST' % round(interval_oct * 12)


WAVE_NAMES = {'SAW_DOWN': 'saw', 'SAW_UP': 'saw', 'PULSE': 'pulse', 'TRIANGLE': 'triangle',
              'SINE': 'sine', 'WAVETABLE': 'wavetable cycle'}


def wave_name(wave):
    return WAVE_NAMES.get(wave, wave.lower())


# ---- Stereo ----

def pan_range(pan, swing):
    """The stretch of the stereo field (0 = L, 1 = R) a pan LFO sweeps over."""
    return max(0, pan - abs(swing)), min(1, pan + abs(swing))


# ---- Filter ----

def lowpass_db(f, fc, q):
    """Approximate LPF24 response in dB: one resonant 2-pole stage and one Butterworth stage."""
    def stage(qq):
        r = f / fc
        return 1 / math.sqrt((1 - r * r) ** 2 + (r / qq) ** 2)
    return 20 * math.log10(stage(max(q, 0.5)) * stage(0.707))


def cv_band(cutoff_0v, ext0, max_volts=5):
    """Cutoff at 0 V and at `max_volts` on CV1."""
    return cutoff_0v, cutoff_0v * 2 ** (ext0 * max_volts)


# ---- Envelopes ----

def parse_env(s):
    """AMY breakpoint string 'ms,level,ms,level,...' -> (segments, release pair).

    The last pair is the release; blanks read as 0.
    """
    v = [float(t) if t.strip() else 0.0 for t in str(s).split(',')]
    pairs = list(zip(v[0::2], v[1::2]))
    return pairs[:-1], (pairs[-1] if pairs else (0, 0))


MIN_HOLD_MS = 400.0


def envelope_layout(env_strings):
    """Lay several envelopes on one time axis.

    Returns (note_off_ms, total_ms, [[(ms, level), ...] per envelope]). The note
    is held after the longest attack/decay for max(400 ms, 35% of it).
    """
    parsed = [parse_env(e) for e in env_strings]
    if not parsed:
        return 0, 0, []
    gate = max(sum(t for t, _ in seg) for seg, _ in parsed)
    note_off = gate + max(MIN_HOLD_MS, gate * 0.35)
    total = note_off + max(rel[0] for _, rel in parsed)
    curves = []
    for seg, rel in parsed:
        pts, t, lvl = [(0, 0)], 0, 0
        for dt, v in seg:
            t += dt
            lvl = v
            pts.append((t, v))
        pts.append((note_off, lvl))
        pts.append((note_off + rel[0], rel[1]))
        curves.append(pts)
    return note_off, total, curves


# ---- Movement ----

def glide_pitch(t, glide_ms, start=0.12):
    """0 -> 1 pitch step at `start` seconds, approached exponentially with time constant glide_ms."""
    return 1 - math.exp(-(t - start) * 1000 / max(glide_ms, 1)) if t > start else 0

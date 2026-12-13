"""What each patch plays when auditioned. A score is timed events plus a length.

Events are (seconds, action, args): ('on', (synth, note, vel)), ('off', (synth, note)),
('cv', volts). Synth 1 is the pad (Dub, the chord pad, plays the stab pattern) and 2 the lead, as in the sketch.
"""
from dataclasses import dataclass, field

PAD_SYNTH, LEAD_SYNTH = 1, 2
AM7 = (57, 60, 64, 67)          # A minor 7th around middle C
# A two-bar A minor line as (note, beats); None is a rest. It falls from the 5th, answers
# itself rising, and lands on the 5th, mixing glided steps, leaps, rests and a held note.
PHRASE = ((76, 1.0), (None, 0.5), (74, 0.5), (72, 0.5), (69, 1.0), (None, 0.5),
          (72, 0.5), (74, 0.5), (76, 1.5), (79, 0.5), (77, 1.0), (76, 4.0))
ACCENT = 0.8     # velocity of off-beat notes, against 1.0 on the beat


@dataclass
class Score:
    name: str
    duration: float
    events: list = field(default_factory=list)

    def sorted_events(self):
        order = {'cv': 0, 'off': 1, 'on': 2}   # at one instant: CV first, then releases, then new notes
        return sorted(self.events, key=lambda e: (e[0], order[e[1]]))


def pad_chord(notes=AM7, vel=1.0, hold=6.0, tail=9.0):
    """A held chord, then its whole release tail."""
    events = [(0.0, 'on', (PAD_SYNTH, n, vel)) for n in notes]
    events += [(hold, 'off', (PAD_SYNTH, n)) for n in notes]
    return Score('chord', hold + tail, events)


def pad_sweep(notes=AM7, vel=1.0, hold=10.0, tail=6.0, top_volts=5.0, step=0.1):
    """A held chord while CV1 rises 0 -> top_volts -> 0, like turning the knob up and back."""
    score = pad_chord(notes, vel, hold, tail)
    score.name = 'sweep'
    steps = int(round(hold / step))
    for i in range(steps + 1):
        t = i * step
        frac = t / hold
        score.events.append((t, 'cv', round(top_volts * (2 * frac if frac <= 0.5 else 2 - 2 * frac), 6)))
    return score


GATE = 0.9   # note length as a share of the step. Not legato: on the one-voice lead an
             # overlapping note's release cuts the next note (tests/test_sim.py), and
             # the voice glides between detached notes anyway.


def lead_phrase(tempo_bpm, notes=PHRASE, vel=1.0, tail=4.0):
    """The PHRASE at tempo: detached notes that glide into each other, off-beat notes a
    little softer, the last note held for vibrato, then room for the echo to repeat."""
    beat = 60.0 / tempo_bpm
    events, b = [], 0.0
    for i, (n, beats) in enumerate(notes):
        if n is not None:
            last = i == len(notes) - 1
            length = beats * beat if last else beats * beat * GATE
            v = vel if b == int(b) else vel * ACCENT
            events.append((b * beat, 'on', (LEAD_SYNTH, n, v)))
            events.append((b * beat + length, 'off', (LEAD_SYNTH, n)))
        b += beats
    end = max(e[0] for e in events)
    return Score('phrase', end + tail, events)


def lead_ping(note=69, vel=1.0, length=0.08, tail=3.0):
    """One short note: its echo repeats stand alone."""
    return Score('ping', length + tail, [(0.0, 'on', (LEAD_SYNTH, note, vel)), (length, 'off', (LEAD_SYNTH, note))])


def stab_pattern(tempo_bpm, note=57, vel=1.0, bars=2, tail=5.0):
    """Off-beat dub stabs on the pad synth, on `note` (the Am7 root): one on each "and" of the beat, a 16th long,
    over `bars` bars of 4/4, then room for the echoes to repeat."""
    beat = 60.0 / tempo_bpm
    length = beat / 4
    events = []
    for i in range(bars * 4):
        t = i * beat + beat / 2
        events.append((t, 'on', (PAD_SYNTH, note, vel)))
        events.append((t + length, 'off', (PAD_SYNTH, note)))
    return Score('stabs', bars * 4 * beat + tail, events)


def scores_for(kind, tempo_bpm, voice=None):
    """The audition scores for a sound of `kind`; `voice` is the sound's 'voice' key, which
    sends a chord pad (Dub) the stab pattern instead of the held chord and CV sweep."""
    if kind == 'pad':
        if voice == 'chord':
            return [stab_pattern(tempo_bpm)]
        return [pad_chord(), pad_sweep()]
    return [lead_phrase(tempo_bpm)]

"""Drive the desktop AMY engine (the same AMY commit as the board's firmware).

    sim = Sim('sketch.py', pad='abyss')
    audio = sim.play(scores.pad_chord())

Rendering is offline and block by block (256 samples, as on the board), so it
runs much faster than real time and is repeatable: each Sim restarts the engine.
"""
import contextlib
import io
import math
import time

import numpy as np

from .loader import load

try:
    import amy
    import c_amy
except ImportError:   # the AMY engine isn't built: `uv sync --dev`
    amy = c_amy = None

CV_OSC = 249   # a spare osc at the top of AMY's pool that feeds CV1 (ext0)
# The CV routing the simulator's CV1 sweeps play through: CV1 into the pad cutoff at 100 %, offset
# -50 %, so 0-5 V spans 2 octaves below to 2 above the patch's cutoff (2.5 V: as designed).
CV1_CUTOFF = {'cutoff': [100, -50, 0, 0]}


def available():
    return c_amy is not None


class Sim:
    def __init__(self, sketch_path='sketch.py', pad=None, lead=None, cv_volts=None, live=False, routing=None):
        if not available():
            raise RuntimeError('The AMY engine is not installed; run `uv sync --dev`.')
        if live:
            amy.live()
        else:
            c_amy.stop()
            c_amy.start(0)   # no default synths, like the sketch's num_voices=0 rebuild
        self.live = live
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.sketch = load(sketch_path, amy=amy)   # boots its default sounds into the engine
        for line in printed.getvalue().splitlines():
            if not line.startswith('Loaded sample'):   # amy.load_sample() announces each wavetable
                print(line)
        self.pad = pad or self.sketch.PAD_SOUND
        self.lead = lead or self.sketch.LEAD_SOUND
        if routing is not None:          # as if set on the panel's CV page
            self.sketch.routing.clear()
            self.sketch.routing.update(routing)
        if routing or (self.pad, self.lead) != (self.sketch.PAD_SOUND, self.sketch.LEAD_SOUND):
            self.sketch.send_all(self.sketch.boot_messages(self.pad, self.lead, routing=self.sketch.routing))
            self.sketch.playing = {'pad': self.pad, 'lead': self.lead}   # so CCs and tempo act on these sounds
        self.cv = None
        self.set_cv(0.0 if cv_volts is None else cv_volts)
        self.blocks = 0

    sample_rate = property(lambda self: int(amy.AMY_SAMPLE_RATE))
    block_size = property(lambda self: int(amy.AMY_BLOCK_SIZE))

    # ---- inputs ----

    def set_cv(self, volts):
        """Hold CV1 at `volts`: a near-still sine osc at its peak, read by AMY as volts."""
        amy.send(osc=CV_OSC, wave=amy.SINE, freq=0.0001, phase=0.25, amp=volts)
        amy.set_cv_from_osc(0, CV_OSC)
        self.cv = volts

    def synths_for(self, synth):
        """The synths a note for `synth` plays on. On the board MIDI ch 2 reaches both sides of a
        split 'unison' lead through AMY's note map; a direct send has to name each side."""
        sk = self.sketch
        if synth == sk.LEAD_SYNTH:
            return sk.lead_synths(sk.LEADS[sk.playing['lead']])
        return (synth,)

    def note_on(self, synth, note, vel=1.0):
        for s in self.synths_for(synth):
            amy.send(synth=s, note=note, vel=vel)

    def note_off(self, synth, note):
        for s in self.synths_for(synth):
            amy.send(synth=s, note=note, vel=0)

    def midi(self, data):
        """Raw MIDI bytes through AMY's parser, as if they came in the MIDI jack."""
        amy.inject_midi_bytes(list(data))

    def apply(self, action, args):
        if action == 'on':
            self.note_on(*args)
        elif action == 'off':
            self.note_off(*args)
        elif action == 'cv':
            self.set_cv(args)
        else:
            raise ValueError('unknown score action %r' % action)

    # ---- output ----

    def render_blocks(self, n):
        if self.live:
            raise RuntimeError('a live Sim renders through the speakers, not to arrays')
        chans = int(amy.AMY_NCHANS)
        out = np.empty((n * self.block_size, chans))
        for i in range(n):
            block = np.asarray(c_amy.render_to_list(), dtype=np.float64) / 32768.0
            out[i * self.block_size:(i + 1) * self.block_size] = block.reshape(-1, chans)
        self.blocks += n
        return out

    def render(self, seconds):
        return self.render_blocks(int(round(seconds * self.sample_rate / self.block_size)))

    def _block_at(self, t):
        return int(round(t * self.sample_rate / self.block_size))

    def play(self, score):
        """Render `score` offline; events land on the nearest block boundary."""
        start, parts = self.blocks, []
        for t, action, args in score.sorted_events():
            due = start + self._block_at(t)
            if due > self.blocks:
                parts.append(self.render_blocks(due - self.blocks))
            self.apply(action, args)
        end = start + self._block_at(score.duration)
        if end > self.blocks:
            parts.append(self.render_blocks(end - self.blocks))
        return np.concatenate(parts) if parts else np.zeros((0, int(amy.AMY_NCHANS)))

    def play_live(self, score, sleep=time.sleep, clock=time.monotonic):
        """Play `score` in real time through the speakers (a Sim made with live=True)."""
        t0 = clock()
        for t, action, args in score.sorted_events():
            wait = t0 + t - clock()
            if wait > 0:
                sleep(wait)
            self.apply(action, args)
        rest = t0 + score.duration - clock()
        if rest > 0 and not math.isinf(rest):
            sleep(rest)

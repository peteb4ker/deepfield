"""Play the sketch through the Mac's audio: a score, or MIDI from a USB port (a sequencer).

AMY's own live mode doesn't open MIDI inputs on macOS, so incoming messages are
forwarded with mido into AMY's MIDI parser, the same path the MIDI jack uses.
"""
import time

from . import scores
from .sim import CV1_CUTOFF, Sim


def input_ports():
    import mido
    return mido.get_input_names()


def forward(message, sim):
    """Send one mido message's bytes to AMY. Clock and other real-time bytes pass too."""
    sim.midi(message.bytes())


def choose_port(names, wanted=None):
    """The port whose name contains `wanted` (case-insensitive), else the first one."""
    if not names:
        raise SystemExit('No MIDI input ports. Plug a sequencer in over USB, or play a score with --score.')
    if wanted:
        for name in names:
            if wanted.lower() in name.lower():
                return name
        raise SystemExit('No MIDI input matching %r. Ports: %s' % (wanted, ', '.join(names)))
    return names[0]


def run(sketch_path, pad=None, lead=None, cv=None, score=None, port=None, sleep=time.sleep):
    sim = Sim(sketch_path, pad=pad, lead=lead, cv_volts=2.5 if cv is None else cv, live=True,
              routing=CV1_CUTOFF)   # CV1 sweeps the pad cutoff, as the sweep score expects
    print('Live: %s pad + %s lead, CV1 %.2f V. Ctrl-C stops.' % (sim.pad, sim.lead, sim.cv))
    if score:
        tempo = sim.sketch.TEMPO_BPM
        chosen = {'chord': scores.pad_chord, 'sweep': scores.pad_sweep,
                  'stabs': lambda: scores.stab_pattern(tempo)}.get(score)
        sim.play_live(chosen() if chosen else scores.lead_phrase(tempo))
        return sim
    import mido
    name = choose_port(input_ports(), port)
    print('Listening on MIDI input: %s' % name)
    with mido.open_input(name, callback=lambda m: forward(m, sim)):
        try:
            while True:
                sleep(1)
        except KeyboardInterrupt:
            pass
    return sim

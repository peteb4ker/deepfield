"""What each sound-changing CPU option saves on the board. PLAYS NOTES.

    uv run mpremote resume run bench/cpu_options.py

For each option it changes the live sketch's sound data in memory (nothing on disk),
rebuilds both parts as a program change would, and measures a held 6-note pad chord
with the Hook lead on top (see bench/cpu_board.py). Restart the sketch afterwards
(scripts/push.sh does) so nothing changed here stays in effect.
"""
import sys
import time
import amy

sk = sys.modules['sketch']
HOLD_MS = 2500
SAMPLE_MS = 20
ABORT = 0.93
PAD_CHORD = (48, 55, 60, 63, 67, 70)
LEAD_NOTE = 72


def load(pad, lead):
    sk.switch_part(sk.PAD_CHANNEL, sk.FIRST_PROGRAM + sk.PAD_BANK.index(pad))
    sk.switch_part(sk.LEAD_CHANNEL, sk.FIRST_PROGRAM + sk.LEAD_BANK.index(lead))
    time.sleep_ms(300)


def hold():
    synths = sk.lead_synths(sk.LEADS[sk.playing['lead']])
    for n in PAD_CHORD:
        amy.send(synth=sk.PAD_SYNTH, note=n, vel=0.8)
    for s in synths:
        amy.send(synth=s, note=LEAD_NOTE, vel=0.8)
    peak, total, count, aborted = 0.0, 0.0, 0, False
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < HOLD_MS:
        v = amy.render_load()
        peak = max(peak, v)
        total += v
        count += 1
        if v > ABORT:
            aborted = True
            break
        time.sleep_ms(SAMPLE_MS)
    for n in PAD_CHORD:
        amy.send(synth=sk.PAD_SYNTH, note=n, vel=0)
    for s in synths:
        amy.send(synth=s, note=LEAD_NOTE, vel=0)
    time.sleep_ms(1500)
    return peak, total / max(count, 1), aborted


def measure(name):
    for pad in ('abyss', 'glow'):
        load(pad, 'hook')
        peak, mean, aborted = hold()
        print('%-30s %-6s peak %.2f  mean %.2f%s' % (name, pad, peak, mean, '  ABORTED' if aborted else ''))


def with_change(name, apply, undo):
    apply()
    try:
        measure(name)
    finally:
        undo()


saved = {
    'voices': sk.PAD_VOICES,
    'abyss': dict(sk.PADS['abyss']), 'glow': dict(sk.PADS['glow']), 'hook': dict(sk.LEADS['hook']),
}


def restore():
    sk.PAD_VOICES = saved['voices']
    sk.PADS['abyss'].update(saved['abyss'])
    sk.PADS['glow'].update(saved['glow'])
    sk.LEADS['hook'].update(saved['hook'])


def pad_set(**kw):
    def apply():
        sk.PADS['abyss'].update(kw)
        sk.PADS['glow'].update(kw)
    return apply


def hook_set(**kw):
    def apply():
        sk.LEADS['hook'].update(kw)
    return apply


def voices(n):
    def apply():
        sk.PAD_VOICES = n
    return apply


before = dict(sk.playing)
print('sketch', sk.VERSION)
measure('as is')
with_change('pad voices 6 -> 5', voices(5), restore)
with_change('pad voices 6 -> 4', voices(4), restore)
with_change('pad copies 6 -> 5', pad_set(copies=5), restore)
with_change('pad copies 6 -> 4', pad_set(copies=4), restore)
with_change('pad layers 2 -> 1', pad_set(layers=1), restore)
with_change('hook copies 8 -> 6', hook_set(copies=6), restore)
with_change('hook layers 2 -> 1', hook_set(layers=1), restore)
with_change('hook reverb off', hook_set(reverb='0,0.8,0.4'), restore)
with_change('pad chorus off', pad_set(chorus='0,,0.15,0.6'), restore)
load(before['pad'], before['lead'])

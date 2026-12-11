"""Peak CPU on the board with a full pad chord and the lead on top. PLAYS NOTES.

    uv run mpremote resume run bench/cpu_board.py

Runs beside the live sketch: for each scenario it loads the patches as a program
change would, holds a 6-note pad chord plus one lead note for HOLD_MS, samples
amy.render_load() every SAMPLE_MS, then releases. If the load passes ABORT it lets go
at once, to stay clear of AMY's failsafe (0.98 held for 250 ms wipes every synth).
The last scenario runs after a chain of program changes, to check the lead's two
sides still land on different cores (AMY gives a new synth the lowest free voices).
Afterwards restart the sketch (scripts/push.sh does) to rebuild everything cleanly.
"""
import sys
import time
import amy

sk = sys.modules['sketch']
HOLD_MS = 2500
SAMPLE_MS = 20
ABORT = 0.93
PAD_CHORD = (48, 55, 60, 63, 67, 70)   # six notes: every pad voice busy (more than PAD_VOICES just steals)
LEAD_NOTE = 72


def lead_synths():
    lead = sk.LEADS[sk.playing['lead']]
    if hasattr(sk, 'lead_synths'):
        return sk.lead_synths(lead)
    return (sk.LEAD_SYNTH,)


def load(pad, lead):
    sk.switch_part(sk.PAD_CHANNEL, sk.FIRST_PROGRAM + sk.PAD_BANK.index(pad))
    sk.switch_part(sk.LEAD_CHANNEL, sk.FIRST_PROGRAM + sk.LEAD_BANK.index(lead))
    time.sleep_ms(300)


def hold(lead_too=True):
    for n in PAD_CHORD:
        amy.send(synth=sk.PAD_SYNTH, note=n, vel=0.8)
    if lead_too:
        for s in lead_synths():
            amy.send(synth=s, note=LEAD_NOTE, vel=0.8)
    peak, total, count, aborted = 0.0, 0.0, 0, False
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < HOLD_MS:
        load_now = amy.render_load()
        peak = max(peak, load_now)
        total += load_now
        count += 1
        if load_now > ABORT:
            aborted = True
            break
        time.sleep_ms(SAMPLE_MS)
    for n in PAD_CHORD:
        amy.send(synth=sk.PAD_SYNTH, note=n, vel=0)
    for s in lead_synths():
        amy.send(synth=s, note=LEAD_NOTE, vel=0)
    time.sleep_ms(1500)       # let the release tails die
    return peak, total / max(count, 1), aborted


def report(name, result):
    peak, mean, aborted = result
    print('%-34s peak %.2f  mean %.2f%s' % (name, peak, mean, '  ABORTED (too close to the failsafe)' if aborted else ''))


before = dict(sk.playing)
print('sketch', sk.VERSION, ' idle load %.2f' % amy.render_load())
for pad in ('abyss', 'glow', 'dub'):
    load(pad, 'hook')
    report('%s chord, no lead' % pad, hold(lead_too=False))
    report('%s chord + hook' % pad, hold())
for pad, lead in (('dub', 'sirens'), ('glow', 'saw'), ('abyss', 'sirens'), ('dub', 'hook'), ('glow', 'hook')):
    load(pad, lead)
load('abyss', 'hook')
report('abyss + hook after a PC chain', hold())
load(before['pad'], before['lead'])

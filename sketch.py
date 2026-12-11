# AMYboard sketch v0.37: stereo pad (MIDI ch 1) + stereo lead (MIDI ch 2),
# locked to the OXI's MIDI clock. Two parts, never more.
#
# Each voice uses two saw oscillators, one panned left and one right. Each osc
# carries half of a unison cluster on an interleaved detune grid, so both
# channels hold copies from across the whole spread (AMY synth.md, "Unison").
# Unison groups add layers (octave up or down) inside each osc.
# The pad has two more silent oscs per voice as LFOs (filter drift, pan drift).
# A unison lead is two one-osc synths, one per stereo side, each with its own
# vibrato LFO, so AMY renders the two sides on different cores; MIDI ch 2 plays
# both. The Sirens lead is a different voice: a mono chain of two LFO-detuned
# saws into one filter and a velocity-driven soft-clip.
#
# Sounds are data: PADS and LEADS below. PAD_SOUND / LEAD_SOUND pick which one
# boots, a program change from the OXI picks from PAD_BANK / LEAD_BANK, and
# CCs 74-77 move them (brightness, echo throw, pad movement, grit). The front
# panel (ui.py) shows it all and lets the knob do the same; it's optional.
# The pad bank holds two kinds of pad voice: the drifting unison pads (Glow,
# Abyss) and the chord stabs Dub, Pluck and Organ ('chord' voice), which play a whole
# chord from each note as unison groups on the stereo pair. A stab replaces the pad.
# The sketch follows MIDI clock: echo times and the pad's drift follow the OXI's tempo.
#
# Layout: constants and sound banks first; then builders that turn a sound dict
# into a list of amy.send() keyword dicts (no side effects, so tests/ can check
# them off the board); then boot(), the only code that talks to AMY.
import amy
import midi
import sys
import time
import gc
import array
import amyboard
if 'ui' in sys.modules:       # restart_sketch keeps imported modules: load a freshly pushed ui.py
    del sys.modules['ui']
try:
    import ui                 # the front panel; optional, and never allowed to stop the sound
except Exception as e:
    ui = None
    print('panel code unavailable:', e)

PAD_SOUND = 'abyss'       # any key of PADS
LEAD_SOUND = 'hook'       # any key of LEADS

# ---- Output ----
# Each bus ends in AMY's soft-clipper (a smooth v - v^3/3 curve). However hard
# it's hit, a bus can't pass the clipper's ceiling, so chords and CV sweeps
# saturate gently instead of hard-clipping at the output. OUTPUT_VOLUME places
# that ceiling just under digital full scale (checked in the sim: tests/test_sim.py).
SOFT_CLIP_DRIVE = 0.7     # gain into the clipper. Higher = louder and more saturated; 0 = clipper off
OUTPUT_VOLUME = 3.4       # per-bus mixdown gain, 0-11: a 6-note chord plus the lead peaks near -1 dBFS. Trim at the mixer.
TEMPO_BPM = 124           # the tempo until MIDI clock arrives (and with CLOCK_FOLLOW off)
CLOCK_FOLLOW = True       # follow the OXI's MIDI clock: echo times and pad drift track its tempo
DRIFT_BARS = 8            # the pad's filter and pan drift: one cycle per this many bars
PAN_DRIFT_PHASE = 0.25    # pan drift starts a quarter cycle after the filter drift, so they don't move in step
TEMPO_RANGE = (60, 200)   # BPM; a clock reading outside this is ignored
# tulip.seq_bpm() only reports the tempo the sketch set, and no part of the firmware measures an
# incoming MIDI clock (AMY 9cdf615, tulipcc f80b9c8d). So the tempo is measured from
# amy.sequencer_ticks(): every timer call reads the tick count and the time together, and a
# least-squares line through those samples gives the rate. A late timer call (GC) still gives a
# true (time, ticks) pair, so on the board it beat timestamping each clock byte in a callback:
# over 1 s, worst 0.6 BPM off versus 9-20 for the callbacks (board trace, 2026-12-10).
SEQ_TICKS_PER_BEAT = 48   # the sequencer's ticks per beat, on either clock (board, 2026-12-10: OXI 136 read 130 at 50)
TEMPO_WINDOW_MS = 3000    # the fit spans at most this long: longer is steadier (at 2 s, 180 BPM wandered ±0.7)
TEMPO_FIRST_MS = 1000     # a fresh fit (after boot, Start or a tempo jump) is shown once it spans this (0.75 s could land 1 BPM off)
TEMPO_HYSTERESIS_X10 = 7  # tenths of a BPM: the shown tempo moves once the fit is this far from it
TEMPO_JUMP_TICKS = 4      # a sample this many ticks off the fitted line (2 clock bytes)...
TEMPO_JUMP_RUN = 3        # ...this many in a row, on the same side: the tempo jumped, so refit from them
TEMPO_RING = 56           # samples kept, one a timer call: more than TEMPO_WINDOW_MS of them
MS_MASK = 0x3FFFFFFF      # time.ticks_ms() wraps at 2**30 on the board: time differences are taken mod that
# Which clock drives it shows in the tick count's parity. Under MIDI clock AMY adds 2 ticks per
# F8 in one go (sequencer_midi_clock_tick() in AMY's src/sequencer.c), so the count only ever
# moves in even steps; its own timer adds 1 at a time, so read every timer call (~6.6 ticks
# apart at 124) the parity flips about every other read.
EXT_PARITY_FLIPS = 2      # at most this many parity changes in a fit: MIDI clock (EXT)
SOURCE_MIN_SAMPLES = 10   # a fit needs this many samples to judge the source

# ---- Shared voice settings ----
OSC_AMP = 0.7             # gain of each hard-panned unison osc: it lands ~3 dB over a centered one
FILTER_KEY_TRACK = 0.5    # filter cutoff follows the note at 0.5 oct per oct (brighter up high)

# ---- Pads (synth 1, MIDI ch 1, bus 0) ----
PAD_VOICES = 4            # notes the pad holds at once; a 5th steals the oldest. 6 peaked 0.92 CPU with Hook on top, 4 peaks ~0.78 (2026-12-10)
CHORD_VOICES = 2          # 'chord' pads: each voice is a whole chord, so 2 voices = two overlapping stabs
CHORD_VEL_SENS = 0.3      # 'chord' pads: softest stab ~18 dB down
PAD_VEL_SENS = 0.2        # 0 = ignore velocity, 1 = full. 0.2: softest note ~12 dB down
PAD_DECAY_MS = 2500       # amp envelope: time from the attack peak down to sustain
PAD_SUSTAIN = 0.85        # amp envelope sustain level (0-1)
PAD_FILTER_DECAY_MS = 4000  # filter envelope: time from its peak (2x attack) down to filter_sustain
# Two kinds of voice, picked by 'voice':
#   'unison'  the drifting stereo unison pad (Glow, Abyss), keys below
#   'chord'   a stab: each note plays a whole chord (Dub), keys below
# Keys ('unison'):
#   voice         'unison'
#   copies        unison copies per layer, split between L and R
#   layers        1 = root only, 2 = root + a layer `layer_oct` octaves away
#   layer_oct     1.0 = octave up, -1.0 = octave down, 7/12 = a fifth up
#   cents         each layer's cluster spans +/- this
#   width         base L/R spread (1.0 = hard); the pan LFO swings around it
#   level         synth level; trimmed so the patches in a bank match in loudness
#   attack_ms, release_ms                  amp envelope
#   cutoff_hz     filter base with CV1 at CV_FILTER_CENTER_V
#   resonance     filter Q (0.7 = flat)
#   filter_env_oct, filter_sustain         how far the slow filter envelope opens, and how much it holds
#   lfo_oct                                filter drift depth; L and R move in opposite directions
#   pan_lfo_depth                          stereo drift: the sides lean in toward center and back out
#   (both drifts run at one cycle per DRIFT_BARS bars of the current tempo)
#   chorus, reverb, eq                     bus 0 effects (AMY wire strings)
# Keys ('chord'), as for 'unison' where named there:
#   voice         'chord'
#   chord         semitones above the played note for the other 3 chord tones (unison groups)
#   copies, cents, width      unison copies per chord tone (split L/R), their detune, stereo spread
#   level, cutoff_hz, resonance, filter_env_oct, amp_env, filter_env   as for leads
#   chorus, reverb, eq        bus 0 effects, as above
#   echo_div, echo            bus 0 echo as for leads (the drifting pads keep it off)
#   waves, duty               the left and right sides' waves, and a pulse side's duty cycle
PADS = {
    # Böhmer / Lane 8: bright and thick, root + octave up.
    'glow': dict(voice='unison', copies=6, layers=2, layer_oct=1.0, cents=14, width=0.7, level=1.0,
                 attack_ms=1400, release_ms=2800,
                 cutoff_hz=900, resonance=1.2, filter_env_oct=2.0, filter_sustain=0.7,
                 lfo_oct=0.45, pan_lfo_depth=0.3,
                 chorus='0.7,,0.25,0.7', reverb='0.45,0.9,0.25', eq='0,1,3'),
    # Afterlife / Colyn breakdowns: root + octave down for weight, darker and slower,
    # a long dark reverb, less chorus.
    'abyss': dict(voice='unison', copies=6, layers=2, layer_oct=-1.0, cents=12, width=0.8, level=1.0,
                  attack_ms=2500, release_ms=5000,
                  cutoff_hz=400, resonance=1.5, filter_env_oct=1.5, filter_sustain=0.6,
                  lfo_oct=0.4, pan_lfo_depth=0.25,
                  chorus='0.4,,0.15,0.6', reverb='0.55,0.95,0.6', eq='2,0,0'),
    # Dub techno / Afterlife: a minor-7th chord, a short resonant filter blip, and long
    # dark echo repeats that fade into the reverb. A chord stab.
    'dub': dict(voice='chord', chord=(3, 7, 10), copies=4, cents=8, width=0.8, level=1.0,
                cutoff_hz=500, resonance=2.0, filter_env_oct=3.0,
                amp_env='2,1,350,0.2,250,0', filter_env='0,1,160,0,150,0',
                waves=(amy.SAW_DOWN, amy.SAW_DOWN), duty=0.5,
                chorus='0,,0.25,0.7', reverb='0.25,0.85,0.5', eq='0,0,0',
                echo_div=0.75, echo='0.45,,800,0.65,0.5'),
    # Einmusik: a plucked minor add9 chord (root, minor 3rd, 5th, 9th), saw on the left
    # and a narrow pulse on the right, a short resonant filter blip, dotted-8th echo. A chord stab.
    'pluck': dict(voice='chord', chord=(3, 7, 14), copies=4, cents=10, width=0.9, level=1.0,
                  waves=(amy.SAW_DOWN, amy.PULSE), duty=0.35,
                  cutoff_hz=450, resonance=3.0, filter_env_oct=4.0,
                  amp_env='1,1,260,0,180,0', filter_env='0,1,110,0,100,0',
                  chorus='0.4,,0.25,0.6', reverb='0.3,0.85,0.4', eq='0,0,1',
                  echo_div=0.75, echo='0.4,,800,0.55,0.4'),
    # Kerri Chandler: a house drawbar organ from unison groups: triangles at the root, the
    # octave and the twelfth, one copy a side ±5 cents apart (a slow beat, not a saw stack),
    # a short filter blip for the key click, a quick decay to a low sustain, bus chorus. Level
    # 1.6: six triangle copies against Dub's sixteen saws (level with Dub in the simulator). A chord stab.
    'organ': dict(voice='chord', chord=(12, 19), copies=2, cents=5, width=0.7, level=1.6,
                  waves=(amy.TRIANGLE, amy.TRIANGLE), duty=0.5,
                  cutoff_hz=2500, resonance=0.7, filter_env_oct=1.0,
                  amp_env='2,1,250,0.25,150,0', filter_env='0,1,80,0,80,0',
                  chorus='0.5,,0.4,0.6', reverb='0.25,0.85,0.5', eq='0,0,1',
                  echo_div=0.75, echo='0.25,,800,0.45,0.5'),
}

# ---- Leads (synth 2, MIDI ch 2, bus 1) ----
LEAD_VEL_SENS = 0.25      # softest note ~15 dB down
# Two kinds of voice, picked by 'voice':
#   'unison'  the stereo unison pair, as for pads (keys as for pads, plus the ones below)
#   'pair'    a mono chain: two saws detuned against each other by an LFO, one LPF24 on
#             their sum, then a soft-clip whose drive rises with velocity. Its own keys:
#     detune_lfo_hz, detune_cents   LFO rate, and how far it pushes each saw (in opposite directions)
#     drive, drive_vel              soft-clip drive at velocity 0, and how many times it doubles by velocity 1
# Shared keys:
#   level                     synth level
#   cutoff_hz, resonance      filter base and Q
#   glide_ms                  portamento
#   amp_env, filter_env       AMY breakpoint strings (ms,level pairs; last pair = release)
#   filter_env_oct            how far the filter envelope opens
#   vibrato_hz, vibrato_oct   vibrato rate and depth (0.004 oct is about 5 cents)
#   drive                     ('unison') soft-clip drive into the filter; 0 = off
#   eq                        bus 1 EQ in dB (low, mid, high): a flat boost is post-clip makeup gain
#   echo_div                  echo time in beats (0.75 = dotted 8th), at the clock's tempo
#   echo, reverb              bus 1 effects: echo is 'level,,max_ms,feedback,filter' with the time filled in
LEADS = {
    # General-purpose saw lead.
    'saw': dict(voice='unison', copies=4, layers=1, layer_oct=0.0, cents=7, width=0.8, level=1.0,
                glide_ms=60, cutoff_hz=350, resonance=1.8, filter_env_oct=3.5,
                amp_env='8,1,400,0.8,300,0', filter_env='0,1,600,0.35,400,0',
                vibrato_hz=5.2, vibrato_oct=0.004, drive=0, eq='0,0,0',
                echo_div=0.75, echo='0.25,,600,0.4,0.3', reverb='0.2,0.7,0.5'),
    # Colyn: big supersaw, 8 copies over +/-18 cents plus an octave up, bright,
    # fast filter envelope, a little soft-clip drive, dotted-8th echo.
    'hook': dict(voice='unison', copies=8, layers=2, layer_oct=1.0, cents=18, width=1.0, level=0.9,
                 glide_ms=30, cutoff_hz=700, resonance=1.0, filter_env_oct=3.0,
                 amp_env='3,1,250,0.85,200,0', filter_env='0,1,250,0.5,250,0',
                 vibrato_hz=5.5, vibrato_oct=0.003, drive=2.0, eq='0,0,0',
                 echo_div=0.75, echo='0.3,,600,0.45,0.2', reverb='0.25,0.8,0.4'),
    # Einmusik "Sirens" (the lead from 1:38): a near-sine whistle that warbles and
    # turns gritty when hit hard. Mono at the source; echo and reverb give the width.
    'sirens': dict(voice='pair', level=1.0, glide_ms=0, cutoff_hz=500, resonance=0.7,
                   filter_env_oct=0.5, amp_env='8,1,220,0.45,150,0', filter_env='0,1,200,0.3,150,0',
                   detune_lfo_hz=2.5, detune_cents=35, drive=0.6, drive_vel=3.0, eq='4,3,3',
                   echo_div=0.75, echo='0.35,,600,0.5,0.4', reverb='0.3,0.85,0.5'),
}

# ---- CV in ----
# CV1 (amyboard.cv_in channel 0, AMY 'ext0') sweeps the pad filter cutoff, exponentially.
CV_FILTER_CENTER_V = 2.5      # at this voltage the cutoff is the pad's cutoff_hz (0-5 V source)
CV_FILTER_OCT_PER_VOLT = 0.8  # 0-5 V spans 4 octaves: 2 below to 2 above cutoff_hz
# The old CV gate/pitch lead trigger also listened to CV1, so it is off while CV1 drives the filter.
# It plays synth 2 only, i.e. just the left side of a 'unison' lead: extend it before turning it on.
CV_LEAD_GATE = False          # True: CV1 = lead gate, CV2 = lead pitch (1V/oct)
# ---- Program changes ----
# Numbered from 1: PC 1 on ch 1 picks PAD_BANK[0], PC 2 the next; ch 2 picks from LEAD_BANK.
# PC 0, or a number past the end of a bank, keeps the sound that's playing.
# The firmware loads one of AMY's own presets on every PC; the sketch rebuilds ours over it.
PAD_BANK = ('glow', 'abyss', 'dub', 'pluck', 'organ')
LEAD_BANK = ('saw', 'hook', 'sirens')
PAD_CHANNEL, LEAD_CHANNEL = 1, 2
FIRST_PROGRAM = 1         # the program number that picks a bank's first sound

# ---- Expression CCs (from the OXI on ch 1 or 2) ----
# The same CC does the same job on every patch, and a program change keeps where it was left.
# Until a CC arrives, every patch plays as designed.
CC_BRIGHTNESS = 74        # lead filter cutoff: 0 = BRIGHTNESS_OCT down, 64 = as designed, 127 = BRIGHTNESS_OCT up
CC_ECHO_THROW = 75        # lead echo level and feedback rise together: 0 = the patch's echo, 127 = a dub throw
CC_MOVEMENT = 76          # pad filter and pan drift: 0 = still, 64 = as designed, 127 = MOVEMENT_MAX times as deep
CC_GRIT = 77              # lead bus soft-clip drive: 0 = SOFT_CLIP_DRIVE (clean), 127 = GRIT_MAX_DRIVE (dirty)
EXPRESSION_CCS = (CC_BRIGHTNESS, CC_ECHO_THROW, CC_MOVEMENT, CC_GRIT)
BRIGHTNESS_OCT = 2.0      # octaves either side of each lead's own cutoff
THROW_ECHO_LEVEL = 0.7    # echo level at CC 75 = 127
THROW_ECHO_FEEDBACK = 0.75  # echo feedback at CC 75 = 127: a long tail that still dies away
MOVEMENT_MAX = 2.0        # drift depth at CC 76 = 127, relative to the patch
GRIT_MAX_DRIVE = 6.0      # lead bus clipper drive at CC 77 = 127: heavy saturation
GRIT_REFERENCE_LEVEL = 0.4  # typical lead level into the clipper; the lead bus is turned down by the
                            # clipper's extra gain at this level, so grit adds dirt, not loudness (+/-2 dB in the sim)

# ---- Front panel (ui.py: 128x128 OLED + push encoder; optional) ----
LED_LEVEL = 0.5           # encoder LED brightness, 0-1: scales every color it shows (1 = full, bright through the panel)
PANEL_PERIOD_MS = 66      # the panel and the clock check run on a timer this often (~15 a second)
PANEL_TIMER = 0           # hardware timer id; a restarted sketch re-inits it, replacing the old callback
PANEL_MAX_FAILS = 8       # the panel switches off after this many errors in a row
# AMY's CPU failsafe (load at 0.98 for 250 ms) cuts every note, wipes every osc and plays four
# falling warning tones (~0.7 s). The firmware's handler then stops the sketch, leaving the
# board silent; the sketch takes the handler over and rebuilds the same sounds (2026-12-10).
REBUILD_AFTER_MS = 1000   # ms after a failsafe before the rebuild: after the warning tones
PANEL_REDRAW_TICKS = 4    # redraw for meters at most every this many timer calls
TEMPO_FIT_CALLS = 4       # fit the tempo every this many timer calls (~4 a second)
VERSION = 'V0.37'

ZERO_VOLT_NOTE = 48

OSC_L, OSC_R, OSC_LFO, OSC_LFO2 = 0, 1, 2, 3
# The 'pair' lead voice is a chain: AMY renders it from the bottom up, so the two saws
# sum, PAIR_A's filter shapes the sum, and the silent head applies the amp envelope
# and then the soft-clip to the whole voice.
PAIR_HEAD, PAIR_A, PAIR_B, PAIR_LFO = 0, 1, 2, 3
PAIR_RELEASE_MS = 150     # each saw's own gate release; the head's envelope does the shaping
PAD_SYNTH, LEAD_SYNTH = 1, 2
PAD_BUS, LEAD_BUS = 0, 1

# ---- CPU: how the work is spread over the board's two cores ----
# AMY renders a voice's oscs on one of two cores, picked by its voice number (odd and even),
# then runs every bus effect on one core after both finish. A held lead on top of a full pad
# chord loaded one core with half the pad plus the whole lead and tripped the overload
# failsafe (board, 2026-12-09: 6-note Abyss + Hook went past 0.98). So a 'unison' lead is two
# synths, one per stereo side, allocated back to back so their voice numbers differ: each core
# carries half the lead (same test: 0.91). Synth 2 keeps MIDI ch 2 and forwards every note to
# LEAD_R_SYNTH through an AMY note map, so both sides start in the same block; the sim renders
# the split lead sample for sample like the one-synth lead (docs/amy-notes.md). AMY's own
# sustain pedal and all-notes-off on ch 2 are forwarded the same way.
LEAD_R_SYNTH = 18         # the lead's right side; above 16, so no MIDI channel reaches it directly
LEAD_SAW, LEAD_VIBRATO = 0, 1   # osc layout of each lead side: its saw unison osc and its vibrato LFO
FIRMWARE_DRUM_SYNTH = 10  # the firmware's GM drum kit on ch 10: freed at boot, we don't play it (2026-12-09)
MIDI_PEDAL, MIDI_ALL_NOTES_OFF = 64, 123   # the CCs AMY acts on by itself (docs/amy-notes.md)


# ---- Builders: sound dict -> list of amy.send() keyword dicts ----

def unison_grid(copies, cents):
    """Split `copies` detuned copies over +/-`cents` between the L and R oscs.

    Returns (n_left, n_right, spacing, left_offset, right_offset), spacing and
    offsets in octaves. Each side steps by 2 grid units, and R starts one grid
    unit above L, so the two sides interleave across the whole spread.
    """
    d = cents / 1200.0
    grid = 2 * d / (copies - 1) if copies > 1 else 0
    return (copies + 1) // 2, copies // 2, 2 * grid, -d, -d + grid


def stereo_unison(synth, copies, cents, width, level, vel_sens, layers=1, layer_oct=0.0, chord=None, **params):
    """Messages for oscs 0 (left) and 1 (right) of every voice as an interleaved unison pair.

    `copies` is per layer. With layers=2 each osc also carries a second group of
    the same detune spread, transposed by `layer_oct` octaves (AMY unison groups).
    `chord` (up to 3 semitone offsets) instead adds one group per chord tone.
    """
    n_left, n_right, spacing, left_offset, right_offset = unison_grid(copies, cents)
    if chord:
        groups, intervals = 1 + len(chord), [s / 12.0 for s in chord]
    else:
        groups, intervals = layers, [layer_oct]
    messages = []
    for osc, pan, n, offset in ((OSC_L, 0.5 - width / 2, n_left, left_offset),
                                (OSC_R, 0.5 + width / 2, n_right, right_offset)):
        m = dict(synth=synth, osc=osc, wave=amy.SAW_DOWN, pan=pan,
                 unison=[n * groups, spacing, offset, 1, groups] + intervals,
                 amp={'const': level, 'vel': vel_sens})
        m.update(params)
        messages.append(m)
    return messages


def cutoff_at_zero_volts(cutoff_hz):
    """The filter const that puts the cutoff at `cutoff_hz` when CV1 sits at CV_FILTER_CENTER_V."""
    return cutoff_hz / 2 ** (CV_FILTER_OCT_PER_VOLT * CV_FILTER_CENTER_V)


def drift_hz(tempo_bpm):
    """The pad drift rate: one cycle per DRIFT_BARS bars of 4 beats."""
    return tempo_bpm / 60.0 / (4 * DRIFT_BARS)


def pad_messages(p, tempo_bpm=TEMPO_BPM):
    """Rebuild the pad synth from sound dict `p` (its 'voice' picks the builder), then set its bus effects."""
    if p['voice'] == 'chord':
        return chord_pad_messages(p, tempo_bpm)
    return drift_pad_messages(p, tempo_bpm)


def drift_pad_messages(p, tempo_bpm=TEMPO_BPM):
    """The 'unison' pad voice: the stereo pair with filter and pan drift. Its bus echo is off."""
    s = PAD_SYNTH
    messages = [
        dict(synth=s, num_voices=0),
        dict(synth=s, num_voices=PAD_VOICES, oscs_per_voice=4, bus=PAD_BUS),
        dict(synth=s, osc=OSC_LFO, wave=amy.SINE, freq=drift_hz(tempo_bpm), amp=1),
        dict(synth=s, osc=OSC_LFO2, wave=amy.SINE, freq=drift_hz(tempo_bpm), amp=1, phase=PAN_DRIFT_PHASE),
    ]
    messages += stereo_unison(
        s, p['copies'], p['cents'], p['width'], OSC_AMP, PAD_VEL_SENS,
        layers=p['layers'], layer_oct=p['layer_oct'],
        bp0='%d,1,%d,%s,%d,0' % (p['attack_ms'], PAD_DECAY_MS, PAD_SUSTAIN, p['release_ms']),
        bp1='%d,1,%d,%.2f,%d,0' % (p['attack_ms'] * 2, PAD_FILTER_DECAY_MS,
                                   p['filter_sustain'], p['release_ms']),
        filter_type=amy.FILTER_LPF24, resonance=p['resonance'],
        mod_source=[OSC_LFO, OSC_LFO2])
    # Opposite LFO polarity on each side: the filter drift and the pan drift both
    # move the two halves of the cluster against each other.
    for osc, sign in ((OSC_L, 1), (OSC_R, -1)):
        messages.append(dict(synth=s, osc=osc, filter_freq={
            'const': cutoff_at_zero_volts(p['cutoff_hz']), 'note': FILTER_KEY_TRACK,
            'eg1': p['filter_env_oct'], 'mod0': sign * p['lfo_oct'],
            'ext0': CV_FILTER_OCT_PER_VOLT}))
        messages.append(dict(synth=s, osc=osc, pan={
            'const': 0.5 - sign * p['width'] / 2, 'mod1': sign * p['pan_lfo_depth']}))
    messages += [
        dict(synth=s, synth_level=p['level']),
        dict(bus=PAD_BUS, chorus=p['chorus']),
        dict(bus=PAD_BUS, reverb=p['reverb']),
        dict(bus=PAD_BUS, eq=p['eq']),
        dict(bus=PAD_BUS, echo='0'),
    ]
    return messages


def echo_ms(echo_div, tempo_bpm):
    """Echo time in ms for `echo_div` beats (0.75 = dotted 8th) at `tempo_bpm`."""
    return int(60000 / tempo_bpm * echo_div)


def echo_wire(echo, ms):
    """Fill the time into a 'level,,max_ms,feedback,filter' echo string (at most max_ms)."""
    level, _, max_ms, feedback, filt = echo.split(',')
    return '%s,%d,%s,%s,%s' % (level, min(ms, int(max_ms)), max_ms, feedback, filt)


def echo_time_wire(echo, echo_div, tempo_bpm):
    """An echo string that changes only the time (blank fields are left as they are)."""
    max_ms = int(echo.split(',')[2])
    return ',%d,,,' % min(echo_ms(echo_div, tempo_bpm), max_ms)


def lead_messages(p, tempo_bpm=TEMPO_BPM):
    """Rebuild the lead synth from sound dict `p`, then set its bus effects."""
    if p['voice'] == 'pair':
        messages = pair_voice_messages(p)
    else:
        messages = unison_lead_voice_messages(p)
    for s in lead_synths(p):
        messages.append(dict(synth=s, portamento=p['glide_ms']))
        messages.append(dict(synth=s, synth_level=p['level']))
    messages += [
        dict(bus=LEAD_BUS, chorus='0'),
        dict(bus=LEAD_BUS, echo=echo_wire(p['echo'], echo_ms(p['echo_div'], tempo_bpm))),
        dict(bus=LEAD_BUS, reverb=p['reverb']),
        dict(bus=LEAD_BUS, eq=p['eq']),
    ]
    return messages


def pair_voice_messages(p):
    """The 'pair' lead voice: LFO-detuned saws -> LPF24 on the sum -> amp envelope -> velocity soft-clip."""
    s = LEAD_SYNTH
    d = p['detune_cents'] / 1200.0
    saw = dict(synth=s, wave=amy.SAW_DOWN, amp={'const': OSC_AMP, 'vel': 0},
               bp0='0,1,0,1,%d,0' % PAIR_RELEASE_MS, mod_source=PAIR_LFO)
    a = dict(saw, osc=PAIR_A, chained_osc=PAIR_B, freq={'mod0': d},
             filter_type=amy.FILTER_LPF24, resonance=p['resonance'], bp1=p['filter_env'],
             filter_freq={'const': p['cutoff_hz'], 'note': FILTER_KEY_TRACK, 'eg1': p['filter_env_oct']})
    b = dict(saw, osc=PAIR_B, freq={'mod0': -d})
    return [
        dict(synth=s, num_voices=0),
        dict(synth=LEAD_R_SYNTH, num_voices=0),     # a chain is mono: no right side (and no note map)
        dict(synth=s, num_voices=1, oscs_per_voice=4, bus=LEAD_BUS),
        dict(synth=s, osc=PAIR_LFO, wave=amy.SINE, freq=p['detune_lfo_hz'], amp=1),
        dict(synth=s, osc=PAIR_HEAD, wave=amy.SILENT, chained_osc=PAIR_A, pan=0.5, bp0=p['amp_env'],
             amp={'const': 1, 'vel': LEAD_VEL_SENS},
             dist_clip=1, dist_drive={'const': p['drive'], 'vel': p['drive_vel']}),
        a, b,
    ]


def lead_synths(p):
    """The synths lead sound `p` plays on: both sides of a 'unison' lead, or synth 2 alone."""
    return (LEAD_SYNTH,) if p['voice'] == 'pair' else (LEAD_SYNTH, LEAD_R_SYNTH)


def unison_lead_voice_messages(p):
    """The 'unison' lead voice: the stereo unison pair, with vibrato and optional drive.

    Each side is its own one-voice synth (LEAD_SYNTH left, LEAD_R_SYNTH right) with a saw
    unison osc and a vibrato LFO, so the two sides render on different cores. Both are
    freed before either is built, so they take neighboring voice numbers. Then synth 2's
    note map plays every ch 2 note on both.
    """
    sides = (LEAD_SYNTH, LEAD_R_SYNTH)
    messages = [dict(synth=s, num_voices=0) for s in sides]
    messages += [dict(synth=s, num_voices=1, oscs_per_voice=2, bus=LEAD_BUS) for s in sides]
    messages += [dict(synth=s, osc=LEAD_VIBRATO, wave=amy.SINE, freq=p['vibrato_hz'], amp=1) for s in sides]
    drive = {}
    if p['drive']:
        drive = dict(dist_clip=1, dist_drive=p['drive'])
    pair = stereo_unison(
        LEAD_SYNTH, p['copies'], p['cents'], p['width'], OSC_AMP, LEAD_VEL_SENS,
        layers=p['layers'], layer_oct=p['layer_oct'],
        bp0=p['amp_env'], bp1=p['filter_env'],
        filter_type=amy.FILTER_LPF24, resonance=p['resonance'],
        filter_freq={'const': p['cutoff_hz'], 'note': FILTER_KEY_TRACK, 'eg1': p['filter_env_oct']},
        freq={'mod0': p['vibrato_oct']}, mod_source=LEAD_VIBRATO, **drive)
    for side, m in zip(sides, pair):
        m['synth'], m['osc'] = side, LEAD_SAW
        messages.append(m)
    return messages + lead_link_messages()


def lead_link_messages():
    """Synth 2's MIDI maps that make ch 2 play both lead sides: every note, and the two CCs
    AMY acts on by itself (sustain pedal, all notes off). Freeing synth 2 clears them."""
    r = LEAD_R_SYNTH
    both = 'i%dn%%nl%%vZi%dn%%nl%%v' % (LEAD_SYNTH, r)    # %n note, %v velocity 0-1
    return [
        dict(synth=LEAD_SYNTH, midi_note_cmd='-1,0,0,1,0,' + both),
        dict(synth=LEAD_SYNTH, midi_cc='%d,0,0,127,0,i%dip%%V' % (MIDI_PEDAL, r)),   # %V = the CC value
        dict(synth=LEAD_SYNTH, midi_cc='%d,0,0,1,0,i%dn0l0' % (MIDI_ALL_NOTES_OFF, r)),  # note 0 vel 0 = all off
    ]


def cleanup_messages():
    """Free what the firmware sets up at every (re)start that our patches don't use: its GM
    drum kit on ch 10 (one voice, 38 oscs). With no synth on ch 10, AMY stops listening to
    that channel (notes and PCs). The firmware's default synth on ch 1 (and its CC map) is
    replaced by the pad's own rebuild. Safe if the drum synth is already gone."""
    return [dict(synth=FIRMWARE_DRUM_SYNTH, num_voices=0)]


def chord_pad_messages(p, tempo_bpm=TEMPO_BPM):
    """The 'chord' pad voice: each voice a whole chord on the stereo pair. CV1 sweeps its cutoff like any pad."""
    s = PAD_SYNTH
    messages = [
        dict(synth=s, num_voices=0),
        dict(synth=s, num_voices=CHORD_VOICES, oscs_per_voice=2, bus=PAD_BUS),
    ]
    messages += stereo_unison(
        s, p['copies'], p['cents'], p['width'], OSC_AMP, CHORD_VEL_SENS, chord=p['chord'],
        bp0=p['amp_env'], bp1=p['filter_env'],
        filter_type=amy.FILTER_LPF24, resonance=p['resonance'],
        filter_freq={'const': cutoff_at_zero_volts(p['cutoff_hz']), 'note': FILTER_KEY_TRACK,
                     'eg1': p['filter_env_oct'], 'ext0': CV_FILTER_OCT_PER_VOLT})
    for side, wave in zip(messages[-2:], p['waves']):
        side['wave'] = wave
        if wave == amy.PULSE:
            side['duty'] = p['duty']
    messages += [
        dict(synth=s, synth_level=p['level']),
        dict(bus=PAD_BUS, chorus=p['chorus']),
        dict(bus=PAD_BUS, echo=echo_wire(p['echo'], echo_ms(p['echo_div'], tempo_bpm))),
        dict(bus=PAD_BUS, reverb=p['reverb']),
        dict(bus=PAD_BUS, eq=p['eq']),
    ]
    return messages


def tempo_messages(tempo_bpm, playing):
    """Retime what follows the clock, in place: the lead echo, and the pad's drift (or Dub's echo)."""
    pad, lead = PADS[playing['pad']], LEADS[playing['lead']]
    if pad['voice'] == 'chord':
        messages = [dict(bus=PAD_BUS, echo=echo_time_wire(pad['echo'], pad['echo_div'], tempo_bpm))]
    else:
        messages = [
            dict(synth=PAD_SYNTH, osc=OSC_LFO, freq=drift_hz(tempo_bpm)),
            dict(synth=PAD_SYNTH, osc=OSC_LFO2, freq=drift_hz(tempo_bpm)),
        ]
    messages.append(dict(bus=LEAD_BUS, echo=echo_time_wire(lead['echo'], lead['echo_div'], tempo_bpm)))
    return messages


def output_messages(volume=OUTPUT_VOLUME, drive=SOFT_CLIP_DRIVE):
    """Each bus: the soft-clipper (off when drive is 0), then its mixdown volume."""
    messages = []
    for bus in (PAD_BUS, LEAD_BUS):
        if drive:
            messages.append(dict(bus=bus, dist_clip=1, dist_drive=drive, dist_mix=1))
        else:
            messages.append(dict(bus=bus, dist_clip=0))
        messages.append(dict(bus=bus, volume=volume))
    return messages


def cv_messages(lead_gate=CV_LEAD_GATE):
    messages = [dict(cv_trigger='0')]   # clear any triggers on CV1
    if lead_gate:
        offset = (ZERO_VOLT_NOTE - 69) / 12.0
        messages.append(dict(cv_trigger='0,2.5,1.0,1,1.0,%.4f,i2l1n%%v' % offset))
        messages.append(dict(cv_trigger='0,1.0,2.5,i2l0'))
    return messages


def program_change(channel, program, playing, tempo_bpm=TEMPO_BPM):
    """Program `program` (0-127) on `channel` (1-16). `playing` is {'pad': .., 'lead': ..}.

    Returns (playing, messages): the sounds now selected, and the messages that
    rebuild that part (synth and bus effects) over the preset AMY has just loaded.
    Channels we don't play return no messages.
    """
    slot = program - FIRST_PROGRAM
    if channel == PAD_CHANNEL:
        if 0 <= slot < len(PAD_BANK):
            playing = dict(playing)
            playing['pad'] = PAD_BANK[slot]
        return playing, pad_messages(PADS[playing['pad']], tempo_bpm)
    if channel == LEAD_CHANNEL:
        if 0 <= slot < len(LEAD_BANK):
            playing = dict(playing)
            playing['lead'] = LEAD_BANK[slot]
        return playing, lead_messages(LEADS[playing['lead']], tempo_bpm)
    return playing, []


def soft_clip(v):
    """AMY's bus soft-clip curve: v - v^3/3, flat at 2/3 from v = 1."""
    v = min(v, 1.0)
    return v - v * v * v / 3


def centered(value):
    """CC value 0..127 -> -1..1, with 64 at 0."""
    return (value - 64) / 64.0 if value < 64 else (value - 64) / 63.0


def lead_filter_oscs(p):
    """The (synth, osc) pairs that carry the lead's filter: each side's saw, or the pair voice's saw A."""
    if p['voice'] == 'pair':
        return ((LEAD_SYNTH, PAIR_A),)
    return ((LEAD_SYNTH, LEAD_SAW), (LEAD_R_SYNTH, LEAD_SAW))


def throw_echo(lead, value):
    """(level, feedback) of the lead echo at echo-throw CC value `value`."""
    level, _, _, feedback, _ = lead['echo'].split(',')
    t = value / 127.0
    return (float(level) + t * (THROW_ECHO_LEVEL - float(level)),
            float(feedback) + t * (THROW_ECHO_FEEDBACK - float(feedback)))


def movement_depth(value):
    """Pad drift depth relative to the patch at movement CC value `value`: 0, 1 at 64, MOVEMENT_MAX at 127."""
    return value / 64.0 if value <= 64 else 1 + centered(value) * (MOVEMENT_MAX - 1)


def grit_drive(value):
    """Lead bus clipper drive at grit CC value `value`."""
    return SOFT_CLIP_DRIVE + value / 127.0 * (GRIT_MAX_DRIVE - SOFT_CLIP_DRIVE)


def cc_messages(cc, value, playing):
    """Messages that set expression CC `cc` to `value` (0-127) on the sounds in `playing`."""
    pad, lead = PADS[playing['pad']], LEADS[playing['lead']]
    if cc == CC_BRIGHTNESS:
        cutoff = lead['cutoff_hz'] * 2 ** (BRIGHTNESS_OCT * centered(value))
        return [dict(synth=synth, osc=osc, filter_freq={'const': cutoff})
                for synth, osc in lead_filter_oscs(lead)]
    if cc == CC_ECHO_THROW:
        return [dict(bus=LEAD_BUS, echo='%.3f,,,%.3f,' % throw_echo(lead, value))]
    if cc == CC_MOVEMENT:
        if pad['voice'] == 'chord':
            return []     # a chord pad has no drift to move
        depth = movement_depth(value)
        messages = []
        for osc, sign in ((OSC_L, 1), (OSC_R, -1)):
            messages.append(dict(synth=PAD_SYNTH, osc=osc, filter_freq={'mod0': sign * pad['lfo_oct'] * depth}))
            messages.append(dict(synth=PAD_SYNTH, osc=osc, pan={'mod1': sign * pad['pan_lfo_depth'] * depth}))
        return messages
    if cc == CC_GRIT and SOFT_CLIP_DRIVE:
        drive = grit_drive(value)
        makeup = (soft_clip(SOFT_CLIP_DRIVE * GRIT_REFERENCE_LEVEL)
                  / soft_clip(drive * GRIT_REFERENCE_LEVEL))
        return [dict(bus=LEAD_BUS, dist_drive=drive), dict(bus=LEAD_BUS, volume=OUTPUT_VOLUME * makeup)]
    return []


def expression_messages(ccs, playing):
    """Re-apply every CC received so far ({cc: value}), e.g. after a program change."""
    messages = []
    for cc in sorted(ccs):
        messages += cc_messages(cc, ccs[cc], playing)
    return messages


def boot_messages(pad=PAD_SOUND, lead=LEAD_SOUND, tempo_bpm=TEMPO_BPM):
    """Everything boot sends, in order: free the firmware's leftovers, build the synths, then
    the bus clippers and volumes, then CV."""
    return (cleanup_messages() + pad_messages(PADS[pad], tempo_bpm) + lead_messages(LEADS[lead], tempo_bpm)
            + output_messages() + cv_messages())


# ---- Talking to AMY ----

def send_all(messages):
    for m in messages:
        amy.send(**m)


playing = {'pad': PAD_SOUND, 'lead': LEAD_SOUND}


ccs = {}   # expression CC -> last value received


held = {PAD_CHANNEL: set(), LEAD_CHANNEL: set()}   # notes down on each part, for the panel
tempo = [TEMPO_BPM]       # the tempo the sounds are timed to now
clock_source = ['int']    # 'ext' while MIDI clock drives the sequencer, 'int' on its own
clock_ticks = array.array('i', bytes(4 * TEMPO_RING))   # the samples: tick count...
clock_ms = array.array('i', bytes(4 * TEMPO_RING))      # ...and when it was read
# head (next slot), samples in the current fit, last tick, stopped since the last sample (0/1),
# off-line run length, its side (+1/-1), fresh fit (0/1: show it as soon as it spans TEMPO_FIRST_MS)
clock_state = [0, 0, -1, 0, 0, 0, 1]
# the last fit's line: the time (ms) and tick of its middle, and its slope as BPM x10 (0: none)
clock_line = [0, 0, 0]
last_tick = [0, 0]        # the sequencer tick loop() last saw (the panel's beat), and when (ms)
last_midi_ms = [0]
lead_note_ms = [-10 ** 9]   # when the last lead note started


def now_ms():
    try:
        return time.ticks_ms()
    except AttributeError:     # desktop Python
        return int(time.time() * 1000)


def track_notes(kind, channel, message):
    notes = held.get(channel)
    if notes is None or len(message) < 3:
        return
    if kind == 0x90 and message[2]:
        notes.add(message[1])
        if channel == LEAD_CHANNEL:
            lead_note_ms[0] = now_ms()    # the panel's creature hops
    elif kind in (0x80, 0x90):
        notes.discard(message[1])
    elif kind == 0xB0 and message[1] in (120, 123):
        notes.clear()


def switch_part(channel, program):
    """Program `program` on `channel`, with the CCs re-applied: from a PC or the panel."""
    global playing
    playing, messages = program_change(channel, program, playing, tempo[0])
    if messages:
        messages += expression_messages(ccs, playing)
        held[channel].clear()     # a rebuild cuts the notes that were sounding
    send_all(messages)


def set_cc(cc, value):
    ccs[cc] = value
    send_all(cc_messages(cc, value, playing))


def on_midi(message):
    """midi.add_callback handler: program changes switch sounds; expression CCs move them."""
    if len(message) < 2:
        return
    kind, channel = message[0] & 0xF0, (message[0] & 0x0F) + 1
    last_midi_ms[0] = now_ms()
    try:
        track_notes(kind, channel, message)
        if kind == 0xC0:
            switch_part(channel, message[1])
        elif (kind == 0xB0 and len(message) > 2 and message[1] in EXPRESSION_CCS
              and channel in (PAD_CHANNEL, LEAD_CHANNEL)):
            set_cc(message[1], message[2])
    except Exception as e:   # bad MIDI must never take the sketch down on stage
        print('MIDI handling failed:', e)


def clock_sample(tick, ms):
    """Every timer call: add the sequencer's tick count and the time it was read to the fit.
    A stopped sequencer adds nothing; when it moves again, or Start sends the count back, the
    fit starts over. Samples that leave the fitted line (TEMPO_JUMP_TICKS, TEMPO_JUMP_RUN)
    mean the tempo jumped: the fit starts again from them."""
    st = clock_state
    if tick == st[2]:
        st[3] = 1                             # stopped (or not ticking yet)
        return
    if tick < st[2] or st[3]:
        st[1] = 0                             # Start, or moving again after a stop: a new fit
        st[4] = 0
        st[6] = 1
        clock_line[2] = 0
    st[3] = 0
    st[2] = tick
    i = st[0]
    clock_ticks[i] = tick
    clock_ms[i] = ms & MS_MASK
    st[0] = (i + 1) % TEMPO_RING
    if st[1] < TEMPO_RING:
        st[1] += 1
    est10 = clock_line[2]
    if not est10:
        return
    off = (tick - clock_line[1]) - ((ms - clock_line[0]) & MS_MASK) * est10 * SEQ_TICKS_PER_BEAT // 600000
    side = 1 if off > TEMPO_JUMP_TICKS else -1 if off < -TEMPO_JUMP_TICKS else 0
    if side and side == st[5]:
        st[4] += 1
    else:
        st[4] = 1 if side else 0
    st[5] = side
    if st[4] >= TEMPO_JUMP_RUN:               # the tempo jumped: refit from the samples off the line
        st[1] = TEMPO_JUMP_RUN
        st[4] = 0
        st[6] = 1
        clock_line[2] = 0


def clock_fit():
    """The tempo as BPM x10 from a least-squares line through the samples of the last
    TEMPO_WINDOW_MS, or 0 when there's too little to go on. Also judges the clock source."""
    st = clock_state
    n = st[1]
    if n < 3:
        return 0
    last = (st[0] - 1) % TEMPO_RING
    t_end = clock_ms[last]
    i = last
    m = 0
    while m < n and (t_end - clock_ms[i]) & MS_MASK <= TEMPO_WINDOW_MS:
        m += 1
        i = (i - 1) % TEMPO_RING
    first = (i + 1) % TEMPO_RING
    span = (t_end - clock_ms[first]) & MS_MASK
    if m < 3 or (st[6] and span < TEMPO_FIRST_MS):
        return 0
    t0, k0 = clock_ms[first], clock_ticks[first]
    sx = sy = sxx = sxy = flips = 0
    i = first
    odd = k0 & 1
    for _ in range(m):
        x = (clock_ms[i] - t0) & MS_MASK
        y = clock_ticks[i] - k0
        sx += x
        sy += y
        sxx += x * x
        sxy += x * y
        if (clock_ticks[i] & 1) != odd:
            flips += 1
            odd ^= 1
        i = (i + 1) % TEMPO_RING
    den = m * sxx - sx * sx
    if den <= 0:
        return 0
    # ticks per ms = num / den; BPM = that x 60000 / 48 = x 1250; x10 for tenths
    est10 = ((m * sxy - sx * sy) * 12500 + den // 2) // den
    clock_line[0] = (t0 + sx // m) & MS_MASK
    clock_line[1] = k0 + sy // m
    clock_line[2] = est10
    if m >= SOURCE_MIN_SAMPLES:
        if flips <= EXT_PARITY_FLIPS:
            clock_source[0] = 'ext'
        elif flips * 4 >= m:
            clock_source[0] = 'int'
    return est10


def follow_tempo_fit():
    """Every TEMPO_FIT_CALLS timer calls: show and use the fitted tempo. A fresh fit is taken
    as it is; after that the tempo moves only once the fit is TEMPO_HYSTERESIS_X10 away."""
    est10 = clock_fit()
    if not est10:
        return
    if clock_state[4] and not clock_state[6]:
        return       # samples are leaving the line: maybe a jump, so no small step toward it first
    if clock_state[6] or abs(est10 - tempo[0] * 10) >= TEMPO_HYSTERESIS_X10:
        clock_state[6] = 0
        follow_tempo(((est10 + 5) // 10, clock_source[0]))


def follow_tempo(reading):
    """Retime the sounds to a (bpm, source) reading within TEMPO_RANGE."""
    bpm, source = reading
    clock_source[0] = source
    if TEMPO_RANGE[0] <= bpm <= TEMPO_RANGE[1] and bpm != tempo[0]:
        tempo[0] = bpm
        send_all(tempo_messages(bpm, playing))


def follow_clock():
    """Start at TEMPO_BPM, then follow the OXI's MIDI clock (tempo, start and stop)."""
    try:
        import tulip
        tulip.seq_bpm(TEMPO_BPM)
        tulip.external_midi_sync(1 if CLOCK_FOLLOW else 0)
    except Exception as e:   # no clock: the sounds stay timed to TEMPO_BPM
        print('MIDI clock unavailable:', e)


def listen_for_program_changes():
    """Register on_midi, replacing the one an earlier run of the sketch left behind."""
    try:
        for fn in list(midi.MIDI_CALLBACKS):
            if getattr(fn, '__name__', '') == on_midi.__name__:
                midi.remove_callback(fn)
        midi.add_callback(on_midi)
    except Exception as e:   # no MIDI is better than no sound
        print('program changes unavailable:', e)


# ---- Front panel glue ----
# The timer calls service() ~15 times a second. MicroPython stops everything for ~300 ms to
# collect garbage when its heap fills, and while it does on_midi can't take a program change
# or a CC. So the panel's calls allocate as little as they can: panel_state() fills one dict
# in place, the redraw check compares a reused list, and values the sounds decide are worked
# out again only when the sounds, the tempo or a CC change. collect_garbage() then chooses
# when the collections come (see there).

class PanelRig:
    """The panel's hardware and bookkeeping. Every hardware call is guarded: a fault turns
    that piece off and the sketch plays on."""

    def __init__(self, display, encoder, now):
        self.fb = display
        # draw straight onto the display's framebuf (it has blit, which the sprites need);
        # display.show() then pushes it out on the background I2C task
        raw = getattr(display, '_fb', None)
        self.canvas = raw if raw is not None else display
        # the SSD1327 driver under amyboard.display: show_strips() sends it only the strips
        # that changed (the firmware's show() sends one band from the top change to the bottom)
        hw = getattr(display, '_hw', None)
        self.strips = hw if hw is not None and hasattr(hw, '_shadow') else None
        self.enc = encoder
        self.panel = ui.Panel(PAD_BANK, LEAD_BANK, now)
        self.pos = encoder.read(0) if encoder else 0
        self.calls = 0
        # what the screen showed last (screen_look, then the panel's signature), to skip
        # identical redraws; two lists, swapped after a redraw, so a call builds none
        self.look = [None] * LOOK_SIZE
        self.shown = [None] * LOOK_SIZE
        self.splash_until = now + ui.SPLASH_MS   # the boot screen stays up this long
        self.led_raw = None        # the panel's last LED color, and that scaled by LED_LEVEL
        self.led_scaled = None
        self.led_rgb = None        # what the LED was last set to
        # every sprite the panel will want, made a few per call from boot (PANEL_WARM_MS)
        self.warm = ui.warm_jobs(PAD_BANK, LEAD_BANK, VERSION) if display is not None else []
        self.warm_next = 0
        self.warm_ms = 0           # how long the warm-up took, in ms of timer calls (bench/panel_board.py)
        self.warm_calls = 0

    def service(self, tick, now):
        """One timer call: read the knob, act, redraw if anything visible changed."""
        actions = None
        state = panel_read(now)
        if self.enc:
            try:
                pos = self.enc.read(0)
                delta, self.pos = pos - self.pos, pos
                if delta:
                    actions = self.panel.turn(delta, state, now)
                self.enc.poll_button_events()
                event = self.enc.button_event()
                while event:
                    if event[1] == amyboard.PRESS:
                        done = self.panel.press(state, now)
                    elif event[1] == amyboard.HELD:
                        done = self.panel.hold(state, now)
                    else:
                        done = None
                    if done:
                        actions = done if actions is None else actions + done
                    event = self.enc.button_event()
            except Exception as e:
                print('encoder off:', e)
                self.enc = None
        if actions:
            for action in actions:
                do_panel_action(action)
            state = panel_read(now)
        self.calls += 1
        self.panel.tick(now)
        drew = False
        if self.fb and now >= self.splash_until:
            # mid-hop the creature redraws every other call; otherwise every few calls. While an
            # edit is open only the knob redraws: no animation, MIDI light or tempo, so dialling
            # in a value is snappy (2026-12-10)
            due = self.calls % (2 if self.panel.animating(state, now) else PANEL_REDRAW_TICKS) == 0
            if self.panel.dirty or (due and not self.panel.editing):
                panel_read_screen(tick)
                look = self.look
                screen_look(state, look, self.panel.page == 'info')
                self.panel.signature_into(state, now, look, SCREEN_LOOK_SIZE)
                if self.panel.dirty or look != self.shown:
                    try:
                        self.panel.draw(self.canvas, state, now)
                        if self.strips is not None:
                            show_strips(self.fb, self.strips)
                        else:
                            self.fb.show()
                        self.look, self.shown = self.shown, look
                        drew = True
                    except Exception as e:
                        print('display off:', e)
                        self.fb = None
        if self.enc and self.enc.leds:
            rgb = self.panel.led(state, now)
            if rgb is not self.led_raw:
                self.led_raw = rgb
                self.led_scaled = (int(rgb[0] * LED_LEVEL), int(rgb[1] * LED_LEVEL), int(rgb[2] * LED_LEVEL))
            rgb = self.led_scaled
            if rgb != self.led_rgb:
                try:
                    self.enc.led(0, rgb[0], rgb[1], rgb[2])
                    self.led_rgb = rgb
                except Exception:
                    pass
        if self.warm and not drew:
            self.warm_step()

    def warm_step(self):
        """Make warm-up sprites for up to PANEL_WARM_MS; when the last is made, ask for a
        garbage collection (the warm-up's leftovers) at the next quiet moment."""
        start = now_ms()
        jobs = self.warm
        while self.warm_next < len(jobs):
            ui.warm(jobs[self.warm_next])
            self.warm_next += 1
            if now_ms() - start >= PANEL_WARM_MS:
                break
        self.warm_ms += now_ms() - start
        self.warm_calls += 1
        if self.warm_next >= len(jobs):
            self.warm = None
            gc_wanted[0] = True


SHOW_STRIP_ROWS = 8   # the screen goes out in strips of this many rows: only strips that changed are sent
SSD1327_SET_COL_ADDR, SSD1327_SET_ROW_ADDR = 0x15, 0x75   # the panel's window commands (its datasheet; ssd1327.py)


def show_strips(display, hw):
    """amyboard.display.show(), sending only the SHOW_STRIP_ROWS strips that changed. The
    firmware's show() sends one band from the topmost changed row to the bottommost, so the
    header's MIDI light and the hopping creature made nearly every redraw a full 8 KB: ~180 ms
    on the 400 kHz bus the knob shares, and the knob's reads waited behind it (board,
    2026-12-10: 35 ms a timer call reading the knob, the timer busy 99% of the time while the
    OXI played). Same picture; the transfer still runs on the firmware's background I2C task."""
    if display._bg:
        import tulip
        err = tulip.i2c_bg_errors()
        if err != display._last_bg_err:      # a queued write failed: the panel may not match the shadow
            display._last_bg_err = err
            hw._shadow_valid = False
    if not hw._shadow_valid:
        hw.show(True)
        return
    buf, shadow = memoryview(hw.buffer), memoryview(hw._shadow)
    step = (hw.width // 2) * SHOW_STRIP_ROWS
    n = len(buf) // step
    i = 0
    while i < n:
        a = i * step
        if buf[a:a + step] == shadow[a:a + step]:
            i += 1
            continue
        j = i + 1
        while j < n and buf[j * step:(j + 1) * step] != shadow[j * step:(j + 1) * step]:
            j += 1
        end = j * step
        hw.write_cmd(SSD1327_SET_COL_ADDR)
        hw.write_cmd(hw.col_addr[0])
        hw.write_cmd(hw.col_addr[1])
        hw.write_cmd(SSD1327_SET_ROW_ADDR)
        hw.write_cmd(hw.row_addr[0] + i * SHOW_STRIP_ROWS)
        hw.write_cmd(hw.row_addr[0] + j * SHOW_STRIP_ROWS - 1)
        hw.write_data(buf[a:end])
        shadow[a:end] = buf[a:end]
        i = j


def do_panel_action(action):
    if action[0] == 'load':
        part, name = action[1], action[2]
        bank = PAD_BANK if part == 'pad' else LEAD_BANK
        switch_part(PAD_CHANNEL if part == 'pad' else LEAD_CHANNEL, bank.index(name) + FIRST_PROGRAM)
    elif action[0] == 'cc':
        set_cc(action[1], action[2])


# Loaded as sketch_good: the loader's fallback, because the pushed sketch wouldn't load. The
# panel flags it with an icon in the header's top corner (2026-12-10).
FALLBACK = __name__ == 'sketch_good'
panel_values = {'version': VERSION, 'fallback': FALLBACK}   # the panel's state: one dict, refilled by panel_read() each call
panel_cv = [0.0, 0.0]          # CV1, CV2 in volts: the state's 'cv', refilled in place
panel_derived = [None] * 7     # the pad, lead, tempo and CCs 74-77 the derived values are for
panel_pad_base = [0.0]         # the pad's cutoff at 0 V CV1, in Hz


def panel_state(tick, now):
    """Everything the panel shows, read fresh, in one dict that's refilled each call."""
    state = panel_read(now)
    panel_read_screen(tick)
    return state


def panel_read(now):
    """What every timer call needs: CV, CPU, notes, the clock, and the values the playing
    sounds make of the CCs and tempo (worked out again only when one of those changes).
    panel_read_screen() adds the rest when the screen may redraw."""
    s = panel_values
    cv = panel_cv
    try:
        cv[0] = float(amyboard.cv_in(0))
        cv[1] = float(amyboard.cv_in(1))
        cpu = float(amy.render_load())
    except Exception:
        cv[0] = cv[1] = 0.0
        cpu = 0.0
    key = panel_derived
    pad_name, lead_name = playing['pad'], playing['lead']
    if (pad_name != key[0] or lead_name != key[1] or tempo[0] != key[2]
            or ccs.get(CC_BRIGHTNESS, -1) != key[3] or ccs.get(CC_ECHO_THROW, -1) != key[4]
            or ccs.get(CC_MOVEMENT, -1) != key[5] or ccs.get(CC_GRIT, -1) != key[6]):
        key[0], key[1], key[2] = pad_name, lead_name, tempo[0]
        key[3], key[4] = ccs.get(CC_BRIGHTNESS, -1), ccs.get(CC_ECHO_THROW, -1)
        key[5], key[6] = ccs.get(CC_MOVEMENT, -1), ccs.get(CC_GRIT, -1)
        pad, lead = PADS[pad_name], LEADS[lead_name]
        brightness = centered(ccs[CC_BRIGHTNESS]) if CC_BRIGHTNESS in ccs else 0.0
        echo_now = throw_echo(lead, ccs.get(CC_ECHO_THROW, 0))
        panel_pad_base[0] = cutoff_at_zero_volts(pad['cutoff_hz'])
        s['pad'], s['lead'] = pad_name, lead_name
        s['pad_q'] = pad['resonance']
        s['lead_cutoff'] = lead['cutoff_hz'] * 2 ** (BRIGHTNESS_OCT * brightness)
        s['lead_q'] = lead['resonance']
        s['pad_voice'] = pad['voice']
        s['pad_voices'] = CHORD_VOICES if pad['voice'] == 'chord' else PAD_VOICES
        s['pad_drift_oct'] = 0.0 if pad['voice'] == 'chord' else pad['lfo_oct'] * movement_depth(ccs.get(CC_MOVEMENT, 64))
        s['echo_level'], s['echo_feedback'] = echo_now[0], echo_now[1]
        s['echo_ms'] = echo_ms(lead['echo_div'], tempo[0])
        s['grit_drive'] = grit_drive(ccs.get(CC_GRIT, 0))
    s['ccs'] = ccs
    s['bpm'] = tempo[0]
    s['pad_notes'], s['lead_notes'] = len(held[PAD_CHANNEL]), len(held[LEAD_CHANNEL])
    s['lead_note_ms'] = lead_note_ms[0]
    s['cpu'], s['cv'] = cpu, cv
    s['clock'] = clock_source[0]
    s['midi_flash'] = now - last_midi_ms[0] < MIDI_FLASH_MS
    return s


def panel_read_screen(tick):
    """The rest of the state, for a redraw: the pad's cutoff under CV1 and the drift phase."""
    s = panel_values
    s['pad_cutoff'] = panel_pad_base[0] * 2 ** (CV_FILTER_OCT_PER_VOLT * panel_cv[0])
    s['drift_phase'] = (tick % DRIFT_TICKS) / DRIFT_TICKS_F


def screen_look(state, out, info):
    """The visible values, rounded to what the screen can show, into out[:SCREEN_LOOK_SIZE].
    The home screen shows CV only as its star count, so CV noise there doesn't redraw it
    (2026-12-09); the info page shows the volts."""
    ccs_ = state['ccs']
    out[0], out[1] = state['pad'], state['lead']
    out[2], out[3] = ccs_.get(CC_BRIGHTNESS, -1), ccs_.get(CC_ECHO_THROW, -1)
    out[4], out[5] = ccs_.get(CC_MOVEMENT, -1), ccs_.get(CC_GRIT, -1)
    out[6], out[7] = state['bpm'], state['clock']
    out[8] = ui.star_count(state['pad_cutoff'])
    out[10] = state['midi_flash']
    if info:               # CPU and CV show only on the System page (home: no CPU, CV as stars)
        cv = state['cv']
        out[9] = int(state['cpu'] * 100)
        out[11], out[12] = int(cv[0] * 50), int(cv[1] * 50)
    else:
        out[9] = out[11] = out[12] = None


MIDI_FLASH_MS = 300     # the header's MIDI light stays lit this long after a message (long enough to be drawn)
TICKS_PER_32ND = 6   # AMY sequencer ticks per loop() call (48 PPQ / 8); amyboard.TICKS_PER_STEP on the board
DRIFT_TICKS = DRIFT_BARS * 32 * TICKS_PER_32ND   # sequencer ticks in one drift cycle (the panel's dunes)
DRIFT_TICKS_F = float(DRIFT_TICKS)
SCREEN_LOOK_SIZE = 13   # values screen_look() writes
LOOK_SIZE = SCREEN_LOOK_SIZE + ui.SIGNATURE_SIZE if ui is not None else 0
PANEL_WARM_MS = 20      # warm-up work per timer call at most, in ms (a redraw takes 20-60)

rig = [None]


def start_panel():
    """Find the screen and encoder; draw the splash. Without them, return None and play on."""
    if ui is None:
        return None
    try:
        display = amyboard.display
        if getattr(display, 'available', False) is not True:
            display = None
    except Exception:
        display = None
    try:
        enc = amyboard.encoder()
        n = getattr(enc, 'encoders', 0)
        if not (isinstance(n, int) and n > 0):
            enc = None
    except Exception:
        enc = None
    if display is None and enc is None:
        return None
    if display is not None:
        try:
            ui.draw_splash(display, VERSION)    # drawn directly: one picture, not worth sprites
            display.show()
        except Exception as e:
            print('display off:', e)
            display = None
    try:
        import framebuf

        def make_sprite(w, h):
            return framebuf.FrameBuffer(bytearray(((w + 1) // 2) * h), w, h, framebuf.GS4_HMSB)
        ui.MAKE_SPRITE = make_sprite
    except Exception:
        pass                    # text is drawn directly: slower, same picture
    return PanelRig(display, enc, now_ms())


service_calls = [0]
push_quiet = [False]      # set by scripts/push.sh: the timer skips its work so the USB link keeps up (a restart clears it)
panel_fails = [0]
overloads = [0, None]     # failsafes since boot, and when (ms) the last one tripped while its rebuild waits
timer = [None]
# Garbage collection. A collection stops everything for ~300 ms on this heap (~4.5 MB in
# PSRAM, measured 2026-12-09) however much garbage there is: it marks everything live and
# sweeps the whole heap, and MicroPython has no smaller, incremental kind. So the cost is
# per collection, and the aims are fewer of them (allocate less) and better timing: rather
# than let MicroPython collect when the heap runs out, at any moment, collect_garbage()
# collects when the heap is nearly full and no program change or CC has just come in.
# gc.threshold() wouldn't help: it only makes collections come sooner, each as long.
# gc.mem_free() walks the heap too: 48 ms on the board (2026-12-09), so it only runs when quiet.
# Under a steady run of changes there's no check, and MicroPython collects by itself when the
# heap runs out, as before.
GC_CHECK_CALLS = 75           # timer calls between quiet checks (~5 s)
GC_HEADROOM = 512 * 1024      # bytes free below which a quiet check collects
gc_wanted = [False]           # collect at the next quiet check (set when the panel's warm-up ends)
gc_seen = [None] * 6          # the pad, lead and CCs 74-77 at the last check


def on_overload(load_pct):
    """AMY's failsafe tripped (called through MicroPython's scheduler, after the reset).
    The firmware's own handler stops the sketch; this one leaves it running and has
    service() rebuild the sounds once the warning tones are over."""
    overloads[0] += 1
    overloads[1] = now_ms() & MS_MASK
    print('CPU overload (%d%%): rebuilding the sounds' % load_pct)


def rebuild_messages(playing, ccs, tempo_bpm):
    """After a failsafe: everything boot sends, for the sounds now selected, with the CCs re-applied."""
    return boot_messages(playing['pad'], playing['lead'], tempo_bpm) + expression_messages(ccs, playing)


def rebuild_after_overload(now):
    tripped = overloads[1]
    if tripped is None or (now - tripped) & MS_MASK < REBUILD_AFTER_MS:
        return
    overloads[1] = None
    for notes in held.values():
        notes.clear()                 # the failsafe cut them
    send_all(rebuild_messages(playing, ccs, tempo[0]))


def listen_for_overload():
    import tulip
    tulip.amy_overload_callback(on_overload)


def collect_garbage():
    """Collect now if the heap is nearly full (or a collection was asked for) and nothing
    changed since the last check: no program change, no expression CC, from the OXI or the
    knob. Changes come in runs (a sweep, a pattern change), so a quiet ~5 s is a fair bet
    that the next ~300 ms will be quiet too."""
    seen = gc_seen
    current = (playing['pad'], playing['lead'], ccs.get(CC_BRIGHTNESS, -1), ccs.get(CC_ECHO_THROW, -1),
           ccs.get(CC_MOVEMENT, -1), ccs.get(CC_GRIT, -1))
    quiet = True
    for i in range(6):
        if seen[i] != current[i]:
            seen[i] = current[i]
            quiet = False
    if not quiet:
        return                # don't even look: gc.mem_free() itself takes ~48 ms
    if gc_wanted[0] or gc.mem_free() < GC_HEADROOM:
        gc_wanted[0] = False
        gc.collect()


def service(_timer=None):
    """Every PANEL_PERIOD_MS: follow the clock's tempo, and run the panel. Off the sequencer,
    so the panel keeps working while the OXI is stopped (its Stop stops our sequencer)."""
    if push_quiet[0]:
        return     # while the OXI plays, the panel's redraws starve the USB link and a push times out
    service_calls[0] += 1
    try:
        clock_sample(amy.sequencer_ticks(), now_ms())     # read together: a late call is still a true pair
        if service_calls[0] % TEMPO_FIT_CALLS == 0:
            follow_tempo_fit()
    except Exception as e:
        print('tempo error:', e)
    if overloads[1] is not None:
        rebuild_after_overload(now_ms())
    r = rig[0]
    if r is not None:
        try:
            r.service(last_tick[0], now_ms())
            panel_fails[0] = 0
        except Exception as e:   # the panel must never stop the sketch
            panel_fails[0] += 1
            if panel_fails[0] >= PANEL_MAX_FAILS:
                rig[0] = None     # a panel that keeps failing is switched off, not left to flood the console
                print('panel off after %d errors:' % PANEL_MAX_FAILS, e)
    if service_calls[0] % GC_CHECK_CALLS == 0:
        collect_garbage()


def start_timer():
    """Run service() on a hardware timer; None if there isn't one (loop() then runs it)."""
    try:
        import machine
        t = machine.Timer(PANEL_TIMER)
        t.init(period=PANEL_PERIOD_MS, mode=machine.Timer.PERIODIC, callback=service)
        return t
    except Exception as e:
        print('timer unavailable, panel follows the sequencer:', e)
        return None


def boot():
    send_all(boot_messages())
    listen_for_program_changes()
    listen_for_overload()
    follow_clock()
    try:
        rig[0] = start_panel()
    except Exception as e:
        print('panel unavailable:', e)
    timer[0] = start_timer()


def loop(tick):
    last_tick[0], last_tick[1] = tick, now_ms()
    if timer[0] is None:
        service()



def dry_run():
    """push.sh, on the compiled file under another name: build every message, start nothing. The live
    sketch keeps the sound, the panel, the timer and the MIDI callback."""
    for pad in PADS:
        for lead in LEADS:
            boot_messages(pad, lead)
    print('dry run ok:', VERSION)


if __name__ in ('sketch', 'sketch_core', 'sketch_good'):   # the firmware's import: directly, or compiled through board/sketch.py (sketch_good: the last version that ran)
    boot()
else:                          # anything else ('__main__', push.sh's 'sketch_dry'): the push's dry run
    dry_run()

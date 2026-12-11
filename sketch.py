# AMYboard sketch v0.38: stereo pad (MIDI ch 1) + stereo lead (MIDI ch 2),
# locked to the sequencer's MIDI clock. Two parts, never more.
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
# boots, a program change from the sequencer picks from PAD_BANK / LEAD_BANK, and
# CCs 74-77 move them (brightness, echo throw, pad movement, grit), and CV1 and CV2 add to
# those and the pad cutoff as routed on the panel's CV page. The front
# panel (ui.py) shows it all and lets the knob do the same; it's optional.
# The pad bank holds two kinds of pad voice: the drifting unison pads (Glow,
# Abyss) and the chord stabs Dub, Pluck and Organ ('chord' voice), which play a whole
# chord from each note as unison groups on the stereo pair. A stab replaces the pad.
# The sketch follows MIDI clock: echo times and the pad's drift follow the sequencer's tempo.
#
# Layout: this file holds the imports, every constant and the sound banks. The code
# follows in sketch_parts/: builders.py (a sound dict to a list of amy.send() keyword
# dicts, no side effects, so tests/ can check them off the board), engine.py (talking
# to AMY), panel.py (the front panel glue) and start.py (boot). bench/bundle.py joins
# them into the one file the board runs; the parts share these names and import nothing.
import amy
import midi
import sys
import time
import gc
import array
import os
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
CLOCK_FOLLOW = True       # follow the sequencer's MIDI clock: echo times and pad drift track its tempo
DRIFT_BARS = 8            # the pad's filter and pan drift: one cycle per this many bars
PAN_DRIFT_PHASE = 0.25    # pan drift starts a quarter cycle after the filter drift, so they don't move in step
TEMPO_RANGE = (60, 200)   # BPM; a clock reading outside this is ignored
# tulip.seq_bpm() only reports the tempo the sketch set, and no part of the firmware measures an
# incoming MIDI clock (AMY 9cdf615, tulipcc f80b9c8d). So the tempo is measured from
# amy.sequencer_ticks(): every timer call reads the tick count and the time together, and a
# least-squares line through those samples gives the rate. A late timer call (GC) still gives a
# true (time, ticks) pair, so on the board it beat timestamping each clock byte in a callback:
# over 1 s, worst 0.6 BPM off versus 9-20 for the callbacks (board trace, 2026-12-10).
SEQ_TICKS_PER_BEAT = 48   # the sequencer's ticks per beat, on either clock (board, 2026-12-10: the test rig's OXI at 136 read 130 at 50)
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
#   cutoff_hz     filter base (CV can add to it: the CV page)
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
    # Bright and thick, root + octave up.
    'glow': dict(voice='unison', copies=6, layers=2, layer_oct=1.0, cents=14, width=0.7, level=1.0,
                 attack_ms=1400, release_ms=2800,
                 cutoff_hz=900, resonance=1.2, filter_env_oct=2.0, filter_sustain=0.7,
                 lfo_oct=0.45, pan_lfo_depth=0.3,
                 chorus='0.7,,0.25,0.7', reverb='0.45,0.9,0.25', eq='0,1,3'),
    # Root + octave down for weight, darker and slower,
    # a long dark reverb, less chorus.
    'abyss': dict(voice='unison', copies=6, layers=2, layer_oct=-1.0, cents=12, width=0.8, level=1.0,
                  attack_ms=2500, release_ms=5000,
                  cutoff_hz=400, resonance=1.5, filter_env_oct=1.5, filter_sustain=0.6,
                  lfo_oct=0.4, pan_lfo_depth=0.25,
                  chorus='0.4,,0.15,0.6', reverb='0.55,0.95,0.6', eq='2,0,0'),
    # Dub techno: a minor-7th chord, a short resonant filter blip, and long
    # dark echo repeats that fade into the reverb. A chord stab.
    'dub': dict(voice='chord', chord=(3, 7, 10), copies=4, cents=8, width=0.8, level=1.0,
                cutoff_hz=500, resonance=2.0, filter_env_oct=3.0,
                amp_env='2,1,350,0.2,250,0', filter_env='0,1,160,0,150,0',
                waves=(amy.SAW_DOWN, amy.SAW_DOWN), duty=0.5,
                chorus='0,,0.25,0.7', reverb='0.25,0.85,0.5', eq='0,0,0',
                echo_div=0.75, echo='0.45,,800,0.65,0.5'),
    # A plucked minor add9 chord (root, minor 3rd, 5th, 9th), saw on the left
    # and a narrow pulse on the right, a short resonant filter blip, dotted-8th echo. A chord stab.
    'pluck': dict(voice='chord', chord=(3, 7, 14), copies=4, cents=10, width=0.9, level=1.0,
                  waves=(amy.SAW_DOWN, amy.PULSE), duty=0.35,
                  cutoff_hz=450, resonance=3.0, filter_env_oct=4.0,
                  amp_env='1,1,260,0,180,0', filter_env='0,1,110,0,100,0',
                  chorus='0.4,,0.25,0.6', reverb='0.3,0.85,0.4', eq='0,0,1',
                  echo_div=0.75, echo='0.4,,800,0.55,0.4'),
    # A house drawbar organ from unison groups: triangles at the root, the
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
    # Big supersaw, 8 copies over +/-18 cents plus an octave up, bright,
    # fast filter envelope, a little soft-clip drive, dotted-8th echo.
    'hook': dict(voice='unison', copies=8, layers=2, layer_oct=1.0, cents=18, width=1.0, level=0.9,
                 glide_ms=30, cutoff_hz=700, resonance=1.0, filter_env_oct=3.0,
                 amp_env='3,1,250,0.85,200,0', filter_env='0,1,250,0.5,250,0',
                 vibrato_hz=5.5, vibrato_oct=0.003, drive=2.0, eq='0,0,0',
                 echo_div=0.75, echo='0.3,,600,0.45,0.2', reverb='0.25,0.8,0.4'),
    # A near-sine whistle that warbles and
    # turns gritty when hit hard. Mono at the source; echo and reverb give the width.
    'sirens': dict(voice='pair', level=1.0, glide_ms=0, cutoff_hz=500, resonance=0.7,
                   filter_env_oct=0.5, amp_env='8,1,220,0.45,150,0', filter_env='0,1,200,0.3,150,0',
                   detune_lfo_hz=2.5, detune_cents=35, drive=0.6, drive_vel=3.0, eq='4,3,3',
                   echo_div=0.75, echo='0.35,,600,0.5,0.4', reverb='0.3,0.85,0.5'),
}

# ---- CV in ----
# CV1 and CV2 (amyboard.cv_in channels 0 and 1; AMY 'ext0' and 'ext1') each add to any of
# CV_TARGETS through an attenuverter set on the panel's CV page: an amount and an offset, in
# percent of the target's full range. 0 V adds nothing. A target's value is its MIDI value plus,
# for each input, amount x volts / CV_FULL_SCALE_V + offset. The routing belongs to the part
# (pad, lead), stays through program changes, and is saved on the board (CV_ROUTING_FILE); it is
# never set here: with no saved file, CV does nothing.
CV_TARGETS = ('cutoff', 'drift', 'bright', 'echo', 'grit')   # pad: cutoff, drift; lead: bright, echo, grit
CV_PCT_MAX = 100              # amounts and offsets run -100..+100 %
CV_PCT_STEP = 5               # the panel sets them in steps of this many %
CV_FULL_SCALE_V = 5.0         # at amount 100 %, this many volts sweep the target's full range
CV_CUTOFF_RANGE_OCT = 4.0     # pad cutoff's full range in octaves: at 100 %, 0.8 oct/V (0-5 V = 4 octaves up)
CV_RESEND_CC = 1.0            # drift, echo and grit follow CV in CC steps: resent once they move this far (CV noise is ~0.13)
CV_ROUTING_FILE = '/user/current/cv_routing.txt'   # the panel's routing, one target a line: name, then CV1 and CV2 amount and offset
# The old CV gate/pitch lead trigger also listened to CV1: off by default, as CV1 may be routed.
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

# ---- Expression CCs (from the sequencer on ch 1 or 2) ----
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
VERSION = 'V0.38'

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

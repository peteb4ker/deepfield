# AMYboard sketch v0.50: stereo pad (MIDI ch 1) + stereo lead (MIDI ch 2),
# locked to the sequencer's MIDI clock. Two parts, never more.
#
# Each voice uses two saw oscillators, one panned left and one right. Each osc
# carries half of a unison cluster, the right side's spread narrower and shifted, so
# no two copies line up and they don't beat in step (AMY synth.md, "Unison").
# Unison groups add layers (octave up or down) inside each osc.
# The pad has two more silent oscs per voice as LFOs (filter drift, pan drift).
# A unison lead is two one-osc synths, one per stereo side, each with its own
# vibrato LFO, so AMY renders the two sides on different cores; MIDI ch 2 plays
# both. The Sirens lead is a different voice: a mono chain of two LFO-detuned
# saws into one filter and a velocity-driven soft-clip.
#
# Sounds are data: PADS and LEADS below. PAD_SOUND / LEAD_SOUND pick which one
# boots, a program change from the sequencer picks from PAD_BANK / LEAD_BANK, and
# a fixed set of CCs per part moves them (pad cutoff and movement, lead brightness and grit),
# and CV1 and CV2 add to those as routed on the panel's CV page. Both parts play into one
# space, a chorus, echo and reverb fixed at build time that CCs 75, 91 and 93 move. The front
# panel (ui.py) shows it all and lets the knob do the same; it's optional.
# The pad bank holds two kinds of pad voice: the drifting unison pads (Glow,
# Abyss) and the chord stabs Dub, Pluck and Organ ('chord' voice), which play a whole
# chord from each note as unison groups on the stereo pair. A stab replaces the pad.
# The sketch follows MIDI clock: the echo time and the pad's drift follow the sequencer's tempo.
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
# Both parts play into one bus, the space, which ends in AMY's soft-clipper (a smooth
# v - v^3/3 curve). However hard it's hit, the bus can't pass the clipper's ceiling, so
# chords and CV sweeps saturate gently instead of hard-clipping at the output.
# OUTPUT_VOLUME places that ceiling just under digital full scale (checked in the sim:
# tests/test_sim.py).
SOFT_CLIP_DRIVE = 0.7     # gain into the clipper. Higher = louder and more saturated; 0 = clipper off
OUTPUT_VOLUME = 3.4       # the bus's mixdown gain, 0-11: a full chord plus the lead peaks near -1 dBFS. Trim at the mixer.

# ---- The space: one set of effects for both parts, fixed at build time ----
# AMY's effects are per bus and can't be sent to from a voice, so one shared reverb means
# both parts on one bus with one chorus, echo and reverb (docs/decisions.md). No patch sets
# them; CC 75, 91 and 93 (and CV) move them up from here.
SPACE_CHORUS = '0.4,,0.25,0.6'      # level, max delay, LFO Hz, depth: a gentle widening on everything
SPACE_ECHO_DIV = 0.75               # echo time in beats (0.75 = a dotted 8th), at the clock's tempo
SPACE_ECHO = '0.2,,800,0.45,0.4'    # level, (time), max ms, feedback, filter: a few soft repeats under the parts
SPACE_REVERB = '0.35,0.85,0.5'      # level, liveness, damping: a mid-length room both parts sit in
SPACE_EQ = '0,0,0'                  # low, mid, high in dB: flat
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
UNISON_R_SPAN = 0.73      # the right side's detune spread as a share of the left's: uneven, so the
                          # copies' beat rates never line up into a periodic, flanging sweep
UNISON_R_SHIFT = 0.155    # the right side's cluster sits this share of the spread above the left's
FILTER_KEY_TRACK = 0.5    # filter cutoff follows the note at 0.5 oct per oct (brighter up high)
VEL_DESIGNED = 100 / 127  # the velocity (0-1) at which a patch's cutoff is its cutoff_hz: softer notes are darker, harder ones brighter, by its vel_oct

# ---- Pads (synth 1, MIDI ch 1) ----
PAD_VOICES = 4            # notes the pad holds at once; a 5th steals the oldest. 6 peaked 0.92 CPU with Hook on top, 4 peaks ~0.78 (2026-12-10)
CHORD_VOICES = 2          # 'chord' pads: each voice is a whole chord, so 2 voices = two overlapping stabs
CHORD_VEL_SENS = 0.3      # 'chord' pads: softest stab ~18 dB down
PAD_VEL_SENS = 0.2        # 0 = ignore velocity, 1 = full. 0.2: softest note ~12 dB down
PAD_DECAY_MS = 2500       # amp envelope: time from the attack peak down to sustain
PAD_SUB_HZ = 220          # a wavetable pad's sine, as its pitch in Hz for A4: 440 = the note itself, 220 = an octave below, for weight
PAD_SUSTAIN = 0.85        # amp envelope sustain level (0-1)
PAD_FILTER_DECAY_MS = 4000  # filter envelope: time from its peak (2x attack) down to filter_sustain
# Three kinds of voice, picked by 'voice':
#   'unison'  the drifting stereo unison pad (Glow, Abyss), keys below
#   'wavetable'  the same drifting pad, its oscs reading a wavetable (Bend, Vowel)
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
#   vel_oct       octaves the filter opens from velocity 0 to 1 (0 = velocity only changes the level)
#   filter_env_oct, filter_sustain         how far the slow filter envelope opens, and how much it holds
#   lfo_oct                                filter drift depth; L and R move in opposite directions
#   pan_lfo_depth                          stereo drift: the sides lean in toward center and back out
#   (the pan drift runs at one cycle per DRIFT_BARS bars of the current tempo)
#   waves, duty   the left and right sides' waves, and a pulse side's duty cycle
#   pwm           how far the filter-drift LFO sweeps a pulse side's duty (0.35 = 0.5 +/- 0.35); 0 = none
#   drift_hz      the filter-drift LFO's rate in Hz; 0 = one cycle per DRIFT_BARS bars (a faster rate shimmers a PWM pad)
# Keys ('wavetable'): as for 'unison' without waves, duty and pwm, plus:
#   table         a key of TABLES
#   position      where in the table a note sits, 0-1
#   position_env  how far the filter envelope moves it
#   position_lfo  how far the filter-drift LFO moves it; L and R in opposite directions, CC 76 scales it
#   sub           gain of a sine in the middle, an octave under the pair (PAD_SUB_HZ)
# Keys ('chord'), as for 'unison' where named there:
#   voice         'chord'
#   chord         semitones above the played note for the other 3 chord tones (unison groups)
#   copies, cents, width      unison copies per chord tone (split L/R), their detune, stereo spread
#   level, cutoff_hz, resonance, vel_oct, filter_env_oct, amp_env, filter_env   as for leads
#   waves, duty               the left and right sides' waves, and a pulse side's duty cycle
PADS = {
    # Bright and thick, root + octave up.
    'glow': dict(voice='unison', copies=6, layers=2, layer_oct=1.0, cents=14, width=0.7, level=1.0,
                 attack_ms=1400, release_ms=2800,
                 cutoff_hz=900, resonance=1.2, vel_oct=1.5, filter_env_oct=2.0, filter_sustain=0.7,
                 lfo_oct=0.45, pan_lfo_depth=0.3,
                 waves=(amy.SAW_DOWN, amy.SAW_DOWN), duty=0.5, pwm=0, drift_hz=0),
    # Root + octave down for weight, darker and slower.
    'abyss': dict(voice='unison', copies=6, layers=2, layer_oct=-1.0, cents=12, width=0.8, level=1.0,
                  attack_ms=2500, release_ms=5000,
                  cutoff_hz=400, resonance=1.5, vel_oct=1.0, filter_env_oct=1.5, filter_sustain=0.6,
                  lfo_oct=0.4, pan_lfo_depth=0.25,
                  waves=(amy.SAW_DOWN, amy.SAW_DOWN), duty=0.5, pwm=0, drift_hz=0),
    # A string ensemble: pulse unison with the octave up, each side's duty swept by the
    # filter-drift LFO at 0.35 Hz (PWM) for the shimmer, a 600 ms attack.
    'strings': dict(voice='unison', copies=5, layers=2, layer_oct=1.0, cents=10, width=0.8, level=0.83,
                    attack_ms=600, release_ms=2500, waves=(amy.PULSE, amy.PULSE), duty=0.5, pwm=0.35,
                    drift_hz=0.35, cutoff_hz=1400, resonance=0.8, vel_oct=1.0, filter_env_oct=1.0, filter_sustain=0.8,
                    lfo_oct=0.1, pan_lfo_depth=0.2),
    # Dub techno: a minor-7th chord and a short resonant filter blip. A chord stab.
    'dub': dict(voice='chord', chord=(3, 7, 10), copies=4, cents=8, width=0.8, level=1.0,
                cutoff_hz=500, resonance=2.0, vel_oct=1.5, filter_env_oct=3.0,
                amp_env='2,1,350,0.2,250,0', filter_env='0,1,160,0,150,0',
                waves=(amy.SAW_DOWN, amy.SAW_DOWN), duty=0.5),
    # A plucked minor add9 chord (root, minor 3rd, 5th, 9th), saw on the left
    # and a narrow pulse on the right, a short resonant filter blip. A chord stab.
    'pluck': dict(voice='chord', chord=(3, 7, 14), copies=4, cents=10, width=0.9, level=1.0,
                  waves=(amy.SAW_DOWN, amy.PULSE), duty=0.35,
                  cutoff_hz=450, resonance=3.0, vel_oct=1.5, filter_env_oct=4.0,
                  amp_env='1,1,260,0,180,0', filter_env='0,1,110,0,100,0'),
    # A house drawbar organ from unison groups: triangles at the root, the
    # octave and the twelfth, one copy a side ±5 cents apart (a slow beat, not a saw stack),
    # a short filter blip for the key click, a quick decay to a low sustain. Level
    # 1.6: six triangle copies against Dub's sixteen saws (level with Dub in the simulator). A chord stab.
    'organ': dict(voice='chord', chord=(12, 19), copies=2, cents=5, width=0.7, level=1.6,
                  waves=(amy.TRIANGLE, amy.TRIANGLE), duty=0.5,
                  cutoff_hz=2500, resonance=0.7, vel_oct=0.8, filter_env_oct=1.0,
                  amp_env='2,1,250,0.25,150,0', filter_env='0,1,80,0,80,0'),
    # Electric-piano chords: a minor 7th, triangle on the left and sine on the right, a
    # quick bright filter blip, and a 900 ms decay to silence. Level 1.2: four soft
    # waves against Dub's saws (level with Dub in the simulator). A chord stab.
    'keys': dict(voice='chord', chord=(3, 7, 10), copies=2, cents=4, width=0.8, level=1.2,
                 waves=(amy.TRIANGLE, amy.SINE), duty=0.5,
                 cutoff_hz=3500, resonance=0.7, vel_oct=1.5, filter_env_oct=2.0,
                 amp_env='2,1,900,0,400,0', filter_env='0,1,120,0,150,0'),
    # A saw that bends into a hollow pulse and back, the two sides in opposite directions.
    'bend': dict(voice='wavetable', table='bend', position=0.45, position_env=0.2, position_lfo=0.3, sub=0.1,
                 copies=6, layers=1, layer_oct=0.0, cents=14, width=1.0, level=1.35,
                 attack_ms=600, release_ms=1800, drift_hz=0.13,
                 cutoff_hz=1400, resonance=0.7, vel_oct=1.0, filter_env_oct=1.5, filter_sustain=0.5,
                 lfo_oct=0.1, pan_lfo_depth=0.1),
    # A choir-like pad: formants glide from vowel to vowel, each side at its own place.
    'vowel': dict(voice='wavetable', table='vowel', position=0.5, position_env=0.0, position_lfo=0.45, sub=0.1,
                  copies=6, layers=1, layer_oct=0.0, cents=12, width=1.0, level=1.77,
                  attack_ms=700, release_ms=1800, drift_hz=0.1,
                  cutoff_hz=5000, resonance=0.7, vel_oct=1.0, filter_env_oct=0.0, filter_sustain=0.5,
                  lfo_oct=0.1, pan_lfo_depth=0.1),
}

# ---- Wavetables ----
# A 'wavetable' voice reads one of these: 64 single cycles of 256 samples, computed by
# bench/wavetables.py into wavetables/ and loaded into AMY's sample memory at boot (32 KB each).
# A table that won't load leaves its patches playing a saw.
TABLES = {'bend': 500, 'vowel': 501, 'vowel_high': 502}   # table (its file's name) -> AMY preset number, clear of AMY's own (0-391)
TABLE_DIR = '/user/current'   # where scripts/push.sh puts the files

# ---- Leads (synth 2, MIDI ch 2) ----
LEAD_VEL_SENS = 0.25      # softest note ~15 dB down
LEAD_VOICES = 2           # notes the lead holds at once, so overlapping notes each keep their own release; a 3rd takes the oldest's voice.
                          # A lead with glide_ms holds one: it glides from the last note its voice played
# Three kinds of voice, picked by 'voice':
#   'wavetable'  the 'unison' lead, its oscs reading a wavetable: table, position, position_env,
#             position_lfo as for pads (the vibrato LFO moves the position), sub (a sine
#             at the note's own pitch), and no waves
#   'unison'  the stereo unison pair, as for pads (keys as for pads, plus the ones below)
#   'pair'    a mono chain: two saws detuned against each other by an LFO, one LPF24 on
#             their sum, then a soft-clip whose drive rises with velocity. Its own keys:
#     detune_lfo_hz, detune_cents   LFO rate, and how far it pushes each saw (in opposite directions)
#     drive, drive_vel              soft-clip drive at velocity 0, and how many times it doubles by velocity 1
# Shared keys:
#   level                     synth level
#   cutoff_hz, resonance      filter base and Q
#   vel_oct                   octaves the filter opens from velocity 0 to 1
#   close_oct                 octaves CC 74 at 0 closes the filter: less on a near-sine lead, which has
#                             little above its fundamental to lose and would only fade out (#33)
#   glide_ms                  portamento
#   amp_env, filter_env       AMY breakpoint strings (ms,level pairs; last pair = release)
#   filter_env_oct            how far the filter envelope opens
#   vibrato_hz, vibrato_oct   vibrato rate and depth (0.004 oct is about 5 cents)
#   drive                     ('unison') the voice's soft-clip drive; 0 = GRIT_CLEAN_DRIVE. CC 77 raises it
#   waves                     ('unison') the left and right sides' waves
LEADS = {
    # General-purpose saw lead.
    'saw': dict(voice='unison', copies=4, layers=1, layer_oct=0.0, cents=7, width=0.8, level=1.98,
                glide_ms=0, cutoff_hz=700, resonance=0.7, vel_oct=1.5, close_oct=2.0, filter_env_oct=3.5,
                amp_env='8,1,400,0.8,300,0', filter_env='0,1,600,0.35,400,0',
                vibrato_hz=5.2, vibrato_oct=0.004, drive=0, waves=(amy.SAW_DOWN, amy.SAW_DOWN)),
    # Big supersaw, 8 copies over +/-18 cents plus an octave up, bright,
    # fast filter envelope, a little soft-clip drive.
    'hook': dict(voice='unison', copies=8, layers=2, layer_oct=1.0, cents=18, width=1.0, level=1.17,
                 glide_ms=0, cutoff_hz=700, resonance=0.7, vel_oct=1.5, close_oct=2.0, filter_env_oct=3.0,
                 amp_env='3,1,250,0.85,200,0', filter_env='0,1,250,0.5,250,0',
                 vibrato_hz=5.5, vibrato_oct=0.003, drive=2.0, waves=(amy.SAW_DOWN, amy.SAW_DOWN)),
    # A near-sine whistle that warbles and
    # turns gritty when hit hard. Mono at the source; the space gives the width.
    'sirens': dict(voice='pair', level=1.41, glide_ms=0, cutoff_hz=500, resonance=0.7, vel_oct=0, close_oct=0.5,
                   filter_env_oct=0.5, amp_env='8,1,220,0.45,150,0', filter_env='0,1,200,0.3,150,0',
                   detune_lfo_hz=2.5, detune_cents=35, drive=0.6, drive_vel=3.0),   # level: makeup for the clean, quiet sum
    # A warm lead to sit behind a vocal: triangle on the left, sine on the right, lightly
    # detuned, a 30 ms attack, a gentle low-pass, slow vibrato.
    'soft': dict(voice='unison', copies=2, layers=1, layer_oct=0.0, cents=6, width=0.7, level=1.3,
                 waves=(amy.TRIANGLE, amy.SINE),
                 glide_ms=0, cutoff_hz=1200, resonance=0.7, vel_oct=1.0, close_oct=1.0, filter_env_oct=1.0,
                 amp_env='30,1,400,0.85,350,0', filter_env='0,1,400,0.6,350,0',
                 vibrato_hz=4.5, vibrato_oct=0.004, drive=0),
    # A sung lead: each note opens through the vowels over 700 ms. Its LFO moves the vowel, not the pitch.
    'vox': dict(voice='wavetable', table='vowel_high', position=0.1, position_env=0.55, position_lfo=0.15, sub=1.0,
                copies=6, layers=1, layer_oct=0.0, cents=10, width=1.0, level=1.0,
                glide_ms=0, cutoff_hz=6000, resonance=0.7, vel_oct=1.0, close_oct=2.0, filter_env_oct=0.5,
                amp_env='15,1,400,0.85,350,0', filter_env='0,0,700,1,300,0',
                vibrato_hz=0.4, vibrato_oct=0, drive=0),
}

# ---- CV in ----
# CV1 and CV2 (amyboard.cv_in channels 0 and 1; AMY 'ext0' and 'ext1') each add to any of
# CV_TARGETS through an attenuverter set on the panel's CV page: an amount and an offset, in
# percent of the target's full range. 0 V adds nothing. A target's value is its MIDI value plus,
# for each input, amount x volts / CV_FULL_SCALE_V + offset. The routing belongs to the part
# (pad, lead), stays through program changes, and is saved on the board (CV_ROUTING_FILE); it is
# never set here: with no saved file, CV does nothing.
CV_TARGETS = ('cutoff', 'drift', 'bright', 'grit', 'chorus', 'echo', 'reverb')   # pad: cutoff, drift (movement); lead: cutoff ('bright', as saved), grit; space in chain order: chorus, echo, reverb
CV_PCT_MAX = 100              # amounts and offsets run -100..+100 %
CV_PCT_STEP = 5               # the panel sets them in steps of this many %
CV_FULL_SCALE_V = 5.0         # at amount 100 %, this many volts sweep the target's full range
CV_CUTOFF_RANGE_OCT = 4.0     # pad cutoff's full range in octaves: at 100 %, 0.8 oct/V (0-5 V = 4 octaves up)
CV_RESEND_CC = 1.0            # drift, grit and the space follow CV in CC steps: resent once they move this far (CV noise is ~0.13)
CV_ROUTING_FILE = '/user/current/cv_routing.txt'   # the panel's routing, one target a line: name, then CV1 and CV2 amount and offset; first an 'inputs' line while either input is on
# Each input is on or off, set from its jack on the CV page (#48). The board can't sense a cable:
# an empty jack reads about 1.41 V, which routes would add. Turning an input on patches it in;
# an input that's off reads 0 V for the sketch and AMY alike (tulip.cv_local). Saved with the routing.
CV_INPUTS_DEFAULT = (False, False)   # CV1, CV2 on, with nothing saved: off, so an empty jack moves nothing
# The old CV gate/pitch lead trigger also listened to CV1: off by default, as CV1 may be routed.
# It plays synth 2 only, i.e. just the left side of a 'unison' lead: extend it before turning it on.
CV_LEAD_GATE = False          # True: CV1 = lead gate, CV2 = lead pitch (1V/oct)
# ---- Program changes ----
# Numbered from 1: PC 1 on ch 1 picks PAD_BANK[0], PC 2 the next; ch 2 picks from LEAD_BANK.
# PC 0, or a number past the end of a bank, keeps the sound that's playing.
# The firmware loads one of AMY's own presets on every PC; the sketch rebuilds ours over it.
PAD_BANK = ('glow', 'abyss', 'dub', 'pluck', 'organ', 'keys', 'strings', 'bend', 'vowel')
LEAD_BANK = ('saw', 'hook', 'sirens', 'soft', 'vox')
PAD_CHANNEL, LEAD_CHANNEL = 1, 2
FIRST_PROGRAM = 1         # the program number that picks a bank's first sound

# ---- Expression CCs (from the sequencer on ch 1 or 2) ----
# A fixed set per part: the same CC does the same job on every patch of its part, and a program
# change keeps where it was left. Until a CC arrives, every patch and the space play as designed.
CC_PAD_CUTOFF = 71        # pad filter cutoff: 0 = PAD_CUTOFF_OCT down, 64 = as designed, 127 = PAD_CUTOFF_OCT up
CC_BRIGHTNESS = 74        # lead filter cutoff: 0 = the lead's close_oct down, 64 = as designed, 127 = BRIGHTNESS_OCT up
CC_ECHO_THROW = 75        # space echo level and feedback rise together: 0 = the space as built, 127 = a dub throw
CC_MOVEMENT = 76          # drifting pads: filter and pan drift, 0 = still, 64 = as designed, 127 = MOVEMENT_MAX times as deep.
                          # Chord stabs: length and filter-envelope depth together, 0 = short and dull, 64 = as designed,
                          # 127 = CHORD_LENGTH_MAX times as long and CHORD_SWEEP_MAX times the filter sweep
CC_GRIT = 77              # lead voice soft-clip drive: 0 = the patch's drive, 127 = GRIT_MAX_DRIVE (dirty)
CC_REVERB = 91            # space reverb level: 0 = the space as built, 127 = THROW_REVERB_LEVEL (drenched)
CC_CHORUS = 93            # space chorus level: 0 = the space as built, 127 = THROW_CHORUS_LEVEL (swirling)
EXPRESSION_CCS = (CC_PAD_CUTOFF, CC_BRIGHTNESS, CC_ECHO_THROW, CC_MOVEMENT, CC_GRIT, CC_REVERB, CC_CHORUS)
PAD_CUTOFF_OCT = 2.0      # octaves either side of each pad's own cutoff
BRIGHTNESS_OCT = 2.0      # octaves above each lead's own cutoff at CC 74 = 127 (below: its close_oct)
THROW_ECHO_LEVEL = 0.7    # echo level at CC 75 = 127
THROW_ECHO_FEEDBACK = 0.75  # echo feedback at CC 75 = 127: a long tail that still dies away
THROW_REVERB_LEVEL = 0.8  # reverb level at CC 91 = 127
THROW_CHORUS_LEVEL = 1.0  # chorus level at CC 93 = 127
MOVEMENT_MAX = 2.0        # drift depth at CC 76 = 127, relative to the patch
CHORD_LENGTH_MAX = 3.0     # chord stab envelope times at CC 76 = 127 (and 1/this at 0), relative to the patch
CHORD_SWEEP_MAX = 2.0     # chord stab filter-envelope depth at CC 76 = 127 (and 1/this at 0), relative to the patch
GRIT_CLEAN_DRIVE = 1.0    # the voice clip's drive for a lead with drive=0: nearly clean at playing levels
GRIT_MAX_DRIVE = 6.0      # lead voice clip drive at CC 77 = 127: heavy saturation
DIST_MAX_DRIVE = 16.0     # AMY caps a clip's drive here, velocity term included
GRIT_REFERENCE_LEVEL = 0.3  # typical lead level into its clip; the lead is turned down by the clip's
                            # extra gain at this level, so grit adds dirt, not loudness (every lead
                            # within 0.5 dB from 0 to 127 in the sim)
GRIT_REFERENCE_VEL = 0.5    # typical velocity for a velocity-driven clip (Sirens) in the same sum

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
VERSION = 'V0.50'

ZERO_VOLT_NOTE = 48

OSC_L, OSC_R, OSC_LFO, OSC_LFO2 = 0, 1, 2, 3
OSC_SUB = 4               # a wavetable pad's sine
# The 'pair' lead voice is a chain: AMY renders it from the bottom up, so the two saws
# sum, PAIR_A's filter shapes the sum, and the silent head applies the amp envelope
# and then the soft-clip to the whole voice.
PAIR_HEAD, PAIR_A, PAIR_B, PAIR_LFO = 0, 1, 2, 3
PAIR_RELEASE_MS = 150     # each saw's own gate release; the head's envelope does the shaping
PAD_SYNTH, LEAD_SYNTH = 1, 2
SPACE_BUS = 0             # both parts and the space's effects

# ---- CPU: how the work is spread over the board's two cores ----
# AMY renders a voice's oscs on one of two cores, picked by its voice number (odd and even),
# then runs every bus effect on one core after both finish. A held lead on top of a full pad
# chord loaded one core with half the pad plus the whole lead and tripped the overload
# failsafe (board, 2026-12-09: 6-note Abyss + Hook went past 0.98). So a 'unison' lead is two
# synths, one per stereo side, allocated back to back so their voice numbers differ: each core
# carries half the lead (same test: 0.91). Synth 2 keeps MIDI ch 2 and forwards every note to
# LEAD_R_SYNTH through an AMY note map, so both sides start in the same block; the sim renders
# the split lead sample for sample like the one-synth lead (docs/amy-notes.md). The sustain
# pedal, which AMY handles by itself, is forwarded the same way.
LEAD_R_SYNTH = 18         # the lead's right side; above 16, so no MIDI channel reaches it directly
LEAD_SAW, LEAD_VIBRATO, LEAD_SUB = 0, 1, 2   # osc layout of each lead side: its unison osc and its vibrato LFO; a wavetable lead's sine is on the left's synth
FIRMWARE_DRUM_SYNTH = 10  # the firmware's GM drum kit on ch 10: freed at boot, we don't play it (2026-12-09)
MIDI_PEDAL = 64           # the sustain pedal CC: AMY acts on it by itself (docs/amy-notes.md)
MIDI_ALL_SOUND_OFF, MIDI_ALL_NOTES_OFF = 120, 123   # these cut a part whose notes are held

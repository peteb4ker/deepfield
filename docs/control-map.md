# Control map

The performance interface: every MIDI, CV and front-panel control and what it
does. This file is the source of truth. The sketch implements it, and when the
two disagree this file wins, or changes with a recorded
[decision](decisions.md). On stage there's no USB: control is the sequencer
over MIDI, the 2 CV inputs, and the optional front panel.

## MIDI and CV

| Input | Target | Range / behavior |
|---|---|---|
| MIDI ch 1 notes | Pad (synth 1) | 4-voice poly; a 5th note steals the oldest. Velocity sensitivity 0.2: the softest note is about 12 dB down. A chord stab (Dub, Pluck, Organ) holds 2 voices, each playing a whole chord, at sensitivity 0.3 (about 18 dB down) |
| MIDI ch 2 notes | Lead (synth 2, and its right side on synth 18 through a note map) | Mono with glide. Velocity sensitivity 0.25: the softest note is about 15 dB down |
| Program change, ch 1 | Pad: 1 Glow, 2 Abyss, 3 Dub, 4 Pluck, 5 Organ (`PAD_BANK`) | Rebuilds the pad, cutting held notes, then re-applies the CCs. A chord stab replaces the pad (same synth and bus). Loading a drifting pad after a stab turns the stab's echo off. PC 0 or past the end of the bank keeps the current pad. Boots on Abyss |
| Program change, ch 2 | Lead: 1 Saw, 2 Hook, 3 Sirens (`LEAD_BANK`) | Rebuilds the lead, cutting a held note, then re-applies the CCs. PC 0 or past the end keeps the current lead. Boots on Hook |
| CC 74, ch 1 or 2 | Lead brightness | Lead cutoff: 2 octaves below the patch at 0, as designed at 64, 2 octaves above at 127 |
| CC 75, ch 1 or 2 | Lead echo throw | Echo level and feedback rise together, from the patch's echo at 0 to level 0.7 and feedback 0.75 at 127. The tail still dies away |
| CC 76, ch 1 or 2 | Pad movement | Filter and pan drift depth: still at 0, as designed at 64, double at 127. Strong on Abyss, subtle on Glow. No effect on the chord stabs, which have no drift |
| CC 77, ch 1 or 2 | Lead grit | Lead bus soft-clip drive from 0.7 to 6, with the bus turned down to match, so loudness stays within about ±2 dB |
| CC 64, ch 1 or 2 | Sustain pedal | Holds the part's notes; reaches both sides of the lead |
| CC 123, ch 1 or 2 | All notes off | Releases every note of the part, both sides of the lead |
| MIDI ch 3–16 | Nothing | Ignored: no synth listens on them |
| MIDI clock (F8, FA, FC) | Tempo | Lead echoes and the stabs' echo keep their division (a dotted 8th) at the clock's tempo; the drifting pads' filter and pan drift run one cycle per 8 bars. A new tempo shows within about 1–2 s. With no clock: 124 BPM |
| CV1 (0–5 V) | Pad filter cutoff | 0.8 oct/V, exponential, centered on the patch's `cutoff_hz` at 2.5 V, adding to the envelope and LFO. Glow: 225 Hz–3.6 kHz over 0–5 V; Abyss 100 Hz–1.6 kHz; Dub 125 Hz–2 kHz |
| CV2 | Nothing | Free |

## Front panel

The panel is optional: everything above works without it.

| Action | Does |
|---|---|
| Turn | Moves the focus, top to bottom: the pad's name, drift, the lead's name, bright, echo, grit. Drift is skipped on a chord stab |
| Press | Opens an edit on the focused item. On a patch name: turn to browse, press to load (like a program change; CCs carry over); pressing on the patch that's already playing only closes the browse. On a macro: turn to set it live (like the CC; fast turns take steps of 2, 4 or 8), press when done |
| Hold | Goes back: cancels a browse, or puts a macro back where its edit began. Otherwise opens or closes the System page (CPU, CV1 and CV2, held notes per part, tempo) |

An edit closes after 8 s untouched.

### Home screen

Two little worlds, one per part.

- **The pad's world:** dunes that scroll with the tempo (the front layer one
  period per bar) and rise and fall with the drift, as far as CC 76 sets; a
  moon for each held note; stars that thin out as CV1 closes the filter.
- **The lead's world:** a creature that hops on every note, with echo ghosts
  that hop after it one echo time apart (more and longer-lasting with CC 75).
  It glows with CC 74, grows spikes with CC 77, and closes its eyes when no
  note is held.

Each world shows its patch name, big, and its macro tags: drift under the pad's
name; bright, echo and grit under the lead's. A tag is a pictogram: a slow wave
(drift), a sun (bright), taps dying away (echo), teeth (grit). The focus is an
inverse plate on a name or a tag; a focused tag opens to pictogram and word. A
thin line under each tag shows the macro's value; bright grows from a center
tick.

### Edit modal

Pressing an item opens a modal box (style C, "pocket LCD"): a square
double-framed box with a hard shadow over the dimmed, still screen, under an
inverse title strip. The animation holds still only while it's open.

- **A macro:** the strip shows the pictogram, word and CC number. Below are the
  value, big, and a segmented meter with a ▲ at 0: at the left for drift, echo
  and grit, in the center for bright (shown as -64..+63).
- **A patch browse:** the strip shows the part, its MIDI channel and the browsed
  patch's program change (`PAD  CH1 PC3`). Below are the browsed patch, big,
  between arrows, `NOW <patch>` for what's playing, and a block per bank
  patch.

### Header

The tempo, big, with its source: an `EXT` plate while MIDI clock drives it,
`INT` when the board runs on its own tempo. A MIDI-in light at the right. A
warning triangle in the top-right corner means the board is running the last
good sketch because the pushed one wouldn't load; a successful push clears it.

### Screensaver

After 1 minute untouched the screen goes dark but for two thin bands of stars
drifting left, the near ones brighter and faster. Each band sits inside one
8-row screen strip, half a screen apart, so a frame sends only two strips; the
bands move to other strips each minute. The first touch only wakes the screen.

### Encoder LED

The focused part's color while the knob is in use (teal for the pad, amber for
the lead, brighter while editing), a purple flash on a patch load, and blinking
red when CPU is over 85%. Otherwise dark.

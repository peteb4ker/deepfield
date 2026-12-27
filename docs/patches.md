# Patches

The bank the board plays and the ideas not yet built. The patch data itself is
`PADS` and `LEADS` in `sketch.py`, and this file says what each patch is for. The
patch book reads both tables below.

Every patch but Sirens uses the same stereo voice: two saw, pulse, triangle, sine or
wavetable unison oscillators panned apart, detuned unevenly so the copies don't beat in step (`stereo_unison()`),
each with its own 24 dB low-pass filter. Unison groups add layers (an octave,
a fifth, or a whole chord) inside each oscillator at little CPU cost. Program
change numbers follow bank order ([decisions](decisions.md)).

## In the bank

| Part | PC | Name | Voice | Character |
|---|---|---|---|---|
| Pad | 1 | **Glow** | unison | Bright and thick: 12 saws (root and octave up) at 900 Hz, slow filter and pan drift. |
| Pad | 2 | **Abyss** | unison | Root and octave down for weight, darker (400 Hz, resonance 1.5) and slower (2.5 s attack, 5 s release). |
| Pad | 3 | **Dub** | chord | Each note plays a minor 7th chord with a short resonant filter blip. |
| Pad | 4 | **Pluck** | chord | Each note plays a minor add9 chord (root, minor 3rd, 5th, 9th): saw on the left, a 35% pulse on the right, a short resonant filter blip, amp decaying to silence in about 260 ms. |
| Pad | 5 | **Organ** | chord | A drawbar organ: triangles at the root, octave and twelfth, one copy a side ±5 cents apart, an 80 ms filter blip for the key click, a 250 ms decay to a 0.25 sustain. |
| Pad | 6 | **Keys** | chord | Electric-piano chords: a minor 7th, triangle on the left and sine on the right, a quick bright filter blip, and a 900 ms decay to silence. |
| Pad | 7 | **Strings** | unison | A string ensemble: 10 pulses (root and octave up) whose duty is swept by a 0.35 Hz LFO, left and right in opposite directions, for the shimmer. 600 ms attack. |
| Pad | 8 | **Bend** | wavetable | A saw that bends into a hollow pulse and back: 6 copies a side over ±14 cents, the two sides moving through the table in opposite directions at 0.13 Hz, over a sine an octave below, through a 1.4 kHz low-pass. 600 ms attack. |
| Pad | 9 | **Vowel** | wavetable | A choir-like pad: 6 copies a side over ±12 cents, gliding from vowel to vowel at 0.1 Hz, each side at its own place in the table, over a sine an octave below. 700 ms attack. |
| Lead | 1 | **Saw** | unison | 4 saws over ±7 cents into a 700 Hz filter at flat resonance, a 3.5-octave filter envelope, gentle vibrato. |
| Lead | 2 | **Hook** | unison | A supersaw: 8 copies over ±18 cents plus an octave up, bright, a fast filter envelope at flat resonance, light soft-clip drive. |
| Lead | 3 | **Sirens** | pair | Two saws detuned against each other by a 2.5 Hz LFO (±35 cents each), one filter at 500 Hz on their sum, then a soft-clip whose drive rises from 0.6 to 4.8 with velocity: near-sine when soft, warbling and gritty when hard. Mono at the source. |
| Lead | 4 | **Soft** | unison | Triangle on the left and sine on the right, lightly detuned, a warm low-pass, a 30 ms attack and slow vibrato. Sits behind a vocal. |
| Lead | 5 | **Vox** | wavetable | A sung lead: each note opens through the vowels over 700 ms, over a sine at the note's pitch. A 0.4 Hz LFO moves the vowel, and the pitch stays still. |

Every patch plays into the one space: a chorus, a dotted-8th echo timed to the clock, and a reverb, fixed at build time (`SPACE_*` in `sketch.py`, [decisions](decisions.md)).

A wavetable voice reads a table of 64 single cycles and moves through it for its
tone. The tables are computed by `bench/wavetables.py` into `wavetables/`, and
`TABLES` in `sketch.py` lists them.

## Ideas

These aren't built yet. Each has a recipe in AMY terms.

| Part | Name | Recipe |
|---|---|---|
| Pad | **Deep 9** | A minor 9th chord stab (root, minor 3rd, minor 7th, 9th): saw on the left, a 40% pulse on the right, a rounded filter blip, a 420 ms decay for the echo to carry. |
| Pad | **Poly stab** | A pulse chord stab (duty 0.3 both sides), a minor 7th, a snappy filter envelope over 3.5 octaves, a 180 ms decay to a 0.3 sustain. |
| Pad | **String pluck** | A plucked string per side (AMY `KS`), plucked at different points left and right for width, through a 24 dB low-pass. Three tunings: bright (feedback 0.997, 3 kHz), muted (0.990, 1.2 kHz, 150 ms release) and long (0.999, 4 kHz, 1.5 s release). |
| Pad | **Air** | Triangle unison, wide (±25 cents), with octave and fifth layers. A gentle high-pass keeps it above the mix. |
| Lead | **Reed** | Narrow pulse (duty about 0.25) into a band-pass or resonant low-pass for a nasal, woody tone. Delayed vibrato that fades in over about 400 ms. |

## Open checks for the ideas

- **Reed** needs a check that an envelope on the vibrato LFO's amp fades the
  vibrato in.
- **Any new chord stab** replaces the pad and plays on the pad synth. Measure a
  held chord with the lead on top with `amy.render_load()` while the sequencer
  plays.

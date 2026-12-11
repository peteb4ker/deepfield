# Patches

The bank the board plays and the ideas not yet built. The patch data itself is
`PADS` and `LEADS` in `sketch.py`; this file says what each patch is for. The
patch book reads both tables below.

Every patch uses the same stereo voice: two saw, pulse or triangle unison
oscillators panned apart on an interleaved detune grid (`stereo_unison()`),
each with its own 24 dB low-pass filter. Unison groups add layers (an octave,
a fifth, or a whole chord) inside each oscillator at little CPU cost. Program
change numbers follow bank order ([decisions](decisions.md)).

## In the bank

| Part | PC | Name | Voice | Aiming at | Character |
|---|---|---|---|---|---|
| Pad | 1 | **Glow** | unison | Ben Böhmer, Lane 8 | Bright and thick: 12 saws (root and octave up) at 900 Hz, slow filter and pan drift. |
| Pad | 2 | **Abyss** | unison | Afterlife, Colyn breakdowns | Root and octave down for weight, darker (400 Hz, resonance 1.5) and slower (2.5 s attack, 5 s release), a long dark reverb, less chorus. |
| Pad | 3 | **Dub** | chord | Afterlife, dub techno | Each note plays a minor 7th chord. A short resonant filter blip into long dotted-8th echo repeats that fade into the reverb. |
| Pad | 4 | **Pluck** | chord | Einmusik | Each note plays a minor add9 chord (root, minor 3rd, 5th, 9th): saw on the left, a 35% pulse on the right, a short resonant filter blip, amp decaying to silence in about 260 ms, dotted-8th echo. |
| Pad | 5 | **Organ** | chord | Kerri Chandler | A drawbar organ: triangles at the root, octave and twelfth, one copy a side ±5 cents apart, an 80 ms filter blip for the key click, a 250 ms decay to a 0.25 sustain, chorus and a light echo. |
| Lead | 1 | **Saw** | unison | General | 4 saws over ±7 cents, 60 ms glide, a 3.5-octave filter envelope, gentle vibrato. |
| Lead | 2 | **Hook** | unison | Colyn | A supersaw: 8 copies over ±18 cents plus an octave up, bright, a fast filter envelope, light soft-clip drive, 30 ms glide. |
| Lead | 3 | **Sirens** | pair | Einmusik ("Sirens", the lead from 1:38) | Two saws detuned against each other by a 2.5 Hz LFO (±35 cents each), one filter at 500 Hz on their sum, then a soft-clip whose drive rises from 0.6 to 4.8 with velocity: near-sine when soft, warbling and gritty when hard. Mono at the source. |

All patches in the bank use a dotted-8th echo timed to the clock.

## Ideas

Not built. Each names its references and a recipe in AMY terms.

| Part | Name | Aiming at | Recipe |
|---|---|---|---|
| Pad | **Strings** | Einmusik, Lane 8 | Pulse unison with PWM: each side's duty swept by an LFO in opposite directions, for a string-ensemble shimmer. Brighter, 600 ms attack, heavy chorus. |
| Pad | **Air** | Sebastien Leger, Colyn intros | Triangle unison, wide (±25 cents), with octave and fifth layers. A gentle high-pass keeps it above the mix. Long, bright reverb. |
| Lead | **Reed** | Sebastien Leger | Narrow pulse (duty about 0.25) into a band-pass or resonant low-pass for a nasal, woody tone. Delayed vibrato that fades in over about 400 ms. 90 ms glide. |
| Lead | **Soft** | Ben Böhmer, Einmusik | Triangle and sine, lightly detuned, a warm low-pass, 30 ms attack, slow vibrato, 120 ms glide. Sits behind a vocal. |

## Open checks for the ideas

- **Strings:** whether `duty` modulation works on a pulse unison cluster.
- **Reed:** whether an envelope on the vibrato LFO's amp fades the vibrato in.
- **Any new chord stab** replaces the pad and shares the pad bus; measure a
  held chord with the lead on top with `amy.render_load()` while the sequencer
  plays.

# Changelog

What changed in each version, in sound or behavior, newest first. The version
is `VERSION` in `sketch.py`.

## v0.50 (2026-12-27)

- Bend, a new drifting pad on PC 8: a saw that bends into a hollow pulse and
  back, left and right in opposite directions.
- Vowel, a new drifting pad on PC 9: choir-like, gliding from vowel to vowel.
- Vox, a new lead on PC 5: each note opens through the vowels over 700 ms.
- On Bend and Vowel, CC 76 also sets how far the tone moves.
- The three play wavetables, which `scripts/push.sh` copies to the board and the
  sketch loads at boot. A table that won't load leaves its patches playing a saw.

## v0.49 (2026-12-24)

- A harder note is brighter. Velocity opens the filter by up to 1.5 octaves over
  its range on every patch but Sirens, and a note at velocity 100 sounds as it did.
- Leads hold two notes, so a note that overlaps the next no longer cuts it about
  18 dB down.
- The sustain pedal holds the leads.
- CC 74 at 0 closes Soft by 1 octave and Sirens by half an octave, so they get
  darker and stay audible. Saw and Hook still close by 2.
- CC 123 and CC 120 silence a held pad. Before, its notes sounded on until they
  were replaced.

## v0.48 (2026-12-13)

- Every unison patch is detuned unevenly. The right side's copies spread over
  0.73 of the left's detune and sit 0.155 of it higher, so no two copies line up
  and a held note no longer has a periodic, flanging sweep. Saw and Hook levels
  rise about 0.8 dB and 0.5 dB to keep the bank matched.

## v0.47 (2026-12-13)

- Keys, a new chord stab on pad PC 6: electric-piano minor 7th chords, triangle
  on the left and sine on the right, with a quick bright attack and a 900 ms
  decay.
- Strings, a new drifting pad on PC 7: a pulse string ensemble with the octave
  up, its duty swept left and right against each other at 0.35 Hz for a
  shimmer, with a 600 ms attack.
- Soft, a new lead on PC 4: triangle and sine, a warm low-pass, a 30 ms
  attack, slow vibrato and a 120 ms glide.
- Saw, Hook and Soft no longer glide, so each note starts on its own pitch.
- Saw and Hook run at flat resonance (0.7, down from 1.8 and 1.0). Saw's cutoff
  rises from 350 Hz to 700 Hz to keep its brightness and its CC 74 range, and
  both levels are raised to match the bank.
- The patch browse narrows its blocks so all seven pads fit the box.

## v0.46 (2026-12-12)

- No sound change for a patched input that's on. Each CV input is now on or off,
  set from its jack on the CV page. An input that's off reads 0 V for every
  route, the cutoffs included. With nothing saved, both inputs start off, so a
  routing saved before v0.46 does nothing until its input is turned on.
- The jacks on the CV and System pages show each input's state: a filled
  circle while it's on, an empty one while it's off.
- While an input is on, the CV page shows its voltage to 0.1 V and what the
  route under the cursor adds at it.

## v0.45 (2026-12-12)

- No sound change. CC 74 is the lead's filter cutoff, so the panel now names it
  `cutoff` and shows the same low-pass pictogram as the pad's.
- The space's macros run in the order of the effects chain, on the rail, the
  knob's loop and the CV page: chorus, echo, reverb.

## v0.44 (2026-12-12)

- No sound change. The header is one line: the tempo at 1x, then `BPM` and
  `INT` or `EXT`. Under it, the rail takes 70 px of the home screen and the
  scene 46 px.
- Each rail row is its name and a slot per macro: the pictogram at 2x over a
  meter of its value. A focused macro's word replaces its row's name.
- Names and labels are a lowercase pixel font with ascenders and descenders:
  on the rail, the modal's title strip and the menu. The header and big values
  keep their capitals and digits.

## v0.43 (2026-12-12)

- No sound change. The home screen is one scene over a rail of three zones:
  pad, lead and space. The rail carries every live macro, so the panel now
  reaches pad cutoff (CC 71), reverb (CC 91), chorus (CC 93) and, on a chord
  stab, length (CC 76). Echo sits in the space's row.
- The knob's loop runs the rail row by row, with nine stops.
- In the scene, reverb hazes the sky and chorus doubles the moons.
- The encoder LED is cold blue while a space macro has the focus.

## v0.42 (2026-12-12)

- One hold goes home from anywhere in the menu, the CV cells included (before:
  one level back per hold, so two holds from the cells). In an open CV cell the
  first hold still puts the cell back and closes it.

## v0.41 (2026-12-12)

- System and CV are one menu under a `SYS | CV` tab strip. Hold on home opens
  the System tab, and turning on the tabs flips between the pages. Press goes
  in a level (into CV's cells, then into a cell) and hold comes back out one.
  Turning no longer runs from the System page into the CV cells.
- The System page is drawn like the CV page: small header, the CV ins by their
  jacks, the version in the footer.

## v0.40 (2026-12-12)

- Both parts play into one space: one chorus, one dotted-8th echo and one
  reverb, fixed at build time. Patches no longer carry their own effects:
  Abyss's long dark reverb, Dub's long echo and the lead's own echo and reverb
  are gone, replaced by the shared space. The lead now has chorus.
- New CCs: 71 pad cutoff (2 octaves either way), 91 reverb and 93 chorus
  (from the space as built up to their maximum). CC 75 throws the shared echo,
  so it now repeats the pad as well as the lead.
- CC 76 on a chord stab sets its length and filter-envelope depth together
  (shorter and duller below 64, longer and more open above).
- Grit (CC 77) drives a soft-clip on the lead voice itself, so it no longer
  touches the pad. Sirens is turned up about 3 dB to make up for its old EQ
  boost.
- CV adds to the reverb and chorus too. The CV page's tree adds a SPACE part
  (echo, reverb, chorus) and scrolls with the cursor.

## v0.39 (2026-12-12)

- The CV page is a tree: targets under PAD and LEAD with their pictograms, by
  CV1 and CV2 jacks. Each cell draws where its route puts the target (offset,
  the 0–5 V sweep, and a live tick for the CV now), and a footer names the
  route under the cursor. An open cell's title names the whole route and draws
  its sweep large.

## v0.38 (2026-12-11)

- CV1 and CV2 are routable: each adds to the pad's cutoff and drift and the
  lead's bright, echo and grit through an amount and an offset, set on a new
  CV page beside System and saved on the board.
- With no routing saved, CV does nothing. CV1 no longer sweeps the pad
  cutoff by default: route CV1 to pad cutoff at +100 %, offset −50 % for the
  old sweep.
- The pad filter sits at each patch's cutoff with no CV (before: at the
  cutoff only with CV1 at 2.5 V, and 2 octaves below it at 0 V).

## v0.37 (2026-12-10)

- Organ chord stab in the pad bank (PC 5 on ch 1): triangles at the root,
  octave and twelfth, a key-click filter blip, chorus and a light echo.

## v0.36 (2026-12-10)

- The screensaver has a second band of stars, half a screen from the first.

## v0.35 (2026-12-10)

- After 1 minute untouched the panel goes dark but for a band of drifting
  stars, which moves to another screen strip each minute. Replaces the dimmed
  home screen after 2 minutes.

## v0.34 (2026-12-10)

- A warning triangle in the panel's top-right corner shows while the board runs
  the last good sketch.

## v0.33 (2026-12-10)

- A sketch that won't load falls back to the last good one
  (`sketch_good.mpy`), which `scripts/push.sh` saves after each push that runs.

## v0.32 (2026-12-10)

- Pluck chord stab in the pad bank (PC 4 on ch 1): a minor add9 chord, saw left
  and pulse right, a short resonant filter blip and a dotted-8th echo.

## v0.31 (2026-12-10)

- The patch name is the part's focus target on the panel; the `PAD` and `LEAD`
  tags are gone.

## v0.30 (2026-12-10)

- A patch browse shows the part's MIDI channel and the browsed patch's program
  change.

## v0.29 (2026-12-10)

- The edit modal takes style C, "pocket LCD": a double frame with a hard shadow
  and an inverse title strip.

## v0.28 (2026-12-10)

- Meters tick at 0: drift, echo and grit from the left, bright around the
  center. The patch browse uses the modal box.

## v0.27 (2026-12-10)

- Setting a macro opens a modal box over the dimmed screen. No PRESS/HOLD hint
  bar.

## v0.26 (2026-12-10)

- No focus bar. The picture holds still only while an edit is open.

## v0.25 (2026-12-10)

- The moons and the creature's eyes hold still while the knob is in use.

## v0.24 (2026-12-10)

- The screen holds still while the knob is in use.

## v0.23 (2026-12-10)

- The panel sends only the 8-row screen strips that changed.

## v0.22 (2026-12-10)

- No CPU readout on the home screen (it's on the System page).

## v0.21 (2026-12-10)

- The board runs the sketch compiled to `.mpy`, through the loader
  `board/sketch.py`.

## v0.20 (2026-12-10)

- The panel's animations pause while the knob is in use.

## v0.19 (2026-12-10)

- Macro tags are pictograms that open to words on focus.

## v0.18 (2026-12-10)

- Pushes work while the sequencer plays, because `push.sh` quiets the panel
  during a push.

## v0.17 (2026-12-10)

- After a CPU failsafe the board rebuilds its sounds and plays again about 1 s
  after the warning tones.

## v0.16 (2026-12-10)

- The pad holds 4 notes, not 6; a 5th steals the oldest. The pedal and
  all-notes-off reach both parts.

## v0.15 (2026-12-10)

- The unison lead is split into one synth per stereo side, so the two sides
  render on different cores. Same sound, more CPU headroom.

## v0.14 (2026-12-10)

- The tempo follows a clock change in about 1.5 s.

## v0.13 (2026-12-10)

- The tempo reads correctly under MIDI clock. The clock source reads `EXT`.

## v0.12 (2026-12-09)

- A lighter panel: CV noise no longer redraws the home screen, and garbage
  collection runs only at quiet moments. The firmware's drum kit is freed at
  boot.

## v0.11 (2026-12-09)

- The little-worlds panel. The tempo is measured from the sequencer's tick
  rate.

## v0.10 (2026-12-09)

- Follows MIDI clock: echo times and the pad's drift lock to the tempo.
- Dub chord stab in the pad bank (PC 3 on ch 1).
- The panel runs on its own timer.

## v0.9 (2026-12-09)

- Expression CCs 74–77: lead brightness, echo throw, pad movement, grit.
- The front panel: OLED and push encoder (`ui.py`).

## v0.8 (2026-12-07)

- Program changes load the sketch's own patches, numbered from 1, instead of
  AMY's presets.

## v0.7 (2026-12-06)

- Sounds as data: pads Glow and Abyss, leads Saw, Hook and Sirens.
- A soft-clipper on each bus, at volume 3.4.

## v0.6 (2026-11-28)

- CV1 sweeps the pad filter. A slower, shallower filter LFO.

## v0.5 (2026-11-28)

- A thicker, brighter pad: an octave unison layer, a higher cutoff and a high
  shelf.

## v0.4 (2026-11-28)

- Partial velocity sensitivity: pad 0.2, lead 0.25.

## v0.3 (2026-11-28)

- Custom stereo unison pad and lead, a hot output, pad filter and pan
  movement.

## v0.1 (2026-11-28)

- Juno patches 101 (pad, ch 1) and 32 (lead, ch 2) with shared effects.

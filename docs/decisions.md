# Decisions

The sound, behavior and project choices in force, grouped by area. When an
[issue](https://github.com/peteb4ker/deepfield/issues) needs a choice, the
choice is signed off on the issue and recorded here before anything is built. When a decision replaces another, its row is rewritten and
dated again. [CHANGELOG](../CHANGELOG.md) records what each version changed.
How each decision works in detail lives in the linked docs.

## Scope

| Since | Decision |
|---|---|
| 2026-12-10 | **A small bank of patches, decided at build time.** The AMYboard can be set up in almost any way, and deepfield makes those choices in `sketch.py`. You pick a patch, play it, and shape it with a handful of controls. A new option becomes a build-time choice, such as a patch or a constant, rather than a live parameter or a panel menu. |
| 2026-11-28 | **The AMYboard plays stereo poly parts: pads, leads and chord stabs.** Bass and mono plucks come from other modules in the case. |
| 2026-12-09 | **At most two parts: a pad on ch 1 and a lead on ch 2.** Chord stabs live in the pad bank, so picking one replaces the pad. |
| 2026-11-28 | **The repo owns `sketch.py`.** AMYboard Online never writes to the board. |

## Sound

| Since | Decision |
|---|---|
| 2026-11-28 | **The sound target and design rules are in [sound](sound.md).** Patches and docs name no artists or tracks as references. |
| 2026-11-28 | **Stereo first.** Mono compatibility isn't a design constraint: the two sides are detuned and modulated against each other freely. Sirens is the exception: mono at the source, stereo from the space. |
| 2026-12-11 | **One fixed space for both parts:** one chorus, echo and reverb, set at build time in `sketch.py` (`SPACE_*`). No patch sets effects. AMY's effects are per bus with no sends, so a shared reverb puts both parts on one bus. ([#32](https://github.com/peteb4ker/deepfield/issues/32)) |
| 2026-11-28 | **Partial velocity sensitivity:** pad 0.2, lead 0.25, chord stabs 0.3. |
| 2026-12-02 | **Patches in a bank play at the same loudness** (K-weighted, measured in the simulator). Trims go in each patch's `level`. |
| 2026-12-10 | **The pad's LFOs are to be decorrelated** across voices, so chord notes don't drift in lockstep. Not built: blocked on AMY ([#7](https://github.com/peteb4ker/deepfield/issues/7)). |
| 2026-12-27 | **Deepfield has no sampler instrument, and wavetables are allowed**, ready-made ones included. A sampler elsewhere in the rack covers recorded sounds. A table from outside needs a license that fits this public repo. |
| 2026-12-13 | **Unison copies are detuned unevenly in every patch**, the right side's spread narrower and shifted from the left's, so a held note doesn't flange. |
| 2026-12-13 | **The leads don't glide, and Saw and Hook run at flat resonance (0.7).** The two together gave a whooping attack on each new note. ([#8](https://github.com/peteb4ker/deepfield/issues/8)) |
| 2026-12-24 | **Overlapping lead notes both sound.** Each lead holds two voices, so a note played before the last one's release keeps its own level. ([#6](https://github.com/peteb4ker/deepfield/issues/6)) |

## Bank

| Since | Decision |
|---|---|
| 2026-11-28 | **A small bank of switchable pads and leads**, chosen by program change. The contents are in [patches](patches.md). |
| 2026-12-07 | **Program changes load the sketch's own patches in bank order, numbered from 1.** A new patch takes the next number. PC 0, or a number with no patch, keeps the sound that's playing. AMY's built-in presets never stay loaded. |
| 2026-12-06 | **The board boots on Abyss (pad) and Hook (lead).** |
| 2026-12-13 | **Keys and Strings join the pad bank as PC 6 and 7, and Soft joins the leads as PC 4**, picked by ear from simulator renders. ([#8](https://github.com/peteb4ker/deepfield/issues/8)) |
| 2026-12-27 | **The pad bank holds up to 9 patches.** Bend and Vowel join it as PC 8 and 9, and Vox joins the leads as PC 5. |

## Control

| Since | Decision |
|---|---|
| 2026-11-28 | **Live control is MIDI notes, program changes and a few CCs from the sequencer, plus 2 CV inputs.** The full map is in [control-map](control-map.md). |
| 2026-12-11 | **A fixed set of expression CCs per part, on ch 1 or 2:** pad 71 cutoff and 76 movement; lead 74 cutoff and 77 grit; the space 93 chorus, 75 echo and 91 reverb, listed and laid out in the order of AMY's effects chain. Each effect CC runs from the space as built at 0 to its maximum at 127. On a chord stab, 76 sets length and filter-envelope depth together. Grit drives the lead voice's own clip, so the pad stays clean. A CC does the same job on every patch of its part, and a program change keeps the CC values. ([#32](https://github.com/peteb4ker/deepfield/issues/32)) |
| 2026-12-11 | **CV1 and CV2 are routed per target through an attenuverter set on the panel:** each of pad cutoff, pad drift, lead cutoff, lead grit, and the space's chorus, echo and reverb takes an amount and an offset from each input (−100 to +100 %, 5 % steps), added to its MIDI value. 0 V adds nothing. The routing belongs to the part and stays through program changes. ([#26](https://github.com/peteb4ker/deepfield/issues/26)) |
| 2026-12-11 | **The CV routing is set and saved on the board from the panel, never at build time.** With no saved routing, CV does nothing. ([#26](https://github.com/peteb4ker/deepfield/issues/26)) |
| 2026-12-12 | **Each CV input is turned on or off by hand on the CV page, which patches it into the instrument.** An empty jack reads about 1.41 V, and the board can't sense a cable. An input that's off reads 0 V everywhere. With nothing saved, both inputs start off. ([#48](https://github.com/peteb4ker/deepfield/issues/48)) |
| 2026-12-09 | **The board follows the sequencer's MIDI clock.** The space's echo keeps a dotted 8th; the pad's filter and pan drift run one cycle per 8 bars. |
| 2026-12-24 | **A beat-timed pump on the pad may be added as an option that's off by default**, for a rack without its own sidechain. Not built. |

## Output and CPU

| Since | Decision |
|---|---|
| 2026-12-02 | **AMY's soft-clipper on the shared bus catches the peaks** (drive 0.7), with the bus volume set so its ceiling lands just under full scale. The output runs hot and is trimmed at the mixer. |
| 2026-12-11 | **Plan for 4 concurrent notes.** Every patch, CPU budget and measurement works to 4 notes held at once on the pad part, with the lead on top. |
| 2026-12-10 | **The pad holds 4 voices**, for CPU headroom: a full Abyss or Glow chord with Hook on top peaks about 0.78, against 0.92 at 6 voices. Chord stabs hold 2. |
| 2026-12-10 | **After a CPU failsafe the sketch rebuilds its sounds** about 1 s after the warning tones and plays on. |
| 2026-12-09 | **The sketch frees everything the firmware builds that the patches don't use**, starting with the drum kit on ch 10. |

## Reliability

| Since | Decision |
|---|---|
| 2026-12-12 | **The front panel is part of the module:** deepfield needs its screen and rotary knob. A failing panel turns itself off, so the board keeps playing from MIDI and CV. |
| 2026-12-10 | **A sketch that won't load falls back to the last good one**, and the panel shows a warning triangle in its top-right corner while it does. |

## Front panel

The panel's behavior in full is in [control-map](control-map.md).

| Since | Decision |
|---|---|
| 2026-12-11 | **Turn, press and hold:** turn moves the focus along the rail, row by row, through every macro (a long loop is fine), press edits, hold goes back or opens the system page. Unconfirmed edits close after 8 s. ([#43](https://github.com/peteb4ker/deepfield/issues/43)) |
| 2026-12-11 | **The home screen is a short scene over a rail of three zones, 60/40 controls to scene:** a 46 px scene holds the pad's dunes, moons and stars, the lead's hopping creature with echo ghosts, and the space's reverb haze and chorus-doubled moons. The 70 px rail's pad, lead and space rows carry every live macro: cutoff and drift (length on a chord stab); cutoff and grit; chorus, echo and reverb, in the order of the effects chain. Each row has its name at 1x and a slot per macro: its pictogram at 2x over a meter of its value. A focused macro's word takes the place of its row's name. The macros are drawn as what they do. ([#43](https://github.com/peteb4ker/deepfield/issues/43)) |
| 2026-12-11 | **Macros are pictograms; the focused one's word shows in its row's name place:** a low-pass slope (either part's cutoff, CC 71 and CC 74, named alike), a wave (drift), a decaying envelope (length), teeth (grit), echo taps (echo), a wash (reverb), two waves (chorus). ([#43](https://github.com/peteb4ker/deepfield/issues/43)) |
| 2026-12-10 | **The patch name is the part's focus target.** No focus bar: the inverse plate shows the focus. |
| 2026-12-10 | **An edit is a modal box in style C, "pocket LCD"**, for macros and patch browses alike. No PRESS/HOLD hint bar. A patch browse shows the part's channel and the browsed patch's program change. |
| 2026-12-10 | **A meter's tick marks 0:** at the left for a unipolar value (drift, echo, grit), in the center for a bipolar one (the cutoffs and length, shown as -64..+63). |
| 2026-12-10 | **The animation runs while moving between items and holds still only while an edit is open.** |
| 2026-12-09 | **Pressing on the patch that's already playing only closes the browse**, so it never cuts held notes. The knob accelerates with turning speed. |
| 2026-12-11 | **No beat display; the header is one line:** the tempo at 1x, then `BPM` and its source, `EXT` while MIDI clock drives it, `INT` otherwise. ([#43](https://github.com/peteb4ker/deepfield/issues/43)) |
| 2026-12-10 | **No CPU on the home screen.** It's on the System page; the encoder LED blinks red near overload. |
| 2026-12-09 | **CV noise doesn't redraw the home screen**: CV redraws it only when the star count changes. |
| 2026-12-11 | **CV routing is a separate page beside System:** every target by CV1 and CV2; a cell opens in the modal box to set its amount, then its offset. ([#26](https://github.com/peteb4ker/deepfield/issues/26)) |
| 2026-12-12 | **The CV page is a tree by part, its cells drawn as where each route puts its target:** targets under PAD, LEAD and SPACE with their pictograms, four rows at a time, scrolling with the cursor, CV1 and CV2 as columns headed by jacks. A cell shows the offset as a thin line from the MIDI value, the 0–5 V sweep as a thick span, and a live tick for the CV now. The cursor lights its row and jack, and a footer names the route with its amount and offset. While an input is on, the footer also shows its voltage and what the route adds at it, with nothing masked. The jacks are the inputs' switches: a filled circle while on, an empty one while off, on the CV and System pages. An input that's off also dims its column. ([#35](https://github.com/peteb4ker/deepfield/issues/35), [#32](https://github.com/peteb4ker/deepfield/issues/32), [#48](https://github.com/peteb4ker/deepfield/issues/48)) |
| 2026-12-12 | **System and CV are one menu under a `sys \| cv` tab strip, drawn alike.** Hold on home opens the System tab. On the tabs, turn picks the page and press goes in a level, to CV's cells and then a cell, or home from `sys`. One hold goes home from anywhere in the menu, except in an open CV cell, where the first hold puts the cell back and closes it and the next goes home. The focused tab is the inverse plate. The footers show no button hints. ([#39](https://github.com/peteb4ker/deepfield/issues/39), [#41](https://github.com/peteb4ker/deepfield/issues/41)) |
| 2026-12-10 | **Screensaver after 1 minute untouched:** dark but for two bands of drifting stars, each inside one 8-row screen strip, moving to other strips each minute. The first touch only wakes it. |
| 2026-12-11 | **Names and labels in a lowercase pixel font** with ascenders and descenders, on the rail, the modal's title strip and the menu; the header and big values keep their capitals and digits. ([#43](https://github.com/peteb4ker/deepfield/issues/43)) |
| 2026-12-11 | **Encoder LED at half brightness:** the focused zone's color while the knob is in use (teal pad, amber lead, cold blue space), a purple flash on a patch load, red near CPU overload, otherwise dark. ([#43](https://github.com/peteb4ker/deepfield/issues/43)) |

## Project

| Since | Decision |
|---|---|
| 2026-12-10 | **A sound-first project page on GitHub Pages**, rebuilt by Actions on every push to `main` and generated entirely from the code and docs: a simulator render of every patch, the panel screens drawn by `ui.py`, the bank, the controls, the patch book PDF and links to the docs. |
| 2026-12-10 | **Every push and pull request runs the full test suite** in GitHub Actions. |
| 2026-12-12 | **A `Why it exists` section in the README, shown on the project page under the header.** It says a rack pays to simplify for sounds like warm stereo pads, and that deepfield takes an opinionated approach to AMYboard application and synth design ([#53](https://github.com/peteb4ker/deepfield/issues/53)). |
| 2026-12-12 | **Contributions are welcome**, said in the README's `Contributing` section and under the project page's header buttons, the fourth of which, `Ideas and issues`, links to the issues ([#51](https://github.com/peteb4ker/deepfield/issues/51)). |
| 2026-12-11 | **Public on GitHub as `deepfield`, MIT licensed**, with commits under the GitHub noreply address. The docs hold facts and decisions, with no names, quotes or opinions, in a straightforward, neutral and warm voice ([project-docs skill](../.claude/skills/project-docs/SKILL.md), [#45](https://github.com/peteb4ker/deepfield/issues/45)). |

# Control map

Every MIDI, CV and front-panel control, and what each one does. The sketch
follows this file. If they disagree, the sketch is fixed, or this file changes
with a recorded [decision](decisions.md).

## Playing it

Deepfield is controlled with its rotary knob, its two CV inputs or MIDI. It
has two independent voices that you can play at the same time, the pad on MIDI
channel 1 and the lead on MIDI channel 2.

### Pad

The pad plays on MIDI channel 1, up to 4 notes at once, or 2 chords on a chord
stab.

| Control | MIDI |
|---|---|
| Patch | Program change: 1 Glow, 2 Abyss, 3 Dub, 4 Pluck, 5 Organ |
| Cutoff | CC 71 |
| Drift | CC 76. On a chord stab it sets the length |

### Lead

The lead plays on MIDI channel 2, one note at a time, gliding between notes.

| Control | MIDI |
|---|---|
| Patch | Program change: 1 Saw, 2 Hook, 3 Sirens |
| Cutoff | CC 74 |
| Grit | CC 77 |

### Space

Both parts play through the same chorus, echo and reverb.

| Control | MIDI |
|---|---|
| Chorus | CC 93 |
| Echo | CC 75 |
| Reverb | CC 91 |

The CCs work on either channel. CC 64 holds notes and CC 123 stops them. MIDI
clock sets the tempo, and without it the tempo is 124 BPM. The knob sets every
control in these tables, and CV1 and CV2 reach them through the
[CV page](control-map.md#cv-page).

## MIDI and CV

| Input | Target | Range / behavior |
|---|---|---|
| MIDI ch 1 notes | Pad (synth 1) | 4-voice poly, and a 5th note steals the oldest. Velocity sensitivity is 0.2, so the softest note is about 12 dB down. A chord stab (Dub, Pluck, Organ) holds 2 voices, each playing a whole chord, at sensitivity 0.3 (about 18 dB down) |
| MIDI ch 2 notes | Lead (synth 2, and its right side on synth 18 through a note map) | Mono with glide. Velocity sensitivity is 0.25, so the softest note is about 15 dB down |
| Program change, ch 1 | Pad: 1 Glow, 2 Abyss, 3 Dub, 4 Pluck, 5 Organ (`PAD_BANK`) | Rebuilds the pad, cutting held notes, then re-applies the CCs. A chord stab replaces the pad (same synth). PC 0 or past the end of the bank keeps the current pad. Boots on Abyss |
| Program change, ch 2 | Lead: 1 Saw, 2 Hook, 3 Sirens (`LEAD_BANK`) | Rebuilds the lead, cutting a held note, then re-applies the CCs. PC 0 or past the end keeps the current lead. Boots on Hook |
| CC 71, ch 1 or 2 | Pad cutoff | 2 octaves below the patch's cutoff at 0, as designed at 64, 2 octaves above at 127 |
| CC 76, ch 1 or 2 | Pad movement | On the drifting pads, the depth of the filter and pan drift: still at 0, as designed at 64, double at 127. Abyss drifts more than Glow. On the chord stabs, length and filter-envelope depth together, the envelope times (all but the attack) ÷3 and the sweep ÷2 at 0, as designed at 64, ×3 and ×2 at 127 |
| CC 74, ch 1 or 2 | Lead cutoff | 2 octaves below the patch's cutoff at 0, as designed at 64, 2 octaves above at 127 |
| CC 77, ch 1 or 2 | Lead grit | The lead voice's own soft-clip drive, from the patch's (1 on a clean lead) at 0 to 6 at 127, with the lead turned down to match, so loudness stays within about 0.5 dB. The pad is untouched |
| CC 93, ch 1 or 2 | Space chorus | Chorus level, from the space as built (0.4) at 0 to 1 at 127 |
| CC 75, ch 1 or 2 | Space echo throw | Echo level and feedback rise together, from the space as built (0.2, 0.45) at 0 to level 0.7 and feedback 0.75 at 127. The tail still dies away |
| CC 91, ch 1 or 2 | Space reverb | Reverb level, from the space as built (0.35) at 0 to 0.8 at 127 |
| CC 64, ch 1 or 2 | Sustain pedal | Holds the part's notes; reaches both sides of the lead |
| CC 123, ch 1 or 2 | All notes off | Releases every note of the part, both sides of the lead |
| MIDI ch 3–16 | Nothing | Ignored, because no synth listens on them |
| MIDI clock (F8, FA, FC) | Tempo | The space's echo keeps a dotted 8th at the clock's tempo; the drifting pads' filter and pan drift run one cycle per 8 bars. The board picks up a new tempo within about 1–2 s. With no clock, the tempo is 124 BPM |
| CV1, CV2 | Whatever the CV page routes them to | Nothing until the input is turned on and routed. See [CV routing](#cv-routing) |

## CV routing

Each target takes an attenuverter from each CV input. It has an amount and an
offset, each −100 to +100 % of the target's full range in 5 % steps. The target
is its MIDI value plus, for each input, amount × volts / 5 V + offset, clamped to
its range. 0 V adds nothing, so at +100 % a 0–5 V source sweeps the whole range
upward.

### Turning an input on

Each CV input is on or off, and turning it on is how you patch it into the
instrument. This works around a hardware limit: the board can't sense whether
a cable is plugged in, and an empty jack reads about 1.41 V rather than 0 V
([hardware](hardware.md#cv-inputs)). An input that's on adds what it reads to
its routes, 1.41 V included, so turn an input on when a cable is in it and off
when it isn't.

- An input that's off reads 0 V for every route, the cutoffs included.
- You turn an input on or off from its jack on the CV page. The setting is
  saved with the routing, so the board starts with its inputs as you left them,
  with or without the panel.
- With nothing saved, both inputs start off.

| Target | Full range | How CV reaches it |
|---|---|---|
| Pad cutoff | 4 octaves (0.8 oct/V at 100 %) | Inside AMY: the pad filter's `ext0`/`ext1`, every audio block |
| Pad drift | CC 76's range | From the timer, about 15 times a second, as the CC moves it. No effect on the chord stabs |
| Lead cutoff | CC 74's range, 4 octaves (0.8 oct/V at 100 %) | Inside AMY: the lead filter's `ext0`/`ext1`, every audio block |
| Lead grit | CC 77's range | From the timer, as the CC moves it |
| Space chorus | CC 93's range | From the timer, as the CC moves it |
| Space echo | CC 75's range | From the timer, as the CC moves it |
| Space reverb | CC 91's range | From the timer, as the CC moves it |

- The routing belongs to the part, so a program change keeps it.
- You set it on the panel's CV page. It's saved on the board in
  `/user/current/cv_routing.txt` when a cell closes or an input is turned on or
  off. `sketch.py` has no routing of its own, so with no saved file, CV does
  nothing. If the file can't be
  read, the board ignores it and boots with no routing.
- Pad cutoff at CV1 +100 %, offset −50 % gives 2 octaves below to 2 above the
  patch's cutoff over 0–5 V, centered at 2.5 V.

## Front panel

| Action | Does |
|---|---|
| Turn | Moves the focus along the rail, row by row: the pad's name, cutoff, drift (length on a chord stab), the lead's name, cutoff, grit, then the space's chorus, echo and reverb (the order of the effects chain) |
| Press | Opens an edit on the focused item. On a patch name, turn to browse and press to load it, like a program change, keeping the CCs. Pressing on the patch that's already playing closes the browse. On a macro, turn to set it live, like the CC, and press when you're done. Fast turns take steps of 2, 4 or 8 |
| Hold | Goes back. It cancels a browse, or puts a macro back where its edit began. Otherwise it opens the menu on its System tab |

An edit closes after 8 s untouched.

### Menu

The menu has two pages, System and CV, under a `sys | cv` tab strip. Both
pages share the rule under the tabs and the footer rule. Press goes in a level,
and hold goes home from anywhere in the menu except an open cell.

| Where | Turn | Press | Hold |
|---|---|---|---|
| The tabs | Picks the page, shown whole | On `sys`, goes home. On `cv`, goes into its cells | Goes home |
| The CV cells | Moves the cursor | Opens the cell | Goes home |
| An open cell | Sets the amount, then the offset | Moves to the offset, then closes and saves | Puts both values back and closes. The next hold goes home |

While the focus is on the tabs, the page's tab is the inverse plate. While the
focus is inside the page, its tab opens into the page like a folder tab. Hold on home
always opens the System tab. Going back into the CV cells puts the cursor
where it was left.

### System page

The System page shows CPU with its warning mark, CV1 and CV2 by their jacks
with their volts, the held notes per part and the tempo. An input that's off
has an empty jack and reads `off`. The version is in the
footer.

![The System tab](screens/system.png)

### CV page

The CV page lists the targets as a tree under their part, each with its
pictogram. The pad has cutoff and drift, the lead has cutoff and grit, and the
space has chorus, echo and reverb. Two columns, headed by the CV1 and CV2
jacks, hold the routes. Four rows fit, and the page scrolls with the cursor. A
part's header sits over the first of its rows on screen, and a bar on the left
edge shows where you are in the list.

![The CV tab, the focus on the tabs](screens/cv-tab.png)
![In the CV page, the cursor on cv1 > pad cutoff](screens/cv.png)
![The CV2 jack under the cursor, CV2 off](screens/cv-jack.png)
![CV page with a cell open](screens/cv-cell.png)

- **A jack** is its input's switch. Press on it to turn the input on or off.
  The jack is a filled circle while its input is on and an empty circle while
  it's off. An input that's off also draws its column dimmed, with no live
  tick.
  With a jack under the cursor, the footer says `on` or `off`, and the input's
  voltage while it's on.

- **A cell** draws where its route puts the target. The cell's center is the
  target's MIDI value and its edges ±100 % of its range. A thin line runs from
  the center to the offset, a thick span covers what 0–5 V adds, and a tick
  shows where the CV puts it now. The page redraws as CV moves. An offset
  alone is a block at the offset. An empty cell is a dim dot.
- **The cursor** is the inverse plate on a cell. Its row's word and its
  column's jack light up, and the footer names the route, such as
  `cv1 > pad cutoff`, with its amount and offset. While the input is on, the
  footer also shows its voltage to 0.1 V and, after `=`, what the route adds at
  that voltage in % of the target's range. An empty jack shows about `1.4v`.
  While the input is off, the footer shows `off`.
- **An open cell** shows the route on its title strip, its amount and offset,
  and the same span drawn large with 0 V and 5 V marked.

In the page, turn moves from the CV1 jack to the CV2 jack, then through the
cells row by row, CV1 then CV2, and stops at the CV1 jack and the last cell. An open cell sits in the modal box, where fast turns take bigger
steps.

### Home screen

![The home screen, with the scene above the pad, lead and space rows](screens/home.png)

The home screen has a 46 px scene under the header, with a 70 px rail of three
rows below it. Names and labels on the panel use a lowercase pixel font with
ascenders and descenders. The header and the big values keep their capitals
and digits.

The scene shows all three zones.

- **The pad** is a set of dunes that scroll with the tempo, the front layer one
  period per bar. They rise and fall with the drift, as far as CC 76 sets. A
  moon rises for each held note, and the stars thin out as the filter closes.
- **The lead** is a creature on the front dune that hops on every note. Echo
  ghosts hop after it one echo time apart, more of them and for longer as CC 75
  rises. It glows with CC 74, grows spikes with CC 77, and closes its eyes when
  no note is held.
- **The space** is a dithered haze over the sky that thickens toward the dunes
  and with more reverb (CC 91). Each moon has a gray copy to its left, 1–3 px
  away, moving further with more chorus (CC 93).

The rail has three rows, each with a name and a slot per macro.

| Row | Name | Slots |
|---|---|---|
| Pad | The playing patch | Cutoff (CC 71), drift (CC 76; length on a chord stab) |
| Lead | The playing patch | Cutoff (CC 74), grit (CC 77) |
| Space | `space` (takes no focus) | Chorus (CC 93), echo (CC 75), reverb (CC 91), in the order of the effects chain |

Each slot shows a pictogram at 2x.

| Macro | Pictogram |
|---|---|
| Cutoff (either part) | A low-pass slope |
| Drift | A slow wave |
| Length | A decaying envelope |
| Grit | Teeth |
| Chorus | Two waves a little apart |
| Echo | Taps dying away |
| Reverb | A thinning wash |

The focus is an inverse plate on a name or a slot. While a macro has the focus,
its word takes the place of its row's name. A meter the width of the slot sits
under the pictogram and shows the macro's value. The cutoffs and length grow
from a center tick.

### Edit modal

![Edit modal on a patch browse](screens/browse.png)
![Edit modal on a macro](screens/macro.png)

Pressing an item opens a modal box. It's a square, double-framed box with a
hard shadow and an inverse title strip, over the dimmed screen. The animation
holds still while the box is open.

- **A macro.** The strip shows the pictogram, the word and the CC number.
  Below them are the value, large, and a segmented meter with a ▲ at 0. The 0
  sits at the left for drift, grit, chorus, echo and reverb, and in the center
  for the cutoffs and length, which show as -64..+63.
- **A patch browse.** The strip shows the part, its MIDI channel and the
  browsed patch's program change, such as `pad  ch1 pc3`. Below them are the
  browsed patch, large, between arrows, then `now <patch>` for what's playing,
  and a block for each patch in the bank.

### Header

The header is one line, 10 px tall. It shows the tempo, `BPM` and the tempo's
source, which is an `EXT` plate while MIDI clock drives it and `INT` when the
board keeps its own tempo. A MIDI-in light sits near the right. A warning
triangle in the top-right corner means the board is running the last good
sketch because the pushed one wouldn't load. The next successful push clears
it.

### Screensaver

![Screensaver](screens/saver.png)

After 1 minute untouched, the screen goes dark except for two thin bands of
stars drifting left, the near ones brighter and faster. The bands sit half a
screen apart, each inside one 8-row screen strip, so a frame sends only two
strips. The bands move to other strips each minute. The first touch wakes the
screen and does nothing else.

### Encoder LED

While you use the knob, the LED shows the focused zone's color: teal for the
pad, amber for the lead and cold blue for the space, brighter while you edit.
It flashes purple when a patch loads and blinks red when CPU is over 85%.
Otherwise it's dark.

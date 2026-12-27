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
| Patch | Program change: 1 Glow, 2 Abyss, 3 Dub, 4 Pluck, 5 Organ, 6 Keys, 7 Strings, 8 Bend, 9 Vowel |
| Cutoff | CC 71 |
| Drift | CC 76. On a chord stab it sets the length |

### Lead

The lead plays on MIDI channel 2, one note at a time.

| Control | MIDI |
|---|---|
| Patch | Program change: 1 Saw, 2 Hook, 3 Sirens, 4 Soft, 5 Vox |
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

Every CC works on channel 1 or 2.

| Input | Target | Range / behavior |
|---|---|---|
| Notes on channel 1 | The pad | Up to 4 notes at once, and a 5th note replaces the oldest. Velocity changes the level by up to about 12 dB and the brightness (a harder note opens the filter further). A chord stab (Dub, Pluck, Organ, Keys) plays up to 2 chords at once, and velocity changes its level by up to about 18 dB |
| Notes on channel 2 | The lead | Up to 2 notes at once, so a note can overlap the next, and a 3rd replaces the oldest. Velocity changes the level by up to about 15 dB, and on every lead but Sirens the brightness. On Sirens it changes the grit |
| Program change on channel 1 | The pad's patch: 1 Glow, 2 Abyss, 3 Dub, 4 Pluck, 5 Organ, 6 Keys, 7 Strings, 8 Bend, 9 Vowel | Loads the patch and keeps the CC settings. Held notes stop. 0, or a number past the end of the bank, does nothing. The pad starts on Abyss |
| Program change on channel 2 | The lead's patch: 1 Saw, 2 Hook, 3 Sirens, 4 Soft, 5 Vox | Loads the patch and keeps the CC settings. A held note stops. 0, or a number past the end of the bank, does nothing. The lead starts on Hook |
| CC 71 | Pad cutoff | 2 octaves below the patch's cutoff at 0, the patch as designed at 64, 2 octaves above at 127 |
| CC 76 | Pad drift, or a chord stab's length | On Glow and Abyss, how far the filter and pan drift: not at all at 0, as designed at 64, twice as far at 127. Abyss drifts more than Glow. On Bend and Vowel it also scales how far the tone moves through the wavetable. On a chord stab, the length and the filter sweep together: a third of the length and half the sweep at 0, as designed at 64, three times the length and twice the sweep at 127. The attack stays the same |
| CC 74 | Lead cutoff | Darkest at 0: 2 octaves below the patch's cutoff on Saw, Hook and Vox, 1 on Soft and half of one on Sirens, whose fundamentals a lower cutoff would silence. The patch as designed at 64, 2 octaves above at 127 |
| CC 77 | Lead grit | Soft-clip drive on the lead, from the patch's own at 0 (none on a clean lead) to 6 at 127. The lead turns down as the drive rises, so its loudness stays within about 0.5 dB. The pad doesn't change |
| CC 93 | Chorus | The chorus level, from 0.4 (the space as built) at 0 to 1 at 127 |
| CC 75 | Echo | The echo's level and feedback rise together, from 0.2 and 0.45 (as built) at 0 to 0.7 and 0.75 at 127. The repeats always die away |
| CC 91 | Reverb | The reverb level, from 0.35 (as built) at 0 to 0.8 at 127 |
| CC 64 | Sustain pedal | Holds the part's notes |
| CC 123 | All notes off | Stops every note of the part at once, held or sustained. CC 120 does the same |
| Channels 3–16 | Nothing | Ignored |
| MIDI clock | Tempo | The echo repeats every dotted 8th, and Glow's and Abyss's drift takes 8 bars per cycle. The board follows a new tempo within about 1–2 s. Without clock the tempo is 124 BPM |
| CV1, CV2 | Whatever the CV page routes them to | Nothing until the input is turned on and routed. See [CV routing](#cv-routing) |

## CV routing

Each CV input can move each target by an amount and an offset, each −100 to
+100 % of the target's full range in 5 % steps. The target
is its MIDI value plus, for each input, amount × volts / 5 V + offset, clamped to
its range. 0 V adds nothing, so at +100 % a 0–5 V source sweeps the whole range
upward.

### Turning an input on

Turn a CV input on when a cable is plugged into it, and off when it isn't.
The board can't tell whether a cable is plugged in, and an empty jack reads
about 1.41 V rather than 0 V ([hardware](hardware.md#cv-inputs)), so an input
that's on and empty would add 1.41 V to its routes.

- An input that's off reads 0 V for every route, the cutoffs included.
- You turn an input on or off from its jack on the CV page. The setting is
  saved with the routing, so the board starts with its inputs as you left them,
  with or without the panel.
- With nothing saved, both inputs start off.

| Target | Full range | Follows the CV |
|---|---|---|
| Pad cutoff | 4 octaves (0.8 octave per volt at 100 %) | Every audio block, about 170 times a second |
| Pad drift | CC 76's range | About 15 times a second. Chord stabs ignore it |
| Lead cutoff | 4 octaves (0.8 octave per volt at 100 %) | Every audio block |
| Lead grit | CC 77's range | About 15 times a second |
| Chorus | CC 93's range | About 15 times a second |
| Echo | CC 75's range | About 15 times a second |
| Reverb | CC 91's range | About 15 times a second |

- The routing belongs to the part, so a program change keeps it.
- You set it on the panel's CV page. The board saves it in
  `/user/current/cv_routing.txt` when a cell closes or an input is turned on or
  off. With no saved file, or one it can't read, the board starts with no
  routing and CV does nothing.
- Pad cutoff at CV1 +100 %, offset −50 % gives 2 octaves below to 2 above the
  patch's cutoff over 0–5 V, centered at 2.5 V.

## Front panel

| Action | Does |
|---|---|
| Turn | Moves the highlight through the controls, row by row: the pad's name, cutoff, drift (length on a chord stab), the lead's name, cutoff, grit, then the space's chorus, echo and reverb (the order of the effects chain) |
| Press | Opens the highlighted item. On a patch name, turn to browse and press to load it, like a program change, keeping the CCs. Pressing on the patch that's already playing closes the browse. On a control, turn to set it, like its CC, and press when you're done. Fast turns take steps of 2, 4 or 8 |
| Hold | Goes back. It cancels a browse, or puts a control back where it was when you opened it. Otherwise it opens the menu on its System tab |

An edit closes after 8 s untouched.

### Menu

The menu has two pages, System and CV, with a tab for each at the top. Press
goes in a level, and hold goes home from anywhere in the menu except an open
cell.

| Where | Turn | Press | Hold |
|---|---|---|---|
| The tabs | Picks the page, shown whole | On `sys`, goes home. On `cv`, goes into its cells | Goes home |
| The CV cells | Moves the cursor | Opens the cell | Goes home |
| An open cell | Sets the amount, then the offset | Moves to the offset, then closes and saves | Puts both values back and closes. The next hold goes home |

While you're on the tabs, the page's tab is highlighted. Inside a page, its
tab is drawn as an open folder tab. Hold on home always opens the System tab. Going back into the CV cells puts the cursor
where it was left.

### System page

The System page shows the CPU load with a mark at the warning level, CV1 and CV2 by their jacks
with their volts, the held notes per part and the tempo. An input that's off
has an empty jack and reads `off`. The version is in the
footer.

![The System tab](screens/system.png)

### CV page

The CV page lists the targets under their part, each with its icon. The pad has cutoff and drift, the lead has cutoff and grit, and the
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
- **The cursor** is the highlight on a cell. Its row's word and its
  column's jack light up, and the footer names the route, such as
  `cv1 > pad cutoff`, with its amount and offset. While the input is on, the
  footer also shows its voltage to 0.1 V and, after `=`, what the route adds at
  that voltage in % of the target's range. An empty jack shows about `1.4v`.
  While the input is off, the footer shows `off`.
- **An open cell** shows the route on its title strip, its amount and offset,
  and the same span drawn larger, with 0 V and 5 V marked.

In the page, turn moves from the CV1 jack to the CV2 jack, then through the
cells row by row, CV1 then CV2, and stops at the CV1 jack and the last cell. An open cell sits in a box over the page, and fast turns take bigger steps.

### Home screen

![The home screen, with the scene above the pad, lead and space rows](screens/home.png)

The home screen has a 46 px animated scene under the header, and three
rows of controls below it, 70 px in all. Names and labels on the panel use a lowercase pixel font with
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
- **The space** is a haze over the sky that thickens toward the dunes
  and with more reverb (CC 91). Each moon has a gray copy to its left, 1–3 px
  away, moving further with more chorus (CC 93).

Each row has a name and a slot for each control.

| Row | Name | Slots |
|---|---|---|
| Pad | The playing patch | Cutoff (CC 71), drift (CC 76; length on a chord stab) |
| Lead | The playing patch | Cutoff (CC 74), grit (CC 77) |
| Space | `space` (takes no focus) | Chorus (CC 93), echo (CC 75), reverb (CC 91), in the order of the effects chain |

Each slot shows an icon.

| Control | Icon |
|---|---|
| Cutoff (either part) | A low-pass slope |
| Drift | A slow wave |
| Length | A decaying envelope |
| Grit | Teeth |
| Chorus | Two waves a little apart |
| Echo | Taps dying away |
| Reverb | A thinning wash |

The highlight is a light box with dark text, on a name or a slot. While a
control is highlighted, its name replaces its row's name. A meter the width of the slot sits
under the icon and shows the control's value. The cutoffs and length grow
from a center tick.

### Edit box

![Browsing the pad bank](screens/browse.png)
![Setting a control](screens/macro.png)

Pressing an item opens a box over the dimmed screen, with a title bar along its
top. The animation holds still while the box is open.

- **A control.** The title bar shows the icon, the name and the CC number.
  Below them are the value, large, and a segmented meter with a ▲ at 0. The 0
  sits at the left for drift, grit, chorus, echo and reverb, and in the center
  for the cutoffs and length, which show as -64..+63.
- **A patch browse.** The title bar shows the part, its MIDI channel and the
  browsed patch's program change, such as `pad  ch1 pc3`. Below them are the
  browsed patch, large, between arrows, then `now <patch>` for what's playing,
  and a block for each patch in the bank.

### Header

The header is one line, 10 px tall. It shows the tempo, `BPM` and the tempo's
source: `EXT` while MIDI clock sets it and `INT` when the board keeps its own
tempo. A MIDI-in light sits near the right. A warning
triangle in the top-right corner means the board is running the last good
sketch because the pushed one wouldn't load. The next successful push clears
it.

### Screensaver

![Screensaver](screens/saver.png)

After 1 minute untouched, the screen goes dark except for two thin bands of
stars drifting left, the near ones brighter and faster. The bands move each
minute, which protects the OLED from burn-in. The first touch wakes the
screen and does nothing else.

### Encoder LED

While you use the knob, the LED shows the highlighted part's color: teal for the
pad, amber for the lead and cold blue for the space, brighter while you edit.
It flashes purple when a patch loads and blinks red when CPU is over 85%.
Otherwise it's dark.

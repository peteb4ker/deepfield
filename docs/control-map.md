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
| Program change, ch 1 | Pad: 1 Glow, 2 Abyss, 3 Dub, 4 Pluck, 5 Organ (`PAD_BANK`) | Rebuilds the pad, cutting held notes, then re-applies the CCs. A chord stab replaces the pad (same synth). PC 0 or past the end of the bank keeps the current pad. Boots on Abyss |
| Program change, ch 2 | Lead: 1 Saw, 2 Hook, 3 Sirens (`LEAD_BANK`) | Rebuilds the lead, cutting a held note, then re-applies the CCs. PC 0 or past the end keeps the current lead. Boots on Hook |
| CC 71, ch 1 or 2 | Pad cutoff | Pad cutoff: 2 octaves below the patch at 0, as designed at 64, 2 octaves above at 127 |
| CC 76, ch 1 or 2 | Pad movement | Drifting pads: filter and pan drift depth, still at 0, as designed at 64, double at 127; strong on Abyss, subtle on Glow. Chord stabs: length and filter-envelope depth together, the envelope times (all but the attack) ÷3 and the sweep ÷2 at 0, as designed at 64, ×3 and ×2 at 127 |
| CC 74, ch 1 or 2 | Lead cutoff | Lead cutoff: 2 octaves below the patch at 0, as designed at 64, 2 octaves above at 127 |
| CC 77, ch 1 or 2 | Lead grit | The lead voice's own soft-clip drive, from the patch's (1 on a clean lead) at 0 to 6 at 127, with the lead turned down to match, so loudness stays within about 0.5 dB. The pad is untouched |
| CC 75, ch 1 or 2 | Space echo throw | Echo level and feedback rise together, from the space as built (0.2, 0.45) at 0 to level 0.7 and feedback 0.75 at 127. The tail still dies away |
| CC 91, ch 1 or 2 | Space reverb | Reverb level, from the space as built (0.35) at 0 to 0.8 at 127 |
| CC 93, ch 1 or 2 | Space chorus | Chorus level, from the space as built (0.4) at 0 to 1 at 127 |
| CC 64, ch 1 or 2 | Sustain pedal | Holds the part's notes; reaches both sides of the lead |
| CC 123, ch 1 or 2 | All notes off | Releases every note of the part, both sides of the lead |
| MIDI ch 3–16 | Nothing | Ignored: no synth listens on them |
| MIDI clock (F8, FA, FC) | Tempo | The space's echo keeps a dotted 8th at the clock's tempo; the drifting pads' filter and pan drift run one cycle per 8 bars. A new tempo shows within about 1–2 s. With no clock: 124 BPM |
| CV1, CV2 | Whatever the CV page routes them to | Nothing until routed. See [CV routing](#cv-routing) |

## CV routing

Each target takes an attenuverter from each CV input: an **amount** and an
**offset**, −100 to +100 % of the target's full range in 5 % steps. The target
is its MIDI value plus, for each input, amount × volts / 5 V + offset, clamped to
its range. 0 V adds nothing, so at +100 % a 0–5 V source sweeps the whole range
upward. An unpatched CV2 reads about 1.41 V ([hardware](hardware.md#cv-inputs)),
so an amount on an unpatched input moves its target.

| Target | Full range | How CV reaches it |
|---|---|---|
| Pad cutoff | 4 octaves (0.8 oct/V at 100 %) | Inside AMY: the pad filter's `ext0`/`ext1`, every audio block |
| Pad drift | CC 76's range | From the timer, about 15 times a second, as the CC moves it. No effect on the chord stabs |
| Lead cutoff | CC 74's range, 4 octaves (0.8 oct/V at 100 %) | Inside AMY: the lead filter's `ext0`/`ext1`, every audio block |
| Lead grit | CC 77's range | From the timer, as the CC moves it |
| Space echo | CC 75's range | From the timer, as the CC moves it |
| Space reverb | CC 91's range | From the timer, as the CC moves it |
| Space chorus | CC 93's range | From the timer, as the CC moves it |

- The routing belongs to the part: a program change keeps it.
- It is set on the panel's CV page and saved on the board in
  `/user/current/cv_routing.txt` once a cell closes. There is no routing in
  `sketch.py`: with no saved file, CV does nothing. A file that can't be read is
  ignored, and the board boots with no routing.
- Pad cutoff at CV1 +100 %, offset −50 % gives 2 octaves below to 2 above the
  patch's cutoff over 0–5 V, centered at 2.5 V.

## Front panel

The panel is optional: everything above works without it.

| Action | Does |
|---|---|
| Turn | Moves the focus along the rail, row by row: the pad's name, cutoff, drift (length on a chord stab), the lead's name, cutoff, grit, then the space's chorus, echo and reverb (the order of the effects chain) |
| Press | Opens an edit on the focused item. On a patch name: turn to browse, press to load (like a program change; CCs carry over); pressing on the patch that's already playing only closes the browse. On a macro: turn to set it live (like the CC; fast turns take steps of 2, 4 or 8), press when done |
| Hold | Goes back: cancels a browse, or puts a macro back where its edit began. Otherwise opens the menu on its System tab |

An edit closes after 8 s untouched.

### Menu

The menu has two pages under a `sys | cv` tab strip: the System page and the
CV page. Both share the header rule under the tabs and the footer rule. Press
goes in a level, and hold goes home from anywhere in the menu except an open
cell:

| Where | Turn | Press | Hold |
|---|---|---|---|
| The tabs | Picks the page, shown whole | On `sys`: goes home. On `cv`: goes into its cells | Goes home |
| The CV cells | Moves the cursor | Opens the cell | Goes home |
| An open cell | Sets the amount, then the offset | Moves to the offset, then closes and saves | Puts both values back and closes; the next hold goes home |

The page's tab is the inverse plate while the focus is on the tabs, and a
folder tab open into the page while the focus is inside it. Hold on home
always opens the System tab. Going back into the CV cells puts the cursor
where it was left.

### System page

CPU with its warning mark, CV1 and CV2 by their jacks with their volts, held
notes per part and the tempo, with the version in the footer.

![The System tab](screens/system.png)

### CV page

The CV page lays out the targets as a tree under
their part (pad: cutoff, drift; lead: cutoff, grit; space: chorus, echo,
reverb), each with its pictogram (cutoff's is a low-pass slope), by two columns
headed by the CV1 and CV2 jacks. Four rows fit; the page scrolls with the
cursor, a part's header sits over the first of its rows on screen, and a bar on
the left edge shows where it is.

![The CV tab, the focus on the tabs](screens/cv-tab.png)
![In the CV page, the cursor on cv1 > pad cutoff](screens/cv.png)
![CV page with a cell open](screens/cv-cell.png)

- **A cell** draws where its route puts the target. The cell's center is the
  target's MIDI value and its edges ±100 % of its range. A thin line runs from
  the center to the offset, a thick span covers what 0–5 V adds, and a tick
  shows where the CV puts it now; the page redraws as CV moves. An offset
  alone is a block at the offset. An empty cell is a dim dot.
- **The cursor** is the inverse plate on a cell. Its row's word and its
  column's jack light up, and the footer names the route (`cv1 > pad cutoff`)
  with its amount and offset.
- **An open cell** shows the route on its title strip, its amount and offset,
  and the same span drawn large, 0 V and 5 V marked.

In the cells, turn moves row by row, CV1 then CV2, and stops at the first and
last cells. An open cell sits in the modal box: fast turns take bigger steps.

### Home screen

![Home screen: the scene above, the pad, lead and space rail below](screens/home.png)

One scene on top, 46 px under the header, and a rail of three zones below it,
70 px. Names and labels on the panel are a lowercase pixel font with ascenders
and descenders; the header and the big values keep their capitals and digits.

- **The scene:**
  - The pad: dunes that scroll with the tempo (the front layer one period per
    bar) and rise and fall with the drift, as far as CC 76 sets; a moon for
    each held note; stars that thin out as the filter closes.
  - The lead: a creature on the front dune that hops on every note, with echo
    ghosts that hop after it one echo time apart (more and longer-lasting with
    CC 75). It glows with CC 74, grows spikes with CC 77, and closes its eyes
    when no note is held.
  - The space: a dithered haze over the sky, thicker toward the dunes and with
    more reverb (CC 91), and a gray copy of each moon to its left, 1–3 px away
    with more chorus (CC 93).
- **The rail:** three rows, each a name and a slot per macro.

| Row | Name | Slots |
|---|---|---|
| Pad | The playing patch | Cutoff (CC 71), drift (CC 76; length on a chord stab) |
| Lead | The playing patch | Cutoff (CC 74), grit (CC 77) |
| Space | `space` (takes no focus) | Chorus (CC 93), echo (CC 75), reverb (CC 91): the order of the effects chain |

A slot is a pictogram at 2x: a low-pass slope (either part's cutoff), a slow
wave (drift), a decaying envelope (length), teeth (grit), taps dying away
(echo), a thinning wash (reverb), two waves a little apart (chorus). The focus
is an inverse plate on a name or a slot. While a macro has the focus, its word
takes the place of its row's name. A meter the width of the slot, under the
pictogram, shows the macro's value; the cutoffs and length grow from a
center tick.

### Edit modal

![Edit modal on a patch browse](screens/browse.png)
![Edit modal on a macro](screens/macro.png)

Pressing an item opens a modal box (style C, "pocket LCD"): a square
double-framed box with a hard shadow over the dimmed, still screen, under an
inverse title strip. The animation holds still only while it's open.

- **A macro:** the strip shows the pictogram, word and CC number. Below are the
  value, big, and a segmented meter with a ▲ at 0: at the left for drift, grit,
  echo, reverb and chorus, in the center for the cutoffs and length (shown
  as -64..+63).
- **A patch browse:** the strip shows the part, its MIDI channel and the browsed
  patch's program change (`pad  ch1 pc3`). Below are the browsed patch, big,
  between arrows, `now <patch>` for what's playing, and a block per bank
  patch.

### Header

One line, 10 px: the tempo, `BPM` and its source, an `EXT` plate while MIDI
clock drives it, `INT` when the board runs on its own tempo. A MIDI-in light
near the right. A
warning triangle in the top-right corner means the board is running the last
good sketch because the pushed one wouldn't load; a successful push clears it.

### Screensaver

![Screensaver](screens/saver.png)

After 1 minute untouched the screen goes dark but for two thin bands of stars
drifting left, the near ones brighter and faster. Each band sits inside one
8-row screen strip, half a screen apart, so a frame sends only two strips; the
bands move to other strips each minute. The first touch only wakes the screen.

### Encoder LED

The focused zone's color while the knob is in use (teal for the pad, amber for
the lead, cold blue for the space, brighter while editing), a purple flash on a patch load, and blinking
red when CPU is over 85%. Otherwise dark.

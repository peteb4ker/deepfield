# Architecture

How the code is organized and how it runs on the board. Measured costs are in
[amy-notes](amy-notes.md) and [board-notes](board-notes.md); the controls are
in [control-map](control-map.md).

## Files

| File | Role |
|---|---|
| `sketch.py` | The sketch's imports, every tunable constant and the sound banks |
| `sketch_parts/` | The rest of the sketch, one layer each: `builders.py` (the message builders), `engine.py` (boot's sends, MIDI, CV and the clock), `panel.py` (`PanelRig` and the timer's `service()`) and `start.py` (`boot()`, `loop()`, the dry run). They share `sketch.py`'s names and import nothing |
| `bench/bundle.py` | Joins `sketch.py` and the parts, in order, into the one file the board runs. The desktop loader runs the same pieces in turn in one namespace |
| `wavetables/` | The tables the wavetable patches read, computed by `bench/wavetables.py` and loaded into AMY's sample memory at boot |
| `ui.py` | The front panel's logic and drawing. `Panel` turns knob events into actions and draws a state dict onto any framebuf, without touching hardware |
| `board/sketch.py` | The loader the firmware imports as `/user/current/sketch.py`. It never raises |
| `scripts/push.sh` | Tests, compiles, installs and checks a new version on the board |
| `bench/` | The desk simulator, audition scores, panel benchmarks and board measurement scripts ([simulator](simulator.md)) |
| `web/build_site.py` | Builds the project page from the code and docs: simulator renders of each patch, the panel screens, the bank, controls and docs index, and the patch book |
| `.github/workflows/` | `test.yml` runs `uv run pytest` on every push and pull request; `pages.yml` builds the project page on pull requests and deploys it from `main` |

## Layers of the sketch

1. **Constants and sound banks** (`sketch.py`). Every tunable is a named constant with its
   unit and audible effect. `PADS` and `LEADS` hold one dict per sound;
   `PAD_BANK` and `LEAD_BANK` give the program-change order; `PAD_SOUND` and
   `LEAD_SOUND` pick what boots.
2. **Builders** (`sketch_parts/builders.py`). Pure functions that return lists of `amy.send()` keyword
   dicts and send nothing:
   - `unison_grid()` and `stereo_unison()` build the unevenly detuned stereo pair,
     with unison groups for layers and chords.
   - `pad_messages(p)` dispatches on the pad's `voice`, to
     `drift_pad_messages()` for `'unison'` and `'wavetable'`, and `chord_pad_messages()` for
     `'chord'`. `lead_messages(p)` picks `unison_lead_voice_messages()` (the
     stereo pair) or `pair_voice_messages()` (the chained Sirens voice).
     `space_messages()` sets the shared space from the `SPACE_*` constants,
     and no patch sets effects of its own.
   - `cleanup_messages()` frees what the firmware builds that no patch uses.
   - `output_messages()` sets the bus's clipper and volume; `cv_messages()`
     clears AMY's CV triggers.
   - The CV routing is data passed to the builders (`routing`, target →
     `[CV1 amount, CV1 offset, CV2 amount, CV2 offset]`). The filter targets
     (pad cutoff, and the lead's cutoff, saved as `bright`) get it as their
     `filter_freq` `const` and `ext0`/`ext1` coefficients. `routed_value()`
     gives a CV-moved CC's value (drift, grit, chorus, echo, reverb), and
     `routing_text()` and `parse_routing()` write and read the routing file.
   - `program_change()`, `cc_messages()`, `expression_messages()` and
     `tempo_messages()` return the updates for live control.
   - `boot_messages(pad, lead, tempo_bpm, routing)` returns everything boot
     sends, in order.
3. **Runtime** (`engine.py`, `panel.py`, `start.py`), the only code that talks to AMY and the hardware: `boot()`,
   the MIDI callback `on_midi`, and `service()` on a hardware timer.

Because the builders are pure, `tests/` checks them against a stub `amy`, the
simulator boots the same sketch into the desktop AMY engine, and the patch book
draws its pages from `boot_messages()`.

## Synths and buses

| Synth | MIDI ch | Bus | Voices | Oscillators per voice | Used by |
|---|---|---|---|---|---|
| 1 | 1 | 0 | 4 | 4: left unison, right unison (saw or pulse, set by the patch's `waves`), filter LFO (also the PWM source), pan LFO | Drifting pads (`voice='unison'`: Glow, Abyss, Strings) |
| 1 | 1 | 0 | 4 | 5: as above with both unisons reading a wavetable, the filter LFO moving their position, plus a sine an octave below the note in the middle | Wavetable pads (`voice='wavetable'`: Bend, Vowel) |
| 1 | 1 | 0 | 2 | 2: left and right unison, each carrying the whole chord as unison groups | Chord stabs (`voice='chord'`: Dub, Pluck, Organ, Keys) |
| 2 and 18 | 2 | 0 | 2 each | 2 each: that side's unison (with its own soft-clip, driven by grit) and its vibrato LFO | Unison leads (Saw, Hook, Soft). Synth 2 is left, 18 right, so the two render on different cores. Synth 2's note map plays every ch 2 note on both; its CC map passes on the pedal |
| 2 and 18 | 2 | 0 | 2 each | 3 on synth 2, 2 on synth 18: as above with the unisons reading a wavetable and the LFO moving their position, plus a sine at the note's pitch on synth 2 | The wavetable lead (Vox) |
| 2 | 2 | 0 | 2 | 4: a silent head (amp envelope, velocity soft-clip), saw A (a filter on the sum), saw B, the detune LFO | The pair lead (Sirens), mono at the source |

- **Each side of a unison lead is built with one voice, then resized to two**
  (`lead_messages()`). AMY takes the lowest free voice numbers, and a voice's
  number picks its core, so this gives the left side even voices and the right
  side odd ones. Its level is sent last, because a resize resets it.
- **A lead with `glide_ms` holds one voice**, so each note glides from the last.
- **CC 120 and 123 rebuild the part** (`cut_part()`) when its notes or pedal are
  down, because AMY's own all-notes-off leaves them sounding
  ([AMY notes](amy-notes.md)).
- **Bus 0 is the space** (`SPACE_BUS`), and both parts play into it. Its
  chorus, tempo-timed echo, reverb and EQ are the `SPACE_*` constants, set at
  boot and again after every program change, because the preset AMY loads
  rewrites the chorus and EQ. CC 93, 75 and 91 move the chorus, echo and reverb
  levels up from there.
- The bus ends in AMY's soft-clipper (`SOFT_CLIP_DRIVE`, 0.7) at volume
  `OUTPUT_VOLUME` (3.4), which puts the clipper's ceiling just under full
  scale.
- CV1 (`ext0`) and CV2 (`ext1`) add to the pad's and the lead's `filter_freq`
  as routed. With no routing, their coefficients are 0.

## Boot order

1. Free the firmware's drum kit, then drop the default voices with
   `num_voices=0`. Both lead sides are dropped before either is built, so they
   get neighboring voice numbers and so different cores.
2. Rebuild each synth with `oscs_per_voice`, then set synth 2's MIDI maps
   (rebuilding clears them).
3. Configure the oscillators.
4. Set the space, then the bus's clipper and volume.
5. Clear AMY's CV triggers.
6. Load the wavetables (`load_tables()`), while the boot sounds already play. A
   table that fails goes in `missing_tables`, and its patches play a saw.

Before the sends, `boot()` reads the saved CV routing (`load_routing()`), so
the synths are built with it.

The sketch boots only when imported as `sketch`, `sketch_core` or
`sketch_good`. Under any other name (`__main__`, or `sketch_dry` during a push)
it builds its messages and starts nothing.

## Runtime

- **MIDI.** `on_midi` handles program changes and the expression CCs. A program
  change rebuilds that part over the preset AMY has just loaded and puts the
  space back, then `expression_messages()` re-applies the last CC values
  (`ccs`). AMY plays notes directly, without going through Python.
- **The timer.** `service()` runs on `machine.Timer` every 66 ms, independent
  of the sequencer, so the panel keeps running when the sequencer stops. It
  reads both CV inputs, moves the CV-routed CCs (`follow_cv()`), samples the
  clock, polls the knob, redraws the panel when something visible changed,
  saves the CV routing once a CV page edit closes, and handles the overload
  rebuild.
- **CV.** The filters follow CV inside AMY. Drift, grit and the space's levels
  are sent as their CC from `follow_cv()`, each once its value has moved a CC step
  (`CV_RESEND_CC`), so CV noise sends nothing. A CC from MIDI adds to the CV
  rather than replacing it. The panel's changes go through `set_route()`, and
  `save_routing()` writes `routing_text()` to a new file renamed over the old.
- **Clock.** Boot turns on `tulip.external_midi_sync`. Each timer call stores
  the sequencer's tick count and the time (`clock_sample()`); about 4 times a
  second, `clock_fit()` fits a line through the last 3 s to find the tempo, and
  the count's parity gives the source (`EXT` or `INT`). When the shown tempo
  changes, `tempo_messages()` retimes the space's echo and the pad LFOs in place.
- **Overload.** `on_overload` replaces the firmware's handler. After a failsafe,
  `service()` resends the boot messages for the selected sounds
  `REBUILD_AFTER_MS` (1 s) later, and loads the wavetables again, because the
  failsafe frees them.
- **The panel.** `PanelRig` owns the hardware (`amyboard.display`,
  `amyboard.encoder()`). Every hardware call is guarded, and a fault turns that
  piece off. It sends only the 8-row screen strips that changed
  (`show_strips()`).
- **Memory.** A garbage collection stops Python for over 100 ms
  ([board-notes](board-notes.md)), which delays program changes and CCs, so
  the panel allocates as little as it can.
  - `panel_read()` refills one state dict, and recomputes sound-derived values
    only when the sounds, tempo or CCs change.
  - The redraw check compares two reused lists.
  - Changing numbers are drawn a digit at a time from glyph sprites.
  - `ui.warm_jobs()` builds the sprites a few per call after boot
    (`PANEL_WARM_MS`).
  - `collect_garbage()` collects only when the heap is nearly full and no
    program change or CC has arrived since the last check.

## Panel hardware

The panel code is written for one screen and one encoder
([hardware](hardware.md#front-panel)), and works with no others.

| Part | Where the code depends on it |
|---|---|
| 128×128 SSD1327 OLED, 16 grays | `ui.py` lays every screen out for 128×128 (`W = H = 128`) and draws in 4-bit gray (GS4 framebufs, sprites and the dimmed modal backdrop). `show_strips()` in `sketch_parts/panel.py` writes SSD1327 window commands and reads the firmware driver's background-I2C state (`display._bg`) to send only the strips that changed |
| Adafruit I2C rotary encoder with push button and RGB LED | `PanelRig` reads it through `amyboard.encoder()`: its position, `poll_button_events()` for press and hold, and `led()` for the colors `Panel.led()` returns |
| Both on the board's Grove I2C port | They share one bus with the CV input ADC and the CV output DAC, at the addresses in [board-notes](board-notes.md). The encoder is found as `adafruit_single`, and the screen is the firmware's `amyboard.display` |

`ui.Panel` itself touches no hardware. It draws onto any framebuf and takes
turns, presses and holds as calls.

## On the board

`scripts/push.sh` bundles `sketch.py` and `sketch_parts/` into one file and
compiles it to `sketch_core.mpy`, and `ui.py` to `ui.mpy`. One compiled sketch
keeps the push's dry run and the loader's last-good copy whole. The firmware
imports the loader, `board/sketch.py`, which imports
`sketch_core` and files it under `sys.modules['sketch']`. If `sketch_core`
won't load after two tries, the loader imports `sketch_good.mpy`, the last
version a push saw running. If nothing loads, its `loop()` does nothing and the
next boot tries again. Details are in [hardware](hardware.md).

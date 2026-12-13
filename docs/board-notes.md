# Board notes

Verified facts about the AMYboard firmware (tulipcc f80b9c8d, MicroPython 1.24)
as the sketch uses it: how sketches run, how MIDI reaches Python, the
sequencer clock, timers, memory, and the front panel's I2C costs. Each fact is
tagged with where it was checked. AMY engine facts are in
[amy-notes](amy-notes.md); boot, recovery and deploying are in
[hardware](hardware.md).

## Running a sketch

- `loop(tick)` runs every 6 sequencer ticks (`amyboard.TICKS_PER_STEP`), which
  is a 32nd note, or 7500 / BPM ms. A call that overruns is skipped rather than
  queued. `loop()` stops when the sequencer stops, so anything that must keep
  running uses a timer.
  [board 2026-12-09]
- The firmware's overload handler (`amyboard._on_amy_overload`, registered with
  `tulip.amy_overload_callback`) calls `stop_sketch()`. A sketch can register
  its own handler instead and keep running. With its own handler, the sketch
  rebuilt its sounds and played again with its timer still running. [source tulipcc f80b9c8d] [board 2026-12-10]
- **The firmware builds the same synths at every start and restart.** It sends
  `RESET_SYNTHS`, then builds synth 1 (Juno patch 257, 6 voices, with a CC map)
  and the GM drum kit on synth 10 (1 voice, 38 oscillators). Only buses 0 and 1 exist. Freeing synth 10 twice
  is harmless. [board 2026-12-09] [sim AMY 9cdf615]
- `mpremote run sketch.py` executes a file beside the live sketch. A file that
  starts hardware there runs a second panel against the first. [board 2026-12-09]
- A restart loads the sketch into a heap that fragments over many restarts.
  Compiling a 58 KB source on the board needed one block of about 45 KB, and
  failed with `MemoryError` after repeated restarts. The compiled `.mpy` (about
  17 KB) loads. [board 2026-12-10]

## MIDI into Python

- `midi.add_callback(fn)` receives every incoming MIDI message as `bytes`.
  Never call `tulip.midi_callback()`, which replaces the system dispatcher.
  [board 2026-12-07]
- `midi.MIDI_CALLBACKS` is a set that survives `restart_sketch()`, so a sketch
  removes its old callback before adding the new one. The firmware's own Python
  callback isn't registered. [board 2026-12-07]
- **MIDI reaches Python late.** The firmware schedules the callback
  (`mp_sched_schedule` in `amy_connector.c`), and a scheduled callback waits
  until the running Python code returns. With the sequencer playing, it ran
  20–170 ms behind the panel's timer work. Notes stay in AMY's C path.
  [source tulipcc f80b9c8d] [board 2026-12-10]
- MIDI clock bytes (F8) never reach Python callbacks. Start (FA) and Stop (FC)
  arrive as 1-byte messages. [board 2026-12-09]

## Clock and tempo

- `tulip.external_midi_sync(True)` makes the sequencer follow incoming F8 clock
  and FA/FC start and stop. Calling it with no argument also turns it on. No
  mode follows the tempo but ignores Stop. [source tulipcc f80b9c8d] [board 2026-12-09]
- `tulip.seq_bpm()` returns the sequencer's own tempo as an int (default 108,
  about 120 µs to read). Under MIDI clock it keeps returning the tempo set at
  boot. [board 2026-12-10]
- No part of the firmware measures the clock's tempo or timestamps the last
  F8. The sketch fits a line through polled (time, `amy.sequencer_ticks()`)
  pairs instead. Under MIDI clock the count moves in even steps only, which
  tells `EXT` from `INT`. With the sequencer at 100 BPM it read `100 EXT` while
  `seq_bpm()` read 124. [source tulipcc f80b9c8d] [source AMY 9cdf615] [board 2026-12-10]
- `tulip.seq_add_callback(fn, 0, 2)` fires once per F8, but through the
  scheduler. Gaps ran 1–65 ms around a nominal 20 ms, and a 1 s fit of the
  callback times was up to 9–20 BPM off. A fit of polled pairs stayed within
  0.6 BPM, because a late poll still reads a true pair. [board 2026-12-10]

## CV inputs

- `amyboard.cv_in(channel)` returns the reading the firmware's `cv_read_task`
  publishes once per audio block, without touching I2C. The firmware converts
  the ADC's raw value with a fixed calibration, `raw = 20080 + 2003 × volts`.
  [source tulipcc f80b9c8d]
- `tulip.cv_local(channel, volts)` makes an input read `volts` for Python and
  for AMY's `ext0`/`ext1`, and `tulip.cv_local(channel)` gives it back its
  jack. CV1 read 0.000 V under the override and 1.406 V after release, with
  CV2 untouched. With both inputs overridden, the task stops reading the ADC.
  [source tulipcc f80b9c8d] [board 2026-12-11]
- `amyboard.ads1015_raw()` drives the ADC from Python alongside `cv_read_task`.
  While it ran, `cv_in(1)` once returned −4.305 V with nothing plugged in, and
  `tulip.cv_stats()` counted 7 read errors. The sketch never calls it.
  [board 2026-12-11]

## Timers and memory

- `machine.Timer(0)` runs a 66 ms periodic soft callback 15 times a second.
  Re-`init` of the same timer id replaces its callback, so a restarted sketch
  leaves no second timer. `deinit()` doesn't stop it, but re-`init` with a
  do-nothing callback does. [board 2026-12-10]
- `gc.mem_free()` and `gc.mem_alloc()` take about 48 ms (they walk the 4.5 MB
  heap). `gc.collect()` took 143 ms with 3.6 MB free, and Python waits
  meanwhile. [board 2026-12-09]

## The front panel

- **The I2C bus** has the encoder (Adafruit 5880 seesaw) at 0x36, found by
  `amyboard.encoder()` as `adafruit_single` with 1 LED, and the SSD1327 OLED at
  0x3D, set up at boot as `amyboard.display`. It also has devices at 0x40, 0x48
  (ADS1015, CV in) and 0x58 (GP8413, CV out). [board 2026-12-09]
- The firmware's background I2C task (`tulip.i2c_bg_errors` exists) makes
  `display.show()` queue the transfer and return in about 5 ms. `show()` sends
  one band from the topmost changed row to the bottommost. Sending only the
  changed 8-row strips (`show_strips()`) cut a busy redraw from about 8 KB to a
  few hundred bytes. [board 2026-12-10]
- **Drawing is the slow part.** A full redraw pixel by pixel took 189 ms. Text
  and pictures cached as GS4 sprites and blitted (`framebuf.blit`, in C) take
  about 16–27 ms. Draw onto `display._fb`, because the `Display` wrapper has no
  `blit`.
  [board 2026-12-09]
- **Knob reads are slow.** `amyboard`'s seesaw reads sleep 2 ms between write
  and read, which takes about 6 ms at 0.7 render load. Position and button are two reads,
  about 12 ms of a busy call. The button isn't latched, so a skipped read can
  lose a tap. [board 2026-12-10]
- The panel doesn't show in `render_load()`. It takes Python time, which delays
  the MIDI callback by up to one redraw. [board 2026-12-09]
- To see the glass from a computer, hexlify `amyboard.display.buffer`
  (GS4_HMSB, 8192 bytes) and render it with `bench/oled.py`. [board 2026-12-09]

Cost per timer call, with the sequencer playing (`bench/panel_board.py`).
[board 2026-12-10]

| State | Per timer call | Allocated per call |
|---|---|---|
| Home screen, awake | 14.7 ms | 2.4 KB |
| Screensaver (two bands) | 11.6 ms | 1.8 KB |
| Knob turning, picture held still | 3–8 ms to send 190–460 B a redraw | |
| Knob turning, animating | 12–14 ms to send about 2.8 KB a redraw | |

A quiet call is mostly the knob read (about 6.8 ms). The render load stayed
0.34 in every state. [board 2026-12-10]

This table compares the home screen as one scene over the rail (since v0.43)
with v0.42's two worlds. Both ran on the same board with the sequencer stopped
(internal clock, no MIDI), using `bench/panel_board.py` at 75 calls a run. The
render load was 0.21 throughout. [board 2026-12-11]

| Build | As is, per call | A redraw every call |
|---|---|---|
| v0.42 (3 runs) | 13.5–14.1 ms, 2.7 KB allocated | 19.2–20.3 ms, 3.3–4.3 KB |
| v0.43, settled (8 runs) | 10.2–11.2 ms, 1.7–1.8 KB | 11.7–12.8 ms, 2.8–2.9 KB (one run 23.9 ms, 5.4 KB) |
| v0.43, the first minute or so after a push (4 runs) | 18.6–22.8 ms, 0.3–3.4 KB | 20.6–29.5 ms, 4.1–6.0 KB |
| v0.44 (the one-line header and the slotted rail), a minute after a push (3 runs) | 11.0–11.5 ms, 1.7–1.8 KB | 12.5–12.8 ms, 2.8–2.9 KB |
| v0.44, the first minutes after a push (7 runs) | 14.4–20.9 ms, 2.8–4.2 KB | 22.0–26.0 ms, 4.5–5.3 KB |

This table gives the CV page's cost in v0.46, with the cursor in the cells and the
sequencer stopped. It was measured with `bench/panel_board.py`'s `measure()` at 75
calls a run, with the screensaver held off. The render load was 0.20 throughout.
[board 2026-12-12]

| Cursor | As is, per call | A redraw every call |
|---|---|---|
| A cell, its input off | 10.4 ms, 0.9 KB, 21 redraws | 15.5 ms, 1.8 KB |
| A cell, its input on (voltage and value shown) | 11.7 ms, 0.9 KB, 19 redraws | 16.3 ms, 1.9 KB |
| The CV1 jack, on | 11.9 ms, 1.0 KB, 20 redraws | 15.4 ms, 1.8 KB |

Saving the CV routing file (`save_routing()`, a line or empty) took 29–680 ms in
four saves. The timer call that saves after an input is switched took 144–154 ms.
[board 2026-12-12]

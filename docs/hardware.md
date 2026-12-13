# Hardware

The rig, the jacks and their electrical limits, where things live on the
board, how it boots and recovers, and how you get a new version onto it.
Verified firmware behavior is in [board-notes](board-notes.md).

## The rig

- **AMYboard** in a 10HP Eurorack slot, on rack power.
- **MIDI In** is the left jack of the front's row 3. It takes TRS MIDI (Type A)
  from any sequencer. Channel 1 plays the pad and channel 2 the lead, and the
  sequencer's MIDI clock sets the tempo. The test rig's sequencer is an OXI One
  MKII.
- **Line Out** is the right jack of row 2, stereo TRS into a TRS to 2× TS
  splitter.
- **The DIP switches** on the back are all on for Eurorack 10 Vpp and all off
  for line level.
- **CV1 and CV2 in** are routed on the panel's CV page
  ([control map](control-map.md#cv-routing)).
- **USB-C** connects to a computer during development. On stage the board runs
  from rack power alone.

### Front panel (optional)

The panel fits the stock faceplate cutouts, and the sketch plays the same
without it. The panel code supports these parts and no others. How it depends
on them is in [architecture](architecture.md#panel-hardware).

| Part | Adafruit | Notes |
|---|---|---|
| 1.5" 128×128 SSD1327 OLED | 4741 | Mount it on M2 screws with nuts as spacers, because the glass cracks if it's clamped to the panel |
| I2C rotary encoder, pre-soldered | 5880 | Mounts by its M7×0.75 bushing. The nut may not ship with it. It needs a knob |
| Grove to STEMMA QT cable | 4528 | The board's I2C port is Grove 2.0 mm |
| 50 mm STEMMA QT cable | 4399 | Encoder to display |
| Slim rubber D-shaft knob | 5093 | Push fit |

The encoder's LED shows through a hole drilled in the panel.

## CV inputs

- Two inputs on an ADS1015, 12-bit. The jacks tolerate ±10 V, but readings clip
  at about +6.3 V. The step is about 8 mV (about 10 cents at 1 V/oct): an
  empty input steps between 1.406 and 1.414 V.
- Refreshed in the background about every 5.8 ms (one audio block).
- `amyboard.cv_in(channel=0)` reads CV1 in volts, and `channel=1` reads CV2.
- In AMY `CtrlCoefs`, CV1 is `ext0` and CV2 is `ext1`, in volts. On `freq` and
  `filter_freq` they act in octaves per volt, as in
  `freq = const * 2^(ext0 * volts)`.
- An empty input reads about +1.41 V. Each input's ADC pin sits on a divider
  biased from the 3.3 V supply, so that negative voltages land inside the
  ADC's range. The jack's switch pad is in no net, so an empty jack isn't held at
  0 V, and the pin settles at the bias. The board reads 1.406–1.414 V on both
  inputs, steady over 10 s, and software can't tell that apart from a source
  held at 1.41 V. The CV page's on/off switch covers it
  ([control map](control-map.md#turning-an-input-on)).
- A driving source needs a low output impedance, below about 1 kΩ, for the bias
  to work as designed.
- An input that's off on the CV page is held at 0 V through the firmware's
  override ([board notes](board-notes.md#cv-inputs)).

## CV outputs

`amyboard.set_cv_out(channel, synth)` writes only the first sample of each
audio block to the GP8413 DAC over I2C, then silences that synth's audio
(`external_cv_render()` in tulipcc's `amy_connector.c`). The output is a
staircase at about 172 Hz, with anything above about 86 Hz aliased. That suits
LFOs, envelopes and pitch CV, and rules out audio.

## Board environment

- Firmware: MicroPython 1.24 preview, built 2026-11-25 (`82e69df-dirty`), with
  AMY 9cdf615.
- The serial port is `/dev/cu.usbmodem2101` (`AMYboard`). Only one program
  can hold it, so if `mpremote` hangs, something else has the port.
- The REPL's working directory is `/user`. The live sketch is
  `/user/current/sketch.py`. Use absolute mpremote paths
  (`:/user/current/sketch.py`); relative ones like `:user/current` don't
  resolve.
- Files in `/user/current/` are importable from the sketch. A file can't shadow
  a frozen built-in module.
- About 2 MB of the filesystem is free. `os.rename` over an existing file
  works.
- The factory default sketch is kept in
  [board_snapshot/default_sketch.py](../board_snapshot/default_sketch.py).

## Boot and recovery

- **The firmware heals itself.** If importing `sketch.py` raises, the firmware
  overwrites it with its factory default and imports that (`run_sketch` in the
  firmware's `amyboard.py`). Every later boot then plays the factory sound.
- **The loader never raises,** so the firmware never needs to heal itself. `board/sketch.py`
  tries `sketch_core` twice, with a garbage collection in between for a
  fragmented heap, then `sketch_good.mpy`. If nothing loads, its `loop()` does
  nothing and the next boot tries again.
- **The panel flags the fallback.** While `sketch_good` runs, the panel shows a
  warning triangle in its top-right corner. A successful push clears it.
- `amyboard.restart_sketch()` reloads the sketch without a reboot.
  `mpremote resume reset` reboots, and the sketch runs at boot.
- **Safe mode** starts when you hold BOOT while powering up. The sketch is
  skipped and a self-test runs.
- **The overload failsafe** cuts every note and plays four descending tones
  when AMY runs out of CPU. The sketch rebuilds its sounds about 1 s later
  ([architecture](architecture.md)).
- **The control API** runs Python (`zP`), reboots (`zB`) and transfers files
  (`zT`) over MIDI SysEx, and `X` frames report errors. You can use it when the
  serial REPL isn't available (upstream `control_api.md`).

## Deploying

Run `scripts/push.sh` with the board on USB. It works through these steps.

1. Runs the unit tests (`tests/`).
2. Sets the sketch's `push_quiet` flag so `service()` skips its work during the
   push, because USB copies time out while the panel redraws on every note.
   The restart clears the flag, and so does the script's exit trap.
3. Bundles `sketch.py` and `sketch_parts/` into one file, compiles it and
   `ui.py` with `mpy-cross`, and copies `ui.mpy`.
4. Tries the compiled sketch on the board as `sketch_dry`, so errors show up
   before the live sketch is replaced.
5. Copies `sketch_core.mpy` and the loader.
6. Restarts the sketch and checks that the new `VERSION` runs. If it doesn't,
   it reboots the board, because after many restarts the heap can be too
   fragmented to load the sketch.
7. Saves the running version as `sketch_good.mpy`.

You can push while the sequencer plays.

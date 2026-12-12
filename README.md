# deepfield

A stereo poly voice for the [AMYboard](https://github.com/shorepine/tulipcc/tree/main/docs/amyboard)
Eurorack module, built for melodic techno and deep house: wide, slowly moving
**pads**, singing **leads** and deep-house **chord stabs**. The AMYboard can be
configured almost without limit; deepfield makes those choices up front, in
code, and leaves a small bank of opinionated patches and a handful of controls,
so there are no menus to dive into while playing. It runs on the
board's MicroPython and the [AMY](https://github.com/shorepine/amy) synth
engine, played over MIDI from any sequencer, with two CV inputs for
expression.

**Hear every patch on the [project page](https://peteb4ker.github.io/deepfield/).**

## What it does

- **Two parts:** a pad on MIDI channel 1 and a lead on channel 2. Every voice is
  a pair of detuned unison oscillators panned hard left and right, each with its
  own 24 dB low-pass filter, so the stereo image comes from the sound itself.
- **A bank picked by program change:**
  - Pads: Glow, Abyss (drifting unison pads), Dub, Pluck and Organ (chord
    stabs that play a whole chord from each note).
  - Leads: Saw, Hook, Sirens.
- **One space:** both parts share one chorus, echo and reverb, fixed at build
  time.
- **Expression:** a fixed set of CCs per part. Pad: CC 71 cutoff, CC 76
  movement (length on a chord stab). Lead: CC 74 brightness, CC 77 grit. Space:
  CC 75 echo throw, CC 91 reverb, CC 93 chorus. CV1 and CV2 add to any of them,
  each through an amount and an offset set on the panel's CV page.
- **Follows MIDI clock:** the echo time and the pad's drift lock to the tempo.
- **An optional front panel:** a 128×128 OLED and a push encoder. The parts and
  the shared space are drawn as one little animated scene over a rail of every
  live macro; the knob browses patches and sets the macros in a modal box. A star screensaver protects the OLED. Nothing needed to
  play depends on the panel.
- **Built to keep playing on stage:** the board runs standalone from rack power,
  rebuilds its sounds after a CPU overload, and falls back to the last good
  sketch if a new one fails to load.

The full control map is in [docs/control-map.md](docs/control-map.md).

## Hardware

- An AMYboard in a Eurorack case (10HP), on rack power. Line out is stereo TRS.
- A MIDI sequencer into the board's MIDI in: pad on channel 1, lead on channel 2,
  sending MIDI clock.
- Optional: an SSD1327 128×128 OLED and an Adafruit I2C rotary encoder on the
  board's Grove I2C port. Parts and wiring are in [docs/hardware.md](docs/hardware.md).

The panel code supports this one screen and this one encoder: it draws for a
128×128 screen with 16 grays, sends to the SSD1327 through the firmware's
driver, and reads the knob, its button and its RGB LED through the firmware's
encoder support. Other screens and encoders aren't supported.

## Getting started

The tooling uses [uv](https://docs.astral.sh/uv/).

```bash
uv sync --dev
```

```bash
uv run pytest
```

The tests cover the sound builders, the bank, the panel, and a MicroPython
compile check. They also play every patch on the desktop AMY engine.

To hear the patches without the board, render them to WAV on the desktop AMY
engine (the same AMY commit the firmware runs):

```bash
uv run python -m bench audition
```

To deploy, connect the board over USB and run:

```bash
scripts/push.sh
```

It runs the tests, bundles the sketch and compiles it and `ui.py` with `mpy-cross`, dry-runs
the new sketch on the board, installs it, restarts it and checks that the new
version is running. It works while the sequencer plays.

Don't use AMYboard Online's `Write to AMYboard` on a board running deepfield: it
rewrites `sketch.py`.

## Layout

| Path | What it is |
|---|---|
| `sketch.py` | The board's sketch: its constants and the sounds |
| `sketch_parts/` | The rest of the sketch: the message builders, MIDI, CV and clock handling, the panel glue and boot. Bundled after `sketch.py` into one file for the board |
| `ui.py` | The optional front panel |
| `board/sketch.py` | The loader the firmware imports; it never fails, and falls back to the last good sketch |
| `scripts/push.sh` | Deploys to the board |
| `bench/` | The desktop simulator, auditions and panel benchmarks |
| `web/` | Builds the [project page](https://peteb4ker.github.io/deepfield/) from the code and docs |
| `.github/workflows/` | Tests on every push and pull request; the project page deploys from `main` |
| `tests/` | The test suite |
| `docs/` | The control map, architecture, hardware, the bank, verified AMY and firmware facts, and decisions |
| `CHANGELOG.md` | What changed in each version |
| `.claude/` | Agent tooling: a skill that renders a printable patch book, and one that keeps the docs consistent |

Open work is tracked in [issues](https://github.com/peteb4ker/deepfield/issues).

## Credits

Built on [AMY](https://github.com/shorepine/amy) and the
[Tulip / AMYboard](https://github.com/shorepine/tulipcc) firmware by Brian
Whitman, Daniel PW Ellis and contributors (MIT).
`board_snapshot/default_sketch.py` is the firmware's factory sketch, kept for
reference.

## License

[MIT](LICENSE)

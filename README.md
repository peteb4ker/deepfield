# deepfield

deepfield turns the [AMYboard](https://github.com/shorepine/tulipcc/tree/main/docs/amyboard)
Eurorack module into a stereo polyphonic voice for melodic techno and deep
house. It plays wide, slowly moving pads, leads and deep-house chord stabs from
a small bank of patches and a handful of controls. It runs on the board's
MicroPython and the [AMY](https://github.com/shorepine/amy) synth engine, and
you play it over MIDI from any sequencer, with two CV inputs for expression.

You can hear every patch on the [project page](https://peteb4ker.github.io/deepfield/).

## Why it exists

Eurorack is infinitely configurable, but sometimes in a rack it pays to
simplify, especially when it comes to adding sounds like warm stereo pads.

deepfield on the AMYboard does specifically this. It takes an opinionated
approach to AMYboard application and synth design.

## What it does

- **Two parts.** A pad plays on MIDI channel 1 and a lead on channel 2. Each
  voice is a pair of detuned unison oscillators panned hard left and right,
  each with its own 24 dB low-pass filter, so the stereo width comes from the
  sound itself.
- **A bank you pick by program change.**
  - Pads: Glow and Abyss are drifting unison pads; Dub, Pluck and Organ are
    chord stabs that play a whole chord from each note.
  - Leads: Saw, Hook and Sirens.
- **One shared space.** Both parts play through the same chorus, echo and
  reverb, set when the sketch is built.
- **Expression.** Each part has its own CCs. The pad has CC 71 for cutoff and
  CC 76 for movement (length on a chord stab). The lead has CC 74 for cutoff
  and CC 77 for grit. The space has CC 93 for chorus, CC 75 for echo and CC 91
  for reverb. CV1 and CV2 can add to any of them, each through an amount and an
  offset you set on the panel's CV page.
- **MIDI clock.** The echo time and the pad's drift follow the sequencer's
  tempo.
- **An optional front panel.** A 128×128 OLED and a push encoder show the
  parts and the shared space as a small animated scene, above a row of
  controls for every live macro. The knob browses patches and sets the macros.
  A star screensaver protects the OLED. You can play everything without the
  panel.
- **Made for the stage.** The board runs on rack power alone, rebuilds its
  sounds after a CPU overload, and goes back to the last good sketch if a new
  one fails to load.

The full control map is in [docs/control-map.md](docs/control-map.md).

## Hardware

- An AMYboard in a Eurorack case (10HP), on rack power. Line out is stereo TRS.
- A MIDI sequencer into the board's MIDI in: pad on channel 1, lead on channel 2,
  sending MIDI clock.
- Optional: an SSD1327 128×128 OLED and an Adafruit I2C rotary encoder on the
  board's Grove I2C port. Parts and wiring are in [docs/hardware.md](docs/hardware.md).

The panel code supports this one screen and this one encoder. It draws for a
128×128 screen with 16 grays, sends to the SSD1327 through the firmware's
driver, and reads the knob, its button and its RGB LED through the firmware's
encoder support.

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

To deploy, connect the board over USB and run this:

```bash
scripts/push.sh
```

The script runs the tests, bundles the sketch, and compiles it and `ui.py`
with `mpy-cross`. It tries the new sketch on the board before it replaces the
running one, so a sketch that fails to load is caught first. Then it installs
it, restarts it and checks that the new version is running. You can deploy
while the sequencer plays.

Avoid AMYboard Online's `Write to AMYboard` on a board running deepfield,
because it rewrites `sketch.py`.

## Layout

| Path | What it is |
|---|---|
| `sketch.py` | The board's sketch: its constants and the sounds |
| `sketch_parts/` | The rest of the sketch: the message builders, MIDI, CV and clock handling, the panel glue and boot. Bundled after `sketch.py` into one file for the board |
| `ui.py` | The optional front panel |
| `board/sketch.py` | The loader the firmware imports. It never raises an error, and if the sketch won't load, it runs the last good one |
| `scripts/push.sh` | Deploys to the board |
| `bench/` | The desktop simulator, auditions and panel benchmarks |
| `web/` | Builds the [project page](https://peteb4ker.github.io/deepfield/) from the code and docs |
| `.github/workflows/` | Tests on every push and pull request; the project page deploys from `main` |
| `tests/` | The test suite |
| `docs/` | The control map, architecture, hardware, the bank, verified AMY and firmware facts, and decisions |
| `CHANGELOG.md` | What changed in each version |
| `.claude/` | Agent tooling: a skill that renders a printable patch book, and one that keeps the docs consistent |


## Contributing

Contributions are welcome. Open an [issue](https://github.com/peteb4ker/deepfield/issues)
to report a problem or suggest an idea, or send a pull request.

## Credits

Built on [AMY](https://github.com/shorepine/amy) and the
[Tulip / AMYboard](https://github.com/shorepine/tulipcc) firmware by Brian
Whitman, Daniel PW Ellis and contributors (MIT).
`board_snapshot/default_sketch.py` is the firmware's factory sketch, kept for
reference.

## License

[MIT](LICENSE)

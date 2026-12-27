# Simulator

The desk simulator in `bench/`: what it runs, its commands, how it works, and
what it can't tell. What it found about AMY is in [amy-notes](amy-notes.md),
tagged `[sim ...]`.

`bench/` runs `sketch.py` unmodified on the desktop build of AMY, pinned to
AMY 1.2.211 (`9cdf615`), the commit the firmware build uses. It's the same C
code as the board's, with the same 256-sample blocks at 44.1 kHz (about 172 a
second). It runs much faster than real time. With the patches in
`bench/amy-patches/` applied, it gives the same result every run.
Firmware-only modules (`amyboard`, `midi`, ...) are stubbed out, and the real
`amy` module drives the engine.

## Commands

```bash
uv run python -m bench audition
```

Renders every patch to `printouts/sim/<version>/<patch>-<score>.wav`
(git-ignored) and prints peak, clipping, RMS, L/R correlation and brightness
(the Hann-windowed spectral centroid, `analysis.spectral_centroid`) for each,
plus each score's level spread across the bank. To render only some patches,
name them, as in `uv run python -m bench audition abyss hook`.

- Drifting pads play `chord` (an Am7 held 6 s, then its tail) and `sweep` (the
  same chord while CV1 goes 0 → 5 → 0 V).
- Chord stabs play `stabs`: off-beat sixteenths on A3 for two bars, then room
  for the echo. `scores_for(kind, tempo, voice)` picks scores by the sound's
  `voice`.
- Leads play `phrase`: two notes at `TEMPO_BPM` (`PHRASE` in
  `bench/scores.py`), A4 for two beats, then E5 held for four,
  then room for the echo.
- CV1 is routed to the pad cutoff at +100 % with offset −50 % (`CV1_CUTOFF` in
  `bench/sim.py`, the routing the panel would set) and sits at 2.5 V, the
  patch as designed, unless a score moves it.

```bash
uv run --no-sync python -m bench listen
```

Builds a page for comparing patches by ear, in `printouts/listen/`
(git-ignored; `--out` picks another folder). Every patch plays the same 8-bar loop at
`TEMPO_BPM` against a kick, hats and a bass, and the page switches between them
while the loop runs. It can mute and solo parts, and has a blind test. Serve
the folder to open it, because the page fetches its MP3s:
`python3 -m http.server -d printouts/listen`.

- Drifting pads hold chords, chord stabs play off-beat hits, and the leads play a
  line with soft, hard and overlapping notes (`bench/groove.py`).
- `--before path/to/sketch.py` adds an earlier version's patches, and a button (or
  V) switches the whole page between the two.
- Each stem is matched in loudness over the loop. A checkbox puts back the
  patches' own level differences.
- Each part is rendered on its own, so the shared bus clipper's effect on the
  pad and lead together isn't heard.
- The drums and bass are made in `bench/groove.py` for the page only.

```bash
uv run python -m bench live --score chord
```

This plays through the computer's speakers. Without `--score`, it listens on
a MIDI input instead, so a sequencer can play the simulator over USB. Pick the
input with `--port` and part of its name; `uv run python -m bench ports` lists
them. `--pad`, `--lead` and `--cv` pick the sounds and the CV1 voltage. Tell
anyone playing the rack before you start it, since it makes sound.

```bash
uv run python -m bench.panel_perf
```

This runs the sketch's own `service()` against fake panel hardware on a simulated
clock and prints, per scenario (idle, playing, turning a macro, the
screensaver, high CPU, forced redraws), Python time per call, drawing calls
per redraw, and peak allocation per call. CPython frees temporaries at once, so
its allocation figures understate MicroPython's. For the board's numbers, run
`uv run mpremote resume run bench/panel_board.py` beside the live sketch. It
pauses the panel's timer, makes the calls itself with the collector off, and
prints bytes and microseconds per call. It plays no notes.

```bash
scripts/sim-engine.sh
uv run --no-sync pytest
```

These install the engine built from AMY at the pinned commit with every patch in
`bench/amy-patches/` applied, then runs the tests on it. The first run builds
it into `build/sim-engine/` (about 30 s); later runs reinstall that build.
`uv sync --dev` builds the unpatched commit, and a plain `uv run` re-syncs to
it. CI, the project page's build and `scripts/push.sh` use the patched engine.

| Patch | Fixes |
|---|---|
| `0001-init-portamento-history.patch` | A gliding osc's first block read uninitialized memory, so simulator results changed from run to run on Linux |

```bash
uv run python -m bench.panel_movie
```

This plays the sketch's own panel code on the same fake hardware and draws
real pixels. Over 24 s it holds a pad chord, plays a lead note each beat, and
works the knob through a macro edit (undone), a pad-bank browse (cancelled)
and the System page, ending where it began. It writes an animated WebP with the OLED look to
`printouts/panel.webp`. The project page's hero is this loop.

```bash
uv run python -m bench.wavetables
```

This computes the wavetables and writes them to `wavetables/`. The files are
committed, and a test checks that they match their formulas. The simulator loads
them from there. Each table's harmonics stop at a limit set in that file, so its
high notes alias less.

The simulator's tests are in `tests/test_sim.py`, part of `uv run pytest`. They
hold every pad and lead pair under −0.5 dBFS and check the bank's loudness
match, and are skipped when the engine isn't built (`uv sync --dev` builds it).

## How it works

- **CV1** comes from a spare oscillator (249) through AMY's
  `set_cv_from_osc`. A sine at 0.0001 Hz with `phase=0.25` holds +`amp` volts.
  CV2 (`ext1`) isn't fed, so it reads 0 V. A `Sim` takes the CV routing as
  `routing`, as if it had been set on the panel's CV page.
- **MIDI** goes in as raw bytes through AMY's parser
  (`amy.inject_midi_bytes`), the path the MIDI jack uses inside AMY. The
  firmware's own MIDI code isn't simulated.
- AMY's `live()` doesn't open MIDI inputs on macOS, so `bench live` forwards
  them with `mido`.
- `bench.analysis.loudness_lufs` gives K-weighted loudness (BS.1770, ungated).
  Compare patches on the same kind of steady segment.

## What it can't tell

- **CPU.** `render_load()` on a desktop says nothing about the ESP32, so
  measure the 0.85 budget on the board.
- **Firmware behavior.** This covers its MIDI handling, CC maps and clock
  following, real CV-input noise and range, and the DAC and 10 Vpp output
  stage.
- **How it should sound.** That's decided by ear, on the rack.

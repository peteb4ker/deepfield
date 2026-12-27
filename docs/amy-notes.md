# AMY notes

Verified facts about the AMY synth engine as this board's firmware runs it (AMY
9cdf615): API behavior, gotchas, CPU costs and patterns that work. Each fact is
tagged with where it was checked. Firmware and MicroPython facts are in
[board-notes](board-notes.md). The upstream docs are sometimes ahead of or
behind this build, so only verified behavior goes here.

## CPU

- `amy.render_load()` reports the CPU load, 1.0 being full. Python work on the
  other core barely shows in it. [board 2026-12-09]
- **The overload failsafe** trips when the smoothed load stays at or above 0.98
  for more than 250 ms. It resets every note, oscillator and the sequencer
  (`RESET_ALL_NOTES | RESET_ALL_OSCS | RESET_SEQUENCER`) and plays four
  descending tones. Synths keep their voices but every oscillator's settings go;
  the sequencer keeps its tick count and sync mode.
  [source AMY 9cdf615] [board 2026-12-10]
- `amy.set_render_load_threshold(x)` trips the failsafe on demand. At 0.2 it
  tripped after 254 ms. [board 2026-12-10]
- **Two cores.** The board builds AMY with `max_oscs=250` and `multicore=1`.
  Each block, the second core renders oscillators 0–124 and the main core
  125–249, then the main core runs every bus effect alone. A block costs about
  `max(core A, core B) + effects`. A voice's oscillators come from one end or
  the other by its AMY voice number (odd numbers start at 0, even at 125), and
  voices are handed out lowest-free in the order synths are built. Held Glow
  notes cost in pairs (1: 0.50, 2: 0.51, 3: 0.65, 4: 0.65, 5: 0.80, 6: 0.80)
  because a pair renders in parallel. [source AMY 9cdf615] [board 2026-12-09]
- **Only audible oscillators cost CPU.** An LFO costs once per block, not per
  sample. A released oscillator stops rendering when its
  release falls below threshold. A bus effect at level 0 is skipped, and an EQ
  band at 0 dB is skipped. [source AMY 9cdf615]

Costs at idle, with Glow or Abyss and Hook loaded. [board 2026-12-09]

| Item | Cost |
|---|---|
| Reverb, per bus | 0.10–0.11 |
| Chorus (pad bus) | 0.04 |
| Echo (lead bus) | 0.02 |
| Bus soft-clipper, per bus | 0.01–0.015 |
| Bus EQ, 2 bands | 0.007 |
| Everything else | 0.04 |
| Total at idle | 0.35 |
| Drifting pad voice (2 × 6 saws, a 24 dB filter each) | 0.15 per voice per core |
| Unison copy | 0.008 (estimate) |
| Hook, one synth per side | 0.10–0.11 |
| Hook, both sides on one synth | 0.18 (all on one core) |
| The firmware's drum kit, unplayed | 0.006 |

Peaks with a 6-note pad chord and a Hook note held 2.5 s, sampled every 20 ms
by `bench/cpu_board.py`, at 4 pad voices. Peaks swing ±0.03 run to run.
[board 2026-12-10]

| Patch | Peak |
|---|---|
| Abyss chord, no lead | 0.66 |
| Abyss chord + Hook | 0.75 |
| Glow chord + Hook | 0.76 |
| Dub chord + Hook | 0.60 |
| Abyss + Hook after 5 program changes | 0.75 |

With both parts on one bus and one space (since v0.40), the load is 0.21 at
idle. The table gives the peaks with 4 pad notes (57, 60, 64, 67) and a Hook
note (69) held 2.5 s, sampled every 20 ms. A chord stab holds 2 voices, so 2 of its
4 notes sound. [board 2026-12-11]

| Patch | Peak |
|---|---|
| Glow + Hook | 0.60 |
| Abyss + Hook | 0.61 |
| Dub + Hook | 0.48 |
| Pluck + Hook | 0.44 |
| Organ + Hook | 0.40 |

What each change saved from Abyss or Glow with Hook at 6 pad voices (peak 0.92
and 0.91), measured by changing the sound data in memory
(`bench/cpu_options.py`). [board 2026-12-10]

| Change | Abyss | Glow |
|---|---|---|
| Pad voices 6 to 5 | 0.90 | 0.90 |
| Pad voices 6 to 4 | 0.77 | 0.79 |
| Pad copies 6 to 4 | 0.84 | 0.84 |
| Pad layers 2 to 1 | 0.79 | 0.79 |
| Hook copies 8 to 6 | 0.91 | 0.91 |
| Hook reverb off | 0.81 | 0.81 |
| Pad chorus off | 0.87 | 0.87 |

## Synths and voices

- `amy.send(synth=N, num_voices=0)` frees a synth and clears its MIDI maps.
  Changing `num_voices` rebuilds the synth; send `num_voices=0` before
  rebuilding with a new structure. [source AMY 9cdf615] [sim AMY 9cdf615] [board 2026-12-09]
- **A resize resets `synth_level`** and takes the lowest free voice numbers after
  freeing the synth's own. Send the level again after it. [sim AMY 9cdf615]
- In a command with `synth=`, oscillator numbers, `mod_source` and
  `chained_osc` are voice-relative. [board 2026-11-28]
- A note-on to `synth=N` with no `osc` triggers every oscillator in the voice.
  LFO oscillators stay silent because they're referenced as a `mod_source`.
  [board 2026-11-28]
- **Voices share their settings.** A `synth=` command reaches every voice, and growing
  a synth clones voice 0 into the rest (`snapshot_voice_config`). There's no
  `voices=` parameter, and `get_synth_commands` gives only voice-relative
  oscillators, so one voice's LFO can't be addressed. [source AMY 9cdf615]
- **Synths have no legato or note stack.** A one-voice synth sends every note-off to its
  voice (`instrument_voice_for_note_event` returns voice 0), so an overlapping
  note's note-off releases the next note, about 18 dB down into its release.
  Detached notes still glide. With two voices or more, a note-off releases its own
  note. AMY's CV note output (`note_output.c`) has a
  note stack; synth voices don't. [source AMY 9cdf615] [sim AMY 9cdf615]
- **A note map plays one MIDI note on several synths.**
  `amy.send(synth=2, midi_note_cmd='-1,0,0,1,0,i2n%nl%vZi18n%nl%v')` runs both
  commands for every ch 2 note. `-1` means all notes (`dump_state` shows 128
  `i2io` lines), and rebuilding doesn't stack them. `%n` is the note, `%v` the
  velocity as a 0–1 float, `%V` the value as an integer, `%i` the channel
  (`substitute_midi_special_values`). [source AMY 9cdf615] [sim AMY 9cdf615] [board 2026-12-09]
- A note map runs only for MIDI input. A direct `amy.send(synth=2, note=...)`
  plays synth 2 alone. [board 2026-12-09]
- Synths above 16 have no MIDI channel of their own. [board 2026-12-09]
- `amy.send(synth=N, synth_level=x)` sets a per-synth master level.
  [board 2026-12-07]

## Oscillators and modulation

- A dict sets only the `CtrlCoef` keys it names. `filter_freq={'ext0': 0.8}`
  leaves `const`, `eg1` and the rest as they were. [board 2026-11-28]
- `mod_source=[a, b]` gives two modulators, with `a` driving `mod0` and `b`
  driving `mod1`. [board 2026-11-28]
- **Velocity on `amp` works in dB.** Each input maps 0..1 to −60..0 dB, and the
  coefficient scales that. `amp={'vel': 0.2}` puts the softest note about
  12 dB down. `'const'` on `amp` is an overall gain, and 0 mutes the
  oscillator.
  [board 2026-11-28]
- **Velocity on `filter_freq` counts octaves.** `{'const': f, 'vel': x}` puts the
  cutoff at f × 2^(x × velocity). [source AMY 9cdf615] [sim AMY 9cdf615]
- **Velocity on `dist_drive` counts doublings.** `dist_drive={'const': 0.6, 'vel': 3}`
  gives 0.6 at velocity 0 and 0.6 × 2³ = 4.8 at velocity 1. Drive is capped at
  16. [source AMY 9cdf615] [sim AMY 9cdf615]
- **Velocity on `freq` is linear in octaves.** `freq={'vel': x}` shifts pitch by
  x × velocity octaves. [sim AMY 9cdf615]
- **`freq={'const': 440, 'note': 1}` plays the note as written,** and `const` 220
  plays an octave below. An oscillator sent no `freq` plays the note as written.
  [sim AMY 9cdf615]
- **Unison groups play chords.** A saw with
  `unison=[4, 0, 0, 1, 4, 3/12, 7/12, 10/12]` plays 220, 261.6, 329.6 and
  392 Hz from note 57. Up to 4 groups, each with its own interval, and at most
  8 copies per oscillator. [sim AMY 9cdf615]
- **Duty modulation reaches a pulse unison cluster.** A pulse with `unison`
  and `duty={'const': 0.5, 'mod0': 0.35}`, swept by a 0.35 Hz sine LFO,
  renders a held Am7 that differs from the same patch at a fixed 0.5 duty by
  a −22 dB RMS difference signal. This is the Strings pad. [sim AMY 9cdf615]
- **`WAVETABLE` plays a table of 64 cycles, 256 samples each,** loaded with
  `amy.load_sample(wavfile, preset=n)` as 16-bit mono (32 KB). `preset` picks the
  table and `duty` the position in it, 0 to 1, blending neighboring cycles.
  `duty` takes envelope and LFO coefficients, and `unison` works as on a saw.
  [source AMY 9cdf615] [sim AMY 9cdf615]
- **A wavetable isn't band-limited.** A table whose cycles hold every harmonic
  aliases at −24 dB of the signal at A4, so limit the harmonics in the table.
  [sim AMY 9cdf615]
- **A wavetable unison copy costs about twice a saw copy** on a desktop. The
  board's cost hasn't been measured. [sim AMY 9cdf615]
- **`RESET_ALL_OSCS` unloads every loaded sample and wavetable,** and the
  overload failsafe sends it, so load them again after one. [sim AMY 9cdf615]
- **An allocated oscillator with no settings still sounds.** A voice's unset
  oscillator plays a full-level sine at the note, so configure every one of
  `oscs_per_voice`. [sim AMY 9cdf615]
- **A chain shares its head's pan and bus.** Oscillators linked by
  `chained_osc` follow the head's `pan`, so a chain is mono. For stereo, use
  separate unchained oscillators per side, each with its own filter and
  envelope. [board 2026-11-28]
- **Chains render bottom-up, and distortion comes before the filter on every
  oscillator.** For head → A → B: B renders, A adds itself and A's filter
  processes A+B, then the head (a `SILENT` oscillator) applies its amp envelope
  and then its distortion to the whole voice. To saturate after the filter, put
  `dist_clip` on a silent head. [source AMY 9cdf615] [sim AMY 9cdf615]
- **Two detuned oscillators panned hard apart beat only where they mix,** so
  neither channel warbles on its own. For a warble, both must reach the same
  channel. [sim AMY 9cdf615]
- **An LFO with no `phase` runs on from note to note.** Sending
  `phase` sets a trigger phase, and the LFO restarts there at every note-on.
  Either way, chord notes struck together use voices that advance together, so
  their LFOs stay in lockstep. [sim AMY 9cdf615]
- **An LFO's rate ignores the note.** `freq={'const': 4, 'note': 1}` on an LFO
  gives 4.0 Hz at A4 and A5 alike. Mod sources aren't sent the note.
  [sim AMY 9cdf615]
- `amy.set_cv_from_osc(0, osc)` drives `ext0` from an oscillator's output, read
  as volts. A sine at 0.0001 Hz with `phase=0.25` holds +`amp` volts, a pulse at
  duty 0.99 reads −`amp`, and a saw starts mid-ramp. [sim AMY 9cdf615]
- **An osc's portamento history starts uninitialized.** Nothing sets
  `msynth->last_logfreq` before the osc's first rendered block, so with
  `portamento` set that block glides from whatever the allocation held. The
  first note on each gliding osc after it is allocated is affected. Upstream
  `main` still has it. The simulator builds AMY with a one-line fix
  (`bench/amy-patches/`), and the firmware doesn't have it. [source AMY 9cdf615]
  [sim AMY 9cdf615]

## Effects, levels and dynamics

- Effects are per bus (0–3). Set them after building the synths, because
  loading a factory patch rewrites the chorus. [board 2026-11-28]
- **Each osc plays into one bus** (its `bus` field), and a bus runs its effects
  in place, in the order dist, EQ, chorus, echo, reverb. The buses are then
  summed, each at its own `volume`. There's no bus-to-bus send and no
  per-voice send level. Echo adds `level × delay` to the dry signal and reverb
  adds `level × tail`, so the dry signal always passes at full. Sharing a
  reverb means sharing a bus. [source AMY 9cdf615]
- **Resending an echo keeps its tail.** `config_echo` allocates the delay line
  only when there is none, so a full `echo=` string sent again (as after a
  program change) changes the settings without clearing the repeats.
  [source AMY 9cdf615]
- **Level-only reverb and chorus updates.** `reverb='0.6'` and
  `chorus='0.9'` change only the level and keep the rest of the effect.
  [source AMY 9cdf615] [sim AMY 9cdf615]
- **Partial updates work.** A bus `echo='0.7,,,0.75,'` changes only level and
  feedback (blank fields stay unset), so the delay buffer isn't rebuilt.
  `dist_drive` and `volume` can be sent to a bus on their own, and a
  `filter_freq` or `pan` dict sets only the coefficients it names.
  [source AMY 9cdf615] [board 2026-12-07]
- **Bus `volume` 1.0 is quiet.** The range is 0–11 (`amy.MAX_VOLUME`).
  [board 2026-11-28]
- `amy.send(volume='1,1')` raises `ValueError`. Set each bus on its own with
  `amy.send(bus=N, volume=x)`. [board 2026-11-28]
- **The only dynamics are waveshapers.** AMY has no compressor or limiter. A true
  compressor would need C in `amy_external_bus_postprocess_hook`, that is,
  custom firmware. [source AMY 9cdf615]
- **Each bus has a soft-clipper,** set with
  `amy.send(bus=N, dist_clip=1, dist_drive=d, dist_mix=1)`.
  The curve is `y = v − v³/3` on `v = d·x` clamped to ±1, so a bus can't pass
  2/3 of its internal full scale. It runs before the bus's chorus, echo and
  reverb, whose tails can add a little on top. At bus volume 1 its ceiling is
  about −12.6 dBFS at the output. Drive below 1 keeps normal playing in the
  gentle part of the curve. `dist_fold` and `dist_crush` are also available.
  [source AMY 9cdf615] [sim AMY 9cdf615]
- The clipper costs about 0.01 CPU per bus. [board 2026-12-06]
- The final mixdown has a fixed soft knee from 0.9 to 1.05 of full scale, then
  hard-clips. [source AMY 9cdf615]
- Without the clipper, at bus volume 4, full-velocity six-note pad chords run
  7–10 dB over full scale. With drive 0.7 at volume 3.4, the worst case found
  (a wide six-note chord at CV1 0 V plus the lead) peaks around −1 dBFS.
  [sim AMY 9cdf615] [board 2026-12-02]
- Through the shared bus's clipper at drive 0.7, the drifting pads match in
  loudness within about 0.2 dB and the leads within about 0.2 dB, K-weighted
  (a held three-note chord, a held lead note). [sim AMY 9cdf615]
- A bus `eq='4,3,3'` after the clipper acts as about +3 dB of flat makeup gain.
  [sim AMY 9cdf615]
- `amy.dump_state()` shows what's loaded, with coefficients rounded (0.9 shows
  as `0.8`), so it's no source of exact values. [board 2026-12-07]

## MIDI inside AMY

- **A program change loads an AMY preset over the synth on that channel**
  before Python sees the message (`amy_received_program_change`), with no off
  switch. It also rewrites that synth's bus EQ and chorus. The sketch rebuilds
  its patch and the space over it. [source AMY 9cdf615] [board 2026-12-07]
- **No CC touches the patches by default.** AMY maps CCs only through
  per-synth `ic` mappings, and the board has none (`dump_state` shows only the
  `i1ic255` clear-all headers). The Juno CC handler isn't enabled. CCs 0–127 on
  ch 1 and 2 change nothing. [board 2026-12-07] [sim AMY 9cdf615]
- **AMY acts on three CCs itself**, for the synth with the channel's number
  only: CC 64 is a sustain pedal, CC 123 all notes off, and CC 0 picks the
  bank the next program change loads from. A CC map passes the pedal to another
  synth: `'64,0,0,127,0,i18ip%V'`. [board 2026-12-09]
- **CC 123 leaves notes sounding on a synth with two voices or more.** AMY sends
  the synth note 0 at velocity 0, and `instrument_voice_for_note_event` marks
  every voice free without releasing it. The notes sound until their voices are
  reused, and their own note-offs no longer reach them. A one-voice synth
  releases normally, and so does `synth=N, vel=0` with no note.
  [source AMY 9cdf615] [sim AMY 9cdf615]
- With no synth on a channel, AMY ignores it. [sim AMY 9cdf615] [board 2026-12-09]
- `amy.inject_midi_bytes` fails on the board (it calls a `_amy` module the
  firmware lacks). `amy.process_single_midi_byte(b)` works, one byte at a time,
  through the same path as the MIDI jack, maps included. [board 2026-12-09]

## The sequencer and MIDI clock

- The sequencer runs at 48 PPQ, and `amy.sequencer_ticks()` counts 48 a beat on
  either clock. On its own timer it adds 1 at a time, and under MIDI clock
  `sequencer_midi_clock_tick()` adds 2 per F8 in one go.
  [source AMY 9cdf615] [board 2026-12-10]
- The first F8 latches AMY into external-clock mode. Its own timer stops, MIDI
  Start resets the count to 0, and Stop freezes it. [source AMY 9cdf615]
- AMY measures no tempo from MIDI clock. The sequencer only steps with it.
  [source AMY 9cdf615]

## Patterns that work

- **The stereo unison pair.** Split one cluster across two oscillators panned
  apart. A hard-panned oscillator lands 3 dB over a centered one, so use amp
  `const` 0.7. Layers are unison groups, as in
  `unison=[n*layers, spacing, offset, 1, layers, interval_oct]`. This is
  `stereo_unison()`. [board 2026-11-28]
- **Unison copies on an even grid beat in step.** `unison=[n, spacing, offset]`
  spaces its copies evenly, so their beat rates are multiples of one step and
  line up periodically, which sounds like a flanging sweep on a held note. To
  break it up, `unison_grid()` gives the left side ±D in `ceil(N/2)` even steps
  and the right ±0.73 D in `floor(N/2)` steps, shifted up by 0.155 D, so no two
  copies line up. [sim AMY 9cdf615]
- **A `freq` dict replaces every coefficient.** `freq={'const': 220}` plays
  220 Hz whatever the note. To transpose a layer an octave down, send
  `freq={'const': 220, 'note': 1}`. A unison offset of −1 octave doesn't move
  the pitch. [sim AMY 9cdf615]
- **CV can drive a parameter with no Python loop.** Add
  `'ext0': oct_per_volt` to `filter_freq`. To center a 0–5 V range on a target cutoff, set
  `const = target / 2**(k * 2.5)`. [board 2026-11-28]
- **Opposite-polarity modulation per side** (`mod0` +x on the left, −x on the
  right) moves the stereo image without changing the overall level.
  [board 2026-11-28]

# deepfield: stereo poly voice for melodic techno / deep house

An AMYboard (ESP32-S3, MicroPython, AMY synth engine) in a Eurorack case, as a
10HP module. This repo owns its software. `sketch.py` and `sketch_parts/` here
hold everything that runs on the board, bundled into one file
(`bench/bundle.py`) so the board gets one sketch.

**Purpose.** deepfield plays stereo pads, leads and chord stabs. Other modules
in the case cover the mono parts (bass, mono plucks), so don't build them here.

**Principle.** The AMYboard can be set up in almost any way. deepfield makes
those choices ahead of time in `sketch.py` and keeps a small set of patches.
That keeps playing simple, with a few controls that play the module. A new option becomes a build-time choice, such as a patch or a
constant, rather than a live parameter or a panel menu.

## Hard constraints

- **The panel is optional.** The OLED and encoder were fitted on 2026-12-09
  (`ui.py`, see [docs/hardware.md](docs/hardware.md)). Nothing needed to play
  may depend on them. With no panel, or a failing one, the board must still
  boot and play from MIDI and CV.
- **The board has no USB connection on stage.** It runs from rack power alone.
  All live control comes from a MIDI sequencer (expression CCs and program
  changes) and the 2 CV inputs. Anything that needs the REPL is a
  development tool.
- **The AMYboard makes the whole sound.** Oscillators, filters, envelopes and
  effects are all internal. Don't suggest patching CV outs to external VCFs or
  VCAs, because CV outs update once per audio block, about 170 times a second,
  which is too slow for audio.
- **CPU.** Plan for 4 concurrent notes, the limit every patch works to. Check
  with `amy.render_load()` while holding 4 pad notes and a lead note, and keep
  the peak under about 0.85, because above that the overload failsafe stops
  the sound and plays four descending tones.
  Costs are in [docs/amy-notes.md](docs/amy-notes.md).
- **The board must always boot.** If the sketch crashes at boot, the firmware
  replaces it with its factory default. At the desk that's easy to fix, but on
  stage the set would continue with the wrong sound. So the loader
  `board/sketch.py` must never raise, and it falls back to the last good
  sketch (`sketch_good.mpy`).
- **Don't use AMYboard Online's `Write to AMYboard`.** It rewrites `sketch.py`
  (knob blocks, CC maps). Its Simulate mode is fine for trying ideas.

## Workflow

- Python tooling lives in the uv project env, so run it as
  `uv run mpremote ...`. Don't install tools globally or with brew.
- To deploy, run `scripts/push.sh`. It runs the unit tests, quiets the panel,
  bundles the sketch and compiles it and `ui.py` with `mpy-cross`, copies `ui.mpy`, dry-runs
  the compiled sketch on the board (errors surface before the live sketch is
  replaced), copies `sketch_core.mpy` and the loader `board/sketch.py` (the
  board's `/user/current/sketch.py`), restarts the sketch, checks the new
  version runs (rebooting if not), and saves it as the last good sketch
  (`sketch_good.mpy`). It works while the sequencer plays.
- **Simulator.** `uv run python -m bench audition` renders every patch to WAV
  on the desktop AMY engine (the firmware's AMY commit) and measures it.
  `python -m bench live` plays through the Mac, from a score or a sequencer
  over USB. It catches broken, stuck or clipping patches before a push. It can't
  measure CPU or firmware behavior. See [docs/simulator.md](docs/simulator.md).
- **Tests.** `uv run pytest` runs everything off the board. `tests/` covers
  `sketch.py` (builders, bank ranges, boot order, and a MicroPython compile
  check with `mpy-cross`), and `tests/test_sim.py` plays it on the simulator.
  The patch-book, project-docs and docs-sync skills and the project page
  (`web/`) have their own suites. GitHub Actions runs everything on every push and PR. Tests check
  that the sketch builds and sends what it means to; only the user's ear
  decides how it should sound.
- **Project page.** <https://peteb4ker.github.io/deepfield/> is built by
  `web/build_site.py` and deployed by Actions from `main`. It's generated from
  the code and docs, so make changes there rather than on the page.
- Only one program can hold the serial port. If mpremote hangs, something else
  (screen, the web editor) has it.
- The user is often playing while we work. Don't play test notes or reboot the
  board without saying so, and measure CPU while their sequence runs where you
  can.
- **The loop.** Change, push and commit, then ask the user how it sounds. Only
  their ear can say whether a sound is right. What they say turns into a
  change (the next version), a decision in [docs/decisions.md](docs/decisions.md),
  or open work in a [GitHub issue](https://github.com/peteb4ker/deepfield/issues).
  Their words themselves aren't recorded, so leave out listening notes,
  opinions and quotes.
- Commit after every push that they hear. Bump the version in the sketch
  header (`v0.N`) and `VERSION`, add the version's section to
  [CHANGELOG.md](CHANGELOG.md), and say in the message what changed sonically.
- **Docs.** Follow the project-docs skill
  ([.claude/skills/project-docs/SKILL.md](.claude/skills/project-docs/SKILL.md))
  whenever a change touches what the docs say. The docs hold facts,
  measurements and decisions in force, written plainly in its voice rules.
- **Before a commit,** run the docs-sync skill
  ([.claude/skills/docs-sync/SKILL.md](.claude/skills/docs-sync/SKILL.md)). It
  updates the docs and their screens (`docs/screens/`) for the staged
  change and signs it off. A hook stops any `git commit` of code it hasn't
  signed off, and `git commit -a` always.
- **The repo is public** (GitHub, `deepfield`). Keep names, personal details
  and verbatim quotes out of the code, docs and commit messages.

## Decisions

Sound and behavior choices are the user's, including which CC does what, the
bank's contents, defaults and ranges. Propose options, then record the answer in
[docs/decisions.md](docs/decisions.md) before building.

## Backlog

Open work is [GitHub issues](https://github.com/peteb4ker/deepfield/issues), written to the project-docs skill. Each has
a title saying what a user would notice, what's needed, and what done looks
like.
The user's sign-off on a choice is recorded on its issue. A fix's branch is
`fix/<N>-<slug>`, its PR title ends `(#N)`, and its description ends with
`Fixes #N`. The docs describe what exists, and the issues hold open work.

## Code conventions

- Every tunable value is a named constant at the top of the sketch, with a
  comment giving its unit and its audible effect.
- Builders return lists of `amy.send()` keyword dicts and never send
  anything; only `boot()` talks to AMY. That keeps them testable on the
  desktop. The patch book relies on `boot_messages(pad, lead)`.
- The sketch must stay valid MicroPython, so avoid `{**a}` dict unpacking and
  CPython-only modules. The `mpy-cross` test catches syntax errors.
- Verify AMY behavior on the board before relying on it. The upstream docs are
  sometimes ahead of or behind this firmware. Record what you verified, with
  its source tag, in [docs/amy-notes.md](docs/amy-notes.md) (AMY) or
  [docs/board-notes.md](docs/board-notes.md) (firmware and MicroPython).
- US English.

## Where things are

| Doc | Read it when |
|---|---|
| [docs/hardware.md](docs/hardware.md) | Jacks, CV ranges, board paths, boot, recovery, deploying |
| [docs/amy-notes.md](docs/amy-notes.md) | Writing AMY code: verified API facts, gotchas, CPU costs |
| [docs/board-notes.md](docs/board-notes.md) | Firmware and MicroPython behavior: MIDI callbacks, clock, timers, memory, panel I2C |
| [docs/architecture.md](docs/architecture.md) | Changing how the sketch is put together |
| [docs/control-map.md](docs/control-map.md) | Anything about MIDI, CC, program-change, CV or panel control |
| [docs/sound.md](docs/sound.md) | Designing or tweaking sounds: target, roles, design rules |
| [docs/patches.md](docs/patches.md) | The bank and the ideas not yet built |
| [docs/simulator.md](docs/simulator.md) | Auditioning or testing patches off the board, and what the sim can't tell |
| [docs/decisions.md](docs/decisions.md) | Checking whether something is already decided |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |

Upstream docs: [AMYboard](https://github.com/shorepine/tulipcc/tree/main/docs/amyboard),
[AMY API](https://github.com/shorepine/amy/blob/main/docs/api.md),
[AMY synth](https://github.com/shorepine/amy/blob/main/docs/synth.md).

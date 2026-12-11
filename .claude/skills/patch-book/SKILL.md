---
name: patch-book
description: Render the AMYboard patch book, a designed, printable landscape PDF with one synth-panel page per patch (unison oscillator map, stereo field, filter curve (with the CV sweep when a patch has one), envelopes, LFO movement, effect knobs), index cards for patch ideas, and the live controls. Use this whenever the user asks for a printout, PDF, patch sheet, cheat sheet or reference card of the patches or sounds, wants to "see the patches", wants something to keep beside the rack, or after the bank changes and they'd like a fresh copy, even if they don't say "patch book".
---

# Patch book

The script reads the repo and draws the book. Nothing is typed in by hand, so
the PDF is only as current as `sketch.py` and the docs.

```bash
uv run python .claude/skills/patch-book/scripts/patch_book.py
```

Run it from the repo root. It writes `printouts/patch-book-<version>.pdf`
(`printouts/` is git-ignored) and prints the path and page count.

- `--out FILE`: write somewhere else.
- `--white`: plain white paper instead of the cream background, to save ink.

reportlab is a dev dependency in `pyproject.toml`; `uv run` installs it.

## Where each page comes from

| Page | Source |
|---|---|
| Cover | Version from the `sketch.py` header; git short hash; boot sounds from `PAD_SOUND` / `LEAD_SOUND`. |
| One page per patch | Every key of `PADS` and `LEADS` in `sketch.py`. Dub (a pad with `voice='chord'`) has no drift LFOs, so its Movement panel reads "static". The comment above each key is the blurb. The PC comes from the "In the bank" table in `docs/patches.md`, matched by name. |
| On the drawing board | The "Ideas" table in `docs/patches.md`: rows with no matching key in the sketch. |
| Live controls | The "MIDI and CV" table in `docs/control-map.md`. |

The patch pages don't re-derive the sound from the dicts. The script loads
`sketch.py` against a stub `amy` and calls its `boot_messages(pad, lead)` once
per patch, so the drawings show what the board would receive: the real unison
grid, pan values, breakpoint strings, filter coefficients and bus effects. If
the builders change, the drawings follow. If a new kind of part arrives (the board
has two parts at most, so this is unlikely), add a bank to the sketch, a kind to
`model.KIND_SYNTH`, and a loop in `book.sketch_patches`.

Leads come in two voices. `model.build_patch` spots the chained 'pair' voice
(Sirens) by a `chained_osc` on osc 0 and reads the saws, filter and LFO from
the chain; the panels draw it as saws A and B (ink and plum, not L and R),
with the detune LFO and the velocity drive range on the Movement module.

## Code and tests

`scripts/patch_book.py` is a thin entry point. The `scripts/patchbook/`
package does the work, and its `__init__` lists the modules in dependency
order. The data side (`sources`, `sketch`, `model`, `book`) doesn't draw, and
the drawing side (`draw`, `panels`, `pages`, `render`) doesn't read files.

```bash
uv run pytest .claude/skills/patch-book/tests
```

The suite uses a miniature repo fixture. Layout tests render onto a canvas
that records where every string lands, and fail if text leaves its panel,
card or page. They run against deliberately extreme patches as well as normal
ones. Add a case there when a new kind of patch arrives.

Stamps: **DRAFT** on every patch page while `sketch.py` has uncommitted
changes, and **BOOTS** on the patches the sketch boots with.

## After rendering

Look at every page before handing it over: open the PDF with the Read tool
(one page or one range per call, e.g. `pages: "1-7"`). The layout tests catch
text leaving its box, but not text colliding with a drawing or an empty
module. Fix the layout in the package rather than shortening the docs.

Then send the file to the user with SendUserFile.

## Design language

Keep it consistent when extending it. It's a vintage synth patch chart on
cream stock:

- Navy ink `#1C2B3A`. **Orange = left channel, teal = right channel**
  everywhere (unison copies, pan dots, LFO curves). Gold for CV1, plum for
  pan drift and drive.
- Modules are rounded panels with a navy tab and letter-spaced caps, like
  screen-printed panel legends. Values are in Courier under each drawing.
- Standard PDF fonts only (Helvetica, Courier). Text goes through `clean()`,
  which maps characters outside cp1252 (→, ≈, −) to ASCII.

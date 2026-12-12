---
name: project-docs
description: Keep deepfield's documentation and backlog objective, current, consistent and plainly written. Defines the doc set, what belongs in each file and what never does, how open work is written as GitHub issues, the writing rules and the voice, and a checker that enforces them. Use this whenever you create, edit, move or review anything in docs/, README.md, CLAUDE.md or CHANGELOG.md, or open, update or close a GitHub issue; after any change to the sketch, panel, bank, controls, hardware or tooling that leaves a doc out of date; when recording a decision, bumping the version, or verifying an AMY or firmware fact. Use it even when the user doesn't mention the docs.
---

# Project docs

The docs are the reference for people and agents working on deepfield. They
say what the system is, what's decided and what's verified. What's left to do
lives in [GitHub issues](https://github.com/peteb4ker/deepfield/issues). Anything else belongs in neither.

## The doc set

Each fact has exactly one home. Other files link to it instead of repeating it.

| File | Holds | Never holds | Update when |
|---|---|---|---|
| `README.md` | Visitor overview: what it is, features, hardware, getting started, repo layout, credits, license | Internals, history | Features, setup or layout change |
| `CLAUDE.md` | Agent brief: hard constraints, workflow, code conventions, the doc index | Facts that have a home in `docs/` | The workflow or the rules change |
| `CHANGELOG.md` | One section per version, newest first: what changed in sound or behavior | Reasons, opinions, plans | Every version bump |
| `docs/hardware.md` | The rig, jacks, CV electrics, board paths, boot, recovery, deploying | AMY or firmware API facts | Wiring, parts, paths, push or recovery change |
| `docs/control-map.md` | The performance interface: the MIDI and CV table, the front panel | Implementation | A control, range or panel behavior changes. The sketch follows this file |
| `docs/architecture.md` | How the code is organized and runs: files, layers, synths and buses, boot order, runtime, deploy chain | Measurements, history | The structure changes |
| `docs/patches.md` | The bank, and ideas not yet built | Listening notes | A patch is added, removed or renumbered; an idea is added or dropped |
| `docs/sound.md` | The sound target: genre, roles, design rules | Per-patch detail | The target changes (a decision) |
| `docs/amy-notes.md` | Verified AMY engine facts: `amy.*` behavior, gotchas, CPU costs, patterns | Firmware or MicroPython facts | An AMY fact is verified or disproved |
| `docs/board-notes.md` | Verified firmware and MicroPython facts: sketch loading, MIDI into Python, clock and sequencer, timers, memory, the panel's I2C costs | AMY engine facts | An `amyboard.*`, `tulip.*`, `midi.*`, `machine`, `gc` or I2C fact is verified |
| `docs/simulator.md` | Using the desk simulator, how it works, what it can't tell | Findings (they belong in `amy-notes.md`) | `bench/` changes |
| `docs/decisions.md` | Decisions in force, by area | Superseded decisions | The user signs off a choice |
| GitHub issues | Open work, one issue each | Facts that belong in a doc, finished work | Work is found, changes or is finished |

A new doc needs a row here and in the checker's `DOCS` before it's written.

`docs/screens/` holds the panel's screens as `ui.py` draws them, for
`control-map.md`. The [docs-sync](../docs-sync/SKILL.md) skill redraws them;
never edit them by hand.

The [project page](https://peteb4ker.github.io/deepfield/) (`web/build_site.py`)
is generated from the code and these docs and holds nothing of its own: its
bank and controls come from the tables below, its intro and commands from
`README.md`, and its docs index from each doc's title and first scope
sentence. Write that first sentence so it stands alone. To change the page,
change the doc.

## What goes in

Every sentence is one of these:

- A fact about the system as it is on the default branch, in the present tense.
- A verified fact about AMY, the firmware or the hardware, tagged with where it
  was checked.
- A measurement, with its conditions.
- A decision in force.

Open work goes in an issue rather than a doc.

## What stays out

- **Verdicts and opinions,** such as how something sounded, looked or felt. A
  listening result turns into a change (a new version, in `CHANGELOG.md`), a
  decision (`decisions.md`) or an issue, and the verdict itself isn't
  recorded.
- **Quotes and names.** Refer to "the user". Write the decision, not who said it.
- **History and narrative,** such as how it got this way, what it used to be,
  or attempts that failed. `CHANGELOG.md` has the version history and git has the rest. A
  lesson from a failure stays only as a present-tense rule ("copies over USB
  time out while the panel redraws, so `push.sh` quiets the panel").
- **Transient notes,** such as "tomorrow", "for now", reminders, maybes and
  musings. Open work belongs in an issue with a done condition.
- **Duplicates.** Move the fact to its home and link to it.

## Writing rules

- An H1 title, then a scope paragraph saying what the file holds.
- Present tense. No version numbers in headings, except in `CHANGELOG.md`.
  Mention a version in text only when a fact depends on it ("since v0.33").
- Versions are `v0.N`. Dates are `YYYY-MM-DD`. US English. Every number has
  its unit.
- Code, identifiers, file names, UI labels and error messages go in backticks.
  Double quotes are for short terms, not for quoting people.
- Tables for anything enumerable, bullets for facts, short paragraphs only to
  explain.
- **Source tags** in `amy-notes.md` and `board-notes.md`. Every top-level bullet
  and every paragraph carries at least one:
  - `[board YYYY-MM-DD]`: measured or seen on the board.
  - `[sim AMY <commit>]`: seen in the desktop simulator.
  - `[source <repo> <commit>]`: read in the source, e.g. `[source AMY 9cdf615]`
    or `[source tulipcc f80b9c8d]`.

  A fact checked more than one way carries each tag. A fact that isn't verified
  yet doesn't go in; checking it is an issue.

## Voice

Write straightforward, neutral and warm prose: plain sentences that tell a
reader what something is and does, and why when that helps. The rules below
were agreed on [#45](https://github.com/peteb4ker/deepfield/issues/45).

| Rule | Write | Instead of |
|---|---|---|
| Full sentences with plain verbs. A colon only introduces a list, a table or a code block | The board has no USB connection on stage, so you control it from a MIDI sequencer, two CV inputs and the optional panel. | On stage there's no USB: control is the sequencer… |
| Say what something is or does, not what it isn't | A few controls play the module, and every other choice is made in the code. | No menu diving, no parameter lists, just a few controls. |
| Bold only for a term a reader looks up: a bullet's or a table cell's opening term, a decision. Never in the middle of a sentence | The bank has pads, leads and chord stabs. | The bank has **pads**, **leads** and **chord stabs**. |
| Name the effect, not how impressive it is. Sound words stay only where they name a target, as in `sound.md`'s roles | Every choice is made in the code, so the patches and controls are few. | The AMYboard's near-limitless configurability, constrained to opinionated patches. |
| State facts at the strength they hold | `control-map.md` describes the controls; the sketch follows it. | This file is the source of truth, and it wins. |
| A bullet or heading is a sentence or a plain noun, not a slogan | Each voice is a pair of oscillators panned apart. | **Stereo first.** |
| Lead with what a reader wants to do, in their words, then the detail. A table a player reads first is a task and what to send, and the exact ranges come after it | To make the pad darker or brighter, send CC 71. | `CC 71, ch 1 or 2 \| Pad cutoff \| 2 octaves below…` as the first thing a player meets |
| Say what a reader finds in a link, not where the text came from | The control map gives each control's exact range. | This comes from the control map. |
| Write to the reader as "you" in the how-to docs (`README.md`, `hardware.md`, `simulator.md`), and say briefly why a rule exists | Run `scripts/push.sh` to deploy. It runs the tests first, so a broken sketch never reaches the board. | Deploy with `scripts/push.sh`. |

In the agent docs (`CLAUDE.md`, the skills), "the user" names the person who
makes the decisions; elsewhere, write to the reader or about the system.

## Shapes the files must keep

- `CHANGELOG.md`: `## v0.N (YYYY-MM-DD)` sections, newest first, each a list of
  changes.
- `docs/decisions.md`: one `##` section per area. Each is a `| Since | Decision |`
  table with an ISO date in the first column. The decision is in bold, then at
  most one factual reason. When a decision replaces one, edit that row and its
  date. Don't add a second row.
- `docs/patches.md`: `## In the bank`, a `| Part | PC | Name | Voice | Character |`
  table; `## Ideas`, a `| Part | Name | Recipe |` table. The patch
  book parses both.
- `docs/control-map.md`: `## Playing it`, a paragraph and a `| You want to | Send |`
  table, which the project page shows; then `## MIDI and CV`, a
  `| Input | Target | Range / behavior |` table, which the patch book parses.

If you rename one of those headings or reorder a table, update
`.claude/skills/patch-book/scripts/patchbook/sources.py` or `playing()` in
`web/build_site.py`, and their tests, in the same change.

## Open work: GitHub issues

The backlog is the repo's [issues](https://github.com/peteb4ker/deepfield/issues). The same objectivity rules apply to
issue text: no verdicts, quotes, names or musings.

- **One issue per piece of work.** The title says what a user would notice
  ("CV2 does nothing"), not the fix.
- **The body** says what's on the default branch now, what's needed,
  `**Blocked on:**` if it is, and `**Done when:**`. It describes only the
  default branch and cites files and symbols, never line numbers.
- **Labels:** `needs listen` (the user's ear on the rack), `needs decision`
  (a sound or behavior choice), `blocked: AMY` (needs an upstream AMY
  feature), `board check` (needs the board), `enhancement`.
- **A decision** is the user's. Their sign-off is recorded on the issue, then
  as a row in `decisions.md`, before anything is built.
- **A fix** names its issue in the branch (`fix/<N>-<slug>`) and the PR title
  (`... (#N)`), and the PR description ends with `Fixes #N`.
- **Finished work** closes its issue (through the PR, or with a comment saying
  what changed), and the change goes in `CHANGELOG.md`.
- A doc links an issue by its full URL only where a fact depends on it, such as
  a decision that's blocked.

```bash
gh issue list
```

```bash
gh issue create --title "..." --label "needs decision" --body "..."
```

## Workflow

1. Find the fact's home in the doc set table. If the fact already sits
   somewhere else, move it there.
2. Write it to the rules above.
3. If the change alters sound or behavior, update every reference doc it
   touches. On a version bump, add the `CHANGELOG.md` section. Close finished
   issues. Record a sign-off in `decisions.md`.
4. Run the checker and fix everything it reports:

   ```bash
   uv run python .claude/skills/project-docs/scripts/check_docs.py
   ```

   `uv run pytest` runs it too (`.claude/skills/project-docs/tests`).
   `scripts/push.sh` doesn't, so a doc problem never blocks a deploy.
5. Read your diff for what the checker can't see: a fact repeated in two
   places, a stale number, an opinion worded neutrally.

For a full pass over the docs, take each file in turn. Sort every statement
into keep (and where it lives), move, or drop by the rules above, then rebuild
the file in its shape and run the checker.

## What the checker enforces

`scripts/check_docs.py` reports, with file and line:

- Missing docs, and any `docs/*.md` file the doc set doesn't list.
- A missing H1 or scope paragraph.
- Version numbers in headings, outside `CHANGELOG.md`.
- Verdict, opinion, first-person, he/she, hedging, transient and history
  wording, and `V0.N` capitals, outside code.
- Double-quoted passages of three or more words (verbatim quotes).
- Voice: a "no X, no Y, just Z" list, a colon that leads to a short
  payoff instead of a list, bold in the middle of a sentence, and the
  dramatic or salesy words in `WORDING`.
- Relative links that don't resolve.
- Missing source tags in the fact docs.
- The shapes of `CHANGELOG.md`, `decisions.md`, `patches.md` and
  `control-map.md`.

It can't judge whether a fact is true or current, so step 5 checks that by
reading.

---
name: docs-sync
description: Bring deepfield's docs up to date with a feature or fix before it is committed. Maps the change to the docs it touches, redraws the panel screens in docs/screens/ from ui.py, updates the reference docs, CHANGELOG and decisions to the project-docs rules, runs the checks, and signs off the staged change. Use this whenever work is ready to commit or to open a PR for, before every `git commit` that changes code (sketch, parts, ui.py, board, scripts, bench, web, skills, CI), and whenever the commit gate hook stops a commit. Use it even when the user only says "commit", "ship it", "push" or "open a PR".
---

# Docs sync

A change isn't ready to commit until the docs say what it does. This skill is
the pass that makes them say it. It applies the
[project-docs](../project-docs/SKILL.md) rules, which decide what goes where;
this skill decides when, and checks it was done.

**The gate.** `.claude/hooks/docs_gate.py` runs before every Bash command in
Claude Code (`.claude/settings.json`). A `git commit` whose staged files touch
code stops until this skill has signed off exactly what's staged. Commits of
docs or tests alone pass. `git commit -a` always stops, so stage with
`git add`. A command that stages and commits in one go
(`git add … && git commit`) also stops, because the gate runs before the
command and would check the index before the add.

## Steps

1. **Plan.** See what the change touches and which docs each file lands in.

   ```bash
   uv run python .claude/skills/docs-sync/scripts/docs_sync.py plan
   ```

2. **Screens.** If the panel, its glue or the sketch's state changed, redraw
   the docs' screens from `ui.py` (the same screens as the project page, with
   the same state).

   ```bash
   uv run python .claude/skills/docs-sync/scripts/docs_sync.py screens
   ```

   Look at each screen it reports as added or redrawn. A new screen gets an
   image and its description in `docs/control-map.md` where its behavior is
   described; a screen that went away loses both. New screens are added in
   `render_screens()` (`web/build_site.py`), so the page and the docs show the
   same set.

3. **Text.** For each doc in the plan, read the section the change affects and
   make it say what the code now does, following the project-docs rules and
   its voice.
   - A behavior or sound change: the reference doc (`control-map.md`,
     `patches.md`, `architecture.md`, `hardware.md`, `simulator.md`).
   - A user sign-off: its row in `decisions.md`, linked to its issue.
   - A version bump in `sketch.py`: its `CHANGELOG.md` section.
   - Something a visitor notices: `README.md`.
   - A change to the workflow or the rules: `CLAUDE.md`.

   Search the docs for the names the change renamed or removed (constants,
   functions, labels, screen names) and fix every hit.

4. **Check and sign off.** Stage everything, code and docs together, then run
   `mark`.

   ```bash
   git add <files>
   uv run python .claude/skills/docs-sync/scripts/docs_sync.py mark
   ```

   `mark` runs the project-docs checker and compares `docs/screens/` with a
   fresh render. If both pass and no doc change is left unstaged, it records
   the staged tree, and the gate lets that commit through. Staging anything
   else afterwards needs another `mark`.

5. **Commit** as staged, without `-a`.

## What the checks can't see

`mark` proves the docs are well formed and the screens current. It can't tell
whether a sentence is still true, so step 3 checks that. Read the diff of the
code against the docs it lands in, and fix any fact the change made stale.

## In CI

`tests/test_doc_screens.py` fails when `docs/screens/` no longer matches what
`ui.py` draws, so a stale screen can't reach `main` even from outside Claude
Code. The project-docs checker runs in the suite too.

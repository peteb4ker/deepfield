# Security policy

How to report a vulnerability in deepfield, and what this repo covers.

## Supported versions

Only the `main` branch is supported. Fixes land on `main` and ship in the next
version; older versions get no fixes.

## Reporting a vulnerability

Report it privately through GitHub's private vulnerability reporting:

1. Open the repo's **Security** tab.
2. Choose **Report a vulnerability**.
3. Describe the issue, the affected files or tools, and the steps to reproduce it.

Don't open a public issue or pull request for a vulnerability. Reports are
acknowledged in the advisory thread, and the fix is coordinated there before
anything is published.

## Scope

This repo covers the sketch (`sketch.py`, `ui.py`, `board/`), the desk tools
(`bench/`, `scripts/`) and the repo's workflows.

The AMYboard firmware and the AMY synth engine are upstream projects. Report
vulnerabilities in them to their own repos:

| Component | Repo |
|---|---|
| AMYboard firmware (MicroPython, `amyboard.*`, `tulip.*`) | [shorepine/tulipcc](https://github.com/shorepine/tulipcc) |
| AMY synth engine (`amy.*`) | [shorepine/amy](https://github.com/shorepine/amy) |

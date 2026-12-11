#!/usr/bin/env python3
"""Render the AMYboard patch book: a printable, designed PDF of every patch.

Run from the repo root:
    uv run python .claude/skills/patch-book/scripts/patch_book.py [--out FILE] [--white]

The work lives in the patchbook package next to this file (see its __init__).
"""
import sys
from pathlib import Path

sys.path.insert(1, str(Path(__file__).resolve().parents[4]))  # the repo root, for bench/
from patchbook.cli import main  # noqa: E402

if __name__ == '__main__':
    main()

"""Command line: uv run python .claude/skills/patch-book/scripts/patch_book.py [--out FILE] [--white]"""
import argparse
import sys
from pathlib import Path

from .book import collect
from .render import render


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description='Render the AMYboard patch book PDF.')
    ap.add_argument('--repo', default='.', help='repo root (default: current dir)')
    ap.add_argument('--out', help='output PDF (default: printouts/patch-book-<version>.pdf)')
    ap.add_argument('--white', action='store_true', help='plain white paper (saves ink)')
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    root = Path(args.repo).resolve()
    if not (root / 'sketch.py').exists():
        sys.exit('no sketch.py in %s (run from the repo root or pass --repo)' % root)
    book = collect(root)
    out = Path(args.out) if args.out else root / 'printouts' / ('patch-book-%s.pdf' % book.info.version)
    pages = render(book, out, white=args.white)
    print('%s  (%d pages: %d patches, %d proposed)' % (out, pages, len(book.patches), len(book.ideas)))
    return out

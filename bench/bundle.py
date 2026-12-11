"""The board's sketch is one file: sketch.py followed by the parts in sketch_parts/, in PARTS order.

    uv run --no-sync python -m bench.bundle OUT.py

The source is split to keep each part small to work on; the board still gets one file, so
the push dry-runs one compiled sketch and the loader keeps one last-good copy
(board/sketch.py). sketch.py holds the header, the imports and every tunable constant and
sound bank. Each part shares those names and imports nothing at module level; the bundle is
their text joined in order, so it runs exactly as the parts do one after another in one
namespace. Everything that loads the sketch goes through here: bench/loader.py (the tests,
the simulator, the patch book, the project page) and scripts/push.sh (what mpy-cross
compiles).
"""
import argparse
from pathlib import Path

PARTS_DIR = 'sketch_parts'
PARTS = ('builders.py', 'engine.py', 'panel.py', 'start.py')


def parts(sketch_path):
    """The part files that follow `sketch_path`, in order: none if it has no sketch_parts/
    beside it (a test's one-file sketch)."""
    folder = Path(sketch_path).parent / PARTS_DIR
    if not folder.is_dir():
        return []
    return [folder / name for name in PARTS]


def pieces_paths(sketch_path):
    """sketch.py, then each part: the files the bundle is made of."""
    return [Path(sketch_path)] + parts(sketch_path)


def pieces(sketch_path):
    """[(path, text)]: sketch.py, then each part."""
    return [(p, p.read_text()) for p in pieces_paths(sketch_path)]


def source(sketch_path):
    """The bundled sketch's text: each piece in order, under a comment naming its file."""
    out = []
    for path, text in pieces(sketch_path):
        name = path.name if path == Path(sketch_path) else '%s/%s' % (PARTS_DIR, path.name)
        out.append('# ==== %s ====\n%s' % (name, text if text.endswith('\n') else text + '\n'))
    return '\n\n'.join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m bench.bundle', description=__doc__.split('\n')[0])
    ap.add_argument('out')
    ap.add_argument('--sketch', default=str(Path(__file__).resolve().parents[1] / 'sketch.py'))
    args = ap.parse_args(argv)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(source(args.sketch))
    print('%s: %s + %d parts' % (args.out, Path(args.sketch).name, len(parts(args.sketch))))


if __name__ == '__main__':
    main()

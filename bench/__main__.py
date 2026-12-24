"""uv run python -m bench {audition,listen,live,ports} ..."""
import argparse
import re
from pathlib import Path


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog='python -m bench', description='Run sketch.py on the desktop AMY engine.')
    ap.add_argument('--sketch', default='sketch.py')
    sub = ap.add_subparsers(dest='command', required=True)
    a = sub.add_parser('audition', help='render every patch to WAV and print measurements')
    a.add_argument('patches', nargs='*', help='only these sound keys (default: all)')
    a.add_argument('--out', help='WAV folder (default: printouts/sim/<version>/)')
    ls = sub.add_parser('listen', help='build a page that plays every patch in one groove, to compare by ear')
    ls.add_argument('--out', default='printouts/listen', help='folder for the page and its MP3s (default: printouts/listen)')
    ls.add_argument('--before', metavar='SKETCH', help="an earlier version's sketch.py: the page switches between the two")
    lv = sub.add_parser('live', help='play through the speakers, from MIDI or a score')
    lv.add_argument('--pad')
    lv.add_argument('--lead')
    lv.add_argument('--cv', type=float, help='CV1 volts, routed to the pad cutoff at 100 %% with offset -50 %% (default 2.5 V: the patch as designed)')
    lv.add_argument('--score', choices=['chord', 'sweep', 'phrase', 'stabs'], help='play this instead of listening to MIDI (stabs: use with --pad dub)')
    lv.add_argument('--port', help='MIDI input name to match (default: the first)')
    sub.add_parser('ports', help='list MIDI inputs')
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    sketch = Path(args.sketch)
    if args.command == 'ports':
        from .live import input_ports
        print('\n'.join(input_ports()) or '(no MIDI inputs)')
    elif args.command == 'audition':
        from .audition import audition_all, report
        version = re.search(r'sketch (v[\d.]+)', sketch.read_text())
        out = Path(args.out) if args.out else Path('printouts') / 'sim' / (version.group(1) if version else 'v')
        results = audition_all(sketch, out, only=args.patches or None)
        print(report(results))
        print('\nWAVs in %s' % out)
        return results
    elif args.command == 'listen':
        from .groove import build
        manifest = build(sketch, args.out, args.before)
        print('%d stems and index.html in %s (serve the folder: the page fetches them)' % (len(manifest['stems']), args.out))
        return manifest
    elif args.command == 'live':
        from .live import run
        run(sketch, pad=args.pad, lead=args.lead, cv=args.cv, score=args.score, port=args.port)
    return None


if __name__ == '__main__':
    main()

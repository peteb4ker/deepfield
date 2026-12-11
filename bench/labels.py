"""Renders of the macro labels (pictogram at rest, pictogram and word on focus).

    uv run python -m bench.labels [--out printouts/ui/labels]

Writes the home screen at rest, each macro focused, and each macro's readout while
turning, as OLED-look PNGs, plus one sheet of them all."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import ui
from bench.loader import load
from bench.oled import FakeFrameBuffer

ROOT = Path(__file__).resolve().parents[1]
CCS = {74: 92, 75: 70, 76: 80, 77: 50}
# (file name, caption, focus, editing, CCs)
SCREENS = (('1-home', 'home at rest', 'pad', False, CCS),
           ('2-focus-drift', 'drift focused', 76, False, CCS),
           ('3-focus-bright', 'bright focused', 74, False, CCS),
           ('4-focus-echo', 'echo focused', 75, False, CCS),
           ('5-focus-grit', 'grit focused', 77, False, CCS),
           ('6-turn-drift', 'turning drift', 76, True, {**CCS, 76: 101}),
           ('7-turn-bright', 'turning bright', 74, True, {**CCS, 74: 112}),
           ('8-turn-echo', 'turning echo', 75, True, {**CCS, 75: 127}),
           ('9-turn-grit', 'turning grit', 77, True, {**CCS, 77: 64}),
           ('10-bright-low', 'bright below design', 74, True, {**CCS, 74: 30}),
           ('11-browse-pad', 'browsing pads', 'pad', True, CCS),
           ('12-browse-lead', 'browsing leads', 'lead', True, CCS))


def state(ccs):
    return dict(pad='abyss', lead='hook', ccs=dict(ccs), pad_notes=2, lead_notes=1, cpu=0.52,
                midi_flash=False, pad_cutoff=1800.0, pad_q=1.5, lead_cutoff=900.0, lead_q=1.0,
                cv=(2.5, 1.41), version='V0.18', bpm=124, clock='ext', pad_drift_oct=0.6,
                drift_phase=0.3, echo_level=0.45, echo_feedback=0.55, echo_ms=300,
                lead_note_ms=-1000)


def render(sk, focus, editing, ccs):
    p = ui.Panel(sk.PAD_BANK, sk.LEAD_BANK)
    p.focus, p.editing = focus, editing
    if focus in ('pad', 'lead'):
        p.browse = 2                       # a patch other than the one playing
    fb = FakeFrameBuffer()
    p.draw(fb, state(ccs), 0)
    return fb


def _font(size):
    for name in ('/System/Library/Fonts/SFNS.ttf', '/System/Library/Fonts/Helvetica.ttc'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def sheet(paths, captions, out, per_row=5):
    """The PNGs in a grid, `per_row` across, each captioned."""
    cw, ch = Image.open(paths[0]).size
    gap, cap = 16, 40
    rows = (len(paths) + per_row - 1) // per_row
    img = Image.new('RGB', (per_row * (cw + gap) + gap, rows * (ch + cap + gap) + gap), (24, 25, 28))
    d = ImageDraw.Draw(img)
    font = _font(24)
    for i, (path, caption) in enumerate(zip(paths, captions)):
        x, y = gap + (i % per_row) * (cw + gap), gap + (i // per_row) * (ch + cap + gap)
        d.text((x + 8, y + 6), caption, fill=(215, 220, 230), font=font)
        img.paste(Image.open(path), (x, y + cap))
    img.save(out)


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--out', default=str(ROOT / 'printouts' / 'ui' / 'labels'))
    args = a.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sk = load(ROOT / 'sketch.py')
    ui.MAKE_SPRITE = FakeFrameBuffer           # draw from warmed sprites, as on the board
    ui.clear_caches()
    try:
        for job in ui.warm_jobs(sk.PAD_BANK, sk.LEAD_BANK, 'V0.18'):
            ui.warm(job)
        paths = []
        for fname, _, focus, editing, ccs in SCREENS:
            path = out / ('%s.png' % fname)
            render(sk, focus, editing, ccs).save_png(path)
            paths.append(path)
        sheet(paths, [s[1] for s in SCREENS], out / 'sheet.png')
    finally:
        ui.MAKE_SPRITE = None
        ui.clear_caches()
    print('wrote', out)


if __name__ == '__main__':
    main()

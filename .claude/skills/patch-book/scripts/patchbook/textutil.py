"""Text helpers. The standard PDF fonts only cover cp1252, so text is cleaned first."""
import re

from reportlab.pdfbase.pdfmetrics import stringWidth

_SUBS = {'→': '->', '≈': '~', '−': '-', '–': '-', '—': ' - ', '…': '...', '“': '"',
         '”': '"', '’': "'", '‘': "'", '≥': '>=', '≤': '<='}


def clean(s):
    """Markdown links and emphasis stripped, typography mapped to cp1252-safe text."""
    s = str(s)
    s = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', s)
    s = s.replace('**', '').replace('`', '')
    for a, b in _SUBS.items():
        s = s.replace(a, b)
    return s.encode('cp1252', 'replace').decode('cp1252')


def wrap(text, font, size, width):
    """Greedy word wrap to `width` points. A word longer than the width gets its own line."""
    lines = []
    for para in clean(text).split('\n'):
        line = ''
        for word in para.split():
            trial = (line + ' ' + word).strip()
            if stringWidth(trial, font, size) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def fmt_hz(f):
    return '%.1f kHz' % (f / 1000) if f >= 1000 else '%d Hz' % round(f)


def nums(s):
    """AMY wire string to numbers, blanks kept as None: '0.7,,0.25' -> [0.7, None, 0.25]."""
    out = []
    for part in str(s).split(','):
        part = part.strip()
        out.append(float(part) if part else None)
    return out

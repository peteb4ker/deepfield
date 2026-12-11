import pytest
from reportlab.pdfbase.pdfmetrics import stringWidth

from patchbook.textutil import clean, fmt_hz, nums, wrap


@pytest.mark.parametrize('raw,expected', [
    ('[Lane 8](sound.md) and **Abyss**', 'Lane 8 and Abyss'),
    ('`stereo_unison()`', 'stereo_unison()'),
    ('380 → 900 Hz ≈ 2 oct, −12 dB', '380 -> 900 Hz ~ 2 oct, -12 dB'),
    ('“quoted” ’n‘ – dash — break…', '"quoted" \'n\' - dash  -  break...'),
    ('≥ 1, ≤ 2', '>= 1, <= 2'),
    ('Böhmer ±18 · ×', 'Böhmer ±18 · ×'),   # cp1252 has these
    ('日本', '??'),                           # it doesn't have these
    (42, '42'),
])
def test_clean(raw, expected):
    assert clean(raw) == expected


def test_wrap_respects_width():
    text = 'a nasal, woody tone with delayed vibrato that fades in over about 400 ms'
    lines = wrap(text, 'Courier', 8, 120)
    assert len(lines) > 1
    assert ' '.join(lines) == text
    assert all(stringWidth(line, 'Courier', 8) <= 120 for line in lines)


def test_wrap_puts_an_overlong_word_on_its_own_line():
    assert wrap('a supercalifragilistic b', 'Courier', 10, 30) == ['a', 'supercalifragilistic', 'b']


def test_wrap_keeps_paragraphs():
    assert wrap('one\ntwo', 'Helvetica', 9, 500) == ['one', 'two']


def test_wrap_empty():
    assert wrap('', 'Helvetica', 9, 100) == ['']


def test_wrap_cleans_first():
    assert wrap('**bold** → x', 'Helvetica', 9, 500) == ['bold -> x']


@pytest.mark.parametrize('hz,expected', [(225, '225 Hz'), (899.6, '900 Hz'), (999, '999 Hz'),
                                         (1000, '1.0 kHz'), (3600, '3.6 kHz')])
def test_fmt_hz(hz, expected):
    assert fmt_hz(hz) == expected


def test_nums_keeps_blanks_as_none():
    assert nums('0.7,,0.25, 0.7') == [0.7, None, 0.25, 0.7]
    assert nums('0') == [0.0]
    assert nums(0) == [0.0]


def test_nums_rejects_garbage():
    with pytest.raises(ValueError):
        nums('loud')

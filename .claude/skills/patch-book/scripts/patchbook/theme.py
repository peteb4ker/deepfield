"""Design language: a vintage synth patch chart printed on cream stock.

Orange = left channel, teal = right channel, navy ink for everything else.
"""
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import landscape, letter

PAGE_W, PAGE_H = landscape(letter)
M = 30  # page margin

PAPER = HexColor('#F5F0E6')
INK = HexColor('#1C2B3A')
SOFT = HexColor('#8A8070')
RULE = HexColor('#D8CFBF')
LEFT = HexColor('#E4572E')
RIGHT = HexColor('#2A9D8F')
GOLD = HexColor('#E9B44C')
PLUM = HexColor('#6C4F8C')
CARD = HexColor('#FFFDF8')
CARD_RULE = HexColor('#EADFCF')
CARD_RULE_STAB = HexColor('#E7DFF0')
CV_LABEL = HexColor('#9A7420')
ON_INK = HexColor('#C9C2B5')

SANS, SANS_B, SANS_I = 'Helvetica', 'Helvetica-Bold', 'Helvetica-Oblique'
MONO, MONO_B = 'Courier', 'Courier-Bold'

KIND_LABEL = {'pad': 'PAD', 'lead': 'LEAD', 'stab': 'CHORD PAD'}
KIND_CH = {'pad': 1, 'lead': 2, 'stab': 1}   # a chord stab is a pad-bank sound: ch 1
KIND_ACCENT = {'pad': LEFT, 'lead': RIGHT, 'stab': PLUM}

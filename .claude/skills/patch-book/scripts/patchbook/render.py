"""Book -> PDF."""
from pathlib import Path

from reportlab.pdfgen import canvas

from . import pages
from .theme import PAGE_H, PAGE_W


def render(book, out, white=False, canvas_class=canvas.Canvas):
    """Draw every page of `book` to the PDF at `out`; return the page count."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    c = canvas_class(str(out), pagesize=(PAGE_W, PAGE_H))
    c.setTitle('AMYboard Patch Book %s' % book.info.version)
    c.setAuthor('AMYboard repo')
    pages.cover(c, book.info, book.toc(), white)
    c.showPage()
    page = 2
    for p in book.patches:
        pages.patch_page(c, p, page, book.info, white)
        c.showPage()
        page += 1
    if book.ideas:
        pages.drawing_board(c, book.ideas, page, book.info, white)
        c.showPage()
        page += 1
    pages.controls_page(c, book.controls, page, book.info, white)
    c.showPage()
    c.save()
    return page

"""Render docs/writeup.md (a small Markdown subset: headings, paragraphs,
bullet and numbered lists, pipe tables, **bold**, `code`) to a one-page A4
PDF with reportlab. Usage: python tools/writeup_pdf.py docs/writeup.md submission/writeup.pdf
(needs reportlab and the DejaVu Sans fonts under /usr/share/fonts/truetype/dejavu/)"""
import re
import sys
from html import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT_DIR = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("DV", FONT_DIR + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DV-B", FONT_DIR + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DVM", FONT_DIR + "DejaVuSansMono.ttf"))
pdfmetrics.registerFontFamily("DV", normal="DV", bold="DV-B", italic="DV", boldItalic="DV-B")

SIZE = 8.7
BODY = ParagraphStyle("body", fontName="DV", fontSize=SIZE, leading=SIZE * 1.28, spaceAfter=1.5)
CELL = ParagraphStyle("cell", parent=BODY, spaceAfter=0)
H1 = ParagraphStyle("h1", fontName="DV-B", fontSize=12.5, leading=15, spaceAfter=3)
H2 = ParagraphStyle("h2", fontName="DV-B", fontSize=9.2, leading=11.5, spaceBefore=4, spaceAfter=2)


def inline(text: str) -> str:
    out = escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r'<font face="DVM">\1</font>', out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"\*([^*]+)\*", r"\1", out)
    return out


def blocks(lines):
    """Group lines into (kind, payload) blocks."""
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("# "):
            yield "h1", line[2:].strip(); i += 1; continue
        if line.startswith("## "):
            yield "h2", line[3:].strip(); i += 1; continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            yield "table", rows; continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        if m:
            kind = "ol" if m.group(2)[0].isdigit() else "ul"
            items = []
            while i < len(lines):
                m2 = re.match(r"^([-*]|\d+\.)\s+(.*)$", lines[i])
                if m2:
                    items.append(m2.group(2)); i += 1
                elif lines[i].startswith("  ") and lines[i].strip() and items:
                    items[-1] += " " + lines[i].strip(); i += 1
                else:
                    break
            yield kind, items; continue
        para = []
        while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "|", "- ", "* ")) \
                and not re.match(r"^\d+\.\s", lines[i]):
            para.append(lines[i].strip()); i += 1
        yield "p", " ".join(para)


def build(md_path: str, pdf_path: str) -> int:
    lines = open(md_path, encoding="utf-8").read().splitlines()
    story = []
    width = A4[0] - 24 * mm
    for kind, payload in blocks(lines):
        if kind == "h1":
            story.append(Paragraph(inline(payload), H1))
        elif kind == "h2":
            story.append(Paragraph(inline(payload), H2))
        elif kind == "p":
            story.append(Paragraph(inline(payload), BODY))
        elif kind in ("ul", "ol"):
            items = [ListItem(Paragraph(inline(t), BODY), leftIndent=9) for t in payload]
            story.append(ListFlowable(
                items, bulletType="1" if kind == "ol" else "bullet", start="1" if kind == "ol" else None,
                bulletFontName="DV", bulletFontSize=SIZE, leftIndent=10,
            ))
        elif kind == "table":
            data = [[Paragraph(inline(c), CELL) for c in row] for row in payload]
            ncols = max(len(r) for r in data)
            t = Table(data, colWidths=[width / ncols] * ncols, hAlign="LEFT")
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]))
            story.append(t)
            story.append(Spacer(1, 3))
    doc = SimpleDocTemplate(
        pdf_path, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm, bottomMargin=10 * mm,
        title="crosswire: one-page write-up",
    )
    doc.build(story)
    return doc.page


if __name__ == "__main__":
    pages = build(sys.argv[1], sys.argv[2])
    print(f"wrote {sys.argv[2]} ({pages} page(s))")

#!/usr/bin/env python3
"""Shared presentation helpers for the current report builders and checkers.

The v2.3 result-oriented report is the active edition.  The earlier v2.2
builder remains in the tree as a frozen historical generator, and the optional
arguments added for v2.3 preserve its original defaults.
"""
from __future__ import annotations

from pathlib import Path

from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
ASSETS = REPORT / "assets"
ABSTRACT_KEYWORDS = "新安江模型；洪水预报；水量平衡；可追溯预报；质量门禁"

# Print palette: deep river blue/teal, warm gold accent, pale neutral fills.
INK = "15313D"
TEAL = "0B6270"
DEEP = "123B4A"
GOLD = "B8892F"
MUTED = "536B75"
PALE = "EAF4F3"
PALE_GOLD = "FBF5E8"
GRID = "C7D6DA"
WHITE = "FFFFFF"
FONT = "Microsoft YaHei"



def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def set_run(run, size=10.5, bold=False, color=INK, font=FONT, italic=False):
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = rgb(color)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), font)
    rfonts.set(qn("w:ascii"), font)
    rfonts.set(qn("w:hAnsi"), font)
    return run


def add_run(paragraph, text, **kwargs):
    return set_run(paragraph.add_run(text), **kwargs)


def para_border(paragraph, side="bottom", color=GRID, sz="8", space="4"):
    ppr = paragraph._p.get_or_add_pPr()
    bdr = ppr.find(qn("w:pBdr"))
    if bdr is None:
        bdr = OxmlElement("w:pBdr")
        ppr.append(bdr)
    edge = OxmlElement(f"w:{side}")
    edge.set(qn("w:val"), "single")
    edge.set(qn("w:sz"), sz)
    edge.set(qn("w:space"), space)
    edge.set(qn("w:color"), color)
    bdr.append(edge)


def cell_shading(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    old = tcpr.find(qn("w:shd"))
    if old is not None:
        tcpr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcpr.append(shd)


def cell_margins(cell, top=90, bottom=90, left=110, right=110):
    tcpr = cell._tc.get_or_add_tcPr()
    mar = tcpr.find(qn("w:tcMar"))
    if mar is None:
        mar = OxmlElement("w:tcMar")
        tcpr.append(mar)
    for key, val in (("top", top), ("bottom", bottom), ("start", left), ("end", right)):
        node = OxmlElement(f"w:{key}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        mar.append(node)


def table_borders(table, color=GRID, sz="4", only=None):
    tblpr = table._tbl.tblPr
    borders = tblpr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tblpr.append(borders)
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        edge = OxmlElement(f"w:{side}")
        if only is not None and side not in only:
            edge.set(qn("w:val"), "nil")
        else:
            edge.set(qn("w:val"), "single")
            edge.set(qn("w:sz"), sz)
            edge.set(qn("w:space"), "0")
            edge.set(qn("w:color"), color)
        borders.append(edge)


def cell_borders(cell, **edges):
    """Each supplied edge is a (val, color, sz) tuple; others left unchanged."""
    tcpr = cell._tc.get_or_add_tcPr()
    borders = tcpr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcpr.append(borders)
    for side, spec in edges.items():
        val, color, sz = spec
        edge = OxmlElement(f"w:{side}")
        edge.set(qn("w:val"), val)
        edge.set(qn("w:sz"), sz)
        edge.set(qn("w:space"), "0")
        edge.set(qn("w:color"), color)
        borders.append(edge)


def prevent_row_split(row):
    trpr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:cantSplit")
    trpr.append(node)


def repeat_header(row):
    trpr = row._tr.get_or_add_trPr()
    trpr.append(OxmlElement("w:tblHeader"))


def add_page_field(paragraph, size=8.5, color=MUTED):
    run = paragraph.add_run("第 ")
    set_run(run, size=size, color=color)
    run = paragraph.add_run()
    set_run(run, size=size, color=color)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run._r.append(begin)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    run._r.append(instr)
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    run._r.append(sep)
    value = OxmlElement("w:t")
    value.text = "1"
    run._r.append(value)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(end)
    set_run(paragraph.add_run(" 页"), size=size, color=color)


def add_bookmark(paragraph, name: str, bookmark_id: int):
    """Wrap a heading's content in a named Word bookmark."""
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    ppr = paragraph._p.pPr
    paragraph._p.insert(1 if ppr is not None else 0, start)
    paragraph._p.append(end)
    return paragraph


def add_internal_link(paragraph, anchor: str, text: str, **run_kwargs):
    """Add a clickable internal hyperlink to a bookmark in the same document."""
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("w:anchor"), anchor)
    hyperlink.set(qn("w:history"), "1")
    run = paragraph.add_run(text)
    set_run(run, **run_kwargs)
    hyperlink.append(run._r)
    paragraph._p.append(hyperlink)
    return hyperlink


def add_pageref_field(paragraph, bookmark: str, placeholder: str = "00", **run_kwargs):
    """Add a PAGEREF field with a cached placeholder for deterministic export."""
    run = paragraph.add_run()
    set_run(run, **run_kwargs)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run._r.append(begin)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" PAGEREF {bookmark} \\h "
    run._r.append(instr)
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    run._r.append(sep)
    value = OxmlElement("w:t")
    value.text = placeholder
    run._r.append(value)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(end)
    return run


def body(doc, text="", *, indent=True, after=4, before=0, size=10.5, color=INK):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if indent:
        p.paragraph_format.first_line_indent = Pt(size * 2)
    add_run(p, text, size=size, color=color)
    return p


def rich_body(doc, lead, rest="", *, indent=True, after=4, before=0, size=10.5):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if indent:
        p.paragraph_format.first_line_indent = Pt(size * 2)
    add_run(p, lead, size=size, bold=True, color=DEEP)
    add_run(p, rest, size=size)
    return p


def bullet(doc, text, *, bold_lead=None, size=10.3, after=3, line_spacing=1.42):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Cm(0.65)
    p.paragraph_format.first_line_indent = Cm(-0.38)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = line_spacing
    if bold_lead and text.startswith(bold_lead):
        add_run(p, bold_lead, size=size, bold=True, color=DEEP)
        add_run(p, text[len(bold_lead):], size=size)
    else:
        add_run(p, text, size=size)
    return p


def heading1(doc, text, bookmark=None, bookmark_id=None):
    p = doc.add_paragraph(style="Heading 1")
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(13)
    add_run(p, text, size=18.5, bold=True, color=DEEP)
    para_border(p, "bottom", GOLD, "16", "6")
    if bookmark and bookmark_id is not None:
        add_bookmark(p, bookmark, bookmark_id)
    return p


def heading2(doc, text, bookmark=None, bookmark_id=None):
    p = doc.add_paragraph(style="Heading 2")
    add_run(p, text, size=13.5, bold=True, color=TEAL)
    if bookmark and bookmark_id is not None:
        add_bookmark(p, bookmark, bookmark_id)
    return p


def caption(doc, text, style=None):
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    add_run(p, text, size=9.2, bold=True, color=TEAL)
    return p


def source_note(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.22
    add_run(p, text, size=8.0, color=MUTED)
    return p


def make_table(doc, headers, rows, widths, *, align=None, font_size=9.2, header_fill=TEAL, zebra=True):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table_borders(table)
    hdr = table.rows[0]
    repeat_header(hdr)
    prevent_row_split(hdr)
    for i, text in enumerate(headers):
        cell = hdr.cells[i]
        cell.width = Cm(widths[i])
        cell_shading(cell, header_fill)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        cell_margins(cell)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.line_spacing = 1.15
        p.paragraph_format.keep_with_next = True
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_run(p, text, size=font_size, bold=True, color=WHITE)
    for ridx, row in enumerate(rows):
        r = table.add_row()
        prevent_row_split(r)
        for i, text in enumerate(row):
            cell = r.cells[i]
            cell.width = Cm(widths[i])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell_margins(cell)
            if zebra and ridx % 2 == 1:
                cell_shading(cell, "F3F8F7")
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.line_spacing = 1.2
            a = (align or ["left"] * len(headers))[i]
            p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT}[a]
            add_run(p, str(text), size=font_size, color=INK, bold=(i == 0 and a == "left" and False))
    # Some renderers read gridCol widths rather than cell widths.
    for i, w in enumerate(widths):
        table.columns[i].width = Cm(w)
    return table


def callout(doc, title, lines, *, fill=PALE, accent=TEAL, title_color=DEEP, width=16.2):
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table_borders(table, only=[])
    cell = table.cell(0, 0)
    cell.width = Cm(width)
    table.columns[0].width = Cm(width)
    cell_shading(cell, fill)
    cell_margins(cell, 140, 130, 190, 180)
    cell_borders(cell, left=("single", accent, "24"))
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3 if lines else 0)
    p.paragraph_format.line_spacing = 1.2
    add_run(p, title, size=10, bold=True, color=title_color)
    for line in lines:
        p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.line_spacing = 1.3
        add_run(p, line, size=9.2, color=INK)
    # spacing paragraph after callout
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.line_spacing = 1.0
    set_run(spacer.add_run(""), size=4)
    return table


def add_figure(doc, path: Path, width_cm: float, number_title: str, source="", *, after_space=6,
               caption_style=None):
    if not path.exists():
        raise FileNotFoundError(path)
    with Image.open(path) as im:
        w, h = im.size
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run()
    run.add_picture(str(path), width=Cm(width_cm))
    cap = doc.add_paragraph(style=caption_style) if caption_style else doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_before = Pt(1)
    cap.paragraph_format.space_after = Pt(4 if not source else 1)
    cap.paragraph_format.keep_with_next = bool(source)
    add_run(cap, number_title, size=9.0, bold=True, color=TEAL)
    if source:
        note = doc.add_paragraph()
        note.alignment = WD_ALIGN_PARAGRAPH.CENTER
        note.paragraph_format.space_after = Pt(after_space)
        note.paragraph_format.line_spacing = 1.18
        add_run(note, source, size=7.9, color=MUTED)

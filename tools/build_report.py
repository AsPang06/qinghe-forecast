#!/usr/bin/env python3
"""Build the editable Phase-2 summary report draft (cover, preface, TOC, Ch.1–4).

Dependencies: python-docx, Pillow (for image size). Run with the bundled DSH
Python or any Python 3.10+ environment that has python-docx installed.

The table of contents is static and deliberately readable without a Word field
update. Pass --pages JSON to inject the PDF-verified printed page numbers.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
ASSETS = REPORT / "assets"
DOCX = REPORT / "青河流域洪水预报系统（二期）总结报告_草稿.docx"
TITLE = "青河流域洪水预报系统（二期）总结报告"
DRAFT_TAG = "内部讨论稿 · v0.2 · 2026-12-26"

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
MONO = "Consolas"

TOC_ENTRIES = [
    ("preface", "报告编制说明", 0),
    ("ch1", "第1章 项目背景与二期目标", 0),
    ("s11", "1.1 一期成果与二期命题", 1),
    ("s12", "1.2 二期总体目标", 1),
    ("s13", "1.3 本期夜间工作范围与交付状态", 1),
    ("ch2", "第2章 一期基础与局限", 0),
    ("s21", "2.1 数值内核与冻结资料", 1),
    ("s22", "2.2 一期率定与独立检验结果", 1),
    ("s23", "2.3 二期回归基线与验证", 1),
    ("s24", "2.4 一期能力的局限", 1),
    ("s25", "2.5 对二期的启示", 1),
    ("ch3", "第3章 需求规格说明", 0),
    ("s31", "3.1 范围、角色与权限边界", 1),
    ("s32", "3.2 功能需求与验收口径", 1),
    ("s33", "3.3 业务时间线", 1),
    ("s34", "3.4 非功能需求", 1),
    ("s35", "3.5 验收追溯与基线治理", 1),
    ("ch4", "第4章 领域模型初稿", 0),
    ("s41", "4.1 统一语言与边界", 1),
    ("s42", "4.2 核心实体与约束", 1),
    ("s43", "4.3 关系、基数与业务不变式", 1),
    ("s44", "4.4 状态机与一致性策略", 1),
    ("s45", "4.5 初稿边界与待验证事项", 1),
    ("ch5", "第5章 数据模型与接口契约", 0),
    ("ch6", "第6章 实施、测试与验收", 0),
    ("ch7", "第7章 未完成工作与二期后续路线", 0),
]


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


def para_shading(paragraph, fill):
    ppr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    ppr.append(shd)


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


def setup_document():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(1.9)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.header_distance = Cm(1.0)
    section.footer_distance = Cm(0.85)
    section.different_first_page_header_footer = True

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = rgb(INK)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:eastAsia", "w:ascii", "w:hAnsi"):
        rfonts.set(qn(attr), FONT)
    pf = normal.paragraph_format
    pf.line_spacing = 1.5
    pf.space_after = Pt(4)
    pf.space_before = Pt(0)

    for name, size, color, before, after in (
        ("Heading 1", 18, DEEP, 4, 14),
        ("Heading 2", 13.5, TEAL, 12, 5),
    ):
        st = styles[name]
        st.font.name = FONT
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = rgb(color)
        st.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT)
        st.paragraph_format.space_before = Pt(before)
        st.paragraph_format.space_after = Pt(after)
        st.paragraph_format.keep_with_next = True
        st.paragraph_format.line_spacing = 1.22

    # Header / footer; first-page variants intentionally left blank.
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_run(header, "青河流域洪水预报系统（二期）  /  总结报告（草稿）", size=8, color=MUTED)
    para_border(header, "bottom", GRID, "4", "4")

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_run(footer, DRAFT_TAG + "    ·    ", size=8.5, color=MUTED)
    add_page_field(footer)
    para_border(section.footer.paragraphs[0], "top", GRID, "4", "4")

    pg = OxmlElement("w:pgNumType")
    pg.set(qn("w:start"), "0")
    section._sectPr.append(pg)

    props = doc.core_properties
    props.title = TITLE + "（草稿 v0.2）"
    props.subject = "二期阶段报告：需求规格成稿、领域模型初稿与后续工作骨架"
    props.author = "青河流域洪水预报系统二期工作包"
    props.keywords = "新安江模型; 洪水预报; 二期; 需求; 架构; OpenAPI; 回归基线"
    props.comments = "内部讨论稿。第3–4章已补入草案正文，第5–7章仍为骨架；设计不等于已验收或已部署。"
    return doc


def body(doc, text="", *, indent=True, after=4, before=0, size=10.5, color=INK):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if indent:
        p.paragraph_format.first_line_indent = Pt(size * 2)
    add_run(p, text, size=size, color=color)
    return p


def rich_body(doc, lead, rest="", *, indent=True, after=4, before=0, size=10.5):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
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


def heading1(doc, text, bookmark=None):
    p = doc.add_paragraph(style="Heading 1")
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(13)
    add_run(p, text, size=18.5, bold=True, color=DEEP)
    para_border(p, "bottom", GOLD, "16", "6")
    return p


def heading2(doc, text):
    p = doc.add_paragraph(style="Heading 2")
    add_run(p, text, size=13.5, bold=True, color=TEAL)
    return p


def caption(doc, text):
    p = doc.add_paragraph()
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


def add_figure(doc, path: Path, width_cm: float, number_title: str, source="", *, after_space=6):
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
    cap = doc.add_paragraph()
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


def cover(doc):
    # Top rule + programme kicker.
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(0)
    para_border(p, "bottom", TEAL, "32", "1")
    add_run(p, "", size=2)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(24)
    p.paragraph_format.space_after = Pt(8)
    add_run(p, "QH–P2  /  REPORT–001", size=11, bold=True, color=TEAL)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(30)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.08
    add_run(p, "青河流域洪水预报系统", size=33, bold=True, color=DEEP)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.03
    add_run(p, "（二期）总结报告", size=38, bold=True, color=TEAL)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(24)
    add_run(p, "草稿 v0.2", size=14, bold=True, color=GOLD)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.3
    add_run(p, "一期基础 · 需求规格 · 领域模型", size=16, color=INK)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(58)
    para_border(p, "bottom", GOLD, "18", "8")
    add_run(p, "从已验证的数值内核，走向可追溯的业务闭环", size=11, color=MUTED)

    # Compact cover metadata card.
    meta = [
        ("文件编号", "QH–P2–REPORT–001"),
        ("版本 / 日期", "v0.2  /  2026-12-26"),
        ("报告状态", "第 1–4 章草稿；第 5–7 章骨架"),
        ("编制单位", "二期夜间工作包"),
        ("阅读范围", "内部讨论；后续工作以正式评审版为准"),
    ]
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    table_borders(table, color=GRID, sz="4")
    for label, value in meta:
        row = table.add_row()
        prevent_row_split(row)
        c0, c1 = row.cells
        c0.width = Cm(3.4)
        c1.width = Cm(11.0)
        for c in (c0, c1):
            cell_margins(c, 100, 95, 130, 120)
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        cell_shading(c0, "EAF4F3")
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = Pt(0)
        p0.paragraph_format.line_spacing = 1.1
        add_run(p0, label, size=9.5, bold=True, color=TEAL)
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = Pt(0)
        p1.paragraph_format.line_spacing = 1.1
        add_run(p1, value, size=9.5, color=INK)
    table.columns[0].width = Cm(3.4)
    table.columns[1].width = Cm(11.0)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(26)
    p.paragraph_format.space_after = Pt(0)
    add_run(p, "内部资料  ·  草稿  ·  第 5–7 章待后续工作补充", size=8.5, color=MUTED)


def preface(doc):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(14)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "报告编制说明", size=24, bold=True, color=DEEP)

    callout(doc, "一页读懂：本稿写到哪里，哪些还不能宣称完成", [
        "已延续：一期数值内核、黄金资料与回归门禁的证据口径；第 1–2 章保留首夜已核实的基线与局限。",
        "已补入草案：第三章把冻结需求整理为可实现、可验收的规格；第四章给出与接口同名的领域模型初稿。正文系阶段性成稿，不是正式评审通过或完整系统验收。",
        "仍是骨架：第 5–7 章保留目标与待补内容。页眉与封面的草稿标识不变；未取得实测证据的事项不作“已完成”表述。",
    ])

    heading2(doc, "编制目的与完成范围")
    body(doc, "本报告用于沉淀二期的阶段成果，把“为什么做二期、一期已经证明什么、二期应做什么、领域对象如何受约束”写成可评审、可追溯的文字。v0.1 已完成第 1 章《项目背景与二期目标》和第 2 章《一期基础与局限》；v0.2 在不改变冻结需求基线的前提下，补入第三章需求规格成稿与第四章领域模型初稿，章节骨架相应后移。第五章以后仍只保留目标与待补内容，不预填未经验证的实施与验收结论。")

    heading2(doc, "事实口径")
    bullet(doc, "数值结果均来自一期冻结输出和二期源文件未改动的回归重跑。本次没有重新率定参数，没有新增实测资料，也没有进行在线预报试验。", bold_lead="数值结果均来自")
    bullet(doc, "高 DC 是一期在四场历史资料上的复现结果，不是对任意洪水的精度保证。率定期仅三场、独立检验仅一场；event4 的峰现时差为 6 h，必须与高 DC 一起阅读。")
    bullet(doc, "OpenAPI、需求、领域与架构材料描述二期的目标约束，不能被解读为全部已实现、已部署或已通过业务验收。第 3–4 章是这些约束的阶段成稿：相关数据库、接口和界面可能已有阶段性落地，但整体验收仍须以测试、演示与留痕证据为准；本次未在远端 GitHub 实际运行 CI。")
    bullet(doc, "本报告为内部讨论稿，编辑、评审和后续修订记录将随版本保存；定稿后正式分发。")

    heading2(doc, "版本与评审记录")
    caption(doc, "表 0-1  本稿版本记录")
    make_table(doc, ["版本", "日期", "编制/评审", "变更摘要", "状态"], [
        ["v0.1", "2026-12-25", "二期夜间工作包 / 待非作者评审", "建立总报告骨架；完成第 1–2 章；冻结基线、设计图、契约取证归档", "内部讨论稿"],
        ["v0.2", "2026-12-26", "二期阶段工作包 / 待评审", "补入第三章需求规格成稿、第四章领域模型初稿；章节骨架后移并更新编制说明", "内部讨论稿"],
    ], [1.25, 2.25, 4.1, 6.2, 2.4], font_size=8.9)
    source_note(doc, "注：本表不虚填人员姓名或审批结论；实际评审与合并记录以 Git 历史为准。")

    # The evidence catalogue lives in the repository README/evidence index,
    # keeping this preface to a single readable page in the printed report.


def toc(doc, page_map):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(7)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "目  录", size=24, bold=True, color=DEEP)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(12)
    add_run(p, "CONTENTS", size=8.5, bold=True, color=GOLD)
    for key, title, level in TOC_ENTRIES:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.0 if level == 0 else 0.62)
        p.paragraph_format.space_before = Pt(3 if level == 0 else 0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.22 if level == 0 else 1.08
        p.paragraph_format.tab_stops.add_tab_stop(Cm(16.45), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        is_placeholder = key in {"ch5", "ch6", "ch7"}
        add_run(p, title, size=10.8 if level == 0 else 9.4, bold=(level == 0), color=DEEP if level == 0 else INK)
        if is_placeholder:
            add_run(p, "  【待补】", size=8.2, color=GOLD, bold=False)
        add_run(p, "\t", size=9.5, color=MUTED)
        add_run(p, str(page_map.get(key, "00")), size=9.5, bold=(level == 0), color=TEAL if level == 0 else MUTED, font=FONT)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(0)
    add_run(p, "阅读提示：第 1–2 章为已核实基线，第 3–4 章为本次补入的阶段成稿；第 5–7 章仅列骨架，【待补】不表示已有结论。目录为静态导航，页码以随附 PDF 为准。", size=8.6, color=MUTED)


def chapter1(doc):
    heading1(doc, "第1章 项目背景与二期目标")
    body(doc, "青河流域洪水预报系统（以下简称“本系统”）的二期，不是另起一套水文模型，而是在一期已经验证的数值内核和资料上，补齐从资料接入到正式产品的工程闭环。本章说明一期成果为何需要二期承接、二期要解决什么问题，以及本次夜间工作包实际交付到了哪一步。")

    heading2(doc, "1.1 一期成果与二期命题")
    body(doc, "一期围绕新安江模型开展了率定、检验、质控与结果展示，形成了可复算的模型能力与一批有说服力的历史事件回放结果。然而，“模型在本机算得准”与“预报业务能据此签发正式产品”之间仍有明显的工程距离：谁可以发起计算、使用哪一版资料和参数、草稿由谁复核、谁能够签发、签发后如何防止改动、失败后如何重试，都需要在模型之外被明确规定和留痕。")
    caption(doc, "表 1-1  一期与二期的能力重心")
    make_table(doc, ["关注点", "一期已形成的基础", "二期需要补齐的能力（目标设计）"], [
        ["数值计算", "新安江模型前向计算、精度指标与一期率定结果", "原样复用内核；以独立模型服务承接调用，不把算法改写为接口逻辑"],
        ["资料与参数", "四场洪水过程、初始参数、边界特征值、集合情景等研究资料", "资料批次与输入快照可追溯；参数以名称、版本显式引用并冻结"],
        ["预报流程", "以研究脚本、输出文件与图表为主要工作方式", "提交→异步计算→草稿→复核→签发；失败、退回、更正的显式状态"],
        ["责任与审计", "一期资料与结果可复核", "四类角色分权；同事务写审计；正式产品不可变；更正另立并关联原产品"],
        ["使用方式", "面向分析与研究的本机工作包", "目标为浏览器交互与统一服务接口；12/25 首夜稿完成时尚未形成前端或服务"],
    ], [2.25, 6.1, 7.85], font_size=9.0)
    source_note(doc, "说明：本表“已形成的基础”来自一期冻结工作包与输出；“二期需要补齐的能力”是目标设计，不是已上线功能。")
    body(doc, "因此，二期的主线命题可以概括为：在保持一期数值信誉的前提下，把模型输出变成有来源、有责任、有状态、可更正、可审计的预报产品。技术上的难点不仅是增加接口和页面，更是让资料版本、算法版本、业务状态与审计记录在并发、重试、超时和更正等情况下仍然一致。")

    heading2(doc, "1.2 二期总体目标")
    body(doc, "二期以“可复现、可约束、可追责、可演进”为总体方向，目标形态由业务角色、业务流程、数据事实与技术分层共同约束：")
    bullet(doc, "资料到产品的全链路可追溯：原始观测只追加不改写；一次计算绑定输入快照、参数集与模型版本；正式产品保存内容摘要和版本关联。", bold_lead="资料到产品的全链路可追溯：")
    bullet(doc, "权限内建于用例：预报员发起与重做；值班长复核签发；管理员维护方案与版本但不能越权签发；巡检员查看异常并确认处置。", bold_lead="权限内建于用例：")
    bullet(doc, "异常是业务流程的一等状态：模型超时、失败、返回重做、撤回、更正与幂等重试都要有显式结果和审计，不能用静默覆盖或半成品替代。", bold_lead="异常是业务流程的一等状态：")
    bullet(doc, "可靠性与进化并重：应用与数值模型解耦，业务库与模型运行隔离；以版本化契约和 ADR 记录边界，为并发控制、任务恢复和备份恢复留下可验收路径。", bold_lead="可靠性与进化并重：")
    body(doc, "总体形态采用“应用模块化单体 + 独立模型服务”的方向：浏览器只与应用的 HTTP/JSON 接口交互；应用层内按展示、接口、服务、数据、接入职责分层；数值服务只接受版本引用与必要输入，不获得业务数据库、用户身份或真实参数值。该方向属于已记录的设计决定，其实现、压测与上线验证属于二期后续工作。")

    heading2(doc, "1.3 本期夜间工作范围与交付状态")
    body(doc, "12/25 首夜工作包聚焦“立信、立规、立契、留证”，不把当时尚未开发的业务平台包装成既成成果。下表保留当日已核实范围；12/26 的后续增量见修订后的编制说明及仓库证据目录，不倒填为首夜成果。")
    caption(doc, "表 1-2  2026-12-25 夜间工作包交付核对")
    make_table(doc, ["工作项", "实际完成", "核验入口"], [
        ["A1 数值内核固化", "一期源码原样复制并记录摘要；参数显式版本化；四场黄金资料与基线冻结；回归门禁 4/4 通过", "src/xaj、src/qinghe、configs/params、data/golden、tests/regression.py"],
        ["A2 需求与架构设计", "SRS、领域模型、五层架构及业务流程说明；三张 PNG 设计图目检通过", "docs/SRS.md、domain-model.md、architecture.md、docs/diagrams/"],
        ["A3 接口契约", "OpenAPI 3.1：28 operations、61 schemas；角色矩阵、状态与错误码、幂等及模型隔离约束；Redocly 外部校验通过", "openapi.yaml、tools/validate_contract.py、_evidence/2026-12-25/"],
        ["A4 决策与协作", "4 篇 ADR；README、贡献指南、PR 模板、CI 工作流文件", "docs/adr/、README.md、CONTRIBUTING.md、.github/"],
        ["A5 总结报告", "封面、编制说明、目录、总报告骨架到章；第 1–2 章写完并渲染检查", "report/…_草稿.docx / .pdf、tools/build_report.py"],
        ["B1 环境检查", "核对系统 Python、内置运行时的依赖；因环境拆分执行交叉取证", "requirements*.txt、_evidence/2026-12-25/README.md"],
        ["B2 门禁留证", "回归原样重跑；契约结构与外部 lint；单元测试；PDF 分页/目录核对", "_evidence/2026-12-25/"],
    ], [3.15, 8.0, 5.05], font_size=8.55)
    source_note(doc, "口径：表中“完成”仅指首夜可核验的交付物；当日尚未成形的业务平台不在其已完成范围。后续阶段的增量须独立取证，不改变这条历史口径。")
    callout(doc, "本期明确不做、也不宣称完成", [
        "没有重新率定参数、没有新增资料、没有在线预报试验；没有把目标架构图当作已部署拓扑。",
        "没有宣称 GitHub 远端 CI 已运行；本地实跑、环境限制和未验证事项均在证据与贡献指南中如实说明。",
    ], fill=PALE_GOLD, accent=GOLD, title_color="7A5713")


def chapter2(doc, src_assets):
    heading1(doc, "第2章 一期基础与局限")
    body(doc, "二期的一切设计都必须建立在一期真实能力之上。本章用冻结资料、实际指标和回归结果回答两个问题：一期究竟已经证明了什么；这些证据能够支撑二期到何种程度、又不能被过度解读为什么。")

    heading2(doc, "2.1 数值内核与冻结资料")
    body(doc, "一期数值内核以 Python 实现，包含新安江模型前向计算、指标计算与资料质控等模块。二期从一期工作包 afc0351 提交原样复制 src/xaj 下的 model.py、metrics.py、validator.py，没有重写模型、没有修改计算逻辑；回归基线同时记录模型源码与指标的 SHA-256，避免“名称相同但代码已变”的隐性漂移。")
    body(doc, "模型输入为降雨、蒸发与初始状态；人工率定得到的一组参数由 16 个标量组成，并以带名称的版本显式保存。校准参数集 calib-2023A 对应一期最佳率定结果，initial-v0 保存初值参数与初态；两者分别是率定基线与对照，不是二期重新优化出的新结论。配置加载器对字段和范围做严格校验，未知键直接拒绝。")
    caption(doc, "表 2-1  二期冻结的参数与资料资产（节选）")
    make_table(doc, ["资产", "版本/内容", "作用"], [
        ["率定参数", "calib-2023A；16 个参数；YAML 带版本与来源", "四场回放的当前默认参数；回归比较的基准"],
        ["初值参数", "initial-v0；初值参数与初始状态", "展示未率定参数与率定结果的差异；保留初始条件"],
        ["黄金事件", "event1–event4；逐时段降雨、蒸发、实测出口流量", "event1–3 用于一期率定，event4 为独立检验，不参与率定"],
        ["辅助资料", "流域信息、事件索引、防汛特征值、集合预报情景、一期输出", "保留研究上下文、率定证据与集合行为范围，供追溯"],
        ["完整性清单", "manifest.json（逐文件 SHA-256）；baseline.json（指标与门禁参考）", "黄金测试逐字节核对；回归脚本读取冻结基线"],
    ], [2.55, 7.15, 6.5], font_size=8.9)
    source_note(doc, "来源：configs/params/qinghe/、data/golden/。黄金资料按只读事实管理；确需更新必须走版本变更与评审，不能为提高分数直接改基线。")

    heading2(doc, "2.2 一期率定与独立检验结果")
    body(doc, "一期以三场洪水率定参数，并以未参与率定的 event4 做独立检验。表 2-2 汇总一期冻结的确定性回放指标。")
    caption(doc, "表 2-2  四场历史事件一期结果（calib-2023A）")
    make_table(doc, ["事件", "用途", "DC", "RMSE\n(m³/s)", "KGE", "洪峰实测 / 模拟\n(m³/s)", "洪峰\n误差", "峰现时差\n(h)"], [
        ["event1", "率定 1", "0.999738", "1.215", "0.995759", "274.10 / 270.25", "−1.40%", "0.0"],
        ["event2", "率定 2", "0.998388", "9.159", "0.996969", "853.10 / 869.46", "+1.92%", "0.0"],
        ["event3", "率定 3", "0.999730", "3.012", "0.998195", "690.50 / 694.25", "+0.54%", "0.0"],
        ["event4", "独立检验", "0.999056", "3.497", "0.986095", "403.00 / 409.56", "+1.63%", "6.0"],
    ], [1.65, 1.9, 2.0, 1.65, 1.9, 3.4, 1.7, 1.8], align=["center"] * 8, font_size=8.55)
    source_note(doc, "数据来源：data/golden/baseline.json（一期冻结结果）。DC 与 KGE 保留六位小数，RMSE 与洪峰保留三位/两位小数，峰现时差单位为小时；正洪峰误差表示模拟偏高。精确数值与其它指标以基线 JSON 为准。")
    body(doc, "四场 DC 都高于 0.999，KGE 高于 0.986，说明在一期资料和参数下，模型对洪水过程和洪峰的量级有很强复现能力。洪峰误差绝对值在 0.54%–1.92% 之间。从图 2-1 可见，三场率定期过程线与实测点贴合紧密；与初值参数相比，率定参数的模拟在峰值和退水形态上均有明显改善，这是一期率定有效性的直观证据。")
    add_figure(doc, src_assets / "fig2-1-phase1-calibration.png", 12.7,
               "图 2-1  一期率定期三场洪水：实测流量、率定参数模拟与初值参数模拟",
               "图片来源：一期率定输出图（xaj-calibration/outputs/figures/fig01_calibration_hydrographs.png），二期仅复制留档，未改数值。")
    body(doc, "独立检验更接近“未来未见资料”的使用语境。event4 没有参与参数率定，其确定性回放的 DC 为 0.999056、KGE 为 0.986095，洪峰模拟偏高 1.63%；图中同时给出一期行为参数集的 5%–95% 包络，作为不确定性参照。该结果表明一期模型对这场独立洪水具有良好复现能力，但单个事件的成功仍不等于广泛泛化。")
    add_figure(doc, src_assets / "fig2-2-phase1-validation.png", 15.2,
               "图 2-2  一期独立检验 event4：确定性模拟、初值对照与行为参数集包络",
               "图片来源：一期率定输出图（xaj-calibration/outputs/figures/fig02_validation_ensemble.png），二期仅复制留档。")

    heading2(doc, "2.3 二期回归基线与验证")
    body(doc, "为让后续开发在“不破坏一期数值信誉”的约束下前进，二期将一期四场重跑结果固化为回归参考，并规定每场 DC 相对参考值的下降不得超过 0.01。此次在未修改任何模型代码和参数的前提下重跑，四场均与冻结基线完全一致，门禁全通过。")
    caption(doc, "表 2-3  二期回归门禁实测结果")
    make_table(doc, ["事件", "本轮重跑 DC", "冻结基线 DC", "DC 下降", "门限", "结论"], [
        ["event1", "0.99973805", "0.99973805", "+0.000e+00", "≤ 0.01", "PASS"],
        ["event2", "0.99838771", "0.99838771", "+0.000e+00", "≤ 0.01", "PASS"],
        ["event3", "0.99973017", "0.99973017", "+0.000e+00", "≤ 0.01", "PASS"],
        ["event4", "0.99905639", "0.99905639", "+0.000e+00", "≤ 0.01", "PASS"],
    ], [1.85, 2.95, 2.95, 2.65, 2.15, 2.45], align=["center"] * 6, font_size=8.9)
    source_note(doc, "数据来源：_evidence/2026-12-25/regression.txt（2026-12-25 本轮实跑）。下降按基线 DC 减当前 DC 计算；正下降表示精度退步，零表示与基线一致；门槛为每场最大允许下降 0.01。")
    body(doc, "除主门禁外，本轮以系统 Python 发现并运行 18 项单元测试，其中 13 项通过、5 项因该解释器缺少 pandas 而显式跳过；另用带 pandas 的内置运行环境单独运行原一期质控的 5 项用例，全部通过。两套环境合起来，18 项用例均至少在一套适用环境中实际通过。该证据结构必须在交接时说明，不能把系统解释器中的 skipped 写成全部 green，也不能称为单一环境的一键全通过。")

    heading2(doc, "2.4 一期能力的局限")
    body(doc, "肯定一期价值，同时必须准确识别它不能覆盖的部分。本稿将局限分为证据边界、工程边界与演进边界三类。")
    rich_body(doc, "（1）证据边界：样本小、结果依赖历史条件。", "率定仅三场、独立检验仅一场，DC 等聚合指标衡量的是给定资料上的拟合与复现，无法保证对未观测的极端组合、下垫面变化或新量级洪水的表现。event4 的洪峰偏高 1.63%，峰现时差 6 h 也说明高 DC 不能替代对峰现时刻、极值误判和不确定性的单独审视。参数具有等效性，单一“最优组”不应被理解为唯一真值。")
    rich_body(doc, "（2）工程边界：有研究能力，不等于有业务系统。", "一期以脚本、文件、图表和研究输出为主要形态，未形成面向四类角色的应用服务、前端页面、身份认证与细粒度权限；也没有将原始资料、输入快照、方案版本、草稿、正式产品与审计记录组织为受约束的事务状态机。本机可运行不代表可以多用户并发、故障恢复或审计签发。")
    rich_body(doc, "（3）演进边界：研究基线不是生产保障。", "冻结基线与 manifest 能防止无意改坏数值，但本身不提供在线变更审批、模型灰度、性能容量、备份恢复或监控告警。质控模块在一期承担研究资料检查；将其接入真实接入流程还需定义错误分级、告警确认与追踪机制。高 DC 也不代表已证明异步任务、通知、保留期或灾备目标已达成。")

    heading2(doc, "2.5 对二期的启示")
    bullet(doc, "把已验证的部分原样固化。数值内核和冻结资料是二期最可信的起点，先建立哈希、版本和回归门禁，再在其上开发适配层，避免重构引入无感的数值漂移。", bold_lead="把已验证的部分原样固化。")
    bullet(doc, "把“人、状态、证据”放到模型外面。模型只回答“在指定输入与参数下算得怎样”；谁有权提交、复核、签发，产品何时冻结、如何更正，必须由应用服务、数据约束与同事务审计保证。", bold_lead="把“人、状态、证据”放到模型外面。")
    bullet(doc, "用接口与契约隔离变化。以 OpenAPI、版本引用和独立模型服务划定边界，让前端、业务流程与数值后端可以分别演进和验收；不能让浏览器或模型进程绕过权限与审计。", bold_lead="用接口与契约隔离变化。")
    bullet(doc, "把不确定性写进交付文化。后续每逢新增资料、重新率定、模型升级或上线评估，都应同时报告更多场次、不同量级、峰现时差、不确定性与适用条件，不用单一漂亮总分掩盖局限。", bold_lead="把不确定性写进交付文化。")


def chapter3(doc):
    heading1(doc, "第3章 需求规格说明")
    body(doc, "本章依据冻结的《二期软件需求规格说明》（QH-SRS-001 v0.1，2026-12-25）整理成稿，把二期的目标行为改写为可设计、可实现、可验收的需求叙述。它回答“系统应当做什么、做到什么程度算合格”，不回答“目前已经完成了多少”；后者只能由实现、测试、演示与审计留痕证明。")
    body(doc, "本稿保持原需求基线，不新增、不删减、不降低强制条款，也不把 v0.1 自行升格为正式评审版。报告与源需求有歧义时，以实现阶段可追溯的条款和后续变更记录为准；任何基线变更均应注明版本、理由与影响。")

    heading2(doc, "3.1 范围、角色与权限边界")
    rich_body(doc, "目标与范围。", "在青河流域（虚拟教学流域，F=2000 km²，Δt=6 h）上，把一期的新安江参数率定与预报引擎工程化为可查询、可预报、可复核、可签发、可审计的 Web 系统。业务范围覆盖数据接入与质控、参数集与方案、异步模型预报、产品审核签发、回放与审计、运行监控及容器化部署。")
    rich_body(doc, "合同边界。", "参数率定流程重做、真实遥测设备接入、真实短信或政务网关、集合预报及防汛阈值预警不在本期合同内；相关 CSV 仅登记。系统使用虚拟合成资料，高 DC 等合成指标只证明资料与模型的一致性，不得当作真实防洪依据或对任意洪水的精度承诺。")
    caption(doc, "表 3-1  角色职责与权限边界（目标需求）")
    make_table(doc, ["角色", "主要职责", "权限边界"], [
        ["预报员", "查看数据，发起和查看预报，执行回放与误差分析", "可创建预报；不得激活方案，不得审核签发"],
        ["值班长", "复核过程线与指标，填写意见，通过则签发", "可签发；不得绕过失败、未成功或不合法的草稿签发；更正须显式引用原产品"],
        ["系统管理员", "维护用户，登记与激活方案，回滚，查看审计", "不得修改已签发产品，不得直接修改审计流水；管理员身份不自动获得签发权限"],
        ["系统巡检员", "查看健康、任务、质控告警与日监控", "只读；可确认告警留痕，不得改业务数据或签发"],
        ["模型服务", "执行模型任务并返回结果", "仅受应用服务调用；不得签发、不得改方案，也不得绕过应用直接对外提供业务权限"],
    ], [1.7, 6.0, 8.5], font_size=9.0)
    source_note(doc, "来源：docs/SRS.md 第 2 节。角色分权以最小权限为准；模型服务是系统角色，不是可直接登录的人类值班角色。")
    body(doc, "从这些边界可以引出三条设计含义：预报员与管理员的“能写”不是同一种写权限；签发是不可委托的值班长命令；巡检员对告警的确认只追加审计，不删除异常事实。认证与授权必须由服务端强制执行，不能只在界面上隐藏按钮。")

    heading2(doc, "3.2 功能需求与验收口径")
    rich_body(doc, "UC1 查看数据与历史回放（预报员）。", "已登录且资料可用时，按场次或时间范围查看雨量、蒸发、实测流量及各自质控状态；选择方案与 event1–event4 之一发起回放。系统展示降雨倒挂柱、实测与模拟流量过程线，以及 DC、RMSE、洪峰及峰现时间、径流深误差，支持并排比较不同方案并导出误差分析。")
    rich_body(doc, "AC1。", "四场各 40 时段均可查；缺测或异常必须有明确状态，不得用补零冒充观测；相同快照、相同版本两次回放的数值一致；导出值须与页面展示和接口返回一致。")
    rich_body(doc, "UC2 参数集与方案管理（管理员）。", "选择不可变的参数集版本与模型版本，登记方案（名称、数据源、调度策略），激活新方案；需要时通过激活旧版本完成回滚，并查看切换与回滚审计。")
    rich_body(doc, "AC2。", "冻结参数集内容校验失败必须拒绝；每流域至多一个活动方案；每次切换、停用、回滚均原子记录操作者、时间、原方案、新方案与原因；预报员调用管理写接口返回 403；旧方案记录不可覆盖。")
    rich_body(doc, "UC3 模型预报（预报员或系统调度）。", "在活动方案、参数和资料可用前提下，选择场次或起止时间窗与方案；校验后创建任务并立即返回任务编号。任务经“排队→运行→成功或失败”的生命周期；查询结果包括雨量、蒸发、模拟流量及 R/E、蓄水量和末状态，历史场次另有实测对比与误差。失败可查看脱敏错误并重试。")
    rich_body(doc, "AC3。", "任务状态只沿合法边迁移；非法参数或缺失输入不得进入运行；相同输入、参数与模型版本得到相同数值结果；未来时段无实测时，误差指标必须为 NA 而不是伪造数值；失败任务不得产生可签发产品；相同幂等键与载荷重复提交至多产生一个任务。")
    rich_body(doc, "UC4 数据质控与告警（巡检员或值班员）。", "观测 CSV 入库前检查必填列与时间可解析性；检出空值或 -999、负雨量/蒸发/流量、时间回退、非 6 h 间隔等异常；生成带场次、时段、列、规则与严重级别的告警，按配置路由至值班日志或通知渠道，值班员确认并留痕。")
    rich_body(doc, "AC4。", "四份质控样本（正常、缺测、负值、乱序）分别得到 0、2、1、至少 2 条对应问题；问题数据不得静默进入模型；从异常数据提交到告警可检索且通知渠道收到告警至多 300 s；确认记录须含确认人和确认时间。质控只报告，不修补或伪造原始值。")
    rich_body(doc, "UC5 复核、签发、更正与留痕（值班长）。", "值班长查看版本、输入快照校验和、过程线与指标，可填写意见退回；通过则形成包含签发人、签发时间、意见与快照指纹的不可变产品，并提供只读查询或导出。已签发产品有误时，须基于新的成功草稿再次提交签发意见并显式指定被更正产品，生成可追溯的新产品。")
    rich_body(doc, "AC5。", "预报员或巡检员签发、更正返回 403；未成功任务签发返回 409；未签发草稿的产品查询不得返回 200，发布入口不可用。签发后产品任何字段不可改、不可删、不可覆盖。更正由另一条成功草稿提交 supersedes_product_id 完成：目标须存在、已签发、同流域、属于不同预报且为链尾；不合法引用不得产生产品、状态变化或审计。连续更正形成线性链，同一目标并发更正至多一个成功；首次签发引用为 null 并写 PRODUCT_ISSUED，更正写 PRODUCT_CORRECTION_ISSUED，冻结内容与哈希包含该引用。同幂等键同载荷重放返回首次产品，不产生第二份产品或第二条审计。更正拒错、并发、链式追溯与原产品不变性均为实现阶段的必过验收用例。")

    heading2(doc, "3.3 业务时间线")
    body(doc, "需求给出的是一条目标运行节奏，用于把权限、任务时限与复核责任落到班次，并非模型对真实洪水的预见期承诺。业务统一按 Asia/Shanghai 展示，接口时间采用带偏移的 ISO-8601。")
    caption(doc, "表 3-2  业务时间线目标与可验证动作")
    make_table(doc, ["相对时刻", "责任角色", "必须完成并可验证的动作"], [
        ["T−30 至 T−10 min", "接入、巡检", "接收并质控本时段资料；异常告警，未澄清不得进入正式预报"],
        ["T−10 min", "预报员、调度", "选定活动方案与资料窗，提交预报并取得任务号"],
        ["T−10 至 T−5 min", "模型服务", "完成计算并留存结果；失败明确标记且不得签发"],
        ["T−5 至 T min", "值班长", "复核版本、过程线、指标与质控状态；通过签发，否则退回"],
        ["T 发布时刻", "值班长、系统", "产生带签发人、时间、意见和快照指纹的不可变产品"],
        ["T+6 h", "调度", "下一轮资料到达后滚动运行；产品不原地改写，新结果另立版本"],
        ["洪水后 24 h 内", "预报员、值班长", "用原快照回放并分析误差、参数敏感性与方案表现，结论入审计或报告"],
    ], [3.0, 2.6, 10.6], font_size=9.0)
    source_note(doc, "来源：docs/SRS.md 3.1 节。表中的分钟数是工程响应目标，不是对水文预报时效的业务承诺。")

    heading2(doc, "3.4 非功能需求")
    body(doc, "功能可用并不等于可以交付。以下八类质量要求与功能验收同等有效，后续架构选择、测试设计与证据归档均应能够逐条回指。")
    caption(doc, "表 3-3  非功能需求与可验证要求")
    make_table(doc, ["编号", "类别", "可验证要求"], [
        ["NFR-01", "正确性与可复现", "同一输入数组、参数与模型版本重复运行结果确定一致；四场黄金回归全部满足 DC_current ≥ DC_reference − 0.01，否则 CI 失败；承接一期质量基线，不因工程改造悄然改变。"],
        ["NFR-02", "性能容量", "参考环境 2 vCPU/4 GB、本地 SSD、单任务：查询接口 p95 ≤1 s；异步提交 ≤1 s；40 时段单场端到端 p95 ≤10 s；至少并发 5 个任务均不丢不串结果。"],
        ["NFR-03", "可靠与幂等", "写操作支持幂等键；重复请求不重复建任务或产品；状态转换、结果与审计同一事务提交或回滚；进程重启后已提交任务与结果不丢失；失败可重试且重试次数可查。"],
        ["NFR-04", "安全", "除登录与健康检查外的业务接口必须认证；按角色最小权限返回 403；密码只存加盐慢哈希；令牌可过期、可撤销；日志不输出密码、令牌和敏感原文；输入校验防脚本注入。"],
        ["NFR-05", "审计与数据治理", "激活、停用、回滚、预报请求、失败、回放、退回、签发、告警确认等关键操作追加写审计；至少含操作者或系统、UTC 与本地时间、实体、动作、前后版本或结果；接口不得修改或删除审计；产品、快照、签发内容不可变；黄金数据与参数可核对 SHA-256。"],
        ["NFR-06", "可观测与运维", "/health 区分应用与依赖状态；每日监控含资料到达率、缺测数、预报总数与成功率、平均耗时、滚动 DC；有 SQLite 备份与恢复演练记录；Docker Compose 一条命令启动最终系统，重启后数据仍在。"],
        ["NFR-07", "可用性与兼容", "最终 Web 支持 Chromium 系近两个大版本及 1366×768；表格不只靠颜色区分状态；异步任务、校验错误与空列表有明确提示；中文导出无乱码。"],
        ["NFR-08", "可维护与交付", "代码分层且依赖只向下；OpenAPI 是接口唯一契约；CI 自动跑单测和四场回归；每项缺陷或变更可关联提交、测试或报告证据；文档数字可追溯至黄金 CSV/JSON。"],
    ], [1.45, 2.25, 12.5], font_size=8.6)
    source_note(doc, "来源：docs/SRS.md 第 4 节。表中阈值是验收目标，不是当前实测值；性能与恢复数据须由后续测试记录给出。")

    heading2(doc, "3.5 验收追溯与基线治理")
    body(doc, "需求可追溯采用两条主线：功能上 UC1→AC1 至 UC5→AC5，非功能上 NFR-01 至 NFR-08 各对应质量章节的一条可复核检查。验收以自动化契约或集成测试、人工演示脚本、签发或告警留痕三类证据为准。每项证据至少说明需求编号、环境与版本、操作或输入、预期结果、实际结果及证据位置；仅有代码或界面截图不能代替验收。")
    bullet(doc, "强制级别沿用源文件：“必须”为强制可验收项，“应”为默认要求，“可”为可选。报告整理不重排优先级；安全、不可变、幂等与签发门槛不因阶段排期而转为可选。", bold_lead="级别解释：")
    bullet(doc, "当前阶段仅归档需求与领域草案。原型或部分接口通过某项测试，只能证明该实现点；更正链、并发幂等、性能、备份恢复、容器与上线试运行等须各自取得证据后方可宣称通过。", bold_lead="状态口径：")
    bullet(doc, "需求基线冻结后，任何实质变更必须记录新版本、变更理由、影响的需求与测试；若实现与文字冲突，应先纠正争议或登记变更，不得用实现默改契约。", bold_lead="变更治理：")


def chapter4(doc):
    heading1(doc, "第4章 领域模型初稿")
    body(doc, "本章依据冻结的《二期领域模型》（QH-DM-001 v0.1，2026-12-25）整理为初稿，与需求规格使用同一基线。实体名、状态名与 OpenAPI 保持一致，目的是先约定业务语言、事实边界与不变量，再由后续设计映射为 SQLite DDL、事务和应用服务。它描述目标逻辑模型，不是“已经建表”或“全部约束已经验收”的声明。")

    heading2(doc, "4.1 统一语言与边界")
    body(doc, "领域模型首先区分三类容易混淆的对象：原始观测回答“资料记录了什么”，输入快照回答“这一次计算实际采用了什么”，预报与产品回答“谁在什么版本和权限下算出了什么、由谁负责发布”。三者只能通过显式标识与哈希关联，不能用可变的“当前参数”或“最新资料”替代历史引用。")
    caption(doc, "表 4-1  核心概念、业务含义与标识策略")
    make_table(doc, ["概念", "业务含义与标识 / 版本策略"], [
        ["流域 Basin", "产汇流计算的空间边界；本期仅 qinghe（F=2000 km²，Δt=6 h），以 basin_id 标识；面积、时段长等模型假设不得当普通可编辑文本。"],
        ["事件 Event", "一场具有起止时间、初始状态与观测的洪水，如 event1；event_id 稳定不变，用途区分率定或检验；event4 为独立检验，不参与率定，以 is_holdout 独立标记。"],
        ["数据批 Batch", "一次原始 CSV 导入或接入的字节及解析结果；batch_id，source_name 与 sha256 组合唯一；同哈希重复导入幂等，原始值保留。"],
        ["观测 Observation", "事件、时刻、站点、要素四者定位的原始数值；(event,time,station,element) 唯一；质控失败不篡改、不补造观测。"],
        ["质控告警 QcAlert", "对异常事实的带规则、位置及受阻状态的提示；alert_id 稳定，与原始观测分表；确认或关闭告警不删除异常事实。"],
        ["参数集 ParamSet", "命名且冻结的新安江 16 个参数，Git YAML 为来源；业务键 (name,version)，yaml_sha256 固定原始字节，例如 calib-2023A@1.0.0。"],
        ["模型版本 ModelVersion", "可执行的新安江实现版本，以 (name,version) 标识，登记代码与接口指纹，例如 xaj@1.0.0。"],
        ["方案 Scheme", "流域、模型版本、参数集、资料使用范围及调度策略组成的可发布配置；scheme_id，创建后定义不可变，状态与修订号可递增。"],
        ["输入快照 InputSnapshot", "一次计算所依据的规范化序列、初始状态与来源清单；snapshot_id，payload_sha256 对规范载荷唯一，只插入不可改。"],
        ["预报 Forecast", "一次回放或正式计算的异步任务及结果，也是可复核、退回的草稿生命周期载体；forecast_id，用户与路由维度幂等去重，replay_of_forecast_id 指向被重放预报。"],
        ["预报过程点 ForecastPoint", "预报逐时段的输入、模拟过程及可空实测；(forecast_id,period_index) 主键，时段索引从 0 开始。"],
        ["签发产品 Product", "值班长对成功草稿签发的不可变发布快照；product_id，forecast_id 唯一，签发后无 UPDATE/DELETE，更正另立新产品。"],
        ["审计事件 AuditLog", "“谁在何时对哪个实体做了什么、结果如何”的追加记录；audit_id 单调，只插入，可带前后哈希防篡改证据。"],
    ], [3.0, 13.2], font_size=8.7)
    source_note(doc, "来源：docs/domain-model.md 第 1 节。参数、模型、方案、快照、产品属于不同层次的冻结对象，不能互相代替。")
    body(doc, "时间与下标约定：业务时间以 Asia/Shanghai 展示，存储为带偏移的 ISO-8601，审计可同时给出 UTC；黄金 event*.csv 的无偏移时刻按流域本地时间解释，不随服务器时区改变。黄金“洪峰时段序号”从 1 起算，数组索引从 0 起算；模型输入序列与 timestamps 严格一一对应，一期黄金长度固定 40 时段，但这不替代未来输入的通用长度校验。")

    heading2(doc, "4.2 核心实体与约束")
    body(doc, "以下为逻辑模型。物理类型可按 SQLite 映射，例如布尔为带 0/1 检查的 INTEGER、时间为 UTC ISO 文本、数组或详情为 JSON 文本；除明确标为可空外，业务时间不得为 NULL。")
    heading2(doc, "4.2.1 基础资料、用户与质量")
    caption(doc, "表 4-2  基础资料与质控实体")
    make_table(doc, ["实体", "关键字段（主键之外）", "关键约束与说明"], [
        ["users", "username, password_hash, role, is_active, created_at, last_login_at?", "username 唯一；role ∈ {forecaster, chief, admin, inspector}；不存明文口令；停用用户不能认证，历史审计不删。"],
        ["basins", "name, area_km2, dt_hours, outlet_name, rain_stations_json", "本期固定一行 qinghe（2000 km²、6 h）；运行代码或资料元数据与流域不一致应拒绝。"],
        ["stations", "code, name, kind, unit, is_active", "kind ∈ {rainfall, evap, outlet}；含 AREAL 面雨量派生站、EVAP、OUTLET 及 6 个雨量站。"],
        ["events", "basin_id, purpose, start_at, end_at, n_periods, peak_period_index, initial_state_json, is_holdout", "purpose 为人类可读用途；独立检验用 is_holdout=1；黄金场次初始状态只读入库，不能从界面随意覆盖。"],
        ["data_batches", "event_id, source_name, sha256, imported_by, imported_at, row_count, status, error_summary?", "status ∈ {received, accepted, quarantined, rejected}；同 hash 重复导入幂等；原始层不改写。"],
        ["observations", "batch_id, event_id, obs_time, station_code, element, value, unit, qc_status", "唯一键 (event_id,obs_time,station_code,element)；element ∈ {rainfall, areal_rain, pan_evap, discharge}；值为 REAL，空值或缺测以质控问题表达、不以 0 顶替；qc_status ∈ {pending, passed, warning, rejected}。"],
        ["qc_alerts", "batch_id, event_id, obs_time?, station_code?, column_name?, rule_code, severity, message, status, detected_at, notified_at?, notification_channels_json?, acknowledged_by?, acknowledged_at?, note?", "rule_code ∈ {missing_value, negative_value, time_regression, interval_violation, schema_violation, range_violation}；severity ∈ {P1,P2}，P1 阻断正式预报；status ∈ {open, acknowledged, closed}；未恢复或未关闭告警保留。"],
    ], [2.4, 5.25, 8.55], font_size=7.9)
    source_note(doc, "来源：docs/domain-model.md 2.1 节。关键数据质量事实：缺测 -999、空值只报缺测，不重复计负值；负雨量/蒸发/流量、时间回退及非 6 h 间隔均须检出。模块只报告、不修补原始值，是否阻断由批次状态与是否被选为正式计算输入共同约束。")

    heading2(doc, "4.2.2 版本、方案与输入快照")
    caption(doc, "表 4-3  版本与配置实体")
    make_table(doc, ["实体", "关键字段", "关键约束与说明"], [
        ["param_sets", "name, version, yaml_sha256, yaml_path, parameters_json, provenance_json, registered_by, registered_at", "复合主键 (name,version)；yaml_sha256 唯一；登记内容不可改，只能登记新版本。当前冻结 calib-2023A/1.0.0，来源 best_params.csv；initial-v0/0.1.0 仅对照。"],
        ["model_versions", "name, version, code_sha256, interface_version, registered_at, notes", "复合主键 (name,version)；冻结后不可改；本期引擎 xaj/1.0.0，迁移起点 afc0351。"],
        ["schemes", "basin_id, name, model_name, model_version, param_set_name, param_set_version, schedule_mode, schedule_json?, status, revision, created_by, created_at, first_activated_at?, deactivated_at?", "外键引用模型版本与参数集注册表；status ∈ {draft, active, inactive}；定义字段创建后不可改，每次状态迁移 revision+1；同流域至多一个 active，由部分唯一索引 WHERE status='active' 保证；旧版本只能停用或再激活，不能覆盖。"],
        ["input_snapshots", "event_id?, created_by, created_at, timestamps_json, rain_mm_json, evap_mm_json, state0_json, source_batch_ids_json, canonicalization, payload_sha256", "payload_sha256 对 UTF-8、键排序、无多余空白、数值采用短小写往返表示的规范序列化计算；只插入、禁 UPDATE/DELETE，相同内容可复用既有行但不重写；来源批次指向实际采用的 accepted 批次。"],
    ], [2.65, 5.25, 8.3], font_size=7.9)
    source_note(doc, "来源：docs/domain-model.md 2.2 节。schedule_mode ∈ {manual, daily, flood_season, custom}，本期最小交付允许 manual，其他模式须在写入时校验。回滚指重新激活曾激活过的旧方案，不是复制参数或覆盖历史。")

    heading2(doc, "4.2.3 预报计算、签发与审计")
    caption(doc, "表 4-4  计算、产品与审计实体")
    make_table(doc, ["实体", "关键字段", "关键约束与说明"], [
        ["forecasts", "scheme_id, scheme_revision, snapshot_id, forecast_kind, priority, task_status, publish_status, replay_of_forecast_id?, idempotency_key?, requested_by, created_at, started_at?, finished_at?, attempt_count, worker_ref?, error_code?, error_message?, state_end_json?, duration_ms?", "forecast_kind ∈ {historical_replay, operational}；priority ∈ {normal, urgent}；task_status ∈ {queued, running, succeeded, failed}；publish_status ∈ {draft, returned, issued}；replay_of_forecast_id 自关联；(requested_by,idempotency_key) 在键存在时唯一；错误脱敏且不含栈或令牌；执行器只可条件更新合法迁移。"],
        ["forecast_points", "forecast_id, period_index, timestamp, rain_mm, evap_mm, sim_q_m3s, observed_q_m3s?, q_in_m3s, qs_m3s, qi_m3s, qg_m3s, r_mm, e_mm, w_mm, s_mm", "主键 (forecast_id,period_index)；索引从 0 开始且连续；仅成功任务可有完整点集；模拟值有限非负；无实测则 observed_q_m3s 为 NULL，不填 0、不伪造 NA 数值。"],
        ["forecast_metrics", "forecast_id, dc?, rmse?, kge?, peak_obs_m3s?, peak_sim_m3s?, peak_err_pct?, peak_time_err_h?, runoff_depth_obs_mm?, runoff_depth_sim_mm?, runoff_depth_err_pct?, na_reason?", "主键与外键均为 forecast_id；历史回放按一期 metrics.py 定义计算；未来或缺测不具备条件时指标为 NULL，接口为 null 且 na_reason 非空；派生值不改写原始过程。"],
        ["products", "forecast_id, content_json, content_sha256, issued_by, issued_at, opinion, supersedes_product_id?", "forecast_id 唯一且非空；签发人为 active 的 chief；opinion 非空（2–2000 字符）；content_json 冻结标题、流域、签发信息、supersedes_product_id、方案/参数/模型版本、快照指纹、过程与指标，content_sha256 覆盖整个内容；自引用须指向已签发、同流域、不同预报且尚未被替代的链尾，部分唯一索引使每个产品至多有一个直接后继；无 UPDATE/DELETE，旧产品字节与哈希不变。"],
        ["audit_logs", "occurred_at, actor_user_id?, actor_label, actor_role, action, entity_type, entity_id, from_state?, to_state?, reason?, details_json?, request_id, prev_hash?, entry_hash?", "actor_user_id 可空仅用于 system 或调度；追加写、无业务修改/删除接口，与触发它的状态迁移同事务；多态 entity_type/entity_id 不设破坏历史的级联外键；action 如 SCHEME_ACTIVATED、SCHEME_DEACTIVATED、SCHEME_ROLLED_BACK、FORECAST_REQUESTED、FORECAST_SUCCEEDED、FORECAST_FAILED、FORECAST_REPLAYED、FORECAST_RETURNED、PRODUCT_ISSUED、PRODUCT_CORRECTION_ISSUED、QC_ALERT_ACKNOWLEDGED；更正审计实体是新 product_id，details_json 记 supersedes_product_id 与原预报 ID。"],
    ], [2.75, 5.15, 8.3], font_size=7.9)
    source_note(doc, "来源：docs/domain-model.md 2.3 节。forecast_points 与 forecast_metrics 中个别字段名较长，表中保留契约语义；物理 DDL 的名称、类型与约束将在数据层设计中校核。")
    rich_body(doc, "支撑表不是绕行通道。", "实现还需 idempotency_records（键、用户、路由、请求哈希、首次响应状态与正文等）、alert_deliveries（告警、渠道、尝试时间、送达时间、状态）以及会话或令牌撤销记录。它们服务于幂等、投递与认证，不得被用来绕过核心实体的不可变、审批或审计约束。")

    heading2(doc, "4.3 关系、基数与业务不变式")
    body(doc, "关系设计把“事实从何而来、由谁授权、采用哪个冻结版本”固定下来。下图只表达关系布局，详细基数与约束以正文为准。")
    er_path = ROOT / "docs" / "diagrams" / "er.png"
    if er_path.exists():
        add_figure(doc, er_path, 15.2, "图 4-1  领域模型实体关系总览", "来源：docs/diagrams/er.png（冻结评审快照）；可编辑 Mermaid 源码见 docs/domain-model.md。")
    bullet(doc, "流域 1─N 事件、1─N 方案；站点 1─N 观测，事件 1─N 观测，事件 1─N 数据批，数据批 1─N 告警。观测和告警均保留原始事实关联。")
    bullet(doc, "一个方案恰好引用一个参数集版本与一个模型版本，同名版本可被多个方案复用；方案 1─N 预报，输入快照 1─N 预报。每次预报只引用一个提交时确定的方案配置与快照，后续停用不改写历史含义。")
    bullet(doc, "一次成功预报可有 1─N 个连续过程点、0..1 份指标和 0..1 个产品；草稿、失败或退回不得对应已发布产品。重放也创建新预报行，并用 replay_of_forecast_id 指向原预报，不覆盖旧结果。")
    bullet(doc, "首次签发与每次更正都是独立产品。新产品至多指向一个既有正式产品，每个被更正产品至多有一个直接后继；沿 supersedes_product_id 只能形成 P1→P2→P3 的线性链，不得分叉或成环。原预报和原产品保持可读、字节和哈希不变。")
    body(doc, "在这些关系之上，领域模型规定八项必须由数据库约束与服务事务共同守护的不变量：")
    bullet(doc, "每个已签发产品 → 唯一预报 → 提交时唯一方案定义及其唯一参数集与模型版本 → 唯一输入快照；签发内容保存这些标识及快照和内容哈希，任何环节都不得解释为可变的“当前活动方案”。", bold_lead="I1 唯一溯源链。")
    bullet(doc, "输入快照、冻结参数集、注册模型版本、方案定义与签发产品均不可原地修改。新需求产生新版本、新快照、新预报或新更正产品；回放必须使用显式快照，不偷换当前活动方案。", bold_lead="I2 快照与版本冻结。")
    bullet(doc, "每流域至多一个活动方案。激活、停用、回滚在同一事务更新状态、递增修订号并写审计，失败整体回滚；切换旧活动为 inactive 不删除历史。", bold_lead="I3 单活动方案。")
    bullet(doc, "仅认证的值班长可签发；任务必须 succeeded，草稿未签发且输入与结果完整。未成功、已退回或已签发草稿不得再产生第二个产品；预报员或巡检员尝试返回 403，不满足状态返回 409，相同幂等重放返回原产品。更正只能由另一条 succeeded 草稿携带合法链尾引用完成，只新增产品并迁移新预报为 issued，原记录不变。", bold_lead="I4 签发门槛。")
    bullet(doc, "关键动作与审计在同一事务追加；业务未提交则无审计，审计失败则动作回滚。应用不提供修改或删除审计的路径；可选哈希链用于发现外部直改。", bold_lead="I5 审计同源。")
    bullet(doc, "原始值及解析前字节可追溯；质控只标记与告警，不清洗原表；异常批次隔离，不得作为正式预报来源。修订资料须新批次、新快照并留理由。", bold_lead="I6 原始观测不可污染。")
    bullet(doc, "相同规范输入数组、初值、冻结参数与模型版本的确定性计算得到相同结果；黄金回归以全精度冻结 DC 为参照，下降严格大于 0.01 即失败。", bold_lead="I7 可复现。")
    bullet(doc, "同一用户、路由、幂等键与相同载荷返回同一结果，同键不同载荷返回 409；任务只允许合法状态迁移，failed 可创建新重试任务但不能伪装为成功、不能签发、不得输出半截点集。", bold_lead="I8 幂等与合法状态。")

    heading2(doc, "4.4 状态机与一致性策略")
    body(doc, "模型把任务执行与草稿发布拆成两个维度，避免“退回一次就得重算”“签发把任务状态改写”之类的语义混淆。task_status 描述计算生命周期；publish_status 只描述业务草稿是否被退回或签发。任务成功时结果同事务提交，publish_status 进入 draft。")
    caption(doc, "表 4-5  目标状态迁移与门槛")
    make_table(doc, ["对象 / 字段", "合法迁移", "口径与门槛"], [
        ["任务 task_status", "queued → running → succeeded 或 failed；failed 重试另建任务", "创建预报并经幂等校验后 queued；执行器原子领取后才 running；成功时完整点集、指标与末状态同事务提交；异常脱敏并持久化为 failed。只允许条件更新，受影响行数必须为 1。"],
        ["草稿 publish_status", "成功时 → draft；draft → returned 或 issued；issued 不再迁出", "退回须留意见但不签发；签发仅值班长可做，生成产品并冻结内容哈希。已签发产品不可改，更正从另一条新成功草稿开始，不改变旧产品。"],
        ["方案 status", "draft → active；active → inactive；inactive → active", "停用或被切换进入 inactive；原曾激活的旧方案重新 active 记回滚，first_activated_at 保留；draft 定义不可编辑，要改配置就新建方案。"],
    ], [2.5, 4.5, 9.2], font_size=8.6)
    body(doc, "一致性的第一道防线在存储：外键、唯一约束、CHECK 与部分唯一索引。例如以部分唯一索引保证单活动方案，以 products.forecast_id UNIQUE 防双签发，以 products(supersedes_product_id) 自引用及非空部分唯一索引防止同一目标被并发地直接更正两次。唯一索引只防直接重复后继；服务层还须拒绝自引用、跨流域、同预报或非链尾目标，并把约束冲突映射为稳定错误码。")
    body(doc, "第二道防线在事务与命令边界：启动迁移只建结构或登记静态版本，不自动改动黄金文件；状态迁移使用带期望旧值的条件更新；领域命令在同一事务完成状态、结果、产品及审计写入。审计由领域命令生成，API 不暴露通用 SQL 或任意审计写接口；哈希链或外部备份用于发现外部直改，但不宣称能阻止数据库超级用户。")
    rich_body(doc, "错误语义示例。", "查询未签发产品返回 409 PRODUCT_NOT_ISSUED；未知资源返回 404 RESOURCE_NOT_FOUND。签发更正时，目标不存在或未签发返回 404 RESOURCE_NOT_FOUND；目标已被替代（含并发失败者）返回 409 PRODUCT_ALREADY_SUPERSEDED；跨流域或属于本预报返回 409 CORRECTION_TARGET_INVALID。HTTP 错误码与错误信封的完整约定以 OpenAPI 为唯一契约。")

    heading2(doc, "4.5 初稿边界与待验证事项")
    body(doc, "本章已把统一语言、实体职责、负责关系及关键不变量写成可供评审的初稿；它仍有明确的验证边界，不能把“已命名”当成“已落地”：")
    bullet(doc, "逻辑模型到物理 DDL 的映射尚未在本章给出最终列名、类型、索引、迁移脚本与回滚方式；后续数据层设计必须逐项证明约束等价，并保留黄金文件不被自动改写。", size=10.1, after=2, line_spacing=1.32)
    bullet(doc, "并发与幂等语义需用真实数据库连接验证，而非只做 YAML 结构断言。重点包括：同键同载荷只建一个任务或产品、同键异载荷 409、两连接并发激活至多一个成功、两连接并发更正同一链尾仅一条提交。", size=10.1, after=2, line_spacing=1.32)
    bullet(doc, "更正链需覆盖普通首次签发、有效更正、连续更正，以及缺失、未签发、跨流域、同预报、自引用、已被替代目标全部拒错且不产生产品、状态变化或审计；同时验证原产品响应字节与哈希不变、新哈希覆盖引用。", size=10.1, after=2, line_spacing=1.32)
    bullet(doc, "撤权、令牌过期与会话撤销、审计同事务回滚、重启后任务恢复、失败脱敏与重试计数等，须分别由安全、集成或故障注入测试给出证据。", size=10.1, after=2, line_spacing=1.32)
    bullet(doc, "黄金四场回归、未来无实测时指标 NA、保存过程与导出的一致性属于需求与数值接口的联合验收；本初稿只规定口径与事实来源，不预填通过结论。", size=10.1, after=2, line_spacing=1.32)


def placeholders(doc):
    chapters = [
        ("ch5", "第5章 数据模型与接口契约", "使数据事实不可混淆、接口边界可机检、实现与契约保持一致。", [
            "核心实体的物理 DDL、主子关系、唯一约束、不可变产品与追加式审计的落地方案及迁移验证。",
            "OpenAPI 3.1 契约的端点、模式、错误信封、分页/过滤、角色矩阵与幂等重放语义的最终定版说明。",
            "契约与实现一致性测试、破坏性变更治理、模型版本与参数引用端到端示例。",
            "参考 docs/domain-model.md、er.png、openapi.yaml；后续补充实际 SQLite DDL、索引与迁移证据。",
        ]),
        ("ch6", "第6章 实施、测试与验收", "报告二期实际建设结果，而非设计意图或计划指标。", [
            "后端、前端、模型服务与基础设施各阶段的范围、进度、责任和交付物。",
            "单元/集成/契约/权限/并发幂等/故障恢复/安全测试的用例、环境、结果与缺陷闭环。",
            "数值回归的持续结果、更多实测洪水的外推检验与性能容量测试。",
            "上线或试运行验收结论、遗留风险与运行保障；本阶段已取得的实现与测试事实在后续据实补入，其余在真实实施和测试前留空待补。",
        ]),
        ("ch7", "第7章 未完成工作与二期后续路线", "清楚区分已经取得的阶段成果与尚待推进的工程，让下一责任可以直接接续。", [
            "以实际测试与证据为准盘点已有后端、最小工作台、模型服务入口与仍待完善的业务页面、权限、事务和恢复能力。",
            "部署编排、备份恢复演练、可观测性告警、容量与安全测试，以及签发更正并发、幂等与审计一致性的独立验收。",
            "后续阶段的里程碑、责任、依赖、风险与验收门槛；数值侧新增资料与重率定的版本治理。",
            "留待后续工作据实填写清单、路线与结论，并与仓库证据索引相互引用；本章仍为待补骨架。",
        ]),
    ]
    for key, title, purpose, planned in chapters:
        # page_break_before attaches the break to the heading itself. A
        # separate break paragraph can produce a spurious blank page when
        # the previous chapter already ends at a page boundary.
        first = heading1(doc, title)
        first.paragraph_format.page_break_before = True
        callout(doc, "【待后续工作补充】 本章当前仅为骨架", [
            "状态：尚未依据后续实现、测试或评审结论编写正文；本节以下仅说明计划覆盖的内容。",
        ], fill=PALE_GOLD, accent=GOLD, title_color="7A5713")
        heading2(doc, "本章拟回答的问题")
        body(doc, purpose)
        heading2(doc, "计划纳入的内容")
        for line in planned:
            bullet(doc, line, size=10.1, line_spacing=1.42)
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(16)
        para_border(p, "top", GRID, "4", "8")
        add_run(p, "章节占位  ·  本稿不为未开展工作预填结论", size=8.5, color=MUTED)


def build(out_path: Path, page_map: dict):
    ASSETS.mkdir(parents=True, exist_ok=True)
    # Make report self-contained with the two actual Phase-1 result figures.
    srcs = {
        ROOT.parent / "xaj-calibration" / "outputs" / "figures" / "fig01_calibration_hydrographs.png": ASSETS / "fig2-1-phase1-calibration.png",
        ROOT.parent / "xaj-calibration" / "outputs" / "figures" / "fig02_validation_ensemble.png": ASSETS / "fig2-2-phase1-validation.png",
    }
    for src, dst in srcs.items():
        if not src.exists():
            raise FileNotFoundError(src)
        if not dst.exists() or src.stat().st_size != dst.stat().st_size:
            shutil.copy2(src, dst)
        if src.read_bytes() != dst.read_bytes():
            raise RuntimeError(f"asset copy differs: {dst}")

    doc = setup_document()
    cover(doc)
    doc.add_page_break()
    preface(doc)
    doc.add_page_break()
    toc(doc, page_map)
    doc.add_page_break()
    chapter1(doc)
    doc.add_page_break()
    chapter2(doc, ASSETS)
    chapter3(doc)
    chapter4(doc)
    placeholders(doc)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DOCX)
    parser.add_argument("--pages", type=Path, default=None, help="JSON mapping TOC keys to PDF-verified printed page numbers")
    args = parser.parse_args()
    page_map = {}
    if args.pages and args.pages.exists():
        page_map = json.loads(args.pages.read_text(encoding="utf-8"))
    path = build(args.out, page_map)
    print(f"report written: {path} ({path.stat().st_size} bytes)")
    print(f"figures: {[p.name for p in sorted(ASSETS.glob('*.png'))]}")
    print(f"toc page map entries: {len(page_map)}")


if __name__ == "__main__":
    main()

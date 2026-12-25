#!/usr/bin/env python3
"""Build the editable Phase-2 summary report draft (cover, preface, TOC, Ch.1–2).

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
DRAFT_TAG = "内部讨论稿 · v0.1 · 2026-12-25"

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
    ("ch4", "第4章 系统架构与详细设计", 0),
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
    props.title = TITLE + "（草稿 v0.1）"
    props.subject = "二期夜间工作包：基线、阶段设计与报告草稿"
    props.author = "青河流域洪水预报系统二期工作包"
    props.keywords = "新安江模型; 洪水预报; 二期; 需求; 架构; OpenAPI; 回归基线"
    props.comments = "内部讨论稿。第3章起待后续工作补充；设计不等于已部署实现。"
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


def bullet(doc, text, *, bold_lead=None, size=10.3, after=3):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Cm(0.65)
    p.paragraph_format.first_line_indent = Cm(-0.38)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.42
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
    add_run(p, "草稿 v0.1", size=14, bold=True, color=GOLD)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.3
    add_run(p, "一期基础 · 二期目标 · 阶段设计", size=16, color=INK)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(58)
    para_border(p, "bottom", GOLD, "18", "8")
    add_run(p, "从已验证的数值内核，走向可追溯的业务闭环", size=11, color=MUTED)

    # Compact cover metadata card.
    meta = [
        ("文件编号", "QH–P2–REPORT–001"),
        ("版本 / 日期", "v0.1  /  2026-12-25"),
        ("报告状态", "总报告骨架 + 第 1–2 章草稿"),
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
    add_run(p, "内部资料  ·  草稿  ·  第 3 章起待后续工作补充", size=8.5, color=MUTED)


def preface(doc):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(14)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "报告编制说明", size=24, bold=True, color=DEEP)

    callout(doc, "一页读懂：本稿写到哪里，哪些还不能宣称完成", [
        "已写实：一期数值内核与黄金资料冻结、回归门禁、二期阶段设计与接口契约；本报告第 1–2 章。",
        "仍是设计：五层架构、角色权限、状态机、SQLite/接口契约均未落成可运行服务，也没有上线试运行。",
        "仍是骨架：第 3–7 章保留章节目标与待补内容，定稿前须由后续工作和实测证据填充。",
    ])

    heading2(doc, "编制目的与完成范围")
    body(doc, "本报告用于沉淀二期首夜工作包的成果，把“为什么做二期、一期已经证明什么、二期准备怎样做”写成可评审、可追溯的文字。本稿已完成封面、编制说明、目录、第 1 章《项目背景与二期目标》和第 2 章《一期基础与局限》；第 3–7 章只保留章节骨架，不预填未经验证的实施与验收结论。")

    heading2(doc, "事实口径")
    bullet(doc, "数值结果均来自一期冻结输出和二期源文件未改动的回归重跑。本次没有重新率定参数，没有新增实测资料，也没有进行在线预报试验。", bold_lead="数值结果均来自")
    bullet(doc, "高 DC 是一期在四场历史资料上的复现结果，不是对任意洪水的精度保证。率定期仅三场、独立检验仅一场；event4 的峰现时差为 6 h，必须与高 DC 一起阅读。")
    bullet(doc, "OpenAPI、需求、领域与架构材料描述二期的目标约束，不能被解读为已实现、已部署或已通过业务验收。本次也未在远端 GitHub 实际运行 CI。")
    bullet(doc, "本报告为内部讨论稿，编辑、评审和后续修订记录将随版本保存；定稿后正式分发。")

    heading2(doc, "版本与评审记录")
    caption(doc, "表 0-1  本稿版本记录")
    make_table(doc, ["版本", "日期", "编制/评审", "变更摘要", "状态"], [
        ["v0.1", "2026-12-25", "二期夜间工作包 / 待非作者评审", "建立总报告骨架；完成第 1–2 章；冻结基线、设计图、契约取证归档", "内部讨论稿"],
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
    p.paragraph_format.space_after = Pt(20)
    add_run(p, "CONTENTS", size=8.5, bold=True, color=GOLD)
    for key, title, level in TOC_ENTRIES:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.0 if level == 0 else 0.62)
        p.paragraph_format.space_before = Pt(5 if level == 0 else 0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.5 if level == 0 else 1.28
        p.paragraph_format.tab_stops.add_tab_stop(Cm(16.45), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        is_placeholder = key in {"ch3", "ch4", "ch5", "ch6", "ch7"}
        add_run(p, title, size=11.0 if level == 0 else 9.9, bold=(level == 0), color=DEEP if level == 0 else INK)
        if is_placeholder:
            add_run(p, "  【待补】", size=8.2, color=GOLD, bold=False)
        add_run(p, "\t", size=9.5, color=MUTED)
        add_run(p, str(page_map.get(key, "00")), size=9.5, bold=(level == 0), color=TEAL if level == 0 else MUTED, font=FONT)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(24)
    p.paragraph_format.space_after = Pt(0)
    add_run(p, "阅读提示：第 1–2 章为已完成正文；第 3–7 章仅列骨架，【待补】不表示已有结论。目录为静态导航，页码已与随附 PDF 核对。", size=8.6, color=MUTED)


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
        ["使用方式", "面向分析与研究的本机工作包", "目标为浏览器交互与统一服务接口；本次尚未实现前端或服务"],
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
    body(doc, "本次工作包聚焦“立信、立规、立契、留证”，不把尚未开发的业务平台包装成既成成果。实际完成情况见表 1-2。")
    caption(doc, "表 1-2  2026-12-25 夜间工作包交付核对")
    make_table(doc, ["工作项", "实际完成", "核验入口"], [
        ["A1 数值内核固化", "一期源码原样复制并记录摘要；参数显式版本化；四场黄金资料与基线冻结；回归门禁 4/4 通过", "src/xaj、src/qinghe、configs/params、data/golden、tests/regression.py"],
        ["A2 需求与架构设计", "SRS、领域模型、五层架构及业务流程说明；三张 PNG 设计图目检通过", "docs/SRS.md、domain-model.md、architecture.md、docs/diagrams/"],
        ["A3 接口契约", "OpenAPI 3.1：28 operations、60 schemas；角色矩阵、状态与错误码、幂等及模型隔离约束；Redocly 外部校验通过", "openapi.yaml、tools/validate_contract.py、_evidence/2026-12-25/"],
        ["A4 决策与协作", "4 篇 ADR；README、贡献指南、PR 模板、CI 工作流文件", "docs/adr/、README.md、CONTRIBUTING.md、.github/"],
        ["A5 总结报告", "封面、编制说明、目录、总报告骨架到章；第 1–2 章写完并渲染检查", "report/…_草稿.docx / .pdf、tools/build_report.py"],
        ["B1 环境检查", "核对系统 Python、内置运行时的依赖；因环境拆分执行交叉取证", "requirements*.txt、_evidence/2026-12-25/README.md"],
        ["B2 门禁留证", "回归原样重跑；契约结构与外部 lint；单元测试；PDF 分页/目录核对", "_evidence/2026-12-25/"],
    ], [3.15, 8.0, 5.05], font_size=8.55)
    source_note(doc, "口径：表中“完成”仅指本次可核验的交付物；未实现的应用服务、认证、数据库、执行器、前端与独立模型进程不在已完成范围。")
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


def placeholders(doc):
    chapters = [
        ("ch3", "第3章 需求规格说明", "把二期的目标转化为可验证的需求条目与验收边界。", [
            "四类角色的职责、数据可见性与权限矩阵；管理员不得越权签发、巡检员只报告与确认异常。",
            "资料接入、质控、异步预报、复核退回/签发、更正重做等业务用例的主流程、异常流与前置条件。",
            "预报任务与发布状态机、幂等语义、错误码、审计事件清单及性能/安全/可用性等非功能需求。",
            "每条需求的编号、优先级、验证方法和验收证据；阶段性 SRS v0.1 与正式定稿的差异对照。",
        ]),
        ("ch4", "第4章 系统架构与详细设计", "阐明目标系统怎样分层、怎样协作，以及关键质量属性如何实现。", [
            "五层职责、依赖方向、应用模块化单体与独立模型服务的边界、部署单元与运行拓扑。",
            "预报异步任务生命周期、超时/重试/失败可见性、并发签发和更正的关键时序与一致性策略。",
            "认证会话、RBAC 授权、输入校验、内部服务令牌、日志追踪与配置密钥管理的详细设计。",
            "参考 docs/architecture.md、business-flow.png 与 ADR；补充实现后容量、并发性能与故障演练结果。",
        ]),
        ("ch5", "第5章 数据模型与接口契约", "使数据事实不可混淆、接口边界可机检、实现与契约保持一致。", [
            "16 个目标核心实体、主子关系、唯一约束、不可变产品与追加式审计的数据库落地方案及迁移验证。",
            "OpenAPI 3.1 契约的端点、模式、错误信封、分页/过滤、角色矩阵与幂等重放语义的最终定版说明。",
            "契约与实现一致性测试、破坏性变更治理、模型版本与参数引用端到端示例。",
            "参考 docs/domain-model.md、er.png、openapi.yaml；后续补充实际 SQLite DDL、索引与迁移证据。",
        ]),
        ("ch6", "第6章 实施、测试与验收", "报告二期实际建设结果，而非设计意图或计划指标。", [
            "后端、前端、模型服务与基础设施各阶段的范围、进度、责任和交付物。",
            "单元/集成/契约/权限/并发幂等/故障恢复/安全测试的用例、环境、结果与缺陷闭环。",
            "数值回归的持续结果、更多实测洪水的外推检验与性能容量测试。",
            "上线/试运行验收结论、遗留风险与运行保障；所有小节在真实实施和测试前留空待补。",
        ]),
        ("ch7", "第7章 未完成工作与二期后续路线", "清楚区分本次已完成成果与尚待推进的工程，让下一责任可以直接接续。", [
            "尚未开发的 FastAPI 应用/前端、认证与 RBAC 落地、SQLite WAL 持久化与事务审计、异步执行与恢复。",
            "独立模型服务进程、部署与备份恢复演练、可观测性告警、容量与安全测试；CI 远端实跑尚未验证。",
            "后续阶段的里程碑、责任、依赖、风险与验收门槛；数值侧新增资料与重率定的版本治理。",
            "留待后续工作据实填写清单、路线与结论，并与仓库证据索引相互引用。",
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
            bullet(doc, line, size=10.1)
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

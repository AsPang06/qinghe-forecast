#!/usr/bin/env python3
"""Build the editable Phase-2 summary report v2.0 (cover, abstract, TOC, Ch.1–8).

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

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
ASSETS = REPORT / "assets"
DOCX = REPORT / "青河流域洪水预报系统（二期）总结报告_v2.0.docx"
TITLE = "青河流域洪水预报系统（二期）总结报告"
DRAFT_TAG = "最终提交版 · v2.0 · 2026-12-30"
VERSION = "v2.0"
DATE = "2026-12-30"
ABSTRACT_TEXT = (
    "针对青河流域洪水预报中科研脚本难以支撑业务协同、留痕与复算的问题，本报告以已验证的三水源新安江模型为一期基础，"
    "完成二期从需求、领域模型到系统实现与验收的闭环。系统面向管理员、预报员、值班长和巡检员，提供方案版本治理、"
    "异步起报、不可变输入快照与可回放预报、签发与更正、质控告警、通知投递、日常监控及全链审计。针对水量审计发现的"
    "产流残差，修正不透水面积蓄水记账，在不改冻结资料和十六个参数的前提下通过四场回归。最终本机门禁通过：73项自动化"
    "测试、分支覆盖率83%，真实双进程HTTP与无头浏览器路径均通过。结论仅限本机与合成历史资料，尚需完成容器复验、"
    "独立评审及生产化加固。"
)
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
MONO = "Consolas"

TOC_ENTRIES = [
    ("abstract", "摘要", 0),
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
    ("ch4", "第4章 领域模型与物理数据设计", 0),
    ("s41", "4.1 统一语言与边界", 1),
    ("s42", "4.2 核心实体与约束", 1),
    ("s43", "4.3 关系、基数与业务不变式", 1),
    ("s44", "4.4 物理数据模型与约束落地", 1),
    ("s45", "4.5 状态机、事务一致性与实现边界", 1),
    ("ch5", "第5章 系统架构与关键时序", 0),
    ("s51", "5.1 从目标分层到已落地纵切", 1),
    ("s52", "5.2 部署单元、模块职责与存储", 1),
    ("s53", "5.3 起报主流程与异步执行时序", 1),
    ("s54", "5.4 方案治理、幂等与审计事务", 1),
    ("s55", "5.5 回放、导出与最小工作台联动", 1),
    ("s56", "5.6 契约一致性与验证边界", 1),
    ("ch6", "第6章 实施、测试与验收", 0),
    ("s61", "6.1 最终交付范围与数值修复", 1),
    ("s62", "6.2 自动化测试与环境", 1),
    ("s63", "6.3 数值回归与质量门禁", 1),
    ("s64", "6.4 契约、静态检查与缺陷闭环", 1),
    ("s65", "6.5 真实 HTTP 与浏览器验收", 1),
    ("s66", "6.6 验收结论与适用边界", 1),
    ("ch7", "第7章 未完成工作与二期后续路线", 0),
    ("s71", "7.1 最终完成清单", 1),
    ("s72", "7.2 实测界面截图", 1),
    ("s73", "7.3 剩余风险、未验收项与后续路线", 1),
    ("ch8", "第8章 总结与反思", 0),
    ("s81", "8.1 完成情况对照 M1–M5", 1),
    ("s82", "8.2 协作方式与问题闭环", 1),
    ("s83", "8.3 不足、展望与结论", 1),
    ("refs", "参考文献", 0),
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
    add_run(header, "青河流域洪水预报系统（二期）  /  总结报告（v2.0 最终提交版）", size=8, color=MUTED)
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
    props.title = TITLE + "（v2.0 最终提交版）"
    props.subject = "二期总结报告：摘要、实现与验收、总结反思、实测截图与后续路线"
    props.author = "青河流域洪水预报系统二期工作包"
    props.keywords = "新安江模型; 洪水预报; 二期; 需求; 架构; OpenAPI; 回归基线"
    props.comments = "v2.0 最终提交版（2026-12-30）。第1–5章保留各阶段成稿口径，第6–8章据冻结代码、12/30 复跑门禁与真实 HTTP/UI 证据收口；不把本机验收表述为生产上线或独立外部评审。"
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
    add_run(p, "最终提交版 v2.0", size=14, bold=True, color=GOLD)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.3
    add_run(p, "一期基础 · 需求规格 · 领域数据 · 落地架构", size=16, color=INK)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(58)
    para_border(p, "bottom", GOLD, "18", "8")
    add_run(p, "从已验证的数值内核，走向可追溯、可验证、可运维的业务闭环", size=11, color=MUTED)

    # Compact cover metadata card.
    meta = [
        ("文件编号", "QH–P2–REPORT–001"),
        ("版本 / 日期", "v2.0  /  2026-12-30"),
        ("报告状态", "最终提交版：摘要、第 1–8 章、参考文献；含最终实测证据与代码冻结标识"),
        ("编制单位", "二期夜间工作包"),
        ("阅读范围", "项目交付与内部评审；本机验收结论不等同于生产上线结论"),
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
    add_run(p, "内部资料  ·  最终提交版 v2.0  ·  2026-12-30  ·  证据目录 _evidence/2026-12-30", size=8.5, color=MUTED)


def abstract_page(doc):
    first = heading1(doc, "摘  要")
    first.paragraph_format.page_break_before = True
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(22)
    add_run(p, "ABSTRACT", size=9.0, bold=True, color=GOLD)
    body(doc, ABSTRACT_TEXT, indent=True, after=22, size=11.0)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.5
    add_run(p, "关键词：", size=10.5, bold=True, color=TEAL)
    add_run(p, ABSTRACT_KEYWORDS, size=10.5, color=INK)


def preface(doc):
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(14)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "报告编制说明", size=24, bold=True, color=DEEP)

    callout(doc, "一页读懂：v2.0 最终提交版交付了什么，哪些仍不能宣称", [
        "最终实现：四角色登录与权限守卫、资料/质控、方案版本治理、异步起报与回放、预报签发与更正链、告警确认、通知入箱与投递、日常监控与全链审计、原生工作台，以及 Docker Compose 两服务配置，共同构成可操作、可复算、可追溯的业务闭环。",
        "最终验证：12/30 在冻结代码上复跑，pytest 73 passed、35 subtests passed；src 分支覆盖率 83%；ruff 与契约静态校验通过；四场冻结回归 PASS；独立双进程真实 HTTP 黄金路径 pass=true；无头 Edge 42 项断言、9 张 1440×1100 实拍截图通过。证据见仓库 _evidence/2026-12-30。",
        "仍不能宣称：尚未在远端 GitHub Actions 实际执行 CI；未做备份恢复演练、真实第三方 webhook、容量压力、跨浏览器与独立渗透验收；仍是本机/单实例 SQLite，不是生产高可用上线。报告不预填外部评审或生产验收结论。",
    ])

    heading2(doc, "编制目的与完成范围")
    body(doc, "本报告把一期已证明什么、二期应做什么、领域对象如何受约束、最终真正建成了什么写成可追溯的文字。v0.1 完成第 1–2 章；v0.2 补入第三、四章的逻辑成稿；v0.3 将第四章推进为逻辑模型与物理数据设计，并重写第五章为 12/27 实际架构、关键时序与验证证据，保留为阶段快照；v1.0 补齐第 6 章实施、测试与验收和第 7 章完成清单、实测截图与后续路线；v2.0 为 12/30 最终提交版，在冻结代码上复跑黄金路径、回归与质量门禁，补写摘要、第 8 章总结与反思及参考文献，统一全文数字、版本和证据口径。", size=9.4, after=2)

    heading2(doc, "事实口径")
    bullet(doc, "数值结果来自一期冻结输出与内核未改动的回归重跑；本次没有重新率定参数、新增实测资料或开展在线预报试验。第 5 章界面指标只是历史场次复现的展示。", bold_lead="数值结果来自", size=9.0, after=1, line_spacing=1.18)
    bullet(doc, "高 DC 是一期在四场历史资料上的复现，不是任意洪水的精度保证。率定期仅三场、独立检验仅一场；event4 峰现时差 6 h，须与高 DC 一起阅读。", size=9.0, after=1, line_spacing=1.18)
    bullet(doc, "OpenAPI、需求与目标架构材料描述完整目标约束，不等于全部已实现或已部署。第 4–5 章为 12/27 阶段快照，其中“尚待/尚未”等表述均指该日状态；最终实现与实测结论以第 6–8 章及 _evidence/2026-12-30 为准。", size=9.0, after=1, line_spacing=1.18)
    bullet(doc, "本稿为本机最终提交版，已补齐实现、自动化与实测证据；未经过独立第三方评审，也未在远端 GitHub 实际运行 CI。测试、截图与性能数字均为本机指定环境实跑，不外推为生产 SLA。", size=9.0, after=1, line_spacing=1.18)

    heading2(doc, "版本与评审记录")
    caption(doc, "表 0-1  本稿版本记录")
    make_table(doc, ["版本", "日期", "编制/评审", "变更摘要", "状态"], [
        ["v0.1", "2026-12-25", "二期夜间工作包 / 待评审", "完成第 1–2 章；冻结数值基线与契约取证", "内部讨论稿"],
        ["v0.2", "2026-12-26", "二期阶段工作包 / 待评审", "补入第三、四章成稿；更新编制说明", "内部讨论稿"],
        ["v0.3", "2026-12-27", "二期阶段工作包 / 待评审", "补入 17 表物理设计、实际架构与时序证据", "内部讨论稿"],
        ["v1.0", "2026-12-29", "二期交付工作包 / 自验通过，待独立评审", "数值质量修复、73 项测试、真实 HTTP/UI 验收、第 6–7 章与 9 张截图", "阶段终稿（归档）"],
        ["v2.0", "2026-12-30", "二期工作包 / 最终提交，独立评审待组织", "冻结代码并复跑门禁与黄金路径；补摘要、第 8 章与参考文献；统一数字、版本与证据", "最终提交版"],
    ], [1.15, 2.0, 4.1, 6.55, 2.2], font_size=7.8)
    source_note(doc, "注：本表不虚填人员姓名或审批结论；“自验通过”仅指本机自动化与实测证据，外部独立评审仍待组织。")

    # The evidence catalogue lives in the repository README/evidence index,
    # keeping this preface to a single readable page in the printed report.


def toc(doc, page_map):
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(4)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "目  录", size=21, bold=True, color=DEEP)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    add_run(p, "CONTENTS", size=8.0, bold=True, color=GOLD)
    for key, title, level in TOC_ENTRIES:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.0 if level == 0 else 0.62)
        p.paragraph_format.space_before = Pt(1 if level == 0 else 0)
        p.paragraph_format.space_after = Pt(0)
        # 47 entries (11 level-0 rows, 36 subsections) stay on one printed TOC
        # page; the final report has no placeholder rows.
        p.paragraph_format.line_spacing = 1.03 if level == 0 else 0.94
        p.paragraph_format.tab_stops.add_tab_stop(Cm(16.45), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        add_run(p, title, size=9.9 if level == 0 else 8.6, bold=(level == 0), color=DEEP if level == 0 else INK)
        add_run(p, "\t", size=9.0, color=MUTED)
        add_run(p, str(page_map.get(key, "00")), size=9.0, bold=(level == 0), color=TEAL if level == 0 else MUTED, font=FONT)


def chapter1(doc):
    first = heading1(doc, "第1章 项目背景与二期目标")
    first.paragraph_format.page_break_before = True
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
    body(doc, "12/25 首夜工作包聚焦“立信、立规、立契、留证”，不把当时尚未开发的业务平台包装成既成成果。下表保留当日已核实范围；12/26、12/27 的后续增量分别见修订后的编制说明、第 4–5 章及仓库证据目录，不倒填为首夜成果。")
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
    first = heading1(doc, "第2章 一期基础与局限")
    first.paragraph_format.page_break_before = True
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
    first = heading1(doc, "第3章 需求规格说明")
    first.paragraph_format.page_break_before = True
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
    bullet(doc, "需求基线保持冻结；截至 12/27 已有数据层、接口与最小工作台的阶段实现，但通过某项测试只能证明该实现点。更正链、签发并发、性能、备份恢复、容器与上线试运行等仍须各自取得证据后方可宣称通过。", bold_lead="状态口径：")
    bullet(doc, "需求基线冻结后，任何实质变更必须记录新版本、变更理由、影响的需求与测试；若实现与文字冲突，应先纠正争议或登记变更，不得用实现默改契约。", bold_lead="变更治理：")


def chapter4(doc):
    first = heading1(doc, "第4章 领域模型与物理数据设计")
    first.paragraph_format.page_break_before = True
    callout(doc, "阶段口径：本章保留 v0.3（2026-12-27）快照", [
        "本章“17 张表、19 个触发器、签发产品尚未建表”等均指 12/27 当日；12/28 追加 products / notifications 后最终为 19 张业务表、21 个不可变保护触发器。最终实现、测试与边界以第 6–7 章为准。",
    ], fill=PALE_GOLD, accent=GOLD, title_color="7A5713")
    body(doc, "本章以 2026-12-25 冻结的《二期领域模型》（QH-DM-001 v0.1）为逻辑基线，并据 12/27 的实际代码补充物理落地情况。前两节保留目标逻辑模型：它规定业务语言、事实边界与不变量，不因阶段性实现而降低要求。4.4 起给出已建成的 SQLite 结构、事务与当前边界；凡是尚未建表、尚未挂载路由或尚缺独立验收证据的内容，仍明确标为目标。")

    heading2(doc, "4.1 统一语言与边界")
    body(doc, "领域模型首先区分三类容易混淆的对象：原始观测回答“资料记录了什么”，输入快照回答“这一次计算实际采用了什么”，预报与产品回答“谁在什么版本和权限下算出了什么、由谁负责发布”。三者只能通过显式标识与哈希关联，不能用可变的“当前参数”或“最新资料”替代历史引用。")
    caption(doc, "表 4-1  核心概念、业务含义与标识策略（目标逻辑模型）")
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
    source_note(doc, "来源：docs/domain-model.md 第 1 节。参数、模型、方案、快照、产品属于不同层次的冻结对象，不能互相代替；本表是逻辑概念，不逐一对应同名物理表。")
    body(doc, "时间与下标约定：业务时间以 Asia/Shanghai 展示，存储为带偏移的 ISO-8601，审计可同时给出 UTC；黄金 event*.csv 的无偏移时刻按流域本地时间解释，不随服务器时区改变。黄金“洪峰时段序号”从 1 起算，数组索引从 0 起算；模型输入序列与 timestamps 严格一一对应，一期黄金长度固定 40 时段，但这不替代未来输入的通用长度校验。")

    heading2(doc, "4.2 核心实体与约束")
    body(doc, "以下三张表仍是目标逻辑模型，字段口径来自冻结领域文档；SQLite 的实际列名、类型、索引与触发器在 4.4 节按实现逐项给出。例如逻辑概念 Basin 在本期实现为固定配置而非 basins 表，Product 尚无物理表，不能把逻辑模型直接当作已经存在的库结构。")
    heading2(doc, "4.2.1 基础资料、用户与质量")
    caption(doc, "表 4-2  基础资料与质控实体（目标）")
    make_table(doc, ["实体", "关键字段（主键之外）", "关键约束与说明"], [
        ["users", "username, password_hash, role, is_active, created_at, last_login_at?", "username 唯一；role ∈ {forecaster, chief, admin, inspector}；不存明文口令；停用用户不能认证，历史审计不删。"],
        ["basins", "name, area_km2, dt_hours, outlet_name, rain_stations_json", "本期固定一行 qinghe（2000 km²、6 h）；运行代码或资料元数据与流域不一致应拒绝。"],
        ["stations", "code, name, kind, unit, is_active", "kind ∈ {rainfall, evap, outlet}；含 AREAL 面雨量派生站、EVAP、OUTLET 及 6 个雨量站。"],
        ["events", "basin_id, purpose, start_at, end_at, n_periods, peak_period_index, initial_state_json, is_holdout", "purpose 为人类可读用途；独立检验用 is_holdout=1；黄金场次初始状态只读入库，不能从界面随意覆盖。"],
        ["data_batches", "event_id, source_name, sha256, imported_by, imported_at, row_count, status, error_summary?", "status ∈ {received, accepted, quarantined, rejected}；同 hash 重复导入幂等；原始层不改写。"],
        ["observations", "batch_id, event_id, obs_time, station_code, element, value, unit, qc_status", "唯一键 (event_id,obs_time,station_code,element)；element ∈ {rainfall, areal_rain, pan_evap, discharge}；值为 REAL，空值以质控问题表达、不以 0 顶替；qc_status ∈ {pending, passed, warning, rejected}。"],
        ["qc_alerts", "batch_id, event_id, obs_time?, station_code?, column_name?, rule_code, severity, message, status, detected_at, notified_at?, notification_channels_json?, acknowledged_by?, acknowledged_at?, note?", "rule_code ∈ {missing_value, negative_value, time_regression, interval_violation, schema_violation, range_violation}；severity ∈ {P1,P2}，P1 阻断正式预报；status ∈ {open, acknowledged, closed}；未恢复或未关闭告警保留。"],
    ], [2.4, 5.25, 8.55], font_size=7.9)
    source_note(doc, "来源：docs/domain-model.md 2.1 节。关键质量口径：缺测 -999、空值只报缺测，不重复计负值；负雨量/蒸发/流量、时间回退及非 6 h 间隔均须检出。模块只报告、不修补原始值；是否阻断由批次状态与是否被选为正式计算输入共同约束。")

    heading2(doc, "4.2.2 版本、方案与输入快照")
    caption(doc, "表 4-3  版本与配置实体（目标）")
    make_table(doc, ["实体", "关键字段", "关键约束与说明"], [
        ["param_sets", "name, version, yaml_sha256, yaml_path, parameters_json, provenance_json, registered_by, registered_at", "复合主键 (name,version)；yaml_sha256 唯一；登记内容不可改，只能登记新版本。当前冻结 calib-2023A/1.0.0，来源 best_params.csv；initial-v0/0.1.0 仅对照。"],
        ["model_versions", "name, version, code_sha256, interface_version, registered_at, notes", "复合主键 (name,version)；冻结后不可改；本期引擎 xaj/1.0.0，迁移起点 afc0351。"],
        ["schemes", "basin_id, name, model_name, model_version, param_set_name, param_set_version, schedule_mode, schedule_json?, status, revision, created_by, created_at, first_activated_at?, deactivated_at?", "外键引用模型版本与参数集注册表；status ∈ {draft, active, inactive}；定义字段创建后不可改，每次状态迁移 revision+1；同流域至多一个 active，由部分唯一索引 WHERE status='active' 保证；旧版本只能停用或再激活，不能覆盖。"],
        ["input_snapshots", "event_id?, created_by, created_at, timestamps_json, rain_mm_json, evap_mm_json, state0_json, source_batch_ids_json, canonicalization, payload_sha256", "payload_sha256 对 UTF-8、键排序、无多余空白、数值采用短小写往返表示的规范序列化计算；只插入、禁 UPDATE/DELETE，相同内容可复用既有行但不重写；来源批次指向实际采用的 accepted 批次。"],
    ], [2.65, 5.25, 8.3], font_size=7.9)
    source_note(doc, "来源：docs/domain-model.md 2.2 节。schedule_mode ∈ {manual, daily, flood_season, custom}，本期最小交付允许 manual；回滚指重新激活曾激活过的旧方案，不是复制参数或覆盖历史。")

    heading2(doc, "4.2.3 预报计算、签发与审计")
    caption(doc, "表 4-4  计算、产品与审计实体（目标）")
    make_table(doc, ["实体", "关键字段", "关键约束与说明"], [
        ["forecasts", "scheme_id, scheme_revision, snapshot_id, forecast_kind, priority, task_status, publish_status, replay_of_forecast_id?, idempotency_key?, requested_by, created_at, started_at?, finished_at?, attempt_count, worker_ref?, error_code?, error_message?, state_end_json?, duration_ms?", "forecast_kind ∈ {historical_replay, operational}；priority ∈ {normal, urgent}；task_status ∈ {queued, running, succeeded, failed}；publish_status ∈ {draft, returned, issued}；replay_of_forecast_id 自关联；幂等由 (用户, 路由, 幂等键) 独立表约束；执行器只可条件更新合法迁移。"],
        ["forecast_points", "forecast_id, period_index, timestamp, rain_mm, evap_mm, sim_q_m3s, observed_q_m3s?, q_in_m3s, qs_m3s, qi_m3s, qg_m3s, r_mm, e_mm, w_mm, s_mm", "主键 (forecast_id,period_index)；索引从 0 开始且连续；仅成功任务可有完整点集；模拟值有限非负；无实测则 observed_q_m3s 为 NULL，不填 0、不伪造 NA 数值。"],
        ["forecast_metrics", "forecast_id, dc?, rmse?, kge?, peak_obs_m3s?, peak_sim_m3s?, peak_err_pct?, peak_time_err_h?, runoff_depth_obs_mm?, runoff_depth_sim_mm?, runoff_depth_err_pct?, na_reason?", "主键与外键均为 forecast_id；历史回放按一期 metrics.py 定义计算；未来或缺测不具备条件时指标为 NULL，接口为 null 且 na_reason 非空；派生值不改写原始过程。"],
        ["products", "forecast_id, content_json, content_sha256, issued_by, issued_at, opinion, supersedes_product_id?", "forecast_id 唯一且非空；签发人为 active 的 chief；opinion 非空（2–2000 字符）；content_json 冻结标题、流域、签发信息、supersedes_product_id、方案/参数/模型版本、快照指纹、过程与指标，content_sha256 覆盖整个内容；自引用须指向已签发、同流域、不同预报且尚未被替代的链尾，部分唯一索引使每个产品至多有一个直接后继；无 UPDATE/DELETE，旧产品字节与哈希不变。"],
        ["audit_logs", "occurred_at, actor_user_id?, actor_label, actor_role, action, entity_type, entity_id, from_state?, to_state?, reason?, details_json?, request_id, prev_hash?, entry_hash?", "actor_user_id 可空仅用于 system 或调度；追加写、无业务修改/删除接口，与触发它的状态迁移同事务；多态 entity_type/entity_id 不设破坏历史的级联外键；action 如 SCHEME_ACTIVATED、SCHEME_DEACTIVATED、SCHEME_ROLLED_BACK、FORECAST_REQUESTED、FORECAST_SUCCEEDED、FORECAST_FAILED、FORECAST_REPLAYED、FORECAST_RETURNED、PRODUCT_ISSUED、PRODUCT_CORRECTION_ISSUED、QC_ALERT_ACKNOWLEDGED；更正审计实体是新 product_id，details_json 记 supersedes_product_id 与原预报 ID。"],
    ], [2.75, 5.15, 8.3], font_size=7.9)
    source_note(doc, "来源：docs/domain-model.md 2.3 节。forecast_points 与 forecast_metrics 的部分逻辑字段名与实现的最终命名略有差异，以 4.4 节实测 DDL 为准。")

    heading2(doc, "4.3 关系、基数与业务不变式")
    body(doc, "关系设计把“事实从何而来、由谁授权、采用哪个冻结版本”固定下来。下图只表达目标模型的关系布局，详细基数与约束以正文为准；本期已建成的 17 张表见 4.4 节。")
    er_path = ROOT / "docs" / "diagrams" / "er.png"
    if er_path.exists():
        add_figure(doc, er_path, 15.2, "图 4-1  目标领域模型实体关系总览", "来源：docs/diagrams/er.png（冻结评审快照）；可编辑 Mermaid 源码见 docs/domain-model.md。图中产品、告警投递等实体为后续目标。")
    bullet(doc, "流域 1─N 事件、1─N 方案；站点 1─N 观测，事件 1─N 观测，事件 1─N 数据批，数据批 1─N 告警。观测和告警均保留原始事实关联。")
    bullet(doc, "一个方案恰好引用一个参数集版本与一个模型版本，同名版本可被多个方案复用；方案 1─N 预报，输入快照 1─N 预报。每次预报只引用一个提交时确定的方案配置与快照，后续停用不改写历史含义。")
    bullet(doc, "一次成功预报可有 1─N 个连续过程点、0..1 份指标和 0..1 个产品；草稿、失败或退回不得对应已发布产品。重放也创建新预报行，并用 replay_of_forecast_id 指向原预报，不覆盖旧结果。")
    bullet(doc, "首次签发与每次更正都是独立产品。新产品至多指向一个既有正式产品，每个被更正产品至多有一个直接后继；沿 supersedes_product_id 只能形成 P1→P2→P3 的线性链，不得分叉或成环。原预报和原产品保持可读、字节和哈希不变。")
    body(doc, "在这些关系之上，领域模型规定八项必须由数据库约束与服务事务共同守护的不变量。下面保留全部目标不变式，并注明截至 12/27 的落实状态；未实现的不标为已满足：")
    bullet(doc, "每个已签发产品 → 唯一预报 → 提交时唯一方案定义及其唯一参数集与模型版本 → 唯一输入快照；签发内容保存这些标识及快照和内容哈希。已实现预报到方案修订、输入快照及冻结参数/模型哈希的引用；产品与其 content_sha256 尚待后续。", bold_lead="I1 唯一溯源链。")
    bullet(doc, "输入快照、冻结参数集、注册模型版本、方案定义与签发产品均不可原地修改。新需求产生新版本、新快照、新预报或新更正产品；回放必须使用显式快照，不偷换当前活动方案。已用触发器保护参数、注册版本、快照、方案修订、预报点与指标；产品尚未建表。", bold_lead="I2 快照与版本冻结。")
    bullet(doc, "每流域至多一个活动方案。激活、停用、回滚在同一事务更新状态、递增修订号并写审计，失败整体回滚；切换旧活动为 inactive 不删除历史。已由部分唯一索引、BEGIN IMMEDIATE 事务及并发激活测试验证。", bold_lead="I3 单活动方案。")
    bullet(doc, "仅认证的值班长可签发；任务必须 succeeded，草稿未签发且输入与结果完整。未成功、已退回或已签发草稿不得再产生第二个产品；预报员或巡检员尝试返回 403，不满足状态返回 409，相同幂等重放返回原产品。更正只能由另一条 succeeded 草稿携带合法链尾引用完成。四角色与成功/失败任务权限已落地；publish_status 的退回、签发及更正仍属后续。", bold_lead="I4 签发门槛。")
    bullet(doc, "关键动作与审计在同一事务追加；业务未提交则无审计，审计失败则动作回滚。应用不提供修改或删除审计的路径；哈希链用于发现外部直改。已对方案四类动作、预报请求/成功/失败/回放实现同事务追加，并以全链复算自检；它不阻止数据库超级用户直改，也不替代外部备份。", bold_lead="I5 审计同源。")
    bullet(doc, "原始值及解析前字节可追溯；质控只标记与告警，不清洗原表；异常批次隔离，不得作为正式预报来源。修订资料须新批次、新快照并留理由。由 12/26 数据层继续承担，12/27 预报输入只从已接受的批次构造快照。", bold_lead="I6 原始观测不可污染。")
    bullet(doc, "相同规范输入数组、初值、冻结参数与模型版本的确定性计算得到相同结果；黄金回归以全精度冻结 DC 为参照，下降严格大于 0.01 即失败。一期内核未改；12/27 实测回放与起报使用同一冻结引用。", bold_lead="I7 可复现。")
    bullet(doc, "同一用户、路由、幂等键与相同载荷返回同一结果，同键不同载荷返回 409；任务只允许合法状态迁移，failed 可创建新重试任务但不能伪装为成功、不能签发、不得输出半截点集。已覆盖方案登记与迁移、起报及回放的幂等响应缓存，以及失败不落半截结果。", bold_lead="I8 幂等与合法状态。")

    heading2(doc, "4.4 物理数据模型与约束落地")
    body(doc, "应用库为单文件 SQLite，连接时强制 foreign_keys=ON、journal_mode=WAL、busy_timeout=15000 ms。storage.py 建成的 SCHEMA 共 17 张表：12/26 已有的 users、sessions、events、stations、data_batches、observations、qc_alerts、param_sets、model_versions 9 张，加上 12/27 新增的 8 张业务表。表 4-5 给出逻辑概念到实际存储的对应关系；无对应物理表的条目保持为后续目标。")
    caption(doc, "表 4-5  目标逻辑概念与 12/27 实际物理表对照")
    make_table(doc, ["逻辑概念", "12/27 实际存储", "落地说明"], [
        ["用户、会话", "users、sessions", "四类角色与登录会话；只存口令派生值与会话令牌哈希，登出撤销会话。"],
        ["事件、站点、观测与质控", "events、stations、observations、qc_alerts、data_batches", "沿用 12/26 导入与质控结构；事件列名为 name/start_time/end_time 等，与逻辑草案字段不同名。"],
        ["参数集、模型版本", "param_sets、model_versions", "只读注册表，启动时核对冻结参数 YAML/代码指纹；每次引用校验存在且一致。"],
        ["方案与修订", "schemes、scheme_revisions", "方案本体保存当前状态与 revision；每次创建或迁移在同一事务追加完整快照修订。"],
        ["输入快照", "input_snapshots", "payload_json + SHA-256；支持 event 与 window 两种快照；触发器禁止改写。"],
        ["预报、过程点、指标", "forecasts、forecast_points、forecast_metrics", "任务与草稿字段分离；完整过程点与指标只随成功任务写入，均为只追加事实。"],
        ["幂等记录", "idempotency_keys", "按 actor_user_id、scope、idem_key 缓存首次响应状态码、正文与头。"],
        ["审计事件", "audit_logs", "自增 seq、audit_id、前后哈希；12 类动作受 CHECK 限制。"],
        ["产品、告警投递、基线调度", "无物理表", "products、alert_deliveries 等未创建；四类 publish_status 之外的退回/签发/更正没有落库路径。"],
    ], [2.7, 4.45, 9.05], font_size=8.4)
    source_note(doc, "核对来源：src/qinghe/storage.py、security.py、tests/test_day27.py。逻辑草案与物理实现的命名差异是事实；本章以实际 DDL 陈述已落地约束，不把差异包装成“完全等价”。")
    caption(doc, "表 4-6  12/27 新增的 8 张业务表及关键约束")
    make_table(doc, ["物理表", "职责", "关键列、键与数据库约束"], [
        ["schemes", "可激活的预报配置", "PK scheme_id；name、basin_id、model_name/version、param_set_name/version、schedule_mode、status(draft/active/inactive)、revision≥1、created_by、created_at、first_activated_at?、deactivated_at?；外键指向模型与参数注册表；部分唯一索引 ux_schemes_one_active(basin_id) WHERE status='active'。"],
        ["scheme_revisions", "方案修订历史", "PK(scheme_id,revision)，外键 schemes；snapshot_json、recorded_at、source_action（如 SCHEME_ACTIVATED / SCHEME_DISPLACED_BY_ACTIVATION / SCHEME_DISPLACED_BY_ROLLBACK）；BEFORE UPDATE/DELETE 触发器拒绝改写。"],
        ["input_snapshots", "冻结一次计算的输入与来源", "PK snapshot_id；event_id?、snapshot_kind(event/window)、created_by、created_at、payload_json、payload_sha256 UNIQUE；event 索引；触发器拒绝 UPDATE/DELETE。"],
        ["forecasts", "异步任务与预报记录", "PK forecast_id；scheme_id+revision、snapshot_id、forecast_kind、priority、task_status(queued/running/succeeded/failed)、publish_status(draft/returned/issued)、replay_of_forecast_id?、requested_by、created_at/started_at?/finished_at?、attempt_count≥1、duration_ms?、error_code/message/retryable?、state_end_json?、audit_id、request_id；另存 frozen_model_name/version、frozen_param_set_name/version、frozen_yaml_sha256。CHECK 保证失败必有 error_code、成功必有 state_end_json；外键关联方案、快照与原预报。"],
        ["forecast_points", "逐时段过程点", "PK(forecast_id,period_index)，period_index≥0；rain_mm、evap_mm、observed_q_m3s?、sim_q_m3s 及 q_in/qs/qi/qg/r/e/w/s 各通量列；外键 cascade 到所属预报；触发器拒绝 UPDATE/DELETE。"],
        ["forecast_metrics", "成功预报的派生指标", "PK forecast_id 且外键；dc、rmse、kge、peak_obs_m3s、peak_sim_m3s、peak_err_pct、peak_time_err_h、runoff_depth_obs_mm、runoff_depth_sim_mm、runoff_depth_err_pct、na_reason 均可空，按资料完整度决定；触发器拒绝 UPDATE/DELETE。"],
        ["idempotency_keys", "写请求的幂等重放", "PK(actor_user_id,scope,idem_key)，外键用户；request_sha256、status_code、response_json、headers_json、created_at；触发器拒绝 UPDATE/DELETE，避免缓存被覆盖。"],
        ["audit_logs", "追加式审计与哈希链", "seq INTEGER 主键自增，audit_id UNIQUE；occurred_at、actor_user_id?、actor_label、actor_role、action(12 类 CHECK)、entity_type、entity_id、from_state?、to_state?、reason?、details_json?、request_id、prev_hash?、entry_hash NOT NULL；按时间、实体、行为人、动作建索引；触发器拒绝 UPDATE/DELETE。"],
    ], [3.25, 2.75, 10.2], font_size=7.75)
    source_note(doc, "来源：src/qinghe/storage.py（SCHEMA、IMMUTABILITY_TRIGGERS）。forecasts.publish_status 在 CHECK 中包含 returned/issued，但本阶段实际只能进入 draft；结构预留不等于业务已实现。")
    body(doc, "不可变性由 19 个 SQLite 触发器分担：param_sets、data_batches、observations、scheme_revisions、input_snapshots、forecast_points、forecast_metrics、idempotency_keys、audit_logs 各有 UPDATE 与 DELETE 拒绝；qc_alerts 另有 DELETE 拒绝，以保留告警；schemes 与 forecasts 本体通过受控领域命令更新，不设整行禁改触发器。它们阻止普通 SQL 路径改写历史，但数据库文件所有者仍可绕过，因此生产仍需最小权限、备份与恢复演练，现阶段不宣称防篡改已获独立安全验收。")

    heading2(doc, "4.5 状态机、事务一致性与实现边界")
    body(doc, "模型把任务执行与草稿发布拆成两个维度：task_status 描述计算生命周期，publish_status 只描述业务草稿是否被退回或签发。12/27 已实现任务四态（queued → running → succeeded 或 failed）及成功后才进入 draft 的口径；draft → returned / issued 与签发产品、更正链仍是后续目标。")
    caption(doc, "表 4-7  状态迁移：目标口径与 12/27 实际进度")
    make_table(doc, ["对象 / 字段", "合法迁移", "口径与 12/27 落地情况"], [
        ["任务 task_status", "queued → running → succeeded 或 failed；failed 重试另建任务", "已实现：创建并经幂等校验后 queued；ForecastWorker 原子领取 running；成功时完整 40 点、指标与末状态同事务提交；失败持久化脱敏 code/message 与 retryable，不写半截结果；启动恢复把遗留 running 标失败。"],
        ["草稿 publish_status", "成功时 → draft；draft → returned 或 issued；issued 不再迁出", "仅保留列与 CHECK：成功预报为 draft；退回、签发、已签发不可变与更正产品尚未实现，也没有对应挂载路由。"],
        ["方案 status", "draft → active；active → inactive；inactive → active（曾激活者记回滚）", "已实现：创建只能为 draft；激活、停用、回滚由管理员调用受控命令；同流域只有一个 active；旧活动被自动置 inactive 并 revision+1；draft 定义不可编辑，回滚不是复制参数。"],
    ], [2.45, 4.45, 9.3], font_size=8.45)
    body(doc, "事务一致性的第一道防线在存储：外键、CHECK、UNIQUE、部分唯一索引与不可变触发器。schemes 的活动态唯一性由数据库直接保证；forecasts 的两个 CHECK 约束让错误说明只能属于失败任务、末状态只能属于成功任务。第二道防线在领域命令：治理与预报写路径使用 BEGIN IMMEDIATE 取得写锁，读取幂等记录、修改状态、追加修订或写结果与审计在同一事务完成，提交后才返回并缓存首次响应；任何异常整体回滚。第三道防线在条件更新和恢复：worker 领取及状态迁移仅影响符合条件的行，成功落库前再次核对状态；应用重启后将 interrupted running 记录转为 failed，避免永久悬挂。")
    rich_body(doc, "幂等语义。", "写请求按操作者、操作范围与 Idempotency-Key 寻址，并同时保存请求载荷的规范 SHA-256。同键同载荷返回首次成功响应的状态码、正文与头，不重复建方案、迁移状态或创建任务；同键不同载荷返回 409 IDEMPOTENCY_KEY_REUSED。起报的幂等键与客户端 request_id 分开：前者防止重复提交，后者在任务与模型服务之间作为稳定关联与去重依据。")
    rich_body(doc, "审计语义。", "审计为追加式哈希链：每条将前一条 entry_hash 作为 prev_hash，并对规范化记录计算 entry_hash；方案创建与每次状态迁移、预报请求、成功、失败、回放均与业务同事务写入。管理员可按动作、实体等过滤查询，verify_audit_chain 重算全链以发现不一致。该机制用于发现外改与串起责任链，不等同于外部公证或不可篡改硬件存储。")
    rich_body(doc, "目标错误语义。", "以下约束属于后续签发/更正用例，当前仅在契约与逻辑模型中保留：查询未签发产品返回 409 PRODUCT_NOT_ISSUED；未知资源返回 404 RESOURCE_NOT_FOUND；更正目标不存在或未签发返回 404；目标已被替代（含并发失败者）返回 409 PRODUCT_ALREADY_SUPERSEDED；跨流域或指向本预报的更正目标返回 409 CORRECTION_TARGET_INVALID。产品和更正路由尚未挂载，不把上述错误约定计为已实现。")
    body(doc, "边界必须与成果同时陈述：12/27 已把逻辑模型中的身份、方案、快照、预报与审计关键子集落为 17 张物理表，并以 DDL 约束、9 个领域/集成测试方法、真实 HTTP 与浏览器路径取证。仍未落地的是产品签发/更正、告警确认、调度、告警外发与部署编排；第 4 章的 I4 及产品相关部分保持目标状态，待后续实现与独立验收后再更新结论。")



def chapter6(doc):
    first = heading1(doc, "第6章 实施、测试与验收")
    first.paragraph_format.page_break_before = True
    callout(doc, "验收结论：冻结代码在本机通过自动化、真实 HTTP 与真实浏览器验收，结论带明确边界", [
        "最终质量门禁：pytest 73 passed、35 subtests passed（0 failed / 0 skipped）；src 分支覆盖率 83%；ruff All checks passed；契约结构校验 PASS；四场冻结回归 PASS；真实双进程 HTTP 黄金路径 pass=true；无头 Edge 42 项断言、9 张实拍截图 pass=true。",
        "结论仅覆盖 _evidence/2026-12-30 所列的冻结代码、配置、本机环境与测试范围。远端 CI 未实际执行，生产容量、高可用、备份恢复演练、真实外部 webhook 与独立安全评审未验收；本章不预填这些通过结论。",
    ])
    body(doc, "本章报告 2026-12-30 最终提交版的真实实施与验证结果，而不是计划指标。v0.3 第 4–5 章保留 12/27 阶段快照；12/28 补齐产品、告警、通知、工作台与容器配置，12/29 集中修复水量平衡残差并补齐重试、结构化日志与依赖健康。12/30 冻结源码与依赖后，重新执行全部门禁、独立双进程 HTTP 与无头 Edge 路径，以当日实跑统一报告口径。")

    heading2(doc, "6.1 最终交付范围与数值修复")
    body(doc, "最终系统仍是模块化单体 App 加独立模型服务的两进程纵切，应用库与模型运行库各自独立。业务写路径覆盖身份/会话、方案治理、异步起报、回放、产品签发/更正、告警确认、通知投递、巡检、监控和审计；原生工作台不依赖外部 CDN。")
    caption(doc, "表 6-1  最终交付域、实现落点与核验方式")
    make_table(doc, ["交付域", "最终实现的模块与行为", "核验依据"], [
        ["数值内核与指标", "src/xaj/model.py：产流残差计入 RIM 损失并回写水量平衡；初值蓄水超过容量时的归一化在测试与文档中显式说明；src/xaj/metrics.py 保持 DC/RMSE/KGE/洪峰/峰现/径流深口径。", "test_water_balance.py 9 项；四场黄金回归；引擎哈希更新、参考指标不动。"],
        ["身份与方案治理", "security.py、storage.py、governance.py、timeutil.py：PBKDF2 会话、四角色守卫、SQLite WAL/外键、19 张业务表与 21 个不可变保护触发器；方案激活/停用/回滚以新修订留痕。", "test_backend.py、test_day27.py、test_day28.py；真实 HTTP 与 UI 的四角色路径。"],
        ["预报与模型服务", "forecasting.py、forecast_worker.py、model_service.py、products.py：快照输入、queued/running/succeeded/failed、草稿 draft/returned/issued、不可变产品、线性更正链与 SHA-256；模型服务独立库、内部令牌、版本引用校验。", "异步、幂等、并发、故障隔离、回放、退回/签发/更正集成测试；HTTP 黄金路径。"],
        ["质控、告警、通知与巡检", "qc.py、notifications.py、operations_worker.py：告警查询与 inspector 确认（admin 403）、QC 隔离来报、通知持久入箱与本地 JSONL/可选 webhook、失败重试且已送达不重复写。", "test_day28.py；HTTP 实测 7 条本地送达（2 产品签发 + 5 告警），0 待投/失败；未接真实外部 webhook。"],
        ["可观测、健康与重试", "observability.py、api.py、forecast_worker.py、settings.py：访问日志与模型调用日志 JSONL、请求 ID、只含允许字段的 /health 依赖健康；仅对可重试模型调用错误做有限重试并记 attempt_count。QINGHE_FORECAST_MAX_RETRIES 默认 2、QINGHE_FORECAST_RETRY_BACKOFF_SECONDS 默认 0.25，总尝试至多 3 次。", "test_day29.py 5 项；12/30 HTTP 实跑 access.jsonl 75 行、model-calls.jsonl 3 行、health 全依赖 ok。"],
        ["工作台与部署资产", "web/index.html、app.js、style.css：方案治理、起报、过程线、退回/签发/更正、告警确认、回放、监控/审计筛选；Dockerfile、compose.yaml、requirements.lock 固定依赖、非 root、只读根文件系统。", "无头 Edge 42 项断言与 9 张截图；部署静态契约 4 项。12/28 曾在 Docker Desktop 实跑 Compose 双服务 healthy 与 HTTP 黄金路径；12/29–12/30 增量未在容器内重跑。"],
    ], [2.25, 7.35, 6.6], font_size=7.8)
    rich_body(doc, "数值修复的事实与代价。", "旧实现计算末端蓄水时未把 RIM 损失纳入平衡项，导致逐时段余量与状态不一致；修复只在 src/xaj/model.py 的平衡式计入已有 RIM，不调整 16 个参数、率定资料或黄金输入。四场 DC 变化均在 1.5×10⁻⁵ 以内，仍远优于 dc_gate 的 0.01 最大允许下降。data/golden/baseline.json 保留一期参考指标作为回归参照，manifest 更新最终引擎哈希；test_day27.py 的成功预报期望同步至修复后的全精度结果。")

    heading2(doc, "6.2 自动化测试与环境")
    body(doc, "最终环境为本机 Windows 11、Python 3.14.8、Node.js v24.21.0、Microsoft Edge（Chromium，无头 CDP 驱动）。运行依赖按 requirements.txt / requirements.lock 精确锁定，测试与报告工具记录在 requirements-dev.txt（pytest 9.2.0、coverage 7.18.1、ruff 0.17.8 等）。pytest 使用仓库根配置，pytest-asyncio 严格模式，0 failed、0 skipped。")
    caption(doc, "表 6-2  最终 pytest 用例分布（共 73 项）")
    make_table(doc, ["测试模块", "数量", "覆盖范围"], [
        ["tests/test_engine.py", "4", "新安江包导入不依赖 pandas、参数顺序、四事件前向接口、等级阈值。"],
        ["tests/test_golden.py", "5", "黄金数据指纹、基线不可变、参数/模型版本引用。"],
        ["tests/test_regression_gate.py", "4", "回归门禁阈值、参考口径与基线漂移保护。"],
        ["tests/test_validator.py", "5", "原始资料校验器（含 pandas 路径）。"],
        ["tests/test_backend.py", "18", "认证/会话/角色、事件与质控样例、参数只读、模型服务令牌/幂等/失败隔离。"],
        ["tests/test_day27.py", "9", "方案并发/回滚/审计、起报成功/失败/恢复、快照回放、CSV/JSON、幂等。"],
        ["tests/test_day28.py", "10", "退回/签发/更正、只读链、未解 P1 阻断、403、告警确认、监控与通知故障重试、审计链。"],
        ["tests/test_day29.py", "5", "访问日志 JSONL 与脱敏/request_id、/health 快照、两次瞬时失败重试成功、不可重试不重试、重试耗尽失败后可人工回放。"],
        ["tests/test_water_balance.py", "9", "四场冻结事件闭合、初值归一化、零强迫保持、纯蒸发退水、极端暴雨/干旱有界守恒、不透水面积产流记账；完美/常数序列指标边界。"],
        ["tests/test_deploy_assets.py", "4", "依赖锁定、Dockerfile 入口与资产、非 root、Compose 服务/卷/健康/回环。"],
    ], [4.15, 1.05, 11.0], font_size=8.0)
    rich_body(doc, "覆盖口径。", "coverage run --branch --source=src 总计 2893 statements、406 missed、732 branches、155 partial，合计 83%。observability.py 93%、forecast_worker.py 73%、forecasting.py 84%、model_service.py 89%；src/xaj/model.py 64% 因一期内核保留大量未走分支。覆盖只统计 pytest 进程内代码，模型服务子进程、无头 Edge 与 HTTP 冒烟的活动不并入该百分比；真实端到端由第 6.5 节独立取证。")

    heading2(doc, "6.3 数值回归与质量门禁")
    body(doc, "tests/regression.py 使用冻结资料与 calib-2023A 实跑模型服务同源内核。门禁为逐事件 fail if reference_dc − current_dc > 0.01；最终 passed=true。参考 DC 是修复前一期口径，仍原样保存在基线中；当前 DC 是最终内核实算值。")
    caption(doc, "表 6-3  四场冻结事件最终回归（全精度由 regression.json 给出，此处仅展示）")
    make_table(doc, ["事件 / 角色", "当前 DC", "参考 DC", "参考−当前", "当前 RMSE (m³/s)", "门禁"], [
        ["event1 / 率定 1", "0.99973309", "0.99973805", "4.9589×10⁻⁶", "1.227", "PASS"],
        ["event2 / 率定 2", "0.99838818", "0.99838771", "−4.7615×10⁻⁷", "9.158", "PASS"],
        ["event3 / 率定 3", "0.99971539", "0.99973017", "1.4779×10⁻⁵", "3.094", "PASS"],
        ["event4 / 独立检验", "0.99906088", "0.99905639", "−4.4896×10⁻⁶", "3.488", "PASS"],
    ], [3.25, 2.25, 2.25, 2.45, 3.75, 2.25], font_size=8.3)
    source_note(doc, "来源：_evidence/2026-12-30/logs/regression.json 与 regression.log（12/30 冻结代码实跑）。event4 是一期独立检验事件，未参与调参；四场都是虚拟历史资料复现，不构成真实未知洪水泛化或在线预报精度承诺。")
    body(doc, "保守性补充测试而非新的精度声明：四场事件逐时段水量闭合，定常零雨/零蒸保持状态、纯蒸发只消耗蓄水、持续极端暴雨与长期干旱保持有限有界且不造水、RIM 不透水面积产流从蓄水扣减而非凭空生成。初值若高于容量，内核按既有产品口径归一化并在测试中显式固定，不把它伪装成自然闭合。")

    heading2(doc, "6.4 契约、静态检查与缺陷闭环")
    caption(doc, "表 6-4  最终静态门禁")
    make_table(doc, ["检查", "实际结果", "证据文件"], [
        ["ruff 静态分析", "`ruff check .` → All checks passed!（exit 0）。规则集 E4/E7/E9/F；清理 18 处未用导入/未用变量等告警，仅 src/xaj/model.py 的 F841 因冻结历史内核按 ruff.toml 逐文件保留说明。", "最终本地执行记录；_probe 不入库。"],
        ["OpenAPI 轻量契约", "operations=29、app_writes=10、schemas=61、refs=226；OK。校验路径/模式引用/错误信封/角色与信任边界；不等于渗透测试。", "_evidence/2026-12-30/logs/contract-validation.log"],
        ["全量 pytest", "73 passed, 35 subtests passed in 39.47s。", "_evidence/2026-12-30/logs/pytest-full.log"],
        ["覆盖率", "src 总计 83%（2893 stmts / 406 miss / 155 partial branches）；进程内口径。", "_evidence/2026-12-30/logs/coverage-report.txt"],
        ["黄金回归", "四场全部 PASS，passed=true。", "_evidence/2026-12-30/logs/regression.log、regression.json"],
        ["CI 配置", ".github/workflows/ci.yml 更新为 Linux/Python 3.14：安装依赖→回归→pytest/coverage→Ruff→契约→报告核验→Redocly；只是仓库配置，未在远端 GitHub Actions 实际运行。", "仓库工作流文件；本机复跑见其余各行。"],
    ], [2.45, 10.0, 3.75], font_size=7.9)
    body(doc, "本轮缺陷闭环以证据为导向：① 由新增水量审计发现旧内核流量过程与末端蓄水不完全闭合，修复 RIM 记账并以四场回归确认变化受门限约束；② 初期新增回归只更新 DC 断言，最终全量运行暴露 test_day27 的 RMSE/QG 旧期望不一致，按修复后实算全精度同步测试，不改黄金输入或参考指标；③ 静态扫描清理 18 处未用导入/变量等告警，并将冻结内核中不能删除的 F841 写入 ruff.toml 例外说明；④ 最终全量 pytest 重跑通过。所有修复均有对应测试复跑，不以删断言换取绿色。")

    heading2(doc, "6.5 真实 HTTP 与浏览器验收")
    rich_body(doc, "真实双进程 HTTP。", "scripts/smoke_day28.py 在一次性工作目录启动两个独立 uvicorn 进程，按真实 HTTP 完成四角色登录、两参数集切换/回滚、起报成功、forecaster 签发 403、chief 退回终态、重新起报、chief 签发、回放新草案、更正签发、inspector 确认缺测 P1 告警、admin 读监控/全链审计、通知落盘。12/30 实跑 pass=true，耗时 6.871 s；产品首版 prd_5ec5541a39a2434f、更正 prd_bba5374863274f35；回放预报 40 个过程点与指标逐项一致；预期 10 类审计动作可查。")
    bullet(doc, "GET /health：database、param_registry、model_service、notification_delivery、runtime、http_requests 全部 ok；快照时 http_requests total_requests=74（69×2xx、5×4xx）、avg≈21.979 ms、p95≈37.717 ms、max≈155.550 ms；通知 pending=0、delivered=7、failed=0。", bold_lead="依赖健康实测。")
    bullet(doc, "12/30 一次性工作目录落盘 access.jsonl 75 行，字段含 ts、level、logger、event、request_id、method、path、status、duration_ms；model-calls.jsonl 3 行均为 attempt=1、outcome=succeeded，模型请求 ID 形如 qhm-<forecast_id>。原始文本未出现演示内部令牌、Bearer 令牌或口令值；日志不记录敏感请求体。", bold_lead="结构化日志实测。")
    bullet(doc, "成功路径 3 次模型调用均首次成功；有限重试由 test_day29.py 的受控故障注入验证：先注入 MODEL_SERVICE_UNAVAILABLE 与 MODEL_JOB_TIMEOUT 两次可重试失败，再调用真实模型成功，attempt_count=3、三次模型请求 ID 分别为 qhm-<id>、-r2、-r3；不可重试的 MODEL_SERVICE_REJECTED 只调用一次；连续三次超时耗尽后进入 failed、attempt_count=3，随后人工回放成功。重试不是对真实第三方或跨机器网络分区的生产演练。", bold_lead="失败重试实测范围。")
    rich_body(doc, "真实无头 Edge UI。", "scripts/ui_smoke_day28.mjs 通过 Chrome DevTools Protocol 驱动实际页面，12/30 复跑 42 项断言全部通过、9 张 1440×1100 原始截图，pass=true，约 18.8 s；console error、未捕获 JS 异常、失败资源请求、非预期 4xx/5xx 均为 0。页面实际呈现管理员监控：业务日 3/3 成功、平均 111 ms、7 日滚动 DC 0.9997、缺测 0、到达率 —（分母为空）、通知 7 送达/0 待投/0 失败，并显示审计链；HTTP 与 UI 是两次独立运行，耗时等运行数字可以不同。")
    body(doc, "真实路径还覆盖：签发后首版产品为只读、回放只产生新草稿且不会自动发布、chief 对该草稿签发更正后原产品内容与哈希不变、告警确认不清洗原始观测、四类关键越权返回 403。上述权限与不可变性的细粒度边界由自动化集成测试与 HTTP 断言直接核验，浏览器断言只声称页面实际观察。完整原始结果见 _evidence/2026-12-30/http-e2e.json、ui-e2e.json 与 logs 目录。")

    heading2(doc, "6.6 验收结论与适用边界")
    body(doc, "本机交付验收结论为“通过，范围限定于已取证项”。通过的是：冻结源码的可导入/可启动性，自动化单元、集成、并发幂等、权限、故障恢复与数值水量测试，静态契约与回归门禁，以及原生 Windows 上真实 HTTP/浏览器黄金路径。12/28 的 Compose 镜像构建与容器内 HTTP 黄金路径是前一日证据；12/30 最终复跑的是静态部署契约和原生路线，没有声称最终增量已在容器重新构建验收。")
    body(doc, "不得外推的结论：没有远端 CI 绿灯、生产试运行或第三方审批；没有容量/压力/长时间浸泡、故障注入平台、跨浏览器矩阵、独立渗透测评、备份恢复演练或真实短信/邮件/webhook。系统为合成资料教学演示，高 DC 只表明冻结模型与四场历史资料一致。剩余差距、风险与责任接续见第 7 章。")


def _evidence_figure(doc, name: str, number: int, title: str, observation: str):
    path = ROOT / "_evidence" / "2026-12-30" / name
    add_figure(
        doc, path, 14.0, f"图 7-{number}  {title}",
        f"来源：12/30 无头 Edge 真实运行原始截图 {name}（1440×1100，未裁剪）；{observation}",
    )


def chapter7(doc):
    first = heading1(doc, "第7章 未完成工作与二期后续路线")
    first.paragraph_format.page_break_before = True
    callout(doc, "本章口径：先据实列出已经完成并被验证的能力，再说明尚未完成的工作与后续路线", [
        "截至 2026-12-30，二期计划内的本机业务纵切、可观测性收尾、自动化测试、文档与真实端到端取证已完成；本节不再保留“待后续工作补充”的骨架。",
        "尚未完成的是生产化与独立验收类工程，不代表前述已实现功能可以打折宣称。后续路线按风险优先给出接续门槛，不预留未经授权的排期承诺。",
    ])
    heading2(doc, "7.1 最终完成清单")
    caption(doc, "表 7-1  已实现并取得对应证据的工作")
    make_table(doc, ["工作束", "已完成内容", "对应证据"], [
        ["一期数值质量与回归", "水量平衡 RIM 记账修复；初值归一化显式为受测口径；指标边界单测；引擎 manifest 与最终逐事件期望更新；参考基线与参数不动；四场回归 PASS。", "tests/test_water_balance.py；logs/regression.json；data/golden/manifest.json。"],
        ["应用业务闭环", "四角色认证与 RBAC；方案创建/激活/停用/回滚与幂等；成功/失败/恢复；不可变快照与回放；chief 退回/签发/更正；原产品只读；告警确认；通知入箱/日志/重试；QC 隔离来报；日常监控与审计链。", "test_backend.py、test_day27.py、test_day28.py；http-e2e.json；9 张 UI 证据。"],
        ["可观测与健康", "访问日志与模型调用日志分文件 JSONL；request_id 贯通响应、日志和模型调用；敏感字段不落日志；/health 返回依赖、通知投递、运行快照与 HTTP 请求统计；/api/v1/monitoring/daily 保留业务统计。", "test_day29.py；logs/access.jsonl、model-calls.jsonl；http-e2e.json health。"],
        ["有限重试与恢复", "仅可重试模型调用失败按上限重试并记录 attempt_count；默认至多 3 次尝试、0.25/0.5 s 指数退避；不可重试立即失败；耗尽保留脱敏错误并可人工重新起报/回放；原 idempotency 与模型 request_id 约束兼容。", "test_day29.py 重试集成场景；测试中 attempt_count 增加、模型调用计数与最终状态断言。"],
        ["自动化与静态门禁", "12/30 在冻结代码上重跑：pytest 73 项/35 subtests 全过；src 分支覆盖 83%；ruff 通过；契约 PASS；四场回归 PASS；CI 工作流更新；requirements-dev 记录测试/检查工具版本。", "_evidence/2026-12-30/logs/ 与 gate-exit-codes.json。"],
        ["真实端到端验收", "12/30 冻结代码独立双进程 HTTP 黄金路径 pass=true；无头 Edge 42 项断言、9 张截图 pass=true；四角色、403、退回、签发、更正、回放一致性、告警确认、监控、审计、通知均有实测。", "http-e2e.json、ui-e2e.json、ui-*.png、logs/http-e2e.log、logs/ui-e2e.log。"],
        ["文档与证据", "README 与 SRS 终稿状态、运行手册、测试报告、ADR 0005、证据 README 与迁移/回滚/故障排查说明；报告 v2.0 补齐摘要、第 8 章与参考文献，全文统稿并渲染核验。", "README.md、docs/RUNBOOK.md、docs/测试报告.md、docs/SRS.md、docs/adr/0005-*.md、_evidence/2026-12-30/README.md、report/。"],
    ], [2.3, 9.85, 4.05], font_size=7.8)

    heading2(doc, "7.2 实测界面截图")
    body(doc, "以下九张图均由 scripts/ui_smoke_day28.mjs 在 2026-12-30 的本机真实无头 Edge 复跑中直接截取，保存于 _evidence/2026-12-30；页面由冻结静态资源与真实一次性双进程服务渲染，不是设计稿、模拟图或预录数据。UI 运行指定业务日 2026-12-27（一次性演示库），原始 JSON 的机器 UTC 日期为 12/27，任务日与证据目录为 12/30。截图中的耗时等运行数字属于该次 UI 运行，与 6.5 的 HTTP 运行不可混为同一次。")
    _evidence_figure(doc, "ui-monitoring.png", 1, "管理员日常监控（实测）", "展示业务日、预报成功率/平均耗时/滚动 DC、缺测、通知送达与待投递；到达率为空分母时显示 —。")
    _evidence_figure(doc, "ui-audit.png", 2, "管理员全链审计（实测）", "展示动作、操作者/角色、实体、理由、前后状态与链摘要；凭据不显示。")
    _evidence_figure(doc, "ui-product-issued.png", 3, "值班长首次签发产品（实测）", "展示只读产品、签发人/时间、内容摘要与来源预报、方案/参数/快照引用。")
    _evidence_figure(doc, "ui-product-corrected.png", 4, "值班长签发更正产品（实测）", "更正基于回放得到的新成功草稿追加，首版产品仍保留且不可变。")
    _evidence_figure(doc, "ui-alerts-acknowledged.png", 5, "巡检员确认告警（实测）", "展示 P1 缺测告警的确认备注、角色与时间；确认不删除告警、不改原始观测。")
    _evidence_figure(doc, "ui-replay-draft.png", 6, "回放生成新草稿（实测）", "回放只产生新的成功草稿，不自动签发；产品视图须经有权角色再次签发后才可用。")
    _evidence_figure(doc, "ui-forecast-detail-top.png", 7, "预报详情指标与过程线（实测）", "展示修复后最终的 DC、RMSE、KGE、洪峰/峰现/径流深误差与 40 时段过程线。")
    _evidence_figure(doc, "ui-forecast-detail.png", 8, "退回后的终态草稿（实测）", "退回为终态、不产生产品；页面不再提供该预报的签发入口，须重新起报。")
    _evidence_figure(doc, "ui-schemes.png", 9, "方案治理与版本切换（实测）", "管理员可查看冻结参数集/方案修订历史并激活或回滚；激活与回滚产生新修订而非覆盖旧版。")

    heading2(doc, "7.3 剩余风险、未验收项与后续路线")
    caption(doc, "表 7-2  后续工作清单、风险与进入下一阶段的门槛")
    make_table(doc, ["事项 / 风险", "当前事实与边界", "后续工作与验收门槛"], [
        ["远端 CI 与可重复构建", "ci.yml 已更新并在本机手工复跑同等门禁；GitHub Actions 未实际执行，Linux/Python 3.14 的云端结果未知。", "推送受控远端后取得 Ubuntu/Python 3.14 绿灯与缓存策略；失败可复现定位。远端未配置前 README 不标 CI passing 徽章。"],
        ["容器与最终增量回归", "12/28 曾在 Windows Docker Desktop/WSL2 真跑 Compose 两服务 healthy、非 root/只读与 HTTP 黄金路径；12/29–12/30 的源码增量未重新构建容器实跑。", "在目标容器引擎重建最终镜像，重跑健康、HTTP 与必要的 UI 冒烟、日志落盘权限和卷重启持久性；记录最终 digest/版本。"],
        ["可观测性生产化", "本地 JSONL 日志、请求指标与 health 足够本机排障；没有集中采集、轮转/保留策略、磁盘配额、告警规则、分布式追踪或外部 uptime 监控。", "定义日志保留与脱敏审计、采集/轮转/告警阈值和值班响应；演练日志盘满与依赖超时的检测、降级与恢复。"],
        ["备份、恢复与数据耐久", "SQLite WAL 与业务导出可用；未做正式备份恢复演练、RPO/RTO 或灾难切换；单机磁盘故障会造成数据丢失。", "对两库制定在线/停机一致的备份、校验、加密与异机恢复 SOP；实际演练恢复并核对审计链、产品哈希及模型队列。"],
        ["容量、并发与高可用", "单实例 App 进程内 worker + 单模型服务 + 本地 SQLite；唤醒信号与巡检线程不跨实例，不能靠 --scale 扩容；本机测试不是压测。", "明确并发/吞吐 SLO 与数据量级，做长时间稳定性、慢模型、队列堆积、锁竞争和故障恢复测试；需要 HA 时再演进外部队列/Postgres/对象存储等架构并留存迁移设计。"],
        ["重试与外部副作用", "重试仅针对可重试模型调用错误，默认有限指数退避；未做真实网络分区、进程被杀恰逢提交等混沌演练；不能声称 exactly-once。", "基于幂等键、持久状态与 attempt_count 做故障注入；核对外部 webhook 等副作用去重与死信策略；明确告警与人工处置。"],
        ["真实 webhook 与通知", "本地 JSONL 真实送达 7 条；HTTP webhook 仅代码/故障测试，没有真实第三方沙箱凭据、TLS/重定向/超时/限流联调。", "接入组织认可的沙箱或测试端点，验证签名、重试、重复抑制、失败告警与脱敏；生产凭据走密钥管理不落日志。"],
        ["模型泛化与资料治理", "仅一期合成四场历史资料（率定 3、检验 1），event4 峰现时差 6 h；修复后 DC 高只是历史复现；未新增实测洪水或重率定。", "获取经质控的真实长序列，独立分场率定/检验，报告 NSE/KGE/洪峰/峰现与不确定性；任何参数或算法变更走版本、仅用率定期重率定，检验集不参与调参。"],
        ["安全、可用性与独立验收", "有 RBAC、会话、内部令牌、SQLite 外键与触发器、统一错误信封；未做渗透/依赖供应链/容器运行时审计与完整无障碍、跨浏览器、独立第三方评审。", "威胁建模与渗透测试、依赖与镜像漏洞扫描、密钥轮换、审计留存与最小权限复核；组织独立用户验收/评审并记录签字，不以自验替代。"],
    ], [2.55, 6.05, 7.6], font_size=7.6)
    caption(doc, "表 7-3  建议路线（按接续优先级，不承诺未授权日期）")
    make_table(doc, ["阶段", "建议目标", "退出条件"], [
        ["近期 · 交付固化", "以 v2.0-final 冻结交付并完成本地备份；在可用的远端/受控 Linux 环境复跑质量门禁与最终容器构建；完成一次备份恢复与故障注入演练。", "可重现绿灯、最终镜像与恢复记录齐备；缺陷有单号/回归测试。"],
        ["中期 · 生产前加固", "根据使用规模选择持久队列/集中数据库/对象存储；接入集中日志指标与告警、密钥管理、真实通知沙箱；完成容量基线与安全测试。", "达到约定的并发与恢复目标；高优先级风险关闭或获批接受；运维值班可执行。"],
        ["数值演进", "扩充同步实测雨量/蒸发/流量资料并强化质控；仅用率定期做版本化重率定，在独立检验期评估。", "新增资料有来源、授权与指纹；新参数集独立审批，event1–4 原基线作为历史版本继续可回放。"],
    ], [2.3, 7.25, 6.65], font_size=7.9)
    body(doc, "责任接续：下一责任应首先阅读本报告第 6 章、docs/RUNBOOK.md、docs/测试报告.md 与 _evidence/2026-12-30/README.md，复跑质量门禁并核对原始 JSON；任何对报告的更新须附新证据与新版本记录，不以口头演示替代日志、结果文件或测试。未完成事项已被显式列出，不应在缺少新证据时改写为“已完成”。")


def chapter8(doc):
    first = heading1(doc, "第8章 总结与反思")
    first.paragraph_format.page_break_before = True
    heading2(doc, "8.1 完成情况对照 M1–M5")
    body(doc, "对照 M1–M5，本期把冻结算法接入独立模型服务，实现受控入库与质控告警、异步起报、指标与过程线、方案版本治理、不可变快照、签发更正、回放和全链审计，形成可复算的本机闭环。结论仅基于合成四场资料与本机自验，不等同生产上线或独立验收。")
    heading2(doc, "8.2 协作方式与问题闭环")
    body(doc, "协作以 OpenAPI、SRS 与事务语义为共同契约，按权限交互、领域存储、模型服务、质量运维分束集成，并用真实 HTTP/UI 与统一数字底稿对账。RIM 记账残差经守恒修复和回归关闭；旧测试期望随修复口径校准，不改冻结基线；文档数字以实跑证据统一。")
    heading2(doc, "8.3 不足、展望与结论")
    body(doc, "不足在于只验证单机、合成资料与本地通知，最终容器实跑、远端 CI、备份恢复与故障注入演练、独立评审尚未完成。后续先固化 v2.0-final 基线，再加强集中日志、持久队列、安全与容量测试；O1 实时状态校正、O2 超警自动判别推送、O3 集合预报、O4 更完整工作台列为未来方向，以新证据驱动演进。")
    body(doc, "综上，二期已从科研脚本形成可操作、可复算、可追溯的业务闭环；守住证据边界，它是后续生产化演进的可靠基线。")


def references(doc):
    first = heading1(doc, "参考文献")
    first.paragraph_format.page_break_before = True
    body(doc, "以下课程讲义、教学数据与项目文档为报告提供概念、方法及事实依据；新安江模型经典著作用于流域水文模拟原理的溯源。正文各表、图中使用的项目证据均在脚注中标注具体目录或文件。", after=14)
    entries = [
        "河海大学《软件工程》课程组. 领域软件工程：第1讲 流域水文学基础与水文数据[Z]. 2026.",
        "河海大学《软件工程》课程组. 领域软件工程：第2讲 新安江模型[Z]. 2026.",
        "河海大学《软件工程》课程组. 领域软件工程：第3讲 数字孪生流域[Z]. 2026.",
        "河海大学《软件工程》课程组. 领域软件工程：第4讲 模型系统落地[Z]. 2026.",
        "河海大学《软件工程》课程组. 青河流域洪水预报数据包（教学用虚拟数据·学生版）[DS]. 2026.",
        "Qinghe Phase 2 Workpack. 青河流域洪水预报系统（二期）README[Z]. 2026-12-30.",
        "赵人俊. 流域水文模拟：新安江模型与陕北模型[M]. 北京：水利电力出版社，1984.",
    ]
    for i, entry in enumerate(entries, 1):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.82)
        p.paragraph_format.first_line_indent = Cm(-0.82)
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_after = Pt(10)
        add_run(p, f"[{i}]  ", size=10.5, bold=True, color=TEAL)
        add_run(p, entry, size=10.5, color=INK)


def chapter5(doc):
    first = heading1(doc, "第5章 系统架构与关键时序")
    first.paragraph_format.page_break_before = True
    callout(doc, "阶段口径：本章保留 v0.3（2026-12-27）快照", [
        "本章描述 12/27 的最小纵切；其后 12/28 已落地产品签发/更正、告警确认、通知、监控、审计工作台与容器配置，12/29 又补齐数值质量修复、有限重试、结构化访问/模型调用日志和 /health 依赖健康。最终状态见第 6–7 章，12/28 容器与黄金路径证据见 _evidence/2026-12-26 和 _evidence/2026-12-28。",
    ], fill=PALE_GOLD, accent=GOLD, title_color="7A5713")
    body(doc, "本章报告 2026-12-27 的真实落地架构，而不是把 docs/architecture.md 的目标拓扑改写成完成态。整体延续“应用模块化单体 + 独立模型服务”的方向，但当前交付是一个 App 进程加一个模型进程、两个本地 SQLite 文件的最小纵切：它已经能通过浏览器完成方案治理、起报、查看过程线与指标、导出和回放，尚不具备容器编排、独立消息队列、调度器与产品签发。")

    heading2(doc, "5.1 从目标分层到已落地纵切")
    body(doc, "目标设计中的展示、接口、服务、数据与接入五层仍是对未来演进的约束。12/27 的实现把这些职责放在可审查的 Python 模块与一个零依赖静态页面内：浏览器只通过 HTTP/JSON 调用 App；App 独占应用库；模型服务独占模型运行库，只通过带内部令牌的 HTTP 被 App 的后台执行线程调用。没有服务直接读写对方数据库，也没有把模型算法复制到接口函数中。")
    bullet(doc, "浏览器只负责输入采集、轮询与呈现，不连接数据库、不读取模型文件，也不接受用户直接传入 16 个参数值；页面把方案与事件标识发给 App，由服务端权威解析。", bold_lead="展示边界：")
    bullet(doc, "App 进程内由 api.py 承担认证、请求校验与路由，governance.py 承担方案治理与审计，forecasting.py 承担快照、任务与记录，forecast_worker.py 在进程内后台线程执行异步任务；FastAPI 生命周期启动和停止该线程。", bold_lead="应用边界：")
    bullet(doc, "模型服务是独立 FastAPI 应用，持有 model sqlite 作业队列，校验内部令牌与版本引用后由同进程 asyncio 队列执行一期 XAJ 内核；App 只拿到逐时段过程和末状态，不共享业务库。", bold_lead="模型边界：")
    bullet(doc, "现阶段没有反向代理、容器、外部消息中间件、独立调度器或冗余副本；ForecastWorker 的唤醒队列虽持久化 queued 任务，但进程内唤醒信号不跨进程投递，因此 App 应按单实例运行，可靠性口径不能冒充水平扩展方案。", bold_lead="没有做什么：")

    heading2(doc, "5.2 部署单元、模块职责与存储")
    caption(doc, "表 5-1  12/27 实际模块与职责")
    make_table(doc, ["位置 / 模块", "实际职责", "关键实现与边界"], [
        ["web/index.html、app.js、style.css", "零构建原生工作台", "sessionStorage 保存登录令牌；角色提示；方案管理、预报工作台、状态筛选与轮询；无外部 JS/CDN；原生 SVG 绘制模拟/实测过程线和顶部倒挂雨量柱；四张验收截图为浏览器真实渲染。"],
        ["src/qinghe/api.py", "App 入口、认证与接口", "FastAPI；四角色守卫；登录/me/登出、事件/参数/告警读接口、方案与预报、审计、导出；Lifespan 启动 worker 并托管 /ui/ 静态资源。"],
        ["src/qinghe/governance.py", "方案领域命令与留痕", "创建 draft、激活/停用/回滚；BEGIN IMMEDIATE；revision 快照；append_audit 哈希链；幂等缓存读取与保存。"],
        ["src/qinghe/forecasting.py", "预报用例与结果管理", "从已接受批次构造 event 或 window 输入快照；请求校验；queued/running/succeeded/failed 状态迁移；过程点与指标落库；详情、列表、CSV/JSON 导出与回放。"],
        ["src/qinghe/forecast_worker.py、model_service.py", "两进程异步协同", "App 线程以冻结引用提交并轮询；模型服务校验 X-Internal-Token 与版本引用，将校验后的参数交给 XAJ 内核；模型库只由模型服务访问。"],
        ["src/qinghe/storage.py、security.py、timeutil.py", "持久化、会话与时间", "SQLite 建表/触发器；密码 PBKDF2 派生与会话令牌哈希；Asia/Shanghai 业务时间与带偏移存储；环境配置由 settings.py 读取。"],
    ], [3.35, 3.25, 9.6], font_size=8.1)
    arch = ASSETS / "fig5-1-actual-architecture-phase27.png"
    if arch.exists():
        add_figure(doc, arch, 16.2, "图 5-1  12/27 实际落地架构与两库隔离", "来源：tools/generate_phase27_diagrams.py 生成；依据 src/qinghe/*.py 与真实 HTTP/UI 冒烟。目标五层图仍见 docs/architecture.md，二者不可混用。")

    heading2(doc, "5.3 起报主流程与异步执行时序")
    body(doc, "主流程以“预报员选择事件与当前活动方案，一键起报”为起点，以浏览器看到 7 项精度指标、模拟与实测过程线及 40 行过程点表为成功终点。时序上最关键的设计是把请求受理与模型计算解耦：POST /api/v1/forecasts 只做同步校验、冻结输入并持久化 queued 任务，随后立即返回 202；实际计算由 ForecastWorker 在后台推进，界面通过查询记录获知成功或失败。")
    seq = ASSETS / "fig5-2-forecast-sequence-phase27.png"
    if seq.exists():
        add_figure(doc, seq, 16.0, "图 5-2  起报主流程实际时序（成功路径）", "来源：tools/generate_phase27_diagrams.py；依据 forecast_worker.py、forecasting.py 与 _evidence/2026-12-27/ui-e2e.json 的真实浏览器运行。")
    bullet(doc, "角色与输入校验：只有激活的 forecaster 能创建预报；请求只含事件与方案标识等必要信息。服务端要求方案存在且为 active，按方案冻结的模型/参数版本解析输入，客户端不能直接灌入参数值或任意状态数组。", bold_lead="提交阶段：")
    bullet(doc, "App 从已接受的资料批读取序列，规范化为带时间戳的输入载荷并计算摘要，写入 input_snapshots；forecasts 同时保存 scheme_id 与 scheme_revision、snapshot_id、冻结的模型/参数引用及哈希，并追加 FORECAST_REQUESTED 审计。历史演算取完整场次；运行态窗口按已到达前缀构造，不泄露未来时段。之后即便方案被停用或切换，旧任务仍只使用其冻结引用。", bold_lead="冻结与排队：")
    bullet(doc, "worker 被唤醒后原子领取任务并置 running；ForecastWorker 以 httpx 向模型服务发内部请求，X-Internal-Token 防止匿名调用。模型服务校验输入长度、参数引用与作业幂等后返回 job；worker 轮询作业状态直至成功、失败或超时。", bold_lead="模型执行：")
    bullet(doc, "对成功结果，服务端核对状态、40 个时段及所有模拟/通量值有限非负、末状态完整，再在一个事务写入 forecast_points、forecast_metrics，更新 forecasts 为 succeeded 并追加 FORECAST_SUCCEEDED。任何超时、断连、拒绝、非法响应或异常都会落为 failed，只保存脱敏错误码与说明，不保留半截点集；应用重启时把遗留 running 标记失败，避免永久运行态。", bold_lead="结果落库与失败：")
    bullet(doc, "详情返回方案与修订号、参数集/模型版本及哈希、输入快照标识与摘要、任务时间/尝试次数/耗时、审计标识、7 项指标和逐时段点。指标包括确定性系数 DC、均方根误差 RMSE、Kling–Gupta 效率 KGE、洪峰流量误差、峰现时间误差、径流深误差（实测、模拟及误差）等；无实测或未来时段不具备计算条件时按契约返回 null 与原因，不用 0 伪造。", bold_lead="结果读取：")
    body(doc, "真实联调用一场历史洪水展示链路，而不是宣称新的精度结论：浏览器实测的 12/27 回放任务显示 DC 0.9997、RMSE 1.215 m³/s、KGE 0.9958、洪峰流量误差 -1.40%、峰现时间误差 +0.0 h、径流深误差 -0.42%，过程线为 40 个时段。它们是一期模型在该历史事件上的复现，说明输入、冻结版本、模型调用、计量与绘图贯通，不构成对任意洪水的泛化保证，也没有重新率定参数。")

    heading2(doc, "5.4 方案治理、幂等与审计事务")
    body(doc, "方案管理是管理员职责，其余已认证角色可读；预报员不能越权登记或切换方案。新建方案只能以 draft 写入，模型固定为已登记的 xaj/1.0.0，参数据 calib-2023A/1.0.0 等已登记版本显式引用；方案名称、流域、版本引用与调度模式由服务端校验，不接受的字段被严格拒绝。")
    bullet(doc, "激活只接受 draft；停用只接受 active；回滚只接受曾经激活过、当前 inactive 的方案。激活或回滚时若已有活动方案，同一事务把旧方案置 inactive、revision+1、记录停用时间，并给新活动方案 revision+1；每次变化都向 scheme_revisions 追加完整快照，审计记录注明前活动方案与修订变化。回滚是再激活历史的同一方案，不是复制参数或覆盖 old 结果。", bold_lead="状态迁移：")
    bullet(doc, "管理员可带 Idempotency-Key 调用创建或迁移。第一个成功事务连同响应摘要一起保存；相同用户、范围、键、载荷的重试直接重放原响应，异载荷同键返回 409 IDEMPOTENCY_KEY_REUSED。两个并发激活请求由 BEGIN IMMEDIATE 串行化，并在数据库唯一部分索引兜底，最终仍至多一个 active；失败方按当前状态得到冲突而不是产生第二个活动方案。", bold_lead="幂等与并发：")
    bullet(doc, "审计日志只有管理员可查询，可按动作、实体、操作者等条件过滤。每条审计与触发它的方案/预报事务原子提交，包含 actor、action、entity、from/to、reason、details、request_id 及前后哈希。一次真实 HTTP 冒烟已覆盖方案登记、激活、切换、回滚，预报请求、成功与回放的成功路径及审计查询；全链校验由 governance.verify_audit_chain 对数据库重算。", bold_lead="审计与管理：")
    body(doc, "这套事务口径证明了本阶段列出的方案与起报写路径；它没有证明未实现的签发、更正、告警确认与外部消息投递。SQLite 的单写者特性与单实例 worker 是当前边界，不能把本机并发用例外推为高可用或大规模并发容量结论。")

    heading2(doc, "5.5 回放、导出与最小工作台联动")
    bullet(doc, "回放只允许对已有预报创建新任务。新 forecast 的 replay_of_forecast_id 指向源预报，冻结同一输入快照与方案修订，仍走 queued → worker → succeeded 并在审计记 FORECAST_REPLAYED；源记录不变、不被覆盖。真实 UI 运行中原始预报与回放各为一条 succeeded 记录，列表可筛选且回放详情明确标出“回放来源预报”，同时不再对回放记录开放二次回放。", bold_lead="快照回放：")
    bullet(doc, "详情支持 JSON 与带 BOM 的 CSV 导出，导出行与详情过程点一致（实测 40 个时段、表头含时段、雨量、蒸发、模拟/实测流量及分项通量）。浏览器实际下载文件 7570 字节、41 行；CSV 只是已存事实的展现，不重新计算，也不改写预报。", bold_lead="导出一致性：")
    bullet(doc, "登录后按角色展示入口：管理员默认进入方案管理，可看方案列表、创建、激活/切换、停用与回滚；预报员见起报表单与记录列表，按状态筛选、打开详情、导出与回放；无权限角色看到明确禁用提示。工作台一次真实浏览器运行通过 30 项断言，控制台、页面与网络错误均为 0，产出四张截图和一份 CSV 证据。", bold_lead="界面：")
    bullet(doc, "过程图使用原生 SVG 双轴图：上图顶部倒挂雨量柱，下图模拟流量实线与实测虚线、时间刻度与图例；下方为可展开到 40 时段的明细表。所有画面由当前登录会话实时调用后端结果生成，不是静态样机图；截图保存在 _evidence/2026-12-27/。", bold_lead="过程线：")

    heading2(doc, "5.6 契约一致性与验证边界")
    body(doc, "openapi.yaml 是接口契约，tools/validate_contract.py 对路径、模式引用、错误信封与角色口径做结构校验。12/27 的实现只挂载本阶段范围的路由：认证、既有查询、方案治理、起报/列表/详情/回放/导出、审计与健康检查；目标契约中的签发、更正、告警确认、调度等操作继续保留为后续要求。契约文件通过结构校验不等于每个目标操作都有实现；本章列出的流程以已挂载路由和真实响应为准。")
    caption(doc, "表 5-2  12/27 阶段已取得的验证证据（仅限所列范围）")
    make_table(doc, ["验证层次", "手段与覆盖", "结果与边界"], [
        ["领域与数据库", "tests/test_day27.py：方案创建幂等与权限、生命周期/修订、并发激活单活动、审计查询与哈希链、历史起报结果/CSV/幂等/回放、运行态窗口前缀与全长、仅活动方案可起报与快照冻结、模型不可用不落半截结果、running 中断恢复为 failed", "9 个测试方法通过；真实 SQLite 临时库与条件隔离，证明列出的规则，不等同于压力/安全认证。"],
        ["真实 HTTP 联调", "scripts/smoke_day27.py 启动独立 App 与模型服务子进程，经真实 TCP 端口完成登录、方案注册/切换/回滚、起报轮询、详情、导出、回放、审计与健康检查", "HTTP 冒烟通过，输出保存为 JSON/日志；不依赖 TestClient 伪传输。未做公网代理或容器网络。"],
        ["浏览器 UI", "scripts/ui_smoke_day27.mjs 以无头 Edge + CDP 驱动真实界面与真实后端：管理员操作方案，预报员起报、轮询、看指标/过程线/点表、筛选、下载 CSV、快照回放", "30 项断言通过，截图 4 张与 CSV 实件归档；单机真实运行一次，不是跨浏览器兼容性矩阵。"],
        ["既有基线与契约", "一期回归门禁与二期引擎单测、OpenAPI 结构校验、报告分页核对", "沿用并重新运行，结果归档于当日证据目录；未在远端 GitHub Actions 实际运行。"],
    ], [2.5, 7.9, 5.8], font_size=8.25)
    body(doc, "综上，12/27 的真实成果是一条可操作、可复算、可追溯的最小业务纵切：管理员能够版本化地治理方案并回滚，预报员能对历史事件起报并看到经过校核的指标与过程线，记录可查询、导出、回放，关键动作在同一数据库事务留痕。它还不是完整业务闭环：值班长签发/预报退回/更正、巡检处置、告警通知、调度器、容器化部署与备份恢复演练仍属 12/28 及以后；第 6–7 章据实留待后续工作补充。")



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
    abstract_page(doc)
    preface(doc)
    toc(doc, page_map)
    chapter1(doc)
    chapter2(doc, ASSETS)
    chapter3(doc)
    chapter4(doc)
    chapter5(doc)
    chapter6(doc)
    chapter7(doc)
    chapter8(doc)
    references(doc)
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

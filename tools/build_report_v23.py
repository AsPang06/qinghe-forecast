#!/usr/bin/env python3
"""Build the v2.3 result-oriented Phase-2 summary report.

The report presents the delivered system, its verified outcomes and its
application boundary in a single coherent narrative.  Versioned evidence and
change history remain accessible through the repository and the evidence
index; they are not used as the organizing structure of the report body.

Visible report text uses release/phase labels, never calendar dates.  Page
numbers for the clickable table of contents are supplied by ``page-map.json``
after rendering and inspection of the PDF.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from report_common import (
    ABSTRACT_KEYWORDS,
    ASSETS,
    DEEP,
    FONT,
    GOLD,
    GRID,
    INK,
    MUTED,
    PALE_GOLD,
    REPORT,
    TEAL,
    add_figure,
    add_internal_link,
    add_page_field,
    add_pageref_field,
    add_run,
    body,
    bullet,
    callout,
    caption,
    heading1,
    heading2,
    make_table,
    para_border,
    rgb,
    source_note,
)

TITLE = "青河流域洪水预报系统（二期）总结报告"
VERSION = "v2.3"
EDITION = "成果定稿版"
DOCX = REPORT / f"青河流域洪水预报系统（二期）总结报告_{VERSION}.docx"
PDF = REPORT / f"青河流域洪水预报系统（二期）总结报告_{VERSION}.pdf"
MAP_FILE = REPORT / "build" / "v23-pages-actual.json"
FIG_CALIBRATION = ASSETS / "fig2-1-phase1-calibration-v23.png"
FIG_VALIDATION = ASSETS / "fig2-2-phase1-validation-v23.png"

ABSTRACT_TEXT = (
    "青河流域洪水预报系统（二期）在一期已验证的三水源新安江模型基础上，建成覆盖资料接入、方案治理、预报计算、"
    "复核签发、通知投递与审计追溯的洪水预报业务系统。系统服务管理员、预报员、值班长和巡检员四类角色，"
    "以不可变输入快照、版本化方案与参数、异步模型计算和全链审计保障预报过程可追溯、结果可回放、责任可界定。"
    "二期在不改变冻结资料和十六个模型参数的前提下改进不透水面积蓄水记账，四场历史洪水回归全部通过；"
    "并交付自动调度、排队任务初态校正、失败阻断与终态通知、未使用方案受控删除以及日常工作台。"
)
ABSTRACT_RESULT = (
    "验证结果表明：八十二项自动化测试与四十三项子测试全部通过，语句与分支综合覆盖率百分之八十四，"
    "静态检查、接口契约、四场数值回归、文档与报告结构检查通过；双进程真实 HTTP、无头浏览器黄金路径、"
    "隔离备份恢复和本地 Docker 容器验证均达到预期。"
)
ABSTRACT_BOUNDARY = (
    "结论适用于当前版本、单机 SQLite 部署与合成历史资料。新增调度、初态校正和删除控件由后端集成与真实 HTTP 路径验证，"
    "现有浏览器黄金路径覆盖基础工作台；系统不等同于经过容量、长稳或安全认证的生产高可用平台。"
)

TOC_ENTRIES = [
    ("abstract", "摘要", 0),
    ("preface", "报告说明", 0),
    ("ch1", "第1章 项目背景与成果总览", 0),
    ("s11", "1.1 从数值模型到预报业务", 1),
    ("s12", "1.2 总体目标与设计原则", 1),
    ("s13", "1.3 交付成果总览", 1),
    ("ch2", "第2章 数值基础与精度验证", 0),
    ("s21", "2.1 模型基础与冻结资料", 1),
    ("s22", "2.2 率定与独立检验", 1),
    ("s23", "2.3 水量平衡改进", 1),
    ("s24", "2.4 二期回归验证", 1),
    ("ch3", "第3章 需求规格与验收基线", 0),
    ("s31", "3.1 范围、角色与权限边界", 1),
    ("s32", "3.2 功能需求与验收口径", 1),
    ("s33", "3.3 业务时间线", 1),
    ("s34", "3.4 非功能需求", 1),
    ("s35", "3.5 验收追溯与基线治理", 1),
    ("ch4", "第4章 领域模型与数据设计", 0),
    ("s41", "4.1 统一语言与边界", 1),
    ("s42", "4.2 核心实体与约束", 1),
    ("s43", "4.3 关系、基数与业务不变式", 1),
    ("s44", "4.4 物理数据模型与约束落地", 1),
    ("s45", "4.5 状态机与事务一致性", 1),
    ("ch5", "第5章 系统架构与运行机制", 0),
    ("s51", "5.1 分层架构与职责", 1),
    ("s52", "5.2 部署单元、模块与存储", 1),
    ("s53", "5.3 预报主流程与异步执行", 1),
    ("s54", "5.4 自动调度、初态校正与通知", 1),
    ("s55", "5.5 回放、导出与备份恢复", 1),
    ("s56", "5.6 契约与可信边界", 1),
    ("ch6", "第6章 交付成果与验证结果", 0),
    ("s61", "6.1 自动化测试与覆盖", 1),
    ("s62", "6.2 数值回归与静态门禁", 1),
    ("s63", "6.3 真实HTTP、浏览器与容器验证", 1),
    ("s64", "6.4 验收结论与适用边界", 1),
    ("ch7", "第7章 课程要求对照与后续路线", 0),
    ("s71", "7.1 M1–M5 必做完成情况", 1),
    ("s72", "7.2 O1–O4 选做对照", 1),
    ("s73", "7.3 未覆盖项、风险与后续路线", 1),
    ("ch8", "第8章 总结", 0),
    ("s81", "8.1 主要成果", 1),
    ("s82", "8.2 不足与展望", 1),
    ("s83", "8.3 结论", 1),
    ("refs", "参考文献", 0),
]

_BM_ID = 100


def H1(doc, key, text):
    global _BM_ID
    _BM_ID += 1
    return heading1(doc, text, bookmark="rpt_" + key, bookmark_id=_BM_ID)


def H2(doc, key, text):
    global _BM_ID
    _BM_ID += 1
    return heading2(doc, text, bookmark="rpt_" + key, bookmark_id=_BM_ID)


def cap(doc, text):
    return caption(doc, text, style="Caption")


def formula(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(5)
    add_run(p, text, size=10, bold=True, color=DEEP)
    return p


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
        ("Heading 1", 18.5, DEEP, 4, 13),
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
    try:
        cap_style = styles["Caption"]
    except KeyError:
        cap_style = styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
    cap_style.base_style = normal
    cap_style.font.name = FONT
    cap_style.font.size = Pt(9.2)
    cap_style.font.bold = True
    cap_style.font.italic = False
    cap_style.font.color.rgb = rgb(TEAL)
    crpr = cap_style.element.get_or_add_rPr()
    crfonts = crpr.rFonts
    if crfonts is None:
        crfonts = OxmlElement("w:rFonts")
        crpr.insert(0, crfonts)
    for attr in ("w:eastAsia", "w:ascii", "w:hAnsi"):
        crfonts.set(qn(attr), FONT)
    cap_style.paragraph_format.keep_with_next = True
    cap_style.paragraph_format.line_spacing = 1.22
    cap_style.paragraph_format.space_before = Pt(6)
    cap_style.paragraph_format.space_after = Pt(4)
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_run(header, "青河流域洪水预报系统（二期）  /  总结报告（v2.3 成果定稿版）", size=8, color=MUTED)
    para_border(header, "bottom", GRID, "4", "4")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_run(footer, f"{EDITION} · {VERSION}    ·    ", size=8.5, color=MUTED)
    add_page_field(footer)
    para_border(footer, "top", GRID, "4", "4")
    pg = OxmlElement("w:pgNumType")
    pg.set(qn("w:start"), "0")
    section._sectPr.append(pg)
    now = datetime.now().replace(microsecond=0)
    props = doc.core_properties
    props.title = TITLE + "（v2.3 成果定稿版）"
    props.subject = "二期系统交付成果、验证结果与适用范围"
    props.author = "青河流域洪水预报系统二期项目组"
    props.last_modified_by = "青河流域洪水预报系统二期项目组"
    props.keywords = "新安江模型; 洪水预报; 水量平衡; 可追溯预报; 自动调度; 初态校正; OpenAPI; 回归验证"
    props.comments = "v2.3 成果定稿版：按成果与能力逻辑组织正文，验证数据对应当前版本。"
    props.category = "项目总结报告"
    props.revision = 3
    props.created = now
    props.modified = now
    return doc


def cover(doc):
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
    add_run(p, f"{EDITION} {VERSION}", size=14, bold=True, color=GOLD)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.3
    add_run(p, "数值基础 · 业务系统 · 数据治理 · 验证结果", size=16, color=INK)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(42)
    para_border(p, "bottom", GOLD, "18", "8")
    add_run(p, "从经过验证的模型内核，走向可追溯、可约束、可复核的洪水预报业务", size=10.5, color=MUTED)
    meta = [
        ("文件编号", "QH–P2–REPORT–001"),
        ("版本 / 修订", f"{VERSION}  /  {EDITION}"),
        ("报告状态", "交付定稿版：摘要、第 1–8 章、参考文献；按当前版本统一系统实现、验证数据与适用边界"),
        ("编制单位", "青河流域洪水预报系统二期项目组"),
        ("阅读范围", "项目交付与内部评审；本机及本地容器验证不等同于生产上线结论"),
    ]
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for i, (label, value) in enumerate(meta):
        row = table.add_row()
        c0, c1 = row.cells
        c0.width = Cm(3.0)
        c1.width = Cm(11.0)
        for cell in (c0, c1):
            tcpr = cell._tc.get_or_add_tcPr()
            borders = OxmlElement("w:tcBorders")
            for side in ("top", "bottom", "left", "right"):
                edge = OxmlElement(f"w:{side}")
                edge.set(qn("w:val"), "single")
                edge.set(qn("w:sz"), "4")
                edge.set(qn("w:space"), "0")
                edge.set(qn("w:color"), GRID)
                borders.append(edge)
            tcpr.append(borders)
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), "EEF5F5" if cell is c0 else "FFFFFF")
            tcpr.append(shd)
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = Pt(2)
        p0.paragraph_format.space_before = Pt(2)
        add_run(p0, label, size=8.5, bold=True, color=TEAL)
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = Pt(2)
        p1.paragraph_format.space_before = Pt(2)
        p1.paragraph_format.line_spacing = 1.25
        add_run(p1, value, size=8.4)
    for i, width in enumerate((3.0, 11.0)):
        table.columns[i].width = Cm(width)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(34)
    add_run(p, "内部资料  ·  成果定稿版 v2.3  ·  模型数值、验证结果与适用边界见正文", size=8.2, color=MUTED)


def abstract(doc):
    doc.add_page_break()
    H1(doc, "abstract", "摘 要")
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(2)
    add_run(p, "ABSTRACT", size=9, bold=True, color=GOLD)
    body(doc, ABSTRACT_TEXT, after=5)
    body(doc, ABSTRACT_RESULT, after=5)
    body(doc, ABSTRACT_BOUNDARY, after=10)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    add_run(p, "关键词：", size=10, bold=True, color=TEAL)
    add_run(p, ABSTRACT_KEYWORDS, size=10)


def preface(doc):
    doc.add_page_break()
    H1(doc, "preface", "报告说明")
    callout(
        doc,
        "成果一览与适用边界",
        [
            "系统交付：四类角色与权限、资料质控、方案与版本治理、手工和自动起报、异步模型计算、回放、签发与更正、通知投递、监控审计、日常工作台，以及未使用方案受控删除和队列任务初态校正。",
            "验证结果：八十二项测试、四十三项子测试全部通过，综合覆盖率百分之八十四；四场数值回归均通过；真实 HTTP、基础工作台无头浏览器、隔离备份恢复与本地 Docker 容器验证通过。",
            "适用边界：数值结论来自合成历史资料；新增调度、校正和删除控件由后端集成与真实 HTTP 覆盖；系统面向单机 SQLite 环境，不等同于生产高可用平台或第三方安全认证。",
        ],
    )
    body(doc, "本报告以交付成果为主线，按照“数值基础—需求与领域模型—系统架构—验证结果—课程对照与后续路线”的逻辑展开。正文只保留当前版本有效的技术、成果与验证口径；历史过程、原始日志和变更记录由仓库中的证据索引及历史版本承载，不作为正文的叙事主线。", after=6)
    cap(doc, "表 0-1 本报告版本记录")
    make_table(
        doc,
        ["版本", "定位", "主要内容", "状态"],
        [
            ("v2.0", "冻结交付基线", "汇总摘要、总体架构与基础业务平台成果", "历史版本"),
        ("v2.2", "课程要求对照版本", "按课程要求完整呈现功能、验证与边界", "历史版本"),
            ("v2.3", "成果定稿版", "按贯通的成果逻辑重写正文；同步最新验证结果、统一术语与版式，完善目录和图表结构", "当前交付"),
        ],
        [1.4, 3.3, 8.2, 2.2],
        align=["center", "left", "left", "center"],
        font_size=8.8,
    )
    source_note(doc, "注：v2.3 为当前交付版，v2.2 及更早版本保留为历史记录；本报告不虚填人员姓名或审批日期。")
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    add_run(p, "阅读口径", size=11, bold=True, color=DEEP)
    for text in (
        "模型数值：所有精度指标来自冻结资料与当前内核的确定性复算，不代表重新率定、实测洪水的普遍精度或业务预报保证。",
        "验证数据：均为当前版本的本地实测结果；证据范围覆盖基础业务、自动化测试、静态门禁、真实 HTTP、基础工作台、备份恢复与本地容器。",
        "术语约定：正文使用“一期”“二期”“当前版本”“基础工作台”等版本和阶段称谓；原始日志、数据库和界面截图中的机器字段不进入正文。",
    ):
        bullet(doc, text, size=9.3, after=2, line_spacing=1.32)


def toc(doc, page_map):
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(4)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "目  录", size=21, bold=True, color=DEEP)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    add_run(p, "CONTENTS", size=9, bold=True, color=GOLD)
    for key, title_text, level in TOC_ENTRIES:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.line_spacing = Pt(12.0 if level else 13.0)
        pf.left_indent = Cm(0.62 if level else 0)
        pf.tab_stops.add_tab_stop(Cm(16.45), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        size = 9.7 if level == 0 else 8.4
        bold = level == 0
        color = DEEP if level == 0 else INK
        add_internal_link(p, "rpt_" + key, title_text, size=size, bold=bold, color=color)
        add_run(p, "\t", size=8.8, color=MUTED)
        add_pageref_field(p, "rpt_" + key, placeholder=str(page_map.get(key, "00")), size=8.8, bold=bold, color=TEAL if level == 0 else MUTED)


def chapter1(doc):
    doc.add_page_break()
    H1(doc, "ch1", "第1章 项目背景与成果总览")
    body(doc, "青河流域洪水预报系统二期在一期已验证的新安江模型基础上，建设覆盖资料接入、计算、复核到正式产品与审计的完整业务系统。本章说明建设背景、总体目标和最终交付成果，为后续的需求、设计、架构与验证章节提供统一语境。")

    H2(doc, "s11", "1.1 从数值模型到预报业务")
    body(doc, "一期形成了可复算的新安江模型、率定检验指标与历史事件回放能力，解决了给定输入和参数条件下模型能够算得准、结果可以复现的问题。当模型结果需要用于业务协同、正式签发和责任追溯时，还需明确谁可以发起计算、使用哪一版资料和参数、由谁复核、何时签发、签发后如何防止改动、失败后如何重试，以及所有关键动作如何留下可核验的记录。")
    cap(doc, "表 1-1 模型能力与业务能力的互补关系")
    make_table(
        doc,
        ["关注点", "一期已经建立的数值基础", "二期补齐的业务能力"],
        [
            ("数值计算", "新安江模型前向计算、精度指标与率定检验", "独立模型服务承接计算；应用与模型解耦，算法不改写为接口逻辑"),
            ("资料与参数", "四场洪水过程、初始条件、边界特征值及组合情景", "资料批次与输入快照可追溯；参数与模型按名称和版本显式绑定"),
            ("预报流程", "面向分析研究的脚本、文件、图表与本地计算", "受理、排队、执行、成功或失败、回放、复核、签发与更正的显式状态"),
            ("责任与审计", "一期资料和结果可供人工复核", "四类角色分权；关键动作追加审计；正式产品不可变，更正另立产品并指向原产品"),
            ("使用方式", "面向分析研究的本机工作包", "浏览器工作台、统一 HTTP/JSON 契约、应用数据库与独立模型进程"),
        ],
        [2.2, 6.6, 7.4],
        align=["left", "left", "left"],
        font_size=8.8,
    )
    source_note(doc, "说明：一期指标反映冻结资料与参数下的复算能力；二期工程能力把这种能力组织为有来源、有状态、有责任、可更正的预报产品。")
    body(doc, "因此，二期的主线命题是：在保持一期数值信誉的前提下，把模型输出转化为有来源、有责任、有状态、可更正、可审计的预报产品。其难点不只是增加接口和页面，更要在并发、重试、超时、退回和更正等情况下，保持资料版本、业务状态与审计记录一致。")

    H2(doc, "s12", "1.2 总体目标与设计原则")
    body(doc, "二期以“可复现、可约束、可追责、可演进”为方向，目标由业务角色、流程、数据事实与技术分层共同约束。系统设计遵循四项原则：")
    for lead, rest in (
        ("事实一旦签发只追加不改写：", "一次计算绑定输入快照、参数集与模型版本，正式产品保存内容摘要与版本关联，更正产品引用被更正产品。"),
        ("职责与权限显式分离：", "预报员发起与回放，值班长复核签发并校正排队任务初态，管理员治理方案但不能越权签发，巡检员查看并确认异常。"),
        ("失败可解释、可恢复：", "模型超时、失败、退回、更正、调度失败阻断、幂等重放与通知重试都有显式结果，受限重试或终态原因不以静默覆盖代替。"),
        ("模块化与契约优先：", "应用模块化单体与独立模型服务解耦，业务库与模型运行记录分离；以版本化契约、架构决策记录、回归门禁和可重复验证保障演进。"),
    ):
        bullet(doc, lead + rest, bold_lead=lead, size=10.1)
    body(doc, "系统当前形态为“模块化单体应用 + 独立模型服务 + 浏览器工作台 + SQLite 单机存储”。自动调度与初态校正已纳入接口契约、数据存储、业务服务、工作台入口和自动化测试；系统具备完整的业务闭环，同时仍保持明确的生产化边界。", after=4)

    H2(doc, "s13", "1.3 交付成果总览")
    body(doc, "从成果视角看，二期交付了可复算的数值能力、受约束的业务闭环、可版本化的数据治理、自动化运行能力以及可验证的工程交付包。各成果域的内容和验证结果如下。")
    cap(doc, "表 1-2 二期交付成果总览")
    make_table(
        doc,
        ["成果域", "主要内容", "验证结果"],
        [
            ("数值与资料", "三水源新安江模型、冻结率定参数与历史资料、水量平衡改进、十六参数约束", "四场回归 4/4 PASS，最大 DC 降幅 1.478×10⁻⁵，远小于 0.01 门限"),
            ("业务闭环", "四角色权限、资料质控、方案与修订、手工/自动起报、异步计算、回放、签发与更正、通知、监控审计、工作台", "自动化测试 82 项、43 项子测试全部通过；本地双进程真实 HTTP 黄金路径通过"),
            ("调度与初态校正", "每日/汛期调度、持久游标、前序成功约束、失败阻断与终态通知；仅 queued 任务可做版本化初态校正", "后端集成测试与本地 Docker 容器的 HTTP 调度、校正路径均通过"),
            ("产品与数据治理", "不可变输入快照、正式产品、线性更正链、幂等键、追加式审计、23 张表和 23 个触发器；未使用方案受控删除", "契约覆盖 32 个操作、71 个模式、264 处引用；RBAC、幂等、引用保护与历史保留断言通过"),
            ("工作台", "四角色视图、方案配置、起报与详情、复核签发、告警确认、监控审计，以及调度、初态校正和删除入口", "基础工作台无头 Edge 42 项断言、9 张截图全部通过，控制台与资源错误为零"),
            ("运维与交付", "SQLite 在线备份恢复、隔离重启、Dockerfile/Compose、健康检查、CI 与检查脚本", "隔离恢复后可继续业务并保持审计链完整；本地 Linux 容器双服务 healthy，真实 HTTP 通过"),
        ],
        [2.55, 7.55, 6.1],
        align=["left", "left", "left"],
        font_size=8.55,
    )
    callout(
        doc,
        "交付定位",
        [
            "系统实现了从资料入库到产品签发、更正、监控和审计的完整业务链，同时交付自动调度、初态校正与受控删除，能够支撑单机环境下的完整演示、复核和追溯。",
            "当前成果不等同于生产级高可用平台：容量、长稳、跨浏览器、安全渗透、异地容灾等指标不在已验证范围内；详细边界见 6.4 与 7.3。",
        ],
        fill=PALE_GOLD,
        accent=GOLD,
        title_color=DEEP,
    )


def chapter2(doc):
    H1(doc, "ch2", "第2章 数值基础与精度验证")
    body(doc, "洪水预报系统的可信度首先来自模型数值。二期沿用一期经过率定与独立检验的新安江模型，固定资料和参数口径，通过水量平衡改进与四场回归门禁保证数值基础不被业务开发改变。本章给出资料、指标、改进机制与回归结果。")

    H2(doc, "s21", "2.1 模型基础与冻结资料")
    body(doc, "模型采用三水源新安江结构，输入为逐时段降雨、蒸发与初始状态，核心参数固定为十六个：蒸散发与张力水参数 K、WUM、WLM、WDM、C，蓄满产流参数 B、IM，以及水源划分与汇流参数 SM、KI、KH、CS、CI、CG、L、KG。模型输出包括总径流、三水源分量、流域蓄量与本场确定性预报过程。")
    cap(doc, "表 2-1 冻结参数、资料与完整性资产")
    make_table(
        doc,
        ["资产", "版本 / 内容", "作用"],
        [
            ("率定参数", "calib-2023A；16 个参数；YAML 带版本与来源", "四场回放默认参数与回归比较基准"),
            ("初值参数", "initial-v0；初值参数与初始状态", "展示未率定参数与率定结果的差异，保留初始条件"),
            ("黄金事件", "event1–event4；逐时段降雨、蒸发、实测出口流量", "event1–3 为率定期，event4 为独立检验，不参与率定"),
            ("辅助资料", "流域信息、事件索引、防汛特征值、组合情景、一期输出", "保留模型上下文与率定事实，供追溯"),
            ("完整性清单", "manifest.json（逐文件 SHA-256）；baseline.json（指标与门禁参考）", "黄金测试核对冻结资料与基线"),
        ],
        [2.0, 7.8, 6.4],
        font_size=8.7,
    )
    source_note(doc, "数据来源：configs/params/qinghe/、data/golden/；冻结资料只读使用，参数或基线变更必须通过版本评审，不得为迎合分数直接修改。")
    body(doc, "十六参数采用固定边界，率定只在边界内寻优，并对初值敏感性与参数可辨识性进行约束。冻结资料与参数共同构成精度结论的前提；模型精度只在给定输入与参数条件下具有确定意义。")

    H2(doc, "s22", "2.2 率定与独立检验")
    body(doc, "一期以 event1–event3 三场洪水率定参数，并以未参与率定的 event4 做独立检验。表 2-2 汇总冻结结果的确定性回放指标，图 2-1 展示率定期实测与模拟过程，图 2-2 给出独立检验及行为参数集包络。")
    cap(doc, "表 2-2 四场历史事件的冻结数值结果（calib-2023A）")
    make_table(
        doc,
        ["事件", "用途", "DC", "RMSE（m³/s）", "KGE", "洪峰实测 / 模拟（m³/s）", "洪峰误差", "峰现时差（h）"],
        [
            ("event1", "率定 1", "0.999738", "1.215", "0.995759", "274.10 / 270.25", "−1.40%", "0.0"),
            ("event2", "率定 2", "0.998388", "9.159", "0.996969", "853.10 / 869.46", "+1.92%", "0.0"),
            ("event3", "率定 3", "0.999730", "3.012", "0.998195", "690.50 / 694.25", "+0.54%", "0.0"),
            ("event4", "独立检验", "0.999056", "3.497", "0.986095", "403.00 / 409.56", "+1.63%", "6.0"),
        ],
        [1.5, 1.55, 1.9, 1.8, 1.9, 4.05, 1.7, 1.8],
        align=["left", "center", "right", "right", "right", "center", "right", "right"],
        font_size=8.2,
    )
    source_note(doc, "数据来源：data/golden/baseline.json（一期冻结结果）。正洪峰误差表示模拟偏高；精确数值以基线 JSON 为准。")
    body(doc, "四场确定性系数均高于 0.999，KGE 高于 0.986，说明在给定资料和参数下模型对洪水过程与洪峰量级有较强复现能力；洪峰误差绝对值在 0.54%–1.92% 之间，率定期峰现时差为 0。率定参数相对初值参数在峰值与退水形态上改善明显。")
    add_figure(doc, FIG_CALIBRATION, 13.8, "图 2-1 率定期三场洪水：实测流量、率定参数模拟与初值参数模拟", "数据来源：一期冻结率定结果与源事件资料；数值未改。", caption_style="Caption")
    body(doc, "独立检验更接近未见资料的使用语境。event4 确定性系数为 0.999056，KGE 为 0.986095，洪峰模拟偏高 1.63%，峰现时差 6 h；图 2-2 同时展示行为参数集的 5%–95% 包络。高 DC 不能替代对极值、峰现时间与参数不确定性的审查，单场成功也不等同于广泛泛化。")
    add_figure(doc, FIG_VALIDATION, 15.2, "图 2-2 独立检验 event4：实测、率定参数模拟、初值模拟与行为参数集包络", "数据来源：一期独立检验输出与行为参数集；包络为行为参数集 5%–95% 分位。", caption_style="Caption")

    H2(doc, "s23", "2.3 水量平衡改进")
    body(doc, "二期数值审计发现，不透水面积上的产流在汇流中计入总径流，却未从张力水蓄量中同步扣除，造成产流与蓄量记账不一致。内核据此修正状态更新关系：在 PE>0 时，不透水面积产流 RIM=PE·IM；超过流域蓄水容量的异常滞蓄记为 W_over=max(W₀−WM, 0)。更新后的张力水蓄量按下列关系计算，并约束在物理区间内：")
    formula(doc, "W′ = W₀ + PE − (R − W_over) − RIM，  0 ≤ W′ ≤ WM")
    body(doc, "其中 W₀ 为时段初张力水蓄量，PE 为时段净雨，R 为总径流，RIM 为不透水面积直接产流，W_over 为土层串层溢出的异常滞蓄。更新后的 W′ 再分配给上层、下层和深层蓄量。该改进同时把不透水面积产流计入总径流并从蓄量中扣除，使产流、汇流与蓄量变化满足水量平衡。")
    body(doc, "改进只涉及模型内核的状态记账，不改冻结资料、不重新率定、不增减十六个参数，也不改变模型服务接口与业务契约。产流分配、汇流关系以及业务层快照、预报和审计结构均保持不变，因此精度回归可以直接检验数值改进是否破坏既有精度。")

    H2(doc, "s24", "2.4 二期回归验证")
    body(doc, "二期把一期四场结果固化为参考，规定任一场 DC 相对参考下降不得超过 0.01。当前版本四场全部通过，最大降幅仅 1.478×10⁻⁵。表 2-3 同时列出当前值、参考值、差值与 RMSE；RMSE 仅作展示，门禁主判据是 DC 降幅。")
    cap(doc, "表 2-3 四场历史事件回归结果")
    make_table(
        doc,
        ["事件", "当前 DC", "冻结参考 DC", "DC 变化（当前−参考）", "RMSE（m³/s）", "门限", "结论"],
        [
            ("event1", "0.99973309", "0.99973805", "−4.959×10⁻⁶", "1.227", "≤ 0.01", "PASS"),
            ("event2", "0.99838818", "0.99838771", "+4.761×10⁻⁷", "9.158", "≤ 0.01", "PASS"),
            ("event3", "0.99971539", "0.99973017", "−1.478×10⁻⁵", "3.094", "≤ 0.01", "PASS"),
            ("event4", "0.99906088", "0.99905639", "+4.490×10⁻⁶", "3.488", "≤ 0.01", "PASS"),
        ],
        [1.45, 2.05, 2.05, 3.2, 2.0, 1.35, 1.4],
        align=["left", "right", "right", "right", "right", "center", "center"],
        font_size=8.4,
    )
    source_note(doc, "数据来源：tests/regression.py 实测 JSON 与 data/golden/baseline.json。四场为合成历史资料复算，event4 是独立检验但未参与调参，不构成真实洪水预报或在线精度承诺。")
    body(doc, "回归结果说明水量平衡改进保持了全部既有精度，且未改变率定结论。数值验证的结论限于四场合成历史洪水；工程演进仍需以新资料、独立检验和不确定性分析扩展精度证据。")


def chapter3(doc):
    H1(doc, "ch3", "第3章 需求规格与验收基线")
    body(doc, "需求规格把业务目标转化为可实现、可测试、可追溯的约束。本章概述系统范围、角色权限、核心功能、业务时间线、非功能需求以及验收追溯方式；完整接口定义与验收用例由 SRS 和 OpenAPI 契约承载。")

    H2(doc, "s31", "3.1 范围、角色与权限边界")
    body(doc, "系统以一流域（青河）洪水预报为范围，配置模型参数、事件资料、方案、预报、产品与审计。资料入库后先经过质控；预报员基于方案与批次发起预报；值班长复核并签发，亦可退回或更正；管理员治理方案与调度配置；巡检员查看运行状态并确认告警。角色权限由服务端统一判定，不依赖前端隐藏按钮。")
    for text in (
        "数据域：观测事件、测站、预报、产品、参数集、审计日志等对象只能按各自规则被读取或修改。原始观测与已冻结快照只追加不改写；已签发产品不可改，更正必须生成新产品并保留前序引用。",
        "预报域：草稿可由预报员发起计算，只有值班长可以签发。值班长还负责退回草稿、更正已签发产品，并可在排队阶段校正初态；管理员不因拥有方案管理权限而获得签发权限。",
        "治理域：方案删除只适用于未使用的非活动方案，写入独立墓碑记录，不物理删除原始行、修订、审计或任何已投入使用的数据。",
        "接口域：错误信封、对象归属、幂等键与审计事件均有契约定义；读接口按角色权限过滤字段，写接口要求有效身份、权限和请求幂等。",
    ):
        bullet(doc, text)

    H2(doc, "s32", "3.2 功能需求与验收口径")
    cap(doc, "表 3-1 主要功能需求与验收口径")
    make_table(
        doc,
        ["功能域", "需求要点", "验收口径"],
        [
            ("资料管理", "批量/事件资料接入、观测查询、批次哈希与质控提醒", "重批次、重复观测被约束；同一资料批次哈希可追溯；异常观测产生可确认的告警"),
            ("参数与模型版本治理", "参数集与模型版本登记、基线/试算/废弃、只读绑定与来源说明", "已投入使用版本不可改写；预报绑定参数与模型名称、版本；运行前后模式一致"),
            ("方案管理", "方案创建、修订、激活/切换/回滚、受控删除", "单流域至多一个 active；历史修订不覆盖；删除受限且保留历史引用"),
            ("预报闭环", "发起、快照、排队、计算、失败处理、复核、退回、签发、更正", "状态迁移受约束；结果与产品写入不可变；签发后只读并链式更正"),
            ("回放与导出", "历史详情与过程线对比、输入—参数—模型版本追溯、CSV 导出", "回放与原始计算口径一致；导出内容受权限和产物状态约束"),
            ("自动调度", "每日/汛期模式、持久游标、前序成功约束、失败阻断与终态通知", "唯一槽位防重；跳过/阻断原因可查；失败不推进游标；候选槽位不补跑"),
            ("初态校正", "仅 queued 任务可校正，新快照绑定前后版本，记录原因、操作者与请求号", "校正后任务读取新快照；原快照保留；run 终止后拒绝校正；版本严格递增"),
            ("通知与审计", "站内通知、重试/终态、追加只读审计及关联请求/幂等键", "关键写操作与系统事件追加审计；通知重试有记录；审计不可修改或删除；签发与审计互查"),
            ("监控与健康", "日常状态摘要、待处理队列、健康检查、契约版本与指标", "状态摘要与底层数据一致；健康返回版本、模式、数据库/磁盘状态"),
        ],
        [2.55, 6.55, 7.1],
        font_size=8.6,
    )
    body(doc, "自动调度采用“方案内槽位”模型：每个槽位由方案、计划时间、预报提前期与轮次唯一标识，到点后只生成一次创建动作，重复扫描不产生重复预报。每日与汛期两种模式只并入候选集合，不互相改写；失败阻断后续槽位但不改写原计划。该设计使调度结果可核对、可重放，并与手工起报共享同一预报受理和模型执行链。")

    H2(doc, "s33", "3.3 业务时间线")
    cap(doc, "表 3-2 一次业务过程的时间线与状态")
    make_table(
        doc,
        ["阶段", "系统动作", "业务结果 / 状态"],
        [
            ("发起到受理", "预报员提交起报请求，服务校验权限、读取方案与输入资料", "绑定输入快照、参数/模型版本与请求号；任务进入 queued"),
            ("排队与校正", "调度或手工任务等待 worker；允许在 queued 阶段校正初态", "校正生成新快照参与计算；原快照与调整记录保留；run 后拒绝校正"),
            ("计算", "worker 认领任务，调用独立模型服务，等待结果并校验", "状态 queued→running→succeeded/failed；失败进入有界重试或终态"),
            ("结果落库", "成功结果、输入—参数—模型关联与审计一次提交", "成功结果一次性落库；失败不留下可签发半成品"),
            ("复核与签发", "值班长查看过程、对比、选择退回或签发", "退回保留历史并可重签；签发后产品只读且记录签发人与审计"),
            ("签发后与投递", "对已签发产品可发起更正；通知异步投递，失败重试", "更正另立新稿并指向原产品；通知保留尝试次数、下次重试与终态"),
            ("监控与追溯", "日常页面、告警确认、审计查询和导出", "关键动作可按事件、产品、请求和操作者追溯；审计链可逐条核验"),
        ],
        [2.15, 6.9, 7.15],
        font_size=8.6,
    )
    body(doc, "业务时间线以事件与审计为事实源。状态转换、幂等键和事务边界保证同一请求在重试、并发或失败补偿下不会生成重复草稿、重复签发或丢失审计记录；通知与调度作为可恢复的异步动作，不反向修改已确定的业务事实。")

    H2(doc, "s34", "3.4 非功能需求")
    cap(doc, "表 3-3 非功能需求与设计约束")
    make_table(
        doc,
        ["维度", "目标与约束", "实现手段"],
        [
            ("可追溯", "输入、参数、模型、状态、审计、产品全链可回查", "不可变快照、版本化对象、审计追加；请求号贯穿业务与模型记录"),
            ("一致性", "多表写操作要么全部生效，要么回退；同一幂等键返回同一结果", "短事务 BEGIN IMMEDIATE；唯一约束；请求哈希与幂等账本"),
            ("可靠性", "失败可解释，不重复签发、不静默丢通知", "状态机约束；有界重试；失败阻断与终态通知；审计与结果同事务"),
            ("安全与权限", "服务端 RBAC、最小权限、错误信息不泄漏内部细节", "角色校验；对象权限过滤；会话令牌；统一错误信封"),
            ("可维护性", "契约、模块边界与版本变更可检查", "OpenAPI 3.1 单一来源；静态契约校验；分层依赖；ADR 记录关键决策"),
            ("可操作性", "单机可部署、可备份恢复、可观测", "SQLite WAL、健康检查、日志与指标；本地备份恢复脚本与容器 Compose"),
            ("性能与容量", "常规交互和单场计算满足演示与小规模使用", "单机 SQLite、内置 worker 与独立模型服务；当前没有容量压测结论"),
        ],
        [2.05, 6.2, 7.95],
        font_size=8.5,
    )
    body(doc, "上述非功能需求是设计与验证的边界条件，并不表示全部达到生产等级。权限控制按服务端规则实现，数据库约束作为最后防线；事务一致性采用短事务处理记录提交，长耗时模型计算在事务外异步执行。")

    H2(doc, "s35", "3.5 验收追溯与基线治理")
    body(doc, "每个用户需求对应验收场景，并通过测试、契约检查、真实 HTTP、浏览器脚本或数据库断言验证。验收追溯不只记录“通过”，还记录验证层级与未覆盖范围。")
    for lead, rest in (
        ("需求追溯：", "用户故事与验收标准构成 SRS 主表；每条关键能力在测试或端到端脚本中至少有一个可重复验证的断言，设计文档与代码字段相互引用。"),
        ("验证层级：", "模型测试验证数值与边界；服务测试验证状态、权限、事务与审计；契约检查验证接口形状；真实 HTTP 与 UI 脚本验证跨进程行为。"),
        ("变更治理：", "契约、模式迁移、参数或模型口径变更必须说明影响对象并更新测试；历史冻结资料与已签发事实保持只读，接口破坏性变更只通过新版本或新增字段完成。"),
        ("未覆盖原则：", "未被测试支持的控件、环境或质量属性不因其他部分通过而关闭；结论按对象与层级分别陈述。"),
    ):
        bullet(doc, lead + rest, bold_lead=lead)


def chapter4(doc):
    H1(doc, "ch4", "第4章 领域模型与数据设计")
    body(doc, "业务规则最终要落到可约束的数据结构。二期领域模型以“资料事实—参数与模型版本—预报与产品—调度与校正—通知与审计”为主线，把角色权限、状态转换、幂等与审计约束同时落实到对象、表、触发器和应用服务。")

    H2(doc, "s41", "4.1 统一语言与边界")
    body(doc, "系统使用统一的领域语言。观测、资料批次、参数集、模型版本、方案修订、输入快照、预报、产品、更正、调度配置、预报槽位、运行记录、初态校正、通知和审计等术语在需求、接口、数据库和界面中保持相同含义。边界原则如下：")
    for text in (
        "事实与解释分离：观测、模型参数、冻结资料与计算结果是事实；预报、签发、告警确认等是带责任主体的业务解释。",
        "草稿与产品分离：草稿可复核、退回与重签；正式产品不可变，内容由快照、预报结果与签发元数据共同确定。",
        "当前配置与历史版本分离：方案切换、调度配置、初态校正均保留旧版本，不以覆盖写代替历史留存。",
        "通知与事实分离：通知是异步投递状态，允许重试，不改变它所指向的业务事实。",
    ):
        bullet(doc, text)

    H2(doc, "s42", "4.2 核心实体与约束")
    cap(doc, "表 4-1 核心领域实体与职责")
    make_table(
        doc,
        ["实体（表）", "职责", "关键约束或关系"],
        [
            ("身份与会话（users、sessions）", "账号、角色、会话与认证审计", "角色固定为 admin/forecaster/duty/inspector；会话带过期与哈希；账号状态受控"),
            ("事件、资料与质控（events、stations、data_batches、observations、qc_alerts）", "流域事件、测站、批次、观测、质控告警", "事件唯一标识；批次与观测关联；重观测唯一；质控告警可确认且留有处理记录"),
            ("模型参数与版本（param_sets、model_versions）", "参数集、模型版本、状态与说明", "名称+版本唯一；基线/试算/废弃；已绑定版本只读，模型二进制版本可追溯"),
            ("方案与调度（schemes、scheme_revisions、scheme_schedules、schedule_runs、scheme_deletions）", "方案生命周期、修订、调度配置、槽位运行", "每流域至多一个 active；历史修订只追加；每方案一份调度配置；scheme_id+scheduled_for 唯一"),
            ("方案删除（scheme_deletions）", "未使用方案的受控删除墓碑", "仅非活动且无预报、无调度槽位可删除；每方案至多一条；墓碑不可更新或删除；不级联删除原行、修订或审计"),
            ("快照与预报（input_snapshots、forecasts、forecast_points、forecast_metrics）", "冻结输入、任务状态、结果时点与指标", "快照不可改删；预报引用方案/参数/快照；失败不留半成品；结果点/指标不覆盖"),
            ("初态校正（initial_state_adjustments）", "排队任务的可追责状态修订", "仅 queued；版本按预报递增唯一；绑定前/后快照、前后值、原因、角色、请求号"),
            ("产品与通知（products、notifications）", "不可变签发内容与异步投递", "每预报唯一产品；更正目标部分唯一，确保一个前序至多一个后继；通知事件实体唯一并保存重试状态"),
            ("治理（idempotency_keys、audit_logs）", "幂等载荷绑定、追加写审计链", "同键不同载荷拒绝复用；审计仅追加、不得改删；产品签发与审计相互引用"),
        ],
        [4.95, 4.6, 6.65],
        font_size=8.15,
    )
    body(doc, "自动调度、初态校正与受控删除围绕已冻结的事实协同工作：调度复用方案、输入快照、预报与修订；每个槽位由唯一约束保留结果或跳过原因；初态校正写入新快照并指向旧版本，使模型采用的初态始终可追溯；方案删除以墓碑取消登记，但原行、修订、审计及任何已投入使用的数据继续保留，触发器拒绝墓碑改写或删除，历史链不会因删除而断裂。")

    H2(doc, "s43", "4.3 关系、基数与业务不变式")
    cap(doc, "表 4-2 主要关系与业务不变式")
    make_table(
        doc,
        ["关系 / 不变式", "实现与业务含义"],
        [
            ("流域方案 1→N 修订；至多 1 active", "ux_schemes_one_active 为按 basin_id 限定的部分唯一索引；切换与回滚不覆盖旧修订"),
            ("方案 1→0..1 调度配置；方案 1→N 槽位", "scheme_schedules 以 scheme_id 为主键外键；schedule_runs 唯一 (scheme_id, scheduled_for)，保存 forecast_id 或跳过原因"),
            ("预报 1→N 状态事实；成功 1→1 结果集", "points/metrics 由成功结果一次性落账，失败不产生可签发草稿；快照被引用后不可改删"),
            ("产品 1→0..1 后继；更正须有前序", "supersedes_product_id 自引用；部分唯一索引使链分叉在存储层失败；原产品内容哈希不变"),
            ("预报 1→N 初态校正，版本严格递增", "UNIQUE(forecast_id, version)；校正记录引用旧/新快照并写审计；旧快照保留，运行后禁止校正"),
            ("方案 0..1 删除墓碑；已使用方案不可删", "scheme_deletions 以 scheme_id 为主键外键；仅非 active 且 forecasts、schedule_runs 均无引用时写入；删除与审计同事务"),
            ("关键写入与审计同事务", "写操作需要幂等键时绑定请求哈希与结果；同键同载荷重放首次结果，不同载荷拒绝复用"),
        ],
        [5.6, 10.6],
        font_size=8.55,
    )
    body(doc, "权限是服务端规则，数据库约束是最后防线：例如产品只读由触发器与应用共同保证，线性更正链有唯一索引兜底，方案单活不依赖页面“先查后改”。跨实体命令在 BEGIN IMMEDIATE 事务中读取、校验、写状态与审计，失败一并回滚。")

    H2(doc, "s44", "4.4 物理数据模型与约束落地")
    body(doc, "当前存储为单机 SQLite，连接设置 foreign_keys=ON、WAL 日志与 busy_timeout=15000 ms；主业务库与模型运行记录分离。模式覆盖身份、资料、参数、方案、调度、预报、校正、产品、通知与治理对象，支持兼容迁移，不重建或改写历史事实。")
    cap(doc, "表 4-3 当前物理表分组与规模")
    make_table(
        doc,
        ["分组", "表", "数量"],
        [
            ("身份", "users、sessions", "2"),
            ("事件与资料", "events、stations、data_batches、observations、qc_alerts", "5"),
            ("模型参数", "param_sets、model_versions", "2"),
            ("方案与调度", "schemes、scheme_revisions、scheme_schedules、schedule_runs、scheme_deletions", "5"),
            ("快照、预报与校正", "input_snapshots、forecasts、forecast_points、forecast_metrics、initial_state_adjustments", "5"),
            ("产品与通知", "products、notifications", "2"),
            ("幂等与审计", "idempotency_keys、audit_logs", "2"),
            ("合计", "23 张业务/治理表", "23"),
        ],
        [3.35, 11.4, 1.45],
        align=["left", "left", "center"],
        font_size=8.55,
    )
    body(doc, "当前模式定义 23 张表与 23 个触发器。触发器保护 11 类事实的不可更新、不可删除（参数集、批次、观测、方案修订、方案删除墓碑、输入快照、结果点、指标、幂等记录、审计、产品），共 22 个；另有只禁止删除质控告警的触发器 1 个，合计 23 个。产品等表的唯一索引补充线性链和单活约束。调度游标、运行槽位、通知投递与校正记录属于有受控状态变化的过程记录，更新范围由服务用例限定。")
    cap(doc, "表 4-4 功能场景中的关键表与字段重点")
    make_table(
        doc,
        ["表", "关键字段", "约束 / 用途"],
        [
            ("scheme_schedules", "schedule_mode、local_time、flood_start/end、source_event_id、lead_periods、next_offset、next_due_at、state、terminal_reason", "模式仅 daily/flood_season；lead_periods≥1；next_offset≥0；状态 waiting/exhausted/blocked；记录创建人"),
            ("schedule_runs", "run_id、scheme_id、scheduled_for、forecast_id、input_offset、status、reason", "status created/skipped；UNIQUE(scheme_id, scheduled_for) 保证槽位幂等；任务引用可追溯"),
            ("initial_state_adjustments", "forecast_id、version、previous_snapshot_id、new_snapshot_id、before_json、after_json、reason、approved_by/role、request_id", "UNIQUE(forecast_id, version)；前后快照外键；前值后值与操作者留痕，不改旧快照"),
            ("scheme_deletions", "scheme_id、deleted_by、deleted_at、reason、request_id", "主键/外键引用方案；触发器禁止更新删除；只记墓碑，不物理清除原方案、修订或审计"),
        ],
        [4.2, 7.3, 4.7],
        font_size=8.1,
    )
    source_note(doc, "数据来源：src/qinghe/storage.py 模式定义、openapi.yaml；表与触发器数量与当前 DDL 一致。")
    body(doc, "存储层的变更采用兼容迁移与模式版本校验：启动时验证结构版本、外键与约束，历史数据和审计链不被迁移重写；运行结果、产品与审计在独立事务边界内提交，使物理实现与领域不变式一致。")

    H2(doc, "s45", "4.5 状态机与事务一致性")
    cap(doc, "表 4-5 主要状态机与并发控制")
    make_table(
        doc,
        ["对象", "状态 / 转换", "并发与失败控制"],
        [
            ("方案", "draft → active → inactive；由 active 回滚或重新激活旧版本；非活动且未使用时墓碑删除", "修订号推进；单活唯一索引与事务使并发切换不出现双活；删除检查活跃状态与历史引用，墓碑不抹除旧事实"),
            ("预报任务", "queued → running → succeeded 或 failed；排队期可初态校正", "认领与状态迁移原子；失败脱敏；有界重试耗尽进入终态并通知；不可从失败或成功回改"),
            ("草稿 / 产品", "草稿经值班长签发成只读产品；退回保留历史；回放另立草稿", "成功任务方可签发；产品内容与哈希冻结；更正另立产品并引用链尾"),
            ("调度配置", "waiting → waiting（推进）或 blocked/exhausted；终态停止", "仅 active 非手工方案；到期槽位唯一；前序失败阻断，输入耗尽终止并通知"),
            ("通知", "pending → delivered 或 failed；可失败后重试至终态", "先入箱同事务、后异步投递；保留尝试次数、下次重试、最近错误与送达通道"),
        ],
        [2.1, 6.5, 7.6],
        font_size=8.45,
    )
    body(doc, "事务一致性的核心不是“全部用一张大表”，而是命令边界：受理与快照/幂等/审计一起提交；模型结果校验后一次性写入点、指标、状态与审计；签发、更正和方案切换在写事务内检查状态、唯一性与权限。调度在认领槽位的短事务里决定创建或跳过并推进游标，模型计算在事务外异步发生，避免长事务锁库。")


def chapter5(doc):
    H1(doc, "ch5", "第5章 系统架构与运行机制")
    body(doc, "系统需要在有限的单机资源下同时保证模型计算、业务一致性、界面可用和运维可重复。二期采用模块化单体应用承接业务事务，独立模型服务承接数值计算，浏览器工作台只负责任务编排与展示，形成边界清晰、可在本地闭环运行的整体架构。")

    H2(doc, "s51", "5.1 分层架构与职责")
    body(doc, "架构按展示、应用接口、业务用例、领域与存储、外部模型五层组织，依赖关系自上而下，数值模型只由模型适配器经内部 HTTP 调用。")
    cap(doc, "表 5-1 分层职责与实现")
    make_table(
        doc,
        ["层次", "主要职责", "关键实现"],
        [
            ("展示与交互", "登录、角色工作台、方案与预报页面、复核签发、监控、告警确认", "静态 HTML/CSS/JS 单页；按角色展示入口；通过 JSON API 与服务端交互"),
            ("应用与接口", "HTTP 路由、鉴权、请求校验、统一错误信封、资源分页与权限过滤", "FastAPI 路由；OpenAPI 3.1 契约；服务端 RBAC 与审计上下文"),
            ("业务用例", "受理、签发、更正、方案切换、调度、校正、通知、幂等与事务边界", "领域服务模块；状态机校验；短事务提交记录与审计"),
            ("领域与存储", "实体约束、模式迁移、不可变事实、审计链", "SQLite WAL；23 表/23 触发器；外键、唯一索引与兼容迁移"),
            ("模型适配与运行", "模型输入组织、调用、超时/失败处理、结果校验与落库", "应用内 worker 与独立模型服务通信；模型服务只接收内部模型请求并写运行记录"),
            ("交付与运维", "备份恢复、健康检查、部署配置、质量门禁与文档", "Dockerfile/Compose、本地运维脚本、CI 配置、检查器与报告生成器"),
        ],
        [2.45, 6.5, 7.25],
        font_size=8.55,
    )

    H2(doc, "s52", "5.2 部署单元、模块与存储")
    body(doc, "部署单元包括三个主要进程：应用服务提供静态工作台与 HTTP API，并运行内置 worker；模型服务独立监听内部端口，对单场计算提供确定性推理；SQLite 以主业务库和模型运行库分文件存储。Compose 定义一个应用容器、一个模型服务容器及持久化卷，并在启动时等待两服务健康检查。")
    for text in (
        "应用模块：认证、资料、参数集、模型版本、方案、预报、回放、签发与更正、调度、校正、通知、审计和健康检查以模块化单体组织，共享同一事务数据库。",
        "模型服务：输入校验、参数绑定、前向计算与收敛检查独立实现，输出结果摘要、过程点与指标；业务库不依赖模型内部表结构。",
        "存储设计：业务事实、产品、通知和审计在应用库；模型运行记录与诊断在模型库。备份时通过 SQLite 在线备份 API 同时备份两库，恢复时保持两库一致。",
    ):
        bullet(doc, text)

    H2(doc, "s53", "5.3 预报主流程与异步执行")
    body(doc, "一次预报由 HTTP 受理开始，经快照冻结、任务入队、worker 调用模型、结果校验与事务落库完成；复核签发与通知属于后续业务动作。")
    for lead, rest in (
        ("受理与鉴权：", "预报员或调度来源提交起报请求，服务端验证角色、方案状态与幂等键，读取当前方案修订与参数/模型版本。"),
        ("快照与入队：", "在事务中写入不可变输入快照、queued 预报、幂等记录与审计；源资料、参数、模型版本与初态调整关联全部固化。"),
        ("异步执行：", "worker 以有界认领方式读取 queued 任务，转为 running 后调用模型服务；调用超时、服务错误或结果异常进入失败处理与重试路径。"),
        ("结果与状态：", "成功结果经校验后一次性写入过程点、指标与状态，并写审计；失败保留脱敏错误与终态，不产生可签发草稿。"),
        ("复核与签发：", "值班长读取预报与过程线，选择退回或签发；签发在事务中校验角色、任务成功状态与唯一性，生成不可变产品并写审计。"),
        ("通知与调度：", "签发、失败和更新等事件写入通知箱由异步投递器发送；调度器周期扫描槽位、调用同一预报受理逻辑，并推进持久游标。"),
    ):
        bullet(doc, lead + rest, bold_lead=lead, size=10.0)

    H2(doc, "s54", "5.4 自动调度、初态校正与通知")
    body(doc, "自动调度把方案配置转化为可预测的预报任务。方案可配置每日固定本地时间或汛期起止日期内的调度规则、提前期列表、数据滞后与调度模式；后台 worker 周期扫描到期槽位，按方案修订配置读取源事件并调用预报受理流程。")
    for text in (
        "调度模式：daily 按每个日历日计算到期时刻；flood_season 仅在汛期起止日期内生效。提前期按顺序逐个推进，每次成功推进游标，重复扫描不重复创建。",
        "阻断与终态：前序预报失败时当前槽位跳过并阻断后续槽位，记录 reason 与终态；输入事件耗尽时终止并发送站内通知；跳过与阻断不会反向改写已存在预报。",
        "初态校正：仅 queued 状态允许；值班长可提交校正原因与新的初始状态，系统生成新不可变快照并保留旧快照与前后 JSON。校正版本严格递增，任务启动后拒绝修改；所有动作记录请求号并追加审计。",
        "通知投递：采用先写通知箱、后异步投递的可靠模式；发送失败保留尝试次数、下次重试时间与最近错误，达到上限进入 failed 终态并记录终态通知；站内投递是同步可见结果。",
        "权限控制：调度配置、校正与删除入口受管理员/值班长权限约束；服务端校验角色，前端仅按角色展示可用操作。",
    ):
        bullet(doc, text, size=10.0)

    H2(doc, "s55", "5.5 回放、导出与备份恢复")
    body(doc, "回放以原始输入快照、参数/模型版本与状态事实为基础，阅读任意历史预报的详情、分段过程线与指标对比，不触发重新计算，也不改写原记录。导出按 CSV 输出过程数据，并保留预报编号、角色权限与内容归属；导出不改变源事实。")
    body(doc, "运维能力由可重复执行的本地脚本与容器交付构成。隔离备份恢复演练使用 SQLite 在线备份 API 同时备份应用库与模型库，在独立目录和随机回环端口恢复；恢复后核对业务指纹，并可继续新增预报、签发和通知，重启后完整性、外键与审计链保持正常。容器方面，应用与模型服务由 Compose 定义，镜像可从当前源码构建并以健康检查等待就绪，随后执行真实回环 HTTP、调度与校正路径。具体结果见 6.3；以上验证针对单机与本地容器环境。")

    H2(doc, "s56", "5.6 契约与可信边界")
    body(doc, "OpenAPI 3.1 是接口的唯一契约，静态校验器核对路径、方法、模式引用、错误信封、角色矩阵与信任边界；应用包与 Health.contract_version 统一为 0.2.0，运行时由包版本常量提供，避免示例和实际返回漂移。当前契约包含 32 个操作（其中 12 个应用写操作有角色占位）、71 个模式和 264 处引用；方案删除路由只对管理员开放，并要求幂等键与删除原因。静态契约检查、Ruff、文档链接与锚点检查以及测试共同组成质量门禁。")
    body(doc, "各项验证证据的适用范围不同：契约校验不替代渗透测试；自动化测试不替代真实网络服务；本地恢复演练不是生产灾备；Linux 容器的真实 HTTP 证据覆盖调度与校正路径，但不替代新增控件的浏览器点击。既有浏览器黄金路径验证基础工作台与双进程服务的联动，其范围与新增后端能力应分别陈述。")


def chapter6(doc):
    H1(doc, "ch6", "第6章 交付成果与验证结果")
    body(doc, "本章汇总当前版本的验证结果。数据来自本地实测，分别从自动化测试、数值回归与静态门禁、真实 HTTP、浏览器端到端、备份恢复和容器运行六个层面说明系统“实际做到了什么”，并明确仍未覆盖的质量属性。")

    H2(doc, "s61", "6.1 自动化测试与覆盖")
    body(doc, "验证在 Windows 11、Python 3.14.8、Node v24.21.0 环境完成；浏览器使用本机无头 Edge，容器验证使用本地 Docker Linux 容器。测试工具为 pytest 9.2.0、coverage 7.18.1、Ruff 0.17.8。自动化用例覆盖模型、业务、接口契约、调度、校正、删除与部署资产，在临时数据库和应用实例上运行，不污染工作目录。")
    cap(doc, "表 6-1 自动化测试文件与用例规模")
    make_table(
        doc,
        ["测试文件", "项数", "主要覆盖"],
        [
            ("test_engine.py / test_golden.py", "4 / 5", "内核前向、输入边界、冻结黄金资料与指纹"),
            ("test_regression_gate.py / test_water_balance.py", "4 / 9", "四场回归门禁、产流与蓄水记账、质量不变量"),
            ("test_validator.py", "5", "静态契约结构、角色/引用/错误信封的一致性"),
            ("test_backend.py / test_day27.py", "18 / 9", "认证/RBAC、方案、受理、快照、预报、回放、导出与最小联动"),
            ("test_day28.py / test_day29.py", "10 / 5", "产品治理、质控告警、通知、监控、可观测性、重试与部署依赖"),
            ("test_phase2.py", "6", "迁移兼容、调度三模式/推进/阻断、终态通知、queued 初态校正与 RBAC/幂等/审计"),
            ("test_scheme_delete.py", "3", "方案删除墓碑/幂等/RBAC/引用保护，历史行与修订保留"),
            ("test_deploy_assets.py", "4", "部署依赖、容器与编排资产、版本与安全边界"),
        ],
        [6.35, 1.45, 8.4],
        align=["left", "center", "left"],
        font_size=8.5,
    )
    source_note(doc, "注：各项数为 pytest 用例口径；上表合计 82 项，另有 43 项子测试随主用例计入。")
    body(doc, "当前完整自动化结果为 82 passed、43 subtests passed、0 failed、0 skipped；全量运行约一分钟，受机器负载影响但不会改变判定。语句与分支综合覆盖率 84%（3267 statements、435 missed、856 branches、173 partial）。覆盖统计以 Python 源码为主体，不包含前端 JavaScript、模型服务内部测试、真实 HTTP/UI 路径。测试并非均匀覆盖：模型内核保留了大量一期未走分支，新增调度、校正和删除主要验证业务状态、权限、持久化与审计。")

    H2(doc, "s62", "6.2 数值回归与静态门禁")
    body(doc, "四场数值回归门限为任一场 DC 相对参考下降不超过 0.01；四场全部 PASS，当前 DC 分别为 0.99973309、0.99838818、0.99971539、0.99906088，最大降幅约 1.478×10⁻⁵。回归只依据冻结门限判定，RMSE 和单场峰值不用于重新率定。")
    cap(doc, "表 6-2 数值回归与质量门禁结果")
    make_table(
        doc,
        ["检查", "当前结果", "解释边界"],
        [
            ("四场冻结回归", "4/4 PASS；最大 DC 下降 1.478×10⁻⁵", "验证当前内核保持基线精度；不是新率定、在线预报或真实洪水泛化证明"),
            ("全量 pytest", "82 passed；43 subtests passed；0 failed；0 skipped", "当前版本、临时数据库与进程内 TestClient；不是真实网络或浏览器端到端"),
            ("分支覆盖率", "84%；3267 statements；435 missed；856 branches；173 partial", "仅统计 Python src；不含前端 JS、模型服务内部、真实 HTTP/UI"),
            ("Ruff 静态检查", "All checks passed!", "只检查配置启用的规则，不等同于完整类型安全或安全审计"),
            ("轻量契约校验", "PASS；32 operations、12 app_writes、71 schemas、264 refs", "校验接口形状、角色/引用与版本一致性；不是渗透测试或性能测试"),
            ("文档与报告检查", "通过；目录映射 44/44、书签锚点与报告结构校验通过", "自动检查结构与链接；不替代内容真实性的人工审阅"),
        ],
        [3.0, 5.45, 7.75],
        font_size=8.4,
    )
    body(doc, "静态与结构门禁均通过，说明接口契约、模式引用、代码规范与文档交叉引用在当前版本保持一致。门禁只证明被检查的约束成立，不覆盖运行时并发性能、内存泄漏、外部依赖故障或第三方服务等属性。")

    H2(doc, "s63", "6.3 真实HTTP、浏览器与容器验证")
    body(doc, "为验证系统跨进程协作与界面行为，当前版本执行了真实 HTTP、基础工作台无头浏览器、隔离备份恢复和本地容器运行四类端到端检查。它们分别验证不同层级，结论不互相替代。")
    cap(doc, "表 6-3 端到端验证结果与覆盖范围")
    make_table(
        doc,
        ["验证项", "结果", "覆盖内容", "不包含 / 边界"],
        [
            ("双进程真实 HTTP 黄金路径", "pass；独立 uvicorn、模型服务、回环 HTTP、临时库", "登录与 RBAC、方案创建与切换/回滚、起报、模型调用、回放、复核、签发、更正、通知、监控、审计", "不通过浏览器操作；不验证 UI 渲染与交互；不做性能或并发极限测试"),
            ("基础工作台无头 Edge 黄金路径", "42/42 断言通过；9 张截图；console/运行期异常/失败资源请求均为 0", "四角色登录、方案表单、预报列表/详情、复核与退回重签、回放、更正、告警确认、监控审计等基础流程", "不点击新增调度、初态校正、删除控件；不等同于所有浏览器与窄屏可用性验收"),
            ("隔离备份恢复与重启演练", "pass；备份后业务指纹一致，可继续新增预报/签发/通知；重启后完整性、外键、审计链正常", "应用库与模型库在线备份、隔离目录恢复、随机回环端口、业务读写连续性、审计追加链", "单机脚本演练；非持续备份、异地灾备或大规模恢复，不提供 RTO/RPO 保证"),
            ("本地 Docker Linux 容器运行", "镜像从当前源码无缓存构建；应用与模型服务 healthy；真实 HTTP、调度、初态校正路径通过", "当前代码的可构建性、依赖锁定、容器内双服务启动等待、回环 API 端到端流程与数据持久化", "不等同于生产编排、资源限额压测、多副本高可用或安全认证；未覆盖新增控件的浏览器点击"),
        ],
        [3.35, 4.35, 5.0, 3.5],
        font_size=8.15,
    )
    body(doc, "真实 HTTP 路径证明应用与模型服务在真实进程中完成从受理到签发、更正的业务闭环；基础工作台脚本证明浏览器端与双进程服务联动；隔离恢复演练证明本地数据具备可备份、可恢复和恢复后继续业务的能力；容器运行证明当前源码及锁定依赖能够构建，并在独立 Linux 环境中以健康状态对外提供 API 服务。四类结果共同支撑“可运行、可复核、可追溯”的交付结论，但各自不跨越其边界。")
    body(doc, "新增调度、初态校正和受控删除通过后端集成测试、契约断言以及容器内的真实 HTTP 路径验证，具备服务端状态、权限、持久化与审计证据；基础工作台浏览器脚本的范围不包含这些控件的真实点击，因此不宣称新增控件已完成浏览器端到端验收。")

    H2(doc, "s64", "6.4 验收结论与适用边界")
    body(doc, "就二期交付目标而言，当前仓库具备可运行的业务代码、需求规格与接口契约、模型与业务测试、合成资料与基线、真实 HTTP 与浏览器端到端验证、隔离恢复脚本、Dockerfile/Compose 配置、版本化文档与报告。对照课程要求，M1–M5 五个必做均已实现并具备分层验证证据；基础工作台作为选做 O4 交付；实时校正 O1、超警自动判别与通知 O2、集合预报 O3 不在完成清单中，不作完成宣称。")
    body(doc, "但“完成课程必做”不等于“生产可用”，也不等于每个控件均已真实浏览器验收。当前适用边界包括：新增删除按钮、调度和校正前端控件没有新增真实浏览器 E2E；没有容量、并发、长稳或独立安全测试；通知仅覆盖本地/配置通道；恢复为单机离线脚本；自动调度为单实例 worker；数值精度只对四场合成历史资料负责；容器验证基于本地 Linux 环境，不提供高可用或灾备保证。本报告也不替代独立评阅、上线审批或服务等级协议。")
    callout(
        doc,
        "验收结论",
        [
            "在已声明范围内，系统达到“可运行、可复核、可追溯、可重复验证”的交付目标：82 项测试与 43 项子测试通过，综合覆盖率 84%，四场回归与静态门禁通过，真实 HTTP、基础工作台、备份恢复和本地容器运行验证通过。",
            "未覆盖的新增控件浏览器交互、容量与长稳、生产安全及真实业务资料精度，继续作为后续工作清晰保留，不以总体通过掩盖。",
        ],
    )


def chapter7(doc):
    H1(doc, "ch7", "第7章 课程要求对照与后续路线")
    body(doc, "对照课程第四讲的“必做”与“选做”口径，本章把系统能力直接映射到 M1–M5 与 O1–O4，区分已交付成果、已验证层级和尚未覆盖的质量属性，并给出后续演进的优先顺序。")

    H2(doc, "s71", "7.1 M1–M5 必做完成情况")
    cap(doc, "表 7-1 M1–M5 必做与成果对照")
    make_table(
        doc,
        ["必做", "课程要求与对应成果", "验证层级与边界"],
        [
            ("M1 数据入库与质控", "资料批次/事件入库、观测查询、质控告警、确认与通知自动化；批次与观测不可篡改。", "模型与后端测试验证约束、告警和查询；真实 HTTP 覆盖资料主路径；不宣称真实遥测接入。"),
            ("M2 预报流水线", "一键/定时起报、输入快照与参数版本、排队、模型调用、回放、失败与重试、结果落库。", "双进程真实 HTTP 覆盖主路径；容器 HTTP 覆盖定时调度与初态校正；基础 UI 可发起与查看。"),
            ("M3 结果管理", "预报查询、过程线对比、逐时段流量与指标展示、CSV 导出、回放与产品链。", "无头 Edge 覆盖预报列表/详情与基础回放；后端测试覆盖导出、过滤、回放与审计。"),
            ("M4 方案管理", "参数集与方案版本化、方案增删改、激活/切换/回滚、受控删除、历史保留与审计。", "契约与测试覆盖单活约束、切换/回滚、删除墓碑与引用保护；真实 HTTP 覆盖方案路径；不宣称新增删除控件已浏览器点击。"),
            ("M5 回放留痕", "输入—参数—模型—结果—产品链可追溯；不可变快照、产品与审计；历史回放。", "自动化验证快照、产品只读、审计链和留痕；真实 HTTP 与备份演练验证跨进程与恢复后追溯。"),
        ],
        [2.5, 6.6, 7.1],
        font_size=8.45,
    )
    body(doc, "对照可见：M1–M5 均有运行实现和分层验证证据。新增自动调度、持久化游标、前序成功约束、失败阻断与终态通知、排队任务初态校正、源场次与输入传递、方案受控删除，分别在需求 3.2、领域表 4-1/4-4、架构 5.4 与验证 6.1/6.3 中有对应落点。")

    H2(doc, "s72", "7.2 O1–O4 选做对照")
    cap(doc, "表 7-2 选做能力对照")
    make_table(
        doc,
        ["选做", "设计目标（课程第四讲）", "本项目状态与说明"],
        [
            ("O1 实时校正", "利用实测流量滚动校正模型状态后再应用到下一场预报", "未实现；排队任务初态校正是人工发起、版本化的初态修订，不是实时滚动校正，不计入 O1。"),
            ("O2 超警自动判别与预警", "依据水位或流量阈值自动判别警戒并生成预警通知", "未实现；系统只有资料质控告警和业务通知，不等同于超警自动判别预警，不计入 O2。"),
            ("O3 集合预报", "以多成员或概率集合形式预报并给出不确定性表达", "未实现；只有确定性和参数敏感包络展示，不等价于业务集合预报，不计入 O3。"),
            ("O4 基础工作台", "可用的角色工作台，承载方案、起报、结果、告警与审计等基础功能", "已交付；四角色界面、方案、预报、复核签发、告警与监控审计均可运行，并完成基础无头浏览器黄金路径验证。"),
        ],
        [2.65, 5.65, 7.9],
        font_size=8.55,
    )
    body(doc, "选做按同一标准单独判断：O4 基础工作台已实现并纳入交付范围；O1–O3 均未实现，不作完成宣称。现有通知、过程线、初态校正等能力不能被改换名称后计入选做项，这种区分保证课程对照的真实性。")

    H2(doc, "s73", "7.3 未覆盖项、风险与后续路线")
    cap(doc, "表 7-3 主要风险、未覆盖项与后续工作")
    make_table(
        doc,
        ["事项", "当前边界或风险", "建议的后续工作"],
        [
            ("新增调度/校正/删除控件浏览器 E2E", "后端契约、集成与真实 HTTP 已验证；未完成四角色、错误/冲突、响应式与可访问性浏览器测试", "以真实 Edge/Chromium 扩展四角色交互、异常、权限、键盘/窄屏与可访问性用例"),
            ("调度可靠性", "单实例 worker；依赖单机 SQLite；窗口合并、跨进程并发与跨时区规则未做长时间运行验证", "时钟跳变、重启恢复、多实例竞争、积压与告警演练；按需引入持久化队列与分布式调度"),
            ("容量与高可用", "非功能阈值是设计目标，未进行压测；单写者、进程内线程与单机卷限制扩展性", "参考硬件下并发/长稳/故障注入测试；多节点、高可用、备份与容量规划"),
            ("备份与容灾", "单机脚本演练；未验证持续自动备份、异地副本、故障切换、恢复时间与恢复点目标", "定时备份、异地加密副本、恢复演练自动化与告警，明确 RTO/RPO"),
            ("通知与安全", "本地/配置通道；缺少第三方 webhook 的签名/重试/死信演练与独立渗透、合规评审", "通道签名与回执、重试与死信观测；认证加固、权限评审、渗透测试与隐私审查"),
            ("数值适用性", "仅四场合成历史洪水；独立检验仅一场，峰现误差与参数可辨识性有限", "真实盲测资料、量级与峰现评估、不确定性集合、变更审批与回溯监控"),
            ("容器与生产编排", "本地 Compose 验证不等同于生产 Kubernetes、资源限额、多副本或故障演练", "生产编排清单、健康与资源探针、镜像供应链与发布回滚流程"),
        ],
        [3.70, 6.25, 6.25],
        font_size=8.25,
    )
    body(doc, "后续优先级是先扩充证据而不是继续堆叠功能：首先补齐新增控件的真实浏览器端到端、调度与备份恢复的故障路径及容量测量，再考虑生产队列、集中日志、单点登录/密钥管理与强安全加固。按照课程口径，O1 实时校正、O2 超警自动判别与消息联动、O3 集合预报仍是未实现的选做；O4 基础工作台的交付不能改变这一结论。")


def chapter8(doc):
    H1(doc, "ch8", "第8章 总结")
    body(doc, "青河流域洪水预报系统二期将经过验证的数值模型转化为完整、可追溯的业务系统。本章归纳主要成果、存在的不足与后续方向，并给出总体结论。")

    H2(doc, "s81", "8.1 主要成果")
    body(doc, "系统已经回答了四个核心问题：模型在什么输入和版本下得到什么结果、谁有权把它签发为正式产品、签发之后如何更正、失败如何重试与追责。围绕这些问题，二期形成了六项可验证的工程成果：")
    for lead, rest in (
        ("可信的数值基础：", "三水源新安江模型在不改变冻结资料与十六参数的前提下改善水量平衡；四场回归全部通过，最大 DC 降幅 1.478×10⁻⁵。"),
        ("受约束的业务闭环：", "四角色权限、资料质控、方案与修订、手工/自动起报、异步计算、回放、复核签发、更正、通知与审计贯通运行，真实 HTTP 验证了跨进程主路径。"),
        ("可治理的数据模型：", "不可变快照、版本化方案与产品、线性更正链、幂等键、追加审计和受控删除在 23 张表与 23 个触发器中落地。"),
        ("可运行的智能调度：", "每日/汛期模式、持久游标、槽位幂等、前序成功约束、失败阻断与终态通知，以及排队任务初态校正，具备后端集成与容器真实 HTTP 证据。"),
        ("可使用的角色工作台：", "基础工作台覆盖四角色登录、方案、起报/复核、回放、告警与审计；无头 Edge 42 项断言、9 张截图、零控制台与资源错误。"),
        ("可重复的工程验证：", "82 项自动化测试、43 项子测试、84% 综合覆盖率；四场回归、契约、静态与文档检查通过；隔离备份恢复和本地容器运行通过。"),
    ):
        bullet(doc, lead + rest, bold_lead=lead, size=10.0)

    H2(doc, "s82", "8.2 不足与展望")
    body(doc, "系统仍处在单机、本地验证与合成资料范围内。新增调度、初态校正、删除控件尚无真实浏览器端到端验收；调度器为单实例；备份为隔离脚本演练；数值结论仅来自四场历史洪水；容量、长稳、跨浏览器、独立安全与生产灾备均缺少证据。这些不足不是对既有成果的否定，而是明确下一步工作的起点。")
    body(doc, "后续演进应以真实证据驱动：先补新增控件的浏览器交互、调度与恢复故障路径和容量测量，再引入生产队列、集中日志、单点登录、密钥管理和强安全加固；数值方面以更多独立洪水、不确定性分析与业务反馈扩展适用性。每一步变更都应通过版本化契约、回归测试、迁移与文档同步保持系统可解释、可审计。")

    H2(doc, "s83", "8.3 结论")
    body(doc, "对照课程要求，大作业二期 M1–M5 五个必做均有可运行实现和分层验证证据，O4 基础工作台已交付，O1–O3 未实现且不作完成宣称；此外相较基础平台补齐了自动调度、上游初态校正、失败阻断与终态通知、备份恢复与本地容器、以及方案受控删除等成果。")
    body(doc, "系统以可追溯的数值与业务数据、受约束的状态流转和可重复的验证，实现了从模型计算到正式产品的工程闭环。本报告以成果、能力和验证证据为主线，正文、代码、契约与实测数据相互对应；对已实现能力的肯定、对验证缺口的克制、对未覆盖项的不宣称，共同构成这份总结的可信边界。")


def references(doc):
    H1(doc, "refs", "参考文献")
    body(doc, "以下课程讲义、教学数据与项目文档为本报告中的概念、方法及事实依据；一期内核与资料来自课程工作包，二期工程材料以当前仓库及版本化文档为准。")
    refs = [
        "河海大学《软件工程》课程组. 领域软件工程：第 1 讲 流域水文学基础与水文数据[Z]. 课程讲义.",
        "河海大学《软件工程》课程组. 领域软件工程：第 2 讲 新安江模型[Z]. 课程讲义.",
        "河海大学《软件工程》课程组. 领域软件工程：第 3 讲 数字孪生流域[Z]. 课程讲义.",
        "河海大学《软件工程》课程组. 领域软件工程：第 4 讲 模型系统落地[Z]. 课程讲义.",
        "河海大学《软件工程》课程组. 青河流域洪水预报数据包（教学用虚拟数据·学生版）[DS]. 课程资料.",
        "Qinghe Phase 2 Workpack. 青河流域洪水预报系统（二期）README、需求、架构、测试、运行文档与证据索引[Z]. 仓库当前版本.",
        "赵人俊. 流域水文模拟：新安江模型与陕北模型[M]. 北京: 水利电力出版社.",
    ]
    for i, text in enumerate(refs, 1):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.75)
        p.paragraph_format.first_line_indent = Cm(-0.75)
        p.paragraph_format.space_after = Pt(8)
        p.paragraph_format.line_spacing = 1.35
        add_run(p, f"[{i}]  ", size=10.2, bold=True, color=TEAL)
        add_run(p, text, size=10.2)
    source_note(doc, "说明：参考文献仅列概念、课程资料与工程来源，报告内容以当前版本实测与仓库文档为准。")


def build(page_map=None, output=None):
    global _BM_ID
    _BM_ID = 100
    doc = setup_document()
    page_map = page_map or {}
    cover(doc)
    abstract(doc)
    preface(doc)
    toc(doc, page_map)
    chapter1(doc)
    chapter2(doc)
    chapter3(doc)
    chapter4(doc)
    chapter5(doc)
    chapter6(doc)
    chapter7(doc)
    chapter8(doc)
    references(doc)
    dest = Path(output) if output else DOCX
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc.save(dest)
    print(f"REPORT_BUILT {dest} pages_map={len(page_map)}/{len(TOC_ENTRIES)}")
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page-map", type=Path, default=MAP_FILE)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    page_map = {}
    if args.page_map.exists():
        page_map = json.loads(args.page_map.read_text(encoding="utf-8"))
    build(page_map, args.output)


if __name__ == "__main__":
    main()

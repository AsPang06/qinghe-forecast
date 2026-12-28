#!/usr/bin/env python3
"""Build the date-neutral, course-aligned Phase-2 summary report (v2.2).

This is the active report builder. It describes the current mainline, aligns
the completion account with the fourth lecture's required M1-M5 outcomes, and
adds the controlled deletion of unused schemes. Visible report text uses
release/phase labels, never calendar dates. Frozen report versions and their
builders are kept in Git history rather than in the current tree.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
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
    ROOT,
    TEAL,
    add_figure,
    add_page_field,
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
    rich_body,
    source_note,
)

DOCX = REPORT / "青河流域洪水预报系统（二期）总结报告_v2.2.docx"
TITLE = "青河流域洪水预报系统（二期）总结报告"
VERSION = "v2.2"
DRAFT_TAG = "课件对齐定稿版 · v2.2"
ABSTRACT_TEXT = (
    "针对青河流域洪水预报中科研脚本难以支撑业务协同、留痕与复算的问题，本报告以已验证的三水源新安江模型为一期基础，"
    "总结二期从需求、领域模型到系统实现、验证与运维边界的完整工作。系统面向管理员、预报员、值班长和巡检员，"
    "提供资料质控、方案版本治理与未使用方案受控删除、手工与定时起报、不可变输入快照、排队任务初态校正、异步计算、回放、签发与更正、"
    "通知投递、日常监控和全链审计。水文方面在不改冻结资料和十六个参数的前提下修正不透水面积蓄水记账，四场回归均通过。"
    "对照第四讲，课件M1–M5五个必做均有运行实现和分层验证证据；基础工作台作为选做O4交付，O1–O3不作完成宣称。"
    "当前工作树复跑结果为八十二项自动化测试、四十三项子测试通过，语句与分支综合覆盖率百分之八十四；静态检查、"
    "轻量契约、四场回归及文档和报告检查通过。既有双进程真实HTTP、无头浏览器黄金路径、隔离备份恢复和托管CI记录"
    "按各自范围归档。结论限于本机、单机服务、归档运行与合成历史资料；新增删除、调度与校正控件尚无新增真实浏览器端到端验收，"
    "系统也不等同于生产高可用平台。"
)

TOC_ENTRIES = [
    ("abstract", "摘要", 0),
    ("preface", "报告编制说明", 0),
    ("ch1", "第1章 项目背景与二期目标", 0),
    ("s11", "1.1 一期成果与二期命题", 1),
    ("s12", "1.2 二期总体目标", 1),
    ("s13", "1.3 交付范围与版本关系", 1),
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
    ("s51", "5.1 从目标分层到实际落地", 1),
    ("s52", "5.2 部署单元、模块职责与存储", 1),
    ("s53", "5.3 起报主流程与异步执行时序", 1),
    ("s54", "5.4 自动调度、初态校正与通知", 1),
    ("s55", "5.5 回放、导出、备份恢复与交付闭环", 1),
    ("s56", "5.6 契约一致性与验证边界", 1),
    ("ch6", "第6章 实施、测试与验收", 0),
    ("s61", "6.1 交付范围与数值修复", 1),
    ("s62", "6.2 自动化测试与环境", 1),
    ("s63", "6.3 数值回归与质量门禁", 1),
    ("s64", "6.4 契约、静态检查与缺陷闭环", 1),
    ("s65", "6.5 真实HTTP、浏览器与交付演练", 1),
    ("s66", "6.6 验收结论与适用边界", 1),
    ("ch7", "第7章 未完成工作与二期后续路线", 0),
    ("s71", "7.1 最终完成清单", 1),
    ("s72", "7.2 已归档的界面验收及其边界", 1),
    ("s73", "7.3 剩余风险、未验收项与后续路线", 1),
    ("ch8", "第8章 总结与反思", 0),
    ("s81", "8.1 课件必做 M1–M5 完成情况", 1),
    ("s82", "8.2 交付包、协作方式与问题闭环", 1),
    ("s83", "8.3 不足、展望与结论", 1),
    ("refs", "参考文献", 0),
]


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
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_run(header, "青河流域洪水预报系统（二期）  /  总结报告（v2.2 课件对齐定稿版）", size=8, color=MUTED)
    para_border(header, "bottom", GRID, "4", "4")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_run(footer, DRAFT_TAG + "    ·    ", size=8.5, color=MUTED)
    add_page_field(footer)
    para_border(footer, "top", GRID, "4", "4")
    pg = OxmlElement("w:pgNumType")
    pg.set(qn("w:start"), "0")
    section._sectPr.append(pg)
    props = doc.core_properties
    props.title = TITLE + "（v2.2 课件对齐定稿版）"
    props.subject = "二期总结报告：对照第四讲大作业要求，说明当前实现、数据、架构、验证证据与边界"
    props.author = "青河流域洪水预报系统二期工作包"
    props.keywords = "新安江模型; 洪水预报; 二期; 自动调度; 初态校正; OpenAPI; 回归基线"
    props.comments = "v2.2 课件对齐定稿版：按当前工作树和第四讲必做/选做要求统一实现与验证口径，使用阶段与版本标识，不写具体日历时间。"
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
    add_run(p, "课件对齐定稿版 v2.2", size=14, bold=True, color=GOLD)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.3
    add_run(p, "一期基础 · 需求规格 · 领域数据 · 落地架构", size=16, color=INK)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(58)
    para_border(p, "bottom", GOLD, "18", "8")
    add_run(p, "从已验证的数值内核，走向可追溯、可验证、可运维的业务闭环", size=11, color=MUTED)
    meta = [
        ("文件编号", "QH–P2–REPORT–001"),
        ("版本 / 修订", "v2.2  /  课件对齐定稿"),
        ("报告状态", "最终提交版：摘要、第 1–8 章、参考文献；按当前工作树统一实现、数据与证据口径"),
        ("编制单位", "二期夜间工作包"),
        ("阅读范围", "项目交付与内部评审；本机与归档证据不等同于生产上线结论"),
    ]
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    from report_common import cell_margins, cell_shading, prevent_row_split, table_borders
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
    add_run(p, "内部资料  ·  课件对齐定稿版 v2.2  ·  代码与归档证据以仓库当前提交及交付索引为准", size=8.5, color=MUTED)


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
    add_run(p, ABSTRACT_KEYWORDS + "；自动调度；初始状态校正", size=10.5, color=INK)


def preface(doc):
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(14)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "报告编制说明", size=24, bold=True, color=DEEP)
    callout(doc, "一页读懂：v2.2 课件对齐定稿版交付了什么，哪些仍不能宣称", [
        "当前实现：在已验证的模型服务和业务纵切之上，交付四角色权限、资料质控、方案治理与受控删除、手工与自动起报、异步模型作业、不可变快照与可回放预报、值班长签发与更正、通知入箱投递、监控审计和工作台；并补齐每日/汛期滚动调度、排队任务初态校正、单机备份恢复演练及容器与托管 CI 闭环配置。对照第四讲，M1–M5五个必做均有可运行实现；O4基础工作台已交付，O1–O3不作完成宣称。",
        "当前验证：在课件对齐后的工作树复跑，pytest 82 passed、43 subtests passed，0 failed / 0 skipped；src 分支覆盖率 84%（3267 statements / 435 missed）；Ruff、轻量契约、四场冻结回归与文档/报告结构检查通过。基础业务的真实双进程 HTTP、无头 Edge 42 项断言及 9 张截图、隔离备份恢复、Linux 容器 HTTP 与 CI 结果按归档范围引用。",
        "仍不能宣称：新增删除按钮、调度表单、游标展示与初态校正交互尚无新增真实浏览器端到端验收；容量压力、长稳、高并发、跨浏览器、独立渗透、真实第三方 webhook、生产自动定时备份、异地灾备与高可用未验收。单机 SQLite 与进程内工作线程不是生产平台，本稿也不冒称独立第三方评审或生产上线结论。",
    ])
    heading2(doc, "编制目的与完成范围")
    body(doc, "本报告把一期已证明什么、二期应做什么、领域对象如何受约束、当前真正建成了什么写成可追溯的文字。早期讨论稿完成背景、需求与领域草稿；阶段交付稿补入实现、验收、截图与路线；前版冻结稿完成基础平台的端到端取证。此后交付补强闭合了备份恢复与托管 CI，应用功能增量补齐自动调度和排队初态校正。v2.2 以第四讲第43–47页为验收镜面：必做按数据入库与质控、预报流水线、结果管理、方案管理、留痕逐项对照；选做单独列出，不把选做实现计入必做，也不把报告文字当作代码或验收的替代。", size=9.4, after=2)
    heading2(doc, "事实口径")
    bullet(doc, "数值结果来自冻结资料与当前内核的回归复跑；没有重新率定参数、新增实测资料或开展在线预报试验。高 DC 是四场历史资料的复现展示，不是任意洪水的精度保证。", size=9.0, after=1, line_spacing=1.18)
    bullet(doc, "实测分为三类：当前工作树的本地复跑；交付归档中的真实双进程 HTTP、无头 Edge、备份恢复和容器验收；托管 Linux runner 的归档 CI 与容器作业。三类证据的环境、对象和覆盖范围不同，不互相替代。", size=9.0, after=1, line_spacing=1.18)
    bullet(doc, "性能阈值和业务时间线是需求目标，不是已全部完成的容量承诺；归档界面截图与日志中的原始日期字段属于运行产物，本报告正文、表题与来源只使用阶段、版本和角色称谓。", size=9.0, after=1, line_spacing=1.18)
    bullet(doc, "新增自动化主要走后端 TestClient 与临时数据库；旧的无头 Edge 黄金路径不点击新调度/校正控件，因此后端通过不等于新增界面已获浏览器验收。", size=9.0, after=1, line_spacing=1.18)
    heading2(doc, "版本与修订记录")
    caption(doc, "表 0-1  本稿版本记录")
    make_table(doc, ["版本", "定位", "主要变化", "状态"], [
        ["v0.1", "背景与需求草稿", "完成第 1–2 章，建立数值基线与契约取证", "归档"],
        ["v0.2", "领域讨论稿", "补入需求、领域模型和设计约束", "归档"],
        ["v0.3", "阶段设计稿", "补入阶段性物理设计、架构与时序证据", "归档"],
        ["v1.0", "阶段交付稿", "水量平衡修复、自动化、真实 HTTP/UI 与测试报告", "归档"],
        ["v2.0", "冻结交付基线", "补齐摘要、总结与参考文献；完成基础业务平台盘点", "归档"],
        ["v2.1", "同步定稿版", "按工作树纳入交付补强与 v0.2.0，去具体日历时间并统一数据口径", "归档"],
        ["v2.2", "课件对齐定稿版", "按第四讲课件必做/选做重排完成情况；补方案受控删除；更新验证读数；历史版本保留", "当前交付"],
    ], [1.15, 2.6, 10.05, 2.2], font_size=8.1)
    source_note(doc, "注：本表不虚填人员姓名、审批日期或审批结论；自动化与归档证据不等于外部独立评审或生产验收。")


def toc(doc, page_map):
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(4)
    para_border(p, "bottom", TEAL, "22", "6")
    add_run(p, "目  录", size=21, bold=True, color=DEEP)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    add_run(p, "CONTENTS", size=8.0, bold=True, color=GOLD)
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    for key, title, level in TOC_ENTRIES:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.0 if level == 0 else 0.62)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 0.89 if level == 0 else 0.86
        p.paragraph_format.tab_stops.add_tab_stop(Cm(16.45), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        add_run(p, title, size=9.7 if level == 0 else 8.4, bold=(level == 0), color=DEEP if level == 0 else INK)
        add_run(p, "\t", size=8.8, color=MUTED)
        add_run(p, str(page_map.get(key, "00")), size=8.8, bold=(level == 0), color=TEAL if level == 0 else MUTED, font=FONT)


def chapter1(doc):
    first = heading1(doc, "第1章 项目背景与二期目标")
    first.paragraph_format.page_break_before = True
    body(doc, "青河流域洪水预报系统的二期，不是另起一套水文模型，而是在一期已验证的数值内核和资料上，补齐从资料接入到正式产品的工程闭环。本章说明一期成果为何需要二期承接、二期要解决什么问题，以及当前交付实际到了哪一步。")
    heading2(doc, "1.1 一期成果与二期命题")
    body(doc, "一期形成了可复算的模型、率定检验指标与历史事件回放能力。然而“模型在本机算得准”与“预报业务能据此签发正式产品”之间仍有工程距离：谁可以发起计算、使用哪一版资料和参数、草稿由谁复核、谁能够签发、签发后如何防止改动、失败后如何重试，都需要由业务系统明确规定并留痕。")
    caption(doc, "表 1-1  一期与二期的能力重心")
    make_table(doc, ["关注点", "一期已形成的基础", "二期补齐的能力"], [
        ["数值计算", "新安江模型前向计算、精度指标与率定检验", "原样复用后可回归的内核；独立模型服务承接计算，不把算法改写成接口逻辑"],
        ["资料与参数", "四场洪水过程、初始参数、边界特征值与组合情景", "资料批次与输入快照可追溯；参数与模型按名称、版本显式冻结"],
        ["预报流程", "研究脚本、文件、图表与本地计算", "受理、排队、执行、成功或失败、回放、复核、签发与更正的显式状态"],
        ["责任与审计", "一期资料与结果可人工复核", "四类角色分权；关键动作追加审计；正式产品不可变，更正另立并指向原产品"],
        ["使用方式", "面向分析研究的本机工作包", "浏览器工作台、统一 HTTP/JSON 契约、应用数据库与独立模型进程"],
    ], [2.15, 5.7, 8.35], font_size=9.0)
    source_note(doc, "说明：一期指标只代表冻结资料与参数下的复现；二期工程能力也不把合成资料结果转化为真实防洪依据。")
    body(doc, "因此，二期的主线命题是：在保持一期数值信誉的前提下，把模型输出变成有来源、有责任、有状态、可更正、可审计的预报产品。难点不仅是接口和页面，更是资料版本、算法版本、业务状态与审计在并发、重试、超时和更正等情况下仍然一致。")
    heading2(doc, "1.2 二期总体目标")
    body(doc, "二期以“可复现、可约束、可追责、可演进”为方向，目标由业务角色、流程、数据事实与技术分层共同约束：")
    bullet(doc, "原始观测与已签发事实只追加不改写；一次计算绑定输入快照、参数集与模型版本；正式产品保存内容摘要与版本关联。", bold_lead="资料到产品的全链路可追溯：")
    bullet(doc, "预报员发起与回放；值班长复核签发并校正排队任务初态；管理员治理方案但不能越权签发；巡检员查看并确认异常。", bold_lead="权限内建于用例：")
    bullet(doc, "模型超时、失败、退回、更正、调度失败阻断、幂等重放与通知重试都有显式结果、受限重试或终端原因，不用静默覆盖替代。", bold_lead="异常是业务流程的一等状态：")
    bullet(doc, "应用模块化单体与独立模型服务解耦，业务库与模型运行分离；以版本化契约、ADR、回归门禁、备份恢复与 CI 支撑持续演进。", bold_lead="可靠性与进化并重：")
    body(doc, "当前形态是“模块化单体 + 独立模型服务 + 静态浏览器工作台 + 单机 SQLite”。自动调度和初态校正已进入契约、存储、服务、工作台入口与自动化测试；其验证深度与生产平台仍有清楚边界。")
    heading2(doc, "1.3 交付范围与版本关系")
    body(doc, "项目采用小步交付、逐步增加证据的做法。v2.0-final 是一个不可移动的冻结发布标识，其报告只覆盖当时基础业务平台及其本机证据；它不自动代表之后主线的全部功能与验证。当前工作树保留该发布历史，同时包含交付补强、应用功能增量 v0.2.0 和课件对齐补强。v2.1 保留为前一版同步稿；本报告 v2.2 按第四讲正式要求重排完成情况，并纳入本次受控删除能力，是当前交付口径。")
    caption(doc, "表 1-2  当前口径下的交付层次")
    make_table(doc, ["层次", "内容", "当前可核实的状态"], [
        ["数值与资料", "冻结参数/黄金资料、三水源模型、四场回归、水量平衡修复", "当前工作树复跑 4/4 PASS；未重新率定、未新增实测资料"],
        ["基础业务平台", "RBAC、方案、起报、回放、签发更正、质控、通知、监控审计、工作台、Compose 定义", "本地自动化与静态门禁通过；真实 HTTP/UI 黄金路径有交付归档，证明基础业务路径"],
        ["交付补强", "单机两库在线备份与恢复重启演练、本机离线增量容器实跑、托管 CI 干净构建与恢复作业", "归档显示恢复、容器 HTTP 和 CI 作业通过；Windows 本机联网构建失败记录保留"],
        ["功能增量 v0.2.0", "daily/flood_season 自动调度、持久游标、失败阻断/终态通知、queued 初态校正、工作台入口", "后端自动化、静态契约与 CI 归档通过；新增浏览器交互没有新增真实端到端断言"],
        ["课件对齐补强", "第四讲M1–M5/选做逐项复核；方案登记后的受控墓碑删除、引用保护和审计", "3 项新增删除测试及全量 82 项通过；原行与修订保留；新按钮尚无真实浏览器验收"],
        ["同步文档", "本报告 v2.2、README、测试说明、检查器与交付索引", "按当前工作树重建并核对目录、锚点、指标及日期无关口径"],
    ], [2.2, 7.05, 6.95], font_size=8.45)
    callout(doc, "不作出的声明", [
        "没有重新率定、在线预报试验或真实洪水精度承诺；原始运行证据属于哪个阶段仍按该阶段范围解释。",
        "不把已归档的基础界面验收外推到新增调度/校正表单，不把单机恢复演练外推为生产灾备，不把托管 runner 通过外推为容量或安全认证。",
    ], fill=PALE_GOLD, accent=GOLD, title_color="7A5713")


def chapter2(doc, src_assets):
    first = heading1(doc, "第2章 一期基础与局限")
    first.paragraph_format.page_break_before = True
    body(doc, "二期设计建立在一期真实能力之上。本章回答一期证明了什么、这些证据能够支撑二期到何种程度，以及为什么工程改造仍必须受冻结基线与回归门禁约束。")
    heading2(doc, "2.1 数值内核与冻结资料")
    body(doc, "一期数值内核以 Python 实现新安江模型前向计算、指标计算与资料质控。二期先原样复制内核并以哈希记录基线，后在质量收口中修正水量平衡的不透水面积蓄水记账；修正不改变冻结资料、十六个参数或率定结论，并以四场回归验证数值保持。模型输入为降雨、蒸发与初始状态，校准参数集 calib-2023A 是一期最佳率定结果，initial-v0 为初值对照。")
    caption(doc, "表 2-1  二期冻结的参数与资料资产（节选）")
    make_table(doc, ["资产", "版本/内容", "作用"], [
        ["率定参数", "calib-2023A；16 个参数；YAML 带版本与来源", "四场回放的默认参数与回归比较基准"],
        ["初值参数", "initial-v0；初值参数与初始状态", "展示未率定参数与率定结果的差异，保留初始条件"],
        ["黄金事件", "event1–event4；逐时段降雨、蒸发、实测出口流量", "event1–3 为率定期，event4 为独立检验，不参与率定"],
        ["辅助资料", "流域信息、事件索引、防汛特征值、组合情景、一期输出", "保留研究上下文与率定证据，供追溯"],
        ["完整性清单", "manifest.json（逐文件 SHA-256）；baseline.json（指标与门禁参考）", "黄金测试核对冻结资料与基线"],
    ], [2.45, 7.25, 6.5], font_size=8.9)
    source_note(doc, "来源：configs/params/qinghe/、data/golden/。黄金资料按只读事实管理；更新必须走版本变更与评审，不能为迎合分数直接改基线。")
    heading2(doc, "2.2 一期率定与独立检验结果")
    body(doc, "一期以三场洪水率定参数，并以未参与率定的 event4 做独立检验。下表汇总一期冻结确定性回放指标。")
    caption(doc, "表 2-2  四场历史事件一期结果（calib-2023A）")
    make_table(doc, ["事件", "用途", "DC", "RMSE\n(m³/s)", "KGE", "洪峰实测 / 模拟\n(m³/s)", "洪峰\n误差", "峰现时差\n(h)"], [
        ["event1", "率定 1", "0.999738", "1.215", "0.995759", "274.10 / 270.25", "−1.40%", "0.0"],
        ["event2", "率定 2", "0.998388", "9.159", "0.996969", "853.10 / 869.46", "+1.92%", "0.0"],
        ["event3", "率定 3", "0.999730", "3.012", "0.998195", "690.50 / 694.25", "+0.54%", "0.0"],
        ["event4", "独立检验", "0.999056", "3.497", "0.986095", "403.00 / 409.56", "+1.63%", "6.0"],
    ], [1.65, 1.9, 2.0, 1.65, 1.9, 3.4, 1.7, 1.8], align=["center"] * 8, font_size=8.55)
    source_note(doc, "数据来源：data/golden/baseline.json（一期冻结结果）。正洪峰误差表示模拟偏高；精确数值以基线 JSON 为准。")
    body(doc, "四场 DC 均高于 0.999、KGE 高于 0.986，说明在给定资料和参数下模型对洪水过程与洪峰量级有较强复现能力；洪峰误差绝对值在 0.54%–1.92% 之间。图 2-1 显示率定期过程贴合紧密，率定参数相对初值参数在峰值与退水形态上改善明显。")
    add_figure(doc, src_assets / "fig2-1-phase1-calibration.png", 12.7,
               "图 2-1  一期率定期三场洪水：实测流量、率定参数模拟与初值参数模拟",
               "图片来源：一期率定输出图，二期仅留档，未改数值。")
    body(doc, "独立检验更接近未见资料的使用语境。event4 确定性回放 DC 为 0.999056、KGE 为 0.986095，洪峰模拟偏高 1.63%；图 2-2 同时给出一期行为参数集的 5%–95% 包络。单个事件成功不等于广泛泛化，峰现时差 6 h 尤其需要与高 DC 一起阅读。")
    add_figure(doc, src_assets / "fig2-2-phase1-validation.png", 15.2,
               "图 2-2  一期独立检验 event4：确定性模拟、初值对照与行为参数集包络",
               "图片来源：一期率定输出图，二期仅留档，未改数值。")
    heading2(doc, "2.3 二期回归基线与验证")
    body(doc, "二期把一期四场结果固化为参考，规定每场 DC 相对参考下降不得超过 0.01。初建基线时重跑与冻结参考一致；后经水量平衡记账修复，当前工作树重跑出现极小差异，但四场都远在门限内并通过。下表同时列当前值与参考值，避免把早期“零差异”快照误读为现值。")
    caption(doc, "表 2-3  当前工作树回归门禁实测")
    make_table(doc, ["事件", "当前 DC", "冻结参考 DC", "DC 变化\n(当前−参考)", "RMSE", "门限", "结论"], [
        ["event1", "0.99973309", "0.99973805", "−4.959e-06", "1.227", "≤ 0.01", "PASS"],
        ["event2", "0.99838818", "0.99838771", "+4.761e-07", "9.158", "≤ 0.01", "PASS"],
        ["event3", "0.99971539", "0.99973017", "−1.478e-05", "3.094", "≤ 0.01", "PASS"],
        ["event4", "0.99906088", "0.99905639", "+4.490e-06", "3.488", "≤ 0.01", "PASS"],
    ], [1.65, 2.35, 2.35, 2.65, 1.65, 1.55, 1.65], align=["center"] * 7, font_size=8.6)
    source_note(doc, "来源：当前工作树 tests/regression.py 实测 JSON 与 data/golden/baseline.json。门禁比较精度下降；event3 当前值略高于参考并不表示人为调参。四场为虚拟历史资料复现，不构成真实洪水或在线精度承诺。")
    heading2(doc, "2.4 一期能力的局限")
    rich_body(doc, "（1）证据边界：样本小、结果依赖历史条件。", "率定仅三场、独立检验仅一场，聚合指标衡量给定资料上的拟合与复现，无法保证极端组合、下垫面变化或新量级洪水。event4 的峰值偏差与峰现时差说明高 DC 不能替代对极值、时机与不确定性的审查；参数存在等效性。")
    rich_body(doc, "（2）工程边界：有研究能力，不等于有业务系统。", "一期以脚本、文件、图表为主，未形成四角色身份与权限，也未把资料、快照、方案、草稿、正式产品和审计组织成受约束的事务状态机。本机可运行不等于可协同、故障恢复或可信签发。")
    rich_body(doc, "（3）演进边界：研究基线不是生产保障。", "冻结清单可防无意改坏数值，但本身不提供在线变更审批、容量、备份恢复与监控告警。质控在一期是研究检查，接入业务流程还需异常分级、通知、确认与追踪。")
    heading2(doc, "2.5 对二期的启示")
    bullet(doc, "把已验证部分固化：先建立哈希、版本和回归门禁，再开发适配层；即使为修复质量问题改内核，也必须保留可复验的数值证据。", bold_lead="把已验证部分固化：")
    bullet(doc, "把“人、状态、证据”放到模型外面：模型只回答指定输入与参数下算得怎样；权限、冻结、产品与更正由应用服务、数据约束和同事务审计保证。", bold_lead="把“人、状态、证据”放到模型外面：")
    bullet(doc, "用接口与契约隔离变化：以 OpenAPI、版本引用和独立模型服务划分边界，前端、业务流程与数值后端分别演进和验收。", bold_lead="用接口与契约隔离变化：")
    bullet(doc, "把不确定性写进交付：新增资料、重新率定、升级模型或上线评估时，同时报告更多场次、峰现时差、不确定性和适用条件。", bold_lead="把不确定性写进交付：")


def chapter3(doc):
    first = heading1(doc, "第3章 需求规格说明")
    first.paragraph_format.page_break_before = True
    body(doc, "本章依据《二期软件需求规格说明》整理，把目标行为写成可设计、可实现、可验收的叙述。它回答系统应当做什么、达到什么程度算合格；已实现程度及证据另见后文。冻结需求正文与后续增补附录并存，增补不得被误读为对原基线的任意改写。")
    heading2(doc, "3.1 范围、角色与权限边界")
    rich_body(doc, "目标与范围。", "在青河流域（虚拟教学流域，F=2000 km²，Δt=6 h）把新安江率定与预报引擎工程化为可查询、可预报、可复核、可签发、可审计的 Web 系统。范围覆盖资料接入质控、参数与方案、异步起报与回放、产品治理、监控审计、通知及容器化定义。")
    rich_body(doc, "合同边界。", "参数率定流程重做、真实遥测设备接入、真实短信或政务网关、集合预报与防汛阈值预警不在本期范围。系统使用虚拟合成资料，高 DC 只证明模型与资料一致性，不能作为真实防洪决策依据。")
    caption(doc, "表 3-1  角色职责与权限边界")
    make_table(doc, ["角色", "主要职责", "权限边界"], [
        ["预报员", "查看数据，发起和查看预报，执行回放与调度配置内的起报", "可创建预报、回放及登记带调度配置的方案；不得激活方案、审核签发或校正初态"],
        ["值班长", "复核过程线与指标，填写意见；通过则签发；对排队任务校正初态", "可签发、退回与更正；仅 queued 方可校正；不得绕过失败或状态门槛"],
        ["系统管理员", "维护用户，登记方案，激活、停用、回滚、受控删除未使用方案并查看审计", "不得修改已签发产品或审计，不自动获得签发权限或初态校正权限；活动或已投入使用方案不可删"],
        ["系统巡检员", "查看健康、任务、质控告警与日监控", "只读；可确认告警留痕，不得改业务数据或签发"],
        ["模型服务", "执行模型任务并返回结果", "仅受应用服务以内网凭据调用；无业务数据库或用户身份，不得签发或改方案"],
    ], [1.7, 6.25, 8.25], font_size=8.8)
    body(doc, "权限由服务端集中强制：预报员与管理员都能写，但不是同一种写权限；签发与初态校正限定值班长；只有管理员可删除方案，且只允许未使用、非活动的对象；巡检员确认告警只追加审计，不删除异常事实。模型服务是系统角色，不是可登录的人类值班角色。")
    heading2(doc, "3.2 功能需求与验收口径")
    rich_body(doc, "UC1 查看数据与历史回放（预报员）。", "按场次查看雨量、蒸发、实测流量及质控状态；选方案与 event1–event4 发起回放，展示过程线、DC、RMSE、洪峰、峰现与径流深误差，支持导出。AC1：四场各 40 时段可查；缺测/异常有明确状态，不补零冒充观测；相同快照、版本重算一致，导出与接口/页面一致。")
    rich_body(doc, "UC2 参数与方案管理（管理员）。", "选不可变参数与模型版本，登记手工或自动调度方案，激活、停用、回滚、删除未使用方案并查看调度配置/游标与审计。删除采用受控墓碑：仅管理员可请求，须带原因和幂等键；只允许非活动且从未产生预报或调度槽位的方案，删除后从正常列表/详情/调度入口隐藏，原方案行、修订、历史预报、调度记录和审计均保留，墓碑不可更新或删除。AC2：参数校验失败拒绝；每流域至多一个活动方案；切换、回滚、删除均原子留痕；越权删除返回 403；使用中方案删除返回 409 且无副作用；同键同载荷重放首次结果，同键异载荷拒绝；旧版本不覆盖；调度模式与窗口配置受契约校验。")
    rich_body(doc, "UC3 模型预报（预报员或系统调度）。", "在活动方案、参数与资料可用时，选择场次或窗、优先级或自动调度输入，受理后立即返回编号；任务经排队→运行→成功/失败。成功后提供雨量、蒸发、模拟流量、R/E、蓄水量、末态及历史误差。值班长可在排队未认领阶段校正初态。AC3：合法状态迁移；缺输入或非法参数不得运行；同输入版本结果确定；未来无实测时指标 NA；失败不产生可签发产品；幂等至多一个任务；调度不越过失败前序。")
    rich_body(doc, "UC4 资料质控与告警（巡检员/值班员）。", "入库前检查必填列、时间可解析、缺测或负雨量/蒸发/流量、时间回退与间隔异常；生成带场次、时段、列、规则、严重级别的告警并通知；确认留痕。AC4：异常不静默进入模型；通知可检索且重试/送达状态可核；确认含人员与时间，原始值不变。")
    rich_body(doc, "UC5 复核、签发、更正与留痕（值班长）。", "复核版本、快照摘要、过程线和意见；可退回；通过形成含签发人、时间、意见与内容摘要的不可变产品；错误结果须由另一成功草稿签发更正，并显式引用原产品。AC5：预报员/巡检员签发返回 403，未成功任务返回 409；产品不可改删；更正目标须存在、已签发、同流域、不同预报且为链尾，不合法引用无副作用；连续更正为线性链，同目标并发至多一成功；首次签发写 PRODUCT_ISSUED，更正写 PRODUCT_CORRECTION_ISSUED，摘要包含引用；幂等重放不产生第二份产品或审计。")
    heading2(doc, "3.3 业务时间线")
    body(doc, "需求给出的是一条目标运行节奏，用于把权限、任务时限与复核责任落到班次，并非模型对真实洪水的预见期承诺。业务统一按 Asia/Shanghai 展示与调度，接口时间采用带偏移 ISO-8601；这些相对业务时刻与执行耗时阈值不是本报告的交付日期。")
    caption(doc, "表 3-2  业务时间线目标与可验证动作")
    make_table(doc, ["相对时刻", "责任角色", "必须完成并可验证的动作"], [
        ["T−30 至 T−10 min", "接入、巡检", "接收并质控本时段资料；异常告警，未澄清不得进入正式预报"],
        ["T−10 min", "预报员、调度", "选活动方案与资料窗，提交预报并取得任务号"],
        ["T−10 至 T−5 min", "模型服务", "完成计算并留存结果；失败显式标记且不得签发"],
        ["T−5 至 T min", "值班长", "复核版本、过程线、指标与质控；通过签发，否则退回"],
        ["T 发布时刻", "值班长、系统", "产生带签发人、时间、意见和快照指纹的不可变产品"],
        ["T+6 h", "调度", "下一轮资料到达后滚动运行；产品不原地改写，新结果另立版本"],
        ["洪水后 24 h 内", "预报员、值班长", "用原快照回放并分析误差与方案表现，结论入审计或报告"],
    ], [3.0, 2.6, 10.6], font_size=9.0)
    source_note(doc, "来源：docs/SRS.md 业务时间线。表中分钟、小时为工程响应或滚动节奏目标，不是模型精度或生产 SLA 的实测承诺。")
    heading2(doc, "3.4 非功能需求")
    body(doc, "功能可用不等于可以交付。以下八类质量要求与功能验收同等重要，架构、测试与证据应逐条回指。")
    caption(doc, "表 3-3  非功能需求与可验证要求")
    make_table(doc, ["编号", "类别", "可验证要求"], [
        ["NFR-01", "正确性与可复现", "同输入、参数与模型版本结果确定一致；四场黄金回归均满足 DC≥参考−0.01，否则门禁失败。"],
        ["NFR-02", "性能容量", "参考环境 2 vCPU/4 GB、本地 SSD、单任务：查询 p95≤1 s、异步提交≤1 s、单场 40 时段 p95≤10 s；至少并发 5 个任务不丢不串。"],
        ["NFR-03", "可靠与幂等", "写操作支持幂等键且重复不重复建任务/产品；状态、结果、审计同事务；重启后已提交任务与结果不丢；失败受限重试且次数可查。"],
        ["NFR-04", "安全", "除登录与健康检查外业务接口认证；角色最小权限返回 403；密码只存加盐慢哈希；令牌可过期、可撤销；日志不泄密；输入校验防注入。"],
        ["NFR-05", "审计与数据治理", "激活、停用、回滚、起报、失败、回放、退回、签发、告警确认、初态校正等均写审计；含操作者/系统、时间、实体、动作、结果；接口不能改删审计；产品与快照不可变；黄金数据可校验。"],
        ["NFR-06", "可观测与运维", "健康区分应用与依赖；日监控含到达率、缺测、预报总数与成功率、平均耗时、滚动 DC；有 SQLite 备份恢复演练；Compose 定义双服务启动并保留数据。"],
        ["NFR-07", "可用性与兼容", "目标浏览器为 Chromium 系近两个大版本及 1366×768；不只靠颜色区分状态；异步、校验错误和空列表有明确提示；中文导出不乱码。"],
        ["NFR-08", "可维护与交付", "分层依赖向下；OpenAPI 为接口契约；CI 自动跑测试与四场回归；缺陷/变更关联提交、测试或证据；文档数字可追溯至源数据。"],
    ], [1.85, 2.15, 12.2], font_size=8.45)
    source_note(doc, "来源：docs/SRS.md 非功能需求。阈值是验收目标；已取得的性能、恢复与兼容性证据另有边界，未因写入需求而自动证明通过。")
    heading2(doc, "3.5 验收追溯与基线治理")
    body(doc, "功能采用 UC1→AC1 至 UC5→AC5，非功能采用 NFR-01 至 NFR-08 对应质量章节的检查。验收以自动化契约/集成、演示脚本、签发/告警/审计留痕为依据；证据说明需求编号、环境、输入、预期、实际及位置。仅有代码或截图不作为全部验收的替代。")
    bullet(doc, "强制级别沿用源文件：“必须”为强制项，“应”为默认，“可”为可选；安全、不可变、幂等与签发门槛不因阶段排期降级。", bold_lead="级别解释：")
    bullet(doc, "冻结需求后增补的自动调度与初态校正记入需求附录并进入契约 v0.2.0；基本业务要求、增量要求和未满足或未复验项分别报告，不以总体通过率掩盖单项边界。", bold_lead="状态口径：")
    bullet(doc, "实质变更记录版本、理由、影响需求与测试；实现与文字冲突时先纠正或登记，不用实现默改契约。本报告依据当前契约和代码统一叙述，不改变原始需求历史。", bold_lead="变更治理：")


def chapter4(doc):
    first = heading1(doc, "第4章 领域模型与物理数据设计")
    first.paragraph_format.page_break_before = True
    body(doc, "本章按当前实现说明领域对象及其 SQLite 落地，不再保留早期仅有逻辑草图、只建部分表的阶段性叙述。领域模型约束“哪些事实能改、由谁改、如何关联”，物理设计说明这些约束如何写进表、索引、触发器与事务。")
    heading2(doc, "4.1 统一语言与边界")
    body(doc, "领域以流域、场次、测站、观测、参数集、模型版本、方案与修订、输入快照、预报、正式产品与审计为统一语言。源观测与冻结输入是事实，预报是可计算任务及其结果，产品是经责任角色签发的内容摘要；通知、幂等记录、调度游标和校正记录为治理与运行服务。")
    bullet(doc, "资料边界：原始观测、黄金资料与输入快照保留来源，不以模型输入或界面状态倒改原始事实。", bold_lead="资料边界：")
    bullet(doc, "计算边界：模型服务只接内部请求与明确版本化输入，不访问业务库；可追溯的输入、参数、结果持久化由应用负责。", bold_lead="计算边界：")
    bullet(doc, "责任边界：草稿、已签发产品、更正链、调度配置和排队初态分别有明确权限与状态门槛，不能以通用 CRUD 覆盖。", bold_lead="责任边界：")
    heading2(doc, "4.2 核心实体与约束")
    caption(doc, "表 4-1  当前核心实体及关键约束")
    make_table(doc, ["实体（表）", "职责", "关键约束或关系"], [
        ["用户/会话\nusers, sessions", "四角色身份与可撤销令牌", "角色受约束；密码慢哈希；会话带过期/撤销；审计引用操作者"],
        ["事件与资料\nevents, stations, data_batches, observations, qc_alerts", "场次、站点、入库批次与观测；质控告警", "批次按来源/内容幂等；观测及批次不可改删；告警可确认但不可删，确认不修原值"],
        ["参数与模型\nparam_sets, model_versions", "不可变算法资产", "名称+版本标识；内容校验与哈希；禁止更新删除"],
        ["方案与调度\nschemes, scheme_revisions, scheme_schedules, schedule_runs", "方案生命周期、修订、调度配置、槽位运行", "每流域至多一个 active；历史修订只追加；每方案一份调度配置；scheme_id+scheduled_for 唯一"],
        ["方案删除\nscheme_deletions", "未使用方案的受控删除墓碑", "仅非活动且无预报、无调度槽位的方案可删除；每方案至多一条；墓碑不可更新或删除；不级联删除原行、修订或审计"],
        ["快照与预报\ninput_snapshots, forecasts, forecast_points, forecast_metrics", "冻结输入、任务状态、结果时点与指标", "快照不可改删；预报引用方案/参数/快照；失败不留半成品；结果点/指标不覆盖"],
        ["初态校正\ninitial_state_adjustments", "排队任务的可追责状态修订", "仅 queued；版本按预报递增唯一；绑定前/后快照、前后值、原因、角色、请求号"],
        ["产品与通知\nproducts, notifications", "不可变签发内容与异步投递", "每预报唯一产品；更正目标部分唯一，确保一个前序至多一个后继；通知事件实体唯一并保存重试状态"],
        ["治理\nidempotency_keys, audit_logs", "幂等载荷绑定、追加写审计链", "同键不同载荷拒绝复用；审计仅追加、不得改删；产品签发与审计相互引用"],
    ], [3.25, 4.8, 8.15], font_size=8.2)
    body(doc, "新增对象不是孤立功能：自动调度复用方案、输入快照、预报与修订；每次定时槽位受数据库唯一约束并保留结果或跳过原因。初态校正不是覆盖旧快照，而是写新快照并让校正记录同时指向前后两个版本，使“模型究竟用了哪一组初态”始终可回答。方案删除同样不是物理抹除：墓碑记录方案、原因、操作者、请求号与写入时刻，操作者角色由同事务审计留痕；正常业务查询过滤该方案，原行、修订、审计及任何已投入使用的结果保留；触发器拒绝改写或删除墓碑，历史链不会因删除而断裂。")
    heading2(doc, "4.3 关系、基数与业务不变式")
    caption(doc, "表 4-2  主要关系与业务不变式")
    make_table(doc, ["关系/不变式", "实现与业务含义"], [
        ["流域方案 1→N 修订；至多 1 active", "ux_schemes_one_active 为按 basin_id 限定的部分唯一索引；切换与回滚不覆盖旧修订"],
        ["方案 1→0..1 调度配置；方案 1→N 槽位", "scheme_schedules 以 scheme_id 为主键外键；schedule_runs 唯一 (scheme_id, scheduled_for)，保存 forecast_id 或跳过原因"],
        ["预报 1→N 状态事实；成功 1→1 结果集", "points/metrics 由成功结果一次性落账，失败不产生可签发草稿；快照被引用后不可改删"],
        ["产品 1→0..1 后继；更正须有前序", "supersedes_product_id 自引用；部分唯一索引使链分叉在存储层失败；原产品内容哈希不变"],
        ["预报 1→N 初态校正，版本严格递增", "UNIQUE(forecast_id, version)；校正记录引用旧/新快照并写审计；旧快照保留，运行后禁止校正"],
        ["方案 0..1 删除墓碑；已使用方案不可删", "scheme_deletions 以 scheme_id 为主键外键；仅非 active 且 forecasts、schedule_runs 均无引用时写入；删除与审计同事务，原方案和修订不删"],
        ["关键写入与审计同事务", "写操作需要幂等键时绑定请求哈希与结果；同键同载荷重放首次结果，不同载荷拒绝复用"],
    ], [5.15, 11.05], font_size=8.65)
    body(doc, "权限是服务端规则，数据库约束是最后防线：例如产品只读由触发器与应用共同保证，线性更正链有唯一索引兜底，方案单活不依赖页面“先查后改”。跨实体命令在 BEGIN IMMEDIATE 事务中读取、校验、写状态与审计，失败一并回滚。")
    heading2(doc, "4.4 物理数据模型与约束落地")
    body(doc, "当前存储为单机 SQLite，连接设置 foreign_keys=ON、WAL 日志与 busy_timeout=15000 ms；主业务库与模型运行记录分离。初始化幂等建表并带兼容迁移，增量新增调度、槽位、初态校正与通知结构，不重建或改写历史证据。")
    caption(doc, "表 4-3  当前物理表分组与规模")
    make_table(doc, ["分组", "表", "数量"], [
        ["身份", "users、sessions", "2"],
        ["事件与资料", "events、stations、data_batches、observations、qc_alerts", "5"],
        ["模型参数", "param_sets、model_versions", "2"],
        ["方案与调度", "schemes、scheme_revisions、scheme_schedules、schedule_runs、scheme_deletions", "5"],
        ["快照、预报与校正", "input_snapshots、forecasts、forecast_points、forecast_metrics、initial_state_adjustments", "5"],
        ["产品与通知", "products、notifications", "2"],
        ["幂等与审计", "idempotency_keys、audit_logs", "2"],
        ["合计", "23 张业务/治理表", "23"],
    ], [3.35, 11.4, 1.45], align=["left", "left", "center"], font_size=8.7)
    body(doc, "当前模式定义 23 张表与 23 个触发器。触发器保护 11 类事实的不可更新、不可删除（参数集、批次、观测、方案修订、方案删除墓碑、输入快照、结果点、指标、幂等记录、审计、产品），共 22 个；另有一个只禁止删除质控告警的触发器，合计 23 个。产品等表的唯一索引补充线性链和单活约束。调度游标、运行槽位、通知投递与校正记录属于有受控状态变化的过程记录，更新范围由服务用例限定，而非一概禁止更新。")
    caption(doc, "表 4-4  功能增量关键表的字段重点")
    make_table(doc, ["表", "关键字段", "约束/用途"], [
        ["scheme_schedules", "schedule_mode、local_time、flood_start/end、source_event_id、lead_periods、next_offset、next_due_at、state、terminal_reason", "模式仅 daily/flood_season；lead_periods≥1、next_offset≥0；状态 waiting/exhausted/blocked；记录创建人"],
        ["schedule_runs", "run_id、scheme_id、scheduled_for、forecast_id、input_offset、status、reason", "status created/skipped；UNIQUE(scheme_id, scheduled_for) 保证槽位幂等，任务引用可追溯"],
        ["initial_state_adjustments", "forecast_id、version、previous_snapshot_id、new_snapshot_id、before_json、after_json、reason、approved_by/role、request_id", "UNIQUE(forecast_id, version)；前后快照外键；前值后值与操作者留痕，不改旧快照"],
        ["scheme_deletions", "scheme_id、deleted_by、deleted_at、reason、request_id", "主键/外键引用方案；触发器禁止更新删除；只记墓碑，不物理清除原方案、修订或审计"],
    ], [3.0, 7.65, 5.55], font_size=8.1)
    source_note(doc, "来源：src/qinghe/storage.py 当前模式和兼容迁移、openapi.yaml。表与触发器数量由当前 DDL 核对；不把旧版阶段性计数沿用为现状。")
    heading2(doc, "4.5 状态机、事务一致性与实现边界")
    caption(doc, "表 4-5  主要状态机与受控转换")
    make_table(doc, ["对象", "状态/转换", "并发与失败控制"], [
        ["方案", "draft → active → inactive；由 active 回滚或重新激活旧版本；非活动且未使用时墓碑删除", "修订号推进；单活唯一索引与事务使并发切换不出现双活；删除检查活动状态与历史引用，墓碑不抹除旧事实"],
        ["预报任务", "queued → running → succeeded 或 failed；排队期可校初态", "认领与状态迁移原子；失败脱敏；有界重试耗尽进入终态并通知；不可从失败或成功回改"],
        ["草稿/产品", "草案经值班长签发成只读产品；退回保持历史；回放另立草稿", "成功任务方可签发；产品内容与哈希冻结；更正另立产品并引用链尾"],
        ["调度配置", "waiting → waiting（推进）或 blocked/exhausted；终态停止", "仅 active 非手工方案；到期槽位唯一；前序失败阻断，输入耗尽终止并通知"],
        ["通知", "pending → delivered 或 failed；可失败后重试至终态", "先入箱同事务、后异步投递；保留尝试次数、下次重试、最近错误与送达通道"],
    ], [2.0, 6.55, 7.65], font_size=8.45)
    body(doc, "事务一致性的核心不是“全部用一张大表”，而是命令边界：受理与快照/幂等/审计一起提交；模型结果校验后一次性写入点、指标、状态与审计；签发、更正和方案切换在写事务内检查状态、唯一性与权限。调度在认领槽位的短事务里决定创建或跳过并推进游标，模型计算在事务外异步发生，避免长事务锁库。")


def chapter5(doc):
    first = heading1(doc, "第5章 系统架构与关键时序")
    first.paragraph_format.page_break_before = True
    body(doc, "本章描述当前实际运行形态：一个 FastAPI 应用承载业务 API、存储与后台工作线程，独立模型服务负责数值计算，浏览器工作台通过 HTTP/JSON 访问；在容器路线中应用与模型服务封装为 Compose 的两个服务。")
    heading2(doc, "5.1 从目标分层到实际落地")
    caption(doc, "表 5-1  当前分层与职责")
    make_table(doc, ["层", "落点", "职责"], [
        ["展示与交互", "web/index.html", "登录与角色视图、方案登记/停用/回滚/删除、起报/详情/复核签发/告警/监控/审计；静态资源由应用提供；增量提供调度配置与初态校正入口"],
        ["接口与权限", "src/qinghe/api.py、security.py", "OpenAPI 对应的 FastAPI 路由、请求模型、认证、RBAC、错误信封、幂等键传递；服务端拒绝越权"],
        ["业务用例", "governance、forecasting、products、qc、adjustments、scheduler、notifications", "方案治理与受控删除、输入快照与预报、审核/签发/更正、质控告警、排队初态校正、调度决策与通知入箱"],
        ["后台执行", "forecast_worker、operations_worker、scheduler、notifications", "独立线程执行模型调用与回填、人工投放资料巡检、定时槽位运行、通知投递/重试；可单独启停配置"],
        ["数值服务", "model_service.py、src/xaj", "以内部凭据保护的 HTTP 服务负责模型计算；只接收请求数据并返回结果，不取得业务库、用户或真实参数值"],
        ["事实与治理", "storage.py、SQLite 主库/模型运行库", "模式/迁移、事务与触发器、幂等、审计链、备份源；结果与正式产品分域保存"],
        ["交付与运维", "Dockerfile、compose.yaml、.github/workflows/ci.yml、scripts、tools", "双服务镜像与健康检查、HTTP/UI 冒烟、备份恢复演练、门禁、契约/文档/报告检查与证据"],
    ], [2.35, 5.15, 8.7], font_size=8.35)
    heading2(doc, "5.2 部署单元、模块职责与存储")
    body(doc, "应用与模型服务为两个独立进程，应用默认提供浏览器与业务接口，模型服务在独立端口提供内部调用。真实端到端验收显式启动两个 uvicorn，应用通过配置的模型 URL 与 X-Internal-Token 调用，不使用静默本地 fallback。Compose 将两者定义为可健康检查的服务，应用使用独立 SQLite 数据卷，模型调用记录另库存放。")
    body(doc, "应用内部是模块化单体而非微服务网：API 只做协议/认证/权限编排，领域模块负责状态与事务，storage 管连接和模式，executors 管外部副作用。后台工作线程随应用生命周期创建，worker 失败只更新相应任务/重试状态，不伪装成成功。可观测性模块提供结构化日志、请求/追踪标识和健康依赖状态。")
    body(doc, "调度器和通知器是当前单机应用的组成部分：schedule worker 周期检查到期游标，forecast worker 认领队列，operations worker 检查人工投放资料目录，notifier 入箱后异步 delivery。它们是已实现的运行职责，不是单独部署的生产消息队列或调度平台。")
    heading2(doc, "5.3 起报主流程与异步执行时序")
    bullet(doc, "受理：认证并校验预报员身份；确认方案 active、参数与模型版本匹配、资料窗完整且质控允许进入；服务端构造输入快照，固定输入、参数、模型版本、时段与初态，写入 queued 预报、幂等记录与审计后返回 202/任务号。", bold_lead="（1）受理：")
    bullet(doc, "认领与调用：ForecastWorker 以受控事务从 queued 认领为 running；组装内部请求调用独立模型服务，带总时限与轮询。网络/超时等可重试失败按有界指数退避重试，默认最多重试 2 次（加首次共至多 3 次尝试），永久校验错误不空转。", bold_lead="（2）认领与调用：")
    bullet(doc, "回填：应用校验模型身份、完整性、时长、数值有限性与状态字段后，一次性持久化逐时段点、指标、终态和审计；失败保存脱敏错误与尝试元数据，不落半截 points/metrics，故不可成为签发依据。", bold_lead="（3）回填：")
    bullet(doc, "出具产品：值班长复核成功草稿；退回只改发布状态并留意见；签发生成含内容、哈希、签发人、意见与原产品引用的不可变产品；已签发后的回放只创建新草稿，不自动发布。", bold_lead="（4）产品：")
    heading2(doc, "5.4 自动调度、初态校正与通知")
    body(doc, "自动调度是当前主线相对冻结基础平台的重要增量。方案可选 manual 以外的 daily 或 flood_season；只有当前 active 的非手工方案由 ScheduleWorker 处理。schedule_schedules 保存本地时刻、汛期起止（适用模式）、源场次、连续前置时段数、下一输入偏移、下一到期时刻、等待/耗尽/阻断状态与原因；schedule_runs 对每个槽位预留唯一记录，保存实际创建的任务或合并/跳过原因。")
    body(doc, "到期时工作线程在短事务中检查前序：首段从冻结源资料与 manifest 初态起算，后续只接受上一段成功预报的 state_end 与预期输入片段，不由应用进程重算模型。前序尚未成功不能越过；失败进入 blocked，输入耗尽进入 exhausted，终态通过通知入箱记录原因。错过多个槽位合并触发一次而不伪造逐槽补跑；成功推进 offset 与下一到期时刻。时间统一按 Asia/Shanghai 解释并持久化为 UTC 可比较值，游标跨重启保存。")
    body(doc, "初态校正补上“已受理但尚未被模型认领”的缺口。只有值班长可调用校正接口；只有 queued 预报允许；请求必须给全七个状态量 WU、WL、WD、S、QS、QI、QG 的有限数值及原因，并要求 Idempotency-Key。事务内校验角色、状态、版本并发与输入，生成新的不可变 input_snapshot，替换该任务的快照引用，旧快照保留；initial_state_adjustments 记录版本、前后快照、前后值、原因、操作者、角色、请求号，并写初始状态校正审计。任务一旦 running，输入已交给模型，不再允许改动。")
    body(doc, "通知沿用“先入箱、后投递”：产品签发、质控告警、预报失败及调度终态等事件根据唯一事件实体生成通知；delivery 支持本地日志和配置的 webhook，失败保留尝试次数、下次重试、最近错误与已送达通道，达到上限标为 failed 并可由健康/告警端点观察。真实第三方网关未接入，本机测试与演练只证明配置范围内的通道行为。")
    heading2(doc, "5.5 回放、导出、备份恢复与交付闭环")
    body(doc, "回放从已成功预报的冻结输入与版本重新排队计算，形成来源链清晰的新草稿，FORECAST_REPLAYED 留痕；导出从同一结果与快照生成 CSV，不在客户端另算。工作台展示版本、快照哈希、过程线、逐时段表、指标、审计、签发/更正与增量控件。导出、回放和更正保持原产品不变，草稿和正式产品视图分离。")
    body(doc, "交付补强加入两种运维证据。其一，隔离备份恢复演练以 SQLite 在线备份 API 备份应用与模型两个数据库，在独立目录和随机回环端口恢复，核对业务指纹；恢复后增加预报、签发和通知，再重启复核完整性、外键与审计链。归档结果为 pass=true，证明单机脚本路径可用，不等于自动定时备份或异地灾备。其二，容器与 CI：仓库定义两服务镜像和健康检查，托管 Linux runner 归档包含在线干净构建、Compose healthy、真实回环 HTTP 黄金路径，以及 verify 作业中的隔离恢复演练；本机 Windows 尝试在线全新构建时曾因拉取外网基镜像失败，随后以本地旧镜像离线增量构建并真实 HTTP 成功。两类记录分别保留，不互相抹平。")
    heading2(doc, "5.6 契约一致性与验证边界")
    body(doc, "OpenAPI 3.1 是接口唯一契约，静态校验器核对路径、方法、模式引用、错误信封、角色矩阵与信任边界；应用包与 Health.contract_version 统一为 0.2.0，运行时由包版本常量提供，避免示例和实际返回漂移。当前契约包含 32 operations（其中 12 个应用写操作有角色占位）、71 schemas、264 refs；新增删除路由只对管理员开放，并要求幂等键与删除原因。外部 Redocly 最小规则检查、Ruff、文档链接/锚点/可移植性检查与测试组成静态门禁。")
    body(doc, "验证边界需按对象分开：契约校验不是渗透测试；TestClient 自动化不是真实网络服务；本地恢复演练不是生产灾备；Linux 容器 HTTP 归档不包含新增调度/校正 UI 的浏览器点击；既有 Edge 黄金路径是基础业务交互证据，不能覆盖后来新增控件的所有状态与可访问性。")


def chapter6(doc):
    first = heading1(doc, "第6章 实施、测试与验收")
    first.paragraph_format.page_break_before = True
    body(doc, "本章以当前工作树本地复跑和按范围引用的交付归档回答“实际做成了什么、证据支持到哪”。可复跑的自动化/静态读数用当前值；真实 HTTP、无头 Edge、容器和备份恢复是归档运行，不伪装成本次重新执行。")
    heading2(doc, "6.1 交付范围与数值修复")
    body(doc, "当前应用包版本为 0.2.0。相对冻结的基础交付平台，主线保有四角色与权限、资料质控、方案版本治理、异步起报回放、产品签发更正、通知、日常监控、全链审计和原生工作台，并完成交付补强与功能增量：每日/汛期定时起报、持久化游标、前序成功约束、失败阻断与终态通知、源场次与输入传递、queued 初态校正及工作台入口。课件对齐补强在方案登记之下补齐了可发现的取消登记路径：管理员可受控删除未使用的非活动方案，已使用方案受引用保护，历史不物理清除。")
    body(doc, "数值修复来自水量平衡审计发现的产流残差：不透水面积蓄水记账未与产流/汇流过程一致，导致近零残差之外的记账偏差。修复在模型内核内部调整该状态记账，不改冻结资料、不重新率定、不增加或减少十六个参数，不改变模型服务接口与业务契约。四场重跑证明相对冻结参考仍在严格门限内；修复是数值正确性改善，不是用新参数追高分。")
    heading2(doc, "6.2 自动化测试与环境")
    body(doc, "当前工作树在 Windows 11、Python 3.14.8 的本机环境复跑。命令以 tests 为范围，关闭 pytest 缓存插件以免污染工作区；覆盖运行以 src 为源统计语句和分支。隔离恢复脚本会用独立临时目录与随机回环端口，真实 HTTP/UI 的浏览器脚本需要相应服务与 Edge 环境，不能由单纯 pytest 替代。")
    caption(doc, "表 6-1  当前测试文件与用例规模")
    make_table(doc, ["测试文件", "项数", "主要覆盖"], [
        ["test_engine.py / test_golden.py", "4/5", "内核前向、输入边界、冻结黄金资料与指纹"],
        ["test_regression_gate.py / test_water_balance.py", "4/9", "四场回归门禁、产流与蓄水记账、质量不变量"],
        ["test_validator.py", "5", "静态契约结构、角色/引用/错误信封的一致性"],
        ["test_backend.py / test_day27.py", "18/9", "认证/RBAC、方案、受理、快照、预报、回放、导出与最小联动"],
        ["test_day28.py / test_day29.py", "10/5", "产品治理、质控告警、通知、监控、可观测、重试与部署资产"],
        ["test_phase2.py", "6", "迁移兼容、调度三模式/推进/阻断、终态通知、queued 初态校正/RBAC/幂等/审计"],
        ["test_scheme_delete.py", "3", "方案删除的墓碑/幂等/RBAC/引用保护，历史行与修订保留"],
        ["合计", "82", "43 个 subtests；phase2 含 8 个 subtests，删除用例为新增 3 项；均属进程内 TestClient 与临时库"],
    ], [5.75, 1.35, 9.1], align=["left", "center", "left"], font_size=8.55)
    body(doc, "当前完整自动化读数为 82 passed、43 subtests passed，0 failed、0 skipped；全量运行约一分钟，受机器负载影响但不影响通过判定。测试并非均匀覆盖：模型内核保留大量一期未走分支，新增调度、校正和删除主要验证业务状态、权限、持久化与审计，不能据此夸大为所有界面和所有故障模式均已测。")
    heading2(doc, "6.3 数值回归与质量门禁")
    body(doc, "四场回归门限为任一场 DC 下降不超过 0.01。当前工作树输出如下，四场全部 PASS，最大降幅仅约 1.478×10⁻⁵，远小于门限；RMSE 仅作展示，门禁主判据是 DC 降幅。event4 是独立检验但未参与调参，四场都是合成历史复现。")
    caption(doc, "表 6-2  回归与当前质量门禁")
    make_table(doc, ["检查", "当前读数/结果", "解释边界"], [
        ["四场冻结回归", "4/4 PASS；event1–4 当前 DC 0.99973309 / 0.99838818 / 0.99971539 / 0.99906088", "不是新率定或真实洪水泛化证明"],
        ["全量 pytest", "82 passed；43 subtests passed；0 failed / 0 skipped", "本机当前树，含进程内集成与新增 3 项删除测试"],
        ["分支覆盖率", "84%；3267 statements、435 missed、856 branches、173 partial", "覆盖 Python src；不含前端 JS、模型子进程、真实 HTTP/UI"],
        ["Ruff", "All checks passed!", "配置规则 E4/E7/E9/F 等静态检查，不是完整类型安全证明"],
        ["轻量契约", "PASS；32 operations、12 app_writes、71 schemas、264 refs", "结构/权限/引用/版本一致，不是渗透或性能"],
        ["文档与报告", "文档链接/锚点/可移植性、PDF 目录映射/文本锚点与逐页可提取检查通过", "自动结构检查不代替人工内容真实性；本报告按最终渲染重新核验"],
    ], [2.75, 8.05, 5.4], font_size=8.35)
    heading2(doc, "6.4 契约、静态检查与缺陷闭环")
    body(doc, "开发过程中形成的主要闭环包括：以静态契约检查拦截更正目标、重复后继、非法状态与幂等载荷复用；以真实 HTTP 路径核对签发后只读、回放不自动发布、更正原产品不变、越权 403 与审计证据；对质量审计发现的蓄水记账残差补回归测试；对后台调用加入总时限、指数退避、终态失败通知和结构化日志。课件对齐复核识别出M4字面删除原仅覆盖历史保留而无取消登记入口，遂补DELETE契约、墓碑、引用保护、审计、管理员按钮与3项集成测试；这是按正式要求补齐实现，而非以文字解释绕过。")
    body(doc, "交付规范化又关闭两个一致性缺口：Health 示例/运行时版本与 OpenAPI 版本不同步，改为由包版本统一并在契约与运行时测试断言；当前文档存在断链、锚点或机器专属路径风险，新增文档检查并同步状态口径。CI 配置将备份恢复、容器 HTTP、文档、契约、报告检查串入门禁；历史归档中的两作业成功与当前本地复跑分别说明，后者才是本报告绑定工作树的直接证据。")
    heading2(doc, "6.5 真实HTTP、浏览器与交付演练")
    caption(doc, "表 6-3  归档端到端证据与覆盖范围")
    make_table(doc, ["证据", "归档结果", "实际覆盖与不覆盖"], [
        ["基础双进程真实 HTTP 黄金路径", "pass=true；两独立 uvicorn、回环 HTTP、临时库", "RBAC、方案切换/回滚、起报成功、回放、质控、通知、监控、审计、签发与更正链等基础路径；本次同步工作树未重跑该脚本"],
        ["基础无头 Edge 黄金路径", "42/42 断言通过；9 张截图；console 异常/失败请求为 0", "登录四角色、方案表单、预报详情、退回重签、告警确认、回放、更正、监控审计等基础 UI；不点击新增自动调度/校正控件"],
        ["隔离备份恢复/重启演练", "pass=true；应用与模型两库恢复后审计 15→18、通知可读、完整性/外键/审计链正常", "单机脚本路径、恢复后新增写入与重启；不是持续备份、灾备或大规模恢复"],
        ["托管 CI verify", "归档显示回归、79 测试、84%覆盖、Ruff、契约、文档、恢复演练、报告检查与 Redocly通过", "证明当时提交的可重复门禁；不涵盖本报告后续修改的远端重跑"],
        ["容器干净构建与真实 HTTP", "归档显示 Linux runner 在线 no-cache 构建、双服务 healthy、Compose 回环 HTTP pass=true", "基础 HTTP 路径；不驱动无头 Edge，也不是生产部署/容量测试；本机 Windows 在线拉取失败另留记录"],
        ["v0.2.0 后端自动化", "6 项新增测试含 8 subtests 通过；健康契约版本另有断言", "迁移、调度、校正、RBAC、幂等、审计等；进程内 TestClient，不是新真实网络/新 UI 端到端"],
        ["v2.2 删除能力", "新增 3 项用例通过；全量 82 passed、43 subtests；删除审计/墓碑/RBAC/幂等/引用保护有断言", "契约与后端集成验证；新按钮只做静态语法/界面入口检查，没有新增真实浏览器或远端 CI 重跑"],
    ], [3.25, 5.05, 7.9], font_size=8.28)
    body(doc, "归档原始记录应以其自身环境、路径与字段解释：界面截图中带有当时演示业务时间，属于原始产物，不写回本报告正文。证据表明基础路径曾真实运行、交付补强曾通过，且新增后端自动化有实测；它们不构成“当前所有新界面均已人工或浏览器验收”或“任何部署均能通过”的结论。")
    heading2(doc, "6.6 验收结论与适用边界")
    body(doc, "就大作业二期提交物而言，当前仓库具备可运行代码、第四讲要求的SRS/OpenAPI/README/运维手册、模型与业务测试、合成资料与测试报告、基础端到端证据、Dockerfile/Compose定义、Git历史与CI配置、备份恢复脚本及同步报告。对照第四讲功能必做，M1资料入库质控、M2预报流水线、M3结果管理、M4参数集版本化与方案增删切换、M5回放留痕均有运行实现；基础工作台是已交付的选做O4，实时校正O1、超警自动判别预警O2与集合预报O3不在完成清单。相对冻结基线，自动调度、初态校正、通知、恢复、CI与受控删除均已纳入当前实现与报告。")
    body(doc, "但“完成课件必做”不等于“生产可用”，也不等于每个控件均已真实浏览器验收。剩余边界是：新增删除按钮及调度、校正前端控件没有新增真实浏览器 E2E；没有容量、并发、长稳与独立安全测试结果；通知只覆盖本地/配置通道；恢复为单机离线脚本；容器干净构建为托管 Linux 归档且本机在线拉取仍失败，本轮未重跑一键启动；自动调度为单实例 worker；数值精度不外推。本报告不替代独立评阅、上线审批或 SLA。")


def chapter7(doc):
    first = heading1(doc, "第7章 未完成工作与二期后续路线")
    first.paragraph_format.page_break_before = True
    body(doc, "本章区分已经完成的课程交付、已有归档但未在本轮重新执行的真实运行，以及仍属后续的生产化工作。对已完成项不再沿用旧稿的“待做”口吻，对未验收项也不因其他部分通过而自动关闭。")
    heading2(doc, "7.1 最终完成清单")
    caption(doc, "表 7-1  当前交付完成清单")
    make_table(doc, ["工作域", "当前状态与证据", "边界"], [
        ["数值与资料", "内核回归 4/4；黄金资料和参数指纹；水量平衡修复；当前测试与回归通过", "合成历史；未重新率定或开展在线试验"],
        ["需求与领域", "SRS及增补、领域模型、总体架构、ADR、当前 23 表/23 触发器物理模式", "设计文字按当前代码统一；旧历史稿保留归档"],
        ["服务与产品闭环", "RBAC、资料质控、方案、异步预报/回放、签发/更正、通知、监控审计；真实 HTTP 与 UI 基础路径归档通过", "基础路径不等于所有边界；日志/投递并非生产可观测平台"],
        ["交付补强", "两库在线备份恢复与重启脚本及归档通过；本机离线增量容器与托管 Linux 干净构建/容器 HTTP归档通过", "不是自动备份、灾备或本机在线重建成功；归档未在此轮重新运行"],
        ["v0.2.0 增量", "自动调度、持久游标、前序成功约束、失败阻断/终态通知、源场次传递、queued 初态校正、工作台入口；当时归档79测试/43 subtests/84%覆盖及静态门禁通过", "新界面无新增 Edge E2E；归档读数保留为历史，当前工作树读数见第6章"],
        ["课件对齐补强", "M1–M5必做逐项对照；方案受控墓碑删除、DELETE契约、RBAC、幂等、引用保护和审计；当前82测试/43 subtests/84%覆盖", "墓碑是逻辑取消登记，不物理擦除历史；新按钮无新增真实浏览器E2E，补丁未推远端重跑"],
        ["同步与质量文档", "README、测试报告、报告生成器/检查器、CI 引用同步为当前版本；报告目录、页码、锚点、文本和日期无关口径核验", "自动检查不替代人工评审；历史证据文件不改写"],
    ], [2.55, 7.5, 6.15], font_size=8.3)
    heading2(doc, "7.2 已归档的界面验收及其边界")
    body(doc, "基础工作台的真实无头 Edge 验收覆盖四角色登录、方案登记/激活/切换/回滚、预报受理与详情、退回后重签、告警确认、回放、首次签发与连续更正、监控和审计等流程，共 42 项断言、9 张截图。日志显示 console 异常、运行期异常、失败资源请求和预期外错误响应为空。它证明基础工作台与真实双进程服务的联动，而不是纸面原型或设计稿。")
    body(doc, "归档截图和原始 JSON 保留运行时的业务显示与机器字段，所以不在本报告正文重复具体日历时间，也不把它们改写成当前新界面的截图。v0.2.0 的新增表单、游标展示、校正确认交互以及v2.2新增的删除入口仅由静态脚本语法与后端测试支持；后续应在真实浏览器中补角色可见性、无效输入、删除确认/失败提示、并发校正冲突、失败阻断、终态提示、键盘/窄屏可用性与可访问性断言。此边界是剩余验证工作，不影响已通过后端路径的结论。")
    heading2(doc, "7.3 剩余风险、未验收项与后续路线")
    caption(doc, "表 7-2  风险/空白与建议路线")
    make_table(doc, ["事项", "当前缺口或风险", "建议的后续验收"], [
        ["新增交互 E2E", "自动调度配置/游标、初态校正只走后端测试；DOM 与交互可能回归", "以真实 Edge/Chromium 扩展四角色交互、错误/冲突、终态、响应式与可访问性用例"],
        ["调度鲁棒性", "单实例 SQLite worker；错过窗口合并；固定业务时区；无生产级租约/多副本", "时钟跳变、重启恢复、多实例竞争、积压和告警演练；如需生产改持久队列与分布式调度"],
        ["容量与高可用", "NFR 阈值不是完整压测结果；单写者、单机卷和进程内线程有限", "参考硬件下并发/长稳/故障注入；多节点、HA、负载与容量规划"],
        ["备份与灾备", "仅单机脚本演练；未证明持续自动备份、恢复点/恢复时间目标", "定时备份、加密/保留/恢复点演练、异地副本与恢复告警"],
        ["通知与安全", "无真实第三方网关；无独立渗透/安全评审", "签名回调、重试与死信、凭据轮换、依赖/权限/注入和隐私审查"],
        ["容器与网络环境", "托管 Linux 干净构建有归档；本机 Windows 在线拉取曾失败", "保留环境差异；固定依赖摘要、可重现构建与多环境复验，不掩盖失败"],
        ["数值适用性", "仅四场合成历史；独立检验一场；峰现误差与参数等效性", "更多真实脱敏资料、量级与峰现评价、不确定性集合、变更审批和漂移监控"],
    ], [2.45, 6.4, 7.35], font_size=8.35)
    body(doc, "后续优先级应是先扩充证据而不是继续扩功能：先补新增 UI 的真实端到端、调度/恢复故障路径与容量测量，再考虑生产队列、集中日志、单点登录/密钥管理与强安全加固。按第四讲，O1实时校正（用实测流量滚动修正状态）、O2超警自动判别与消息联动、O3集合预报是未实现的选做；现有通知或工作台中的增量入口不改变这一结论。O4基础工作台已交付，继续补齐其自动化覆盖属于证据加固，不把选做分数计入M1–M5必做。")


def chapter8(doc):
    first = heading1(doc, "第8章 总结与反思")
    first.paragraph_format.page_break_before = True
    body(doc, "二期不是把研究脚本包装成页面，而是把数值模型、权限责任、资料/参数版本、任务状态和产品治理放进同一可验证系统。本章对照目标总结所得、方法与不足。")
    heading2(doc, "8.1 课件必做 M1–M5 完成情况")
    body(doc, "第四讲第44页把二期功能分为必做与选做。下表以课件第44页的M1–M5原义逐项给出运行实现和验证证据；这不同于第46页的四周过程里程碑，也不沿用前版报告自拟的编号。", size=9.4, after=3)
    caption(doc, "表 8-1  大作业二期必做功能对照")
    make_table(doc, ["必做", "课件要求与当前证据", "边界"], [
        ["M1\n数据入库与质控", "读数据包→入库存储→缺测/异常标记。资料批次/观测落库与研究数据包、质控规则、异常告警、确认和通知有实现及自动化；批次与观测不可改删。", "课程内部资料包与人工投放；不宣称真实遥测接入，不在本期范围。"],
        ["M2\n预报流水线", "一键/定时起报，调用模型服务，产出过程线。手工与daily/flood_season均经独立模型HTTP服务；排队、重试、回填过程线/指标可运行；基础双进程真实HTTP归档通过，定时路径有集成测试。", "新增调度控件无新增真实浏览器E2E；自动调度为单机worker。"],
        ["M3\n结果管理", "预报列表查询、过程线对比图（可叠加实测）。列表/详情、模拟与实测过程线、逐时段雨量/流量表、指标与CSV导出有实现；基础无头Edge归档覆盖预报详情等路径。", "合成历史资料；新界面变更不冒充新增浏览器验收。"],
        ["M4\n方案管理", "参数集版本化，方案增删与切换。不可变参数集与版本绑定、方案登记/激活/停用/回滚已运行；v2.2补齐DELETE墓碑、仅管理员、幂等键、引用保护、审计与3项新增测试。", "删除是保留历史的逻辑取消登记，仅非active且无预报/调度槽位；按钮无新增真实浏览器E2E。"],
        ["M5\n留痕", "每次预报可回放（输入快照+版本+操作记录）。不可变输入快照绑定资料、参数、模型版本与初态；预报、回放、签发/更正、质控和治理动作写审计；原结果可回放，审计链可核验。", "归档路径与自动化不等同生产审计认证；历史证据不改写。"],
    ], [2.05, 9.65, 4.5], font_size=8.05)
    source_note(doc, "来源：第四讲《模型系统落地》第43–47页，结合当前OpenAPI、源码、自动化复跑与归档证据。五项均有可运行实现；新增删除能力的验证边界见表6-3。")
    body(doc, "选做按同一标准单独判断：O4基础Web工作台已实现（登录角色视图、方案、起报、详情、签发更正、告警、监控审计），不把它算作必做分数；O1实时校正（以实测流量滚动修正模型状态）、O2超警自动判别并自动消息联动、O3集合预报均未实现，不作完成宣称。系统现有通知用于产品签发、质控告警、预报失败、调度终态等事件，不等于O2的超警自动判别。", size=9.1)
    heading2(doc, "8.2 交付包、协作方式与问题闭环")
    body(doc, "第四讲第43页要求“一个仓库＋一份文档包”，并由第43、45页给出四项交付物和架构硬要求。当前对照如下：可运行系统有Dockerfile、Compose定义和真实HTTP证据；代码仓库有Git历史、CI配置和契约先行文档；文档包含SRS、OpenAPI、README、运维手册；演示数据有黄金数据集、回归门禁及测试报告。证据的环境边界仍按第6章：Linux干净构建/HTTP为归档，Windows本机在线拉取曾失败，当前离线增量HTTP成功，本轮没有重新执行一键启动。", size=9.1)
    body(doc, "工作方式上，架构至少分展示/接口/业务用例/后台/数值服务等层并保持依赖单向，模型服务独立进程且只走内部HTTP；阈值、参数集、模型版本和调度配置不写死在业务逻辑中，OpenAPI与静态校验保持一致。需特别区分两套“M”编号：功能M1–M5是验收清单；第46页的M1契约评审、M2管道打通、M3质量加固、M4交付是过程节点。项目保留分阶段SRS/契约/测试/发布产物，但本报告不把自拟阶段名称冒用为功能编号，也不补造每周检查点通过记录。", size=9.1)
    body(doc, "工作包以契约和可复核产物协同：先明确需求与接口，再以测试/回归保护实现，最后把运行结果写成可追溯报告。跨阶段容易产生状态漂移，前一稿称某功能待做而后稿已实现，或终稿仍引用早期测试总数；早期稿还曾把自拟工程门类复用为功能“M1–M5”，与课件编号混淆。处理办法不是删除历史，而是保留归档原始记录、给变更明确版本和范围，并强制当前文档、代码、测试和报告引用最新口径。", size=9.1)
    body(doc, "质量闭环遵循“发现问题→定位根因→加测试/约束→复跑→写清边界”。蓄水记账从审计残差追到状态收支，用四场回归确认未破坏数值信誉；版本冲突用包常量、静态契约和运行时断言双向约束；课件复核发现M4删除仅有“历史保留”的文字而无可发现的取消登记动作，遂补受控删除并保留历史。报告不同步用独立生成源、当前代码盘点、自动目录/锚点/指标检查及人工差异复核。未通过的事项保持可见，不以完成清单遮盖。", size=9.1)
    h83 = heading2(doc, "8.3 不足、展望与结论")
    h83.paragraph_format.page_break_before = True
    body(doc, "当前系统已经让“模型在什么输入和版本下得到什么结果、谁有权把它签成产品、之后如何更正、失败如何重试和追责”有实际答案。它也使质量与交付可以重复验证：规则值回归、权限/状态有自动化、契约可静态查、报告数字可追到测试或归档。这些是二期最有价值的工程增量。")
    body(doc, "不足同样明确：真实端到端证据主要覆盖基础业务，新增删除、调度与校正控件不应冒充已获新增浏览器验收；性能阈值缺少完整压测；本地通知、单机备份和 SQLite 并发能力不是生产平台；数值结论受四场合成资料限制。后续应以新证据驱动演进，在不夸大现有结论的前提下扩展界面试炼、可靠性工程和安全验证。")
    body(doc, "结论：对照第四讲，大作业二期M1–M5五个必做均有可运行实现和分层验证证据，O4工作台已交付，O1–O3未实现且不充作必做；本次又补齐了M4受控删除，当前全量82项测试、43项子测试、84%语句与分支综合覆盖率及静态门禁通过。v2.2报告与当前工作树、契约和验证结果同步，正文不写具体日历时间或钟点；对已实现范围的肯定、对验证缺口和选做边界的区分、对生产化空白的克制，共同构成这份总结的可信边界。")


def references(doc):
    first = heading1(doc, "参考文献")
    first.paragraph_format.page_break_before = True
    body(doc, "以下课程讲义、教学数据与项目文档为报告中的概念、方法及事实依据；一期内核与资料来自课程工作包，二期工程材料以当前仓库及其归档为准。")
    refs = [
        "[1] 河海大学《软件工程》课程组. 领域软件工程：第1讲 流域水文学基础与水文数据[Z]. 课程讲义.",
        "[2] 河海大学《软件工程》课程组. 领域软件工程：第2讲 新安江模型[Z]. 课程讲义.",
        "[3] 河海大学《软件工程》课程组. 领域软件工程：第3讲 数字孪生流域[Z]. 课程讲义.",
        "[4] 河海大学《软件工程》课程组. 领域软件工程：第4讲 模型系统落地[Z]. 课程讲义.",
        "[5] 河海大学《软件工程》课程组. 青河流域洪水预报数据包（教学用虚拟数据·学生版）[DS]. 课程资料.",
        "[6] Qinghe Phase 2 Workpack. 青河流域洪水预报系统（二期）README、需求/架构/测试/运行文档及证据索引[Z]. 仓库当前版本.",
        "[7] 赵人俊. 流域水文模拟：新安江模型与陕北模型[M]. 北京：水利电力出版社.",
    ]
    for ref in refs:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(10)
        p.paragraph_format.line_spacing = 1.35
        p.paragraph_format.left_indent = Cm(0.65)
        p.paragraph_format.first_line_indent = Cm(-0.65)
        add_run(p, ref, size=10.0, color=INK)
    body(doc, "说明：参考文献仅列概念、课程资料与工程来源，不将归档日志、自动检查或本报告表述为外部独立评审或生产认证。", indent=False, after=8, size=9.2, color=MUTED)


def build(out_path: Path, page_map: dict):
    ASSETS.mkdir(parents=True, exist_ok=True)
    srcs = {
        ROOT.parent / "xaj-calibration" / "outputs" / "figures" / "fig01_calibration_hydrographs.png": ASSETS / "fig2-1-phase1-calibration.png",
        ROOT.parent / "xaj-calibration" / "outputs" / "figures" / "fig02_validation_ensemble.png": ASSETS / "fig2-2-phase1-validation.png",
    }
    for src, dst in srcs.items():
        if not dst.exists():
            if not src.exists():
                raise FileNotFoundError(src)
            shutil.copy2(src, dst)
        if src.exists() and src.read_bytes() != dst.read_bytes():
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

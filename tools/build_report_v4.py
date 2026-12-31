#!/usr/bin/env python3
"""Build the v4.2 course-review edition of the Phase-2 summary report.

The document follows the new nine-chapter outline: it separates course use
cases (UC1-UC5), functional requirements (FR-01..FR-32), non-functional
requirements (NFR-01..NFR-13), mandatory/optional scope (M1-M5, O1-O4) and
project extensions (E-01..E-04). It reuses the presentation helpers of the
previous report builder, produces both DOCX and PDF with LibreOffice, and fills the
controlled table of contents from the rendered PDF outline.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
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
  ASSETS,
  DEEP,
  FONT,
  GOLD,
  GRID,
  INK,
  MUTED,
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
VERSION = "v4.2"
EDITION = "最终交付版"
DOCX = REPORT / f"{TITLE}_{VERSION}.docx"
PDF = REPORT / f"{TITLE}_{VERSION}.pdf"
MAP_FILE = REPORT / "build" / "v42-pages-actual.json"
BUILD_LOG = REPORT / "build" / "v42-build.log"

ABSTRACT_KEYWORDS = "新安江模型；洪水预报；可追溯预报；方案治理；通知 outbox；课程复盘"

TOC_ENTRIES = [
  ("abstract", "摘 要", 0),
  ("preface", "报告说明", 0),
  ("ch1", "第1章 背景与成果总览", 0),
  ("s11", "1.1 背景与问题", 1),
  ("s12", "1.2 建设目标、范围与工程判断", 1),
  ("s13", "1.3 主要工作与交付概览", 1),
  ("s14", "1.4 项目过程、团队分工与配置管理", 1),
  ("ch2", "第2章 数值基础与精度验证", 0),
  ("s21", "2.1 模型结构与冻结参数集", 1),
  ("s22", "2.2 率定与独立检验", 1),
  ("s23", "2.3 水量平衡改进", 1),
  ("s24", "2.4 二期回归、结果解释与边界", 1),
  ("ch3", "第3章 质量保证与交付状态", 0),
  ("s31", "3.1 质量保证体系", 1),
  ("s32", "3.2 自动化测试体系", 1),
  ("s33", "3.3 关键质量属性验证", 1),
  ("s34", "3.4 质量门禁与验证结果", 1),
  ("s35", "3.5 验证证据与可复现性", 1),
  ("s36", "3.6 交付状态与能力边界", 1),
  ("s37", "3.7 质量保证的反思与局限", 1),
  ("ch4", "第4章 需求分析", 0),
  ("s41", "4.1 用户角色与权限模型", 1),
  ("s42", "4.2 用例模型", 1),
  ("s43", "4.3 课程必做、选做与项目扩展", 1),
  ("s44", "4.4 功能需求规格", 1),
  ("s45", "4.5 数据流模型", 1),
  ("s46", "4.6 非功能需求与裁剪", 1),
  ("s47", "4.7 架构约束", 1),
  ("s48", "4.8 业务时间线与状态", 1),
  ("s49", "4.9 需求追踪矩阵", 1),
  ("ch5", "第5章 系统设计", 0),
  ("s51", "5.1 设计目标、约束与架构决策", 1),
  ("s52", "5.2 总体架构与分层设计", 1),
  ("s53", "5.3 部署与运行拓扑", 1),
  ("s54", "5.4 数据设计", 1),
  ("s5a", "5.5 界面设计", 1),
  ("s55", "5.6 接口契约设计", 1),
  ("s56", "5.7 核心流程与状态设计", 1),
  ("s57", "5.8 关键机制设计", 1),
  ("s58", "5.9 安全设计", 1),
  ("s59", "5.10 可观测性与运维设计", 1),
  ("ch6", "第6章 系统实现", 0),
  ("s61", "6.1 代码组织与模块实现", 1),
  ("s62", "6.2 核心业务实现", 1),
  ("s63", "6.3 接口与数据实现", 1),
  ("s64", "6.4 前端工作台与界面证据", 1),
  ("s65", "6.5 配置与环境变量", 1),
  ("s66", "6.6 实现边界与未实现项", 1),
  ("ch7", "第7章 测试与验证", 0),
  ("s71", "7.1 测试策略与环境", 1),
  ("s72", "7.2 自动化测试与覆盖率", 1),
  ("s73", "7.3 契约与静态质量门禁", 1),
  ("s74", "7.4 课程UC3专项验证", 1),
  ("s75", "7.5 UC1–UC5逐条验收", 1),
  ("s76", "7.6 未实现、部分实现与残余风险", 1),
  ("s77", "7.7 未覆盖风险与运行命令", 1),
  ("ch8", "第8章 课程要求对照", 0),
  ("s81", "8.1 课程要求总览", 1),
  ("s82", "8.2 必做M1–M5", 1),
  ("s83", "8.3 选做O1–O4", 1),
  ("s84", "8.4 课程用例UC1–UC5", 1),
  ("s85", "8.5 非功能与工程要求", 1),
  ("s86", "8.6 知识点与能力映射", 1),
  ("s87", "8.7 交付物清单", 1),
  ("ch9", "第9章 总结与展望", 0),
  ("s91", "9.1 主要成果", 1),
  ("s92", "9.2 不足与未实现", 1),
  ("s93", "9.3 后续路线", 1),
  ("refs", "参考文献", 0),
  ("appB", "附录 A OpenAPI 44个操作与角色矩阵", 0),
  ("appC", "附录 B 运行手册摘要", 0),
  ("appD", "附录 C 测试用例与证据索引", 0),
  ("appE", "附录 D 黄金数据、参数集与配置", 0),
  ("appF", "附录 E 术语表", 0),
  ("appG", "附录 F 交付成果与验收记录", 0),
]
TOC_KEYS = {key for key, _title, _level in TOC_ENTRIES}
_BM_ID = 100
_FIG = 0
_TAB = 0
_SEEN_H1: set[str] = set()

QC_ICON = "OK"


def _new_bm() -> int:
  global _BM_ID
  _BM_ID += 1
  return _BM_ID


def H1(key: str, text: str, *, new_page: bool = True):
  if key not in TOC_KEYS:
    raise KeyError(f"H1 key not declared in TOC: {key}")
  _SEEN_H1.add(key)
  p = heading1(None, text) if False else None
  global _CURRENT_DOC
  p = heading1(_CURRENT_DOC, text, bookmark="rpt_" + key, bookmark_id=_new_bm())
  p.paragraph_format.keep_with_next = True
  if new_page:
    p.paragraph_format.page_break_before = True
  return p


def H2(key: str, text: str):
  if key not in TOC_KEYS:
    raise KeyError(f"H2 key not declared in TOC: {key}")
  p = heading2(_CURRENT_DOC, text, bookmark="rpt_" + key, bookmark_id=_new_bm())
  p.paragraph_format.keep_with_next = True
  return p


def H3(doc, text: str):
  p = doc.add_paragraph(style="Heading 3")
  p.paragraph_format.space_before = Pt(9)
  p.paragraph_format.space_after = Pt(3)
  p.paragraph_format.keep_with_next = True
  add_run(p, text, size=11.2, bold=True, color=DEEP)
  return p


def P(doc, text: str, *, after: int = 5, size: float = 10.5):
  return body(doc, text, after=after, size=size)


def BL(doc, *items: str, size: float = 9.7, after: int = 2):
  for item in items:
    bullet(doc, item, size=size, after=after, line_spacing=1.34)


def N(doc, text: str):
  return source_note(doc, text)


def K(doc, title: str, lines):
  return callout(doc, title, lines)


def T(doc, caption_text: str, headers, rows, widths, *, align=None, font_size: float = 8.7):
  global _TAB
  _TAB += 1
  caption(doc, caption_text, style="Caption")
  table = make_table(
    doc, headers, rows, widths,
    align=align or ["left"] * len(headers),
    font_size=font_size,
  )
  spacer = doc.add_paragraph()
  spacer.paragraph_format.space_after = Pt(2)
  spacer.paragraph_format.space_before = Pt(0)
  spacer.paragraph_format.line_spacing = 1.0
  add_run(spacer, "", size=4)
  return table


def F(doc, name: str, width_cm: float, caption_text: str, source: str = ""):
  global _FIG
  _FIG += 1
  path = ASSETS / name
  return add_figure(doc, path, width_cm, caption_text, "", caption_style="Caption")


def formula(doc, text: str):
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
  section.top_margin = Cm(2.1)
  section.bottom_margin = Cm(1.8)
  section.left_margin = Cm(2.2)
  section.right_margin = Cm(2.2)
  section.header_distance = Cm(0.95)
  section.footer_distance = Cm(0.8)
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
    ("Heading 3", 11.2, DEEP, 9, 3),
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
  add_run(header, "青河流域洪水预报系统（二期） / 总结报告（v4.2 最终交付版）", size=8, color=MUTED)
  para_border(header, "bottom", GRID, "4", "4")
  footer = section.footer.paragraphs[0]
  footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
  add_run(footer, f"{EDITION} · {VERSION}  ·  ", size=8.5, color=MUTED)
  add_page_field(footer)
  para_border(footer, "top", GRID, "4", "4")
  pg = OxmlElement("w:pgNumType")
  pg.set(qn("w:start"), "0")
  section._sectPr.append(pg)
  now = datetime.now().replace(microsecond=0)
  props = doc.core_properties
  props.title = TITLE + "（v4.2 最终交付版）"
  props.subject = "青河流域洪水预报系统（二期）课程复盘：需求、设计、实现、测试与证据"
  props.author = "青河流域洪水预报系统二期项目组"
  props.last_modified_by = "青河流域洪水预报系统二期项目组"
  props.keywords = "新安江模型; 洪水预报; 可追溯预报; 方案治理; 通知 outbox; 课程复盘"
  props.comments = "v4.2 最终交付版：9章、参考文献、附录A–F；按统一编号、交付结果与可复核实测口径编排。"
  props.category = "项目总结报告"
  props.revision = 4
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
  p.paragraph_format.space_before = Pt(48)
  p.paragraph_format.space_after = Pt(0)
  p.paragraph_format.line_spacing = 1.08
  add_run(p, "青河流域洪水预报系统", size=33, bold=True, color=DEEP)
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(1)
  p.paragraph_format.space_after = Pt(8)
  p.paragraph_format.line_spacing = 1.03
  add_run(p, "（二期）总结报告", size=38, bold=True, color=TEAL)
  p = doc.add_paragraph()
  p.paragraph_format.space_after = Pt(22)
  add_run(p, f"{EDITION} {VERSION}", size=14, bold=True, color=GOLD)
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(6)
  p.paragraph_format.space_after = Pt(2)
  p.paragraph_format.line_spacing = 1.3
  add_run(p, "数值基础 · 需求规格 · 系统设计 · 实现测试 · 课程对照", size=15.5, color=INK)
  p = doc.add_paragraph()
  p.paragraph_format.space_after = Pt(28)
  para_border(p, "bottom", GOLD, "18", "8")
  add_run(p, "把课程要求落到可运行、可追溯、可复核的洪水预报业务系统", size=10.5, color=MUTED)

  def style_cell(cell, fill, *, bold=False, color=None, size=8.5, align=WD_ALIGN_PARAGRAPH.LEFT, text=""):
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
    shd.set(qn("w:fill"), fill)
    tcpr.append(shd)
    para = cell.paragraphs[0]
    para.alignment = align
    para.paragraph_format.space_after = Pt(2)
    para.paragraph_format.space_before = Pt(2)
    para.paragraph_format.line_spacing = 1.2
    add_run(para, text if text else " ", size=size, bold=bold, color=color or INK)

  meta = [
    ("版本 / 修订", f"{VERSION} / {EDITION}"),
    ("报告状态", "最终交付版：摘要、报告说明、第 1–9 章、参考文献、附录 A–F（含交付成果与验收记录）"),
    ("证据时点", "2026-12-31；GitHub Actions 的 verify 与 container-build-and-http 双作业均成功；封版标签 m4-final 指向通过验证的提交；界面回归截图与真实送达专项保留于 2026-12-30，O2 预警面板补拍于 2026-12-31"),
  ]
  table = doc.add_table(rows=0, cols=2)
  table.alignment = WD_TABLE_ALIGNMENT.CENTER
  table.autofit = False
  for label, value in meta:
    row = table.add_row()
    c0, c1 = row.cells
    c0.width = Cm(2.45)
    c1.width = Cm(11.2)
    style_cell(c0, "EEF5F5", bold=True, color=TEAL, text=label)
    style_cell(c1, "FFFFFF", text=value, size=8.3)
  for i, width in enumerate((2.45, 11.2)):
    table.columns[i].width = Cm(width)

  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(14)
  p.paragraph_format.space_after = Pt(3)
  add_run(p, "团队成员", size=10.5, bold=True, color=DEEP)
  members = [("周毅", "2406050223"), ("王亭今", "2406050224"), ("庞澳松", "2406050225"), ("刘亦扬", "2422040210")]
  team = doc.add_table(rows=1, cols=2)
  team.alignment = WD_TABLE_ALIGNMENT.CENTER
  team.autofit = False
  for col, (cell, label) in enumerate(zip(team.rows[0].cells, ("姓名", "学号"))):
    cell.width = Cm(7.76 if col == 0 else 5.6)
    style_cell(cell, "EAF4F3", bold=True, color=TEAL, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER, text=label)
  for name, sid in members:
    row = team.add_row()
    for col, (cell, text) in enumerate(zip(row.cells, (name, sid))):
      cell.width = Cm(7.76 if col == 0 else 5.6)
      style_cell(cell, "FFFFFF", size=10.0, align=WD_ALIGN_PARAGRAPH.CENTER, text=text)
  for i, width in enumerate((7.76, 5.6)):
    team.columns[i].width = Cm(width)

  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(18)
  add_run(p, "最终交付版 v4.2 · 验证证据与运行命令见第 7 章及附录 C", size=8.2, color=MUTED)


def abstract(doc):
  H1("abstract", "摘 要")
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(2)
  add_run(p, "ABSTRACT", size=9, bold=True, color=GOLD)
  _abs_start = len(doc.paragraphs)
  P(doc, "青河流域洪水预报系统（二期）要解决的核心问题不是再次提高模型率定精度，而是一期数值内核走向业务系统“最后一公里”：一次预报由谁在何种权限下发起、基于哪一版输入与参数、失败或退回如何留痕、结果能否独立复核，必须成为可验证的事实。为此，项目在保持 16 个参数、冻结参数集与四场黄金资料不变的前提下，把“资料—方案—预报—产品—审计”组织为单一业务闭环，并交付服务管理员、预报员、值班长、巡检员四类角色的同源 Web 工作台。", after=3)
  P(doc, "设计上不以功能数量取胜，而用一组相互约束的机制落实可追溯性：受理时冻结输入快照与模型/参数版本；产品签发后只读，并以“被更正前序”形成线性更正链；业务状态、审计、幂等记录与通知入箱在同一事务提交，通知投递由数据库 outbox 与有界重试与业务解耦；质控规则与超警阈值配置化，参数集经真实模型服务校验后登记新版本，并通过有界灰度、晋升、回滚生效，模型内核不热加载。课程规模下采用模块化单体加独立模型服务、单机两进程与零依赖原生前端，以可验证性优先于架构复杂度；O1/O3、真实遥测、消息队列、DLQ 等被明确裁剪。二期还修正了不透水面积蓄水记账，在不改变冻结参数与资料的前提下使水量守恒闭合。", after=3)
  P(doc, "交付版本实测：pytest 109 passed、60 subtests passed、0 failed、0 skipped，分支覆盖率 86%；OpenAPI 3.1（info.version 0.2.0）为 44 operations、18 app_writes、88 schemas、365 refs；SQLite 27 张表与 28 个触发器；四场冻结回归 4/4 满足门禁（最大 DC 降幅 1.48×10⁻⁵）；课程 UC3 UI_E2E_OK checks=23、基础工作台 UI_E2E_OK checks=42、控件 24 项，O2 预警面板已补界面取证；GitHub Actions 双作业通过，封版标签 m4-final 指向通过验证的提交。", after=3)
  P(doc, "本项目的体会是：领域软件工程的难点不在功能清单，而在让需求、设计、实现与验收证据彼此闭合并如实说明边界。四场资料为合成历史洪水、独立检验仅一场，高精度只证明数值内核与冻结基线一致，不构成真实洪水适用性承诺；系统单机单实例，没有消息队列、微服务网关或 DLQ/人工重放界面，99.9% 可用率与审计五年留存移出验收范围；企业微信群机器人仅在质控 P1 上验证真实值班群送达，超警通知尚无真实群送达；O2 仅基于模拟流量阈值，不含真实遥测、水位/多指标与外部应急联动。明确这些边界，比无法复核的“全面实现”结论更符合课程对责任、证据与工程判断的要求。", after=3)
  for _p in doc.paragraphs[_abs_start:]:
    _p.paragraph_format.line_spacing = 1.38
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(4)
  add_run(p, "关键词：", size=10, bold=True, color=TEAL)
  add_run(p, ABSTRACT_KEYWORDS, size=10)


def preface(doc):
  H1("preface", "报告说明")
  P(doc, "本报告是青河流域洪水预报系统（二期）v4.2 最终交付版的报告说明。正文以 v4.2 交付版本为准，全部结果、图表与契约计数对应当前版本；测试、契约与覆盖率日志位于 report/build/，界面与端到端证据位于 _evidence/（含 2026-12-31 补拍的 _evidence/o2-warning-ui/），界面回归截图与真实送达专项证据保留于 2026-12-30，O2 预警面板补拍于 2026-12-31。")
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(4)
  add_run(p, "口径说明", size=11, bold=True, color=DEEP)
  BL(doc,
    "编号口径：UC 只表示课件第 11 页的五项用例；第 4 章采用报告口径 FR-01–FR-32、NFR-01–NFR-13，M1–M5 与 O1–O4 保持课件原义，E-01–E-04 为项目扩展。仓库 docs/SRS.md 采用 FR-01–FR-28、NFR-01–NFR-06，两套编号内容对应，映射见附录 F，编号差异不代表需求缺失。",
    "数字口径：109 passed 与 60 subtests 分别计数，不相加折算；18 app_writes 是应用层 POST/DELETE 操作数，不是数据库表数；27/28 分别为业务/治理表数与不可变触发器数；模型参数统一按 K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X 书写。",
    "证据口径：第 7 章与附录 C 区分“当前实测”“专项验证”和“冻结基线”三类证据；109 项测试、86% 分支覆盖率、契约校验、参数集版本治理演示、界面回归、企业微信真实送达、O2 预警面板补拍、本机负载读数与 GitHub Actions 双作业共同构成当前交付证据；生产 SLA 与未实现能力另行明确标注。",
    "边界口径：实现、裁剪与已移出验收的项集中写在 3.6、6.6、7.6、9.2 与附录 F；课程评审可重点关注第 3、4、5、8 章，工程复核从第 2、6、7 章进入，运行维护使用附录 B。")


def toc(doc, page_map):
  p = doc.add_paragraph()
  p.paragraph_format.page_break_before = True
  p.paragraph_format.space_before = Pt(2)
  p.paragraph_format.space_after = Pt(4)
  para_border(p, "bottom", TEAL, "22", "6")
  add_run(p, "目 录", size=21, bold=True, color=DEEP)
  p = doc.add_paragraph()
  p.paragraph_format.space_after = Pt(3)
  add_run(p, "CONTENTS", size=9, bold=True, color=GOLD)
  for key, title_text, level in TOC_ENTRIES:
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing = Pt(11.7 if level else 12.8)
    pf.left_indent = Cm(0.62 if level else 0)
    pf.tab_stops.add_tab_stop(Cm(16.45), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    size = 9.7 if level == 0 else 8.4
    bold = level == 0
    color = DEEP if level == 0 else INK
    add_internal_link(p, "rpt_" + key, title_text, size=size, bold=bold, color=color)
    add_run(p, "\t", size=8.8, color=MUTED)
    add_pageref_field(p, "rpt_" + key, placeholder=str(page_map.get(key, "00")), size=8.8,
             bold=bold, color=TEAL if level == 0 else MUTED)


def chapter1(doc):
  H1("ch1", "第1章 背景与成果总览")
  H2("s11", "1.1 背景与问题")
  P(doc, "青河流域洪水预报的一期工作完成了三水源新安江模型的选型、率定与四场历史洪水验证，形成了冻结参数集、黄金资料与可重复的数值基线。但一个课程项目只停留在“模型能算出一条过程线”，还不能回答业务评审最关心的四个问题：谁在什么权限下发起和签发了预报，输入与参数是哪一版，失败或退回如何留痕，结果能否被独立复核和回放。")
  P(doc, "二期需要解决的是从数值内核到业务系统的“最后一公里”。一期遗留的风险集中在四处：参数和模型边界没有版本化约束，人工起报缺少输入快照和异步任务记录，复核签发没有不可变产品与追责链，运行期缺少质控、监控、通知和自动调度的闭环。课程复盘又带来两个额外约束：课程用例必须与工程扩展分开表达；报告、接口与测试的数字必须能相互对上。")
  P(doc, "因此，本项目的核心问题不是再训练一个更高精度的模型，而是在不改变冻结资料与 16 个参数的前提下，把“资料—方案—预报—产品—审计”做成可验证的业务对象，并把每一步工程判断落到可复核的证据上。本报告围绕这一目标展开：第 2 章说明数值基础与二期再验证，第 3 章给出质量保证与交付状态，第 4–6 章说明需求、设计与实现，第 7–8 章给出验证结果与课程要求对照，第 9 章总结不足与后续路线。")
  H2("s12", "1.2 建设目标、范围与工程判断")
  P(doc, "建设目标可以概括为“一个闭环、四条主线、四类角色”。一个闭环是任何正式产品都能回溯到唯一预报、唯一输入快照、方案修订、模型版本、参数集版本与签发审计；四条主线是资料与质控、方案与调度、预报与产品、通知与治理；四类角色是 admin、forecaster、chief、inspector，分别承担管理、起报、签发与巡检职责。目标是否达成不取决于功能数量，而由四条可检验标准约束：")
  BL(doc,
    "可追溯：任一正式产品可回溯到唯一预报、输入快照、方案修订、模型版本、参数集版本与签发审计记录。",
    "可复现：相同输入与版本重算结果一致；历史预报可只读回放、对比与导出，不因后续版本演进而漂移。",
    "可追责：制作、签发、治理、巡检四类角色权限分离；关键写操作具备幂等、同事务审计与可核验的哈希链。",
    "可复核：测试、契约、数值回归、界面操作与报告核验共享同一组计数口径，任何结论都能回到日志、代码或截图；未实现与裁剪项必须显式标注。")
  P(doc, "围绕这些目标，本项目作了四项主要工程判断。第一，采用“模块化单体应用 + 独立模型服务”而非微服务：课程规模下不引入服务发现、消息队列或分布式事务，依靠显式事务、唯一约束与不可变触发器保证一致性，同时以内部 HTTP 与内部令牌保留模型计算边界。第二，坚持“输入快照 + 版本引用 + 不可变产品 + 线性更正链”，不允许覆盖重算、原地修改参数或删除历史产品，因为业务评审关心的是当时依据哪一版输入和参数作出了什么决定。第三，把业务状态、审计、幂等记录与通知入箱放在同一事务，再以数据库 outbox 异步投递并允许有界重试，使通知渠道故障不阻断业务提交。第四，对能力边界作显式裁剪：O1/O3、真实遥测驱动预警、模型热加载与自动训练、消息队列/网关/DLQ 和生产级高可用均不纳入本期，O2 只基于模拟流量与 YAML 阈值实现；这些限制在后续章节和附录中持续标注。")
  P(doc, "范围上，本版已实现并验证资料质控、参数集与方案治理及灰度、起报/回放与异步预报、复核签发/更正与不可变产品、UC3 只读对比与两类导出、调度与排队初态校正、O2 模拟流量超警、通知/监控/审计以及四类角色工作台；明确未实现或裁剪 O1/O3、真实遥测与整点自动入库、水位/多指标预警及外部联动、模型代码运行期热加载、消息队列/微服务网关/DLQ、多副本高可用与生产 SLA。详细能力边界见 3.6、6.6、7.6、9.2 与附录 F，本章不再逐项展开。")
  H2("s13", "1.3 主要工作与交付概览")
  P(doc, "v4.2 的交付物由“系统实现 + 契约 + 证据 + 文档”四部分组成。表 1-1 只给出主要交付物及核验入口，避免在开篇重复后续章节的逐项数字；完整门禁结果与证据分类见第 3、7 章及附录 C。")
  T(doc, "表 1-1 v4.2 主要交付物与核验入口", [
    "维度", "主要交付物", "核验结果与证据位置",
  ], [
    ("数值基础", "三水源新安江模型、16 参数、四场冻结资料与 calib-2023A", "四场冻结回归 4/4 满足门禁（最大 DC 降幅 1.48×10⁻⁵）；第 2 章、report/build/v41-regression.json"),
    ("业务系统", "模块化单体应用、独立模型服务、四角色原生单页工作台", "27 张表、28 个不可变触发器；UC1–UC5 业务闭环；第 3–6 章、src/qinghe、web/"),
    ("接口契约", "OpenAPI 3.1，info.version 0.2.0，RBAC 与信任边界", "44 operations / 18 app_writes / 88 schemas / 365 refs；openapi.yaml、report/build/v41-contract.log"),
    ("验证证据", "自动化测试、覆盖率、数值回归、无头 Edge 与 O2 预警面板补拍", "109 passed / 60 subtests；86% 分支覆盖率；课程 UC3 UI_E2E_OK checks=23、基础工作台 UI_E2E_OK checks=42、控件 24 项、O2 面板 47 项；第 7 章、附录 C"),
    ("文档与报告", "v4.2 DOCX/PDF、构建与核验脚本、附录 A–F", "DOCX/PDF 均由工具生成并核验，核验日志 report/build/v42-report-check.log；tools/build_report_v4.py、tools/check_report_v4.py"),
  ], [1.7, 5.3, 7.4], font_size=8.2)
  P(doc, "需要强调，交付成果不是“功能清单的堆砌”。系统在数据层用不可变触发器保护快照、过程线、指标、审计与产品；在服务层用同一事务把状态、审计、幂等键与通知 outbox 绑定；在接口层用角色白名单拒绝越权写操作；前端只做同源渲染与交互。这些约束共同支撑了“谁在何时基于哪一版输入做了什么”的主问题，也是后续设计、实现与验收章节反复检验的主线。")

  H2("s14", "1.4 项目过程、团队分工与配置管理")
  H3(doc, "1.4.1 过程模型选择与迭代组织")
  P(doc, "项目比较了三种过程模型：严格瀑布模型要求在编码前冻结全部需求，难以适应课程推进中陆续出现的 UC3 历史复盘、O2 超警预警、R4 参数集版本治理、R6 浏览器控件、R8 企业微信通知等增量；完整 Scrum 的角色与仪式对四人课程团队而言维护成本偏高；因此项目实际采用“轻量增量迭代 + 里程碑门禁”：以可运行的纵向切片为迭代单位，每轮切片同时交付需求/契约、实现、测试、证据与文档，里程碑以需求追踪、自动化测试、契约校验、数值回归、界面实测和报告核验等门禁作为出口。")
  P(doc, "迭代按业务风险与课程优先级推进：先冻结一期数值基线与参数集，修正水量平衡记账并建立四场回归门禁；随后打通资料质控—方案—起报/回放—异步计算—复核签发/更正—通知与审计的主业务闭环；再补充参数集版本登记、灰度、晋升与回滚，调度游标、排队初态校正、受控删除、企业微信真实送达和本机负载观测等工程增强；最后完成课程 UC3 只读复盘、O2 超警预警、浏览器专项验收和报告封版。每轮迭代不追求功能数量，而要求增量能够独立运行、被自动化测试覆盖，并留下可复核证据。")
  H3(doc, "1.4.2 过程管理机制")
  P(doc, "项目用四项机制约束过程质量。第一，需求与变更受控：需求按 UC、FR、NFR、M/O/E 分域编号，需求追踪矩阵维持“需求—设计—实现—验证”的对应；新增或调整需求时同步更新需求、契约、测试与报告，不以口头约定替代文档。第二，质量门禁前置：每次提交和合并前按统一命令执行测试、分支覆盖率、数值回归、契约校验、Ruff、文档与报告检查，本地与 GitHub Actions 使用同一套口径。第三，证据与版本留存：测试日志、回归 JSON、界面截图、端到端记录分别保存在 report/build/ 与 _evidence/，报告由脚本生成并核验，关键结论能够回到具体提交、日志或截图。第四，轻量评审与边界管理：采用“作者自检 + 非作者评审 + 可处置意见”的轻量方式，评审重点关注冻结资料与基线是否被误改、权限与模型边界是否被绕过、门禁是否被放松以及证据能否重跑；未实现与裁剪项集中登记，避免把计划或可演示写成已完成能力。")
  H3(doc, "1.4.3 团队成员分工与协作")
  P(doc, "四名成员按职责域和纵向切片交叉协作。需要区分的是，系统中的 admin、forecaster、chief、inspector 是软件权限角色，不等同于团队四人的分工。下表给出主责划分；测试、文档与交叉复核由全员共同参与。")
  T(doc, "表 1-2 团队成员分工与主要交付", [
    "成员", "主责领域", "关键交付与证据", "协作与复核接口",
  ], [
    ("王亭今", "过程与配置管理、数值基线与发布", "Git 分支/合并/封版流程、GitHub Actions 与报告生成核验；数值内核、水量平衡、四场回归门禁与 v4.2 报告", "汇总各域证据，组织封版回检；与庞澳松核对模型/参数冻结边界"),
    ("庞澳松", "领域模型、数据与核心业务后端", "业务数据库与不可变约束、预报流水线、方案治理、签发/更正、调度、通知与 O2 预警及对应测试", "与刘亦扬共同维护状态机、错误码、幂等与接口契约"),
    ("刘亦扬", "接口契约、安全与前端工作台", "OpenAPI 契约与 RBAC、认证会话、原生单页工作台、详情/对比/导出与界面截图证据", "与周毅共同维护无头 Edge 脚本与页面验收用例"),
    ("周毅", "测试与质量工程、部署运维与证据文档", "pytest/覆盖率/契约检查、浏览器验收脚本、Docker/Compose、备份恢复、证据索引与运行手册", "执行门禁并回归缺陷；与王亭今对账报告数字与证据快照"),
  ], [1.35, 3.3, 6.3, 5.0], font_size=7.8)
  H3(doc, "1.4.4 Git 与配置管理")
  P(doc, "仓库以 main 作为可复现的稳定主干，功能或文档改动在 feature/<主题>、docs/<主题> 分支完成，一次分支聚焦一个可说明的目标；提交信息采用 Conventional Commits 风格，说明改了什么、为什么改以及如何验证；功能分支检查通过后合入 main，合并保留 --no-ff 合并节点，重要交付以标签封存（如 m4-final）。从仓库历史可见，UC3、R4、R6、R8、O2 等增量均在独立分支或主题提交中推进，随后通过合并提交、封版标签和 CI 记录进入交付线。")
  P(doc, "配置管理遵循“冻结资料不改写、版本演进可追溯”的原则：模型参数集 YAML、黄金资料与一期基线按版本登记，不能用修改基线或放宽门禁来让测试通过；.gitattributes 显式保留一期 manifest 导出文件的原始换行字节，避免 Windows 换行转换改变黄金指纹；数据库、缓存、令牌和临时环境文件不入库。提交前在本地执行回归、pytest、覆盖率、Ruff、契约、文档和报告检查；远端 GitHub Actions 的 verify 与 container-build-and-http 双作业再次执行测试、契约、报告核验、容器构建与 HTTP 黄金路径，并上传证据工件。合并后回检 main 的测试、契约与 git status，同步更新交付记录、测试报告和总结报告，做到提交、证据与报告三方一致。")


def chapter2(doc):
  H1("ch2", "第2章 数值基础与精度验证")
  H2("s21", "2.1 模型结构与冻结参数集")
  P(doc, "数值内核为三水源新安江模型，源码位于 src/xaj。模型以 6 小时为时段，输入面雨量、蒸发皿蒸发与初始状态（WU、WL、WD、S、QS、QI、QG），经蒸散发、蓄满产流、自由水蓄量水源划分、三水源线性水库汇流与马斯京根河道演算，输出出口断面流量及逐时段水源分量。一期论文与一期冻结报告已给出模型方程，本报告不重复推导，只固定与软件实现相关的边界：40 个时段、6 小时步长、16 个参数、单流域 qinghe、模型版本 xaj 1.0.0。")
  P(doc, "参数集 calib-2023A 由一期三场率定洪水（event1–event3）联合率定得到，event4 留作独立检验未参与率定；参数集为 status: frozen 的 YAML；应用启动时读取仓库 YAML 计算 SHA-256 并只读登记，另允许管理员经 POST /api/v1/param-sets 登记经真实模型服务校验的新版本（非修改或删除旧版本）。参数集表以 (name, version) 为主键并带只读触发器，任何 UPDATE/DELETE 都被拒绝；版本启用走方案灰度绑定、晋升与回滚，不原地改表。")
  T(doc, "表 2-1 16 个模型参数与 calib-2023A 冻结取值", [
    "符号", "物理含义", "参数组", "calib-2023A", "initial-v0（对照）",
  ], [
    ("K", "蒸散发折算系数", "蒸散发", "0.754004", "0.75"),
    ("WUM", "上层蓄水容量（mm）", "产流", "20.047939", "15"),
    ("WLM", "下层蓄水容量（mm）", "产流", "58.477113", "70"),
    ("WDM", "深层蓄水容量（mm）", "产流", "26.170563", "25"),
    ("C", "深层蒸散发系数", "蒸散发", "0.118072", "0.2"),
    ("B", "蓄水容量曲线指数", "产流", "0.348544", "0.5"),
    ("IM", "不透水面积比例", "产流", "0.001167", "0.02"),
    ("SM", "自由水蓄水容量（mm）", "水源划分", "18.240064", "35"),
    ("EX", "自由水蓄水容量曲线指数", "水源划分", "1.812758", "1.5"),
    ("KI", "壤中流消退系数", "水源划分", "0.170969", "0.35"),
    ("KG", "地下水消退系数", "水源划分", "0.161254", "0.1"),
    ("CS", "地表水消退系数", "汇流", "0.626424", "0.55"),
    ("CI", "壤中流消退系数", "汇流", "0.556912", "0.5"),
    ("CG", "地下水消退系数", "汇流", "0.952260", "0.95"),
    ("KE", "马斯京根河段传播时间（h）", "河道汇流", "13.446909", "6"),
    ("X", "马斯京根楔蓄权重（0–0.5）", "河道汇流", "0.164837", "0.3"),
  ], [1.3, 6.0, 2.3, 3.4, 3.5], align=["center", "left", "center", "right", "right"], font_size=8.4)
  N(doc, "数据来源：configs/params/qinghe/calib-2023A.yaml 与 initial-v0.yaml；calib-2023A 采用一期 best_params.csv 发布的 6 位小数。NFR-13 的“改配置不改代码”在此体现为参数随 YAML 冻结登记；新版本可在运行期经真实模型服务校验后登记，并通过灰度、晋升、回滚生效；已登记记录不可改删，模型内核不热加载，属于部分配置化。")
  T(doc, "表 2-2 四场冻结资料与初始状态", [
    "场次", "用途", "起止时间（6h 时段）", "时段数", "面雨量(mm)", "实测洪峰(m³/s)", "初始 WU/WL/WD/S", "初始 QS/QI/QG",
  ], [
    ("event1", "率定 1", "2023-06-22 00:00 至 2023-07-01 18:00", "40", "104.0", "274.1", "20.0 / 1.8 / 0.0 / 25.0", "0.5 / 3.0 / 6.0"),
    ("event2", "率定 2", "2023-07-16 00:00 至 2023-07-25 18:00", "40", "150.0", "853.1", "20.0 / 24.3 / 0.0 / 25.0", "0.5 / 3.0 / 6.0"),
    ("event3", "率定 3", "2023-08-04 00:00 至 2023-08-13 18:00", "40", "114.0", "690.5", "20.0 / 39.0 / 0.0 / 25.0", "0.5 / 3.0 / 6.0"),
    ("event4", "独立检验", "2023-08-27 00:00 至 2023-09-05 18:00", "40", "111.0", "403.0", "20.0 / 13.2 / 0.0 / 25.0", "0.5 / 3.0 / 6.0"),
  ], [1.55, 1.6, 4.1, 1.0, 1.45, 1.85, 2.4, 2.05], align=["center", "center", "left", "center", "right", "right", "center", "center"], font_size=7.7)
  N(doc, "数据来源：data/golden/events_index.csv、data/golden/events/event1–event4.csv。四场均为合成历史资料，并非真实测站遥测序列；精度结论不可外推为真实洪水的普遍精度承诺。")
  H2("s22", "2.2 率定与独立检验")
  P(doc, "一期率定采用差分进化全局搜索与 Nelder–Mead 局部精修，目标函数为三场加权误差；率定过程与结果在一期冻结报告中已冻结，本项目不再次率定，不修改黄金资料和参数。表 2-3 给出一期基线的四场指标，用于说明二期实现所继承的数值起点；其中 event1–event3 为率定场，event4 为未参与率定的独立检验场。")
  T(doc, "表 2-3 一期冻结基线的四场精度指标", [
    "场次", "角色", "DC", "RMSE(m³/s)", "KGE", "洪峰误差(%)", "峰现时间误差(h)", "径流深误差(%)",
  ], [
    ("event1", "率定 1", "0.999738", "1.2153", "0.995759", "-1.405", "0.0", "-0.423"),
    ("event2", "率定 2", "0.998388", "9.1589", "0.996969", "+1.918", "0.0", "+0.245"),
    ("event3", "率定 3", "0.999730", "3.0125", "0.998195", "+0.543", "0.0", "-0.030"),
    ("event4", "独立检验", "0.999056", "3.4967", "0.986095", "+1.627", "6.0", "-0.936"),
  ], [1.55, 1.6, 1.75, 2.15, 1.95, 2.0, 2.35, 2.35], align=["center", "center", "right", "right", "right", "right", "right", "right"], font_size=8.2)
  N(doc, "数据来源：data/golden/baseline.json（一期冻结基线，generated_at 2026-12-25）。这些是一期冻结基线指标，不是二期再次率定的结果；二期只验证实现改进未造成回归。")
  F(doc, "fig2-1-phase1-calibration-v42.png", 14.6, "图 2-1 三场率定洪水的一期基线与率定后过程线", "来源：一期冻结图表（report/assets/fig2-1-phase1-calibration-v23.png）。率定期为 event1–event3；实线为实测，虚线为模拟。")
  P(doc, "从指标看，四场 DC 均高于 0.998，其中三场高于 0.999（event2 为 0.9984，是四场中最低但仍在同一精度量级）；KGE 均高于 0.986，洪峰误差绝对值小于 2%，径流深误差绝对值小于 1%；event4 的峰现时间误差为 6 小时，即一个 6 小时时段，与模型时段离散化一致。该精度建立在合成资料与一期率定参数之上，评审时应把它理解为“数值内核正确性与冻结基线”的证据，而不是工程适用性的全部证据。")
  F(doc, "fig2-2-phase1-validation-v42.png", 14.6, "图 2-2 独立检验场 event4 的一期基线过程线", "来源：一期冻结图表（report/assets/fig2-2-phase1-validation-v23.png）。event4 未参与率定，仅用于独立检验；曲线与指标来自冻结基线。")
  H2("s23", "2.3 水量平衡改进")
  P(doc, "二期在不改变 16 个参数、不改变冻结资料、不改变模型版本契约的前提下，修正了一处不透水面积的蓄水记账：一期把不透水面积上的产流 RIM 直接计入径流，但未同步扣减相应蓄水容量，导致在 IM 很小但仍非零时，逐时段水量闭合存在微小偏差。二期统一为“先按不透水面积比例 RIM=PE·IM 计算不透水径流，再从蓄水容量中扣除该部分蓄水；不透水径流不再重复进入蓄满产流”。")
  formula(doc, "RIM = PE · IM；R = RS + RI + RG；W(t+1) = W(t) + P(t) − E(t) − R(t)")
  P(doc, "其中 PE 为净雨，IM 为不透水面积比例，RS/RI/RG 分别为地表、壤中与地下径流，W 为流域总蓄水量。改进后四场冻结事件的总蓄量—降水—蒸发—径流闭合误差控制在数值容差内；同时新增极端降雨、极端干旱、零降雨零蒸发、初始蓄量高于容量等边界测试，确保不会通过“创造水量”来改善拟合，也不会因不透水面积径流重复计算而破坏守恒。")
  BL(doc,
    "保持冻结：16 参数与 calib-2023A 参数集未再次率定，event1–event4 输入未改；DC 门禁为每场 current_dc ≥ reference_dc − 0.01。",
    "实现位置：src/xaj/model.py 的产流/汇流过程与 tests/test_water_balance.py 的守恒测试；测试覆盖所有场次及极端边界。",
    "验收含义：二期数值回归 4/4 通过且水量闭合；该结论只说明记账修正没有破坏既有拟合与守恒，不构成对新资料外推能力的证明。")
  P(doc, "这项修正体现的工程原则是：先修正守恒记账缺陷，再接受冻结资料与参数的回归检验，而不是通过重率定或放宽门禁掩盖问题。由于 calib-2023A 的 IM=0.001167 很小，修正对总径流影响有限，四场 DC 仅在 10⁻⁵ 量级发生变化；这解释了 2.4 中“回归通过但并非逐位相同”的现象，也说明门禁的作用是防止实现改进造成退化，而不是证明模型对真实洪水的适用性。")
  H2("s24", "2.4 二期回归、结果解释与边界")
  P(doc, "四场冻结回归按“当前 DC 相对基线 DC 的降幅不超过 0.01”判定。pytest 的 tests/test_regression_gate.py::test_real_four_event_regression 调用 regression.run_regression()，四场逐项断言与单场 subTest 均通过；最大 DC 降幅出现在 event3，为 1.48×10⁻⁵，远小于 0.01 阈值。event1 当前 DC 为 0.99973309、event4 为 0.99906088，与 report/build/v41-regression.json 记录一致；相对冻结基线的差异均在门禁容差内（event2、event4 甚至略高于基线），说明水量平衡记账修正没有破坏既有拟合。独立回归结果以 report/build/v41-regression.json 保存，便于复核。")
  T(doc, "表 2-4 四场冻结回归的门禁结果（交付版本运行）", [
    "场次", "角色", "基线 DC", "当前 DC（运行）", "DC 降幅", "当前 RMSE(m³/s)", "门禁", "证据属性",
  ], [
    ("event1", "率定 1", "0.999738", "0.999733", "0.0000050", "1.2267", "PASS", "pytest 运行"),
    ("event2", "率定 2", "0.998388", "0.998388", "-0.0000005", "9.1575", "PASS", "pytest 运行"),
    ("event3", "率定 3", "0.999730", "0.999715", "0.0000148", "3.0939", "PASS", "pytest 运行"),
    ("event4", "独立检验", "0.999056", "0.999061", "-0.0000045", "3.4884", "PASS", "pytest 运行"),
  ], [1.25, 1.45, 1.95, 2.35, 2.05, 2.4, 1.2, 1.8], align=["center", "center", "right", "right", "right", "right", "center", "center"], font_size=7.9)
  N(doc, "数据来源：tests/test_regression_gate.py（交付版本运行）、report/build/v41-regression.json 与 data/golden/baseline.json。门禁规则：fail if reference_dc − current_dc > 0.01，每场独立判定。")
  P(doc, "数值证据的边界需要单独说明：第一，全部四场为合成资料，长度固定为 40 时段、步长 6 小时，模型没有接入实时遥测，也没有滚动修正；第二，精度高是因为冻结基线与率定参数来自同一批资料，独立检验场只有一场；第三，水量平衡与异步业务系统通过输入快照与参数版本解耦；系统允许在运行期登记新参数集版本并按方案做有界灰度/晋升/回滚，但每条预报冻结提交时选中的版本，已生成预报不会因后续治理动作而改变；不存在原地热改 YAML 或在线自动调优，模型内核代码仍随仓库发布。第 3 章将说明，工程上用“冻结记录 + 版本化方案 + 不可变快照 + 显式灰度”守住这些边界。")


def chapter3(doc):
    H1("ch3", "第3章 质量保证与交付状态")
    H2("s31", "3.1 质量保证体系")
    P(doc, "系统以“可执行的自动门禁 + 可复核的原始证据”作为质量保证的基本方法。需求、设计和实现之间的对应关系先固化为需求追踪矩阵与 OpenAPI 契约，再由单元测试、集成测试、契约校验、数值回归、界面实测、文档检查与报告核验共同验证。各项活动相互独立又共享同一组交付数字，避免单一测试或口头说明替代全面验证。图 3-1 给出质量保证体系的主要输入、验证活动与输出结果。")
    F(doc, "fig3-1-quality-gates-v42.png", 15.0, "图 3-1 质量保证体系与门禁闭环", "来源：依据 .github/workflows/ci.yml、tools/ 与验证日志绘制（report/assets/fig3-1-quality-gates.png）。")
    T(doc, "表 3-1 质量保证活动与作用", [
        "活动", "主要内容", "质量目标",
    ], [
        ("需求与设计评审", "统一 UC/FR/NFR/E 编号，检查角色、事务边界、契约与数据模型的一致性", "形成可追踪的设计基线"),
        ("单元与集成测试", "pytest 全量执行，分支覆盖率门禁 --fail-under=80", "验证行为正确性并防止回归"),
        ("契约与权限检查", "validate_contract.py 对照 OpenAPI、路由、角色矩阵与应用写操作", "保证接口、权限与统计口径一致"),
        ("数值回归与守恒", "四场冻结洪水按 DC 降幅阈值 0.01 判定，并校验水量平衡", "保证实现改进不降低模型精度"),
        ("界面与部署验证", "真实无头 Edge 操作脚本、Compose 构建、容器 HTTP 与健康检查", "保证关键路径可运行、可观察"),
        ("文档与报告审计", "check_docs.py 检查数字与链接，check_report_v4.py 检查结构、图表与字体", "保证对外材料与系统结果一致"),
        ("托管持续集成", "GitHub Actions 的 verify 与 container-build-and-http 两个作业", "保证交付版本可独立复现"),
    ], [2.7, 7.6, 4.3], font_size=8.2)
    H2("s32", "3.2 自动化测试体系")
    P(doc, "自动化测试以 pytest 为统一入口，按业务能力和验证目标组织为数值内核、回归与调度、业务与治理、版本发布、课程复盘、契约与文档资产六组。模型算子、参数校验、水量平衡与输入快照保证“算得对”；任务认领、幂等、重试、恢复与调度游标保证“跑得稳”；方案治理、产品签发、更正、审计与受控删除保证“管得住”；课程 UC3 的只读对比、两类 CSV 与下载内容通过专门测试验证。表 3-2 汇总各测试层的覆盖范围与结果。")
    T(doc, "表 3-2 自动化测试分层与结果", [
        "层次", "覆盖范围", "代表测试", "结果",
    ], [
        ("模型与数值", "模型算子、参数校验、水量平衡、冻结参数集与黄金资料", "tests/test_water_balance.py、tests/test_regression_gate.py", "全部通过"),
        ("回归与调度", "四场冻结回归门禁、调度游标、等待/阻断/耗尽、排队期初态校正", "tests/test_regression_gate.py、tests/test_phase2.py", "全部通过"),
        ("业务与治理", "RBAC、幂等、方案治理、产品签发与更正、通知重试、监控、数据质控", "tests/test_day28.py、tests/test_day29.py、tests/test_day30_increments.py", "全部通过"),
        ("参数集版本治理", "版本登记、灰度分桶、晋升、回滚、版本冻结与审计", "tests/test_r4_rollout.py（4 项）", "4 passed"),
        ("课程 UC3 复盘", "两条成功预报对比、逐时段 CSV、误差分析 CSV 与下载内容", "tests/test_uc3_review.py（5 项）", "5 passed"),
        ("契约、部署与文档资产", "OpenAPI 路径与角色、部署文件、脚本、文档链接与报告结构", "tests/test_backend.py、tests/test_deploy_assets.py 与 tools/validate_contract.py", "全部通过"),
        ("合计", "全部测试函数与子测试", "109 个测试函数、60 个 subtests", "0 failed / 0 skipped"),
    ], [2.4, 6.0, 4.5, 1.7], font_size=8.0)
    N(doc, "说明：109 是 pytest 测试函数数，60 subtest 指子测试数，两者不相加折算。分支综合覆盖率为 86%，其余指标由覆盖率日志、契约日志与界面实测记录分别保存。")
    H2("s33", "3.3 关键质量属性验证")
    P(doc, "质量属性不能只靠“功能可用”推断，需要针对正确性、一致性、可靠性、不可变性、可用性、运维性与可维护性分别给出可检查证据。下列七项验证覆盖系统的关键风险面。")
    H3(doc, "3.3.1 数值正确性")
    P(doc, "模型采用冻结的三水源新安江参数集与四场洪水资料，四场冻结回归按“当前 DC 相对基线 DC 的降幅不超过 0.01”判定，结果 4/4 通过，最大降幅为 1.48×10⁻⁵（event3），event4 降幅为负值并保持独立检验意义。水量平衡测试验证产流、汇流与蒸散发在长序列与极端边界下的守恒关系；率定与冻结基线只读，运行期只允许登记新的参数集版本，不修改既有版本。")
    H3(doc, "3.3.2 契约与权限一致性")
    P(doc, "OpenAPI 3.1 契约以 info.version 0.2.0 固定，validate_contract.py 校验路径、方法、operationId、schema 与角色矩阵。交付结果为 44 operations、18 app_writes、88 schemas、365 refs；其中 18 app_writes 是非登录、非健康检查、非模型服务的应用层 POST/DELETE 操作数，不是数据库表数。契约测试保证每个受保护操作的角色白名单与路由一致，越权访问返回 403，用户、方案与产品的数据归属在服务端判定。")
    H3(doc, "3.3.3 异步可靠性与幂等")
    P(doc, "预报提交采用幂等键与持久化任务状态，同一幂等键重放返回原结果；任务认领通过条件更新保证 queued→running 只发生一次，尝试次数 attempt_count 随事务持久化；可重试瞬态错误在同一执行任务内按有界退避重试（默认首次加 2 次重试，总尝试上限 3 次），不单独持久化下一次重试时间；不可重试错误直接 failed，重试耗尽同样 failed，均不产生产品。受理事务冻结输入快照并写审计/幂等；成功事务写入过程线、指标与末状态，并在同一事务完成超警判别、预警写入与通知入箱。调度游标持久化、到期触发以及等待/阻断/耗尽分支均有测试。")
    H3(doc, "3.3.4 数据不可变与可追溯")
    P(doc, "SQLite 共 27 张业务与治理表，28 个触发器保护 15 张关键表：参数集、参数集制品、灰度分配、批次、观测、方案修订、删除墓碑、输入快照、过程线、指标、幂等记录、审计与产品共 13 张表禁改禁删；质控告警与超警预警仅禁删除、允许确认更新。方案以修订递增、激活与回滚写审计；预报受理时冻结参数集与模型版本，已生成预报不会因后续升级或治理变化而改变；产品签发与更正保留前序产品链，更正不覆盖原记录。审计日志按哈希链串联，admin 可校验链完整性，关键写操作与幂等键在同一事务内落库。")
    H3(doc, "3.3.5 界面可用性")
    P(doc, "界面采用同源 HTML/CSS/JavaScript 与原生 SVG 过程线，不依赖前端框架或外部图表库，浏览器不直连数据库或模型服务，角色菜单与操作按钮由服务端权限决定。真实无头 Edge 端到端验证覆盖四类场景：课程 UC3 历史场次对比、逐时段 CSV 与误差分析 CSV 导出共 23 项检查；调度游标、排队初态校正与受控删除控件共 24 项检查；基础工作台 42 项检查与 9 张截图；O2 超警预警面板补拍 47 项检查与 11 张截图。页面覆盖规则说明、错误分支、只读与权限限制；输入框、下拉框、日期与数字格式均校验后提交。验证截图与 JSON 记录保存于 _evidence/forecast-review/、_evidence/r6-browser-controls/ 与 _evidence/o2-warning-ui/。")
    H3(doc, "3.3.6 部署与运维")
    P(doc, "仓库提供 Dockerfile、Compose 编排、健康检查、备份与恢复脚本、只读静态工作台与独立模型服务。容器以非 root 用户运行，根文件系统只读，时区与启动命令固定；/health 检查数据库、模型服务与运行依赖，GET /api/v1/monitoring/daily 记录任务与通知健康。验证包括镜像构建、容器 HTTP 黄金路径、备份恢复、恢复后审计链校验与数据库迁移。备份脚本可按时间戳生成一致性快照，恢复脚本在独立目录还原并验证；值班操作按 RUNBOOK 执行，敏感配置通过环境变量提供，启动时校验默认口令与令牌已替换。")
    H3(doc, "3.3.7 可维护性与可复现性")
    P(doc, "代码按领域拆分模块，类型注解贯穿服务、模型与调度；Ruff 检查无告警。报告与文档通过脚本校验：check_docs.py 核对 Markdown 本地链接、关键数字与术语，check_report_v4.py 核对 DOCX/PDF 结构、图表计数、目录页码、书签、字体与证据快照。GitHub Actions 在托管环境执行 pytest、契约校验、Compose 构建与容器 HTTP 验证，封版标签指向通过验证的提交；本地与远端使用同一套命令与日志口径。")
    H2("s34", "3.4 质量门禁与验证结果")
    P(doc, "质量门禁按“门禁—判定规则—交付结果—证据”四列管理，只有全部通过才允许发布。表 3-3 给出当前交付版本各门禁的最终结果；门禁不依赖人工目测，任何一项失败都会阻止报告或镜像作为交付版本发布。")
    T(doc, "表 3-3 质量门禁、判定规则与交付结果", [
        "门禁", "判定规则", "交付结果（2026-12-31）", "证据",
    ], [
        ("测试与覆盖率", "pytest 全通过且无跳过；覆盖率 --fail-under=80", "109 passed / 60 subtests / 0 failed / 0 skipped；综合覆盖率 86%", "report/build/v41-pytest.log、v41-coverage.log"),
        ("接口契约", "validate_contract 成功且 operations/schemas/refs 与报告一致", "44 operations / 18 app_writes / 88 schemas / 365 refs；info.version 0.2.0", "report/build/v41-contract.log"),
        ("数值回归", "四场 current_dc ≥ reference_dc − 0.01；水量闭合", "4/4 PASS，最大 DC 降幅 1.48×10⁻⁵；水量平衡测试通过", "report/build/v41-regression.json、tests/test_regression_gate.py"),
        ("界面路径", "无头 Edge 按真实操作脚本执行，失败即非零退出", "课程 UC3 23 项、控件 24 项、基础工作台 42 项、O2 预警面板 47 项检查全部通过", "_evidence/forecast-review/、_evidence/r6-browser-controls/、_evidence/o2-warning-ui/"),
        ("静态检查", "Ruff 对全部源码、测试与脚本无告警", "All checks passed!", "report/build/v41-ruff.log"),
        ("文档与报告", "本地链接、数字口径、DOCX/PDF 结构与字体全部通过", "DOCS_CHECK_OK；报告检查全部 PASS；PDF 字体全部嵌入", "report/build/v41-docs.log、report/build/v42-report-check.log"),
        ("持续集成与封版", "托管 CI 的 verify 与 container-build-and-http 均成功", "两个作业 success；封版标签 m4-final 指向通过验证的提交", "GitHub Actions 记录"),
    ], [1.9, 3.6, 5.6, 3.5], font_size=7.9)
    P(doc, "门禁联动保证统计数字可对账：109 个测试函数与 60 个 subtests 分别计数，44 个 OpenAPI 操作、88 个 schema、365 个引用与契约日志一致；数据库对象为 27 张表与 28 个触发器，不与应用写操作数混用。数值回归在每次全量 pytest 中运行，且另存 v41-regression.json 作为机器可读证据。")
    H2("s35", "3.5 验证证据与可复现性")
    P(doc, "证据分为当前实测、专项验证与冻结基线三类，正文中的关键数字均能追溯到稳定日志、JSON 结果、界面截图或代码测试。当前实测指自动化测试、覆盖率、契约、静态检查、界面与托管 CI 的直接结果；专项验证指参数集版本治理演示、企业微信真实送达与本机负载观测；冻结基线指一期正式报告的本地 HTTP、容器、备份恢复、早期回归 JSON 与截图，仅用于说明数值与部署基线，不作为 v4.2 当前测试结果。")
    T(doc, "表 3-4 验证证据类别与来源", [
        "证据类别", "存放位置或来源", "内容",
    ], [
        ("自动化测试", "report/build/v41-pytest.log、v41-coverage.log", "109 passed / 60 subtests；分支综合覆盖率 86%；未覆盖分支清单"),
        ("契约与静态检查", "report/build/v41-contract.log、v41-ruff.log", "44/18/88/365 契约计数、角色矩阵、Ruff 无告警"),
        ("数值回归", "report/build/v41-regression.json", "四场 DC 与 RMSE、门禁判定、水量平衡结果"),
        ("界面与专项验证", "_evidence/forecast-review/、_evidence/r6-browser-controls/、_evidence/o2-warning-ui/、_evidence/r8-wecom-latency/、_evidence/r9-nfr/", "无头 Edge 操作日志与截图、O2 预警面板补拍、通知真实送达时延记录、本机负载读数"),
    ("文档与报告核验", "report/build/v41-docs.log、v42-report-check.log、report/", "DOCS_CHECK_OK、报告 52/52 PASS、PDF/DOCX 与嵌入字体"),
        ("持续集成", "GitHub Actions 记录、封版标签 m4-final", "verify 与 container-build-and-http 两个作业结果、提交与标签对应关系"),
    ], [2.6, 5.4, 6.6], font_size=8.0)
    N(doc, "证据时点：2026-12-31（Asia/Shanghai）；界面回归截图与真实送达专项证据保留于 2026-12-30，O2 预警面板补拍于 2026-12-31。报告、测试与契约的数字以交付版本日志为准；一期冻结基线 data/golden/baseline.json 与一期图表只作对照，不参与当前结论。")
    H2("s36", "3.6 交付状态与能力边界")
    P(doc, "当前交付版本覆盖课程五类用例、四类角色工作台、异步预报、复核签发与更正、历史场次复盘、对比与两类 CSV 导出、参数集版本治理、自动调度、排队初态校正、受控删除、监控审计、通知与部署运维。表 3-5 按能力域给出交付状态与验证边界，区分“已实现并验证”“已实现但有范围限制”“部分实现”和“未实现”。")
    T(doc, "表 3-5 交付状态与能力边界", [
        "能力域", "状态", "验证结果与边界",
    ], [
        ("UC1 制作洪水预报", "已实现并验证", "起报/回放、输入快照、异步 worker、重试与幂等；109 项测试整体覆盖，基础工作台 42 项 UI 检查覆盖操作路径"),
        ("UC2 签发预报产品", "已实现并验证", "复核退回、首次签发、更正 supersedes、产品冻结与只读；UI 回归覆盖签发/更正/审计"),
        ("UC3 历史场次复盘", "已实现并验证", "对比、误差分析与两类 CSV 后端 5 项测试；无头 Edge 覆盖对比区、过程线与下载内容"),
        ("UC4 管理模型与参数", "已实现（模型内核不热加载）", "方案治理、受控删除、审计；参数集版本登记、灰度、晋升、回滚与预报冻结版本；模型内核启动登记"),
        ("UC5 数据质量巡检", "已实现并验证", "规则识别、隔离、告警确认与阻断；整点自动入库、上卷与人工补录未实现"),
        ("O1/O3 实时校正与集合预报", "未实现", "无滚动误差校正、无集合成员；排队初态校正是人工修正 queued 任务，不是 O1"),
        ("O2 预警推送", "已实现（模拟流量阈值）", "预报成功同事务按 YAML 阈值自动判别模拟流量峰值，写入 flood_warnings 与四类业务事件 outbox；inspector 可确认并留审计；监控页超警预警面板已补拍（图 6-11）；企业微信群机器人已验证质控 P1 送达（约 0.4 s），超警文案由测试覆盖"),
        ("O4 Web 基础工作台", "已实现并验证", "四角色同源工作台；UC3 23 项、控件 24 项、基础回归 42 项检查通过，截图与操作日志留存"),
        ("E-01 自动调度与初态校正", "已实现并验证", "调度模式、游标、等待/阻断/耗尽与排队初态校正；长时间稳定运行与生产时钟验证未做"),
        ("E-02 监控、健康、审计与通知", "已实现并验证", "运行监控、/health、请求日志、审计哈希链、通知重试；未接外部告警网关"),
        ("E-03 受控删除未使用方案", "已实现并验证", "仅 admin 可删除非活动、无预报、无回放、无调度、无初态校正记录；不物理清除"),
        ("非功能目标", "实测并裁剪", "单场本机应用耗时 126–139 ms，本机回环负载观测均值 149 ms、p95 158 ms；99.9% 可用率与五年审计留存在验收范围外（见附录 F）"),
        ("交付与封版", "已完成", "GitHub Actions 的 verify 与 container-build-and-http 双作业通过；封版标签 m4-final 指向通过验证的提交"),
    ], [3.4, 2.6, 8.6], font_size=8.0)
    H2("s37", "3.7 质量保证的反思与局限")
    P(doc, "本项目的质量保证并非以测试数量取胜，而是依赖三条约束：第一，需求、契约、测试与报告共享同一套编号和计数口径，每个关键数字都能回到日志、代码或截图；第二，自动化门禁只回答可执行断言能够回答的问题，业务语义、责任边界与裁剪判断仍需在需求、设计和评审中承担；第三，失败、未实现与裁剪项和成功结论一样需要留痕，避免把“可演示”写成“已具备生产能力”。")
    P(doc, "局限同样需要明确：四场资料为合成历史洪水，独立检验仅一场，数值回归只能证明实现改进未偏离冻结基线；系统为单机、单实例、两进程部署，未做多副本、故障转移、长稳与容量测试；界面自动化只覆盖无头 Edge 的主要路径，未覆盖全部浏览器、键盘操作与窄屏；通知仅在质控 P1 上验证了真实企业微信群送达，超警预警尚无真实群送达记录；部分部署与备份恢复证据来自一期冻结基线。因此，本报告把“当前实测”“专项验证”“冻结基线”严格分开，不以本地测试通过数替代生产适用性结论，也不把课程规模下的合理简化包装为通用平台能力。")


FR_CATALOG = []


def chapter4(doc):
  H1("ch4", "第4章 需求分析")
  P(doc, "本章描述系统应当“做什么”以及如何判断做对了什么，不展开具体实现技术。实现落点与代码证据统一放在第 6 章，验收结果统一放在第 7 章；表 4-9 给出需求到设计、测试章节的追踪关系。")

  H2("s41", "4.1 用户角色与权限模型")
  P(doc, "系统服务四种角色：admin（管理员）、forecaster（预报员）、chief（值班长）、inspector（巡检员）。角色划分的目标不是模拟复杂组织，而是把“制作”“签发”“管理”“巡检”四类不可互相替代的责任分开：预报员可以起报，但无权签发；值班长可以退回与签发，但无权修改方案；管理员可以治理方案，但不能代替值班长签发；巡检员可以确认质控告警，但不能起报。角色权限由服务端按最小权限强制校验，前端展示不替代服务端授权。")
  T(doc, "表 4-1 角色定义、核心职责与权限边界", [
    "角色", "中文名", "核心职责", "允许的业务操作", "明确禁止的业务操作",
  ], [
    ("admin", "管理员", "模型与参数版本治理、方案治理、审计与监控", "登记/查询参数集版本，发起、调整、晋升与回滚版本灰度，创建/修订/激活/停用/回滚/删除方案，查看审计与运行监控", "不能制作预报、不能退回/签发/更正产品、不能确认质控告警或超警预警"),
    ("forecaster", "预报员", "制作洪水预报与历史复盘", "起报、快照回放、查询预报与产品、对比与导出结果", "不能签发/退回/更正产品、不能修改方案或参数、不能确认告警、不能校正初态"),
    ("chief", "值班长", "复核签发与值班决策", "退回草稿、首次签发、更正签发、对排队中的预报校正初始状态、查看业务数据", "不能起报、不能修改方案或参数、不能确认质控告警"),
    ("inspector", "巡检员", "资料质量巡检与告警处置", "查看资料、预报、产品、超警预警与运行监控；确认质控告警和超警预警并填写备注", "不能起报、签发、治理方案或删除方案；确认动作不修改原始观测与预报结果"),
  ], [1.5, 1.2, 3.9, 5.3, 4.0], font_size=7.9)
  P(doc, "权限边界遵循三条需求约束：一是责任分离，制作、签发、治理、巡检互不替代；二是最小权限，角色只能访问完成自身职责所需的资源；三是服务端强制，任何绕过界面的请求同样按上述边界校验。数据上以“每流域至多一个活动方案”“同一预报至多一个正式产品”两个不变量约束协作，不引入多租户或组织架构。")

  H2("s42", "4.2 用例模型")
  P(doc, "图 4-1 给出系统核心用例图。核心用例严格采用课件第 11 页的 UC1–UC5 及其名称；项目扩展能力 E-01–E-04 作为扩展需求在 4.3 节与表 4-3 单独列出，不与课件用例混号。实际实现与验证状态不在需求章表达。")
  F(doc, "fig4-1-use-case-v42.png", 15.0, "图 4-1 系统用例图（课件 UC1–UC5）")
  T(doc, "表 4-2 核心用例清单", [
    "编号", "名称", "主参与者", "前置条件", "主成功场景", "可测验收标准",
  ], [
    ("UC1", "制作洪水预报", "预报员", "存在活动方案；所选场次/时间窗资料已入库", "选择方案与场次或输入窗 → 核对初始状态 → 提交起报 → 系统冻结输入快照并排队计算 → 计算完成后查看过程线、指标与末状态", "起报受理不阻塞等待；成功结果包含完整逐时段过程线、指标与末状态；相同输入与版本重算结果一致；失败时明确失败原因且不产生可签发结果"),
    ("UC2", "签发预报产品", "值班长", "预报执行成功且为草稿；无未澄清的阻断级质控告警", "复核过程线与指标 → 签发或退回 → 签发生成不可变产品并留痕、触发通知；必要时基于新的成功草稿更正产品", "仅值班长可退回、签发、更正；未签发预报不能发布或读取产品；产品不可修改、不可删除；更正形成可追溯的线性链"),
    ("UC3", "历史场次复盘", "预报员", "已有成功预报，或可选择历史场次重新计算", "选择历史场次 → 快照回放/重算 → 选择另一条成功预报对比 → 导出误差分析或逐时段结果", "回放与重算结果可复现且不覆盖原预报；对比展示两侧指标、差值与逐时段过程；误差分析导出与详情指标一致；复盘操作不修改业务事实"),
    ("UC4", "管理模型与参数", "管理员", "模型版本已登记；目标参数集版本合法", "登记新的参数集版本 → 创建方案并绑定模型版本与参数集版本 → 按比例灰度切换 → 根据结果晋升或回滚", "仅管理员可执行治理操作；版本登记后只读；灰度只影响后续新预报，历史预报与产品保持原引用；变更可随时回滚并留痕"),
    ("UC5", "数据质量巡检", "系统（自动）；巡检员确认", "资料来报到达（数据包或收件箱）", "系统自动导入并校验 → 发现缺测/异常 → 生成质控告警并通知 → 巡检员确认并填写说明", "问题数据进入告警而不被静默接受；缺测不以零值替代；阻断级告警未确认前相关场次不能起报；确认可追溯且不改原始资料"),
  ], [0.8, 1.8, 1.7, 2.4, 4.4, 4.9], font_size=7.5)
  P(doc, "边界说明：UC1 产生新的预报任务与结果；UC3 对已有成功预报做只读对比与导出，不创建任务、不改业务状态。UC2 的操作对象是预报与产品；UC4 的操作对象是参数集版本、灰度与方案；UC5 由系统自动产生质控告警，人工角色负责确认与处置。")

  H2("s43", "4.3 课程必做、选做与项目扩展")
  H3(doc, "4.3.1 必做功能 M1–M5")
  P(doc, "M1–M5 是课件第 44 页的必做功能，不是项目里程碑，也不是模块名。表 4-3 只列课件要求与本项目的需求范围映射，实现与验证见第 6、7 章。")
  T(doc, "表 4-3 课件必做功能 M1–M5 的需求范围", [
    "课件编号", "必做功能", "需求范围", "对应功能需求", "验收要点",
  ], [
    ("M1", "数据入库与质控", "资料包与收件箱来报导入、批次与观测只读保存、缺测/负值/范围/时间/间隔等质控、告警确认与阻断", "FR-05–FR-08", "重复导入幂等；异常逐条告警并隔离；未澄清阻断级告警阻断起报；原始资料不改写"),
    ("M2", "预报流水线", "手工与定时起报、输入与版本冻结、异步模型计算、失败重试与终态、调度游标与初态校正", "FR-13–FR-20", "受理与计算解耦；状态迁移合法；失败可解释且不产生半成品；定时与滚动约束满足"),
    ("M3", "结果管理", "结果查询、过程线与实测叠加、指标与末状态、只读对比、逐时段与误差分析导出、产品只读查询", "FR-17、FR-21–FR-28", "查询与导出内容一致；对比与导出不改业务状态；产品冻结不可变"),
    ("M4", "方案管理", "模型/参数集版本管理、方案登记与生命周期、版本灰度/晋升/回滚、受控删除", "FR-09–FR-12", "版本只读；每流域至多一个活动方案；切换、回滚、删除均有边界校验与留痕"),
    ("M5", "留痕", "关键操作审计、请求关联、业务事实不可变与更正链", "FR-04、FR-29–FR-32", "关键写操作与业务状态同事务留痕；审计不可改删；历史版本与产品可追溯"),
  ], [0.9, 1.8, 5.8, 2.1, 5.2], font_size=7.7)
  H3(doc, "4.3.2 选做功能 O1–O4 与项目扩展")
  P(doc, "O1–O4 保留课件原义与原文名称。表 4-4 给出本期范围的取舍：未纳入的选做不包装成其他名称；O2 以预报模拟流量与可配置阈值实现超警判别与消息通知。E-01–E-04 为支撑课程用例落地的项目扩展能力。")
  T(doc, "表 4-4 课件选做 O1–O4 与项目扩展 E-01–E-04 的范围界定", [
    "编号", "名称", "所属", "本期范围与裁剪说明", "对应需求",
  ], [
    ("O1", "实时校正", "课件选做", "不纳入本期范围；排队期间的初态人工校正属于 E-01，不等同于按实测滚动校正", "无"),
    ("O2", "预警推送：超警自动判别 + 消息通知", "课件选做", "纳入本期范围：预报模拟流量达到配置的警戒/保证阈值时自动生成预警并推送通知；判别对象为模拟流量，不含外部应急联动系统", "FR-31"),
    ("O3", "集合预报", "课件选做", "不纳入本期范围；系统每次执行单一确定性模型预报", "无"),
    ("O4", "Web 界面（基础工作台）", "课件选做", "纳入本期范围：四类角色的基础业务工作台，覆盖资料、方案、预报、复盘、产品、质控、监控与审计", "FR-01–FR-32 的界面承载"),
    ("E-01", "自动调度与排队初态校正", "项目扩展", "纳入本期范围：每日/汛期定时起报、持久游标、排队任务的人工初态校正", "FR-18–FR-20"),
    ("E-02", "监控、健康检查、审计与通知", "项目扩展", "纳入本期范围：运行监控、健康检查、审计查询与业务事件通知", "FR-29–FR-32"),
    ("E-03", "受控删除未使用方案", "项目扩展", "纳入本期范围：仅可对未投入使用的非活动方案执行墓碑式删除", "FR-11"),
    ("E-04", "认证会话与四角色最小权限", "项目扩展", "纳入本期范围：登录、会话、退出与四角色最小权限", "FR-01–FR-04"),
  ], [0.9, 2.8, 1.3, 7.3, 2.5], font_size=7.6)

  H2("s44", "4.4 功能需求规格")
  P(doc, "功能需求统一编号为 FR-01–FR-32，按域汇总于表 4-5。每条需求给出业务描述与可测验收标准；不逐项重复实现细节，关键流程可按表 4-2 用例场景理解。所有需求的验证结果见第 7 章。")
  FR_ROWS = [
    ("FR-01", "认证", "登录与会话", "用户以用户名和口令登录，系统建立带角色的会话；口令错误时不区分账号是否存在。", "正确口令可登录并返回角色；错误口令被拒绝；响应不泄露口令或会话凭据。", "UC1–UC4；E-04"),
    ("FR-02", "认证", "退出与撤销", "用户可显式退出，退出后当前会话立即失效。", "退出后原会话不能继续访问受保护功能；未认证请求被拒绝。", "E-04"),
    ("FR-03", "认证", "服务端角色授权", "每项业务操作按角色最小权限判定，不依赖前端隐藏按钮。", "未认证返回 401、越权返回 403；四类角色互不越权；只读复盘对四角色开放。", "UC1–UC5；E-04"),
    ("FR-04", "认证", "身份查询与操作者留痕", "系统提供当前用户身份；关键操作记录操作者与角色。", "审计记录的操作者与操作人一致；系统自动动作具有明确的系统标识。", "UC1–UC5；E-04"),
    ("FR-05", "资料质控", "批次导入与幂等", "按场次导入资料包或收件箱来报，校验表头、编码、行数与文件摘要；同来源同内容不重复入库。", "同一文件重复导入不产生新批次；格式错误被拒绝并给出原因。", "UC5；M1"),
    ("FR-06", "资料质控", "观测入库与隔离", "有效观测入库并保留原始记录；异常数据进入隔离结果，不覆盖原始资料。", "原始资料字节不变；缺测/异常不参与后续计算；隔离批次与正常观测可区分。", "UC5；M1"),
    ("FR-07", "资料质控", "质控规则与告警", "按可配置规则检查缺测、负值、范围异常、跳变、时间回退、间隔异常与表结构问题，逐条生成告警。", "各规则命中均生成带时间、站点、列、规则和级别的告警；规则阈值修改后无需改代码即生效。", "UC5；M1"),
    ("FR-08", "资料质控", "告警确认与阻断", "巡检员可确认告警并填写说明；针对同一场次执行预报前校验是否存在未澄清的阻断级告警。", "仅巡检员可确认；确认后保留原始告警与说明；未确认的阻断级告警阻止相关场次起报。", "UC5；M1"),
    ("FR-09", "方案治理", "模型与参数版本管理", "模型版本只读登记；参数集以版本化配置管理并校验完整性；管理员可登记新的参数集版本，已登记版本不可修改。", "非法参数/摘要不符的版本被拒绝；重复版本冲突；已登记版本不可改写；新版本仅在灰度或晋升后用于新预报。", "UC4；M4"),
    ("FR-10", "方案治理", "方案草稿与修订", "管理员创建方案并绑定流域、模型版本、参数集版本与调度方式；方案从草稿开始，修订不覆盖历史。", "草稿方案不能用于起报；每次有效变更产生递增修订记录。", "UC4；M4"),
    ("FR-11", "方案治理", "激活、停用、回滚与受控删除", "每流域至多一个活动方案；支持激活、停用、回滚到历史版本；未使用的非活动方案可受控删除并保留历史。", "并发激活不产生双活动方案；回滚只指向曾生效版本；有引用或活动方案不可删除；删除不物理清除历史。", "UC4；M4；E-03"),
    ("FR-12", "方案治理", "方案与版本查询", "已登录角色可查询方案当前修订、状态、模型版本、参数集版本与调度定义。", "查询结果与登记一致；不向未授权角色暴露参数真值；只读查询不改变状态。", "UC4；M4"),
    ("FR-13", "预报执行", "手工起报与输入冻结", "预报员选择活动方案与场次或合法输入窗提交起报；系统冻结输入、方案修订与模型/参数版本后受理任务。", "重复提交同一幂等请求至多创建一个任务；非法输入或被阻断资料返回明确冲突；快照不可修改。", "UC1；M2"),
    ("FR-14", "预报执行", "历史回放", "预报员可基于既有预报的冻结输入快照与版本发起新的回放任务。", "回放生成独立新任务并保留来源引用；不覆盖原预报、原产品或原审计。", "UC1；UC3；M2"),
    ("FR-15", "预报执行", "异步执行与状态机", "预报任务按排队、执行中、成功或失败的合法状态迁移；成功时一次性保存完整结果与末状态。", "失败或未完成任务不可签发；成功结果包含完整过程线、指标与末状态；非法状态迁移被拒绝。", "UC1；M2"),
    ("FR-16", "预报执行", "有界重试与失败处理", "仅对可重试的临时故障按上限与退避重试；不可重试或重试耗尽进入失败终态，并保留可读错误原因。", "尝试次数可核对；失败不产生半成品结果、不自动恢复；人工可通过新起报或回放恢复。", "UC1；M2"),
    ("FR-17", "预报执行", "结果查询", "已登录角色可查询预报列表与详情，包括过程线、指标、末状态、版本与快照信息。", "执行中或失败任务不展示伪造结果；成功结果与冻结数据一致；查询不产生业务写入。", "UC1–UC3；M2/M3"),
    ("FR-18", "调度初态", "定时调度定义与到期受理", "管理员可为方案定义手工、每日或汛期调度；调度到点时由系统自动创建待执行预报。", "手工方案不自动创建任务；定时方案只在到期且满足依赖时创建；同一计划时点不重复创建。", "E-01；M2/M4"),
    ("FR-19", "调度初态", "调度游标与前序依赖", "调度按持久游标推进；后续窗口仅在前序成功后执行；前序失败或输入耗尽时进入明确终态。", "重启后游标不丢失；阻断或耗尽原因可查且不自动跳过；后续窗口使用前序成功末状态。", "E-01"),
    ("FR-20", "调度初态", "排队任务初态人工校正", "值班长可在任务尚未开始执行前校正其初始状态，并记录原因与新初态。", "仅值班长可操作；仅排队状态可校正；旧初态保留、新初态生效并留痕；已开始或已结束任务被拒绝。", "E-01；UC1/UC2"),
    ("FR-21", "结果复盘", "预报只读对比", "已登录角色可对两条成功预报进行对比，返回两侧摘要、指标差值与逐时段过程差异。", "非成功预报或不在同一时间/观测基线的预报被拒绝；对比不改业务数据、不产生新任务。", "UC1–UC3；M3"),
    ("FR-22", "结果复盘", "逐时段结果导出", "已登录角色可导出成功预报的逐时段结果表。", "导出列与详情点阵一致；未成功预报拒绝导出；导出不写审计、不产生新任务。", "UC1–UC3；M3"),
    ("FR-23", "结果复盘", "误差分析导出", "已登录角色可导出成功预报的逐时段误差表与指标汇总。", "误差与指标汇总和详情一致；缺测时段误差留空而不以模拟值填充；导出只读。", "UC3；M3"),
    ("FR-24", "结果复盘", "复盘工作流", "工作台支持查看详情、选择另一成功预报进行对比、查看差异与执行两类导出。", "无可用对比对象时给出提示而非报错；对比与导出内容与接口一致。", "UC1–UC3；O4"),
    ("FR-25", "产品", "复核退回", "值班长可退回成功草稿并填写意见；退回不产生产品。", "仅值班长可退回；退回后该预报不可直接签发；退回意见与操作者留痕。", "UC2；M3"),
    ("FR-26", "产品", "首次签发与产品冻结", "值班长对成功且满足阻断检查的草稿首次签发，生成不可变产品。", "非值班长不可签发；未成功或未签发预报不能发布产品；重复签发被拒绝；产品内容与摘要冻结且不可修改/删除。", "UC2；M3/M5"),
    ("FR-27", "产品", "更正签发与更正链", "对已签发产品，值班长可基于另一份新的成功草稿签发更正产品，作为原产品的后继。", "更正必须指向有效链尾且同流域；原预报、原产品与既有审计不变；更正链线性不分叉。", "UC2；M3/M5"),
    ("FR-28", "产品", "产品查询", "已登录角色可查询已签发产品及其冻结内容。", "未签发预报查询产品返回冲突；产品只读；查询不触发重算、不改变发布状态。", "UC2；M3"),
    ("FR-29", "治理", "审计留痕与防篡改", "关键业务写操作在同一事务追加审计，记录操作者、时间、动作、实体、状态变化、原因与请求标识。", "审计不可修改或删除；可按实体、动作、操作者与时间检索；仅管理员可查询。", "M5；E-02；UC5"),
    ("FR-30", "治理", "运行监控", "按业务日汇总资料到达、缺测、预报成功情况、平均耗时与滚动精度指标。", "无样本时返回空值而不是虚构零值；仅授权角色可查询；统计口径按统一时区。", "E-02；O2"),
    ("FR-31", "治理", "预警与业务事件通知", "业务事件（产品签发/更正、预报失败、质控告警、超警预警）写入通知队列并投递；超警由预报模拟流量与可配置阈值自动判别。", "事件幂等不重复；未配置外部渠道时不声称外部送达；失败可按间隔重试且不阻塞业务；告警可查可确认并留痕。", "E-02；O2"),
    ("FR-32", "治理", "健康检查与请求关联", "提供系统健康检查，区分数据库、参数注册表、模型服务与通知状态；请求可被关联追踪。", "依赖异常时如实报告降级；日志不含口令或会话凭据；错误返回明确状态码与请求标识。", "E-02"),
  ]
  T(doc, "表 4-5 功能需求总表 FR-01–FR-32", [
    "编号", "域", "名称", "需求描述", "可测验收标准", "来源映射",
  ], FR_ROWS, [0.95, 1.05, 2.0, 5.45, 4.55, 1.5], font_size=7.2)
  N(doc, "映射列中 UC1–UC5、M1–M5、O1–O4 为课件口径；E-xx 为本项目扩展。本表只定义需求与验收标准，不记录实现状态或测试结果。")

  H2("s45", "4.5 数据流模型")
  P(doc, "图 4-2 为 0 层数据流图（上下文图），描述系统边界、外部实体与跨边界数据流；图 4-3 为 1 层数据流图，把系统分解为处理过程 P1–P8 与主要数据存储 D1–D7（D7 为审计/幂等记录）。图中只表达业务数据流，不包含实现组件、消息队列或技术栈。")
  F(doc, "fig4-2-dfd0-context-v42.png", 15.0, "图 4-2 数据流图（DFD-0）：系统边界与外部实体")
  F(doc, "fig4-3-dfd1-v42.png", 15.6, "图 4-3 一层数据流图（DFD-1）：处理过程与主要数据存储")
  P(doc, "读图要点：外部实体包括资料来报、预报员、值班长、管理员、巡检员、模型服务与通知接收方。P1 负责资料接入与质控并写入批次/观测/告警存储；P2 负责方案与版本治理；P3 负责预报受理与输入冻结；P4 负责异步计算；P5 负责结果查询、复盘与导出；P6 负责复核、签发与更正；P7 负责通知投递；P8 负责监控与审计。读操作过程（如结果查询、对比与导出）不写业务存储，写操作过程的关键业务数据与审计记录保持一致。")

  H2("s46", "4.6 非功能需求与裁剪")
  P(doc, "非功能需求按课件第 14 页六类映射为 NFR-01–NFR-13，表 4-6 只给出需求指标、验收方法与范围裁剪；是否达标及证据见第 7 章。性能与时效的验收需在约定参考环境进行；99.9% 可用率与 5 年审计留存已明确移出本期验收范围，不作生产 SLA 承诺。")
  T(doc, "表 4-6 非功能需求（课件六类）与验收口径", [
    "编号", "类别", "需求指标", "验收方法与判定", "范围与裁剪说明",
  ], [
    ("NFR-01", "性能", "单次 40 时段预报端到端 ≤5 min", "参考环境压测脚本计时；以端到端耗时与 p95 判定", "本机回环观测仅作参考，不替代参考环境验收"),
    ("NFR-02", "性能", "提交与查询不被长计算阻塞", "并发提交与查询测试；异步受理应快速返回", "高并发容量与压力边界不在本期验收范围"),
    ("NFR-03", "时效", "整点数据 10 min 内入库可用", "端到端时延统计（到达→入库→可用）", "本期资料以数据包与收件箱来报导入，整点自动采集不纳入"),
    ("NFR-04", "时效", "界面及时反映任务终态；调度按计划触发", "轮询/刷新与调度触发测试；到期窗口检查", "长期运行的时钟漂移与长稳不在本期验收范围"),
    ("NFR-05", "可用", "汛期核心功能可用率 ≥99.9%", "故障演练 + 监控统计", "单机课程环境无法验证；移出验收范围，不作 SLA 承诺"),
    ("NFR-06", "可用", "单次失败不丢失已提交业务，重启后可恢复", "故障与重启演练；数据完整性与可恢复性检查", "不提供生产级自动故障转移与多副本"),
    ("NFR-07", "安全", "登录认证、会话管理、角色最小权限；签发需值班长权限", "权限负向用例：未认证、越权、未签发发布", "无单点登录、多因素认证与组织权限"),
    ("NFR-08", "安全", "输入校验、防注入、敏感信息不落日志", "输入校验测试与日志脱敏检查", "未做第三方安全渗透与依赖漏洞审计"),
    ("NFR-09", "安全", "模型服务独立部署并受内部认证保护，浏览器不直连模型", "部署与内部令牌校验；越界访问检查", "宿主网络隔离与密钥轮换不在本期范围"),
    ("NFR-10", "审计", "关键操作可追溯，审计与产品不可篡改", "审计链校验、触发器保护、备份恢复检查", "属应用级追溯，不等同外部公证或电子签名"),
    ("NFR-11", "审计", "预报留痕保存 ≥5 年", "留存策略与历史抽查", "本期不设强制保留期与自动归档，移出验收范围"),
    ("NFR-12", "可维护", "参数、阈值与运行配置可改配置不改代码", "修改配置/环境变量验证行为变化；启动校验非法值", "模型数值参数按冻结版本只读，不提供运行期修改；模型代码不热加载"),
    ("NFR-13", "可维护", "结构清晰、契约一致、可测试、可部署", "契约检查、测试与文档检查、部署演练", "自动化覆盖不等于所有输入空间正确"),
  ], [1.0, 0.9, 3.9, 4.4, 4.6], font_size=7.5)

  H2("s47", "4.7 架构约束")
  P(doc, "架构约束是设计必须遵守的边界条件，来源包括课程规模、部署环境、数据一致性与可审计要求。表 4-7 只定义约束及其理由，具体设计方案与实现见第 5、6 章。")
  T(doc, "表 4-7 架构约束", [
    "编号", "约束", "原因", "验收关注点",
  ], [
    ("C1", "采用清晰分层且依赖单向；模型计算独立部署", "控制复杂度并隔离数值计算与业务治理", "分层职责清晰、模型经受控接口调用、无反向依赖"),
    ("C2", "模型服务不接触业务数据库与用户身份", "防止模型路径绕过业务状态机、权限与审计", "模型请求只含版本引用、输入数据与初态"),
    ("C3", "参数集与模型版本冻结引用，结果可追溯到版本", "避免结果不可解释与运行期数值漂移", "预报记录冻结版本与输入摘要；已登记版本不可改写"),
    ("C4", "业务状态、审计、幂等与通知事件在同一事务提交", "避免部分成功与业务无痕", "关键写操作原子提交；失败整体回滚"),
    ("C5", "产品、快照、过程线、指标与审计只追加不改写；更正另立记录", "保证签发不可变与责任可追溯", "不可变约束有效；更正保持链式引用"),
    ("C6", "角色权限由服务端强制，前端不承担授权", "避免绕过界面越权", "未认证与越权请求被拒绝；四角色互不越权"),
    ("C7", "复盘对比与导出只读", "统计与复盘不应改变业务状态", "不创建任务、不写业务数据、不追加审计"),
    ("C8", "通知失败不改变业务成功条件；通知由业务事件触发", "避免渠道故障影响已提交业务", "业务提交与通知投递解耦；失败可重试并可观测"),
    ("C9", "数值内核保持冻结输出契约，不因业务功能改算法", "保证数值精度与基线可复现", "业务迭代后冻结资料回归结果不退化"),
    ("C10", "单流域、四角色、小规模数据范围；不承诺多租户与高可用", "与课程目标一致，避免过度设计", "范围外能力明确裁剪，不作完成宣称"),
  ], [0.8, 4.3, 3.3, 6.4], font_size=7.6)

  H2("s48", "4.8 业务时间线与状态")
  P(doc, "图 4-4 描述从资料到正式产品的业务时间线；表 4-8 给出业务对象的状态与时间约束。时间统一按 Asia/Shanghai 解释，业务时域为 40 个 6 小时时段；状态迁移与时间约束是后续设计必须满足的需求。")
  F(doc, "fig4-4-business-flow-v42.png", 15.4, "图 4-4 从资料到正式产品的业务时间线")
  T(doc, "表 4-8 业务对象状态与时间约束", [
    "对象/阶段", "状态或时间量", "进入条件/迁移", "时间口径/约束",
  ], [
    ("预报任务", "排队 → 执行中 → 成功/失败", "起报、回放或调度创建排队任务；开始执行后进入执行中；成功冻结结果；不可重试或耗尽进入失败", "失败不能自动回到排队；重试有上限与退避；终态不可逆转"),
    ("发布状态", "草稿 → 已签发；草稿 → 已退回", "成功且未被退回的草稿可由值班长签发；退回需填写意见", "未签发不可发布；退回后不可直接签发；签发后无撤回"),
    ("产品链", "产品 A ← 被更正 ← 产品 B", "基于另一份新的成功草稿签发更正产品并指向链尾", "旧产品不变；每个产品至多一个后继；内容摘要可核对"),
    ("方案", "草稿 → 活动 ↔ 停用 → 已删除（墓碑）", "管理员激活、停用、回滚或受控删除；每流域至多一个活动方案", "激活/停用/回滚生成新修订；删除限于未使用方案且保留历史"),
    ("调度状态", "等待 → 已阻断 / 已耗尽", "前序未完成则等待；前序失败则阻断；输入耗尽则终止", "后续窗口仅在前序成功后执行；游标持久化；阻断/耗尽需人工处理"),
    ("通知", "待投递 → 已送达 / 失败重试", "业务事件入通知队列；按渠道投递；全部成功则送达，否则按间隔重试", "重试不阻塞已提交业务；失败状态可观测"),
    ("观测与告警", "批次通过/隔离；告警打开/已确认", "导入校验与规则检测；巡检员确认告警并填写说明", "原始资料不改写；未澄清阻断级告警阻断起报"),
  ], [1.7, 3.5, 5.8, 5.2], font_size=7.6)

  H2("s49", "4.9 需求追踪矩阵")
  P(doc, "表 4-9 以功能需求域为行，给出课件要求、设计章节与验收章节的对应关系，用于确认每条需求都有设计与验证落点；实现位置与测试证据分别见第 6、7 章。")
  T(doc, "表 4-9 需求追踪矩阵", [
    "功能需求", "课件映射", "设计章节", "验证章节",
  ], [
    ("FR-01–FR-04 认证与权限", "UC1–UC5；E-04", "5.9 安全设计；ADR-05", "7.1–7.3 权限与契约检查"),
    ("FR-05–FR-08 资料质控", "UC5；M1", "5.8.8 资料质控机制；5.4 数据设计", "7.2 自动化与 7.5 UC5 验收"),
    ("FR-09–FR-12 方案治理", "UC4；M4；E-03", "5.8.7 方案治理、版本灰度与受控删除", "7.2 自动化与 7.5 UC4 验收"),
    ("FR-13–FR-17 预报执行", "UC1；M2", "5.7 核心流程与状态设计；5.8.1–5.8.3", "7.2 自动化与 7.5 UC1 验收"),
    ("FR-18–FR-20 调度初态", "E-01；M4", "5.8.5 自动调度游标与通知投递", "7.2 自动化与 7.5 验收"),
    ("FR-21–FR-24 复盘与导出", "UC3；M3", "5.8.9 课程 UC3 只读复盘", "7.4 课程 UC3 专项验证"),
    ("FR-25–FR-28 产品签发与更正", "UC2；M3/M5", "5.8.4 产品冻结、退回与更正链", "7.2 自动化与 7.5 UC2 验收"),
    ("FR-29–FR-32 治理与可观测", "M5；E-02；O2", "5.8.5–5.8.6；5.10 可观测性", "7.2 自动化与 7.6 残余风险"),
  ], [3.2, 2.2, 4.8, 5.6], font_size=7.7)


def chapter5(doc):
  H1("ch5", "第5章 系统设计")
  P(doc, "本章按“设计目标与约束 → 架构 → 数据 → 接口与界面 → 核心流程与关键机制 → 安全与运维”的顺序展开，重点说明面对课程规模与业务约束时的设计判断与取舍，而不仅是罗列实现模块。设计前提为：单流域、四类角色、四场合成历史资料、40 个 6 小时时段、少量值班用户与单机两进程部署；多租户、分布式调度、生产级高可用与外部实时校正/集合预报为非目标。")

  H2("s51", "5.1 设计目标、约束与架构决策")
  P(doc, "设计目标来自需求中的可复现、可追溯、可约束、可恢复与可交付。核心思路是“把不变量放进事务与不可变事实，把外部依赖变成可重试的持久状态，把范围外复杂度显式裁剪”。以下推导链说明需求如何转化为设计策略：")
  K(doc, "质量属性到设计策略的推导", [
    "可追溯与不可改写：输入在受理时冻结为快照并绑定模型/参数版本；产品签发后只读，更正另立新产品；关键写操作与哈希链审计同事务提交。",
    "单机可部署与可演示：采用模块化单体 + SQLite 写事务 + 独立模型服务两进程；用持久任务表和进程内 worker 代替消息队列，避免引入与课程规模不匹配的中间件。",
    "模型计算与业务治理分离：模型服务独立进程、独立作业库、内部令牌认证，只接收版本引用、输入数组与初态，不接触业务库和用户身份。",
    "异步可靠与失败可恢复：提交即持久化排队状态；后台执行器以事务认领，瞬态失败有界重试，终态失败明确留痕；调度、通知均先持久化再推进，失败不回滚已提交业务。",
    "可维护与可演进：分层且依赖单向；OpenAPI 为唯一接口契约；参数集/质控阈值/运行参数配置化；模型数值参数与黄金资料冻结，保证历史结果可复现。",
  ])
  T(doc, "表 5-1 架构决策、备选方案与否决理由", ["编号", "决策", "备选方案与否决理由", "代价与边界"], [
    ("D-01", "模块化单体 + 独立模型服务", "不选全量微服务（分布式事务与运维成本过高）；不选模型函数嵌入应用（信任边界与版本隔离失效）", "模型与业务不能共享事务；单实例部署，不提供多副本与独立扩缩容"),
    ("D-02", "SQLite WAL + 显式事务 + 外键/约束", "不选 PostgreSQL/MySQL（单机小数据量无需独立服务）；不选文件/JSON 直存（缺少事务与约束）", "单写者，不适用于高并发写入与多实例；数据库文件属主可绕过触发器"),
    ("D-03", "持久任务表 + 进程内 worker", "不选 Kafka/Celery/Redis 等消息队列（增加部署与排障面）；不选内存队列（重启丢任务、无法审计）", "轮询带来秒级延迟；无跨实例抢占与分布式锁"),
    ("D-04", "服务端会话 + 角色最小权限", "不选 JWT/SSO（当前单机四角色无需身份联邦）；不以前端隐藏代替授权", "无 MFA/SSO；会话与进程同属单机，生产需外部 TLS 与访问控制"),
    ("D-05", "冻结输入/版本 + 只读产品 + 更正链", "不选“读取当前最新方案回算”（破坏历史可复现）；不允许覆盖/撤回产品（破坏审计责任链）", "资料或参数更新需登记新版本；更正必须先有新的成功草稿"),
    ("D-06", "数据库 outbox 通知 + 有界重试", "不选业务事务内同步发送（渠道故障会阻断业务）；不选直接消息推送（无持久状态与重试）", "投递为至少一次语义，接收方需去重；无死信队列与最大重试硬上限"),
    ("D-07", "只读复盘对比与导出", "不选“复盘即重新计算”（改变任务与审计语义）；不选跨快照任意对比（输入不可比）", "仅允许同一快照/观测基线、均已成功的两条预报对比"),
    ("D-08", "参数集版本灰度 + 晋升/回滚", "不选运行期热改参数（无法追溯）；不选一次性全量切换（缺少可控回退）", "模型代码版本只读登记，不热加载；灰度仅按任务稳定分桶，不做分布式路由"),
    ("D-09", "配置化阈值与规则", "不选把阈值写死在代码（改参数需重新部署）；不允许模型数值参数热改（破坏冻结基线）", "模型数值参数仍以冻结版本只读；运行期配置变更需重启生效并校验合法性"),
  ], [0.7, 3.1, 6.3, 4.0], font_size=7.4)

  H2("s52", "5.2 总体架构与分层设计")
  P(doc, "系统采用五层逻辑架构，依赖方向自上而下；模型计算作为独立部署单元置于业务系统边界之外，只通过受控接口访问。分层的目标是让界面、接口、业务规则、数据约束与外部适配各自可替换、可测试，同时避免为每层引入额外框架。")
  F(doc, "fig5-1-architecture-v42.png", 15.6, "图 5-1 五层逻辑架构（模块化单体 + 独立模型服务）")
  T(doc, "表 5-2 分层职责与设计约束", ["层次", "核心组件", "职责", "不承担 / 依赖约束"], [
    ("L1 展示层", "浏览器工作台", "登录、业务查询与操作、过程线与表格展示、状态反馈", "不直连数据库或模型服务；不计算业务指标；不承担权限判定"),
    ("L2 应用接口层", "HTTP 接口、输入校验、会话与角色判定、统一错误", "接收请求、校验输入与角色、幂等与请求关联、统一错误语义", "不实现业务状态机与数值计算；不绕过业务层写入"),
    ("L3 业务服务层", "预报、方案治理、产品、质控、预警、调度、通知等组件", "编排用例流程：受理与快照、回放、签发/更正、版本治理、质控与告警、通知与审计", "不依赖界面与 HTTP 框架；不直接执行数值内核"),
    ("L4 数据与版本层", "关系存储、只读参数与资料、不可变约束", "保存业务事实与版本引用；以事务、约束和不可变机制保证一致性", "不决定权限；不实现业务流程；不清理历史事实"),
    ("L5 接入与运行适配层", "模型适配、后台执行、通知投递、日志与配置", "受控调用独立模型服务；驱动异步执行、重试、调度与投递；输出日志与健康状态", "不共享业务数据库；渠道失败不改变业务成功语义"),
  ], [1.35, 3.4, 6.3, 4.05], font_size=7.5)
  P(doc, "调用约束：界面只访问同源业务接口；业务层通过显式事务读写业务库；只有后台执行器经内部令牌调用模型服务；模型服务不读取业务库、不感知用户与权限。反向依赖和跨边界直连在设计上禁止。")

  H2("s53", "5.3 部署与运行拓扑")
  P(doc, "部署形态为两个独立服务（也可由本地两个进程运行）：业务应用负责接口、事务、页面与后台线程；模型服务负责数值计算并持有独立作业库。两者通过内部 HTTP 与共享令牌通信，各自使用独立 SQLite 文件，便于单机演示、备份与故障定位。")
  F(doc, "fig5-2-deployment-v42.png", 15.4, "图 5-2 运行部署拓扑（两服务、两类持久卷、受保护内部 HTTP）")
  T(doc, "表 5-3 部署单元、运行边界与健康检查", ["单元", "职责", "存储/数据", "运行边界与健康检查"], [
    ("业务应用", "HTTP 接口、页面托管、业务事务、后台执行器", "业务数据库（WAL）；日志、通知记录与收件箱目录", "依赖模型服务健康状态；健康检查区分应用/数据库/参数登记/模型服务/通知投递"),
    ("模型服务", "数值计算与作业状态", "独立作业库（不共享业务库）", "未配置内部令牌拒绝启动；只接受受保护的内部请求；独立健康检查"),
    ("数据卷", "持久化业务与模型数据", "两类 SQLite 文件与运行文件", "容器重建后保留数据；备份时同时备份两库与通知记录"),
    ("浏览器", "同源访问业务应用", "无业务持久数据；仅会话凭据", "不直接访问模型服务或数据库；会话过期与登出后失效"),
  ], [1.3, 4.0, 4.7, 5.0], font_size=7.5)
  P(doc, "可用性边界：单机、单实例、两进程的课程部署，不提供多副本、负载均衡、自动故障转移或跨主机复制。Docker Compose 的价值在于固化端口、数据卷、启动顺序、健康检查与非 root 运行；生产级高可用、自动定时备份与异地容灾不在本期设计范围。")

  H2("s54", "5.4 数据设计")
  P(doc, "数据设计以“资料事实—版本参考—方案配置—预报结果—产品—治理记录”为主线：事件与测站提供时间空间框架，批次/观测/告警保存原始资料与质控事实，模型版本与参数集是只读参考，方案通过修订形成配置版本，预报绑定冻结快照并可产生过程线与指标，产品签发后不可变并以更正引用形成线性链，审计/幂等/通知支撑治理与追溯。")
  P(doc, "核心关系与基数：事件场次 1—N 批次，批次 1—N 观测与质控告警，测站 1—N 观测；参数集版本与模型版本各自 1—N 方案，方案 1—N 修订、1—0..1 调度配置、1—N 调度槽位、1—N 预报、0..1 删除墓碑；一个预报引用 1 个输入快照，产生 1—N 过程点、0..1 指标、0..1 产品、0..N 初态校正记录；产品通过“被更正前序”形成不分叉的 1—0..1 后继链；通知按事件类型与实体唯一，审计独立追加且不随业务删除消失。")
  F(doc, "fig5-3-er-v42.png", 15.7, "图 5-3 领域实体关系图（核心业务实体）")
  T(doc, "表 5-4 核心聚合、业务不变量与数据生命周期", ["聚合/概念", "核心实体", "业务不变量", "生命周期与保护"], [
    ("资料与质控", "事件、测站、批次、观测、质控告警", "原始批次/观测不改写；异常隔离不覆盖原始；告警只追加确认信息；未澄清阻断级告警阻断同场次签发", "导入→校验/隔离→告警确认；原始资料与告警防删改"),
    ("参考数据", "模型版本、参数集版本及其只读制品", "登记后只读；版本以名称+版本号定位并保存摘要；模型代码版本只登记，参数集可追加新版本", "登记→只读引用→新版本走灰度/晋升/回滚"),
    ("方案", "方案、修订、调度配置、调度槽位、删除墓碑", "每流域至多一个活动方案；每次变更产生新修订；回滚指向曾生效的历史版本；仅未使用非活动方案可删除", "创建→激活/停用/回滚/删除；修订与墓碑保留"),
    ("预报", "输入快照、预报任务、过程线、指标、初态校正", "受理即冻结输入与版本；任务状态合法迁移；成功一次性生成完整过程线与指标；失败不产生半成品；初态校正仅限排队任务", "受理→排队/执行→成功/失败；冻结结果不可改"),
    ("产品", "产品与更正链", "仅成功草稿可签发；同一预报至多一个产品；内容摘要冻结；退回不产生产品；更正指向链尾且不分叉", "签发→只读→更正另立新产品；不可撤回/删除"),
    ("治理与通知", "审计、幂等记录、通知、告警、预警", "关键操作审计与业务同事务追加；审计可链式校验；通知按事件+实体幂等；告警/预警确认只更新处置字段", "业务事件触发→投递/重试；审计与事实长期保留"),
  ], [1.35, 3.6, 6.0, 4.15], font_size=7.4)
  T(doc, "表 5-5 数据表分组、用途与保护机制（27 张表）", ["分组", "表与用途", "保护机制与设计说明"], [
    ("身份与治理", "用户、会话、幂等记录、审计日志、通知（5 张）", "口令只存哈希、会话只存摘要；幂等记录与审计只追加且禁改禁删；通知按事件+实体唯一并由后台投递"),
    ("资料与质控", "事件、测站、批次、观测、质控告警（5 张）", "批次/观测不可改删；告警禁止删除，确认只更新处置字段；原始令牌保留"),
    ("模型与参数", "参数集、参数集制品、模型版本（3 张）", "登记后只读；参数集与制品禁改禁删；模型版本仅启动登记"),
    ("方案与调度", "方案、修订、删除墓碑、调度配置、调度槽位、版本灰度（6 张）", "每流域至多一个活动方案与至多一个开放灰度；修订、墓碑不可改删；槽位唯一防重；灰度只影响后续预报"),
    ("预报与产品", "输入快照、预报、过程线、指标、初态校正、产品、灰度分配（7 张）", "快照/过程线/指标/产品/灰度分配不可改删；预报与产品有唯一性约束；更正链不分叉"),
    ("预警", "超警预警（1 张）", "预报成功事务写入，同一来源至多一条；禁止删除；确认只更新处置字段并写审计"),
  ], [1.5, 7.0, 5.5], font_size=7.5)
  P(doc, "不可变保护共 28 个约束触发器：参数集、参数集制品、灰度分配、批次、观测、方案修订、删除墓碑、输入快照、过程线、指标、幂等记录、审计与产品禁改禁删；质控告警与超警预警仅禁删除而允许确认更新。方案、预报、通知、调度与灰度生命周期等需要状态推进，其保护来自状态机、权限、事务、唯一索引与审计，而不是禁止更新的触发器。完整字段级清单与迁移细节见第 6 章及附录 D。")

  H2("s5a", "5.5 界面设计")
  P(doc, "界面设计的目标是让四类角色在单一同源工作台中完成各自职责，遵循“任务导向、角色可见、状态明确、错误可恢复”四项原则。权限由服务端最终判定，前端按角色展示入口只是体验优化；界面不直连数据库或模型服务。")
  T(doc, "表 5-6 角色—页面视图—关键任务路径", ["角色", "默认与主要页面", "关键任务路径", "界面约束"], [
    ("预报员", "预报工作台、场次与观测、总览", "选择活动方案与场次 → 起报/回放 → 查看详情过程线与指标 → 选择另一成功预报对比 → 导出逐时段或误差分析结果", "只展示可起报与只读复盘操作；无签发/治理/确认入口"),
    ("值班长", "预报工作台（详情）、总览", "查看成功草稿 → 退回或签发 → 必要时基于新草稿更正签发 → 对排队任务校正初态", "签发前展示阻断告警提示；所有写操作需意见/原因与确认"),
    ("管理员", "方案管理、参数登记（只读查询）、运行监控、审计留痕", "查询参数集版本与摘要 → 创建/激活/停用/回滚/受控删除方案 → 经接口或自动化完成参数登记与灰度、晋升、回滚 → 查看审计与监控", "方案治理有浏览器界面；参数登记页只读，运行期参数登记与灰度/晋升/回滚无独立浏览器写表单；显示当前活动方案、修订号与审计提示"),
    ("巡检员", "质控告警、运行监控、总览", "筛选告警/超警预警 → 确认并填写备注 → 查看通报健康与日监控", "确认动作只改处置字段；原始观测与预报不被改写"),
  ], [1.0, 3.2, 6.6, 4.3], font_size=7.5)
  P(doc, "页面按业务对象组织为总览、场次与观测、质控告警、运行监控、参数登记、预报工作台、方案管理与审计留痕；详情面板统一按“状态提示—指标摘要—过程线—业务操作—逐时段表—版本与快照”展示。对比视图以“指标差值表—双过程线—逐时段差值表”呈现；缺少对比对象、排队/执行中、失败、空结果与加载中均有明确提示，长耗时任务自动刷新状态；所有状态标签同时使用文字与颜色，表格在窄屏可横向滚动。图 5-4 按角色列出主要页面入口；管理员还可进入场次与观测、质控告警、预报工作台等页面进行查询或只读查看，权限最终由服务端判定。")
  P(doc, "设计选择说明：采用原生单页工作台而非前端框架或移动端，是为了保持零构建、低依赖、离线可运行与测试可控；图表只保留过程线、雨量倒挂柱与对比曲线等任务必需可视化，避免与业务无关的装饰。页面截图与交互验证见第 6.4 节。")
  F(doc, "fig5-4-ui-map-v42.png", 15.4, "图 5-4 角色—主要页面—任务导航图（按主责入口呈现，权限由服务端最终判定）")

  H2("s55", "5.6 接口契约设计")
  P(doc, "接口以 OpenAPI 3.1 为唯一契约（info.version 0.2.0），当前共 44 operations / 18 app_writes / 88 schemas / 365 refs。契约定义资源路径、请求响应结构、角色边界、幂等头与统一错误信封；完整操作清单见附录 A。")
  T(doc, "表 5-7 接口分组、角色边界与关键约定", ["接口分组", "主要能力", "允许角色", "关键约定"], [
    ("认证与身份", "登录、当前用户、退出", "公开 / 已认证", "会话过期/撤销失效；未认证 401、越权 403"),
    ("事件与资料", "场次列表、测站观测序列", "四角色", "只读；缺测以空值与状态标记，不以零替代"),
    ("参数与模型版本", "参数集查询与运行期登记", "查询：管理员；登记：管理员", "版本只读、摘要校验、重复版本冲突；登记写操作要求幂等键与原因"),
    ("方案与版本治理", "方案查询/创建/激活/停用/回滚/受控删除；灰度启动/比例调整/晋升/回滚/查询；调度定义与游标", "读写：管理员；读与调度：四角色", "单流域至多一个活动方案；每方案至多一个开放灰度；写操作幂等并写审计"),
    ("预报与复盘", "起报、详情、回放、排队初态校正、退回、签发、产品查询、逐时段/误差分析导出、对比", "起报/回放：预报员；退回/签发/初态校正：值班长；读取/对比/导出：四角色", "写操作幂等与状态校验；对比与导出只读；未成功任务拒绝导出/对比"),
    ("质控与预警", "质控告警查询/确认；超警预警查询/确认", "告警查询：巡检员/管理员；预警查询：四角色；确认：巡检员", "确认只更新处置字段并写审计；不改写原始资料与预报"),
    ("监控与审计", "每日运行监控、健康检查、审计查询", "监控：巡检员/管理员；健康：公开；审计：管理员", "健康检查如实报告依赖降级；审计只读且不可改删"),
    ("模型服务（内部）", "提交模型计算作业、查询作业状态", "仅内部令牌", "不接收用户身份与原始参数，只接受版本引用、输入数组与初态"),
  ], [1.5, 4.9, 3.0, 4.7], font_size=7.4)
  P(doc, "统一约定：错误响应采用稳定的错误码、可展示说明与请求标识；所有业务写接口要求幂等键，同调用者、同作用域、同键同载荷重放首次结果，异载荷冲突；对比、导出与查询为只读操作，不创建任务、不写业务数据、不追加审计。")

  H2("s56", "5.7 核心流程与状态设计")
  P(doc, "预报任务、发布状态、方案生命周期、调度游标与通知投递分别建模为显式状态机，避免用零散布尔标志描述业务过程。图 5-5 给出关键状态及迁移方向。")
  F(doc, "fig5-5-state-machines-v42.png", 15.7, "图 5-5 关键状态机：预报任务、发布状态、方案生命周期、版本灰度、调度游标与通知投递")
  P(doc, "预报任务与发布状态是两条正交的状态线：任务状态表示计算结果是否可得（排队→执行中→成功/失败），发布状态表示草稿是否被签发或退回（草稿→已签发/已退回）。只有成功且草稿状态才可签发或退回；失败任务不产生可签发结果；退回后同一预报不可直接再次签发。方案从草稿进入活动或停用，删除写墓碑而非物理清除修订。调度槽位只创建排队任务，不直接计算模型。")
  P(doc, "一次预报的核心流程如图 5-6：前台只做轻量受理并冻结输入与版本，立即返回受理结果；后台执行器认领任务、调用独立模型服务、校验结果并一次性冻结过程线、指标与末状态；若由调度触发，则在成功事务中推进游标。失败仅对可重试瞬态错误做有界退避重试，终态失败保留原因并通知，人工通过新起报或回放恢复。")
  F(doc, "fig5-6-sequence-uc1-v42.png", 15.5, "图 5-6 UC1 制作洪水预报与结果导出的受理—执行—读取时序")
  P(doc, "事务边界设计：每个写用例在一个显式事务内完成业务校验、状态变更、审计、幂等记录与必要的通知入箱，成功提交后才对调用方生效；模型调用、通知投递与日志写入在事务外执行，以持久状态推进。读用例（查询、对比、导出）不开启写事务，也不追加审计。")

  H2("s57", "5.8 关键机制设计")
  H3(doc, "5.8.1 输入快照与版本绑定")
  P(doc, "受理时把场次、时间序列、观测、初始状态与来源规范化为不可变输入快照并计算摘要；预报同时冻结方案修订、模型版本、参数集版本及其摘要，后续方案切换或版本演进不会改变历史结果的解释。回放复用原快照与版本创建新任务；复盘对比只比较快照与观测基线一致的两条成功预报，不把不同输入拼接成误导性曲线。")
  H3(doc, "5.8.2 幂等与重放")
  P(doc, "受理、回放、签发、更正、初态校正、方案迁移、删除与告警确认等写操作使用幂等键。系统以“调用者+操作范围+幂等键”定位记录，保存请求摘要与首次响应：同键同载荷重放原响应，同键异载荷返回冲突。幂等记录与业务写入同事务提交且不可改删，它是业务重放的依据，不是缓存。")
  H3(doc, "5.8.3 异步执行、重试与调度触发")
  P(doc, "异步执行由持久任务表驱动，执行器以事务认领任务防止重复计算；重试次数、退避与轮询间隔可配置。调度器按方案定义的每日或汛期时刻扫描到期窗口，仅在到期且前序成功时创建排队任务与槽位；前序等待时保持等待，前序失败则阻断，输入耗尽则终止。人工起报、回放与调度三条入口在执行器认领点汇合，共享同一状态机、重试与结果冻结逻辑。")
  H3(doc, "5.8.4 产品冻结、退回与更正链")
  P(doc, "值班长只能对成功、草稿且无未澄清阻断告警的预报执行签发。首次签发在同一事务内冻结产品内容、计算内容摘要、建立唯一产品记录、写审计并生成通知事件；退回只改变发布状态并记录意见，不产生产品。更正不修改旧产品：需先产生另一条新的成功草稿，再签发新产品并以引用指向旧产品，形成线性不分叉的更正链。图 5-7 给出复核与签发流程。")
  F(doc, "fig5-7-sequence-uc2-v42.png", 15.5, "图 5-7 UC2 复核、首次签发与更正签发时序")
  H3(doc, "5.8.5 自动调度游标与通知投递")
  P(doc, "调度定义挂在方案上，分为手工、每日与汛期模式；激活时初始化持久游标，到期且前序成功后创建下一槽位并推进游标，失败或耗尽进入明确终态且不自动跳过。图 5-8 给出调度游标与通知投递运行机理。")
  F(doc, "fig5-8-schedule-outbox-v42.png", 15.6, "图 5-8 自动调度游标与通知 outbox 的运行机理")
  P(doc, "通知采用持久化 outbox：签发/更正、预报失败、质控告警与超警预警事件与业务写入同事务入队，按事件类型与实体唯一防重；后台投递器始终写本地通知记录，并可选投递通用 webhook 与企业微信群机器人。全部配置渠道成功才视为送达，任一失败保留错误与下次重试时间按间隔重试；通知失败不回滚已提交业务。")
  H3(doc, "5.8.6 审计哈希链与请求追踪")
  P(doc, "审计记录操作者、动作、实体、前后状态、原因、请求标识与上下文，并以哈希链串联；写入与业务同事务，禁止更新删除，可按顺序校验完整性。访问日志与模型调用日志通过请求标识与预报标识关联，但不记录口令、会话凭据或内部令牌。审计查询仅对管理员开放。")
  H3(doc, "5.8.7 方案治理、版本灰度与受控删除")
  P(doc, "方案每次创建、激活、停用、回滚都产生不可变修订；每流域至多一个活动方案，回滚指向曾生效的非活动版本并以新修订记录。模型代码版本仅启动时只读登记；参数集版本可启动登记或由管理员运行期提交完整 YAML 校验后追加登记，已登记版本不可改写。管理员可对活动方案发起参数集版本灰度，按任务稳定分桶进入候选/对照队列，支持调整比例、晋升与回滚；灰度只影响后续新预报，历史预报与产品保持原版本引用。受控删除仅适用于从未投入使用的非活动方案，写不可变墓碑并保留修订与审计。")
  H3(doc, "5.8.8 资料质控、告警与监控")
  P(doc, "资料入口校验表头、编码、行数、时间与重复摘要；逐行按可配置规则检查缺测、负值、范围异常、跳变、时间回退与间隔异常，原始资料不改写，有效观测入库、异常解析隔离并逐条生成告警。未澄清的阻断级告警阻止相关场次起报；巡检员确认告警只更新处置状态与说明并写审计。运行监控按业务日统计资料到达率、缺测数、预报成功率、平均耗时与滚动精度指标，无样本返回空值而非虚构零值；健康检查区分应用、数据库、参数登记、模型服务与通知投递并如实报告降级。")
  H3(doc, "5.8.9 课程 UC3：只读复盘、对比与导出")
  P(doc, "复盘设计为只读观察链：回放基于原快照与版本新建任务；对比要求两条预报均已成功、属于同一输入快照且观测基线一致，返回两侧摘要、指标差值（对比−基准）与逐时段差异；逐时段结果与误差分析导出包含逐时段误差列与指标汇总，缺测时段误差留空不以模拟值填充。对比与导出不创建任务、不写业务数据、不追加审计；不支持跨快照任意对比或自动重算。图 5-9 给出 UC3 只读复盘时序。")
  F(doc, "fig5-9-sequence-uc3-v42.png", 15.5, "图 5-9 课程 UC3 只读复盘（对比与误差分析导出）时序")
  K(doc, "故障场景与设计响应", [
    "模型服务不可用或超时：任务保持可追踪状态，瞬态错误有界重试；耗尽进入失败终态并通知，人工新起报或回放恢复，不产生半成品。",
    "后台执行器崩溃重启：已提交任务与尝试次数持久保存；重启时将遗留执行中任务判为中断失败，可重新起报或回放。",
    "通知渠道失败：业务提交不回滚；通知队列保留尝试次数、错误摘要与下次重试时间，健康检查暴露失败与最早未送达记录。",
    "重复提交或并发操作：幂等键重放首次结果，冲突返回 409；并发激活、并发更正由事务与唯一约束保证至多一个成功。",
    "调度前序失败或输入耗尽：后续槽位不补跑，进入阻断/耗尽终态并留通知与审计；需人工处理而非静默跳过。",
    "数据异常或质控失败：异常批次隔离且不进入正式计算；未澄清阻断级告警阻断起报；原始资料保持可追溯。",
    "备份与损坏：备份恢复脚本对两库与通知记录做完整性、业务指纹与审计链校验；不提供在线故障转移或生产灾备。",
  ])

  H2("s58", "5.9 安全设计")
  P(doc, "安全设计以“浏览器不可信、服务端最终判定”为前提，覆盖认证、会话、授权、输入与进程间通信五个层面，同时明确不夸大为生产级安全体系。")
  BL(doc,
    "认证与会话：口令加盐慢哈希存储，会话凭据只存摘要并设置过期与撤销；登出立即失效；引导口令来自环境变量，不写仓库。",
    "授权：每个操作声明允许角色，服务端统一校验；未认证返回 401、越权返回 403；前端按角色隐藏入口不构成权限边界；签发/退回/更正/初态校正仅值班长，起报/回放仅预报员，治理与审计仅管理员，告警确认仅巡检员。",
    "输入与数据：请求体、路径与查询参数做类型、长度、枚举与封闭字段校验；数据库访问使用参数化查询；CSV 导入校验结构与摘要并隔离异常；错误响应不泄露内部细节。",
    "模型隔离与敏感配置：模型服务只接受受内部令牌保护、仅含版本引用/输入/初态的请求，不接触业务库与用户身份；内部令牌、口令与 webhook 地址仅从环境变量读取，日志不输出凭据。",
    "边界与未做：未实现多因素认证、单点登录、组织级权限、密钥管理服务、渗透测试与依赖漏洞审计；生产部署需外部 TLS、访问控制与安全评审。",
  )

  H2("s59", "5.10 可观测性与运维设计")
  P(doc, "可观测性围绕“能解释一次业务结果”的最小集合设计：结构化日志、请求标识、健康检查、每日监控、通知投递状态与备份恢复演练。日志写入独立 JSON Lines 文件，记录请求关联、耗时与结果状态，不记录口令、会话凭据、内部令牌或参数真值。")
  K(doc, "运维设计要点", [
    "健康检查：区分数据库、参数登记、模型服务与通知投递，依赖异常时如实报告降级，不掩盖部署缺失。",
    "运行监控：按业务日统计资料到达率、缺测数、预报成功率、平均耗时、滚动精度指标与通知健康；无样本返回空值。",
    "审计校验：审计链可从首条起逐条重算校验；关键业务事实有不可变保护；审计查询仅管理员可见。",
    "备份恢复：同时对业务库、模型库与通知记录做在线备份与恢复演练，恢复后校验完整性、业务指纹与审计链；只说明可恢复，不等同生产热备或灾备。",
    "部署与升级：单机两进程/容器部署，配置通过环境变量注入；升级参数或模型需登记新版本并重启相关服务；单实例架构不支持无停机滚动升级。",
  ])


def chapter6(doc):
  H1("ch6", "第6章 系统实现")
  P(doc, "实现章以“代码在哪里、按什么顺序执行、如何被证据证明”为线索。当前交付是一个模块化单体的业务应用（src/qinghe）、一个独立新安江模型服务（src/qinghe/model_service.py + src/xaj 数值内核）和一个原生前端页面（web/index.html）。本章只描述仓库里真实存在的实现；未实现或裁剪的能力集中列在 6.6，不在正文里用将来时冒充现状。")
  H2("s61", "6.1 代码组织与模块实现")
  P(doc, "表 6-1 按模块列出实现职责与关键入口，不统计代码行数；具体代码规模不是质量指标。前端为单文件工作台，使用原生 HTML/CSS/JS 与本地图表资源。")
  T(doc, "表 6-1 模块职责与关键入口", ["模块", "对应需求", "职责", "关键入口/证据"], [
    ("api.py", "FR-01–04、FR-32", "应用入口、路由、鉴权依赖、幂等与错误映射、健康检查、worker 生命周期", "create_app；HTTP 接口与契约测试"),
    ("forecasting.py", "FR-13–17、FR-21–24", "预报受理、回放、初态校正辅助、详情、逐时段/误差分析导出、只读对比", "create_forecast/replay/compare/export；UC1/UC3 测试"),
    ("forecast_worker.py", "FR-13–17", "任务认领、调用模型服务、有界重试、结果冻结与失败事件", "claim/execute；重试与失败测试"),
    ("governance.py", "FR-09–12、FR-29", "方案创建/激活/停用/回滚/受控删除、修订、审计链校验", "SchemeGovernance/verify_audit_chain；方案与删除测试"),
    ("products.py", "FR-25–28", "首次签发、退回、更正签发与产品只读查询", "issue_product/return_forecast；UC2 测试"),
    ("scheduler.py", "FR-18–20", "调度轮询、槽位创建、前序依赖、游标推进与阻断/耗尽", "ScheduleWorker；调度测试"),
    ("notifications.py", "FR-31", "通知 outbox 入队、本地/通用 webhook/企业微信投递、重试与渠道状态", "dispatch_notifications；通知与 O2 测试"),
    ("operations_worker.py", "FR-05–08、FR-31", "通知投递与收件箱巡检后台线程", "OperationsWorker；容器与健康日志"),
    ("qc.py", "FR-04、FR-30", "质控告警确认与每日运行监控聚合", "acknowledge_alert/get_daily_monitoring；质控与监控测试"),
    ("warnings.py", "FR-31（O2）", "超警阈值校验、模拟流量判别、预警确认与通知文案", "evaluate_forecast_warnings/acknowledge_warning；O2 测试"),
    ("adjustments.py", "FR-20", "排队任务初态校正与留痕", "adjust_initial_state；初态校正测试"),
    ("storage.py", "FR-05–08、数据约束", "数据模式、触发器、迁移、黄金资料导入与质控规则", "connect/初始化/导入；迁移与资料测试"),
    ("model_service.py", "FR-15", "独立模型服务、内部认证、作业提交与轮询", "模型服务 HTTP 接口；模型契约测试"),
    ("registry.py、rollout.py、security.py、settings.py、observability.py、config.py、errors.py、timeutil.py", "FR-01–04、FR-09、FR-32、NFR-12", "参数登记与校验、灰度分桶/晋升/回滚、认证与口令、配置、日志健康、时间处理与错误模型", "启动、治理、认证与可观测性测试"),
    ("src/xaj/", "第2章、NFR-01", "新安江产汇流内核、精度指标与数据校验", "内核、水量平衡与黄金资料测试"),
    ("web/index.html", "UC1–UC5、O4、FR-24", "四角色单页工作台：登录、总览、方案、预报/回放/详情/对比、产品、告警、监控（含超警预警面板）、审计", "无头 Edge 脚本与界面截图（6.4）"),
  ], [2.7, 2.0, 5.5, 5.0], font_size=7.2)
  H2("s62", "6.2 核心业务实现")
  H3(doc, "6.2.1 认证、会话与角色授权（FR-01–FR-04）")
  P(doc, "引导逻辑在启动时根据 QINGHE_BOOTSTRAP_PASSWORD 创建/补全 4 个本地账号（forecaster、chief、admin、inspector），口令以 PBKDF2-HMAC-SHA256 加盐存储，默认 210,000 次迭代；登录成功返回短期 Bearer 会话令牌，数据库只保存令牌摘要；前端将令牌保存在 sessionStorage 并随请求以 Authorization: Bearer 携带。认证依赖在每次请求解析会话、检查过期与撤销，再与操作声明的 x-required-roles 比对。前端根据 /api/v1/auth/me 的角色渲染菜单（图 6-1），但真正的放行/拒绝始终在服务端；跨角色负向用例由 tests/test_backend.py 与各日测试覆盖。")
  H3(doc, "6.2.2 资料导入与质控（FR-05–FR-08）")
  P(doc, "导入由 qc.py 与存储批次模型完成：对每个 CSV 先核对表头、编码与行数，再按来源+原始 SHA-256 识别重复来报；逐行检查缺测（空值/缺测标记）、负值、范围、时间回退与间隔异常，记录 raw_token 并保留原始抄录，不直接改写原值。有效观测进入 observations，异常行进入隔离收件箱并生成 qc_alerts；批次最终状态体现导入/部分拒绝/隔离。同一套校验规则通过 FrozenValidatorParityTests 与冻结校验器对拍，防止导入层和黄金校验器口径漂移。规则文件登记 6 类业务规则（缺测、负值、范围异常、跳变、时间回退、间隔异常，另有表结构校验）；范围异常与跳变已接入导入检测路径，阈值、缺测哨兵与严重级可配置并在启动时校验，tests/test_day30_increments.py 8 项用例覆盖正常、边界、越界、跳变与非法配置。")
  H3(doc, "6.2.3 方案治理与版本切换（FR-09–FR-12）")
  P(doc, "governance.py 把方案状态迁移封装为事务命令：创建（draft）→激活（active，校验同流域唯一 active并初始化游标）→停用（inactive）→重新激活/回滚（新修订）。每次迁移追加 scheme_revisions 并写审计，schemes.revision 单调递增；回滚指向非活动方案并要求原因。受控删除只允许 admin 对无预报/调度引用的非 active 方案执行，写 scheme_deletions 墓碑，不物理清除修订/审计。模型版本启动时只读登记，参数集支持启动登记与经校验的运行期新版本登记；新版本通过灰度流量、晋升、回滚绑定到方案修订，模型内核不提供上传、热加载或自动训练流量。")
  H3(doc, "6.2.4 预报受理、异步执行与回放（FR-13–FR-17）")
  P(doc, "forecasting.create_forecast 负责校验角色、活动方案、场次、冻结 Golden 输入与版本，写 input_snapshots、forecasts(queued)、审计/幂等并返回 202；replay_forecast 复制原预报的快照、版本与参数引用创建新任务，不共享结果行。ForecastWorker 用事务 claim 把 queued 改为 running 并持久 attempt_count，经 providers 以内部令牌调用模型服务，轮询作业到终态；成功时一次性写 40 条 forecast_points、forecast_metrics、state_end，并在同一事务中调用 warnings.evaluate_forecast_warnings 对模拟流量峰值做超警判别、写预警与 flood_warning outbox；失败按配置重试并在终态落 error_code/message 与失败通知事件。任务耗时在 UI 详情中直接展示（例如交付版本实测样例约 133 ms、139 ms、126 ms，均为本机回环小样本），不是容量/压测结论。")
  H3(doc, "6.2.5 产品签发、退回与更正（FR-25–FR-28）")
  P(doc, "products.py 将签发实现为单事务：校验 chief、succeeded+draft、无未澄清 P1、同场次已有产品时走更正规则；计算内容 JSON 与 SHA-256，生成 product_id，插入 products，置发布状态 issued，写 PRODUCT_ISSUED 审计。更正签发需要另一条同场次 succeeded 草稿，并在 products.supersedes_product_id 指向旧产品；旧产品行不动。退回只把 draft 改为 returned 并写意见/审计，不创建产品，之后对该预报再次签发返回 409。产品接口只读，UI 显示 immutable 标签、内容 SHA、签发意见与被更正前序产品（图 6-7）。")
  H3(doc, "6.2.6 自动调度与通知（FR-18–FR-20、FR-31）")
  P(doc, "scheduler.py 的 ScheduleWorker 按 QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS 轮询；对到期且 waiting 的调度，按 mode 生成下一个槽位：先检查前序槽位/预报，若 queued/running 则等待，若终态失败则 blocked（next_due_at=NULL），若输入偏移超出则 exhausted；否则冻结输入并创建 queued 预报与 schedule_runs(created) 记录。游标推进只在对应预报成功事务中发生（next_offset += lead_periods，next_due_at 顺延）。通知侧由业务事务写 notifications(pending)，覆盖 product_issued、qc_alert、forecast_failed、flood_warning 四类事件；OperationsWorker 轮询投递，本地 JSONL 是必须成功的渠道，通用 webhook 与企业微信群机器人分别在 QINGHE_NOTIFICATION_WEBHOOK_URL 与 QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL 配置时追加；每次投递更新 attempts、last_attempt_at、last_error、delivered_channels_json，最终状态由配置渠道是否全部成功决定。")
  H3(doc, "6.2.7 幂等、审计与统一错误处理（FR-29、FR-32）")
  P(doc, "写操作使用 Idempotency-Key 与 request_sha256 防重复；同键同载荷返回原响应，同键异载荷 409。审计在同一显式写事务内追加，包含 actor_role/actor_label、entity_type/entity_id、from/to、reason、details_json、request_id、prev_hash 与 entry_hash；governance.verify_audit_chain 可逐条重算校验。错误处理把领域异常映射为统一结构：认证失败 401、角色不匹配或会话无效 403、资源不存在 404、状态冲突 409、请求体与参数校验 422；业务错误不会以 200 静默返回。请求 ID 贯穿响应、访问日志、模型调用日志与审计。")
  H3(doc, "6.2.8 课程 UC3 复盘、对比与导出（FR-21–FR-24）")
  P(doc, "compare_forecasts 读取两条预报及其指标，验证 succeeded、同一 snapshot_id、同一关联场次与观测基线后，按 40 个 period_index 对齐计算模拟/观测/差值，并给出指标差值 Δ=对比−基准；不一致或非法 other_id 用 409/422 拒绝。error_analysis_csv 生成带 UTF-8 BOM、CRLF 的 CSV：逐时段段含 observed_q/sim_q/error_q/abs_error/rel_err，随后是指标段（10 项 + na_reason）。export_forecast 输出逐时段模型结果。三者均为只读：不写 forecasts/audit_logs、不建任务、不同步触发模型；证据与 UI 流程见 6.4 图 6-5/6-6 与 7.4。")
  H3(doc, "6.2.9 超警自动判别、预警确认与通知（FR-31 / O2）")
  P(doc, "超警判别由 src/qinghe/warnings.py 实现，阈值配置位于 configs/warning/thresholds.yaml，并可由 QINGHE_WARNING_THRESHOLDS_PATH 指向替换文件。配置按 schema_version、name、station_code、metric（当前仅 flow_m3s）、unit 与 levels 校验，阈值必须严格升序，severity 取 P1/P2；默认青河出口 QH-OUTLET 的警戒流量为 500 m3/s、保证流量为 900 m3/s（均为 P1）。判别不单纯依赖人工触发：ForecastWorker 在预报成功落库的同一事务中调用 evaluate_forecast_warnings，对 40 时段模拟流量取峰值并与阈值比较；达到最高层级则写入不可删除的 flood_warnings，以确定性 warning_id 防重，并通过 enqueue_flood_warning_notification 写 notifications(pending)。预警记录、outbox 与业务结果同事务提交，唯一键命中时不重复生成或重复入队。")
  P(doc, "查询与确认通过 GET /api/v1/warnings（listWarnings，四角色可读，支持状态、场次、来源与分页过滤）和 POST /api/v1/warnings/{warning_id}/acknowledge（acknowledgeWarning，仅 inspector 可调用，需 Idempotency-Key 与可选说明）暴露；确认只允许 open→acknowledged 并写 FLOOD_WARNING_ACKNOWLEDGED 审计，不修改原预报、过程线或通知记录。通知侧继续由 OperationsWorker 轮询 outbox 并投递 notifications.jsonl，flood_warning 与 product_issued、qc_alert、forecast_failed 四类事件复用本地日志、通用 webhook 与企业微信群机器人；format_wecom_message 生成含“超警预警”、等级、阈值、峰值与场次的文案。工作台运行监控页提供“超警预警”面板：列出级别、峰值/阈值、首超时段、超警时段数、状态与通知渠道，巡检员可在页面上确认并填写备注；面板已在 6.4 图 6-11 以真实界面截图补证。tests/test_o2_warning.py 的 6 项测试覆盖阈值上下界、最高层级、自定义与非法配置、确认权限/幂等及消息格式；全量 pytest 为 109 passed、60 subtests passed。")
  H2("s63", "6.3 接口与数据实现")
  P(doc, "接口实现以 Pydantic 模型 + FastAPI 依赖为主，OpenAPI 3.1 契约是唯一事实源，validate_contract.py 当前校验 44 operations / 18 app_writes / 88 schemas / 365 refs，info.version 0.2.0。契约测试 tests/test_backend.py 逐项核对操作集合、幂等与错误结构；模型服务的两个内部操作使用独立令牌依赖，不接受用户会话。数据实现使用 sqlite3 标准库、显式 SQL 与参数绑定；启动/迁移时执行 DDL、外键与触发器创建，写事务用 BEGIN IMMEDIATE 风格串行化并结合 WAL 读并发；参数集、快照、过程线、指标、审计、幂等、产品与预警等由 28 个触发器保护（15 张表，其中 flood_warnings 与 qc_alerts 仅禁删，其余 13 张表禁改禁删）。")
  P(doc, "持久层没有 ORM 或 Repository 抽象；查询与写入都是服务模块中的显式 SQL，写事务由 BEGIN IMMEDIATE 开启并在成功时 commit、异常时 rollback。迁移对旧库执行增量建表/补列/重建约束，并用 LegacyMigrationTests 验证旧 v1/v2 数据可升级。金额类/浮点类指标按冻结 JSON 保存原文，读取与导出一致，避免“界面看到的 DC”和导出的 DC 来自不同舍入。数据表清单与保护见 5.4 表 5-5。")
  H2("s64", "6.4 前端工作台与界面证据")
  P(doc, "前端是 web/index.html 的单页工作台：原生 HTML/CSS/JS，同源 fetch，使用原生 SVG 绘制过程线；按角色显示菜单（管理员：总览、场次与观测、质控告警、运行监控、参数登记、预报工作台、方案管理、审计留痕；预报员/值班长侧重预报与方案；巡检员侧重质控与监控）。所有业务写操作都由后端再次鉴权，前端提示与隐藏按钮不构成权限。")
  P(doc, "图 6-1 至图 6-10 来自 2026-12-30 无头 Edge 实测证据（界面专项证据保留该时点）：课程 UC3 专项 1 张截图（checks=23）、基础工作台回归 9 张截图（checks=42）。组图 6-1 为 4 张回归截图侧栏与身份标识的裁切拼接；图 6-6 的组合上半部分是 ui-forecast-detail-top.png 的导出操作区裁切，下半部分是交付版本实测下载的误差分析 CSV 原样摘录（由脚本读取文件渲染，未改写数值）；图 6-7 由首次签发与更正签发两幅真实截图的同一区域裁切组成。图 6-11 为 2026-12-31 对 O2 超警预警面板的补充实测：scripts/ui_smoke_o2_warning.mjs 复用阶段 28 全链回归并追加 event2 预报（模拟流量峰值 867.4 m3/s）触发默认 500 m3/s 警戒阈值，输出 UI_E2E_OK checks=47 screenshots=11，证据位于 _evidence/o2-warning-ui/。")
  F(doc, "fig6-1-role-workbench-v3.png", 15.4, "图 6-1 四类角色登录后的工作台身份标识（回归截图裁切拼接）", "来源：_evidence/forecast-review/regression-ui/ 的 ui-forecast-detail-top.png、ui-product-issued.png、ui-schemes.png、ui-alerts-acknowledged.png 的侧栏/角色区域；登录表单本身未单独截图。")
  F(doc, "fig6-2-schemes-v3.png", 14.6, "图 6-2 方案管理：激活、回滚、受控删除与修订留痕", "来源：_evidence/forecast-review/regression-ui/ui-schemes.png（admin，2026-12-30 01:05）。画面显示一次回滚审计提示与“删除未使用方案”入口。")
  F(doc, "fig6-3-forecast-list-v3.png", 14.6, "图 6-3 预报工作台：起报/回放入口与预报列表（含快照回放草稿）", "来源：_evidence/forecast-review/regression-ui/ui-replay-draft.png（forecaster）。列表显示成功/已签发/已退回等发布状态与“查看详情”；回放生成新草稿，不改原预报。")
  F(doc, "fig6-4-forecast-detail-v3.png", 14.6, "图 6-4 预报详情与误差分析导出入口（40 时段过程线、指标、state_end）", "来源：_evidence/forecast-review/regression-ui/ui-forecast-detail.png（forecaster）。图中“导出 CSV”与“导出误差分析 CSV”是两类只读导出；下方对比区在无第二条成功预报时给出提示。")
  F(doc, "fig6-5-compare-v3.png", 14.4, "图 6-5 课程 UC3 预报对比：指标差值、双过程线与逐时段差值", "来源：_evidence/forecast-review/ui-forecast-compare.png（专项 UI_E2E_OK checks=23 screenshots=1）。本组为当前版本截图；对比只读，visible 两条预报均 succeeded 且同快照。")
  F(doc, "fig6-6-export-and-csv-v3.png", 14.2, "图 6-6 误差分析 CSV：导出操作区裁切与实际下载文件摘录", "来源：_evidence/forecast-review/regression-ui/ui-forecast-detail-top.png 的按钮区域裁切；CSV 为交付版本实测下载的 3644 B、UTF-8 BOM、CRLF 文件，文件名 forecast-fc_fec613d7fe2642b7-error-analysis.csv，摘录部分字段并保留原始数值。")
  F(doc, "fig6-7-products-v3.png", 14.8, "图 6-7 产品首次签发与更正签发：immutable、内容 SHA-256 与 supersedes 链", "来源：_evidence/forecast-review/regression-ui/ui-product-issued.png 与 ui-product-corrected.png 的同区域裁切；上为首次签发（被更正前序为“—”），下为更正签发（指向 prd_b723…旧产品）。")
  F(doc, "fig6-8-alerts-v3.png", 14.6, "图 6-8 质控告警：缺测、负值、乱序与 inspector 确认留痕", "来源：_evidence/forecast-review/regression-ui/ui-alerts-acknowledged.png（inspector）。5 条告警展示 P1、open/已确认、通知 local_log 与确认说明；原始观测不改。")
  F(doc, "fig6-9-monitoring-v3.png", 14.6, "图 6-9 运行监控与通知投递健康", "来源：_evidence/forecast-review/regression-ui/ui-monitoring.png（admin）。2026-12-30 样本：预报成功率 100.0%（3/3）、平均耗时 132 ms、通知已送达 7、待投递/待重试失败 0。")
  F(doc, "fig6-10-audit-v3.png", 14.6, "图 6-10 审计留痕：动作筛选、哈希链与请求 ID", "来源：_evidence/forecast-review/regression-ui/ui-audit.png（admin）。筛选 PRODUCT_CORRECTION 后显示 PRODUCT_CORRECTION_ISSUED、状态 draft→issued、原因与前/后哈希。")
  F(doc, "fig6-11-o2-warning-panel-v42.png", 14.6, "图 6-11 O2 超警预警面板：event2 触发默认警戒阈值，巡检员待确认（上）与确认留痕（下）")
  P(doc, "截图覆盖的缺口也需如实说明：第一，登录表单页没有单独截图，图 6-1 用登录后的真实侧栏与角色标识裁切证明四个身份与菜单差异，登录流程本身由 UI 回归 checks 与测试覆盖；第二，起报列表没有单独全页图，图 6-3 使用“预报工作台”截图，它同时包含起报/回放表单与预报列表；第三，误差分析下载文件没有单独的“文件管理器”截图，图 6-6 用真实操作区裁切 + 实际 CSV 原文摘录代替；第四，首次/更正产品为同一区域的上下拼接图。以上均为真实界面截图或实际下载文件摘录，登录与起报操作区已在本节图中展示。第五，O2 预警面板已完成补拍（图 6-11）：运行监控页列出预警级别、峰值/阈值、首超时段、超警时段数、状态与通知渠道，巡检员确认后显示确认人/时间与备注；判别、确认与通知除界面外也由接口、服务测试与 outbox 日志验证。")
  H2("s65", "6.5 配置与环境变量")
  P(doc, "配置遵循“代码不变、环境可换”的方向，但参数/模型版本属于冻结参考数据，不是运行期配置。Settings.from_env 读取 27 个 QINGHE_* 变量；QINGHE_WARNING_THRESHOLDS_PATH 由 warnings.py 读取，另有 5 个启动/部署变量（QINGHE_BIND_HOST、QINGHE_PORT、QINGHE_LOG_LEVEL、QINGHE_MODEL_BASELINE、QINGHE_HTTP_PORT），合计 33 个。表 6-2 给出名称、默认值、作用与边界；默认值以 settings.py、api.py、model_service.py、observability.py、notifications.py、security.py 为准。")
  T(doc, "表 6-2 环境变量与配置项（33 个）", ["变量", "默认值", "作用", "边界/说明"], [
    ("QINGHE_APP_DB_PATH", "var/qinghe-app.sqlite3", "业务 SQLite 路径", "目录即数据卷；默认与模型库分开"),
    ("QINGHE_MODEL_DB_PATH", "var/qinghe-model.sqlite3", "模型作业库路径", "仅模型服务使用；应用不连接"),
    ("QINGHE_MODEL_URL", "http://127.0.0.1:8001", "应用调用模型服务地址", "Compose 内为服务名；不可指向公网第三方"),
    ("QINGHE_INTERNAL_TOKEN", "空（必需）", "App→模型服务内部令牌", "两进程必须一致；未配置时模型拒启、应用健康降级"),
    ("QINGHE_SESSION_TTL_MINUTES", "30", "会话有效期（分钟）", "过期自动失效；无刷新令牌"),
    ("QINGHE_BOOTSTRAP_PASSWORD", "空", "本地引导口令", "至少 8 字符；仅用于演示账号，不写入仓库"),
    ("QINGHE_PASSWORD_ITERATIONS", "210000", "PBKDF2-HMAC-SHA256 迭代次数", "测试可降低以提速；生产应评估强度"),
    ("QINGHE_FORECAST_POLL_INTERVAL_SECONDS", "0.05", "worker 轮询模型作业间隔", "过小增加空转；无自适应退避"),
    ("QINGHE_FORECAST_JOB_TIMEOUT_SECONDS", "20.0", "单次模型调用总超时", "超时归为失败并进入重试/失败路径"),
    ("QINGHE_FORECAST_IDLE_WAIT_SECONDS", "0.2", "worker 无任务时等待", "进程内线程，不是分布式消费"),
    ("QINGHE_FORECAST_WORKER_ENABLED", "true", "启用预报 worker", "false 时任务停在 queued，需外部/手工推进"),
    ("QINGHE_OPERATIONS_WORKER_ENABLED", "true", "启用通知/收件箱 worker", "false 时 outbox 留在 pending"),
    ("QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS", "5.0", "OperationsWorker 轮询间隔", "决定通知投递延迟量级"),
    ("QINGHE_QC_INBOX_DIR", "空（可选）", "可选质控收件箱目录", "预留给 CSV 收件箱导入；不是整点自动调度器"),
    ("QINGHE_WARNING_THRESHOLDS_PATH", "configs/warning/thresholds.yaml", "O2 超警阈值 YAML 路径", "由 warnings.py 读取；修改文件调整阈值，不改代码"),
    ("QINGHE_ACCURACY_GRADE_THRESHOLDS", "0.90,0.70,0.50", "预报精度等级阈值", "逗号分隔的三个递减阈值；仅影响等级展示"),
    ("QINGHE_MODEL_REQUEST_TIMEOUT_SECONDS", "1.5", "应用访问模型服务单次请求超时", "与应用侧总作业超时分离"),
    ("QINGHE_MONITORING_ROLLING_DAYS", "7", "日监控滚动 DC 天数", "缺样本返回空值"),
    ("QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL", "空", "企业微信群机器人 webhook", "可选；与通用 webhook 独立，errcode 非零记失败且不回显 key"),
    ("QINGHE_NOTIFICATION_LOG_PATH", "<业务库目录>/notifications.jsonl", "本地通知 JSONL 路径", "本地渠道始终启用"),
    ("QINGHE_NOTIFICATION_WEBHOOK_URL", "空", "可选 webhook 出口", "仅作为通知渠道；不保证接收方；O2 超警事件经同一 outbox 投递"),
    ("QINGHE_NOTIFICATION_WEBHOOK_TIMEOUT_SECONDS", "3.0", "webhook 单次超时", "超时/非 2xx 记为该渠道失败"),
    ("QINGHE_NOTIFICATION_RETRY_SECONDS", "30.0", "失败通知重试间隔", "固定间隔、无最大次数硬上限、无 DLQ"),
    ("QINGHE_SCHEDULE_WORKER_ENABLED", "true", "启用调度 worker", "manual 方案不进入调度"),
    ("QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS", "5.0", "调度轮询间隔", "到期精度受轮询周期影响，不承诺秒级准点"),
    ("QINGHE_FORECAST_MAX_RETRIES", "2", "瞬态失败最大重试次数", "总尝试 3 次；0 表示不重试"),
    ("QINGHE_FORECAST_RETRY_BACKOFF_SECONDS", "0.25", "重试退避基数", "有界重试，不是无限退避"),
    ("QINGHE_LOG_DIR", "<业务库目录>/logs", "JSONL 日志目录", "access.jsonl、model-calls.jsonl；不写敏感信息"),
    ("QINGHE_BIND_HOST", "127.0.0.1", "应用/模型监听地址", "Compose 内设 0.0.0.0；宿主映射默认仅 127.0.0.1"),
    ("QINGHE_PORT", "8000（应用）/8001（模型）", "对应进程监听端口", "同一变量名按进程取不同默认；Compose 显式指定"),
    ("QINGHE_LOG_LEVEL", "info", "日志级别", "启动参数 --log-level 可覆盖"),
    ("QINGHE_MODEL_BASELINE", "data/golden/baseline.json", "冻结数值基线路径", "用于模型版本/基线校验；运行期只读"),
    ("QINGHE_HTTP_PORT", "8000", "Compose 宿主映射端口", "仅 compose 端口映射使用；不改变容器内 :8000"),
  ], [4.45, 2.2, 4.0, 4.6], font_size=7.0)
  H2("s66", "6.6 实现边界与未实现项")
  P(doc, "表 6-3 区分“已实现且验证”“部分实现/裁剪”“未实现”三类。评审若关心课程选做 O1–O4，请对照表 6-3 与 8.3：O4 Web 基础工作台已交付；O1/O3 未实现；O2 已实现基于模拟流量阈值的超警自动判别、预警记录与通知（本地 outbox + 可选通用/企业微信 webhook；企业微信群机器人已验证质控 P1 真实送达，超警文案由测试覆盖）。")
  T(doc, "表 6-3 实现边界与未实现项", ["编号", "事项", "状态", "当前实现边界", "未实现/裁剪说明", "证据/替代"], [
    ("B-01", "O1 实时校正", "未实现", "只能在受理前对 queued 预报做初态人工校正（E-01）；UC3 只读复盘", "无实时滚动校正、无同化、无运行中改参数/状态", "FR-20；6.6 本表；7.6 风险"),
    ("B-02", "O2 超警自动判别与预警推送", "已实现（模拟流量阈值）", "预报成功同事务按 YAML 阈值判别模拟流量峰值，写入 flood_warnings 与 flood_warning outbox；仅 inspector 可确认并留审计；企业微信群机器人已验证质控 P1 送达，超警文案由测试覆盖", "仅支持 flow_m3s 模拟峰值与单站单条最高层级预警；无真实遥测、水位/多指标判别、短信/邮件/水情平台联动、外部应急回执闭环", "FR-31；tests/test_o2_warning.py；6.2.9；7.6 R-02"),
    ("B-03", "O3 集合预报", "未实现", "单模型单次确定性运行；单一 xaj 内核", "无成员生成、集合统计、概率预报、情景加权；data/golden/集合预报情景.csv 仅静态资料", "src/xaj/model.py；7.6 R-02"),
    ("B-04", "O4 Web 基础工作台", "已实现", "四角色登录、方案、预报/回放、详情、对比导出、产品、告警、监控、审计", "无移动端/无障碍专项、无国际化、无 WebSocket 实时推送", "图 6-1–6-10；UI 23+42 checks"),
    ("B-05", "整点数据自动入库", "未实现/裁剪", "CSV 手工导入与可选 QC_INBOX_DIR 收件箱能力", "无整点调度、无 FTP/API 采集、无 10 min 入库 SLA 证明", "NFR-03；7.6 R-03"),
    ("B-06", "参数集版本登记/灰度已实现；模型热加载未实现", "已实现", "：参数集新版本经校验登记、灰度分桶、晋升/回滚、预报冻结版本；模型内核仍随仓库发布", "模型内核上传/热加载、自动训练与发布流水线未实现", "FR-09–FR-12；5.8.7；6.2.3"),
    ("B-07", "高可用与 99.9%", "移出验收范围", "单机两服务 + 独立数据卷；有健康检查与备份恢复演练", "无多副本/故障转移/负载均衡；无长稳容量证据；报告不宣称生产 SLA", "NFR-05；5.2；7.6 R-04"),
    ("B-08", "审计留痕 ≥5 年", "移出验收范围", "审计哈希链、触发器禁改删；数据库/备份可长期保留", "无 TTL/保留期强制、无冻结基线清理/合规审计演练", "NFR-11；7.6 R-05"),
    ("B-09", "质控范围/跳变规则", "已实现（配置化）", "范围异常与跳变检测已接入导入路径；六类业务规则阈值、缺测哨兵与严重级由 rules.yaml 配置并在启动校验；test_day30_increments.py 8 项覆盖", "仅以小样本验证；告警分级当前以 P1 为主，未做大规模真实资料验证", "FR-05–FR-08；5.8.8；7.1；7.6 R-06"),
    ("B-10", "多流域/多租户/大文件", "未实现", "单一青河流域、4 个黄金事件；SQLite 单机；CSV 小样本", "无多租户隔离、无分库分表、无大文件流式/断点续传压测", "7.6 R-07；9.2"),
    ("B-11", "外部系统集成", "部分入口", "本地通知日志 + 可选 webhook；企业微信群机器人已完成质控 P1 真实送达（约 0.4 秒）；O2 flood_warning 复用同一通道与文案格式化", "无短信/邮件/水情平台对接；企业微信以外的渠道与接收端回执闭环未做；flood_warning 尚无真实群送达记录", "FR-31；5.8.5；6.6 本表"),
    ("B-12", "模型服务高可用/多实例", "未实现", "单模型服务进程 + 独立作业库；应用侧超时/重试", "无模型多副本调度、无跨进程作业迁移、无队列积压治理", "Compose；7.6 R-08"),
  ], [0.55, 2.05, 1.7, 4.45, 4.35, 2.7], font_size=6.9)
  P(doc, "追踪矩阵还暴露了两个“非需求”但必须记录的空白：一是 O1 实时校正与 O3 集合预报不在任何 FR 中，因此不会被误测为已实现；二是 NFR-05 可用率 99.9% 与 NFR-11 五年保留期移出验收，仍不映射到具体测试，也未被报告表述为已完成。相关边界保留在矩阵与第 7 章风险表中。")


# -*- coding: utf-8 -*-
# Appended to tools/build_report_v4.py by the report owner (v4.2).
# Contains chapters 7-9, references, appendices A-F and the DOCX/PDF build driver.


def chapter7(doc):
  H1("ch7", "第7章 测试与验证")
  P(doc, "本章回答三个问题：证据是否可复现，测试是否覆盖了课程要求的关键路径，以及哪些结论仍只是冻结基线或未验证。全部结果来自 2026-12-31 的本地 main 工作树；pytest 与覆盖率日志、OpenAPI 校验、四场回归与无头 Edge 实测结果均已落盘（无头 Edge 界面专项证据保留 2026-12-30 时点）。远端托管 CI 的 verify 与 container-build-and-http 双作业已通过，交付记录见附录 F。")
  H2("s71", "7.1 测试策略与环境")
  P(doc, "测试按“数值内核—领域服务—接口与契约—页面证据”分层：内核用固定黄金场次做确定性断言；后端用临时 SQLite 库与 FastAPI TestClient 覆盖事务、状态机和权限；契约用轻量校验器检查结构、RBAC 与信任边界；页面用无头 Edge 通过真实 HTTP 驱动，检查 DOM、交互结果、下载文件与截图。测试不访问仓库外路径，不改变 openapi.yaml、黄金资料和冻结参数。")
  T(doc, "表 7-1 测试分层、文件与验证结果", ["层次", "对应需求", "范围与代表文件", "验证结果", "口径说明"], [
    ("数值内核", "第2章；NFR-01", "模型算子、验证器、水量平衡、黄金对照：tests/test_engine.py、test_validator.py、test_water_balance.py、test_golden.py", "23 passed", "不含 HTTP；固定输入/输出，断言守恒与四场基线"),
    ("后端主流程", "FR-01–FR-08、FR-15", "认证/RBAC、质控、方案、模型契约与重试：tests/test_backend.py", "18 passed", "临时 SQLite + TestClient；覆盖正常与负向路径"),
    ("二期业务规则", "FR-13–FR-20、FR-25–FR-28", "更正、回放、调度、初态与并发边界：tests/test_phase2.py、test_day27.py", "6 + 9 passed", "状态机与事务边界；断言审计与幂等"),
    ("方案治理与删除", "FR-09–FR-12、FR-29", "治理、审计链、受控删除：tests/test_scheme_delete.py", "3 passed", "使用真实事务路径；删除仅墓碑化"),
    ("通知与监控", "FR-05–FR-08、FR-29–FR-32", "outbox、重试、健康、监控、质控确认与配置化：tests/test_day28.py、test_day30_increments.py", "14 + 8 passed", "本地 JSONL/可选 webhook；断言投递状态与配置生效"),
    ("可观测与重试", "FR-16、FR-29–FR-32", "请求 ID、日志、模型失败重试：tests/test_day29.py", "5 passed", "注入模型失败；断言 attempt_count 延续"),
    ("部署与静态资产", "FR-32；NFR-13", "Compose、Dockerfile、脚本与页面资产：tests/test_deploy_assets.py", "4 passed", "静态一致性检查；不等于容器运行实测"),
    ("回归门禁", "第2章；NFR-01", "阈值与四场冻结回归：tests/test_regression_gate.py", "4 passed", "含 test_real_four_event_regression"),
    ("参数集版本治理", "FR-09–FR-12", "运行期参数集登记、灰度分桶、晋升、回滚与冻结：tests/test_r4_rollout.py", "4 passed", "真实模型校验；历史预报冻结"),
    ("课程 UC3 专项", "FR-21–FR-24", "对比、误差分析、只读与权限：tests/test_uc3_review.py", "5 passed", "覆盖服务端与下载内容"),
    ("超警预警专项", "FR-31（O2）", "阈值、流量峰值判别、最高层级、确认权限/幂等与通知文案：tests/test_o2_warning.py", "6 passed", "O2 模拟流量阈值；不依赖真实遥测"),
    ("合计", "FR-01–FR-32、NFR-01–NFR-13", "tests/ 全量", "109 passed、60 subtests passed、0 failed、0 skipped", "pytest 9.2.0；约 75 s；EXIT=0"),
  ], [1.4, 1.8, 5.6, 2.8, 3.6], font_size=7.4)
  N(doc, "分组由 tests/ 收集结果归并；每项测试只计入一个文件组，避免重复计数。命令见 7.7 与附录 C；原始日志 report/build/v41-pytest.log。v4.2 仅修订文字与章节结构、代码未变，故沿用 v4.1 的代码实测日志（v41-*）。")
  H2("s72", "7.2 自动化测试与覆盖率")
  P(doc, "pytest 共收集并执行 109 个测试，输出 60 个 subtests，全部通过，无 failed、无 skipped，耗时 75.04 s。tests/test_r4_rollout.py 的 4 项测试覆盖参数集运行期登记与 semver/范围校验、幂等重放与载荷冲突 409、灰度稳定分桶与晋升/回滚、真实模型服务校验后冻结版本且历史预报不被后续治理改写；tests/test_uc3_review.py 的 5 项测试覆盖只读对比、误差分析 CSV、基线不一致拒绝与非法查询拒绝；tests/test_day28.py 与 tests/test_day30_increments.py 还覆盖企业微信 errcode 失败、webhook 部分失败不误记送达及重试不产生本地重复；tests/test_o2_warning.py 的 6 项测试覆盖阈值上下界、最高层级、自定义与非法配置、确认权限/幂等及企业微信超警文案。")
  P(doc, "覆盖率通过 coverage run --branch --source=src -m pytest tests 统计，再以 coverage report -m --fail-under=80 检查：4121 条语句、485 条未覆盖、1130 个分支、229 个部分覆盖分支，TOTAL 86%，门禁退出码 0。该结果高于一期冻结基线的 84%。未覆盖部分主要在模型边界分支与页面脚本的主路径之外；UI 行为由无头浏览器证据补充，未计入语句覆盖率。")
  T(doc, "表 7-2 本地实测结果与判据", ["指标", "命令/依据", "验证结果", "判定"], [
    ("测试通过", "python -m pytest tests", "109 passed、60 subtests passed、0 failed、0 skipped（75.04 s）", "通过"),
    ("分支综合覆盖率", "coverage run --branch --source=src -m pytest tests；coverage report -m --fail-under=80", "TOTAL 86%；4121 stmts / 485 miss / 1130 branches / 229 partial", "通过（≥80%）"),
    ("四场冻结回归", "tests/test_regression_gate.py::test_real_four_event_regression；另跑 tests/regression.py", "4/4 满足门禁，最大 DC 降幅 1.48×10⁻⁵；报告指标门限通过", "通过"),
    ("契约结构", "python tools/validate_contract.py", "operations=44、app_writes=18、schemas=88、refs=365", "通过"),
    ("O2 超警预警专项", "python -m pytest tests/test_o2_warning.py", "6 passed；阈值/确认/文案；EXIT=0", "通过"),
    ("UC3 页面实测", "node scripts/ui_smoke_uc3_review.mjs", "UI_E2E_OK checks=23 screenshots=1", "通过"),
    ("基础工作台回归", "node scripts/ui_smoke_day28.mjs", "UI_E2E_OK checks=42 screenshots=9", "通过"),
    ("远端 CI", "托管流水线", "verify 与 container-build-and-http 双作业通过", "通过"),
  ], [2.6, 6.0, 5.4, 2.0], font_size=7.9)
  K(doc, "覆盖与证据边界", [
    "86% 是分支综合覆盖率，不是“全部路径已测”；UI 检查项是断言计数，不是覆盖率百分比。",
    "60 是 pytest subtests 计数，不折算成测试函数；109 是测试函数收集数。",
    "一期冻结基线覆盖率日志不再作为最新来源；交付版本报告只引用 report/build/v41-coverage.log。",
  ])
  H2("s73", "7.3 契约与静态质量门禁")
  P(doc, "OpenAPI 3.1 契约（info.version 0.2.0）包含 39 条路径、44 个操作、88 个 schema、365 处 $ref 与 18 个应用写操作。契约校验确认：每个应用 operation 声明 x-required-roles；公开的只有健康检查与登录等必要入口；模型服务的 /api/v1/models/xaj/* 使用内部令牌，不属于应用写操作；44 个操作中的 18 个 app_writes 指 POST/DELETE 写操作计数，不是 27 张数据库表。validate_contract.py 的 app_writes 统计纳入 logout、方案创建/删除/激活/停用/回滚、起报、初态校正、回放、退回、签发与告警确认，排除 login 与模型服务操作。")
  T(doc, "表 7-3 契约与静态门禁结果", ["门禁", "检查内容", "验证结果", "判定"], [
    ("契约结构", "OpenAPI 3.1、路径/方法、operationId、schema/ref、RBAC 声明、内部令牌边界", "44 operations / 18 app_writes / 88 schemas / 365 refs；OK", "通过"),
    ("角色矩阵", "x-required-roles 与实现权限使用同一角色枚举；签发仅 chief；告警确认仅 inspector；删除仅 admin", "校验器角色检查通过；负向测试见 test_backend", "通过"),
    ("模型服务隔离", "模型操作不在 app_writes；页面不直连模型；App/模型不共享业务库连接", "契约与部署静态检查通过", "通过"),
    ("测试覆盖门禁", "覆盖率不低于 80%", "86%；EXIT=0", "通过"),
    ("部署资产", "Compose、Dockerfile、启动脚本、静态页面存在性与端口/卷约定", "4 项测试通过", "通过（静态）"),
    ("数值冻结", "16 参数名称与顺序、黄金四场 SHA/指标、参数集只读登记", "23 项内核/数据测试通过", "通过"),
  ], [2.2, 7.2, 5.2, 1.4], font_size=7.8)
  H2("s74", "7.4 课程UC3专项验证")
  H3(doc, "7.4.1 实现范围与接口")
  P(doc, "课程 UC3“历史场次复盘”在本期落为两个只读接口与一个只读对比组件：GET /api/v1/forecasts/{forecast_id}/compare?other_id=...（compareForecasts）与 GET /api/v1/forecasts/{forecast_id}/error-analysis（getForecastErrorAnalysis，默认 format=csv）。客户端调用不写业务表、不创建任务、不追加审计；对比基准（本预报）与对比预报的差值统一为“对比预报 − 本预报”。服务端实现位于 src/qinghe/forecasting.py 的 compare_forecasts 与 export_forecast_error_analysis_csv，路由在 src/qinghe/api.py；契约新增 4 个 schema：ForecastComparison、ForecastComparisonSide、ForecastComparisonPoint、MetricDeltas。")
  H3(doc, "7.4.2 对比与误差分析规则")
  P(doc, "对比仅允许两条已成功（succeeded）的预报，且输入快照 snapshot_id 一致、关联场次与观测基线一致；否则返回 409/422 并说明原因。响应包含两侧元信息（预报、方案与修订、场次、快照、完成时间、指标）与指标差值和逐时段差值，40 个时段按 period_index 升序。误差分析 CSV 含两个区段：逐时段段为 period_index、timestamp、observed_q_m3s、sim_q_m3s、error_q_m3s、abs_error_q_m3s、relative_error_pct，共 40 行；指标汇总段把指标名与值成对输出（10 项指标加 na_reason），error_q = sim_q − observed_q，绝对误差与相对误差由同一口径计算。文件为 UTF-8 BOM、CRLF，响应头为 text/csv；观测缺失时给 na_reason，不以 0 冒充。")
  H3(doc, "7.4.3 自动化用例结果")
  T(doc, "表 7-4 课程 UC3 专项用例（tests/test_uc3_review.py）", ["用例", "场景", "断言要点", "结果"], [
    ("test_compare_identical_replays_is_read_only_and_available_to_all_roles", "同一源快照的回放副本互相对比", "两侧成功、快照一致、差值为 0；四角色均可读；对比前后业务计数与审计条数不变", "通过"),
    ("test_compare_different_active_schemes_reports_signed_deltas", "两套活动方案各有一条成功预报", "两侧方案/修订/指标冻结正确；指标与逐点差值等于对比预报减本预报（含负值）", "通过"),
    ("test_compare_rejects_timeline_and_observed_baseline_mismatch", "快照或观测基线不一致", "返回明确 4xx，不返回虚假对比", "通过"),
    ("test_error_analysis_csv_is_complete_read_only_and_role_accessible", "误差分析 CSV", "UTF-8 BOM、CRLF、40 时段、10 项指标与 na_reason；逐行误差等式成立；只读", "通过"),
    ("test_review_endpoints_require_succeeded_results_and_reject_bad_queries", "queued 预报、非法 other_id、错误 format/参数", "拒绝并给出可判别错误；不污染状态", "通过"),
  ], [6.0, 4.0, 4.6, 1.2], font_size=7.1)
  H3(doc, "7.4.4 无头 Edge 实测与证据")
  P(doc, "无头 Edge 通过真实 HTTP 进入工作台，登录 forecaster，完成对比查询并下载误差分析 CSV，结果 UI_E2E_OK checks=23 screenshots=1，控制台错误、运行期异常、失败资源请求与预期外 4xx/5xx 均为空。证据位于 _evidence/forecast-review/ui-e2e.json 与 ui-forecast-compare.png；下载文件为 forecast-fc_fec613d7fe2642b7-error-analysis.csv，3644 B，40 个时段行 + 12 个指标行，表头与 checks 逐项一致。对比截图显示本预报（青河一期率定方案 rev 4，DC 0.9997、RMSE 1.227、KGE 0.9945）与对比预报（青河初值对照方案 rev 2，DC 0.8049、RMSE 33.168、KGE 0.5366）及其差值，逐时段表可见。")
  P(doc, "基础工作台回归为 UI_E2E_OK checks=42 screenshots=9，覆盖四角色登录、方案激活/回滚、回放、复核退回、签发/更正、告警确认、监控与审计页面；证据在 _evidence/forecast-review/regression-ui/ui-e2e.json 与 9 张截图，本报告 6.4 节已编入组图。两项 UI 实测均在独立端口与独立数据目录上运行。")
  H2("s75", "7.5 UC1–UC5逐条验收")
  P(doc, "表 7-5 按课件 UC 原义逐条给出验收结论。结论中的“通过”仅指当前本地测试与证据下该 UC 的主流程可验证；范围裁剪与未实现能力在 7.6 单独列出，不因 UC 通过而消失。")
  T(doc, "表 7-5 课程用例验收结论", ["课件用例", "课件验收要点（p11）", "验证方法与实测证据", "结论（含裁剪）"], [
    ("UC1 制作洪水预报（预报员）", "3 min 内出结果", "起报/快照/异步执行/结果断言（test_backend、test_day27、test_day28、test_day29、test_phase2）；无头 Edge 基础回归 42 项/9 图；本机回环单场耗时记录为毫秒级（界面任务耗时字段约 126–139 ms）", "功能满足（方案选择→状态雨情→计算→过程线可查看）；3 min 未做硬性计时，参考环境压测按 NFR-01 裁剪，模型对象为合成资料"),
    ("UC2 签发预报产品（值班长）", "未签发不可发布", "RBAC/状态/幂等/更正链测试（test_day28、test_phase2、test_backend）；签发与更正截图（图 6-7）；产品触发通知与审计", "满足：仅值班长可退回/签发/更正，未签发不可发布，产品冻结不可改，更正形成线性链；推送为本地 JSONL/可选 webhook/企业微信群机器人，非生产短信网关"),
    ("UC3 历史场次复盘（预报员）", "结果可复现", "回放/对比/误差分析导出测试（test_uc3_review 5 项、test_day27）；无头 Edge 课程 UC3 流程 23 项/1 图（图 6-5/6-6）；四场冻结回归 4/4", "满足：相同快照与版本回放逐点一致；对比与导出只读、与详情指标一致；无跨快照任意对比或自动调参重算"),
    ("UC4 管理模型与参数（管理员）", "随时可回滚", "参数集版本登记/校验/灰度/晋升/回滚测试（test_r4_rollout 4 项）；方案治理/回滚/受控删除测试（test_day27、test_scheme_delete）；方案管理界面截图（图 6-2）", "满足（裁剪）：参数集版本可运行期登记并灰度/晋升/回滚（API 与自动化验证；参数登记页只读、灰度无独立浏览器写界面），方案切换/回滚/受控删除有界面；模型代码版本仅启动只读登记、不热加载"),
    ("UC5 数据质量巡检（系统自动）", "异常 5 min 内告警", "质控规则/隔离/确认/通知测试（test_validator、test_backend、test_day28、test_day30_increments）；企业微信群机器人真实质控 P1 送达约 0.42 s；告警确认截图（图 6-8）；自动收件轮询默认 5 s", "满足（裁剪）：六类规则（含范围/跳变）自动检测、P1 隔离阻断、巡检员确认与通知重试；真实群送达约 0.42 s；未接入真实遥测或整点采集，5/10 min 未做长稳计时验收"),
  ], [1.9, 1.5, 6.4, 4.4], font_size=7.3)
  H2("s76", "7.6 未实现、部分实现与残余风险")
  P(doc, "表 7-6 把范围缺口与工程风险分开陈述。范围缺口（O1、O3、整点自动入库，以及 O2 的真实遥测/多指标/外部联动与回执）不是通过测试就能宣称完成的功能；工程风险（单机、无容量验收、无保留期强制）则应通过运行与治理补足。两者都没有“已解决”的证据。")
  T(doc, "表 7-6 未实现、部分实现与残余风险", ["编号", "事项", "状态", "当前影响", "现有控制/证据", "缺口"], [
    ("R-01", "O1 实时校正、O3 集合预报", "未实现", "不能滚动同化，也不能给出概率/集合预报", "初态人工校正仅限 queued；单模型确定性运行；6.6 明示", "无同化算法、集合成员生成或概率产品"),
    ("R-02", "O2 超警自动判别与预警", "已实现（模拟流量阈值）", "仅覆盖模拟流量峰值，不能覆盖真实遥测、水位/多指标与外部联动", "预报成功同事务按 YAML 阈值判别并写 flood_warnings 与 flood_warning outbox；inspector 可确认并留审计；监控页提供超警预警面板与投递健康（面板已补拍，见图 6-11）；企业微信群机器人已验证质控 P1 送达，超警文案由测试覆盖", "无真实遥测、水位/多指标判别、短信/邮件/水情平台联动与外部回执闭环；flood_warning 尚无真实群送达记录"),
    ("R-03", "整点数据自动入库 10 min", "未实现", "依赖人工 CSV 导入或可选收件目录，无自动采集 SLA", "导入可秒级完成；规则/校验完整", "无整点调度采集与 10 min 入库实测"),
    ("R-04", "可用率 ≥99.9%、容量", "移出验收范围", "单机进程故障即中断；无故障转移", "health、WAL、备份恢复与演练；不作 99.9% 可用率验收", "无长稳/容量/故障演练数据；报告不宣称生产 SLA"),
    ("R-05", "审计留痕 ≥5 年", "移出验收范围", "审计链无 TTL，但无强制保留期与冻结基线合规", "追加写、哈希链、不可改删触发器、可备份", "无保留期策略、冻结基线清理与恢复演练"),
    ("R-06", "质控规则覆盖与告警分级", "已实现（配置化）", "六类规则（含范围/跳变）已接入导入路径；种子资料触发 5 条 P1，范围/跳变由专项样本与测试覆盖", "rules.yaml 配置阈值/哨兵/严重级并启动校验；test_day30_increments 8 项覆盖规则判定与非法配置", "仅小样本验证；告警分级以 P1 为主，未做大规模真实资料质量评估"),
    ("R-07", "通知重试与 webhook", "有界性缺失", "失败按固定间隔无限重试；webhook 仅入口", "本地 JSONL/可选 webhook；失败可见、不回滚业务", "无 DLQ、最大次数/退避上限与人工重放界面"),
    ("R-08", "模型服务高可用", "未实现", "模型进程忙碌/失败时任务只能等待或重试", "应用侧超时、有界重试、显式 failed", "无模型多副本、跨进程迁移或积压治理"),
    ("R-09", "远端托管 CI", "已通过", "verify 与 container-build-and-http 双作业均 success", "GitHub Actions 托管流水线；封版标签 m4-final 指向通过验证的提交", "流水线覆盖范围以工作流定义为准"),
    ("R-10", "单流域与小样本", "范围限制", "SQLite 单库、4 个事件、CSV 小文件；无多租户", "单流域建模、按事件导入", "无多流域/多租户/大文件压测"),
    ("R-11", "会话与秘密管理", "有基础控制", "默认口令/令牌若未替换存在部署风险", "PBKDF2 210000、30 min 会话、会话令牌摘要存储、前端 Bearer 令牌（sessionStorage）、启动校验", "无多因素认证、口令轮换与集中秘密管理"),
    ("R-12", "页面覆盖", "证据缺口", "登录表单、起报顶部列表与误差导出示例仍无独立截图", "6.4 用真实截图/裁切及下载文件摘录补证；O2 监控页超警预警面板已补拍（图 6-11），判别/确认/通知仍由 API、服务测试与 outbox 日志验证", "未提供独立登录页/起报列表页截图与导出示例文件截图"),
  ], [0.7, 2.6, 1.5, 3.3, 4.0, 3.7], font_size=6.9)
  H2("s77", "7.7 未覆盖风险与运行命令")
  P(doc, "表 7-7 给出主要未覆盖风险、运行命令与判定标准。命令均在仓库根目录执行；PowerShell 下先设置 PYTHONUTF8=1 与 PYTHONPATH，长日志写 report/build/。UI 脚本会自行启动短生命周期本地服务并监听随机/私有端口，不属于长期服务；结束后自动清理，请不要在报告构建中自动运行。")
  T(doc, "表 7-7 运行命令与判定", ["风险/检查", "运行命令", "判定标准", "备注"], [
    ("单元/集成测试回归", "$env:PYTHONUTF8='1'; $env:PYTHONPATH=\"$PWD/src;$PWD/_probe/pylibs\"; python -X utf8 -m pytest tests", "109 passed、60 subtests、0 failed/skipped；EXIT=0", "约 75 s；日志 report/build/v41-pytest.log"),
    ("覆盖率门禁", "$env:PYTHONPATH=\"$PWD/src;$PWD/_probe/pylibs\"; python -m coverage run --branch --source=src -m pytest tests; python -m coverage report -m --fail-under=80", "TOTAL ≥80%（交付版本 86%）；EXIT=0", "日志 report/build/v41-coverage.log"),
    ("契约结构", "python -X utf8 tools/validate_contract.py", "operations=44、app_writes=18、schemas=88、refs=365；OK 行结束", "不修改 openapi.yaml"),
    ("O2 超警预警专项", "$env:PYTHONPATH=\"$PWD/src;$PWD/_probe/pylibs\"; python -X utf8 -m pytest tests/test_o2_warning.py", "6 passed；EXIT=0", "日志 report/build/v41-o2.log"),
    ("四场冻结回归", "python -X utf8 tests/regression.py --json report/build/v41-regression.json", "4/4；指标与冻结基线门限一致", "pytest 内 test_real_four_event_regression 也会执行"),
    ("UC3 无头 Edge", "node scripts/ui_smoke_uc3_review.mjs", "UI_E2E_OK checks=23 screenshots=1；无控制台/资源错误", "写入 _evidence/forecast-review；需已安装 Edge"),
    ("基础工作台回归", "node scripts/ui_smoke_day28.mjs", "UI_E2E_OK checks=42 screenshots=9", "写入 _evidence/forecast-review/regression-ui"),
    ("报告构建与核验", "python -X utf8 tools/build_report_v4.py；python -X utf8 tools/check_report_v4.py", "生成 DOCX+PDF；核验日志无 FAIL，退出码 0", "先构建后核验；PDF 字体/目录检查见核验日志"),
  ], [2.5, 6.5, 4.0, 3.0], font_size=7.0)
  P(doc, "未覆盖风险还包括：没有针对浏览器兼容性（仅 Edge 无头）的矩阵测试，没有无障碍与国际化验收，没有第三方渗透测试，没有真实水文遥测数据接入，没有 40 时段以外长序列的压力测试；webhook 接收端不在仓库内，无法验证外部系统消费与回执。这些均属验证范围边界。")
  N(doc, "证据索引：report/build/v41-pytest.log、v41-coverage.log、v41-o2.log、v41-contract.log、v41-ruff.log、v41-docs.log、v41-regression.json；界面证据位于 _evidence/forecast-review/ui-e2e.json、_evidence/forecast-review/regression-ui/ui-e2e.json、_evidence/r6-browser-controls/ui-e2e.json；通知送达时延位于 _evidence/r8-wecom-latency/result.json；本机负载读数位于 _evidence/r9-nfr/load-result.json。远端 CI 与交付记录见附录 F。")


def chapter8(doc):
  H1("ch8", "第8章 课程要求对照")
  P(doc, "本章把课程要求、报告章节、功能需求与可验证证据放在一张对照表中。课程要求只取课件原义；项目扩展与裁剪在“结论”列明确标出，避免把“做了类似的工程功能”写成“完成了选做”。")
  H2("s81", "8.1 课程要求总览")
  T(doc, "表 8-1 课程要求与本报告对照", ["课程要求", "出处/原义", "本报告对应", "证据", "结论"], [
    ("五项用例 UC1–UC5", "课件 p11：制作洪水预报、签发预报产品、历史场次复盘、管理模型与参数、数据质量巡检", "4.2 用例模型、4.4、7.5", "图 4-1；表 7-5", "五项均有实现与证据；边界见 6.6"),
    ("六类非功能需求", "课件 p14：性能、时效、可用、安全、审计、可维护", "4.6 表 4-6、4.9 追踪矩阵、8.5", "NFR-01–13；表 7-3", "关键类有控制；可用率/保留期等待实测裁剪"),
    ("必做 M1–M5", "课件 p44：数据入库与质控、预报流水线、结果管理、方案管理、留痕", "4.3、8.2", "表 8-2；表 7-1", "M1–M5 全部实现；M3 分期承载"),
    ("选做 O1–O4", "课件 p44：O1、O2、O3、O4；其中 O4 为 Web 界面（基础工作台）", "4.3、8.3", "表 8-3；图 6-1–6-11", "O2 已实现（模拟流量阈值）；O4 已实现；O1/O3 未实现"),
    ("统一编号报告", "本版提纲与编号冲突清单", "报告说明、全文", "附录 F；核验脚本", "UC/FR/NFR/M/O/E 分列；无旧编号混用"),
    ("可复现与证据", "课程总结与工程复核要求", "第 7 章、附录 C", "v41-*.log；截图；备份演练", "本地可复现；远端 CI 双作业通过"),
  ], [1.9, 4.8, 2.6, 3.3, 3.4], font_size=7.4)
  H2("s82", "8.2 必做M1–M5")
  P(doc, "M1–M5 只表示课件 p44 的五项必做功能，不表示里程碑。四周里程碑在本报告中统一称“里程碑 1–4”。")
  T(doc, "表 8-2 必做功能对照", ["必做", "课件要求", "对应 FR", "实现与证据", "结论"], [
    ("M1", "数据入库与质控", "FR-05–FR-08", "CSV 导入/校验/幂等；隔离批次；六类规则（含范围/跳变）告警；inspector 确认；图 6-8；表 7-1", "已实现"),
    ("M2", "预报流水线", "FR-13–FR-19", "活动方案起报 202、worker 真 HTTP 调模型、快照/状态机/有界重试；调度游标；图 5-8/5-6", "已实现；无 O1/O3"),
    ("M3", "结果管理", "FR-17、FR-21–FR-28", "过程线/指标/末状态只读；对比、两类 CSV；产品签发/更正/只读；图 6-4–6-7", "已实现"),
    ("M4", "方案管理", "FR-09–FR-12", "运行期参数集版本登记/校验；灰度、晋升、回滚与版本冻结；方案草稿/修订/激活/停用/回滚/受控删除；图 6-2", "已实现（不热改模型内核）"),
    ("M5", "留痕", "FR-04、FR-29、FR-31", "同事务审计哈希链、幂等键、不可变触发器、请求 ID、通知 outbox；图 6-10", "已实现；五年保留期移出验收范围"),
  ], [0.8, 2.1, 2.2, 7.2, 3.5], font_size=7.6)
  H2("s83", "8.3 选做O1–O4")
  P(doc, "O1 实时校正与 O3 集合预报未实现；O2 已基于模拟流量与 YAML 阈值实现超警自动判别、不可变预警记录、确认与消息通知（预报成功同事务触发，监控页含超警预警面板（图 6-11），不含真实遥测或外部应急联动）；O4 四角色工作台已交付并通过无头 Edge 回归。O1/O3 未实现不等于 UC1 未实现，UC1 的制作预报采用确定性单模型。")
  T(doc, "表 8-3 选做功能对照", ["选做", "课件原义（原文名称）", "裁剪/实现", "对应 FR", "结论"], [
    ("O1", "实时校正", "未实现。仅有 queued 预报的人工初态校正，不等同于实时滚动校正或同化", "无（FR-20 为人工校正）", "未实现"),
    ("O2", "预警推送：超警自动判别 + 消息通知", "预报成功同事务按 configs/warning/thresholds.yaml 判别模拟流量峰值：warning 500 m3/s、guarantee 900 m3/s（均 P1），写入不可删除 flood_warnings 并追加 flood_warning outbox；GET /api/v1/warnings 列表与 inspector 确认；本地 JSONL + 可选 webhook/企业微信群机器人", "FR-31；tests/test_o2_warning.py；6.2.9", "已实现（模拟流量阈值）"),
    ("O3", "集合预报", "未实现。单模型单次确定性运行；集合预报情景 CSV 仅静态资料，不进入运行路径", "无", "未实现"),
    ("O4", "Web 界面（基础工作台）", "四角色登录与工作台、方案、起报/回放、详情、对比/导出、产品、告警、监控、审计", "FR-01–FR-32 的界面承载；表 5-7", "已实现"),
  ], [0.8, 3.8, 5.5, 2.9, 2.8], font_size=7.5)
  H2("s84", "8.4 课程用例UC1–UC5")
  T(doc, "表 8-4 课程用例与需求/测试映射", ["UC", "参与者", "对应 FR", "SRS 详述", "验收证据", "结论"], [
    ("UC1 制作洪水预报", "forecaster", "FR-13–FR-17；FR-22", "第 4.2 节 UC1", "表 7-5；图 6-3/6-4/6-6", "通过"),
    ("UC2 签发预报产品", "chief", "FR-25–FR-28；FR-22", "第 4.2 节 UC2", "表 7-5；图 6-7", "通过"),
    ("UC3 历史场次复盘", "forecaster（四角色只读）", "FR-14、FR-21–FR-24", "第 4.2 节 UC3", "test_uc3_review；图 6-5/6-6", "通过"),
    ("UC4 管理模型与参数", "admin", "FR-09–FR-12", "第 4.2 节 UC4", "表 7-5；图 6-2", "通过"),
    ("UC5 数据质量巡检", "系统自动；inspector 确认", "FR-05–FR-08", "第 4.2 节 UC5", "表 7-5；图 6-8", "通过"),
  ], [2.7, 2.2, 2.8, 2.5, 3.6, 1.2], font_size=7.4)
  H2("s85", "8.5 非功能与工程要求")
  T(doc, "表 8-5 非功能需求课程对照", ["类别（课件 p14）", "要求", "对应 NFR", "实测/裁剪", "结论"], [
    ("性能", "单次预报 ≤5 min；交互不被长计算阻塞", "NFR-01、NFR-02", "40 时段本机全链路 126–139 ms；202 异步受理", "局部实测通过；无大样本容量"),
    ("时效", "整点数据 10 min 内入库", "NFR-03、NFR-04", "CSV 导入秒级；无整点自动采集；UI 1 s 轮询；调度游标实测", "裁剪/未验证"),
    ("可用", "可用率 ≥99.9%", "NFR-05、NFR-06", "单机；health、WAL、备份恢复；无长稳/故障转移", "移出验收范围"),
    ("安全", "认证、授权、隔离、输入校验", "NFR-07–NFR-09", "RBAC、PBKDF2 210000、会话 30 min、参数化 SQL、模型内部令牌", "控制已实现；无渗透/多因素"),
    ("审计", "留痕 ≥5 年", "NFR-10、NFR-11", "哈希链、触发器、同事务审计；无 TTL/保留期强制", "可追溯；保留期移出验收范围"),
    ("可维护", "改配置不改代码、结构清晰可测", "NFR-12、NFR-13", "YAML 参数/规则/模型版本；33 个环境变量；参数集版本可运行期登记并灰度生效；109 测试、86% 覆盖率", "已实现；模型内核/部分规则仍非热更新"),
  ], [1.8, 3.4, 1.6, 5.9, 3.3], font_size=7.4)
  H2("s86", "8.6 知识点与能力映射")
  T(doc, "表 8-6 知识点—工程实践—证据", ["知识点/能力", "在本项目中的体现", "证据"], [
    ("新安江模型与水文计算", "三水源产汇流、16 参数、四场率定/检验、水量平衡与指标", "第 2 章；tests/test_engine.py、test_water_balance.py、test_golden.py"),
    ("需求与用例建模", "UC1–UC5 原义、FR-01–FR-32、NFR 六类、追踪矩阵、DFD 0/1 层", "第 4 章"),
    ("软件架构与事务设计", "五层模块化单体 + 独立模型服务；SQLite WAL、显式 IMMEDIATE 事务、不可变触发器", "第 5 章；ADR-01–08"),
    ("API 契约与安全", "OpenAPI 3.1、Pydantic、RBAC、幂等键、内部令牌、错误映射", "表 5-7；第 7.3；openapi.yaml"),
    ("数据库治理", "27 表、28 触发器、审计哈希链、方案墓碑、只读参数集", "5.3、5.6；storage.py；tests/test_day27.py、tests/test_day29.py"),
    ("异步任务与可靠性", "queued/running 状态机、持久重试、调度游标、outbox 重试边界", "5.7、5.8.4/5.8.5；图 5-8；tests/test_day28.py、tests/test_day29.py"),
    ("测试与证据工程", "分层测试、黄金回归门禁、契约校验、无头 Edge、日志落盘、报告核验", "第 7 章；图 6-1–6-11；附录 C"),
    ("DevOps 与运维", "Compose、环境变量、健康检查、JSONL 日志、备份/恢复演练", "5.2、5.10、6.5；附录 B"),
    ("沟通与边界表达", "编号统一、旧编号废弃、未实现显式化、证据快照与偏差清单", "报告说明；6.6；7.6；9.2"),
  ], [3.6, 7.4, 4.5], font_size=7.8)
  H2("s87", "8.7 交付物清单")
  T(doc, "表 8-7 交付物与状态", ["交付物", "位置", "状态/说明", "复核入口"], [
    ("系统源码（模型内核+应用）", "src/xaj/、src/qinghe/", "已实现；当前交付版本", "README；附录 B"),
    ("Web 工作台", "web/index.html 及静态资产", "四角色基础工作台；无前端框架依赖", "6.4；node scripts/ui_smoke_*.mjs"),
    ("OpenAPI 契约", "openapi.yaml（3.1，info 0.2.0）", "44 操作/88 schemas/365 refs；validate_contract 通过", "附录 A；表 5-7"),
    ("自动化测试", "tests/", "109 tests、60 subtests，86% 分支覆盖率", "第 7 章；附录 C"),
    ("黄金数据/参数/规则", "data/golden/、configs/params/、configs/qc/", "冻结；运行期只读登记", "附录 D；第 2 章"),
    ("部署资产", "Dockerfile、compose.yaml、scripts/", "静态测试通过；容器运行属冻结基线证据", "附录 B；test_deploy_assets"),
    ("报告 DOCX/PDF", "report/青河流域洪水预报系统（二期）总结报告_v4.2.docx/.pdf", "由 tools/build_report_v4.py 生成", "tools/check_report_v4.py；report/build/v42-report-check.log"),
    ("证据日志与截图", "report/build/v41-*.log、_evidence/forecast-review/、_evidence/r6-browser-controls/、_evidence/r8-wecom-latency/、_evidence/r9-nfr/", "交付版本实测记录与界面截图", "附录 C"),
    ("项目文档", "README.md、docs/", "交付说明、需求、架构、测试、运行手册与交接记录", "本报告第 4–6 章；附录 B"),
  ], [2.8, 4.8, 4.9, 3.0], font_size=7.5)


def chapter9(doc):
  H1("ch9", "第9章 总结与展望")
  P(doc, "二期将一期的数值模型推进为可运行、可追溯、可复核的业务系统，在单机课程范围内实现了课程五项用例的主流程、必做 M1–M5 与 Web 基础工作台 O4。v4.2 将需求、交付结果、验证证据与能力边界统一在同一套编号和证据链中。")
  H2("s91", "9.1 主要成果")
  BL(doc,
    "业务闭环：从 CSV 资料、质控告警、冻结输入快照、方案版本、queued 异步计算、有界重试，到 chief 复核签发、不可变产品、更正链与 only-read 复盘，形成可审计的完整路径。",
    "可追溯约束：输入快照 content_sha256、方案修订、产品 content_sha256 与线性 supersedes 链、同事务审计哈希链、幂等键与不可变触发器共同保证“谁在何时基于何版本做了什么”。",
    "课程 UC3：只读对比与误差分析 CSV 支撑历史复盘，5 项专项测试覆盖边界条件与只读性；无头 Edge 23 项检查验证页面与下载行为一致。",
    "工程化交付：109 个测试/60 subtests、86% 分支覆盖率、契约 44 操作/18 写操作/88 schemas/365 refs、四场回归 4/4、Compose/健康检查/备份恢复/JSONL 日志；数字均有交付版本或冻结基线来源。",
    "O2 超警预警：基于模拟流量与 YAML 阈值的自动判别、不可变预警记录、inspector 确认与 outbox 通知（四类业务事件）；6 项专项测试通过，全量 109 tests / 60 subtests。",
    "治理与表达：统一 UC/FR/NFR/M/O/E 编号，废弃旧 SRS UC1–UC8；将 O1/O3 未实现、O2 的模拟流量单指标/无外部联动边界、可用率/保留期/整点入库未验证在正文中明确列出。")
  H2("s92", "9.2 不足与未实现")
  P(doc, "课程选做中 O1 实时校正、O3 集合预报未实现；O2 已实现基于模拟流量与 YAML 阈值的超警自动判别、不可变预警记录、inspector 确认与消息通知（含企业微信群机器人质控 P1 真实送达，超警文案由测试覆盖），但不覆盖真实遥测、水位/多指标、短信/邮件/水情平台联动、外部应急回执；监控页超警预警面板已由真实界面截图取证（图 6-11）。整点数据 10 min 内自动入库未实现，99.9% 可用率与五年审计保留期移出验收范围。模型内核上传/热加载、模型自动训练发布、消息队列/微服务网关、真实遥测驱动的多指标预警与外部应急联动、企业微信以外的渠道闭环、DLQ 与人工重放、容量与长稳测试、多流域多租户均不存在；已实现的是参数集版本登记、灰度、晋升/回滚、预报冻结以及模拟流量阈值超警判别与通知，不宣称未做的能力。")
  P(doc, "工程层面仍有具体债务：模型服务单实例、通知失败无限重试、webhook 无接收端闭环、浏览器仅 Edge 无头覆盖、截图未单独覆盖登录页/起报列表页/导出文件示例；O2 目前仅模拟流量单指标/最高层级单条预警，尚无超警事件真实群送达记录与外部回执；预警面板已截图取证（图 6-11），但仅覆盖单场次/单条预警路径。它们分别限制可靠性、运维闭环、页面证据与独立复现能力，不能以“本地通过”替代。")
  H2("s93", "9.3 后续路线")
  P(doc, "近期：补登录页与起报列表的独立截图、保留导出文件样本；为通知增加最大重试次数/退避上限与死信查看，提供受控人工重放；为 webhook 建立接收端契约测试。")
  P(doc, "中期（生产化前）：接入真实遥测采集与数据时效监控，将 10 min 入库与 99.9% 可用率转为可测 SLO；补充模型服务多实例/队列治理与容量压测；为审计配置保留期、冻结基线与恢复演练；补充渗透测试、口令/秘密轮换、多因素认证与浏览器兼容矩阵。")
  P(doc, "长期（选做与业务扩展）：在数据同化与滚动校正算法、外部预警联动与渠道回执、多指标阈值规则、集合成员与概率预报上分别立项，沿用本期“先契约、再实现、后证据”的路径，避免把未经验证的能力写入交付承诺。")
  K(doc, "结语", [
    "本期最重要的工程结论是：可追溯性必须由数据约束与事务保证，而不是依赖页面提示或人工记忆。",
    "报告遵循的结论口径是：统一编号、证据分层、边界清晰，所有结论以可复核证据为准。",
  ])


def references(doc):
  H1("refs", "参考文献")
  items = [
    "[1] 赵人俊. 流域水文模拟——新安江模型与陕北模型[M]. 北京: 水利电力出版社, 1984.",
    "[2] 青河流域洪水预报系统（二期）课程组. 课程要求与实验指导：用例 p11、非功能 p14、必做/选做 p44[Z]. 2026. 内部课程资料.",
    "[3] 青河流域洪水预报系统（二期）项目组. 需求规格说明书 docs/SRS.md：现行编号 UC1–UC5、FR-01–FR-28、NFR-01–NFR-06；报告对照编号见附录 F.6[Z]. 2026-12-31 工作树.",
    "[4] 青河流域洪水预报系统（二期）项目组. 测试报告 docs/测试报告.md 与冻结基线 data/golden/baseline.json[Z]. 2026-12-31 工作树.",
    "[5] OpenAPI Initiative. OpenAPI Specification Version 3.1.0[EB/OL]. https://spec.openapis.org/oas/v3.1.0.",
    "[6] SQLite Consortium. SQLite Documentation: Write-Ahead Logging, Foreign Key Support, CREATE TRIGGER[EB/OL]. https://www.sqlite.org/docs.html.",
    "[7] FastAPI. FastAPI Documentation: Dependencies, Security, TestClient[EB/OL]. https://fastapi.tiangolo.com/.",
    "[8] Python Packaging Authority. pytest Documentation: Subtests and Coverage Integration[EB/OL]. https://docs.pytest.org/.",
    "[9] Microsoft. Microsoft Edge WebDriver / Headless mode Documentation[EB/OL]. https://learn.microsoft.com/microsoft-edge/webdriver-chromium/.",
    "[10] 青河流域洪水预报系统（二期）项目组. 一期率定冻结基线：data/golden/phase1/calibration_result.json、configs/params/qinghe/calib-2023A.yaml[Z]. 2026.",
    "[11] RFC 9110. HTTP Semantics[S]. IETF, 2022. https://www.rfc-editor.org/rfc/rfc9110.",
    "[12] 青河流域洪水预报系统（二期）项目组. 报告 v4.2 数据事实与编号对照清单[Z]. 内部编写资料, 2026-12-31.",
  ]
  for it in items:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.32
    add_run(p, it, size=9.5, color=INK)


def appendixB(doc):
  H1("appB", "附录 A OpenAPI 44个操作与角色矩阵")
  P(doc, "本附录由构建脚本读取仓库 openapi.yaml 动态生成，确保与当前契约逐项一致。列“角色”等价于 operation 的 x-required-roles；“公开”表示空数组（健康检查/登录）；“内部令牌”表示模型服务操作（不属于应用操作/写操作）。业务写列按 validate_contract.py 口径：POST 或 DELETE 且排除 login 与模型服务操作，恰为 18 个。契约 info.version 为 0.2.0，共 39 条路径、44 个 operation、88 个 schema、365 处 $ref。")
  try:
    import yaml # type: ignore
  except Exception:
    sys.path.insert(0, str(REPORT.parent / "_probe" / "pylibs"))
    import yaml # type: ignore
  contract_path = REPORT.parent / "openapi.yaml"
  spec = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
  http = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
  rows = []
  app_writes = 0
  roles_all = {"forecaster", "chief", "admin", "inspector"}
  for path, item in spec.get("paths", {}).items():
    for method, op in item.items():
      if method not in http or not isinstance(op, dict):
        continue
      oid = op.get("operationId", "")
      roles = op.get("x-required-roles") or []
      if not roles:
        role_txt = "公开"
      elif set(roles) == roles_all:
        role_txt = "四角色"
      elif path.startswith("/api/v1/models/"):
        role_txt = "内部令牌"
      else:
        role_txt = "/".join(roles)
      is_write = method.upper() in {"POST", "DELETE"} and oid != "login" and not path.startswith("/api/v1/models/")
      if is_write:
        app_writes += 1
      rows.append((str(len(rows) + 1), f"{method.upper()} {path}", oid, role_txt,
             "是" if is_write else ("否（模型）" if path.startswith("/api/v1/models/") else "否")))
  if len(rows) != 44 or app_writes != 18:
    raise RuntimeError(f"OpenAPI drift: operations={len(rows)} app_writes={app_writes}; expected 44/18")
  T(doc, "表 A-1 OpenAPI 操作、角色与业务写标记", ["#", "方法与路径", "operationId", "允许角色", "业务写"], rows,
   [0.55, 5.1, 4.05, 4.05, 1.45], font_size=6.7)
  N(doc, "生成口径：openapi.yaml；操作计数 44、app_writes 18。schemas=88、refs=365 由 tools/validate_contract.py 输出，写入 7.3。本表不把 27 张表/28 个触发器与 app_writes 混用。")
  H3(doc, "A.1 契约关键约定摘要")
  BL(doc,
    "认证：应用操作使用 bearerAuth 会话令牌（前端以 Bearer 头携带，令牌摘要存库）；模型服务 /api/v1/models/xaj/run 与 /jobs/{job_id} 使用 X-Internal-Token 与内部 job_id，不返回给浏览器。",
    "幂等：业务写接口要求 Idempotency-Key；相同 actor+key+payload 返回首次结果，相同 key 不同 payload 返回 409 IDEMPOTENCY_KEY_REUSED。",
    "错误：统一 ErrorEnvelope；至少覆盖 400/401/403/404/409/422/500 的明确语义。",
    "只读复盘：compare 与 error-analysis 不在 18 个 app_writes 内，不写业务表、不产生新产品、不追加审计。",
    "边界：契约只描述当前实现；运行期参数集版本登记/灰度已纳入实现，O2 基于模拟流量的超警判别、预警列表与 inspector 确认已纳入契约；没有集合预报、真实遥测多指标预警、外部应急联动、模型内核上传/热加载、DLQ/人工重放、产品撤回/作废接口。")


def appendixC(doc):
  H1("appC", "附录 B 运行手册摘要")
  P(doc, "本附录面向本地复核与课程演示。更完整的安装/部署说明以 README 与 docs/ 为准；两者由文档负责人维护，若有差异以当前实现与 Compose 文件为准。运行手册不承诺生产高可用。")
  H3(doc, "B.1 前置与依赖")
  BL(doc,
    "Python 3.14.8（本机实测）、Node 20+（用于 UI 脚本）、Microsoft Edge 159+（无头实测）、Docker Desktop/Compose（可选容器运行，冻结基线验证）。",
    "Python 依赖从 requirements.txt 安装；python-docx、pypdf、PyYAML、coverage（在 _probe/pylibs）与测试依赖按本机环境准备；UI 脚本使用仓库内 Node 依赖。",
    "黄金资料固定为 4 个事件；参数集 fixed YAML；运行不读取仓库外路径。")
  H3(doc, "B.2 本地启动（PowerShell）")
  for line in [
    "python -m pip install -r requirements.txt",
    "$env:PYTHONUTF8='1'",
    "$env:PYTHONPATH='src'",
    "$env:QINGHE_INTERNAL_TOKEN='<random-internal-token>'",
    "$env:QINGHE_MODEL_URL='http://127.0.0.1:8001'",
    "$env:QINGHE_BOOTSTRAP_PASSWORD='<non-default-password>'",
    "python -X utf8 -m qinghe.model_service",
    "python -X utf8 -m qinghe.api",
  ]:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.5)
    p.paragraph_format.space_after = Pt(2)
    add_run(p, line, size=8.8, color=DEEP)
  P(doc, "两进程分别监听 127.0.0.1:8001 与 127.0.0.1:8000；浏览器访问 http://127.0.0.1:8000/ui/。应用与模型使用独立数据库/目录，不共享连接。启动时校验默认口令/内部令牌等安全项，未替换时应按启动日志处理，不应绕过。")
  H3(doc, "B.3 健康检查、日志与监控")
  BL(doc,
    "GET /health 返回 database、param_registry、model_service 三项依赖检查，并附 notification_delivery、runtime、http_requests 状态；任一检查非 ok 时整体为 degraded，页面/脚本应显式处理。",
    "应用与模型的请求日志为 <QINGHE_LOG_DIR>/access.jsonl 与 model-calls.jsonl（默认 <业务库目录>/logs），每行 JSON，带 request_id/耗时/状态；不写敏感信息。",
    "运行监控：GET /api/v1/monitoring/daily 按 Asia/Shanghai 自然日统计；无样本返回空值；通知投递健康读取 /health 的 notification_delivery（pending/delivered/failed 与最早未送达时间），页面同时展示日监控与通知健康。",
    "通知本地渠道写 <业务库目录>/notifications.jsonl；设置 QINGHE_NOTIFICATION_WEBHOOK_URL 或 QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL 后并行投递；覆盖 product_issued、qc_alert、forecast_failed、flood_warning 四类事件；失败按 QINGHE_NOTIFICATION_RETRY_SECONDS 固定间隔重试，无最大次数上限、无 DLQ/人工重放。O2 超警阈值位于 configs/warning/thresholds.yaml，可由 QINGHE_WARNING_THRESHOLDS_PATH 覆盖，判别在预报成功事务内完成。")
  H3(doc, "B.4 备份、恢复与审计核验")
  BL(doc,
    "备份/恢复演练脚本：scripts/backup_restore_drill.py；审计链校验为 governance.verify_audit_chain(conn)，脚本与测试均可调用。具体命令以脚本 --help 与 README 为准。",
    "备份前记录业务库路径；恢复在隔离目录执行后以只读方式核对 audit_logs 链、products content_sha256 与方案修订。SQLite WAL 下备份应使用在线备份 API/停写窗口，不能简单复制未合并的 -wal。",
    "审计链只追加，任何直接 UPDATE/DELETE 都会被触发器或哈希校验发现；发现断链应停止写入并保全现场，不以重建链掩盖。")
  H3(doc, "B.5 Compose 运行")
  BL(doc,
    "docker compose up -d --build；compose 定义应用与模型服务、宿主端口映射与独立卷；容器内应用监听 8000/模型 8001。",
    "宿主端口由 QINGHE_HTTP_PORT 等控制，默认仅绑定本机；若开放到外部需自行承担 TLS、访问控制与网络边界责任。",
    "容器化证据包括冻结环境验证与 GitHub Actions 的 container-build-and-http 作业通过；交付版本本地数字来自真实工具链，本地 Docker 未重新启动。")
  H3(doc, "B.6 测试与证据运行")
  for line in [
    "$env:PYTHONPATH=\"$PWD/src;$PWD/_probe/pylibs\"; python -X utf8 -m pytest tests",
    "$env:PYTHONPATH=\"$PWD/src;$PWD/_probe/pylibs\"; python -X utf8 -m pytest tests/test_o2_warning.py",
    "$env:PYTHONPATH=\"$PWD/src;$PWD/_probe/pylibs\"; python -m coverage run --branch --source=src -m pytest tests",
    "$env:PYTHONPATH=\"$PWD/src;$PWD/_probe/pylibs\"; python -m coverage report -m --fail-under=80",
    "python -X utf8 tools/validate_contract.py",
    "python -X utf8 tests/regression.py --json report/build/v41-regression.json",
    "node scripts/ui_smoke_uc3_review.mjs",
    "node scripts/ui_smoke_day28.mjs",
  ]:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.5)
    p.paragraph_format.space_after = Pt(2)
    add_run(p, line, size=8.3, color=DEEP)
  P(doc, "UI 脚本自行拉起私有端口服务并写 _evidence/forecast-review，可覆盖输出目录；它们不是长期服务，也不应由报告构建自动触发。命令运行前确认没有被占用的端口/证据目录，运行后检查控制台错误、失败资源与截图数量。")
  H3(doc, "B.7 报告构建与停止服务")
  BL(doc,
    "报告：python -X utf8 tools/build_report_v4.py；核验：python -X utf8 tools/check_report_v4.py；构建日志在 report/build/v42-build.log，核验日志在 report/build/v42-report-check.log。",
    "构建脚本调用 LibreOffice（Windows 默认 C:\\Program Files\\LibreOffice\\program\\soffice.exe）转 PDF，并依据 PDF 书签回填目录页码；如 LibreOffice 不可用会显式失败，不伪称生成 PDF。",
    "停止本地服务：在对应终端 Ctrl+C；确认 8000/8001 端口释放。数据可用 --db/工作目录参数隔离；演示环境可删除临时工作目录，但保留 _evidence 与 report/build 证据。")


def appendixD(doc):
  H1("appD", "附录 C 测试用例与证据索引")
  P(doc, "本附录的路径均相对仓库根目录。验证证据快照时间为 2026-12-31（Asia/Shanghai）；无头 Edge 回归截图与真实送达界面专项证据保留 2026-12-30 时点，O2 预警面板补拍为 2026-12-31。一期冻结基线 data/golden/baseline.json 与一期图表仅作为一期对照，不参与当前结论。")
  H3(doc, "C.1 稳定日志与结果快照")
  T(doc, "表 C-1 验证证据文件与结果", ["文件", "命令/来源", "结果摘要", "用途"], [
    ("report/build/v41-pytest.log", "python -m pytest tests", "109 passed、60 subtests、0 failed/skipped；75.04 s；EXIT=0", "自动化测试主证据"),
    ("report/build/v41-coverage.log", "coverage run --branch --source=src -m pytest tests；coverage report -m --fail-under=80", "TOTAL 86%（4121 statements / 485 missed / 1130 branches / 229 partial）；EXIT=0", "覆盖率门禁证据"),
    ("report/build/v41-o2.log", "python -m pytest tests/test_o2_warning.py", "6 passed、EXIT=0", "O2 超警预警专项证据"),
    ("report/build/v41-contract.log", "python tools/validate_contract.py", "operations=44、app_writes=18、schemas=88、refs=365；OK；EXIT=0", "契约结构与 RBAC 证据"),
    ("report/build/v41-ruff.log", "python -m ruff check src tests tools scripts", "All checks passed!；EXIT=0", "静态代码质量门禁证据"),
    ("_evidence/forecast-review/ui-e2e.json", "node scripts/ui_smoke_uc3_review.mjs", "UI_E2E_OK checks=23 screenshots=1", "UC3 页面/下载证据"),
    ("_evidence/forecast-review/regression-ui/ui-e2e.json", "node scripts/ui_smoke_day28.mjs", "UI_E2E_OK checks=42 screenshots=9", "基础工作台回归证据"),
    ("_evidence/o2-warning-ui/ui-e2e.json", "node scripts/ui_smoke_o2_warning.mjs", "UI_E2E_OK checks=47 screenshots=11；含 event2 预警确认", "O2 超警预警面板与确认证据（图 6-11）"),
    ("_evidence/r6-browser-controls/ui-e2e.json", "node scripts/ui_smoke_r6.mjs", "控件专项 checks=24 screenshots=3", "调度、初态校正与受控删除控件证据"),
    ("report/build/v41-regression.json", "python -X utf8 tests/regression.py --json report/build/v41-regression.json", "4/4 满足门禁，最大 DC 降幅 1.48e-5", "四场数值回归"),
    ("report/build/v42-report-check.log", "python tools/check_report_v4.py", "由本报告核验生成；见文末核验摘要", "报告结构/数字/PDF 证据"),
  ], [3.5, 4.2, 5.4, 2.5], font_size=7.2)
  N(doc, "覆盖率命令需将 _probe/pylibs 加入 PYTHONPATH（本机全局 python 未安装 coverage）。v41-contract.log 由交付版本 validate_contract.py 运行捕获，未修改 openapi.yaml；契约数字以该日志为准。")
  H3(doc, "C.2 测试文件与需求覆盖")
  T(doc, "表 C-2 测试文件、数量与主要覆盖", ["测试文件", "收集数", "主要覆盖 FR/主题", "分层"], [
    ("tests/test_engine.py", "4", "模型算子/数值内核（NFR-13）", "数值内核"),
    ("tests/test_validator.py", "5", "FR-07、参数与输入校验", "数值内核"),
    ("tests/test_water_balance.py", "9", "水量平衡/守恒", "数值内核"),
    ("tests/test_golden.py", "5", "黄金四场/冻结参数", "数值内核"),
    ("tests/test_backend.py", "18", "FR-01–FR-04、FR-05–FR-08、FR-09–FR-17、FR-25–FR-29 主流程/RBAC", "后端"),
    ("tests/test_phase2.py", "6", "FR-11、FR-14、FR-18–FR-20、FR-27；更正/初态/调度", "后端"),
    ("tests/test_day27.py", "9", "FR-09–FR-12、FR-13–FR-17、FR-29；备份/恢复/治理", "后端"),
    ("tests/test_scheme_delete.py", "3", "FR-11、E-03；受控删除与墓碑", "后端"),
    ("tests/test_day28.py", "14", "FR-05–FR-08、FR-20、FR-25–FR-28、FR-30–FR-32；通知/监控", "后端"),
    ("tests/test_day29.py", "5", "FR-15、FR-16、FR-29–FR-32；重试/可观测", "后端"),
    ("tests/test_day30_increments.py", "8", "二期增量：企业微信通知、负载与 NFR 边界", "后端"),
    ("tests/test_r4_rollout.py", "4", "参数集版本登记、灰度、晋升/回滚、冻结", "后端"),
    ("tests/test_deploy_assets.py", "4", "Compose/Dockerfile/页面/脚本静态一致性", "部署"),
    ("tests/test_regression_gate.py", "4", "四场回归与指标门限", "数值门禁"),
    ("tests/test_uc3_review.py", "5", "FR-21–FR-24；课程 UC3", "专项"),
    ("tests/test_o2_warning.py", "6", "FR-31；O2 超警自动判别、确认与通知", "专项"),
    ("合计", "109", "60 subtests；86% 分支覆盖率", "—"),
  ], [4.6, 1.0, 7.4, 2.0], font_size=7.0)
  H3(doc, "C.3 截图与页面证据")
  T(doc, "表 C-3 当前版本截图与图题对应", ["源文件", "本报告图号", "内容", "来源"], [
    ("_evidence/forecast-review/regression-ui/ui-forecast-detail-top.png", "图 6-1（裁切）", "四角色工作台身份标识拼接", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-schemes.png", "图 6-2", "方案管理/激活回滚/删除入口（admin）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-replay-draft.png", "图 6-3", "起报与预报列表（forecaster；快照回放）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-forecast-detail.png", "图 6-4", "预报详情/指标/过程线/末状态（forecaster）", "交付版本回归"),
    ("_evidence/forecast-review/ui-forecast-compare.png", "图 6-5", "UC3 对比：指标差值/过程线/逐时段（forecaster）", "交付版本 UC3 实测"),
    ("_evidence/forecast-review/regression-ui/ui-forecast-detail-top.png + forecast-fc_fec613d7fe2642b7-error-analysis.csv", "图 6-6", "导出按钮裁切 + 真实误差分析 CSV 摘录", "交付版本 UC3 实测"),
    ("_evidence/forecast-review/regression-ui/ui-product-issued.png 与 ui-product-corrected.png", "图 6-7", "首次签发与更正签发（chief；不可变/链）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-alerts-acknowledged.png", "图 6-8", "质控告警确认（inspector）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-monitoring.png", "图 6-9", "运行监控与通知投递健康（admin）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-audit.png", "图 6-10", "审计链查询（admin）", "交付版本回归"),
  ], [6.2, 1.5, 5.9, 1.6], font_size=6.9)
  P(doc, "页面证据编排说明：登录表单页没有独立截图，图 6-1 从四张真实工作台截图裁切登录后身份标识；起报页没有独立全页图，图 6-3 使用含起报表单与记录列表的回放截图；误差分析下载文件没有独立文件示例图，图 6-6 由真实详情按钮裁切与无头 Edge 下载的误差 CSV 前 5 时段/指标汇总拼成，并完整标注文件名、字节数、编码与行数。")
  H3(doc, "C.4 冻结基线证据与交付版本边界")
  BL(doc,
    "冻结基线：一期本地 HTTP、容器化、备份恢复演练、早期回归 JSON 与截图，作为数值与部署历史的对照留存，不作为 v4.2 当前测试结果。",
    "当前交付：109 tests/60 subtests（含 O2 超警预警 6 项专项）、86% 分支覆盖率、契约 44/18/88/365、四场回归运行、UC3 与基础工作台两项无头 Edge 实测、真实模型端到端演示、浏览器控件 24 checks、企业微信真实送达约 0.4 秒、本机负载读数、报告构建与核验。",
    "不作结论：真实生产遥测、99.9% 可用率（已移出验收）、容量/长稳/渗透测试、企业微信以外的 webhook 接收端行为。")


def appendixE(doc):
  H1("appE", "附录 D 黄金数据、参数集与配置")
  P(doc, "本附录记录二期运行的冻结数据基线。黄金资料与参数集是只读输入，二期不再次率定、不改写；运行期只做 YAML 读取与 SHA-256 登记。")
  H3(doc, "D.1 四场黄金洪水")
  T(doc, "表 D-1 黄金场次与初始状态", ["场次", "用途", "时间窗（Asia/Shanghai）", "时段数", "面雨量合计/mm", "实测洪峰/(m³/s)", "洪峰时段序号", "初始 WU/WL/WD/S/QS/QI/QG"], [
    ("event1", "率定 1", "2023-06-22 00:00 → 2023-07-01 18:00", "40", "104.0", "274.1", "14", "20.0 / 1.8 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
    ("event2", "率定 2", "2023-07-16 00:00 → 2023-07-25 18:00", "40", "150.0", "853.1", "17", "20.0 / 24.3 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
    ("event3", "率定 3", "2023-08-04 00:00 → 2023-08-13 18:00", "40", "114.0", "690.5", "15", "20.0 / 39.0 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
    ("event4", "独立检验", "2023-08-27 00:00 → 2023-09-05 18:00", "40", "111.0", "403.0", "13", "20.0 / 13.2 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
  ], [1.0, 1.2, 3.9, 0.9, 1.3, 1.3, 1.0, 4.0], font_size=7.0)
  N(doc, "来源：data/golden/events_index.csv 与 data/golden/events/*.csv；流域面积 2000 km²、步长 6 h、缺测标记 -999.0；洪峰时段索引基准为 1。时间窗为资料的起止时间，按 40 个 6 h 时段读取。")
  H3(doc, "D.2 冻结参数集")
  T(doc, "表 D-2 16 个参数与两套冻结参数集", ["符号", "物理含义", "参数组", "calib-2023A（1.0.0）", "initial-v0（0.1.0，对照）"], [
    ("K", "蒸散发折算系数", "蒸散发", "0.754004", "0.75"),
    ("WUM", "上层蓄水容量（mm）", "产流", "20.047939", "15"),
    ("WLM", "下层蓄水容量（mm）", "产流", "58.477113", "70"),
    ("WDM", "深层蓄水容量（mm）", "产流", "26.170563", "25"),
    ("C", "深层蒸散发系数", "蒸散发", "0.118072", "0.2"),
    ("B", "蓄水容量曲线指数", "产流", "0.348544", "0.5"),
    ("IM", "不透水面积比例", "产流", "0.001167", "0.02"),
    ("SM", "自由水蓄水容量（mm）", "水源划分", "18.240064", "35"),
    ("EX", "自由水蓄水容量曲线指数", "水源划分", "1.812758", "1.5"),
    ("KI", "壤中流消退系数", "水源划分", "0.170969", "0.35"),
    ("KG", "地下水消退系数", "水源划分", "0.161254", "0.1"),
    ("CS", "地表水消退系数", "汇流", "0.626424", "0.55"),
    ("CI", "壤中流消退系数", "汇流", "0.556912", "0.5"),
    ("CG", "地下水消退系数", "汇流", "0.952260", "0.95"),
    ("KE", "马斯京根河段传播时间（h）", "河道汇流", "13.446909", "6"),
    ("X", "马斯京根楔蓄权重（0–0.5）", "河道汇流", "0.164837", "0.3"),
  ], [1.2, 5.8, 2.0, 3.3, 3.5], font_size=8.0)
  N(doc, "来源：configs/params/qinghe/calib-2023A.yaml（version 1.0.0，status frozen；来源 xaj-calibration 来源 commit 68c35e97fe20ecf6ba68ab5cb19d074038c61e74、best_params.csv SHA-256 9658d22c…；DE+Nelder–Mead，event1–3 率定、event4 检验）与 initial-v0.yaml（version 0.1.0，未率定初值，来源 data/golden/params_initial.csv）。两套参数集由启动时只读登记；起可经 /api/v1/param-sets 追加新版本并走灰度、晋升、回滚，既有记录仍不可改删。")
  H3(doc, "D.3 配置与规则文件")
  T(doc, "表 D-3 关键配置/数据文件", ["文件", "内容/关键值", "只读/运行期作用"], [
    ("configs/params/qinghe/calib-2023A.yaml", "version 1.0.0；16 参数；status frozen；率定来源/检验事件", "启动登记 param_sets；只读"),
    ("configs/params/qinghe/initial-v0.yaml", "version 0.1.0；16 参数；未率定对照", "启动登记；方案可选择；只读"),
    ("configs/qc/rules.yaml", "name qinghe-golden-qc；expected_interval_hours 6.0；missing_sentinels -999.0；10 个必需列；7 类规则码（含 range_violation/jump_violation）均可配置，导入路径均已接入", "质控导入只读规则；种子资料触发 5 条 P1，范围/跳变由专项样本覆盖"),
    ("configs/warning/thresholds.yaml", "name qinghe-flood-warning；station_code QH-OUTLET；metric flow_m3s；levels：warning 500 m3/s、guarantee 900 m3/s，均 P1", "O2 超警阈值；运行期只读；QINGHE_WARNING_THRESHOLDS_PATH 可覆盖"),
    ("data/golden/manifest.json", "name qinghe-phase2-golden；frozen_on 2026-12-25；timezone Asia/Shanghai；40 时段/6 h；面积 2000 km²；索引基准 1", "冻结资料元数据；运行只读"),
    ("data/golden/phase1/calibration_result.json", "率定结果（一期冻结基线）", "一期数值来源说明；不参与二期运行写"),
    ("data/golden/集合预报情景.csv", "静态教学情景", "不是 O3 实现；不进入运行路径"),
  ], [4.8, 7.2, 3.6], font_size=7.2)
  H3(doc, "D.4 关键运行配置（默认值）")
  T(doc, "表 D-4 影响行为的关键默认值", ["变量/配置", "默认", "说明"], [
    ("QINGHE_APP_DB_PATH（业务库）", "<仓库>/var/qinghe-app.sqlite3", "应用业务 SQLite；模型服务独立库 QINGHE_MODEL_DB_PATH"),
    ("QINGHE_PASSWORD_ITERATIONS", "210000", "PBKDF2-HMAC-SHA256 迭代次数；测试可调低，生产应评估强度"),
    ("QINGHE_SESSION_TTL_MINUTES", "30", "会话 30 min；过期/撤销后 401"),
    ("QINGHE_FORECAST_MAX_RETRIES", "2", "瞬态失败重试次数，总尝试 3 次（首次+2）；耗尽 failed"),
    ("QINGHE_FORECAST_RETRY_BACKOFF_SECONDS", "0.25", "有界重试退避基数"),
    ("QINGHE_FORECAST_JOB_TIMEOUT_SECONDS", "20.0", "单次模型调用总超时"),
    ("QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS", "5.0", "到期的轮询精度；不承诺秒级准点"),
    ("QINGHE_NOTIFICATION_RETRY_SECONDS", "30.0", "通知失败固定间隔重试；无最大次数上限"),
    ("QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS", "5.0", "outbox/收件箱 worker 轮询间隔"),
    ("QINGHE_QC_INBOX_DIR", "空（可选）", "可选 CSV 收件箱目录；不是整点自动入库调度"),
    ("QINGHE_WARNING_THRESHOLDS_PATH", "configs/warning/thresholds.yaml", "O2 超警阈值 YAML 路径；由 warnings.py 读取"),
    ("QINGHE_LOG_DIR", "<业务库目录>/logs", "access.jsonl、model-calls.jsonl"),
    ("QINGHE_BIND_HOST / QINGHE_PORT", "127.0.0.1 / 8000（app）或 8001（model）", "本地默认仅本机；Compose 内 0.0.0.0 映射"),
  ], [5.0, 4.2, 6.8], font_size=7.2)
  N(doc, "完整 33 个环境变量（Settings 27 项 + QINGHE_WARNING_THRESHOLDS_PATH 1 项 + 启动/服务 5 项）见正文表 6-2。默认值来源 src/qinghe/settings.py、compose.yaml、configs/warning/thresholds.yaml 与 README；测试可覆盖；生产使用前应逐项评估。")


def appendixF(doc):
  H1("appF", "附录 E 术语表")
  T(doc, "表 E-1 术语与边界", ["术语", "含义", "在本项目中的边界"], [
    ("新安江模型", "以蓄满产流与三水源划分（地表、壤中、地下）为核心的流域水文模型", "本项目使用一期冻结的确定性三水源内核；不再次率定"),
    ("三水源", "地表径流、壤中流、地下径流的划分与汇流", "由 KI/KG/CS/CI/CG 等参数控制"),
    ("16 参数", "K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X", "名称与顺序固定；无其他别名写入正文"),
    ("参数集版本", "以 YAML 保存并经 SHA-256 登记、经真实模型服务校验的参数集合版本", "已登记记录不可改删；可追加新版本并走灰度/晋升/回滚；不原地热改"),
    ("黄金资料", "一期冻结的四场洪水及初始状态、指标基线", "只读；四场回归用于门禁；不重新生成"),
    ("输入快照", "一次预报冻结的时段输入 payload 与 SHA-256", "冻结后不改；回放复用源快照"),
    ("方案/修订", "绑定模型版本、参数集、流域与调度方式的业务定义；每次激活/停用/回滚等生成修订", "有状态的是方案/修订，不是参数集"),
    ("预报任务", "一次异步计算实例（forecast），有 task_status 与 publish_status", "queued/running/succeeded/failed；draft/issued/returned"),
    ("发布状态", "预报的业务流转状态：草稿、已签发、已退回", "非成功预报不能签发；产品在签发时才创建"),
    ("产品", "chief 首次或更正签发的正式结果，含 content_json、content_sha256、supersedes_product_id", "不可改删、无撤回/作废；更正另立新链"),
    ("更正签发", "对已签发场次用另一条 succeeded 草稿再次签发，新产品指向旧产品", "线性 supersedes 链；不改旧记录"),
    ("幂等键", "Idempotency-Key，保证同 actor+key+payload 只生效一次", "冲突载荷 409；业务写接口要求"),
    ("审计哈希链", "audit_logs 每条含 prev_hash 与 entry_hash，按顺序串链", "同事务追加；不修改/删除；无强制五年保留期"),
    ("不可变触发器", "数据库触发器拒绝已冻结表上的 UPDATE/DELETE 或非法变更", "28 个触发器；不替代应用校验"),
    ("超警预警", "预报成功时按 YAML 阈值对模拟流量峰值自动判别并按最高层级写入 flood_warnings 的预警记录", "仅 flow_m3s 模拟资料、单站最高层级单条；inspector 确认；监控页有预警面板（图 6-11）；无真实遥测/外部联动"),
    ("outbox", "与业务写入同事务落表的待投递通知（notifications）", "异步投递；四类业务事件；本地 JSONL 必投、webhook 可选；无 DLQ/人工重放"),
    ("本地渠道/webhook", "notifications.jsonl 必有；可选 HTTP POST URL（含企业微信群机器人）", "已通过企业微信群机器人真实送达质控 P1 告警；超警 flood_warning 文案由测试覆盖，尚无真实群送达记录；短信/邮件等渠道与接收端回执闭环未做"),
    ("健康检查", "GET /health 的 database、param_registry、model_service 三项依赖检查及通知/运行态/指标状态", "不代表 99.9% 可用率或外部探活 SLA"),
    ("请求 ID", "每次 HTTP 请求的关联标识，写入响应与 JSONL 日志", "用于排障；日志不写敏感信息"),
    ("可观测性", "结构化日志、健康检查、日监控、通知健康与审计查询的组合", "无 Prometheus/OpenTelemetry 等完整平台"),
    ("汇总对比/误差分析", "两条成功预报的指标/逐点差值与 observed/sim 误差 CSV", "只读、不写表、不追加审计；课程 UC3 主线"),
    ("分支覆盖率", "control-flow 分支被测试执行的比例（coverage --branch）", "交付版本 86%、门禁 80%；不等于无缺陷或 UI 覆盖率"),
    ("subtests", "pytest 子测试计数（unittest subTest）", "60 个；不与测试函数数 109 相加或折算"),
    ("app_writes", "契约中业务 POST/DELETE 写操作计数", "交付版本 18；不是 27 张表或 28 个触发器"),
    ("UC/FR/NFR/M/O/E", "课程用例/功能需求/非功能需求/必做/选做/项目扩展编号", "UC 仅课件五项；旧 SRS UC1–UC8 废弃；M1–M5 不代表里程碑"),
    ("里程碑 1–4", "四周推进阶段（需求与契约、内核与流水线、质量加固、交付与课程复盘）", "不按等距日历；与版本演进不同轴"),
    ("冻结基线证据", "一期冻结保存的日志、容器/HTTP/演练结果", "作为一期冻结基线留存，不作为 v4.2 当前数字"),
  ], [2.6, 7.4, 6.0], font_size=7.3)


def appendixG(doc):
  """Appendix G: delivery results and acceptance record."""
  H1("appG", "附录 F 交付成果与验收记录")
  P(doc, "本附录汇总最终交付成果、验证证据与验收边界，供评审核对已交付能力及不属于当前承诺的范围。交付版本已通过 GitHub Actions 托管流水线，verify 与 container-build-and-http 两个作业均成功，封版标签 m4-final 指向通过验证的提交。")

  H3(doc, "F.1 参数集版本登记、灰度与回滚（已实现）")
  T(doc, "表 F-1 交付范围与证据", ["能力", "交付口径", "证据/边界"], [
    ("运行期参数集登记", "管理员可提交新的参数集版本；校验参数名、取值范围、版本号与权重等约束；记录不可变哈希；幂等重放与同键异载荷 409 冲突", "POST /api/v1/param-sets；src/qinghe/registry.py；只登记参数集，不运行期上传/热加载模型代码"),
    ("灰度启动与比例", "仅 admin 可启动/调整灰度；绑定方案、基线与候选参数集；比例限定在 1–99；同一方案至多一个活动灰度；所有变更持锁并追加审计", "POST /api/v1/rollouts、POST /api/v1/rollouts/{rollout_id}/ratio"),
    ("确定性分桶与冻结", "按预报任务稳定分桶到基线或灰度；起报时冻结所选参数集版本；历史预报与分配记录受不可变约束保护，后续晋升/回滚不改变既有预报", "forecast_rollout_assignments；bucket 0–99；baseline/canary 冻结"),
    ("晋升、回滚与自动终止", "晋升将方案绑定到候选参数集；回滚已晋升灰度时恢复基线绑定，回滚未晋升灰度时不误改方案绑定；若方案/目标参数集被其他变更取代则自动终止灰度并留审计", "POST /api/v1/rollouts/{rollout_id}/promote、/rollback；GET /api/v1/rollouts、/rollouts/{rollout_id}"),
    ("验证", "自动化 4 项：test_r4_rollout.py；真实模型端到端演示 scripts/demo_r4_rollout.py；完整测试 109 passed、60 subtests、86% 分支覆盖率", "report/build/r4-rollout.log、r4-demo.log、v41-pytest.log、v41-coverage.log"),
    ("明确非目标", "不提供运行期模型上传、参数集原地修改或热加载；不新增参数登记/灰度写页面，参数登记页仅只读查询，验收通过 API、契约与管理员 API 演示完成", "docs/SRS.md FR-15、NFR-06；docs/RUNBOOK.md 第 4.7 节"),
  ], [2.4, 8.0, 5.5], font_size=7.4)

  H3(doc, "F.2 真实浏览器控件回归（已实现）")
  P(doc, "无头 Edge 通过 CDP 驱动真实工作台并点击页面控件，覆盖自动调度游标展示、queued 预报排队期初态校正、受控删除未使用方案及其越权/失败路径。控件专项 24 项检查全部通过，保存 3 张截图；基础工作台回归仍为 checks=42、screenshots=9。证据位于 _evidence/r6-browser-controls/（README.md、ui-e2e.json、ui-r6-initial-state-adjusted.png、ui-r6-scheme-deleted.png、ui-r6-schemes-readonly.png）；该范围不等于完整键盘、窄屏或全浏览器兼容性验收。")

  H3(doc, "F.3 企业微信通知与真实送达（已实现）")
  P(doc, "通知 outbox 在业务事务内落库并异步投递本地 JSONL，可选通用 webhook 与企业微信群机器人；覆盖 product_issued、qc_alert、forecast_failed、flood_warning 四类业务事件，同事件幂等。质控 P1 告警经企业微信群机器人真实送达（群“青河洪水预报(1)”实测收到 4 条 P1 质控告警），从投放异常到首次机器人送达约 0.417 s（result.json 记录时间戳）；webhook errcode 非零按失败处理且不泄露 key。超警 flood_warning 复用同一 outbox 与文案格式化，但没有真实群送达记录，仍不包含短信/政务网关、DLQ 或人工重放；通知失败按配置间隔重试。证据位于 _evidence/r8-wecom-latency/（README.md、result.json）；契约与通知测试见 tests/test_day28.py、tests/test_day30_increments.py 与 tests/test_o2_warning.py。")

  H3(doc, "F.4 O2 超警自动判别与预警通知（已实现，模拟流量阈值）")
  P(doc, "O2 超警预警已基于模拟流量与 YAML 阈值实现：configs/warning/thresholds.yaml 对青河出口 QH-OUTLET 的 flow_m3s 设置警戒流量 500 m3/s 与保证流量 900 m3/s（均 P1）。ForecastWorker 在预报成功落库的同一事务中调用 warnings.evaluate_forecast_warnings，对 40 时段模拟流量取峰值并与阈值比较，达到最高层级则写入不可删除的 flood_warnings，以确定性 warning_id 防重，并通过 enqueue_flood_warning_notification 向 outbox 写 flood_warning 事件。GET /api/v1/warnings 供四角色按状态、场次、来源与分页查询；POST /api/v1/warnings/{warning_id}/acknowledge 仅 inspector 可调用，要求 Idempotency-Key，只允许 open→acknowledged 并写 FLOOD_WARNING_ACKNOWLEDGED 审计。通知经 OperationsWorker 投递本地 notifications.jsonl，可选通用 webhook 与企业微信群机器人；format_wecom_message 生成含“超警预警”、等级、阈值、峰值与场次的文案。tests/test_o2_warning.py 的 6 项测试覆盖阈值上下界、最高层级、自定义与非法配置、确认权限与幂等、企业微信文案；全量 pytest 为 109 passed、60 subtests passed，契约 44 operations / 18 app_writes / 88 schemas / 365 refs；证据见 report/build/v41-o2.log、v41-pytest.log、v41-contract.log。边界：仅支持 flow_m3s 模拟峰值、最高层级单条预警；监控页有超警预警面板（图 6-11），尚无超警事件真实群送达记录；不含真实遥测、水位/多指标判别、短信/邮件/水情平台联动、外部应急回执闭环。")

  H3(doc, "F.5 本机负载观测与验收范围（非生产 SLA）")
  P(doc, "scripts/r9_load_test.py 在本机回环完成单场全流程 5 次实测（40 时段）：耗时 [137, 127, 187, 140, 158] ms，均值 149 ms、p95 158 ms；并发 5 个任务 5/5 成功（总墙钟 500 ms）；应用 RSS 41 MB、应用库 1.1 MB、活动线程 8。该结果仅为本机回环采样，不构成参考硬件容量、压力或长稳验收，也不作 99.9% 可用率或五年留存承诺。验收范围不包含“99.9% 可用率”和“审计留痕五年”两项承诺（证据 _evidence/r9-nfr/teacher-confirmation.md、load-result.json）；整点数据 10 min 内自动入库未实现；质控告警已通过企业微信群约 0.4 s 送达验证。")

  H3(doc, "F.6 报告编号与仓库现行 SRS 编号对照")
  P(doc, "本报告第 4 章及正文沿用课程评审对照编号 FR-01–FR-32、NFR-01–NFR-13，便于逐条对照课程用例与里程碑；仓库 docs/SRS.md 采用更紧凑的现行编号 FR-01–FR-28、NFR-01–NFR-06，两者内容对应、并非需求缺失。下表给出报告编号到现行 SRS 编号的对照；接口细节与验收口径以现行 SRS 和 OpenAPI 0.2.0 为准。")
  fr_map = [
    ("FR-01", "登录与会话", "FR-25"),
    ("FR-02", "退出与撤销", "FR-25"),
    ("FR-03", "服务端角色授权", "FR-26"),
    ("FR-04", "身份查询与审计操作者", "FR-25、FR-28"),
    ("FR-05", "批次导入与幂等", "FR-02"),
    ("FR-06", "观测入库与隔离", "FR-01、FR-02、FR-03"),
    ("FR-07", "质控规则识别与告警", "FR-03"),
    ("FR-08", "巡检确认与签发阻断", "FR-04"),
    ("FR-09", "模型与参数集登记、版本校验", "FR-15"),
    ("FR-10", "方案草稿与版本", "FR-16"),
    ("FR-11", "激活、停用、回滚与受控删除", "FR-18、FR-21"),
    ("FR-12", "方案/模型/参数读取与版本展示", "FR-15、FR-17"),
    ("FR-13", "手工起报与冻结输入", "FR-06"),
    ("FR-14", "历史回放", "FR-09"),
    ("FR-15", "异步执行与状态机", "FR-07"),
    ("FR-16", "有界重试与错误持久化", "FR-08"),
    ("FR-17", "结果读取与状态", "FR-10"),
    ("FR-18", "自动调度与到期受理", "FR-19、FR-20"),
    ("FR-19", "游标、前序依赖与终态", "FR-19、FR-20"),
    ("FR-20", "排队任务初态人工校正", "FR-12"),
    ("FR-21", "预报对比（只读）", "FR-13"),
    ("FR-22", "逐时段 CSV", "FR-11"),
    ("FR-23", "误差分析 CSV", "FR-14"),
    ("FR-24", "前端复盘工作流", "FR-10、FR-11、FR-13、FR-14"),
    ("FR-25", "复核退回", "FR-22"),
    ("FR-26", "首次签发与冻结", "FR-23"),
    ("FR-27", "更正签发与链式追溯", "FR-24"),
    ("FR-28", "产品只读查询与下载", "FR-23、FR-24"),
    ("FR-29", "审计追加与哈希链", "FR-28"),
    ("FR-30", "日运行监控", "FR-27"),
    ("FR-31", "通知 outbox 与重试", "FR-05"),
    ("FR-32", "健康检查与请求日志", "FR-27"),
  ]
  T(doc, "表 F-2 报告功能需求编号到现行 SRS 编号对照", ["报告编号", "报告主题", "现行 SRS 编号"], fr_map, [1.6, 7.3, 5.9], font_size=7.5)
  nfr_map = [
    ("NFR-01", "性能：40 时段 ≤5 min", "NFR-01"),
    ("NFR-02", "性能：长计算不阻塞事件循环", "NFR-01"),
    ("NFR-03", "时效：整点数据 10 min 内入库", "NFR-02（裁剪说明）"),
    ("NFR-04", "时效：UI 轮询到终态、调度按期", "NFR-02"),
    ("NFR-05", "可用：可用率 ≥99.9%", "NFR-03（移出验收范围）"),
    ("NFR-06", "可用：失败可恢复且不丢业务", "NFR-03"),
    ("NFR-07", "安全：认证、会话、最小权限", "NFR-04"),
    ("NFR-08", "安全：输入校验与注入/默认口令防护", "NFR-04"),
    ("NFR-09", "安全：模型服务隔离与内部令牌", "NFR-04"),
    ("NFR-10", "审计：关键操作可追溯、不可抵赖", "NFR-05"),
    ("NFR-11", "审计：留痕 ≥5 年", "NFR-05（移出验收范围）"),
    ("NFR-12", "可维护：改配置不改代码", "NFR-06"),
    ("NFR-13", "可维护：结构清晰、可测、可部署", "NFR-06"),
  ]
  T(doc, "表 F-3 报告非功能需求编号到现行 SRS 编号对照", ["报告编号", "报告要求", "现行 SRS 编号"], nfr_map, [1.6, 7.3, 5.9], font_size=7.5)

  H3(doc, "F.7 封版交付检查与最终记录")
  T(doc, "表 F-4 交付检查清单", ["检查项", "状态/证据"], [
    ("功能模块", "参数登记、灰度与回滚、企业微信真实送达、O2 超警预警、本机负载观测等均已交付并在本地验证，见 G.1–G.5"),
    ("功能与验收范围", "核心功能均已交付；本机负载与恢复观测结果见 G.5；99.9% 可用率、五年留存移出验收范围"),
    ("自动化门禁", "pytest 109 passed、60 subtests；coverage 86%（4121/485/1130/229）；Ruff All checks passed；contract operations=44 app_writes=18 schemas=88 refs=365"),
    ("文档与报告", "README、SRS、架构、领域模型、测试报告、RUNBOOK、ADR 口径一致；报告 v4.2 DOCX/PDF 已生成并通过 check_report_v4.py；核验日志见 report/build/v42-report-check.log"),
    ("远端 CI 与封版", "GitHub Actions 托管流水线的 verify 与 container-build-and-http 双作业均成功；封版标签 m4-final 指向通过验证的提交"),
    ("仍然明确的边界", "模型内核运行期不注册/热加载；O2 仅模拟流量阈值、最高层级单条预警，监控页有预警面板（图 6-11），无真实遥测/多指标/外部联动与回执；无集合预报、DLQ/人工重放；生产 SLA、参考硬件容量、长稳/多实例/灾备未验收"),
  ], [3.2, 12.7], font_size=7.7)


# FR catalog is defined by the p1 patch at import time. (Filled below.)


def build_docs(page_map):
  """Build the complete DOCX and return the Document."""
  global _CURRENT_DOC, _FIG, _TAB, _BM_ID
  _BM_ID = 100
  _FIG = 0
  _TAB = 0
  _SEEN_H1.clear()
  doc = setup_document()
  _CURRENT_DOC = doc
  cover(doc)
  abstract(doc)
  preface(doc)
  toc(doc, page_map)
  for fn in (chapter1, chapter2, chapter3, chapter4, chapter5, chapter6,
        chapter7, chapter8, chapter9, references,
        appendixB, appendixC, appendixD, appendixE, appendixF, appendixG):
    fn(doc)
  return doc


def _flatten_outline(reader):
  out = []

  def walk(items):
    for it in items:
      if isinstance(it, list):
        walk(it)
      else:
        try:
          out.append((str(it.title), int(reader.get_destination_page_number(it)) + 1))
        except Exception:
          pass
  try:
    walk(reader.outline)
  except Exception:
    pass
  return out


def pdf_to_page_map(pdf_path):
  from pypdf import PdfReader
  reader = PdfReader(str(pdf_path))
  outline = _flatten_outline(reader)
  title_to_page = {}
  for title, page in outline:
    title_to_page.setdefault(title.strip(), page)
  page_map = {}
  missing = []
  for key, title_text, level in TOC_ENTRIES:
    page = title_to_page.get(title_text.strip())
    if page is None:
      missing.append(title_text)
    else:
      page_map[key] = page
  return page_map, missing, len(reader.pages)


def _kill_process_tree(pid: int) -> None:
  """Best-effort termination of a process and its children (LibreOffice may linger)."""
  try:
    if os.name == "nt":
      subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, timeout=20)
    else:
      os.kill(pid, 9)
  except Exception:
    pass


def convert_to_pdf(docx_path, timeout=300):
  """Convert DOCX to PDF with LibreOffice when available, otherwise Word COM."""
  pdf_path = docx_path.with_suffix(".pdf")
  if pdf_path.exists():
    pdf_path.unlink()
  log_path = BUILD_LOG.parent / "v42-soffice.log"
  log_path.parent.mkdir(parents=True, exist_ok=True)
  candidates = [
    shutil.which("soffice.com"),
    r"C:\Program Files\LibreOffice\program\soffice.com",
    shutil.which("soffice"),
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    shutil.which("libreoffice"),
  ]
  soffice = next((c for c in candidates if c and Path(c).exists()), None)
  if soffice:
    outdir = docx_path.parent
    cmd = [soffice, "--headless", "--norestore", "--convert-to", "pdf:writer_pdf_Export",
        "--outdir", str(outdir), str(docx_path)]
    env = dict(os.environ)
    env.setdefault("HOME", str(Path.home()))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = None
    try:
      with open(log_path, "wb") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env, creationflags=flags)
        deadline = time.time() + timeout
        last_size = -1
        stable = 0
        while time.time() < deadline:
          if pdf_path.exists():
            size = pdf_path.stat().st_size
            if size > 10000 and size == last_size:
              stable += 1
            else:
              stable = 0
            last_size = size
            if stable >= 2:
              break
          time.sleep(1.0)
        ok = pdf_path.exists() and pdf_path.stat().st_size > 10000 and stable >= 2
        if not ok:
          raise RuntimeError(f"LibreOffice conversion timed out after {timeout}s; pdf_exists={pdf_path.exists()}; log={log_path}")
    finally:
      if proc is not None:
        _kill_process_tree(proc.pid)
        try:
          proc.wait(timeout=10)
        except Exception:
          pass
    log = ""
    try:
      log = log_path.read_text(encoding="utf-8", errors="replace").strip()
    except Exception:
      pass
    return pdf_path, log
  ps_script = (
    "$ErrorActionPreference = 'Stop'\n"
    "$word = $null\n$doc = $null\n"
    "try {\n"
    "  $word = New-Object -ComObject Word.Application\n"
    "  $word.Visible = $false\n"
    "  $word.DisplayAlerts = 0\n"
    "  $doc = $word.Documents.Open('" + str(docx_path).replace("'", "''") + "', $false, $true)\n"
    "  $doc.SaveAs2('" + str(pdf_path).replace("'", "''") + "', 17)\n"
    "  $doc.Close($false)\n"
    "  $word.Quit()\n"
    "  Write-Output 'WORD_COM_OK'\n"
    "} catch {\n"
    "  Write-Output ('WORD_COM_FAIL: ' + $_.Exception.Message)\n"
    "  if ($doc) { try { $doc.Close($false) } catch {} }\n"
    "  if ($word) { try { $word.Quit() } catch {} }\n"
    "  exit 1\n"
    "}"
  )
  with open(log_path, "w", encoding="utf-8") as lf:
    proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], stdout=lf, stderr=subprocess.STDOUT,
                timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
  deadline = time.time() + timeout
  last_size = -1
  stable = 0
  while time.time() < deadline:
    if pdf_path.exists():
      size = pdf_path.stat().st_size
      if size > 10000 and size == last_size:
        stable += 1
      else:
        stable = 0
      last_size = size
      if stable >= 2:
        break
    time.sleep(1.0)
  if proc.returncode != 0 or not (pdf_path.exists() and pdf_path.stat().st_size > 10000):
    raise RuntimeError(f"Word COM conversion failed (rc={proc.returncode}); log={log_path}")
  log = log_path.read_text(encoding="utf-8", errors="replace").strip()
  return pdf_path, log


def main(argv=None):
  parser = argparse.ArgumentParser(description="Build the v4.2 report DOCX and PDF")
  parser.add_argument("--no-pdf", action="store_true", help="only write DOCX (debug)")
  parser.add_argument("--passes", type=int, default=3, help="max TOC page-map passes")
  args = parser.parse_args(argv)
  REPORT.joinpath("build").mkdir(parents=True, exist_ok=True)
  log_lines = []
  started = datetime.now().replace(microsecond=0)

  def log(msg):
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    log_lines.append(line)
    print(line, flush=True)

  page_map = {}
  if MAP_FILE.exists():
    try:
      page_map = json.loads(MAP_FILE.read_text(encoding="utf-8"))
    except Exception:
      page_map = {}
  prev = None
  for attempt in range(1, max(1, args.passes) + 1):
    global _CURRENT_DOC, _FIG, _TAB, _BM_ID
    _BM_ID = 100
    _FIG = 0
    _TAB = 0
    _SEEN_H1.clear()
    doc = setup_document()
    _CURRENT_DOC = doc
    cover(doc)
    abstract(doc)
    preface(doc)
    toc(doc, page_map)
    for fn in (chapter1, chapter2, chapter3, chapter4, chapter5, chapter6,
          chapter7, chapter8, chapter9, references,
          appendixB, appendixC, appendixD, appendixE, appendixF, appendixG):
      fn(doc)
    doc.save(str(DOCX))
    log(f"pass {attempt}: DOCX saved ({DOCX.stat().st_size} bytes), TOC placeholders={len(page_map)}")
    if args.no_pdf:
      break
    pdf_path, conv_log = convert_to_pdf(DOCX)
    new_map, missing, pages = pdf_to_page_map(pdf_path)
    log(f"pass {attempt}: PDF pages={pages}; resolved TOC={len(new_map)}/{len(TOC_ENTRIES)}; missing={missing[:5]}")
    if conv_log:
      log("soffice: " + conv_log[:300].replace("\n", " | "))
    if not missing and new_map == page_map and attempt > 1:
      page_map = new_map
      break
    if not missing:
      if prev == new_map and attempt > 1:
        break
      page_map = new_map
      MAP_FILE.write_text(json.dumps(page_map, ensure_ascii=False, indent=2), encoding="utf-8")
      prev = new_map
    else:
      log("WARN: some TOC titles were not found in the PDF outline; stop updating page map")
      if new_map:
        page_map = new_map
      break
  MAP_FILE.write_text(json.dumps(page_map, ensure_ascii=False, indent=2), encoding="utf-8")
  finished = datetime.now().replace(microsecond=0)
  log(f"done: DOCX={DOCX} ({DOCX.stat().st_size} B); PDF={PDF} ({PDF.stat().st_size if PDF.exists() else 'MISSING'} B); elapsed={(finished - started).total_seconds():.1f}s")
  log(f"tables={_TAB}; figures={_FIG}; TOC entries={len(TOC_ENTRIES)}")
  BUILD_LOG.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
  return 0


if __name__ == "__main__":
  raise SystemExit(main())

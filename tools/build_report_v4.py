#!/usr/bin/env python3
"""Build the v4.1 course-review edition of the Phase-2 summary report.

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
VERSION = "v4.1"
EDITION = "最终交付版"
DOCX = REPORT / f"{TITLE}_{VERSION}.docx"
PDF = REPORT / f"{TITLE}_{VERSION}.pdf"
MAP_FILE = REPORT / "build" / "v41-pages-actual.json"
BUILD_LOG = REPORT / "build" / "v41-build.log"

ABSTRACT_KEYWORDS = "新安江模型；洪水预报；可追溯预报；方案治理；通知 outbox；课程复盘"

TOC_ENTRIES = [
  ("abstract", "摘 要", 0),
  ("preface", "报告说明与阅读口径", 0),
  ("ch1", "第1章 背景与成果总览", 0),
  ("s11", "1.1 背景与问题", 1),
  ("s12", "1.2 建设目标与范围", 1),
  ("s13", "1.3 交付成果总览", 1),
  ("s14", "1.4 统一编号与阅读规则", 1),
  ("ch2", "第2章 数值基础与精度验证", 0),
  ("s21", "2.1 模型结构与冻结参数集", 1),
  ("s22", "2.2 率定与独立检验", 1),
  ("s23", "2.3 水量平衡改进", 1),
  ("s24", "2.4 二期回归与数值证据", 1),
  ("ch3", "第3章 质量保证与交付状态", 0),
  ("s31", "3.1 质量保证体系", 1),
  ("s32", "3.2 自动化测试体系", 1),
  ("s33", "3.3 关键质量属性验证", 1),
  ("s34", "3.4 质量门禁与验证结果", 1),
  ("s35", "3.5 验证证据与可复现性", 1),
  ("s36", "3.6 交付状态与能力边界", 1),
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
  ("s51", "5.1 架构决策与总体结构", 1),
  ("s52", "5.2 部署单元与运行拓扑", 1),
  ("s53", "5.3 领域模型与物理持久化", 1),
  ("s54", "5.4 事务边界与状态机", 1),
  ("s55", "5.5 预报主流程与异步执行", 1),
  ("s56", "5.6 关键机制设计", 1),
  ("s57", "5.7 接口契约设计", 1),
  ("s58", "5.8 安全设计", 1),
  ("s59", "5.9 可观测性与运维设计", 1),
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
  ("appA", "附录A SRS精简版", 0),
  ("appB", "附录B OpenAPI 44个操作与角色矩阵", 0),
  ("appC", "附录C 运行手册摘要", 0),
  ("appD", "附录D 测试用例与证据索引", 0),
  ("appE", "附录E 黄金数据、参数集与配置", 0),
  ("appF", "附录F 术语表", 0),
  ("appG", "附录G 交付成果与验收记录", 0),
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
  return add_figure(doc, path, width_cm, caption_text, source, caption_style="Caption")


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
  add_run(header, "青河流域洪水预报系统（二期） / 总结报告（v4.1 最终交付版）", size=8, color=MUTED)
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
  props.title = TITLE + "（v4.1 最终交付版）"
  props.subject = "青河流域洪水预报系统（二期）课程复盘：需求、设计、实现、测试与证据"
  props.author = "青河流域洪水预报系统二期项目组"
  props.last_modified_by = "青河流域洪水预报系统二期项目组"
  props.keywords = "新安江模型; 洪水预报; 可追溯预报; 方案治理; 通知 outbox; 课程复盘"
  props.comments = "v4.1 最终交付版：9章、参考文献、附录A–G；按统一编号、交付结果与可复核实测口径编排。"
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
  p.paragraph_format.space_before = Pt(22)
  p.paragraph_format.space_after = Pt(8)
  add_run(p, "QH–P2 / REPORT–004 / v4.1", size=11, bold=True, color=TEAL)
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(28)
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
  p.paragraph_format.space_after = Pt(38)
  para_border(p, "bottom", GOLD, "18", "8")
  add_run(p, "把课程要求落到可运行、可追溯、可复核的洪水预报业务系统", size=10.5, color=MUTED)
  meta = [
    ("文件编号", "QH–P2–REPORT–004"),
    ("版本 / 修订", f"{VERSION} / {EDITION}"),
    ("报告状态", "最终交付版：摘要、报告说明、第 1–9 章、参考文献、附录 A–G（含交付成果与验收记录）"),
    ("编制单位", "青河流域洪水预报系统二期项目组"),
    ("证据时点", "2026-12-31；GitHub Actions 的 verify 与 container-build-and-http 双作业均成功；封版标签 m4-final 指向通过验证的提交；界面截图与真实送达专项保留 2026-12-30"),
    ("阅读范围", "课程评审、项目交付与内部复核；不构成生产上线、容量或安全认证结论"),
  ]
  table = doc.add_table(rows=0, cols=2)
  table.alignment = WD_TABLE_ALIGNMENT.CENTER
  table.autofit = False
  for label, value in meta:
    row = table.add_row()
    c0, c1 = row.cells
    c0.width = Cm(3.0)
    c1.width = Cm(11.2)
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
    add_run(p1, value, size=8.3)
  for i, width in enumerate((3.0, 11.2)):
    table.columns[i].width = Cm(width)
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(26)
  add_run(p, "内部资料 · 最终交付版 v4.1 · 验证证据与运行命令见第 7 章及附录 D", size=8.2, color=MUTED)


def abstract(doc):
  H1("abstract", "摘 要")
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(2)
  add_run(p, "ABSTRACT", size=9, bold=True, color=GOLD)
  P(doc, "青河流域洪水预报系统（二期）在一期三水源新安江模型、冻结参数集与四场历史洪水资料的基础上，建成了覆盖“资料接入与质控—模型与方案治理—起报与回放—异步计算—复核签发与更正—通知投递—监控审计”的单机业务闭环，以及服务管理员、预报员、值班长和巡检员四类角色的 Web 工作台。系统以冻结输入快照、版本化方案修订、不可变正式产品、同事务审计与哈希链为核心约束，使一次预报从输入到签发均可追溯、可回放、可复核。")
  P(doc, "本报告统一了全文口径：UC1–UC5 仅表示课件第 11 页的五项用例；FR-01–FR-32 为报告口径的功能需求；NFR-01–NFR-13 对应性能、时效、可用、安全、审计、可维护六类非功能需求；M1–M5 与 O1–O4 保持课件原义；E-01–E-04 为项目扩展。全文给出角色权限、用例、数据流、架构决策、部署与领域模型、关键机制、接口契约、实现边界和逐条验收证据。")
  P(doc, "交付版本实测结果：pytest 为 109 passed、60 subtests passed、0 failed、0 skipped；分支综合覆盖率为 86%（4121 statements、485 missed、1130 branches、229 partial），覆盖率门禁 --fail-under=80 通过；OpenAPI 3.1 契约校验为 44 operations、18 app_writes、88 schemas、365 refs，info.version 为 0.2.0；SQLite 为 27 张业务/治理表与 28 个不可变触发器。四场黄金回归 4/4 通过，指标与冻结基线一致。无头 Edge 实测课程 UC3 对比与误差分析 23 项检查通过，基础工作台 42 项检查通过；调度、排队初态校正与受控删除控件 24 项检查通过。GitHub Actions 的 verify 与 container-build-and-http 两个作业均成功，封版标签 m4-final 指向通过验证的提交（见附录 G）。")
  P(doc, "实现边界如下：课程 UC3 已实现只读对比和误差分析 CSV；参数集版本登记、灰度发布、晋升、回滚与方案版本绑定已实现，运行期可登记经校验的 YAML 参数集新版并冻结到预报，模型内核代码仍随仓库发布、不热加载；企业微信群机器人已把质控 P1 告警送达真实值班群，单次端到端约 0.4 秒；调度、排队初态校正与受控删除控件已在真实无头 Edge 中完成 24 项验证；本机负载、并发与资源读数已实测，99.9% 可用率与审计五年留存两项移出验收范围（见附录 G），系统不作生产 SLA 承诺。O1 实时滚动校正、O3 集合预报未实现；O2 已基于模拟流量与 YAML 阈值实现超警自动判别、预警记录与通知（预报成功同事务触发，可由 inspector 确认，企业微信文案已测试）。系统没有消息队列、微服务网关或 DLQ/人工重放界面，通知为数据库 outbox（四类业务事件，本地 JSONL 必投、普通 webhook 可选、企业微信群机器人可选），整点遥测入库 10 分钟目标仍缺少真实遥测接入。")
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(8)
  add_run(p, "关键词：", size=10, bold=True, color=TEAL)
  add_run(p, ABSTRACT_KEYWORDS, size=10)


def preface(doc):
  H1("preface", "报告说明与阅读口径")
  K(doc, "交付定位与一页结论", [
    "交付定位：v4.1 是最终交付版，覆盖需求与设计、数值基础、系统实现、质量验证与课程对照，并在附录 G 汇总交付成果、验收证据与能力边界。",
    "交付结果：109 passed / 60 subtests；86% 分支综合覆盖率；44 operations / 18 app_writes / 88 schemas / 365 refs；27 张表 / 28 个触发器；UC1–UC5 与报告口径 FR-01–FR-32、NFR-01–NFR-13 全量对照；仓库现行 SRS 采用 FR-01–FR-28、NFR-01–NFR-06，编号映射见附录 G。",
    "边界先行：实现、裁剪与已移出验收的项集中写在 6.6、7.6、9.2、表 8-3 与附录 G；本地与单机实测结果不作为生产 SLA 结论。",
  ])
  P(doc, "本报告的验证结果以仓库内可复核文件为准：测试、契约与覆盖率日志在 report/build/ 下，运行命令见 7.7 与附录 C；界面截图与端到端日志来自 _evidence/forecast-review/、_evidence/r6-browser-controls/ 与 _evidence/r8-wecom-latency/。正文结果均对应 2026-12-31 的 v4.1 交付版本（界面截图与真实送达专项证据保留于 2026-12-30）。")
  P(doc, "阅读顺序建议：课程评审先看摘要、第 3 章质量保证与交付状态、第 4 章需求分析、第 5 章系统设计、第 8 章课程要求对照与附录 A；工程复核从第 2 章数值基础、第 6 章实现边界、第 7 章测试与证据索引进入；运行维护使用附录 C。")
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(4)
  add_run(p, "阅读口径", size=11, bold=True, color=DEEP)
  BL(doc,
    "版本口径：正文以 v4.1 为准，全部结果、图表与契约计数均采用当前交付版本的数据。",
    "编号口径：UC 只表示课件用例；FR 表示功能需求；NFR 表示六类非功能需求；M 为必做、O 为选做、E 为扩展。第 4 章与附录 A 采用报告口径 FR-01–FR-32、NFR-01–NFR-13，便于与课程要求逐条对照；仓库 docs/SRS.md 采用 FR-01–FR-28、NFR-01–NFR-06，两套编号的对应见附录 G，编号差异不代表需求缺失。",
    "角色口径：只使用 admin、forecaster、chief、inspector 四种角色，与代码、契约、测试和页面一致。",
    "参数口径：16 个模型参数严格写为 K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X。已有参数集记录不可改删；管理员可在运行期登记新的参数集版本（同一版本键幂等、载荷冲突返回 409），经真实模型服务校验后用于有界灰度、晋升与回滚；预报冻结所选版本，已生成预报不因后续治理动作而改变。模型内核代码版本仍随仓库发布与启动登记，不提供上传或热加载。",
    "数字口径：18 app_writes 是应用层 POST/DELETE 操作数，不是数据库表数；27/28 分别是业务/治理表数与不可变触发器数；两者不可互换。",
    "证据口径：第 7 章区分“已实现并实测”“专项验证”和“冻结基线”三类证据。109 项测试、86% 分支覆盖率、契约校验、参数集版本治理演示、调度控件与两项无头 Edge 实测、企业微信真实送达、本机负载读数及 GitHub Actions 双作业结果共同构成当前交付证据；生产 SLA 与未实现能力另行明确标注。")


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
  P(doc, "二期需要解决的是从数值内核到业务系统的“最后一公里”。一期遗留的风险集中在四处：参数和模型边界没有版本化约束，人工起报缺少输入快照和异步任务记录，复核签发没有不可变产品与追责链，运行期缺少质控、监控、通知和自动调度的闭环。课程复盘又带来了两个额外约束：一是课程用例必须与工程扩展分开表达，二是报告、接口与测试的数字必须能相互对上。")
  P(doc, "因此，本项目的核心问题不是再训练一个更高精度的模型，而是在不改变冻结资料与 16 个参数的前提下，把“资料—方案—预报—产品—审计”做成可验证的业务对象。本报告围绕这一目标展开：第 2 章验证数值基础，第 3 章给出质量保证与交付状态，第 4–6 章说明需求、设计与实现，第 7–8 章给出验证结果与课程要求对照。")
  H2("s12", "1.2 建设目标与范围")
  P(doc, "建设目标可以概括为“一个闭环、四条主线、四类角色”。一个闭环是任何正式产品都能回溯到唯一预报、唯一输入快照、方案修订、参数版本、模型版本与签发审计；四条主线是资料与质控、方案与调度、预报与产品、通知与治理；四类角色是 admin、forecaster、chief、inspector，分别承担管理、起报、签发与巡检职责。")
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(2)
  add_run(p, "范围内（已实现）", size=10.3, bold=True, color=TEAL)
  BL(doc,
    "资料：CSV 批次校验、观测入库、隔离与六类质控规则、P1 告警与巡检确认。",
    "模型与方案：参数集与模型版本启动时只读登记，已登记记录不可改删；支持运行期登记新参数集版本、YAML/SHA 校验、灰度分桶、晋升、回滚与方案版本绑定（历史预报冻结）；方案草稿、激活、切换、停用、回滚与未使用方案的受控删除。",
    "预报：手工起报、历史回放、冻结输入快照、同键幂等、异步 worker、真实 HTTP 模型调用、有界重试、排队任务初态校正。",
    "调度：manual/daily/flood_season 三种模式，持久化游标与 waiting/blocked/exhausted 状态，到期生成 queued 预报。",
    "结果与产品：逐时段过程线、指标、逐时段 CSV、只读对比、误差分析 CSV、复核退回、首次签发、更正签发与产品 JSON 下载。",
    "治理：通知 outbox、日运行监控、健康检查、请求日志、审计链、备份恢复脚本与四角色 Web 工作台。")
  p = doc.add_paragraph()
  p.paragraph_format.space_before = Pt(3)
  add_run(p, "范围外（未实现或明确裁剪）", size=10.3, bold=True, color=GOLD)
  BL(doc,
    "O1 实时滚动校正、O3 集合预报未实现；O2 已基于模拟流量与 YAML 阈值实现超警自动判别、不可变预警记录、确认与消息通知；O4 基础 Web 工作台已交付。",
    "真实遥测/整点自动入库、水位与多指标预警、短信/邮件/水情平台联动、消息队列、微服务网关、DLQ 与人工重放界面；企业微信群机器人已验证质控 P1 真实送达（约 0.4 秒），超警通知文案与 outbox 由测试覆盖，但不包含站群管理或外部回执闭环。",
    "模型代码运行期上传/热加载、自动训练/模型发布流水线；参数集仍为 Git 管理的 YAML，新版本经校验后登记，灰度只切换已登记的冻结参数集。",
    "长稳、容量、高可用与渗透测试/安全认证；99.9% 可用率与审计强制保留五年移出验收范围，系统不宣称生产 SLA；定时异地备份。")
  H2("s13", "1.3 交付成果总览")
  P(doc, "v4.1 的交付物由“系统实现 + 契约 + 证据 + 文档”四部分组成。系统实现为模块化单体应用与独立模型服务；契约为 OpenAPI 3.1（info.version 0.2.0）与 SQLite 27 张业务/治理表；证据为 109 项 pytest、86% 分支综合覆盖率、契约校验与两项无头 Edge 实测；文档为代码内工具脚本、本报告及其附录。")
  T(doc, "表 1-1 v4.1 交付成果与当前核验口径", [
    "维度", "交付内容", "当前核验结果（2026-12-31 本地）", "证据位置",
  ], [
    ("数值基础", "三水源新安江模型、16 参数、四场冻结资料与一期参数集", "16 参数冻结；pytest 运行四场回归 4/4，与冻结基线 JSON 一致", "data/golden、configs/params、第 2 章"),
    ("业务系统", "资料质控、方案治理、起报回放、异步预报、调度与校正、签发更正、通知、监控、审计", "四角色工作台、27 张表、28 个不可变触发器", "src/qinghe、web/、第 5–6 章"),
    ("接口契约", "OpenAPI 3.1，44 个操作、18 个应用写操作，RBAC 与信任边界", "44 operations / 18 app_writes / 88 schemas / 365 refs", "openapi.yaml、report/build/v41-contract.log"),
    ("自动化测试", "后端单元/集成测试、课程 UC3 验收测试", "109 passed / 60 subtests / 0 failed / 0 skipped；覆盖率 86%", "tests/、report/build/v41-pytest.log、v41-coverage.log"),
    ("界面实测", "无头 Edge 真实浏览器路径", "UC3 23 checks / 1 screenshot；基础回归 42 checks / 9 screenshots；控件专项 24 checks / 3 screenshots", "_evidence/forecast-review/、_evidence/forecast-review/regression-ui/、_evidence/r6-browser-controls/"),
    ("文档与报告", "v4.1 DOCX/PDF、构建与核验脚本、附录 A–G", "DOCX/PDF 均由工具生成并核验，核验日志 report/build/v41-report-check.log", "tools/build_report_v4.py、tools/check_report_v4.py"),
  ], [1.9, 5.0, 6.2, 3.4], font_size=8.1)
  P(doc, "需要强调，交付成果并不是“功能清单的堆砌”。系统在数据层用不可变触发器保护快照、过程线、指标、审计与产品；在服务层用同一事务把状态、审计、幂等键与通知 outbox 绑定；在接口层用角色白名单拒绝越权写操作；在前端只做同源渲染与交互。三层共同支撑了“谁在何时基于哪一版输入做了什么”的主问题。")
  H2("s14", "1.4 统一编号与阅读规则")
  P(doc, "本报告把课件要求、项目需求与工程扩展放在不同编号域，避免出现“UC 同时表示课件用例和旧系统用例”的冲突。表 1-2 给出完整规则；后文所有编号均以此为准。")
  T(doc, "表 1-2 统一编号、计数与禁用口径", [
    "编号/对象", "唯一口径", "常见混淆与处理",
  ], [
    ("UC1–UC5", "仅课件第 11 页五项用例：UC1 制作洪水预报、UC2 签发预报产品、UC3 历史场次复盘、UC4 管理模型与参数、UC5 数据质量巡检", "旧 SRS 的 UC1–UC8 编号全部废弃；本报告不出现旧编号"),
    ("FR-01–FR-32", "本项目功能需求，按认证、资料、方案、预报、调度、结果、产品、治理八个域组织", "FR 不是课件用例，也不是接口 operationId"),
    ("NFR-01–NFR-13", "按课件第 14 页性能、时效、可用、安全、审计、可维护六类映射的非功能需求", "每项写明实测或裁剪，不把目标写成已达成"),
    ("M1–M5", "仅课件第 44 页必做功能：M1 数据入库与质控、M2 预报流水线、M3 结果管理、M4 方案管理、M5 留痕", "四周阶段一律称“里程碑 1–4”，不用 M 指代时间"),
    ("O1–O4", "课件选做原义：O1 实时校正、O2 预警推送（超警自动判别 + 消息通知）、O3 集合预报、O4 Web 界面（基础工作台）", "O2 已实现模拟流量阈值自动判别、预警确认与消息通知；O1/O3 未实现；O4 已交付"),
    ("E-01–E-04", "项目扩展：E-01 自动调度与游标/排队初态校正、E-02 监控健康检查审计与通知、E-03 受控删除未使用方案、E-04 认证会话与四角色最小权限", "扩展不等于课件选做；E-02 的监控通知与 O2 的超警通知共用 outbox，O2 的判别逻辑独立在 warnings.py"),
    ("角色", "admin、forecaster、chief、inspector", "只使用这四个英文标识；不出现历史角色别名"),
    ("参数", "K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X", "不出现历史错误写法；KE 为马斯京根传播时间(h)，X 为楔蓄权重(0–0.5)"),
    ("参数集", "param_sets：已登记记录为冻结 YAML 快照，记录级不可改删", " 允许登记新版本并经灰度方案绑定；同一 name+version 冲突 409、载荷幂等；不可原地热改 YAML；预报/产品/方案修订照常有状态"),
    ("导出", "逐时段 CSV（/export）与误差分析 CSV（/error-analysis）；对比接口只读", "不把对比接口误称为第三种导出；两类导出均不写业务表"),
    ("契约计数", "44 operations / 18 app_writes / 88 schemas / 365 refs", "18 app_writes 是应用层写操作数；27/28 是表数/触发器数，二者不互换"),
    ("版本与证据", "v4.1 最终交付版；验证证据时点为 2026-12-31", "冻结基线证据明确标注；GitHub Actions 双作业通过；所有数字与当前交付版本一致"),
  ], [1.9, 8.3, 6.3], font_size=8.0)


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
  ], [1.35, 1.5, 4.6, 1.15, 1.7, 2.2, 2.7, 2.2], align=["center", "center", "left", "center", "right", "right", "center", "center"], font_size=7.7)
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
  ], [1.4, 1.7, 2.1, 2.4, 2.2, 2.4, 2.5, 2.5], align=["center", "center", "right", "right", "right", "right", "right", "right"], font_size=8.2)
  N(doc, "数据来源：data/golden/baseline.json（一期冻结基线，generated_at 2026-12-25）。这些是一期冻结基线指标，不是二期再次率定的结果；二期只验证实现改进未造成回归。")
  F(doc, "fig2-1-phase1-calibration-v23.png", 14.6, "图 2-1 三场率定洪水的一期基线与率定后过程线", "来源：一期冻结图表（report/assets/fig2-1-phase1-calibration-v23.png）。率定期为 event1–event3；实线为实测，虚线为模拟。")
  P(doc, "从指标看，四场确定性系数均高于 0.999，KGE 均高于 0.986，洪峰误差绝对值小于 2%，径流深误差绝对值小于 1%；event4 的峰现时间误差为 6 小时，即一个 6 小时时段，与模型时段离散化一致。该精度建立在合成资料与一期率定参数之上，评审时应把它理解为“数值内核正确性与冻结基线”的证据，而不是工程适用性的全部证据。")
  F(doc, "fig2-2-phase1-validation-v23.png", 14.6, "图 2-2 独立检验场 event4 的一期基线过程线", "来源：一期冻结图表（report/assets/fig2-2-phase1-validation-v23.png）。event4 未参与率定，仅用于独立检验；曲线与指标来自冻结基线。")
  H2("s23", "2.3 水量平衡改进")
  P(doc, "二期在不改变 16 个参数、不改变冻结资料、不改变模型版本契约的前提下，修正了一处不透水面积的蓄水记账：一期把不透水面积上的产流 RIM 直接计入径流，但未同步扣减相应蓄水容量，导致在 IM 很小但仍非零时，逐时段水量闭合存在微小偏差。二期统一为“先按不透水面积比例 RIM=PE·IM 计算不透水径流，再从蓄水容量中扣除该部分蓄水；不透水径流不再重复进入蓄满产流”。")
  formula(doc, "RIM = PE · IM；R = RS + RI + RG；W(t+1) = W(t) + P(t) − E(t) − R(t)")
  P(doc, "其中 PE 为净雨，IM 为不透水面积比例，RS/RI/RG 分别为地表、壤中与地下径流，W 为流域总蓄水量。改进后四场冻结事件的总蓄量—降水—蒸发—径流闭合误差控制在数值容差内；同时新增极端降雨、极端干旱、零降雨零蒸发、初始蓄量高于容量等边界测试，确保不会通过“创造水量”来改善拟合，也不会因不透水面积径流重复计算而破坏守恒。")
  BL(doc,
    "保持冻结：16 参数与 calib-2023A 参数集未再次率定，event1–event4 输入未改；DC 门禁为每场 current_dc ≥ reference_dc − 0.01。",
    "实现位置：src/xaj/model.py 的产流/汇流过程与 tests/test_water_balance.py 的守恒测试；测试覆盖所有场次及极端边界。",
    "验收含义：二期数值回归 4/4 通过且水量闭合；该结论只说明记账修正没有破坏既有拟合与守恒，不构成对新资料外推能力的证明。")
  H2("s24", "2.4 二期回归与数值证据")
  P(doc, "四场冻结回归按“当前 DC 相对基线 DC 的降幅不超过 0.01”判定。pytest 的 tests/test_regression_gate.py::test_real_four_event_regression 调用 regression.run_regression()，四场逐项断言与单场 subTest 均通过，最大 DC 降幅出现在 event3，为 1.48×10⁻⁵，远小于 0.01 阈值；event1 DC 为 0.99973309，event4 DC 为 0.99906088，与冻结基线 JSON 完全一致。独立回归结果以 report/build/v41-regression.json 保存，便于复核。")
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
    P(doc, "系统以“可执行的自动门禁 + 可复核的原始证据”作为质量保证的基本方法。需求、设计和实现之间的对应关系先固化为需求追踪矩阵与 OpenAPI 契约，再由单元测试、集成测试、契约校验、数值回归、界面实测、文档检查与报表核验共同验证。各项活动相互独立又共享同一组交付数字，避免单一测试或口头说明替代全面验证。图 3-1 给出质量保证体系的主要输入、验证活动与输出结果。")
    F(doc, "fig3-1-quality-gates.png", 15.0, "图 3-1 质量保证体系与门禁闭环", "来源：依据 .github/workflows/ci.yml、tools/ 与验证日志绘制（report/assets/fig3-1-quality-gates.png）。")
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
    P(doc, "预报提交采用幂等键与持久化任务状态，同一幂等键重放返回原结果；任务认领通过条件更新保证 queued→running 只发生一次，attempt_count 与 next_retry_at 随事务持久化，默认最多 3 次总尝试（首次加 2 次重试），退避有界。成功预报在同一事务写入快照、过程线、指标与产品引用；不可重试错误直接 failed，重试耗尽同样 failed，均不产生产品。调度游标持久化、到期触发、连续成功窗口以及 blocked/exhausted 分支均有测试。")
    H3(doc, "3.3.4 数据不可变与可追溯")
    P(doc, "SQLite 共 27 张业务与治理表，28 个触发器保护 14 张关键表中的快照、过程线、指标、审计、产品与幂等记录，除质控告警的部分更新外禁止改写或删除。方案以修订递增、激活与回滚写审计；预报提交时冻结参数集与模型版本，已生成预报不会因后续升级或治理变化而改变；产品签发与更正保留前序产品链，更正不覆盖原记录。审计日志按哈希链串联，admin 可校验链完整性，关键写操作与幂等键在同一事务内落库。")
    H3(doc, "3.3.5 界面可用性")
    P(doc, "界面采用同源 HTML/CSS/JavaScript 与 ECharts，浏览器不直连数据库或模型服务，角色菜单与操作按钮由服务端权限决定。真实无头 Edge 端到端验证覆盖三类场景：课程 UC3 历史场次对比、逐时段 CSV 与误差分析 CSV 导出共 23 项检查；调度游标、排队初态校正与受控删除控件共 24 项检查；基础工作台 42 项检查与 9 张截图。页面覆盖规则说明、错误分支、只读与权限限制；输入框、下拉框、日期与数字格式均校验后提交。验证截图与 JSON 记录保存于 _evidence/forecast-review/、_evidence/r6-browser-controls/。")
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
        ("界面路径", "无头 Edge 按真实操作脚本执行，失败即非零退出", "课程 UC3 23 项、控件 24 项、基础工作台 42 项检查全部通过", "_evidence/forecast-review/、_evidence/r6-browser-controls/"),
        ("静态检查", "Ruff 对全部源码、测试与脚本无告警", "All checks passed!", "report/build/v41-ruff.log"),
        ("文档与报告", "本地链接、数字口径、DOCX/PDF 结构与字体全部通过", "DOCS_CHECK_OK；报告检查全部 PASS；PDF 字体全部嵌入", "report/build/v41-docs.log、report/build/v41-report-check.log"),
        ("持续集成与封版", "托管 CI 的 verify 与 container-build-and-http 均成功", "两个作业 success；封版标签 m4-final 指向通过验证的提交", "GitHub Actions 记录"),
    ], [1.9, 3.6, 5.6, 3.5], font_size=7.9)
    P(doc, "门禁联动保证统计数字可对账：109 个测试函数与 60 个 subtests 分别计数，44 个 OpenAPI 操作、88 个 schema、365 个引用与契约日志一致；数据库对象为 27 张表与 28 个触发器，不与应用写操作数混用。数值回归在每次全量 pytest 中运行，且另存 v41-regression.json 作为机器可读证据。")
    H2("s35", "3.5 验证证据与可复现性")
    P(doc, "证据分为当前实测、专项验证与冻结基线三类，正文中的关键数字均能追溯到稳定日志、JSON 结果、界面截图或代码测试。当前实测指自动化测试、覆盖率、契约、静态检查、界面与托管 CI 的直接结果；专项验证指参数集版本治理演示、企业微信真实送达与本机负载观测；冻结基线指一期正式报告的本地 HTTP、容器、备份恢复、早期回归 JSON 与截图，仅用于说明数值与部署基线，不作为 v4.1 当前测试结果。")
    T(doc, "表 3-4 验证证据类别与来源", [
        "证据类别", "存放位置或来源", "内容",
    ], [
        ("自动化测试", "report/build/v41-pytest.log、v41-coverage.log", "109 passed / 60 subtests；分支综合覆盖率 86%；未覆盖分支清单"),
        ("契约与静态检查", "report/build/v41-contract.log、v41-ruff.log", "44/18/88/365 契约计数、角色矩阵、Ruff 无告警"),
        ("数值回归", "report/build/v41-regression.json", "四场 DC 与 RMSE、门禁判定、水量平衡结果"),
        ("界面与专项验证", "_evidence/forecast-review/、_evidence/r6-browser-controls/、_evidence/r8-wecom-latency/、_evidence/r9-nfr/", "无头 Edge 操作日志与截图、通知真实送达时延记录、本机负载读数"),
    ("文档与报告核验", "report/build/v41-docs.log、v41-report-check.log、report/", "DOCS_CHECK_OK、报告 52/52 PASS、PDF/DOCX 与嵌入字体"),
        ("持续集成", "GitHub Actions 记录、封版标签 m4-final", "verify 与 container-build-and-http 两个作业结果、提交与标签对应关系"),
    ], [2.6, 5.4, 6.6], font_size=8.0)
    N(doc, "证据时点：2026-12-31（Asia/Shanghai）；界面截图与真实送达专项证据保留于 2026-12-30。报告、测试与契约的数字以交付版本日志为准；一期冻结基线 data/golden/baseline.json 与一期图表只作对照，不参与当前结论。")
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
        ("O2 预警推送", "已实现（模拟流量阈值）", "预报成功同事务按 YAML 阈值自动判别模拟流量峰值，写入 flood_warnings 与四类业务事件 outbox；inspector 可确认并留审计；企业微信群机器人已验证质控 P1 送达（约 0.4 s），超警文案由测试覆盖"),
        ("O4 Web 基础工作台", "已实现并验证", "四角色同源工作台；UC3 23 项、控件 24 项、基础回归 42 项检查通过，截图与操作日志留存"),
        ("E-01 自动调度与初态校正", "已实现并验证", "调度模式、游标、等待/阻断/耗尽与排队初态校正；长时间稳定运行与生产时钟验证未做"),
        ("E-02 监控、健康、审计与通知", "已实现并验证", "运行监控、/health、请求日志、审计哈希链、通知重试；未接外部告警网关"),
        ("E-03 受控删除未使用方案", "已实现并验证", "仅 admin 可删除非活动、无预报、无回放、无调度、无初态校正记录；不物理清除"),
        ("非功能目标", "实测并裁剪", "单场本机应用耗时 126–139 ms，本机回环负载观测均值 149 ms、p95 158 ms；99.9% 可用率与五年审计留存在验收范围外（见附录 G）"),
        ("交付与封版", "已完成", "GitHub Actions 的 verify 与 container-build-and-http 双作业通过；封版标签 m4-final 指向通过验证的提交"),
    ], [3.4, 2.6, 8.6], font_size=8.0)


FR_CATALOG = []


def chapter4(doc):
  H1("ch4", "第4章 需求分析")
  H2("s41", "4.1 用户角色与权限模型")
  P(doc, "系统只认四种角色：admin（管理员）、forecaster（预报员）、chief（值班长）、inspector（巡检员）。角色不从前端按钮推断，也不接受请求体自报；登录会话携带 role，服务端在每个写接口按白名单校验。角色划分的目标不是模拟复杂组织，而是把“制作”“签发”“管理”“巡检”四类不可互相替代的责任分开：预报员可以起报，但无权签发；值班长可以退回与签发，但无权修改方案；管理员可以治理方案，但不能代替值班长签发；巡检员可以确认质控告警，但不能起报。")
  T(doc, "表 4-1 角色定义、核心职责与权限边界", [
    "角色标识", "中文名", "核心职责", "允许的主要操作", "明确不允许/证据",
  ], [
    ("admin", "管理员", "参数集版本登记/灰度/晋升/回滚、方案治理、审计与监控、受控删除；模型版本只读", "方案登记、激活、停用、回滚、删除；审计查询；监控查看；方案读取", "不能制作预报、不能签发、不能确认质控告警；服务端 403；tests/test_backend.py（认证/RBAC）、tests/test_day27.py（方案治理）、tests/test_day27.py 与 tests/test_day29.py（审计/可观测）"),
    ("forecaster", "预报员", "制作洪水预报、历史回放、对比与导出", "起报、回放、排队任务初态校正（仅 queued）、读取；不能写产品", "不能签发/退回、不能改方案/参数、不能确认告警；tests/test_day27.py（预报）、tests/test_uc3_review.py 与 tests/test_day27.py"),
    ("chief", "值班长", "复核审查、退回、首次签发、更正签发、发布后初态校正", "退回草稿、签发新预报、更正已签发产品、对 queued 起报做初态校正、读取", "不能起报、不能改方案/参数、不能确认告警；tests/test_day28.py（产品）、tests/test_day28.py 与 tests/test_phase2.py（更正/初态）"),
    ("inspector", "巡检员", "资料质控巡检与告警确认", "查看资料/告警/监控，确认 P1 告警并附说明", "不能起报、签发、治理方案或删除；确认仅更新告警状态与备注，不改原始观测；tests/test_validator.py 与 tests/test_day28.py（质控）"),
  ], [1.6, 1.3, 3.6, 4.7, 5.3], font_size=7.8)
  P(doc, "权限模型有三道实现：第一道在前端，按角色显示可操作菜单与按钮，但它只是体验优化；第二道在 FastAPI 依赖中，以会话角色对照 x-required-roles 白名单，未登录 401、越权 403、输入非法 422、状态冲突 409、不存在 404；第三道在数据库与服务不变量中，关键状态迁移由服务层显式校验，触发器保护追加表。即使绕过前端直接调用接口，也无法让预报员签发产品或让巡检员删除方案。")
  P(doc, "会话采用服务端不透明令牌，浏览器只保存 HttpOnly、SameSite=Strict 的会话 Cookie；数据库只存令牌的 SHA-256，不存明文。密码使用 PBKDF2-HMAC-SHA256 与随机盐，默认 210,000 次迭代，登录失败对不存在用户也执行一次伪哈希以减小时序差异。会话默认 30 分钟过期，可显式 logout 撤销，过期/撤销/越权均有测试。前端静态页与 API 由同一应用源提供，不直连数据库或模型服务。")
  P(doc, "这条边界也解释了项目为何不做“多租户/多流域/组织架构”：课程与当前数据模型只有一个流域 qinghe、一个活动方案域和一个值班长角色；增加组织层会带来大量与当前验收目标无关的权限分支。系统用“每流域至多一个 active 方案”和“产品唯一签发”两个不变量约束协作，而不是靠更复杂的角色继承。")
  H2("s42", "4.2 用例模型")
  P(doc, "图 4-1 只把课件第 11 页的五项用例画作用例；E-01–E-04 作为项目扩展列出，不与 UC 混号。O1–O4 的裁剪对照放在图右侧，明确区分“未实现”“部分实现”“已交付”。系统边界内不画消息队列或独立网关；通知由本地 outbox + 可选 webhook（企业微信群机器人）承担，超警判别由服务层 warnings.py 完成。")
  F(doc, "fig4-1-use-cases-v3.png", 15.2, "图 4-1 课件 UC1–UC5 用例视图与项目扩展", "来源：依据 docs/SRS.md、课件事项与现行实现绘制（report/assets/fig4-1-use-cases-v3.png）。")
  T(doc, "表 4-2 用例清单与追踪", [
    "编号", "名称", "主参与者", "目标与成功条件", "主要 FR", "状态/证据",
  ], [
    ("UC1", "制作洪水预报", "forecaster", "以活动方案和冻结场次/输入窗提交起报或回放，返回 queued；最终得到 succeeded 预报、过程线、指标与状态", "FR-13–FR-17、FR-21–FR-24", "已实现；109 项 pytest；UC1 主流程在 UI 回归与 tests/test_day27.py（预报）覆盖"),
    ("UC2", "签发预报产品", "chief", "复核 succeeded 草稿：退回或签发；签发生成不可变产品 JSON 与 SHA-256，可更正为新版本", "FR-25–FR-28", "已实现；tests/test_day28.py（产品）、tests/test_day28.py 与 tests/test_phase2.py（更正/初态）；UI 签发/更正截图"),
    ("UC3", "历史场次复盘", "forecaster", "对同一输入快照、均已成功且观测基线一致的两条预报做指标与过程线对比；导出误差分析 CSV", "FR-21、FR-23、FR-24", "已实现；test_uc3_review 5 项；UI_E2E_OK checks=23 screenshots=1"),
    ("UC4", "管理模型与参数", "admin", "启动只读登记模型，运行期登记经真实模型服务校验的参数集版本；灰度/晋升/回滚与方案草稿/激活/停用/受控删除治理；不热改模型内核", "FR-09–FR-12", "已实现；tests/test_r4_rollout.py 4 项；tests/test_day27.py（方案治理）、tests/test_day28.py 与 tests/test_phase2.py（更正/初态）"),
    ("UC5", "数据质量巡检", "系统自动；inspector 确认", "导入时每行校验并生成质控告警；未澄清 P1 阻断关联场次签发；巡检员确认并留痕，不改观测", "FR-05–FR-08、FR-29", "已实现；tests/test_validator.py 与 tests/test_day28.py（质控）、test_qc_alerts；覆盖率 86%"),
    ("E-01", "自动调度与游标/排队初态校正", "schedule worker；chief", "到期槽位只生成 queued 预报；游标持久推进；blocked/exhausted 显式；chief 可校正 queued 任务初态", "FR-18–FR-20", "已实现；tests/test_phase2.py（调度）、tests/test_day28.py 与 tests/test_phase2.py（更正/初态）"),
    ("E-02", "监控、健康检查、审计与通知", "admin、inspector、系统", "日监控、/health、请求日志、哈希链审计、四类业务事件本地 outbox 与可选 webhook", "FR-29–FR-32", "已实现；tests/test_day27.py 与 tests/test_day29.py（审计/可观测）、tests/test_day28.py（通知）、tests/test_day28.py 与 tests/test_day29.py（监控/健康）"),
    ("E-03", "受控删除未使用方案", "admin", "仅非活动且无预报/回放/调度/初态校正历史的方案可删除，写墓碑与审计，不物理清除", "FR-11", "已实现；tests/test_day27.py（方案治理）、tests/test_day28.py 与 tests/test_phase2.py（更正/初态）"),
    ("E-04", "认证会话与四角色最小权限", "全部用户", "登录、会话、logout 撤销，服务端 RBAC 白名单，前端不承担授权责任", "FR-01–FR-04", "已实现；tests/test_backend.py（认证/RBAC）、UI 回归四角色 42 checks"),
  ], [1.0, 2.5, 2.1, 5.4, 2.0, 3.2], font_size=7.6)
  P(doc, "UC1 与 UC3 的差别在于时间语义：UC1 是“制作/回放并形成新的预报结果”，写任务与预报表；UC3 是“对已有两条成功预报做只读对比与导出”，不创建任务、不新增预报、不写审计。正因为二者边界清楚，课程新增的 compare/error-analysis 才没有被错误实现成“再算一次”。UC2 与 UC4 的差别在于对象：UC2 操作预报与产品，UC4 操作参数集版本、灰度与方案治理；二者都要求审计，但 UC2 的产生产品，UC4 的只改变治理状态。UC5 由系统自动产生质控告警，人的角色是确认与处置，不是“手工减少告警”。")
  H2("s43", "4.3 课程必做、选做与项目扩展")
  H3(doc, "4.3.1 必做功能 M1–M5")
  P(doc, "M1–M5 是课件第 44 页的必做功能，不是项目里程碑，也不是模块名。表 4-3 给出每项必做在系统中的落点、可验证结果与证据。")
  T(doc, "表 4-3 课件必做功能 M1–M5 对照", [
    "课件编号", "必做功能", "系统落点", "可验证结果与证据", "状态",
  ], [
    ("M1", "数据入库与质控", "POST /api/v1/ingestions、qc_alerts、rules.yaml；导入与校验同一服务路径", "批次/行/头/编码校验，有效观测入库；异常行隔离并逐行生成告警；tests/test_validator.py 与 tests/test_day28.py（质控）；UI 质控告警", "已实现"),
    ("M2", "预报流水线", "predictions 受理、forecast_worker、ModelEnginePort HTTP、结果/状态事务", "冻结快照、异步、同键幂等、真实 HTTP、有界重试；tests/test_day27.py（预报）、tests/test_day29.py（重试）；UI 起报/详情", "已实现"),
    ("M3", "结果管理", "forecast_points、forecast_metrics、products、CSV/JSON 导出、对比", "过程线/指标/状态可查；逐时段与误差分析两类导出；产品冻结不可变；tests/test_uc3_review.py 与 tests/test_day27.py、tests/test_day28.py（产品）、UI 对比/导出", "已实现"),
    ("M4", "方案管理", "param_sets、model_versions、schemes、scheme_revisions、scheme_schedules", "启动只读登记模型与冻结参数集；运行期登记经校验的参数集版本、灰度/晋升/回滚与历史冻结；方案草稿/激活/停用/回滚、受控删除、每流域至多一个 active；tests/test_r4_rollout.py、tests/test_day27.py（方案治理）；UI 方案管理", "已实现"),
    ("M5", "留痕", "audit_logs、idempotency_keys、request logs、产品/快照/过程线不可变触发器", "关键写命令同事务追加审计；哈希链校验；异常留痕可查；tests/test_day27.py 与 tests/test_day29.py（审计/可观测）与 verify_audit_chain.py", "已实现"),
  ], [1.1, 1.8, 4.3, 5.7, 3.6], font_size=7.8)
  H3(doc, "4.3.2 选做功能 O1–O4 的原义与裁剪")
  P(doc, "O1–O4 一律保留课件原义与原文名称。项目没有用“实时校正”去包装手工初态调整，也没有用“消息通知”去冒充“超警预警”；O2 已实现基于模拟流量阈值的超警自动判别、预警记录与通知，覆盖范围仍以模拟资料为限。表 4-4 同时列出 O1–O4 与扩展 E-01–E-04，便于评审区分课件要求与工程自选。")
  T(doc, "表 4-4 课件选做 O1–O4 与扩展 E-01–E-04 对照", [
    "编号", "原义/名称", "本项目实现", "裁剪、边界与未实现", "证据/要求",
  ], [
    ("O1", "实时校正", "未实现", "无滚动校正、无滚动误差外推、无修正后过程线；E-01 的初态校正只针对尚未计算（queued）的任务，由人发起且不改模型结构", "第 7 章 NFR/未覆盖风险；UC1 不宣称实时校正"),
    ("O2", "预警推送：超警自动判别 + 消息通知", "已实现（模拟流量阈值）", "预报成功落库时在 warnings.py 中按 YAML 阈值自动判别，写入不可删除 flood_warnings 与 outbox（四类业务事件含 flood_warning），可由 inspector 确认并留审计；仅 flow_m3s 模拟峰值与最高层级单条预警，不依赖真实遥测或外部报警平台，无短信/邮件/外部应急联动与渠道回执", "FR-31；tests/test_o2_warning.py；src/qinghe/warnings.py；第 6.2.9/6.6 节与附录 G"),
    ("O3", "集合预报", "未实现", "仅单成员确定性运行；无集合成员、概率/分位数产品", "第 7.6、9.2 节"),
    ("O4", "Web 界面（基础工作台）", "已实现", "四角色同源工作台：概览、场次、质控、监控、方案、起报/回放、详情/对比、产品、审计；无独立移动端，截图为无头 Edge 回归", "6.4 节；UI_E2E_OK checks=42 / 23"),
    ("E-01", "自动调度与游标/排队初态校正", "已实现", "mode=manual/daily/flood_season；到期槽位只创建 queued 预报；blocked/exhausted 显式；不自动重试已 failed 的预报；不是 O1", "FR-18–FR-20；图 5-5；tests/test_phase2.py（调度）"),
    ("E-02", "监控、健康检查、审计与通知", "已实现", "日监控、/health、请求日志、哈希链审计、通知重试；不接 Prometheus/外部告警平台，无 DLQ/人工重放 UI；通知通道与 O2 超警通知复用", "FR-29–FR-32；tests/test_day28.py 与 tests/test_day29.py（监控/健康）、tests/test_day28.py（通知）、tests/test_day27.py 与 tests/test_day29.py（审计/可观测）"),
    ("E-03", "受控删除未使用方案", "已实现", "仅 admin；删除前校验非活动、无预报/回放/调度/初态校正，写墓碑与审计；不物理清除", "FR-11；5.6.7；tests/test_day27.py（方案治理）"),
    ("E-04", "认证会话与四角色最小权限", "已实现", "无 SSO/MFA/组织架构；服务端白名单与密码/会话策略满足课程基线", "FR-01–FR-04；tests/test_backend.py（认证/RBAC）"),
  ], [1.0, 2.9, 1.7, 6.2, 4.5], font_size=7.6)
  H2("s44", "4.4 功能需求规格")
  P(doc, "功能需求统一编号为 FR-01–FR-32，按八个域组织。表 4-5 是需求总表，之后按域给出前置条件、主流程/后置条件与验收口径。FR 不是接口 operationId，也不是课件用例；一个 FR 可以由多个操作实现，反之一个操作也可能只覆盖 FR 的一部分（例如读取对比）。所有验收口径均可在 tests/、OpenAPI 或界面证据中找到落点。")
  FR_ROWS = FR_CATALOG
  FR_ROWS.clear()
  FR_ROWS.extend([
    ("FR-01", "认证", "登录与会话", "用户名/密码登录，服务端创建带角色的不透明会话；Cookie 仅 HttpOnly/Strict", "UC1–UC4；E-04", "tests/test_backend.py（认证/RBAC）；auth/login"),
    ("FR-02", "认证", "退出与撤销", "显式 logout 撤销当前会话；撤销后令牌立即失效", "E-04", "tests/test_backend.py（认证/RBAC）；auth/logout"),
    ("FR-03", "认证", "服务端角色授权", "每个应用操作按角色白名单判定；未登录 401、越权 403，不依赖前端隐藏", "UC1–UC5；E-04", "tests/test_backend.py（认证/RBAC）；x-required-roles"),
    ("FR-04", "认证", "身份查询与审计操作者", "提供当前身份；审计记录 actor_user_id、角色与操作", "UC1–UC5；E-04", "tests/test_backend.py（认证/RBAC）、tests/test_day27.py 与 tests/test_day29.py（审计/可观测）"),
    ("FR-05", "资料质控", "批次导入与幂等", "CSV 批次按来源/文件哈希幂等；表头/编码/行数/未知列校验；重复导入不重复入库", "UC5；M1", "tests/test_validator.py 与 tests/test_day28.py（质控）；ingestions"),
    ("FR-06", "资料质控", "观测入库与隔离", "有效观测写 observations；缺测/负值/乱序/间隔/范围等异常保留在隔离区，不覆盖原始数据", "UC5；M1", "tests/test_validator.py 与 tests/test_day28.py（质控）；1 个有效 + 2 个隔离批次"),
    ("FR-07", "资料质控", "质控规则识别与告警", "按 rules.yaml 识别缺失、负值、范围、时间回退、间隔异常；逐行生成告警并记 P1/P2", "UC5；M1", "tests/test_validator.py 与 tests/test_day28.py（质控）；5 条 P1 告警"),
    ("FR-08", "资料质控", "巡检确认与阻断", "inspector 可确认告警并附说明；确认只改告警状态/备注；未澄清 P1 阻断关联场次签发", "UC5；M1；O2 通知通道复用", "tests/test_validator.py 与 tests/test_day28.py（质控）；qc_alerts/{id}/acknowledge"),
    ("FR-09", "方案治理", "参数集版本登记与只读校验", "启动时读取 Git 中模型版本与冻结 YAML 并登记；允许 admin 运行期登记经真实模型服务校验的新参数集版本（幂等/冲突 409），已登记记录不可改删，不原地热改参数", "UC4；M4", "tests/test_day27.py（方案治理）；param_sets、model_versions"),
    ("FR-10", "方案治理", "方案草稿与版本", "admin 创建方案草稿并修订；模型/参数集/流域/调度定义绑定版本；只有 active 方案可起报", "UC4；M4", "tests/test_day27.py（方案治理）；schemes、scheme_revisions"),
    ("FR-11", "方案治理", "激活、停用、回滚与受控删除", "每流域至多一个 active；激活/停用/回滚写修订与审计；仅非活动且无使用历史的方案可删除并写墓碑", "UC4；M4；E-03", "tests/test_day27.py（方案治理）、tests/test_day28.py 与 tests/test_phase2.py（更正/初态）"),
    ("FR-12", "方案治理", "模型/参数读取与版本展示", "四角色可读取方案当前修订、模型版本、参数集元数据；返回 SHA-256 与来源，不泄露不受控真值", "UC4；M4", "tests/test_day27.py（方案治理）；schemes/{id}"),
    ("FR-13", "预报执行", "手工起报与冻结输入", "forecaster 以活动方案和场次/输入窗提交；冻结输入快照与方案修订/参数版本；返回 202 与 queued 预报", "UC1；M2", "tests/test_day27.py（预报）；POST /predictions"),
    ("FR-14", "预报执行", "历史回放", "forecaster 以既有成功预报的冻结输入快照发起重算；新预报保留 replay_of_forecast_id；同键幂等", "UC1；UC3；M2", "tests/test_day27.py（预报）；POST /predictions/replay"),
    ("FR-15", "预报执行", "异步执行与状态机", "worker 认领 queued→running；成功写 points/metrics/state_end 与 published 状态；重试耗尽或不可重试→failed", "UC1；M2", "tests/test_day29.py（重试）、tests/test_day27.py（预报）"),
    ("FR-16", "预报执行", "有界重试与错误持久化", "attempt_count 持久递增；默认总尝试 3 次（首次+2 次重试）；退避可配置；错误信息/错误码落库，不静默成功", "UC1；M2", "tests/test_day29.py（重试）"),
    ("FR-17", "预报执行", "结果读取与未状态", "四角色可读预报详情、逐时段过程线、指标、state_end；模型未完成时结果不可用，状态可信", "UC1–UC3；M2/M3", "tests/test_day27.py（预报）；forecasts/{id}"),
    ("FR-18", "调度初态", "方案调度定义与到期受理", "方案可定义 manual/daily/flood_season；ScheduleWorker 仅在到期且 waiting 时创建 queued 预报与 schedule_run；manual 不推进游标", "E-01；M2/M4", "tests/test_phase2.py（调度）；scheme_schedules"),
    ("FR-19", "调度初态", "游标、前序依赖与终态", "next_offset/next_due_at 持久推进；前序 queued/running 则等待，前序 failed 则 blocked 且 next_due_at=NULL，输入耗尽则 exhausted", "E-01", "tests/test_phase2.py（调度）；图 5-4 B"),
    ("FR-20", "调度初态", "排队任务初态人工校正", "chief 仅可对 queued 预报校正 state0 初态（WU/WL/WD/S/QS/QI/QG）与 reason；写 initial_state_adjustments 与审计；不修改参数集/方案；调整后的初态随 worker 计算生效", "E-01；UC1/UC2", "tests/test_day28.py 与 tests/test_phase2.py（更正/初态）；POST /forecasts/{id}/initial-state"),
    ("FR-21", "结果复盘", "预报对比（只读）", "compareForecasts 仅允许两条 succeeded、同一输入快照且观测基线一致的预报；返回两侧元信息/指标、指标差值与 40 点差值；只读，不写审计", "UC1–UC3；M3", "tests/test_uc3_review.py（5）；ui-e2e.json checks；只读操作"),
    ("FR-22", "结果复盘", "逐时段 CSV 导出", "按 period_index 升序导出 40 时段 model 结果；UTF-8 BOM/CRLF；只读，不建任务不写审计", "UC1–UC3；M3", "tests/test_uc3_review.py 与 tests/test_day27.py；forecasts/{id}/export"),
    ("FR-23", "结果复盘", "误差分析 CSV 导出", "导出 40 个时段 observed/sim/error/abs_error/rel_err 与指标汇总段（10 项 + na_reason）；只读", "UC3；M3", "test_uc3_review；ui-e2e.json CSV 头"),
    ("FR-24", "结果复盘", "前端复盘工作流", "详情页可读指标/过程线/未状态，选择另一条成功预报生成对比，显示指标差值/过程线/逐时段表，提供两类导出按钮", "UC1–UC3；O4", "ui-e2e.json（23 checks）、regression-ui（42 checks）"),
    ("FR-25", "产品", "复核退回", "chief 可将 succeeded 草稿退回并写意见；退回写 returned 状态与审计，不产生产品", "UC2；M3", "tests/test_day28.py（产品）"),
    ("FR-26", "产品", "首次签发与产品冻结", "chief 首次签发仅在无 open P1 时通过；同事务写 product JSON、SHA-256、issued 状态与审计；产品不可撤回/作废", "UC2；M3/M5", "tests/test_day28.py（产品）；products/{id}"),
    ("FR-27", "产品", "更正签发与链式追溯", "对已签发预报，chief 用另一 succeeded 新草稿再次签发；新产品的 supersedes_product_id 指向旧产品；旧产品保持只读", "UC2；M3/M5", "tests/test_day28.py 与 tests/test_phase2.py（更正/初态）；UI 更正截图"),
    ("FR-28", "产品", "产品只读查询与 JSON 下载", "四角色可读产品 JSON 与元数据；下载内容与 content_sha256 一致；产品表只允许 INSERT", "UC2；M3", "tests/test_day28.py（产品）；products/{id}/download"),
    ("FR-29", "治理", "审计追加与哈希链", "关键写命令在业务事务内追加 audit_logs；entry_hash 链式校验；审计接口按动作/实体/操作者过滤", "M5；E-02；UC5", "tests/test_day27.py 与 tests/test_day29.py（审计/可观测）；verify_audit_chain.py"),
    ("FR-30", "治理", "日运行监控", "按 Asia/Shanghai 自然日统计数据到达、缺测、预报成功、平均耗时、7 日滚动 DC；无样本返回空值而非虚构指标", "E-02；O2 监控与通知共用观测数据", "tests/test_day28.py 与 tests/test_day29.py（监控/健康）；monitoring/daily"),
    ("FR-31", "治理", "通知 outbox 与重试", "product_issued/qc_alert/forecast_failed/flood_warning 在同事务写 notifications(pending)；本地 JSONL 始终投递，配置 webhook/企业微信群机器人再投；逐渠道成功记录，失败重试且不回滚业务", "E-02；O2 超警通知", "tests/test_day28.py（通知）、tests/test_o2_warning.py（flood_warning）；notifications"),
    ("FR-32", "治理", "健康检查与请求日志", "GET /health 返回 database、param_registry、model_service 三项依赖检查，并附 notification_delivery、runtime、http_requests；请求带 request_id 并写 JSONL 日志", "E-02", "tests/test_day28.py 与 tests/test_day29.py（监控/健康）、tests/test_day28.py（通知）；health"),
  ])
  T(doc, "表 4-5 功能需求总表 FR-01–FR-32", [
    "编号", "域", "名称", "需求描述（可验证口径）", "映射", "验收/证据",
  ], [(a, b, name, desc, mapping, evidence) for a, b, name, desc, mapping, evidence in FR_ROWS], [1.0, 1.2, 2.1, 6.0, 1.5, 3.5], font_size=7.2)
  N(doc, "映射列中 UC1–UC5、M1–M5、O1–O4 均为课件口径；E-xx 为本项目扩展。M3 在课件的原文为结果管理，项目用 FR-17、FR-21–FR-28 承载其结果读取、复盘、导出与产品能力。")
  H3(doc, "4.4.1 认证与权限（FR-01–FR-04）")
  BL(doc,
    "FR-01 登录与会话。前置：系统已初始化至少一个账号且数据库可用。主流程：POST /api/v1/auth/login 校验用户名与密码；验证通过后生成随机令牌，数据库只写令牌哈希；响应设置 HttpOnly、SameSite=Strict 的 Cookie 并返回用户 id/username/role。后置：后续请求携带 Cookie 才能识别身份；密码错误不区分“用户不存在”与“密码错误”。验收：错误密码 401；正确登录返回角色；会话过期/撤销后受保护接口 401。",
    "FR-02 退出与撤销。前置：存在有效会话。主流程：POST /api/v1/auth/logout 将会话 revoked_at 置为当前时间。后置：该令牌立即失效，已撤销会话不可恢复。验收：logout 后同一 Cookie 再访问受保护接口 401；重复 logout 不产生第二个有效会话。",
    "FR-03 服务端角色授权。前置：请求已认证。主流程：FastAPI 依赖读取当前角色，与操作声明的 x-required-roles 比对；不匹配返回 403。后置：未授权请求不产生业务写入。验收：逐角色负向测试覆盖管理员不能起报/签发/确认告警、预报员不能签发、chief 不能改方案、inspector 不能删除；compare/error-analysis 等只读操作对四角色开放。",
    "FR-04 身份查询与审计操作者。前置：已登录。主流程：GET /api/v1/auth/me 返回当前用户；写命令生成的审计记录使用同一 actor_user_id 与 actor_role。后置：审计与操作者关联可按实体、动作、用户过滤。验收：以不同角色执行写操作后，审计中的 actor 与登录用户一致；系统/worker 事件以系统操作者标识记录。")
  H3(doc, "4.4.2 资料与质控（FR-05–FR-08）")
  BL(doc,
    "FR-05 批次导入与幂等。前置：inspector 或 admin 已登录；提供 CSV 文件与来源标识。主流程：校验表头、UTF-8 编码、时间列、未知列与行数；以 source_name + raw_sha256 判重；相同内容再次提交不重复入库。后置：登记 data_batches（含 SHA-256、state/imported_by/计数）与可审计结果。验收：同文件连续导入两次，第二次为幂等响应，不产生第二套观测/告警。",
    "FR-06 观测入库与隔离。前置：批次完成结构校验。主流程：逐行解析站点码、观测时间、列名与数值；有效行写 observations 并标记 value_status；异常行不写正式观测，批次保留 imported/partially_rejected/quarantined 事实与告警。后置：原始 CSV 字节不变，有效观测不被后续异常覆盖。验收：1 个正常批次与 2 个缺测/负值批次得到 1 条有效观测批次、2 个隔离批次；隔离批次不进入产品可用观测集。",
    "FR-07 质控规则识别与告警。前置：规则表来自 configs/qc/rules.yaml（只读）。主流程：逐行检测 missing_value（空值或 -999 缺测标记）、negative_value、range_violation、time_regression、interval_violation；每条命中生成 qc_alerts，带 event_id/obs_time/station/column、规则、P1/P2、状态、说明。后置：告警可被筛选、确认与审计。验收：当前种子资料触发 5 条 P1 告警（2 条 missing、1 条 negative、1 条 time_regression、1 条 interval_violation）；range_violation 仅登记在规则表，种子资料与实现路径未触发，报告中明确说明。",
    "FR-08 巡检确认与签发阻断。前置：存在 open 告警。主流程：inspector 调用确认接口写 acknowledged、备注、确认人与时间；只可确认关联场次的告警；确认不修改原始观测或告警事实。后置：未澄清 P1 阻断该场次的首次签发（409）；确认/说明被审计。验收：未确认 P1 时签发返回 409；确认后首签可成功；告警仍保留且显示已确认；inspector 越权确认非关联场次或其他角色确认返回 403。")
  H3(doc, "4.4.3 方案与模型（FR-09–FR-12）")
  BL(doc,
    "FR-09 模型与参数集登记、版本校验。前置：应用启动，Git 工作树中存在 configs/params/qinghe/*.yaml 与模型版本信息；运行期登记需要 admin 会话。主流程：启动时读取 YAML、计算 SHA-256 并登记 param_sets 与 model_versions；允许 admin 通过 POST /api/v1/param-sets 提交 name/version/yaml_content，校验参数名称与范围并经真实模型服务验证，在同一事务写不可变参数集记录、产物与审计；同版本同载荷幂等、同版本不同载荷 409。后置：已登记记录无 UPDATE/DELETE 路径，模型内核不热加载；新版本仅用于灰度/晋升后的方案绑定。验收：tests/test_r4_rollout.py 4 项覆盖校验、幂等/冲突、真实模型调用与冻结；对参数集的直接 SQL UPDATE/DELETE 被触发器拒绝。",
    "FR-10 方案草稿与版本。前置：admin 已登录。主流程：创建方案绑定 xaj 1.0.0、qinghe 与冻结参数集；方案初始为 draft；激活前均为草稿修订；每次创建/修订记录 revision、status、schedule_mode 与快照。后置：draft 方案不能被起报。验收：创建后的方案只读可见但不进入活动方案列表；起报接口对非 active 方案返回 409/422；修订号单调递增。",
    "FR-11 激活、停用、回滚与受控删除。前置：admin；方案/修订存在。主流程：激活前校验同流域没有其他 active；激活改为 active 并写 scheme_revisions/审计；停用改为 inactive 并写审计；回滚以新修订恢复历史定义；删除仅允许 inactive 且不存在预报、回放、调度与初态校正引用，写 scheme_deletions 墓碑与审计。后置：活动方案至多一个；删除不物理清除数据，历史修订仍可审计。验收：激活第二个方案时旧方案自动停用/冲突规则符合实现；删除活动方案、有预报方案失败；删除未使用草稿成功且 list 接口不再返回但审计可查；UI 方案管理显示状态与回滚。",
    "FR-12 方案/模型/参数读取与版本展示。前置：任意已登录角色。主流程：GET 方案列表/详情/调度状态与模型、参数集元数据；返回当前 revision、活动状态、调度模式与版本引用。后置：不暴露参数真值到浏览器以外的未授权路径，不修改任何状态。验收：方案管理页显示两个方案、修订与状态；调度 GET 对 admin/forecaster/chief 可用、inspector 越权时为 403；详情读取与数据库记录一致。")
  H3(doc, "4.4.4 预报执行（FR-13–FR-17）")
  BL(doc,
    "FR-13 手工起报与冻结输入。前置：forecaster；活动方案存在；场次可读。主流程：POST /api/v1/forecasts（或项目路由 /api/v1/predictions）提交方案、场次与输入范围；服务端校验场次、冻结输入快照（含 payload 与 SHA-256）、方案修订/参数版本；同一 Idempotency-Key 与载荷返回同一任务；插入 forecasts(queued) 与必要审计。后置：返回 202 与 forecast_id；尚未产生结果。验收：队列任务不直接变 succeeded；重复同键请求不重复创建；并发/冲突请求有明确 4xx/幂等返回；快照不可再改。",
    "FR-14 历史回放。前置：forecaster；源预报存在且已完成输入冻结。主流程：POST /api/v1/forecasts/{id}/replay 复制源预报快照/方案修订/参数版本；新 forecast 记录 replay_of_forecast_id；同键幂等。后置：新预报独立执行，不覆盖源预报，不重写源快照。验收：回放生成新 forecast_id，replay_of 指向源；两份预报的 snapshot_id 相同；回放不改变原预报状态或产品。",
    "FR-15 异步执行与状态机。前置：queued 预报存在且 worker 运行。主流程：worker 以原子条件更新认领（queued→running）；调用 ModelEnginePort HTTP 模型服务；成功后在同一事务写 forecast_points、forecast_metrics、state_end JSON、forecast 状态与结果可用标志；不可重试或重试耗尽写 failed+错误。后置：succeeded 预报才有完整 40 点/指标；failed 保留原因，不产生产品。验收：测试覆盖 queued→running→succeeded、→failed（不可重试）、重试后成功、重试耗尽、worker 重启后 attempt_count 延续；模型服务错误码被显式上报。",
    "FR-16 有界重试与错误持久化。前置：worker 捕获到瞬时模型/网络错误。主流程：attempt_count 持久递增；若未超过 QINGHE_FORECAST_MAX_RETRIES+1 则按退避回到可再次认领状态；超限 failed。任何异常都写错误码/错误信息，不能把失败结果当成功。后置：同一任务不因进程重启获得额外重试预算；监控统计可区分成功/失败。验收：默认总尝试 3 次；after-restart 测试保持计数；退避可配置并有上界；测试验证无“静默 succeeded”。",
    "FR-17 结果读取与未状态。前置：已登录；预报存在。主流程：GET 预报详情/过程线/指标/未状态；未完成或失败时按状态返回可用部分或明确不可用；读取不创建任务、不写库（除访问日志）。后置：详情只读且与数据库一致。验收：queued/running 时前端不展示伪造指标；succeeded 后返回 40 时段与指标；GET 不新增 forecast/audit 业务记录；模型 state_end 的 WU/WL/WD/S/QS/QI/QG 可读。")
  H3(doc, "4.4.5 调度与初态（FR-18–FR-20）")
  BL(doc,
    "FR-18 自动调度与到期受理。前置：admin 已为方案设置调度定义；schedule worker 运行；current time 到达 next_due_at 且 state=waiting。主流程：读取方案当前修订与参数版本，检查前序预报状态；冻结输入窗新快照；创建 queued 预报（产出）与 schedule_runs(created/skipped)；审计；同事务写通知 outbox（适用时）。后置：调度只创建 queued 任务，不绕过 ForecastWorker，不直接改 succeeded。验收：manual 方案不创建调度槽位；模式为 daily/flood_season 时按日/汛期窗口处理；到期且前序成功才生成；测试覆盖等待、成功、跳过与前序失败。",
    "FR-19 游标、前序依赖与终态。前置：调度 worker 持有方案调度状态。主流程：检查前序预报；若前序 queued/running 则保持 waiting 不推进；若前序 failed 则置 blocked（PREDECESSOR_FAILED）且 next_due_at=NULL；若 offset+lead_periods 超过输入末端则 exhausted（INPUT_EXHAUSTED）；成功生成槽位后 next_offset 增加 lead_periods、next_due_at 顺延。后置：游标与状态持久化，重启后不丢；blocked/exhausted 不自动恢复，由人工新起报/回放或重新激活处理。验收：state 转换、next_due_at 为空、下一槽位不重复；冻结环境容器调度实测 next_offset 从 0 推进到 4、next_due_at 顺延一天。",
    "FR-20 排队任务初态人工校正。前置：chief；目标预报 queued（未认领），权限命中。主流程：请求体仅含 state0（ForecastState：WU/WL/WD/S/QS/QI/QG）与 reason（去除首尾空白后 2–500 字符），additionalProperties=false；服务端校验初态取值合法；写 initial_state_adjustments（before/after、approved_by、request_id）与审计；仅更新 queued 任务的待执行初态。后置：不修改 16 个模型参数、方案/参数集与原始资料；已 running 或终态的任务不接受排队初态校正（初态校正不改变已登记参数；模型参数版本由 登记/灰度治理控制），需以重新起报/回放处理。验收：queued 可校正且 worker claim 使用新初态；非 queued 返回 409；forecaster/admin/inspector 越权 403；校正与审计一一对应；测试 tests/test_day28.py 与 tests/test_phase2.py（更正/初态）。")
  H3(doc, "4.4.6 结果、对比与导出（FR-21–FR-24）")
  BL(doc,
    "FR-21 预报对比（只读）。前置：任意角色；预报 baseline 与另一条预报均存在。主流程：GET /api/v1/forecasts/{id}/compare?other_id=... 校验两条均 succeeded、snapshot_id 一致、关联场次与观测基线一致；返回两侧元信息（方案/修订/事件/快照/指标）、指标差值与 40 点差值（模拟/观测/差值）。后置：只读，不写业务表/不产生新预报/不追加审计；失败组合返回 409/422 明确原因。验收：tests/test_uc3_review.py 5 项覆盖 compare 成功（不同活动方案差值为负/正且两侧冻结来源正确）、identical replay 生效组合法且只读、时间线/观测基线不一致拒绝、queued 拒绝与非法 other_id；UI 对比 23 checks。",
    "FR-22 逐时段 CSV。前置：预报 succeeded。主流程：GET /api/v1/forecasts/{id}/export 按 period_index 升序输出 40 行（含模拟/实测/降雨/水源/土壤水等列），UTF-8 BOM、CRLF；只读。后置：不产生新任务、不写审计。验收：导出列头与点数正确；相同请求重复导出内容一致；不存在运行时写参数。",
    "FR-23 误差分析 CSV。前置：预报 succeeded 且有观测基线。主流程：GET /api/v1/forecasts/{id}/error-analysis（format=csv，默认 csv，响应 text/csv）输出逐时段误差段与指标汇总段；error_q = sim_q − observed_q；缺失值给 na_reason；只读。后置：不产生新预报、不写审计。验收：test_uc3_review 第 4 项覆盖 CSV 响应头/UTF-8 BOM/40 行、指标段、逐行等式与只读；UI_E2E_OK 下载文件 3644 B、UTF-8 BOM、CRLF，含 40 时段 + 10 项指标 + na_reason；表头与 checks 逐项一致。",
    "FR-24 前端复盘工作流。前置：任一已登录角色（以 forecaster 为主）；详情页有一条 succeeded 预报，且至少另一条 succeeded 同快照预报。主流程：选择对比基准、生成对比；展示基准/对比两侧元信息、指标差值、对比过程线与逐时段表；提供导出 CSV/误差分析 CSV 按钮；无可用对比时给出提示而不报错。后置：前端只发只读 GET 与下载，不直接调模型/数据库。验收：ui-e2e.json 23 checks 通过；regression-ui 42 checks 通过；历史差异/空状态/错误分支有界面证据。")
  H3(doc, "4.4.7 产品签发与更正（FR-25–FR-28）")
  BL(doc,
    "FR-25 复核退回。前置：chief；预报 succeeded 且为 draft；无产品。主流程：POST /api/v1/forecasts/{id}/return 写意见；发布状态变 returned，写审计；不生成产品；预报结果仍可读。后置：退回后该预报不可直接签发，需要新起报/回放。验收：returned 后再次 issue 返回 409；审计记录 actor/原因；非 chief 403。",
    "FR-26 首次签发与冻结。前置：chief；预报 succeeded、draft、同场次无未澄清 P1；无该预报产品。主流程：事务写 products（product_id、forecast_id UNIQUE、content_json、content_sha256、opinion、audit_id、supersedes_product_id=NULL）；发布状态 issued；同事务写审计 PRODUCT_ISSUED 与 outbox product_issued。后置：产品不可 UPDATE/DELETE；重复签发 409；产品 JSON 只读。验收：tests/test_day28.py（产品）覆盖成功、P1 阻断、非 succeeded/已签发冲突、非 chief；products 表不可变触发器；content_sha256 与下载内容一致。",
    "FR-27 更正签发与链式追溯。前置：chief；原预报已 issued 且已有产品；同一场次另有一条 succeeded 草稿（由新起报/回放产生）。主流程：对新预报执行签发；产品 supersedes_product_id 指向旧产品；旧产品保持原样；审计 PRODUCT_CORRECTION_ISSUED；通知 product_issued。后置：同一场次形成线性新→旧链，不覆盖旧产品、不产生第二份同预报产品。验收：tests/test_day28.py 与 tests/test_phase2.py（更正/初态）覆盖链式 supersedes、UI 更正截图显示“被更正的前序产品”；不允许对已签发预报直接更正（只能新预报再签发）；不存在撤回/作废接口。",
    "FR-28 产品只读查询与下载。前置：任意已登录角色。主流程：GET 预报详情附带产品；GET /api/v1/products/{id}、GET .../download 读取产品 JSON；下载头与 content_sha256 可核对。后置：只读，不触发重算、不修改发布状态、不追加审计。验收：产品 JSON 含冻结过程线、指标、版本与快照引用；下载内容哈希一致；产品表 UPDATE/DELETE 被触发器拒绝；退回/签发/更正审计与产品可互查。")
  H3(doc, "4.4.8 治理与可观测（FR-29–FR-32）")
  BL(doc,
    "FR-29 审计追加与哈希链。前置：任意写命令。主流程：服务层在业务事务内追加 audit_logs：actor、动作、实体类型/ID、from_state→to_state、reason、details、request_id、occurred_at、prev_hash、entry_hash；entry_hash 链式生成，可按顺序校验。后置：审计只追加，不可修改/删除；GET /api/v1/audit-logs 支持过滤与分页，仅 admin。验收：tests/test_day27.py 与 tests/test_day29.py（审计/可观测）覆盖链校验与篡改检测；verify_audit_chain.py 成功；系统/worker 事件也有审计。",
    "FR-30 日运行监控。前置：admin/inspector；查询日期可指定。主流程：按 Asia/Shanghai 自然日统计数据到达率（已观测且非拒绝 ÷ 应入库观测单元）、缺测数（value_status=missing 的入库观测单元）、预报成功率、平均任务耗时、7 日滚动 DC（非空日平均）；无样本返回空而非 0 或虚构。后置：只读。验收：tests/test_day28.py 与 tests/test_day29.py（监控/健康）覆盖空数据与有数据两种；UI 监控页显示“无样本返回空值”与通知健康；统计口径在界面可见。",
    "FR-31 通知 outbox 与重试。前置：业务事件产生（product_issued/qc_alert/forecast_failed/flood_warning）；同一事件幂等唯一。主流程：在业务事务内写 notifications(pending)；OperationsWorker 轮询 dispatch；本地 JSONL 始终投递，若配置 QINGHE_NOTIFICATION_WEBHOOK_URL 或 QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL 则再 POST 相应 webhook；每渠道成功记入 delivered_channels_json，全部成功→delivered；失败→failed 并设置 next_attempt_at=now+retry_seconds；按固定间隔重试，无最大次数硬上限。后置：投递失败不改变业务状态、不回滚已签发产品；不接短信/邮件等第三方网关，企业微信群机器人只作通知出口、无接收端回执确认。验收：tests/test_day28.py（通知）与 tests/test_o2_warning.py（flood_warning）覆盖本地成功、webhook 成功、企业微信文案、失败重试与幂等唯一；UI 监控显示已送达/待投递/待重试失败/最早未送达；/health 暴露健康。",
    "FR-32 健康检查与请求日志。前置：无认证要求（仅返回摘要，不泄露敏感信息）。主流程：GET /health 返回 database、param_registry（参数登记及校验和）、model_service（模型依赖）三项依赖检查，并附 notification_delivery、runtime、http_requests 的概要；任一检查非 ok 时整体为 degraded。每个请求中间件写入 request_id、方法、路径、状态码、耗时。后置：日志可按 request_id 关联审计；错误有明确 4xx/5xx 与结构化 detail。验收：tests/test_day28.py 与 tests/test_day29.py（监控/健康）、tests/test_day28.py（通知）与 UI 回归通过；日志位于 QINGHE_LOG_DIR（默认 <业务库目录>/logs）下 access.jsonl 与 model-calls.jsonl；不记录密码与 Cookie 明文。")
  H2("s45", "4.5 数据流模型")
  P(doc, "图 4-2 为 0 层数据流图（上下文图），只展示系统边界、外部实体与跨边界数据流；图 4-3 为 1 层数据流图，把系统分解为 P1–P8 八个处理过程，并在每个过程下方标注其直接写入/读取的主要数据存储 D1–D6。为避免把审计链、幂等键和通知 outbox 画成难以阅读的“每命令一箭头”，这两个图只画主要业务流，完整事务边界见 5.6 与表 5-6。")
  F(doc, "fig4-2-dfd0-context-v3.png", 15.0, "图 4-2 数据流图（DFD-0）：系统边界与外部实体", "来源：依据现行 FastAPI 路由、服务与通知实现绘制（report/assets/fig4-2-dfd0-context-v3.png）。")
  F(doc, "fig4-3-dfd1-v3.png", 15.6, "图 4-3 一层数据流图（DFD-1）：八个处理过程与六个主要数据存储", "来源：依据 src/qinghe 服务层与 storage.py 绘制。角色在各过程框内标注；外部实体见 DFD-0。")
  P(doc, "读图要点：D1 批次/观测/质控告警位于资料域，由 P1 写入；D2 模型版本/参数集/方案修订/墓碑由 P2 写入，P3 读取活动方案与调度定义；D3 输入快照/预报/过程线/指标/未状态由 P4 写入，P5/P6/P7 读取；D4 产品/签发意见/审计/通知 outbox由 P5/P7 在同事务写入；D5 幂等键/请求日志/审计链/JSONL 日志贯穿所有写命令；D6 调度定义/游标/初态校正由 P2/P3 写入。P6（对比与两类导出）以及产品/预报只读查询只读 D3/D4，不写业务表、不建任务、不追加审计。")
  P(doc, "图中未出现的组件同样重要：没有消息队列（通知是数据库 outbox 表 + JSONL 文件）、没有 API 网关（单进程 FastAPI）、没有第三方推送网关（企业微信群机器人作为可选 webhook 外部渠道，不在系统内部建模）；运行期参数登记由应用与数据库持久化实现，不是独立注册中心。模型服务 :8001 是独立进程，通过受控 HTTP 与内部令牌访问，只读取请求中的版本引用与输入数组，不直连业务数据库；这也是“App 与模型不共享数据库连接”这条部署约束的来源。")
  H2("s46", "4.6 非功能需求与裁剪")
  P(doc, "非功能需求按课件第 14 页六类映射为 NFR-01–NFR-13。每项写“目标—实现/实测—裁剪与验证”，不把规划值写成已完成值。性能与时效的测量环境为本地开发机（Windows、SQLite、独立模型进程）；可用率、容量与长稳没有做生产级验收，均明确裁剪。")
  T(doc, "表 4-6 非功能需求（课件六类）与实测/裁剪", [
    "编号", "类别", "目标", "实现与实测（2026-12-31 本地）", "裁剪/验证状态",
  ], [
    ("NFR-01", "性能", "单次 40 时段预报 ≤5 min", "模型小规模数值计算；本机全链路 126–139 ms（UI 回归任务耗时字段，含历史回放）；异步不阻塞请求", "已满足并有界面/日志证据；本机结果不代表生产容量"),
    ("NFR-02", "性能", "事件循环不被长计算阻塞", "起报返回 202，计算在独立 worker/模型进程；快照冻结与事务写入在短事务完成", "已实现；并发压测未做"),
    ("NFR-03", "时效", "整点数据 10 min 内入库", "CSV 手工导入可在秒级完成；没有整点调度自动入库/收件箱监听器（QC_INBOX_DIR 仅为配置预留/可选导入目录）", "裁剪：手工导入；未验收整点自动时效"),
    ("NFR-04", "时效", "UI 1 s 轮询直到终态；自动调度按期", "工作台 1 s 轮询预报状态与通知投递；ScheduleWorker 轮询间隔可配置；调度实测游标 0→4", "已实现；长稳时钟漂移未验收"),
    ("NFR-05", "可用", "可用率 ≥99.9%", "单机部署，/health 与备份恢复增强；无多副本/故障转移/长稳监控", "移出验收范围（见附录 G）；不作生产 SLA 承诺"),
    ("NFR-06", "可用", "失败可恢复、不丢业务", "queued/failed 持久；重试计数持久；备份/恢复脚本；通知 outbox 不回滚业务；SQLite WAL/外键", "自动化验证覆盖失败/重试/恢复脚本；未见 prod failover"),
    ("NFR-07", "安全", "认证、会话与最小权限", "PBKDF2 210,000、会话 30 min、HttpOnly/Strict Cookie、服务端 RBAC、401/403", "已实现并测试；无 MFA/SSO/组织权限"),
    ("NFR-08", "安全", "输入校验、注入与默认口令防护", "Pydantic 校验、参数化 SQL、CSV 结构校验、启动时要求替换默认口令", "已实现；安全渗透/依赖扫描未做"),
    ("NFR-09", "安全", "模型服务隔离与内部令牌", "独立进程 :8001；X-Internal-Token；App 不共享模型数据库连接；浏览器不直连模型", "已实现；宿主机网络隔离/密钥轮换未做"),
    ("NFR-10", "审计", "关键操作可追溯、不可抵赖", "同事务 audit_logs 哈希链、幂等键、产品/快照/过程线不可变触发器、请求 ID", "已实现并测试；审计仅 admin 可读"),
    ("NFR-11", "审计", "审计留痕 ≥5 年", "审计只追加、无 TTL/保留期任务、无强制冻结基线/清理策略；备份可保留", "移出验收范围（见附录 G）；审计只追加，无强制 5 年保留策略"),
    ("NFR-12", "可维护", "改配置不改代码", "参数/规则/模型版本 YAML；33 个 QINGHE_* 环境变量（Settings 27 项 + 预警阈值路径 1 项 + 启动/模型服务 5 项）；各配置项逐项映射", "部分：参数集可运行期登记并经灰度生效；模型内核与部分规则仍需启动加载，非全面热更新"),
    ("NFR-13", "可维护", "结构清晰、可测试、可部署", "分层模块、109 测试/60 subtests、86% 覆盖率、OpenAPI/README/Compose/脚本、结构化日志", "已实现；部分异常/并发分支未覆盖；远端托管 CI 双作业通过"),
  ], [1.15, 1.0, 3.0, 6.1, 4.3], font_size=7.5)
  P(doc, "六类 NFR 的结论并不都是“达标”。性能（NFR-01/02）与安全（NFR-07–09）有直接测试或实现证据；时效（NFR-03/04）只实现了手工导入与轮询调度，尚未完成整点自动入库；可用（NFR-05/06）具备单机恢复，但 99.9% 可用率移出验收范围；审计（NFR-10/11）具备不可变链，五年保留期同步移出验收范围；可维护（NFR-12/13）环境变量可调多数运行参数，参数集版本可运行期登记并经灰度生效，但模型内核与部分规则仍非热更新。报告把这些裁剪写进正文，而不是只在附录里脚注，是为了让评审能够准确判断系统成熟度。")
  H2("s47", "4.7 架构约束")
  P(doc, "架构约束来自课程范围、部署环境与工程可靠性要求。表 4-7 的 C1–C10 是后续设计必须遵守的规则；违背其中任何一条，即使功能可用也不视为合格实现。")
  T(doc, "表 4-7 架构约束与实现落点", [
    "编号", "约束", "原因/故事", "实现落点与验证",
  ], [
    ("C1", "模块化单体 + 独立模型服务，不拆微服务/不引入 MQ", "课程规模与部署环境有限；异步用数据库持久 outbox 与 worker 已足够，新增中间件会扩大故障面", "src/qinghe 分层；src/qinghe/model_service.py 独立 :8001；forecast_worker/operations_worker 轮询；架构图 5-1"),
    ("C2", "应用库与模型服务不共享数据库连接", "防止模型代码绕过业务状态机与审计", "模型服务只收版本引用与输入数组；App 通过 HTTP 单向调用；表 5-4"),
    ("C3", "参数集版本化与冻结引用", "避免结果无法追溯到参数；防止评审期间数值漂移", "param_sets/model_versions 无更新/删除触发器；只允许登记新版本，规则/历史预报冻结；6.6 明确不热加载模型内核"),
    ("C4", "同一事务写业务状态、审计、幂等键与 outbox", "避免成功了一半、失败无痕", "5.6.1–5.6.4；tests/test_day27.py 与 tests/test_day29.py（审计/可观测）/tests/test_day28.py（通知）"),
    ("C5", "产品、快照、过程线、指标、审计只追加；可更正不可覆盖", "签发必须不可变；更正必须保留链", "SQLite triggers（28 个）；products 自关联 supersedes；tests/test_day28.py（产品）"),
    ("C6", "服务端授权，前端不承担权限判定", "避免隐藏按钮被绕过", "x-required-roles 与依赖注入；FR-03；表 4-1"),
    ("C7", "对比与两类导出只读", "统计/复盘不应改变业务状态", "compareForecasts/getForecastErrorAnalysis/export 为只读；标注 no-store；UI 说明"),
    ("C8", "通知不改变业务成功条件；覆盖四类业务事件", "通知失败不能回滚已签发产品；超警通知由业务主事务同事务入 outbox", "outbox 异步；本地 JSONL+可选 webhook/企业微信群机器人；FR-31；6.6"),
    ("C9", "数值内核保持固定输出契约，不因业务需求改算法", "模型精度必须以一期基线为准；业务改动不能引入数值回归", "src/xaj 与 src/qinghe/model_service.py；表 2-3/2-4；第 2 章"),
    ("C10", "单流域、四角色、小规模数据，不做多租户/高可用/长稳验收", "课程与部署范围；避免把有限时间花在与验收无关的复杂度", "数据模型与 Compose；99.9% 与 5 年保留在 7.6/9.2 裁剪说明"),
  ], [0.9, 4.3, 5.2, 5.6], font_size=7.7)
  H2("s48", "4.8 业务时间线与状态")
  P(doc, "业务时间线把“资料—质控—方案/调度—预报—复核—签发—更正/利用”串成一条可审计链。图 4-4 是依据实际业务对象绘制的泳道图：资料和质控是输入前提，预报是异步任务，复核与签发以草稿/已签发状态区分，产品签发后不可撤回、只能以新产品链式更正。")
  F(doc, "fig4-4-business-flow-v3.png", 15.4, "图 4-4 从资料到正式产品的业务时间线", "来源：依据现行实现绘制（report/assets/fig4-4-business-flow-v3.png）；箭头表示业务对象与状态流转，不是消息队列拓扑。")
  P(doc, "时间使用 Asia/Shanghai（UTC+8）。观测时间在 CSV 中以 ISO 8601 带时区或可解析本地时间给出，数据库统一保存 UTC，界面向用户展示本地时间；调度槽位 next_due_at 与日监控按 Asia/Shanghai 自然日计算。预报时域为 40 个 6 小时时段；事件场次的结束时间由 data/golden/events_index.csv 固定，不随运行日变化。首次签发只能发生在预报 succeeded 之后、且同场次无未澄清 P1；签发后状态从 draft→issued；更正签发不改变旧产品，而是以新预报生成新产品并让 supersedes_product_id 指向旧产品；退回草稿→returned，之后该预报不可再签发。")
  T(doc, "表 4-8 业务对象状态与时间约束", [
    "对象/阶段", "状态或时间量", "进入条件/迁移", "时间口径/约束",
  ], [
    ("预报任务", "queued → running → succeeded/failed", "起报/回放/调度创建 queued；worker 原子认领 running；成功冻结结果；不可重试或耗尽 failed", "worker 轮询间隔可配；重试退避有界；无状态穿越（failed 不能自动回 queued）"),
    ("发布状态", "draft → issued；draft → returned", "首签要求 succeeded+draft+无未澄清 P1；chief 退回写 returned；退回后不可签发", "首签与产品插入同事务；产品签发后无撤回/作废；更正使用新预报"),
    ("产品链", "product A ← supersedes_product_id → product B", "对已签发场次的新 succeeded 草稿再次签发；链式指向旧产品", "递增值不可覆盖；SHA-256 内容寻址；不设产品草稿状态"),
    ("方案", "draft → active ↔ inactive → 墓碑", "admin 激活/停用/回滚/受控删除；每流域至多一个 active；删除要求未使用", "激活即初始化游标（如适用于调度）；修订单调递增并审计"),
    ("调度状态", "waiting → exhausted；waiting → blocked", "前序 queued/running 则等待；前序 failed→blocked(next_due_at=NULL)；offset 超输入末端→exhausted", "成功槽位推进 next_offset/next_due_at；blocked/exhausted 不自动恢复"),
    ("通知", "pending → delivered / failed（可按间隔重试）", "业务事务写 pending；OperationsWorker 投递；本地 JSONL 始终启用，webhook 可选；全部配置渠道成功 delivered", "重试固定间隔、无最大次数硬上限、无 DLQ；不影响已提交业务"),
    ("观测与告警", "batch imported/partially_rejected/quarantined；alert open/acknowledged", "CSV 校验与逐行规则检测；有效观测入库，异常隔离并生成告警；inspector 仅确认", "原始字节不改；P1 未澄清阻断签发；确认/说明留痕"),
  ], [1.7, 3.5, 5.8, 5.2], font_size=7.6)
  H2("s49", "4.9 需求追踪矩阵")
  P(doc, "表 4-9 以 FR 域为行，串起课件 UC/M/O/E、设计位置、测试与证据。该矩阵不是替代详细规格，而是确保每一条需求至少有一个可检查的落点；找不到落点的需求不会被写成“已实现”。")
  T(doc, "表 4-9 需求追踪矩阵", [
    "FR 域", "课件映射", "设计/ADR", "实现位置", "验证证据",
  ], [
    ("FR-01–FR-04 认证", "UC1–UC5；E-04", "ADR-05；5.7 安全", "api.py auth、auth.py、sessions 表、前端登录", "tests/test_backend.py 的 auth/session/RBAC/health 用例；UI 四角色（图 6-1）"),
    ("FR-05–FR-08 资料质控", "UC5；M1", "5.6.8；ADR-03", "ingestion.py、qc.py、qc_alerts、rules.yaml", "tests/test_validator.py（5）、tests/test_backend.py 的 FrozenValidatorParity（2）与告警/批次用例、tests/test_day28.py 的 Alert/Inbox 用例；图 6-8"),
    ("FR-09–FR-12 方案治理", "UC4；M4；E-03", "5.6.7；ADR-02", "governance.py、scheme_revisions、scheme_deletions、model_versions", "tests/test_day27.py 的 SchemeGovernanceTests（4）、tests/test_scheme_delete.py（3）、tests/test_phase2.py 的 AdjustmentTests（2）；图 6-2"),
    ("FR-13–FR-17 预报执行", "UC1；M2", "5.6.1–5.6.3；ADR-01/06", "forecasting.py、forecast_worker.py、providers、model_service.py", "tests/test_day27.py 的 ForecastSuccess/Failure（5）、tests/test_day29.py 的 RetryForecastTests（3）、tests/test_backend.py 的 ModelServiceContractTests（6）"),
    ("FR-18–FR-20 调度初态", "E-01；M4", "5.6.5；ADR-04", "scheduler.py、scheme_schedules、schedule_runs、initial_state_adjustments", "tests/test_phase2.py 的 ScheduleTests（3）与 AdjustmentTests（2）；游标 0→4 冻结环境容器实测；图 5-5"),
    ("FR-21–FR-24 复盘与导出", "UC3；M3", "5.6.9；ADR-08", "forecasting.py compare/error-analysis、导出、前端对比", "tests/test_uc3_review.py（5）；UI 23 checks；图 6-3/6-6"),
    ("FR-25–FR-28 产品签发更正", "UC2；M3/M5", "5.6.4；ADR-07", "products.py、products 表、supersedes 链、审计", "tests/test_day28.py 的 ProductWorkflowTests（5）；UI 签发/更正；图 6-7"),
    ("FR-29–FR-32 治理", "M5；E-02；O2 自动判别与通知", "5.6.5–5.6.6；ADR-09", "audit.py、monitoring.py、notifications.py、warnings.py、request logging、health", "tests/test_day27.py 审计、tests/test_day29.py ObservabilityTests（2）、tests/test_day28.py AlertAndMonitoringTests（3）/InboxAndNotificationTests（2）、tests/test_o2_warning.py（6）、tests/test_backend.py health；图 6-9/6-10；verify_audit_chain"),
  ], [2.6, 1.8, 2.2, 4.3, 5.3], font_size=7.6)


def chapter5(doc):
  H1("ch5", "第5章 系统设计")
  P(doc, "本章回答“系统如何被设计成可审计、可恢复、可验证的形状”。与需求章不同，设计章不只说做什么，还要说明为什么选择这些机制、放弃了哪些常见但当前范围不需要的机制。全部设计以现行代码、27 张表/28 个触发器、44 个 OpenAPI 操作和 Compose 两服务拓扑为准；图中的每个箭头都能在实现中找到对应代码或事务。")
  H2("s51", "5.1 架构决策与总体结构")
  P(doc, "设计遵循一条总原则：用数据库事务、状态机和不可变记录承载业务不变量，不引入与课程规模不匹配的中间件。表 5-1 汇总 9 项架构决策；其中 ADR-02、ADR-04、ADR-07 是后段质量加固的核心，分别对应冻结输入、调度/通知可靠性和产品不可变。")
  T(doc, "表 5-1 架构决策记录（ADR）", ["编号", "决策", "理由", "代价与边界"], [
    ("ADR-01", "分层模块化单体 + 独立模型服务", "业务在一个进程内保持事务和部署简单；数值计算隔离到 :8001 独立进程，可单独测试和替换。", "模型服务不共享业务库、不承载业务规则；无独立扩缩容/多副本。"),
    ("ADR-02", "冻结参数/模型版本 + 版本化方案", "结果要能追溯到参数 YAML 的 SHA-256、模型版本和输入快照；避免运行中数值漂移。", "模型内核只能随仓库启动登记；参数集新版可由 admin 运行期登记但需经真实模型服务校验、灰度/晋升后生效，不原地热改。"),
    ("ADR-03", "SQLite WAL + 显式 BEGIN IMMEDIATE 事务 + 外键/CHECK", "单机小数据量下事务足够；服务层用显式事务把业务变更、审计、幂等与 outbox 一起提交；外键、CHECK、不可变触发器把关键不变量放到数据库兜底。", "无 Repository/ORM 抽象，SQL 直接写在服务模块中；无主从/分库分表；写并发受 SQLite 单写者限制；适用于单实例。"),
    ("ADR-04", "数据库持久任务 + 进程内轮询 worker", "用 queued 预报、schedule_runs、notifications 三张持久表替代 MQ；故障后任务仍在库中。", "轮询带来秒级延迟；无 leader 选举，按单实例设计；不做跨实例抢占。"),
    ("ADR-05", "服务端会话 + 角色 RBAC", "浏览器只持有 HttpOnly、SameSite=Strict 的会话 Cookie；每次写操作服务端校验 x-required-roles。", "无 JWT/SSO/MFA；会话与进程同为单机；生产需外部访问控制与 TLS。"),
    ("ADR-06", "异步预报 + 有界重试 + 显式状态机", "HTTP 202 先落任务的 queued 状态，worker 再调模型；瞬态失败按次数上限重试，避免阻塞请求与静默丢失。", "无自动扩缩容；failed 不自动回 queued，需人工重新起报/回放；轮询式进展。"),
    ("ADR-07", "不可变产品 + 更正链", "产品只在首次/更正签发时插入，带内容 SHA-256 与 supersedes_product_id；旧产品不覆盖、不撤回。", "没有产品草稿/作废/撤回；更正须先有同场次新 succeeded 草稿，再以新产品形成线性链。"),
    ("ADR-08", "只读复盘（对比 + 两类导出）", "UC3 是观察与审计消费者，不是新的计算任务；对比与导出不创建预报、不改业务状态、不追加审计。", "只比较同一输入快照、均已成功且观测基线一致的两条预报；无任意跨快照比较。"),
    ("ADR-09", "哈希链审计 + 四类事件 outbox", "关键写操作在同一事务写 audit_logs（含 prev_hash/entry_hash）与幂等键；通知只由业务事件触发。", "审计无保留期强制；通知覆盖 product_issued / qc_alert / forecast_failed / flood_warning；超警判别与预警记录由预报成功事务内的 warnings.evaluate_forecast_warnings 完成。"),
  ], [0.85, 2.45, 6.25, 5.55], font_size=7.6)
  F(doc, "fig5-1-architecture-v3.png", 15.6, "图 5-1 五层逻辑架构（模块化单体 + 独立模型服务）", "来源：依据 src/qinghe、src/qinghe/model_service.py 与 compose.yaml 绘制；不含消息队列或微服务网关；参数集登记/灰度由应用服务与数据库实现。")
  P(doc, "图 5-1 的调用方向自上而下。展示层只做渲染、交互与同源 HTTP 调用；应用层负责路由、认证、契约校验、错误映射与依赖装配（认证/会话与基础引用查询直接在 api.py 中执行 SQL）；服务层编排状态机、快照/版本绑定、幂等、审计与对比；数据层由 storage.py 提供连接、DDL/迁移/触发器与显式 SQL 事务，没有 Repository/UnitOfWork 抽象或 ORM；接入层适配 CSV、文件、时钟、日志与模型 HTTP。反向依赖（数据层引用路由、模型直接写业务库）在设计上禁止。")
  T(doc, "表 5-2 分层职责与实现落点", ["层次", "主要模块/文件", "职责", "不承担"], [
    ("L1 展示层", "web/index.html（原生 HTML/CSS/JS 单文件；ECharts 本地资源）", "登录、总览、场次/序列、方案、预报起报/回放/详情、对比/导出、产品、告警、监控、审计；ECharts 过程线；同源 fetch。", "不直连 SQLite/模型；不计算指标；不自行判定签发权限；不暴露参数真值。"),
    ("L2 应用层", "src/qinghe/api.py、models.py、security.py、errors.py", "FastAPI 路由、Pydantic 校验、会话与 RBAC、幂等头、request_id、异常映射 400/401/403/404/409/422。", "认证/会话与基础引用查询直接在 api.py 中执行 SQL；不实现数值步骤；不以路由绕过服务层状态机。"),
    ("L3 服务层", "forecasting.py、forecast_worker.py、products.py、governance.py、scheduler.py、qc.py、warnings.py、notifications.py、monitoring.py、audit.py、compare 逻辑（forecasting）", "用例编排：受理、队列、重试、签发、更正、方案迁移、调度游标、告警确认、超警判别与确认、通知 outbox、只读对比/导出。", "不依赖 HTTP 框架；不直接调用模型进程内函数。"),
    ("L4 数据层", "src/qinghe/storage.py（连接、DDL、迁移、触发器、事务辅助函数）", "27 张应用表；服务层在显式事务中直接写 SQL，并把业务状态/审计/幂等/outbox 一并提交；不可变触发器兜底。", "不决定角色权限；不实现业务状态机；不清理历史；无 Repository/UnitOfWork 类。"),
    ("L5 接入层", "providers（HTTP 模型适配）、forecast_worker、operations_worker、settings、logging", "CSV/文件读写、时钟与 ID、结构化 JSONL 日志、轮询 worker、受控 HTTP 调模型（内部令牌）；通知本地 JSONL + 可选 webhook。", "不共享模型数据库；失败显式上报，不把渠道失败当作业务失败。"),
  ], [1.35, 4.4, 6.15, 3.25], font_size=7.4)
  T(doc, "表 5-3 架构依赖与调用约束", ["规则", "允许的依赖", "禁止/反例", "校验方式"], [
    ("R1", "浏览器 → 同源 FastAPI（Cookie 会话）", "浏览器直连 SQLite/模型 :8001；前端自行签发", "CSP/同源静态资源；API 全量 x-required-roles；表 4-1"),
    ("R2", "API → Service → storage.py 显式 SQL → SQLite；api.py 仅认证/会话与基础引用查询直接 SQL", "路由内实现预报数值步骤或写产品/审计等业务写入；服务层 import FastAPI；模型直接写业务库", "模块结构检查；模型服务只暴露 /api/v1/models/xaj/*；README 命令"),
    ("R3", "ForecastWorker/ScheduleWorker/OperationsWorker → Service/显式 SQL → SQLite", "在路由内同步跑模型；用内存队列代替持久任务", "只落 queued 再异步；tests/test_phase2.py（调度）、test_day29.py（重试）"),
    ("", "App → HTTP → 模型服务 :8001，带 X-Internal-Token", "共享数据库连接/事务；跳过版本引用直接传参数文件", "请求体仅含版本引用、输入数组、state0；模型作业库独立；tests/test_backend.py（模型服务）"),
    ("R5", "模型/Kernel → 逐时段 points、metrics、state_end 数据契约", "业务层改写数值步骤；模型感知用户/权限", "golden/validator 对拍；tests/test_golden.py、test_validator.py、test_water_balance.py、test_engine.py"),
    ("", "全部写命令：同一 BEGIN IMMEDIATE 事务内业务变更 + 审计 + 幂等 + outbox", "先写业务再补日志；只写审计不写业务；通知失败回滚业务", "服务层显式 BEGIN IMMEDIATE；tests/test_day27.py（审计/治理）、test_day28.py（通知）"),
  ], [0.65, 4.35, 5.55, 4.55], font_size=7.5)
  H2("s52", "5.2 部署单元与运行拓扑")
  P(doc, "交付形态为两个独立进程（或 Compose 两个服务）：业务应用监听 :8000，模型服务监听 :8001。应用通过 QINGHE_MODEL_URL 调用模型、用 QINGHE_INTERNAL_TOKEN 认证；两个服务各自持有独立的 SQLite 文件与数据卷，App 不读取模型作业库，模型不读取业务库。通知本地日志 notifications.jsonl 位于应用数据目录、与业务库同卷，便于备份时保持一致。")
  F(doc, "fig5-2-deployment-v3.png", 15.4, "图 5-2 运行部署拓扑（两服务、两数据卷、单向 HTTP）", "来源：compose.yaml 与 scripts/backup_restore_drill.py；图中不包含消息队列、反向代理高可用或第三方推送网关。")
  T(doc, "表 5-4 部署单元、端口、数据与健康检查", ["单元", "镜像/进程", "端口与访问", "数据/卷", "启动与健康"], [
    ("app（业务）", "python -m qinghe.api / uvicorn，同源托管 web/", "容器内 :8000；Compose 仅绑定 127.0.0.1:${QINGHE_HTTP_PORT:-8000}，默认不暴露公网", "QINGHE_APP_DB_PATH（var/qinghe-app.sqlite3，命名卷）；QINGHE_LOG_DIR；通知 JSONL；可选 QC_INBOX_DIR", "依赖模型服务健康后启动；/health 报告数据库与模型依赖；非 root 运行"),
    ("model（模型）", "python -m qinghe.model_service，加载 src/xaj 内核与基线", "容器内 :8001；Compose 仅在服务网络内暴露，不映射宿主端口", "QINGHE_MODEL_DB_PATH（var/qinghe-model.sqlite3，独立命名卷）", "未配置 QINGHE_INTERNAL_TOKEN 拒绝启动；/health 自检；独立健康检查"),
    ("备份/恢复", "scripts/backup_restore_drill.py（本地演练）", "无网络端口", "SQLite 备份 + 恢复后校验业务行/审计链/产品不可变", "测试中运行；不作为生产热备/HA 方案"),
    ("浏览器", "原生 HTML/CSS/JS + ECharts（本地静态资源）", "只访问 app 同源 :8000（无头 Edge/人工均如此）", "无本地持久业务数据；会话 Cookie", "无头 Edge 截图证据见 6.4"),
  ], [1.35, 3.3, 4.1, 4.15, 3.4], font_size=7.4)
  P(doc, "该拓扑的可用性边界很明确：它是单机、单实例、两个进程的课程部署，不提供多副本、负载均衡、自动故障转移或跨主机复制。NFR-05 的 99.9% 可用率移出验收范围，部署图不画出不存在的高可用组件。Docker Compose 的价值在于把端口、独立卷、启动顺序、健康检查和非 root 运行固化成可复现环境；本地开发与无头 Edge 证据则直接使用源码 + 临时端口/临时数据库。")
  H2("s53", "5.3 领域模型与物理持久化")
  P(doc, "领域模型以“资料—方案—预报—产品—治理”为主线：事件场次与测站提供时间/空间框架；批次/观测/告警承载原始资料与质控；模型版本与参数集是只读参考数据；方案通过修订形成配置版本；预报绑定输入快照并按状态机执行；产品签发后不可变并以 supersedes 形成更正链；审计、幂等、通知支撑治理与可追溯。图 5-3 给出核心业务/治理实体的关系，表 5-5 归纳聚合与不变量，表 5-6 列出全部 27 张表。")
  F(doc, "fig5-3-er-v3.png", 15.7, "图 5-3 领域实体关系图（核心业务表）", "来源：src/qinghe/storage.py 的 DDL/迁移与触发器；仅展示主要字段，完整 DDL 为准。")
  T(doc, "表 5-5 聚合、不变量的设计落点", ["聚合/概念", "核心实体", "不变量", "落点"], [
    ("资料与质控", "events、stations、data_batches、observations、qc_alerts", "原始批次/观测不改写；异常行隔离不改原始；告警只追加确认信息；未澄清 P1 阻断同场次签发", "批次状态与行校验；告警确认 action；FR-28；表 5-6"),
    ("参考数据", "param_sets、model_versions", "登记后只读；参数集以 (name,version) 定位并记录 YAML SHA-256；模型版本记录代码 SHA/基线路径", "param_sets/model_versions 的 no_update/no_delete 触发器；仅追加新参数集版本并走灰度/晋升/回滚；模型内核不热加载"),
    ("方案", "schemes、scheme_revisions、scheme_deletions、scheme_schedules、schedule_runs", "每流域至多一个 active；每次 activate/deactivate/rollback 产生新修订；回滚只指向非活动方案且需原因；删除仅用于未使用、非活动方案，写墓碑", "governance.py；partial unique index；FR-09–FR-12、FR-18/19"),
    ("预报", "input_snapshots、forecasts、forecast_points、forecast_metrics、initial_state_adjustments", "受理即冻结输入快照与版本；queued→running→succeeded/failed；成功一次性写过程线/指标/state_end；重复载荷由幂等键复用原响应", "forecasting.py、forecast_worker.py；FR-13–FR-17；触发器保护快照/过程线/指标"),
    ("产品", "products", "只在签发事务创建；同预报唯一；内容 JSON 的 SHA-256 冻结；退回不产生产品；更正链通过 supersedes_product_id 线性指向旧产品；旧产品不可改删", "products.py；products 唯一/外键/触发器；FR-25–FR-28"),
    ("治理", "audit_logs、notifications、idempotency_keys、用户/会话", "关键写操作审计与业务同事务；审计哈希链顺序；通知按 event_type+entity_id 唯一且不阻塞业务；幂等键记录请求哈希与原响应", "audit.py、notifications.py、storage.py；FR-01–FR-04、FR-29–FR-32"),
  ], [1.35, 4.2, 6.35, 3.4], font_size=7.5)
  T(doc, "表 5-6 物理表清单、用途与保护机制（27 张表）", ["分组", "表名", "主键/关键列", "用途", "写入/保护"], [
    ("身份/治理", "users", "user_id；username UNIQUE；role", "四角色账号、口令哈希、启用状态", "管理员管理/引导初始化；口令不落日志"),
    ("身份/治理", "sessions", "token_hash；user_id；expires_at；revoked_at", "服务端登录会话", "登录创建、登出/过期撤销；仅存令牌哈希"),
    ("身份/治理", "idempotency_keys", "actor_user_id+scope+idem_key；request_sha256；status/body", "幂等重放", "写入后由触发器禁止更新/删除"),
    ("身份/治理", "audit_logs", "seq；prev_hash；entry_hash；action；entity；actor；request_id", "哈希链审计", "仅追加；触发器禁改禁删；verify 脚本逐链校验"),
    ("身份/治理", "notifications", "notification_id；event_type+entity_id UNIQUE；status/attempts/channels", "本地 outbox 与投递状态", "业务事务写 pending；OperationsWorker 更新为 delivered/failed"),
    ("预警/治理", "flood_warnings", "warning_id；source_kind/source_id；forecast_id；event_id；station_code；metric；level_code/level_name；severity；threshold/peak_value；status", "超警预警记录（模拟流量峰值）", "预报成功事务插入；同一来源仅一条；触发器 no_delete；仅确认字段可更新并写审计"),
    ("资料/质控", "events", "event_id；start_time/end_time/n_periods", "历史/率定/检验场次时间轴", "种子/管理员数据；只读参考"),
    ("资料/质控", "stations", "station_code；station_type/unit", "雨量/蒸发/流量测站字典", "种子数据；只读参考"),
    ("资料/质控", "data_batches", "batch_id；source_name+raw_sha256 UNIQUE；status；counts", "CSV 来报批次与结果计数", "触发器禁改禁删；导入摘要可追溯"),
    ("资料/质控", "observations", "batch_id+row_no+station_code；obs_time；value；value_status；qc_status；raw_token", "有效观测与行级结果", "触发器禁改禁删；原始摘录保留"),
    ("资料/质控", "qc_alerts", "alert_id；batch_id；column_name；rule_code；severity；status", "P1/P2 质控告警", "仅追加告警确认字段；no_delete 触发器；原始观测不改"),
    ("参考数据", "param_sets", "name+version；file_name；yaml_sha256；parameters_json", "冻结的参数集 YAML 快照", "启动只读登记，参数集/模型记录不可改删；可追加参数集版本"),
    ("参考数据", "param_set_artifacts", "name+version PK/FK；yaml_text；yaml_sha256；source；registered_by；request_id", "参数集 YAML 不可变制品与登记来源", "触发器禁改禁删；与 param_sets 主表配套"),
    ("参考数据", "model_versions", "name+version；code_sha256；baseline_path", "模型内核版本登记", "启动只读登记，参数集/模型记录不可改删；可追加参数集版本"),
    ("方案", "schemes", "scheme_id；basin_id；name；status(draft/active/inactive)；revision", "方案当前头与状态", "仅命令迁移；每流域至多一个 active（唯一索引）；受控删除写墓碑"),
    ("方案", "scheme_revisions", "scheme_id+revision；status；source_action；snapshot_json", "方案修订快照", "触发器禁改禁删；回滚/激活/停用追加新修订"),
    ("方案", "scheme_deletions", "scheme_id PK/FK；deleted_by；reason；deleted_at", "受控删除墓碑", "触发器禁改禁删；不物理清除方案修订/历史"),
    ("方案", "scheme_schedules", "scheme_id PK/FK；mode；next_offset；next_due_at；state；terminal_reason", "调度定义与游标", "admin 方案操作初始化；worker 成功时推进游标"),
    ("方案", "schedule_runs", "run_id；scheme_id；scheduled_for；input_offset；status；forecast_id", "每个调度槽位的受理记录", "唯一约束防重复槽位；worker 与预报同事务创建"),
    ("方案", "version_rollouts", "rollout_id PK；scheme_id；status(canary/promoted/rolled_back)；canary_percent；基线/候选模型与参数版本；reason/ended_by", "参数集灰度发布、晋升与回滚记录", "admin 命令更新状态；每方案至多一个开放灰度（唯一索引）；方案/目标变更时自动终止并审计"),
    ("预报", "forecast_rollout_assignments", "forecast_id PK/FK；rollout_id；cohort(canary/control)；bucket(0–99)；assigned_at", "预报在受理时冻结的灰度 cohort 与分桶", "触发器禁改禁删；保证历史预报版本解释不被后续晋升/回滚改写"),
    ("预报", "input_snapshots", "snapshot_id；event_id；snapshot_kind；payload_json；payload_sha256 UNIQUE", "不可变输入快照（降雨/蒸发/初始状态等）", "创建后触发器禁改禁删；预报/对比引用"),
    ("预报", "forecasts", "forecast_id；scheme_id/revision；snapshot_id；task_status；publish_status；attempt_count", "预报任务与发布状态", "状态机命令更新；queued 初态可校正；结果成功冻结"),
    ("预报", "forecast_points", "forecast_id+period_index；timestamp；obs/sim/state 值", "逐时段 40 点过程线与状态量", "成功事务一次性写入；触发器禁改禁删"),
    ("预报", "forecast_metrics", "forecast_id PK/FK；dc/rmse/kge/peak/runoff/na_reason", "预报指标", "成功事务写入；触发器禁改禁删"),
    ("预报", "initial_state_adjustments", "adjustment_id；forecast_id；before/after_json；approved_by；reason", "排队任务初态人工校正留痕", "chief 仅对 queued 写；与审计同事务；不可改"),
    ("产品", "products", "product_id；forecast_id UNIQUE；supersedes_product_id；content_json；content_sha256；issued_by/at", "不可变签发产品与更正链", "仅签发插入；触发器禁改禁删；同预报唯一；链式自关联"),
  ], [1.15, 2.35, 3.75, 3.8, 4.0], font_size=7.0)
  K(doc, "触发器口径（28 个）", [
    "28 个触发器保护 15 张表：param_sets、param_set_artifacts、forecast_rollout_assignments、data_batches、observations、scheme_revisions、scheme_deletions、input_snapshots、forecast_points、forecast_metrics、idempotency_keys、audit_logs、products 各有 no_update + no_delete（13×2=26），flood_warnings 与 qc_alerts 各有 no_delete（2 个，状态/确认字段可更新），合计 28 个。",
    "因此“27 张表/28 个触发器”不是每表一个触发器。schemes、forecasts、notifications、scheme_schedules、version_rollouts 等仍需按命令更新，保护它们的是状态机、权限、审计与部分唯一索引，而不是不可变触发器。",
  ])
  H2("s54", "5.4 事务边界与状态机")
  P(doc, "每个写用例对应一个由服务层显式开启的 BEGIN IMMEDIATE 事务边界（没有单独的 UnitOfWork 类）：事务内完成鉴权后的业务校验、业务表变更、审计追加、幂等键落库以及需要时的 outbox 写入，提交后 HTTP 才返回成功。读取用例（列表、详情、对比、两类导出）不开启写事务，也不追加审计。这样的边界让“202 已受理”“签发已成功”“告警已确认”都具有明确持久化语义，而不是前端乐观显示。")
  F(doc, "fig5-4-state-machines-v3.png", 15.7, "图 5-4 关键状态机：预报任务、发布状态、方案生命周期、调度游标与通知 outbox", "来源：src/qinghe/storage.py 的 CHECK 约束与 forecasting/forecast_worker/governance/scheduler/notifications 实现。")
  P(doc, "预报任务与发布状态是两条正交的状态线：task_status 表示计算结果是否可得（queued→running→succeeded/failed），publish_status 表示草稿是否被签发或退回（draft→issued/returned）。只有 succeeded 且 draft 才可签发或退回；退回后不能对同一预报再次签发；产品没有 draft 状态，只有签发事务真正落库的 products 行。方案有 draft/active/inactive，删除写入墓碑而不物理清除修订；激活、停用、回滚都会生成新修订并审计。调度槽位只创建 queued 预报，不绕过 worker 的 claim/重试/结果冻结流程。")
  P(doc, "初始状态与重试有明确边界：chief 的 initial-state 接口只接受 state0（ForecastState）与 reason，不接收 16 个参数或方案参数，服务端只对 queued 任务调整待执行初态，已运行或终态任务走重新起报/回放，而不是“热改”运行中的作业。worker 对瞬态错误最多重试 QINGHE_FORECAST_MAX_RETRIES（默认 2，总尝试 3 次），重试计数持久在 forecasts.attempt_count；不可重试或耗尽进入 failed，成功事务一次写入 points、metrics、state_end 并推进调度游标（若由调度触发）。")
  H2("s55", "5.5 预报主流程与异步执行")
  P(doc, "预报主流程覆盖人工起报、历史回放和调度触发三入口。前台提交后只做轻量受理：校验角色（forecaster）、活动方案、场次/回放来源或调度定义、冻结输入与版本，写 forecast(queued) + input_snapshot + 审计/幂等，立即返回 202 与 forecast_id；真正的数值计算由 ForecastWorker 在后台完成，前端每 1 s 轮询状态直到终态。")
  F(doc, "fig5-6-sequence-uc1-v3.png", 15.5, "图 5-6 UC1 制作洪水预报与结果导出的受理—执行—读取时序", "来源：api.py、forecasting.py、forecast_worker.py、model_service.py；耗时为本机回环实测范围（冻结基线 UI 详情的任务耗时约 126–139 ms），不是 SLA。")
  BL(doc,
    "受理：POST /api/v1/forecasts（forecaster）支持按 event_id + 活动方案起报，POST /api/v1/forecasts/{id}/replay 复制原预报的输入快照与版本重新排队；幂等键 scope/request_sha256 命中时返回首次受理结果，请求体不同则 409。",
    "输入冻结：只允许冻结的黄金场次；从事件时间轴与测站观测取输入，写 payload_json 与 payload_sha256；预报记录 scheme_id/revision、model_name/model_version、param_set_name/version、yaml_sha256、snapshot_id。",
    "认领与调用：ForecastWorker 原子 claim queued→running 并持久 attempt_count；随后以内部令牌向模型服务 POST /api/v1/models/xaj/run 提交版本引用、输入数组与 state0，轮询作业直至完成；模型只返回逐时段过程线、指标和 state_end。",
    "成功冻结：一个成功事务写 forecast_points（40 行）、forecast_metrics、forecasts.state_end_json、task_status=succeeded；若该预报有调度槽位，同时把 slot 标为 succeeded 并推进 next_offset/next_due_at。",
    "失败与重试：瞬态错误（超时、连接失败等）按退避重试，attempt_count 持久；达到上限或不可重试错误→failed，记录 error_code/message 与失败通知事件；failed 不自动回到 queued，需要人工新起报或回放。",
    "回放/校正：回放仅允许 forecaster，生成新的预报与新快照，不改原预报；chief 只可校正 queued 任务的 state0（FR-20）；模型服务未完成时结果接口不返回半成品。",
    "读取/后续：四角色可读详情、过程线、指标、state_end；UC3 的对比/导出只读这些已冻结结果；chief 在 succeeded+draft 且无未澄清 P1 时可签发或退回。",
  )
  H2("s56", "5.6 关键机制设计")
  H3(doc, "5.6.1 输入快照与版本绑定")
  P(doc, "快照是预报可复现的核心。input_snapshots 保存场次、快照类型和冻结的 payload_json，并以 payload_sha256 唯一约束防重复；snapshot 一旦写入由触发器禁止更新/删除。forecasts 同时冗余冻结方案修订号和模型/参数版本，避免后续方案切换改变历史结果的解释。回放与 UC3 对比都围绕 snapshot_id 进行：回放复制原快照与版本生成新预报，因此 identical replay 的 compare 会产生零指标差；对比接口要求两条预报的 snapshot_id、关联场次和观测基线一致，否则 409/422，而不是拼接两份不同输入去渲染一张误导性曲线。")
  H3(doc, "5.6.2 幂等键与重放")
  P(doc, "受理类写接口（起报、回放、签发、更正签发、调度/告警确认等写命令）要求在 Idempotency-Key 头中提供键。idempotency_keys 以 (actor_user_id, scope, idem_key) 定位，保存 request_sha256、响应状态码与响应体 JSON。同一键、同一载荷重放返回原状态码与原响应体并要求同一幂等范围；同一键、不同载荷返回 409，避免“同键不同事”。幂等键与业务写入同一事务落库，且被触发器禁止更新/删除；它是业务重放的依据，不是缓存。")
  H3(doc, "5.6.3 异步流水线、重试与调度触发")
  P(doc, "异步执行由持久表驱动：forecasts.task_status 是任务队列的事实源，ForecastWorker 通过事务 claim 防止重复计算；重试次数、退避秒数、轮询间隔等通过环境变量配置。调度由独立 ScheduleWorker 轮询 scheme_schedules，仅为到期的 waiting 槽位创建 queued 预报与 schedule_runs，不直接调用模型，也不绕过失败重试。这样，调度、人工起报、回放三条入口在 worker 认领点汇合，状态机与指标冻结逻辑唯一。")
  H3(doc, "5.6.4 产品冻结、退回与更正链")
  P(doc, "签发只由 chief 在 succeeded+draft 且无未澄清 P1 的预报上执行。首次签发在同一事务内插入 products（forecast_id 唯一、content_json 为签发时冻结的预报内容、content_sha256 为内容哈希、supersedes_product_id 为空）并把发布状态置为 issued，同时写 PRODUCT_ISSUED 审计。退回走独立路径：draft+意见→returned，不产生产品，也不能对该预报再次签发。")
  F(doc, "fig5-7-sequence-uc2-v3.png", 15.5, "图 5-7 UC2 复核、首次签发与更正签发时序", "来源：products.py、api.py、audit.py 与 storage.py；两幅真实产品 UI 证据见附录 D 与图 6-7。")
  P(doc, "更正不是修改旧产品：对已签发场次，forecaster 先以新起报/回放生成新 succeeded 草稿，chief 再对“另一个预报”执行更正签发，products.supersedes_product_id 指向被更正的旧产品，形成线性链；旧产品保持只读，无撤回/作废接口。API 的 getForecastProduct 与 getProduct 都只读；UI 明确显示 immutable 与内容 SHA-256。若试图对已签发预报再次签发，或签发未成功/已退回预报，服务端返回 409，不产生第二个产品。")
  H3(doc, "5.6.5 自动调度游标与通知 outbox")
  P(doc, "调度定义挂在方案上：mode 为 manual（无调度定义，不推进游标）、daily 或 flood_season；激活方案时初始化 waiting 游标，next_due_at 与 next_offset 持久保存。每次到期且前序成功后才创建下一个槽位；前序 queued/running 时等待，前序终态失败时 blocked 并把 next_due_at 置空，输入偏移越过末端时 exhausted。槽位状态在 schedule_runs 中记录，只有成功事务才推进游标。")
  F(doc, "fig5-5-schedule-outbox-v3.png", 15.6, "图 5-5 自动调度游标与通知 outbox 的运行机理", "来源：scheduler.py、notifications.py、operations_worker.py、settings.py；冻结环境容器实测 next_offset 0→4、next_due_at 顺延一天。")
  P(doc, "通知采用数据库 outbox：业务事件（product_issued、qc_alert、forecast_failed、flood_warning）与业务写入同事务写 notifications(pending)，唯一键 event_type+entity_id 防重；OperationsWorker 轮询后始终写本地 notifications.jsonl，并可选投递通用 webhook 与企业微信群机器人。已把质控 P1 告警真实送达值班群，发送到确认约 0.417 秒；企业微信返回 errcode 非零时记为失败且不泄露 webhook key。失败按 QINGHE_NOTIFICATION_RETRY_SECONDS 重试，没有 DLQ/人工重放界面或最大重试硬上限。通知失败不影响业务提交；O2 超警判别独立在 warnings.py 中，由预报成功事务调用并在同事务写入 flood_warnings 与 flood_warning outbox，不能把两者混为同一机制。")
  H3(doc, "5.6.6 审计哈希链与请求追踪")
  P(doc, "audit_logs 每行记录 actor（可为系统/worker）、动作、实体类型与 ID、前后状态、原因/详情、request_id、prev_hash 与 entry_hash。entry_hash 由规范化字段与 prev_hash 计算，写入与业务事务同提交；审计触发器禁止更新/删除，链校验可发现中间缺失或篡改。请求日志与审计共享 request_id，便于从一次 HTTP 调用追到预报表与产品表。审计只对 admin 开放；本报告不把“无保留期强制”包装成五年合规——系统没有 TTL/清理/冻结基线任务，数据库与备份可长期保留，但未做五年保留策略与合规演练。")
  H3(doc, "5.6.7 方案治理、版本切换与受控删除")
  P(doc, "方案头 schemes 保存当前状态与修订号，scheme_revisions 保存每次变更快照。createScheme 以 draft 创建；激活/停用/回滚均写新修订并审计，激活时校验同流域活动方案约束；回滚以“非活动方案 + 原因”为前提，把历史定义恢复为新修订而不是删除后重建。受控删除仅 admin 可用于未使用（无预报/调度使用）且非 active 的方案，写 scheme_deletions 墓碑并审计，不物理清除历史。模型版本与启动时发现的参数集从仓库冻结资料登记；允许 admin 运行期追加经校验的新参数集版本，并通过灰度、晋升与回滚绑定到方案修订；已登记记录不可改删，预报在受理时冻结所选版本，模型内核仍不热加载。")
  H3(doc, "5.6.8 资料质控、告警与监控")
  P(doc, "资料入口校验表头/编码/行数/重复来报，逐行按规则检测缺测、负值、范围、时间回退、间隔异常等并记录 raw_token；有效数据写 observations，异常行隔离并保留在隔离收件箱/收件箱中，同时生成 qc_alerts。规则文件声明 6 个规则，当前检测路径实际触发 5 类（range_violation 已登记但运行期未触发）；所有告警为 P1，is_open 的 P1 会阻断关联场次签发，inspector 仅可确认并填写说明，确认不改原始观测/不删除告警。监控按 Asia/Shanghai 自然日统计数据到达率、缺测数、预报成功率、平均耗时、7 日滚动 DC；健康检查报告数据库与模型依赖状态，通知投递健康统计 delivered/pending/failed 与最早未送达时间。")
  H3(doc, "5.6.9 课程 UC3：只读复盘、对比与两类导出")
  P(doc, "课程 UC3“历史场次复盘”在 v4.1 中落地为只读对比与导出。compare 接口仅接受两条 succeeded、snapshot_id 相同、关联场次与观测基线一致的预报，返回基准/对比两侧元信息与指标、指标差值 Δ（对比−基准）和 40 点差值；identical replay 会产生合法对比页（差值全零）。误差分析 CSV 与逐时段 CSV 都只读：前者包含 40 行逐时段 observed_q/sim_q/error_q/abs_error/rel_err 与 10 项指标 + na_reason 汇总段；后者按 period_index 升序导出 40 行。两者均不创建任务、不写业务表、不追加审计。")
  F(doc, "fig5-8-sequence-uc3-v3.png", 15.5, "图 5-8 课程 UC3 只读复盘（对比与误差分析导出）时序", "来源：api.py compare/error-analysis 路由、forecasting.py 与测试 test_uc3_review.py；不含新的计算或写事务。")
  P(doc, "边界说明：UC3 不提供自动重算、滚动更新、改参数后重评分或跨快照任意对比；用户若要比较两种方案，必须分别通过 UC1 生成两条已成功预报且共享输入快照，再进入 UC3 只读对比。这样既满足“复盘”语义，也保持审计与输入冻结的一致性。")
  H2("s57", "5.7 接口契约设计")
  P(doc, "接口契约以 openapi.yaml 为准，当前为 OpenAPI 3.1.0、info.version 0.2.0。契约校验工具实测 44 operations / 18 app_writes / 88 schemas / 365 refs；其中 app_writes 标注写类应用操作，不能与 27 张数据库表或 28 个触发器混为一谈。表 5-7 列出全部 44 个操作及角色边界；模型服务两个操作只允许内部令牌访问，浏览器与应用用户的会话不能直接调用。")
  T(doc, "表 5-7 OpenAPI 44 个操作与角色", ["#", "方法", "路径", "operationId", "角色", "用途"], [
    ("1", "GET", "/health", "getHealth", "公开", "应用/模型健康检查；报告依赖状态"),
    ("2", "POST", "/api/v1/auth/login", "login", "公开", "本地账号登录，创建服务端会话"),
    ("3", "GET", "/api/v1/auth/me", "getCurrentUser", "四角色", "当前用户、角色与会话信息"),
    ("4", "POST", "/api/v1/auth/logout", "logout", "四角色", "撤销当前会话"),
    ("5", "GET", "/api/v1/events", "listEvents", "四角色", "场次列表/时间轴（历史、率定、检验）"),
    ("6", "GET", "/api/v1/series/{station_code}", "getStationSeries", "四角色", "指定测站观测序列"),
    ("7", "GET", "/api/v1/param-sets", "listParamSets", "admin", "冻结参数集列表"),
    ("8", "GET", "/api/v1/param-sets/{name}/{version}", "getParamSet", "admin", "参数集详情（只读）"),
    ("9", "GET", "/api/v1/schemes", "listSchemes", "四角色", "方案列表与活动状态"),
    ("10", "POST", "/api/v1/schemes", "createScheme", "admin", "创建 draft 方案"),
    ("11", "GET", "/api/v1/schemes/{scheme_id}", "getScheme", "四角色", "方案详情与修订信息"),
    ("12", "DELETE", "/api/v1/schemes/{scheme_id}", "deleteScheme", "admin", "受控删除未使用方案（写墓碑）"),
    ("13", "POST", "/api/v1/schemes/{scheme_id}/activate", "activateScheme", "admin", "激活方案，生成新修订并初始化调度游标"),
    ("14", "POST", "/api/v1/schemes/{scheme_id}/deactivate", "deactivateScheme", "admin", "停用方案，生成新修订"),
    ("15", "POST", "/api/v1/schemes/{scheme_id}/rollback", "rollbackScheme", "admin", "以非活动历史修订回滚（需原因）"),
    ("16", "GET", "/api/v1/schemes/{scheme_id}/schedule", "getSchemeSchedule", "四角色", "调度定义、游标、状态与最近槽位"),
    ("17", "GET", "/api/v1/forecasts", "listForecasts", "四角色", "预报列表（状态、场次、方案、指标摘要）"),
    ("18", "POST", "/api/v1/forecasts", "createForecast", "forecaster", "按活动方案与场次起报；冻结快照；返回 202"),
    ("19", "GET", "/api/v1/forecasts/{forecast_id}", "getForecast", "四角色", "预报详情、过程线、指标、state_end"),
    ("20", "POST", "/api/v1/forecasts/{forecast_id}/initial-state", "adjustForecastInitialState", "chief", "仅对 queued 预报校正 state0 初态并留痕"),
    ("21", "GET", "/api/v1/forecasts/{forecast_id}/export", "getForecastExport", "四角色", "逐时段结果 CSV（只读）"),
    ("22", "GET", "/api/v1/forecasts/{forecast_id}/compare", "compareForecasts", "四角色", "与另一条同快照成功预报只读对比"),
    ("23", "GET", "/api/v1/forecasts/{forecast_id}/error-analysis", "getForecastErrorAnalysis", "四角色", "误差分析 CSV（format=csv，只读）"),
    ("24", "POST", "/api/v1/forecasts/{forecast_id}/replay", "replayForecast", "forecaster", "复制原预报快照/版本重新排队（新预报）"),
    ("25", "POST", "/api/v1/forecasts/{forecast_id}/return", "returnForecast", "chief", "退回草稿并写意见；不产生产品"),
    ("26", "POST", "/api/v1/forecasts/{forecast_id}/issue", "issueProduct", "chief", "首次签发或更正签发；产品与审计同事务"),
    ("27", "GET", "/api/v1/forecasts/{forecast_id}/product", "getForecastProduct", "四角色", "按预报读取已签发产品（只读）"),
    ("28", "GET", "/api/v1/products/{product_id}", "getProduct", "四角色", "按产品 ID 读取冻结内容与更正链（只读）"),
    ("29", "GET", "/api/v1/qc/alerts", "listQcAlerts", "inspector、admin", "质控告警列表/过滤"),
    ("30", "POST", "/api/v1/qc/alerts/{alert_id}/acknowledge", "acknowledgeQcAlert", "inspector", "确认告警并写说明；不改原始观测"),
    ("31", "GET", "/api/v1/audit-logs", "listAuditLogs", "admin", "审计哈希链查询（当前 admin）"),
    ("32", "GET", "/api/v1/monitoring/daily", "getDailyMonitoring", "inspector、admin", "按自然日运行监控与通知健康"),
    ("33", "POST", "/api/v1/models/xaj/run", "submitModelRun", "内部令牌", "模型服务提交计算作业（应用→模型）"),
    ("34", "GET", "/api/v1/models/xaj/jobs/{job_id}", "getModelJob", "内部令牌", "模型服务作业/结果轮询"),
    ("35", "GET", "/api/v1/warnings", "listWarnings", "四角色", "超警预警列表与状态/场次/来源过滤"),
    ("36", "POST", "/api/v1/warnings/{warning_id}/acknowledge", "acknowledgeWarning", "inspector", "确认超警预警并留痕；仅 open→acknowledged"),
  ], [0.45, 0.8, 5.0, 3.25, 1.55, 4.75], font_size=6.8)
  P(doc, "契约与实现相互约束：tests/test_backend.py 的 BackendContractTests 校验 44 个操作/幂等头/统一错误结构；validate_contract.py 对 88 个 schema、365 个 $ref 做可解析与闭环校验。契约覆盖 compareForecasts、getForecastErrorAnalysis 与 ForecastComparison、ForecastComparisonSide、ForecastComparisonPoint、MetricDeltas 4 个 schema；版本号为 0.2.0，其他操作保持兼容。")
  H2("s58", "5.8 安全设计")
  P(doc, "安全设计以“浏览器不可信、服务端做最终判定”为前提，覆盖认证、会话、授权、输入与进程间通信五个层面，但不夸大为生产级安全体系。")
  BL(doc,
    "认证与会话：本地账号口令使用 PBKDF2-HMAC-SHA256，默认 210,000 次迭代（QINGHE_PASSWORD_ITERATIONS，测试用较低值以提速）；会话令牌只存哈希，Cookie 设置 HttpOnly、SameSite=Strict，默认 30 分钟过期；登出撤销会话。引导口令来自 QINGHE_BOOTSTRAP_PASSWORD，不在仓库硬编码；生产/评审环境应替换默认口令并通过外部 TLS 终止。",
    "授权：每个操作声明 x-required-roles，FastAPI 依赖统一读取当前会话并做集合判定；未登录 401、角色不匹配 403。前端按角色隐藏按钮只是体验优化，不是权限控制。四角色固定为 admin/forecaster/chief/inspector；只有 chief 能签发/退回/校正 queued 初态，只有 forecaster 能起报/回放，只有 admin 能修改方案/删除/读参数集与审计，inspector 确认告警。",
    "输入与数据：Pydantic 对请求体/路径/查询参数做类型、长度、枚举与 additionalProperties 校验；SQL 使用参数化绑定；CSV 导入校验表头、编码、行数与重复哈希，异常行隔离；错误响应统一结构，避免泄露堆栈。敏感配置（内部令牌、引导口令、webhook URL）只从环境变量读取，不写入日志。",
    "模型隔离：应用与模型服务通过受控 HTTP + X-Internal-Token 通信，模型服务未配置令牌拒绝启动；模型服务仅接收版本引用、输入数组与 state0，不接收用户/角色，也不共享业务数据库连接；应用以超时与有界重试调用模型，模型故障不绕过业务状态机。",
    "边界与未做：没有 MFA/SSO、组织级权限、字段级脱敏、CSRF Token 轮换、密钥管理服务、WAF、安全渗透与依赖漏洞扫描；会话/口令/审计数据的保留期未强制。对课程/内网演示可接受，对公网生产不充分，这一点在 6.6 与 7.6 明确标注。",
  )
  H2("s59", "5.9 可观测性与运维设计")
  P(doc, "可观测性围绕“能解释一次业务结果”的最小集合设计：结构化日志、请求 ID、健康检查、每日监控和通知投递状态。日志写入 QINGHE_LOG_DIR 下的独立 JSON Lines 文件，内容包括时间、级别、request_id、方法/路径/状态码、耗时，模型调用日志单独记录耗时、作业 ID 与结果状态；不记录口令、会话 Cookie、内部令牌或参数真值。")
  BL(doc,
    "健康检查：/health 不要求认证，返回进程、数据库可用性以及应用对模型依赖的健康状态；模型服务未配置令牌时应用可启动但健康检查会报告模型依赖不可用，便于发现部署缺失而不是静默降级。",
    "运行监控：GET /api/v1/monitoring/daily 需要 inspector 或 admin，按 Asia/Shanghai 自然日统计：数据到达率（已观测且非拒绝 ÷ 已入库观测单元，无样本返回空值）、缺测数、预报成功率（成功且记录耗时 ÷ 当日已记录耗时的任务）、平均任务耗时、7 日滚动 DC（无样本为空）、统计生成时间；通知健康统计 delivered/pending/failed 与最早未送达时间。",
    "审计链校验：governance.verify_audit_chain(conn) 从 genesis 起逐条重算 entry_hash 并核对 prev_hash，由 scripts/backup_restore_drill.py、scripts/smoke_day27.py 与测试调用；发现断链/篡改即报错。审计查询只对 admin 开放，支持按动作、实体与操作者过滤。",
    "备份与恢复演练：scripts/backup_restore_drill.py 在本机启动两服务，写入业务/审计/产品后备份 SQLite，恢复后校验业务行数、审计链与产品不可变触发器；它验证“可恢复”，不等同于生产热备、跨机房容灾或 RPO/RTO 承诺。",
    "运维边界：单机 SQLite 文件与数据目录需要纳入备份；应用数据卷与模型数据卷分别备份；升级模型/参数需登记新版本并重启相关服务；单实例架构下不做无停机滚动升级。外部 webhook 仅作通知出口，最终是否抵达业务系统由接收方负责，本系统侧只记录本地投递状态。",
  )


def chapter6(doc):
  H1("ch6", "第6章 系统实现")
  P(doc, "实现章以“代码在哪里、按什么顺序执行、如何被证据证明”为线索。当前交付是一个模块化单体的业务应用（src/qinghe）、一个独立新安江模型服务（src/qinghe/model_service.py + src/xaj 数值内核）和一个原生前端页面（web/index.html）。本章只描述仓库里真实存在的实现；未实现或裁剪的能力集中列在 6.6，不在正文里用将来时冒充现状。")
  H2("s61", "6.1 代码组织与模块实现")
  P(doc, "业务代码约 6,400 行 Python（src/qinghe 23 个模块，含 __init__.py），数值内核与模型服务约 940 行，前端为单文件 index.html（914 行，内联样式与脚本、原生 JS + 本地 ECharts），测试约 4,100 行。表 6-1 给出主要模块与职责；行数只作规模参考，不作为质量指标。")
  T(doc, "表 6-1 代码组织与模块职责", ["模块/文件", "规模", "职责", "关键入口/证据"], [
    ("src/qinghe/api.py", "841 行", "FastAPI 应用工厂、44 个操作、鉴权依赖、幂等、错误映射、/health、启动 worker", "create_app(settings)；tests/test_backend.py；tests/test_day27.py"),
    ("src/qinghe/forecasting.py", "910 行", "预报受理、回放、初态校正辅助、详情/导出、UC3 compare/error-analysis、列表", "create_forecast/replay/compare_forecasts/error_analysis_csv；test_uc3_review.py"),
    ("src/qinghe/forecast_worker.py", "340 行", "认领、调用模型、有界重试、结果冻结、失败事件", "claim/execute；test_day29.py RetryForecastTests"),
    ("src/qinghe/governance.py", "672 行", "方案创建/激活/停用/回滚/受控删除、修订与游标初始化、审计链校验", "SchemeGovernance、verify_audit_chain；test_day27.py、test_scheme_delete.py"),
    ("src/qinghe/products.py", "275 行", "首次/更正签发、退回、产品读取、不可变内容哈希", "issue_product/return_forecast；test_day28.py ProductWorkflowTests"),
    ("src/qinghe/scheduler.py", "263 行", "调度轮询、槽位创建、前序依赖、游标推进/blocked/exhausted", "ScheduleWorker；test_phase2.py ScheduleTests"),
    ("src/qinghe/notifications.py", "315 行", "outbox 入队、投递（本地 JSONL + 可选 webhook）、重试与渠道状态", "dispatch_notifications；test_day28.py InboxAndNotificationTests"),
    ("src/qinghe/operations_worker.py", "113 行", "通知投递与可选收件箱轮询的后台线程", "OperationsWorker；compose/健康日志"),
    ("src/qinghe/qc.py", "153 行", "批次/观测校验、隔离、告警生成与确认", "validate_batch/ack_alert；test_validator.py、test_day28.py AlertAndMonitoringTests"),
    ("src/qinghe/warnings.py", "310 行", "超警阈值配置校验、模拟流量峰值判别、flood_warnings 写入与确认、flood_warning outbox 入队与文案格式化", "evaluate_forecast_warnings/acknowledge_warning；test_o2_warning.py"),
    ("src/qinghe/adjustments.py", "141 行", "排队任务初态校正（state0）与留痕", "adjust_initial_state；test_phase2.py AdjustmentTests"),
    ("src/qinghe/storage.py", "951 行", "27 表 DDL/索引/28 触发器、迁移、连接与 WAL/外键、幂等键/审计等存储辅助", "connect/init_db；tests/test_phase2.py LegacyMigrationTests"),
    ("src/qinghe/model_service.py", "404 行", "独立模型服务工厂、内部令牌、作业表、提交/轮询", "create_app；tests/test_backend.py ModelServiceContractTests"),
    ("golden.py、registry.py、rollout.py、security.py、settings.py、observability.py、config.py、errors.py、timeutil.py", "1,461 行", "资料导入与校验、参数集登记、灰度分桶/晋升/回滚、口令/会话、环境配置、JSONL 日志与健康、错误模型、UTC 时间", "各模块测试与启动日志"),
    ("src/xaj/model.py、metrics.py、validator.py（含 __init__.py）", "535 行", "新安江产汇流内核、指标（DC/RMSE/KGE 等）、水量平衡/守恒校验", "tests/test_engine.py、test_water_balance.py、test_golden.py"),
    ("web/index.html", "914 行", "四角色单页工作台：登录、总览、方案、预报/回放/详情/对比、产品、告警、监控、审计", "scripts/ui_smoke_uc3_review.mjs、ui_smoke_day28.mjs；图 6-1–6-10"),
  ], [3.05, 0.8, 6.05, 5.45], font_size=7.2)
  H2("s62", "6.2 核心业务实现")
  H3(doc, "6.2.1 认证、会话与角色授权")
  P(doc, "引导逻辑在启动时根据 QINGHE_BOOTSTRAP_PASSWORD 创建/补全 4 个本地账号（forecaster、chief、admin、inspector），口令以 PBKDF2-HMAC-SHA256 加盐存储，默认 210,000 次迭代；登录成功生成随机会话令牌，只把哈希写入 sessions，浏览器收到 HttpOnly、SameSite=Strict Cookie。认证依赖在每次请求解析会话、检查过期与撤销，再与操作声明的 x-required-roles 比对。前端根据 /api/v1/auth/me 的角色渲染菜单（图 6-1），但真正的放行/拒绝始终在服务端；跨角色负向用例由 tests/test_backend.py 与各日测试覆盖。")
  H3(doc, "6.2.2 资料导入与质控")
  P(doc, "导入由 qc.py 与存储批次模型完成：对每个 CSV 先核对表头、编码与行数，再按来源+原始 SHA-256 识别重复来报；逐行检查缺测（空值/缺测标记）、负值、范围、时间回退与间隔异常，记录 raw_token 并保留原始抄录，不直接改写原值。有效观测进入 observations，异常行进入隔离收件箱并生成 qc_alerts；批次最终状态体现导入/部分拒绝/隔离。同一套校验规则通过 FrozenValidatorParityTests 与冻结校验器对拍，防止导入层和黄金校验器口径漂移。当前规则文件登记 6 个规则，运行路径实际触发 5 类（range_violation 尚未被检测代码触发），这一差异在 6.6 中明示。")
  H3(doc, "6.2.3 方案治理与版本切换")
  P(doc, "governance.py 把方案状态迁移封装为事务命令：创建（draft）→激活（active，校验同流域唯一 active并初始化游标）→停用（inactive）→重新激活/回滚（新修订）。每次迁移追加 scheme_revisions 并写审计，schemes.revision 单调递增；回滚指向非活动方案并要求原因。受控删除只允许 admin 对无预报/调度引用的非 active 方案执行，写 scheme_deletions 墓碑，不物理清除修订/审计。模型版本启动时只读登记，参数集支持启动登记与经校验的运行期新版本登记；新版本通过灰度流量、晋升、回滚绑定到方案修订，模型内核不提供上传、热加载或自动训练流量。")
  H3(doc, "6.2.4 预报受理、异步执行与回放")
  P(doc, "forecasting.create_forecast 负责校验角色、活动方案、场次、冻结 Golden 输入与版本，写 input_snapshots、forecasts(queued)、审计/幂等并返回 202；replay_forecast 复制原预报的快照、版本与参数引用创建新任务，不共享结果行。ForecastWorker 用事务 claim 把 queued 改为 running 并持久 attempt_count，经 providers 以内部令牌调用模型服务，轮询作业到终态；成功时一次性写 40 条 forecast_points、forecast_metrics、state_end，并在同一事务中调用 warnings.evaluate_forecast_warnings 对模拟流量峰值做超警判别、写预警与 flood_warning outbox；失败按配置重试并在终态落 error_code/message 与失败通知事件。任务耗时在 UI 详情中直接展示（例如交付版本实测样例约 133 ms、139 ms、126 ms，均为本机回环小样本），不是容量/压测结论。")
  H3(doc, "6.2.5 产品签发、退回与更正")
  P(doc, "products.py 将签发实现为单事务：校验 chief、succeeded+draft、无未澄清 P1、同场次已有产品时走更正规则；计算内容 JSON 与 SHA-256，生成 product_id，插入 products，置发布状态 issued，写 PRODUCT_ISSUED 审计。更正签发需要另一条同场次 succeeded 草稿，并在 products.supersedes_product_id 指向旧产品；旧产品行不动。退回只把 draft 改为 returned 并写意见/审计，不创建产品，之后对该预报再次签发返回 409。产品接口只读，UI 显示 immutable 标签、内容 SHA、签发意见与被更正前序产品（图 6-7）。")
  H3(doc, "6.2.6 自动调度与通知")
  P(doc, "scheduler.py 的 ScheduleWorker 按 QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS 轮询；对到期且 waiting 的调度，按 mode 生成下一个槽位：先检查前序槽位/预报，若 queued/running 则等待，若终态失败则 blocked（next_due_at=NULL），若输入偏移超出则 exhausted；否则冻结输入并创建 queued 预报与 schedule_runs(created) 记录。游标推进只在对应预报成功事务中发生（next_offset += lead_periods，next_due_at 顺延）。通知侧由业务事务写 notifications(pending)，覆盖 product_issued、qc_alert、forecast_failed、flood_warning 四类事件；OperationsWorker 轮询投递，本地 JSONL 是必须成功的渠道，通用 webhook 与企业微信群机器人分别在 QINGHE_NOTIFICATION_WEBHOOK_URL 与 QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL 配置时追加；每次投递更新 attempts、last_attempt_at、last_error、delivered_channels_json，最终状态由配置渠道是否全部成功决定。")
  H3(doc, "6.2.7 幂等、审计与统一错误处理")
  P(doc, "写操作使用 Idempotency-Key 与 request_sha256 防重复；同键同载荷返回原响应，同键异载荷 409。审计在同一显式写事务内追加，包含 actor_role/actor_label、entity_type/entity_id、from/to、reason、details_json、request_id、prev_hash 与 entry_hash；governance.verify_audit_chain 可逐条重算校验。错误处理把领域异常映射为统一结构：认证失败 401、角色不匹配或会话无效 403、资源不存在 404、状态冲突 409、请求体与参数校验 422；业务错误不会以 200 静默返回。请求 ID 贯穿响应、访问日志、模型调用日志与审计。")
  H3(doc, "6.2.8 课程 UC3 复盘、对比与导出")
  P(doc, "compare_forecasts 读取两条预报及其指标，验证 succeeded、同一 snapshot_id、同一关联场次与观测基线后，按 40 个 period_index 对齐计算模拟/观测/差值，并给出指标差值 Δ=对比−基准；不一致或非法 other_id 用 409/422 拒绝。error_analysis_csv 生成带 UTF-8 BOM、CRLF 的 CSV：逐时段段含 observed_q/sim_q/error_q/abs_error/rel_err，随后是指标段（10 项 + na_reason）。export_forecast 输出逐时段模型结果。三者均为只读：不写 forecasts/audit_logs、不建任务、不同步触发模型；证据与 UI 流程见 6.4 图 6-5/6-6 与 7.4。")
  H3(doc, "6.2.9 超警自动判别、预警确认与通知")
  P(doc, "超警判别由 src/qinghe/warnings.py 实现，阈值配置位于 configs/warning/thresholds.yaml，并可由 QINGHE_WARNING_THRESHOLDS_PATH 指向替换文件。配置按 schema_version、name、station_code、metric（当前仅 flow_m3s）、unit 与 levels 校验，阈值必须严格升序，severity 取 P1/P2；默认青河出口 QH-OUTLET 的警戒流量为 500 m3/s、保证流量为 900 m3/s（均为 P1）。判别不单纯依赖人工触发：ForecastWorker 在预报成功落库的同一事务中调用 evaluate_forecast_warnings，对 40 时段模拟流量取峰值并与阈值比较；达到最高层级则写入不可删除的 flood_warnings，以确定性 warning_id 防重，并通过 enqueue_flood_warning_notification 写 notifications(pending)。预警记录、outbox 与业务结果同事务提交，唯一键命中时不重复生成或重复入队。")
  P(doc, "查询与确认通过 GET /api/v1/warnings（listWarnings，四角色可读，支持状态、场次、来源与分页过滤）和 POST /api/v1/warnings/{warning_id}/acknowledge（acknowledgeWarning，仅 inspector 可调用，需 Idempotency-Key 与可选说明）暴露；确认只允许 open→acknowledged 并写 FLOOD_WARNING_ACKNOWLEDGED 审计，不修改原预报、过程线或通知记录。通知侧继续由 OperationsWorker 轮询 outbox 并投递 notifications.jsonl，flood_warning 与 product_issued、qc_alert、forecast_failed 四类事件复用本地日志、通用 webhook 与企业微信群机器人；format_wecom_message 生成含“超警预警”、等级、阈值、峰值与场次的文案。tests/test_o2_warning.py 的 6 项测试覆盖阈值上下界、最高层级、自定义与非法配置、确认权限/幂等及消息格式；全量 pytest 为 109 passed、60 subtests passed。")
  H2("s63", "6.3 接口与数据实现")
  P(doc, "接口实现以 Pydantic 模型 + FastAPI 依赖为主，OpenAPI 3.1 契约是唯一事实源，validate_contract.py 当前校验 44 operations / 18 app_writes / 88 schemas / 365 refs，info.version 0.2.0。契约测试 tests/test_backend.py 逐项核对操作集合、幂等与错误结构；模型服务的两个内部操作使用独立令牌依赖，不接受用户会话。数据实现使用 sqlite3 标准库、显式 SQL 与参数绑定；启动/迁移时执行 DDL、外键与触发器创建，写事务用 BEGIN IMMEDIATE 风格串行化并结合 WAL 读并发；参数集、快照、过程线、指标、审计、幂等、产品与预警等由 28 个触发器保护（15 张表，其中 flood_warnings 与 qc_alerts 仅禁删，其余 13 张表禁改禁删）。")
  P(doc, "持久层没有 ORM 或 Repository 抽象；查询与写入都是服务模块中的显式 SQL，写事务由 BEGIN IMMEDIATE 开启并在成功时 commit、异常时 rollback。迁移对旧库执行增量建表/补列/重建约束，并用 LegacyMigrationTests 验证旧 v1/v2 数据可升级。金额类/浮点类指标按冻结 JSON 保存原文，读取与导出一致，避免“界面看到的 DC”和导出的 DC 来自不同舍入。数据表清单与保护见 5.3 表 5-6。")
  H2("s64", "6.4 前端工作台与界面证据")
  P(doc, "前端是 web/index.html 的单页工作台：原生 HTML/CSS/JS，同源 fetch，ECharts 绘制过程线；按角色显示菜单（管理员：总览、场次与观测、质控告警、运行监控、参数登记、预报工作台、方案管理、审计留痕；预报员/值班长侧重预报与方案；巡检员侧重质控与监控）。所有业务写操作都由后端再次鉴权，前端提示与隐藏按钮不构成权限。")
  P(doc, "以下 10 组图来自 2026-12-30 无头 Edge 实测证据（界面专项证据保留该时点）：课程 UC3 专项 1 张截图（checks=23）、基础工作台回归 9 张截图（checks=42）。组图 6-1 为 4 张回归截图侧栏与身份标识的裁切拼接；图 6-6 的组合上半部分是 ui-forecast-detail-top.png 的导出操作区裁切，下半部分是交付版本实测下载的误差分析 CSV 原样摘录（由脚本读取文件渲染，未改写数值）；图 6-7 由首次签发与更正签发两幅真实截图的同一区域裁切组成。")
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
  P(doc, "截图覆盖的缺口也需如实说明：第一，登录表单页没有单独截图，图 6-1 用登录后的真实侧栏与角色标识裁切证明四个身份与菜单差异，登录流程本身由 UI 回归 checks 与测试覆盖；第二，起报列表没有单独全页图，图 6-3 使用“预报工作台”截图，它同时包含起报/回放表单与预报列表；第三，误差分析下载文件没有单独的“文件管理器”截图，图 6-6 用真实操作区裁切 + 实际 CSV 原文摘录代替；第四，首次/更正产品为同一区域的上下拼接图。以上均为真实界面截图或实际下载文件摘录，登录与起报操作区已在本节图中展示。第五，O2 预警当前没有独立前端面板与截图，其判别、确认与通知由 API、服务测试和 outbox 日志验证。")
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
    ("B-06", "参数集版本登记/灰度已实现；模型热加载未实现", "已实现", "：参数集新版本经校验登记、灰度分桶、晋升/回滚、预报冻结版本；模型内核仍随仓库发布", "模型内核上传/热加载、自动训练与发布流水线未实现", "FR-09–FR-12；5.6.7；6.2.3"),
    ("B-07", "高可用与 99.9%", "移出验收范围", "单机两服务 + 独立数据卷；有健康检查与备份恢复演练", "无多副本/故障转移/负载均衡；无长稳容量证据；报告不宣称生产 SLA", "NFR-05；5.2；7.6 R-04"),
    ("B-08", "审计留痕 ≥5 年", "移出验收范围", "审计哈希链、触发器禁改删；数据库/备份可长期保留", "无 TTL/保留期强制、无冻结基线清理/合规审计演练", "NFR-11；7.6 R-05"),
    ("B-09", "质控规则 range_violation", "配置已登记、运行未触发", "rules.yaml 声明 6 个规则；导入路径实际触发 5 类", "范围异常检测未接入告警生成；告警级别当前均为 P1", "qc.py；5.6.8；7.6 R-06"),
    ("B-10", "多流域/多租户/大文件", "未实现", "单一青河流域、4 个黄金事件；SQLite 单机；CSV 小样本", "无多租户隔离、无分库分表、无大文件流式/断点续传压测", "7.6 R-07；9.2"),
    ("B-11", "外部系统集成", "部分入口", "本地通知日志 + 可选 webhook；企业微信群机器人已完成质控 P1 真实送达（约 0.4 秒）；O2 flood_warning 复用同一通道与文案格式化", "无短信/邮件/水情平台对接；企业微信以外的渠道与接收端回执闭环未做；flood_warning 尚无真实群送达记录", "FR-31；5.6.5；6.6 本表"),
    ("B-12", "模型服务高可用/多实例", "未实现", "单模型服务进程 + 独立作业库；应用侧超时/重试", "无模型多副本调度、无跨进程作业迁移、无队列积压治理", "Compose；7.6 R-08"),
  ], [0.55, 2.05, 1.7, 4.45, 4.35, 2.7], font_size=6.9)
  P(doc, "追踪矩阵还暴露了两个“非需求”但必须记录的空白：一是 O1 实时校正与 O3 集合预报不在任何 FR 中，因此不会被误测为已实现；二是 NFR-05 可用率 99.9% 与 NFR-11 五年保留期移出验收，仍不映射到具体测试，也未被报告表述为已完成。相关边界保留在矩阵与第 7 章风险表中。")


# -*- coding: utf-8 -*-
# Appended to tools/build_report_v4.py by the report owner (v4.1).
# Contains chapters 7-9, references, appendices A-F and the DOCX/PDF build driver.


def chapter7(doc):
  H1("ch7", "第7章 测试与验证")
  P(doc, "本章回答三个问题：证据是否可复现，测试是否覆盖了课程要求的关键路径，以及哪些结论仍只是冻结基线或未验证。全部结果来自 2026-12-31 的本地 main 工作树；pytest 与覆盖率日志、OpenAPI 校验、四场回归与无头 Edge 实测结果均已落盘（无头 Edge 界面专项证据保留 2026-12-30 时点）。远端托管 CI 的 verify 与 container-build-and-http 双作业已通过，交付记录见附录 G。")
  H2("s71", "7.1 测试策略与环境")
  P(doc, "测试按“数值内核—领域服务—接口与契约—页面证据”分层：内核用固定黄金场次做确定性断言；后端用临时 SQLite 库与 FastAPI TestClient 覆盖事务、状态机和权限；契约用轻量校验器检查结构、RBAC 与信任边界；页面用无头 Edge 通过真实 HTTP 驱动，检查 DOM、交互结果、下载文件与截图。测试不访问仓库外路径，不改变 openapi.yaml、黄金资料和冻结参数。")
  T(doc, "表 7-1 测试分层、文件与验证结果", ["层次", "范围与代表文件", "验证结果", "口径说明"], [
    ("数值内核", "模型算子、验证器、水量平衡、黄金对照：tests/test_engine.py、tests/test_validator.py、tests/test_water_balance.py、tests/test_golden.py", "23 passed", "不含 HTTP；固定输入/输出，断言守恒与四场基线"),
    ("后端主流程", "认证/RBAC、质控、方案、预报、产品与审计：tests/test_backend.py", "18 passed", "临时 SQLite + TestClient；覆盖正常与负向路径"),
    ("二期业务规则", "更正、回放、调度、初态与并发边界：tests/test_phase2.py", "6 passed", "状态机与事务边界；断言审计和幂等"),
    ("方案治理与删除", "治理、审计链、受控删除：tests/test_day27.py、tests/test_scheme_delete.py", "9 + 3 passed", "使用真实事务路径；删除仅墓碑化"),
    ("通知与监控", "outbox、重试、健康检查、监控、质控确认与通知边界：tests/test_day28.py、tests/test_day30_increments.py", "14 + 8 passed", "本地 JSONL/可选 webhook；断言投递状态与通知边界"),
    ("可观测与重试", "请求 ID、日志、模型失败重试：tests/test_day29.py", "5 passed", "注入模型失败；断言 attempt_count 延续"),
    ("部署与静态资产", "Compose、Dockerfile、脚本与页面资产：tests/test_deploy_assets.py", "4 passed", "静态一致性检查；不等于容器运行实测"),
    ("回归门禁", "阈值与四场冻结回归：tests/test_regression_gate.py", "4 passed", "含 test_real_four_event_regression"),
    ("参数集版本治理", "运行期参数集登记、灰度分桶、晋升、回滚与冻结：tests/test_r4_rollout.py", "4 passed", "真实模型校验；历史预报冻结"),
    ("课程 UC3 专项", "对比、误差分析、只读与权限：tests/test_uc3_review.py", "5 passed", "覆盖服务端与下载内容"),
    ("超警预警专项", "阈值、流量峰值判别、最高层级、确认权限/幂等与通知文案：tests/test_o2_warning.py", "6 passed", "O2 模拟流量阈值；不依赖真实遥测"),
    ("合计", "tests/ 全量", "109 passed、60 subtests passed、0 failed、0 skipped", "pytest 9.2.0；75.04 s；EXIT=0"),
  ], [1.7, 7.4, 3.0, 3.7], font_size=7.8)
  N(doc, "分组由 tests/ 收集结果归并；每项测试只计入一个文件组，避免重复计数。命令见 7.7 与附录 D；原始日志 report/build/v41-pytest.log。")
  H2("s72", "7.2 自动化测试与覆盖率")
  P(doc, "pytest 共收集并执行 109 个测试，输出 60 个 subtests，全部通过，无 failed、无 skipped，耗时 75.04 s。tests/test_r4_rollout.py 的 4 项测试覆盖参数集运行期登记与 semver/范围校验、幂等重放与载荷冲突 409、灰度稳定分桶与晋升/回滚、真实模型服务校验后冻结版本且历史预报不被后续治理改写；tests/test_uc3_review.py 的 5 项测试覆盖只读对比、误差分析 CSV、基线不一致拒绝与非法查询拒绝；tests/test_day28.py 与 tests/test_day30_increments.py 还覆盖企业微信 errcode 失败、webhook 部分失败不误记送达及重试不产生本地重复；tests/test_o2_warning.py 的 6 项测试覆盖阈值上下界、最高层级、自定义与非法配置、确认权限/幂等及企业微信超警文案。")
  P(doc, "覆盖率通过 coverage run --branch --source=src -m pytest tests 统计，再以 coverage report -m --fail-under=80 检查：4121 条语句、485 条未覆盖、1130 个分支、229 个部分覆盖分支，TOTAL 86%，门禁退出码 0。该结果高于一期冻结基线的 84%。未覆盖部分主要在模型边界分支与页面脚本的主路径之外；UI 行为由无头浏览器证据补充，未计入语句覆盖率。")
  T(doc, "表 7-2 本地实测结果与判据", ["指标", "命令/依据", "验证结果", "判定"], [
    ("测试通过", "python -m pytest tests", "109 passed、60 subtests passed、0 failed、0 skipped（75.04 s）", "通过"),
    ("分支综合覆盖率", "coverage run --branch --source=src -m pytest tests；coverage report -m --fail-under=80", "TOTAL 86%；4121 stmts / 485 miss / 1130 branches / 229 partial", "通过（≥80%）"),
    ("四场冻结回归", "tests/test_regression_gate.py::test_real_four_event_regression；另跑 tests/regression.py", "4/4 与一期冻结基线指标一致；报告指标门限通过", "通过"),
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
  T(doc, "表 7-5 课程用例验收结论", ["用例", "验收目标", "关键 FR", "验证证据", "结论"], [
    ("UC1 制作洪水预报（预报员）", "活动方案上按场次/输入窗起报；返回 202 与 queued；worker 真实调用模型并落库；结果可读", "FR-13–FR-17；E-01", "test_backend、test_day27、test_day28、test_day29、test_phase2；图 6-3/6-4", "通过（不含 O1/O3）"),
    ("UC2 签发预报产品（值班长）", "仅 chief 可签发；未澄清 P1 阻断；产品冻结不可改；更正另立链", "FR-25–FR-28；E-01", "test_day28、test_phase2、test_backend；图 6-7", "通过"),
    ("UC3 历史场次复盘（预报员）", "两条成功预报只读对比与误差分析导出；基线一致校验；无写入", "FR-21–FR-24", "test_uc3_review 5 项；ui-e2e.json 23 checks；图 6-5/6-6", "通过"),
    ("UC4 管理模型与参数（管理员）", "参数集版本登记/校验与灰度、晋升、回滚；方案草稿、激活、停用、回滚、受控删除；版本与审计", "FR-09–FR-12；E-03", "test_r4_rollout、test_day27、test_scheme_delete、test_backend；图 6-2", "通过"),
    ("UC5 数据质量巡检（系统自动）", "导入校验与隔离；规则生成告警；inspector 确认；未澄清 P1 阻断签发", "FR-05–FR-08", "test_validator、test_backend、test_day28；图 6-8", "通过（range_violation 仅登记）"),
  ], [3.0, 4.8, 1.9, 4.2, 1.9], font_size=7.5)
  H2("s76", "7.6 未实现、部分实现与残余风险")
  P(doc, "表 7-6 把范围缺口与工程风险分开陈述。范围缺口（O1、O3、整点自动入库，以及 O2 的真实遥测/多指标/外部联动与回执）不是通过测试就能宣称完成的功能；工程风险（单机、无容量验收、无保留期强制）则应通过运行与治理补足。两者都没有“已解决”的证据。")
  T(doc, "表 7-6 未实现、部分实现与残余风险", ["编号", "事项", "状态", "当前影响", "现有控制/证据", "缺口"], [
    ("R-01", "O1 实时校正、O3 集合预报", "未实现", "不能滚动同化，也不能给出概率/集合预报", "初态人工校正仅限 queued；单模型确定性运行；6.6 明示", "无同化算法、集合成员生成或概率产品"),
    ("R-02", "O2 超警自动判别与预警", "已实现（模拟流量阈值）", "仅覆盖模拟流量峰值，不能覆盖真实遥测、水位/多指标与外部联动", "预报成功同事务按 YAML 阈值判别并写 flood_warnings 与 flood_warning outbox；inspector 可确认并留审计；企业微信群机器人已验证质控 P1 送达，超警文案由测试覆盖；监控页显示投递健康", "无真实遥测、水位/多指标判别、短信/邮件/水情平台联动与外部回执闭环；flood_warning 尚无真实群送达记录"),
    ("R-03", "整点数据自动入库 10 min", "未实现", "依赖人工 CSV 导入或可选收件目录，无自动采集 SLA", "导入可秒级完成；规则/校验完整", "无整点调度采集与 10 min 入库实测"),
    ("R-04", "可用率 ≥99.9%、容量", "移出验收范围", "单机进程故障即中断；无故障转移", "health、WAL、备份恢复与演练；不作 99.9% 可用率验收", "无长稳/容量/故障演练数据；报告不宣称生产 SLA"),
    ("R-05", "审计留痕 ≥5 年", "移出验收范围", "审计链无 TTL，但无强制保留期与冻结基线合规", "追加写、哈希链、不可改删触发器、可备份", "无保留期策略、冻结基线清理与恢复演练"),
    ("R-06", "range_violation 运行触发", "配置已登记", "范围异常不会自动生成告警", "rules.yaml 登记 6 条规则；种子资料触发 5 类 P1", "范围检测未接入告警路径；P2 分级未落地"),
    ("R-07", "通知重试与 webhook", "有界性缺失", "失败按固定间隔无限重试；webhook 仅入口", "本地 JSONL/可选 webhook；失败可见、不回滚业务", "无 DLQ、最大次数/退避上限与人工重放界面"),
    ("R-08", "模型服务高可用", "未实现", "模型进程忙碌/失败时任务只能等待或重试", "应用侧超时、有界重试、显式 failed", "无模型多副本、跨进程迁移或积压治理"),
    ("R-09", "远端托管 CI", "已通过", "verify 与 container-build-and-http 双作业均 success", "GitHub Actions 托管流水线；封版标签 m4-final 指向通过验证的提交", "流水线覆盖范围以工作流定义为准"),
    ("R-10", "单流域与小样本", "范围限制", "SQLite 单库、4 个事件、CSV 小文件；无多租户", "单流域建模、按事件导入", "无多流域/多租户/大文件压测"),
    ("R-11", "会话与秘密管理", "有基础控制", "默认口令/令牌若未替换存在部署风险", "PBKDF2 210000、30 min 会话、HttpOnly/Strict、启动校验", "无多因素认证、口令轮换与集中秘密管理"),
    ("R-12", "页面覆盖", "证据缺口", "登录表单、起报顶部列表、误差导出示例与 O2 预警均无独立截图", "6.4 用真实截图/裁切及下载文件摘录补证；O2 由 API、服务测试与 outbox 日志验证", "未提供独立登录页/起报列表页截图；O2 预警无独立前端面板"),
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
  N(doc, "证据索引：report/build/v41-pytest.log、v41-coverage.log、v41-o2.log、v41-contract.log、v41-ruff.log、v41-docs.log、v41-regression.json；界面证据位于 _evidence/forecast-review/ui-e2e.json、_evidence/forecast-review/regression-ui/ui-e2e.json、_evidence/r6-browser-controls/ui-e2e.json；通知送达时延位于 _evidence/r8-wecom-latency/result.json；本机负载读数位于 _evidence/r9-nfr/load-result.json。远端 CI 与交付记录见附录 G。")


def chapter8(doc):
  H1("ch8", "第8章 课程要求对照")
  P(doc, "本章把课程要求、报告章节、功能需求与可验证证据放在一张对照表中。课程要求只取课件原义；项目扩展与裁剪在“结论”列明确标出，避免把“做了类似的工程功能”写成“完成了选做”。")
  H2("s81", "8.1 课程要求总览")
  T(doc, "表 8-1 课程要求与本报告对照", ["课程要求", "出处/原义", "本报告对应", "证据", "结论"], [
    ("五项用例 UC1–UC5", "课件 p11：制作洪水预报、签发预报产品、历史场次复盘、管理模型与参数、数据质量巡检", "4.2 用例模型、4.4、7.5、附录 A.2", "图 4-1；表 7-5；附录 A", "五项均有实现与证据；边界见 6.6"),
    ("六类非功能需求", "课件 p14：性能、时效、可用、安全、审计、可维护", "4.6 表 4-6、4.9 追踪矩阵、8.5", "NFR-01–13；表 7-3", "关键类有控制；可用率/保留期等待实测裁剪"),
    ("必做 M1–M5", "课件 p44：数据入库与质控、预报流水线、结果管理、方案管理、留痕", "4.3、8.2", "表 8-2；表 7-1", "M1–M5 全部实现；M3 分期承载"),
    ("选做 O1–O4", "课件 p44：O1、O2、O3、O4；其中 O4 为 Web 界面（基础工作台）", "4.3、8.3", "表 8-3；图 6-1–6-10", "O2 已实现（模拟流量阈值）；O4 已实现；O1/O3 未实现"),
    ("统一编号报告", "本版提纲与编号冲突清单", "1.4、全文、附录 A", "表 1-2；核验脚本", "UC/FR/NFR/M/O/E 分列；无旧编号混用"),
    ("可复现与证据", "课程总结与工程复核要求", "第 7 章、附录 D", "v41-*.log；截图；备份演练", "本地可复现；远端 CI 双作业通过"),
  ], [1.9, 4.8, 2.6, 3.3, 3.4], font_size=7.4)
  H2("s82", "8.2 必做M1–M5")
  P(doc, "M1–M5 只表示课件 p44 的五项必做功能，不表示里程碑。四周里程碑在本报告中统一称“里程碑 1–4”。")
  T(doc, "表 8-2 必做功能对照", ["必做", "课件要求", "对应 FR", "实现与证据", "结论"], [
    ("M1", "数据入库与质控", "FR-05–FR-08", "CSV 导入/校验/幂等；隔离批次；5 类 P1 告警；inspector 确认；图 6-8；表 7-1", "已实现（range_violation 仅登记）"),
    ("M2", "预报流水线", "FR-13–FR-19", "活动方案起报 202、worker 真 HTTP 调模型、快照/状态机/有界重试；调度游标；图 5-5/5-6", "已实现；无 O1/O3"),
    ("M3", "结果管理", "FR-17、FR-21–FR-28", "过程线/指标/未状态只读；对比、两类 CSV；产品签发/更正/只读；图 6-4–6-7", "已实现"),
    ("M4", "方案管理", "FR-09–FR-12", "运行期参数集版本登记/校验；灰度、晋升、回滚与版本冻结；方案草稿/修订/激活/停用/回滚/受控删除；图 6-2", "已实现（不热改模型内核）"),
    ("M5", "留痕", "FR-04、FR-29、FR-31", "同事务审计哈希链、幂等键、不可变触发器、请求 ID、通知 outbox；图 6-10", "已实现；五年保留期移出验收范围"),
  ], [0.8, 2.1, 2.2, 7.2, 3.5], font_size=7.6)
  H2("s83", "8.3 选做O1–O4")
  P(doc, "O1 实时校正与 O3 集合预报未实现；O2 已基于模拟流量与 YAML 阈值实现超警自动判别、不可变预警记录、确认与消息通知（预报成功同事务触发，无独立前端面板，不含真实遥测或外部应急联动）；O4 四角色工作台已交付并通过无头 Edge 回归。O1/O3 未实现不等于 UC1 未实现，UC1 的制作预报采用确定性单模型。")
  T(doc, "表 8-3 选做功能对照", ["选做", "课件原义（原文名称）", "裁剪/实现", "对应 FR", "结论"], [
    ("O1", "实时校正", "未实现。仅有 queued 预报的人工初态校正，不等同于实时滚动校正或同化", "无（FR-20 为人工校正）", "未实现"),
    ("O2", "预警推送：超警自动判别 + 消息通知", "预报成功同事务按 configs/warning/thresholds.yaml 判别模拟流量峰值：warning 500 m3/s、guarantee 900 m3/s（均 P1），写入不可删除 flood_warnings 并追加 flood_warning outbox；GET /api/v1/warnings 列表与 inspector 确认；本地 JSONL + 可选 webhook/企业微信群机器人", "FR-31；tests/test_o2_warning.py；6.2.9", "已实现（模拟流量阈值）"),
    ("O3", "集合预报", "未实现。单模型单次确定性运行；集合预报情景 CSV 仅静态资料，不进入运行路径", "无", "未实现"),
    ("O4", "Web 界面（基础工作台）", "四角色登录与工作台、方案、起报/回放、详情、对比/导出、产品、告警、监控、审计", "FR-01–FR-32 的界面承载；表 5-7", "已实现"),
  ], [0.8, 3.8, 5.5, 2.9, 2.8], font_size=7.5)
  H2("s84", "8.4 课程用例UC1–UC5")
  T(doc, "表 8-4 课程用例与需求/测试映射", ["UC", "参与者", "对应 FR", "SRS 详述", "验收证据", "结论"], [
    ("UC1 制作洪水预报", "forecaster", "FR-13–FR-17；FR-22", "附录 A.2 UC1", "表 7-5；图 6-3/6-4/6-6", "通过"),
    ("UC2 签发预报产品", "chief", "FR-25–FR-28；FR-22", "附录 A.2 UC2", "表 7-5；图 6-7", "通过"),
    ("UC3 历史场次复盘", "forecaster（四角色只读）", "FR-14、FR-21–FR-24", "附录 A.2 UC3", "test_uc3_review；图 6-5/6-6", "通过"),
    ("UC4 管理模型与参数", "admin", "FR-09–FR-12", "附录 A.2 UC4", "表 7-5；图 6-2", "通过"),
    ("UC5 数据质量巡检", "系统自动；inspector 确认", "FR-05–FR-08", "附录 A.2 UC5", "表 7-5；图 6-8", "通过"),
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
    ("需求与用例建模", "UC1–UC5 原义、FR-01–FR-32、NFR 六类、追踪矩阵、DFD 0/1 层", "第 4 章；附录 A"),
    ("软件架构与事务设计", "五层模块化单体 + 独立模型服务；SQLite WAL、显式 IMMEDIATE 事务、不可变触发器", "第 5 章；ADR-01–08"),
    ("API 契约与安全", "OpenAPI 3.1、Pydantic、RBAC、幂等键、内部令牌、错误映射", "表 5-7；第 7.3；openapi.yaml"),
    ("数据库治理", "27 表、28 触发器、审计哈希链、方案墓碑、只读参数集", "5.3、5.6；storage.py；tests/test_day27.py、tests/test_day29.py"),
    ("异步任务与可靠性", "queued/running 状态机、持久重试、调度游标、outbox 重试边界", "5.5、5.6.4/5.6.5；图 5-5；tests/test_day28.py、tests/test_day29.py"),
    ("测试与证据工程", "分层测试、黄金回归门禁、契约校验、无头 Edge、日志落盘、报告核验", "第 7 章；图 6-1–6-10；附录 D"),
    ("DevOps 与运维", "Compose、环境变量、健康检查、JSONL 日志、备份/恢复演练", "5.2、5.9、6.5；附录 C"),
    ("沟通与边界表达", "编号统一、旧编号废弃、未实现显式化、证据快照与偏差清单", "1.4；6.6；7.6；9.2"),
  ], [3.6, 7.4, 4.5], font_size=7.8)
  H2("s87", "8.7 交付物清单")
  T(doc, "表 8-7 交付物与状态", ["交付物", "位置", "状态/说明", "复核入口"], [
    ("系统源码（模型内核+应用）", "src/xaj/、src/qinghe/", "已实现；当前交付版本", "README；附录 C"),
    ("Web 工作台", "web/index.html 及静态资产", "四角色基础工作台；无前端框架依赖", "6.4；node scripts/ui_smoke_*.mjs"),
    ("OpenAPI 契约", "openapi.yaml（3.1，info 0.2.0）", "44 操作/88 schemas/365 refs；validate_contract 通过", "附录 B；表 5-7"),
    ("自动化测试", "tests/", "109 tests、60 subtests，86% 分支覆盖率", "第 7 章；附录 D"),
    ("黄金数据/参数/规则", "data/golden/、configs/params/、configs/qc/", "冻结；运行期只读登记", "附录 E；第 2 章"),
    ("部署资产", "Dockerfile、compose.yaml、scripts/", "静态测试通过；容器运行属冻结基线证据", "附录 C；test_deploy_assets"),
    ("报告 DOCX/PDF", "report/青河流域洪水预报系统（二期）总结报告_v4.1.docx/.pdf", "由 tools/build_report_v4.py 生成", "tools/check_report_v4.py；report/build/v41-report-check.log"),
    ("证据日志与截图", "report/build/v41-*.log、_evidence/forecast-review/、_evidence/r6-browser-controls/、_evidence/r8-wecom-latency/、_evidence/r9-nfr/", "交付版本实测记录与界面截图", "附录 D"),
    ("项目文档", "README.md、docs/", "交付说明、需求、架构、测试、运行手册与交接记录", "本报告第 4–6 章；附录 A/C"),
  ], [2.8, 4.8, 4.9, 3.0], font_size=7.5)


def chapter9(doc):
  H1("ch9", "第9章 总结与展望")
  P(doc, "二期将一期的数值模型推进为可运行、可追溯、可复核的业务系统，在单机课程范围内实现了课程五项用例的主流程、必做 M1–M5 与 Web 基础工作台 O4。v4.1 将需求、交付结果、验证证据与能力边界统一在同一套编号和证据链中。")
  H2("s91", "9.1 主要成果")
  BL(doc,
    "业务闭环：从 CSV 资料、质控告警、冻结输入快照、方案版本、queued 异步计算、有界重试，到 chief 复核签发、不可变产品、更正链与 only-read 复盘，形成可审计的完整路径。",
    "可追溯约束：输入快照 content_sha256、方案修订、产品 content_sha256 与线性 supersedes 链、同事务审计哈希链、幂等键与不可变触发器共同保证“谁在何时基于何版本做了什么”。",
    "课程 UC3：只读对比与误差分析 CSV 支撑历史复盘，5 项专项测试覆盖边界条件与只读性；无头 Edge 23 项检查验证页面与下载行为一致。",
    "工程化交付：109 个测试/60 subtests、86% 分支覆盖率、契约 44 操作/18 写操作/88 schemas/365 refs、四场回归 4/4、Compose/健康检查/备份恢复/JSONL 日志；数字均有交付版本或冻结基线来源。",
    "O2 超警预警：基于模拟流量与 YAML 阈值的自动判别、不可变预警记录、inspector 确认与 outbox 通知（四类业务事件）；6 项专项测试通过，全量 109 tests / 60 subtests。",
    "治理与表达：统一 UC/FR/NFR/M/O/E 编号，废弃旧 SRS UC1–UC8；将 O1/O3 未实现、O2 的模拟流量单指标/无外部联动边界、可用率/保留期/整点入库未验证在正文中明确列出。")
  H2("s92", "9.2 不足与未实现")
  P(doc, "课程选做中 O1 实时校正、O3 集合预报未实现；O2 已实现基于模拟流量与 YAML 阈值的超警自动判别、不可变预警记录、inspector 确认与消息通知（含企业微信群机器人质控 P1 真实送达，超警文案由测试覆盖），但不覆盖真实遥测、水位/多指标、短信/邮件/水情平台联动、外部应急回执或独立前端面板。整点数据 10 min 内自动入库未实现，99.9% 可用率与五年审计保留期移出验收范围。模型内核上传/热加载、模型自动训练发布、消息队列/微服务网关、真实遥测驱动的多指标预警与外部应急联动、企业微信以外的渠道闭环、DLQ 与人工重放、容量与长稳测试、多流域多租户均不存在；已实现的是参数集版本登记、灰度、晋升/回滚、预报冻结以及模拟流量阈值超警判别与通知，不宣称未做的能力。")
  P(doc, "工程层面仍有具体债务：模型服务单实例、通知失败无限重试、webhook 无接收端闭环、浏览器仅 Edge 无头覆盖、截图未单独覆盖登录页/起报列表页/导出文件示例；O2 目前仅模拟流量单指标/最高层级单条预警，尚无真实群送达记录、外部回执或独立前端面板。它们分别限制可靠性、运维闭环、页面证据与独立复现能力，不能以“本地通过”替代。")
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
    "[3] 青河流域洪水预报系统（二期）项目组. 需求规格说明书 docs/SRS.md：现行编号 UC1–UC5、FR-01–FR-28、NFR-01–NFR-06；报告对照编号见附录 G.6[Z]. 2026-12-31 工作树.",
    "[4] 青河流域洪水预报系统（二期）项目组. 测试报告 docs/测试报告.md 与冻结基线 data/golden/baseline.json[Z]. 2026-12-31 工作树.",
    "[5] OpenAPI Initiative. OpenAPI Specification Version 3.1.0[EB/OL]. https://spec.openapis.org/oas/v3.1.0.",
    "[6] SQLite Consortium. SQLite Documentation: Write-Ahead Logging, Foreign Key Support, CREATE TRIGGER[EB/OL]. https://www.sqlite.org/docs.html.",
    "[7] FastAPI. FastAPI Documentation: Dependencies, Security, TestClient[EB/OL]. https://fastapi.tiangolo.com/.",
    "[8] Python Packaging Authority. pytest Documentation: Subtests and Coverage Integration[EB/OL]. https://docs.pytest.org/.",
    "[9] Microsoft. Microsoft Edge WebDriver / Headless mode Documentation[EB/OL]. https://learn.microsoft.com/microsoft-edge/webdriver-chromium/.",
    "[10] 青河流域洪水预报系统（二期）项目组. 一期率定冻结基线：data/golden/phase1/calibration_result.json、configs/params/qinghe/calib-2023A.yaml[Z]. 2026.",
    "[11] RFC 9110. HTTP Semantics[S]. IETF, 2022. https://www.rfc-editor.org/rfc/rfc9110.",
    "[12] 青河流域洪水预报系统（二期）项目组. 报告 v4.1 数据事实与编号对照清单[Z]. 内部编写资料, 2026-12-31.",
  ]
  for it in items:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.32
    add_run(p, it, size=9.5, color=INK)


def appendixA(doc):
  H1("appA", "附录A SRS精简版")
  P(doc, "本附录是正文第 4 章的统一编号需求基线摘要，供评审脱离 docs/SRS.md 单独阅读。UC 只保留课件原义的五项；FR 为本项目可追踪清单；E 为扩展；M/O 为课件必做/选做。正文 4.4 已给出每条 FR 的详细前置/主流程/后置/验收，本附录按编号汇总并保留可测口径。")
  H3(doc, "A.1 角色与权限摘要")
  T(doc, "表 A-1 角色与最小权限", ["角色", "说明", "允许的代表性操作", "禁止/边界"], [
    ("admin", "管理员", "参数集版本登记与灰度/晋升/回滚、方案创建/激活/停用/回滚/受控删除、审计查询、监控；模型版本只读", "不能起报、不能签发/退回产品、不能确认质控告警"),
    ("forecaster", "预报员", "起报、回放、读方案/预报/结果、对比与两类导出、读监控（按实现开放）", "不能签发/退回、不能管理方案、不能确认告警"),
    ("chief", "值班长", "复核、退回、首次签发、更正签发、queued 预报初态校正；只读产品/结果/监控", "不能起报、不能管理方案、不能确认告警"),
    ("inspector", "巡检员", "导入质控资料、查看/确认告警。资料来自已冻结的黄金场次或其导入批次", "不能签发/管理方案/起报；确认仅限关联场次"),
  ], [1.8, 2.0, 8.0, 4.0], font_size=7.8)
  H3(doc, "A.2 UC1–UC5 详述")
  ucs = [
    ("UC1 制作洪水预报", "参与者 forecaster；前置：已登录、存在 active 方案与可读场次、模型服务可用。主流程：选择活动方案与历史场次（或输入窗）发起预报，服务端冻结输入快照与方案修订/参数版本，写 queued 预报并返回 202；ForecastWorker 认领并调用独立模型服务，成功后落过程线、指标与 state_end，页面轮询显示详情。后置：只读结果可查；失败按有界重试，耗尽为 failed。异常：非活动方案、场次/快照冲突、模型服务超时或不可用返回明确 4xx/5xx 或 failed，不产生正式产品。验收：FR-13–FR-17；202 与 queued、真实 HTTP 调用、重试与结果落库测试通过。边界：不包含 O1 实时校正与 O3 集合预报。"),
    ("UC2 签发预报产品", "参与者 chief；前置：预报 succeeded 且发布状态为 draft、同场次无未澄清 P1 告警、当前无产品。主流程：chief 复核后签发；事务写 products（冻结 content_json + SHA-256）与 issued 状态、PRODUCT_ISSUED 审计与 product_issued 通知；若是对已签发场次的更正，则用另一条 succeeded 新草稿签发，新产品 supersedes_product_id 指向旧产品。后置：产品不可改删；更正链线性保留；原预报结果不变。异常：非 chief 403；非 succeeded/已签发/存在 P1 返回 409；重复签发冲突。验收：FR-25–FR-28；不提供撤回/作废接口。"),
    ("UC3 历史场次复盘", "参与者 forecaster（对比/导出接口对四角色只读开放）；前置：存在至少一条 succeeded 预报，对比需要另一条 succeeded 且同一输入快照、同一观测基线的预报。主流程：在详情页选择对比预报，读取两侧元信息、指标差值与 40 点差值；查看对比过程线；导出逐时段 CSV 或误差分析 CSV。后置：不写业务表、不创建任务、不追加审计；误差分析 error_q = sim_q − observed_q，缺失值给 na_reason。异常：未成功预报、快照/基线不一致、非法参数返回 409/422。验收：tests/test_uc3_review.py 5 项、UI 23 checks。边界：不是实时校正，也不产生新产品。"),
    ("UC4 管理模型与参数", "参与者 admin；前置：已登录且为管理员；模型版本与初始参数集随仓库只读登记，管理员可运行期登记经校验的新参数集版本。主流程：查看登记版本并追加参数集版本；配置灰度并验证分桶流量；执行晋升或回滚；创建方案草稿并绑定 xaj 1.0.0/xaj、qinghe、冻结参数集与调度方式；以 reason 激活/切换/停用/回滚（每次生成新修订并审计）；对 inactive 且无预报/回放/调度/初态引用的方案执行受控删除，写墓碑。后置：每流域至多一个 active；历史修订可审计；删除不物理清除历史。异常：激活冲突、越权、删除已使用/活动方案返回 4xx。验收：FR-09–FR-12、E-03；不提供模型内核热加载或原地修改已有参数集。"),
    ("UC5 数据质量巡检", "参与者系统自动识别、inspector 确认（admin 可查看但不能确认）；前置：提供批次 CSV 与来源。主流程：校验表头/编码/时间/未知列/行数，按 source_name+raw_sha256 幂等；有效行入 observations，异常行进入隔离/告警（missing_value、negative_value、time_regression、interval_violation；range_violation 已登记但当前运行未触发）；inspector 确认告警并写说明，不修改原始资料。后置：未澄清 P1 阻断关联场次签发；确认与操作留痕。验收：FR-05–FR-08；种子资料 5 条 P1；1 个有效批次+2 个隔离批次。边界：不是自动遥测采集。"),
  ]
  for title, text in ucs:
    H3(doc, title)
    P(doc, text, size=9.7)
  H3(doc, "A.3 功能需求清单 FR-01–FR-32")
  T(doc, "表 A-2 功能需求清单（域/名称/映射/可测口径）", ["编号", "域", "名称", "映射", "可测口径（摘要）"], [
    (a, b, name, mapping, desc) for a, b, name, desc, mapping, evidence in FR_CATALOG
  ], [0.9, 1.25, 2.25, 1.65, 8.95], font_size=6.9)
  H3(doc, "A.4 非功能需求清单 NFR-01–NFR-13")
  T(doc, "表 A-3 非功能需求清单", ["编号", "类别", "要求", "实现/裁剪"], [
    ("NFR-01", "性能", "单次 40 时段预报 ≤5 min", "本机实测 126–139 ms；异步不阻塞请求"),
    ("NFR-02", "性能", "长计算不阻塞事件循环", "202 受理；模型在独立 worker/进程"),
    ("NFR-03", "时效", "整点数据 10 min 内入库", "CSV 手工导入秒级；无整点自动采集/收件监听"),
    ("NFR-04", "时效", "UI 1 s 轮询到终态；调度按期", "1 s 轮询；ScheduleWorker 轮询可配；游标实测 0→4"),
    ("NFR-05", "可用", "可用率 ≥99.9%", "单机健康检查/备份；无故障转移与长稳容量证据"),
    ("NFR-06", "可用", "失败可恢复且不丢业务", "状态/重试计数持久、备份恢复、outbox 不回滚业务"),
    ("NFR-07", "安全", "认证、会话、最小权限", "PBKDF2 210000、30 min 会话、HttpOnly/Strict、服务端 RBAC"),
    ("NFR-08", "安全", "输入校验与注入/默认口令防护", "Pydantic、参数化 SQL、CSV 校验、启动时校验替换默认口令/令牌"),
    ("NFR-09", "安全", "模型服务隔离与内部令牌", "独立 :8001；X-Internal-Token；不共享业务库连接"),
    ("NFR-10", "审计", "关键操作可追溯、不可抵赖", "同事务哈希链、幂等键、产品/快照/过程线不可变触发器、请求 ID"),
    ("NFR-11", "审计", "留痕 ≥5 年", "审计只追加、无 TTL/保留期强制；备份可长期保留；移出验收范围"),
    ("NFR-12", "可维护", "改配置不改代码", "参数/质控规则/模型版本 YAML；33 个 QINGHE_* 环境变量；参数集版本可运行期登记并灰度生效，模型内核/部分规则非热更新"),
    ("NFR-13", "可维护", "结构清晰、可测、可部署", "分层模块、109 测试/60 subtests、86% 覆盖率、OpenAPI/Compose/日志"),
  ], [1.0, 1.4, 3.4, 9.2], font_size=7.3)
  N(doc, "需求编号与实现/测试映射详见正文表 4-9；本附录不替代完整 SRS 的接口细节与数据字典，但保留评审所需的角色、用例、FR 与 NFR 基线。E-01 自动调度与游标/排队初态校正、E-02 监控健康检查审计与通知、E-03 受控删除未使用方案、E-04 认证会话与四角色最小权限为项目扩展，分别由 FR-18–FR-20、FR-29–FR-32、FR-11、FR-01–FR-04 承载。")


def appendixB(doc):
  H1("appB", "附录B OpenAPI 44个操作与角色矩阵")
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
  T(doc, "表 B-1 OpenAPI 操作、角色与业务写标记", ["#", "方法与路径", "operationId", "允许角色", "业务写"], rows,
   [0.55, 5.1, 4.05, 4.05, 1.45], font_size=6.7)
  N(doc, "生成口径：openapi.yaml；操作计数 44、app_writes 18。schemas=88、refs=365 由 tools/validate_contract.py 输出，写入 7.3。本表不把 27 张表/28 个触发器与 app_writes 混用。")
  H3(doc, "B.1 契约关键约定摘要")
  BL(doc,
    "认证：应用操作使用 bearerAuth 会话 Cookie；模型服务 /api/v1/models/xaj/run 与 /jobs/{job_id} 使用 X-Internal-Token 与内部 job_id，不返回给浏览器。",
    "幂等：业务写接口要求 Idempotency-Key；相同 actor+key+payload 返回首次结果，相同 key 不同 payload 返回 409 IDEMPOTENCY_KEY_REUSED。",
    "错误：统一 ErrorEnvelope；至少覆盖 400/401/403/404/409/422/500 的明确语义。",
    "只读复盘：compare 与 error-analysis 不在 18 个 app_writes 内，不写业务表、不产生新产品、不追加审计。",
    "边界：契约只描述当前实现；运行期参数集版本登记/灰度已纳入实现，O2 基于模拟流量的超警判别、预警列表与 inspector 确认已纳入契约；没有集合预报、真实遥测多指标预警、外部应急联动、模型内核上传/热加载、DLQ/人工重放、产品撤回/作废接口。")


def appendixC(doc):
  H1("appC", "附录C 运行手册摘要")
  P(doc, "本附录面向本地复核与课程演示。更完整的安装/部署说明以 README 与 docs/ 为准；两者由文档负责人维护，若有差异以当前实现与 Compose 文件为准。运行手册不承诺生产高可用。")
  H3(doc, "C.1 前置与依赖")
  BL(doc,
    "Python 3.14.8（本机实测）、Node 20+（用于 UI 脚本）、Microsoft Edge 159+（无头实测）、Docker Desktop/Compose（可选容器运行，冻结基线验证）。",
    "Python 依赖从 requirements.txt 安装；python-docx、pypdf、PyYAML、coverage（在 _probe/pylibs）与测试依赖按本机环境准备；UI 脚本使用仓库内 Node 依赖。",
    "黄金资料固定为 4 个事件；参数集 fixed YAML；运行不读取仓库外路径。")
  H3(doc, "C.2 本地启动（PowerShell）")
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
  H3(doc, "C.3 健康检查、日志与监控")
  BL(doc,
    "GET /health 返回 database、param_registry、model_service 三项依赖检查，并附 notification_delivery、runtime、http_requests 状态；任一检查非 ok 时整体为 degraded，页面/脚本应显式处理。",
    "应用与模型的请求日志为 <QINGHE_LOG_DIR>/access.jsonl 与 model-calls.jsonl（默认 <业务库目录>/logs），每行 JSON，带 request_id/耗时/状态；不写敏感信息。",
    "运行监控：GET /api/v1/monitoring/daily 按 Asia/Shanghai 自然日统计；无样本返回空值；通知投递健康读取 /health 的 notification_delivery（pending/delivered/failed 与最早未送达时间），页面同时展示日监控与通知健康。",
    "通知本地渠道写 <业务库目录>/notifications.jsonl；设置 QINGHE_NOTIFICATION_WEBHOOK_URL 或 QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL 后并行投递；覆盖 product_issued、qc_alert、forecast_failed、flood_warning 四类事件；失败按 QINGHE_NOTIFICATION_RETRY_SECONDS 固定间隔重试，无最大次数上限、无 DLQ/人工重放。O2 超警阈值位于 configs/warning/thresholds.yaml，可由 QINGHE_WARNING_THRESHOLDS_PATH 覆盖，判别在预报成功事务内完成。")
  H3(doc, "C.4 备份、恢复与审计核验")
  BL(doc,
    "备份/恢复演练脚本：scripts/backup_restore_drill.py；审计链校验为 governance.verify_audit_chain(conn)，脚本与测试均可调用。具体命令以脚本 --help 与 README 为准。",
    "备份前记录业务库路径；恢复在隔离目录执行后以只读方式核对 audit_logs 链、products content_sha256 与方案修订。SQLite WAL 下备份应使用在线备份 API/停写窗口，不能简单复制未合并的 -wal。",
    "审计链只追加，任何直接 UPDATE/DELETE 都会被触发器或哈希校验发现；发现断链应停止写入并保全现场，不以重建链掩盖。")
  H3(doc, "C.5 Compose 运行")
  BL(doc,
    "docker compose up -d --build；compose 定义应用与模型服务、宿主端口映射与独立卷；容器内应用监听 8000/模型 8001。",
    "宿主端口由 QINGHE_HTTP_PORT 等控制，默认仅绑定本机；若开放到外部需自行承担 TLS、访问控制与网络边界责任。",
    "容器化证据包括冻结环境验证与 GitHub Actions 的 container-build-and-http 作业通过；交付版本本地数字来自真实工具链，本地 Docker 未重新启动。")
  H3(doc, "C.6 测试与证据运行")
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
  H3(doc, "C.7 报告构建与停止服务")
  BL(doc,
    "报告：python -X utf8 tools/build_report_v4.py；核验：python -X utf8 tools/check_report_v4.py；构建日志在 report/build/v41-build.log，核验日志在 report/build/v41-report-check.log。",
    "构建脚本调用 LibreOffice（Windows 默认 C:\\Program Files\\LibreOffice\\program\\soffice.exe）转 PDF，并依据 PDF 书签回填目录页码；如 LibreOffice 不可用会显式失败，不伪称生成 PDF。",
    "停止本地服务：在对应终端 Ctrl+C；确认 8000/8001 端口释放。数据可用 --db/工作目录参数隔离；演示环境可删除临时工作目录，但保留 _evidence 与 report/build 证据。")


def appendixD(doc):
  H1("appD", "附录D 测试用例与证据索引")
  P(doc, "本附录的路径均相对仓库根目录。验证证据快照时间为 2026-12-31（Asia/Shanghai）；无头 Edge 截图与真实送达界面专项证据保留 2026-12-30 时点。一期冻结基线 data/golden/baseline.json 与一期图表仅作为一期对照，不参与当前结论。")
  H3(doc, "D.1 稳定日志与结果快照")
  T(doc, "表 D-1 验证证据文件与结果", ["文件", "命令/来源", "结果摘要", "用途"], [
    ("report/build/v41-pytest.log", "python -m pytest tests", "109 passed、60 subtests、0 failed/skipped；75.04 s；EXIT=0", "自动化测试主证据"),
    ("report/build/v41-coverage.log", "coverage run --branch --source=src -m pytest tests；coverage report -m --fail-under=80", "TOTAL 86%（4121 statements / 485 missed / 1130 branches / 229 partial）；EXIT=0", "覆盖率门禁证据"),
    ("report/build/v41-o2.log", "python -m pytest tests/test_o2_warning.py", "6 passed、EXIT=0", "O2 超警预警专项证据"),
    ("report/build/v41-contract.log", "python tools/validate_contract.py", "operations=44、app_writes=18、schemas=88、refs=365；OK；EXIT=0", "契约结构与 RBAC 证据"),
    ("report/build/v41-ruff.log", "python -m ruff check src tests tools scripts", "All checks passed!；EXIT=0", "静态代码质量门禁证据"),
    ("_evidence/forecast-review/ui-e2e.json", "node scripts/ui_smoke_uc3_review.mjs", "UI_E2E_OK checks=23 screenshots=1", "UC3 页面/下载证据"),
    ("_evidence/forecast-review/regression-ui/ui-e2e.json", "node scripts/ui_smoke_day28.mjs", "UI_E2E_OK checks=42 screenshots=9", "基础工作台回归证据"),
    ("_evidence/r6-browser-controls/ui-e2e.json", "node scripts/ui_smoke_r6.mjs", "控件专项 checks=24 screenshots=3", "调度、初态校正与受控删除控件证据"),
    ("report/build/v41-regression.json", "python -X utf8 tests/regression.py --json report/build/v41-regression.json", "4/4 与一期冻结基线指标一致；门限通过", "四场数值回归"),
    ("report/build/v41-report-check.log", "python tools/check_report_v4.py", "由本报告核验生成；见文末核验摘要", "报告结构/数字/PDF 证据"),
  ], [3.5, 4.2, 5.4, 2.5], font_size=7.2)
  N(doc, "覆盖率命令需将 _probe/pylibs 加入 PYTHONPATH（本机全局 python 未安装 coverage）。v41-contract.log 由交付版本 validate_contract.py 运行捕获，未修改 openapi.yaml；契约数字以该日志为准。")
  H3(doc, "D.2 测试文件与需求覆盖")
  T(doc, "表 D-2 测试文件、数量与主要覆盖", ["测试文件", "收集数", "主要覆盖 FR/主题", "分层"], [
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
  H3(doc, "D.3 截图与页面证据")
  T(doc, "表 D-3 当前版本截图与图题对应", ["源文件", "本报告图号", "内容", "来源"], [
    ("_evidence/forecast-review/regression-ui/ui-forecast-detail-top.png", "图 6-1（裁切）", "四角色工作台身份标识拼接", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-schemes.png", "图 6-2", "方案管理/激活回滚/删除入口（admin）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-replay-draft.png", "图 6-3", "起报与预报列表（forecaster；快照回放）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-forecast-detail.png", "图 6-4", "预报详情/指标/过程线/未状态（forecaster）", "交付版本回归"),
    ("_evidence/forecast-review/ui-forecast-compare.png", "图 6-5", "UC3 对比：指标差值/过程线/逐时段（forecaster）", "交付版本 UC3 实测"),
    ("_evidence/forecast-review/regression-ui/ui-forecast-detail-top.png + forecast-fc_fec613d7fe2642b7-error-analysis.csv", "图 6-6", "导出按钮裁切 + 真实误差分析 CSV 摘录", "交付版本 UC3 实测"),
    ("_evidence/forecast-review/regression-ui/ui-product-issued.png 与 ui-product-corrected.png", "图 6-7", "首次签发与更正签发（chief；不可变/链）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-alerts-acknowledged.png", "图 6-8", "质控告警确认（inspector）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-monitoring.png", "图 6-9", "运行监控与通知投递健康（admin）", "交付版本回归"),
    ("_evidence/forecast-review/regression-ui/ui-audit.png", "图 6-10", "审计链查询（admin）", "交付版本回归"),
  ], [6.2, 1.5, 5.9, 1.6], font_size=6.9)
  P(doc, "页面证据编排说明：登录表单页没有独立截图，图 6-1 从四张真实工作台截图裁切登录后身份标识；起报页没有独立全页图，图 6-3 使用含起报表单与记录列表的回放截图；误差分析下载文件没有独立文件示例图，图 6-6 由真实详情按钮裁切与无头 Edge 下载的误差 CSV 前 5 时段/指标汇总拼成，并完整标注文件名、字节数、编码与行数。")
  H3(doc, "D.4 冻结基线证据与交付版本边界")
  BL(doc,
    "冻结基线：一期本地 HTTP、容器化、备份恢复演练、早期回归 JSON 与截图，作为数值与部署历史的对照留存，不作为 v4.1 当前测试结果。",
    "当前交付：109 tests/60 subtests（含 O2 超警预警 6 项专项）、86% 分支覆盖率、契约 44/18/88/365、四场回归运行、UC3 与基础工作台两项无头 Edge 实测、真实模型端到端演示、浏览器控件 24 checks、企业微信真实送达约 0.4 秒、本机负载读数、报告构建与核验。",
    "不作结论：真实生产遥测、99.9% 可用率（已移出验收）、容量/长稳/渗透测试、企业微信以外的 webhook 接收端行为。")


def appendixE(doc):
  H1("appE", "附录E 黄金数据、参数集与配置")
  P(doc, "本附录记录二期运行的冻结数据基线。黄金资料与参数集是只读输入，二期不再次率定、不改写；运行期只做 YAML 读取与 SHA-256 登记。")
  H3(doc, "E.1 四场黄金洪水")
  T(doc, "表 E-1 黄金场次与初始状态", ["场次", "用途", "时间窗（Asia/Shanghai）", "时段数", "面雨量合计/mm", "实测洪峰/(m³/s)", "洪峰时段序号", "初始 WU/WL/WD/S/QS/QI/QG"], [
    ("event1", "率定 1", "2023-06-22 00:00 → 2023-07-01 18:00", "40", "104.0", "274.1", "14", "20.0 / 1.8 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
    ("event2", "率定 2", "2023-07-16 00:00 → 2023-07-25 18:00", "40", "150.0", "853.1", "17", "20.0 / 24.3 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
    ("event3", "率定 3", "2023-08-04 00:00 → 2023-08-13 18:00", "40", "114.0", "690.5", "15", "20.0 / 39.0 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
    ("event4", "独立检验", "2023-08-27 00:00 → 2023-09-05 18:00", "40", "111.0", "403.0", "13", "20.0 / 13.2 / 0.0 / 25.0 / 0.5 / 3.0 / 6.0"),
  ], [1.0, 1.2, 3.9, 0.9, 1.3, 1.3, 1.0, 4.0], font_size=7.0)
  N(doc, "来源：data/golden/events_index.csv 与 data/golden/events/*.csv；流域面积 2000 km²、步长 6 h、缺测标记 -999.0；洪峰时段索引基准为 1。时间窗为资料的起止时间，按 40 个 6 h 时段读取。")
  H3(doc, "E.2 冻结参数集")
  T(doc, "表 E-2 16 个参数与两套冻结参数集", ["符号", "物理含义", "参数组", "calib-2023A（1.0.0）", "initial-v0（0.1.0，对照）"], [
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
  H3(doc, "E.3 配置与规则文件")
  T(doc, "表 E-3 关键配置/数据文件", ["文件", "内容/关键值", "只读/运行期作用"], [
    ("configs/params/qinghe/calib-2023A.yaml", "version 1.0.0；16 参数；status frozen；率定来源/检验事件", "启动登记 param_sets；只读"),
    ("configs/params/qinghe/initial-v0.yaml", "version 0.1.0；16 参数；未率定对照", "启动登记；方案可选择；只读"),
    ("configs/qc/rules.yaml", "name qinghe-golden-qc；expected_interval_hours 6.0；missing_sentinels -999.0；10 个必需列；6 条规则（missing_value/negative_value/time_regression/interval_violation/schema_violation/range_violation）均为 P1", "质控导入只读规则；当前运行触发 5 类"),
    ("configs/warning/thresholds.yaml", "name qinghe-flood-warning；station_code QH-OUTLET；metric flow_m3s；levels：warning 500 m3/s、guarantee 900 m3/s，均 P1", "O2 超警阈值；运行期只读；QINGHE_WARNING_THRESHOLDS_PATH 可覆盖"),
    ("data/golden/manifest.json", "name qinghe-phase2-golden；frozen_on 2026-12-25；timezone Asia/Shanghai；40 时段/6 h；面积 2000 km²；索引基准 1", "冻结资料元数据；运行只读"),
    ("data/golden/phase1/calibration_result.json", "率定结果（一期冻结基线）", "一期数值来源说明；不参与二期运行写"),
    ("data/golden/集合预报情景.csv", "静态教学情景", "不是 O3 实现；不进入运行路径"),
  ], [4.8, 7.2, 3.6], font_size=7.2)
  H3(doc, "E.4 关键运行配置（默认值）")
  T(doc, "表 E-4 影响行为的关键默认值", ["变量/配置", "默认", "说明"], [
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
  H1("appF", "附录F 术语表")
  T(doc, "表 F-1 术语与边界", ["术语", "含义", "在本项目中的边界"], [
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
    ("超警预警", "预报成功时按 YAML 阈值对模拟流量峰值自动判别并按最高层级写入 flood_warnings 的预警记录", "仅 flow_m3s 模拟资料、单站最高层级单条；inspector 确认；无真实遥测/外部联动/独立前端面板"),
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
    ("冻结基线证据", "一期冻结保存的日志、容器/HTTP/演练结果", "作为一期冻结基线留存，不作为 v4.1 当前数字"),
  ], [2.6, 7.4, 6.0], font_size=7.3)


def appendixG(doc):
  """Appendix G: delivery results and acceptance record."""
  H1("appG", "附录G 交付成果与验收记录")
  P(doc, "本附录汇总最终交付成果、验证证据与验收边界，供评审核对已交付能力及不属于当前承诺的范围。交付版本已通过 GitHub Actions 托管流水线，verify 与 container-build-and-http 两个作业均成功，封版标签 m4-final 指向通过验证的提交。")

  H3(doc, "G.1 参数集版本登记、灰度与回滚（已实现）")
  T(doc, "表 G-1 交付范围与证据", ["能力", "交付口径", "证据/边界"], [
    ("运行期参数集登记", "管理员可提交新的参数集版本；校验参数名、取值范围、版本号与权重等约束；记录不可变哈希；幂等重放与同键异载荷 409 冲突", "POST /api/v1/param-sets；src/qinghe/registry.py；只登记参数集，不运行期上传/热加载模型代码"),
    ("灰度启动与比例", "仅 admin 可启动/调整灰度；绑定方案、基线与候选参数集；比例限定在 1–99；同一方案至多一个活动灰度；所有变更持锁并追加审计", "POST /api/v1/rollouts、POST /api/v1/rollouts/{rollout_id}/ratio"),
    ("确定性分桶与冻结", "按预报任务稳定分桶到基线或灰度；起报时冻结所选参数集版本；历史预报与分配记录受不可变约束保护，后续晋升/回滚不改变既有预报", "forecast_rollout_assignments；bucket 0–99；baseline/canary 冻结"),
    ("晋升、回滚与自动终止", "晋升将方案绑定到候选参数集；回滚已晋升灰度时恢复基线绑定，回滚未晋升灰度时不误改方案绑定；若方案/目标参数集被其他变更取代则自动终止灰度并留审计", "POST /api/v1/rollouts/{rollout_id}/promote、/rollback；GET /api/v1/rollouts、/rollouts/{rollout_id}"),
    ("验证", "自动化 4 项：test_r4_rollout.py；真实模型端到端演示 scripts/demo_r4_rollout.py；完整测试 109 passed、60 subtests、86% 分支覆盖率", "report/build/r4-rollout.log、r4-demo.log、v41-pytest.log、v41-coverage.log"),
    ("明确非目标", "不提供运行期模型上传、参数集原地修改或热加载；不新增专用浏览器页面，验收通过 API、契约与管理员 API 演示完成", "docs/SRS.md FR-15、NFR-06；docs/RUNBOOK.md 第 4.7 节"),
  ], [2.4, 8.0, 5.5], font_size=7.4)

  H3(doc, "G.2 真实浏览器控件回归（已实现）")
  P(doc, "无头 Edge 通过 CDP 驱动真实工作台并点击页面控件，覆盖自动调度游标展示、queued 预报排队期初态校正、受控删除未使用方案及其越权/失败路径。控件专项 24 项检查全部通过，保存 3 张截图；基础工作台回归仍为 checks=42、screenshots=9。证据位于 _evidence/r6-browser-controls/（README.md、ui-e2e.json、ui-r6-initial-state-adjusted.png、ui-r6-scheme-deleted.png、ui-r6-schemes-readonly.png）；该范围不等于完整键盘、窄屏或全浏览器兼容性验收。")

  H3(doc, "G.3 企业微信通知与真实送达（已实现）")
  P(doc, "通知 outbox 在业务事务内落库并异步投递本地 JSONL，可选通用 webhook 与企业微信群机器人；覆盖 product_issued、qc_alert、forecast_failed、flood_warning 四类业务事件，同事件幂等。质控 P1 告警经企业微信群机器人真实送达（群“青河洪水预报(1)”实测收到 4 条 P1 质控告警），从投放异常到首次机器人送达约 0.417 s（result.json 记录时间戳）；webhook errcode 非零按失败处理且不泄露 key。超警 flood_warning 复用同一 outbox 与文案格式化，但没有真实群送达记录，仍不包含短信/政务网关、DLQ 或人工重放；通知失败按配置间隔重试。证据位于 _evidence/r8-wecom-latency/（README.md、result.json）；契约与通知测试见 tests/test_day28.py、tests/test_day30_increments.py 与 tests/test_o2_warning.py。")

  H3(doc, "G.4 O2 超警自动判别与预警通知（已实现，模拟流量阈值）")
  P(doc, "O2 超警预警已基于模拟流量与 YAML 阈值实现：configs/warning/thresholds.yaml 对青河出口 QH-OUTLET 的 flow_m3s 设置警戒流量 500 m3/s 与保证流量 900 m3/s（均 P1）。ForecastWorker 在预报成功落库的同一事务中调用 warnings.evaluate_forecast_warnings，对 40 时段模拟流量取峰值并与阈值比较，达到最高层级则写入不可删除的 flood_warnings，以确定性 warning_id 防重，并通过 enqueue_flood_warning_notification 向 outbox 写 flood_warning 事件。GET /api/v1/warnings 供四角色按状态、场次、来源与分页查询；POST /api/v1/warnings/{warning_id}/acknowledge 仅 inspector 可调用，要求 Idempotency-Key，只允许 open→acknowledged 并写 FLOOD_WARNING_ACKNOWLEDGED 审计。通知经 OperationsWorker 投递本地 notifications.jsonl，可选通用 webhook 与企业微信群机器人；format_wecom_message 生成含“超警预警”、等级、阈值、峰值与场次的文案。tests/test_o2_warning.py 的 6 项测试覆盖阈值上下界、最高层级、自定义与非法配置、确认权限与幂等、企业微信文案；全量 pytest 为 109 passed、60 subtests passed，契约 44 operations / 18 app_writes / 88 schemas / 365 refs；证据见 report/build/v41-o2.log、v41-pytest.log、v41-contract.log。边界：仅支持 flow_m3s 模拟峰值、最高层级单条预警；没有独立前端面板或真实群送达记录，不含真实遥测、水位/多指标判别、短信/邮件/水情平台联动、外部应急回执闭环。")

  H3(doc, "G.5 本机负载观测与验收范围（非生产 SLA）")
  P(doc, "scripts/r9_load_test.py 在本机回环完成单场全流程 5 次实测（40 时段）：耗时 [137, 127, 187, 140, 158] ms，均值 149 ms、p95 158 ms；并发 5 个任务 5/5 成功（总墙钟 500 ms）；应用 RSS 41 MB、应用库 1.1 MB、活动线程 8。该结果仅为本机回环采样，不构成参考硬件容量、压力或长稳验收，也不作 99.9% 可用率或五年留存承诺。验收范围不包含“99.9% 可用率”和“审计留痕五年”两项承诺（证据 _evidence/r9-nfr/teacher-confirmation.md、load-result.json）；整点数据 10 min 内自动入库未实现；质控告警已通过企业微信群约 0.4 s 送达验证。")

  H3(doc, "G.6 报告编号与仓库现行 SRS 编号对照")
  P(doc, "本报告第 4 章、附录 A 及正文沿用课程评审对照编号 FR-01–FR-32、NFR-01–NFR-13，便于逐条对照课程用例与里程碑；仓库 docs/SRS.md 采用更紧凑的现行编号 FR-01–FR-28、NFR-01–NFR-06，两者内容对应、并非需求缺失。下表给出报告编号到现行 SRS 编号的对照；接口细节与验收口径以现行 SRS 和 OpenAPI 0.2.0 为准。")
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
  T(doc, "表 G-2 报告功能需求编号到现行 SRS 编号对照", ["报告编号", "报告主题", "现行 SRS 编号"], fr_map, [1.6, 7.3, 5.9], font_size=7.5)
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
  T(doc, "表 G-3 报告非功能需求编号到现行 SRS 编号对照", ["报告编号", "报告要求", "现行 SRS 编号"], nfr_map, [1.6, 7.3, 5.9], font_size=7.5)

  H3(doc, "G.7 封版交付检查与最终记录")
  T(doc, "表 G-4 交付检查清单", ["检查项", "状态/证据"], [
    ("功能模块", "参数登记、灰度与回滚、企业微信真实送达、O2 超警预警、本机负载观测等均已交付并在本地验证，见 G.1–G.5"),
    ("功能与验收范围", "核心功能均已交付；本机负载与恢复观测结果见 G.5；99.9% 可用率、五年留存移出验收范围"),
    ("自动化门禁", "pytest 109 passed、60 subtests；coverage 86%（4121/485/1130/229）；Ruff All checks passed；contract operations=44 app_writes=18 schemas=88 refs=365"),
    ("文档与报告", "README、SRS、架构、领域模型、测试报告、RUNBOOK、ADR 口径一致；报告 v4.1 DOCX/PDF 已生成并通过 check_report_v4.py；核验日志见 report/build/v41-report-check.log"),
    ("远端 CI 与封版", "GitHub Actions 托管流水线的 verify 与 container-build-and-http 双作业均成功；封版标签 m4-final 指向通过验证的提交"),
    ("仍然明确的边界", "模型内核运行期不注册/热加载；O2 仅模拟流量阈值、最高层级单条预警，无真实遥测/多指标/外部联动与回执、无独立前端面板；无集合预报、DLQ/人工重放；生产 SLA、参考硬件容量、长稳/多实例/灾备未验收"),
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
        appendixA, appendixB, appendixC, appendixD, appendixE, appendixF, appendixG):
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
  """Convert DOCX to PDF with a private LibreOffice profile.

  LibreOffice sometimes writes the PDF correctly but its launcher process does
  not exit in this environment. Therefore we poll for a stable output file,
  then terminate the process tree instead of waiting for the launcher.
  """
  candidates = [
    shutil.which("soffice.com"),
    r"C:\Program Files\LibreOffice\program\soffice.com",
    shutil.which("soffice"),
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    shutil.which("libreoffice"),
  ]
  soffice = next((c for c in candidates if c and Path(c).exists()), None)
  if not soffice:
    raise RuntimeError("LibreOffice (soffice) not found; cannot create PDF")
  outdir = docx_path.parent
  pdf_path = docx_path.with_suffix(".pdf")
  if pdf_path.exists():
    pdf_path.unlink()
  log_path = BUILD_LOG.parent / "v41-soffice.log"
  log_path.parent.mkdir(parents=True, exist_ok=True)
  # A fresh -env:UserInstallation profile was tested here but its first-run
  # initialization did not finish in this environment. The standard profile
  # (after its first-run warm-up) converts this report in about 20 seconds.
  cmd = [soffice, "--headless", "--norestore", "--convert-to", "pdf:writer_pdf_Export",
      "--outdir", str(outdir), str(docx_path)]
  env = dict(os.environ)
  env.setdefault("HOME", str(Path.home()))
  flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
  proc = None
  try:
    with open(log_path, "wb") as lf:
      proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env,
                  creationflags=flags)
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
    # The .com launcher may detach soffice.bin; terminate only the instance
    # that was started for this exact DOCX, never unrelated Office work.
    try:
      ps = ("Get-CimInstance Win32_Process -Filter \"Name='soffice.bin'\" | "
         "Where-Object { $_.CommandLine -like '*" + docx_path.name.replace("'", "''") + "*' } | "
         "ForEach-Object { try { [System.Diagnostics.Process]::GetProcessById([int]$_.ProcessId).Kill() } catch {} }")
      subprocess.run(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, timeout=30)
    except Exception:
      pass
  log = ""
  try:
    log = log_path.read_text(encoding="utf-8", errors="replace").strip()
  except Exception:
    pass
  return pdf_path, log


def main(argv=None):
  parser = argparse.ArgumentParser(description="Build the v4.1 report DOCX and PDF")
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
          appendixA, appendixB, appendixC, appendixD, appendixE, appendixF, appendixG):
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

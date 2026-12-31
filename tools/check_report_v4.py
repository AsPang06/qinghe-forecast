#!/usr/bin/env python3
"""Structural and evidence checks for the v4.2 course-review report.

Usage:
    python tools/check_report_v4.py

The script reads the generated DOCX (python-docx) and PDF (pypdf), verifies
the nine-chapter outline, appendices, cross-references in the table of
contents, key measured figures, retired identifiers, embedded fonts and the
stable evidence logs.  The result is printed and written to
report/build/v42-report-check.log.  Exit code 0 means every check passed.
"""
from __future__ import annotations

import hashlib
import re
import sys
from datetime import datetime
from pathlib import Path

from docx import Document
from pypdf import PdfReader

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
REPORT = ROOT / "report"
BUILD = REPORT / "build"
TITLE = "青河流域洪水预报系统（二期）总结报告_v4.2"
DOCX = REPORT / f"{TITLE}.docx"
PDF = REPORT / f"{TITLE}.pdf"
LOG = BUILD / "v42-report-check.log"

sys.path.insert(0, str(TOOLS))
import build_report_v4 as builder  # noqa: E402  (constants + outline helpers)

CHECKS: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    CHECKS.append((bool(ok), name, detail))


def norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def main() -> int:
    lines: list[str] = []

    def out(text: str = "") -> None:
        lines.append(text)
        print(text)

    out("=" * 78)
    out("青河流域洪水预报系统（二期）总结报告 v4.2 · 交付核验")
    out(f"核验时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}（本地）")
    out(f"工作目录：{ROOT}")
    out("=" * 78)

    # ---------------- existence and hashes ----------------
    for path, label in ((DOCX, "DOCX"), (PDF, "PDF")):
        exists = path.exists() and path.stat().st_size > 10000
        sha = hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else "-"
        check(exists, f"{label} 文件存在且非空", f"{path.name} / {path.stat().st_size if path.exists() else 0} bytes / sha256:{sha}")
        out(f"[{ 'PASS' if exists else 'FAIL' }] {label} 文件：{path.name} ({path.stat().st_size if path.exists() else 0} bytes, sha256:{sha})")
    if not DOCX.exists() or not PDF.exists():
        out("FATAL: DOCX 或 PDF 缺失，无法继续核验")
        LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return 1

    # ---------------- DOCX structure ----------------
    doc = Document(str(DOCX))
    paras = [p for p in doc.paragraphs if p.text.strip()]
    para_texts = [p.text.strip() for p in paras]
    all_text = "\n".join(p.text for p in doc.paragraphs) + "\n" + "\n".join(
        cell.text for table in doc.tables for row in table.rows for cell in row.cells
    )
    compact = norm(all_text)
    h1 = [p.text.strip() for p in doc.paragraphs if p.style.name == "Heading 1"]
    h2 = [p.text.strip() for p in doc.paragraphs if p.style.name == "Heading 2"]
    h3 = [p.text.strip() for p in doc.paragraphs if p.style.name == "Heading 3"]
    headings = h1 + h2 + h3

    expected_h1 = [
        "摘 要", "报告说明",
        "第1章 背景与成果总览", "第2章 数值基础与精度验证", "第3章 质量保证与交付状态",
        "第4章 需求分析", "第5章 系统设计", "第6章 系统实现", "第7章 测试与验证",
        "第8章 课程要求对照", "第9章 总结与展望", "参考文献",
        "附录 A OpenAPI 44个操作与角色矩阵", "附录 B 运行手册摘要", "附录 C 测试用例与证据索引",
        "附录 D 黄金数据、参数集与配置", "附录 E 术语表", "附录 F 交付成果与验收记录",
    ]
    missing_h1 = [h for h in expected_h1 if h not in h1]
    check(not missing_h1 and h1 == expected_h1, "DOCX 标题结构（前置 2 + 9 章 + 参考文献 + 附录 A–F）", f"H1={len(h1)}，H2={len(h2)}，H3={len(h3)}，缺失/不符={missing_h1}")
    out(f"[{'PASS' if not missing_h1 and h1 == expected_h1 else 'FAIL'}] 标题：H1={len(h1)} H2={len(h2)} H3={len(h3)}，总计 {len(headings)}；一级标题顺序{'正确' if h1 == expected_h1 else '不符'}")

    # Section coverage: every required numbered subsection must exist.
    required_prefixes = []
    required_prefixes += [f"{i}.{j}" for i, n in ((1, 4), (2, 4)) for j in range(1, n + 1)]
    required_prefixes += [f"3.{j}" for j in range(1, 8)] + [f"3.3.{j}" for j in range(1, 8)]
    required_prefixes += [f"4.{j}" for j in range(1, 10)]
    required_prefixes += [f"5.{j}" for j in range(1, 11)]
    required_prefixes += [f"6.{j}" for j in range(1, 7)] + [f"6.2.{j}" for j in range(1, 10)]
    required_prefixes += [f"7.{j}" for j in range(1, 8)]
    required_prefixes += [f"8.{j}" for j in range(1, 8)]
    required_prefixes += [f"9.{j}" for j in range(1, 4)]

    def has_section(prefix: str) -> bool:
        pat = re.compile(r"^" + re.escape(prefix) + r"(?:\s|$)")
        return any(pat.match(h) for h in headings)

    missing_sections = [p for p in required_prefixes if not has_section(p)]
    check(not missing_sections, "章节与子节编号齐全（第 1–9 章、3.3.1–3.3.7、5.1–5.10、6.2.1–6.2.9）", f"应查 {len(required_prefixes)} 项，缺少 {missing_sections}")
    out(f"[{'PASS' if not missing_sections else 'FAIL'}] 章节编号：应查 {len(required_prefixes)} 项，缺少 {missing_sections or '无'}")

    # Tables, figures, paragraphs.
    tables = len(doc.tables)
    images = len(doc.inline_shapes)
    fig_caps = [p.text.strip() for p in doc.paragraphs if p.style.name == "Caption" and p.text.strip().startswith("图 ")]
    tab_caps = [p.text.strip() for p in doc.paragraphs if p.style.name == "Caption" and p.text.strip().startswith("表 ")]
    out_ok = len(para_texts) >= 500 and tables >= 58 and images >= 25 and len(fig_caps) >= 25 and len(tab_caps) >= 55
    check(out_ok, "篇幅与图表：正文段落、表格、内嵌图片、编号图题/表题", f"非空段落={len(para_texts)}，表格={tables}，内嵌图片={images}，图题={len(fig_caps)}，表题={len(tab_caps)}")
    out(f"[{'PASS' if out_ok else 'FAIL'}] 篇幅：非空段落={len(para_texts)}，表格={tables}（含非编号布局表），内嵌图片={images}，图题={len(fig_caps)}，编号表题={len(tab_caps)}")

    # Figure 6-1..6-10 and table numbers (spot check key captions).
    required_figs = ["图 3-1", "图 4-1", "图 4-2", "图 4-3", "图 4-4"] + [f"图 5-{j}" for j in range(1, 10)] + [f"图 6-{j}" for j in range(1, 12)]
    missing_figs = [f for f in required_figs if not any(c.startswith(f + " ") for c in fig_caps)]
    check(not missing_figs, "关键图题编号自洽（图 3-1、4-1–4-4、5-1–5-9、6-1–6-11）", f"缺少 {missing_figs}")
    out(f"[{'PASS' if not missing_figs else 'FAIL'}] 关键图题：{len(required_figs)} 个编号，缺少 {missing_figs or '无'}")

    # Table 8-x and 7-x spots.
    for prefix in ("表 1-1", "表 4-2", "表 4-5", "表 4-6", "表 4-7", "表 4-8", "表 4-9", "表 5-1", "表 5-7", "表 6-1", "表 6-2", "表 6-3"):
        found = any(c.startswith(prefix + " ") for c in tab_caps)
        check(found, f"表题存在：{prefix}", "")
    out(f"[{'PASS' if all(any(c.startswith(p + ' ') for c in tab_caps) for p in ('表 1-1','表 5-7','表 6-3','表 8-7')) else 'FAIL'}] 抽查表题：表 1-1 / 5-7 / 6-3 / 8-7 均已编号")

    # Chapter 4/8 tables 8-1..8-7.
    missing_t8 = [f"表 8-{j}" for j in range(1, 8) if not any(c.startswith(f"表 8-{j} ") for c in tab_caps)]
    check(not missing_t8, "第 8 章课程要求对照表 8-1–8-7 齐全", f"缺少 {missing_t8}")
    out(f"[{'PASS' if not missing_t8 else 'FAIL'}] 课程对照表：表 8-1–8-7，缺少 {missing_t8 or '无'}")

    # ---------------- key measured anchors ----------------
    anchors = [
        "109 passed", "60 subtests", "86%", "44 operations", "18 app_writes", "88 schemas", "365 refs",
        "27 张表", "28 个触发器", "info.version 0.2.0", "UI_E2E_OK checks=23", "UI_E2E_OK checks=42",
        "test_uc3_review", "ForecastComparison", "getForecastErrorAnalysis", "compareForecasts",
        "参数集版本", "灰度", "回滚", "企业微信", "m4-final",
        "flood_warnings", "QINGHE_WARNING_THRESHOLDS_PATH",
        "GET /api/v1/warnings", "POST /api/v1/warnings/{warning_id}/acknowledge",
        "listWarnings", "acknowledgeWarning",
    ]
    missing_anchors = [a for a in anchors if norm(a) not in compact]
    check(not missing_anchors, "关键实测数字与契约/UC3 锚点", f"缺失 {missing_anchors}")
    out(f"[{'PASS' if not missing_anchors else 'FAIL'}] 关键数字：{len(anchors)} 个锚点，缺失 {missing_anchors or '无'}")

    param_names = "K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X"
    check(param_names in all_text, "16 参数名单 K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X", "")
    out(f"[{'PASS' if param_names in all_text else 'FAIL'}] 参数名单：16 个参数写法存在；正文不出现 KH")

    # ---------------- forbidden / retired identifiers ----------------
    duty = all_text.lower().count("duty")
    check(duty == 0, "不出现 duty 角色", f"出现 {duty} 次")
    out(f"[{'PASS' if duty == 0 else 'FAIL'}] 禁用角色：duty 出现 {duty} 次")

    kh_hits = re.findall(r"(?<![A-Za-z])KH(?![A-Za-z])", all_text)
    check(len(kh_hits) == 0, "不出现 KH 参数", f"独立 KH 出现 {len(kh_hits)} 次")
    out(f"[{'PASS' if not kh_hits else 'FAIL'}] 禁用参数：独立 KH 出现 {len(kh_hits)} 次")

    bad_uc = []
    uc_allow = ("旧 SRS", "旧 srs", "废弃", "错误说法", "早期 SRS", "早期 srs", "旧编号", "不出现旧编号")
    for m in re.finditer(r"UC(?:6|7|8)", all_text):
        ctx = all_text[max(0, m.start() - 100):m.end() + 100]
        if not any(tok in ctx for tok in uc_allow):
            bad_uc.append(ctx.replace("\n", " "))
    check(not bad_uc, "旧 SRS UC 编号仅出现在“废弃/纠错”语境，不作为有效用例", f"可疑 {len(bad_uc)} 处：{bad_uc[:2]}")
    out(f"[{'PASS' if not bad_uc else 'FAIL'}] 旧 UC 编号：UC6–UC8 出现 {len(re.findall(r'UC(?:6|7|8)', all_text))} 处，全部为废弃/纠错语境={not bad_uc}")

    bad_writes = []
    for m in re.finditer(r"23\s*app_writes", all_text):
        ctx = all_text[max(0, m.start() - 80):m.end() + 80]
        if not any(tok in ctx for tok in ("错误说法", "误", "不是", "没有", "错误", "纠错", "翻车")):
            bad_writes.append(ctx.replace("\n", " "))
    check(not bad_writes, "“23 app_writes”仅作为已纠正的错误说法出现", f"可疑 {len(bad_writes)} 处：{bad_writes[:1]}")
    out(f"[{'PASS' if not bad_writes else 'FAIL'}] 契约计数：23 app_writes 仅作错误说法出现={not bad_writes}；正确口径 18 app_writes 已核验")

    stale = [s for s in (
        "82 passed", "83 passed", "v2.2 本次", "23 app_writes /", "UC6 制作",
        "run#30", "f6bec29", "二期收口", "项目过程与迭代演进", "新交付版本",
    ) if s in all_text]
    check(not stale, "无旧测试数/旧 UC/过程叙事残留", f"命中 {stale}")
    out(f"[{'PASS' if not stale else 'FAIL'}] 旧口径残留：{stale or '无'}")

    # Honest boundary wording present.
    boundary_terms = ["O1", "O3", "O2", "未实现", "裁剪", "通知 outbox", "webhook", "没有消息队列", "值班群", "受控删除", "真实遥测"]
    missing_boundary = [t for t in boundary_terms if t not in all_text]
    check(not missing_boundary, "实现边界/O1–O4 裁剪/通知与删除等限定语", f"缺少 {missing_boundary}")
    out(f"[{'PASS' if not missing_boundary else 'FAIL'}] 边界表述：关键限定词缺失 {missing_boundary or '无'}")

    # O2 warning implementation anchors and removal of the old "notification only" wording.
    o2_terms = [
        "6.2.9", "flood_warnings", "flood_warning", "warnings.py", "test_o2_warning.py",
        "QINGHE_WARNING_THRESHOLDS_PATH",
        "GET /api/v1/warnings",
        "POST /api/v1/warnings/{warning_id}/acknowledge",
        "notifications.jsonl", "flood_warning", "OperationsWorker", "enqueue_flood_warning_notification",
        "format_wecom_message", "模拟流量", "不单纯依赖",
    ]
    missing_o2 = [t for t in o2_terms if t not in all_text]
    check(not missing_o2, "O2 超警预警实现与接口/配置/通知锚点", f"缺少 {missing_o2}")
    out(f"[{'PASS' if not missing_o2 else 'FAIL'}] O2 语义锚点：缺失 {missing_o2 or '无'}")

    o2_stale = [s for s in (
        "O2 仅通知", "不是 O2 的预警判别", "O2 超警判别、整点自动入库",
        "O2 超警阈值规则与预警闭环", "O2 的超警自动判别、整点自动入库",
    ) if s in all_text]
    check(not o2_stale, "旧 O2 未实现/仅通知表述已清除", f"命中 {o2_stale}")
    out(f"[{'PASS' if not o2_stale else 'FAIL'}] O2 旧表述残留：{o2_stale or '无'}")

    # Appendix D evidence snapshot references.
    for f in ("v41-pytest.log", "v41-contract.log", "v41-ruff.log", "r4-demo.log", "r4-rollout.log", "v41-docs.log", "v41-coverage.log"):
        check(f in all_text, f"附录 D/正文引用证据快照 {f}", "")

    # ---------------- TOC and bookmarks ----------------
    body_xml = doc.element.body.xml
    pagerefs = len(re.findall(r"PAGEREF\s+rpt_", body_xml))
    bookmark_starts = len(re.findall(r'w:bookmarkStart[^>]*w:name="rpt_', body_xml))
    check(pagerefs >= len(builder.TOC_ENTRIES), "目录 PAGEREF 域数量与 TOC 条目匹配", f"PAGEREF={pagerefs}，书签={bookmark_starts}，应≥{len(builder.TOC_ENTRIES)}")
    out(f"[{'PASS' if pagerefs >= len(builder.TOC_ENTRIES) else 'FAIL'}] 目录域与书签：PAGEREF={pagerefs}，rpt_ 书签={bookmark_starts}，TOC 条目={len(builder.TOC_ENTRIES)}")

    try:
        toc_start = para_texts.index("目 录")
        toc_end = para_texts.index("第1章 背景与成果总览", toc_start)
        toc_lines = para_texts[toc_start + 1:toc_end]
        toc_lines = [t for t in toc_lines if t != "CONTENTS"]
        parsed = {}
        for t in toc_lines:
            m = re.match(r"^(.*?)\t(\d+)$", t)
            if m:
                parsed[m.group(1).strip()] = int(m.group(2))
        expected_titles = [t for _, t, _ in builder.TOC_ENTRIES]
        unresolved = [t for t in expected_titles if t not in parsed or parsed[t] <= 0]
        check(not unresolved and len(toc_lines) == len(expected_titles), "DOCX 目录条目与页码已回填（无 00/缺页）", f"TOC 行={len(toc_lines)}，解析到页码={len(parsed)}，缺页码={unresolved[:3]}")
        out(f"[{'PASS' if not unresolved and len(toc_lines) == len(expected_titles) else 'FAIL'}] 目录页码：条目 {len(toc_lines)}/{len(expected_titles)}，已回填 {len(parsed)}，缺页码 {unresolved or '无'}")
    except Exception as exc:
        parsed = {}
        check(False, "解析 DOCX 目录页码", str(exc))
        out(f"[FAIL] 目录解析异常：{exc}")

    # ---------------- PDF checks ----------------
    reader = PdfReader(str(PDF))
    pages = len(reader.pages)
    pdf_text = "\n".join((page.extract_text() or "") for page in reader.pages)
    pdf_compact = norm(pdf_text)
    check(pages >= 100, "PDF 页数", f"{pages} 页")
    out(f"[{'PASS' if pages >= 100 else 'FAIL'}] PDF 页数：{pages}")
    check(len(pdf_text) > 50000, "PDF 可抽取文本", f"{len(pdf_text)} 字符")
    out(f"[{'PASS' if len(pdf_text) > 50000 else 'FAIL'}] PDF 文本：可抽取 {len(pdf_text)} 字符")
    missing_pdf_anchors = [a for a in ("109 passed", "60 subtests", "44 operations", "18 app_writes", "88 schemas", "365 refs", "86%", "UC1", "UC5") if norm(a) not in pdf_compact]
    check(not missing_pdf_anchors, "PDF 可检索关键数字与用例编号", f"缺少 {missing_pdf_anchors}")
    out(f"[{'PASS' if not missing_pdf_anchors else 'FAIL'}] PDF 关键数字：缺失 {missing_pdf_anchors or '无'}")

    # PDF outline + page map resolved by builder helper.
    from build_report_v4 import _flatten_outline, pdf_to_page_map
    outline = _flatten_outline(reader)
    page_map, missing_toc, pdf_pages = pdf_to_page_map(PDF)
    check(not missing_toc and len(page_map) == len(builder.TOC_ENTRIES), "PDF 书签覆盖全部目录条目", f"书签={len(outline)}，解析={len(page_map)}/{len(builder.TOC_ENTRIES)}，缺失={missing_toc}")
    out(f"[{'PASS' if not missing_toc and len(page_map) == len(builder.TOC_ENTRIES) else 'FAIL'}] PDF 书签：{len(outline)} 条 outline，映射 TOC {len(page_map)}/{len(builder.TOC_ENTRIES)}，缺失 {missing_toc or '无'}")
    mismatches = [(t, parsed.get(t), page_map.get(k)) for k, t, _ in builder.TOC_ENTRIES if parsed.get(t) != page_map.get(k)]
    check(not mismatches, "DOCX 目录页码与 PDF 书签实际页码一致", f"不一致 {mismatches[:5]}")
    out(f"[{'PASS' if not mismatches else 'FAIL'}] 页码一致性：{len(builder.TOC_ENTRIES)} 条，不一致 {len(mismatches)} 条 {mismatches[:3] or ''}")
    check(pdf_pages == pages, "PDF 页数一致", f"pypdf={pages}，outline helper={pdf_pages}")
    out(f"[{'PASS' if pdf_pages == pages else 'FAIL'}] PDF 页数交叉核对：{pages} vs {pdf_pages}")

    # Fonts embedded.
    font_status: dict[str, dict] = {}
    for page in reader.pages:
        res = page.get("/Resources") or {}
        fonts = res.get("/Font") or {}
        try:
            items = fonts.items()
        except Exception:
            continue
        for _, ref in items:
            try:
                font = ref.get_object()
                base = str(font.get("/BaseFont") or font.get("/Name") or "?")
                desc = font.get("/FontDescriptor")
                embedded = False
                if font.get("/Subtype") == "/Type3":
                    embedded = True
                elif desc is not None:
                    desc = desc.get_object()
                    embedded = any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3"))
                if not embedded and font.get("/DescendantFonts"):
                    for child in font["/DescendantFonts"]:
                        child_obj = child.get_object()
                        child_desc = child_obj.get("/FontDescriptor")
                        if child_desc is not None:
                            child_desc = child_desc.get_object()
                            if any(k in child_desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                                embedded = True
                                break
                st = font_status.setdefault(base, {"embedded": embedded, "pages": 0})
                st["embedded"] = st["embedded"] or embedded
                st["pages"] += 1
            except Exception:
                continue
    not_embedded = sorted(k for k, v in font_status.items() if not v["embedded"])
    check(len(font_status) > 0 and not not_embedded, "PDF 字体全部嵌入", f"字体 {len(font_status)} 种，未嵌入 {not_embedded}")
    out(f"[{'PASS' if font_status and not not_embedded else 'FAIL'}] PDF 字体：{len(font_status)} 种 BaseFont，未嵌入 {not_embedded or '无'}")
    for name in sorted(font_status):
        out(f"    font {name}: embedded={'yes' if font_status[name]['embedded'] else 'NO'}")

    # ---------------- evidence logs ----------------
    evidence = {
        "v41-pytest.log": ["109 passed", "60 subtests passed"],
        "v41-contract.log": ["operations=44", "app_writes=18", "schemas=88", "refs=365"],
        "v41-coverage.log": ["TOTAL", "86%", "4121", "485", "1130", "229"],
        "v41-ruff.log": ["All checks passed"],
        "v41-docs.log": ["DOCS_CHECK_OK"],
    }
    for fname, marks in evidence.items():
        path = BUILD / fname
        text = ""
        if path.exists():
            raw = path.read_bytes()
            for enc in ("utf-8-sig", "utf-16", "gb18030", "latin-1"):
                try:
                    text = raw.decode(enc)
                    break
                except Exception:
                    continue
        missing_marks = [m for m in marks if m not in text]
        ok = path.exists() and not missing_marks
        check(ok, f"证据快照 {fname}", f"存在={path.exists()}，缺失标记={missing_marks}")
        out(f"[{'PASS' if ok else 'FAIL'}] 证据快照：{fname} ({path.stat().st_size if path.exists() else 0} bytes)，标记缺失 {missing_marks or '无'}")

    # Screenshot group 6-1..6-10: verify referenced current source files exist.
    shot_sources = [
        ("ui-forecast-detail-top.png", "ui-product-issued.png", "ui-product-corrected.png", "ui-schemes.png", "ui-alerts-acknowledged.png"),
        ("ui-forecast-detail.png", "ui-replay-draft.png", "ui-monitoring.png", "ui-audit.png"),
    ]
    src_dir = ROOT / "_evidence" / "forecast-review" / "regression-ui"
    src_missing = [s for group in shot_sources for s in group if not (src_dir / s).exists()]
    compare_ok = (ROOT / "_evidence" / "forecast-review" / "ui-forecast-compare.png").exists()
    check(not src_missing and compare_ok, "当前版本截图素材（回归 9 张 + 对比 1 张）存在", f"缺失 {src_missing}；compare={compare_ok}")
    out(f"[{'PASS' if not src_missing and compare_ok else 'FAIL'}] 截图素材：回归 9 张缺失 {src_missing or '无'}；对比图存在={compare_ok}")

    o2_dir = ROOT / "_evidence" / "o2-warning-ui"
    o2_files = [o2_dir / n for n in ("ui-o2-warnings-open.png", "ui-o2-warnings-ack.png", "ui-e2e.json", "README.md")]
    o2_missing = [p.name for p in o2_files if not p.exists()]
    o2_readme = o2_files[-1].read_text(encoding="utf-8") if o2_files[-1].exists() else ""
    o2_ok = not o2_missing and "checks=47" in o2_readme
    check(o2_ok, "O2 超警预警面板补拍证据（图 6-11：开/确认截图、ui-e2e.json 与 README）", f"缺失 {o2_missing}")
    out(f"[{'PASS' if o2_ok else 'FAIL'}] O2 截图证据：缺失 {o2_missing or '无'}；README checks=47={'checks=47' in o2_readme}")

    # ---------------- summary ----------------
    passed = sum(1 for ok, _, _ in CHECKS if ok)
    failed = [(name, detail) for ok, name, detail in CHECKS if not ok]
    out("=" * 78)
    out(f"核验结果：PASS={passed}，FAIL={len(failed)}，总计={len(CHECKS)}")
    if failed:
        for name, detail in failed:
            out(f"  FAIL · {name} · {detail}")
    out(f"DOCX：{len(para_texts)} 非空段落 / {tables} 表 / {images} 图 / H1={len(h1)} H2={len(h2)} H3={len(h3)}")
    out(f"PDF：{pages} 页 / {len(pdf_text)} 可抽取字符 / outline {len(outline)} 条 / TOC 映射 {len(page_map)} 条 / 字体 {len(font_status)} 种全部嵌入={not not_embedded}")
    out("=" * 78)
    out("复跑命令：python tools/build_report_v4.py && python tools/check_report_v4.py")
    out("最终状态：" + ("全部通过（exit 0）" if not failed else "存在失败项（exit 1）"))
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Read the rendered report PDF, locate headings, and verify its static TOC.

Requires pypdf (available in the bundled DSH Python). The printed page number
is zero-based in the PDF because the cover uses page number 0 and is hidden.
The check covers both the textual heading locations and the page numbers that
were actually printed in the static TOC, not just an external sidecar map.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from pypdf import PdfReader

from build_report import TOC_ENTRIES

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "report" / "青河流域洪水预报系统（二期）总结报告_v2.0.pdf"


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


RUNNING_HEADER = re.compile(r"^.*?第\d+页")


def body_text(text: str) -> str:
    """Drop the running header (which embeds the page number) from a compact page."""
    return RUNNING_HEADER.sub("", text, count=1)


def inspect_pdf(pdf: Path):
    reader = PdfReader(str(pdf))
    texts = [compact(page.extract_text() or "") for page in reader.pages]
    toc_pages = [i for i, text in enumerate(texts) if "CONTENTS" in text and "报告编制说明" in text]
    if len(toc_pages) != 1:
        raise AssertionError(f"expected exactly one TOC page, got {toc_pages}")
    toc_index = toc_pages[0]
    # The TOC has one dotted-leader row per entry. Locate the first following
    # page without those leaders; that is where the body (and chapter 1)
    # begins. The v0.3 map used one TOC page, while a careless expansion of
    # the final TOC can spill onto a continuation page. Detect that layout
    # explicitly instead of silently matching headings printed in the TOC.
    toc_end = toc_index
    while toc_end < len(texts) and texts[toc_end].count(".") >= 10:
        toc_end += 1
    if toc_end == len(texts) or not (toc_index < toc_end):
        raise AssertionError("TOC pages have no recognizable dotted leaders")
    if texts[toc_index + 1:toc_end] and any(texts[i].count(".") < 10 for i in range(toc_index, toc_end)):
        raise AssertionError("TOC is not a contiguous run of pages")
    found = {}
    for ordinal, (key, title, level) in enumerate(TOC_ENTRIES):
        needle = compact(title)
        # The preface precedes the TOC; the other headings follow it. Never
        # match text in the TOC pages (which contain every heading title).
        search_pages = range(1, toc_index) if key in {"abstract", "preface"} else range(toc_end, len(texts))
        hits = [i for i in search_pages if needle in texts[i]]
        if level == 0:
            # Front matter and chapter/reference titles own the top of their
            # page. Requiring that position avoids mistaking body prose (for
            # example a summary sentence or a citation) for the heading.
            hits = [i for i in hits if body_text(texts[i]).startswith(needle)]
        if not hits:
            raise AssertionError(f"heading not found after TOC: {title}")
        found[key] = hits[0]
    # Continuation TOC pages repeat the running header between the final row
    # of one page and the first row of the next. Remove those headers before
    # measuring the digits between adjacent entries.
    toc_text = "".join(body_text(texts[i]) for i in range(toc_index, toc_end))
    cursor = toc_text.find("CONTENTS") + len("CONTENTS")
    for ordinal, (key, title, level) in enumerate(TOC_ENTRIES):
        label = compact(title)
        start = toc_text.find(label, cursor)
        if start < 0:
            raise AssertionError(f"printed TOC entry missing or out of order for {key}: {title}")
        pos = start + len(label)
        if toc_text.startswith("【待补】", pos):
            pos += len("【待补】")
        leader_end = pos
        while leader_end < len(toc_text) and toc_text[leader_end] == ".":
            leader_end += 1
        # In the extracted text the next heading follows the page digits with
        # no separator, so use the next known heading as the right boundary.
        boundary = compact(TOC_ENTRIES[ordinal + 1][1]) if ordinal + 1 < len(TOC_ENTRIES) else "\f"
        digits_end = toc_text.find(boundary, leader_end)
        if boundary == "\f":
            # The final row is followed only by the page footer/header text;
            # consume digits immediately after the dotted leader.
            digits_end = leader_end
            while digits_end < len(toc_text) and toc_text[digits_end].isdigit():
                digits_end += 1
        printed = toc_text[leader_end:digits_end] if digits_end > leader_end else ""
        if leader_end == pos or not printed.isdigit():
            raise AssertionError(f"printed TOC leader/page missing for {key}: {title}")
        if int(printed) != found[key]:
            raise AssertionError(f"printed TOC page mismatch for {key}: printed {printed}, located {found[key]}")
        cursor = digits_end
    return len(texts), toc_index, found, texts, toc_end


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--write", type=Path, default=None)
    parser.add_argument("--expect", type=Path, default=None)
    args = parser.parse_args()
    count, toc_index, found, texts, toc_end = inspect_pdf(args.pdf)
    print(f"pdf={args.pdf.name} pages={count} toc_pdf_index={toc_index}..{toc_end - 1} (printed page {toc_index})")
    for key, title, _ in TOC_ENTRIES:
        print(f"{key:8} printed_page={found[key]:>2}  {title}")
    if args.expect and args.expect.exists():
        expected = json.loads(args.expect.read_text(encoding="utf-8"))
        mismatches = {k: (expected.get(k), v) for k, v in found.items() if expected.get(k) != v}
        if mismatches:
            raise AssertionError(f"TOC page mismatch (expected, actual): {mismatches}")
        print(f"TOC_PAGE_MAP_OK: {len(found)}/{len(TOC_ENTRIES)} entries match PDF")
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(json.dumps(found, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.write}")
    # Body quality anchors: baseline facts must survive the v0.3 rebuild and the
    # actual data/architecture chapters must show substantive, falsifiable content.
    whole = "".join(texts)
    expected_snippets = [
        "第1章项目背景与二期目标",
        "第2章一期基础与局限",
        "event4",
        "0.999056",
        "0.99973805",
        "PASS",
        "没有重新率定参数",
        "第3章需求规格说明",
        "第4章领域模型与物理数据设计",
        "UC1",
        "UC2",
        "UC3",
        "UC4",
        "UC5",
        "NFR-01",
        "NFR-08",
        "PRODUCT_CORRECTION_ISSUED",
        "CORRECTION_TARGET_INVALID",
        "PRODUCT_ALREADY_SUPERSEDED",
        "forecast_points",
        "forecast_metrics",
        "supersedes_product_id",
        "19个SQLite触发器",
        "ux_schemes_one_active",
        "BEGINIMMEDIATE",
        "IDEMPOTENCY_KEY_REUSED",
        "verify_audit_chain",
        "FORECAST_REPLAYED",
        "冻结输入并持久化",
        "实现边界",
        "第5章系统架构与关键时序",
        "实际落地架构",
        "X-Internal-Token",
        "ForecastWorker",
        "真实HTTP联调",
        "30项断言",
        "第6章实施、测试与验收",
        "第7章未完成工作与二期后续路线",
        "最终提交版v2.0",
        "6.1最终交付范围与数值修复",
        "6.2自动化测试与环境",
        "6.3数值回归与质量门禁",
        "6.4契约、静态检查与缺陷闭环",
        "6.5真实HTTP与浏览器验收",
        "6.6验收结论与适用边界",
        "73passed",
        "35subtestspassed",
        "83%",
        "MODEL_JOB_TIMEOUT",
        "attempt_count=3",
        "6.871s",
        "约18.8s",
        "冻结代码",
        "75行",
        "第8章总结与反思",
        "O1实时状态校正",
        "以新证据驱动演进",
        "7.1最终完成清单",
        "7.2实测界面截图",
        "管理员日常监控（实测）",
        "管理员全链审计（实测）",
        "值班长首次签发产品（实测）",
        "值班长签发更正产品（实测）",
        "巡检员确认告警（实测）",
        "回放生成新草稿（实测）",
        "7.3剩余风险、未验收项与后续路线",
        "备份恢复演练",
        "不预填这些通过结论",
    ]
    missing = [s for s in expected_snippets if compact(s) not in whole]
    if missing:
        raise AssertionError(f"PDF missing expected text: {missing}")
    if "supporting二期" in whole or "率的看" in whole:
        raise AssertionError("draft wording error remains in rendered PDF")
    if "本次尚未实现前端或服务" in whole:
        raise AssertionError("stale first-night status wording remains in rendered PDF")
    print(f"TEXT_QUALITY_ANCHORS_OK: {len(expected_snippets)} anchors; pages with extracted text={sum(bool(t) for t in texts)}/{count}")
if __name__ == "__main__":
    main()

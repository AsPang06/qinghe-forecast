#!/usr/bin/env python3
"""Check the course-aligned v2.2 report PDF against its TOC and current facts.

The cover is printed page 0 and hidden; page-map values are zero-based PDF
indices, as in the original report tooling. Use --write to discover a map from
a provisional render without a populated TOC, rebuild with that map, and then
run the strict default check. No network or document modification is involved.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from pypdf import PdfReader

from build_report_v22 import TOC_ENTRIES

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "report" / "青河流域洪水预报系统（二期）总结报告_v2.2.pdf"
PAGE_MAP = ROOT / "report" / "build" / "v22-pages-actual.json"


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


RUNNING_HEADER = re.compile(r"^.*?第\d+页")


def body_text(text: str) -> str:
    return RUNNING_HEADER.sub("", text, count=1)


def inspect_pdf(pdf: Path, strict_toc: bool):
    reader = PdfReader(str(pdf))
    texts = [compact(page.extract_text() or "") for page in reader.pages]
    toc_pages = [i for i, text in enumerate(texts) if "CONTENTS" in text and "报告编制说明" in text]
    if len(toc_pages) != 1:
        raise AssertionError(f"expected exactly one TOC page, got {toc_pages}")
    toc_index = toc_pages[0]
    toc_end = toc_index
    while toc_end < len(texts) and texts[toc_end].count(".") >= 10:
        toc_end += 1
    if toc_end != toc_index + 1:
        raise AssertionError(f"TOC must fit one contiguous page; got {toc_index}..{toc_end - 1}")
    found = {}
    for key, title, level in TOC_ENTRIES:
        needle = compact(title)
        search_pages = range(1, toc_index) if key in {"abstract", "preface"} else range(toc_end, len(texts))
        hits = [i for i in search_pages if needle in texts[i]]
        if level == 0:
            hits = [i for i in hits if body_text(texts[i]).startswith(needle)]
        if not hits:
            raise AssertionError(f"heading not found after TOC: {title}")
        found[key] = hits[0]
    # Several sections legitimately share one page in the compact mainline report.
    if strict_toc:
        toc_text = "".join(body_text(texts[i]) for i in range(toc_index, toc_end))
        cursor = toc_text.find("CONTENTS") + len("CONTENTS")
        for ordinal, (key, title, _level) in enumerate(TOC_ENTRIES):
            label = compact(title)
            start = toc_text.find(label, cursor)
            if start < 0:
                raise AssertionError(f"printed TOC entry missing or out of order for {key}: {title}")
            pos = start + len(label)
            leader_end = pos
            while leader_end < len(toc_text) and toc_text[leader_end] == ".":
                leader_end += 1
            if leader_end == pos:
                raise AssertionError(f"printed TOC leader missing for {key}: {title}")
            boundary = compact(TOC_ENTRIES[ordinal + 1][1]) if ordinal + 1 < len(TOC_ENTRIES) else "\f"
            digits_end = toc_text.find(boundary, leader_end)
            if boundary == "\f":
                digits_end = leader_end
                while digits_end < len(toc_text) and toc_text[digits_end].isdigit():
                    digits_end += 1
            printed = toc_text[leader_end:digits_end] if digits_end > leader_end else ""
            if not printed.isdigit():
                raise AssertionError(f"printed TOC page missing for {key}: {title}")
            if int(printed) != found[key]:
                raise AssertionError(f"printed TOC page mismatch for {key}: printed {printed}, located {found[key]}")
            cursor = digits_end
    return len(texts), toc_index, found, texts


EXPECTED_SNIPPETS = [
    "课件对齐定稿版v2.2",
    "第1章项目背景与二期目标",
    "第2章一期基础与局限",
    "event4",
    "0.99973309",
    "0.99906088",
    "4/4PASS",
    "没有重新率定参数",
    "第3章需求规格说明",
    "第4章领域模型与物理数据设计",
    "UC1",
    "UC5",
    "NFR-01",
    "NFR-08",
    "PRODUCT_CORRECTION_ISSUED",
    "PRODUCT_ISSUED",
    "ux_schemes_one_active",
    "BEGINIMMEDIATE",
    "23张业务/治理表",
    "23个触发器",
    "scheme_deletions",
    "受控删除",
    "M1数据入库与质控",
    "O1实时校正",
    "forecast_points",
    "forecast_metrics",
    "supersedes_product_id",
    "scheme_schedules",
    "schedule_runs",
    "initial_state_adjustments",
    "UNIQUE(scheme_id,scheduled_for)",
    "第5章系统架构与关键时序",
    "ForecastWorker",
    "X-Internal-Token",
    "Asia/Shanghai",
    "daily",
    "flood_season",
    "blocked",
    "exhausted",
    "initial_state_adjustments",
    "第6章实施、测试与验收",
    "82passed",
    "43subtestspassed",
    "84%",
    "3267statements",
    "435missed",
    "32operations",
    "12个应用写操作",
    "71schemas",
    "264refs",
    "Cloud".lower() if False else "托管Linux",
    "42/42",
    "pass=true",
    "第7章未完成工作与二期后续路线",
    "第8章总结与反思",
    "参考文献",
]

FORBIDDEN = [
    "v2.0最终提交版",
    "最终提交版v2.0",
    "73passed",
    "35subtestspassed",
    "83%",
    "2893statements",
    "29operations",
    "61schemas",
    "实际落地架构",
    "19个SQLite触发器",
    "同步定稿版v2.1",
    "79passed",
    "3225statements",
    "432missed",
    "31operations",
    "22张业务/治理表",
    "21个触发器",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--write", type=Path, default=None)
    parser.add_argument("--expect", type=Path, default=PAGE_MAP, help="static page map to compare against; defaults to the current v2.2 map")
    parser.add_argument("--discover", action="store_true", help="skip printed TOC checks and write a provisional page map")
    args = parser.parse_args()
    strict = not args.discover
    count, toc_index, found, texts = inspect_pdf(args.pdf, strict)
    print(f"pdf={args.pdf.name} pages={count} toc_pdf_index={toc_index} (printed page {toc_index})")
    for key, title, _ in TOC_ENTRIES:
        print(f"{key:8} printed_page={found[key]:>2}  {title}")
    if args.expect and not args.discover:
        if not args.expect.is_file():
            raise FileNotFoundError(f"expected page map does not exist: {args.expect}")
        expected = json.loads(args.expect.read_text(encoding="utf-8"))
        mismatches = {k: (expected.get(k), v) for k, v in found.items() if expected.get(k) != v}
        if mismatches:
            raise AssertionError(f"TOC page mismatch (expected, actual): {mismatches}")
        print(f"TOC_PAGE_MAP_OK: {len(found)}/{len(TOC_ENTRIES)} entries match PDF")
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(json.dumps(found, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.write}")
    if args.discover:
        print("PROVISIONAL_PAGE_MAP_ONLY: rebuild with --pages before strict checking")
        return
    whole = "".join(texts)
    missing = [s for s in EXPECTED_SNIPPETS if compact(s) not in whole]
    if missing:
        raise AssertionError(f"PDF missing expected text: {missing}")
    stale = [s for s in FORBIDDEN if compact(s) in whole]
    if stale:
        raise AssertionError(f"PDF still contains stale v2.0 facts: {stale}")
    # The synchronised report is date-neutral. Calendar dates are forbidden in
    # visible/extractable text; ISO timestamps in original archives stay intact.
    date_hits = sorted(set(re.findall(r"(?:19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2}|(?:19|20)\d{2}年\d{1,2}月", whole)))
    if date_hits:
        raise AssertionError(f"calendar dates remain in report text: {date_hits}")
    print(f"TEXT_QUALITY_ANCHORS_OK: {len(EXPECTED_SNIPPETS)} anchors; pages with extracted text={sum(bool(t) for t in texts)}/{count}")
    print("DATE_NEUTRAL_TEXT_OK: no calendar date patterns in visible/extractable report text")


if __name__ == "__main__":
    main()

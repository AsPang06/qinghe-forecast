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
PDF = ROOT / "report" / "青河流域洪水预报系统（二期）总结报告_草稿.pdf"


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def inspect_pdf(pdf: Path):
    reader = PdfReader(str(pdf))
    texts = [compact(page.extract_text() or "") for page in reader.pages]
    toc_pages = [i for i, text in enumerate(texts) if "CONTENTS" in text and "报告编制说明" in text]
    if len(toc_pages) != 1:
        raise AssertionError(f"expected exactly one TOC page, got {toc_pages}")
    toc_index = toc_pages[0]
    found = {}
    for ordinal, (key, title, level) in enumerate(TOC_ENTRIES):
        needle = compact(title)
        # The preface precedes the TOC; the other headings follow it. Never
        # match the TOC page itself (which contains every heading title).
        hits = [i for i in range(len(texts)) if i != toc_index and needle in texts[i]]
        if not hits:
            raise AssertionError(f"heading not found after TOC: {title}")
        found[key] = hits[0]
    toc_text = texts[toc_index]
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
        boundary = compact(TOC_ENTRIES[ordinal + 1][1]) if ordinal + 1 < len(TOC_ENTRIES) else "阅读提示"
        digits_end = toc_text.find(boundary, leader_end)
        printed = toc_text[leader_end:digits_end] if digits_end > leader_end else ""
        if leader_end == pos or not printed.isdigit():
            raise AssertionError(f"printed TOC leader/page missing for {key}: {title}")
        if int(printed) != found[key]:
            raise AssertionError(f"printed TOC page mismatch for {key}: printed {printed}, located {found[key]}")
        cursor = digits_end
    return len(texts), toc_index, found, texts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--write", type=Path, default=None)
    parser.add_argument("--expect", type=Path, default=None)
    args = parser.parse_args()
    count, toc_index, found, texts = inspect_pdf(args.pdf)
    print(f"pdf={args.pdf.name} pages={count} toc_pdf_index={toc_index} (printed page {toc_index})")
    for key, title, _ in TOC_ENTRIES:
        print(f"{key:8} printed_page={found[key]:>2}  {title}")
    if args.expect and args.expect.exists():
        expected = json.loads(args.expect.read_text(encoding="utf-8"))
        mismatches = {k: (expected.get(k), v) for k, v in found.items() if expected.get(k) != v}
        if mismatches:
            raise AssertionError(f"TOC page mismatch (expected, actual): {mismatches}")
        print(f"TOC_PAGE_MAP_OK: {len(found)}/{len(TOC_ENTRIES)} entries match PDF")
    # Body quality anchors: baseline facts must survive the v0.2 rebuild and the
    # new stages must show substantive content, not just headings/placeholders.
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
        "第4章领域模型初稿",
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
        "同一目标被并发地直接更正两次",
        "初稿边界与待验证事项",
        "不预填通过结论",
        "第5章数据模型与接口契约",
        "第6章实施、测试与验收",
        "第7章未完成工作与二期后续路线",
        "待后续工作补充",
    ]
    missing = [s for s in expected_snippets if compact(s) not in whole]
    if missing:
        raise AssertionError(f"PDF missing expected text: {missing}")
    if "supporting二期" in whole or "率的看" in whole:
        raise AssertionError("draft wording error remains in rendered PDF")
    if "本次尚未实现前端或服务" in whole:
        raise AssertionError("stale first-night status wording remains in rendered PDF")
    print(f"TEXT_QUALITY_ANCHORS_OK: {len(expected_snippets)} anchors; pages with extracted text={sum(bool(t) for t in texts)}/{count}")
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(json.dumps(found, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.write}")


if __name__ == "__main__":
    main()

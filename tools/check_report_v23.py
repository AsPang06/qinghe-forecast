#!/usr/bin/env python3
"""Check the outcome-oriented v2.3 report against its TOC, DOCX and facts.

The check covers visible report content, the generated Word structure, and the
exported PDF. Page-map values are zero-based PDF indices (the hidden cover is 0).
Use --discover --write to derive a provisional map from an export, rebuild with
that map, then run the strict default check. It does not modify the report
artifacts and requires no network access.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader

from build_report_v23 import DOCX, PDF, TOC_ENTRIES

ROOT = Path(__file__).resolve().parents[1]
PAGE_MAP = ROOT / "report" / "build" / "v23-pages-actual.json"


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


RUNNING_HEADER = re.compile(r"^.*?第\d+页")


def body_text(text: str) -> str:
    return RUNNING_HEADER.sub("", text, count=1)


def flatten_outline(reader: PdfReader):
    items = []

    def walk(nodes):
        for node in nodes:
            if isinstance(node, list):
                walk(node)
            else:
                items.append(node)

    walk(reader.outline)
    return items


def inspect_pdf(pdf: Path, strict_toc: bool):
    reader = PdfReader(str(pdf))
    texts = [compact(page.extract_text() or "") for page in reader.pages]
    toc_pages = [i for i, text in enumerate(texts) if "CONTENTS" in text and "报告说明" in text]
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
        if not hits:
            raise AssertionError(f"heading not found after TOC: {title}")
        found[key] = hits[0]

    outline_items = flatten_outline(reader)
    outline = {compact(item.title): reader.get_destination_page_number(item) for item in outline_items}
    if len(outline_items) != len(TOC_ENTRIES):
        raise AssertionError(f"PDF outline entry count {len(outline_items)} != {len(TOC_ENTRIES)}")
    for key, title, _level in TOC_ENTRIES:
        outline_page = outline.get(compact(title))
        if outline_page != found[key]:
            raise AssertionError(f"PDF outline page mismatch for {key}: outline {outline_page}, located {found[key]}")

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

    fonts = {}
    for page in reader.pages:
        resources = page.get("/Resources", {})
        for font_ref in resources.get("/Font", {}).values():
            obj = font_ref.get_object()
            base = str(obj.get("/BaseFont", "")).lstrip("/")
            descriptor = obj.get("/FontDescriptor")
            if descriptor is None and obj.get("/DescendantFonts"):
                descriptor = obj["/DescendantFonts"][0].get_object().get("/FontDescriptor")
            embedded = bool(descriptor and any(key in descriptor.get_object() for key in ("/FontFile", "/FontFile2", "/FontFile3")))
            fonts.setdefault(base, set()).add(embedded)
    non_embedded = sorted(name for name, flags in fonts.items() if not all(flags))
    if non_embedded:
        raise AssertionError(f"PDF has non-embedded fonts: {non_embedded}")

    metadata = reader.metadata or {}
    if "v2.3" not in str(metadata.get("/Title", "")) or not str(metadata.get("/Author", "")).strip():
        raise AssertionError(f"PDF metadata is incomplete: {metadata}")
    return len(reader.pages), toc_index, found, texts, len(outline_items), len(fonts)


def inspect_docx(docx: Path):
    doc = Document(str(docx))
    body = doc.element.body
    xml = body.xml
    expected_keys = [key for key, _title, _level in TOC_ENTRIES]
    bookmarks = re.findall(r'<w:bookmarkStart[^>]*w:name="([^"]+)"', xml)
    anchors = re.findall(r'<w:hyperlink[^>]*w:anchor="([^"]+)"', xml)
    instr = re.findall(r"<w:instrText[^>]*>([^<]*)</w:instrText>", xml)
    pagerefs = [m.group(1) for item in instr if (m := re.fullmatch(r"\s*PAGEREF\s+(rpt_\S+)\s+\\h\s*", item))]
    if set(bookmarks) != {"rpt_" + key for key in expected_keys} or len(bookmarks) != len(expected_keys):
        raise AssertionError("DOCX bookmarks do not match the TOC entries")
    if set(anchors) != set(bookmarks) or len(anchors) != len(expected_keys):
        raise AssertionError("DOCX internal hyperlinks do not match the TOC bookmarks")
    if set(pagerefs) != set(bookmarks) or len(pagerefs) != len(expected_keys):
        raise AssertionError("DOCX PAGEREF fields do not match the TOC bookmarks")
    if any(re.search(r"\bTOC\b", item) for item in instr):
        raise AssertionError("DOCX still contains a built-in TOC field instead of the controlled TOC")
    styled = {"Heading 1": [], "Heading 2": [], "Caption": []}
    for paragraph in doc.paragraphs:
        if paragraph.style.name in styled:
            styled[paragraph.style.name].append(paragraph.text)
    if len(styled["Heading 1"]) != 11 or len(styled["Heading 2"]) != 33:
        raise AssertionError(
            f"unexpected heading counts: H1={len(styled['Heading 1'])}, H2={len(styled['Heading 2'])}"
        )
    captions = styled["Caption"]
    table_captions = [text for text in captions if text.startswith("表 ")]
    figure_captions = [text for text in captions if text.startswith("图 ")]
    if len(table_captions) != 21 or len(figure_captions) != 2:
        raise AssertionError(
            f"unexpected caption counts: tables={len(table_captions)}, figures={len(figure_captions)}"
        )

    visible = "".join(node.text or "" for node in body.iter(qn("w:t")))
    if "成果定稿版 v2.3" not in visible or "第1章 项目背景与成果总览" not in visible:
        raise AssertionError("DOCX visible text does not identify the v2.3 deliverable")
    if any(old in visible for old in ("课件对齐", "夜间工作包", "最终提交版")):
        raise AssertionError("DOCX visible text still contains old report labels")
    section = doc.sections[0]
    width_cm = round(section.page_width.cm, 1)
    height_cm = round(section.page_height.cm, 1)
    if (width_cm, height_cm) != (21.0, 29.7):
        raise AssertionError(f"DOCX page size is not A4: {width_cm}x{height_cm} cm")
    footer_xml = section.footer.paragraphs[0]._p.xml
    if not re.search(r"<w:instrText[^>]*>\s*PAGE\s*</w:instrText>", footer_xml):
        raise AssertionError("DOCX footer does not contain a PAGE field")
    props = doc.core_properties
    if "v2.3" not in (props.title or "") or not (props.author or "").strip():
        raise AssertionError("DOCX core metadata is incomplete")
    return {
        "headings": len(styled["Heading 1"]) + len(styled["Heading 2"]),
        "tables": len(doc.tables),
        "captions": len(captions),
        "bookmarks": len(bookmarks),
        "anchors": len(anchors),
        "pagerefs": len(pagerefs),
    }


EXPECTED_SNIPPETS = [
    "成果定稿版v2.3",
    "报告说明",
    "第1章项目背景与成果总览",
    "第2章数值基础与精度验证",
    "calib-2023A",
    "event4",
    "0.99973309",
    "0.99906088",
    "4/4PASS",
    "水量平衡改进",
    "RIM=PE·IM",
    "第3章需求规格与验收基线",
    "第4章领域模型与数据设计",
    "23张业务/治理表",
    "23个触发器",
    "initial_state_adjustments",
    "scheme_deletions",
    "第5章系统架构与运行机制",
    "OpenAPI3.1",
    "32个操作",
    "71个模式",
    "264处引用",
    "第6章交付成果与验证结果",
    "82passed",
    "43subtestspassed",
    "84%",
    "3267statements",
    "435missed",
    "32operations",
    "12个应用写操作",
    "71schemas",
    "264refs",
    "44/44",
    "42/42",
    "9张截图",
    "第7章课程要求对照与后续路线",
    "M1数据入库与质控",
    "O1实时校正",
    "O4基础工作台",
    "第8章总结",
    "参考文献",
]
FORBIDDEN = [
    "v2.0",
    "v2.1",
    "v2.2",
    "历史报告",
    "版本记录",
    "v2.0最终提交版",
    "最终提交版v2.0",
    "课件对齐定稿版",
    "夜间工作包",
    "报告编制说明",
    "47/47",
    "73passed",
    "35subtestspassed",
    "83%",
    "2893statements",
    "29operations",
    "61schemas",
    "79passed",
    "3225statements",
    "432missed",
    "31operations",
    "22张业务/治理表",
    "21个触发器",
    "本轮",
    "重跑",
    "补丁",
    "归档",
    "交付后",
    "运行证据",
    "课件对齐",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--docx", type=Path, default=DOCX)
    parser.add_argument("--write", type=Path, default=None)
    parser.add_argument("--expect", type=Path, default=PAGE_MAP, help="static page map to compare against")
    parser.add_argument("--discover", action="store_true", help="skip printed TOC checks and write a provisional page map")
    args = parser.parse_args()
    strict = not args.discover

    count, toc_index, found, texts, outline_count, font_count = inspect_pdf(args.pdf, strict)
    print(
        f"pdf={args.pdf.name} pages={count} toc_pdf_index={toc_index} (printed page {toc_index}) "
        f"toc_entries={len(found)}/{len(TOC_ENTRIES)} outline={outline_count} fonts={font_count}"
    )
    for key, title, _ in TOC_ENTRIES:
        print(f"{key:8} printed_page={found[key]:>2}  {title}")

    if args.expect and not args.discover:
        if not args.expect.is_file():
            raise FileNotFoundError(f"expected page map does not exist: {args.expect}")
        expected = json.loads(args.expect.read_text(encoding="utf-8"))
        mismatches = {key: (expected.get(key), value) for key, value in found.items() if expected.get(key) != value}
        if mismatches:
            raise AssertionError(f"TOC page mismatch (expected, actual): {mismatches}")
        print(f"TOC_PAGE_MAP_OK: {len(found)}/{len(TOC_ENTRIES)} entries match PDF")
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(json.dumps(found, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {args.write}")
    if args.discover:
        print("PROVISIONAL_PAGE_MAP_ONLY: rebuild with --page-map before strict checking")
        return

    whole = "".join(texts)
    missing = [snippet for snippet in EXPECTED_SNIPPETS if compact(snippet) not in whole]
    if missing:
        raise AssertionError(f"PDF missing expected text: {missing}")
    stale = [snippet for snippet in FORBIDDEN if compact(snippet) in whole]
    if stale:
        raise AssertionError(f"PDF still contains stale/process wording: {stale}")
    date_hits = sorted(set(re.findall(r"(?:19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2}|(?:19|20)\d{2}年\d{1,2}月", whole)))
    if date_hits:
        raise AssertionError(f"calendar dates remain in report text: {date_hits}")
    print(
        f"TEXT_QUALITY_ANCHORS_OK: {len(EXPECTED_SNIPPETS)} anchors; "
        f"pages with extracted text={sum(bool(text) for text in texts)}/{count}"
    )
    print("DATE_NEUTRAL_TEXT_OK: no calendar date patterns in visible/extractable report text")

    docx_stats = inspect_docx(args.docx)
    print(
        "DOCX_STRUCTURE_OK: "
        f"headings={docx_stats['headings']} tables={docx_stats['tables']} captions={docx_stats['captions']} "
        f"bookmarks={docx_stats['bookmarks']} anchors={docx_stats['anchors']} pagerefs={docx_stats['pagerefs']}"
    )
    print("PDF_FONTS_OK: all fonts embedded; outline matches every TOC page")
    print("REPORT_V23_CHECK_OK")


if __name__ == "__main__":
    main()

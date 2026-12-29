#!/usr/bin/env python3
"""检查 Markdown 的链接、锚点、可移植性，以及现行工程文档的统一编号与关键事实。

用法：python -X utf8 tools/check_docs.py
仅用标准库。扫描范围为已跟踪与未被忽略的未跟踪 Markdown（含本次新增证据说明）。

- 本地链接必须存在且锚点存在（外链忽略）；历史 _evidence/ 原始附件允许保留当次机器路径，
  其余文档不得出现个人 Windows 盘符路径或常见 Unix home 绝对路径。
- report/ 下 v4.0 的 PDF/DOCX 由报告构建流程产出：仅当这两份约定产物尚未生成时给予
  “待生成产物”豁免并在结果中单独计数，其余断链一律失败。
- 现行文档（不含 _evidence/ 与 docs/reviews/ 归档）检查统一编号（UC1–UC5、FR-01–FR-28、
  E-01–E-04、NFR-01–NFR-06）、四角色、16 参数、param_sets 无状态、旧计数/旧报告仅归档、
  无占位符，以及 SRS 的追溯矩阵覆盖。
"""
from __future__ import annotations

import re
import subprocess
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
FENCE_RE = re.compile(r"^ {0,3}```.*?^ {0,3}```[ \t]*$", re.MULTILINE | re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)[ \t]*#*$", re.MULTILINE)
LINK_RE = re.compile(r"!?\[[^\]\n]*\]\(([^)\n]+)\)")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
ABSOLUTE_PATH_RE = re.compile(r"(?<![A-Za-z])[A-Za-z]:\\|(?<![A-Za-z0-9_.-])/(?:home|mnt|Users)/")

# 报告构建流程产出、本检查运行时尚可能未落盘的约定产物（只豁免这两个精确路径）。
PENDING_ARTIFACTS = {
    "report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf",
    "report/青河流域洪水预报系统（二期）总结报告_v4.0.docx",
}

# 关键事实基准（2026-12-29 R4 收口、v4.0 报告与 R7 封版后当前 main）。
CANONICAL_PARAMS = "K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X"
EXPECTED_FR = [f"FR-{i:02d}" for i in range(1, 29)]
EXPECTED_E = ["E-01", "E-02", "E-03", "E-04"]
EXPECTED_NFR = [f"NFR-{i:02d}" for i in range(1, 7)]
NFR_CATEGORIES = ["性能", "时效", "可用", "安全", "审计", "可维护"]
UC_HEADINGS = [
    "UC1 制作洪水预报",
    "UC2 签发预报产品",
    "UC3 历史场次复盘",
    "UC4 管理模型与参数",
    "UC5 数据质量巡检",
]
E_HEADINGS = [
    ("E-01", "自动调度"),
    ("E-02", "监控"),
    ("E-03", "受控删除未使用方案"),
    ("E-04", "认证"),
]
REQUIRED_FACTS: dict[str, list[str]] = {
    "README.md": [
        "103 passed", "60 subtests", "42 operations", "17 app_writes", "84 schemas", "348 refs",
        "86%", "0.2.0", "checks=23", "checks=42", "screenshots=9",
        "课程 UC3 历史场次复盘", "v4.0.pdf", "v4.0.docx",
        "tests/test_day30_increments.py", "tests/test_r4_rollout.py",
        "registerParamSet", "changeRolloutCanary",
        "admin", "forecaster", "chief", "inspector",
    ],
    "docs/SRS.md": [
        "103 passed", "60 subtests", "0 failed", "0 skipped",
        "42 operations", "17 app_writes", "84 schemas", "348 refs", "86%", "0.2.0",
        "checks=23", "checks=42", "screenshots=9", "v4.0",
        "课程 UC3 历史场次复盘", CANONICAL_PARAMS, "param_sets", "无状态",
        "tests/test_uc3_review.py", "tests/test_day30_increments.py", "tests/test_r4_rollout.py",
        "registerParamSet", "changeRolloutCanary", "ROLLOUT_ROLLED_BACK",
        "QINGHE_MONITORING_ROLLING_DAYS", "QINGHE_ACCURACY_GRADE_THRESHOLDS", "configs/qc/rules.yaml",
        "admin", "forecaster", "chief", "inspector",
    ],
    "docs/测试报告.md": [
        "103 passed", "60 subtests", "0 failed", "0 skipped",
        "42 operations", "17 app_writes", "84 schemas", "348 refs", "86%", "0.2.0",
        "checks=23", "checks=42", "screenshots=1", "screenshots=9",
        "v4.0.pdf", "tests/test_uc3_review.py", "课程 UC3 历史场次复盘",
        "tests/test_day30_increments.py", "tests/test_r4_rollout.py", "r4-rollout.log", "r4-demo.log",
        "R4", "R6", "R7", "R8", "R9",
        "admin", "forecaster", "chief", "inspector", "归档", "本次实测",
    ],
    "docs/domain-model.md": [
        "42 operations", "17 app_writes", "84 schemas", "348 refs", "0.2.0", "param_sets", "无状态",
        CANONICAL_PARAMS, "tests/test_uc3_review.py", "tests/test_r4_rollout.py", "ROLLOUT_ROLLED_BACK",
        "admin", "forecaster", "chief", "inspector",
    ],
    "docs/architecture.md": [
        "42 operations", "17 app_writes", "84 schemas", "348 refs", "v4.0.pdf",
        "compareForecasts", "getForecastErrorAnalysis", "getForecastExport",
        "ROLLOUT_STARTED", "ROLLOUT_PROMOTED", "ROLLOUT_ROLLED_BACK",
    ],
    "docs/RUNBOOK.md": [
        "checks=23", "screenshots=1", "v4.0.pdf",
        "QINGHE_MONITORING_ROLLING_DAYS", "QINGHE_ACCURACY_GRADE_THRESHOLDS",
        "param_sets", "tests/test_r4_rollout.py", "ROLLOUT_ROLLED_BACK",
        "chief", "inspector", "forecaster", "admin",
    ],
    "docs/adr/0003-contract-first-openapi-and-trust-boundary.md": [
        "42 operations", "17 app_writes", "84 schemas", "348 refs", "0.2.0",
    ],
    "docs/adr/0005-observability-retry-and-quality-gates.md": [
        "103", "86%", "--fail-under=80", "42 operations", "17 app_writes", "84 schemas", "348 refs",
        "tests/test_r4_rollout.py", "R4",
    ],
}

# 旧读数/旧编号/旧说法仅在归档或对比语境中出现。
ARCHIVE_MARKERS = ("归档", "历史", "旧", "不再", "取代", "仅作", "不是", "而非", "实际口径", "原 SRS", "原SRS", "取代")
NEGATIONS = ("无", "没有", "不存在", "不得", "不是", "并非", "不设", "取消", "不再", "非", "不提供")
OLD_COUNT_RE = re.compile(r"82 passed|82 项|32 operations|32 ops|71 schemas|264 refs|42/42|3267 statements")
OLD_UC_RE = re.compile(r"UC[6-9]|UC1\s*[–-]\s*UC8")
BARE_UC3_RE = re.compile(r"UC3\s*复盘")
DUTY_RE = re.compile(r"(?<![A-Za-z0-9_])duty(?![A-Za-z0-9_])")
OLD_PARAM_RE = re.compile(r"(?<![A-Za-z0-9_])KH(?![A-Za-z0-9_])")
PLACEHOLDER_RE = re.compile(r"(?<![A-Za-z])TODO|TBD|FIXME|XXX|PLACEHOLDER|待补充|待填写|待完善|\{\{")
VERSION_RE = re.compile(r"\d+\.\d+\.\d+")


def prose(text: str) -> str:
    """去掉围栏代码块和行内代码，只检查真正渲染为链接的文本。"""
    return INLINE_CODE_RE.sub("", FENCE_RE.sub("", text))


def github_slug(heading: str) -> str:
    """实现仓库当前标题所需的 GitHub 风格锚点（保留 Unicode 字母/数字）。"""
    title = re.sub(r"`([^`]*)`", r"\1", heading)
    title = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", title)
    title = re.sub(r"<[^>]+>", "", title).strip().lower()
    slug = "".join(ch for ch in title if ch.isalnum() or ch in "_- ").replace(" ", "-")
    return slug


def tracked_markdown() -> list[Path]:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md"],
        check=True, capture_output=True,
    )
    seen: set[Path] = set()
    paths: list[Path] = []
    for item in result.stdout.decode("utf-8").split("\0"):
        if item:
            path = ROOT / item
            resolved = path.resolve()
            if resolved not in seen and path.exists():
                seen.add(resolved)
                paths.append(path)
    return paths


def anchors(path: Path, text: str) -> set[str]:
    found: set[str] = set()
    counts: dict[str, int] = defaultdict(int)
    for line in prose(text).splitlines():
        match = HEADING_RE.match(line)
        if not match:
            continue
        base = github_slug(match.group(1))
        count = counts[base]
        found.add(base if count == 0 else f"{base}-{count}")
        counts[base] += 1
    return found


def check_current_document(rel: str, text: str, errors: list[str]) -> None:
    """对现行文档逐行检查统一编号、角色、参数、旧读数与占位符。"""
    in_fence = False
    for line_no, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        where = f"{rel}:{line_no}"

        if DUTY_RE.search(line) and not any(token in line for token in NEGATIONS):
            errors.append(f"{where}: 出现未否定的 duty（角色只有 admin/forecaster/chief/inspector）")
        if OLD_PARAM_RE.search(line) and not any(token in line for token in ("归档", "历史", "旧", "不得", "取消", "不再")):
            errors.append(f"{where}: 出现旧参数名 KH（16 参数为 {CANONICAL_PARAMS}）")
        if "16" in line and "参数" in line and re.search(r"K/WUM|KH/|WUM/WLM", line) and CANONICAL_PARAMS not in line:
            errors.append(f"{where}: 16 参数枚举与权威列表不一致")
        if OLD_COUNT_RE.search(line) and not any(token in line for token in ARCHIVE_MARKERS):
            errors.append(f"{where}: 旧测试计数未标注归档/对比语境")
        if OLD_UC_RE.search(line) and not any(token in line for token in ("归档", "历史", "旧", "取消", "取代", "仅", "原 SRS", "原SRS")):
            errors.append(f"{where}: 旧模块编号 UC6–UC8 未标注归档/改编号语境")
        if BARE_UC3_RE.search(line):
            errors.append(f"{where}: 使用“UC3 复盘”简称，应写“课程 UC3 历史场次复盘”")
        if PLACEHOLDER_RE.search(line):
            errors.append(f"{where}: 存在占位符/未完成标记")
        if "唯一随仓库分发报告" in line:
            errors.append(f"{where}: 旧“唯一随仓库分发报告”说法（现行报告为 v4.0）")
        if "info.version" in line and not any(token in line for token in ("归档", "历史")):
            versions = VERSION_RE.findall(line)
            bad = [value for value in versions if value != "0.2.0"]
            if bad:
                errors.append(f"{where}: info.version 非现行 0.2.0：{', '.join(bad)}")


def check_srs_structure(srs: str, errors: list[str]) -> None:
    def fail(message: str) -> None:
        errors.append(f"docs/SRS.md: {message}")

    for uc in UC_HEADINGS:
        if not re.search(rf"^### 2\.\d {re.escape(uc)}", srs, re.MULTILINE):
            fail(f"缺少用例标题或名称不符：{uc}")
    for eid, keyword in E_HEADINGS:
        if not re.search(rf"^### {eid} [^\n]*{re.escape(keyword)}", srs, re.MULTILINE):
            fail(f"缺少扩展能力定义：{eid} {keyword}")

    fr_defs = re.findall(r"^\| (FR-\d{2}) \|", srs, re.MULTILINE)
    if sorted(fr_defs) != sorted(EXPECTED_FR):
        fail(f"FR 定义应为 FR-01–FR-28 且各一次，实际 {len(fr_defs)} 条：{sorted(set(EXPECTED_FR) - set(fr_defs))} 缺失，{len(fr_defs) - len(set(fr_defs))} 重复")
    for line in srs.splitlines():
        match = re.match(r"^\| (FR-\d{2}) \|", line)
        if match and "tests/" not in line:
            fail(f"{match.group(1)} 定义行未列出测试文件/用例")

    for index, category in enumerate(NFR_CATEGORIES, 1):
        nfr = f"NFR-{index:02d}"
        if not re.search(rf"^\| {nfr} \| {category} \|", srs, re.MULTILINE):
            fail(f"缺少 {nfr}（{category}）定义行")
        if f"{category} → {nfr}" not in srs:
            fail(f"缺少课件六类映射：{category} → {nfr}")
    if len(re.findall(r"^\| NFR-\d{2} \|", srs, re.MULTILINE)) != len(EXPECTED_NFR):
        fail("NFR 定义行数量不为 6")

    trace = re.search(r"^## 8\. [^\n]*\n(.*?)^## 9\.", srs, re.MULTILINE | re.DOTALL)
    if not trace:
        fail("缺少第 8 章追溯矩阵")
    else:
        body = trace.group(1)
        missing_fr = sorted(set(EXPECTED_FR) - set(re.findall(r"FR-\d{2}", body)))
        missing_nfr = sorted(set(EXPECTED_NFR) - set(re.findall(r"NFR-\d{2}", body)))
        missing_e = sorted(set(EXPECTED_E) - set(re.findall(r"E-\d{2}", body)))
        if missing_fr:
            fail(f"追溯矩阵未覆盖：{', '.join(missing_fr)}")
        if missing_nfr:
            fail(f"追溯矩阵未覆盖：{', '.join(missing_nfr)}")
        if missing_e:
            fail(f"追溯矩阵未覆盖：{', '.join(missing_e)}")
        rows = [line for line in body.splitlines() if line.startswith("|") and line.count("|") >= 5]
        if len(rows) < 15:
            fail(f"追溯矩阵行数过少（{len(rows)}）")


def main() -> int:
    errors: list[str] = []
    files = tracked_markdown()
    text_by_file: dict[Path, str] = {}
    anchors_by_file: dict[Path, set[str]] = {}
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{path.relative_to(ROOT)}: 无法读取 UTF-8：{exc}")
            continue
        text_by_file[path.resolve()] = text
        anchors_by_file[path.resolve()] = anchors(path, text)
        fence_lines = [line for line in text.splitlines() if line.lstrip().startswith("```")]
        if len(fence_lines) % 2:
            errors.append(f"{path.relative_to(ROOT)}: 代码围栏未闭合（``` 行数为奇数）")

    checked_links = 0
    checked_anchors = 0
    pending_artifacts: set[str] = set()
    for path, text in text_by_file.items():
        rel = path.relative_to(ROOT).as_posix()
        for match in LINK_RE.finditer(prose(text)):
            raw = match.group(1).strip()
            if raw.startswith("<") and ">" in raw:
                raw = raw[1:raw.index(">")]
            elif " " in raw:
                raw = raw.split(None, 1)[0]
            if not raw or SCHEME_RE.match(raw) or raw.startswith("//"):
                continue
            target, _, fragment = raw.partition("#")
            target = unquote(target).split("?", 1)[0]
            checked_links += 1
            destination = path if not target else (ROOT / target.lstrip("/") if target.startswith("/") else (path.parent / target)).resolve()
            try:
                destination.relative_to(ROOT)
            except ValueError:
                errors.append(f"{rel}: 本地链接越出仓库 {raw}")
                continue
            if not destination.exists():
                rel_target = destination.relative_to(ROOT).as_posix()
                if rel_target in PENDING_ARTIFACTS:
                    pending_artifacts.add(rel_target)
                    continue
                errors.append(f"{rel}: 缺少本地链接目标 {raw}")
                continue
            if fragment and destination.suffix.lower() == ".md":
                checked_anchors += 1
                decoded = unquote(fragment).lower()
                if decoded not in anchors_by_file.get(destination, set()):
                    errors.append(f"{rel}: 锚点不存在 {raw}")
        if not rel.startswith("_evidence/") or rel.startswith("_evidence/scheduled-forecast-increment/"):
            for match in ABSOLUTE_PATH_RE.finditer(text):
                line_no = text.count("\n", 0, match.start()) + 1
                errors.append(f"{rel}:{line_no}: 当前文档含机器专属绝对路径")

    current_docs = {
        path.resolve().relative_to(ROOT).as_posix(): text
        for path, text in text_by_file.items()
        if not path.relative_to(ROOT).as_posix().startswith("_evidence/")
        and not path.relative_to(ROOT).as_posix().startswith("docs/reviews/")
    }
    for rel, text in current_docs.items():
        check_current_document(rel, text, errors)

    if "docs/SRS.md" in current_docs:
        check_srs_structure(current_docs["docs/SRS.md"], errors)
    else:
        errors.append("docs/SRS.md: 未找到现行 SRS")

    for rel, required in REQUIRED_FACTS.items():
        text = current_docs.get(rel)
        if text is None:
            errors.append(f"{rel}: 未找到现行文档")
            continue
        for token in required:
            if token not in text:
                errors.append(f"{rel}: 缺少关键事实/口径“{token}”")

    if errors:
        print(f"DOCS_CHECK_FAILED ({len(errors)})")
        for error in errors:
            print(" - " + error)
        return 1
    pending_text = ",".join(sorted(pending_artifacts)) if pending_artifacts else "none"
    print(
        f"DOCS_CHECK_OK markdown={len(files)} local_links={checked_links} anchors={checked_anchors} "
        f"pending_report_artifacts={len(pending_artifacts)}[{pending_text}] "
        f"numbering=FR-01..FR-28,E-01..E-04,NFR-01..NFR-06 UC1..UC5 facts=PASS "
        f"portable_current_docs=PASS"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

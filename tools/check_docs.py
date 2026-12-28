#!/usr/bin/env python3
"""检查已跟踪 Markdown 的本地链接、标题锚点与当前文档可移植性。

用法：python -X utf8 tools/check_docs.py
仅用标准库；历史 _evidence/ 允许保留当时的机器环境记录，其余已跟踪 Markdown
不得出现个人 Windows 盘符路径或常见 Unix home 绝对路径。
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
        ["git", "-C", str(ROOT), "ls-files", "-z", "--", "*.md"],
        check=True, capture_output=True,
    )
    return [ROOT / item for item in result.stdout.decode("utf-8").split("\0") if item]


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

    checked_links = 0
    checked_anchors = 0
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

    if errors:
        print(f"DOCS_CHECK_FAILED ({len(errors)})")
        for error in errors:
            print(" - " + error)
        return 1
    print(f"DOCS_CHECK_OK markdown={len(files)} local_links={checked_links} anchors={checked_anchors} portable_current_docs=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

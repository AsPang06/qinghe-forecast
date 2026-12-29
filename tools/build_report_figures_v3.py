#!/usr/bin/env python3
"""Build the v3.0 report figures from code and latest real screenshots.

Runtime dependency: Pillow only (matplotlib is not available in the delivery
environment).  All technical diagrams are drawn at 2200-2480 px wide and are
intended to be placed at 16.0-16.6 cm in the DOCX so their labels stay legible.

The script is deterministic: it only writes report/assets/fig*-v3.png.  It
never invents UI content; screenshot figures are real crops/compositions of
the 2026-12-29 headless-Edge evidence and the exported error-analysis CSV.
"""

from __future__ import annotations

import math
import re
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "report" / "assets"
EVIDENCE = ROOT / "_evidence" / "forecast-review"
CSV_PATH = ROOT / "_probe" / "uc3_browser" / "downloads" / "forecast-fc_fec613d7fe2642b7-error-analysis.csv"

FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_MONO = r"C:\Windows\Fonts\consola.ttf"

INK = "#15313D"
TEAL = "#0B6270"
DEEP = "#123B4A"
MUTED = "#536B75"
GOLD = "#B8892F"
RED = "#A33A2E"
GREEN = "#2F6B4F"
BLUE = "#2B5E9E"
VIOLET = "#5B4B8A"
BG = "#F7FAFA"
CARD = "#FFFFFF"
PALE = "#EAF4F3"
PALE_BLUE = "#EAF1FA"
PALE_GOLD = "#FBF5E8"
PALE_RED = "#FBEDEA"
PALE_GREEN = "#EAF4EE"
PALE_VIOLET = "#F0EDF7"
GRID = "#C7D6DA"


def _font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    if mono:
        return ImageFont.truetype(FONT_MONO, size)
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


_TOKEN_RE = re.compile(r"[A-Za-z0-9_./:%+\-\[\]{}()=<>]+|\s+|.", re.S)


def wrap(text: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    """Wrap CJK/Latin mixed text by measured width; newlines are preserved."""
    lines: list[str] = []
    for raw in text.split("\n"):
        if not raw:
            lines.append("")
            continue
        cur = ""
        for token in _TOKEN_RE.findall(raw):
            if not cur and token.isspace():
                continue
            candidate = cur + token
            if cur and font.getlength(candidate) > max_width:
                if token in "，。；：、）》”』！？.,;:!?)":
                    # Avoid a closing punctuation mark at the start of a line.
                    cur += token
                    lines.append(cur.rstrip())
                    cur = ""
                else:
                    lines.append(cur.rstrip())
                    cur = token.lstrip()
            else:
                cur = candidate
        if cur.strip() or (not lines and not raw):
            lines.append(cur.rstrip())
    return lines or [""]


class Fig:
    def __init__(self, width: int, height: int, title: str, subtitle: str = "", *, header: int = 132, footer: str = ""):
        self.w, self.h = width, height
        self.img = Image.new("RGB", (width, height), BG)
        self.d = ImageDraw.Draw(self.img)
        self.y0 = header
        self.footer = footer
        self.text(48, 30, title, 48, DEEP, bold=True)
        if subtitle:
            self.text(50, 92, subtitle, 27, MUTED)
        self.d.line([(48, header - 10), (width - 48, header - 10)], fill=GRID, width=2)

    # ---------- primitives ----------
    def text(self, x, y, s, size=32, color=INK, bold=False, anchor="la", max_width=None,
             spacing=1.36, mono=False, align="left") -> float:
        font = _font(size, bold, mono)
        lines = wrap(str(s), font, max_width) if max_width else str(s).split("\n")
        lh = int(size * spacing)
        for i, line in enumerate(lines):
            if anchor[0] == "m":
                ax = x
            elif anchor[0] == "r":
                ax = x
            else:
                ax = x
            if align == "center":
                self.d.text((ax, y + i * lh), line, font=font, fill=color, anchor="ma")
            elif align == "right":
                self.d.text((ax, y + i * lh), line, font=font, fill=color, anchor="ra")
            else:
                self.d.text((ax, y + i * lh), line, font=font, fill=color, anchor="la")
        return y + len(lines) * lh

    def rect(self, x, y, w, h, fill=None, outline=GRID, width=3, radius=20):
        self.d.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=fill, outline=outline, width=width)

    def node(self, x, y, w, h, label, *, fill=CARD, outline=TEAL, color=INK, size=34, bold=True,
             radius=22, width=3, sub=None, sub_size=27, sub_color=MUTED):
        self.rect(x, y, w, h, fill, outline, width, radius)
        if sub:
            self.text(x + w / 2, y + h * 0.17, label, size, color, bold=bold, anchor="ma", max_width=w - 34,
                      align="center", spacing=1.25)
            self.text(x + w / 2, y + h * 0.58, sub, sub_size, sub_color, anchor="ma", max_width=w - 34,
                      align="center", spacing=1.25)
        else:
            font = _font(size, bold)
            lines = wrap(label, font, w - 36)
            total = len(lines) * int(size * 1.25)
            ty = y + (h - total) / 2
            self.text(x + w / 2, ty, "\n".join(lines), size, color, bold=bold, anchor="ma", align="center",
                      spacing=1.25)

    def tag(self, x, y, label, *, fill=PALE, outline=TEAL, color=DEEP, size=28, bold=False, pad=16, radius=18):
        f = _font(size, bold)
        w = int(f.getlength(label) + pad * 2)
        h = int(size * 1.55)
        self.rect(x, y, w, h, fill, outline, 2, radius)
        self.text(x + w / 2, y + (h - size * 1.2) / 2, label, size, color, bold=bold, anchor="ma", align="center")
        return w, h

    def _seg(self, a, b, color, width, dashed=False):
        if not dashed:
            self.d.line([a, b], fill=color, width=width)
            return
        length = math.dist(a, b)
        if length <= 0:
            return
        dash, gap = 14, 10
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        s = 0.0
        while s < length:
            e = min(s + dash, length)
            self.d.line([(a[0] + ux * s, a[1] + uy * s), (a[0] + ux * e, a[1] + uy * e)], fill=color, width=width)
            s += dash + gap

    def _head(self, tip, frm, color, size=16):
        ang = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
        p1 = (tip[0] - size * math.cos(ang - 0.42), tip[1] - size * math.sin(ang - 0.42))
        p2 = (tip[0] - size * math.cos(ang + 0.42), tip[1] - size * math.sin(ang + 0.42))
        self.d.polygon([tip, p1, p2], fill=color)

    def arrow(self, points, color=TEAL, width=4, *, head=True, tail=False, dashed=False,
              label=None, label_at=None, label_size=26, label_color=None, label_fill=CARD, label_bold=False):
        pts = [tuple(p) for p in points]
        for a, b in zip(pts, pts[1:]):
            self._seg(a, b, color, width, dashed)
        if head:
            self._head(pts[-1], pts[-2], color, 18)
        if tail:
            self._head(pts[0], pts[1], color, 18)
        if label:
            if label_at is None:
                segs = list(zip(pts, pts[1:]))
                a, b = max(segs, key=lambda s: math.dist(s[0], s[1]))
                lx, ly = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            else:
                lx, ly = label_at
            f = _font(label_size, label_bold)
            lines = label.split("\n")
            tw = max(f.getlength(x) for x in lines)
            th = len(lines) * int(label_size * 1.30)
            pad = 10
            self.d.rounded_rectangle([lx - tw / 2 - pad, ly - th / 2 - 4, lx + tw / 2 + pad, ly + th / 2 + 4],
                                     radius=10, fill=label_fill, outline=None)
            self.text(lx, ly - th / 2, "\n".join(lines), label_size, label_color or color, bold=label_bold,
                      anchor="ma", align="center", spacing=1.30)

    def store(self, x, y, w, h, code, label, *, fill=PALE_GOLD, outline=GOLD, size=28):
        """DFD data store: open-ended rectangle with an identifier compartment."""
        tab = 88
        self.d.rectangle([x, y, x + w, y + h], fill=fill)
        self.d.line([(x, y), (x + w, y)], fill=outline, width=4)
        self.d.line([(x, y + h), (x + w, y + h)], fill=outline, width=4)
        self.d.line([(x, y), (x, y + h)], fill=outline, width=4)
        self.d.line([(x + tab, y), (x + tab, y + h)], fill=outline, width=3)
        self.text(x + tab / 2, y + (h - size * 1.25) / 2, code, size, outline, bold=True, anchor="ma", align="center")
        self.text(x + tab + (w - tab) / 2, y + (h - size * 1.3 * max(1, len(label.split("\n")))) / 2,
                  label, size, INK, anchor="ma", align="center", spacing=1.30, max_width=w - tab - 20)

    def actor(self, x, y, label, role, color=DEEP):
        d = self.d
        d.ellipse([x - 24, y - 136, x + 24, y - 88], outline=color, width=5, fill=CARD)
        d.line([(x, y - 88), (x, y - 34)], fill=color, width=5)
        d.line([(x - 40, y - 68), (x + 40, y - 68)], fill=color, width=5)
        d.line([(x, y - 34), (x - 30, y + 12)], fill=color, width=5)
        d.line([(x, y - 34), (x + 30, y + 12)], fill=color, width=5)
        self.text(x, y + 24, label, 31, color, bold=True, anchor="ma", align="center")
        self.text(x, y + 64, role, 23, MUTED, anchor="ma", align="center")

    def footer_bar(self, text: str, size: int = 24):
        self.d.line([(48, self.h - 60), (self.w - 48, self.h - 60)], fill=GRID, width=2)
        self.text(48, self.h - 50, text, size, MUTED, max_width=self.w - 96)

    def save(self, name: str):
        ASSETS.mkdir(parents=True, exist_ok=True)
        path = ASSETS / name
        self.img.save(path, "PNG", optimize=True)
        return path


# --------------------------------------------------------------------------- #
# Figure 3-1  timeline
# --------------------------------------------------------------------------- #
def fig31() -> Path:
    f = Fig(2200, 1120, "青河流域洪水预报系统（二期）· 建设时间线与版本演进",
            "里程碑 1–4 表示四周推进阶段；版本行表示交付状态演进。二者为先后关系，不按等距日历刻度。")
    axis_y = 545
    f.arrow([(110, axis_y), (2090, axis_y)], color=DEEP, width=5)
    nodes = [
        (350, "里程碑 1", "需求与契约", "统一 UC1–UC5 / M1–M5 / O1–O4\n识别四角色与最小权限\n冻结 OpenAPI 与测试起点", True, "v1.0"),
        (850, "里程碑 2", "内核与流水线", "冻结参数集、黄金资料与四场回归\n独立模型服务 + 真实 HTTP\n异步预报、失败重试与发布状态", False, "v2.0"),
        (1350, "里程碑 3", "质量加固", "调度游标、受控删除、排队初态校正\n备份恢复、通知 outbox、监控与审计\n质量门禁与部署定义补齐", True, "v2.2 / v2.3"),
        (1850, "里程碑 4", "交付与课程复盘", "课程 UC3：只读对比 + 误差分析导出\n契约 0.2.0 与新增 5 项测试\n无头 Edge 回归与本报告 v3.0", False, "v3.0"),
    ]
    for x, ms, name, desc, above, ver in nodes:
        f.d.ellipse([x - 16, axis_y - 16, x + 16, axis_y + 16], fill=GOLD, outline=BG, width=4)
        bw, bh = 480, 280
        bx = x - bw / 2
        if above:
            by = axis_y - 80 - bh
            f.arrow([(x, axis_y - 18), (x, by + bh)], color=GOLD, width=3)
        else:
            by = axis_y + 80
            f.arrow([(x, axis_y + 18), (x, by)], color=GOLD, width=3)
        f.rect(bx, by, bw, bh, CARD, GOLD if above else TEAL, 3)
        f.text(bx + 24, by + 20, ms, 26, GOLD, bold=True)
        f.text(bx + 24, by + 58, name, 34, DEEP, bold=True)
        f.text(bx + 24, by + 108, desc, 24, INK, max_width=bw - 44, spacing=1.32)
    # version ribbon
    vy = 930
    f.text(60, vy + 8, "版本", 28, MUTED, bold=True)
    labels = ["v1.0 内核验证", "v2.0 业务闭环", "v2.2 质量加固", "v2.3 交付定稿", "v3.0 课程复盘"]
    colors = [PALE_BLUE, PALE_GREEN, PALE_GOLD, PALE_VIOLET, PALE]
    x = 190
    for i, (lab, fill) in enumerate(zip(labels, colors)):
        w, h = 350, 74
        f.rect(x, vy, w, h, fill, GRID, 2, 16)
        f.text(x + w / 2, vy + 17, lab, 29, DEEP, bold=True, anchor="ma", align="center")
        if i < len(labels) - 1:
            f.arrow([(x + w + 6, vy + h / 2), (x + w + 54, vy + h / 2)], color=MUTED, width=3)
        x += w + 62
    f.footer_bar("事实口径：版本演进与里程碑内容来自仓库交付记录和现行文档；本图不含具体日历日期。")
    return f.save("fig3-1-timeline-v3.png")


# --------------------------------------------------------------------------- #
# Figure 4-1  use cases
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# Figure 4-2  DFD-0
# --------------------------------------------------------------------------- #
def fig42() -> Path:
    f = Fig(2200, 1320, "图 4-2 数据流图（DFD-0，顶层 / 环境图）",
            "系统边界内只有业务应用与独立模型服务两个运行单元；外部通知渠道是本地 JSONL 与可选 webhook。")
    px, py, pw, ph = 760, 520, 680, 250
    f.rect(px, py, pw, ph, PALE, TEAL, 5, 30)
    f.text(px + pw / 2, py + 54, "0", 40, TEAL, bold=True, anchor="ma", align="center")
    f.text(px + pw / 2, py + 104, "青河流域洪水预报系统（二期）", 34, DEEP, bold=True, anchor="ma", align="center")
    f.text(px + pw / 2, py + 158, "资料 / 方案 / 预报 / 产品 / 复盘\n监控 / 审计 / 通知", 27, MUTED, anchor="ma", align="center",
           spacing=1.38)
    left = [
        ("预报员 forecaster", 250, ["起报/回放请求、对比请求", "预报结果、对比与 CSV 导出"]),
        ("值班长 chief", 520, ["复核/退回/签发/更正、初态校正", "待复核预报、产品与通知状态"]),
        ("管理员 admin", 790, ["方案/调度/删除、审计与监控查询", "方案状态、游标、审计与日监控"]),
        ("巡检员 inspector", 1060, ["告警确认、告警/监控查询", "质控告警、批次与日监控"]),
    ]
    for label, cy, flows in left:
        f.rect(60, cy - 70, 380, 140, CARD, DEEP, 3, 22)
        f.text(250, cy - 36, label, 29, DEEP, bold=True, anchor="ma", align="center")
        # two arrows: actor -> system above, system -> actor below
        f.arrow([(445, cy - 28), (px - 8, cy - 20)], color=BLUE, width=4)
        f.arrow([(px - 8, cy + 28), (445, cy + 30)], color=TEAL, width=4)
        f.text(460 + (px - 460) / 2, cy - 62, flows[0], 23, BLUE, anchor="ma", align="center", max_width=px - 470)
        f.text(460 + (px - 460) / 2, cy + 44, flows[1], 23, TEAL, anchor="ma", align="center", max_width=px - 470)
    # right side
    f.rect(1750, 390, 390, 170, CARD, GOLD, 3, 22)
    f.text(1945, 415, "独立模型服务", 31, DEEP, bold=True, anchor="ma", align="center")
    f.text(1945, 462, "xaj 内核 :8001\n独立作业库 model_jobs", 25, MUTED, anchor="ma", align="center", spacing=1.35)
    f.arrow([(1445, 480), (1742, 460)], color=GOLD, width=4)
    f.text(1595, 423, "模型请求（内部令牌）", 23, GOLD, anchor="ma", align="center")
    f.arrow([(1742, 535), (1445, 580)], color=GOLD, width=4)
    f.text(1595, 592, "结果 / 脱敏错误", 23, GOLD, anchor="ma", align="center")
    f.rect(1750, 800, 390, 190, CARD, VIOLET, 3, 22)
    f.text(1945, 824, "通知渠道", 31, DEEP, bold=True, anchor="ma", align="center")
    f.text(1945, 872, "本地 notifications.jsonl\n可选外部 webhook", 25, MUTED, anchor="ma", align="center", spacing=1.35)
    f.arrow([(1445, 860), (1742, 885)], color=VIOLET, width=4)
    f.text(1595, 818, "业务事件通知（outbox）", 23, VIOLET, anchor="ma", align="center")
    f.arrow([(1742, 935), (1445, 960)], color=MUTED, width=2, dashed=True, head=False)
    f.text(1595, 968, "投递状态（健康检查读取）", 22, MUTED, anchor="ma", align="center")
    # bottom facts
    f.rect(500, 1080, 1200, 130, PALE_GOLD, GOLD, 2, 20)
    f.text(1100, 1096, "边界事实", 27, GOLD, bold=True, anchor="ma", align="center")
    f.text(1100, 1136, "无消息队列、无微服务网关、无第三方推送网关、无真实遥测接入；模型服务只接受内部令牌、版本引用、输入数组与初态。",
           24, INK, anchor="ma", align="center", max_width=1140)
    f.footer_bar("数据流仅画主要业务流；完整字段、错误码与权限见第 4 章 FR 表与第 5 章机制图。")
    return f.save("fig4-2-dfd0-context-v3.png")


# --------------------------------------------------------------------------- #
# Figure 4-3  DFD-1
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# Figure 5-1  architecture
# --------------------------------------------------------------------------- #
def fig51() -> Path:
    f = Fig(2200, 1500, "图 5-1 五层逻辑架构（模块化单体 + 独立模型服务）",
            "箭头表示允许的调用方向；上层只能调用下层，模型服务边界之外不共享数据库连接。")
    layers = [
        ("L1", "展示层", BLUE, PALE_BLUE, "浏览器原生 HTML / CSS / JavaScript / SVG",
         "四角色工作台：登录 · 概览 · 场次 · 方案 · 起报/回放 · 预报详情 · 对比与导出 · 产品 · 告警 · 监控 · 审计",
         "只做渲染与交互；不直连数据库、不计算指标、不自判签发权限"),
        ("L2", "应用层", TEAL, PALE, "FastAPI 路由 · Pydantic 契约 · 会话与 RBAC · 幂等键 · request_id",
         "统一鉴权、白名单校验、依赖装配与异常映射（401/403/404/409/422）",
         "认证/会话与基础引用查询直接 SQL；不实现数值步骤、不绕过服务规则"),
        ("L3", "服务层", VIOLET, PALE_VIOLET, "Forecast · Product · Scheme · Qc · Audit · Monitoring · Notification · Scheduler Services",
         "状态机、快照/版本绑定、幂等、同事务审计、调度游标、只读对比与误差分析",
         "不依赖 HTTP 框架；业务可被测试直接驱动"),
        ("L4", "数据层", GOLD, PALE_GOLD, "SQLite WAL · foreign_keys · CHECK · 不可变触发器 · 显式 SQL 事务",
         "23 张应用表、23 个不可变触发器；快照/产品/审计只追加，方案与告警按命令迁移",
         "审计链哈希校验；不决定“谁可以签发”"),
        ("L5", "接入层", DEEP, "#E9EFF1", "CSV 导入/收件箱 · 时钟/ID · JSONL 日志 · 进程内 worker · ModelEnginePort",
         "ModelEnginePort → 受控 HTTP → 模型服务 :8001 / xaj 内核；通知本地 JSONL + 可选 webhook",
         "只读 Git 参数集 YAML；超时、有界重试、输入指纹；失败显式上报"),
    ]
    y = 160
    h = 225
    gap = 40
    for i, (code, name, color, fill, tech, body, rule) in enumerate(layers):
        f.rect(70, y, 2060, h, fill, color, 4, 26)
        f.rect(92, y + 26, 200, h - 52, color, color, 2, 18)
        f.text(192, y + 62, code, 46, "#FFFFFF", bold=True, anchor="ma", align="center")
        f.text(192, y + 126, name, 34, "#FFFFFF", bold=True, anchor="ma", align="center")
        f.text(330, y + 26, tech, 30, color, bold=True, max_width=1760)
        f.text(330, y + 78, body, 28, INK, max_width=1760, spacing=1.35)
        f.text(330, y + 158, rule, 25, MUTED, max_width=1760, spacing=1.30)
        if i < len(layers) - 1:
            f.arrow([(1100, y + h + 2), (1100, y + h + gap - 4)], color=color, width=4)
            f.text(1130, y + h + 3, ["HTTPS / 同源 JSON", "已鉴权用例调用", "显式 SQL / BEGIN IMMEDIATE", "持久化 / 外部 I/O"][i],
                   23, MUTED)
        y += h + gap
    f.rect(70, 1430, 2060, 0, BG, BG, 0)
    f.footer_bar("事实边界：参数集与模型版本在启动时只读登记；无消息队列、无微服务网关、无运行期模型/参数注册；App 与模型不共享数据库连接。")
    return f.save("fig5-1-architecture-v3.png")


# --------------------------------------------------------------------------- #
# Figure 5-2  deployment
# --------------------------------------------------------------------------- #
def fig52() -> Path:
    f = Fig(2200, 1350, "图 5-2 部署与信任边界（单机 Docker Compose / 本机双进程两种形态）",
            "应用与模型各自持有 SQLite 文件；浏览器只访问应用，模型端口只在内部网络或回环暴露。")
    # browser
    f.rect(70, 240, 300, 170, CARD, DEEP, 3, 22)
    f.text(220, 272, "浏览器", 34, DEEP, bold=True, anchor="ma", align="center")
    f.text(220, 325, "同源静态页面\n与 JSON API", 25, MUTED, anchor="ma", align="center", spacing=1.32)
    # compose boundary
    f.rect(520, 170, 1600, 870, "#F2F6F7", MUTED, 3, 26)
    f.text(560, 186, "单机部署边界（compose 网络 / 本机回环）", 28, MUTED, bold=True)
    # app container
    f.rect(580, 270, 690, 670, PALE, TEAL, 4, 24)
    f.text(610, 292, "应用容器 / 进程", 32, TEAL, bold=True)
    f.text(610, 340, "uvicorn  qinghe.api:app  :8000", 26, INK, mono=True)
    items = [
        "FastAPI 路由 + 静态工作台 /ui/",
        "ForecastWorker（默认启用，环境变量可关）",
        "OperationsWorker（收件箱 / 告警 / 通知）",
        "ScheduleWorker（到期槽位 / 游标推进）",
        "SQLite 应用库（WAL）",
        "notifications.jsonl / inbox / logs",
    ]
    yy = 400
    for it in items:
        f.d.ellipse([612, yy + 12, 628, yy + 28], fill=TEAL)
        f.text(644, yy, it, 25, INK, max_width=600)
        yy += 54
    f.rect(610, 700, 630, 215, CARD, TEAL, 2, 16)
    f.text(632, 714, "应用数据卷（命名卷 / 本机目录）", 25, TEAL, bold=True)
    f.text(632, 758, "var/qinghe-app.sqlite3（库 + WAL）", 24, INK, mono=True)
    f.text(632, 796, "var/notifications.jsonl", 24, INK, mono=True)
    f.text(632, 834, "var/inbox/  var/logs/", 24, INK, mono=True)
    f.text(632, 876, "另可挂载只读配置：configs/params、configs/qc", 23, MUTED)
    # model container
    f.rect(1390, 360, 700, 480, PALE_GOLD, GOLD, 4, 24)
    f.text(1420, 384, "模型服务容器 / 独立进程", 32, GOLD, bold=True)
    f.text(1420, 434, "uvicorn  qinghe.model_service:app  :8001", 25, INK, mono=True)
    m_items = [
        "xaj 1.0.0 数值内核（不导入业务库）",
        "POST /api/v1/models/xaj/run",
        "GET /api/v1/models/xaj/jobs/{job_id}",
        "共享内部令牌 QINGHE_INTERNAL_TOKEN",
        "模型作业库 model_jobs（独立 SQLite）",
        "超时 / 幂等 / 失败隔离",
    ]
    yy = 490
    for it in m_items:
        f.d.ellipse([1422, yy + 12, 1438, yy + 28], fill=GOLD)
        f.text(1454, yy, it, 25, INK, max_width=610)
        yy += 52
    f.rect(1420, 756, 640, 66, CARD, GOLD, 2, 14)
    f.text(1440, 772, "模型数据卷：var/qinghe-model.sqlite3（model_jobs）", 23, INK, mono=True)
    # arrows
    f.arrow([(372, 320), (570, 330)], color=BLUE, width=5)
    f.text(400, 274, "HTTPS / 同源", 24, BLUE)
    f.arrow([(1272, 430), (1384, 430)], color=GOLD, width=5)
    f.text(1278, 394, "HTTP + 内部令牌", 24, GOLD)
    f.arrow([(1384, 500), (1272, 500)], color=MUTED, width=4)
    f.text(1278, 512, "结果 / 错误", 23, MUTED)
    # external
    f.rect(1390, 940, 700, 80, CARD, VIOLET, 3, 18)
    f.text(1420, 958, "可选外部 webhook（配置时投递）", 26, VIOLET, bold=True)
    f.arrow([(1010, 940), (1010, 1022), (1384, 1022), (1384, 990)], color=VIOLET, width=3, dashed=True)
    f.text(1130, 1034, "outbox 投递", 23, VIOLET)
    f.rect(70, 1035, 300, 0, BG, BG, 0)
    # ports / health note
    f.rect(70, 1090, 2010, 130, PALE, TEAL, 2, 20)
    f.text(100, 1104, "健康检查与暴露", 27, TEAL, bold=True)
    f.text(100, 1146, "GET /health：区分应用、数据库、参数注册表、模型服务与通知通道；模型服务 /health 仅内部调用。Compose 默认 HTTP 端口绑定 127.0.0.1，模型端口不对外发布。",
           25, INK, max_width=1940)
    f.footer_bar("事实边界：单机 SQLite + 进程内 worker，无多实例锁、消息队列、反向代理或第三方网关；compose 不是高可用部署。")
    return f.save("fig5-2-deployment-v3.png")


# --------------------------------------------------------------------------- #
# Figure 5-3  ER (reuse docs diagram)
# --------------------------------------------------------------------------- #
def fig53() -> Path:
    src = ROOT / "docs" / "diagrams" / "er.png"
    dst = ASSETS / "fig5-3-er-v3.png"
    shutil.copyfile(src, dst)
    return dst


# --------------------------------------------------------------------------- #
# Figure 5-4  state machines
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# Figure 5-5  schedule cursor + outbox
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# sequence helper
# --------------------------------------------------------------------------- #
def sequence(title, subtitle, participants, messages, footer, name, *, height=1450):
    """participants: [(name, color)]; messages: [(from_idx, to_idx, label, style)].
    style: 'req' solid, 'ret' dashed, 'self' self-call."""
    f = Fig(2300, height, title, subtitle, footer=footer)
    n = len(participants)
    left, right = 220, 2080
    xs = [left + i * (right - left) / (n - 1) for i in range(n)]
    top = 190
    for x, (pname, color) in zip(xs, participants):
        f.rect(x - 190, top, 380, 76, color, color, 2, 18)
        f.text(x, top + 20, pname, 27, "#FFFFFF", bold=True, anchor="ma", align="center")
        f.d.line([(x, top + 76), (x, height - 130)], fill=GRID, width=3)
    y = top + 125
    for i, (a, b, label, style) in enumerate(messages):
        step = 82 if "\n" not in label else 108
        if style == "self":
            x = xs[a]
            f.d.line([(x, y - 12), (x + 90, y - 12), (x + 90, y + 30), (x, y + 30)], fill=TEAL, width=4)
            f._head((x, y + 30), (x + 30, y + 30), TEAL, 16)
            f.text(x + 108, y - 28, label, 24, INK, max_width=700)
        else:
            x1, x2 = xs[a], xs[b]
            color = BLUE if style == "req" else MUTED
            f.arrow([(x1, y + 10), (x2, y + 10)], color=color, width=4, dashed=(style == "ret"))
            mid = (x1 + x2) / 2
            f.text(mid, y - 32, label, 24, INK, anchor="ma", align="center",
                   max_width=max(300, abs(x2 - x1) - 40), spacing=1.26)
        y += step
    f.footer_bar(footer)
    return f.save(name)


def fig56() -> Path:
    participants = [("预报员 / 浏览器", DEEP), ("API (FastAPI)", TEAL), ("应用库 SQLite", GOLD), ("ForecastWorker", BLUE), ("模型服务 :8001", VIOLET)]
    msgs = [
        (0, 1, "POST /api/v1/forecasts（方案/场次或输入窗、Idempotency-Key）", "req"),
        (1, 1, "认证 + 角色 forecaster + 校验活动方案/输入/版本", "self"),
        (1, 2, "事务：快照冻结、INSERT forecast(queued)、幂等键、审计", "req"),
        (1, 0, "202 Accepted {forecast_id, task_status=queued}", "ret"),
        (0, 0, "工作台轮询 GET /api/v1/forecasts/{id}（每 1s，直到终态）", "self"),
        (3, 2, "claim_next_forecast：queued → running，持久 attempt_count", "req"),
        (3, 4, "POST /api/v1/models/xaj/run（内部令牌、版本引用、输入数组、state0）", "req"),
        (4, 3, "202 job_id；轮询 GET /api/v1/models/xaj/jobs/{job_id}", "ret"),
        (4, 3, "完成：逐时段过程线、指标、state_end；或脱敏错误", "ret"),
        (3, 2, "成功：写 points/metrics/末态，succeeded；失败：有界重试或 failed", "req"),
        (0, 1, "GET 详情/过程线/指标；可选“导出 CSV”“导出误差分析 CSV”（只读）", "req"),
        (1, 0, "200 JSON / CSV（误差分析带 metric 汇总段）", "ret"),
    ]
    return sequence("图 5-6 UC1（制作洪水预报）与 UC3 导出相关时序",
                    "先持久化、后异步执行；受理只创建 queued 任务，模型调用在 worker 中进行；同键同载荷至多一个任务。",
                    participants, msgs,
                    "依据：api.py、forecasting.py、forecast_worker.py、model_service.py；实测 40 时段单场 UI 耗时约 126–139 ms（本机回环）。",
                    "fig5-6-sequence-uc1-v3.png", height=1520)


def fig57() -> Path:
    participants = [("值班长 / 浏览器", DEEP), ("API (FastAPI)", TEAL), ("产品/审计/通知事务", GOLD), ("notifications outbox", VIOLET), ("OperationsWorker", BLUE)]
    msgs = [
        (0, 1, "POST /forecasts/{id}/return 或 /issue（opinion；更正另带 supersedes_product_id）", "req"),
        (1, 1, "角色 chief + 幂等键 + 预报 succeeded + publish 状态校验", "self"),
        (1, 1, "更正：目标存在、已签发、同流域、不同预报、且为链尾", "self"),
        (1, 2, "事务：draft→issued；products 追加 content_sha256；审计；通知入箱", "req"),
        (2, 0, "201/200 产品 JSON（首次签发重放返回首次产品）", "ret"),
        (2, 3, "同事务写 notifications(pending)（事件唯一）", "req"),
        (4, 3, "轮询 / dispatch_notifications", "self"),
        (4, 4, "本地 JSONL 投递；如配置 webhook 则再投一次", "self"),
        (4, 1, "更新通知 delivered/failed、重试时间与渠道状态", "req"),
        (0, 1, "GET /products/{product_id} 或 GET /forecasts/{id}/product（只读）", "req"),
        (1, 0, "200 冻结产品：product_id、content_sha256、supersedes_product_id", "ret"),
    ]
    return sequence("图 5-7 UC2（签发预报产品）与更正链时序",
                    "未签发不可查询产品；更正基于另一份新的成功草稿并指向当前链尾；原预报、原产品与既有审计不变。",
                    participants, msgs,
                    "依据：products.py、notifications.py、api.py；不提供产品撤回/作废接口。",
                    "fig5-7-sequence-uc2-v3.png", height=1400)


def fig58() -> Path:
    participants = [("预报员 / 浏览器", DEEP), ("API (FastAPI)", TEAL), ("forecasting 只读查询", GOLD), ("SQLite 只读", VIOLET)]
    msgs = [
        (0, 1, "POST /forecasts/{id}/replay（仅 forecaster，新幂等键）", "req"),
        (1, 2, "基于原冻结快照与版本创建新快照 + 新 queued 预报", "req"),
        (2, 3, "INSERT 新记录/审计；不改原预报、原产品", "req"),
        (1, 0, "202 Accepted（新 forecast_id）；轮询至 succeeded", "ret"),
        (0, 1, "GET /forecasts/{base}/compare?other_forecast_id={other}", "req"),
        (1, 2, "校验两条 succeeded、时段网格一致、观测基线一致；other−base", "req"),
        (2, 3, "只读 SELECT（不写库、不建任务、不追加审计）", "req"),
        (1, 0, "200 ForecastComparison：base/other/points/deltas（6 位小数）", "ret"),
        (0, 1, "GET /forecasts/{id}/export 或 /error-analysis", "req"),
        (1, 2, "成功预报 → 逐时段 CSV 或误差分析 CSV（BOM/CRLF/RFC 4180）", "req"),
        (1, 0, "200 text/csv（误差 = 模拟 − 实测；缺测留空）", "ret"),
    ]
    return sequence("图 5-8 UC3（历史场次复盘）：回放、只读对比与误差分析导出",
                    "课程 UC3 口径：历史场次重算 / 两条成功预报对比 / 导出误差分析；只读路径四角色一致。",
                    participants, msgs,
                    "依据：api.py、forecasting.py、tests/test_uc3_review.py；无头 Edge checks=23 screenshots=1；四场回归为归档结果。",
                    "fig5-8-sequence-uc3-v3.png", height=1420)


# --------------------------------------------------------------------------- #
# Screenshot composites
# --------------------------------------------------------------------------- #
def _load(path: Path) -> Image.Image:
    return Image.open(path).convert("RGB")


def _header_image(width: int, height: int, title: str, subtitle: str = "") -> Image.Image:
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.text((40, 26), title, font=_font(44, True), fill=DEEP)
    if subtitle:
        d.text((42, 88), subtitle, font=_font(26), fill=MUTED)
    d.line([(40, height - 16), (width - 40, height - 16)], fill=GRID, width=2)
    return img


def _fit_paste(canvas: Image.Image, src: Image.Image, box, *, border=True):
    x, y, w, h = box
    scale = min(w / src.width, h / src.height)
    newsize = (int(src.width * scale), int(src.height * scale))
    resized = src.resize(newsize, Image.LANCZOS)
    px, py = int(x + (w - newsize[0]) / 2), int(y + (h - newsize[1]) / 2)
    if border:
        ImageDraw.Draw(canvas).rectangle([px - 2, py - 2, px + newsize[0] + 2, py + newsize[1] + 2], outline=GRID, width=2)
    canvas.paste(resized, (px, py))


def fig61() -> Path:
    # Four real role sidebars: crop brand/menu top and the bottom role identity area.
    shots = [
        ("预报员 forecaster", "regression-ui/ui-forecast-detail.png"),
        ("值班长 chief", "regression-ui/ui-product-issued.png"),
        ("管理员 admin", "regression-ui/ui-schemes.png"),
        ("巡检员 inspector", "regression-ui/ui-alerts-acknowledged.png"),
    ]
    panel_w, top_h, bottom_h = 464, 380, 330
    header = 150
    gap = 36
    width = 40 * 2 + panel_w * 4 + gap * 3
    height = header + top_h + bottom_h + 140
    canvas = Image.new("RGB", (width, height), BG)
    head = _header_image(width, header, "四类角色登录后的工作台身份标识（真实截图裁剪拼接）",
                         "每列上：截图顶部品牌与角色工作台菜单；每列下：左下角登录角色标识。来源：2026-12-29 无头 Edge 回归截图。")
    canvas.paste(head, (0, 0))
    d = ImageDraw.Draw(canvas)
    for i, (label, rel) in enumerate(shots):
        x = 40 + i * (panel_w + gap)
        img = _load(EVIDENCE / rel)
        top = img.crop((0, 0, 232, 190))
        bottom = img.crop((0, 925, 232, 1090))
        top = top.resize((panel_w, top_h), Image.LANCZOS)
        bottom = bottom.resize((panel_w, bottom_h), Image.LANCZOS)
        d.text((x, header + 12), label, font=_font(31, True), fill=TEAL)
        canvas.paste(top, (x, header + 62))
        canvas.paste(bottom, (x, header + 62 + top_h + 18))
        d.rectangle([x, header + 62, x + panel_w, header + 62 + top_h], outline=GRID, width=2)
        d.rectangle([x, header + 62 + top_h + 18, x + panel_w, header + 62 + top_h + 18 + bottom_h], outline=GRID, width=2)
    d.text((40, height - 66), "注：登录表单本身未单独截图；本组图来自登录后的真实工作台截图，角色标识与可用菜单均可在原图中复核。", font=_font(25), fill=MUTED)
    out = ASSETS / "fig6-1-role-workbench-v3.png"
    canvas.save(out, "PNG", optimize=True)
    return out


def _copy(name: str, outname: str) -> Path:
    src = EVIDENCE / name
    dst = ASSETS / outname
    shutil.copyfile(src, dst)
    return dst


def fig66() -> Path:
    """Export entry (real crop) + real error-analysis CSV rows with metrics."""
    shot = _load(EVIDENCE / "regression-ui/ui-forecast-detail-top.png")
    crop = shot.crop((980, 66, 1395, 136)).resize((1245, 210), Image.LANCZOS)
    # Read the actual downloaded CSV
    raw = CSV_PATH.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    point_part, metric_part = raw.split("\n\n", 1)
    point_lines = [ln for ln in point_part.split("\n") if ln.strip()]
    rows = [ln.split(",") for ln in point_lines[:6]]
    metrics = [ln.split(",", 1) for ln in metric_part.split("\n") if ln.strip()]
    W, H = 1660, 1430
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    d.text((40, 26), "导出入口与真实误差分析 CSV 摘录", font=_font(44, True), fill=DEEP)
    d.text((42, 90), "上：预报详情动作区裁剪（ui-forecast-detail-top.png）；下：本次无头 Edge 下载文件的前 5 个时段与指标段（原样摘录，未改写数值）。", font=_font(23), fill=MUTED)
    d.line([(40, 132), (W - 40, 132)], fill=GRID, width=2)
    canvas.paste(crop, (40, 154))
    d.text((40, 382), "下载文件：forecast-fc_fec613d7fe2642b7-error-analysis.csv（3644 B，UTF-8 BOM，CRLF；40 个时段行 + 10 项指标 + na_reason）", font=_font(24, True), fill=TEAL)
    # table
    x0, y0 = 40, 430
    headers = ["period_index", "timestamp", "observed_q", "sim_q", "error_q", "abs_error", "rel_err_%"]
    widths = [150, 390, 180, 180, 180, 180, 160]
    row_h = 52
    # header
    x = x0
    for hname, w in zip(headers, widths):
        d.rectangle([x, y0, x + w, y0 + row_h], fill=TEAL)
        d.text((x + 10, y0 + 12), hname, font=_font(23, True), fill="#FFFFFF")
        x += w
    font_row = _font(22)
    for ri, row in enumerate(rows[1:6]):
        y = y0 + row_h * (ri + 1)
        x = x0
        for val, w in zip(row, widths):
            d.rectangle([x, y, x + w, y + row_h], fill=CARD if ri % 2 == 0 else PALE, outline=GRID, width=1)
            d.text((x + 8, y + 12), val, font=font_row, fill=INK)
            x += w
    # metrics table
    my = y0 + row_h * 6 + 24
    d.text((40, my), "指标汇总段（metric,value）：", font=_font(26, True), fill=DEEP)
    my += 44

    for ci, (mx, w) in enumerate([(40, 580), (620, 580)]):
        pass
    metric_items = metrics[:12]
    for i, (k, v) in enumerate(metric_items):
        col = i // 6
        rowi = i % 6
        bx = 40 + col * 800
        by = my + rowi * 50
        d.rectangle([bx, by, bx + 350, by + 44], fill=PALE, outline=GRID, width=1)
        d.rectangle([bx + 350, by, bx + 760, by + 44], fill=CARD, outline=GRID, width=1)
        d.text((bx + 12, by + 9), k, font=_font(22, True), fill=DEEP)
        d.text((bx + 362, by + 9), v, font=_font(22), fill=INK)
    note_y = my + 6 * 50 + 18
    d.text((40, note_y), "口径：error_q = sim_q − observed_q，保留 6 位；表头/指标值与证据 JSON 中 checks 逐项一致。导出为只读，不产生新预报。", font=_font(23), fill=MUTED)
    out = ASSETS / "fig6-6-export-and-csv-v3.png"
    canvas.save(out, "PNG", optimize=True)
    return out


def fig67() -> Path:
    a = _load(EVIDENCE / "regression-ui/ui-product-issued.png").crop((0, 0, 1440, 400))
    b = _load(EVIDENCE / "regression-ui/ui-product-corrected.png").crop((0, 0, 1440, 400))
    W, H = 1500, 900
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    d.text((30, 20), "产品首次签发与更正签发（两幅真实截图的关键区域）", font=_font(40, True), fill=DEEP)
    d.text((32, 78), "从 UI 可核对：immutable 标签、content_sha256、签发意见、被更正的前序产品 ID（更正截图）。", font=_font(23), fill=MUTED)
    d.line([(30, 112), (W - 30, 112)], fill=GRID, width=2)
    d.text((30, 128), "① 首次签发（ui-product-issued.png）：产品 prd_b723… / 预报 fc_24ea…，被更正前序为空（—）", font=_font(25, True), fill=GREEN)
    _fit_paste(canvas, a, (30, 166, W - 60, 320))
    d.text((30, 508), "② 更正签发（ui-product-corrected.png）：产品 prd_ade162…，supersedes prd_b723…，意见说明更正原因", font=_font(25, True), fill=GOLD)
    _fit_paste(canvas, b, (30, 546, W - 60, 320))
    out = ASSETS / "fig6-7-products-v3.png"
    canvas.save(out, "PNG", optimize=True)
    return out


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
FIGURES = {
    "fig3-1-timeline-v3.png": fig31,
    "fig4-1-use-cases-v3.png": lambda: fig41(),
    "fig4-2-dfd0-context-v3.png": fig42,
    "fig4-3-dfd1-v3.png": lambda: fig43(),
    "fig5-1-architecture-v3.png": fig51,
    "fig5-2-deployment-v3.png": fig52,
    "fig5-3-er-v3.png": fig53,
    "fig5-4-state-machines-v3.png": lambda: fig54(),
    "fig5-5-schedule-outbox-v3.png": lambda: fig55(),
    "fig5-6-sequence-uc1-v3.png": fig56,
    "fig5-7-sequence-uc2-v3.png": fig57,
    "fig5-8-sequence-uc3-v3.png": fig58,
    "fig6-1-role-workbench-v3.png": fig61,
    "fig6-2-schemes-v3.png": lambda: _copy("regression-ui/ui-schemes.png", "fig6-2-schemes-v3.png"),
    "fig6-3-forecast-list-v3.png": lambda: _copy("regression-ui/ui-replay-draft.png", "fig6-3-forecast-list-v3.png"),
    "fig6-4-forecast-detail-v3.png": lambda: _copy("regression-ui/ui-forecast-detail.png", "fig6-4-forecast-detail-v3.png"),
    "fig6-5-compare-v3.png": lambda: _copy("ui-forecast-compare.png", "fig6-5-compare-v3.png"),
    "fig6-6-export-and-csv-v3.png": fig66,
    "fig6-7-products-v3.png": fig67,
    "fig6-8-alerts-v3.png": lambda: _copy("regression-ui/ui-alerts-acknowledged.png", "fig6-8-alerts-v3.png"),
    "fig6-9-monitoring-v3.png": lambda: _copy("regression-ui/ui-monitoring.png", "fig6-9-monitoring-v3.png"),
    "fig6-10-audit-v3.png": lambda: _copy("regression-ui/ui-audit.png", "fig6-10-audit-v3.png"),
}


def fig41() -> Path:
    f = Fig(2200, 1500, "青河流域洪水预报系统（二期）· 用例视图（课件 UC1–UC5 原义）",
            "UC 只表示课件 p11 的五项用例；E-xx 为项目扩展，O1–O3 按课件原义标注为未实现/裁剪。", footer="")
    f.rect(470, 170, 1230, 1150, "#F2F9F8", TEAL, 4, 26)
    f.text(1085, 185, "系统边界：青河流域洪水预报系统（二期）", 31, TEAL, bold=True, anchor="ma", align="center")
    f.actor(170, 320, "预报员", "forecaster")
    f.actor(170, 600, "值班长", "chief")
    f.actor(170, 870, "管理员", "admin")
    f.actor(170, 1120, "巡检员", "inspector", color=GOLD)
    ucs = [
        (300, "UC1 制作洪水预报"),
        (480, "UC2 签发预报产品"),
        (660, "UC3 历史场次复盘"),
        (840, "UC4 管理模型与参数"),
        (1020, "UC5 数据质量巡检\n（系统自动）"),
    ]
    for cy, label in ucs:
        f.rect(570, cy - 50, 400, 100, CARD, TEAL, 3, 50)
        if "\n" in label:
            f.text(770, cy - 46, label, 26, DEEP, bold=True, anchor="ma", align="center", spacing=1.18)
        else:
            f.text(770, cy - 19, label, 30, DEEP, bold=True, anchor="ma", align="center")
    # role -> use-case connections, bus-style so that the lines never cross
    f.d.line([(230, 260), (540, 260), (540, 660)], fill=BLUE, width=4)
    f.arrow([(540, 300), (568, 300)], color=BLUE, width=4)
    f.arrow([(540, 660), (568, 660)], color=BLUE, width=4)
    f.d.line([(230, 540), (500, 540), (500, 480)], fill=BLUE, width=4)
    f.arrow([(500, 480), (568, 480)], color=BLUE, width=4)
    f.d.line([(230, 810), (500, 810), (500, 840)], fill=BLUE, width=4)
    f.arrow([(500, 840), (568, 840)], color=BLUE, width=4)
    f.d.line([(230, 1060), (530, 1060), (530, 1020)], fill=GOLD, width=4)
    f.arrow([(530, 1020), (568, 1020)], color=GOLD, width=4)
    # project extensions (no actor lines to keep the view readable)
    f.text(1435, 244, "项目扩展 E-01–E-04", 29, GOLD, bold=True, anchor="ma", align="center")
    ext = [
        (345, "E-01 自动调度与游标\n/ 排队期初态校正"),
        (525, "E-02 监控、健康检查\n审计与通知"),
        (705, "E-03 受控删除\n未使用方案"),
        (885, "E-04 认证会话与\n四角色最小权限"),
    ]
    for cy, label in ext:
        f.rect(1220, cy - 65, 430, 130, PALE_GOLD, GOLD, 3, 26)
        f.text(1435, cy - 43, label, 26, DEEP, bold=True, anchor="ma", align="center", spacing=1.24)
    f.rect(620, 1090, 1040, 145, PALE_BLUE, BLUE, 3, 24)
    f.text(1140, 1102, "O4 Web 界面（基础工作台）—— 四类角色共用的操作入口（已交付）", 28, DEEP, bold=True,
           anchor="ma", align="center")
    f.text(1140, 1146, "登录后按角色显示可用操作；提示与按钮不等于权限，所有写命令由服务端再次鉴权。", 23, MUTED,
           anchor="ma", align="center", max_width=980)
    f.text(1140, 1182, "前端只经同源 HTTP 访问，不直连数据库或模型服务。", 23, MUTED, anchor="ma", align="center")
    f.rect(1750, 250, 410, 720, "#F4F5F6", "#9AA8AE", 3, 24)
    f.text(1955, 268, "课件选做：裁剪对照", 29, DEEP, bold=True, anchor="ma", align="center")
    for i, (code, name, why) in enumerate([
        ("O1", "实时校正", "未实现\n无滚动实测校正"),
        ("O2", "预警推送\n超警自动判别 + 消息通知", "仅业务事件消息通知已实现\n超警自动判别未实现"),
        ("O3", "集合预报", "未实现\n仅单一确定性运行"),
    ]):
        yy = 325 + i * 172
        f.rect(1774, yy, 362, 152, CARD, "#9AA8AE", 2, 18)
        f.text(1794, yy + 12, f"{code}  {name}", 25, MUTED, bold=True, max_width=326, spacing=1.25)
        f.text(1794, yy + 88, why, 22, RED if "未实现" in why else GOLD, max_width=326, spacing=1.28)
    f.text(1955, 842,
           "说明：E-01 排队初态校正为人工发起，\n不等同于 O1 的实时滚动校正；\nO2 业务事件通知不等同于超警预警。",
           21, MUTED, anchor="ma", align="center", max_width=380, spacing=1.35)
    f.footer_bar("依据：docs/SRS.md 第 2、7 章；角色固定为 admin / forecaster / chief / inspector。")
    return f.save("fig4-1-use-cases-v3.png")


def fig43() -> Path:
    f = Fig(2480, 1600, "图 4-3 一层数据流图（DFD-1）：八个处理过程与局部数据存储",
            "P1–P8 为本报告阅读编号，与 FR 域对应；为保持可读性只画主要业务流，每个过程下方给出其直接写入的存储。",
            footer="外部实体与系统边界见 DFD-0；角色在过程框上方标注，不再重复人形。数据流箭头指向数据去向。")
    cols = [60, 860, 1660]
    w = 740
    rows = [190, 600, 1010]
    cells = [
        (0, 0, "P1 资料接入与质控", "导入批次 / 收件箱轮询；逐行校验\n有效观测入库，异常保留隔离箱并写告警",
         "巡检员 inspector", "D1", "批次 / 观测\n质控告警", BLUE),
        (0, 1, "P2 模型参数只读登记与方案治理", "启动登记只读 YAML、冻结模型版本；\n方案创建 / 修订 / 激活 / 停用 / 回滚 / 受控删除",
         "管理员 admin", "D2", "模型版本 / 参数集\n方案修订 / 墓碑", TEAL),
        (0, 2, "P3 起报、回放、调度受理与初态校正", "校验活动方案与输入；冻结快照并入队；\n调度到期建 queued；chief 调整 queued 初态",
         "预报员 / 管理员 / 值班长", "D6", "调度定义 / 游标\n初态校正", GOLD),
        (1, 0, "P4 异步计算、重试与结果冻结", "claim queued→running；内部 HTTP 调模型；\n有界退避重试；保存过程线、指标、state_end",
         "ForecastWorker / 模型服务", "D3", "输入快照 / 预报\n过程线 / 指标 / 末状态", BLUE),
        (1, 1, "P5 复核、退回与签发", "chief 查看草稿与版本；退回或首次签发；\n签发同事务冻结 product JSON + SHA-256",
         "值班长 chief", "D4", "产品 / 签发意见\n审计 / 通知 outbox", TEAL),
        (1, 2, "P6 只读复盘：对比与两类导出", "仅两条 succeeded 且观测基线一致方可对比；\n逐时段 CSV / 误差分析 CSV，不写库不审计",
         "四角色只读", "D3", "只读读取（不写库）\n输入快照 / 预报 / 过程线", VIOLET),
        (2, 0, "P7 产品更正与产品查询", "基于另一新草稿签发更正；线性 supersedes 链；\n产品 JSON 只读，原产品不可改删",
         "值班长 chief / 四角色只读", "D4", "产品 / 更正链\n通知 outbox", GOLD),
        (2, 1, "P8 通知投递、监控与审计", "outbox→本地 JSONL（webhook 可选）；\n日监控 / 健康检查 / 审计链哈希校验",
         "系统 / 管理员 / 巡检员", "D5", "幂等键 / 审计链\n通知 outbox / JSONL", VIOLET),
    ]
    for row, col, title, desc, actor, code, store, color in cells:
        x, y = cols[col], rows[row]
        f.tag(x + 4, y - 42, actor, fill=PALE, outline=color, color=DEEP, size=20)
        f.rect(x, y, w, 150, CARD, color, 3, 22)
        f.text(x + 22, y + 12, title, 28, DEEP, bold=True, max_width=w - 44)
        f.text(x + 22, y + 58, desc, 23, INK, max_width=w - 44, spacing=1.26)
        f.store(x + 20, y + 200, w - 40, 85, code, store, size=25)
    # note cell in the last grid position (not a process)
    nx, ny = cols[2], rows[2]
    f.rect(nx, ny, w, 285, "#F4F5F6", "#9AA8AE", 2, 22)
    f.text(nx + 24, ny + 18, "读图提示（非处理过程）", 27, MUTED, bold=True)
    f.text(nx + 24, ny + 64,
           "• 过程编号为阅读编号，不替代 FR-xx 需求编号。\n"
           "• 每个处理框下方的 D 框是它直接写入的主要存储。\n"
           "• 同事务审计、幂等键与请求日志由各写命令一并完成，\n  本图不逐一画线（见 5.6）。\n"
           "• 通知 outbox 由 P5/P7 同事务写入，P8 异步投递；\n  渠道仅为本地 JSONL 与可选 webhook。",
           23, INK, max_width=w - 48, spacing=1.30)
    # process-to-process flows
    f.arrow([(1602, 250), (1658, 250)], color=TEAL, width=4)
    f.arrow([(1658, 250), (1632, 250), (1632, 545), (430, 545), (430, 598)], color=GOLD, width=4,
            label="queued 预报 + 冻结输入快照（由 ForecastWorker 认领）",
            label_at=(1000, 518), label_size=22)
    f.arrow([(802, 640), (858, 640)], color=BLUE, width=4)
    f.arrow([(858, 700), (830, 700), (830, 985), (430, 985), (430, 1008)], color=GOLD, width=4,
            label="已签发产品 → 更正请求 / 更正产品（新草稿签发）",
            label_at=(1500, 960), label_size=22)
    # notes
    f.rect(60, 1325, 2340, 160, PALE_GOLD, GOLD, 2, 18)
    f.text(96, 1340,
           "1. 所有写命令在同一 SQLite 事务内写 audit_logs / idempotency_keys（D5）；本图不逐一画审计线。\n"
           "2. 只读边界：P6（对比与两类导出）及产品/预报查询只读读取 D3/D4，不写业务表、不建任务、不追加审计。\n"
           "3. 通知边界的准确表述：P5/P7 同事务写 outbox，P8 异步投递；渠道为本地 JSONL 与可选 webhook，不含超警判别或真实网关。\n"
           "4. P1 的质控校验覆盖缺测、负值、时间回退、间隔异常与结构/编码错误；range_violation 仅登记在配置中，运行期未触发。",
           23, INK, max_width=2280, spacing=1.33)
    return f.save("fig4-3-dfd1-v3.png")


def fig54() -> Path:
    f = Fig(2300, 1620, "图 5-4 关键状态机：预报任务、发布与产品、方案与调度",
            "状态取值以 src/qinghe/storage.py 的 CHECK 约束为准；产品在签发时才创建，不存在“产品草稿”状态。")
    # Panel A: forecast task + publish status
    f.rect(60, 160, 2180, 490, CARD, GRID, 3, 22)
    f.text(90, 174, "A. 预报任务 task_status 与发布 publish_status", 30, DEEP, bold=True)
    f.node(140, 280, 220, 100, "queued", fill=PALE_GOLD, outline=GOLD, size=32)
    f.node(520, 280, 220, 100, "running", fill=PALE_BLUE, outline=BLUE, size=32)
    f.node(900, 280, 220, 100, "succeeded", fill=PALE_GREEN, outline=GREEN, size=31)
    f.node(900, 440, 220, 100, "failed", fill=PALE_RED, outline=RED, size=32)
    f.arrow([(362, 330), (518, 330)], color=BLUE, width=4, label="claim", label_at=(440, 302), label_size=24)
    f.arrow([(742, 330), (898, 330)], color=GREEN, width=4, label="结果冻结", label_at=(820, 302), label_size=24)
    f.arrow([(630, 382), (630, 495), (898, 495)], color=RED, width=4,
            label="不可重试 / 重试耗尽", label_at=(760, 464), label_size=22)
    f.arrow([(1120, 480), (1160, 480), (1160, 232), (250, 232), (250, 278)], color=RED, width=3, dashed=True)
    f.text(140, 572, "有界重试：默认总尝试 3 次 = 首次 + 2 次重试；同任务 attempt_count 持久推进。", 23, RED)
    f.text(140, 244, "新任务入队", 22, MUTED)
    f.node(1320, 280, 200, 100, "draft 草稿", fill=PALE, outline=TEAL, size=28)
    f.node(1700, 280, 250, 100, "issued 已签发", fill=PALE_GREEN, outline=GREEN, size=28)
    f.node(1700, 440, 250, 100, "returned 已退回", fill=PALE_GOLD, outline=GOLD, size=27)
    f.arrow([(1522, 330), (1698, 330)], color=GREEN, width=4,
            label="chief 首次签发\n（仅 succeeded）", label_at=(1620, 246), label_size=21)
    f.arrow([(1420, 382), (1420, 490), (1698, 490)], color=GOLD, width=4,
            label="chief 退回 + 意见", label_at=(1578, 514), label_size=22)
    f.text(1980, 282, "签发事务创建产品：\nproduct_id / content_sha256\n审计 PRODUCT_ISSUED", 22, GREEN, spacing=1.30)
    f.text(1980, 442, "不提供撤回 / 作废；\n原产品不可改删", 22, RED, spacing=1.30)
    # Panel B: scheme lifecycle + schedule cursor
    f.rect(60, 670, 2180, 540, CARD, GRID, 3, 22)
    f.text(90, 686, "B. 方案 lifecycle 与调度定义 / 游标", 30, DEEP, bold=True)
    f.text(100, 775, "manual：无调度定义", 24, MUTED)
    f.text(100, 838, "daily / flood_season：\n有调度定义", 24, MUTED, spacing=1.30)
    f.node(500, 770, 220, 100, "draft", fill=PALE, outline=TEAL, size=30)
    f.node(900, 770, 220, 100, "active", fill=PALE_GREEN, outline=GREEN, size=31)
    f.node(1300, 770, 230, 100, "inactive", fill=PALE_GOLD, outline=GOLD, size=30)
    f.node(1720, 770, 360, 100, "墓碑 scheme_deletions", fill=PALE_RED, outline=RED, size=26)
    f.arrow([(722, 820), (898, 820)], color=GREEN, width=4, label="activate", label_at=(810, 790), label_size=23)
    f.arrow([(1122, 790), (1298, 790)], color=GOLD, width=4, label="停用", label_at=(1210, 762), label_size=23)
    f.arrow([(1298, 850), (1122, 850)], color=GREEN, width=4, label="重新激活 / 回滚", label_at=(1210, 874), label_size=22)
    f.arrow([(1532, 820), (1718, 820)], color=RED, width=4,
            label="受控删除（仅 admin）\n非活动 + 未使用", label_at=(1625, 746), label_size=22)
    f.text(90, 924, "每流域至多一个 active；激活/停用/回滚均产生新修订并写审计；回滚以新修订恢复历史定义；删除不物理清除历史。",
           24, INK)
    f.text(90, 984, "调度游标 scheme_schedules.state", 26, DEEP, bold=True)
    f.node(160, 1030, 230, 90, "waiting", fill=PALE_GREEN, outline=GREEN, size=30)
    f.node(600, 1030, 250, 90, "exhausted", fill=PALE_GOLD, outline=GOLD, size=29)
    f.node(1080, 1030, 240, 90, "blocked", fill=PALE_RED, outline=RED, size=30)
    f.arrow([(392, 1075), (598, 1075)], color=GOLD, width=4, label="输入耗尽", label_at=(495, 1044), label_size=22)
    f.arrow([(852, 1075), (1078, 1075)], color=RED, width=4, label="前序终态失败", label_at=(965, 1044), label_size=22)
    f.text(1410, 1008,
           "激活即初始化游标；到期槽位只创建 queued 预报\n（schedule_runs: created / skipped）。\nblocked 时 next_due_at 置空。",
           23, INK, max_width=800, spacing=1.32)
    # Panel C: notification outbox
    f.rect(60, 1230, 2180, 300, CARD, GRID, 3, 22)
    f.text(90, 1244, "C. 通知 outbox notifications.status", 30, DEEP, bold=True)
    f.node(140, 1340, 250, 90, "pending 待投递", fill=PALE, outline=TEAL, size=26)
    f.node(600, 1340, 250, 90, "delivered 已送达", fill=PALE_GREEN, outline=GREEN, size=26)
    f.node(1060, 1340, 230, 90, "failed 投递失败", fill=PALE_RED, outline=RED, size=26)
    f.arrow([(392, 1385), (598, 1385)], color=GREEN, width=4,
            label="本地 JSONL + 已配置 webhook 均成功", label_at=(495, 1310), label_size=21)
    f.arrow([(265, 1432), (265, 1480), (1175, 1480), (1175, 1432)], color=RED, width=3)
    f.text(700, 1446, "本地渠道失败（未配置 webhook 且本地失败，或已配置渠道全部失败）", 21, RED, anchor="ma",
           align="center", max_width=780)
    f.text(1360, 1296,
           "failed 后按 retry_seconds 重试（无最大次数硬上限，无 DLQ）；\n"
           "同 event_type + entity_id 唯一；业务事务提交后异步投递，\n"
           "投递失败不影响已提交业务。",
           22, INK, max_width=800, spacing=1.30)
    f.footer_bar("状态机依据：storage.py CHECK、forecasting.py / forecast_worker.py、governance.py、scheduler.py、notifications.py。")
    return f.save("fig5-4-state-machines-v3.png")


def fig55() -> Path:
    f = Fig(2300, 1230, "图 5-5 自动调度游标与通知 outbox 的运行时序",
            "ScheduleWorker 只创建 queued 预报，不绕过 ForecastWorker；通知在业务事务提交后由 OperationsWorker 投递。")
    # ---------- A. schedule chain ----------
    f.text(60, 162, "A. 自动调度与游标（到期的成功路径）", 28, GOLD, bold=True)
    f.rect(60, 205, 900, 125, PALE_GOLD, GOLD, 3, 18)
    f.text(80, 218, "ScheduleWorker 轮询", 27, GOLD, bold=True)
    f.text(80, 258, "到期判定：now ≥ next_due_at 且 state=waiting；manual 方案不进入调度。", 22, INK, max_width=860)
    f.arrow([(510, 332), (510, 378)], color=GOLD, width=4)
    f.rect(60, 380, 900, 175, PALE, TEAL, 3, 18)
    f.text(80, 392, "事务：读方案修订 / 参数版本 → 冻结快照 → 入队", 26, TEAL, bold=True)
    f.text(80, 432,
           "前序未成功：等待；前序终态失败：blocked；输入耗尽：exhausted。\n"
           "输入窗从 offset 起截取并冻结新 snapshot；写入\n"
           "forecast(queued) + schedule_runs(created, slot) + 审计。",
           23, INK, max_width=860, spacing=1.30)
    f.arrow([(510, 557), (510, 603)], color=TEAL, width=4)
    f.text(530, 562, "QUEUED", 22, TEAL, bold=True)
    f.rect(60, 605, 900, 170, PALE_BLUE, BLUE, 3, 18)
    f.text(80, 618, "ForecastWorker.claim → running", 26, BLUE, bold=True)
    f.text(80, 658,
           "POST /api/v1/models/xaj/run（内部令牌、版本引用、输入数组、state0）\n"
           "轮询作业；保存过程线 / 指标 / state_end；失败有界重试（总尝试 3 次）。",
           23, INK, max_width=860, spacing=1.30)
    f.arrow([(510, 777), (510, 833)], color=BLUE, width=4)
    f.rect(60, 835, 900, 140, PALE_GREEN, GREEN, 3, 18)
    f.text(80, 848, "成功事务：succeeded，推进游标并写审计", 26, GREEN, bold=True)
    f.text(80, 888,
           "scheme_schedules.next_offset += lead_periods\n"
           "next_due_at = next_due_after(local_time)",
           23, INK, max_width=860, spacing=1.30)
    f.text(60, 990, "失败：不可重试或重试耗尽 → failed，不推进游标；人工以新预报 / 回放恢复。", 22, RED)
    # ---------- B. notification outbox ----------
    f.text(1030, 162, "B. 通知 outbox（同事务写入，异步投递）", 26, VIOLET, bold=True)
    f.rect(1030, 205, 650, 130, PALE_VIOLET, VIOLET, 3, 18)
    f.text(1050, 218, "notifications(pending)", 26, VIOLET, bold=True)
    f.text(1050, 256, "product_issued / qc_alert / forecast_failed\nUNIQUE(event_type, entity_id)", 22, INK, spacing=1.30)
    f.arrow([(1355, 337), (1355, 383)], color=VIOLET, width=4)
    f.text(1375, 344, "OperationsWorker 轮询", 21, VIOLET)
    f.rect(1030, 385, 650, 190, CARD, VIOLET, 3, 18)
    f.text(1050, 398, "dispatch_notifications", 26, VIOLET, bold=True)
    f.text(1050, 438,
           "本地 JSONL 始终启用；配置 webhook 时再投一次\n"
           "逐渠道成功记入 delivered_channels_json\n"
           "失败置 failed，next_attempt_at = now + retry_seconds",
           22, INK, spacing=1.30)
    f.arrow([(1355, 577), (1355, 613)], color=VIOLET, width=4)
    f.text(1375, 584, "全部已配置渠道成功", 21, VIOLET)
    f.rect(1030, 615, 650, 120, PALE_GREEN, GREEN, 3, 18)
    f.text(1050, 628, "delivered（全部已配置渠道成功）", 25, GREEN, bold=True)
    f.text(1050, 668, "失败可见于 /health 与监控页；不阻塞已提交业务。", 22, INK, max_width=610)
    f.rect(1030, 770, 650, 105, PALE_RED, RED, 3, 18)
    f.text(1050, 783, "failed（投递失败，等待重试）", 25, RED, bold=True)
    f.text(1050, 823, "重试无最大次数硬上限；无死信表 / 人工重放接口。", 22, INK, max_width=610)
    f.arrow([(1682, 822), (1712, 822), (1712, 480), (1684, 480)], color=RED, width=3, dashed=True)
    f.text(1030, 898, "重试：按 retry_seconds 固定间隔，无最大次数硬上限；无 DLQ / 人工重放。", 21, MUTED)
    # ---------- C. semantics ----------
    f.rect(1750, 190, 490, 375, CARD, GOLD, 3, 18)
    f.text(1770, 205, "游标与失败语义", 27, GOLD, bold=True)
    f.text(1770, 250,
           "waiting：等待 next_due_at；到期且前序成功才创建新槽位。\n"
           "等待：前序 queued/running → 不建后续槽位。\n"
           "blocked：前序 failed → PREDECESSOR_FAILED，next_due_at=NULL。\n"
           "exhausted：offset 越过输入末端 → INPUT_EXHAUSTED。\n"
           "manual：无调度定义，不推进游标。",
           22, INK, max_width=455, spacing=1.28)
    f.rect(1750, 585, 490, 405, PALE_GOLD, GOLD, 3, 18)
    f.text(1770, 600, "通知重试边界（如实）", 27, GOLD, bold=True)
    f.text(1770, 645,
           "• 本地 JSONL 始终可用；未配置 webhook 时只投本地。\n"
           "• 失败按固定间隔重试，无最大次数硬上限；无死信表 / 人工重放接口。\n"
           "• 渠道状态与失败原因入库，并在监控页显示。\n"
           "• 通知只覆盖三类业务事件，不含超警判别或真实推送网关。",
           22, INK, max_width=455, spacing=1.30)
    f.footer_bar("依据：scheduler.py、notifications.py、operations_worker.py、settings.py；归档容器调度实测 next_offset 由 0 推进到 4、next_due_at 顺延一天。")
    return f.save("fig5-5-schedule-outbox-v3.png")


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    # Fig 4-4 is the existing, accurate business-flow diagram shipped with docs.
    shutil.copyfile(ROOT / "docs" / "diagrams" / "business-flow.png", ASSETS / "fig4-4-business-flow-v3.png")
    # Fig 2-1/2-2 are the frozen Phase-1 calibration/validation charts reused by v2.3.
    for src, dst in [
        ("fig2-1-phase1-calibration-v23.png", "fig2-1-phase1-calibration-v3.png"),
        ("fig2-2-phase1-validation-v23.png", "fig2-2-phase1-validation-v3.png"),
    ]:
        p = ROOT / "report" / "assets" / src
        if p.exists():
            shutil.copyfile(p, ASSETS / dst)
    for name, builder in FIGURES.items():
        path = builder()
        with Image.open(path) as im:
            print(f"{name}: {im.width}x{im.height}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

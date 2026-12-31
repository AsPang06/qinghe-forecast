#!/usr/bin/env python3
"""Generate the cleaned/re-drawn report figures for v4.2 (no embedded titles/sources)."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "report" / "assets"
OUT = ASSETS

NAVY = "#132A45"
TEAL = "#0B6270"
GOLD = "#B8892F"
BLUE = "#2D5F8A"
GREEN = "#2E7D5B"
PURPLE = "#5B3A7E"
RED = "#8C3B34"
TEXT = "#1D3342"
MUTED = "#536B75"
LIGHT = "#F4F7FB"
PALE = "#EAF4F3"
PALE_GOLD = "#FBF5E8"
WHITE = "#FFFFFF"
GRID = "#C7D6DA"

REGULAR = r"C:\Windows\Fonts\msyh.ttc"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"


@lru_cache(maxsize=None)
def F(size: int, bold: bool = False):
    return ImageFont.truetype(BOLD if bold else REGULAR, size)


def wrap(draw, text, font, max_width):
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for ch in para:
            if draw.textlength(cur + ch, font=font) <= max_width:
                cur += ch
            else:
                if cur:
                    lines.append(cur)
                cur = ch
        lines.append(cur)
    return lines or [""]


def block(draw, cx, cy, text, font, fill=TEXT, max_width=400, line_gap=6, anchor="mm"):
    lines = wrap(draw, text, font, max_width)
    lh = font.size + line_gap
    total = lh * len(lines)
    y = cy - total / 2 + lh / 2
    for line in lines:
        draw.text((cx, y), line, font=font, fill=fill, anchor=anchor)
        y += lh
    return total


def box(draw, xy, text, *, fill=WHITE, outline=TEAL, color=TEXT, size=26, bold=False,
        radius=16, width=3, max_width=None, pad=14):
    x1, y1, x2, y2 = xy
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)
    block(draw, (x1 + x2) / 2, (y1 + y2) / 2, text, F(size, bold), color,
          max_width or (x2 - x1 - pad * 2))


def arrow(draw, start, end, *, color=TEAL, width=4, label=None, label_font=None, bg=WHITE,
          dashed=False, offset=(0, 0), head=16):
    def seg(a, b):
        if dashed:
            length = math.dist(a, b)
            if length <= 0:
                return
            n = max(1, int(length // 18))
            for i in range(n + 1):
                if i % 2 == 0:
                    t0 = i / (n + 1)
                    t1 = min(1, (i + 1) / (n + 1))
                    p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
                    p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
                    draw.line((p0, p1), fill=color, width=width)
        else:
            draw.line((a, b), fill=color, width=width)
    # shorten to leave room for head
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy) or 1
    ux, uy = dx / length, dy / length
    tip = end
    base = (end[0] - ux * head, end[1] - uy * head)
    seg(start, base)
    nx, ny = -uy, ux
    p1 = (base[0] + nx * head * 0.45, base[1] + ny * head * 0.45)
    p2 = (base[0] - nx * head * 0.45, base[1] - ny * head * 0.45)
    draw.polygon([tip, p1, p2], fill=color)
    if label:
        mx, my = (start[0] + end[0]) / 2 + offset[0], (start[1] + end[1]) / 2 + offset[1]
        font = label_font or F(21)
        lines = str(label).split("\n")
        w = max(draw.textlength(x, font=font) for x in lines) + 14
        h = (font.size + 6) * len(lines) + 8
        draw.rounded_rectangle((mx - w / 2, my - h / 2, mx + w / 2, my + h / 2), radius=6, fill=bg)
        y = my - (len(lines) * (font.size + 6)) / 2 + font.size / 2 + 3
        for x in lines:
            draw.text((mx, y), x, font=font, fill=TEXT, anchor="mm")
            y += font.size + 6


def data_store(draw, x1, y1, x2, y2, label, *, color=GOLD, fill=PALE_GOLD, size=24, bold=False):
    """Gane-Sarson data store: open-ended rectangle (left/bottom/top lines)."""
    draw.rectangle((x1, y1, x2, y2), fill=fill)
    draw.line((x1, y1, x1, y2), fill=color, width=4)
    draw.line((x1, y1, x2, y1), fill=color, width=4)
    draw.line((x1, y2, x2, y2), fill=color, width=4)
    block(draw, x1 + 22, (y1 + y2) / 2, label, F(size, bold), TEXT, max_width=x2 - x1 - 40, anchor="lm")


def process(draw, xy, pid, name, *, color=TEAL, fill=PALE, size=23):
    x1, y1, x2, y2 = xy
    draw.rounded_rectangle(xy, radius=16, fill=fill, outline=color, width=4)
    draw.line((x1 + 16, y1 + 42, x2 - 16, y1 + 42), fill=color, width=2)
    draw.text(((x1 + x2) / 2, y1 + 21), pid, font=F(24, True), fill=color, anchor="mm")
    block(draw, (x1 + x2) / 2, (y1 + 42 + y2) / 2, name, F(size), TEXT, max_width=x2 - x1 - 28)


# ---------------------------------------------------------------------------
# 2-1 / 2-2: remove duplicated chart title (keep legends and subplot titles)
# ---------------------------------------------------------------------------
def crop_chart_titles():
    for src, dst, top in (
        ("fig2-1-phase1-calibration-v23.png", "fig2-1-phase1-calibration-v42.png", 108),
        ("fig2-2-phase1-validation-v23.png", "fig2-2-phase1-validation-v42.png", 62),
    ):
        im = Image.open(OUT / src).convert("RGB")
        body = im.crop((0, top, im.width, im.height))
        canvas = Image.new("RGB", (im.width, body.height + 24), "white")
        canvas.paste(body, (0, 20))
        canvas.save(OUT / dst, optimize=True)
        print("wrote", dst, canvas.size)


# ---------------------------------------------------------------------------
# 3-1: quality gates (no title, updated counts)
# ---------------------------------------------------------------------------
def draw_quality_gates():
    W, H = 2100, 1160
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    gates = [
        ("自动化测试与覆盖率", "109 passed · 60 subtests · 分支覆盖率 86%"),
        ("契约、权限与静态检查", "44 operations · 18 app_writes\n88 schemas · 365 refs"),
        ("数值回归与水量平衡", "四场冻结回归 4/4\n最大 DC 降幅 1.48×10^-5"),
        ("界面路径与部署验证", "课程 UC3 23 项 · 控件 24 项\n基础工作台 42 项"),
        ("文档、报告与 CI 核验", "文档检查通过 · 报告核验 52/52\nGitHub Actions 双作业通过"),
    ]
    # left inputs
    inputs = ["需求与设计基线", "代码与配置", "OpenAPI 契约", "冻结黄金资料"]
    for i, text in enumerate(inputs):
        y = 160 + i * 250
        box(d, (70, y, 400, y + 120), text, fill=PALE, outline=TEAL, size=29, bold=True)
        # arrows converge on a vertical feeder line
        d.line((400, y + 60, 490, y + 60), fill=GRID, width=3)
    d.line((490, 220, 490, 970), fill=GRID, width=3)
    # gates
    ys = []
    for i, (name, result) in enumerate(gates):
        y = 90 + i * 180
        ys.append(y)
        box(d, (600, y, 1150, y + 115), name, fill=TEAL, outline=TEAL, color=WHITE, size=30, bold=True)
        box(d, (1310, y, 2030, y + 115), result, fill=PALE_GOLD, outline=GOLD, size=24)
        arrow(d, (490, y + 57), (600, y + 57), color=GRID, width=3)
        arrow(d, (1150, y + 57), (1310, y + 57), color=GOLD, width=4)
    for i in range(len(gates) - 1):
        arrow(d, (875, ys[i] + 115), (875, ys[i + 1]), color=TEAL, width=4)
    y = 990
    box(d, (600, y, 1150, y + 115), "交付门禁全部通过", fill=NAVY, outline=NAVY, color=WHITE, size=30, bold=True)
    arrow(d, (875, ys[-1] + 115), (875, y), color=TEAL, width=4)
    box(d, (1310, y, 2030, y + 115), "本地实测与托管 CI 一致", fill=PALE_GOLD, outline=GOLD, size=25)
    arrow(d, (1150, y + 57), (1310, y + 57), color=GOLD, width=4)
    img.save(OUT / "fig3-1-quality-gates-v42.png", optimize=True)
    print("wrote fig3-1-quality-gates-v42.png")


# ---------------------------------------------------------------------------
# 4-4: business flow (custom compact three-phase layout)
# ---------------------------------------------------------------------------
def diamond(d, cx, cy, w, h, text, *, size=22, fill=PALE_GOLD, outline=GOLD, color=TEXT):
    pts = [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)]
    d.polygon(pts, fill=fill, outline=outline, width=3)
    block(d, cx, cy, text, F(size, True), color, max_width=w * 0.68, line_gap=4)


def draw_business_flow():
    W, H = 1900, 1100
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    # lane containers and labels
    lanes = [(40, 40, 1860, 230, "阶段一：\n资料与质控", 70, 200),
             (40, 260, 1860, 760, "阶段二：\n预报执行\n与复核", 440, 580),
             (40, 780, 1860, 1060, "阶段三：\n签发与归档", 850, 990)]
    for x1, y1, x2, y2, label, ly1, ly2 in lanes:
        d.rounded_rectangle((x1, y1, x2, y2), radius=18, fill="#FBFDFD", outline=GRID, width=2)
        d.rounded_rectangle((60, ly1, 200, ly2), radius=14, fill=PALE, outline=TEAL, width=3)
        block(d, 130, (ly1 + ly2) / 2, label.replace("\n", "\n"), F(22, True), TEAL, max_width=125, line_gap=4)
    # lane 1 nodes
    box(d, (240, 90, 460, 180), "资料来报", fill=WHITE, outline=TEAL, size=24, bold=True)
    box(d, (510, 90, 750, 180), "资料接入与质控", fill=WHITE, outline=TEAL, size=24, bold=True)
    diamond(d, 900, 135, 170, 100, "质控通过?", size=21)
    box(d, (1060, 90, 1340, 180), "异常隔离并告警\n待巡检员澄清", fill="#F4F7FB", outline=RED, size=22)
    arrow(d, (460, 135), (510, 135))
    arrow(d, (750, 135), (815, 135))
    arrow(d, (985, 155), (1060, 145), color=RED, width=3, label="否", label_font=F(19), offset=(0, -22), bg=WHITE)
    # lane 2 row 1
    box(d, (240, 330, 480, 430), "选择活动方案与场次", fill=WHITE, outline=TEAL, size=23, bold=True)
    box(d, (520, 320, 800, 440), "起报 / 回放\n冻结输入与版本", fill=WHITE, outline=TEAL, size=23, bold=True)
    box(d, (840, 320, 1100, 440), "后台异步模型计算", fill=WHITE, outline=TEAL, size=23, bold=True)
    diamond(d, 1250, 380, 160, 110, "计算成功?", size=21)
    box(d, (1420, 330, 1740, 430), "记录原因并通知\n人工重新起报或回放", fill="#F4F7FB", outline=RED, size=22)
    arrow(d, (480, 380), (520, 380))
    arrow(d, (800, 380), (840, 380))
    arrow(d, (1100, 380), (1170, 380))
    arrow(d, (1315, 400), (1420, 385), color=RED, width=3, label="否", label_font=F(19), offset=(0, -22), bg=WHITE)
    # lane 2 row 2
    box(d, (240, 550, 480, 650), "成功结果冻结", fill=WHITE, outline=TEAL, size=23, bold=True)
    box(d, (520, 540, 800, 660), "预报员查看\n过程线与指标", fill=WHITE, outline=TEAL, size=23, bold=True)
    diamond(d, 960, 600, 160, 110, "值班长复核", size=21)
    box(d, (1080, 550, 1340, 650), "预报标为已退回", fill="#F4F7FB", outline=RED, size=22)
    poly_arrow(d, [(1250, 435), (1250, 490), (360, 490), (360, 550)], color=TEAL, width=4)
    label_at(d, 1270, 462, "是", size=19, bg=WHITE)
    arrow(d, (480, 600), (520, 600))
    arrow(d, (800, 600), (880, 600))
    arrow(d, (1020, 615), (1080, 600), color=RED, width=3, label="退回", label_font=F(19), offset=(0, -22), bg=WHITE)
    # lane 3 nodes
    diamond(d, 880, 900, 170, 110, "首次签发\n或更正?", size=21)
    box(d, (1020, 800, 1270, 890), "产品冻结、只读生效", fill=WHITE, outline=TEAL, size=22, bold=True)
    box(d, (1020, 930, 1270, 1020), "新草稿签发\n并引用旧产品", fill=WHITE, outline=TEAL, size=22, bold=True)
    box(d, (1310, 835, 1530, 965), "通知入箱\n并投递", fill=WHITE, outline=TEAL, size=22, bold=True)
    box(d, (1570, 850, 1850, 950), "归档、监控\n与审计追溯", fill=PALE, outline=TEAL, size=22, bold=True)
    poly_arrow(d, [(960, 655), (960, 760), (880, 760), (880, 845)], color=TEAL, width=4)
    label_at(d, 935, 715, "签发", size=19, bg=WHITE)
    arrow(d, (930, 870), (1020, 845), color=TEAL, width=3, label="首次", label_font=F(19), offset=(0, -22), bg=WHITE)
    arrow(d, (955, 940), (1020, 975), color=TEAL, width=3, label="更正", label_font=F(19), offset=(20, 22), bg=WHITE)
    arrow(d, (1270, 845), (1310, 875))
    arrow(d, (1270, 975), (1310, 925))
    arrow(d, (1530, 900), (1570, 900))
    # link lane1 -> lane2
    poly_arrow(d, [(900, 185), (900, 290), (360, 290), (360, 330)], color=TEAL, width=4)
    label_at(d, 920, 212, "是", size=19, bg=WHITE)
    img.save(OUT / "fig4-4-business-flow-v42.png", optimize=True)
    print("wrote fig4-4-business-flow-v42.png")


# ---------------------------------------------------------------------------
# 4-1: standard UML use case diagram (UC1-UC5 only, no status boxes)
# ---------------------------------------------------------------------------
def draw_actor(d, x, y, name, sub=""):
    r = 26
    top = y - 70
    d.ellipse((x - r, top - r, x + r, top + r), outline=TEAL, width=5, fill=WHITE)
    d.line((x, top + r, x, y + 20), fill=TEAL, width=5)
    d.line((x - 62, y - 8, x + 62, y - 8), fill=TEAL, width=5)
    d.line((x, y + 20, x - 48, y + 82), fill=TEAL, width=5)
    d.line((x, y + 20, x + 48, y + 82), fill=TEAL, width=5)
    d.text((x, y + 112), name, font=F(28, True), fill=NAVY, anchor="mm")
    if sub:
        d.text((x, y + 140), sub, font=F(19), fill=MUTED, anchor="mm")


def draw_use_case():
    W, H = 2100, 1510
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((460, 160, 1840, 1360), radius=24, outline=TEAL, width=5, fill="#FBFDFD")
    d.text((1150, 205), "青河流域洪水预报系统（二期）", font=F(32, True), fill=TEAL, anchor="mm")
    ys = [290, 510, 730, 950, 1210]
    labels = ["UC1 制作洪水预报", "UC2 签发预报产品", "UC3 历史场次复盘",
              "UC4 管理模型与参数", "UC5 数据质量巡检"]
    cx, rw, rh = 1130, 280, 52
    for label, cy in zip(labels, ys):
        d.ellipse((cx - rw, cy - rh, cx + rw, cy + rh), fill=WHITE, outline=TEAL, width=4)
        block(d, cx, cy, label, F(30, True), NAVY, max_width=rw * 1.55)
    # actors
    draw_actor(d, 170, 290, "预报员")
    draw_actor(d, 170, 950, "管理员")
    draw_actor(d, 170, 1210, "巡检员")
    draw_actor(d, 1960, 510, "值班长")
    draw_actor(d, 1960, 1210, "系统", "自动巡检")
    # associations
    d.line((170, 290, cx - rw, 290), fill=NAVY, width=4)          # 预报员 -> UC1
    d.line((170, 290, cx - rw, 730), fill=NAVY, width=4)          # 预报员 -> UC3
    d.line((1960, 510, cx + rw, 510), fill=NAVY, width=4)         # 值班长 -> UC2
    d.line((170, 950, cx - rw, 950), fill=NAVY, width=4)          # 管理员 -> UC4
    d.line((170, 1210, cx - rw, 1210), fill=NAVY, width=4)        # 巡检员 -> UC5
    d.line((1960, 1210, cx + rw, 1210), fill=NAVY, width=4)       # 系统 -> UC5
    img.save(OUT / "fig4-1-use-case-v42.png", optimize=True)
    print("wrote fig4-1-use-case-v42.png")


# ---------------------------------------------------------------------------
# 4-2: standard DFD-0 context diagram
# ---------------------------------------------------------------------------
def label_at(d, x, y, text, *, size=21, fill=TEXT, bg=WHITE, anchor="mm"):
    lines = str(text).split("\n")
    font = F(size)
    w = max(d.textlength(line, font=font) for line in lines) + 12
    h = (font.size + 5) * len(lines) + 6
    if anchor == "mm":
        box_xy = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        ty = y - (len(lines) * (font.size + 5)) / 2 + font.size / 2 + 2
    elif anchor == "lm":
        box_xy = (x - 6, y - h / 2, x + w - 6, y + h / 2)
        ty = y - (len(lines) * (font.size + 5)) / 2 + font.size / 2 + 2
    else:
        box_xy = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        ty = y - (len(lines) * (font.size + 5)) / 2 + font.size / 2 + 2
    if bg is not None:
        d.rounded_rectangle(box_xy, radius=5, fill=bg)
    for line in lines:
        d.text((x, ty), line, font=font, fill=fill, anchor="mm")
        ty += font.size + 5


def poly_arrow(d, points, *, color=TEAL, width=4, head=15, dashed=False):
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        if i == len(points) - 2:
            bx, by = b[0] - ux * head, b[1] - uy * head
        else:
            bx, by = b[0], b[1]
        if dashed:
            n = max(1, int(length // 18))
            for k in range(n + 1):
                if k % 2 == 0:
                    t0 = k / (n + 1)
                    t1 = min(1, (k + 1) / (n + 1))
                    d.line((a[0] + dx * t0, a[1] + dy * t0, a[0] + dx * t1, a[1] + dy * t1), fill=color, width=width)
        else:
            d.line((a[0], a[1], bx, by), fill=color, width=width)
    a, b = points[-2], points[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy) or 1
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    base = (b[0] - ux * head, b[1] - uy * head)
    d.polygon([b, (base[0] + nx * head * 0.45, base[1] + ny * head * 0.45),
               (base[0] - nx * head * 0.45, base[1] - ny * head * 0.45)], fill=color)


def draw_dfd0():
    W, H = 1800, 960
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    px1, py1, px2, py2 = 660, 230, 1140, 800
    ents = {
        "data": (40, 65, 330, 150, "资料来报"),
        "forecast": (40, 245, 330, 330, "预报员"),
        "chief": (40, 425, 330, 510, "值班长"),
        "admin": (40, 605, 330, 690, "管理员"),
        "inspector": (40, 785, 330, 870, "巡检员"),
        "model": (1440, 150, 1770, 270, "模型服务\n（外部计算单元）"),
        "notify": (1440, 640, 1770, 780, "通知接收方\n（本地记录/消息渠道）"),
    }
    # flows drawn before shapes
    poly_arrow(d, [(330, 108), (520, 108), (640, py1)], color=TEAL, width=3)
    poly_arrow(d, [(330, 275), (620, 390), (px1, 390)], color=TEAL, width=3)
    poly_arrow(d, [(px1, 450), (600, 450), (330, 300)], color=BLUE, width=3)
    poly_arrow(d, [(330, 455), (620, 520), (px1, 520)], color=TEAL, width=3)
    poly_arrow(d, [(px1, 580), (600, 580), (330, 480)], color=BLUE, width=3)
    poly_arrow(d, [(330, 635), (620, 650), (px1, 650)], color=TEAL, width=3)
    poly_arrow(d, [(px1, 710), (600, 710), (330, 660)], color=BLUE, width=3)
    poly_arrow(d, [(330, 815), (620, 780), (px1, 780)], color=TEAL, width=3)
    poly_arrow(d, [(px1, 740), (600, 840), (330, 840)], color=BLUE, width=3)
    poly_arrow(d, [(px2, 370), (1300, 230), (1440, 210)], color=TEAL, width=3)
    poly_arrow(d, [(1440, 240), (1300, 330), (px2, 500)], color=BLUE, width=3)
    poly_arrow(d, [(px2, 715), (1440, 715)], color=PURPLE, width=3)

    for x1, y1, x2, y2, text in ents.values():
        box(d, (x1, y1, x2, y2), text, fill=PALE_GOLD, outline=GOLD, size=24, bold=True, radius=12, width=3)
    d.rounded_rectangle((px1, py1, px2, py2), radius=16, fill="#FBFDFD", outline=TEAL, width=4)
    d.rounded_rectangle((px1, py1, px2, py1 + 66), radius=16, fill=TEAL, outline=TEAL)
    d.rectangle((px1, py1 + 48, px2, py1 + 66), fill=TEAL)
    d.text(((px1 + px2) / 2, py1 + 33), "P0  青河流域洪水预报系统（二期）", font=F(26, True), fill=WHITE, anchor="mm")
    block(d, (px1 + px2) / 2, (py1 + 66 + py2) / 2, "统一接收观测资料与作业指令\n完成预报、质控、预警、签发与治理", F(23), MUTED, max_width=430)

    label_at(d, 455, 84, "原始资料 / 来报文件", size=22)
    label_at(d, 415, 360, "起报 / 回放 / 查询 / 导出", size=20)
    label_at(d, 425, 470, "预报结果 / 对比 / 导出", size=20)
    label_at(d, 415, 520, "复核 / 签发 / 更正 / 校正", size=20)
    label_at(d, 425, 620, "草稿 / 产品 / 告警", size=20)
    label_at(d, 415, 660, "方案 / 版本 / 灰度", size=20)
    label_at(d, 425, 760, "状态 / 版本 / 审计", size=20)
    label_at(d, 415, 800, "告警查询 / 确认", size=20)
    label_at(d, 430, 880, "质控告警 / 超警预警", size=20)
    label_at(d, 1300, 300, "计算请求\n（版本+输入+初态）", size=19)
    label_at(d, 1315, 410, "过程线/指标/末状态/错误", size=19)
    label_at(d, 1320, 685, "产品 / 告警 / 预警 / 失败通知", size=19)
    img.save(OUT / "fig4-2-dfd0-context-v42.png", optimize=True)
    print("wrote fig4-2-dfd0-context-v42.png")


def draw_dfd1():
    W, H = 1840, 1320
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    cols = [(30, 350), (410, 730), (790, 1110), (1170, 1490)]
    procs = {
        "P1": (30, 180, 350, 290, "资料接入与质控"),
        "P2": (410, 180, 730, 290, "方案、参数\n与版本治理"),
        "P3": (790, 180, 1110, 290, "预报受理与\n输入快照冻结"),
        "P4": (1170, 180, 1490, 290, "异步模型计算"),
        "P5": (30, 600, 350, 710, "结果查询与\n历史复盘"),
        "P6": (410, 600, 730, 710, "复核、签发\n与更正"),
        "P7": (790, 600, 1110, 710, "通知投递"),
        "P8": (1170, 600, 1490, 710, "监控、巡检\n与审计"),
    }
    stores = {
        "D1": (30, 370, 350, 450, "D1 批次 / 观测 / 质控告警"),
        "D2": (410, 370, 730, 450, "D2 参数集 / 版本 / 方案 / 调度"),
        "D3": (790, 370, 1110, 450, "D3 输入快照"),
        "D4": (1170, 370, 1490, 450, "D4 预报 / 过程线 / 指标 / 校正"),
        "D5": (410, 790, 730, 870, "D5 产品 / 更正链"),
        "D6": (790, 790, 1110, 870, "D6 通知队列"),
        "D7": (1170, 790, 1490, 870, "D7 审计 / 幂等记录"),
    }
    externals = {
        "data": (30, 30, 330, 110, "资料来报"),
        "admin": (410, 30, 710, 110, "管理员"),
        "forecast": (790, 30, 1090, 110, "预报员"),
        "forecast2": (30, 1030, 330, 1110, "预报员"),
        "chief": (30, 1160, 330, 1240, "值班长"),
        "model": (1550, 180, 1810, 290, "模型服务"),
        "inspector": (1550, 600, 1810, 710, "巡检员"),
        "notify": (1550, 790, 1810, 900, "通知接收方"),
    }
    # flows
    poly_arrow(d, [(180, 110), (180, 180)])
    poly_arrow(d, [(180, 290), (180, 370)])
    poly_arrow(d, [(350, 410), (380, 410), (380, 335), (950, 335), (950, 290)])
    poly_arrow(d, [(560, 110), (560, 180)])
    poly_arrow(d, [(560, 290), (560, 370)])
    poly_arrow(d, [(730, 400), (770, 350), (850, 290)])
    poly_arrow(d, [(940, 110), (940, 180)])
    poly_arrow(d, [(950, 290), (950, 370)])
    poly_arrow(d, [(1110, 410), (1170, 320)])
    poly_arrow(d, [(1490, 215), (1550, 215)])
    poly_arrow(d, [(1550, 255), (1490, 255)], color=BLUE)
    poly_arrow(d, [(1330, 290), (1330, 370)])
    poly_arrow(d, [(1330, 450), (1330, 520), (190, 520), (190, 600)], width=3)
    poly_arrow(d, [(100, 710), (100, 1030)])
    poly_arrow(d, [(150, 1160), (380, 1160), (380, 655), (410, 655)])
    poly_arrow(d, [(620, 710), (620, 790)])
    poly_arrow(d, [(730, 655), (790, 655)])
    poly_arrow(d, [(950, 710), (950, 790)])
    poly_arrow(d, [(1000, 710), (1000, 750), (1660, 750), (1660, 845), (1550, 845)], color=PURPLE)
    poly_arrow(d, [(1550, 655), (1490, 655)])
    poly_arrow(d, [(1330, 710), (1330, 790)])
    poly_arrow(d, [(1400, 450), (1400, 600)], color=TEAL, width=3)

    # shapes
    for x1, y1, x2, y2, text in externals.values():
        box(d, (x1, y1, x2, y2), text, fill=PALE_GOLD, outline=GOLD, size=21, bold=True, radius=12, width=3)
    for pid, (x1, y1, x2, y2, text) in procs.items():
        process(d, (x1, y1, x2, y2), pid, text, size=21)
    for x1, y1, x2, y2, text in stores.values():
        data_store(d, x1, y1, x2, y2, text, size=19)

    # labels
    label_at(d, 180, 145, "来报文件", size=18)
    label_at(d, 180, 330, "批次/观测/告警", size=18)
    label_at(d, 670, 315, "已验收资料", size=18)
    label_at(d, 560, 145, "方案 / 版本 / 灰度", size=18)
    label_at(d, 560, 330, "方案 / 版本 / 调度", size=18)
    label_at(d, 770, 450, "活动方案", size=18)
    label_at(d, 940, 145, "起报 / 回放", size=18)
    label_at(d, 1015, 330, "冻结输入", size=18)
    label_at(d, 1140, 365, "输入快照", size=18)
    label_at(d, 1520, 150, "计算请求", size=16)
    label_at(d, 1520, 320, "结果/错误", size=16)
    label_at(d, 1370, 330, "成功结果", size=18)
    label_at(d, 760, 500, "结果 / 指标 / 过程线（读）", size=18)
    label_at(d, 180, 870, "结果 / 对比 / 导出", size=18)
    label_at(d, 190, 1110, "复盘 / 导出结果", size=18)
    label_at(d, 520, 1180, "退回 / 签发 / 更正", size=18)
    label_at(d, 680, 750, "产品/更正链", size=18)
    label_at(d, 760, 635, "通知事件", size=18)
    label_at(d, 850, 750, "待投递事件/状态", size=18)
    label_at(d, 1450, 738, "通知消息", size=18)
    label_at(d, 1410, 575, "告警查询 / 确认", size=18)
    label_at(d, 1470, 480, "结果/告警（读）", size=18)
    label_at(d, 1330, 910, "审计/监控记录", size=18)
    img.save(OUT / "fig4-3-dfd1-v42.png", optimize=True)
    print("wrote fig4-3-dfd1-v42.png")


def cylinder(d, xy, text, *, fill=PALE_GOLD, outline=GOLD, color=TEXT, size=23, bold=False):
    x1, y1, x2, y2 = xy
    ry = min(18, (y2 - y1) * 0.12)
    d.rectangle((x1, y1 + ry, x2, y2 - ry), fill=fill, outline=outline, width=3)
    d.ellipse((x1, y1, x2, y1 + 2 * ry), fill=fill, outline=outline, width=3)
    d.ellipse((x1, y2 - 2 * ry, x2, y2), fill=fill, outline=outline, width=3)
    block(d, (x1 + x2) / 2, (y1 + y2) / 2 + 2, text, F(size, bold), color, max_width=x2 - x1 - 22)


def draw_deployment():
    W, H = 2200, 1200
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    # browser
    d.rounded_rectangle((50, 330, 350, 840), radius=16, fill=PALE, outline=TEAL, width=3)
    d.text((200, 385), "浏览器", font=F(30, True), fill=NAVY, anchor="mm")
    d.line((78, 420, 322, 420), fill=TEAL, width=2)
    block(d, 200, 620, "同源访问业务应用\n\n会话凭据仅存于会话存储\n\n不直连数据库或模型服务", F(21), TEXT, max_width=260, line_gap=8)
    # app container
    d.rounded_rectangle((450, 90, 1290, 1110), radius=20, fill="#FBFDFD", outline=TEAL, width=4)
    d.text((870, 140), "业务应用（独立进程 / 容器）", font=F(28, True), fill=TEAL, anchor="mm")
    box(d, (480, 200, 760, 300), "HTTP 接口与页面托管", fill=WHITE, outline=TEAL, size=23)
    box(d, (830, 200, 1230, 300), "业务服务与事务", fill=WHITE, outline=TEAL, size=25, bold=True)
    cylinder(d, (480, 370, 740, 540), "业务数据库\nWAL 模式", size=22)
    box(d, (830, 360, 1230, 480), "后台执行器\n预报 / 调度 / 通知", fill=PALE, outline=TEAL, size=24)
    box(d, (480, 600, 790, 730), "日志 / 通知记录 /\n收件箱目录", fill=PALE_GOLD, outline=GOLD, size=23)
    box(d, (480, 860, 1230, 990), "健康检查：应用 / 数据库 / 参数登记\n/ 模型服务 / 通知投递", fill=PALE, outline=TEAL, size=23)
    arrow(d, (760, 250), (830, 250))
    arrow(d, (1230, 250), (1230, 360), label=None)
    arrow(d, (900, 300), (760, 400), color=TEAL, width=3)
    arrow(d, (620, 300), (620, 370), color=TEAL, width=3)
    arrow(d, (850, 300), (790, 640), color=TEAL, width=3)
    arrow(d, (895, 420), (740, 450), color=TEAL, width=3)
    poly_arrow(d, [(600, 860), (520, 860), (520, 250), (480, 250)], color=GRID, width=2, dashed=True)
    # model container
    d.rounded_rectangle((1590, 90, 2150, 1110), radius=20, fill="#FBFDFD", outline=TEAL, width=4)
    d.text((1870, 140), "模型服务（独立进程 / 容器）", font=F(28, True), fill=TEAL, anchor="mm")
    box(d, (1620, 200, 1900, 330), "内部 HTTP 接口\n内部令牌校验", fill=PALE, outline=TEAL, size=23, bold=True)
    box(d, (1620, 400, 1900, 540), "数值计算内核\n只接收版本引用、\n输入与初态", fill=WHITE, outline=TEAL, size=22)
    cylinder(d, (1950, 200, 2120, 390), "独立作业库\n不共享业务库", size=21)
    box(d, (1950, 450, 2120, 600), "只读参数\n与资料", fill=PALE_GOLD, outline=GOLD, size=22)
    box(d, (1620, 860, 2110, 990), "健康检查：作业库 / 参数登记", fill=PALE, outline=TEAL, size=23)
    arrow(d, (1760, 330), (1760, 400))
    arrow(d, (1900, 430), (1950, 320), color=TEAL, width=3)
    arrow(d, (1900, 500), (1950, 520), color=TEAL, width=3)
    poly_arrow(d, [(1660, 860), (1605, 860), (1605, 265), (1620, 265)], color=GRID, width=2, dashed=True)
    # inter-service link
    arrow(d, (1230, 420), (1620, 265), color=PURPLE, width=4)
    label_at(d, 1425, 330, "内部 HTTP + 内部令牌\n计算请求 / 结果或错误", size=19, bg=WHITE)
    # browser link
    poly_arrow(d, [(200, 330), (200, 250), (480, 250)], color=NAVY, width=4)
    label_at(d, 340, 222, "HTTP（同源）", size=20, bg=WHITE)
    img.save(OUT / "fig5-2-deployment-v42.png", optimize=True)
    print("wrote fig5-2-deployment-v42.png")


def _fit(img, max_w, max_h):
    scale = min(max_w / img.width, max_h / img.height, 1.0)
    return img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)


def _panel_with_header(src_path, title, width, height):
    canvas = Image.new("RGB", (width, height), WHITE)
    dd = ImageDraw.Draw(canvas)
    head = 56
    dd.rounded_rectangle((0, 0, width - 1, height - 1), radius=16, fill="#FBFDFD", outline=GRID, width=2)
    dd.rounded_rectangle((0, 0, width - 1, head), radius=16, fill=PALE, outline=PALE)
    dd.rectangle((0, head - 14, width - 1, head), fill=PALE)
    dd.line((0, head, width - 1, head), fill=TEAL, width=2)
    dd.text((20, head / 2), title, font=F(26, True), fill=TEAL, anchor="lm")
    panel = Image.open(src_path).convert("RGB")
    panel = _fit(panel, width - 36, height - head - 28)
    canvas.paste(panel, ((width - panel.width) // 2, head + 10 + (height - head - 20 - panel.height) // 2))
    return canvas


def compose_state_machines():
    src = OUT / "src" / "v42" / "rendered"
    cells = [
        ("预报任务", "state_forecast.png"),
        ("发布状态", "state_publish.png"),
        ("方案生命周期（每流域至多一个活动方案）", "state_scheme.png"),
        ("版本灰度（每方案至多一个开放灰度）", "state_rollout.png"),
        ("调度游标（只前进，不跳过失败）", "state_schedule.png"),
        ("通知投递（至少一次，接收方去重）", "state_notify.png"),
    ]
    cell_w, cell_h = 900, 365
    head_h, pad, margin = 52, 14, 18
    W = 2 * cell_w + 3 * margin
    H = 3 * cell_h + 4 * margin
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    for idx, (title, fname) in enumerate(cells):
        r, c = divmod(idx, 2)
        x0 = margin + c * (cell_w + margin)
        y0 = margin + r * (cell_h + margin)
        d.rounded_rectangle((x0, y0, x0 + cell_w, y0 + cell_h), radius=14, fill="#FBFDFD", outline=GRID, width=2)
        d.rounded_rectangle((x0, y0, x0 + cell_w, y0 + head_h), radius=14, fill=PALE, outline=PALE)
        d.rectangle((x0, y0 + head_h - 14, x0 + cell_w, y0 + head_h), fill=PALE)
        d.line((x0, y0 + head_h, x0 + cell_w, y0 + head_h), fill=TEAL, width=2)
        d.text((x0 + 18, y0 + head_h / 2), title, font=F(25, True), fill=TEAL, anchor="lm")
        panel = _fit(Image.open(src / fname).convert("RGB"), cell_w - 2 * pad, cell_h - head_h - 2 * pad)
        img.paste(panel, (x0 + (cell_w - panel.width) // 2, y0 + head_h + (cell_h - head_h - panel.height) // 2))
    img.save(OUT / "fig5-5-state-machines-v42.png", optimize=True)
    print("wrote fig5-5-state-machines-v42.png")


def compose_outbox():
    src = OUT / "src" / "v42" / "rendered"
    left = _panel_with_header(src / "sched_panel.png", "自动调度：游标只前进不跳过", 820, 860)
    right = _panel_with_header(src / "outbox_panel.png", "通知 outbox：先入箱，后投递", 640, 860)
    img = Image.new("RGB", (left.width + right.width + 30, 880), WHITE)
    img.paste(left, (10, 10))
    img.paste(right, (20 + left.width, 10))
    img.save(OUT / "fig5-8-schedule-outbox-v42.png", optimize=True)
    print("wrote fig5-8-schedule-outbox-v42.png")


def draw_ui_map():
    lanes = [
        ("预报员", [
            ("总览", "运行摘要与快捷入口"),
            ("场次与观测", "场次列表 / 测站序列只读"),
            ("预报工作台", "起报 / 回放 / 详情 / 对比 / 导出"),
        ]),
        ("值班长", [
            ("总览", "运行摘要与快捷入口"),
            ("预报工作台·详情", "复核 / 退回 / 签发 / 更正 / 初态校正"),
        ]),
        ("管理员", [
            ("总览", "运行摘要与快捷入口"),
            ("方案管理", "激活 / 停用 / 回滚 / 受控删除"),
            ("参数登记", "版本与摘要查询（只读）"),
            ("运行监控", "健康 / 通知投递 / 超警预警面板"),
            ("审计留痕", "动作筛选 / 哈希链 / 请求标识"),
        ]),
        ("巡检员", [
            ("总览", "运行摘要与快捷入口"),
            ("质控告警", "筛选 / 查看 / 确认并备注"),
            ("运行监控", "健康 / 通知投递 / 超警预警确认"),
        ]),
    ]
    W, H = 1900, 1360
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    left_w, margin, lane_h, gap = 230, 24, 300, 16
    for i, (role, pages) in enumerate(lanes):
        y0 = margin + i * (lane_h + gap)
        d.rounded_rectangle((margin, y0, W - margin, y0 + lane_h), radius=16, fill="#FBFDFD", outline=GRID, width=2)
        d.rounded_rectangle((margin + 18, y0 + 70, margin + 18 + left_w - 36, y0 + lane_h - 70), radius=14, fill=TEAL, outline=TEAL)
        d.text((margin + 18 + (left_w - 36) / 2, y0 + lane_h / 2), role, font=F(34, True), fill=WHITE, anchor="mm")
        n = len(pages)
        area_x = margin + left_w + 10
        area_w = W - margin - area_x - 16
        cgap = 14
        card_w = (area_w - cgap * (n - 1)) / n
        card_h = 192
        cy1 = y0 + (lane_h - card_h) / 2
        x_role_end = margin + 18 + left_w - 36
        x_bus = area_x - 12
        y_bus = y0 + 24
        d.line((x_role_end, y0 + lane_h / 2, x_bus, y0 + lane_h / 2), fill=NAVY, width=3)
        d.line((x_bus, y0 + lane_h / 2, x_bus, y_bus), fill=NAVY, width=3)
        last_cx = area_x + (n - 1) * (card_w + cgap) + card_w / 2
        d.line((x_bus, y_bus, last_cx, y_bus), fill=NAVY, width=3)
        for j, (title, desc) in enumerate(pages):
            cx1 = area_x + j * (card_w + cgap)
            cx2 = cx1 + card_w
            d.rounded_rectangle((cx1, cy1, cx2, cy1 + card_h), radius=12, fill=WHITE, outline=TEAL, width=3)
            font_t = F(25, True) if card_w > 260 else F(22, True)
            lines_t = wrap(d, title, font_t, card_w - 24)
            ty = cy1 + 26
            for line in lines_t[:2]:
                d.text(((cx1 + cx2) / 2, ty), line, font=font_t, fill=NAVY, anchor="mm")
                ty += 32
            d.line((cx1 + 18, cy1 + 92, cx2 - 18, cy1 + 92), fill=GRID, width=2)
            lines_d = wrap(d, desc, F(20), card_w - 24)
            dy = cy1 + 116
            for line in lines_d[:3]:
                d.text(((cx1 + cx2) / 2, dy), line, font=F(20), fill=MUTED, anchor="mm")
                dy += 26
            # independent arrow from top bus into each page card
            cx_mid = (cx1 + cx2) / 2
            d.line((cx_mid, y_bus, cx_mid, cy1), fill=NAVY, width=3)
            d.polygon([(cx_mid, cy1), (cx_mid - 7, cy1 - 12), (cx_mid + 7, cy1 - 12)], fill=NAVY)
    img.save(OUT / "fig5-4-ui-map-v42.png", optimize=True)
    print("wrote fig5-4-ui-map-v42.png")


if __name__ == "__main__":
    crop_chart_titles()
    draw_quality_gates()
    draw_business_flow()
    draw_use_case()
    draw_dfd0()
    draw_dfd1()
    draw_deployment()
    compose_state_machines()
    compose_outbox()
    draw_ui_map()

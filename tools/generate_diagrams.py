"""Generate the three Phase-2 design diagrams without external rendering tools.

Usage:  python tools/generate_diagrams.py
Requires Pillow and the Microsoft YaHei fonts shipped with Windows.
All figures are DESIGN TARGETS; they do not claim that the service is deployed.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "diagrams"
OUT.mkdir(parents=True, exist_ok=True)

REGULAR = r"C:\Windows\Fonts\msyh.ttc"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"

NAVY = "#132A45"
TEXT = "#22364D"
MUTED = "#51667D"
LIGHT = "#F4F7FB"
WHITE = "#FFFFFF"
SHADOW = "#DCE4EE"
LINE = "#657B91"


@lru_cache(maxsize=None)
def F(size: int, bold: bool = False):
    return ImageFont.truetype(BOLD if bold else REGULAR, size)


def fit_font(draw, text, max_width, size, min_size=18, bold=False):
    while size > min_size:
        font = F(size, bold)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 1
    return F(min_size, bold)


def rgb(hex_value: str) -> tuple[int, int, int]:
    h = hex_value.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


TOKEN_RE = re.compile(r"[A-Za-z0-9_./+%:=\-]+|.")


def wrap_tokens(draw, text, font, max_width):
    tokens = TOKEN_RE.findall(text)
    lines, current = [], ""
    for token in tokens:
        if token == "\n":
            lines.append(current)
            current = ""
            continue
        if current and draw.textlength(current + token, font=font) > max_width:
            lines.append(current.rstrip())
            current = token.lstrip()
        else:
            current += token
    if current:
        lines.append(current.rstrip())
    return lines


def save(image, name):
    path = OUT / name
    image.save(path, optimize=True)
    print(f"wrote {path} ({image.width}x{image.height})")


# ----------------------------------------------------------------------------
# 1. Five-layer architecture
# ----------------------------------------------------------------------------
def draw_architecture():
    W, H = 2100, 1480
    img = Image.new("RGB", (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    d.text((68, 42), "青河流域洪水预报系统（二期）· 五层架构", font=F(56, True), fill=NAVY)
    d.text(
        (72, 128),
        "QH-ARC-001 · v0.1 · 2026-12-25 · 目标设计，尚未部署　｜　依赖方向：只准上层调用下层",
        font=F(28),
        fill=MUTED,
    )
    layers = [
        (
            "L1",
            "展示层",
            "浏览器交互",
            "#1D5FA8",
            "#EAF3FD",
            "原生 HTML · CSS · JS　｜　ECharts 水文图　｜　登录 · 预报 · 方案 · 质控 · 监控 · 审计",
            "只做渲染与交互；不直连数据库、不计算指标、不暴露参数真值、不自行判定签发权限",
        ),
        (
            "L2",
            "应用层",
            "HTTP 接口与用例守卫",
            "#0C7C72",
            "#E7F5F2",
            "FastAPI 路由　｜　Pydantic 契约　｜　认证会话 · RBAC　｜　幂等 · request_id · 错误映射",
            "统一鉴权、白名单校验、依赖装配与编排；不写 SQL、不实现数值步骤、不绕过服务规则",
        ),
        (
            "L3",
            "服务层",
            "业务不变式与事务编排",
            "#3F4DBB",
            "#ECEFFE",
            "Forecast · Scheme · Qc · Product · Audit · Monitoring Services　｜　ModelEnginePort",
            "状态机 · 快照与版本绑定 · 幂等 · 同事务审计；不依赖 HTTP 框架，可替换基础设施适配器",
        ),
        (
            "L4",
            "数据层",
            "持久化与事实保护",
            "#A65A00",
            "#FFF4E2",
            "Repository · Unit of Work　｜　SQLite WAL · foreign_keys · 约束与迁移　｜　只读参数注册表",
            "快照 / 签发产品 / 审计只追加；方案与告警仅按命令迁移；不决定“谁可以签发”",
        ),
        (
            "L5",
            "接入层",
            "I/O 与外部适配",
            "#673AB7",
            "#F3EDFB",
            "CSV 导入 · 时钟/ID · 日志 · 调度触发　｜　ModelEnginePort → HTTP → 模型服务 :8001 · xaj 内核",
            "只读 Git 参数集 YAML；超时、有限重试、输入指纹；失败显式上报，不承载业务规则",
        ),
    ]
    x, w, top, h, gap = 64, W - 128, 200, 178, 59
    transitions = [
        "HTTPS / JSON（浏览器不越过界面层）",
        "已鉴权的用例调用：参数校验、RBAC、幂等",
        "领域命令 / 查询：事务边界与 Repository 协议",
        "持久化 / 外部 I/O：SQLite、文件、模型服务适配器",
    ]
    for i, (tag, name, role, color, tint, line1, line2) in enumerate(layers):
        y = top + i * (h + gap)
        d.rounded_rectangle((x, y + 6, x + w, y + h + 6), radius=28, fill=SHADOW)
        d.rounded_rectangle((x, y, x + w, y + h), radius=28, fill=tint, outline=color, width=3)
        pill = (x + 32, y + 26, x + 116, y + 88)
        d.rounded_rectangle(pill, radius=16, fill=color)
        d.text(((pill[0] + pill[2]) / 2, (pill[1] + pill[3]) / 2), tag, font=F(39, True), fill=WHITE, anchor="mm")
        d.text((x + 136, y + 22), name, font=F(43, True), fill=NAVY)
        role_font = fit_font(d, role, 236, 25, 20, False)
        d.text((x + 38, y + 112), role, font=role_font, fill=MUTED)
        d.line((x + 338, y + 28, x + 338, y + h - 28), fill=color, width=2)
        right_x, right_w = x + 372, w - 372 - 34
        f1 = fit_font(d, line1, right_w, 31, 23, True)
        f2 = fit_font(d, line2, right_w, 27, 22, False)
        d.text((right_x, y + 36), line1, font=f1, fill=NAVY)
        d.text((right_x, y + 99), line2, font=f2, fill=TEXT)
        if i < len(layers) - 1:
            ax = x + 74
            ay0, ay1 = y + h + 7, y + h + gap - 8
            d.line((ax, ay0, ax, ay1 - 4), fill=color, width=5)
            d.polygon([(ax - 10, ay1 - 10), (ax + 10, ay1 - 10), (ax, ay1 + 2)], fill=color)
            d.text((ax + 32, (ay0 + ay1) / 2), transitions[i], font=F(24), fill=MUTED, anchor="lm")
    foot_y = top + 5 * h + 4 * gap + 26
    d.line((x, foot_y, x + w, foot_y), fill="#C4D1E0", width=2)
    footer = "事实边界：Git 管理的只读参数集与黄金资料　·　应用库（业务/审计）　·　独立模型作业库　·　外部模型进程不直接写业务库"
    d.text((x + 4, foot_y + 16), footer, font=fit_font(d, footer, w - 8, 25, 21), fill=MUTED)
    save(img, "architecture.png")


# ----------------------------------------------------------------------------
# 2. Auditable business flow
# ----------------------------------------------------------------------------
def draw_business_flow():
    W, H = 2500, 1370
    img = Image.new("RGB", (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    d.text((62, 42), "从资料到正式产品 · 可审计的业务流程", font=F(56, True), fill=NAVY)
    d.text(
        (66, 130),
        "QH-ARC-001 · v0.1 · 2026-12-25 · 二期目标流程设计（当前已完成数值内核、参数/基线回归；HTTP、存储、界面为后续工作）",
        font=F(27),
        fill=MUTED,
    )
    margin, gap, cw, top, ch = 60, 46, 439, 250, 402
    stages = [
        {
            "n": "01", "title": "资料接入", "sub": "原始资料进入系统", "color": "#1D5FA8", "tint": "#EAF3FD",
            "bullets": ["CSV 原文、来源、SHA-256", "表头 · 编码 · 行数校验", "登记 data_batch", "重复导入按哈希幂等"],
            "out": "产出：原始批次（received）",
            "branch_title": "拒绝分支 · 不进入计算", "branch_color": "#475569", "branch_tint": "#F1F5F9",
            "branch": ["解码或 schema 失败 → rejected", "保存错误摘要与原始文件指纹", "不进入质控通过 / 计算流程"],
        },
        {
            "n": "02", "title": "自动质控", "sub": "问题可见，原件不改", "color": "#0C7C72", "tint": "#E7F5F2",
            "bullets": ["缺测 · 负值 · 范围", "时间回退 · 间隔异常", "产生 qc_alerts 问题记录", "只报告，不改写原始观测"],
            "out": "产出：accepted 或隔离批次",
            "branch_title": "异常分支 · P1 警示", "branch_color": "#B42318", "branch_tint": "#FEF2F2",
            "branch": ["隔离批次，阻断正式预报入口", "投递值班告警：受理 ≤300 s", "确认 / 澄清 / 关闭全程留痕"],
        },
        {
            "n": "03", "title": "异步预报", "sub": "冻结输入与版本", "color": "#5B3BB5", "tint": "#F1EDFB",
            "bullets": ["预报员提交（幂等）→ 202", "冻结输入快照与方案版本", "模型服务按引用解析参数", "成功落库过程线、指标、末状态"],
            "out": "产出：forecast（draft）",
            "branch_title": "失败分支 · 可重试", "branch_color": "#B42318", "branch_tint": "#FEF2F2",
            "branch": ["超时 / 模型异常 → failed", "错误脱敏；不提交半成品", "保留失败事实，可另发重试任务"],
        },
        {
            "n": "04", "title": "复核审查", "sub": "草稿不是正式产品", "color": "#A65A00", "tint": "#FFF4E2",
            "bullets": ["值班长查看草稿与版本", "退回：意见 + 审计", "非成功 / 已签发 → 409", "预报员、巡检员签发 → 403"],
            "out": "产出：复核意见 / 退回记录",
            "branch_title": "退回分支 · 不签发", "branch_color": "#A65A00", "branch_tint": "#FFF7E8",
            "branch": ["状态 = returned，保留原草稿", "不可直接签发；新建预报重做", "旧意见、版本与审计不覆盖"],
        },
        {
            "n": "05", "title": "签发与利用", "sub": "不可变、可追溯、可更正", "color": "#9F263D", "tint": "#FCEFF1",
            "bullets": ["仅值班长可签发正式产品", "单事务：产品 + 状态 + 审计", "冻结产品 JSON + SHA-256", "更正另立 supersedes 新行"],
            "out": "产出：不可变正式产品",
            "branch_title": "失败分支 · 全回滚", "branch_color": "#B42318", "branch_tint": "#FEF2F2",
            "branch": ["任一约束失败：事务整体回滚", "同一幂等键重发 → 返回原产品", "不产生第二份产品或审计缺口"],
        },
    ]
    card_bottom = top + ch
    for i, s in enumerate(stages):
        x = margin + i * (cw + gap)
        color, tint = s["color"], s["tint"]
        d.rounded_rectangle((x, top + 7, x + cw, top + ch + 7), radius=27, fill=SHADOW)
        d.rounded_rectangle((x, top, x + cw, top + ch), radius=27, fill=WHITE, outline=color, width=3)
        d.rounded_rectangle((x + 2, top + 2, x + cw - 2, top + 81), radius=25, fill=color)
        d.rectangle((x + 2, top + 49, x + cw - 2, top + 81), fill=color)
        d.text((x + 22, top + 18), s["n"], font=F(30, True), fill="#D9E8FF")
        d.text((x + 82, top + 13), s["title"], font=F(37, True), fill=WHITE)
        sub_font = fit_font(d, s["sub"], cw - 48, 24, 19)
        d.text((x + 24, top + 91), s["sub"], font=sub_font, fill=color)
        yy = top + 139
        b_font = F(25)
        for bullet in s["bullets"]:
            lines = wrap_tokens(d, bullet, b_font, cw - 74)
            for j, ln in enumerate(lines):
                if j == 0:
                    d.ellipse((x + 24, yy + 12, x + 33, yy + 21), fill=color)
                    d.text((x + 45, yy), ln, font=b_font, fill=TEXT)
                else:
                    d.text((x + 45, yy), ln, font=b_font, fill=TEXT)
                yy += 37
            yy += 8
        # output strip at the bottom of the card
        d.rounded_rectangle((x + 14, top + ch - 59, x + cw - 14, top + ch - 13), radius=13, fill=tint)
        out_font = fit_font(d, s["out"], cw - 56, 23, 18, True)
        d.text((x + cw / 2, top + ch - 36), s["out"], font=out_font, fill=color, anchor="mm")
        if i < len(stages) - 1:
            ax0, ax1, ay = x + cw + 7, x + cw + gap - 7, top + 147
            d.line((ax0, ay, ax1 - 3, ay), fill="#425B76", width=5)
            d.polygon([(ax1 - 10, ay - 10), (ax1 - 10, ay + 10), (ax1 + 2, ay)], fill="#425B76")
        # exception / refusal branch
        by = 756
        branch_color, branch_tint = s["branch_color"], s["branch_tint"]
        cx = x + cw / 2
        d.line((cx, card_bottom + 9, cx, by - 7), fill=branch_color, width=4)
        d.polygon([(cx - 9, by - 14), (cx + 9, by - 14), (cx, by - 1)], fill=branch_color)
        d.rounded_rectangle((x, by + 4, x + cw, by + 4 + 178), radius=21, fill=SHADOW)
        d.rounded_rectangle((x, by, x + cw, by + 178), radius=21, fill=branch_tint, outline=branch_color, width=2)
        d.text((x + 23, by + 17), s["branch_title"], font=F(27, True), fill=branch_color)
        ly = by + 64
        for ln in s["branch"]:
            lf = fit_font(d, ln, cw - 44, 24, 19)
            d.text((x + 23, ly), ln, font=lf, fill=TEXT)
            ly += 35
    # audit band across the whole chain
    band = (60, 998, W - 60, 1223)
    d.rounded_rectangle((band[0], band[1] + 6, band[2], band[3] + 6), radius=26, fill=SHADOW)
    d.rounded_rectangle(band, radius=26, fill="#102A43")
    d.rounded_rectangle((band[0] + 30, band[1] + 24, band[0] + 38, band[1] + 66), radius=4, fill="#F6C453")
    d.text((band[0] + 58, band[1] + 20), "贯穿全流程的审计与不可变事实", font=F(35, True), fill="#F6C453")
    audit_lines = [
        "同事务写 audit_logs：FORECAST_REQUESTED / SUCCEEDED / FAILED · FORECAST_RETURNED · PRODUCT_ISSUED / PRODUCT_CORRECTION_ISSUED；无“无痕路径”。",
        "不可变：原始观测不改写 · input_snapshot 冻结 · 方案定义只读 · 正式产品冻结（content_json + SHA-256）；回放和更正都新建记录。",
        "溯源链：正式产品 → 唯一预报 → 方案修订 / 参数版本 / 模型版本 / 输入快照；更正以 supersedes_product_id 指向链尾，原产品不变。",
    ]
    yy = band[1] + 80
    for ln in audit_lines:
        d.text((band[0] + 38, yy), ln, font=fit_font(d, ln, band[2] - band[0] - 76, 27, 22), fill="#D9E6F2")
        yy += 43
    footer = "设计稿 · 目标流程；二期当前已验证范围见仓库 README 与 _evidence/2026-12-25/ · QH-ARC-001 · 2026-12-25"
    d.text((W / 2, 1270), footer, font=F(25), fill=MUTED, anchor="mm")
    save(img, "business-flow.png")


# ----------------------------------------------------------------------------
# 3. Entity relationship diagram
# ----------------------------------------------------------------------------
def draw_er():
    W, H = 2900, 2110
    img = Image.new("RGB", (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    d.text((64, 42), "青河流域洪水预报系统（二期）· 领域实体关系图", font=F(56, True), fill=NAVY)
    d.text(
        (68, 130),
        "QH-DM-001 · v0.1 · 2026-12-25 · 逻辑模型 / 目标设计（16 个核心实体，尚未落库） · 支撑技术表未绘入",
        font=F(28),
        fill=MUTED,
    )
    C_ID, C_DATA, C_CFG, C_OUT = "#475569", "#0F766E", "#4338CA", "#B45309"
    entities = {
        "users": (50, 220, C_ID, [("PK", "user_id"), (None, "username · role"), (None, "password_hash · is_active"), (None, "last_login_at?")]),
        "stations": (50, 650, C_DATA, [("PK", "station_id"), ("FK", "basin_id → basins"), (None, "code · kind · is_active")]),
        "observations": (50, 1120, C_DATA, [("PK", "obs_id"), ("FK", "batch_id → data_batches"), ("FK", "station_id → stations"), (None, "obs_time · element · value"), (None, "unit · qc_status")]),
        "basins": (620, 220, C_DATA, [("PK", "basin_id"), (None, "name · outlet_name"), (None, "area_km2 · dt_hours")]),
        "events": (620, 560, C_DATA, [("PK", "event_id"), ("FK", "basin_id → basins"), (None, "purpose · is_holdout"), (None, "start_at · end_at · n_periods"), (None, "peak_period_index"), (None, "initial_state_json")]),
        "data_batches": (620, 1000, C_DATA, [("PK", "batch_id"), ("FK", "event_id → events"), (None, "sha256 · row_count · status"), (None, "imported_by → users · imported_at")]),
        "audit_logs": (620, 1510, C_ID, [("PK", "audit_id"), (None, "actor_user_id? → users · actor_label"), (None, "actor_role · action · occurred_at"), (None, "entity_type · entity_id · request_id"), (None, "from_state? · to_state? · reason?"), (None, "details_json? · prev_hash? · entry_hash?")]),
        "param_sets": (1190, 220, C_CFG, [("PK", "(name, version)"), (None, "yaml_sha256 · yaml_path"), (None, "parameters_json"), (None, "provenance_json · registered_by"), (None, "registered_at")]),
        "schemes": (1190, 580, C_CFG, [("PK", "scheme_id"), ("FK", "basin_id → basins"), (None, "name · model_name"), (None, "param_set_name · param_set_version"), (None, "model_version · schedule_mode"), (None, "status · revision"), (None, "created_by → users · first_activated_at?")]),
        "qc_alerts": (1190, 1060, C_DATA, [("PK", "alert_id"), ("FK", "batch_id → data_batches"), (None, "event_id · obs_time? · station_code?"), (None, "column_name? · rule_code · severity"), (None, "message · status · detected_at"), (None, "notified_at? · acknowledged_by? · note?")]),
        "model_versions": (1760, 220, C_CFG, [("PK", "(name, version)"), (None, "interface_version · code_sha256"), (None, "registered_at · notes")]),
        "forecasts": (1760, 570, C_OUT, [("PK", "forecast_id"), ("FK", "scheme_id → schemes"), ("FK", "snapshot_id → input_snapshots"), (None, "task_status · publish_status"), (None, "requested_by → users · attempt_count"), (None, "replay_of_forecast_id? → forecasts"), (None, "started_at? · finished_at? · duration_ms?")]),
        "input_snapshots": (1760, 1070, C_CFG, [("PK", "snapshot_id"), (None, "event_id? → events · created_by"), (None, "canonicalization · created_at"), (None, "timestamps_json · rain_mm_json"), (None, "evap_mm_json · state0_json"), (None, "source_batch_ids_json · payload_sha256")]),
        "products": (2330, 220, C_OUT, [("PK", "product_id"), ("FK", "forecast_id → forecasts（UNIQUE）"), (None, "issued_by → users · issued_at"), (None, "opinion · content_sha256"), (None, "content_json"), (None, "supersedes_product_id? → products")]),
        "forecast_points": (2330, 580, C_OUT, [("PK", "(forecast_id, period_index)"), ("FK", "forecast_id → forecasts"), (None, "timestamp · rain_mm · evap_mm"), (None, "sim_q_m3s · observed_q_m3s?"), (None, "q_in/qs/qi/qg · r/e/w/s")]),
        "forecast_metrics": (2330, 950, C_OUT, [("PK/FK", "forecast_id → forecasts"), (None, "dc? · rmse? · kge?"), (None, "peak_obs · peak_sim · peak_err_pct?"), (None, "peak_time_err_h? · runoff_depth_*?"), (None, "na_reason?")]),
    }
    NW, HEADER, ROW_H = 460, 56, 36
    layout = {}
    for name, (x, y, color, fields) in entities.items():
        h = HEADER + len(fields) * ROW_H + 24
        layout[name] = {"x": x, "y": y, "w": NW, "h": h, "color": color}

    # Relation helpers: coordinates are canvas pixels. Endpoints are center points on card boundaries.
    def E(name, side, at=None):
        n = layout[name]
        x0, y0, w, h = n["x"], n["y"], n["w"], n["h"]
        if side == "left":
            return (x0, at if at is not None else y0 + h / 2)
        if side == "right":
            return (x0 + w, at if at is not None else y0 + h / 2)
        if side == "top":
            return (at if at is not None else x0 + w / 2, y0)
        if side == "bottom":
            return (at if at is not None else x0 + w / 2, y0 + h)
        raise ValueError(side)

    def draw_relation(points, optional_child=False):
        # draw the link first; cards later mask the endpoints, giving a clean boundary.
        pts = [tuple(p) for p in points]
        sx, sy = pts[0]
        nx, ny = pts[1]
        # parent short perpendicular tick at 24 px from boundary
        import math
        dx, dy = nx - sx, ny - sy
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        mx, my = sx + ux * 24, sy + uy * 24
        px, py = -uy, ux
        d.line((mx - px * 9, my - py * 9, mx + px * 9, my + py * 9), fill=LINE, width=4)
        # child marker
        ex, ey = pts[-1]
        qx, qy = pts[-2]
        dx, dy = ex - qx, ey - qy
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        if optional_child:
            cx, cy = ex - ux * 26, ey - uy * 26
            pts_draw = pts[:-1] + [(ex - ux * 2, ey - uy * 2)]
            d.line(pts_draw, fill=LINE, width=4, joint="curve")
            # hollow circle means 0..1
            d.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=WHITE, outline=LINE, width=3)
        else:
            bx, by = ex - ux * 21, ey - uy * 21
            pts_draw = pts[:-1] + [(bx, by)]
            d.line(pts_draw, fill=LINE, width=4, joint="curve")
            d.line((bx, by, ex, ey), fill=LINE, width=4)
            d.line((bx, by, ex + px * 9, ey + py * 9), fill=LINE, width=4)
            d.line((bx, by, ex - px * 9, ey - py * 9), fill=LINE, width=4)

    # 1 basins → schemes / events / stations
    draw_relation([E("basins", "right", 330), (1120, 330), (1120, 686), E("schemes", "left", 686)])
    draw_relation([E("basins", "bottom"), E("events", "top")])
    draw_relation([E("basins", "left", 330), (548, 330), (548, 738), E("stations", "right", 738)])
    # 2 versions → schemes
    draw_relation([E("param_sets", "bottom"), E("schemes", "top")])
    draw_relation([E("model_versions", "left", 340), (1708, 340), (1708, 662), E("schemes", "right", 662)])
    # 3 schemes + snapshots → forecasts
    draw_relation([E("schemes", "right", 760), E("forecasts", "left", 760)])
    draw_relation([E("input_snapshots", "top"), E("forecasts", "bottom")])
    # 4 data and QC
    draw_relation([E("events", "bottom"), E("data_batches", "top")])
    draw_relation([E("data_batches", "left", 1110), (560, 1110), (560, 1230), E("observations", "right", 1230)])
    draw_relation([E("stations", "bottom"), E("observations", "top")])
    draw_relation([E("data_batches", "right", 1130), E("qc_alerts", "left", 1130)])
    # 5 forecasts → products / points / metrics
    draw_relation([E("forecasts", "right", 640), (2250, 640), (2250, 380), E("products", "left", 380)], optional_child=True)
    draw_relation([E("forecasts", "right", 740), E("forecast_points", "left", 740)])
    draw_relation([E("forecasts", "right", 840), (2292, 840), (2292, 1055), E("forecast_metrics", "left", 1055)], optional_child=True)
    # 6 actor → audit (other actor FKs are annotated in cards/legend)
    draw_relation([E("users", "right", 325), (594, 325), (594, 1620), E("audit_logs", "left", 1620)])

    # Cards
    for name, (x, y, color, fields) in entities.items():
        n = layout[name]
        h, w = n["h"], n["w"]
        d.rounded_rectangle((x, y + 6, x + w, y + h + 6), radius=21, fill=SHADOW)
        d.rounded_rectangle((x, y, x + w, y + h), radius=21, fill=WHITE, outline=color, width=3)
        d.rounded_rectangle((x + 2, y + 2, x + w - 2, y + HEADER), radius=19, fill=color)
        d.rectangle((x + 2, y + 31, x + w - 2, y + HEADER), fill=color)
        d.text((x + 21, y + 9), name, font=F(29, True), fill=WHITE)
        # small group tag in header right
        group_label = {C_ID: "身份 / 审计", C_DATA: "基础资料 / 质控", C_CFG: "版本 / 方案", C_OUT: "预报 / 产品"}[color]
        d.text((x + w - 20, y + 28), group_label, font=F(20), fill="#E8EEF6", anchor="rm")
        yy = y + HEADER + 14
        for tag, text in fields:
            if tag:
                tf = F(18, True)
                tw = d.textlength(tag, font=tf)
                badge_w = int(tw + 18)
                d.rounded_rectangle((x + 20, yy + 1, x + 20 + badge_w, yy + 29), radius=8,
                                    fill="#FEF3C7" if tag.startswith("PK") else "#DBEAFE")
                d.text((x + 20 + badge_w / 2, yy + 15), tag, font=tf,
                       fill="#92400E" if tag.startswith("PK") else "#1D4ED8", anchor="mm")
                tx = x + 20 + badge_w + 10
            else:
                tx = x + 23
            ff = fit_font(d, text, x + w - tx - 16, 25, 19)
            d.text((tx, yy), text, font=ff, fill=TEXT)
            yy += ROW_H

    # Legend and annotations
    ly = 1946
    d.line((64, ly - 27, W - 64, ly - 27), fill="#C4D1E0", width=2)
    d.text((66, ly), "读图：父端短横杠 = 1；子端三叉 = N；子端空心圆 = 0..1。颜色：", font=F(24), fill=MUTED)
    lx = 1250
    for color, label in [(C_ID, "身份 / 审计"), (C_DATA, "基础资料 / 质控"), (C_CFG, "版本 / 方案"), (C_OUT, "预报 / 产品")]:
        d.rounded_rectangle((lx, ly + 5, lx + 25, ly + 30), radius=5, fill=color)
        d.text((lx + 36, ly), label, font=F(24), fill=MUTED)
        lx += 48 + int(d.textlength(label, font=F(24))) + 34
    notes = [
        "注 1：imported_by / created_by / requested_by / issued_by → users 及审计多态引用（entity_type + entity_id）以字段标注，不另绘连线；actor_user_id 可为空（system / 调度）。",
        "注 2：forecasts.replay_of_forecast_id → forecasts、products.supersedes_product_id → products 为自关联；input_snapshots 由接受的资料规范化生成，来源批次以 source_batch_ids_json 保存（逻辑引用，不另绘采集连线）。",
        "注 3：forecast_points / forecast_metrics 仅成功任务可有完整数据；products 仅签发后存在。主键 / 外键为逻辑标识；时区、约束、审计哈希与更多不变量见 docs/domain-model.md。",
    ]
    ny = ly + 46
    for note in notes:
        d.text((66, ny), note, font=fit_font(d, note, W - 132, 23, 18), fill=MUTED)
        ny += 37
    save(img, "er.png")


if __name__ == "__main__":
    draw_architecture()
    draw_business_flow()
    draw_er()

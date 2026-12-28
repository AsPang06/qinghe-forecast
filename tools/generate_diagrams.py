"""Generate the three final-delivery diagrams without external rendering tools.

Usage:  python tools/generate_diagrams.py
Requires Pillow and the Microsoft YaHei fonts shipped with Windows.
The figures describe the implemented single-host course baseline. They are
documentation assets, not evidence of a production deployment.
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
        "QH-ARC-001 · v1.0 · 最终交付（已实施）　｜　单机课程范围：模块化单体 + 独立模型服务　｜　上层调用下层",
        font=F(28),
        fill=MUTED,
    )
    layers = [
        (
            "L1", "展示层", "浏览器交互", "#1D5FA8", "#EAF3FD",
            "原生 HTML · CSS · JS　｜　ECharts 水文图　｜　登录 · 预报 · 方案 · 质控 · 监控 · 审计",
            "只做渲染与交互；不直连数据库、不计算指标、不暴露参数真值、不自行判定签发权限",
        ),
        (
            "L2", "应用层", "HTTP 接口与用例守卫", "#0C7C72", "#E7F5F2",
            "FastAPI 路由　｜　Pydantic 契约　｜　认证会话 · RBAC　｜　幂等 · request_id · 错误映射",
            "统一鉴权、白名单校验、依赖装配与编排；不写 SQL、不实现数值步骤、不绕过服务规则",
        ),
        (
            "L3", "服务层", "业务不变式与事务编排", "#3F4DBB", "#ECEFFE",
            "Forecast · Scheme · Qc · Product · Audit · Monitoring Services　｜　ModelEnginePort",
            "状态机 · 快照与版本绑定 · 幂等 · 同事务审计；不依赖 HTTP 框架，可替换基础设施适配器",
        ),
        (
            "L4", "数据层", "持久化与事实保护", "#A65A00", "#FFF4E2",
            "Repository · Unit of Work　｜　SQLite WAL · foreign_keys · 约束与迁移　｜　只读参数注册表",
            "快照 / 签发产品 / 审计只追加；方案与告警仅按命令迁移；不决定“谁可以签发”",
        ),
        (
            "L5", "接入层", "I/O 与外部适配", "#673AB7", "#F3EDFB",
            "CSV 导入 · 时钟/ID · 日志 · 调度触发　｜　ModelEnginePort → HTTP → 模型服务 :8001 · xaj 内核",
            "只读 Git 参数集 YAML；超时、有界重试、输入指纹；失败显式上报，不承载业务规则",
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
        "QH-ARC-001 · v1.0 · 最终交付（已实施）　｜　手工、每日、汛期调度均创建异步预报；验证范围与边界见 docs/测试报告.md",
        font=F(27),
        fill=MUTED,
    )
    margin, gap, cw, top, ch = 60, 46, 439, 250, 402
    stages = [
        {
            "n": "01", "title": "资料接入", "sub": "原始资料进入系统，原件不改写", "color": "#1D5FA8", "tint": "#EAF3FD",
            "bullets": ["CSV 原文、来源、SHA-256", "表头 · 编码 · 行数校验", "登记 data_batches 与观测", "重复导入按来源与哈希幂等"],
            "out": "产出：data_batches + observations",
            "branch_title": "异常分支 · 不入计算", "branch_color": "#475569", "branch_tint": "#F1F5F9",
            "branch": ["表头 / 行数 / 编码失败 → 拒绝导入", "内容异常 → quarantined 并生成告警", "原始观测不改写；异常留痕可追溯"],
        },
        {
            "n": "02", "title": "自动质控", "sub": "问题可见，原件不改", "color": "#0C7C72", "tint": "#E7F5F2",
            "bullets": ["缺测 · 负值 · 范围", "时间回退 · 间隔异常", "写入 qc_alerts：P1 / P2", "巡检员确认告警并落审计"],
            "out": "产出：qc_alerts / 巡检确认与处置",
            "branch_title": "异常分支 · P1 阻断", "branch_color": "#B42318", "branch_tint": "#FEF2F2",
            "branch": ["资料未 passed 或有 open P1 → 阻断起报", "确认仅更新告警处置状态与备注", "原始观测、批次与告警正文不改写"],
        },
        {
            "n": "03", "title": "异步预报", "sub": "冻结输入与版本", "color": "#5B3BB5", "tint": "#F1EDFB",
            "bullets": ["预报员提交（幂等）→ 202", "冻结输入快照与方案修订 / 版本", "worker 调模型；瞬态失败有界重试", "成功落库过程线、指标、末状态"],
            "out": "产出：forecast（草稿 / 运行态）",
            "branch_title": "失败分支 · 有界重试", "branch_color": "#B42318", "branch_tint": "#FEF2F2",
            "branch": ["瞬态错误 → 自动重试（默认额外 2 次）", "耗尽 / 不可重试 → failed，不产生产品", "脱敏留痕；人工新起报或回放恢复"],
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
        "同事务写 audit_logs：方案生命周期 / 删除 / 起报 / 回放 / 初态校正 / 退回 / 签发 / 更正 / 告警确认；无“无痕路径”。",
        "不可变：原始观测不改写 · input_snapshot 冻结 · 方案修订只读 · 正式产品冻结（content_json + SHA-256）；回放和更正都新建记录。",
        "溯源链：正式产品 → 唯一预报 → 方案修订 / 参数版本 / 模型版本 / 输入快照；更正以 supersedes_product_id 指向链尾，原产品不变。",
    ]
    yy = band[1] + 80
    for ln in audit_lines:
        d.text((band[0] + 38, yy), ln, font=fit_font(d, ln, band[2] - band[0] - 76, 27, 22), fill="#D9E6F2")
        yy += 43
    footer = "QH-ARC-001 · v1.0 · 最终交付流程　｜　提交与调度只创建异步任务，由 worker 执行　｜　验证范围与边界见 docs/测试报告.md"
    d.text((W / 2, 1270), footer, font=F(25), fill=MUTED, anchor="mm")
    save(img, "business-flow.png")


# ----------------------------------------------------------------------------
# 3. Entity relationship diagram: all 23 implemented SQLite business tables
# ----------------------------------------------------------------------------
def draw_er():
    W, H = 3300, 2440
    img = Image.new("RGB", (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    d.text((64, 42), "青河流域洪水预报系统（二期）· 领域实体关系图", font=F(56, True), fill=NAVY)
    d.text(
        (68, 130),
        "QH-DM-001 · v1.0 · 最终交付（已实施）　｜　按职责展示已落库的全部 23 张业务表　｜　外键 / 逻辑引用以 → 标注　｜　约束以 DDL 为准",
        font=F(28),
        fill=MUTED,
    )
    C_ID, C_DATA, C_CFG, C_OUT = "#475569", "#0F766E", "#4338CA", "#B45309"
    columns = [
        {
            "heading": "身份 / 审计 / 运维", "x": 60, "color": C_ID, "tables": [
                ("users", [
                    ("PK", "user_id"), (None, "username（UNIQUE）· role"),
                    (None, "password_hash · is_active"), (None, "created_at · last_login_at?"),
                ]),
                ("sessions", [
                    ("PK", "token_hash"), ("FK", "user_id → users"),
                    (None, "created_at · expires_at"), (None, "revoked_at?"),
                ]),
                ("idempotency_keys", [
                    ("PK/FK", "actor_user_id → users · scope · idem_key"),
                    (None, "request_sha256 · status_code"), (None, "response_json · headers_json"),
                    (None, "created_at"),
                ]),
                ("audit_logs", [
                    ("PK", "seq · audit_id（UNIQUE）"), ("FK", "actor_user_id? → users · actor_label"),
                    (None, "actor_role · action · occurred_at"), (None, "entity_type · entity_id"),
                    (None, "from_state? · to_state? · reason?"), (None, "details_json? · request_id"),
                    (None, "prev_hash? · entry_hash"),
                ]),
                ("notifications", [
                    ("PK", "notification_id · UNIQUE(event_type, entity_id)"), (None, "event_type · entity_type · entity_id"),
                    (None, "payload_json · created_at"), (None, "status · attempts · next_attempt_at?"),
                    (None, "last_attempt_at? · delivered_at? · last_error?"), (None, "delivered_channels_json"),
                ]),
            ],
        },
        {
            "heading": "原始资料 / 质控", "x": 867, "color": C_DATA, "tables": [
                ("events", [
                    ("PK", "event_id"), (None, "name · role · is_holdout"),
                    (None, "start_time · end_time · n_periods"), (None, "description"),
                ]),
                ("stations", [
                    ("PK", "station_code"), (None, "station_name · station_type"),
                    (None, "unit · display_order"),
                ]),
                ("data_batches", [
                    ("PK", "batch_id · UNIQUE(source_name, raw_sha256)"), ("FK", "event_id → events"),
                    (None, "source_name · raw_sha256"), (None, "status · imported_at · imported_by"),
                    (None, "observation_count · alert_count"),
                ]),
                ("observations", [
                    ("PK", "(batch_id, row_no, station_code)"), ("FK", "batch_id → data_batches"),
                    ("FK", "event_id → events · station_code → stations"), (None, "obs_time · value? · value_status"),
                    (None, "qc_status · raw_token"),
                ]),
                ("qc_alerts", [
                    ("PK", "alert_id"), ("FK", "batch_id → data_batches"),
                    (None, "event_id · obs_time? · station_code?"), (None, "column_name? · rule_code · severity"),
                    (None, "message · status · detected_at"), (None, "notified_at? · acknowledged_by? · acknowledged_at?"),
                    (None, "note? · notification_channels"),
                ]),
            ],
        },
        {
            "heading": "配置 / 方案 / 调度", "x": 1674, "color": C_CFG, "tables": [
                ("param_sets", [
                    ("PK", "(name, version)"), (None, "file_name · yaml_sha256"),
                    (None, "parameters_json"), (None, "provenance_json · registered_at"),
                ]),
                ("model_versions", [
                    ("PK", "(name, version)"), (None, "code_sha256 · baseline_path"),
                    (None, "registered_at"),
                ]),
                ("schemes", [
                    ("PK", "scheme_id"), ("FK", "model_name, model_version → model_versions"),
                    ("FK", "param_set_name, param_set_version → param_sets"), ("FK", "created_by → users"),
                    (None, "basin_id · name · schedule_mode"), (None, "status · revision · first_activated_at?"),
                    (None, "deactivated_at? · created_at"),
                ]),
                ("scheme_revisions", [
                    ("PK", "(scheme_id, revision)"), ("FK", "scheme_id → schemes"),
                    (None, "status · source_action · recorded_at"), (None, "snapshot_json"),
                ]),
                ("scheme_deletions", [
                    ("PK/FK", "scheme_id → schemes"), ("FK", "deleted_by → users"),
                    (None, "deleted_at · reason · request_id"),
                ]),
                ("scheme_schedules", [
                    ("PK/FK", "scheme_id → schemes"), ("FK", "source_event_id → events · created_by → users"),
                    (None, "schedule_mode · local_time · flood_start? · flood_end?"),
                    (None, "lead_periods · next_offset · next_due_at?"), (None, "state · terminal_reason? · created_at"),
                ]),
                ("schedule_runs", [
                    ("PK", "run_id · UNIQUE(scheme_id, scheduled_for)"), ("FK", "scheme_id → scheme_schedules"),
                    ("FK", "forecast_id? → forecasts"), (None, "scheduled_for · input_offset · status · reason? · created_at"),
                ]),
            ],
        },
        {
            "heading": "预报 / 产品", "x": 2481, "color": C_OUT, "tables": [
                ("input_snapshots", [
                    ("PK", "snapshot_id"), ("FK", "created_by → users"),
                    (None, "event_id? · snapshot_kind · created_at"), (None, "payload_json"),
                    (None, "payload_sha256（UNIQUE）"),
                ]),
                ("forecasts", [
                    ("PK", "forecast_id"), ("FK", "scheme_id → schemes · scheme_revision"),
                    ("FK", "snapshot_id → input_snapshots"), ("FK", "requested_by → users"),
                    ("FK", "replay_of_forecast_id? → forecasts"),
                    (None, "forecast_kind · priority · task_status · publish_status"),
                    (None, "attempt_count · created_at · started_at?"), (None, "finished_at? · duration_ms? · error_code? · error_retryable?"),
                    (None, "error_message? · state_end_json?"), (None, "audit_id · request_id"),
                    (None, "frozen_model_name · frozen_model_version"), (None, "frozen_param_set_name · frozen_param_set_version · frozen_yaml_sha256"),
                ]),
                ("initial_state_adjustments", [
                    ("PK", "adjustment_id"), ("FK", "forecast_id → forecasts · version"),
                    ("FK", "previous_snapshot_id → input_snapshots"), ("FK", "new_snapshot_id → input_snapshots · approved_by → users"),
                    (None, "before_json · after_json · reason"), (None, "approved_role · adjusted_at · request_id"),
                ]),
                ("forecast_points", [
                    ("PK/FK", "(forecast_id, period_index) → forecasts"), (None, "timestamp · rain_mm · evap_mm"),
                    (None, "observed_q_m3s? · sim_q_m3s"), (None, "q_in_m3s · qs_m3s · qi_m3s · qg_m3s"),
                    (None, "r_mm · e_mm · w_mm · s_mm"),
                ]),
                ("forecast_metrics", [
                    ("PK/FK", "forecast_id → forecasts"), (None, "dc? · rmse? · kge?"),
                    (None, "peak_obs_m3s? · peak_sim_m3s? · peak_err_pct?"), (None, "peak_time_err_h?"),
                    (None, "runoff_depth_obs_mm? · runoff_depth_sim_mm? · runoff_depth_err_pct?"), (None, "na_reason?"),
                ]),
                ("products", [
                    ("PK", "product_id"), ("FK", "forecast_id → forecasts（UNIQUE）"),
                    ("FK", "issued_by → users · issued_at"), (None, "content_json · content_sha256"),
                    (None, "opinion · audit_id（UNIQUE）"), ("FK", "supersedes_product_id? → products（自关联）"),
                ]),
            ],
        },
    ]
    NW, HEADER, ROW_H, PAD, V_GAP, TOP = 757, 52, 34, 22, 24, 242
    table_colors = {}
    bottom = TOP
    for col in columns:
        x, color = col["x"], col["color"]
        d.rounded_rectangle((x + 4, 184, x + 16, 220), radius=4, fill=color)
        d.text((x + 28, 183), col["heading"], font=F(31, True), fill=color)
        y = TOP
        for name, fields in col["tables"]:
            table_colors[name] = color
            h = HEADER + len(fields) * ROW_H + PAD
            d.rounded_rectangle((x, y + 6, x + NW, y + h + 6), radius=21, fill=SHADOW)
            d.rounded_rectangle((x, y, x + NW, y + h), radius=21, fill=WHITE, outline=color, width=3)
            d.rounded_rectangle((x + 2, y + 2, x + NW - 2, y + HEADER), radius=19, fill=color)
            d.rectangle((x + 2, y + 31, x + NW - 2, y + HEADER), fill=color)
            d.text((x + 21, y + 9), name, font=F(29, True), fill=WHITE)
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
                available = x + NW - tx - 16
                ff = fit_font(d, text, available, 25, 19)
                assert d.textlength(text, font=ff) <= available, f"ER field overflow in {name}: {text}"
                d.text((tx, yy), text, font=ff, fill=TEXT)
                yy += ROW_H
            y += h + V_GAP
        bottom = max(bottom, y - V_GAP)
    assert bottom < 2170, f"ER cards overflow: {bottom}"

    # Legend and traceability notes.
    ly = 2225
    d.line((64, ly - 34, W - 64, ly - 34), fill="#C4D1E0", width=2)
    legend = "读图：PK 主键 / 复合主键；FK 外键或逻辑引用；→ 指向父表；? 可空；· 分隔字段。四组按职责布局，外键关系以字段标注。"
    d.text((66, ly), legend, font=F(24), fill=MUTED)
    notes = [
        "注 1：23 张业务表的 DDL、CHECK、UNIQUE、部分唯一索引与不可变触发器见 src/qinghe/storage.py；本图列全部表及主要字段，索引与触发器未逐一展开。",
        "注 2：audit_logs.actor_user_id 可空（系统 / worker），actor_label、entity_type + entity_id 支持非用户主体与多态审计；forecasts、products 分别经 replay_of_forecast_id、supersedes_product_id 自关联。",
        "注 3：notifications 为本地通知箱；input_snapshots.event_id、qc_alerts.event_id 等是未声明外键的逻辑关联。状态机、来源与完整不变量见 docs/domain-model.md。",
    ]
    ny = ly + 47
    for note in notes:
        d.text((66, ny), note, font=fit_font(d, note, W - 132, 23, 18), fill=MUTED)
        ny += 37
    assert ny < H - 8, f"ER notes overflow: {ny}"
    print(f"ER layout: bottom={bottom}, notes_end={ny}, tables={len(table_colors)}")
    save(img, "er.png")


if __name__ == "__main__":
    draw_architecture()
    draw_business_flow()
    draw_er()

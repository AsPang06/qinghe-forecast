"""Generate the two as-built figures used by report v0.3 (chapters 4–5).

Only Pillow and Microsoft YaHei fonts are required. Figures describe the
2026-12-27 implementation in this repository, not a target deployment.
Run:  python tools/generate_phase27_diagrams.py
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "report" / "assets"
OUT.mkdir(parents=True, exist_ok=True)
REGULAR = r"C:\Windows\Fonts\msyh.ttc"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
INK, DEEP, TEAL = "#15313D", "#123B4A", "#0B6270"
MUTED, LINE, PALE, MINT, GOLD, PALE_GOLD, WHITE = "#536B75", "#657B91", "#F2F6F7", "#EAF4F3", "#B8892F", "#FBF5E8", "#FFFFFF"
BG = "#F7FAFA"


@lru_cache(None)
def F(size: int, bold: bool = False):
    return ImageFont.truetype(BOLD if bold else REGULAR, size)


def tw(d, text, font):
    return d.textlength(text, font=font)


def box(d, xy, title, lines, *, fill=WHITE, outline="#B9CDD1", title_color=TEAL, size=23, title_size=28, pad=20, radius=18):
    x0, y0, x1, y1 = xy
    d.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=3)
    d.text((x0 + pad, y0 + pad - 5), title, font=F(title_size, True), fill=title_color)
    y = y0 + pad + title_size + 17
    for line in lines:
        d.text((x0 + pad, y), line, font=F(size), fill=INK)
        y += size + 16
    return y


def arrow(d, a, b, color=LINE, width=4, head=15):
    d.line([a, b], fill=color, width=width)
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    p1 = (b[0] - head * math.cos(ang - 0.45), b[1] - head * math.sin(ang - 0.45))
    p2 = (b[0] - head * math.cos(ang + 0.45), b[1] - head * math.sin(ang + 0.45))
    d.polygon([b, p1, p2], fill=color)


def architecture():
    W, H = 1900, 1230
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((70, 40), "12/27 实际落地架构：一个应用进程、一个模型进程、两库隔离", font=F(42, True), fill=DEEP)
    d.text((72, 102), "本图只画已接通并经真实 HTTP 验证的路径；尚无容器编排、反向代理、消息队列、签发产品或调度器。", font=F(23), fill=MUTED)
    # Browser
    box(d, (70, 180, 440, 810), "浏览器 · 原生工作台", [
        "web/index.html", "app.js · style.css",
        "由 App 的 /ui/ 托管", "无需构建工具或外网依赖",
        "", "登录 · 角色提示 · 登出",
        "方案登记 / 激活 / 切换 / 回滚", "起报 · 状态筛选 · 详情轮询",
        "原生 SVG 过程线 + 雨量柱", "JSON / CSV 导出 · 快照回放",
    ], title_size=30, size=22)
    # App container
    d.rounded_rectangle((540, 168, 1240, 990), radius=22, fill="#E8F2F1", outline=TEAL, width=4)
    d.text((568, 188), "App 进程 · FastAPI（单实例，uvicorn）", font=F(32, True), fill=DEEP)
    d.text((568, 234), "session token → actor → 角色守卫 · 统一错误信封 + request_id", font=F(19), fill=MUTED)
    mods = [
        ("接口层 · api.py", ["登录/登出、方案/预报/审计/导出路由", "Lifespan 启动后台线程；/ui/ 托管静态页"], MINT),
        ("领域治理 · governance.py", ["方案登记；事务化激活 / 停用 / 回滚", "单活动部分唯一索引、revision 快照、幂等响应"], WHITE),
        ("预报编排 · forecasting.py", ["冻结输入快照；参数与模型只存版本引用", "任务状态、过程点/指标、详情、导出与回放"], WHITE),
    ]
    ys = 278
    for title, lines, fill in mods:
        box(d, (566, ys, 1214, ys + 146), title, lines, fill=fill, size=21, title_size=26, pad=16)
        ys += 172
    box(d, (566, 794, 1214, 964), "后台执行线程 · ForecastWorker", [
        "唤醒 → 原子 claim queued → 调模型服务 → 轮询 job",
        "校验完整点集/指标后一次事务落库；失败保留脱敏原因",
        "启动时恢复：遗留 running 标为失败，不交付半成品",
    ], fill=PALE_GOLD, outline="#D9C28D", title_color="#7A5713", size=21, title_size=26, pad=16)
    # App DB
    box(d, (1320, 180, 1840, 500), "应用库 · app.sqlite3", [
        "SQLite · WAL · foreign_keys=ON",
        "旧数据 9 表 + 12/27 新增 8 表 = 17 表",
        "schemes → scheme_revisions → forecasts",
        "input_snapshots / forecast_points / metrics",
        "idempotency_keys / audit_logs（哈希链）",
        "19 个不可变触发器；无通用 SQL 接口",
    ], size=22, title_size=30)
    # Model DB (owned by model service)
    box(d, (1320, 770, 1840, 1090), "模型库 · model.sqlite3（独立）", [
        "只由模型服务打开，App 不共享该连接",
        "异步 job 队列 + 幂等请求摘要",
        "queued → running → finished / failed",
        "冻结参数经校验后载入 XAJ 内核",
        "同进程 asyncio 队列执行，非外部消息队列",
    ], fill=PALE_GOLD, outline="#D9C28D", title_color="#7A5713", size=22, title_size=28)
    # Arrows
    arrow(d, (440, 440), (540, 440), color=TEAL, width=5)
    arrow(d, (540, 505), (440, 505), color=GOLD, width=5)
    d.text((475, 400), "HTTP", font=F(19, True), fill=TEAL)
    d.text((485, 514), "响应", font=F(19, True), fill=GOLD)
    arrow(d, (1240, 340), (1320, 340), color=TEAL, width=5)
    # Model service below app
    d.rounded_rectangle((500, 1030, 1300, 1178), radius=18, fill=WHITE, outline="#D9C28D", width=3)
    d.text((526, 1044), "模型服务 · FastAPI（独立进程 + 内嵌 asyncio 队列）", font=F(26, True), fill="#7A5713")
    d.text((526, 1086), "POST /api/v1/models/xaj/run · GET …/jobs/{job_id} · 校验 X-Internal-Token", font=F(20), fill=INK)
    d.text((526, 1121), "只接受版本引用；校验通过后调用复用的一期 XAJ 内核，返回逐时段结果与末状态", font=F(20), fill=INK)
    arrow(d, (1150, 964), (1150, 1030), color="#7A5713", width=5)
    d.text((1115, 988), "内部 HTTP", font=F(19, True), fill="#7A5713")
    # model service owns model db: elbow to the right of db
    pts = [(1300, 1125), (1872, 1125), (1872, 1092)]
    d.line(pts, fill="#7A5713", width=4)
    arrow(d, (1872, 1125), (1872, 1092), color="#7A5713", width=4)
    d.text((1540, 1131), "模型服务独占模型库", font=F(19, True), fill="#7A5713")
    d.text((70, 1192), "证据：scripts/smoke_day27.py、scripts/ui_smoke_day27.mjs；_evidence/2026-12-27/ 的 HTTP 与 UI 实测记录。", font=F(19), fill=MUTED)
    im.save(OUT / "fig5-1-actual-architecture-phase27.png")


def sequence():
    W, H = 1900, 1800
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((70, 40), "起报主流程时序：界面选中方案 → 一键起报 → 过程线与指标可见", font=F(42, True), fill=DEEP)
    d.text((72, 102), "12/27 已实跑的成功路径；编号是一次 HTTP 往返或持久化动作，自上而下发生。图为实际实现，不代表签发/更正已实现。", font=F(23), fill=MUTED)
    xs = [190, 540, 920, 1280, 1660]
    names = ["浏览器工作台", "App API / 领域层", "app.sqlite3", "ForecastWorker", "模型服务 xaj"]
    subs = ["原生 JS + SVG", "FastAPI :app_port", "单文件事务库", "应用内后台线程", ":model_port"]
    colors = [TEAL, DEEP, TEAL, "#7A5713", "#7A5713"]
    for x, n, s, c in zip(xs, names, subs, colors):
        d.rounded_rectangle((x - 140, 150, x + 140, 230), radius=16, fill=WHITE, outline=c, width=3)
        f = F(25, True)
        d.text((x - tw(d, n, f) / 2, 160), n, font=f, fill=c)
        f2 = F(19)
        d.text((x - tw(d, s, f2) / 2, 197), s, font=f2, fill=MUTED)
    for x in xs:
        yy = 234
        while yy < 1510:
            d.line([(x, yy), (x, min(yy + 12, 1510))], fill="#A9BEC4", width=3)
            yy += 24
    steps = [
        (300, 190, 540, TEAL, "1  选择活动方案，点击“一键起报”：POST /forecasts", "X-Role=forecaster · Idempotency-Key · event_id；仅提交事件与方案，不接受客户端参数值"),
        (398, 540, 920, TEAL, "2  读取活动方案 / 参数集 / 模型版本；冻结输入快照", "同一事务：input_snapshots + forecasts(queued) + audit FORECAST_REQUESTED + 幂等响应缓存"),
        (496, 540, 190, GOLD, "3  202 已受理：forecast_id、task_status=queued、request_id", "界面显示“排队/计算中”，不把提交受理当成功；失败响应使用统一错误信封"),
        (594, 540, 1280, "#7A5713", "4  worker 被唤醒，原子 claim：条件更新 queued → running", "读取冻结的雨量、蒸发、初始状态及参数/模型版本引用；attempt_count 递增"),
        (692, 1280, 1660, "#7A5713", "5  POST /api/v1/models/xaj/run（仅内部网络路径，X-Internal-Token）", "params 只用 name/version 引用冻结参数集；request_id 为 qhm-{forecast_id}，支持模型侧幂等"),
        (790, 1660, 1280, "#7A5713", "6  202 Accepted：异步 job（模型进程内 asyncio 队列执行）", "一期 XAJ 内核原样复用；返回 job_id / status_url；计算不占用 App 请求线程"),
        (888, 1280, 920, "#7A5713", "7  以 GET …/jobs/{job_id} 轮询，受总超时约束", "queued/running → succeeded 或 failed；断连、超时、非法响应均转成脱敏的失败状态"),
        (986, 1660, 1280, "#7A5713", "8  成功 job 返回逐时段模拟/实测流量、分项通量和 state_end", "服务端校验时段数、有限性、非负性后才接受；不把半截点集落库"),
        (1084, 1280, 540, "#7A5713", "9  成功结果一次事务落库", "forecast_points(40) + forecast_metrics + forecasts(succeeded) + state_end + audit FORECAST_SUCCEEDED"),
        (1182, 190, 540, TEAL, "10  GET /forecasts/{id}（界面轮询或打开记录）", "列表在 queued/running 时继续轮询；succeeded 后才展示过程线和指标"),
        (1280, 540, 190, GOLD, "11  200：7 项指标 + 40 个过程点 + 方案/快照版本 + 审计信息", "原生 SVG：模拟 vs 实测过程线 + 顶部倒挂雨量柱；逐时段点表；失败/无实测的指标口径受控"),
        (1378, 190, 540, TEAL, "12  GET …/export · POST …/replay（同一冻结快照的新任务）", "导出 CSV 带 BOM、40 行与详情一致；回放保存 replay_of_forecast_id，不复用旧结果、不覆盖源记录"),
    ]
    for y, a, b, c, title, sub in steps:
        # clear label band above the arrow so dashed lifelines do not touch text
        d.rectangle((70, y - 72, 1840, y - 6), fill=BG)
        d.text((90, y - 69), title, font=F(25, True), fill=c)
        d.text((90, y - 35), sub, font=F(21), fill=MUTED)
        arrow(d, (a, y), (b, y), color=c, width=5)
    # Footer facts box
    d.rectangle((60, 1520, 1850, 1740), fill=BG)
    d.rounded_rectangle((70, 1535, 1840, 1695), radius=16, fill=PALE_GOLD, outline="#D9C28D", width=2)
    d.text((94, 1550), "失败、恢复与回放口径", font=F(26, True), fill="#7A5713")
    d.text((94, 1593), "· 模型超时 / 拒绝 / 不可用或结果非法：只保留脱敏的 error_code、error_message 与 failed，不写半截点集；应用重启时将遗留 running 标为失败。", font=F(21), fill=INK)
    d.text((94, 1628), "· 快照回放创建新的 forecast，replay_of_forecast_id 指向源预报，冻结同一输入与方案修订；同样经 worker 异步执行，审计记 FORECAST_REPLAYED。", font=F(21), fill=INK)
    d.text((94, 1663), "· 草稿退回、签发产品、更正与调度器不在 12/27 范围；本图不把目标状态机画成已实现功能。", font=F(21), fill=INK)
    d.text((70, 1742), "证据：scripts/smoke_day27.py；scripts/ui_smoke_day27.mjs；_evidence/2026-12-27/http-e2e.json、ui-e2e.json。", font=F(20), fill=MUTED)
    im.save(OUT / "fig5-2-forecast-sequence-phase27.png")


if __name__ == "__main__":
    architecture()
    sequence()
    for p in sorted(OUT.glob("fig5-*phase27.png")):
        print(p, p.stat().st_size)

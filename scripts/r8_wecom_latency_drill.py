"""R8 真实值班群告警与 5 分钟时延验证（企业微信群机器人）。

启动应用（开启收件 worker + 企业微信 webhook），向 inbox 投放真实质控异常 CSV，
记录「投放 → 检测/入库/告警创建 → 首次发送成功」各时间戳并计算端到端时延。
企业微信 webhook 密钥只从环境变量 QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL 读取，
脚本与结果均不回显、不落盘真实密钥。

用法：
  export QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL='https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...'
  python -X utf8 scripts/r8_wecom_latency_drill.py
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "r8-wecom-internal-token-not-for-production"
BOOTSTRAP = "R8-wecom-bootstrap-pass"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def to_ms(value: str) -> int:
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", default=str(ROOT / "_probe" / "r8_wecom"))
    parser.add_argument("--evidence-dir", default=str(ROOT / "_evidence" / "r8-wecom-latency"))
    parser.add_argument("--qc-csv", default=str(ROOT / "tests" / "data" / "qc" / "event1_负值.csv"))
    parser.add_argument("--timeout", type=float, default=60.0, help="等待告警投递的最长秒数")
    args = parser.parse_args()

    wecom_url = os.environ.get("QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL", "").strip()
    if not wecom_url:
        print("缺少环境变量 QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL", file=sys.stderr)
        return 2

    work = Path(args.work_dir).resolve()
    evidence = Path(args.evidence_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)
    inbox = work / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for name in ("app.sqlite3", "app.sqlite3-wal", "app.sqlite3-shm", "notifications.jsonl"):
        path = work / name
        if path.exists():
            path.unlink()
    for leftover in inbox.glob("*.csv"):
        leftover.unlink()

    app_port = free_port()
    app_db = work / "app.sqlite3"
    env = os.environ.copy()
    env.update(
        PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
        QINGHE_BIND_HOST="127.0.0.1", QINGHE_INTERNAL_TOKEN=TOKEN, QINGHE_BOOTSTRAP_PASSWORD=BOOTSTRAP,
        QINGHE_APP_DB_PATH=str(app_db), QINGHE_PASSWORD_ITERATIONS="1000", QINGHE_LOG_LEVEL="warning",
        QINGHE_SESSION_TTL_MINUTES="30",
        # R8 只验证收件→告警→通知→企业微信链路；关闭预报/调度线程，加快收件轮询。
        QINGHE_FORECAST_WORKER_ENABLED="false", QINGHE_SCHEDULE_WORKER_ENABLED="false",
        QINGHE_OPERATIONS_WORKER_ENABLED="true", QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS="1",
        QINGHE_QC_INBOX_DIR=str(inbox), QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL=wecom_url,
        QINGHE_NOTIFICATION_RETRY_SECONDS="2",
    )
    log_fd = open(work / "app.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-m", "uvicorn", "qinghe.api:create_app", "--factory", "--port", str(app_port), "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=log_fd, stderr=subprocess.STDOUT,
    )

    result: dict = {
        "date": datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat(),
        "kind": "r8-wecom-latency-drill", "started_at": now_iso(),
        "wecom_url_redacted": re_redact(wecom_url), "pass": False,
    }
    try:
        # 等应用就绪（数据库与收件 worker 已启动）。
        ready_at = 0.0
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                import httpx
                httpx.get(f"http://127.0.0.1:{app_port}/health", timeout=2.0)
                ready_at = time.monotonic()
                break
            except Exception:
                time.sleep(0.2)
        if not ready_at:
            raise RuntimeError("应用未在 30 秒内就绪")

        # 让启动引导的质控样例通知先投递一轮，避免与本次投放混淆。
        time.sleep(3.0)

        source = Path(args.qc_csv).resolve()
        target = inbox / "event1_负值.csv"
        shutil.copyfile(source, target)
        t_drop = now_iso()
        result["t_drop"] = t_drop

        alert = None
        notification = None
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            with sqlite3.connect(str(app_db)) as conn:
                conn.row_factory = sqlite3.Row
                batch = conn.execute(
                    "SELECT * FROM data_batches WHERE source_name='inbox/event1' ORDER BY imported_at DESC LIMIT 1"
                ).fetchone()
                if batch and batch["imported_at"] >= t_drop:
                    alert = conn.execute(
                        "SELECT * FROM qc_alerts WHERE batch_id=? ORDER BY detected_at LIMIT 1", (batch["batch_id"],)
                    ).fetchone()
                    if alert and alert["notified_at"]:
                        notification = conn.execute(
                            "SELECT * FROM notifications WHERE entity_type='qc_alert' AND entity_id=? AND status='delivered' ORDER BY delivered_at LIMIT 1",
                            (alert["alert_id"],),
                        ).fetchone()
                        if notification:
                            break
            time.sleep(0.3)

        if alert is None or notification is None:
            raise RuntimeError("超时未观察到投放的质控异常被检测并成功投递")

        result.update({
            "batch_id": alert["batch_id"],
            "alert_id": alert["alert_id"],
            "rule_code": alert["rule_code"], "severity": alert["severity"],
            "detected_at": alert["detected_at"],
            "imported_at": batch["imported_at"],
            "notification_created_at": notification["created_at"],
            "delivered_at": notification["delivered_at"],
            "delivered_channels": json.loads(notification["delivered_channels_json"] or "[]"),
        })
        latency_ms = {
            "drop_to_detect_ms": to_ms(alert["detected_at"]) - to_ms(t_drop),
            "detect_to_first_send_ms": to_ms(notification["delivered_at"]) - to_ms(alert["detected_at"]),
            "drop_to_first_send_ms": to_ms(notification["delivered_at"]) - to_ms(t_drop),
        }
        result["latency_ms"] = latency_ms
        result["latency_seconds"] = {k.replace("_ms", "_s"): round(v / 1000, 3) for k, v in latency_ms.items()}
        result["under_5_minutes"] = latency_ms["drop_to_first_send_ms"] <= 300_000
        result["pass"] = result["under_5_minutes"] and "wecom" in result["delivered_channels"]
        result["finished_at"] = now_iso()
    except Exception as exc:
        result["failure"] = str(exc)
        result["finished_at"] = now_iso()
        print(f"R8_DRILL_FAILED: {exc}", file=sys.stderr)
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        log_fd.close()

    (evidence / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (evidence / "latency-table.md").write_text(latency_table(result), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("R8_LATENCY_OK" if result["pass"] else "R8_LATENCY_FAILED")
    return 0 if result["pass"] else 1


def re_redact(url: str) -> str:
    import re
    return re.sub(r"(key=)[^&\s]+", r"\1***", url)


def latency_table(result: dict) -> str:
    lat = result.get("latency_ms", {})
    return (
        "| 阶段 | 原始时间戳 | 说明 |\n"
        "|---|---|---|\n"
        f"| 投放异常 CSV | {result.get('t_drop', '—')} | 向 inbox 写入 event1_负值.csv |\n"
        f"| 检测/入库/告警创建 | {result.get('detected_at', '—')} | qc_alerts.detected_at（= data_batches.imported_at） |\n"
        f"| 首次发送成功 | {result.get('delivered_at', '—')} | notifications.delivered_at（企业微信 wecom 渠道） |\n"
        f"| 端到端时延 | {lat.get('drop_to_first_send_ms', '—')} ms | 投放 → 群内可见 |\n"
        f"| 其中 检测→首次发送 | {lat.get('detect_to_first_send_ms', '—')} ms | 通知创建 + 投递 |\n"
    )


if __name__ == "__main__":
    raise SystemExit(main())

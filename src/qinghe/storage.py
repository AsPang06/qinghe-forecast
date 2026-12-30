"""应用库：原始观测、黄金批次与质控告警的持久化。

黄金数据集是可重复导入的只读种子。每次导入仍创建新批次并保留原始
观测；旧批次不会被覆盖。质控告警与批次同事务写入，重导入幂等。
"""
from __future__ import annotations

import csv
import hashlib
import math
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ROOT
from .timeutil import now_utc, parse_local_minute

GOLDEN_DIR = ROOT / "data" / "golden"
DEFAULT_APP_DB = ROOT / "var" / "qinghe-app.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  user_id TEXT PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('forecaster','chief','admin','inspector')),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
  created_at TEXT NOT NULL,
  last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(user_id),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  role TEXT NOT NULL,
  start_time TEXT NOT NULL,
  end_time TEXT NOT NULL,
  n_periods INTEGER NOT NULL,
  is_holdout INTEGER NOT NULL DEFAULT 0,
  description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS stations (
  station_code TEXT PRIMARY KEY,
  station_name TEXT NOT NULL,
  station_type TEXT NOT NULL CHECK(station_type IN ('rainfall','areal_rain','evap','outlet')),
  unit TEXT NOT NULL,
  display_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS data_batches (
  batch_id TEXT PRIMARY KEY,
  event_id TEXT NOT NULL REFERENCES events(event_id),
  source_name TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('passed','warning','quarantined')),
  imported_at TEXT NOT NULL,
  imported_by TEXT NOT NULL,
  observation_count INTEGER NOT NULL,
  alert_count INTEGER NOT NULL,
  UNIQUE(source_name, raw_sha256)
);
CREATE TABLE IF NOT EXISTS observations (
  batch_id TEXT NOT NULL REFERENCES data_batches(batch_id),
  event_id TEXT NOT NULL REFERENCES events(event_id),
  row_no INTEGER NOT NULL,
  obs_time TEXT NOT NULL,
  station_code TEXT NOT NULL REFERENCES stations(station_code),
  value REAL,
  value_status TEXT NOT NULL CHECK(value_status IN ('observed','missing','suspect')),
  qc_status TEXT NOT NULL CHECK(qc_status IN ('pending','passed','warning','rejected')),
  raw_token TEXT NOT NULL,
  PRIMARY KEY(batch_id, row_no, station_code)
);
CREATE INDEX IF NOT EXISTS ix_observations_series ON observations(batch_id, station_code, obs_time, row_no);
CREATE TABLE IF NOT EXISTS qc_alerts (
  alert_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL REFERENCES data_batches(batch_id),
  event_id TEXT,
  obs_time TEXT,
  station_code TEXT,
  column_name TEXT,
  rule_code TEXT NOT NULL CHECK(rule_code IN ('missing_value','negative_value','time_regression','interval_violation','schema_violation','range_violation','jump_violation')),
  severity TEXT NOT NULL CHECK(severity IN ('P1','P2')),
  message TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','acknowledged','closed')),
  detected_at TEXT NOT NULL,
  notified_at TEXT,
  acknowledged_by TEXT,
  acknowledged_at TEXT,
  note TEXT,
  notification_channels TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS ix_qc_alerts_batch ON qc_alerts(batch_id);
CREATE INDEX IF NOT EXISTS ix_qc_alerts_event ON qc_alerts(event_id, detected_at);
-- ---------------------------------------------------------------------------
-- 二期业务表（核心业务贯通阶段）：方案、不可变快照、预报任务/结果、幂等与只追加审计。
-- 所有时间戳均为 UTC ISO-8601；业务展示由前端转换为北京时间。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS schemes (
  scheme_id TEXT PRIMARY KEY,
  basin_id TEXT NOT NULL,
  name TEXT NOT NULL,
  model_name TEXT NOT NULL,
  model_version TEXT NOT NULL,
  param_set_name TEXT NOT NULL,
  param_set_version TEXT NOT NULL,
  schedule_mode TEXT NOT NULL CHECK(schedule_mode IN ('manual','daily','flood_season','custom')),
  status TEXT NOT NULL CHECK(status IN ('draft','active','inactive')),
  revision INTEGER NOT NULL CHECK(revision >= 1),
  created_by TEXT NOT NULL REFERENCES users(user_id),
  created_at TEXT NOT NULL,
  first_activated_at TEXT,
  deactivated_at TEXT,
  FOREIGN KEY(model_name, model_version) REFERENCES model_versions(name, version),
  FOREIGN KEY(param_set_name, param_set_version) REFERENCES param_sets(name, version)
);
-- 一个流域任一时刻至多一个当前生效方案，由数据库部分唯一索引兜底。
CREATE UNIQUE INDEX IF NOT EXISTS ux_schemes_one_active ON schemes(basin_id) WHERE status='active';
CREATE INDEX IF NOT EXISTS ix_schemes_basin_status ON schemes(basin_id, status);
-- 方案删除墓碑：只隐藏从未产生预报/调度结果的草稿或已停用方案；原行、修订和审计保留。
CREATE TABLE IF NOT EXISTS scheme_deletions (
  scheme_id TEXT PRIMARY KEY REFERENCES schemes(scheme_id),
  deleted_by TEXT NOT NULL REFERENCES users(user_id),
  deleted_at TEXT NOT NULL,
  reason TEXT NOT NULL,
  request_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scheme_revisions (
  scheme_id TEXT NOT NULL REFERENCES schemes(scheme_id),
  revision INTEGER NOT NULL CHECK(revision >= 1),
  status TEXT NOT NULL CHECK(status IN ('draft','active','inactive')),
  snapshot_json TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  source_action TEXT NOT NULL,
  PRIMARY KEY(scheme_id, revision)
);
-- 二期补强：非手工方案的调度定义与冻结来源。定义随方案创建，调度游标单独持久化。
CREATE TABLE IF NOT EXISTS scheme_schedules (
  scheme_id TEXT PRIMARY KEY REFERENCES schemes(scheme_id),
  schedule_mode TEXT NOT NULL CHECK(schedule_mode IN ('daily','flood_season')),
  local_time TEXT NOT NULL,
  flood_start TEXT,
  flood_end TEXT,
  source_event_id TEXT NOT NULL REFERENCES events(event_id),
  lead_periods INTEGER NOT NULL CHECK(lead_periods >= 1),
  next_offset INTEGER NOT NULL DEFAULT 0 CHECK(next_offset >= 0),
  next_due_at TEXT,
  state TEXT NOT NULL DEFAULT 'waiting' CHECK(state IN ('waiting','exhausted','blocked')),
  terminal_reason TEXT,
  created_by TEXT NOT NULL REFERENCES users(user_id),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schedule_runs (
  run_id TEXT PRIMARY KEY,
  scheme_id TEXT NOT NULL REFERENCES scheme_schedules(scheme_id),
  scheduled_for TEXT NOT NULL,
  forecast_id TEXT REFERENCES forecasts(forecast_id),
  input_offset INTEGER NOT NULL CHECK(input_offset >= 0),
  status TEXT NOT NULL CHECK(status IN ('created','skipped')),
  reason TEXT,
  created_at TEXT NOT NULL,
  UNIQUE(scheme_id, scheduled_for)
);
CREATE INDEX IF NOT EXISTS ix_schedule_runs_scheme ON schedule_runs(scheme_id, input_offset);
CREATE TABLE IF NOT EXISTS initial_state_adjustments (
  adjustment_id TEXT PRIMARY KEY,
  forecast_id TEXT NOT NULL REFERENCES forecasts(forecast_id),
  version INTEGER NOT NULL CHECK(version >= 1),
  previous_snapshot_id TEXT NOT NULL REFERENCES input_snapshots(snapshot_id),
  new_snapshot_id TEXT NOT NULL REFERENCES input_snapshots(snapshot_id),
  before_json TEXT NOT NULL,
  after_json TEXT NOT NULL,
  reason TEXT NOT NULL,
  approved_by TEXT NOT NULL REFERENCES users(user_id),
  approved_role TEXT NOT NULL,
  adjusted_at TEXT NOT NULL,
  request_id TEXT NOT NULL,
  UNIQUE(forecast_id, version)
);
CREATE INDEX IF NOT EXISTS ix_initial_state_adjustments_forecast ON initial_state_adjustments(forecast_id, version);
CREATE TABLE IF NOT EXISTS input_snapshots (
  snapshot_id TEXT PRIMARY KEY,
  event_id TEXT,
  snapshot_kind TEXT NOT NULL CHECK(snapshot_kind IN ('event','window')),
  created_by TEXT NOT NULL REFERENCES users(user_id),
  created_at TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  payload_sha256 TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS ix_input_snapshots_event ON input_snapshots(event_id, created_at);
CREATE TABLE IF NOT EXISTS forecasts (
  forecast_id TEXT PRIMARY KEY,
  scheme_id TEXT NOT NULL REFERENCES schemes(scheme_id),
  scheme_revision INTEGER NOT NULL CHECK(scheme_revision >= 1),
  snapshot_id TEXT NOT NULL REFERENCES input_snapshots(snapshot_id),
  forecast_kind TEXT NOT NULL CHECK(forecast_kind IN ('historical_replay','operational')),
  priority TEXT NOT NULL CHECK(priority IN ('normal','urgent')),
  task_status TEXT NOT NULL CHECK(task_status IN ('queued','running','succeeded','failed')),
  publish_status TEXT NOT NULL DEFAULT 'draft' CHECK(publish_status IN ('draft','returned','issued')),
  replay_of_forecast_id TEXT REFERENCES forecasts(forecast_id),
  requested_by TEXT NOT NULL REFERENCES users(user_id),
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  attempt_count INTEGER NOT NULL DEFAULT 1 CHECK(attempt_count >= 1),
  duration_ms REAL CHECK(duration_ms IS NULL OR duration_ms >= 0),
  error_code TEXT,
  error_message TEXT,
  error_retryable INTEGER CHECK(error_retryable IS NULL OR error_retryable IN (0,1)),
  state_end_json TEXT,
  audit_id TEXT NOT NULL,
  request_id TEXT NOT NULL,
  frozen_model_name TEXT NOT NULL,
  frozen_model_version TEXT NOT NULL,
  frozen_param_set_name TEXT NOT NULL,
  frozen_param_set_version TEXT NOT NULL,
  frozen_yaml_sha256 TEXT NOT NULL,
  CHECK((task_status='failed') = (error_code IS NOT NULL)),
  CHECK((task_status='succeeded') = (state_end_json IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_forecasts_created ON forecasts(created_at DESC);
CREATE INDEX IF NOT EXISTS ix_forecasts_status ON forecasts(task_status, priority, created_at);
CREATE INDEX IF NOT EXISTS ix_forecasts_scheme ON forecasts(scheme_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_forecasts_snapshot ON forecasts(snapshot_id);
CREATE TABLE IF NOT EXISTS forecast_points (
  forecast_id TEXT NOT NULL REFERENCES forecasts(forecast_id),
  period_index INTEGER NOT NULL CHECK(period_index >= 0),
  timestamp TEXT NOT NULL,
  rain_mm REAL NOT NULL,
  evap_mm REAL NOT NULL,
  observed_q_m3s REAL,
  sim_q_m3s REAL NOT NULL,
  q_in_m3s REAL NOT NULL,
  qs_m3s REAL NOT NULL,
  qi_m3s REAL NOT NULL,
  qg_m3s REAL NOT NULL,
  r_mm REAL NOT NULL,
  e_mm REAL NOT NULL,
  w_mm REAL NOT NULL,
  s_mm REAL NOT NULL,
  PRIMARY KEY(forecast_id, period_index)
);
CREATE TABLE IF NOT EXISTS forecast_metrics (
  forecast_id TEXT PRIMARY KEY REFERENCES forecasts(forecast_id),
  dc REAL,
  rmse REAL,
  kge REAL,
  peak_obs_m3s REAL,
  peak_sim_m3s REAL,
  peak_err_pct REAL,
  peak_time_err_h REAL,
  runoff_depth_obs_mm REAL,
  runoff_depth_sim_mm REAL,
  runoff_depth_err_pct REAL,
  na_reason TEXT
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
  actor_user_id TEXT NOT NULL REFERENCES users(user_id),
  scope TEXT NOT NULL,
  idem_key TEXT NOT NULL,
  request_sha256 TEXT NOT NULL,
  status_code INTEGER NOT NULL,
  response_json TEXT NOT NULL,
  headers_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY(actor_user_id, scope, idem_key)
);
CREATE TABLE IF NOT EXISTS audit_logs (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  audit_id TEXT NOT NULL UNIQUE,
  occurred_at TEXT NOT NULL,
  actor_user_id TEXT REFERENCES users(user_id),
  actor_label TEXT NOT NULL,
  actor_role TEXT,
  action TEXT NOT NULL CHECK(action IN (
    'SCHEME_CREATED','SCHEME_ACTIVATED','SCHEME_DEACTIVATED','SCHEME_ROLLED_BACK','SCHEME_DELETED',
    'PARAM_SET_REGISTERED','ROLLOUT_STARTED','ROLLOUT_PERCENT_CHANGED','ROLLOUT_PROMOTED','ROLLOUT_ROLLED_BACK',
    'FORECAST_REQUESTED','FORECAST_SUCCEEDED','FORECAST_FAILED','FORECAST_REPLAYED','FORECAST_INITIAL_STATE_ADJUSTED',
    'FORECAST_RETURNED','PRODUCT_ISSUED','PRODUCT_CORRECTION_ISSUED','QC_ALERT_ACKNOWLEDGED',
    'FLOOD_WARNING_ACKNOWLEDGED'
  )),
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  from_state TEXT,
  to_state TEXT,
  reason TEXT,
  details_json TEXT,
  request_id TEXT NOT NULL,
  prev_hash TEXT,
  entry_hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_occurred ON audit_logs(occurred_at DESC, seq DESC);
CREATE INDEX IF NOT EXISTS ix_audit_entity ON audit_logs(entity_type, entity_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_audit_actor ON audit_logs(actor_user_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_audit_action ON audit_logs(action, occurred_at);
-- 业务闭环阶段 C4：只增不改的正式产品和线性更正链。仅保存冻结内容，不从当前方案回填。
CREATE TABLE IF NOT EXISTS products (
  product_id TEXT PRIMARY KEY,
  forecast_id TEXT NOT NULL UNIQUE REFERENCES forecasts(forecast_id),
  content_json TEXT NOT NULL,
  content_sha256 TEXT NOT NULL CHECK(length(content_sha256)=64),
  issued_by TEXT NOT NULL REFERENCES users(user_id),
  issued_at TEXT NOT NULL,
  opinion TEXT NOT NULL,
  supersedes_product_id TEXT REFERENCES products(product_id),
  audit_id TEXT NOT NULL UNIQUE
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_products_one_successor
  ON products(supersedes_product_id) WHERE supersedes_product_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_products_issued_at ON products(issued_at DESC);
CREATE INDEX IF NOT EXISTS ix_products_lineage ON products(product_id, supersedes_product_id);
-- 业务闭环阶段 C5：通知先入箱后投递；失败保留重试时间与最近错误，不伪造已送达。
CREATE TABLE IF NOT EXISTS notifications (
  notification_id TEXT PRIMARY KEY,
  event_type TEXT NOT NULL CHECK(event_type IN ('product_issued','qc_alert','forecast_failed','flood_warning')),
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','delivered','failed')),
  attempts INTEGER NOT NULL DEFAULT 0,
  last_attempt_at TEXT,
  delivered_at TEXT,
  next_attempt_at TEXT,
  last_error TEXT,
  delivered_channels_json TEXT NOT NULL DEFAULT '[]',
  UNIQUE(event_type,entity_id)
);
CREATE INDEX IF NOT EXISTS ix_notifications_due ON notifications(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS ix_notifications_entity ON notifications(entity_type, entity_id);
-- O2：超警自动判别记录。由预报成功事务写入不可删除的告警行，并按最高超阈值级别
-- 同事务写入通知箱；确认只更新处置字段，预报/过程线/产品不被改写。
CREATE TABLE IF NOT EXISTS flood_warnings (
  warning_id TEXT PRIMARY KEY,
  source_kind TEXT NOT NULL CHECK(source_kind IN ('forecast','observation')),
  source_id TEXT NOT NULL,
  event_id TEXT,
  forecast_id TEXT REFERENCES forecasts(forecast_id),
  station_code TEXT NOT NULL,
  metric TEXT NOT NULL CHECK(metric IN ('flow_m3s')),
  level_code TEXT NOT NULL,
  level_name TEXT NOT NULL,
  severity TEXT NOT NULL CHECK(severity IN ('P1','P2')),
  threshold REAL NOT NULL CHECK(threshold > 0),
  peak_value REAL NOT NULL CHECK(peak_value >= 0),
  triggered_at TEXT NOT NULL,
  periods_exceeded INTEGER NOT NULL CHECK(periods_exceeded >= 1),
  message TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','acknowledged','closed')),
  detected_at TEXT NOT NULL,
  notified_at TEXT,
  acknowledged_by TEXT REFERENCES users(user_id),
  acknowledged_at TEXT,
  note TEXT,
  notification_channels TEXT NOT NULL DEFAULT '[]',
  UNIQUE(source_kind, source_id, station_code, metric, level_code)
);
CREATE INDEX IF NOT EXISTS ix_flood_warnings_detected ON flood_warnings(detected_at DESC, warning_id DESC);
CREATE INDEX IF NOT EXISTS ix_flood_warnings_event ON flood_warnings(event_id, detected_at DESC);
CREATE TRIGGER IF NOT EXISTS flood_warnings_no_delete BEFORE DELETE ON flood_warnings
BEGIN SELECT RAISE(ABORT, 'flood warnings are retained'); END;

CREATE TABLE IF NOT EXISTS param_sets (
  name TEXT NOT NULL,
  version TEXT NOT NULL,
  file_name TEXT NOT NULL,
  yaml_sha256 TEXT NOT NULL,
  parameters_json TEXT NOT NULL,
  provenance_json TEXT NOT NULL,
  registered_at TEXT NOT NULL,
  PRIMARY KEY(name, version)
);
CREATE TABLE IF NOT EXISTS model_versions (
  name TEXT NOT NULL,
  version TEXT NOT NULL,
  code_sha256 TEXT NOT NULL,
  baseline_path TEXT NOT NULL,
  registered_at TEXT NOT NULL,
  PRIMARY KEY(name, version)
);
-- R4：运行期登记的只读参数内容副本。应用以内部请求把内容与摘要交给模型服务，
-- 不依赖两个容器共享文件系统；内容登记后不可修改/删除，历史预报冻结其版本引用。
CREATE TABLE IF NOT EXISTS param_set_artifacts (
  name TEXT NOT NULL,
  version TEXT NOT NULL,
  yaml_text TEXT NOT NULL,
  yaml_sha256 TEXT NOT NULL CHECK(length(yaml_sha256)=64),
  source TEXT NOT NULL CHECK(source IN ('bootstrap','runtime')),
  registered_by TEXT REFERENCES users(user_id),
  request_id TEXT,
  PRIMARY KEY(name, version),
  FOREIGN KEY(name, version) REFERENCES param_sets(name, version)
);
-- R4：每方案至多一个开放灰度；切换先写灰度记录与摘要，全量后更新方案绑定并留新修订，
-- 回滚只影响后续新预报，既有预报/产品/快照继续引用各自冻结版本。
CREATE TABLE IF NOT EXISTS version_rollouts (
  rollout_id TEXT PRIMARY KEY,
  scheme_id TEXT NOT NULL REFERENCES schemes(scheme_id),
  status TEXT NOT NULL CHECK(status IN ('canary','promoted','rolled_back')),
  canary_percent INTEGER NOT NULL CHECK(canary_percent BETWEEN 1 AND 99),
  base_model_name TEXT NOT NULL,
  base_model_version TEXT NOT NULL,
  base_param_set_name TEXT NOT NULL,
  base_param_set_version TEXT NOT NULL,
  base_yaml_sha256 TEXT NOT NULL,
  target_model_name TEXT NOT NULL,
  target_model_version TEXT NOT NULL,
  target_param_set_name TEXT NOT NULL,
  target_param_set_version TEXT NOT NULL,
  target_yaml_sha256 TEXT NOT NULL,
  started_by TEXT NOT NULL REFERENCES users(user_id),
  started_at TEXT NOT NULL,
  reason TEXT NOT NULL,
  request_id TEXT NOT NULL,
  ended_at TEXT,
  ended_by TEXT REFERENCES users(user_id),
  end_reason TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_version_rollouts_one_canary
  ON version_rollouts(scheme_id) WHERE status='canary';
CREATE INDEX IF NOT EXISTS ix_version_rollouts_scheme ON version_rollouts(scheme_id, started_at DESC);
CREATE TABLE IF NOT EXISTS forecast_rollout_assignments (
  forecast_id TEXT PRIMARY KEY REFERENCES forecasts(forecast_id),
  rollout_id TEXT NOT NULL REFERENCES version_rollouts(rollout_id),
  cohort TEXT NOT NULL CHECK(cohort IN ('canary','control')),
  bucket INTEGER NOT NULL CHECK(bucket BETWEEN 0 AND 99),
  assigned_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS param_set_artifacts_no_update BEFORE UPDATE ON param_set_artifacts
BEGIN SELECT RAISE(ABORT, 'parameter artifacts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS param_set_artifacts_no_delete BEFORE DELETE ON param_set_artifacts
BEGIN SELECT RAISE(ABORT, 'parameter artifacts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS forecast_rollout_assignments_no_update BEFORE UPDATE ON forecast_rollout_assignments
BEGIN SELECT RAISE(ABORT, 'rollout assignments are immutable'); END;
CREATE TRIGGER IF NOT EXISTS forecast_rollout_assignments_no_delete BEFORE DELETE ON forecast_rollout_assignments
BEGIN SELECT RAISE(ABORT, 'rollout assignments are immutable'); END;
CREATE TRIGGER IF NOT EXISTS param_sets_no_update BEFORE UPDATE ON param_sets
BEGIN SELECT RAISE(ABORT, 'parameter sets are immutable'); END;
CREATE TRIGGER IF NOT EXISTS param_sets_no_delete BEFORE DELETE ON param_sets
BEGIN SELECT RAISE(ABORT, 'parameter sets are immutable'); END;
CREATE TRIGGER IF NOT EXISTS data_batches_no_update BEFORE UPDATE ON data_batches
BEGIN SELECT RAISE(ABORT, 'batches are immutable'); END;
CREATE TRIGGER IF NOT EXISTS data_batches_no_delete BEFORE DELETE ON data_batches
BEGIN SELECT RAISE(ABORT, 'batches are immutable'); END;
CREATE TRIGGER IF NOT EXISTS observations_no_update BEFORE UPDATE ON observations
BEGIN SELECT RAISE(ABORT, 'observations are immutable'); END;
CREATE TRIGGER IF NOT EXISTS observations_no_delete BEFORE DELETE ON observations
BEGIN SELECT RAISE(ABORT, 'observations are immutable'); END;
CREATE TRIGGER IF NOT EXISTS qc_alerts_no_delete BEFORE DELETE ON qc_alerts
BEGIN SELECT RAISE(ABORT, 'quality alerts are retained'); END;
CREATE TRIGGER IF NOT EXISTS scheme_revisions_no_update BEFORE UPDATE ON scheme_revisions
BEGIN SELECT RAISE(ABORT, 'scheme revisions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS scheme_revisions_no_delete BEFORE DELETE ON scheme_revisions
BEGIN SELECT RAISE(ABORT, 'scheme revisions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS scheme_deletions_no_update BEFORE UPDATE ON scheme_deletions
BEGIN SELECT RAISE(ABORT, 'scheme deletion records are immutable'); END;
CREATE TRIGGER IF NOT EXISTS scheme_deletions_no_delete BEFORE DELETE ON scheme_deletions
BEGIN SELECT RAISE(ABORT, 'scheme deletion records are immutable'); END;
CREATE TRIGGER IF NOT EXISTS input_snapshots_no_update BEFORE UPDATE ON input_snapshots
BEGIN SELECT RAISE(ABORT, 'input snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS input_snapshots_no_delete BEFORE DELETE ON input_snapshots
BEGIN SELECT RAISE(ABORT, 'input snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS forecast_points_no_update BEFORE UPDATE ON forecast_points
BEGIN SELECT RAISE(ABORT, 'forecast points are immutable'); END;
CREATE TRIGGER IF NOT EXISTS forecast_points_no_delete BEFORE DELETE ON forecast_points
BEGIN SELECT RAISE(ABORT, 'forecast points are immutable'); END;
CREATE TRIGGER IF NOT EXISTS forecast_metrics_no_update BEFORE UPDATE ON forecast_metrics
BEGIN SELECT RAISE(ABORT, 'forecast metrics are immutable'); END;
CREATE TRIGGER IF NOT EXISTS forecast_metrics_no_delete BEFORE DELETE ON forecast_metrics
BEGIN SELECT RAISE(ABORT, 'forecast metrics are immutable'); END;
CREATE TRIGGER IF NOT EXISTS idempotency_keys_no_update BEFORE UPDATE ON idempotency_keys
BEGIN SELECT RAISE(ABORT, 'idempotency records are immutable'); END;
CREATE TRIGGER IF NOT EXISTS idempotency_keys_no_delete BEFORE DELETE ON idempotency_keys
BEGIN SELECT RAISE(ABORT, 'idempotency records are immutable'); END;
CREATE TRIGGER IF NOT EXISTS audit_logs_no_update BEFORE UPDATE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit logs are append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_logs_no_delete BEFORE DELETE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit logs are append-only'); END;
CREATE TRIGGER IF NOT EXISTS products_no_update BEFORE UPDATE ON products
BEGIN SELECT RAISE(ABORT, 'issued products are immutable'); END;
CREATE TRIGGER IF NOT EXISTS products_no_delete BEFORE DELETE ON products
BEGIN SELECT RAISE(ABORT, 'issued products are retained'); END;
"""


def connect(db_path: Path | str) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def initialize_app_database(db_path: Path | str) -> None:
    with closing(connect(db_path)) as conn:
        conn.executescript(SCHEMA)
        # SQLite 不支持修改 CHECK 约束。旧版本库保留原数据，按新定义重建这两张
        # 表；审计序号、哈希链和通知投递证据逐列复制，不重算、不清空。
        audit_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='audit_logs'"
        ).fetchone()["sql"]
        if "SCHEME_DELETED" not in audit_sql or "PARAM_SET_REGISTERED" not in audit_sql or "ROLLOUT_STARTED" not in audit_sql or "FLOOD_WARNING_ACKNOWLEDGED" not in audit_sql:
            conn.executescript(
                """
                CREATE TABLE audit_logs__migrating (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT,
                  audit_id TEXT NOT NULL UNIQUE,
                  occurred_at TEXT NOT NULL,
                  actor_user_id TEXT REFERENCES users(user_id),
                  actor_label TEXT NOT NULL,
                  actor_role TEXT,
                  action TEXT NOT NULL CHECK(action IN (
                    'SCHEME_CREATED','SCHEME_ACTIVATED','SCHEME_DEACTIVATED','SCHEME_ROLLED_BACK','SCHEME_DELETED',
                    'PARAM_SET_REGISTERED','ROLLOUT_STARTED','ROLLOUT_PERCENT_CHANGED','ROLLOUT_PROMOTED','ROLLOUT_ROLLED_BACK',
                    'FORECAST_REQUESTED','FORECAST_SUCCEEDED','FORECAST_FAILED','FORECAST_REPLAYED',
                    'FORECAST_INITIAL_STATE_ADJUSTED',
                    'FORECAST_RETURNED','PRODUCT_ISSUED','PRODUCT_CORRECTION_ISSUED','QC_ALERT_ACKNOWLEDGED',
                    'FLOOD_WARNING_ACKNOWLEDGED'
                  )),
                  entity_type TEXT NOT NULL,
                  entity_id TEXT NOT NULL,
                  from_state TEXT,
                  to_state TEXT,
                  reason TEXT,
                  details_json TEXT,
                  request_id TEXT NOT NULL,
                  prev_hash TEXT,
                  entry_hash TEXT NOT NULL
                );
                INSERT INTO audit_logs__migrating(
                  seq,audit_id,occurred_at,actor_user_id,actor_label,actor_role,action,entity_type,entity_id,
                  from_state,to_state,reason,details_json,request_id,prev_hash,entry_hash
                ) SELECT seq,audit_id,occurred_at,actor_user_id,actor_label,actor_role,action,entity_type,entity_id,
                  from_state,to_state,reason,details_json,request_id,prev_hash,entry_hash FROM audit_logs;
                DROP TABLE audit_logs;
                ALTER TABLE audit_logs__migrating RENAME TO audit_logs;
                CREATE INDEX ix_audit_occurred ON audit_logs(occurred_at DESC, seq DESC);
                CREATE INDEX ix_audit_entity ON audit_logs(entity_type, entity_id, occurred_at);
                CREATE INDEX ix_audit_actor ON audit_logs(actor_user_id, occurred_at);
                CREATE INDEX ix_audit_action ON audit_logs(action, occurred_at);
                CREATE TRIGGER audit_logs_no_update BEFORE UPDATE ON audit_logs
                BEGIN SELECT RAISE(ABORT, 'audit logs are append-only'); END;
                CREATE TRIGGER audit_logs_no_delete BEFORE DELETE ON audit_logs
                BEGIN SELECT RAISE(ABORT, 'audit logs are retained'); END;
                """
            )
        notification_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='notifications'"
        ).fetchone()["sql"]
        if "forecast_failed" not in notification_sql or "flood_warning" not in notification_sql:
            conn.executescript(
                """
                CREATE TABLE notifications__migrating (
                  notification_id TEXT PRIMARY KEY,
                  event_type TEXT NOT NULL CHECK(event_type IN ('product_issued','qc_alert','forecast_failed','flood_warning')),
                  entity_type TEXT NOT NULL,
                  entity_id TEXT NOT NULL,
                  payload_json TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','delivered','failed')),
                  attempts INTEGER NOT NULL DEFAULT 0,
                  last_attempt_at TEXT,
                  delivered_at TEXT,
                  next_attempt_at TEXT,
                  last_error TEXT,
                  delivered_channels_json TEXT NOT NULL DEFAULT '[]',
                  UNIQUE(event_type,entity_id)
                );
                INSERT INTO notifications__migrating(
                  notification_id,event_type,entity_type,entity_id,payload_json,created_at,status,attempts,
                  last_attempt_at,delivered_at,next_attempt_at,last_error,delivered_channels_json
                ) SELECT notification_id,event_type,entity_type,entity_id,payload_json,created_at,status,attempts,
                  last_attempt_at,delivered_at,next_attempt_at,last_error,delivered_channels_json FROM notifications;
                DROP TABLE notifications;
                ALTER TABLE notifications__migrating RENAME TO notifications;
                CREATE INDEX ix_notifications_due ON notifications(status, next_attempt_at);
                CREATE INDEX ix_notifications_entity ON notifications(entity_type, entity_id);
                """
            )
        qc_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='qc_alerts'"
        ).fetchone()["sql"]
        if "jump_violation" not in qc_sql:
            # 旧库可能带有历史隔离告警；重建期间关闭外键以原样复制旧行，
            # 完成后立即恢复外键校验。
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.executescript(
                """
                CREATE TABLE qc_alerts__migrating (
                  alert_id TEXT PRIMARY KEY,
                  batch_id TEXT NOT NULL REFERENCES data_batches(batch_id),
                  event_id TEXT,
                  obs_time TEXT,
                  station_code TEXT,
                  column_name TEXT,
                  rule_code TEXT NOT NULL CHECK(rule_code IN ('missing_value','negative_value','time_regression','interval_violation','schema_violation','range_violation','jump_violation')),
                  severity TEXT NOT NULL CHECK(severity IN ('P1','P2')),
                  message TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','acknowledged','closed')),
                  detected_at TEXT NOT NULL,
                  notified_at TEXT,
                  acknowledged_by TEXT,
                  acknowledged_at TEXT,
                  note TEXT,
                  notification_channels TEXT NOT NULL DEFAULT '[]'
                );
                INSERT INTO qc_alerts__migrating(
                  alert_id,batch_id,event_id,obs_time,station_code,column_name,rule_code,severity,message,
                  status,detected_at,notified_at,acknowledged_by,acknowledged_at,note,notification_channels
                ) SELECT alert_id,batch_id,event_id,obs_time,station_code,column_name,rule_code,severity,message,
                  status,detected_at,notified_at,acknowledged_by,acknowledged_at,note,notification_channels FROM qc_alerts;
                DROP TABLE qc_alerts;
                ALTER TABLE qc_alerts__migrating RENAME TO qc_alerts;
                CREATE INDEX ix_qc_alerts_batch ON qc_alerts(batch_id);
                CREATE INDEX ix_qc_alerts_event ON qc_alerts(event_id, detected_at);
                CREATE TRIGGER qc_alerts_no_delete BEFORE DELETE ON qc_alerts
                BEGIN SELECT RAISE(ABORT, 'quality alerts are retained'); END;
                """
            )
            conn.execute("PRAGMA foreign_keys=ON")
        conn.commit()


def station_catalog() -> list[dict[str, Any]]:
    return [
        {"code": "QH-R01", "name": "青岭", "type": "rainfall", "unit": "mm", "order": 1},
        {"code": "QH-R02", "name": "石林", "type": "rainfall", "unit": "mm", "order": 2},
        {"code": "QH-R03", "name": "溪口", "type": "rainfall", "unit": "mm", "order": 3},
        {"code": "QH-R04", "name": "龙潭", "type": "rainfall", "unit": "mm", "order": 4},
        {"code": "QH-R05", "name": "白沙", "type": "rainfall", "unit": "mm", "order": 5},
        {"code": "QH-R06", "name": "梅溪", "type": "rainfall", "unit": "mm", "order": 6},
        {"code": "QH-AREA", "name": "青河流域面平均", "type": "areal_rain", "unit": "mm", "order": 7},
        {"code": "QH-EVAP", "name": "青河蒸发观测", "type": "evap", "unit": "mm", "order": 8},
        {"code": "QH-OUTLET", "name": "青河出口断面", "type": "outlet", "unit": "m3/s", "order": 9},
    ]


def _load_qc_rules() -> dict[str, Any]:
    import yaml

    with (ROOT / "configs" / "qc" / "rules.yaml").open("r", encoding="utf-8") as handle:
        rules = yaml.safe_load(handle)
    return _validate_qc_rules(rules)


def _validate_qc_rules(rules: Any) -> dict[str, Any]:
    """启动与调用时校验质控规则；非法阈值阻止带病运行。"""
    from xaj.model import DT_H

    if not isinstance(rules, dict):
        raise ValueError("质控规则必须为映射")
    try:
        expected_hours = float(rules["expected_interval_hours"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("质控规则缺少合法的 expected_interval_hours") from exc
    if not math.isfinite(expected_hours) or expected_hours <= 0:
        raise ValueError("expected_interval_hours 必须为正的有限数")
    if abs(expected_hours - DT_H) > 1e-9:
        raise ValueError(
            f"expected_interval_hours={expected_hours:g} 与冻结模型固定步长 DT_H={DT_H:g} 不一致；"
            "模型步长是领域常量，不能仅靠质控配置改变"
        )
    sentinels = rules.get("missing_sentinels")
    if not isinstance(sentinels, list) or not sentinels:
        raise ValueError("missing_sentinels 必须为非空数值列表")
    for value in sentinels:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise ValueError("missing_sentinels 只允许有限数值")
    required_columns = rules.get("required_columns")
    if not isinstance(required_columns, list) or not required_columns:
        raise ValueError("required_columns 必须为非空列表")
    physical_columns = set(required_columns[1:])
    rule_defs = rules.get("rules")
    if not isinstance(rule_defs, dict):
        raise ValueError("rules 必须为映射")
    for code in ("missing_value", "negative_value", "time_regression", "interval_violation", "schema_violation", "range_violation", "jump_violation"):
        definition = rule_defs.get(code)
        if not isinstance(definition, dict) or definition.get("severity") not in ("P1", "P2"):
            raise ValueError(f"rules.{code}.severity 必须为 P1 或 P2")
    limits = rule_defs["range_violation"].get("limits")
    thresholds = rule_defs["jump_violation"].get("thresholds")
    if not isinstance(limits, dict) or not isinstance(thresholds, dict):
        raise ValueError("range_violation.limits 与 jump_violation.thresholds 必须为映射")
    for column, bound in limits.items():
        if column not in physical_columns:
            raise ValueError(f"范围阈值引用了未登记列：{column}")
        if not isinstance(bound, dict):
            raise ValueError(f"列 {column} 的范围必须为 {{min, max}}")
        low, high = bound.get("min"), bound.get("max")
        if (
            isinstance(low, bool) or isinstance(high, bool)
            or not isinstance(low, (int, float)) or not isinstance(high, (int, float))
            or not math.isfinite(float(low)) or not math.isfinite(float(high)) or float(low) > float(high)
        ):
            raise ValueError(f"列 {column} 的范围必须为有限数且 min <= max")
    for column, threshold in thresholds.items():
        if column not in physical_columns:
            raise ValueError(f"跳变阈值引用了未登记列：{column}")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(float(threshold)) or float(threshold) <= 0:
            raise ValueError(f"列 {column} 的跳变阈值必须为正的有限数")
    return rules


def validate_qc_rules() -> dict[str, Any]:
    """公开入口：供启动引导显式触发规则校验。"""
    return _load_qc_rules()


def _event_notes() -> dict[str, dict[str, Any]]:
    """读取黄金索引元数据；事件清单以仓库冻结索引为准。"""

    with (GOLDEN_DIR / "events_index.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        return {row["场次编号"].strip(): row for row in csv.DictReader(handle)}


def _role_for_event(event_id: str, catalog_notes: dict[str, Any]) -> tuple[str, bool]:
    # 黄金索引字段名以实际文件为准；没有 role 字段时按已知二期规则：
    # 前三个事件是率定场，第四个是独立检验场。
    role = str(catalog_notes.get("用途", "")).strip()
    return role, role == "检验"


@dataclass(frozen=True)
class GoldenImport:
    event_id: str
    batch_id: str
    raw_sha256: str
    rows: int
    observations: int
    alerts: tuple[dict[str, Any], ...]
    reused: bool = False


def evaluate_golden_csv(
    csv_path: Path,
    event_id: str,
    rules: dict[str, Any] | None = None,
    catalog: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[list[str]], list[dict[str, Any]], list[str]]:
    """独立质控，不改冻结 validator。原始 token 与 API 数值分开。

    返回 header、physical rows、alerts 与 observation raw tokens。alerts
    中的 ``_cell`` 是内部（行索引，列索引），不进入 API；列索引 -1 表示
    该行时间异常，整行观测拒绝。
    """
    rules = _validate_qc_rules(rules) if rules is not None else _load_qc_rules()
    sentinels = {float(value) for value in rules["missing_sentinels"]}
    range_limits = rules["rules"]["range_violation"].get("limits", {})
    jump_thresholds = rules["rules"]["jump_violation"].get("thresholds", {})
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as handle:
        rows = [[cell.strip() for cell in row] for row in csv.reader(handle) if any(cell.strip() for cell in row)]
    schema_sev = rules["rules"]["schema_violation"]["severity"]
    if not rows:
        return [], [], [{"rule_code": "schema_violation", "severity": schema_sev, "message": "文件为空，缺少表头"}], []
    header = rows[0]
    physical = rows[1:]
    alerts: list[dict[str, Any]] = []
    missing_cols = [column for column in rules["required_columns"] if column not in header]
    if missing_cols:
        alerts.append({"rule_code": "schema_violation", "severity": schema_sev, "message": "表头缺少必需列：" + "、".join(missing_cols), "_cell": [-1, -1]})
    if len(set(header)) != len(header):
        alerts.append({"rule_code": "schema_violation", "severity": schema_sev, "message": "表头存在重复列名", "_cell": [-1, -1]})
    if not physical:
        alerts.append({"rule_code": "schema_violation", "severity": schema_sev, "message": "文件只有表头，没有观测行", "_cell": [-1, -1]})
        return header, physical, alerts, []
    parsed_times: list[datetime | None] = []
    for row in physical:
        try:
            parsed_times.append(parse_local_minute(row[0]))
        except (ValueError, IndexError):
            parsed_times.append(None)
    for r_index, row in enumerate(physical):
        line = r_index + 2
        if len(row) != len(header):
            alerts.append({"rule_code": "schema_violation", "severity": schema_sev,
                           "message": f"表头与列数不符 | 第{line}行 | 期望{len(header)}列，实际{len(row)}列", "_cell": [r_index, -1]})
        if parsed_times[r_index] is None:
            alerts.append({"rule_code": "schema_violation", "severity": schema_sev,
                           "message": f"时间无法解析 | 第{line}行 | 列：{header[0]}", "_cell": [r_index, -1]})
    previous: datetime | None = None
    previous_valid: dict[str, float] = {}
    for r_index, (row, stamp) in enumerate(zip(physical, parsed_times)):
        line = r_index + 2
        if stamp is not None and previous is not None:
            hours = (stamp - previous).total_seconds() / 3600.0
            expected_hours = float(rules["expected_interval_hours"])
            if hours <= 0:
                alerts.append({"rule_code": "time_regression", "severity": rules["rules"]["time_regression"]["severity"],
                               "message": f"乱序 | 第{line}行（{row[0]}） | 时间回退，早于或等于上一行（{previous.strftime('%Y-%m-%d %H:%M')}）", "_cell": [r_index, -1]})
            elif abs(hours - expected_hours) > 1e-9:
                alerts.append({"rule_code": "interval_violation", "severity": rules["rules"]["interval_violation"]["severity"],
                               "message": f"乱序 | 第{line}行（{row[0]}） | 与上一行间隔 {hours:g} 小时，应为 {expected_hours:g} 小时", "_cell": [r_index, -1]})
        if stamp is not None:
            previous = stamp
        for c_index in range(1, min(len(row), len(header))):
            column = header[c_index]
            token = row[c_index]
            if token == "":
                alerts.append({"rule_code": "missing_value", "severity": rules["rules"]["missing_value"]["severity"],
                               "message": f"缺测 | 第{line}行（{row[0]}） | 列：{column}：空值", "_cell": [r_index, c_index], "column_name": column})
                continue
            try:
                value = float(token)
            except ValueError:
                alerts.append({"rule_code": "schema_violation", "severity": schema_sev,
                               "message": f"数值无法解析 | 第{line}行 | 列：{column}", "_cell": [r_index, c_index], "column_name": column})
                continue
            if value != value or value in (float("inf"), float("-inf")):
                alerts.append({"rule_code": "schema_violation", "severity": schema_sev,
                               "message": f"数值非有限 | 第{line}行 | 列：{column}", "_cell": [r_index, c_index], "column_name": column})
                previous_valid.pop(column, None)
            elif value in sentinels:
                alerts.append({"rule_code": "missing_value", "severity": rules["rules"]["missing_value"]["severity"],
                               "message": f"缺测 | 第{line}行（{row[0]}） | 列：{column}：缺测标记 {value:g}", "_cell": [r_index, c_index], "column_name": column})
                previous_valid.pop(column, None)
            elif value < 0:
                alerts.append({"rule_code": "negative_value", "severity": rules["rules"]["negative_value"]["severity"],
                               "message": f"负值 | 第{line}行（{row[0]}） | 列：{column}：{value:g}", "_cell": [r_index, c_index], "column_name": column})
                previous_valid.pop(column, None)
            else:
                limit = range_limits.get(column)
                if limit is not None and not (float(limit["min"]) <= value <= float(limit["max"])):
                    alerts.append({
                        "rule_code": "range_violation", "severity": rules["rules"]["range_violation"]["severity"],
                        "message": f"超范围 | 第{line}行（{row[0]}） | 列：{column}：{value:g} 不在闭区间 [{float(limit['min']):g}, {float(limit['max']):g}]",
                        "_cell": [r_index, c_index], "column_name": column,
                    })
                    previous_valid.pop(column, None)
                    continue
                threshold = jump_thresholds.get(column)
                previous_value = previous_valid.get(column)
                if threshold is not None and previous_value is not None and abs(value - previous_value) > float(threshold):
                    alerts.append({
                        "rule_code": "jump_violation", "severity": rules["rules"]["jump_violation"]["severity"],
                        "message": f"跳变 | 第{line}行（{row[0]}） | 列：{column}：{value:g} 较上一有效值 {previous_value:g} 变化 {abs(value - previous_value):g}，超过阈值 {float(threshold):g}",
                        "_cell": [r_index, c_index], "column_name": column,
                    })
                previous_valid[column] = value
    raw_tokens = [row + [""] * (len(header) - len(row)) for row in physical]
    return header, physical, alerts, raw_tokens


def _column_to_station(header: list[str], catalog: list[dict[str, Any]]) -> dict[int, str]:
    """CSV 值列在金色模板中固定为九个物理量，按表头名称而非顺序映射。"""

    # 表头里雨量站名是完整列名的一部分，例如 P_青岭(mm)，按名称匹配。
    pairs = [
        ("P_青岭", "QH-R01"), ("P_石林", "QH-R02"), ("P_溪口", "QH-R03"), ("P_龙潭", "QH-R04"),
        ("P_白沙", "QH-R05"), ("P_梅溪", "QH-R06"), ("面雨量P", "QH-AREA"),
        ("蒸发皿EM", "QH-EVAP"), ("实测流量Q", "QH-OUTLET"),
    ]
    mapping: dict[int, str] = {}
    for name, code in pairs:
        matches = [i for i, column in enumerate(header) if i > 0 and name in column]
        if not matches:
            raise ValueError(f"golden header missing station column: {name}")
        mapping[matches[0]] = code
    return mapping


def import_golden_event(
    event_id: str,
    *,
    db_path: Path | str | None = None,
    imported_by: str = "bootstrap",
    rules: dict[str, Any] | None = None,
    csv_path: Path | str | None = None,
    source_name: str | None = None,
) -> GoldenImport:
    rules = _validate_qc_rules(rules) if rules is not None else _load_qc_rules()
    sentinels = {float(value) for value in rules["missing_sentinels"]}
    catalog = station_catalog()
    notes = _event_notes()
    if event_id not in notes:
        raise KeyError(event_id)
    source_path = Path(csv_path) if csv_path is not None else GOLDEN_DIR / "events" / f"{event_id}.csv"
    source_name = source_name or f"golden/{event_id}.csv"
    raw = source_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    header, rows, raw_alerts, raw_tokens = evaluate_golden_csv(source_path, event_id, rules, catalog)
    column_station = _column_to_station(header, catalog)
    bad_cells = {tuple(item["_cell"]) for item in raw_alerts if item.get("_cell")}
    obs_rows: list[tuple[str, str, str, float | None, str, str]] = []
    for r_index, row in enumerate(raw_tokens):
        try:
            obs_time = parse_local_minute(row[0])
        except (ValueError, IndexError):
            continue
        iso_time = obs_time.isoformat(timespec="seconds")
        for c_index, station_code in column_station.items():
            token = row[c_index]
            numeric: float | None = None
            if token != "":
                try:
                    numeric = float(token)
                except ValueError:
                    numeric = None
            if numeric is None or numeric != numeric or numeric in sentinels or numeric in (float("inf"), float("-inf")):
                value, value_status = None, "missing"
            elif numeric < 0:
                value, value_status = numeric, "suspect"
            else:
                value, value_status = numeric, "observed"
            cell_bad = (r_index, c_index) in bad_cells or (r_index, -1) in bad_cells
            qc_status = "rejected" if cell_bad or value_status != "observed" else "passed"
            obs_rows.append((iso_time, station_code, token, value, value_status, qc_status))
    batch_id = "QB-" + hashlib.sha256((event_id + "|" + source_name + "|" + digest).encode()).hexdigest()[:16].upper()
    now = now_utc()
    role, holdout = _role_for_event(event_id, notes[event_id])
    with closing(connect(db_path or DEFAULT_APP_DB)) as conn:
        existing = conn.execute("SELECT batch_id FROM data_batches WHERE source_name=? AND raw_sha256=?", (source_name, digest)).fetchone()
        if existing:
            return GoldenImport(event_id, existing["batch_id"], digest, len(rows), len(obs_rows), tuple(raw_alerts), reused=True)
        conn.execute("INSERT OR IGNORE INTO events(event_id,name,role,start_time,end_time,n_periods,is_holdout,description) VALUES(?,?,?,?,?,?,?,?)",
                     (event_id, f"青河洪水场次 {event_id}", role, obs_rows[0][0] if obs_rows else "", obs_rows[-1][0] if obs_rows else "", len(rows), int(holdout), ""))
        for item in catalog:
            conn.execute("INSERT OR IGNORE INTO stations(station_code,station_name,station_type,unit,display_order) VALUES(?,?,?,?,?)", (item["code"], item["name"], item["type"], item["unit"], item["order"]))
        conn.execute("INSERT INTO data_batches(batch_id,event_id,source_name,raw_sha256,status,imported_at,imported_by,observation_count,alert_count) VALUES(?,?,?,?,?,?,?,?,?)",
                     (batch_id, event_id, source_name, digest, "quarantined" if raw_alerts else "passed", now, imported_by, len(obs_rows), len(raw_alerts)))
        for row_no in range(1, len(raw_tokens) + 1):
            for iso_time, station_code, token, value, value_status, qc_status in obs_rows[(row_no - 1) * 9:row_no * 9]:
                conn.execute("INSERT INTO observations(batch_id,event_id,row_no,obs_time,station_code,value,value_status,qc_status,raw_token) VALUES(?,?,?,?,?,?,?,?,?)",
                             (batch_id, event_id, row_no, iso_time, station_code, value, value_status, qc_status, token))
        day = datetime.fromisoformat(now.replace("Z", "+00:00")).strftime("%Y%m%d")
        for index, item in enumerate(raw_alerts, start=1):
            alert_id = f"QA-{day}-{hashlib.sha256((batch_id + '|' + str(index)).encode()).hexdigest()[:12].upper()}"
            obs_time_value = None
            station_code = None
            cell = item.get("_cell", [-1, -1])
            r_index, c_index = cell[0], cell[1]
            if 0 <= r_index < len(rows):
                try:
                    obs_time_value = parse_local_minute(rows[r_index][0]).isoformat(timespec="seconds")
                except (ValueError, IndexError):
                    pass
            if c_index in column_station:
                station_code = column_station[c_index]
            conn.execute("""INSERT INTO qc_alerts(alert_id,batch_id,event_id,obs_time,station_code,column_name,rule_code,severity,message,status,detected_at,notification_channels)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (alert_id, batch_id, event_id, obs_time_value, station_code, item.get("column_name"), item["rule_code"], item["severity"], item["message"], "open", now, "[]"))
        conn.commit()
    public_alerts = tuple({key: value for key, value in item.items() if not key.startswith("_") and key != "column_name"} for item in raw_alerts)
    return GoldenImport(event_id, batch_id, digest, len(rows), len(obs_rows), public_alerts, reused=False)


def import_all_golden(db_path: Path | str | None = None) -> list[GoldenImport]:
    return [import_golden_event(event_id, db_path=db_path) for event_id in sorted(_event_notes())]


def import_qc_samples(db_path: Path | str | None = None) -> list[GoldenImport]:
    """导入仓库内的四个质控演示批次（正常/缺测/负值/乱序）。

    它们与黄金 event1 同属一个场次，但使用独立 source_name 和批次，绝不
    覆盖原始黄金批次；它们只用于质控告警演示，不作为模型输入。
    """

    sample_dir = ROOT / "tests" / "data" / "qc"
    results: list[GoldenImport] = []
    if not sample_dir.is_dir():
        return results
    for path in sorted(sample_dir.glob("event*_*.csv")):
        event_id = path.stem.split("_", 1)[0]
        results.append(import_golden_event(event_id, db_path=db_path, imported_by="qc-sample", csv_path=path, source_name=f"qc-sample/{path.name}"))
    return results

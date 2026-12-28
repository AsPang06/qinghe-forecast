"""UC3 历史复盘验收：误差分析导出与预报对比（只读、可复现、不改写原预报）。"""
from __future__ import annotations

import csv
import io
import sqlite3
import sys
import unittest
import uuid
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_day27 import Day27Http, ModelBackedHttp  # noqa: E402
from qinghe.storage import connect  # noqa: E402
from xaj import DT_H, F_BASIN_KM2  # noqa: E402

METRIC_KEYS = [
    "dc", "rmse", "kge", "peak_obs_m3s", "peak_sim_m3s", "peak_err_pct", "peak_time_err_h",
    "runoff_depth_obs_mm", "runoff_depth_sim_mm", "runoff_depth_err_pct",
]
MM_PER_CMS = DT_H * 3600.0 / (F_BASIN_KM2 * 1e6) * 1000.0
PERIOD_COLUMNS = [
    "period_index", "timestamp", "rain_mm", "evap_mm", "observed_q_m3s", "sim_q_m3s",
    "error_q_m3s", "abs_error_q_m3s", "rel_error_pct",
    "observed_depth_mm", "sim_depth_mm", "depth_error_mm",
]


def parse_error_analysis(text: str) -> dict:
    """按三段式布局解析误差分析 CSV：元数据 / 汇总指标 / 逐时段误差。"""
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["字段", "值"], rows[0]
    metadata: dict[str, str] = {}
    index = 1
    while index < len(rows) and rows[index]:
        metadata[rows[index][0]] = rows[index][1]
        index += 1
    while index < len(rows) and not rows[index]:
        index += 1
    assert rows[index] == ["指标", "值", "单位"], rows[index]
    index += 1
    metrics: dict[str, str] = {}
    units: dict[str, str] = {}
    while index < len(rows) and rows[index]:
        metrics[rows[index][0]] = rows[index][1]
        units[rows[index][0]] = rows[index][2]
        index += 1
    while index < len(rows) and not rows[index]:
        index += 1
    assert rows[index] == PERIOD_COLUMNS, rows[index]
    periods = [dict(zip(PERIOD_COLUMNS, row)) for row in rows[index + 1:] if row]
    return {"metadata": metadata, "metrics": metrics, "units": units, "periods": periods}


class Uc3ReviewTests(ModelBackedHttp):
    def model_job_count(self) -> int:
        db_path = self.service_dir / "model.sqlite3"
        with closing(sqlite3.connect(str(db_path))) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM model_jobs").fetchone()[0])

    def db_snapshot(self) -> dict:
        with closing(connect(self.settings.app_db_path)) as conn:
            counts = {
                table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in ("forecasts", "forecast_points", "forecast_metrics", "input_snapshots", "audit_logs", "products")
            }
            forecasts = [tuple(row) for row in conn.execute("SELECT * FROM forecasts ORDER BY forecast_id").fetchall()]
        return {"counts": counts, "forecasts": forecasts}

    def test_error_analysis_export_matches_detail_and_is_read_only(self) -> None:
        scheme = self.make_active("误差导出方案")
        sid = scheme["scheme_id"]
        accepted = self.forecast(sid, key=uuid.uuid4().hex)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        fid = accepted.json()["forecast_id"]
        detail = self.wait_forecast(fid)
        self.assertEqual(detail["task_status"], "succeeded", detail)
        self.assertEqual(len(detail["points"]), 40)

        before_db, before_jobs = self.db_snapshot(), self.model_job_count()
        exported = self.client.get(f"/api/v1/forecasts/{fid}/error-analysis", headers=self.forecaster)
        self.assertEqual(exported.status_code, 200, exported.text[:300])
        self.assertTrue(exported.headers["content-type"].startswith("text/csv"))
        self.assertIn(f'filename="forecast-{fid}-error-analysis.csv"', exported.headers["content-disposition"])
        self.assertEqual(exported.headers["x-content-type-options"], "nosniff")
        self.assertTrue(exported.content.startswith(b"\xef\xbb\xbf"))
        parsed = parse_error_analysis(exported.content.decode("utf-8-sig"))

        meta = parsed["metadata"]
        self.assertEqual(meta["预报编号"], fid)
        self.assertEqual(meta["方案编号"], sid)
        self.assertEqual(meta["场次"], "event1")
        self.assertEqual(meta["输入快照"], detail["snapshot"]["snapshot_id"])
        self.assertEqual(meta["快照载荷 SHA-256"], detail["snapshot"]["payload_sha256"])
        self.assertEqual(meta["模型版本"], "xaj / 1.0.0")
        self.assertEqual(meta["参数集版本"], "calib-2023A / 1.0.0")
        self.assertEqual(meta["参数 YAML SHA-256"], detail["versions"]["yaml_sha256"])
        self.assertEqual(meta["回放来源预报"], "")

        # 汇总指标键名、数值与详情接口逐项一致（同源 forecast_metrics，不经重算）。
        self.assertEqual(list(parsed["metrics"]), METRIC_KEYS + ["na_reason"])
        for key in METRIC_KEYS:
            self.assertNotEqual(parsed["metrics"][key], "")
            self.assertEqual(float(parsed["metrics"][key]), detail["metrics"][key], key)
        self.assertEqual(parsed["metrics"]["na_reason"], "")
        self.assertEqual(parsed["units"]["rmse"], "m3/s")
        self.assertEqual(parsed["units"]["runoff_depth_err_pct"], "%")

        periods = parsed["periods"]
        self.assertEqual(len(periods), 40)
        for row, point in zip(periods, detail["points"]):
            self.assertEqual(int(row["period_index"]), point["period_index"])
            self.assertEqual(row["timestamp"], point["timestamp"])
            self.assertEqual(float(row["rain_mm"]), point["rain_mm"])
            observed = float(row["observed_q_m3s"])
            simulated = float(row["sim_q_m3s"])
            self.assertEqual(observed, point["observed_q_m3s"])
            self.assertEqual(simulated, point["sim_q_m3s"])
            error = simulated - observed
            self.assertEqual(float(row["error_q_m3s"]), error)
            self.assertEqual(float(row["abs_error_q_m3s"]), abs(error))
            self.assertEqual(float(row["rel_error_pct"]), error / observed * 100.0)
            self.assertAlmostEqual(float(row["observed_depth_mm"]), observed * MM_PER_CMS, places=12)
            self.assertAlmostEqual(float(row["sim_depth_mm"]), simulated * MM_PER_CMS, places=12)
            self.assertAlmostEqual(float(row["depth_error_mm"]), error * MM_PER_CMS, places=12)
        self.assertAlmostEqual(sum(float(r["observed_depth_mm"]) for r in periods), detail["metrics"]["runoff_depth_obs_mm"], places=9)
        self.assertAlmostEqual(sum(float(r["sim_depth_mm"]) for r in periods), detail["metrics"]["runoff_depth_sim_mm"], places=9)

        # 导出只读：不触发模型作业、不改写原预报与任何业务表、不追加审计。
        self.assertEqual(self.model_job_count(), before_jobs)
        self.assertEqual(self.db_snapshot(), before_db)
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid}", headers=self.forecaster).json(), detail)

        for role in ("admin", "forecaster", "chief", "inspector"):
            self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid}/error-analysis", headers=self.tokens[role]).status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid}/error-analysis").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/forecasts/fc_missing/error-analysis", headers=self.forecaster).status_code, 404)

    def test_error_analysis_export_without_observed_data_leaves_errors_blank(self) -> None:
        scheme = self.make_active("无实测窗口方案")
        sid = scheme["scheme_id"]
        accepted = self.forecast(sid, kind="operational", key=uuid.uuid4().hex, selection={
            "start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00",
        })
        self.assertEqual(accepted.status_code, 202, accepted.text)
        detail = self.wait_forecast(accepted.json()["forecast_id"])
        self.assertEqual(detail["task_status"], "succeeded", detail)
        self.assertEqual(len(detail["points"]), 2)
        self.assertTrue(all(point["observed_q_m3s"] is None for point in detail["points"]))

        exported = self.client.get(f"/api/v1/forecasts/{detail['forecast_id']}/error-analysis", headers=self.tokens["chief"])
        self.assertEqual(exported.status_code, 200, exported.text[:300])
        parsed = parse_error_analysis(exported.content.decode("utf-8-sig"))
        for key in METRIC_KEYS:
            self.assertEqual(parsed["metrics"][key], "", key)
        self.assertIn("运行态预报不纳入实测对比", parsed["metrics"]["na_reason"])
        for row, point in zip(parsed["periods"], detail["points"]):
            self.assertEqual(row["observed_q_m3s"], "")
            self.assertEqual(float(row["sim_q_m3s"]), point["sim_q_m3s"])
            for blank in ("error_q_m3s", "abs_error_q_m3s", "rel_error_pct", "observed_depth_mm", "depth_error_mm"):
                self.assertEqual(row[blank], "", blank)
            self.assertAlmostEqual(float(row["sim_depth_mm"]), point["sim_q_m3s"] * MM_PER_CMS, places=12)

    def test_replay_comparison_reproducible_consistent_and_read_only(self) -> None:
        scheme = self.make_active("复盘对比方案")
        sid = scheme["scheme_id"]
        first = self.forecast(sid, key=uuid.uuid4().hex)
        self.assertEqual(first.status_code, 202, first.text)
        fid1 = first.json()["forecast_id"]
        detail1 = self.wait_forecast(fid1)
        self.assertEqual(detail1["task_status"], "succeeded", detail1)

        replay = self.client.post(
            f"/api/v1/forecasts/{fid1}/replay", headers={**self.forecaster, "Idempotency-Key": uuid.uuid4().hex}
        )
        self.assertEqual(replay.status_code, 202, replay.text)
        fid2 = replay.json()["forecast_id"]
        detail2 = self.wait_forecast(fid2)
        self.assertEqual(detail2["task_status"], "succeeded", detail2)
        self.assertEqual(detail2["replay_of_forecast_id"], fid1)

        before_db, before_jobs = self.db_snapshot(), self.model_job_count()
        compared = self.client.get(
            f"/api/v1/forecasts/{fid2}/compare?with_forecast_id={fid1}", headers=self.forecaster
        )
        self.assertEqual(compared.status_code, 200, compared.text[:300])
        body = compared.json()
        self.assertEqual(set(body), {"left", "right", "timeline_match", "metric_deltas", "points"})
        left, right = body["left"], body["right"]
        self.assertEqual((left["forecast_id"], right["forecast_id"]), (fid2, fid1))
        self.assertEqual(left["replay_of_forecast_id"], fid1)
        self.assertIsNone(right["replay_of_forecast_id"])
        self.assertEqual(left["versions"], detail2["versions"])
        self.assertEqual(right["versions"], detail1["versions"])
        self.assertEqual(left["snapshot"], detail2["snapshot"])
        self.assertEqual(right["snapshot"], detail1["snapshot"])
        self.assertEqual(left["metrics"], detail2["metrics"])
        self.assertEqual(right["metrics"], detail1["metrics"])
        self.assertEqual((left["scheme_id"], left["scheme_revision"]), (sid, 2))
        self.assertTrue(body["timeline_match"])
        self.assertEqual(list(body["metric_deltas"]), METRIC_KEYS)

        points = body["points"]
        self.assertEqual(len(points), 40)
        for row, point1, point2 in zip(points, detail2["points"], detail1["points"]):
            self.assertEqual(row["period_index"], point1["period_index"])
            self.assertEqual(row["left_timestamp"], point1["timestamp"])
            self.assertEqual(row["right_timestamp"], point2["timestamp"])
            self.assertEqual(row["left_sim_q_m3s"], point1["sim_q_m3s"])
            self.assertEqual(row["right_sim_q_m3s"], point2["sim_q_m3s"])
            self.assertEqual(row["left_observed_q_m3s"], point1["observed_q_m3s"])
            self.assertEqual(row["right_observed_q_m3s"], point2["observed_q_m3s"])
            self.assertEqual(row["left_error_q_m3s"], point1["sim_q_m3s"] - point1["observed_q_m3s"])
            self.assertEqual(row["right_error_q_m3s"], point2["sim_q_m3s"] - point2["observed_q_m3s"])
            # 同一快照与版本的回放必须逐点可复现：模拟差恒为 0。
            self.assertEqual(row["sim_diff_q_m3s"], 0.0)
            self.assertEqual(row["sim_diff_q_m3s"], row["left_sim_q_m3s"] - row["right_sim_q_m3s"])
        for key in METRIC_KEYS:
            self.assertEqual(body["metric_deltas"][key], 0.0, key)

        # 对比/导出均为只读：模型作业数、业务表与原预报均不变；重复请求结果一致。
        self.assertEqual(self.model_job_count(), before_jobs)
        self.assertEqual(self.db_snapshot(), before_db)
        again = self.client.get(f"/api/v1/forecasts/{fid2}/compare?with_forecast_id={fid1}", headers=self.tokens["chief"])
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json(), body)
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid1}", headers=self.forecaster).json(), detail1)
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid2}", headers=self.forecaster).json(), detail2)

        for role in ("admin", "forecaster", "chief", "inspector"):
            self.assertEqual(
                self.client.get(f"/api/v1/forecasts/{fid2}/compare?with_forecast_id={fid1}", headers=self.tokens[role]).status_code,
                200,
            )
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid2}/compare?with_forecast_id={fid1}").status_code, 401)
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid2}/compare", headers=self.forecaster).status_code, 422)
        same = self.client.get(f"/api/v1/forecasts/{fid1}/compare?with_forecast_id={fid1}", headers=self.forecaster)
        self.assertEqual(same.status_code, 422, same.text)
        self.assertEqual(same.json()["error"]["details"]["issues"][0]["reason"], "must_differ")
        missing = self.client.get(f"/api/v1/forecasts/{fid1}/compare?with_forecast_id=fc_missing", headers=self.forecaster)
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (404, "RESOURCE_NOT_FOUND"))
        self.assertEqual(self.client.get(f"/api/v1/forecasts/fc_missing/compare?with_forecast_id={fid1}", headers=self.forecaster).status_code, 404)

    def test_compare_two_successful_forecasts_across_schemes_and_timeline_mismatch(self) -> None:
        scheme_a = self.make_active("率定方案对比")
        fid_a = self.forecast(scheme_a["scheme_id"], key=uuid.uuid4().hex).json()["forecast_id"]
        detail_a = self.wait_forecast(fid_a)
        self.assertEqual(detail_a["task_status"], "succeeded", detail_a)

        created = self.create_scheme(
            "初值对照方案", param_set_name="initial-v0", param_set_version="0.1.0",
        )
        self.assertEqual(created.status_code, 201, created.text)
        sid_b = created.json()["scheme_id"]
        activated = self.client.post(
            f"/api/v1/schemes/{sid_b}/activate", json={"reason": "切换到初值对照"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        fid_b = self.forecast(sid_b, key=uuid.uuid4().hex).json()["forecast_id"]
        detail_b = self.wait_forecast(fid_b)
        self.assertEqual(detail_b["task_status"], "succeeded", detail_b)

        compared = self.client.get(
            f"/api/v1/forecasts/{fid_b}/compare?with_forecast_id={fid_a}", headers=self.forecaster
        )
        self.assertEqual(compared.status_code, 200, compared.text[:300])
        body = compared.json()
        self.assertTrue(body["timeline_match"])
        self.assertEqual(body["left"]["versions"]["param_set_name"], "initial-v0")
        self.assertEqual(body["right"]["versions"]["param_set_name"], "calib-2023A")
        self.assertEqual(body["right"]["metrics"], detail_a["metrics"])
        self.assertEqual(body["left"]["metrics"]["dc"], detail_b["metrics"]["dc"])
        self.assertGreater(abs(body["metric_deltas"]["dc"]), 1e-6)
        self.assertEqual(body["metric_deltas"]["dc"], detail_a["metrics"]["dc"] - detail_b["metrics"]["dc"])
        self.assertEqual(len(body["points"]), 40)
        for row, point_a, point_b in zip(body["points"], detail_a["points"], detail_b["points"]):
            self.assertEqual(row["sim_diff_q_m3s"], point_b["sim_q_m3s"] - point_a["sim_q_m3s"])
        # 对比不改写任何一方预报。
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid_a}", headers=self.forecaster).json(), detail_a)
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid_b}", headers=self.forecaster).json(), detail_b)

        # 不同时段数（2 时段窗口 vs 40 时段场次）无法按 period_index 对齐，409。
        short = self.forecast(sid_b, kind="operational", key=uuid.uuid4().hex, selection={
            "start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00",
        })
        self.assertEqual(short.status_code, 202, short.text)
        fid_short = short.json()["forecast_id"]
        short_detail = self.wait_forecast(fid_short)
        self.assertEqual(short_detail["task_status"], "succeeded", short_detail)
        self.assertEqual(len(short_detail["points"]), 2)
        mismatch = self.client.get(
            f"/api/v1/forecasts/{fid_a}/compare?with_forecast_id={fid_short}", headers=self.forecaster
        )
        self.assertEqual(mismatch.status_code, 409, mismatch.text)
        self.assertEqual(mismatch.json()["error"]["details"]["reason"], "comparison_timeline_mismatch")


class Uc3NotReadyTests(Day27Http):
    """无后台执行器：queued 预报不能导出误差分析，也不能参与对比。"""

    def test_queued_forecast_rejected_for_error_analysis_and_compare(self) -> None:
        scheme = self.make_active("排队态方案")
        sid = scheme["scheme_id"]
        queued = self.forecast(sid, key=uuid.uuid4().hex)
        self.assertEqual(queued.status_code, 202, queued.text)
        fid = queued.json()["forecast_id"]

        exported = self.client.get(f"/api/v1/forecasts/{fid}/error-analysis", headers=self.forecaster)
        self.assertEqual(exported.status_code, 409, exported.text)
        self.assertEqual(exported.json()["error"]["code"], "STATE_CONFLICT")
        self.assertEqual(exported.json()["error"]["details"]["current_status"], "queued")

        compared = self.client.get(
            f"/api/v1/forecasts/{fid}/compare?with_forecast_id={fid}_other", headers=self.forecaster
        )
        self.assertEqual(compared.status_code, 409, compared.text)
        self.assertEqual(compared.json()["error"]["details"]["current_status"], "queued")
        compared_other = self.client.get(
            f"/api/v1/forecasts/fc_missing/compare?with_forecast_id={fid}", headers=self.forecaster
        )
        self.assertEqual(compared_other.status_code, 404)


if __name__ == "__main__":
    unittest.main()

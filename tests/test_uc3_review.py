"""UC3 预报对比与误差分析导出：真实模型链路上的契约、角色、只读与冲突测试。"""
from __future__ import annotations

import csv
import io
import uuid

from test_day27 import METRIC_KEYS, Day27Http, ModelBackedHttp

ROLES = ("admin", "forecaster", "chief", "inspector")


class ForecastReviewTests(ModelBackedHttp):
    def _succeeded(self, scheme_id: str, *, kind: str = "historical_replay", selection: dict | None = None) -> dict:
        accepted = self.forecast(
            scheme_id, kind=kind, selection=selection or {"event_id": "event1"}, key=uuid.uuid4().hex,
        )
        self.assertEqual(accepted.status_code, 202, accepted.text)
        detail = self.wait_forecast(accepted.json()["forecast_id"])
        self.assertEqual(detail["task_status"], "succeeded", detail)
        return detail

    def _compare(self, base_id: str, other_id: str, role: str = "inspector"):
        return self.client.get(
            f"/api/v1/forecasts/{base_id}/compare",
            params={"other_forecast_id": other_id}, headers=self.tokens[role],
        )

    def _counts(self) -> tuple[int, int]:
        audit = self.client.get("/api/v1/audit-logs?limit=1", headers=self.admin)
        self.assertEqual(audit.status_code, 200, audit.text)
        forecasts = self.client.get("/api/v1/forecasts", headers=self.forecaster)
        self.assertEqual(forecasts.status_code, 200, forecasts.text)
        return audit.json()["total"], forecasts.json()["total"]

    def test_compare_identical_replays_is_read_only_and_available_to_all_roles(self) -> None:
        scheme = self.make_active("对比基线方案")
        sid = scheme["scheme_id"]
        base = self._succeeded(sid)
        other = self._succeeded(sid)
        # wait_forecast 返回的 detail 已包含本次测试应冻结的完整结果。
        frozen_base = self.client.get(f"/api/v1/forecasts/{base['forecast_id']}", headers=self.forecaster).json()
        before = self._counts()

        results: dict[str, dict] = {}
        for role in ROLES:
            response = self._compare(base["forecast_id"], other["forecast_id"], role)
            self.assertEqual(response.status_code, 200, (role, response.text))
            results[role] = response.json()
        self.assertTrue(all(payload == results["inspector"] for payload in results.values()))
        comparison = results["inspector"]

        self.assertEqual(set(comparison), {"base", "other", "points", "deltas"})
        self.assertEqual(
            set(comparison["base"]),
            {"forecast_id", "scheme_id", "scheme_name", "scheme_revision", "forecast_kind", "publish_status",
             "created_at", "finished_at", "versions", "snapshot", "metrics", "state_end"},
        )
        self.assertEqual(set(comparison["points"][0]),
                         {"period_index", "timestamp", "observed_q_m3s", "base_sim_q_m3s", "other_sim_q_m3s", "delta_q_m3s"})
        for label, side, detail in (("base", comparison["base"], base), ("other", comparison["other"], other)):
            self.assertEqual(side["forecast_id"], detail["forecast_id"], label)
            self.assertEqual(side["scheme_id"], sid)
            self.assertEqual(side["scheme_name"], scheme["name"])
            self.assertEqual(side["scheme_revision"], detail["scheme_revision"])
            self.assertEqual(side["forecast_kind"], "historical_replay")
            self.assertEqual(side["publish_status"], "draft")
            self.assertEqual(side["finished_at"], detail["finished_at"])
            self.assertEqual(side["versions"], detail["versions"])
            self.assertEqual(side["snapshot"], detail["snapshot"])
            self.assertEqual(side["metrics"], detail["metrics"])
            self.assertEqual(side["state_end"], detail["state_end"])

        self.assertEqual(len(comparison["points"]), len(base["points"]))
        for point, b, o in zip(comparison["points"], base["points"], other["points"]):
            self.assertEqual((point["period_index"], point["timestamp"]), (b["period_index"], b["timestamp"]))
            self.assertEqual(point["observed_q_m3s"], b["observed_q_m3s"])
            self.assertEqual(point["base_sim_q_m3s"], b["sim_q_m3s"])
            self.assertEqual(point["other_sim_q_m3s"], o["sim_q_m3s"])
            self.assertEqual(point["delta_q_m3s"], 0.0)
        self.assertEqual(set(comparison["deltas"]), METRIC_KEYS)
        self.assertTrue(all(value == 0.0 for value in comparison["deltas"].values()))

        reverse = self._compare(other["forecast_id"], base["forecast_id"])
        self.assertEqual(reverse.status_code, 200, reverse.text)
        reversed_body = reverse.json()
        self.assertEqual(reversed_body["base"]["forecast_id"], other["forecast_id"])
        self.assertEqual(reversed_body["other"]["forecast_id"], base["forecast_id"])
        for left, right in zip(reversed_body["points"], comparison["points"]):
            self.assertEqual(left["base_sim_q_m3s"], right["other_sim_q_m3s"])
            self.assertEqual(left["other_sim_q_m3s"], right["base_sim_q_m3s"])
            self.assertEqual(left["delta_q_m3s"], 0.0)
        self.assertTrue(all(value == 0.0 for value in reversed_body["deltas"].values()))

        # 对比是只读的：不新增预报、结果或审计记录，也不改动被比较的预报。
        self.assertEqual(self._counts(), before)
        after = self.client.get(f"/api/v1/forecasts/{base['forecast_id']}", headers=self.forecaster).json()
        self.assertEqual(after, frozen_base)

        missing = self.client.get(
            f"/api/v1/forecasts/{base['forecast_id']}/compare", headers=self.tokens["inspector"],
        )
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (422, "VALIDATION_ERROR"))
        empty = self.client.get(
            f"/api/v1/forecasts/{base['forecast_id']}/compare?other_forecast_id=", headers=self.tokens["inspector"],
        )
        self.assertEqual((empty.status_code, empty.json()["error"]["code"]), (422, "VALIDATION_ERROR"))
        self.assertEqual(self._compare(base["forecast_id"], "fc_missing").status_code, 404)
        self.assertEqual(
            self._compare(base["forecast_id"], "fc_missing").json()["error"]["code"], "RESOURCE_NOT_FOUND",
        )
        self.assertEqual(self._compare("fc_missing", other["forecast_id"]).status_code, 404)
        self.assertEqual(self._compare(base["forecast_id"], other["forecast_id"], role="admin").status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/v1/forecasts/{base['forecast_id']}/compare?other_forecast_id={other['forecast_id']}").status_code,
            401,
        )

    def test_compare_different_active_schemes_reports_signed_deltas(self) -> None:
        first = self.make_active("率定基线方案")
        base = self._succeeded(first["scheme_id"])
        created = self.create_scheme("初值对照方案", param_set_name="initial-v0", param_set_version="0.1.0")
        self.assertEqual(created.status_code, 201, created.text)
        second_sid = created.json()["scheme_id"]
        activated = self.client.post(
            f"/api/v1/schemes/{second_sid}/activate", json={"reason": "切换初值对照"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        other = self._succeeded(second_sid)
        self.assertEqual(other["versions"]["param_set_name"], "initial-v0")

        response = self._compare(base["forecast_id"], other["forecast_id"])
        self.assertEqual(response.status_code, 200, response.text)
        comparison = response.json()
        self.assertEqual(comparison["base"]["scheme_id"], first["scheme_id"])
        self.assertEqual(comparison["other"]["scheme_id"], second_sid)
        self.assertEqual(comparison["base"]["scheme_revision"], base["scheme_revision"])
        self.assertEqual(comparison["other"]["scheme_revision"], other["scheme_revision"])
        self.assertEqual(comparison["base"]["metrics"], base["metrics"])
        self.assertEqual(comparison["other"]["metrics"], other["metrics"])

        nonzero_points = False
        for point, b, o in zip(comparison["points"], base["points"], other["points"]):
            self.assertEqual(point["observed_q_m3s"], b["observed_q_m3s"])
            self.assertEqual(point["base_sim_q_m3s"], b["sim_q_m3s"])
            self.assertEqual(point["other_sim_q_m3s"], o["sim_q_m3s"])
            expected = round(o["sim_q_m3s"] - b["sim_q_m3s"], 6)
            expected = expected if expected != 0 else 0.0
            self.assertEqual(point["delta_q_m3s"], expected)
            nonzero_points = nonzero_points or expected != 0.0
        self.assertTrue(nonzero_points, "不同参数方案在同一事件上应产生非零模拟差值")

        nonzero_metrics = False
        for key in METRIC_KEYS:
            b_value, o_value = base["metrics"][key], other["metrics"][key]
            expected = None if b_value is None or o_value is None else round(o_value - b_value, 6)
            expected = 0.0 if expected == 0 else expected
            self.assertEqual(comparison["deltas"][key], expected, key)
            nonzero_metrics = nonzero_metrics or expected not in (None, 0.0)
        self.assertTrue(nonzero_metrics)

        # 交换比较方向后，逐点与逐指标差值取反。
        reverse = self._compare(other["forecast_id"], base["forecast_id"]).json()
        for left, right in zip(reverse["points"], comparison["points"]):
            self.assertEqual(left["base_sim_q_m3s"], right["other_sim_q_m3s"])
            self.assertEqual(left["other_sim_q_m3s"], right["base_sim_q_m3s"])
            self.assertEqual(left["delta_q_m3s"], -right["delta_q_m3s"] if right["delta_q_m3s"] != 0 else 0.0)
        for key in METRIC_KEYS:
            delta = comparison["deltas"][key]
            self.assertEqual(reverse["deltas"][key], None if delta is None else (-delta if delta != 0 else 0.0), key)

    def test_compare_rejects_timeline_and_observed_baseline_mismatch(self) -> None:
        scheme = self.make_active("对比冲突方案")
        sid = scheme["scheme_id"]
        replay = self._succeeded(sid)
        short = self._succeeded(sid, kind="operational", selection={
            "start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00",
        })
        self.assertEqual(len(replay["points"]), 40)
        self.assertEqual(len(short["points"]), 2)
        mismatch = self._compare(replay["forecast_id"], short["forecast_id"])
        self.assertEqual(mismatch.status_code, 409, mismatch.text)
        error = mismatch.json()["error"]
        self.assertEqual(error["code"], "STATE_CONFLICT")
        self.assertEqual(error["details"]["reason"], "timeline_mismatch")
        self.assertEqual(error["details"]["base_periods"], 40)
        self.assertEqual(error["details"]["other_periods"], 2)

        full = self._succeeded(sid, kind="operational", selection={
            "start_at": "2023-06-21T16:00:00Z", "end_at": "2023-07-01T10:00:00Z",
        })
        self.assertEqual(len(full["points"]), 40)
        self.assertTrue(all(point["observed_q_m3s"] is None for point in full["points"]))
        baseline = self._compare(replay["forecast_id"], full["forecast_id"])
        self.assertEqual(baseline.status_code, 409, baseline.text)
        error = baseline.json()["error"]
        self.assertEqual(error["code"], "STATE_CONFLICT")
        self.assertEqual(error["details"]["reason"], "observed_baseline_mismatch")
        self.assertEqual(error["details"]["base_periods"], 40)
        self.assertEqual(error["details"]["other_periods"], 40)
        # 冲突不改变两条已成功预报的冻结结果。
        self.assertEqual(self._compare(replay["forecast_id"], replay["forecast_id"]).json()["error"]["details"]["reason"], "same_forecast")

    def test_error_analysis_csv_is_complete_read_only_and_role_accessible(self) -> None:
        scheme = self.make_active("误差分析导出方案")
        detail = self._succeeded(scheme["scheme_id"])
        fid = detail["forecast_id"]
        before = self._counts()
        payloads: list[bytes] = []
        for role in ROLES:
            response = self.client.get(f"/api/v1/forecasts/{fid}/error-analysis", headers=self.tokens[role])
            self.assertEqual(response.status_code, 200, (role, response.text))
            payloads.append(response.content)
            if role == "inspector":
                self.assertEqual(response.headers["content-type"], "text/csv; charset=utf-8")
                disposition = response.headers["content-disposition"]
                self.assertIn("attachment", disposition)
                self.assertIn(f"forecast-{fid}-error-analysis.csv", disposition)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertTrue(all(payload == payloads[0] for payload in payloads))
        raw = payloads[0]
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "导出 CSV 应带 UTF-8 BOM 以便表格软件打开")
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        self.assertEqual(
            rows[0],
            ["period_index", "timestamp", "observed_q_m3s", "sim_q_m3s", "error_q_m3s",
             "abs_error_q_m3s", "relative_error_pct"],
        )
        self.assertIn([], rows, "逐时段表与指标汇总表之间应空一行")
        blank = rows.index([])
        data = rows[1:blank]
        self.assertEqual(len(data), len(detail["points"]))
        for row, point in zip(data, detail["points"]):
            self.assertEqual((int(row[0]), row[1]), (point["period_index"], point["timestamp"]))
            observed, simulated = point["observed_q_m3s"], point["sim_q_m3s"]
            self.assertEqual(float(row[2]), observed)
            self.assertEqual(float(row[3]), simulated)
            error = simulated - observed
            self.assertAlmostEqual(float(row[4]), round(error, 6), places=6)
            self.assertAlmostEqual(float(row[5]), round(abs(error), 6), places=6)
            if observed == 0:
                self.assertEqual(row[6], "")
            else:
                self.assertAlmostEqual(float(row[6]), round(error / observed * 100, 6), places=6)
        summary_rows = rows[blank + 1:]
        self.assertEqual(summary_rows[0], ["metric", "value"])
        summary = dict(summary_rows[1:])
        self.assertEqual(set(summary), METRIC_KEYS | {"na_reason"})
        for key in METRIC_KEYS:
            expected = detail["metrics"][key]
            if expected is None:
                self.assertEqual(summary[key], "", key)
            else:
                self.assertEqual(float(summary[key]), expected, key)
        expected_reason = detail["metrics"]["na_reason"]
        self.assertEqual(summary["na_reason"], "" if expected_reason is None else expected_reason)
        # 导出同样是只读的：角色请求不产生预报、结果或审计记录。
        self.assertEqual(self._counts(), before)

        bad_format = self.client.get(f"/api/v1/forecasts/{fid}/error-analysis?format=json", headers=self.tokens["inspector"])
        self.assertEqual((bad_format.status_code, bad_format.json()["error"]["code"]), (422, "VALIDATION_ERROR"))
        self.assertEqual(
            self.client.get(f"/api/v1/forecasts/{fid}/error-analysis").status_code, 401,
        )


class ForecastReviewQueuedTests(Day27Http):
    def test_review_endpoints_require_succeeded_results_and_reject_bad_queries(self) -> None:
        scheme = self.make_active("排队态校验方案")
        first = self.forecast(scheme["scheme_id"], key=uuid.uuid4().hex)
        second = self.forecast(scheme["scheme_id"], key=uuid.uuid4().hex)
        self.assertEqual((first.status_code, second.status_code), (202, 202))
        first_id, second_id = first.json()["forecast_id"], second.json()["forecast_id"]
        self.assertTrue(all(self.client.get(f"/api/v1/forecasts/{i}", headers=self.forecaster).json()["task_status"] == "queued"
                            for i in (first_id, second_id)))

        blocked = self._compare(first_id, second_id)
        self.assertEqual(blocked.status_code, 409, blocked.text)
        error = blocked.json()["error"]
        self.assertEqual(error["code"], "STATE_CONFLICT")
        self.assertEqual(error["details"]["reason"], "forecast_not_succeeded")
        self.assertEqual((error["details"]["forecast_id"], error["details"]["current_status"]), (first_id, "queued"))

        # 与自身比较的规则先于成功状态校验生效，避免对同一预报做无意义对比。
        same = self._compare(first_id, first_id)
        self.assertEqual(same.status_code, 409)
        self.assertEqual(same.json()["error"]["details"]["reason"], "same_forecast")

        export = self.client.get(f"/api/v1/forecasts/{first_id}/error-analysis", headers=self.tokens["inspector"])
        self.assertEqual(export.status_code, 409, export.text)
        self.assertEqual(export.json()["error"]["code"], "STATE_CONFLICT")
        self.assertEqual(export.json()["error"]["details"]["reason"], "forecast_not_succeeded")
        self.assertEqual((export.json()["error"]["details"]["forecast_id"], export.json()["error"]["details"]["current_status"]),
                         (first_id, "queued"))

        self.assertEqual(self.client.get(f"/api/v1/forecasts/{first_id}/error-analysis").status_code, 401)
        self.assertEqual(self._compare("fc_missing", second_id).status_code, 404)
        self.assertEqual(self._compare("fc_missing", second_id).json()["error"]["code"], "RESOURCE_NOT_FOUND")
        # 基准预报尚未成功时先报状态冲突；成功预报的“另一条不存在”在真实链路用例中返回 404。
        missing_other = self._compare(first_id, "fc_missing")
        self.assertEqual((missing_other.status_code, missing_other.json()["error"]["details"]["reason"]),
                         (409, "forecast_not_succeeded"))
        missing_export = self.client.get("/api/v1/forecasts/fc_missing/error-analysis", headers=self.tokens["inspector"])
        self.assertEqual((missing_export.status_code, missing_export.json()["error"]["code"]), (404, "RESOURCE_NOT_FOUND"))
        bad_compare_format = self.client.get(
            f"/api/v1/forecasts/{first_id}/compare?other_forecast_id={second_id}&format=csv", headers=self.tokens["inspector"],
        )
        self.assertEqual((bad_compare_format.status_code, bad_compare_format.json()["error"]["code"]), (422, "VALIDATION_ERROR"))
        bad_export_format = self.client.get(f"/api/v1/forecasts/{first_id}/error-analysis?format=json", headers=self.tokens["inspector"])
        self.assertEqual((bad_export_format.status_code, bad_export_format.json()["error"]["code"]), (422, "VALIDATION_ERROR"))

        # 失败请求不改变预报记录数量，两条预报仍处于排队态。
        listed = self.client.get("/api/v1/forecasts", headers=self.forecaster)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["total"], 2)

    def _compare(self, base_id: str, other_id: str):
        return self.client.get(
            f"/api/v1/forecasts/{base_id}/compare", params={"other_forecast_id": other_id}, headers=self.tokens["inspector"],
        )

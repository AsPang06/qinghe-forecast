"""质量收口阶段 E1：新安江模型水量平衡、边界强迫与指标单元测试。"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qinghe.config import load_named_param_set  # noqa: E402
from qinghe.golden import load_all_events  # noqa: E402
from xaj import simulate  # noqa: E402
from xaj.metrics import dc, evaluate  # noqa: E402


def storage(state: dict[str, float]) -> float:
    return float(state["WU"] + state["WL"] + state["WD"] + state["S"])


def effective_initial_state(params, raw: dict[str, float]) -> dict[str, float]:
    """与 simulate() 入口一致的容量归一化：初始 S 超过 SM 的部分不参与蓄水。"""
    state = dict(raw)
    state["WU"] = min(float(state["WU"]), params.WUM)
    state["WL"] = min(float(state["WL"]), params.WLM)
    state["WD"] = min(float(state["WD"]), params.WDM)
    state["S"] = min(float(state["S"]), params.SM)
    return state


def water_balance_residual(rain, evap, params, initial_state) -> tuple[float, float, float, float]:
    result = simulate(rain, evap, params, initial_state)
    precipitation = float(np.sum(rain))
    evaporation = float(np.sum(result["E"]))
    runoff = float(np.sum(result["R"]))
    delta_storage = storage(result["state_end"]) - storage(effective_initial_state(params, initial_state))
    residual = precipitation - evaporation - runoff - delta_storage
    return residual, precipitation, evaporation, runoff


class WaterBalanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.params = load_named_param_set("calib-2023A").to_engine()
        cls.events = load_all_events()

    def test_four_frozen_events_close_water_balance(self) -> None:
        for event_id, event in self.events.items():
            with self.subTest(event_id=event_id):
                residual, precipitation, _, _ = water_balance_residual(
                    event.rainfall_mm, event.evaporation_mm, self.params, event.initial_state,
                )
                self.assertLessEqual(abs(residual), 1e-6 * precipitation)
                # 修复后应达到浮点舍入量级（远小于 1e-6·P）。
                self.assertLess(abs(residual), 1e-9 * max(precipitation, 1.0))

    def test_initial_storage_above_capacity_is_documented_normalization(self) -> None:
        event = self.events["event1"]
        raw = dict(event.initial_state)
        normalized = effective_initial_state(self.params, raw)
        self.assertGreater(raw["S"], self.params.SM)
        self.assertEqual(normalized["S"], self.params.SM)
        self.assertAlmostEqual(storage(raw) - storage(normalized), raw["S"] - self.params.SM, places=12)
        first = simulate(event.rainfall_mm, event.evaporation_mm, self.params, raw)
        second = simulate(event.rainfall_mm, event.evaporation_mm, self.params, normalized)
        # 超出容量的初始自由水被入口截断，不改变产汇流过程；平衡账只能用有效初值。
        np.testing.assert_allclose(first["Q"], second["Q"], rtol=0, atol=1e-12)
        self.assertAlmostEqual(storage(first["state_end"]), storage(second["state_end"]), places=9)

    def test_all_zero_forcing_keeps_state_and_zero_runoff(self) -> None:
        periods = 24
        rain = [0.0] * periods
        evap = [0.0] * periods
        initial = dict(self.events["event1"].initial_state)
        result = simulate(rain, evap, self.params, initial)
        np.testing.assert_array_equal(np.asarray(result["R"], dtype=float), np.zeros(periods))
        np.testing.assert_array_equal(np.asarray(result["E"], dtype=float), np.zeros(periods))
        # 无降雨、无蒸发时无产流；但初始自由水与壤中流/地下水库仍按退水规律释放基流。
        q = np.asarray(result["Q"], dtype=float)
        self.assertTrue(np.all(q > 0.0))
        self.assertTrue(np.all(np.diff(q) <= 1e-12))
        before = effective_initial_state(self.params, initial)
        # 无蒸发时三层张力水只做内部再分配，总蓄水与自由水 S 保持不变。
        self.assertAlmostEqual(
            sum(result["state_end"][key] for key in ("WU", "WL", "WD")),
            before["WU"] + before["WL"] + before["WD"], places=9,
        )
        self.assertAlmostEqual(result["state_end"]["S"], before["S"], places=9)
        for key in ("QS", "QI", "QG"):
            self.assertLess(result["state_end"][key], initial[key])
            self.assertGreaterEqual(result["state_end"][key], 0.0)

    def test_all_zero_rain_with_evaporation_only_dries_storage(self) -> None:
        periods = 80
        rain = [0.0] * periods
        evap = [4.0] * periods
        initial = effective_initial_state(self.params, self.events["event2"].initial_state)
        residual, precipitation, evaporation, runoff = water_balance_residual(rain, evap, self.params, initial)
        self.assertEqual(precipitation, 0.0)
        self.assertEqual(runoff, 0.0)
        self.assertLessEqual(abs(residual), 1e-9)
        self.assertGreater(evaporation, 0.0)
        result = simulate(rain, evap, self.params, initial)
        self.assertGreaterEqual(float(np.min(result["E"])), 0.0)
        self.assertGreaterEqual(float(np.min(result["W"])), 0.0)
        self.assertLessEqual(float(result["W"][-1]), self.params.WM + 1e-9)

    def test_continuous_extreme_rain_stays_finite_bounded_and_conservative(self) -> None:
        periods = 240
        rain = [180.0] * periods
        evap = [1.0] * periods
        initial = effective_initial_state(self.params, self.events["event3"].initial_state)
        residual, precipitation, evaporation, runoff = water_balance_residual(rain, evap, self.params, initial)
        self.assertLessEqual(abs(residual), 1e-6 * precipitation)
        self.assertGreater(runoff, 0.9 * precipitation)
        result = simulate(rain, evap, self.params, initial)
        for key in ("Q", "Q_in", "QS", "QI", "QG", "R", "E", "W", "S"):
            values = np.asarray(result[key], dtype=float)
            self.assertTrue(np.all(np.isfinite(values)), key)
            self.assertTrue(np.all(values >= 0.0), key)
        self.assertTrue(np.all(np.asarray(result["W"], dtype=float) <= self.params.WM + 1e-9))
        self.assertTrue(np.all(np.asarray(result["S"], dtype=float) <= self.params.SM + 1e-9))
        self.assertTrue(all(math.isfinite(value) for value in result["state_end"].values()))

    def test_extreme_drought_never_creates_water(self) -> None:
        periods = 200
        rain = [0.0] * periods
        evap = [80.0] * periods
        initial = effective_initial_state(self.params, self.events["event1"].initial_state)
        residual, _, evaporation, runoff = water_balance_residual(rain, evap, self.params, initial)
        self.assertLessEqual(abs(residual), 1e-9)
        self.assertEqual(runoff, 0.0)
        # 蒸发不能超过初始蓄水，且长期无雨应基本耗干三层张力水；
        # 自由水 S 不参与蒸发，保持受 SM 约束的既有语义。
        self.assertLessEqual(evaporation, storage(initial) + 1e-9)
        result = simulate(rain, evap, self.params, initial)
        self.assertGreaterEqual(float(np.min(result["E"])), 0.0)
        self.assertGreaterEqual(float(np.min(result["W"])), 0.0)
        self.assertGreaterEqual(float(np.min(result["S"])), 0.0)
        self.assertLess(result["W"][-1], 1e-6)
        self.assertAlmostEqual(result["S"][-1], initial["S"], places=9)
        for key in ("Q", "Q_in", "QS", "QI", "QG", "R", "W", "S"):
            self.assertTrue(np.all(np.isfinite(np.asarray(result[key], dtype=float))), key)

    def test_impermeable_area_runoff_is_debited_from_storage_not_created(self) -> None:
        # 单时段、正 PE：旧实现残差恰为 PE_pos·IM；修复后账目闭合。
        params = self.params
        rain = [30.0]
        evap = [0.0]
        initial = effective_initial_state(params, self.events["event1"].initial_state)
        result = simulate(rain, evap, params, initial)
        delta = storage(result["state_end"]) - storage(initial)
        residual = float(rain[0] - result["E"][0] - result["R"][0] - delta)
        self.assertLess(abs(residual), 1e-10)
        self.assertGreater(result["RS_mm"][0], 0.0)


class MetricsUnitTests(unittest.TestCase):
    def test_perfect_series_scores_one_with_zero_error(self) -> None:
        values = [10.0, 20.0, 40.0, 80.0, 50.0, 30.0, 20.0, 10.0]
        result = evaluate(values, values)
        self.assertAlmostEqual(result["dc"], 1.0, places=12)
        self.assertAlmostEqual(result["rmse"], 0.0, places=12)
        self.assertAlmostEqual(result["vol_obs_mm"], result["vol_sim_mm"], places=12)
        self.assertEqual(result["peak_obs"], max(values))

    def test_constant_simulation_has_no_skill_and_peak_error_is_reported(self) -> None:
        observed = [10.0, 20.0, 40.0, 80.0, 50.0, 30.0]
        simulated = [20.0, 30.0, 50.0, 60.0, 40.0, 20.0]
        result = evaluate(observed, simulated)
        for key in ("dc", "rmse", "kge", "peak_err_pct", "peak_time_err_h", "vol_err_pct"):
            self.assertIn(key, result)
            self.assertTrue(math.isfinite(float(result[key])), key)
        self.assertLess(result["dc"], 1.0)
        self.assertGreater(result["rmse"], 0.0)
        self.assertLessEqual(dc(observed, [observed[0]] * len(observed)), 0.0)


if __name__ == "__main__":
    unittest.main()

"""一期运行引擎的包边界与数值接口冒烟测试。"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qinghe.config import load_named_param_set  # noqa: E402
from qinghe.golden import load_all_events  # noqa: E402
from xaj import PARAM_NAMES, Params, State, grade, simulate  # noqa: E402


class EngineContractTests(unittest.TestCase):
    def test_package_import_does_not_require_pandas(self) -> None:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "src")
        probe = (
            "import sys, xaj; "
            "assert 'pandas' not in sys.modules, 'xaj 包初始化不应导入 pandas'; "
            "assert xaj.__version__ == '1.0.0'; "
            "assert callable(xaj.simulate)"
        )
        completed = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, env=env, text=True, capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_parameter_order_and_roundtrip(self) -> None:
        self.assertEqual(len(PARAM_NAMES), 16)
        self.assertEqual(PARAM_NAMES[0], "K")
        self.assertEqual(PARAM_NAMES[-1], "X")
        mapping = {name: 1.0 for name in PARAM_NAMES}
        engine_params = Params.from_mapping(mapping)
        self.assertAlmostEqual(engine_params.WM, 3.0)
        self.assertEqual(tuple(engine_params.as_dict()), tuple(PARAM_NAMES))
        state = State.from_mapping({key: 1.0 for key in ("WU", "WL", "WD", "S", "QS", "QI", "QG")})
        self.assertEqual(state.S, 1.0)

    def test_four_event_forward_interfaces(self) -> None:
        params = load_named_param_set("calib-2023A").to_engine()
        for event_id, event in load_all_events().items():
            with self.subTest(event_id=event_id):
                first = simulate(event.rainfall_mm, event.evaporation_mm, params, event.initial_state)
                second = simulate(event.rainfall_mm, event.evaporation_mm, params, event.initial_state)
                for key in ("Q", "Q_in", "QS", "QI", "QG", "R", "E", "W", "S"):
                    values = np.asarray(first[key], dtype=float)
                    self.assertEqual(values.shape, (40,), key)
                    self.assertTrue(np.all(np.isfinite(values)), key)
                self.assertTrue(np.all(np.asarray(first["Q"]) >= 0))
                self.assertEqual(set(first["state_end"]), {"WU", "WL", "WD", "S", "QS", "QI", "QG"})
                np.testing.assert_array_equal(first["Q"], second["Q"])

    def test_grade_thresholds_are_frozen(self) -> None:
        self.assertEqual(grade(0.90), "甲级")
        self.assertEqual(grade(0.70), "乙级")
        self.assertEqual(grade(0.50), "丙级")


if __name__ == "__main__":
    unittest.main()

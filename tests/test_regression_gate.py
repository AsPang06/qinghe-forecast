"""DC 门禁边界与四场正式回归的测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(TESTS))

import regression  # noqa: E402


class RegressionGateTests(unittest.TestCase):
    def test_drop_exactly_one_hundredth_passes(self) -> None:
        self.assertTrue(regression.dc_gate(0.9897, 0.9997))

    def test_drop_greater_than_one_hundredth_fails(self) -> None:
        self.assertFalse(regression.dc_gate(0.989699, 0.9997))

    def test_improvement_always_passes(self) -> None:
        self.assertTrue(regression.dc_gate(0.9999, 0.9997))

    def test_real_four_event_regression(self) -> None:
        results = regression.run_regression()
        self.assertEqual([item.event_id for item in results], ["event1", "event2", "event3", "event4"])
        for item in results:
            with self.subTest(event_id=item.event_id):
                self.assertTrue(item.passed)
                # 12/29 水量平衡修复后 DC 相对一期冻结参考值有 1e-5 量级漂移
                # （有的场次略优、有的略降）：只约束下降不得超过冻结门限 0.01。
                self.assertLessEqual(item.drop, 0.01)
                self.assertGreater(item.dc, 0.99)


if __name__ == "__main__":
    unittest.main()

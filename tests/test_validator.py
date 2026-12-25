"""迁入的一期数据校验器回归（需要 pandas；缺失时显式跳过）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

try:
    from xaj.validator import load_event
except ImportError as exc:  # 当前解释器未装 pandas
    load_event = None
    IMPORT_ERROR = str(exc)
else:
    IMPORT_ERROR = ""

QC_DIR = ROOT / "tests" / "data" / "qc"


@unittest.skipIf(load_event is None, f"pandas unavailable: {IMPORT_ERROR}")
class ValidatorTests(unittest.TestCase):
    def test_normal_sample_passes(self) -> None:
        df, issues = load_event(QC_DIR / "event1_正常.csv")
        self.assertEqual(issues, [])
        self.assertEqual(len(df), 40)

    def test_missing_empty_and_sentinel(self) -> None:
        _, issues = load_event(QC_DIR / "event1_缺测.csv")
        found = [item for item in issues if item.startswith("缺测")]
        self.assertEqual(len(found), 2)
        self.assertTrue(any("P_白沙" in item and "空值" in item for item in found))
        self.assertTrue(any("-999" in item for item in found))

    def test_negative_rainfall(self) -> None:
        _, issues = load_event(QC_DIR / "event1_负值.csv")
        found = [item for item in issues if item.startswith("负值")]
        self.assertEqual(len(found), 1)
        self.assertIn("P_龙潭", found[0])
        self.assertIn("-2.5", found[0])

    def test_disordered_time(self) -> None:
        _, issues = load_event(QC_DIR / "event1_乱序.csv")
        found = [item for item in issues if item.startswith("乱序")]
        self.assertTrue(any("时间回退" in item for item in found))
        self.assertTrue(any("间隔" in item for item in found))

    def test_strict_mode_raises(self) -> None:
        with self.assertRaises(ValueError):
            load_event(QC_DIR / "event1_缺测.csv", strict=True)


if __name__ == "__main__":
    unittest.main()

"""黄金资料、参数集与冻结基线的可追溯性测试。"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qinghe.config import ConfigError, load_named_param_set, validate_param_document  # noqa: E402
from qinghe.golden import GOLDEN_DIR, GoldenDataError, load_all_events, load_event, load_manifest  # noqa: E402


class GoldenDatasetTests(unittest.TestCase):
    def test_manifest_hashes_match_repository_bytes(self) -> None:
        manifest = load_manifest()
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(len(manifest["files"]), 15)
        for item in manifest["files"]:
            with self.subTest(path=item["path"]):
                target = ROOT / item["path"]
                self.assertTrue(target.is_file(), item["path"])
                actual = hashlib.sha256(target.read_bytes()).hexdigest()
                self.assertEqual(actual, item["sha256"])
                self.assertEqual(len(item["source_sha256"]), 64)

    def test_all_four_events_match_index(self) -> None:
        events = load_all_events()
        self.assertEqual(list(events), ["event1", "event2", "event3", "event4"])
        for event_id, event in events.items():
            with self.subTest(event_id=event_id):
                self.assertEqual(event.n_periods, 40)
                self.assertEqual(len(event.rainfall_mm), 40)
                self.assertEqual(len(event.evaporation_mm), 40)
                self.assertEqual(len(event.observed_q_m3s), 40)
                self.assertEqual(len(event.station_rain_mm), 6)
                self.assertEqual(event.start[:10], event.timestamps[0][:10])
                self.assertGreater(float(event.observed_q_m3s.max()), 0)
        self.assertEqual(events["event4"].role, "检验")
        self.assertEqual(events["event1"].role, "率定1")
        with self.assertRaises(GoldenDataError):
            load_event("event5")

    def test_parameter_sets_are_valid_and_distinct(self) -> None:
        calibrated = load_named_param_set("calib-2023A")
        initial = load_named_param_set("initial-v0")
        self.assertEqual((calibrated.name, calibrated.version), ("calib-2023A", "1.0.0"))
        self.assertEqual((initial.name, initial.version), ("initial-v0", "0.1.0"))
        self.assertEqual(len(calibrated.parameters), 16)
        self.assertAlmostEqual(initial.parameters["SM"], 35.0)
        self.assertNotEqual(calibrated.sha256, initial.sha256)
        # 参数集内容只能来自一期发布的六位小数 CSV。
        with (GOLDEN_DIR / "phase1" / "best_params.csv").open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 16)
        for row in rows:
            name = row["参数"]
            self.assertAlmostEqual(calibrated.parameters[name], float(row["率定值"]), places=6)

    def test_parameter_loader_rejects_unknown_key(self) -> None:
        import yaml

        document = yaml.safe_load((ROOT / "configs" / "params" / "qinghe" / "initial-v0.yaml").read_text(encoding="utf-8"))
        document["parameters"]["NOT_A_PARAM"] = 1.0
        with self.assertRaises(ConfigError):
            validate_param_document(document, source="<test-invalid-param>")

    def test_frozen_baseline_binds_engine_and_parameter_set(self) -> None:
        baseline = json.loads((GOLDEN_DIR / "baseline.json").read_text(encoding="utf-8"))
        params = load_named_param_set("calib-2023A")
        self.assertEqual(baseline["parameter_set"]["yaml_sha256"], params.sha256)
        self.assertEqual(baseline["gate"]["max_drop"], 0.01)
        for filename, key in (("model.py", "model_py_sha256"), ("metrics.py", "metrics_py_sha256")):
            actual = hashlib.sha256((ROOT / "src" / "xaj" / filename).read_bytes()).hexdigest()
            self.assertEqual(baseline["engine"][key], actual)
        published = json.loads((GOLDEN_DIR / "phase1" / "calibration_result.json").read_text(encoding="utf-8"))
        for event_id, item in baseline["events"].items():
            with self.subTest(event_id=event_id):
                if event_id == "event4":
                    self.assertAlmostEqual(item["dc"], published["validation"]["dc"], places=6)
                else:
                    self.assertAlmostEqual(item["dc"], published["metrics"][event_id]["dc"], places=6)
        for name, published_value in published["params"].items():
            self.assertAlmostEqual(params.parameters[name], published_value, places=6)


if __name__ == "__main__":
    unittest.main()

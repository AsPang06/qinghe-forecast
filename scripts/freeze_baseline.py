"""从冻结参数集与黄金数据重新生成四场基线参考值。

仅在有意升级基线时运行；日常测试只读取 ``data/golden/baseline.json``。
注意：重新生成不等于允许放宽门禁，变更须在 PR 中说明。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qinghe.config import load_named_param_set, sha256_file  # noqa: E402
from qinghe.golden import load_all_events  # noqa: E402
from xaj import evaluate, simulate  # noqa: E402

MAX_DC_DROP = 0.01


def main() -> int:
    param_set = load_named_param_set("calib-2023A")
    events = load_all_events()
    metrics: dict[str, dict[str, object]] = {}
    for event_id, event in events.items():
        result = simulate(event.rainfall_mm, event.evaporation_mm, param_set.to_engine(), event.initial_state)
        values = evaluate(event.observed_q_m3s, result["Q"])
        metrics[event_id] = {
            "role": event.role,
            # 保留 IEEE-754 双精度全值，避免人为舍入造成伪微小回退。
            "dc": values["dc"],
            "rmse": values["rmse"],
            "kge": values["kge"],
            "peak_obs_m3s": values["peak_obs"],
            "peak_sim_m3s": values["peak_sim"],
            "peak_err_pct": values["peak_err_pct"],
            "peak_time_err_h": values["peak_time_err_h"],
            "runoff_depth_obs_mm": values["vol_obs_mm"],
            "runoff_depth_sim_mm": values["vol_sim_mm"],
            "runoff_depth_err_pct": values["vol_err_pct"],
        }
    baseline = {
        "schema_version": 1,
        "name": "qinghe-phase1-baseline",
        "generated_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "purpose": "冻结一期四场实测/模拟基线与 DC 防回退门禁；回归覆盖 3 场率定 + 1 场独立检验。",
        "engine": {
            "package": "xaj",
            "version": "1.0.0",
            "upstream_repo": "xaj-calibration",
            "upstream_commit": "68c35e97fe20ecf6ba68ab5cb19d074038c61e74",
            "model_py_sha256": sha256_file(ROOT / "src" / "xaj" / "model.py"),
            "metrics_py_sha256": sha256_file(ROOT / "src" / "xaj" / "metrics.py"),
        },
        "parameter_set": {
            "name": param_set.name,
            "version": param_set.version,
            "yaml_sha256": param_set.sha256,
        },
        "gate": {
            "metric": "dc",
            "max_drop": MAX_DC_DROP,
            "rule": "每场 current_dc >= reference_dc - max_drop；drop > max_drop 则非零退出。",
        },
        "events": metrics,
    }
    target = ROOT / "data" / "golden" / "baseline.json"
    target.write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"已写入 {target.relative_to(ROOT)}（{len(metrics)} 场）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

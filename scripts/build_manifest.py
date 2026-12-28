"""重建黄金数据/参数集 manifest。

只在经评审地更新黄金数据或参数集后运行：``python scripts/build_manifest.py``。
manifest 自身不列入哈希清单；测试会逐项复算文件 SHA-256。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "data" / "golden"


def digest(relative: str) -> str:
    return hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()


def entry(path: str, role: str, source: str, note: str, source_sha256: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "path": path,
        "role": role,
        "sha256": digest(path),
        "source": source,
        "note": note,
    }
    if source_sha256 is None:
        # 同字节副本的源 hash 与仓库副本 hash 相同。
        item["source_sha256"] = digest(path)
    else:
        item["source_sha256"] = source_sha256
    return item


def main() -> int:
    files = [
        entry("data/golden/basin_info.csv", "basin_metadata", "青河流域数据包-学生版/basin_info.csv", "虚拟教学流域：F=2000 km²，Δt=6 h，6 个雨量站。"),
        entry("data/golden/events_index.csv", "event_index", "青河流域数据包-学生版/events_index.csv", "4 场场次元数据与初始状态；洪峰时段序号 1 起始。"),
    ]
    for event_id in ("event1", "event2", "event3", "event4"):
        files.append(
            entry(
                f"data/golden/events/{event_id}.csv",
                "golden_event",
                f"青河流域数据包-学生版/events/{event_id}.csv",
                "40×6h 时段；站点雨量、面雨量、蒸发皿蒸发、实测出口流量。",
            )
        )
    files += [
        entry("data/golden/params_initial.csv", "parameter_source_initial", "青河流域数据包-学生版/params_initial.csv", "初值、含义、单位、参考范围；登记为参数集 initial-v0。"),
        entry("data/golden/phase1/best_params.csv", "phase1_calibrated_params", "xaj-calibration/outputs/calibration/best_params.csv", "一期发布值（6 位小数）；登记为参数集 calib-2023A。", "9658d22c87c46e10f376ebc65b9dd46e2872d4534e1c7612e6a4510190bab0ff"),
        entry("data/golden/phase1/calibration_metrics.csv", "phase1_published_metrics", "xaj-calibration/outputs/calibration/calibration_metrics.csv", "一期率定期三场指标；报告表格对照源。", "12370111fb39dd2bfdfcc6df23be3e35bc96add189cc241aa586d052b795c3ee"),
        entry("data/golden/phase1/calibration_result.json", "phase1_full_result", "xaj-calibration/outputs/calibration/calibration_result.json", "一期优化全精度结果、历史与检验指标；只作溯源，不参与新仓运行。", "11d4bf8fd900bb117a2cd55995f8969ad9afff4b0cffd3ca5d4745b6c248dba1"),
        entry("data/golden/防汛特征值.csv", "registered_not_implemented", "青河流域数据包-学生版/防汛特征值.csv", "第二阶段扩展资料：仅登记，二期首日不实现预警规则。"),
        entry("data/golden/集合预报情景.csv", "registered_not_implemented", "青河流域数据包-学生版/集合预报情景.csv", "第二阶段扩展资料：仅登记，二期首日不实现集合预报。"),
        entry("configs/params/qinghe/calib-2023A.yaml", "frozen_parameter_set", "data/golden/phase1/best_params.csv", "名称 calib-2023A、版本 1.0.0；录入 best_params.csv 的发布值，不重跑优化。", "9658d22c87c46e10f376ebc65b9dd46e2872d4534e1c7612e6a4510190bab0ff"),
        entry("configs/params/qinghe/initial-v0.yaml", "frozen_parameter_set", "data/golden/params_initial.csv", "名称 initial-v0、版本 0.1.0；未率定对照。", "51309e2378a254115aa8bb9b9df1af122c1be4974bf0ec192f4cab3f35ec2893"),
        entry("data/golden/baseline.json", "regression_baseline", "scripts/freeze_baseline.py", "一期发布参考值冻结；质量收口阶段引擎水量平衡修复后 DC 漂移 ≤1.5e-5，DC 允许下降 0.01。", digest("scripts/freeze_baseline.py")),
    ]
    manifest = {
        "schema_version": 1,
        "name": "qinghe-phase2-golden",
        "frozen_on": "2026-12-25",
        "timezone": "Asia/Shanghai",
        "description": "青河流域（虚拟教学）二期黄金资料登记。所有路径相对 qinghe-forecast 仓库根。",
        "provenance_root": "D:/新安江模型（开发机，仅说明；运行不读取仓库外路径）",
        "conventions": {
            "time_step_hours": 6,
            "periods_per_event": 40,
            "rainfall_unit": "mm/6h",
            "evaporation_unit": "mm/6h（蒸发皿值，引擎内乘 K）",
            "discharge_unit": "m3/s",
            "area_km2": 2000.0,
            "missing_mark": -999.0,
            "peak_period_index_base": 1,
            "calibration_events": ["event1", "event2", "event3"],
            "holdout_event": "event4",
            "data_disclaimer": "虚拟合成教学数据；高 DC 仅证明该数据的一致性，不代表真实流域泛化能力。",
        },
        "files": sorted(files, key=lambda item: item["path"]),
        "not_implemented": ["防汛特征值", "集合预报情景"],
        "manifest_note": "manifest.json 不登记自身哈希；其完整性由 Git 提交、评审和文件哈希核对。",
    }
    target = GOLDEN / "manifest.json"
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"已写入 {target.relative_to(ROOT)}（{len(files)} 个登记项）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

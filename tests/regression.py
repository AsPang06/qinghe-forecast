"""四场洪水端到端回归与 DC 防回退门禁。

用法：在仓库根目录运行 ``python tests/regression.py``；不依赖 pytest（CI 可统一收集）。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from qinghe.config import load_named_param_set  # noqa: E402
from qinghe.golden import load_all_events, load_manifest  # noqa: E402
from xaj import evaluate, simulate  # noqa: E402

BASELINE_PATH = ROOT / "data" / "golden" / "baseline.json"


@dataclass(frozen=True)
class EventResult:
    event_id: str
    role: str
    dc: float
    reference_dc: float
    drop: float
    rmse: float
    reference_rmse: float
    passed: bool


def dc_gate(current_dc: float, reference_dc: float, max_drop: float = 0.01) -> bool:
    """仅当 DC 下降严格大于 max_drop 时失败。"""

    # 1e-12 仅吸收 IEEE-754 表示误差，不吸收真实指标回退。
    return reference_dc - current_dc <= max_drop + 1e-12


def run_regression(baseline_path: Path = BASELINE_PATH) -> list[EventResult]:
    baseline: Mapping[str, Any] = json.loads(baseline_path.read_text(encoding="utf-8"))
    if baseline.get("schema_version") != 1:
        raise ValueError("baseline.json schema_version 必须为 1")
    param_set = load_named_param_set(baseline["parameter_set"]["name"])
    if param_set.version != baseline["parameter_set"]["version"] or param_set.sha256 != baseline["parameter_set"]["yaml_sha256"]:
        raise ValueError("参数集版本或 YAML 哈希与冻结基线不一致；请恢复参数或显式重冻结基线")
    gate = baseline["gate"]
    max_drop = float(gate["max_drop"])
    results: list[EventResult] = []
    events = load_all_events()
    for event_id, event in events.items():
        reference = baseline["events"][event_id]
        output = simulate(event.rainfall_mm, event.evaporation_mm, param_set.to_engine(), event.initial_state)
        values = evaluate(event.observed_q_m3s, output["Q"])
        drop = reference["dc"] - values["dc"]
        results.append(
            EventResult(
                event_id=event_id,
                role=event.role,
                dc=values["dc"],
                reference_dc=reference["dc"],
                drop=drop,
                rmse=values["rmse"],
                reference_rmse=reference["rmse"],
                passed=dc_gate(values["dc"], reference["dc"], max_drop),
            )
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="可选：将本轮回归摘要写入 UTF-8 JSON 文件")
    args = parser.parse_args(argv)
    try:
        results = run_regression()
    except Exception as exc:  # 参数/数据污染同样必须让门禁失败
        print(f"[ERROR] 回归无法完成：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print("青河一期引擎回归 | 参数集 calib-2023A | 黄金事件 4 场")
    print("event  role    DC(current)  DC(reference)  drop      RMSE(m3/s)  gate")
    for item in results:
        print(
            f"{item.event_id:<6} {item.role:<5} {item.dc:.8f}    {item.reference_dc:.8f}     "
            f"{item.drop:+.3e}  {item.rmse:8.3f}    {'PASS' if item.passed else 'FAIL'}"
        )
    passed = all(item.passed for item in results)
    print(f"\n门禁：每场 DC 下降不得超过 0.01；结论：{'通过' if passed else '失败'}")
    if args.json:
        summary = {
            "parameter_set": "calib-2023A",
            "rule": "fail if reference_dc - current_dc > 0.01, for each of 4 events",
            "passed": passed,
            "results": [item.__dict__ for item in results],
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

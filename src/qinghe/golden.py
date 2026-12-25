"""黄金水文数据集的只读加载器。

本模块只依赖标准库和 numpy，不依赖一期旧的目录配置或 pandas。
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "data" / "golden"
EVENTS_DIR = GOLDEN_DIR / "events"
MANIFEST_PATH = GOLDEN_DIR / "manifest.json"

RAIN_STATIONS = ("青岭", "石林", "溪口", "龙潭", "白沙", "梅溪")
RAIN_COLUMNS = tuple(f"P_{station}(mm)" for station in RAIN_STATIONS)
AREAL_RAIN_COLUMN = "面雨量P(mm)"
EVAP_COLUMN = "蒸发皿EM(mm)"
OBS_Q_COLUMN = "实测流量Q(m3/s)"
TIME_COLUMN = "时间"
EXPECTED_COLUMNS = (TIME_COLUMN, *RAIN_COLUMNS, AREAL_RAIN_COLUMN, EVAP_COLUMN, OBS_Q_COLUMN)

INITIAL_STATE_COLUMNS = {
    "WU": "初始WU(mm)",
    "WL": "初始WL(mm)",
    "WD": "初始WD(mm)",
    "S": "初始S(mm)",
    "QS": "初始QS(m³/s)",
    "QI": "初始QI(m³/s)",
    "QG": "初始QG(m³/s)",
}


class GoldenDataError(ValueError):
    """黄金数据缺失、列不匹配或违反声明。"""


@dataclass(frozen=True)
class GoldenEvent:
    """一场洪水的完整输入、观测与初始状态。"""

    event_id: str
    role: str
    start: str
    end: str
    timestamps: tuple[str, ...]
    station_rain_mm: Mapping[str, np.ndarray]
    rainfall_mm: np.ndarray
    evaporation_mm: np.ndarray
    observed_q_m3s: np.ndarray
    initial_state: Mapping[str, float]

    @property
    def n_periods(self) -> int:
        return len(self.timestamps)


@dataclass(frozen=True)
class GoldenIndex:
    """从 events_index 解析出、未经人为改写的场次元数据。"""

    event_id: str
    role: str
    start: str
    end: str
    n_periods: int
    rainfall_total_mm: float
    observed_peak_m3s: float
    peak_period_index: int
    initial_state: Mapping[str, float]


def read_csv_rows(path: Path) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = tuple(reader.fieldnames or ())
        rows = list(reader)
    if not header:
        raise GoldenDataError(f"{path}: 缺少表头")
    if any(None in row for row in rows):
        raise GoldenDataError(f"{path}: 存在超出表头的单元格")
    return header, rows


def sha256_file(path: Path | str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_manifest(path: Path | None = None) -> dict[str, Any]:
    target = MANIFEST_PATH if path is None else path
    with target.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_events_index() -> dict[str, GoldenIndex]:
    header, rows = read_csv_rows(GOLDEN_DIR / "events_index.csv")
    required = {
        "场次编号",
        "用途",
        "起始时间",
        "结束时间",
        "时段数",
        "面雨量合计(mm)",
        "实测洪峰(m³/s)",
        "洪峰时段序号",
        *INITIAL_STATE_COLUMNS.values(),
    }
    missing = sorted(required - set(header))
    if missing:
        raise GoldenDataError(f"events_index.csv 缺少列：{missing}")
    result: dict[str, GoldenIndex] = {}
    for row in rows:
        event_id = row["场次编号"].strip()
        if not event_id or event_id in result:
            raise GoldenDataError(f"events_index.csv 场次编号为空或重复：{event_id!r}")
        try:
            state = {key: float(row[column]) for key, column in INITIAL_STATE_COLUMNS.items()}
            item = GoldenIndex(
                event_id=event_id,
                role=row["用途"].strip(),
                start=row["起始时间"].strip(),
                end=row["结束时间"].strip(),
                n_periods=int(row["时段数"]),
                rainfall_total_mm=float(row["面雨量合计(mm)"]),
                observed_peak_m3s=float(row["实测洪峰(m³/s)"]),
                peak_period_index=int(row["洪峰时段序号"]),
                initial_state=MappingProxyType(state),
            )
        except (TypeError, ValueError) as exc:
            raise GoldenDataError(f"events_index.csv 的 {event_id} 数值不合法：{exc}") from exc
        result[event_id] = item
    return result


def _float_vector(rows: list[dict[str, str]], column: str, event_id: str) -> np.ndarray:
    try:
        values = np.asarray([float(row[column]) for row in rows], dtype=float)
    except (TypeError, ValueError) as exc:
        raise GoldenDataError(f"{event_id}: {column} 含非数值：{exc}") from exc
    if not np.all(np.isfinite(values)):
        raise GoldenDataError(f"{event_id}: {column} 含非有限数")
    return values


def load_event(event_id: str) -> GoldenEvent:
    """按场次编号加载并核对与索引一致的 40 时段数据。"""

    if event_id not in {"event1", "event2", "event3", "event4"}:
        raise GoldenDataError(f"未知黄金场次：{event_id!r}")
    index = load_events_index()[event_id]
    header, rows = read_csv_rows(EVENTS_DIR / f"{event_id}.csv")
    missing = [column for column in EXPECTED_COLUMNS if column not in header]
    extra = [column for column in header if column not in EXPECTED_COLUMNS]
    if missing or extra:
        raise GoldenDataError(f"{event_id}.csv 列不匹配；缺少={missing}，多出={extra}")
    if len(rows) != index.n_periods:
        raise GoldenDataError(f"{event_id}: 实际 {len(rows)} 行，索引声明 {index.n_periods} 行")
    timestamps = tuple(row[TIME_COLUMN].strip() for row in rows)
    if len(set(timestamps)) != len(timestamps):
        raise GoldenDataError(f"{event_id}: 时间重复")
    if timestamps != tuple(sorted(timestamps)):
        raise GoldenDataError(f"{event_id}: 时间未按升序排列")
    if timestamps[0] != index.start or timestamps[-1] != index.end:
        raise GoldenDataError(f"{event_id}: 首尾时间与索引不一致")
    station = {name: _float_vector(rows, column, event_id) for name, column in zip(RAIN_STATIONS, RAIN_COLUMNS)}
    rainfall = _float_vector(rows, AREAL_RAIN_COLUMN, event_id)
    evaporation = _float_vector(rows, EVAP_COLUMN, event_id)
    observed_q = _float_vector(rows, OBS_Q_COLUMN, event_id)
    if min(float(arr.min()) for arr in station.values()) < -0.001:
        raise GoldenDataError(f"{event_id}: 站点雨量为负")
    if rainfall.min() < 0 or evaporation.min() < 0 or observed_q.min() <= 0:
        raise GoldenDataError(f"{event_id}: 面雨量/蒸发为负或实测流量非正")
    if abs(float(rainfall.sum()) - index.rainfall_total_mm) > 0.2:
        raise GoldenDataError(f"{event_id}: 面雨量合计与索引不一致")
    if float(observed_q.max()) != index.observed_peak_m3s:
        raise GoldenDataError(f"{event_id}: 实测洪峰与索引不一致")
    # events_index.csv 的“洪峰时段序号”为 1 起始；numpy.argmax 为 0 起始。
    if int(observed_q.argmax()) + 1 != index.peak_period_index:
        raise GoldenDataError(f"{event_id}: 洪峰时段与索引不一致")
    return GoldenEvent(
        event_id=event_id,
        role=index.role,
        start=index.start,
        end=index.end,
        timestamps=timestamps,
        station_rain_mm=MappingProxyType(station),
        rainfall_mm=rainfall,
        evaporation_mm=evaporation,
        observed_q_m3s=observed_q,
        initial_state=index.initial_state,
    )


def load_all_events() -> dict[str, GoldenEvent]:
    return {event_id: load_event(event_id) for event_id in ("event1", "event2", "event3", "event4")}

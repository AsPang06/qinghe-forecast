#!/usr/bin/env python3
"""Render report-sized hydrograph figures for the v2.3 summary report.

The source data and calibrated parameters come from the sibling
``xaj-calibration`` teaching workpack.  The large originals are kept because
they are difficult to read after being scaled to a 16 cm report column.  This
script redraws only the two report figures with larger type and does not
modify the calibration outputs or the v2.2 report assets.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAL = ROOT.parent / "xaj-calibration"
sys.path.insert(0, str(CAL / "src"))

import numpy as np  # noqa: E402

from xaj.calibrate import EventData, simulate_event  # noqa: E402
from xaj.io import load_events, load_params  # noqa: E402
from xaj.model import Params  # noqa: E402
from xaj.plotting import Figure, nice_ticks  # noqa: E402

OUT = ROOT / "report" / "assets"
CAL_DIR = CAL / "outputs" / "calibration"
ANA_DIR = CAL / "outputs" / "analysis"
C_OBS = "#262626"
C_SIM = "#1f4e79"
C_INIT = "#a6a6a6"
C_RAIN = "#8faadc"
C_BAND = "#9dc3e6"


def load_all_events() -> dict[str, EventData]:
    raw = load_events(["event1", "event2", "event3", "event4"])
    return {eid: EventData.from_raw(eid, raw[eid]) for eid in raw}


def draw_calibration(events: dict[str, EventData], best: Params, initial: Params, metrics: dict) -> Path:
    ids = ["event1", "event2", "event3"]
    fig = Figure(9.6, 11.2, dpi=180)
    left, right = 0.105, 0.975
    top, bottom = 0.895, 0.075
    gap = 0.058
    h = (top - bottom - gap * 2) / 3
    t = np.arange(40)
    for i, eid in enumerate(ids):
        ev = events[eid]
        y1 = top - i * (h + gap)
        y0 = y1 - h
        q_best = simulate_event(ev, best)
        q_init = simulate_event(ev, initial)
        m = metrics[eid]
        rain_frac = 0.28
        axr = fig.axes((left, y0 + h * (1 - rain_frac), right, y1),
                       (0, 39), (0, max(ev.P) * 1.08), invert_y=True)
        axq = fig.axes((left, y0, right, y0 + h * (1 - rain_frac) - 0.008),
                       (0, 39), (0, max(ev.Q_obs.max(), q_best.max(), q_init.max()) * 1.12))
        axr.bars(t, ev.P, 0.82, color=C_RAIN)
        pmax = float(max(ev.P))
        axr.frame(ticks_y=[0, round(pmax / 2), round(pmax)], label_y="P (mm)",
                  grid=False, tick_size=11)
        axq.plot(t, q_init, C_INIT, 1.6, dash=(5, 3))
        axq.plot(t, q_best, C_SIM, 2.4)
        axq.scatter(t, ev.Q_obs, 2.8, C_OBS)
        axq.frame(ticks_x=nice_ticks(0, 39, 6), ticks_y=nice_ticks(0, float(axq.ylim[1]), 5),
                  label_x="时段 t（Δt=6 h）" if i == 2 else "",
                  label_y="Q (m³/s)", tick_size=11)
        fig.text(left, y1 + 0.011,
                 f"{eid}（率定）：DC={m['dc']:.4f}，洪峰误差 {m['peak_sim']/m['peak_obs']*100-100:+.1f}%",
                 size=12.8, bold=True, va="bottom")
    fig.text(left, 0.972, "率定期三场洪水：实测与模拟过程线", size=15.0, bold=True, va="center")
    fig.legend([{"label": "实测流量", "color": C_OBS, "marker": True},
                {"label": "率定参数模拟", "color": C_SIM},
                {"label": "初值参数模拟", "color": C_INIT, "dash": (5, 3)}],
               left, 0.932, size=11.6, horizontal=True)
    path = OUT / "fig2-1-phase1-calibration-v23.png"
    return Path(fig.save(str(path)))


def draw_validation(ev: EventData, best: Params, initial: Params, band: dict, m4: dict) -> Path:
    q_best = simulate_event(ev, best)
    q_init = simulate_event(ev, initial)
    fig = Figure(9.6, 6.9, dpi=180)
    left, right = 0.105, 0.975
    axr = fig.axes((left, 0.665, right, 0.860), (0, 39), (0, max(ev.P) * 1.08), invert_y=True)
    axq = fig.axes((left, 0.105, right, 0.665), (0, 39),
                   (0, max(ev.Q_obs.max(), q_best.max(), float(band["q95"].max())) * 1.12))
    t = np.arange(40)
    axr.bars(t, ev.P, 0.82, color=C_RAIN)
    pmax = float(max(ev.P))
    axr.frame(ticks_y=[0, round(pmax / 2), round(pmax)], label_y="P (mm)",
              grid=False, tick_size=11)
    axq.fill_between(t, band["q05"], band["q95"], C_BAND, alpha=110)
    axq.plot(t, q_init, C_INIT, 1.6, dash=(5, 3))
    axq.plot(t, q_best, C_SIM, 2.5)
    axq.scatter(t, ev.Q_obs, 2.9, C_OBS)
    axq.frame(ticks_x=nice_ticks(0, 39, 7), ticks_y=nice_ticks(0, float(axq.ylim[1]), 6),
              label_x="时段 t（Δt=6 h）", label_y="Q (m³/s)", tick_size=11.5)
    fig.text(left, 0.972, "event4 独立检验（参数不参与率定）", size=14.0, bold=True, va="center")
    fig.text(left, 0.936,
             f"DC={m4['dc']:.4f}（甲级）  ·  洪峰 {m4['peak_sim']:.1f}/{m4['peak_obs']:.1f} m³/s"
             f"（{m4['peak_err_pct']:+.1f}%）  ·  径流深误差 {m4['vol_err_pct']:+.1f}%",
             size=11.4, bold=True, va="center")
    fig.legend([{"label": "实测流量", "color": C_OBS, "marker": True},
                {"label": "率定参数模拟", "color": C_SIM},
                {"label": "初值参数模拟", "color": C_INIT, "dash": (5, 3)},
                {"label": "行为参数集 5%–95% 包络", "color": C_BAND, "fill": True}],
               left, 0.896, size=10.6, horizontal=True)
    path = OUT / "fig2-2-phase1-validation-v23.png"
    return Path(fig.save(str(path)))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    result = json.loads((CAL_DIR / "calibration_result.json").read_text(encoding="utf-8"))
    best = Params.from_mapping(result["params"])
    initial = load_params()
    events = load_all_events()
    band = np.load(ANA_DIR / "ensemble_band.npz")
    band4 = {k.replace("event4_", ""): band[k] for k in band.files if k.startswith("event4_")}
    print("saved", draw_calibration(events, best, initial, result["metrics"]))
    print("saved", draw_validation(events["event4"], best, initial, band4, result["validation"]))


if __name__ == "__main__":
    main()

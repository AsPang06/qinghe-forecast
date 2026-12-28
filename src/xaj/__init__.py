# -*- coding: utf-8 -*-
"""青河流域新安江模型运行内核（源自一期 ``xaj-calibration``）。

本文件只导出运行期引擎 ``model`` 与指标 ``metrics``。数据质控模块
``xaj.validator`` 仍可按需导入，但它依赖 pandas，因此不在包初始化时加载。
上游基线：``xaj-calibration`` commit ``68c35e97fe20ecf6ba68ab5cb19d074038c61e74``。
"""

from .metrics import dc, evaluate, grade, kge, rmse, runoff_depth_mm
from .model import DT_H, F_BASIN_KM2, PARAM_NAMES, Params, State, simulate

__version__ = "1.0.0"

__all__ = [
    "DT_H",
    "F_BASIN_KM2",
    "PARAM_NAMES",
    "Params",
    "State",
    "dc",
    "evaluate",
    "grade",
    "kge",
    "rmse",
    "runoff_depth_mm",
    "simulate",
]

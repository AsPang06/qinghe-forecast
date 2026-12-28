# ADR-0004：冻结参数与黄金资料、应用侧版本绑定与可复现回放

- 状态：**已采纳（已实施）**
- 关联：[`configs/params/qinghe/`](../../configs/params/qinghe/)、[`data/golden/manifest.json`](../../data/golden/manifest.json)、[`data/golden/baseline.json`](../../data/golden/baseline.json)、[`tests/regression.py`](../../tests/regression.py)、[QH-DM-001](../domain-model.md)

## 背景

数值模型的 16 个参数、四场历史洪水与参考指标是验收基线。如果业务界面能任意改参数、重新登记时覆盖版本，或为了跑通新功能而修改校验事件、窗口与参考 DC，就无法区分“系统复现了基线”与“调参让指标更好看”。应用还需要让每次预报可归因到具体模型/参数版本与输入，而不是读取“当前最新方案”回填历史结果。

## 决策

1. **参数集版本化且只读**：`configs/params/qinghe/` 中的 `calib-2023A`、`initial-v0` 等 YAML 是参数权威来源，显式白名单校验 16 个参数的有限数、物理下界与结构范围。`src/xaj/` 引擎只接收标签化 `Params` 对象与初态，不隐式读可写配置；不做在线率定或界面改参数。
2. **黄金资料冻结**：四场雨量/蒸发/实测出口序列、参考率定结果与指纹纳入 `data/golden/`，`manifest.json` 记录来源/字节数/SHA-256，`baseline.json` 记录参考 DC 等指标。回归门禁要求每场 `DC_current ≥ DC_reference − 0.01`；原始资料不改写，质控只附加观测值状态与告警。修复水量平衡时保持冻结 CSV、参数、参考 DC 口径、事件划分不变；重新计算引擎代码指纹以反映真实实现。
3. **应用侧提交即冻结**：`param_sets`、`model_versions` 按名称+版本主键登记，`schemes` 引用版本；提交预报时持久化不可变 `input_snapshots`（规范 JSON 及 SHA-256）、方案修订和 `frozen_*` 模型/参数集名称版本与 YAML 指纹。模型服务只接收版本引用并解析校验，不暴露原始可调参数。
4. **回放与更正均新建事实**：`forecast_kind=historical_replay` 通过 `replay_of_forecast_id` 关联源预报，是新的异步任务和独立结果，不复活旧任务、不改旧结果；产品只由已成功草稿签发为不可变冻结 JSON，更正由新产品指向旧产品，原产品不变。重复运行由幂等键防重，不能以“重试”为由覆盖终态。

## 后果与验证

- 正面：输入、模型/参数版本和结果可追溯；能验证系统未通过更改黄金数据/参考指标来“修绿”。回放创建新草稿并重新走签发流程，符合分权与留痕。
- 代价与边界：冻结参数不再自动适配新流域或新资料；若要新版本参数/模型须登记新版本并另行评审，不复用旧指纹。回归门禁仅证明四场冻结合成数据上的数值保持与水量守恒，不是未知真实洪水的泛化精度承诺；应用侧快照冻结不等于模型推理在任意未来环境运行结果完全逐位一致。
- 实施位置：`src/xaj/model.py`、`src/xaj/validator.py`、`src/qinghe/config.py`、`golden.py`、`forecasting.py`、`products.py`、`tests/test_golden.py`、`tests/test_regression_gate.py`、`tests/test_water_balance.py`、`tests/regression.py`。当前四场读数、水账修复说明和门禁结果见[测试报告](../测试报告.md)与[ADR-0005](0005-observability-retry-and-quality-gates.md)。
- 未选方案：从数据库/界面实时修改默认参数（破坏可复现性）；每次预报只保存参数版本名而不留输入/指纹（无法发现漂移）；回放覆盖原预报或产品（破坏历史审计链）。

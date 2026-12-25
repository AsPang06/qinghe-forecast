# 青河流域洪水预报系统（二期）

> **2026-12-25 夜间工作包 · v0.1 设计与基线冻结**
>
> 本次实际完成的是：一期新安江数值内核只读固化、黄金资料与默认参数版本、回归门禁、需求/领域/架构设计图、OpenAPI 3.1 契约、ADR、工程协作入口，以及总报告骨架和第 1–2 章。
>
> **没有把目标设计写成上线事实。** FastAPI 服务、认证/RBAC、SQLite 持久化与事务审计、异步任务执行器、前端页面、独立模型服务进程均未实现/未部署；本次也没有重新率定参数、没有增加实测资料。二期后续开发以本仓库契约为起点。

## 1. 真实可运行的能力

| 维度 | 状态 | 可核验产出 |
|---|---|---|
| 数值内核 | ✅ 从一期复制并冻结，非重写 | `src/xaj/`；上游 `xaj-calibration` commit `afc0351`；模块 SHA-256 记于 `data/golden/baseline.json` |
| 参数与初始状态 | ✅ 显式、只读、版本化 | `configs/params/qinghe/calib-2023A.yaml`、`initial-v0.yaml`；`src/qinghe/config.py` |
| 黄金资料 | ✅ 只读快照 + 哈希清单 | `data/golden/`：四场雨量/蒸发/出口序列、一期输出、情景；`manifest.json` |
| 回归门禁 | ✅ 通过 | `tests/regression.py`；四场 DC 相对冻结基线下降均 `+0.000e+00`，阈值 0.01 |
| 单元测试 | ✅ 实跑 | 数值内核/配置/黄金哈希/门禁/原一期 QC；见 `_evidence/2026-12-25/` 环境说明 |
| 设计文档 | ✅ 阶段基线（待评审） | `docs/SRS.md` QH-SRS-001 v0.1、`docs/domain-model.md` QH-DM-001 v0.1、`docs/architecture.md` QH-ARC-001 v0.1；已按独立评审意见修订 |
| 设计图 | ✅ 三张 PNG，已目检 | `docs/diagrams/architecture.png`、`business-flow.png`、`er.png`；源脚本 `tools/generate_diagrams.py` |
| 接口契约 | ✅ 已写并校验；尚未实现 | `openapi.yaml` QH-API-001 v0.1.0；28 operations / 61 schemas；Redocly CLI 2.99.0 验证通过且无警告 |
| ADR / 协作 | ✅ 文档与配置 | `docs/adr/0001…0004`、`CONTRIBUTING.md`、`.github/pull_request_template.md`、`.github/workflows/ci.yml`；独立评审与处置见 `docs/reviews/2026-12-25-independent-review.md` |
| 总结报告 | ✅ 骨架 + 第 1–2 章草稿 | `report/青河流域洪水预报系统（二期）总结报告_草稿.docx` 与同名 `.pdf`；第 3 章以后标注 `【待后续工作补充】` |
| 应用/前端/生产 | ⛔ 未开始，不在本次虚构范围 | 报告第 7 章“未完成工作与二期后续路线” |

### 冻结基线（`calib-2023A`，一期率定结果，二期未重调）

| 事件 | 一期用途 | DC | RMSE (m³/s) | KGE | 洪峰误差 | 峰现时差 (h) | 相对基线 DC 下降 | 门禁 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| event1 | 率定 1 | 0.999738 | 1.215 | 0.995759 | −1.40% | 0.0 | 0.000e+00 | PASS |
| event2 | 率定 2 | 0.998388 | 9.159 | 0.996969 | +1.92% | 0.0 | 0.000e+00 | PASS |
| event3 | 率定 3 | 0.999730 | 3.012 | 0.998195 | +0.54% | 0.0 | 0.000e+00 | PASS |
| event4 | 独立检验 | 0.999056 | 3.497 | 0.986095 | +1.63% | 6.0 | 0.000e+00 | PASS |

口径提示：高 DC 只说明引擎对四场历史资料与一期参数的复现，不等于对未知洪水的泛化保证；率定期只有 3 场、检验期 1 场，样本量小。event4 的峰现时差 6 h 也应如实呈现，不能用高 DC 掩盖。完整精度与其它误差口径见 `data/golden/baseline.json` 和原一期报告；不要将本文件的四舍五入值用于计算。

## 2. 本地验证

推荐 Python 3.12+；本次实测环境为 Windows、Python 3.14.8、numpy 2.5.4、PyYAML 6.0.3。原一期 `validator.py` 另需 pandas。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tests\regression.py --json _evidence\2026-12-25\regression-rerun.json
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe tools\validate_contract.py
npx --yes @redocly/cli@2.99.0 lint openapi.yaml --extends=minimal
```

- 若手边 Python 未装 pandas，原一期 QC 用例会显式 `skip`，其余数值/黄金/门禁用例仍可运行；不要将 `OK (skipped=…)` 说成全部用例已执行。本次分别用系统 Python 与内置 pandas 的 Python 环境交叉取证，详见 `_evidence/2026-12-25/README.md`。
- 重新生成设计图（可选）：安装 Pillow 后运行 `python tools/generate_diagrams.py`；仅依赖微软雅黑字体与 Pillow，无需 graphviz。
- 黄金资料与参数是冻结事实：不要为让测试变绿而改写基线或删除用例；确需升级时须走契约变更/ADR/评审并在报告披露。

## 3. 设计与契约阅读顺序

1. **需求** `docs/SRS.md`：四类角色（forecaster 预报员、chief 值班长、admin 管理员、inspector 巡检员）、五个业务用例、状态机、非功能需求与设计假设。
2. **领域** `docs/domain-model.md` + `docs/diagrams/er.png`：16 个目标核心实体，只读参数、不可变快照/产品、追加式审计；明确“已落地/目标”。
3. **架构** `docs/architecture.md` + `architecture.png` + `business-flow.png`：五层依赖、异步预报、权限与审计边界、部署/备份目标的未完成项。
4. **接口** `openapi.yaml`：应用 `http://app:8000` 与独立模型 `http://model:8001` 的唯一 HTTP/JSON 契约。应用 operation 的 `x-required-roles` 是角色矩阵的机器可读表达；模型请求 `ModelRunRequest` 仅传版本引用，`additionalProperties:false`，禁止参数真值透传。
5. **决策** `docs/adr/`：模块化单体 + 独立模型服务；SQLite WAL + 同事务审计；契约先行 + 零信任边界；参数/资料冻结与可复现回放。
6. **报告** `report/…_草稿.pdf`（便于阅读）/ `.docx`（可编辑）：已写背景、一期基础与二期目标；未写部分明确留白。

## 4. 仓库导航

```text
qinghe-forecast/
├─ src/xaj/                 一期数值内核（model.py / metrics.py / validator.py，原样冻结）
├─ src/qinghe/             二期适配：只读参数 YAML、黄金资料与事件装载
├─ configs/params/qinghe/  calib-2023A.yaml、initial-v0.yaml（冻结版本）
├─ data/golden/            黄金 CSV、一期输出、baseline.json、manifest.json（只读事实）
├─ scripts/                build_manifest.py、freeze_baseline.py（只有明确变更基线时才运行）
├─ tests/                  引擎/配置/黄金/门禁/QC 测试 + 回归脚本 + 质控样本
├─ docs/SRS.md, domain-model.md, architecture.md, adr/, diagrams/
├─ openapi.yaml            二期唯一 HTTP 契约（设计基线、待评审；实现未开始）
├─ tools/                  validate_contract.py、generate_diagrams.py
├─ report/                 总报告草稿（docx/pdf）及报告用图
├─ _evidence/2026-12-25/   本次真实命令输出、外部校验结果、合同校验记录
├─ CONTRIBUTING.md         分支/提交/评审/合并约定
└─ .github/                CI 工作流与 PR 模板
```

## 5. 变更与责任边界

- **引擎不读业务权限**：数值内核只收参数对象、输入和初态；模型服务是内部依赖，不直接连接应用数据库。
- **人能签发的只有 chief**：admin 不能越权签发；inspector 不发预报、不签发；forecaster 可发起但不签发。
- **签发后不可变**：产品与审计只追加。首次签发 `supersedes_product_id=null`；更正由 chief 对新的成功草稿调用签发入口并显式给出链尾 `supersedes_product_id`，新预报生成新产品，原预报/产品不改。目标缺失/未签发为 404，已替代、跨流域或同预报为 409；同事务写 `PRODUCT_CORRECTION_ISSUED` 审计，并发由部分唯一索引约束。当前是契约与验收要求，尚未实现或运行验证。
- **独立评审不是人工审批**：夜间工作包由非作者的独立 AI 评审代理做了只读检查并提出一条阻断与四项非阻断意见，已修订并在评审记录中如实标注；没有声称人工复核、正式验收或 GitHub 远端 CI。
- **计划不是保障**：CI 文件已写但未在远端 GitHub 实跑；SQLite 约束、任务恢复、JWT、触发器、备份恢复等均是二期实现验收项，不能靠本夜文档宣称已验证。

变更流程与评审记录要求见 `CONTRIBUTING.md`；二期已知差距与后续路线见报告第 7 章（待后续工作填充）及 `docs/architecture.md` 的边界说明。

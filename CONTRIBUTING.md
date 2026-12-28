# 贡献指南（二期）

本仓库同时保存**已实现的一期数值能力**和**二期目标设计**。提交前先确认改动属于哪一类：不要把“计划/示意”改成“已上线/已实测”，也不要把无运行环境的验证写成通过。

## 1. 分支与提交

- `main`：可复现的稳定线；只接受经评审的合并，不直接强推或改写历史。
- 功能/文档分支：`phase2/<主题>`，例如 `phase2/baseline-establishment`。一次分支聚焦一个可说明的目标，不大杂烩。
- 提交信息建议 Conventional Commits，如 `feat(engine): …`、`test(gate): …`、`docs(contract): …`、`docs(report): …`。每个提交应能说明“改了什么、为什么、如何验证”。
- 不提交 `.venv/`、`.tools/`、缓存、`.env`、本地数据库、令牌或真实账号密码。黄金资料需要最新 manifest 才能合并。

## 2. 不能破坏的事实

1. `src/xaj/` 是已冻结的一期内核；改动数值行为必须有独立模型/参数版本与影响分析，不能原地覆盖。
2. `configs/params/qinghe/calib-2023A.yaml`、`initial-v0.yaml` 与 `data/golden/` 是冻结资料。新参数/新资料另建版本，校验场 `event4` 不混入率定集。
3. `baseline.json` 是防回退参考，不是可随手改新的结果表；门禁阈值 `max_drop=0.01` 未明确批准不得放宽。
4. 模型请求允许的只有版本引用、输入数组、初态；禁止添加原始参数、用户身份或数据库连接。权限拒绝优先于业务调用；`admin` 与 `forecaster`/`inspector` 都不能签发。
5. 修改 `openapi.yaml` 时同步更新 `tools/validate_contract.py` 的权限矩阵与边界断言、相关文档/报告，并说明是否为破坏性变更及版本影响。
6. 签发与更正是不同入口语义但同一 `issueProduct`：`ReviewRequest` 仅退回，`IssueProductRequest` 首次可省略 `supersedes_product_id`，更正必须指向同流域、不同预报的未替代链尾；引用须在 `Product.content` 与哈希内。禁止只改响应字段却无输入、状态/审计或运行时验收用例。
7. 一般文本统一 LF，二进制文件类型在 `.gitattributes` 显式声明；唯一例外是 manifest 按原始字节登记的 phase1 三个导出文件（`best_params.csv`、`calibration_metrics.csv`、`calibration_result.json`），固定以 CRLF 检出以保持黄金指纹，禁止擅转 LF 或改哈希。不要用改写黄金文件/基线来适应 Windows 自动换行；检查 `git ls-files --eol`、工作树/暂存 blob 哈希和 `git diff --check`。

## 3. 提交前验证

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src'  # 若外部测试库不在当前环境，再将其目录加在此变量中
python -X utf8 tests/regression.py
python -X utf8 -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage report -m --fail-under=80
python -X utf8 -m ruff check .
python -X utf8 tools/validate_contract.py
python -X utf8 tools/check_docs.py
python -X utf8 tools/check_report_v22.py
npx --yes @redocly/cli@2.99.0 lint openapi.yaml --extends=minimal
```

- 先安装运行与测试依赖；完整依赖清单见 `requirements.txt`、`requirements-dev.txt`。若环境缺 pandas 导致 QC 用例 skip，请在 PR 和证据里如实写明覆盖范围。
- 数值/资料改动：贴出四场 DC/RMSE 与门禁结果，说明与基线差异。
- 仅文档改动：至少运行 `tools/check_docs.py`；动了契约还需跑契约检查，涉及报告内容还需跑 `tools/check_report_v22.py` 或必要渲染检查。视觉设计图需自检并保存命令证据。
- 契约变更：重跑 `validate_contract.py`、Redocly lint 和单元测试，并把最终输出更新到证据索引；外部 lint 通过不代表运行时行为已实现，更正等业务规则仍需实现阶段集成测试。
- 真实证据写到 `_evidence/<阶段>/`，附环境、命令、结果和限制；截图/图应以仓库内实际文件为准，不伪造终端或通过记录。

## 4. 简短评审与合并

本仓库规模小，采用“作者自检 + 一名非作者评审 + 一条以上可处置意见”的轻量流程：

1. 开 PR，使用 `.github/pull_request_template.md`，列出范围、边界、证据、风险。
2. 评审者重点看：黄金/参数是否被意外改写；模型与权限边界；门禁是否放松；证据是否可重跑；是否夸大了已完成范围。
3. 评审意见可为阻断（必须改）或后续项（记录责任与触发条件）。作者回应/修改后推送；评审者确认。评审记录写到 `docs/reviews/<日期>-<主题>.md`，逐条注明处置、证据和未关闭项。不要伪造他人 LGTM 或把自动工具输出当作人工审批；AI 评审须注明代理身份与只读范围，不能算作人类签批。
4. 合并到 `main` 使用 `--no-ff` 保留回合点（或平台等价的 merge commit）；合并前确保分支基于最新 main 且 CI/本地门禁通过。若仅为单人离线工作包，应在报告/交接中明确说明没有真正独立的人际评审，并保留下一责任的验证入口，不能宣称已完成独立审批；本夜的非作者 AI 评审只能称“独立代理评审”。

### 合并后回检

- 在 `main` 重跑回归、测试与契约检查；
- `git status` 干净，分支/合并提交/证据可追溯；
- 在两分支核对黄金资料从未被修改、换行策略未改变冻结字节，并核对评审记录已进入最终提交；不以合并成功代替回检。
- 更新交接说明，列清已完成、未完成、环境限制和下一步。

## 5. 文档与报告写法

- 区分“实测/已运行”“设计/建议”“目标/未实现”；图题、页脚与 README 同步。
- 报告引用真实指标，保留位数与口径；不把示意图中的示例数当作新的计算结果。
- 中文标点一致；数据文件名大小写敏感；图片/表格有编号、标题与来源。
- 提交前运行 `python -X utf8 tools/check_docs.py`，检查已跟踪 Markdown 的本地链接、标题锚点与当前文档可移植性，并确认编码 UTF-8、无机器专属凭据；`_evidence/` 中的历史现场记录按当时环境保留，不改写原始读数。

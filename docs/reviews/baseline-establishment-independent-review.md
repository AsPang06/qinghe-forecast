# 基线建立阶段夜间工作包独立评审记录

> 性质：**非作者的独立 AI 代理只读静态复核**，不是人工评审、同行评议、签字盖章或正式验收。本记录保留首轮问题、作者回应与后续增量复核；不虚构任何人类姓名、LGTM 或审批结论。
>
> **归档说明（后补，不改历史正文）：** 本记录一期基线建立阶段的原始评审文本，文中 UC 编号、28 operations、10 个写操作、61 schemas、220 refs、16 页报告、18 项 unittest 等均为该时点的归档口径，**不是现行编号或测试读数**。现行统一编号（UC1–UC5、FR、E、NFR）见 [SRS](../SRS.md)，现行测试口径为 87 passed / 43 subtests passed、34 operations / 12 app_writes / 75 schemas / 287 refs、覆盖率 84%，见[测试报告](../测试报告.md)。

## 1. 首轮评审范围与结论

- 评审对象：一期夜间交付分支的提交 `8e6e781`（父提交为 `main` 的 `9e4b256`，相对 `main` 新增 74 个文件，首轮评审时工作树干净）。
- 评审方式：另建的独立子代理，只读仓库与运行轻量只读验证；未修改文件。实际重跑系统 Python 的 `tests/regression.py`、`tools/validate_contract.py`、`tools/check_report.py --expect`，均退出 0；四场回归 DC/drop 与冻结基线一致，PDF 16 页且目录映射、占位章与草稿口径一致。首轮未重跑单元测试与 Redocly/npx，相关最终复验见 `_evidence/baseline-establishment/README.md`。
- 首轮结论：**需修改后合并**。共 1 项阻断、4 项非阻断；评审者同时明确认可实测/设计/未实现边界的披露、模型服务只读版本引用与 chief 签发边界，并认为除第 1 项外其余小问题不支持阻断合并。

## 2. 首轮 findings 与作者处置

| 编号 | 首轮严重度与问题 | 作者回应/修改（均为 0.1 阶段设计，不是上线实现） | 状态 |
|---|---|---|---|
| F1 | **阻断**：更正/替代签发链在 OpenAPI 不可调用。`issueProduct` 的请求体仅 `ReviewRequest(opinion)` 且额外字段关闭，`supersedes_product_id` 只在响应 Product 中；SRS AC5、领域模型和 ADR 却承诺更正链。 | 保留同一 `POST /api/v1/forecasts/{forecast_id}/issue`，请求体改为封闭的 `IssueProductRequest`：`opinion` 必填，`supersedes_product_id` 首次可省、更正时必填。按被更正产品的唯一预报定位，要求目标同流域、已签发、非更正草稿且未被替代；目标缺失/非法/已替代分别映射 404 `RESOURCE_NOT_FOUND`/409 `CORRECTION_TARGET_INVALID`/409 `PRODUCT_ALREADY_SUPERSEDED`。同幂等键先重放；不同键并发由 `products.supersedes_product_id` 部分唯一索引保护；错误后回滚幂等记录。新 `content_json` 含引用并纳入 SHA-256，分开记 `PRODUCT_ISSUED` 与 `PRODUCT_CORRECTION_ISSUED`，原产品/原预报不改。同步更新 SRS UC5/AC5、领域模型、ADR-0002、架构业务流程与技术图，并增加 `tools/validate_contract.py` 结构断言。 | 已修，待独立代理增量确认 |
| F2 | 非阻断：`docs/architecture.md` 的模型请求把 `state0` 写成与 `input` 并列且漏 `request_id`，任务查询路径简写。 | 按契约改为顶层 `request_id`/`basin`/`params`/`input`，`state0` 位于 `input` 内并说明初态字段与集合默认值；查询路径写全为 `/api/v1/models/xaj/jobs/{job_id}`。 | 已修 |
| F3 | 非阻断：架构中 0001/0003/0002 三个 ADR 链接指向不存在的文件名。 | 按实际文件改为 ADR-0001（独立服务）、ADR-0002（SQLite/WAL 与事务审计）、ADR-0004（参数冻结）。 | 已修 |
| F4 | 非阻断：领域模型写 404 `NOT_FOUND`，契约稳定码是 `RESOURCE_NOT_FOUND`。 | 领域模型统一为 `RESOURCE_NOT_FOUND`，与 OpenAPI 错误响应对齐。 | 已修 |
| F5 | 非阻断：README“设计文档 ✅ 定稿”与 SRS“待评审”及草稿口径有轻微张力。 | README 改为“阶段基线（待评审）”，并新增“独立评审不是人工审批”的事实说明。 | 已修 |

## 3. 作者复验与可追溯证据

- 修订后重跑系统 Python：`python tests/regression.py --json _evidence/baseline-establishment/regression-rerun.json`，exit 0，四场 DC 下降均为 0，4/4 PASS；数值内核、参数、黄金数据未改。
- 修订后重跑：`python -m unittest discover -s tests -p "test_*.py" -v`，exit 0，18 项中 13 项实过、5 项因系统解释器无 pandas 显式 skipped；内置 pandas 环境对原一期质控 5 项的实跑见证据索引。没有“单一环境全绿”的宣称。
- 修订后重跑：`python tools/validate_contract.py`，exit 0，28 operations、10 个应用写 POST、61 schemas、220 本地 refs；更正相关结构断言通过。该工具只检查契约结构，不等于服务或数据库测试。
- 修订后重跑：Redocly CLI `@redocly/cli@2.99.0 lint openapi.yaml --extends=minimal`，exit 0，无 warning；最终输出在 [redocly.txt](../../_evidence/baseline-establishment/redocly.txt)。
- 流程图由 `tools/generate_diagrams.py` 重生成并目检；报告、冻结数值与运行范围未因本次契约修订改变。完整命令记录见 [_evidence/baseline-establishment/README.md](../../_evidence/baseline-establishment/README.md)。
- 以上“已修”是作者实现声明；F1 的最终关闭以增量复核意见与分支提交历史为准，不把作者自检或自动 lint 当作独立审批。

## 4. 增量复核

作者修订后已再次请求同一独立代理仅复核首轮 findings 是否关闭及修订有无新的明显阻断。增量复核实际读取了当前工作树，并在报告 PDF 更新为 61 schemas 的版本上重跑 `tools/check_report.py`，16 页、目录 16/16、文本锚点检查仍退出 0。代理的增量意见是：**F1–F5 均可判关闭，无新增阻断，当前工作树可合并（独立 AI 静态意见，非人类审批）**。

增量复核另指出一处不阻断合并的文字残留：`ReviewRequest.opinion` 的描述仍称“与签发/退回一并留档”，与该 schema 现仅用于退回不完全一致。作者接受并在不影响语义的情况下改为“值班长退回意见；随退回留档”，随即重跑契约校验、Redocly、系统单元测试、回归和报告检查，证据见上述索引。此项属于增量复核新观察到的非阻断文字问题，已处置；不把它写成运行时缺陷或人工验收结论。

**最终口径**：首轮 1 项阻断已由作者完成设计修订并经独立代理增量复核关闭；4 项首轮非阻断均已修，额外 1 项文字建议已采纳。可合并意见仅表示没有已知的契约/文档交付阻断，不表示后端、数据库、前端、独立模型服务已实现，也不替代人工最终审定、性能/安全测试或上线验收。实际 Git 提交与合并以仓库历史为准。

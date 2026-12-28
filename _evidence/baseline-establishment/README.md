# 基线建立阶段夜间工作包 · 证据索引

> 所有记录均来自本次在本仓库/本机实际执行的命令；最终命令输出由子进程直接捕获为 UTF-8（无 BOM、LF），并记录真实退出码，未改动实质内容。以下是“当晚一次性快照”，后续代码改动需重跑，不应把本目录当成永久保证。

## 1. 环境

- 完整版本与路径：[environment.txt](environment.txt)。
- Windows 11 session；系统 `python`：CPython 3.14.8（numpy 2.5.4、PyYAML 6.0.3，**无 pandas**）。
- 内置 DSH Python：CPython 3.12.14（numpy 2.3.5、pandas 3.0.1，**无 PyYAML**；带 python-docx 1.2.0、Pillow 12.3.0、pypdf 6.21.4）。报告构建/检查使用该解释器。
- Node v24.21.0 / npm 11.19.0 / git 2.56.0.windows.2。
- **环境拆分是真实限制**：本次没有建成一个同时具备全部依赖的干净虚拟环境。尝试 `pip install --target .tools\openapi-validator openapi-spec-validator` 因本机临时目录 ACL/权限错误未成功，未将未安装的包写成成功；改用已可用的 Redocly CLI 做外部 OpenAPI 校验。`.tools/` 已忽略，不入库。

## 2. 可重跑检查与实测结果

| 记录 | 对应命令（在 `qinghe-forecast/` 下） | 实际结果 |
|---|---|---|
| [regression-rerun.txt](regression-rerun.txt)、[regression-rerun.json](regression-rerun.json) | `python tests/regression.py --json _evidence/baseline-establishment/regression-rerun.json` | exit 0；四场 DC 与冻结 baseline 完全相同，DC 下降均 `+0.000e+00`；每场最大允许下降 0.01；**4/4 PASS** |
| [unittest-system-python-final.txt](unittest-system-python-final.txt) | `python -m unittest discover -s tests -p "test_*.py" -v` | exit 0；发现 18 项：13 项实过，5 项原一期 validator 用例因 `No module named 'pandas'` 明确 **skipped** |
| [unittest-bundled-python-pandas.txt](unittest-bundled-python-pandas.txt) | 用带 pandas 3.0.1 的内置 Python 运行原一期 validator 5 项 | Ran 5 tests，**OK**（无 skip） |
| [contract-validation.txt](contract-validation.txt) | `python tools/validate_contract.py` | exit 0；28 operations、10 个应用写 POST、61 schemas、220 本地 refs；自写轻量校验验证 openapi 3.1 结构、本地引用、角色矩阵（仅 chief 可 return/issue；admin 不越权）、公开端点、模型隔离（仅版本引用、无原始参数）、幂等头与关键状态/错误码；并断言独立评审指出的更正签发输入、哈希绑定、审计动作和错误码已在契约冻结（仅是契约断言，不是运行实现） |
| [redocly.txt](redocly.txt) | `redocly lint openapi.yaml --extends=minimal`（npm 缓存中的 `@redocly/cli@2.99.0`，置于忽略的 `.tools/`） | exit 0；`openapi.yaml: validated in ...ms`；`Woohoo! Your API description is valid.`；无 warning（耗时见原记录）。首次 lint 曾发现示例 SHA-256 长度 68 警告，已修为 64；独立评审后的修订再次通过 |
| [report-render-check.txt](report-render-check.txt)、[report-toc-pages-final.json](report-toc-pages-final.json) | `python tools/check_report.py --expect _evidence/baseline-establishment/report-toc-pages.json --write ...`（内置 Python，经 `document_convert` 生成的 PDF） | exit 0；PDF 16 页；目录 16/16 条目页码匹配 PDF 实际标题所在页；8 项关键文本锚点存在；16/16 页有可提取文本 |

补充说明：

- 原始汇总证据为 [regression.json](regression.json)、[regression.txt](regression.txt) 与 [unittest-system-python.txt](unittest-system-python.txt)（较早一轮等价重跑）；最终快照以带 `-rerun` / `-final` 的文件为准。
- `report-toc-pages.json` 是首轮渲染的页码映射（供构建注入静态目录）；`report-toc-pages-final.json` 是带页码重排后再次提取的结果。两者相等，说明加入页码未改变分页。报告目录不依赖 Word“更新域”。
- `report/render` 视觉检查通过 `document_render` 做：首轮 18 页发现目录 `00`、表 2-2 过窄换行、章间空白页；修正字号/列宽/分页后重排为 16 页，并对封面、目录、表 2-2、图、章节占位页重新渲染目检。终稿 PDF 目录页码与实际标题所在页逐项匹配（见 `report-toc-pages-final.json`）。
- 转换时 LibreOffice 提示有字体被替换（Courier），为工具模板回退；中文与表格在渲染图中清楚，无缺字。`report/assets/` 两张图与原一期输出的字节一致（`tools/build_report.py` 每次构建比对）。
- 独立评审后的契约新增 `IssueProductRequest`，schema 数由 60 变为 61。已同步修订 ADR-0003 与报告表 1-2，并用内置 Python 重建 DOCX、Office 工具重转 PDF；最终再次核对 16 页、目录 16/16、文本锚点 8/8（见 [report-render-check.txt](report-render-check.txt)）。报告版式与页数未变。
- **跨环境结论**：18 项测试各自至少在适用的一个环境中实过（13 项系统 Python + 5 项内置 pandas），但不存在“单个干净环境 18 项全绿”的记录；README、报告与贡献指南均如实披露。CI 工作流仅写好，未在 GitHub 远端实际运行。

## 3. 主要交付物与核对

- 报告可编辑稿：`report/青河流域洪水预报系统（二期）总结报告_草稿.docx`（16 页，python-docx 生成，工具转换 PDF）。
- 报告阅读稿：`report/青河流域洪水预报系统（二期）总结报告_草稿.pdf`（16 页，含封面、编制说明、目录、已写第 1–2 章、第 3–7 章骨架占位）。
- 数据与数值：冻结参数/黄金资料未重率定、未改源码；现场证据见 `regression-rerun.json` 的逐事件指标与 baseline 引用。
- 设计：`docs/SRS.md`、`docs/domain-model.md`、`docs/architecture.md`、三张设计图、`openapi.yaml`、四篇 ADR 均为**阶段设计**，不是上线实现。
- 报告可复现构建：`tools/build_report.py --pages _evidence/baseline-establishment/report-toc-pages.json`；PDF 由 Office 转换工具生成后复制回 `report/`，随后 `tools/check_report.py --expect ...` 核对。

## 4. 未验证 / 待后续

- 后端 HTTP 实现、真实 JWT/RBAC 会话、SQLite WAL/外键/触发器与事务并发、uow、异步任务执行器/恢复/超时、前端、独立模型服务、部署/备份恢复/安全与容量测试均未实现，因此没有对应运行证据。
- 无新增实测资料、无重新率定、无在线预报试运行；高 DC 仅四场历史资料复现结果，event4 的 6 h 峰现时差不能被平均值遮掉。
- 远端 GitHub Actions 未触发；受环境限制，本目录记录的是本机实际命令。后续开发任务见报告第 7 章骨架与 README“未完成工作”。

## 5. 独立评审与处置

- 独立评审是**非作者的独立 AI 代理只读静态复核**，不是人工审批、同行评议或正式验收。记录与作者逐条回应见 [baseline-establishment-independent-review.md](../../docs/reviews/baseline-establishment-independent-review.md)。
- 首轮对象为提交 `8e6e781`（相对 `main` 的 `9e4b256`）：结论为“需修改后合并”，提出 1 项阻断与 4 项非阻断。阻断是 OpenAPI 的签发请求没有更正引用输入，导致 AC5 的更正链仅在数据模型/响应里存在、无法由接口调用。
- 契约修订为同一 `issueProduct` 操作接收封闭的 `IssueProductRequest`（`opinion` 必填、`supersedes_product_id` 首次可省）；补齐跨预报校验、目标已替代冲突、线性防并发、同幂等键重放、先校验再状态重评估、内容哈希与 `PRODUCT_CORRECTION_ISSUED` 审计规则。同步修订需求、领域模型、架构、ADR、流程图；`tools/validate_contract.py` 增加可自动检查的结构断言。没有新增更正端点，操作总数仍为 28（26 个应用端点 + 2 个模型服务内部端点）；这是契约冻结，不是运行实现。
- 其余四项已对齐：架构中的模型请求顶层字段/`state0` 位置与完整任务查询路径；ADR 链接改为实际编号文件；领域模型 404 稳定码统一为 `RESOURCE_NOT_FOUND`；README 将设计口径改为“阶段基线（待评审）”。增量代理最终确认 F1–F5 关闭、无新增阻断，并在作者采纳其额外文字建议后再次确认“无需修改，可合并”（均为独立 AI 静态意见）。
- 新增 `.gitattributes`：一般文本固定 LF；三个 phase1 原始导出（`best_params.csv`、`calibration_metrics.csv`、`calibration_result.json`）是唯一例外，固定 CRLF 以保持 manifest 所登记的原始字节哈希。最终逐个核对工作树 SHA-256 与 manifest 对应登记值完全一致；没有改写黄金文件、参数、源码或基线。最终状态与提交记录以 Git 历史为准。

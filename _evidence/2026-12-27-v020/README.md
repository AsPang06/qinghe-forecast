# v0.2.0 功能增量记录：初版本地验收与交付后复验（2026-12-27，Asia/Shanghai）

本目录初版是 v0.2.0 增量提交前的本地说明与验证摘录，**不是**新增 Docker、真实 HTTP、浏览器 E2E 或生产验收的原始归档，不改写 `_evidence/2026-12-30/`、`_evidence/2026-12-27-closure/` 或 `v2.0-final`。原增量提交的远端结果及交付后规范化复验追加在文末，不混写为初版同一次本地运行。

## 范围

- 自动调度：`manual` 之外支持 `daily`、`flood_season`；在 `scheme_schedules` 持久化配置、下一次到期时间、下一输入偏移、状态和终止原因；`schedule_runs` 记录每次槽位对应的任务或跳过原因。调度 worker 以单事务认领槽位，前序任务未成功时不跳过后续窗口，并复用前序输入片段与成功结果作为下一窗口起算条件。
- 调度任务终态通知：失败重试耗尽、重试次数上限等终态通过现有通知落盘通道生成通知；不宣称新增了真实第三方推送。
- 初始状态校正：仅值班长、仅 `queued` 预报；校验七个状态量，生成新快照而不改写旧快照，并记录版本、原因、前后值、操作者、request ID 与审计链。
- HTTP 契约与工作台：OpenAPI/`contract_version` 更新为 `0.2.0`；方案登记支持自动调度输入，方案列表可查看调度游标，预报详情展示冻结初态和校正记录，值班长可对排队任务发起校正。

## 本地命令与实测摘录

环境：Windows 工作区，Python 3.14.8、pytest 9.2.0、coverage 7.18.1；测试依赖位于工作区 `_probe/pylibs`，通过 `PYTHONPATH` 注入；Node 24.21.0 仅用于内联脚本语法检查。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src'  # 本机当时另把 _probe\pylibs 加在此前缀
$py = 'python'

# 全量测试：79 passed, 43 subtests passed in 50.28s
& $py -X utf8 -m pytest tests -q -p no:cacheprovider

# coverage run 内测试：79 passed, 43 subtests passed in 55.49s
# coverage report：TOTAL 3224 statements / 432 missed / 842 branches / 170 partial / 84%；退出码 0
& $py -X utf8 -m coverage erase
& $py -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
& $py -X utf8 -m coverage report -m --fail-under=80

# Ruff：All checks passed!
& $py -X utf8 -m ruff check .

# 契约：PASS；operations=31 app_writes=11 schemas=71 refs=255
& $py -X utf8 tools/validate_contract.py

# 内联脚本语法：退出码 0（没有执行浏览器 DOM 或交互断言）
node --check _ui_check.js
```

新增 `tests/test_phase2.py` 的 6 项测试（8 个 subtests）覆盖数据库兼容迁移、三种调度模式校验、到期窗口创建与连续推进、失败/耗尽通知、初态校正与审计等后端边界。它们使用进程内 FastAPI TestClient 和临时库，不是新增真实回环 HTTP 流程。

## 未完成 / 不作出的声明

- 本次没有在真实无头 Edge 中点击新表单/提示框，也没有新增浏览器断言或截图；`node --check` 只证明脚本语法可解析。
- 初版本地验收当时没有重新执行真实双服务 HTTP E2E、Docker Compose、GitHub Actions、报告构建或 Word/PDF 审阅；其中原增量提交的远端 CI 结果见下文，仍没有新增浏览器交互、报告重发或生产验收结论。
- 没有进行容量/长稳/高并发测试；固定 Asia/Shanghai 的调度游标与单机 SQLite worker 不等同于分布式调度、高可用或生产 SLA。
- 未移动 `v2.0-final` 标签，未重写旧冻结报告与测试报告的历史结论。

## 交付后远端验证与规范化复验

- **原增量已在远端 CI 实测。** 增量提交 `ee757b9` 推送至 `main` 后，[GitHub Actions run 52124737887](https://github.com/AsPang06/qinghe-forecast/actions/runs/52124737887) 的 `verify` 与 `container-build-and-http` 均成功。`verify` 重新执行测试、覆盖率、Ruff、契约、报告检查、Redocly、隔离恢复演练等；容器作业重新构建镜像并通过既有真实回环 HTTP 黄金路径。它不执行新增调度/校正 UI 的浏览器点击，也不重新生成 Word/PDF 报告。
- **规范化修复与本地复验。** 修复了 OpenAPI `Health.contract_version` 示例/常量仍为 `0.1.0` 而与运行时及 `info.version` 的 `0.2.0` 冲突的问题，统一由包版本常量提供运行时版本，并在轻量契约检查和运行时测试中分别断言。新增 `tools/check_docs.py` 检查已跟踪 Markdown 的本地链接、标题锚点及当前文档的机器专属绝对路径，清理断链、错误锚点与不可移植命令，并同步当前状态、验收边界与贡献说明。
- **规范化复验读数（2026-12-27，本机）。** coverage 驱动的全量测试 **79 passed、43 subtests passed**（62.35 s）；分支覆盖率 **84%**（3225 statements、432 missed、842 branches、170 partial，阈值检查退出 0）；Ruff `All checks passed!`；轻量契约 **PASS**（31 operations / 11 app_writes / 71 schemas / 255 refs）；`tools/check_docs.py` 输出 `DOCS_CHECK_OK markdown=23 local_links=354 anchors=11 portable_current_docs=PASS`；冻结回归 **4/4 PASS**、门禁通过；报告静态核验退出 0（53 页、68 个锚点、53/53 页可抽取文本）；`git diff --check` 无输出。初版 79 passed / 43 subtests / 84%（3224 statements）的原始读数保留为历史快照。
- **规范化提交的远端复验。** 提交 `33a8bc5cd1679032609927b0360a156912d74167` 推送后，[GitHub Actions run 52126602284](https://github.com/AsPang06/qinghe-forecast/actions/runs/52126602284) 的 `verify` 与 `container-build-and-http` 均成功。`verify` 包含冻结回归、全量测试、覆盖率、Ruff、契约、新增的文档链接/锚点/可移植性检查、隔离恢复演练、报告锚点及 Redocly；容器作业仍走既有真实 HTTP 黄金路径。它不等于新增调度/校正 UI 的浏览器 E2E，也不重新生成 Word/PDF 报告。

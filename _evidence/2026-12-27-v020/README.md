# v0.2.0 本地功能增量记录（2026-12-27，Asia/Shanghai）

本目录是当前工作区的增量说明与验证摘录，**不是**新增 Docker、真实 HTTP、浏览器 E2E 或生产验收的原始归档，不改写 `_evidence/2026-12-30/`、`_evidence/2026-12-27-closure/` 或 `v2.0-final`。

## 范围

- 自动调度：`manual` 之外支持 `daily`、`flood_season`；在 `scheme_schedules` 持久化配置、下一次到期时间、下一输入偏移、状态和终止原因；`schedule_runs` 记录每次槽位对应的任务或跳过原因。调度 worker 以单事务认领槽位，前序任务未成功时不跳过后续窗口，并复用前序输入片段与成功结果作为下一窗口起算条件。
- 调度任务终态通知：失败重试耗尽、重试次数上限等终态通过现有通知落盘通道生成通知；不宣称新增了真实第三方推送。
- 初始状态校正：仅值班长、仅 `queued` 预报；校验七个状态量，生成新快照而不改写旧快照，并记录版本、原因、前后值、操作者、request ID 与审计链。
- HTTP 契约与工作台：OpenAPI/`contract_version` 更新为 `0.2.0`；方案登记支持自动调度输入，方案列表可查看调度游标，预报详情展示冻结初态和校正记录，值班长可对排队任务发起校正。

## 本地命令与实测摘录

环境：Windows 工作区，Python 3.14.8、pytest 9.2.0、coverage 7.18.1；测试依赖位于工作区 `_probe/pylibs`，通过 `PYTHONPATH` 注入；Node 24.21.0 仅用于内联脚本语法检查。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'D:\新安江模型\_probe\pylibs;D:\新安江模型\qinghe-forecast\src'
$py = 'C:\Users\33917\AppData\Local\Python\pythoncore-3.14-64\python.exe'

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
- 本次没有重新执行真实双服务 HTTP E2E、Docker Compose、GitHub Actions、报告构建或 Word/PDF 审阅；这些项目在本增量上没有新通过结论。
- 没有进行容量/长稳/高并发测试；固定 Asia/Shanghai 的调度游标与单机 SQLite worker 不等同于分布式调度、高可用或生产 SLA。
- 未移动 `v2.0-final` 标签，未重写旧冻结报告与测试报告的历史结论。

# 交付后补充复验阶段证据索引

本目录是交付后补充复验阶段针对当前 `main` 工作树的本机现场记录，不覆盖 [`report/build/v22-*`](../../report/build/) 的既有签核日志。签核读数与本阶段补充复验的关系见[测试报告](../../docs/测试报告.md)。

本目录中的报告核验记录对应当时的总结报告 v2.2。现行总结报告为 [v2.3](../../report/青河流域洪水预报系统（二期）总结报告_v2.3.pdf)，其核验记录见 [`report/build/v23-report-check.log`](../../report/build/v23-report-check.log)。

## 1. 阶段环境与范围

- Windows 11（10.0.26300），Python 3.14.8，Node.js v24.21.0；无头浏览器为本机 Microsoft Edge，Docker 容器为 Linux 镜像。
- 复验前 `git status` 干净，代码未修改。默认 Python 环境没有 pytest/Ruff 等测试工具，本阶段通过被 `.gitignore` 忽略的临时目录 `_probe/pylibs` 提供本地测试依赖；实际版本包括 pytest 9.2.0、coverage 7.18.1、Ruff 0.17.8。仓库的依赖声明未改。
- 本阶段运行验证只做本机与本地 Docker 复验，未触发远端托管 CI。代码与文档同步不改变该验证范围；早期托管 runner 与阶段目录的归档保留在原处，仍只在其所属版本和环境内有效。

## 2. 本机质量门禁与静态检查

执行时设置 `PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，通过 `PYTHONPATH=src;_probe\pylibs` 加载本地测试工具。核心命令如下（PowerShell，仓库根目录）：

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;_probe\pylibs'
$out = '_probe\post-delivery-revalidation'
python -X utf8 tests/regression.py --json "$out\regression.json"
python -X utf8 -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage erase
python -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage report -m --fail-under=80
python -X utf8 -m ruff check .
python -X utf8 tools/validate_contract.py
python -X utf8 tools/check_report_v22.py
python -X utf8 tools/check_docs.py
npx --yes @redocly/cli@2.99.0 lint openapi.yaml --extends=minimal
```

| 阶段检查 | 结果 | 原始记录 |
|---|---|---|
| 四场冻结回归 | 4/4 PASS；最大 DC 降幅 `1.478e-05`（event3） | [`local/regression.json`](local/regression.json)、[`local/regression.log`](local/regression.log) |
| 全量 pytest | 82 passed、43 subtests passed、0 failed、0 skipped | [`local/pytest.log`](local/pytest.log) |
| 覆盖分支测试 | 82 passed、43 subtests passed；`--fail-under=80` 通过 | [`local/coverage-run.log`](local/coverage-run.log) |
| 覆盖率报告 | 84%；3267 statements / 435 missed / 856 branches / 173 partial | [`local/coverage-report.log`](local/coverage-report.log) |
| Ruff | `All checks passed!`，exit 0 | [`local/ruff.log`](local/ruff.log) |
| OpenAPI 轻量契约 | PASS；32 operations / 12 app_writes / 71 schemas / 264 refs | [`local/contract.log`](local/contract.log) |
| 总结报告 v2.2 静态核验 | 36 页、目录 47/47、关键锚点 56、36/36 页可抽取文本 | [`local/report-check.log`](local/report-check.log) |
| 当前文档检查 | `DOCS_CHECK_OK`；含本证据 README 的索引检查通过，输出为 `portable_current_docs=PASS` | [`local/docs-check-with-evidence.log`](local/docs-check-with-evidence.log) |
| Redocly lint | 2.99.0；`openapi.yaml` valid，exit 0 | [`local/redocly.log`](local/redocly.log)、[`local/redocly-version.log`](local/redocly-version.log) |

与 `report/build/v22-*` 的签核读数相比，样本数、覆盖率、回归指标和静态检查结论一致；执行耗时受环境影响，不作为固定签核读数。

## 3. 本机运行验证

### 3.1 真实双进程 HTTP

```powershell
python -X utf8 scripts/smoke_day28.py `
  --work-dir _probe\post-delivery-revalidation\closure_source `
  --result-json _probe\post-delivery-revalidation\closure_source\http-e2e.json `
  --key-prefix post-delivery-revalidation-
```

`pass=true`；四角色/RBAC、方案切换/回滚、起报/退回/签发/回放/更正、质控告警确认、监控、审计链与通知路径通过；通知 7 条全部投递。记录：[`runtime/closure-smoke.log`](runtime/closure-smoke.log)、[`runtime/local-http-e2e.json`](runtime/local-http-e2e.json)。

### 3.2 单机备份恢复与重启演练

```powershell
python -X utf8 scripts/backup_restore_drill.py `
  --source-dir _probe\post-delivery-revalidation\closure_source `
  --backup-dir _probe\post-delivery-revalidation\closure_backup `
  --restore-dir _probe\post-delivery-revalidation\closure_restore `
  --result-json _probe\post-delivery-revalidation\backup-restore-result.json
```

`pass=true`（脚本成功路径不写 `failure` 键）；源与快照业务指纹一致，恢复后历史产品和告警可读，新增预报与产品可写，重启后仍可回读；最终完整性检查 `ok`、外键违规 0、审计哈希链 ok（18 条）、通知 JSONL 8 行。记录：[`runtime/backup-restore.log`](runtime/backup-restore.log)、[`runtime/backup-restore-result.json`](runtime/backup-restore-result.json)。

这是静默单机来源、独立目录、手动脚本的演练，不是在线并发备份、自动定时备份、异地灾备或 RPO/RTO 验收。

### 3.3 无头 Edge 工作台既有基础流程

通过本机固定的无头 Microsoft Edge 运行 `scripts/ui_smoke_day28.mjs`，将证据目录与浏览器工作目录指向本阶段独立输出。结果 `pass=true`：42/42 项断言、9 张截图；控制台错误、页面运行时异常、失败资源请求与意外 4xx/5xx 均为 0。记录：[`runtime/ui-smoke.log`](runtime/ui-smoke.log)、[`runtime/ui-evidence/ui-e2e.json`](runtime/ui-evidence/ui-e2e.json) 及同目录截图。

该脚本验证既有基础业务（方案登记/激活/回滚、起报、退回、质控确认、签发、回放、更正、监控、审计），**没有点击新增的自动调度、排队初态校正或受控删除控件**；其结果不能替代这些新增控件的真实浏览器点击或可访问性验收。`_probe` 中的 Edge 临时浏览器 profile 未纳入证据目录。

## 4. 当前镜像容器 HTTP 复验

在本机 Docker 引擎对当前工作树执行：

```powershell
docker compose -p qinghe-revalidation -f compose.yaml build --no-cache
$env:QINGHE_HTTP_PORT = '18000'
docker compose -p qinghe-revalidation -f compose.yaml up -d --wait
```

使用独立项目名和回环端口，镜像为本地标签 `qinghe-forecast:day28-local`；两个服务均达到 healthy。随后只通过 HTTP API 验证，结果如下：

| 验证阶段 | 结果 | 记录 |
|---|---|---|
| 黄金路径与四角色 RBAC | `pass=true`；健康检查显示数据库/参数注册表/模型服务/通知投递均 ok；通知已送达 7、失败 0 | [`container/http-e2e.json`](container/http-e2e.json) |
| 受控删除与自动调度 | `pass=true`；管理员删除未使用方案成功，非管理员 403、活跃方案 409、幂等重放一致、删除后普通查询不可见；新建方案触发一次真实调度，任务成功并推进到下一调度周期 | [`container/governance-schedule.json`](container/governance-schedule.json) |
| 排队预报的初态校正 | 同镜像、独立 18001 回环端口、临时禁用 worker 的辅助实例；`pass=true`；排队任务两次校正成功、越权角色 403、缺少幂等键或值未变化 422、重复请求幂等、旧快照与审计保留 | [`container/initial-state.json`](container/initial-state.json) |

容器证据是 HTTP 行为与脚本检查，不是浏览器 UI 验收；也没有开展生产 TLS、容量、安全渗透或高可用验证。端口映射、口令等运行环境值不写入证据文件。

## 5. 阶段结论与边界

本阶段补充复验确认当前工作树的本地质量门禁、真实双进程 HTTP、备份恢复/重启、既有基础无头 Edge 和当前镜像容器 HTTP 行为通过。仍未确认：新增工作台控件的真实浏览器点击/可访问性/完整 1366×768 响应式验收、多 worker 调度、高并发与长稳、跨浏览器、安全渗透、真实第三方通知送达、生产 TLS/高可用/异地灾备、自动定时备份与 SLA。原始归档继续保留，任何后续改动应重新验证，不得用本记录替代新版本的复跑。

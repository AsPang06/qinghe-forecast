# 2026-12-27 交付后闭环补强：最终增量容器与备份恢复实测

> 本目录是 `v2.0-final` 交付后的补强记录，不修改、不覆盖 v2.0 的原始门禁、报告 DOCX/PDF、发布标签或工作区外备份。历史 [`2026-12-30`](../2026-12-30/README.md) 中“最终版本未重跑容器、未做恢复演练”的记录在其所属验收范围内仍为事实；本目录只补充其后实际完成的单机、隔离、回环实测。

## 1. 结论与边界

| 补强项 | 本次结果 | 能说明什么 | 不能说明什么 |
|---|---|---|---|
| 本机最终增量容器的 Dockerfile 全新联网构建 | **失败，退出非 0**。拉取 `docker/dockerfile:1` 元数据时连接被拒绝，原始输出见 [`compose-build-up.log`](compose-build-up.log) | 本机 Windows 到 Docker Hub 的该次构建路径不通 | 不能把本机此次构建或离线增量替代写成联网全量成功；托管 CI 的独立实测见本表后两行及第 6 节 |
| 最终增量容器实跑 | **通过**。`--network=none` 离线增量构建成功，隔离 Compose 双服务 `healthy`；真实回环 HTTP E2E `pass=true`，4.004 s | 最终增量代码在容器内、双服务 HTTP 闭环可用 | 不是联网全量重建、生产容量、压力或高可用测试 |
| 备份恢复与故障演练 | **通过**。正式独立轮次 `pass=true`，11.457 s | 独立目录恢复后可读历史、新增预报/签发/通知、重启后保留，并再次通过完整性与审计链核验 | 仅单机 SQLite 备份/恢复/重启；不是自动定时备份、异地灾备、RPO/RTO 或高可用承诺 |
| GitHub 托管 runner 上的干净联网构建与容器 HTTP | **通过**。run `52116585695` 在移除同名本地镜像后执行 `docker compose build --no-cache`，从 Docker Hub 拉取固定摘要基镜像；双服务 `healthy`，真实 HTTP E2E `pass=true`，5.884 s | 公开源码与部署定义可在全新的 GitHub 托管 Linux runner 联网重建并走通回环 HTTP | 不改变本机 Windows 构建失败；不是生产部署、容量、压力或高可用测试 |
| 纳入 CI `verify` 的隔离备份恢复演练 | **通过**。同一 run 的 `verify` 实际执行原生来源冒烟及独立恢复/重启演练，`BACKUP_RESTORE_DRILL_OK`、`pass=true`，6.982 s | 每次 CI 验证可自动复跑该隔离脚本，审计 15→18 条、通知 8 行且重启后新预报/产品仍在 | 不是生产自动定时备份、异地灾备、并发写入一致性、RPO/RTO 或高可用证明 |

本地环境为 Windows 11、Docker Desktop 29.10.2（linux）、Python 3.14.8。所有容器端口只发布到 `127.0.0.1`。旧项目栈及其旧镜像 ID 未被删除；补强验证在独立 Compose 项目 `qinghe-final-check`、独立命名卷和临时随机演示凭据中执行。验证结束只删除本任务创建的隔离项目/卷；补强提交还触发了 GitHub 托管的远端质量门禁，并在后续 CI 提交中完成干净构建、容器 HTTP 与隔离恢复演练，见第 5、6 节。

## 2. 容器增量构建与隔离运行

1. 原始旧镜像为 `qinghe-forecast:day28-local`（ID 前缀 `91267fdc93c9`）。先将其原 ID 另标为 `qinghe-forecast:day28-local-pre-closure`，没有删除旧容器、旧卷或旧镜像。
2. 常规 `docker compose -p qinghe-final-check -f compose.yaml up -d --build --wait --timeout 180` 的联网构建失败；错误原文要点：`failed to resolve source metadata for docker.io/docker/dockerfile:1 ... dial tcp 162.125.32.13:443: connectex: No connection could be made because the target machine actively refused it.` 原始日志保留为 [`compose-build-up.log`](compose-build-up.log)。
3. 为在不改仓库 Dockerfile 的情况下验证最终代码，使用同内容增量层：以旧镜像为起点，按仓库最终 Dockerfile 的五个 `COPY` 源和 `USER 10001` 入口重建应用层；构建调用 `--network=none`，结果成功。此路线依赖本机已缓存的旧镜像，不能代替公开仓库的全新构建。构建日志 [`offline-incremental-build.log`](offline-incremental-build.log)。
4. 产物 `qinghe-forecast:day28-local` 的 ID 为 `sha256:0344593adc561cd33276b1e37c862e34179fdc3ca2754bca5ba75b6acd4a750c`，创建时间 `2026-12-27T13:23:19Z`，大小 310324921 bytes，见 [`image-identity.txt`](image-identity.txt)。两个运行容器均以 UID/GID 10001 运行、状态 `running`、健康 `healthy`、重启计数 0，见 [`containers-identity.txt`](containers-identity.txt) 与 [`containers-running.txt`](containers-running.txt)。
5. 容器内 `src/`、`web/`、`configs/` 共 **26** 个文件与最终宿主工作树逐一 SHA-256 比较，**0 不一致**；原始清单 [`container-code-sha256.txt`](container-code-sha256.txt)，比对摘要 [`container-code-match.json`](container-code-match.json)。因此本容器证据确实针对补强后的最终代码，而非沿用旧容器。
6. 隔离 Compose 启动日志 [`compose-up-wait.log`](compose-up-wait.log)、状态 [`compose-ps.txt`](compose-ps.txt)、健康快照 [`container-health.json`](container-health.json)。`scripts/smoke_day28.py --base-url http://127.0.0.1:18000 --key-prefix closure-final-` 对运行中的容器走真实回环 HTTP：[`container-http-e2e.json`](container-http-e2e.json) `kind=docker-compose-http-e2e, pass=true, elapsed_seconds=4.004`，[`container-http-e2e.log`](container-http-e2e.log)。覆盖四角色与 403 边界、方案切换/回滚、3 次成功预报、退回/签发/不可变产品、40 点回放一致、更正链、缺失值 P1 告警确认、监控滚动 DC 0.9997330895、审计、通知；签发产品 `prd_39538c4b16a54142`，SHA-256 `78f2ac76b1a7a8cf56c70cec0bb066391c30adae40b6222f62904d5ad457382e`。
7. 原 E2E 脚本从宿主脚本读不到容器命名卷内部 JSONL，因此 JSON 中 `notification_log.lines=0` 只表示**宿主脚本未直接读取**，并非投递失败。之后从隔离 App 容器导出 `/data/notifications.jsonl` 为 [`container-notifications.jsonl`](container-notifications.jsonl)：实际 **7** 行，均 `channel=local_log`，其中 `qc_alert` 5 条、`product_issued` 2 条；健康快照 `delivered=7, pending=0, failed=0`。这是本机落盘通道实测，不是外部短信/政务 webhook。

## 3. 备份恢复与重启的正式轮次

脚本为 [`scripts/backup_restore_drill.py`](../../scripts/backup_restore_drill.py)，仅依赖 Python 标准库、项目源码与已安装的 `httpx`。它只读快照源目录，拒绝覆盖非空备份/恢复目标；使用 SQLite online backup API，分别验证基准、备份、恢复拷贝的逻辑内容和文件指纹。恢复服务在随机回环端口、独立目录和独立进程运行，结束后关闭。

正式轮次的等价复跑命令（在 `qinghe-forecast` 根执行；`source` 来自原生双进程 HTTP 冒烟的独立快照）：

```powershell
$env:PYTHONUTF8 = '1'
python -X utf8 scripts/backup_restore_drill.py `
  --source-dir _probe\closure_drill\source `
  --backup-dir _evidence\2026-12-27-closure\backup `
  --restore-dir _evidence\2026-12-27-closure\restore `
  --result-json _evidence\2026-12-27-closure\backup-restore-result.json
```

本次实跑使用等价的绝对路径；正式结果与日志是 [`backup-restore-result.json`](backup-restore-result.json)、[`backup-restore.log`](backup-restore.log)（`BACKUP_RESTORE_DRILL_OK`）；标准错误日志为空。`backup/`、`restore/` 是可重建的本机运行副本，含测试凭据派生会话和 SQLite 文件，按仓库 `.gitignore` 不入库。

| 阶段 | 结果 | 证据要点 |
|---|---|---|
| 源库完整性与审计链 | OK | App 逻辑指纹一致；审计 15 条、`ok=true`、head `ec0e4847…`；模型库 3 个作业，`integrity_check=ok`、外键违规 0 |
| 一致性备份 | 220.64 ms | 两库经 SQLite online backup API；备份库完整性/外键、业务行摘要、审计链与源逻辑一致 |
| 恢复到独立目录并核验拷贝 | 82.25 ms | 恢复初始库文件 SHA-256 与备份相同；逻辑指纹一致，非数据库资产快照一致 |
| 启动恢复环境、只读验证历史 | 3442.09 ms | 健康 `ok`；历史产品 SHA-256 `68da155577f0323cb5f840cf6841d3704c46551afb8a0d3d991434afac4cba62`，更正产品 `prd_d28142920a424c32`，回放 40 点一致，已确认告警 `QA-20261227-B8E9D6322BE0`，滚动 DC 0.9997330895237561，审计 15，通知 delivered 7/pending 0/failed 0 |
| 在恢复环境新增业务 | 4305.30 ms | 新预报 `fc_dd96864d12e74a98` 成功、DC 0.9997330895237562；签发新产品 `prd_eb798a2a1fe54eb9`，SHA-256 `d6a864d22edaed2beaebd74d14ef6cd5f93848a3409cdd153e79a239860aa8a4`；通知 delivered 8/pending 0/failed 0 |
| 停进程、重启后回读及最终完整性 | 3405.88 ms | 新预报与新产品仍在，历史指纹/更正/告警仍可读，审计 18 条 `ok=true`、head `700cfb98…`，通知 JSONL 8 行；最终两库完整性/外键/行摘要符合预期 |

正式轮次总耗时 **11.457 s**，`pass=true`、`failure=null`、`source=15→final=18` 条审计。脚本自身通过项目固定版本 Ruff 0.17.8（`All checks passed!`，见 [`ruff-backup-drill.log`](ruff-backup-drill.log)）。演练证明的是“旧历史数据可恢复、恢复后可继续业务、重启后不丢已提交数据”；它不覆盖自动备份调度、备份异地存放、磁盘损坏、多点故障、真实生产凭据轮换或大规模容量。

## 4. 复跑注意

- 保持 `_evidence/2026-12-30`、报告 DOCX/PDF、标签 `v2.0-final` 不动；本目录是交付后新增证据。若要在同机再次正式演练，改用新的空目标并保留新 `--result-json`，不要覆盖本目录原件。
- 本机到 Docker Hub 的失败不能通过删除错误日志“修绿”；若网络修复，应直接复跑仓库原 `compose.yaml` 的 `up -d --build --wait` 再把新日志另存。当前阶段只能声明“最终增量容器离线构建与实跑通过、联网全新构建未通过”。
- 生产自动定时备份、备份保留与失败告警、外部告警通道联调、多节点高可用/生产容量与安全测试仍未完成。隔离恢复演练已加入按提交触发的 CI `verify`（见第 6 节），但这不是生产备份调度；本次工作不改变上述残余边界。

## 5. 补强后的回归门禁

在加入演练脚本、更新交付/运维文档后重跑本地门禁；本节不替换 12/30 最终阶段的原始日志或覆盖率结果。业务源码未改，因此本地没有重新计算覆盖率，也没有重跑无头 Edge。补强提交推送后另触发了 GitHub 托管的远端质量门禁，它独立于上述本地读数。

| 门禁 | 实测 | 原始日志 |
|---|---|---|
| pytest | **73 passed，35 subtests passed，50.04 s**，exit 0 | [`pytest-closure.log`](pytest-closure.log) |
| Ruff 0.17.8 全仓 | `All checks passed!`，exit 0；新备份脚本单独检查亦通过 | [`ruff-closure.log`](ruff-closure.log)、[`ruff-backup-drill.log`](ruff-backup-drill.log) |
| 轻量契约 | operations 29、app_writes 10、schemas 61、refs 226；RBAC/信任边界 PASS，exit 0 | [`contract-closure.log`](contract-closure.log) |
| 四场冻结回归 | 4/4 PASS；event1 DC 0.99973309、event2 0.99838818、event3 0.99971539、event4 0.99906088，全部远小于 0.01 降幅门限 | [`regression-closure.log`](regression-closure.log) |
| 远端 GitHub Actions `phase2-quality-gates` | 补强提交 `35891ff` 的 [run 52115917202](https://github.com/AsPang06/qinghe-forecast/actions/runs/52115917202) `completed/success`；`verify` 作业的依赖安装、冻结回归、pytest、覆盖率门限、Ruff、契约、报告检查、Redocly 外部 lint 与清理步骤全部 `success`。远端运行不替代上述本机原始证据，自动备份调度/演练定时任务仍未加入该工作流 | [GitHub Actions 运行页](https://github.com/AsPang06/qinghe-forecast/actions/runs/52115917202) |

## 6. CI 端到端补强：干净联网构建、容器 HTTP 与隔离恢复演练

第 5 节记录的是前一次仅含 `verify` 的远端质量门禁。其后提交 `0b7340d553790d977c15cc4d5f040910cf732d81` 在同一工作流补入两个实际执行面，并推送至 `origin/main`；对应 [run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695) 为 `push`、`completed/success`，从 `2026-12-27T13:36:17Z` 到 `13:37:42Z`。本节新增实测收窄第 1、4 节中原先的“远端干净构建／CI 恢复演练未完成”口径，但**不改写本机 Windows 联网构建失败的原始记录**。

| 作业 | 步骤/结果 | 关键原始读数 | 归档 |
|---|---|---|---|
| `container-build-and-http`（GitHub `ubuntu-latest`，独立新 runner） | 移除同名 `qinghe-forecast:day28-local` 镜像后 `docker compose build --no-cache`；Compose `up -d --wait`；真实回环 HTTP；状态/日志；上传；`down -v`；全部成功 | 公开日志显示登录 Docker Hub、拉取 `python:3.14.8-slim-bookworm` 固定 digest、按 `requirements.lock` 安装、导出两层镜像并 `Built`；两个服务 `healthy`；`HTTP_E2E_OK elapsed=5.884s`，JSON `pass=true`、健康计数 `delivered=7/pending=0/failed=0` | [`remote-ci/container-http-e2e.json`](remote-ci/container-http-e2e.json)、[`container-compose-ps.txt`](remote-ci/container-compose-ps.txt)、[`container-compose.log`](remote-ci/container-compose.log)、[日志节选](remote-ci/run-52116585695-excerpt.log) |
| `verify` 的隔离恢复步骤 | 原生 HTTP 生成来源快照后运行 `backup_restore_drill.py`，上传 artifact；全部成功 | `HTTP_E2E_OK elapsed=5.776s`；`BACKUP_RESTORE_DRILL_OK`；JSON `pass=true`、6.982 s；源审计 15 条→最终 18 条，两库完整性/外键/哈希链通过，通知 8 行，重启后新预报/签发产品仍在 | [`remote-ci/backup-restore-result.json`](remote-ci/backup-restore-result.json)、[`remote-ci/backup-source-http-e2e.json`](remote-ci/backup-source-http-e2e.json)、[日志节选](remote-ci/run-52116585695-excerpt.log) |
| `verify` 既有质量闸门 | 依赖安装、冻结回归、pytest、覆盖率、Ruff、契约、报告检查、Redocly 与清理全部成功 | pytest 73 passed / 35 subtests（14.93 s）；覆盖率运行 14.72 s，TOTAL 83%（2893/406/732/155）；Ruff `All checks passed!`；契约 `operations=29 app_writes=10 schemas=61 refs=226` | [`remote-ci/run-52116585695-summary.json`](remote-ci/run-52116585695-summary.json)、[日志节选](remote-ci/run-52116585695-excerpt.log) |

完整证据映射、两个 artifact 的 ID/大小/GitHub 摘要/到期时间、原样文件及 SHA-256 清单见 [`remote-ci/README.md`](remote-ci/README.md)。构建、HTTP 与恢复的原始 JSON 已归档，Actions 的 zip archive 到期后仍可复核；完整日志含临时演示口令环境回显，因此只归档剔除了敏感内容的代表行节选，不把节选冒充全量日志。

状态边界：GitHub 托管 Linux runner 的**在线全新构建已通过**，因此不再列作未验证项；本机 Windows 到 Docker Hub 的失败日志仍是本机事实。恢复演练已进入**按提交触发**的 CI，不是生产自动定时备份；无头 Edge UI、容量/压力、跨浏览器/安全、真实第三方通知、生产反向代理/多节点灾备仍不在本轮范围。Actions 对旧主版本的 Node 运行时提示属于非阻断警告，未改变工作流动作版本。

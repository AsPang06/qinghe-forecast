# GitHub Actions `run 52116585695`：干净构建、容器 HTTP 与 CI 隔离恢复演练

> 本目录是 2026-12-27 交付后闭环补强的**远端原始结果归档**，对应公开仓库 `AsPang06/qinghe-forecast` 的 [`phase2-quality-gates` run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695)。它不改写 `v2.0-final`、v2.0 报告或本机 Windows 联网构建失败的原始记录；结果来自 GitHub 托管的 Linux runner。

## 1. 运行事实

- 触发：`push`，验证的代码/工作流提交为 `0b7340d553790d977c15cc4d5f040910cf732d81`（`ci: exercise backup recovery and clean container acceptance`）。
- 创建 `2026-12-27T13:36:17Z`，完成 `2026-12-27T13:37:42Z`；`status=completed`、`conclusion=success`，两个作业全部步骤成功。

| 作业 | 作业 ID | 实测时间（UTC） | 关键结果 |
|---|---|---|---|
| `verify`（18 步） | 161151487874 | 13:36:25 → 13:37:41 | 冻结回归、pytest **73 passed / 35 subtests passed**（14.93 s；覆盖率运行 14.72 s）、分支覆盖率 **83%**（2893 statements / 406 missed / 732 branches / 155 partial）、Ruff `All checks passed!`、轻量契约 `operations=29 app_writes=10 schemas=61 refs=226`、报告检查与 Redocly 均成功；新增的隔离回环备份恢复演练 `pass=true`、`BACKUP_RESTORE_DRILL_OK` |
| `container-build-and-http`（13 步） | 161151487496 | 13:36:25 → 13:37:30 | 先移除名为 `qinghe-forecast:day28-local` 的镜像后执行 `docker compose build --no-cache`；日志显示登录 Docker Hub、解析/拉取固定摘要的 `python:3.14.8-slim-bookworm`、按 `requirements.lock` 安装依赖、导出两层镜像 `Built`；双服务 Compose `healthy`，真实回环 `HTTP_E2E_OK elapsed=5.884s` |

### 1.1 托管 runner 上的干净构建与 HTTP 验收

- `.github/workflows/ci.yml` 的 `container-build-and-http` 从公开源码构建，不依赖本机旧镜像或离线增量层。`run-52116585695-excerpt.log` 记录原始 UTC 行：`docker compose build --no-cache`、`[auth] library/python:pull token for registry-1.docker.io`、`load metadata for docker.io/library/python:3.14.8-slim-bookworm@sha256:44e000…`、`FROM docker.io/library/python:…`、`COPY requirements.lock`、`RUN pip install --no-deps -r requirements.lock`、导出并命名 `qinghe-forecast:day28-local`、`Image qinghe-forecast:day28-local Built`。
- [`container-http-e2e.json`](container-http-e2e.json)：`kind=docker-compose-http-e2e`、`pass=true`、`elapsed_seconds=5.884`、`failure=null`；目标为 `http://127.0.0.1:18000`（仅临时回环），覆盖既有黄金路径的四角色权限、方案切换回滚、多轮起报/签发/回放、更正链、质控确认、监控、审计与通知。
- [`container-compose-ps.txt`](container-compose-ps.txt) 与 [`container-compose.log`](container-compose.log)：App 与模型服务两容器均为 `Up … (healthy)`，镜像为本次构建的 `qinghe-forecast:day28-local`；App 仅发布 `127.0.0.1:18000→8000`，模型服务不发布宿主端口。健康快照为 `delivered=7 / failed=0 / pending=0`。
- 与宿主机脚本读容器命名卷的本地轮次不同，CI 的 `--base-url` 路径不直接读取容器内 JSONL，因此 JSON 的 `notification_jsonl_checked_by_script=false`、`lines=0` 仅表示未由脚本直接读文件，不表示投递失败；投递计数与容器状态见上条。

### 1.2 `verify` 中新增的隔离备份恢复演练

- 新增步骤先以独立 `--work-dir` 启动原生双进程真实 HTTP 黄金路径生成静态来源快照（`HTTP_E2E_OK elapsed=5.776s`），再运行仓库脚本 [`scripts/backup_restore_drill.py`](../../../scripts/backup_restore_drill.py)：SQLite online backup API 备份 App 与模型双库，在独立目录和随机回环端口恢复，核对历史，新增预报/签发/通知，停止、重启并再次核对。
- [`backup-restore-result.json`](backup-restore-result.json)：`kind=isolated-sqlite-backup-restore-drill`、`pass=true`、`elapsed_seconds=6.982`、`failure=null`。源审计 `ok=true`、15 条；最终审计 `ok=true`、18 条；最终两库完整性/外键/审计链与通知 8 行通过。新预报 `fc_f6e9698e60404918`、新产品 `prd_874e8c0d30f94d39` 在重启后仍可读。
- [`backup-source-http-e2e.json`](backup-source-http-e2e.json) 是对应的来源 HTTP 证据，`pass=true`、`elapsed_seconds=5.776`。该步骤把演练纳入每次 CI 校验；它**不是**生产自动定时备份、备份保留/淘汰计划、并发写入一致性、异地灾备、RPO/RTO 或高可用证明。

## 2. 归档文件与校验

- [`run-52116585695-summary.json`](run-52116585695-summary.json)：从 GitHub API 的 run/jobs/artifacts 元数据整理出的可读摘要，含两个作业、全部步骤的状态、artifact ID、大小、GitHub 计算的摘要与到期时间。
- [`run-52116585695-excerpt.log`](run-52116585695-excerpt.log)：从 `gh run view 52116585695 --log` 原样选取并去除终端 ANSI 控制符的代表性日志行（UTC 时间保留），用于直接复核构建、HTTP、演练和门禁读数；它是**节选**而非完整原始日志。
- `backup-source-http-e2e.json`、`backup-restore-result.json`、`container-http-e2e.json`、`container-compose-ps.txt`、`container-compose.log`：GitHub artifact 下载并解压后的原文件拷贝，内容未改。
- [`SHA256SUMS.txt`](SHA256SUMS.txt)：对上述归档文件的 SHA-256 清单，不含清单自身。GitHub API 给出的两个整个 zip artifact 摘要与解压后单文件的摘要不是同一对象，后者以本清单为准。

| GitHub artifact 名称 | API ID / 下载包大小 | GitHub archive digest | 到期（UTC） |
|---|---|---|---|
| `ci-backup-restore-0b7340d553790d977c15cc4d5f040910cf732d81` | 17979007902 / 4467 bytes | `sha256:1594a0b89912d66ce25d9f3824076dd492b9231bc6bc8e72c88d4306e402785d` | 2027-03-27T13:36:17Z |
| `ci-container-http-0b7340d553790d977c15cc4d5f040910cf732d81` | 17978354353 / 3059 bytes | `sha256:d260e269ac9764dd07cb813d8f695f6ce198e2f0dbc7e7f14942bd438a4280e6` | 2027-03-27T13:36:17Z |

静态归档保存在仓库内，不依赖 Actions artifact 到期后仍可下载；如需从 GitHub 重新取证，在已登录且有该公开仓库读取权限的 GitHub CLI 环境使用新的空目录：

```powershell
gh run view 52116585695 -R AsPang06/qinghe-forecast --json name,workflowName,event,headSha,status,conclusion,createdAt,updatedAt,url,jobs,artifacts
gh run download 52116585695 -R AsPang06/qinghe-forecast -D <新的空目录>
gh run view 52116585695 -R AsPang06/qinghe-forecast --log
```

完整日志含工作流在临时回环测试中设置的短生命周期演示口令环境回显，因此未整份入库；归档节选只选构建/门禁/验收行，不含口令、令牌、Cookie 或请求体。真实登录凭据未写入仓库。

## 3. 取证边界与仍待完成

- **已实际验证**：GitHub 托管 Linux runner 从公开源码、在线拉取固定基镜像、清空同名本地镜像并用 `--no-cache` 重建成功；两个服务健康且真实回环 HTTP 黄金路径通过；`verify` 内含独立隔离恢复/重启演练且通过。此前“远端 CI 仅配置未运行”“最终容器镜像未在干净环境联网重建”“恢复演练未纳入 CI”的旧口径已被本次实测收窄；历史文档仍保留其所属日期的原始记录。
- **不改变本机失败记录**：本机 Windows Docker Desktop 到 Docker Hub 的联网构建失败日志仍在，不能改写成成功；成功的是 GitHub 托管 Linux runner 的在线构建，二者环境不同。
- **仍未完成**：真实生产部署、TLS 反向代理与容量/并发/长稳/压力测试；自动定时生产备份、异地灾备与多节点高可用；无头 Edge UI 在本轮 CI 重跑；跨浏览器/安全渗透；真实第三方短信或政务 webhook 联调。两作业仅证明源代码与部署定义的可重复构建、隔离验收和单机演练，不构成生产验收。
- Actions 对较旧主要版本的 `checkout`/`setup-python`/`setup-node`/`upload-artifact` 给出 Node 运行时升级提示，但本次对应步骤全部成功；属于非阻断的维护提示，未改变工作流动作版本。

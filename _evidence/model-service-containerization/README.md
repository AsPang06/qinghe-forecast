# 模型服务与容器化验证

本目录记录容器镜像构建、双服务健康检查与容器内模型流程的验证结果。

## 关键结果

- 镜像构建与编排：`docker-build-compose.log`、`docker-compose-ps.txt`、`container-health-after.json` 记录 `app` 与 `model` 两个服务构建成功并达到 `healthy`。
- 容器 HTTP 端到端：`container-http-e2e.json` 中 `pass=true`，覆盖黄金业务路径、四角色权限、方案、预报、复核、签发、更正、回放、质控、监控、审计与通知。
- 模型服务真实计算：`model-event1-result.json` 记录参数集校验与真实模型结果；模型服务不对外发布宿主端口。
- 运行形态：应用以非 root 用户运行，根文件系统只读，健康检查与命名数据卷见 `container-runtime-facts.txt`、`docker-info.txt`。

## 附件

- `container-http-e2e.json`、`container-http-e2e.log`、`smoke-http.log`：容器 HTTP 验证。
- `model-event1-result.json`、`docker-compose-ps.txt`、`container-health-after.json`：模型与容器健康。
- `unittest.log`、`regression-rerun.json`、`contract-after-container-fix.log`、`report-check.log`：同版本门禁记录。

# syntax=docker/dockerfile:1
# 官方多架构清单摘要；与 python:3.14.8-slim-bookworm 在 2026-12-26 的标签解析一致。
FROM python:3.14.8-slim-bookworm@sha256:44e000a07b48bef1517a2b14adc93c17af728ca98858b5e24c6e1b18de1b2ef2

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# 依赖先于源码复制，源码变化不会使依赖层失效。锁文件包含运行期全部传递依赖。
COPY requirements.lock ./
RUN pip install --no-deps -r requirements.lock

# 冻结数值内核/业务包、只读参数与黄金数据、原生工作台及 QC 演示样例。
# 测试、报告、证据、探针数据库和本机虚拟环境不进入运行镜像。
COPY --chown=10001:10001 src ./src
COPY --chown=10001:10001 configs ./configs
COPY --chown=10001:10001 data/golden ./data/golden
COPY --chown=10001:10001 tests/data/qc ./tests/data/qc
COPY --chown=10001:10001 web ./web

RUN mkdir -p /data && chown 10001:10001 /data
USER 10001:10001

# 两个服务共用一个不可变镜像，由 compose 的 command 选择入口。
# 使用 python -m 时，QINGHE_BIND_HOST/QINGHE_PORT 由运行环境注入。
EXPOSE 8000 8001
CMD ["python", "-m", "qinghe.api"]

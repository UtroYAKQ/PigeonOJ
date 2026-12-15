# 后端镜像：多阶段构建 + 非 root 运行
# 构建上下文为 src/backend（见 docker/docker-compose.yml）
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build
ARG PIP_INDEX_URL=https://pypi.org/simple
COPY requirements.txt .
RUN pip wheel --no-cache-dir --index-url "${PIP_INDEX_URL}" --wheel-dir /wheels -r requirements.txt

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --system app && useradd --system --gid app --home-dir /app app

WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels

COPY --chown=app:app . .
RUN sed -i 's/\r$//' docker-entrypoint.sh && chmod +x docker-entrypoint.sh

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

# Compose 以独立 migrate 服务执行迁移，单容器默认保留自动迁移。
ENTRYPOINT ["/app/docker-entrypoint.sh"]
# proxy-headers：nginx 反代后用 X-Forwarded-For 重写 client.host；
# forwarded-allow-ips=all 限定 compose 内网（容器网络不可公网直达）
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
# syntax=docker/dockerfile:1.7
# Image for the API, the worker and the tool gateway. One image, three commands.
# It carries the offline profile only: no model files and no model runtime.

FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.14 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Dependencies first, from the lock file, so this layer is reused when only source changes.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-bookworm AS runtime
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY fixtures ./fixtures
COPY LICENSE README.md ./
RUN mkdir -p /app/var/traces && chown -R app:app /app/var
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APPROVAL_AGENT_HOST=0.0.0.0 \
    APPROVAL_AGENT_PORT=8080
USER 10001:10001
EXPOSE 8080
# uvicorn and the worker both finish the request or job in hand on SIGTERM.
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ['APPROVAL_AGENT_PORT']+'/healthz', timeout=2)"]
CMD ["approval-agent", "serve"]

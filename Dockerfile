# Ghim theo digest: cùng Dockerfile thì luôn cùng image nền.
ARG PYTHON_IMAGE=python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7

FROM ${PYTHON_IMAGE} AS build
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-default-groups --no-install-project
COPY src ./src
RUN uv sync --locked --no-default-groups --no-editable

FROM ${PYTHON_IMAGE}
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY alembic.ini ./
COPY migrations ./migrations
RUN useradd --uid 1000 app && mkdir /data /backups && chown app /data /backups
USER app
ENV PATH=/app/.venv/bin:$PATH SYSTHINK_DB=/data/systhink.db SYSTHINK_BACKUPS=/backups PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/healthz')"]
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory systhink.web.main:build --host 0.0.0.0 --port 8000 --no-server-header"]

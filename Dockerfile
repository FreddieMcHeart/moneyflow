# Base images are fixed by digest: a moved tag can't change what is built
FROM docker.io/library/node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.10.9@sha256:10902f58a1606787602f303954cea099626a4adb02acbac4c69920fe9d278f82 AS uv

FROM docker.io/library/python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS python
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
COPY src/ src/
# not editable, so the environment alone holds the package
RUN uv sync --frozen --no-dev --no-editable

FROM docker.io/library/python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
LABEL org.opencontainers.image.source=https://github.com/FreddieMcHeart/moneyflow
COPY --from=python /app/.venv /app/.venv
COPY --from=web /web/dist /app/web/dist
# without the pages the app still starts, so the build has to fail here
RUN test -f /app/web/dist/index.html
ENV PATH=/app/.venv/bin:$PATH MONEYFLOW_WEB_DIST=/app/web/dist
USER 10001
# no MONEYFLOW_AUTH here: without settings the app refuses to start
CMD ["python", "-m", "moneyflow", "serve", "--host", "0.0.0.0", "--port", "8080"]

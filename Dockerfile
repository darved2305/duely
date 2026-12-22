FROM node:24-alpine AS pages
WORKDIR /app/frontend
RUN npm install --global pnpm@12
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./
RUN pnpm build

FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PATH="/app/backend/.venv/bin:$PATH" API_HOST=0.0.0.0 LOG_JSON=true
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-default-groups --group local-mail --no-install-project
COPY backend ./
RUN uv sync --frozen --no-default-groups --group local-mail
COPY data /app/data
COPY scripts /app/scripts
COPY --from=pages /app/frontend/dist /app/frontend/dist
RUN useradd --system --create-home agent && chown -R agent /app/data
USER agent
# A complete copy in one container. compose.yaml runs each part on its own instead.
CMD ["/app/scripts/serve.sh"]

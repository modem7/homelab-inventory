FROM node:26-bookworm-slim AS node
WORKDIR /app/node
COPY node/package.json node/package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts
COPY node/render.js ./

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /app/node /app/node
ENV HOMELAB_INVENTORY_NODE=/app/node
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev
ENTRYPOINT ["/app/.venv/bin/homelab-inventory"]

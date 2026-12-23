# The team dashboard. It stores results, and needs no AI key.
#
#   docker compose up -d
#
FROM node:24-slim AS page
WORKDIR /app
RUN corepack enable
COPY web/package.json web/pnpm-lock.yaml web/
RUN pnpm --dir web install --frozen-lockfile
COPY web web
COPY src/forkodds src/forkodds
RUN pnpm --dir web build

FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src src
COPY examples examples
COPY --from=page /app/src/forkodds/page src/forkodds/page
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 1000 forkodds \
    && install -d -o forkodds /data
USER forkodds
VOLUME /data
EXPOSE 8318
HEALTHCHECK CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8318/healthz', timeout=3)"]
ENTRYPOINT ["forkodds", "team", "--data", "/data", "--host", "0.0.0.0"]

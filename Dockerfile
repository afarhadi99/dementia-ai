# Single Render web service: Next.js on $PORT proxies /api/* to the FastAPI gateway on loopback.
FROM node:22-bookworm-slim AS web
WORKDIR /app/web
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build && npm prune --omit=dev

FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NEXT_TELEMETRY_DISABLED=1 \
    NODE_ENV=production \
    HOUSEHOLD_DB_PATH=/var/data/households.sqlite3 \
    HOUSEHOLD_SECURE_COOKIE=1
COPY --from=web /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY gateway/requirements.txt gateway/requirements.txt
RUN pip install --no-cache-dir -r gateway/requirements.txt
COPY gateway/ gateway/
COPY --from=web /app/web /app/web
COPY deploy/start.sh deploy/start.sh
RUN mkdir -p /var/data && chmod +x deploy/start.sh
EXPOSE 10000
CMD ["deploy/start.sh"]

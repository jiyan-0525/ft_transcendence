# Combined frontend + backend image for a single Render Web Service.
# Build context must be the repository root (see render.yaml), e.g.:
#   docker build -f deploy/render.Dockerfile -t ft-transcendence:render .

FROM node:22-alpine AS web-build
WORKDIR /web
COPY packages/web/package.json packages/web/package-lock.json ./
RUN npm ci
COPY packages/web/ ./
# Same-origin deployment: the API serves this build and proxies /api + /ws.
# VITE_WS_URL is intentionally unset so the client derives wss://<host>/ws.
ENV VITE_USE_MOCKS=false VITE_API_URL=/api
RUN npm run build

FROM python:3.12-slim
WORKDIR /app/packages/server
COPY packages/server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY packages/server/app ./app
COPY packages/server/alembic.ini .
COPY packages/server/migrations ./migrations
COPY --from=web-build /web/dist /app/web-dist
ENV PYTHONUNBUFFERED=1 FRONTEND_DIST=/app/web-dist
# Render injects $PORT (default 10000); migrations run before uvicorn binds.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]

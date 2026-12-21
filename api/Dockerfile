# Build from the repo root:  docker build -f api/Dockerfile -t rush-studio-api .
FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json* ./
RUN npm ci || npm install
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY api/requirements.txt /tmp/req.txt
RUN pip install --no-cache-dir -r /tmp/req.txt && useradd -u 10001 -m studio
COPY studio_common/ /srv/studio_common/
COPY api/app/ /srv/app/
COPY --from=web /web/dist /srv/web_dist
USER studio
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

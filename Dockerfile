FROM node:24-bookworm-slim AS console
WORKDIR /console
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src/ src/
COPY frontend/public/ public/
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements-lock.txt ./
RUN python -m pip install --no-cache-dir -r requirements-lock.txt && python -m pip check \
    && useradd --create-home --uid 10001 meridian
COPY alembic.ini pyproject.toml ./
COPY app/*.py app/
COPY migrations/env.py migrations/script.py.mako migrations/
COPY migrations/versions/*.py migrations/versions/
COPY scripts/start.py scripts/smoke_test.py scripts/
COPY tests/*.py tests/
COPY --from=console /console/dist frontend/dist
USER meridian
EXPOSE 8000
CMD ["python", "-m", "scripts.start"]

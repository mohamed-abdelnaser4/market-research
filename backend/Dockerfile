FROM node:24-alpine AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
RUN pip install --no-cache-dir uv==0.11.2
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    STATIC_DIR=/app/ui \
    PATH="/app/backend/.venv/bin:$PATH"
COPY agent/pyproject.toml agent/uv.lock agent/README.md /app/agent/
COPY agent/src /app/agent/src
COPY backend/pyproject.toml backend/uv.lock /app/backend/
COPY backend/app /app/backend/app
RUN cd /app/backend && uv sync --frozen --no-dev
COPY --from=ui /ui/dist /app/ui
WORKDIR /app/backend
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

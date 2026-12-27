# Build from the repository root: docker compose build backend
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# docker compose --profile test run --rm tests
FROM base AS test
WORKDIR /repo/backend
COPY backend/requirements.txt backend/requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
COPY backend/app ./app
COPY backend/tests ./tests
COPY backend/pytest.ini ./
COPY mcp_server ../mcp_server
COPY data ../data
COPY database ../database
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

FROM base AS runtime
WORKDIR /app
COPY backend/app ./app
COPY data ./data
ENV POLICY_DIR=/app/data/policies
RUN useradd --system --no-create-home app
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

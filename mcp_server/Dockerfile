# Build from the repository root: docker compose build mcp-server
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY mcp_server/requirements.txt ./
RUN pip install -r requirements.txt
COPY mcp_server ./mcp_server
RUN useradd --system --no-create-home app
USER app
ENV MCP_HOST=0.0.0.0
EXPOSE 8001
CMD ["python", "-m", "mcp_server.server"]

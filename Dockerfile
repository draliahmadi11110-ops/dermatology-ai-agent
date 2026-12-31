FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    DERMATOLOGY_AGENT_HOST=0.0.0.0 \
    DERMATOLOGY_AGENT_PORT=8000 \
    DERMATOLOGY_AGENT_MEMORY_PATH=/data/project-memory.sqlite3 \
    DERMATOLOGY_AGENT_WORKSPACE_PATH=/workspace

WORKDIR /app
COPY src/ /app/src/

RUN useradd --system --uid 10001 --no-create-home appuser \
    && mkdir -p /data /workspace \
    && chown appuser:appuser /data /workspace \
    && chmod 700 /data /workspace
USER 10001

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["python", "-m", "dermatology_agent"]

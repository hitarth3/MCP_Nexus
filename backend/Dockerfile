FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --system nexus && useradd --system --gid nexus --home /app nexus \
    && pip install --no-cache-dir uv

COPY pyproject.toml uv.lock README.md ./
RUN uv pip install --system --no-cache -e .

COPY app ./app
COPY mcp_servers ./mcp_servers
COPY scripts ./scripts

RUN chown -R nexus:nexus /app
USER nexus

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

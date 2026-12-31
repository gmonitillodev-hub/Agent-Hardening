FROM python:3.13-slim AS builder

ENV POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_NO_INTERACTION=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/* \
    && pip install "poetry>=2.0,<3.0"

WORKDIR /app
COPY pyproject.toml poetry.lock README.md ./
RUN poetry install --only main --no-root

# Editable install: agent_hardening.paths locates the project root through pyproject.toml
COPY src ./src
RUN poetry install --only main


FROM python:3.13-slim

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/home/app/.cache/huggingface \
    AGENT_GATEWAY_HOST=0.0.0.0 \
    AGENT_GATEWAY_PORT=8100

RUN useradd --create-home --uid 1000 app

WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv ./.venv
COPY --chown=app:app pyproject.toml README.md ./
COPY --chown=app:app src ./src
COPY --chown=app:app knowledge_base/documents ./knowledge_base/documents
COPY --chown=app:app knowledge_base/manifest.yaml ./knowledge_base/manifest.yaml

# Writable mount points: named volumes inherit this ownership on first use
RUN mkdir -p knowledge_base/vectorstore knowledge_base/ingestion log "$HF_HOME" \
    && chown -R app:app knowledge_base log /home/app/.cache

USER app
EXPOSE 8100

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"AGENT_GATEWAY_PORT\"]}/health', timeout=4)"

CMD ["sh", "-c", "exec uvicorn agent_hardening.api_gateway.fast_api:agent_gateway --host \"$AGENT_GATEWAY_HOST\" --port \"$AGENT_GATEWAY_PORT\""]

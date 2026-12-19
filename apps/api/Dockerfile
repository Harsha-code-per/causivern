FROM python:3.12-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
COPY packages/contracts ./packages/contracts
COPY packages/agent ./packages/agent
COPY packages/connectors ./packages/connectors
RUN uv sync --frozen --no-dev
COPY apps/api ./apps/api
ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --create-home appuser && install -d -m 0700 -o appuser -g appuser /app/data
USER appuser
EXPOSE 8000
CMD ["uvicorn", "causivern_api.main:app", "--app-dir", "apps/api", "--host", "0.0.0.0", "--port", "8000"]

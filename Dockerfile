FROM python:3.12-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml README.md ./
COPY src ./src

RUN uv sync --no-dev

ENV LEAD_DB_PATH=/app/data/leads.db
EXPOSE 8000

CMD ["uv", "run", "--no-sync", "lead-engine", "web", "--host", "0.0.0.0", "--port", "8000"]

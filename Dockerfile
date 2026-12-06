# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app

# ------------------------------------------------------------------ server
FROM base AS server
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --extra server --extra pg
COPY src ./src
RUN uv sync --locked --no-dev --extra server --extra pg
RUN useradd --create-home xt && mkdir -p /data && chown xt /data
USER xt
ENV XT_DATABASE_URL=sqlite:////data/xt.db \
    XT_ARTIFACT_DIR=/data/artifacts
EXPOSE 8000
CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000"]

# ------------------------------------------------------------------ ui
FROM base AS ui
COPY .streamlit ./.streamlit
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --extra ui
COPY src ./src
RUN uv sync --locked --no-dev --extra ui
RUN useradd --create-home xt
USER xt
EXPOSE 8501
CMD ["streamlit", "run", "src/ui/app.py", "--server.port=8501", "--server.address=0.0.0.0"]

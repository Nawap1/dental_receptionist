FROM ghcr.io/astral-sh/uv:0.11.3-python3.13-trixie-slim
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
WORKDIR /app/api
COPY api/pyproject.toml api/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY clinic.yaml /app/clinic.yaml
COPY demo /app/demo
COPY api ./
RUN useradd --system --uid 10001 clinicline && install -d -o clinicline -m 700 /app/.data
USER clinicline
# One process: services/clinic.py serializes bookings with an in-process lock.
CMD [".venv/bin/uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

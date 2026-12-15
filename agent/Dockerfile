FROM ghcr.io/astral-sh/uv:0.11.3-python3.13-trixie-slim
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 HF_HOME=/app/models
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/agent
COPY agent/pyproject.toml agent/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY clinic.yaml /app/clinic.yaml
COPY demo /app/demo
COPY agent ./
# Only real providers need the turn-detection model, so demo builds skip the download.
ARG DOWNLOAD_MODELS=0
RUN mkdir -p /app/models && if [ "$DOWNLOAD_MODELS" = "1" ]; then .venv/bin/python -m livekit.agents download-files; fi
RUN useradd --system --uid 10001 --create-home clinicline && install -d -o clinicline -m 700 /app/.data && chown -R clinicline /app/models
USER clinicline
CMD [".venv/bin/python", "worker.py", "start"]

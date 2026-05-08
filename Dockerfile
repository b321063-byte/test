# ── Stage 1: Download model ─────────────────────────────────────────────
FROM python:3.11-slim AS model-downloader

WORKDIR /app

RUN apt-get update && apt-get install -y gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY save_model.py .
RUN python save_model.py

# ── Stage 2: Lean runtime image ─────────────────────────────────────────
FROM python:3.11-slim AS runtime

WORKDIR /app

RUN apt-get update && apt-get install -y gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only app code + pre-downloaded model from stage 1
COPY app/ ./app/
COPY --from=model-downloader /app/app/open_source_models ./app/open_source_models

ENV HF_HOME=/app/app/open_source_models
ENV SENTENCE_TRANSFORMERS_HOME=/app/app/open_source_models
ENV TRANSFORMERS_OFFLINE=1
ENV HF_DATASETS_OFFLINE=1

EXPOSE 8000
CMD ["sh", "-c", "gunicorn app.main:app -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:${PORT:-8000} --timeout 900 --workers 2"]
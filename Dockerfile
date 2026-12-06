# Privacy Gateway: API + UI + detector in one image. Synthetic data only.
#
#   docker compose build gateway
#
# Stage 1 builds the React UI, stage 2 installs the locked Python dependencies (CPU-only PyTorch) and
# downloads the detector model once, stage 3 is the runtime: no compilers, no network needed, non-root.

# ---------------------------------------------------------------- 1. UI
FROM node:22-alpine AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/ ./
RUN npm run build

# ---------------------------------------------------------------- 2. Python deps + detector model
FROM python:3.11-slim-bookworm AS deps
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
# The detector model goes into the image at build time, so the running container needs no internet.
# Plain HTTPS downloads (the xet transfer dropped on long downloads), a longer timeout and three attempts:
# an interrupted download resumes from the partial file on the next attempt.
ENV HF_HOME=/opt/hf PATH=/opt/venv/bin:$PATH HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=120
ARG PII_MODEL_ID=urchade/gliner_multi_pii-v1
RUN for attempt in 1 2 3; do \
      python -c "from gliner import GLiNER; GLiNER.from_pretrained('${PII_MODEL_ID}')" && break; \
      echo "model download attempt $attempt failed, retrying in 10 s"; sleep 10; \
      [ "$attempt" = 3 ] && exit 1; \
    done \
 && find /opt/hf -name '*.lock' -delete

# ---------------------------------------------------------------- 3. runtime
FROM python:3.11-slim-bookworm AS runtime
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home /home/app app \
 && mkdir -p /data/vault /data/runtime /home/app && chown -R app:app /data /home/app
COPY --from=deps /opt/venv /opt/venv
COPY --from=deps /opt/hf /opt/hf
WORKDIR /app
COPY api/ api/
COPY pipeline/ pipeline/
COPY contracts/ contracts/
COPY idformats/ idformats/
COPY app/__init__.py app/__init__.py
COPY app/static/samples.json app/static/samples.json
COPY docs/results/ docs/results/
# MVP (/v2): its code, the browser extension offered for download, the starting word list and the samples
COPY mvp/ mvp/
COPY extension/ extension/
COPY configs/custom_terms.yaml configs/custom_terms.yaml
COPY app/static/mvp_samples.json app/static/mvp_samples.json
COPY data/mvp/sample_reviews.csv data/mvp/sample_reviews.csv
COPY --from=ui /ui/dist ui/dist

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/opt/hf \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    DETECTOR_MODE=pipeline \
    PROXY_MODE=pipeline \
    SYNTHETIC_ONLY=true \
    VAULT_PATH=/data/vault/vault.db \n    CUSTOM_TERMS_PATH=/data/runtime/custom_terms.yaml

USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]

# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    HF_HOME=/home/rootsignal/.cache/huggingface
WORKDIR /app

RUN groupadd --system rootsignal \
    && useradd --system --gid rootsignal --create-home rootsignal \
    && install -d -o rootsignal -g rootsignal /data

COPY requirements.txt requirements-ml.txt ./
# Install the CPU build before Sentence Transformers resolves its Torch dependency.
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch>=2.6,<3' \
    && python -m pip install --no-cache-dir -r requirements-ml.txt \
    && python -m pip check

COPY . ./
COPY --from=frontend-build /build/frontend/dist/ ./frontend/dist/
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/rootsignal-entrypoint
RUN sed -i 's/\r$//' /usr/local/bin/rootsignal-entrypoint
USER rootsignal
RUN python -m backend.app model
EXPOSE 8080
ENTRYPOINT ["/bin/sh", "/usr/local/bin/rootsignal-entrypoint"]
CMD ["serve"]

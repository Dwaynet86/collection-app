# Collection app: web app image. Built by GitHub Actions (.github/workflows/docker.yml) and published to ghcr.io.
FROM python:3.12-slim

# WITH_BGREMOVAL=0 builds a smaller image without the optional "Remove background" feature.
ARG WITH_BGREMOVAL=1
ARG BACKGROUND_MODEL=isnet-general-use

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    UPLOAD_DIR=/data/uploads HOST=0.0.0.0 PORT=8000 HOME=/tmp \
    U2NET_HOME=/opt/rembg NUMBA_CACHE_DIR=/tmp/numba-cache \
    BACKGROUND_MODEL=${BACKGROUND_MODEL}

# curl is for the health check; libgomp1 is needed by onnxruntime (background removal). Everything else ships as wheels.
RUN apt-get update && apt-get install -y --no-install-recommends curl libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-bgremoval.txt ./
RUN pip install -r requirements.txt \
    && if [ "$WITH_BGREMOVAL" = "1" ]; then pip install -r requirements-bgremoval.txt \
         && python -c "from rembg import new_session; new_session('${BACKGROUND_MODEL}')"; \
       else echo "BACKGROUND_REMOVAL=0" > /etc/collection-no-bg; fi \
    && mkdir -p /opt/rembg && chmod -R a+rX /opt/rembg

COPY . .
# chmod: git on Windows loses the executable bit. sed: and may add Windows line endings, which break a shell script.
RUN sed -i 's/\r$//' docker/entrypoint.sh && chmod +x docker/entrypoint.sh

# 568 is the "apps" user on TrueNAS SCALE, so files on a host path it owns are writable without extra setup.
RUN groupadd -g 568 apps && useradd -u 568 -g apps -M -s /usr/sbin/nologin apps \
    && mkdir -p /data/uploads && chown -R apps:apps /data
USER 568:568

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1
ENTRYPOINT ["docker/entrypoint.sh"]

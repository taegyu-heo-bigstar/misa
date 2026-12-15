FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv python3-gi python3-gst-1.0 gir1.2-gst-plugins-base-1.0 \
    gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav \
    gstreamer1.0-rtsp libgl1 libglib2.0-0t64 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv --system-site-packages /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch" "torchvision" \
    && pip install '.[vision,api,eyes]'
COPY configs ./configs
RUN useradd --create-home --uid 10001 misa && mkdir -p /app/output /app/models \
    && chown -R misa:misa /app
USER misa
ENTRYPOINT ["misa"]
CMD ["run", "-c", "configs/default.yaml"]

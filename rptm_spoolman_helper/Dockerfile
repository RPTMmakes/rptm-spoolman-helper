FROM ghcr.io/home-assistant/base:latest

ARG BUILD_VERSION
ARG BUILD_ARCH=amd64

LABEL \
  io.hass.name="RPTM Spoolman Helper" \
  io.hass.description="Spoolman companion for filament, spool, refill and sync workflows" \
  io.hass.type="app" \
  io.hass.version="${BUILD_VERSION}" \
  io.hass.arch="${BUILD_ARCH}"

ENV \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONUNBUFFERED=1 \
  RPTM_PORT=8765 \
  RPTM_DATA_DIR=/data

RUN apk add --no-cache python3 py3-pip \
  && python3 -m venv /opt/rptm-venv

COPY requirements.txt /tmp/requirements.txt
RUN /opt/rptm-venv/bin/pip install --no-cache-dir --upgrade pip \
  && /opt/rptm-venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt \
  && rm -f /tmp/requirements.txt

WORKDIR /opt/rptm
COPY config.yaml ./config.yaml
COPY app ./app
COPY run.sh /run.sh
RUN test -n "${BUILD_VERSION}" \
  && test "${BUILD_VERSION}" = "$(/opt/rptm-venv/bin/python -c 'from app.core.version import VERSION; print(VERSION)')" \
  && chmod a+x /run.sh

EXPOSE 8765
CMD ["/run.sh"]

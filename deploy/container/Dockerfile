FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    BILIBOT_HOST=0.0.0.0 \
    PORT=8765

WORKDIR /app

# ffmpeg is an external runtime dependency used for live audio/video streams.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY . .
RUN mkdir -p data logs .bilibot-panel \
    && chmod 700 .bilibot-panel

EXPOSE 8765
VOLUME ["/app/data", "/app/logs", "/app/.bilibot-panel"]

CMD ["python", "container_entrypoint.py"]

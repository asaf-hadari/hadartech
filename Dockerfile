# Meeting Scribe – web app + Google Meet bots + Whisper transcription in one image.
# For GPU transcription build FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04 (plus python3.11)
# and run with --gpus all; set WHISPER_DEVICE=cuda WHISPER_COMPUTE_TYPE=float16.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb pulseaudio pulseaudio-utils ffmpeg fonts-noto-core fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium

COPY meeting_scribe ./meeting_scribe
COPY docker-entrypoint.sh /usr/local/bin/
ENV DATABASE_PATH=/data/meeting_scribe.db \
    RECORDINGS_DIR=/data/recordings \
    HF_HOME=/data/models
VOLUME /data
EXPOSE 8000
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "meeting_scribe.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

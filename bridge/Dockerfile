FROM python:3.11-slim

# libopus0: required by opuslib for real Opus encode/decode
# ffmpeg:   decodes edge-tts MP3 output to 16 kHz PCM
RUN apt-get update \
 && apt-get install -y --no-install-recommends libopus0 ffmpeg \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY asurada_bridge/ asurada_bridge/

# 8765 = device WebSocket, 8766 = HTTP /notify
EXPOSE 8765 8766

# Whisper model cache (mount a volume here to avoid re-downloading)
ENV HF_HOME=/cache/huggingface
VOLUME ["/cache"]

CMD ["python", "app.py"]

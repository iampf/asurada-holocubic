FROM python:3.11-slim

# libopus0: required by opuslib for real Opus encode/decode
# ffmpeg:   decodes TTS output (Edge MP3 / luroufan 24 kHz WAV) to
#           16 kHz PCM
RUN apt-get update \
 && apt-get install -y --no-install-recommends libopus0 ffmpeg \
 && rm -rf /var/lib/apt/lists/*

# Node runtime for the luroufan-tts WASM sidecar (default TTS voice).
# Only the binary is copied; assets are ~9 MiB fetched below.
COPY --from=node:22-bookworm-slim /usr/local/bin/node /usr/local/bin/node

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY asurada_bridge/ asurada_bridge/
COPY luroufan/ luroufan/
# Pinned luroufan-tts v4.5 boy-voice assets (sha256-verified, ~9 MiB;
# Apache-2.0, see luroufan/LICENSE and luroufan/NOTICE)
RUN python luroufan/fetch_assets.py /app/luroufan

# 8765 = device WebSocket, 8766 = HTTP /notify
EXPOSE 8765 8766

# Whisper model cache (mount a volume here to avoid re-downloading)
ENV HF_HOME=/cache/huggingface
VOLUME ["/cache"]

CMD ["python", "app.py"]

"""Speech-to-text backends. Input is 16 kHz mono s16le PCM bytes."""
from __future__ import annotations

import asyncio
import logging

from .config import Config

log = logging.getLogger(__name__)


class MockSTT:
    """Returns queued texts (for tests) or a fixed string."""

    def __init__(self, texts: list[str] | None = None, default: str = "測試") -> None:
        self._texts = list(texts or [])
        self._default = default

    async def transcribe(self, pcm: bytes) -> str:
        if self._texts:
            return self._texts.pop(0)
        return self._default


class WhisperSTT:
    """Local faster-whisper. Model is loaded lazily on first use."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._model = None
        self._lock = asyncio.Lock()

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel  # heavy, lazy

            log.info("loading faster-whisper model=%s device=%s compute=%s",
                     self.cfg.whisper_model, self.cfg.whisper_device,
                     self.cfg.whisper_compute_type)
            self._model = WhisperModel(
                self.cfg.whisper_model,
                device=self.cfg.whisper_device,
                compute_type=self.cfg.whisper_compute_type,
            )
        return self._model

    def _transcribe_sync(self, pcm: bytes) -> str:
        import numpy as np

        model = self._load()
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _info = model.transcribe(
            audio,
            language=self.cfg.whisper_language or None,
            vad_filter=True,
        )
        return "".join(seg.text for seg in segments).strip()

    async def transcribe(self, pcm: bytes) -> str:
        async with self._lock:  # one transcription at a time on NAS CPU
            return await asyncio.to_thread(self._transcribe_sync, pcm)


def make_stt(cfg: Config):
    if cfg.stt_backend == "mock":
        return MockSTT(default=cfg.mock_stt_text)
    return WhisperSTT(cfg)

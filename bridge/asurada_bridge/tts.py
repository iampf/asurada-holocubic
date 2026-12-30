"""Text-to-speech backends. Output is 16 kHz mono s16le PCM bytes."""
from __future__ import annotations

import asyncio
import logging
import math
import struct

from .audio import SAMPLE_RATE
from .config import Config

log = logging.getLogger(__name__)


class MockTTS:
    """Generates a quiet sine tone; duration scales with text length."""

    async def synthesize(self, text: str) -> bytes:
        seconds = max(0.3, min(3.0, len(text) * 0.08))
        n = int(SAMPLE_RATE * seconds)
        frames = b"".join(
            struct.pack("<h", int(3000 * math.sin(2 * math.pi * 440 * i / SAMPLE_RATE)))
            for i in range(n)
        )
        return frames


class EdgeTTS:
    """Microsoft Edge TTS via edge-tts; MP3 output decoded with ffmpeg."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg

    async def synthesize(self, text: str) -> bytes:
        import edge_tts  # lazy

        communicate = edge_tts.Communicate(text, self.cfg.tts_voice)
        mp3 = bytearray()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                mp3.extend(chunk["data"])
        if not mp3:
            raise RuntimeError("edge-tts returned no audio")
        return await self._decode_mp3(bytes(mp3))

    @staticmethod
    async def _decode_mp3(mp3: bytes) -> bytes:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-i", "pipe:0",
            "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate(mp3)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg decode failed: {err.decode(errors='replace')[:200]}")
        return out


def make_tts(cfg: Config):
    if cfg.tts_backend == "mock":
        return MockTTS()
    return EdgeTTS(cfg)

"""Opus codec wrapper with graceful degradation.

Audio format everywhere: 16 kHz, mono, signed 16-bit little-endian PCM.
Opus frames are 60 ms => 960 samples => 1920 bytes of PCM per frame.

If opuslib / libopus is unavailable the codec falls back to passing raw PCM
chunks through as "frames". That keeps the bridge runnable for development
and tests, but a real HoloCubic expects real Opus, so production (Docker)
must install libopus0. See README.
"""
from __future__ import annotations

import logging
import math
import struct

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHANNELS = 1
FRAME_MS = 60
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000          # 960
FRAME_PCM_BYTES = FRAME_SAMPLES * 2                     # s16le mono

try:
    import opuslib  # type: ignore

    _HAS_OPUSLIB = True
except Exception:  # pragma: no cover - depends on environment
    opuslib = None  # type: ignore
    _HAS_OPUSLIB = False


class OpusCodec:
    """One encoder + one decoder. Not thread-safe; use one per session."""

    def __init__(self) -> None:
        self.available = False
        self._enc = None
        self._dec = None
        if _HAS_OPUSLIB:
            try:
                self._enc = opuslib.Encoder(SAMPLE_RATE, CHANNELS, opuslib.APPLICATION_VOIP)
                self._dec = opuslib.Decoder(SAMPLE_RATE, CHANNELS)
                self.available = True
            except Exception as exc:  # libopus missing etc.
                log.warning("opuslib present but codec init failed (%s); "
                            "falling back to raw PCM passthrough", exc)
        if not self.available:
            log.warning("Opus unavailable; using raw PCM passthrough "
                        "(install libopus0 + opuslib for real device use)")

    def decode_frame(self, frame: bytes) -> bytes:
        """One Opus packet -> PCM bytes (1920 bytes for 60 ms)."""
        if not self.available:
            return frame
        try:
            return self._dec.decode(frame, FRAME_SAMPLES)
        except Exception as exc:
            log.warning("opus decode failed: %s", exc)
            return b"\x00" * FRAME_PCM_BYTES

    def encode_pcm(self, pcm: bytes) -> list[bytes]:
        """PCM bytes -> list of Opus packets (60 ms each, last one padded)."""
        frames: list[bytes] = []
        for off in range(0, len(pcm), FRAME_PCM_BYTES):
            chunk = pcm[off:off + FRAME_PCM_BYTES]
            if len(chunk) < FRAME_PCM_BYTES:
                chunk = chunk + b"\x00" * (FRAME_PCM_BYTES - len(chunk))
            if self.available:
                frames.append(self._enc.encode(chunk, FRAME_SAMPLES))
            else:
                frames.append(chunk)
        return frames


def pcm_rms(pcm: bytes) -> float:
    """Root-mean-square level of s16le PCM (0..32767)."""
    n = len(pcm) // 2
    if n == 0:
        return 0.0
    samples = struct.unpack("<%dh" % n, pcm[: n * 2])
    return math.sqrt(sum(s * s for s in samples) / n)


def pcm_duration_s(pcm: bytes) -> float:
    return len(pcm) / (SAMPLE_RATE * 2 * CHANNELS)

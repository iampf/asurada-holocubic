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


# Community Taiwanese-Mandarin Piper voice (female base; pitch-shifted
# down by voicefx to a deep male register). Official Piper voices only
# ship zh_CN, which sounds textbook-Mandarin ("字正腔圓").
TW_PIPER_VOICE = "yt-chinese_female"
TW_PIPER_BASE = ("https://huggingface.co/colafly/piper_zh_tw/"
                 "resolve/main/")


class PiperTTS:
    """Local Piper TTS; voice model auto-downloads to /cache.

    Default voice is cfg.piper_voice (zh_CN-chaowen-medium, Mandarin
    male). Pass voice/base to use another model, e.g. the Taiwanese
    TW_PIPER_VOICE above.
    """

    @property
    def VOICE(self) -> str:
        return self._voice_name

    @property
    def BASE(self) -> str:
        if self._base:
            return self._base
        # zh_CN-chaowen-medium -> zh/zh_CN/chaowen/medium/
        locale, name, quality = self.VOICE.split("-", 2)
        lang = locale.split("_")[0]
        return ("https://huggingface.co/rhasspy/piper-voices/resolve/main/"
                f"{lang}/{locale}/{name}/{quality}/")

    def __init__(self, cfg: Config, voice: str | None = None,
                 base: str | None = None) -> None:
        self.cfg = cfg
        self._voice_name = voice or cfg.piper_voice
        self._base = base
        self._voice = None

    def _load(self):
        if self._voice is not None:
            return self._voice
        import os, urllib.request
        from piper import PiperVoice
        cache = os.environ.get("PIPER_CACHE", "/cache/piper")
        os.makedirs(cache, exist_ok=True)
        model = os.path.join(cache, self.VOICE + ".onnx")
        for suffix in (".onnx", ".onnx.json"):
            dest = os.path.join(cache, self.VOICE + suffix)
            if not os.path.exists(dest):
                log.info("downloading piper voice %s", dest)
                urllib.request.urlretrieve(self.BASE + self.VOICE + suffix, dest)
        self._voice = PiperVoice.load(model, download_dir=cache)
        return self._voice

    def _synth_sync(self, text: str) -> tuple[bytes, int]:
        voice = self._load()
        chunks = list(voice.synthesize(text))
        pcm = b"".join(c.audio_int16_bytes for c in chunks)
        rate = chunks[0].sample_rate if chunks else 22050
        return pcm, rate

    async def synthesize(self, text: str) -> bytes:
        pcm, rate = await asyncio.to_thread(self._synth_sync, text)
        if rate == SAMPLE_RATE:
            return pcm
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1",
            "-i", "pipe:0", "-ac", "1", "-ar", str(SAMPLE_RATE),
            "-f", "s16le", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        out, err = await proc.communicate(pcm)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg resample failed: {err.decode(errors='replace')[:200]}")
        return out


class LuroufanTTS:
    """luroufan-tts boy voice via a persistent Node WASM sidecar.

    Taiwan-accent, naturally deep male (F0 ~104 Hz), ~9 MiB of assets
    baked into the image at build time (bridge/luroufan/). Output WAV
    is 24 kHz; resampled to 16 kHz with ffmpeg like the other engines.
    The sidecar is spawned lazily and restarted once on failure.
    """

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    async def _start(self) -> asyncio.subprocess.Process:
        import json as _json
        import os
        script = os.path.join(self.cfg.luroufan_dir, "synth.mjs")
        proc = await asyncio.create_subprocess_exec(
            self.cfg.luroufan_node, script,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=32 * 1024 * 1024)  # base64 WAV lines exceed 64 KiB
        line = await asyncio.wait_for(proc.stdout.readline(), timeout=30)
        if not line or not _json.loads(line).get("ready"):
            err = b""
            if proc.stderr:
                try:
                    err = await asyncio.wait_for(proc.stderr.read(500), 1)
                except Exception:
                    pass
            proc.kill()
            raise RuntimeError(
                f"luroufan sidecar failed to start: {err!r}")
        log.info("luroufan sidecar ready")
        return proc

    async def _synth_wav(self, text: str) -> bytes:
        import base64
        import json as _json
        async with self._lock:
            for attempt in (1, 2):
                try:
                    if self._proc is None or self._proc.returncode is not None:
                        self._proc = await self._start()
                    self._proc.stdin.write(
                        (_json.dumps({"text": text}) + "\n").encode())
                    await self._proc.stdin.drain()
                    line = await self._proc.stdout.readline()
                    if not line:
                        raise RuntimeError("luroufan sidecar closed stdout")
                    resp = _json.loads(line)
                    if resp.get("error"):
                        raise RuntimeError(f"luroufan: {resp['error']}")
                    return base64.b64decode(resp["wav_b64"])
                except Exception:
                    if self._proc is not None:
                        try:
                            self._proc.kill()
                        except Exception:
                            pass
                        self._proc = None
                    if attempt == 2:
                        raise
            raise RuntimeError("unreachable")

    async def synthesize(self, text: str) -> bytes:
        wav = await self._synth_wav(text)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-i", "pipe:0",
            "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        out, err = await proc.communicate(wav)
        if proc.returncode != 0 or not out:
            raise RuntimeError(
                f"ffmpeg resample failed: {err.decode(errors='replace')[:200]}")
        return out


class ChainTTS:
    """TTS engine chain selected by TTS_BACKEND, voicefx applied after.

    luroufan (default): local Taiwan-accent deep male (luroufan-tts
        boy voice), then Taiwanese Piper, then zh_CN Piper. No cloud
        unless TTS_EDGE_FALLBACK=true.
    piper-tw: local Taiwanese-accent Piper, then local zh_CN Piper.
    piper: local zh_CN Piper only (+ optional Edge fallback).
    edge: Microsoft cloud zh-TW male first (text leaves the LAN),
        local zh_CN Piper as fallback.
    Auto pitch depends on the engine that actually spoke: luroufan is
    already deep (0); the TW Piper base voice is female (~-4
    semitones to reach a younger male register); chaowen/Edge are
    already male (~-1.5). Robot/echo/speed voicefx apply to all.
    """

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        luroufan = LuroufanTTS(cfg)
        tw = PiperTTS(cfg, voice=TW_PIPER_VOICE, base=TW_PIPER_BASE)
        cn = PiperTTS(cfg)
        edge = EdgeTTS(cfg)
        # (name, engine, auto pitch semitones, timeout s)
        if cfg.tts_backend == "edge":
            self.engines = [("edge", edge, -1.5, 10),
                            ("piper", cn, -1.5, 30)]
        elif cfg.tts_backend == "piper":
            self.engines = [("piper", cn, -1.5, 30)]
        elif cfg.tts_backend == "piper-tw":
            self.engines = [("piper-tw", tw, -4.0, 30),
                            ("piper", cn, -1.5, 30)]
        else:  # luroufan and anything unknown
            self.engines = [("luroufan", luroufan, 0.0, 15),
                            ("piper-tw", tw, -4.0, 30),
                            ("piper", cn, -1.5, 30)]
        if cfg.tts_backend != "edge" and cfg.tts_edge_fallback:
            self.engines.append(("edge", edge, -1.5, 10))
        # Kept for tests/back-compat.
        self.piper = cn
        self.edge = edge

    async def synthesize(self, text: str) -> bytes:
        last_exc: Exception | None = None
        for name, engine, auto_pitch, timeout in self.engines:
            try:
                pcm = await asyncio.wait_for(
                    engine.synthesize(text), timeout=timeout)
            except Exception as exc:
                log.warning("tts %s failed (%s); trying next", name, exc)
                last_exc = exc
                continue
            pitch = (self.cfg.tts_pitch_semitones
                     if self.cfg.tts_pitch_semitones is not None
                     else auto_pitch)
            if (pitch or self.cfg.tts_robot
                    or self.cfg.tts_speed != 1.0 or self.cfg.tts_echo):
                from .voicefx import apply_voice_fx
                pcm = await asyncio.to_thread(
                    apply_voice_fx, pcm, SAMPLE_RATE,
                    pitch, self.cfg.tts_robot,
                    self.cfg.tts_speed, self.cfg.tts_echo)
            return pcm
        raise RuntimeError(f"all tts engines failed: {last_exc}")


def make_tts(cfg: Config):
    if cfg.tts_backend == "mock":
        return MockTTS()
    return ChainTTS(cfg)

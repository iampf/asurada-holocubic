"""Environment-driven configuration. All secrets come from env vars only."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_LUROUFAN_DIR = str(Path(__file__).resolve().parents[1] / "luroufan")


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _get_bool(name: str, default: bool) -> bool:
    raw = _get(name).lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass
class Config:
    ws_host: str = "0.0.0.0"
    ws_port: int = 8765
    notify_port: int = 8766
    device_token: str = ""          # optional shared token the device must present
    notify_token: str = ""

    hermes_base_url: str = "http://hermes-agent:8642"
    hermes_api_key: str = ""
    hermes_timeout_s: float = 180.0

    stt_backend: str = "whisper"    # whisper | mock
    whisper_model: str = "base"
    whisper_language: str = "zh"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    mock_stt_text: str = "阿斯拉，測試一下"

    # luroufan = local Taiwan-accent deep male (default, no cloud)
    # piper-tw = local Taiwanese-accent Piper; piper = local zh_CN
    # chaowen male; edge = MS cloud zh-TW male
    tts_backend: str = "luroufan"
    luroufan_dir: str = _DEFAULT_LUROUFAN_DIR
    luroufan_node: str = "node"
    tts_voice: str = "zh-TW-YunJheNeural"   # Edge voice (cloud)
    tts_edge_fallback: bool = False  # allow cloud Edge if local TTS fails
    piper_voice: str = "zh_CN-chaowen-medium"  # local Piper voice (male)
    # None = auto per engine (luroufan deep male 0; piper-tw female
    # base -4; chaowen/Edge male -1.5). Set TTS_PITCH_SEMITONES to force.
    tts_pitch_semitones: float | None = None
    tts_robot: float = 0.35             # mechanical colour 0..1; 0 = off
    tts_speed: float = 0.95             # <1 slower/measured; 1 = original
    tts_echo: float = 0.25              # cockpit resonance 0..1; 0 = off

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    persona_path: str = ""          # default: ../hermes/persona.md relative to bridge/
    approval_timeout_s: float = 10.0
    listen_timeout_s: float = 5.0   # no speech after wake -> back to standby
    follow_up_listen: bool = False  # reopen mic after a reply (default: standby)
    silence_stop_s: float = 1.2     # auto end-of-utterance after this much silence
    silence_rms_threshold: int = 180
    max_listen_s: float = 60.0
    timezone: str = "Asia/Taipei"
    quiet_start_hour: int = 23
    quiet_end_hour: int = 8

    @classmethod
    def from_env(cls) -> "Config":
        c = cls()
        c.ws_host = _get("BRIDGE_HOST", c.ws_host)
        c.ws_port = int(_get("BRIDGE_PORT", str(c.ws_port)))
        c.notify_port = int(_get("NOTIFY_PORT", str(c.notify_port)))
        c.device_token = _get("DEVICE_TOKEN")
        c.notify_token = _get("NOTIFY_TOKEN")
        c.hermes_base_url = _get("HERMES_BASE_URL", c.hermes_base_url).rstrip("/")
        c.hermes_api_key = _get("HERMES_API_KEY")
        c.hermes_timeout_s = float(_get("HERMES_TIMEOUT_S", str(c.hermes_timeout_s)))
        c.stt_backend = _get("STT_BACKEND", c.stt_backend).lower()
        c.whisper_model = _get("WHISPER_MODEL", c.whisper_model)
        c.whisper_language = _get("WHISPER_LANGUAGE", c.whisper_language)
        c.whisper_device = _get("WHISPER_DEVICE", c.whisper_device)
        c.whisper_compute_type = _get("WHISPER_COMPUTE_TYPE", c.whisper_compute_type)
        c.mock_stt_text = _get("MOCK_STT_TEXT", c.mock_stt_text)
        c.tts_backend = _get("TTS_BACKEND", c.tts_backend).lower()
        c.luroufan_dir = _get("LUROUFAN_DIR", c.luroufan_dir)
        c.luroufan_node = _get("LUROUFAN_NODE", c.luroufan_node)
        c.tts_voice = _get("TTS_VOICE", c.tts_voice)
        c.tts_edge_fallback = _get_bool(
            "TTS_EDGE_FALLBACK", c.tts_edge_fallback)
        c.piper_voice = _get("PIPER_VOICE", c.piper_voice)
        _pitch = _get("TTS_PITCH_SEMITONES")
        c.tts_pitch_semitones = float(_pitch) if _pitch else None
        c.tts_robot = float(_get("TTS_ROBOT", str(c.tts_robot)))
        c.tts_speed = float(_get("TTS_SPEED", str(c.tts_speed)))
        c.tts_echo = float(_get("TTS_ECHO", str(c.tts_echo)))
        c.telegram_bot_token = _get("TELEGRAM_BOT_TOKEN")
        # Reuse Hermes' .env: private-chat id equals the allowed user id.
        c.telegram_chat_id = _get("TELEGRAM_CHAT_ID") or _get(
            "TELEGRAM_ALLOWED_USERS").split(",")[0].strip()
        c.persona_path = _get("PERSONA_PATH")
        c.approval_timeout_s = float(_get("APPROVAL_TIMEOUT_S", str(c.approval_timeout_s)))
        c.listen_timeout_s = float(_get("LISTEN_TIMEOUT_S", str(c.listen_timeout_s)))
        c.follow_up_listen = _get_bool("FOLLOW_UP_LISTEN", c.follow_up_listen)
        c.silence_stop_s = float(_get("SILENCE_STOP_S", str(c.silence_stop_s)))
        c.timezone = _get("BRIDGE_TIMEZONE", c.timezone)
        return c

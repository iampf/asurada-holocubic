"""One HoloCubic device connection speaking the XiaoZhi WebSocket protocol.

Protocol subset implemented (server side):
  device -> {"type":"hello", ...}                 server -> hello + audio_params
  device -> {"type":"listen","state":"start"}     then binary Opus frames
  device -> {"type":"listen","state":"stop"}      (or server-side silence stop)
  server -> {"type":"stt","text": ...}
  server -> {"type":"tts","state":"start"} / sentence_start / binary Opus / tts stop
  device -> {"type":"abort"}                      cancel current speech/processing

Audio is never written to disk; only recognised text is logged.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

from .audio import FRAME_MS, OpusCodec, pcm_duration_s, pcm_rms
from .config import Config
from .persona import daily_session_id, parse_approval, split_summary_full
from .reminders import ReminderService, parse_reminder
from .telegram import send_telegram

log = logging.getLogger(__name__)


class DeviceSession:
    def __init__(self, ws, cfg: Config, stt, tts, hermes, persona: str,
                 reminders: ReminderService | None = None) -> None:
        self.ws = ws
        self.cfg = cfg
        self.stt = stt
        self.tts = tts
        self.hermes = hermes
        self.persona = persona
        # Server injects a shared service (survives reconnects); the local
        # fallback just speaks on this session.
        self.reminders = reminders or ReminderService(self._deliver_reminder)
        self.codec = OpusCodec()
        self.session_id = uuid.uuid4().hex
        self.listening = False
        # Only a wake-triggered window may capture audio. The official app
        # re-enters LISTENING by itself after every TTS (tts_stop handler)
        # and streams ambient sound; unsolicited listen starts in standby
        # are suppressed so they never reach STT/Hermes.
        self._listen_armed = False
        self._pcm = bytearray()
        self._heard_speech = False
        self._silence_s = 0.0
        self._listen_frames = 0
        self._speech_frames = 0
        self._peak_rms = 0.0
        self._process_task: asyncio.Task | None = None
        self._pending_approval: asyncio.Future[bool] | None = None
        self._ack_task: asyncio.Task | None = None
        self._listen_started = 0.0
        self._send_lock = asyncio.Lock()
        self.closed = False

    # -- sending ----------------------------------------------------------
    async def _send_json(self, obj: dict) -> None:
        async with self._send_lock:
            await self.ws.send(json.dumps(obj, ensure_ascii=False))

    async def _send_bytes(self, data: bytes) -> None:
        async with self._send_lock:
            await self.ws.send(data)

    async def speak(self, text: str) -> None:
        """Synthesise and stream one utterance to the device."""
        text = (text or "").strip()
        if not text:
            return
        log.info("speaking: %s", text)
        pcm = await self.tts.synthesize(text)
        await self._send_json({"type": "tts", "state": "start",
                               "session_id": self.session_id})
        await self._send_json({"type": "tts", "state": "sentence_start",
                               "text": text, "session_id": self.session_id})
        for frame in self.codec.encode_pcm(pcm):
            await self._send_bytes(frame)
            # Pace roughly in real time so the device jitter buffer stays sane.
            await asyncio.sleep(FRAME_MS / 1000 * 0.9)
        await self._send_json({"type": "tts", "state": "stop",
                               "session_id": self.session_id})

    # -- receiving --------------------------------------------------------
    async def handle_message(self, message) -> None:
        if isinstance(message, (bytes, bytearray)):
            await self._on_audio_frame(bytes(message))
            return
        try:
            obj = json.loads(message)
        except (json.JSONDecodeError, TypeError):
            log.warning("non-JSON text frame ignored: %r", str(message)[:120])
            return
        mtype = obj.get("type")
        if mtype == "hello":
            await self._on_hello(obj)
        elif mtype == "listen":
            await self._on_listen(obj)
        elif mtype == "abort":
            log.info("device abort")
            if self._process_task and not self._process_task.done():
                self._process_task.cancel()
        else:
            log.info("unhandled device message type=%s", mtype)

    async def _reopen_listen(self) -> None:
        """Ask device to reopen mic (follow-up window / after wake ack)."""
        self._pcm = bytearray(); self._heard_speech = False
        self._silence_s = 0.0; self._speech_frames = 0; self._peak_rms = 0.0
        # Shorter grace after ack: user is cued and about to speak.
        self._listen_frames = int(1.5 * 1000 / FRAME_MS)
        self.listening = True
        self._listen_armed = True
        self._listen_started = time.monotonic()
        await self._send_json({"type": "listen", "state": "start",
                               "mode": "auto", "session_id": self.session_id})
        log.info("listen reopened (awaiting speech)")

    async def _deliver_reminder(self, text: str) -> int:
        await self.speak(text)
        return 200

    async def _return_to_standby(self) -> None:
        """Stop listening; wait for the next wake word. Silent by design."""
        self.listening = False
        self._listen_armed = False
        self._pcm = bytearray()
        await self._send_json({"type": "listen", "state": "stop",
                               "session_id": self.session_id})
        log.info("back to standby (awaiting wake word)")

    async def _after_reply(self) -> None:
        if self.cfg.follow_up_listen:
            await self._reopen_listen()
        else:
            await self._return_to_standby()

    async def _wake_ack(self) -> None:
        try:
            await self.speak("收到，請指示。")
        except Exception as exc:
            log.warning("wake ack failed: %s", exc)
        # Wake already happened: open the command window even if the
        # ack TTS failed.
        await self._reopen_listen()

    async def _on_hello(self, obj: dict) -> None:
        log.info("hello from device: %s", {k: obj.get(k) for k in ("version", "transport")})
        await self._send_json({
            "type": "hello",
            "transport": "websocket",
            "session_id": self.session_id,
            "audio_params": {
                "format": "opus",
                "sample_rate": 16000,
                "channels": 1,
                "frame_duration": FRAME_MS,
            },
        })

    async def _on_listen(self, obj: dict) -> None:
        state = obj.get("state")
        if state == "start":
            if self._ack_task and not self._ack_task.done():
                log.info("listen start deferred until wake ack finishes")
                return
            if not self._listen_armed and obj.get("mode") != "manual":
                # Standby: the app auto-listens after TTS on its own.
                # Suppress it -- no capture, no STT, no Hermes, no reply.
                # (Manual = user pressed to talk; always honoured.)
                log.info("unsolicited listen start suppressed (standby)")
                self.listening = False
                self._pcm = bytearray()
                await self._send_json({"type": "listen", "state": "stop",
                                       "session_id": self.session_id})
                return
            self._listen_armed = True
            self.listening = True
            self._listen_started = time.monotonic()
            self._pcm = bytearray()
            self._heard_speech = False
            self._silence_s = 0.0
            self._listen_frames = 0
            self._speech_frames = 0
            self._peak_rms = 0.0
            log.info("listen start (mode=%s)", obj.get("mode"))
        elif state == "stop":
            if self.listening:
                self.listening = False
                self._finish_utterance()
        elif state == "detect":
            # Wake-word detection notice from device; nothing to do but log.
            log.info("wake word detected: %s", obj.get("text"))
            if not (self._ack_task and not self._ack_task.done()):
                self.listening = False
                self._ack_task = asyncio.create_task(self._wake_ack())
        else:
            log.info("listen state=%s", state)

    async def _on_audio_frame(self, frame: bytes) -> None:
        if not self.listening:
            return
        pcm = self.codec.decode_frame(frame)
        self._pcm.extend(pcm)
        rms = pcm_rms(pcm)
        self._listen_frames += 1
        self._peak_rms = max(self._peak_rms, rms)
        # Grace period: the wake-word tail / room noise right after wake
        # must not arm the silence stop before the user starts speaking.
        in_grace = self._listen_frames * FRAME_MS / 1000 < 0.8
        if rms >= self.cfg.silence_rms_threshold and not in_grace:
            self._speech_frames += 1
            if self._speech_frames * FRAME_MS / 1000 >= 0.18:
                self._heard_speech = True
            self._silence_s = 0.0
        elif self._heard_speech:
            self._silence_s += FRAME_MS / 1000
            if self._silence_s >= self.cfg.silence_stop_s:
                log.info("silence stop after %.1fs (peak rms %.0f)", self._silence_s, self._peak_rms)
                self.listening = False
                self._finish_utterance()
                return
        # No speech within the listen window -> silently back to standby.
        if not self._heard_speech and self._listen_started and \
                time.monotonic() - self._listen_started >= self.cfg.listen_timeout_s:
            log.info("no speech for %.0fs (frames=%d peak_rms=%.0f); returning to standby",
                     self.cfg.listen_timeout_s, self._listen_frames, self._peak_rms)
            await self._return_to_standby()
            return
        if pcm_duration_s(bytes(self._pcm)) >= self.cfg.max_listen_s:
            log.info("max listen duration reached; stopping")
            self.listening = False
            self._finish_utterance()

    def _finish_utterance(self) -> None:
        # Window consumed: further device auto-listen is unsolicited
        # unless we explicitly reopen (follow-up / approval / next wake).
        self._listen_armed = False
        pcm = bytes(self._pcm)
        self._pcm = bytearray()
        if len(pcm) < 1600:  # < 50 ms, ignore clicks
            log.info("utterance too short (%d bytes); ignored", len(pcm))
            return
        if self._process_task and not self._process_task.done() \
                and self._pending_approval is None:
            log.info("previous utterance still processing; queueing is not supported, "
                     "replacing task")
            self._process_task.cancel()
        task = asyncio.create_task(self._process_utterance(pcm))
        # Approval replies run as their own task so they don't cancel the
        # Hermes task that is waiting for the answer.
        if self._pending_approval is None:
            self._process_task = task

    # -- pipeline ---------------------------------------------------------
    async def _process_utterance(self, pcm: bytes) -> None:
        t0 = time.monotonic()
        try:
            text = (await self.stt.transcribe(pcm)).strip()
            log.info("STT took %.1fs", time.monotonic() - t0)
        except Exception as exc:
            log.exception("STT failed: %s", exc)
            await self.speak("抱歉，我沒聽清楚，再說一次好嗎？")
            await self._return_to_standby()
            return
        log.info("STT: %s", text)
        if not text:
            # Silence / noise only: never nag, just go back to standby.
            log.info("empty STT; silently returning to standby")
            await self._return_to_standby()
            return
        await self._send_json({"type": "stt", "text": text,
                               "session_id": self.session_id})

        # If Hermes is waiting for a spoken approval, this utterance is it.
        if self._pending_approval is not None and not self._pending_approval.done():
            decision = parse_approval(text)
            log.info("approval reply %r -> %s", text, decision)
            self._pending_approval.set_result(bool(decision))
            return

        # Simple relative-time reminders are scheduled by the bridge itself;
        # Hermes has no channel back into /notify, so delegating loses them.
        reminder = parse_reminder(text)
        if reminder is not None:
            self.reminders.schedule(reminder)
            await self.speak(reminder.confirmation())
            await self._after_reply()
            return

        t1 = time.monotonic()
        try:
            reply = await self.hermes.ask(
                text,
                instructions=self.persona,
                session_id=daily_session_id(tz=self.cfg.timezone),
                approval_callback=self._ask_approval,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("Hermes call failed: %s", exc)
            await self.speak("後端連不上，稍後再試。")
            await self._return_to_standby()
            return

        log.info("Hermes took %.1fs", time.monotonic() - t1)
        spoken, full = split_summary_full(reply)
        log.info("reply spoken=%r full=%s", spoken, "yes" if full else "no")
        if full:
            await send_telegram(self.cfg, full)
            spoken = spoken + "，全文已傳到 Telegram。"
        await self.speak(spoken)
        await self._after_reply()

    async def _ask_approval(self, description: str) -> bool:
        """Ask by voice and wait for the next utterance. Timeout = deny."""
        await self.speak(f"要執行「{description}」，允許嗎？")
        # Arm a fresh window for the spoken answer (standby suppression
        # would otherwise drop it).
        await self._reopen_listen()
        loop = asyncio.get_running_loop()
        self._pending_approval = loop.create_future()
        try:
            return await asyncio.wait_for(self._pending_approval,
                                          timeout=self.cfg.approval_timeout_s)
        except asyncio.TimeoutError:
            log.info("approval timed out after %.0fs; denying",
                     self.cfg.approval_timeout_s)
            await self._return_to_standby()
            return False
        finally:
            self._pending_approval = None

    async def run(self) -> None:
        try:
            async for message in self.ws:
                await self.handle_message(message)
        finally:
            self.closed = True
            if self._process_task and not self._process_task.done():
                self._process_task.cancel()
            log.info("device session closed")

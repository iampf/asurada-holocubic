"""WebSocket server for the device + HTTP notify server."""
from __future__ import annotations

import asyncio
import logging

import websockets

from .config import Config
from .hermes_client import HermesClient
from .notify import NotifyService, make_notify_handler
from .persona import load_persona
from .reminders import ReminderService
from .session import DeviceSession
from .stt import make_stt
from .tts import make_tts

log = logging.getLogger(__name__)


class BridgeServer:
    def __init__(self, cfg: Config, stt=None, tts=None, hermes=None,
                 persona: str | None = None) -> None:
        self.cfg = cfg
        self.stt = stt or make_stt(cfg)
        self.tts = tts or make_tts(cfg)
        self.hermes = hermes or HermesClient(cfg)
        self.persona = persona if persona is not None else load_persona(cfg.persona_path)
        self.current_session: DeviceSession | None = None
        self.notify_service = NotifyService(cfg, lambda: self.current_session)
        # Reminders outlive a device connection: deliver through /notify
        # semantics, queueing while the device is away.
        self.reminder_service = ReminderService(self._deliver_reminder)

    async def _deliver_reminder(self, text: str) -> int:
        status, _ = await self.notify_service.notify(
            text, urgent=True, queue_if_offline=True)
        return status

    def _authorised(self, ws) -> bool:
        if not self.cfg.device_token:
            return True
        headers = ws.request.headers if getattr(ws, "request", None) else {}
        auth = headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ").strip() or headers.get("X-Device-Token", "")
        return token == self.cfg.device_token

    async def _ws_handler(self, ws) -> None:
        if not self._authorised(ws):
            log.warning("device connection rejected: bad token")
            await ws.close(code=4401, reason="unauthorised")
            return
        session = DeviceSession(ws, self.cfg, self.stt, self.tts,
                                self.hermes, self.persona,
                                reminders=self.reminder_service)
        self.current_session = session
        log.info("device connected")
        # Speak anything queued while the device was away (e.g. reminders).
        asyncio.create_task(self._flush_after_connect())
        try:
            await session.run()
        finally:
            if self.current_session is session:
                self.current_session = None

    async def _flush_after_connect(self) -> None:
        await asyncio.sleep(2)      # let the hello handshake finish first
        try:
            await self.notify_service.flush_queue()
        except Exception as exc:
            log.warning("post-connect queue flush failed: %s", exc)

    async def serve_forever(self) -> None:
        ws_server = await websockets.serve(
            self._ws_handler, self.cfg.ws_host, self.cfg.ws_port,
            max_size=2 ** 20, ping_interval=20, ping_timeout=20,
        )
        notify_server = await asyncio.start_server(
            make_notify_handler(self.cfg, self.notify_service),
            self.cfg.ws_host, self.cfg.notify_port,
        )
        log.info("bridge listening: ws://%s:%d  notify http://%s:%d/notify",
                 self.cfg.ws_host, self.cfg.ws_port,
                 self.cfg.ws_host, self.cfg.notify_port)
        worker = asyncio.create_task(self.notify_service.queue_worker())
        try:
            await asyncio.gather(ws_server.wait_closed(), notify_server.serve_forever())
        finally:
            worker.cancel()

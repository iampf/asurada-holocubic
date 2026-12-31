"""Proactive announcements: quiet-hours logic + tiny HTTP /notify endpoint."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import Config
from .telegram import send_telegram

log = logging.getLogger(__name__)


def in_quiet_hours(now: datetime, start_hour: int = 23, end_hour: int = 8) -> bool:
    """True during [start_hour, 24) U [0, end_hour) local time."""
    h = now.hour
    if start_hour <= end_hour:
        return start_hour <= h < end_hour
    return h >= start_hour or h < end_hour


class NotifyService:
    """Decides whether a notification is spoken now, queued, or rejected."""

    def __init__(self, cfg: Config, get_session, telegram_sender=None) -> None:
        self.cfg = cfg
        self.get_session = get_session      # () -> DeviceSession | None
        # Injectable for tests; defaults to the real Bot API sender.
        self.telegram_sender = telegram_sender or (
            lambda text: send_telegram(cfg, text))
        self.queue: list[str] = []          # quiet-hours queue
        self.urgent_queue: list[str] = []   # offline queue, spoken on reconnect

    def _now(self) -> datetime:
        return datetime.now(ZoneInfo(self.cfg.timezone))

    async def notify(self, text: str, urgent: bool = False,
                     now: datetime | None = None,
                     queue_if_offline: bool = False) -> tuple[int, dict]:
        text = (text or "").strip()
        if not text:
            return 400, {"error": "empty text"}
        now = now or self._now()
        quiet = in_quiet_hours(now, self.cfg.quiet_start_hour, self.cfg.quiet_end_hour)
        if quiet and not urgent:
            self.queue.append(text)
            log.info("notify queued (quiet hours): %s", text)
            return 202, {"status": "queued", "reason": "quiet_hours"}
        session = self.get_session()
        if session is None or session.closed:
            if queue_if_offline:
                # e.g. a reminder firing while the device is away: speak it
                # when the device reconnects (queue_worker flushes).
                (self.urgent_queue if urgent else self.queue).append(text)
                log.info("notify queued (device offline): %s", text)
                # The official app closes its WebSocket after ~20s idle in
                # standby (session_idle_timeout_sec, max 60), so a reminder
                # firing minutes later almost always finds the device
                # offline. Telegram is the guaranteed delivery; the queued
                # copy is still spoken when the device reconnects.
                sent = await self.telegram_sender(
                    f"⏰ 阿斯拉提醒：{text}（裝置目前離線，重連後會再播一次）")
                log.info("notify telegram fallback sent=%s: %s", sent, text)
                return 202, {"status": "queued", "reason": "device_offline",
                             "telegram": bool(sent)}
            log.info("notify rejected, no device connected: %s", text)
            return 503, {"error": "device not connected"}
        await session.speak(text)
        return 200, {"status": "spoken"}

    async def flush_queue(self, now: datetime | None = None) -> int:
        """Speak queued notifications. Urgent (offline) ones go out as soon
        as the device is back; the rest wait for quiet hours to end."""
        now = now or self._now()
        session = self.get_session()
        if session is None or session.closed:
            return 0
        pending, self.urgent_queue = self.urgent_queue, []
        if not in_quiet_hours(now, self.cfg.quiet_start_hour, self.cfg.quiet_end_hour):
            pending += self.queue
            self.queue = []
        for text in pending:
            await session.speak(text)
        if pending:
            log.info("flushed %d queued notifications", len(pending))
        return len(pending)

    async def queue_worker(self) -> None:
        while True:
            await asyncio.sleep(60)
            try:
                await self.flush_queue()
            except Exception as exc:
                log.warning("notify queue flush failed: %s", exc)


async def _read_http_request(reader: asyncio.StreamReader) -> tuple[str, str, dict, bytes]:
    header_blob = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
    lines = header_blob.decode("iso-8859-1").split("\r\n")
    method, path = lines[0].split(" ")[:2]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    length = int(headers.get("content-length", "0") or 0)
    body = await asyncio.wait_for(reader.readexactly(length), timeout=10) if length else b""
    return method, path, headers, body


def make_notify_handler(cfg: Config, service: NotifyService):
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            method, path, headers, body = await _read_http_request(reader)
            if method == "GET" and path == "/health":
                status, payload = 200, {"status": "ok"}
            elif path.rstrip("/").endswith("/ota") or path == "/ota/":
                # Xiaozhi OTA/activation check: answer locally so the device
                # never needs cloud pairing. No "activation" field = paired.
                host = headers.get("host", "").split(":")[0] or "127.0.0.1"
                now = datetime.now(ZoneInfo(cfg.timezone))
                status, payload = 200, {
                    "server_time": {
                        "timestamp": int(now.timestamp() * 1000),
                        "timezone_offset": int(now.utcoffset().total_seconds() // 60),
                    },
                    "firmware": {"version": "1.0.0", "url": ""},
                    "websocket": {
                        "url": f"ws://{host}:{cfg.ws_port}",
                        "token": cfg.device_token,
                    },
                }
                log.info("ota check from %s -> ws://%s:%s",
                         headers.get("device-id", "?"), host, cfg.ws_port)
            elif method == "POST" and path == "/notify":
                if cfg.notify_token and headers.get("x-notify-token") != cfg.notify_token:
                    status, payload = 401, {"error": "bad token"}
                else:
                    try:
                        data = json.loads(body or b"{}")
                    except json.JSONDecodeError:
                        data = {}
                    status, payload = await service.notify(
                        data.get("text", ""), bool(data.get("urgent", False)),
                        queue_if_offline=bool(data.get("queue_if_offline", False)))
            else:
                status, payload = 404, {"error": "not found"}
        except Exception as exc:
            log.warning("notify http error: %s", exc)
            status, payload = 500, {"error": "internal"}
        body_out = json.dumps(payload, ensure_ascii=False).encode()
        writer.write(
            f"HTTP/1.1 {status} X\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body_out)}\r\nConnection: close\r\n\r\n".encode()
            + body_out
        )
        await writer.drain()
        writer.close()

    return handle

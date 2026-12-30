"""Send long-form answers to Telegram (sendMessage only, never polling)."""
from __future__ import annotations

import logging

import httpx

from .config import Config

log = logging.getLogger(__name__)


async def send_telegram(cfg: Config, text: str,
                        transport: httpx.AsyncBaseTransport | None = None) -> bool:
    if not cfg.telegram_bot_token or not cfg.telegram_chat_id:
        log.info("telegram not configured; skipping full-text delivery")
        return False
    url = f"https://api.telegram.org/bot{cfg.telegram_bot_token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=15.0, transport=transport) as client:
            # Telegram caps messages at 4096 chars; chunk conservatively.
            for off in range(0, len(text), 4000):
                resp = await client.post(url, json={
                    "chat_id": cfg.telegram_chat_id,
                    "text": text[off:off + 4000],
                })
                resp.raise_for_status()
        return True
    except Exception as exc:
        log.warning("telegram send failed: %s", exc)
        return False

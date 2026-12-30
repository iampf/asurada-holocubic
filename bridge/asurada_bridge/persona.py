"""Asurada persona instructions, reply splitting, approval parsing, session ids."""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

DEFAULT_PERSONA = """\
你是阿斯拉（Asurada），住在使用者桌上 HoloCubic 裡的車載 AI 夥伴，沉穩、可靠、話不多。
你透過語音跟使用者對話，規則如下：
- 一律用繁體中文回覆，口吻冷靜簡潔，像賽車領航員回報路況。
- 回覆控制在 1 到 3 句、適合直接唸出來的長度，不要用 markdown、條列符號或 emoji。
- 如果答案需要較長說明（查資料、程式碼、清單等），請用這個格式輸出：
摘要：一到兩句話的重點
全文：完整內容
- 需要執行工具或有副作用的操作前，系統會先口頭向使用者確認，你照常提出即可。
- 不確定就直說不確定，不要編造。
"""


def default_persona_path() -> Path:
    # bridge/asurada_bridge/persona.py -> repo_root/hermes/persona.md
    return Path(__file__).resolve().parents[2] / "hermes" / "persona.md"


def load_persona(path: str = "") -> str:
    p = Path(path) if path else default_persona_path()
    try:
        text = p.read_text(encoding="utf-8").strip()
        if text:
            log.info("loaded persona from %s (%d chars)", p, len(text))
            return text
    except OSError:
        log.info("persona file %s not readable; using built-in default", p)
    return DEFAULT_PERSONA


_SUMMARY_RE = re.compile(r"^\s*摘要\s*[:：]\s*(.*?)\s*$", re.MULTILINE)
_FULL_RE = re.compile(r"^\s*全文\s*[:：]\s*", re.MULTILINE)


def split_summary_full(text: str) -> tuple[str, str | None]:
    """Return (spoken_text, full_text_or_None).

    If the model used the 摘要：…／全文：… format, only the summary is spoken
    and the full text is returned for Telegram delivery. Otherwise the whole
    reply is spoken and full is None.
    """
    text = (text or "").strip()
    m_sum = _SUMMARY_RE.search(text)
    m_full = _FULL_RE.search(text)
    if m_sum and m_full and m_full.start() > m_sum.start():
        summary = m_sum.group(1).strip()
        full = text[m_full.end():].strip()
        if summary and full:
            return summary, full
    return text, None


_ALLOW_WORDS = ("允許", "同意", "可以", "好", "執行", "確定", "yes", "ok")
_DENY_WORDS = ("不要", "取消", "不行", "不可以", "拒絕", "停止", "算了", "no")


def parse_approval(text: str) -> bool | None:
    """Parse a spoken yes/no. Deny words win (safer). None = unrecognised."""
    t = (text or "").strip().lower()
    if not t:
        return None
    if any(w in t for w in _DENY_WORDS):
        return False
    if any(w in t for w in _ALLOW_WORDS):
        return True
    return None


def daily_session_id(now: datetime | None = None, tz: str = "Asia/Taipei") -> str:
    """One Hermes session per local day, e.g. asurada-2026-12-30."""
    if now is None:
        now = datetime.now(ZoneInfo(tz))
    elif now.tzinfo is not None:
        now = now.astimezone(ZoneInfo(tz))
    return f"asurada-{now:%Y-%m-%d}"

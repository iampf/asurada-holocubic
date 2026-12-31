"""Bridge-side spoken reminders.

Hermes has no channel back into the bridge's /notify endpoint, so a spoken
"10分鐘後提醒我" used to vanish. The bridge intercepts simple relative-time
reminder requests from the STT text, schedules them itself, and speaks them
through the same notify path as proactive announcements. Anything that does
not parse cleanly (absolute times, recurring reminders, negations) is left
to Hermes as before.

Reminders live in memory: a bridge restart drops pending ones.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass

log = logging.getLogger(__name__)

MAX_DELAY_S = 24 * 3600          # longer / complex requests go to Hermes
_UNIT_S = {"秒": 1, "秒鐘": 1, "秒钟": 1, "分": 60, "分鐘": 60, "分钟": 60,
           "小時": 3600, "小时": 3600}
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NUM = r"(?:\d+(?:\.\d+)?|[零一二兩两三四五六七八九十百]+)"
_UNIT = r"(?:秒鐘|秒钟|秒|分鐘|分钟|分|小時|小时)"
# 一個半小時 / 半小時 / 10分鐘 / 三分鐘 / 1.5小時 ; optional 個 between number and unit
_DURATION_RE = re.compile(
    rf"(?P<half>(?:(?P<whole>{_NUM})\s*[個个])?\s*半\s*[個个]?\s*(?P<halfunit>{_UNIT}))"
    rf"|(?:(?P<num>{_NUM})\s*[個个]?\s*(?P<unit>{_UNIT}))"
)
_TRIGGER_RE = re.compile(r"提醒|叫我|通知我|喊我")
# Recurring / negated / cancellation requests are not simple one-shot timers.
_SKIP_RE = re.compile(r"每|不要|不用|取消|刪除|删除|關閉|关闭")
# Scaffolding stripped from the content once duration + trigger are removed.
_SCAFFOLD_RE = re.compile(
    r"^(?:阿斯拉[，,、\s]*)?(?:幫我|帮我|請|请|麻煩|麻烦)?\s*"
    r"(?:設定|设定|設置|设置|設|设|定)?\s*(?:一個|一个|個|个)?\s*"
    r"(?:的)?\s*(?:提醒|鬧鐘|闹钟|計時器|计时器)?\s*"
)


def _cn_number(text: str) -> float | None:
    """Parse 一/十/二十五/一百二十 style numbers (no 萬 needed for timers)."""
    if text.replace(".", "", 1).isdigit():
        return float(text)
    total, current = 0, 0
    for ch in text:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
        elif ch == "十":
            total += (current or 1) * 10
            current = 0
        elif ch == "百":
            total += (current or 1) * 100
            current = 0
        else:
            return None
    return float(total + current)


def format_duration(delay_s: float) -> str:
    delay_s = int(round(delay_s))
    hours, rem = divmod(delay_s, 3600)
    minutes, seconds = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours}小時")
    if minutes:
        parts.append(f"{minutes}分鐘")
    if seconds or not parts:
        parts.append(f"{seconds}秒")
    return "".join(parts)


@dataclass
class Reminder:
    delay_s: float
    content: str = ""

    @property
    def label(self) -> str:
        return format_duration(self.delay_s)

    def confirmation(self) -> str:
        if self.content:
            return f"好，{self.label}後提醒你{self.content}。"
        return f"好，{self.label}後提醒你。"

    def announcement(self) -> str:
        if self.content:
            return f"提醒你{self.content}。"
        return f"你設定的{self.label}提醒時間到了。"


def parse_reminder(text: str) -> Reminder | None:
    """Return a Reminder for simple relative-time requests, else None."""
    raw = (text or "").strip()
    if not raw or not _TRIGGER_RE.search(raw) or _SKIP_RE.search(raw):
        return None
    match = _DURATION_RE.search(raw)
    if not match:
        return None
    delay_s, end = _duration_of(match), match.end()
    if delay_s is None:
        return None
    # "1小時10分鐘後…" — sum a second duration glued to the first.
    tail = _DURATION_RE.match(raw, end)
    if tail:
        extra = _duration_of(tail)
        if extra:
            delay_s += extra
            end = tail.end()
    if delay_s <= 0 or delay_s > MAX_DELAY_S:
        return None
    content = raw[:match.start()] + raw[end:]
    content = re.sub(r"(?:提醒我|提醒一下|叫我|通知我|喊我)[，,、\s]*", "", content)
    content = re.sub(r"^[，,、\s]*(?:後|后|之後|之后|以後|以后)[，,、\s]*", "", content.strip())
    content = _SCAFFOLD_RE.sub("", content)
    content = re.sub(r"^[，,、\s]*(?:後|后|之後|之后|以後|以后)[，,、\s]*", "", content.strip())
    content = re.sub(r"[。！？!?，,、\s]+$", "", content.strip())
    content = re.sub(r"^(?:要|記得|记得|一下)[，,、\s]*", "", content)
    # STT scaffolding leftovers like "你的提醒" -> empty content, so the
    # announcement falls back to "你設定的X提醒時間到了" instead of the
    # nonsensical "提醒你的提醒".
    content = re.sub(r"^(?:你的|你的|你|我)?\s*(?:提醒|鬧鐘|闹钟)$", "", content)
    return Reminder(delay_s=delay_s, content=content)


def _duration_of(match: re.Match) -> float | None:
    if match.group("half"):
        whole = _cn_number(match.group("whole")) if match.group("whole") else 0
        if whole is None:
            return None
        return (whole + 0.5) * _UNIT_S[match.group("halfunit")]
    value = _cn_number(match.group("num"))
    if value is None:
        return None
    return value * _UNIT_S[match.group("unit")]


class ReminderService:
    """Schedules reminders and delivers them via an async callable.

    ``deliver(text)`` returns an HTTP-like status; the server wires it to
    NotifyService.notify(urgent=True, queue_if_offline=True) so a reminder
    that fires while the device is disconnected is queued and spoken when
    it reconnects.
    """

    def __init__(self, deliver) -> None:
        self.deliver = deliver
        self._tasks: set[asyncio.Task] = set()

    @property
    def pending(self) -> int:
        return len(self._tasks)

    def schedule(self, reminder: Reminder) -> asyncio.Task:
        task = asyncio.create_task(self._run(reminder))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        log.info("reminder scheduled in %.0fs: %s",
                 reminder.delay_s, reminder.announcement())
        return task

    async def _run(self, reminder: Reminder) -> None:
        await asyncio.sleep(reminder.delay_s)
        try:
            status = await self.deliver(reminder.announcement())
            log.info("reminder fired (%s): %s", status, reminder.announcement())
        except Exception as exc:
            log.warning("reminder delivery failed: %s", exc)

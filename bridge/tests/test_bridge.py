"""Unit tests: protocol flow, approval, session id, quiet hours, splitting.

Run: python -m pytest tests/ -q   (or python -m unittest discover tests)
Uses mock STT/TTS/Hermes; no network, no model downloads.
"""
import asyncio
import json
import struct
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from asurada_bridge.audio import OpusCodec
from asurada_bridge.config import Config
from asurada_bridge.hermes_client import HermesClient
from asurada_bridge.notify import (NotifyService, in_quiet_hours,
                                   make_notify_handler)
from asurada_bridge.persona import (daily_session_id, parse_approval,
                                    split_summary_full)
from asurada_bridge.reminders import Reminder, ReminderService, parse_reminder
from asurada_bridge.session import DeviceSession
from asurada_bridge.stt import MockSTT
from asurada_bridge.tts import MockTTS


class FakeWS:
    def __init__(self):
        self.sent = []          # list of str | bytes

    async def send(self, data):
        self.sent.append(data)

    def json_messages(self):
        return [json.loads(m) for m in self.sent if isinstance(m, str)]

    def binary_frames(self):
        return [m for m in self.sent if isinstance(m, bytes)]


class FakeHermes:
    def __init__(self, reply="收到，路況正常。", ask_approval=False):
        self.reply = reply
        self.ask_approval = ask_approval
        self.calls = []
        self.approval_result = None

    async def ask(self, text, instructions, session_id, approval_callback=None):
        self.calls.append({"text": text, "instructions": instructions,
                           "session_id": session_id})
        if self.ask_approval:
            self.approval_result = await approval_callback("刪除測試檔案")
            return "已執行。" if self.approval_result else "已取消。"
        return self.reply


def tone_pcm(seconds=0.5, amp=8000):
    import math
    n = int(16000 * seconds)
    return b"".join(struct.pack("<h", int(amp * math.sin(2 * math.pi * 440 * i / 16000)))
                    for i in range(n))


def make_session(stt_texts, hermes, cfg=None):
    cfg = cfg or Config()
    ws = FakeWS()
    session = DeviceSession(ws, cfg, MockSTT(stt_texts), MockTTS(), hermes,
                            persona="PERSONA")
    return ws, session


async def say(session, pcm=None):
    """Simulate one utterance: wake, listen start, audio frames, stop.

    If a listen window is already armed (approval answer), skip the wake.
    """
    codec = OpusCodec()
    if not session.listening:
        await session.handle_message(json.dumps(
            {"type": "listen", "state": "detect", "text": "Hey 阿斯拉"}))
        await session._ack_task
    await session.handle_message(json.dumps(
        {"type": "listen", "state": "start", "mode": "auto"}))
    for frame in codec.encode_pcm(pcm or tone_pcm()):
        await session.handle_message(frame)
    await session.handle_message(json.dumps({"type": "listen", "state": "stop"}))


class TestHelloAndFlow(unittest.IsolatedAsyncioTestCase):
    async def test_hello_handshake(self):
        ws, session = make_session([], FakeHermes())
        await session.handle_message(json.dumps(
            {"type": "hello", "version": 1, "transport": "websocket",
             "audio_params": {"format": "opus", "sample_rate": 16000,
                              "channels": 1, "frame_duration": 60}}))
        msgs = ws.json_messages()
        self.assertEqual(msgs[0]["type"], "hello")
        self.assertEqual(msgs[0]["audio_params"],
                         {"format": "opus", "sample_rate": 16000,
                          "channels": 1, "frame_duration": 60})

    async def test_full_mock_flow(self):
        hermes = FakeHermes(reply="收到，前方暢通。")
        ws, session = make_session(["阿斯拉，路況如何"], hermes)
        await say(session)
        await session._process_task
        msgs = ws.json_messages()
        types = [(m["type"], m.get("state")) for m in msgs]
        self.assertIn(("stt", None), types)
        self.assertIn(("tts", "start"), types)
        self.assertIn(("tts", "stop"), types)
        stt_msg = next(m for m in msgs if m["type"] == "stt")
        self.assertEqual(stt_msg["text"], "阿斯拉，路況如何")
        self.assertGreater(len(ws.binary_frames()), 0)
        self.assertEqual(hermes.calls[0]["instructions"], "PERSONA")
        self.assertTrue(hermes.calls[0]["session_id"].startswith("asurada-"))

    async def test_summary_spoken_full_to_telegram(self):
        hermes = FakeHermes(reply="摘要：查好了，三個重點。\n全文：第一點……第二點……")
        ws, session = make_session(["查資料"], hermes)
        sent = {}

        async def fake_send(cfg, text, transport=None):
            sent["text"] = text
            return True

        import asurada_bridge.session as session_mod
        orig = session_mod.send_telegram
        session_mod.send_telegram = fake_send
        try:
            await say(session)
            await session._process_task
        finally:
            session_mod.send_telegram = orig
        self.assertEqual(sent["text"], "第一點……第二點……")
        sentence = [m for m in ws.json_messages()
                    if m.get("state") == "sentence_start"][-1]  # after ack
        self.assertIn("查好了", sentence["text"])
        self.assertNotIn("第一點", sentence["text"])


class TestApproval(unittest.IsolatedAsyncioTestCase):
    async def _run_approval(self, reply_text, timeout=5.0):
        cfg = Config()
        cfg.approval_timeout_s = timeout
        hermes = FakeHermes(ask_approval=True)
        ws, session = make_session(["幫我刪檔", reply_text], hermes, cfg)
        await say(session)
        # wait until the approval question has been asked
        for _ in range(100):
            if session._pending_approval is not None:
                break
            await asyncio.sleep(0.05)
        self.assertIsNotNone(session._pending_approval)
        if reply_text is not None:
            await say(session)
        await asyncio.wait_for(session._process_task, timeout=10)
        return hermes, ws

    async def test_approval_allowed(self):
        hermes, _ = await self._run_approval("允許")
        self.assertTrue(hermes.approval_result)

    async def test_approval_denied(self):
        hermes, _ = await self._run_approval("不要")
        self.assertFalse(hermes.approval_result)

    async def test_approval_timeout_denies(self):
        hermes, _ = await self._run_approval(None, timeout=0.3)
        self.assertFalse(hermes.approval_result)


class TestPersonaHelpers(unittest.TestCase):
    def test_daily_session_id(self):
        now = datetime(2026, 12, 30, 23, 59, tzinfo=ZoneInfo("Asia/Taipei"))
        self.assertEqual(daily_session_id(now), "asurada-2026-12-30")
        # UTC evening is already next day in Taipei
        now_utc = datetime(2026, 12, 30, 17, 0, tzinfo=ZoneInfo("UTC"))
        self.assertEqual(daily_session_id(now_utc), "asurada-2026-12-31")

    def test_split_summary_full(self):
        spoken, full = split_summary_full("摘要：重點在這。\n全文：詳細內容……")
        self.assertEqual(spoken, "重點在這。")
        self.assertEqual(full, "詳細內容……")
        spoken, full = split_summary_full("就一句話。")
        self.assertEqual((spoken, full), ("就一句話。", None))

    def test_parse_approval(self):
        self.assertTrue(parse_approval("好"))
        self.assertTrue(parse_approval("可以，執行吧"))
        self.assertFalse(parse_approval("不要"))
        self.assertFalse(parse_approval("不可以"))   # deny wins over 可以 substring
        self.assertIsNone(parse_approval("嗯……"))


class TestQuietHours(unittest.IsolatedAsyncioTestCase):
    def test_in_quiet_hours(self):
        tz = ZoneInfo("Asia/Taipei")
        self.assertTrue(in_quiet_hours(datetime(2026, 12, 30, 23, 30, tzinfo=tz)))
        self.assertTrue(in_quiet_hours(datetime(2026, 12, 31, 3, 0, tzinfo=tz)))
        self.assertTrue(in_quiet_hours(datetime(2026, 12, 31, 7, 59, tzinfo=tz)))
        self.assertFalse(in_quiet_hours(datetime(2026, 12, 31, 8, 0, tzinfo=tz)))
        self.assertFalse(in_quiet_hours(datetime(2026, 12, 30, 12, 0, tzinfo=tz)))

    async def test_notify_queue_and_503(self):
        cfg = Config()
        service = NotifyService(cfg, lambda: None)
        tz = ZoneInfo("Asia/Taipei")
        night = datetime(2026, 12, 30, 23, 30, tzinfo=tz)
        status, _ = await service.notify("提醒", urgent=False, now=night)
        self.assertEqual(status, 202)
        self.assertEqual(service.queue, ["提醒"])
        status, _ = await service.notify("緊急", urgent=True, now=night)
        self.assertEqual(status, 503)  # no device connected
        day = datetime(2026, 12, 31, 9, 0, tzinfo=tz)
        status, _ = await service.notify("白天", urgent=False, now=day)
        self.assertEqual(status, 503)

    async def test_http_notify_queue_if_offline(self):
        # Hermes pushes reminders over HTTP; with queue_if_offline the
        # offline device must not lose them (Telegram fallback + replay).
        cfg = Config()
        sent = []

        async def fake_telegram(text):
            sent.append(text)
            return True

        service = NotifyService(cfg, lambda: None,
                                telegram_sender=fake_telegram)
        server = await asyncio.start_server(
            make_notify_handler(cfg, service), "127.0.0.1", 0)
        port = next(s.getsockname()[1] for s in server.sockets
                    if s.family.name == "AF_INET")
        try:
            async with httpx.AsyncClient(trust_env=False) as client:
                resp = await client.post(
                    f"http://127.0.0.1:{port}/notify",
                    json={"text": "提醒你喝水。", "urgent": True,
                          "queue_if_offline": True})
                self.assertEqual(resp.status_code, 202)
                self.assertTrue(resp.json()["telegram"])
                # Without the flag, offline still rejects with 503.
                resp = await client.post(
                    f"http://127.0.0.1:{port}/notify",
                    json={"text": "一般播報", "urgent": True})
                self.assertEqual(resp.status_code, 503)
        finally:
            server.close()
            await server.wait_closed()
        self.assertEqual(service.urgent_queue, ["提醒你喝水。"])
        self.assertEqual(len(sent), 1)


class TestHermesClient(unittest.IsolatedAsyncioTestCase):
    async def test_runs_flow_with_approval(self):
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/v1/runs":
                seen["run_body"] = json.loads(request.content)
                return httpx.Response(202, json={"run_id": "r1"})
            if path == "/v1/runs/r1/events":
                sse = (
                    'data: {"type":"message.delta","delta":"處理中"}\n\n'
                    'data: {"type":"approval.request","description":"刪除檔案"}\n\n'
                    'data: {"type":"run.completed","output":"完成了。"}\n\n'
                )
                return httpx.Response(200, text=sse,
                                      headers={"content-type": "text/event-stream"})
            if path == "/v1/runs/r1/approval":
                seen["approval_body"] = json.loads(request.content)
                return httpx.Response(200, json={"ok": True})
            return httpx.Response(404)

        cfg = Config()
        client = HermesClient(cfg, transport=httpx.MockTransport(handler))

        async def approve(desc):
            seen["asked"] = desc
            return True

        out = await client.ask("刪檔", "PERSONA", "asurada-2026-12-30", approve)
        self.assertEqual(out, "完成了。")
        self.assertEqual(seen["run_body"]["session_id"], "asurada-2026-12-30")
        self.assertEqual(seen["run_body"]["instructions"], "PERSONA")
        self.assertEqual(seen["asked"], "刪除檔案")
        self.assertTrue(seen["approval_body"]["approved"])

    async def test_fallback_to_chat_completions(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/runs":
                return httpx.Response(404, json={"error": "not found"})
            if request.url.path == "/v1/chat/completions":
                assert request.headers["x-hermes-session-id"] == "asurada-2026-12-30"
                return httpx.Response(200, json={
                    "choices": [{"message": {"content": "備援回覆。"}}]})
            return httpx.Response(404)

        client = HermesClient(Config(), transport=httpx.MockTransport(handler))
        out = await client.ask("hi", "PERSONA", "asurada-2026-12-30")
        self.assertEqual(out, "備援回覆。")


def spoken_texts(ws):
    return [m["text"] for m in ws.json_messages()
            if m.get("state") == "sentence_start"]


def listen_states(ws):
    return [m.get("state") for m in ws.json_messages() if m["type"] == "listen"]


class TestStandbyBehaviour(unittest.IsolatedAsyncioTestCase):
    async def test_reply_returns_to_standby_by_default(self):
        ws, session = make_session(["路況如何"], FakeHermes())
        await say(session)
        await session._process_task
        self.assertEqual(listen_states(ws), ["start", "stop"])  # ack reopen, then standby
        self.assertFalse(session.listening)

    async def test_follow_up_listen_opt_in(self):
        cfg = Config()
        cfg.follow_up_listen = True
        ws, session = make_session(["路況如何"], FakeHermes(), cfg)
        await say(session)
        await session._process_task
        self.assertEqual(listen_states(ws), ["start", "start"])  # ack + follow-up
        self.assertTrue(session.listening)

    async def test_empty_stt_is_silent(self):
        ws, session = make_session([""], FakeHermes())
        await say(session)
        await session._process_task
        self.assertEqual(spoken_texts(ws), ["收到，請指示。"])  # ack only, no 「沒聽清楚」
        self.assertEqual(listen_states(ws), ["start", "stop"])

    async def test_no_speech_timeout_default_5s(self):
        self.assertEqual(Config().listen_timeout_s, 5.0)
        cfg = Config()
        cfg.listen_timeout_s = 0.2
        ws, session = make_session([], FakeHermes(), cfg)
        await session.handle_message(json.dumps(
            {"type": "listen", "state": "detect", "text": "Hey 阿斯拉"}))
        await session._ack_task
        await session.handle_message(json.dumps(
            {"type": "listen", "state": "start", "mode": "auto"}))
        session._listen_started -= 1        # pretend the window elapsed
        codec = OpusCodec()
        for frame in codec.encode_pcm(b"\x00\x00" * 16000):
            await session.handle_message(frame)
        self.assertFalse(session.listening)
        self.assertEqual(listen_states(ws), ["start", "stop"])
        self.assertEqual(spoken_texts(ws), ["收到，請指示。"])

    async def test_unsolicited_auto_listen_in_standby_suppressed(self):
        # Official app re-enters LISTENING after every TTS and streams
        # ambient sound; in standby that must not reach STT/Hermes.
        hermes = FakeHermes()
        ws, session = make_session(["環境噪音亂碼"], hermes)
        await say(session, )  # normal wake + utterance first
        await session._process_task
        self.assertEqual(len(hermes.calls), 1)
        # Device auto-listen after the reply (the 2026-12-31 bug):
        await session.handle_message(json.dumps(
            {"type": "listen", "state": "start", "mode": "auto"}))
        codec = OpusCodec()
        for frame in codec.encode_pcm(tone_pcm(1.0)):
            await session.handle_message(frame)
        await session.handle_message(json.dumps(
            {"type": "listen", "state": "stop"}))
        await asyncio.sleep(0.05)
        self.assertFalse(session.listening)
        self.assertEqual(len(hermes.calls), 1)      # no garbage utterance
        self.assertEqual(listen_states(ws)[-1], "stop")  # suppression reply

    async def test_manual_listen_start_always_honoured(self):
        hermes = FakeHermes()
        ws, session = make_session(["路況如何"], hermes)
        await session.handle_message(json.dumps(
            {"type": "listen", "state": "start", "mode": "manual"}))
        self.assertTrue(session.listening)
        codec = OpusCodec()
        for frame in codec.encode_pcm(tone_pcm()):
            await session.handle_message(frame)
        await session.handle_message(json.dumps(
            {"type": "listen", "state": "stop"}))
        await session._process_task
        self.assertEqual(len(hermes.calls), 1)


class TestReminders(unittest.IsolatedAsyncioTestCase):
    def test_parse_relative_reminders(self):
        cases = {
            "幫我設定一個10分鐘的提醒": (600, ""),
            "10分鐘後提醒我喝水": (600, "喝水"),
            "提醒我半小時後關火": (1800, "關火"),
            "一個半小時後提醒我開會": (5400, "開會"),
            "三分鐘後叫我起床": (180, "起床"),
            "1小時10分鐘後提醒我出門": (4200, "出門"),
            "帮我设一个十分钟的提醒": (600, ""),
        }
        for text, (delay, content) in cases.items():
            reminder = parse_reminder(text)
            self.assertIsNotNone(reminder, text)
            self.assertEqual((reminder.delay_s, reminder.content),
                             (delay, content), text)

    def test_parse_rejects_complex_or_unrelated(self):
        for text in ("提醒我明天開會", "每10分鐘提醒我喝水",
                     "不要10分鐘後提醒我", "今天天氣如何",
                     "下午3點提醒我開會", "取消10分鐘後的提醒"):
            self.assertIsNone(parse_reminder(text), text)

    def test_confirmation_and_announcement(self):
        reminder = parse_reminder("幫我設定一個10分鐘的提醒")
        self.assertEqual(reminder.confirmation(), "好，10分鐘後提醒你。")
        reminder = parse_reminder("10分鐘後提醒我喝水")
        self.assertEqual(reminder.confirmation(), "好，10分鐘後提醒你喝水。")
        self.assertEqual(reminder.announcement(), "提醒你喝水。")
        # Scaffolding leftover must not become "提醒你的提醒".
        reminder = parse_reminder("10分鐘後提醒你的提醒")
        self.assertEqual(reminder.content, "")
        self.assertEqual(reminder.announcement(), "你設定的10分鐘提醒時間到了。")

    async def test_scheduler_fires(self):
        delivered = []

        async def deliver(text):
            delivered.append(text)
            return 200

        service = ReminderService(deliver)
        await service.schedule(Reminder(delay_s=0.01, content="喝水"))
        self.assertEqual(delivered, ["提醒你喝水。"])
        self.assertEqual(service.pending, 0)

    async def test_session_intercepts_reminder(self):
        hermes = FakeHermes()
        ws, session = make_session(["幫我設定一個10分鐘的提醒"], hermes)
        await say(session)
        await session._process_task
        self.assertEqual(hermes.calls, [])              # Hermes not involved
        self.assertEqual(spoken_texts(ws), ["收到，請指示。", "好，10分鐘後提醒你。"])
        self.assertEqual(session.reminders.pending, 1)
        for task in list(session.reminders._tasks):
            task.cancel()

    async def test_offline_reminder_queued_then_spoken(self):
        cfg = Config()
        holder = {"session": None}
        sent = []

        async def fake_telegram(text):
            sent.append(text)
            return True

        service = NotifyService(cfg, lambda: holder["session"],
                                telegram_sender=fake_telegram)
        status, payload = await service.notify(
            "提醒你喝水。", urgent=True, queue_if_offline=True)
        self.assertEqual(status, 202)
        self.assertEqual(service.urgent_queue, ["提醒你喝水。"])
        # Device idle-disconnects in standby, so Telegram is the guarantee.
        self.assertTrue(payload["telegram"])
        self.assertEqual(len(sent), 1)
        self.assertIn("提醒你喝水", sent[0])

        ws, session = make_session([], FakeHermes(), cfg)
        holder["session"] = session
        night = datetime(2026, 12, 30, 23, 30, tzinfo=ZoneInfo("Asia/Taipei"))
        flushed = await service.flush_queue(now=night)  # urgent ignores quiet
        self.assertEqual(flushed, 1)
        self.assertEqual(spoken_texts(ws), ["提醒你喝水。"])


class TestVoiceFx(unittest.TestCase):
    def test_pitch_and_robot_keep_duration(self):
        import numpy as np
        from asurada_bridge.voicefx import apply_voice_fx
        rate = 16000
        t = np.arange(rate) / rate
        pcm = (np.sin(2 * np.pi * 180 * t) * 12000).astype(np.int16).tobytes()
        out = apply_voice_fx(pcm, rate, -2.0, 0.5)
        self.assertAlmostEqual(len(out), len(pcm), delta=rate // 10)
        self.assertNotEqual(out, pcm)

    def test_fx_off_is_passthrough(self):
        from asurada_bridge.voicefx import apply_voice_fx
        pcm = b"\x01\x00" * 1000
        self.assertEqual(apply_voice_fx(pcm, 16000, 0.0, 0.0), pcm)

    def test_piper_voice_url(self):
        from asurada_bridge.tts import PiperTTS
        cfg = Config()
        self.assertEqual(cfg.piper_voice, "zh_CN-chaowen-medium")
        self.assertIn("zh/zh_CN/chaowen/medium/", PiperTTS(cfg).BASE)

    def test_tts_default_taiwan_local_no_cloud(self):
        from asurada_bridge.tts import ChainTTS, TW_PIPER_BASE
        cfg = Config()
        self.assertEqual(cfg.tts_backend, "luroufan")
        self.assertFalse(cfg.tts_edge_fallback)
        self.assertIsNone(cfg.tts_pitch_semitones)  # auto per engine
        self.assertEqual(cfg.tts_robot, 0.35)
        self.assertEqual(cfg.tts_echo, 0.25)
        self.assertEqual(cfg.tts_speed, 0.95)
        chain = ChainTTS(cfg)
        names = [n for n, *_ in chain.engines]
        # luroufan first, Piper fallback, no cloud
        self.assertEqual(names, ["luroufan", "piper-tw", "piper"])
        self.assertEqual(chain.engines[0][2], 0.0)   # already deep male
        self.assertEqual(chain.engines[1][2], -4.0)  # female->male
        self.assertIn("colafly/piper_zh_tw", TW_PIPER_BASE)

    def test_tts_piper_tw_backend_chain(self):
        from asurada_bridge.tts import ChainTTS
        cfg = Config(tts_backend="piper-tw")
        self.assertEqual([n for n, *_ in ChainTTS(cfg).engines],
                         ["piper-tw", "piper"])

    def test_tts_edge_backend_and_fallback_opt_in(self):
        from asurada_bridge.tts import ChainTTS
        cfg = Config(tts_backend="edge")
        self.assertEqual([n for n, *_ in ChainTTS(cfg).engines],
                         ["edge", "piper"])
        cfg = Config(tts_backend="piper-tw", tts_edge_fallback=True)
        self.assertEqual([n for n, *_ in ChainTTS(cfg).engines],
                         ["piper-tw", "piper", "edge"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Patch official xiaozhi runtime.lua for resident (always-connected) standby.

Official behaviour: after a reply the app sits in LISTENING, the session idle
timer (10/20/30/60s, cannot be disabled) fires stop_listening() -> IDLE, and
the IDLE handler closes the WebSocket. A bridge /notify (reminder) minutes
later therefore always finds the device offline.

This patch keeps the WebSocket open in IDLE standby so the bridge can push
TTS at any moment and the device speaks immediately, without a wake word:

1. IDLE handler no longer closes the audio channel; audio stays in "wake"
   mode (local wake-word capture only, nothing is uploaded).
2. A periodic check (in the existing 1.5s metrics timer, throttled to ~15s)
   reconnects the channel whenever the app is IDLE and disconnected
   (startup, Wi-Fi drop, bridge restart). State stays IDLE while connecting,
   so no listening/upload starts.
3. TTS that arrives while IDLE (a pushed reminder) is flagged; when it ends
   the app returns straight to IDLE instead of LISTENING, so the mic never
   opens after a reminder.
4. tts_stop returns to IDLE instead of auto-LISTENING. Officially every
   TTS end (reply, reminder) reopened the mic and streamed ambient sound
   to the bridge, which transcribed garbage and answered it. Listening
   now starts only on wake word / manual press, or when the bridge
   explicitly sends {"type":"listen","state":"start"} (after the wake
   ack, for follow-up, or for a spoken approval answer); the bridge's
   listen stop returns the app to IDLE. protocol.lua is patched to
   forward those server listen messages (officially ignored).
5. playback_session.lua wraps the protocol tts_start callback and silently
   drops TTS unless the state is LISTENING/SPEAKING (accept flag stays
   false, native audio frames are discarded) -- while sentence_start still
   shows the subtitle. That made resident reminders show text with no
   sound. Its gate is widened to also accept IDLE; the runtime handler
   then moves IDLE -> SPEAKING (allowed by state.lua), audio switches
   wake -> speak for playback, and tts_stop drains back to IDLE/wake.

Usage: resident_patch.py <runtime.lua|playback_session.lua|protocol.lua> [output.lua]
       resident_patch.py <app-dir>   (patches all three files in place)
The official files are not redistributed in this repo; run this on copies
taken from the device / official app package. Re-run after every official
app update (updates overwrite all three files).
"""
import os
import sys

PROTOCOL_PATCHES = [
    # forward server listen start/stop (officially ignored) to runtime
    (
        """    elseif typ == "stt" then""",
        """    elseif typ == "listen" then
      -- asurada resident patch: bridge controls the listen window
      local state = json_string(obj, raw, "state")
      if state == "start" then
        emit("listen_start")
      elseif state == "stop" then
        emit("listen_stop")
      end
    elseif typ == "stt" then""",
    ),
]

PLAYBACK_PATCHES = [
    # 4. accept pushed TTS from IDLE standby (subtitle-but-no-sound fix)
    (
        '    if runtime.state.state~="listening" and runtime.state.state~="speaking" then return end',
        '    -- asurada resident patch: accept pushed TTS from IDLE standby;\n'
        '    -- without this the gate drops the audio (subtitle only, no sound)\n'
        '    if runtime.state.state~="listening" and runtime.state.state~="speaking" and runtime.state.state~="idle" then return end',
    ),
]

PATCHES = [
    # 1. resident state fields
    (
        "    indicator = Indicator.new(),\n    stopped = false,",
        "    indicator = Indicator.new(),\n    stopped = false,\n"
        "    resident_ticks = 0, -- asurada resident patch\n"
        "    notify_speaking = false, -- asurada resident patch",
    ),
    # 2. IDLE: keep the WebSocket open (core change)
    (
        """    if new_state == State.IDLE then
      self.ui:clear_chat_messages()
      if self.protocol and self.protocol:is_audio_channel_opened() then
        self.protocol:close_audio_channel(false)
      end
      self.audio:set_mode("wake")""",
        """    if new_state == State.IDLE then
      self.ui:clear_chat_messages()
      -- asurada resident patch: keep WS open in standby so bridge
      -- reminders speak immediately; audio "wake" uploads nothing.
      self.audio:set_mode("wake")""",
    ),
    # 3. pushed TTS from IDLE returns to IDLE, never opens the mic
    (
        """    self.protocol:on("tts_start", function()
      if self.stopped or self.state.state == State.FATAL_ERROR then return end
      set_state(State.SPEAKING)
    end)""",
        """    self.protocol:on("tts_start", function()
      if self.stopped or self.state.state == State.FATAL_ERROR then return end
      -- asurada resident patch: remember pushes that started from standby
      if self.state.state == State.IDLE then self.notify_speaking = true end
      set_state(State.SPEAKING)
    end)""",
    ),
    (
        """    self.protocol:on("tts_stop", function()
      if self.stopped or self.state.state == State.FATAL_ERROR then return end
      if self.listening_mode == State.LISTEN_MANUAL then
        set_state(State.IDLE)
      else
        set_state(State.LISTENING)
      end
    end)""",
        """    self.protocol:on("tts_stop", function()
      if self.stopped or self.state.state == State.FATAL_ERROR then return end
      -- asurada resident patch: TTS end -> standby, never auto-listen.
      -- Officially this entered LISTENING and streamed ambient sound to
      -- the bridge after every reply/reminder. The bridge reopens the
      -- mic explicitly (server listen start) when it wants an utterance:
      -- after the wake ack, follow-up, or a spoken approval answer.
      self.notify_speaking = false
      set_state(State.IDLE)
    end)
    -- asurada resident patch: honour server listen start/stop
    self.protocol:on("listen_start", function()
      if self.stopped or self.state.state == State.FATAL_ERROR then return end
      self.listening_mode = State.LISTEN_AUTO
      if self.state.state == State.IDLE
          or self.state.state == State.SPEAKING then
        set_state(State.LISTENING)
      end
    end)
    self.protocol:on("listen_stop", function()
      if self.stopped or self.state.state == State.FATAL_ERROR then return end
      if self.state.state == State.LISTENING
          or self.state.state == State.CONNECTING then
        set_state(State.IDLE)
      end
    end)""",
    ),
    # 4. reconnect watchdog in the existing 1.5s timer (throttled ~15s)
    (
        """      refresh_metrics()
      if self.ui then
        self.ui:update_status_bar(false)
      end""",
        """      refresh_metrics()
      if self.ui then
        self.ui:update_status_bar(false)
      end
      -- asurada resident patch: keep the standby connection alive.
      -- IDLE + disconnected -> reconnect without entering LISTENING.
      self.resident_ticks = (self.resident_ticks or 0) + 1
      if self.resident_ticks >= 10 then
        self.resident_ticks = 0
        if not self.stopped and self.state.state == State.IDLE
            and self.protocol
            and not self.protocol:is_audio_channel_opened() then
          print("[xiaozhi] resident reconnect")
          pcall(function() self.protocol:open_audio_channel() end)
        end
      end""",
    ),
]


def patch_file(path: str, out: str) -> int:
    patches = {
        "playback_session.lua": PLAYBACK_PATCHES,
        "protocol.lua": PROTOCOL_PATCHES,
    }.get(os.path.basename(path), PATCHES)
    src = open(path, encoding="utf-8").read()
    if "asurada resident patch" in src:
        print(f"already patched: {path}")
        return 0
    for old, new in patches:
        if src.count(old) != 1:
            print(f"patch anchor not found exactly once in {path}:\n"
                  f"{old[:120]}...")
            return 1
        src = src.replace(old, new)
    open(out, "w", encoding="utf-8").write(src)
    print(f"patched -> {out}")
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    target = sys.argv[1]
    if os.path.isdir(target):
        rc = 0
        for name in ("runtime.lua", "playback_session.lua", "protocol.lua"):
            rc |= patch_file(os.path.join(target, name),
                             os.path.join(target, name))
        return rc
    out = sys.argv[2] if len(sys.argv) > 2 else target
    return patch_file(target, out)


if __name__ == "__main__":
    raise SystemExit(main())

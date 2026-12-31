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

Usage: resident_patch.py <runtime.lua> [output.lua]
The official file is not redistributed in this repo; run this on a copy taken
from the device / official app package. Re-run after every official app
update (updates overwrite runtime.lua).
"""
import sys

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
      if self.listening_mode == State.LISTEN_MANUAL then""",
        """    self.protocol:on("tts_stop", function()
      if self.stopped or self.state.state == State.FATAL_ERROR then return end
      -- asurada resident patch: reminder done -> standby, mic stays closed
      if self.notify_speaking then
        self.notify_speaking = false
        set_state(State.IDLE)
      elseif self.listening_mode == State.LISTEN_MANUAL then""",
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


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    src = open(sys.argv[1], encoding="utf-8").read()
    if "asurada resident patch" in src:
        print("already patched")
        return 0
    for old, new in PATCHES:
        if src.count(old) != 1:
            print(f"patch anchor not found exactly once:\n{old[:120]}...")
            return 1
        src = src.replace(old, new)
    out = sys.argv[2] if len(sys.argv) > 2 else sys.argv[1]
    open(out, "w", encoding="utf-8").write(src)
    print(f"patched -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

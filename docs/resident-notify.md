# 常駐待命：提醒到時裝置自己出聲

## 問題
官方小智前景 App 回覆後停在 LISTENING，`session_idle_timeout_sec`
（設定頁 10/20/30/60 秒，無法關閉）到期 → `stop_listening()` → IDLE →
IDLE 處理器主動 `close_audio_channel()` 關閉 WebSocket。橋接提醒/`/notify`
幾分鐘後觸發時裝置必然離線，只能排隊等下次喚醒補播或 Telegram 保底。

## 路線評估
- **A 改裝置端 runtime.lua（採用）**：IDLE 不關 WS、待命斷線自動重連、
  推播 TTS 結束回 IDLE 不開麥克風。改動小（4 處 patch），待命時音訊在
  wake 模式（本機喚醒詞擷取，不上傳）。代價：官方 App 更新覆蓋
  runtime.lua，需重放 patch；WS 常駐略耗電（裝置本來就常駐喚醒）。
- B 定時重連查佇列：提醒最多延遲一個重連週期，且每次重連都走
  hello/配對流程，複雜度高、即時性差，不採用。
- C 背景 Service 版 xiaozhi-service：與前景版 UI/喚醒行為不同，
  使用者現用前景版 + asurada.lua 樣式 + MultiNet wake.so，遷移成本高，
  不採用。

## 實作
`scripts/resident_patch.py` 對官方 `runtime.lua`、
`playback_session.lua`、`protocol.lua` 套 patch
（官方程式碼不進 repo；部署包只供使用者本機）：
1. IDLE 不再關閉 WebSocket，音訊維持 wake 模式。
2. 既有 1.5 秒 timer 內加節流（約 15 秒）重連檢查：IDLE 且未連線就
   `open_audio_channel()`，狀態保持 IDLE，不進 LISTENING、不上傳音訊。
   開機、Wi-Fi 斷線、橋接重啟後都會自動接回。
3. IDLE 時收到推播 TTS 標記 `notify_speaking`，播完直接回 IDLE，
   不開麥克風、不等追問。
4. （v2，2026-12-31 真機「有字幕沒聲音」後補）`playback_session.lua`
   包裝 protocol 的 `tts_start` 回呼，閘門只接受 LISTENING/SPEAKING：
   IDLE 時直接 return，`accept` 維持 false，原生音訊幀被丟棄，
   但 `sentence_start` 字幕照常顯示——所以 v1 提醒只出字幕不出聲。
   放行 IDLE 後流程完整：runtime handler IDLE→SPEAKING
   （state.lua 允許此轉換）、音訊 wake→speak 開喇叭播放、
   `tts_stop` drain 完回 IDLE/wake 待命。橋接端訊息順序
   （tts start → sentence_start → Opus → tts stop）本來就正確，
   不需改橋接。

5. （v3，2026-12-31 真機「回覆後自動收音誤觸發」後補）官方
   `runtime.lua` 的 `tts_stop` 處理一律切 LISTENING：每次回覆/提醒
   播完裝置自己開麥克風收環境音上傳，橋接辨識出亂碼長句送 Hermes
   並播回覆，待命狀態被弄亂（3 分鐘提醒因此沒反應）。且裝置原本
   忽略伺服器送的 listen start/stop。v3 改為：`tts_stop` 一律回
   IDLE 待命；`protocol.lua` 轉發伺服器 listen start/stop，
   runtime 收到 start 才進 LISTENING（喚醒 ack 後、追問、口頭批准
   回答由橋接明確重開）、stop 回 IDLE。橋接端同步加武裝閘門：
   只接受喚醒觸發的聆聽窗口，待命時裝置自動 `listen start`
   直接抑制（音訊丟棄、不 STT、不送 Hermes；`mode=manual`
   手動按鍵一律接受）。兩邊任一邊更新都能擋住誤觸發，
   都更新時裝置連環境音都不再上傳。

橋接端配合：`/notify` 的 `queue_if_offline` 修正一併納入
（Hermes HTTP 推送帶 `{"urgent":true,"queue_if_offline":true}` 時，
離線回 202 + Telegram 保底 + 排隊；常駐後裝置通常在線，直接出聲）。
橋接提醒排程本來就走 `queue_if_offline=True`。

## 部署（使用者執行）
部署包 `wakeword/resident-notify-v3.zip`（runtime.lua +
playback_session.lua + protocol.lua + README）。
1. DevTools 備份裝置 `/sd/apps/xiaozhi/runtime.lua`、
   `playback_session.lua`、`protocol.lua`（還原用）。
2. 上傳部署包三個 .lua 蓋 `/sd/apps/xiaozhi/` 同名檔案。
3. 重開小智 App。橋接 log 應看到 device connected（不用先喚醒）。
4. NAS 橋接 `git pull && docker compose up -d --build asurada-bridge`
   （含待命自動收音抑制；只更新橋接也能先擋誤觸發）。
5. 測：喊「Hey 阿斯拉」說「3分鐘後提醒我喝水」，回待命後不應
   再自己收音回話；3 分鐘後應自己出聲「提醒你喝水」並顯示字幕。

還原：備份的官方三個檔案蓋回、重開 App。
官方 App 更新後三個檔案被覆蓋，提醒又會變回離線排隊/只出字幕/
自動收音；重跑 `python3 scripts/resident_patch.py <app目錄>`
（一次 patch 三檔）再上傳即可（patch 錨點對不上會直接報錯，
不會產出半套檔案）。

## 風險
- v1 真機已驗證：待命連線保持、提醒準時到達並顯示字幕；
  出聲為 v2 修復點，待真機確認。待命 WS 常駐下喚醒流程
  （wake 時通道已開，直接進 LISTENING）、長時間連線穩定性需實測。
- 裝置離開小智 App（切其他 App）時連線仍會斷，提醒走 Telegram 保底
  + 重連補播；常駐只在小智 App 前景待命時有效。
- 耗電略增；麥克風待命不上傳（wake 模式本機擷取，與原本相同）。

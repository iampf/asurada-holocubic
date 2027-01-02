# asurada-bridge

HoloCubic 阿斯拉的內網橋接服務。裝置端跑官方小智（XiaoZhi）Service App，
以小智 WebSocket 協定串流 Opus 音訊到這裡；橋接負責：

```
裝置 Opus → 解碼 → faster-whisper STT（本機）→ Hermes API（阿斯拉人格覆寫）
        → 回覆拆分（摘要口頭唸、全文丟 Telegram）→ edge-tts → Opus → 裝置播放
```

另有 HTTP `POST /notify` 供 Hermes 主動播報（提醒、任務完成），
安靜時段 23:00–08:00（Asia/Taipei）非緊急通知排隊到早上。

錄音不存檔，只 log 辨識出的文字。所有密鑰走環境變數。

## 快速開始（Docker，與 Hermes 同一個 compose）

在既有 Hermes 的 `docker-compose.yml` 加一個 service（橋接經 compose 內部
網路連 `hermes-agent:8642`，Hermes API 不必 publish 到內網）：

```yaml
services:
  asurada-bridge:
    build: ./asurada-holocubic/bridge   # 或改用 image
    container_name: asurada_bridge
    restart: always
    env_file:
      - ./bridge.env                    # 參考 .env.example，勿 commit
    ports:
      - "8765:8765"                     # HoloCubic WebSocket
      - "8766:8766"                     # /notify（只給內網）
    volumes:
      - bridge-cache:/cache             # whisper 模型快取
      - ./asurada-holocubic/hermes/persona.md:/app/persona.md:ro
    environment:
      - PERSONA_PATH=/app/persona.md
volumes:
  bridge-cache:
```

Hermes 那邊要先啟用 API server：在 Hermes 的 `.env` 加
`API_SERVER_ENABLED=true`、`API_SERVER_KEY=<16 字元以上隨機字>`、
`API_SERVER_HOST=0.0.0.0`（容器內），重啟 gateway 後 log 應出現
listening on 8642。橋接的 `HERMES_API_KEY` 要跟它一致。

裝置端小智 App 的伺服器設定指向 `ws://<NAS 內網 IP>:8765/`，
token 填 `DEVICE_TOKEN` 的值。

## 本機開發 / 測試

```bash
python3 -m venv .venv && .venv/bin/pip install websockets httpx opuslib edge-tts pytest
# faster-whisper 只在 STT_BACKEND=whisper 時才需要
STT_BACKEND=mock TTS_BACKEND=mock .venv/bin/python app.py
.venv/bin/python -m pytest tests/ -q
```

Opus 需要系統 libopus：Debian/Ubuntu `apt install libopus0`（Dockerfile 已含）。
沒有 libopus 時程式會降級成 raw PCM 直通並 log 警告——只能開發測試，
真機聽不懂，正式部署務必裝。

## 環境變數

| 變數 | 預設 | 說明 |
|---|---|---|
| `BRIDGE_HOST` / `BRIDGE_PORT` | `0.0.0.0` / `8765` | 裝置 WebSocket |
| `NOTIFY_PORT` | `8766` | HTTP /notify |
| `DEVICE_TOKEN` | （空=不驗證） | 裝置連線 token（Bearer 或 X-Device-Token） |
| `NOTIFY_TOKEN` | （空=不驗證） | /notify 的 `X-Notify-Token` |
| `HERMES_BASE_URL` | `http://hermes-agent:8642` | Hermes API 位址 |
| `HERMES_API_KEY` | （必填） | 對應 Hermes `API_SERVER_KEY` |
| `HERMES_TIMEOUT_S` | `180` | Hermes 呼叫逾時 |
| `STT_BACKEND` | `whisper` | `whisper` 或 `mock` |
| `WHISPER_MODEL` | `base` | tiny/base/small/medium，依 NAS CPU 選 |
| `WHISPER_LANGUAGE` | `zh` | 辨識語言 |
| `TTS_BACKEND` | `luroufan` | `luroufan` 本機台灣腔低沉男聲（預設，不上雲，失敗自動 fallback piper-tw）；`piper-tw` 本機台灣腔 Piper；`piper` 本機 zh_CN 男聲；`edge` 微軟雲端 zh-TW 男聲（文字上雲）；`mock` |
| `TTS_VOICE` | `zh-TW-YunJheNeural` | Edge 雲端聲音（zh-TW 男聲） |
| `TTS_EDGE_FALLBACK` | `false` | 本機 TTS 失敗時是否允許改用雲端 Edge（文字上雲） |
| `PIPER_VOICE` | `zh_CN-chaowen-medium` | 本機 Piper 聲音（chaowen 男聲；`zh_CN-huayan-medium` 為原女聲） |
| `TTS_PITCH_SEMITONES` | （自動） | 音高半音；不設時依引擎自動（luroufan 天生低沉 0，piper-tw 女聲底 -4 轉年輕男聲，chaowen/Edge -1.5），設值強制覆寫，0 原聲 |
| `TTS_ROBOT` | `0.35` | 機械感強度 0–1（0 關閉） |
| `TTS_SPEED` | `0.95` | 語速（<1 較沉穩緩慢，1 原速） |
| `TTS_ECHO` | `0.25` | 駕駛艙共鳴/電子空間感 0–1（0 關閉） |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | （空=跳過） | 長答案全文送 Telegram |
| `PERSONA_PATH` | `../hermes/persona.md` | 阿斯拉人格稿，讀不到用內建預設 |
| `APPROVAL_TIMEOUT_S` | `10` | 口頭批准等待秒數，逾時自動拒絕 |
| `LISTEN_TIMEOUT_S` | `5` | 喚醒後無語音多久靜默回待命 |
| `FOLLOW_UP_LISTEN` | `false` | 回覆後是否重開麥克風等追問（預設直接回待命） |
| `SILENCE_STOP_S` | `1.2` | 靜默多久自動結束收音 |
| `BRIDGE_TIMEZONE` | `Asia/Taipei` | 每日 session 與安靜時段時區 |

台灣腔說明：預設 `luroufan` 用 luroufan-tts v4.5 男聲（台灣腔原生、天生低沉約 104Hz、中英夾雜，Apache-2.0；資產約 9MiB 於 image 建置時以 sha256 pin 下載，Node WASM sidecar 本機合成，24kHz 重採樣 16kHz，失敗自動 fallback `piper-tw`）。官方 Piper 只有 zh_CN 聲音（字正腔圓）；`piper-tw` 用社群台灣華語模型 `colafly/piper_zh_tw`（女聲底，首次啟動自動下載約 63MB 到快取 volume），再降調+機械感/共鳴 DSP 轉成低沉男聲，全程本機。想要最道地台灣男聲可改 `TTS_BACKEND=edge`（YunJhe），但文字會送微軟雲端，且 Edge 曾回 1006 拒絕連線、可用性不保證。BreezyVoice（聯發科台灣華語）品質最好但原版需 GPU/大記憶體，GGUF 量化版約 470MB 需另建 codec.cpp runtime，NAS 即時延遲未驗證，暫不採用。

## 行為說明

- **每日 session**：Hermes session id 用當日日期（`asurada-2026-12-30`），
  每天自動開新對話；長期記憶由 Hermes 自己跨 session 保留。
- **口頭批准**：Hermes 執行工具前發 `approval.request` 事件，橋接用 TTS
  問「要執行『…』，允許嗎？」，下一句語音回「允許/好/可以」放行，
  「不要/取消」或 10 秒沒回覆自動拒絕。
- **長答案**：人格稿要求模型輸出「摘要：…／全文：…」，橋接只唸摘要，
  全文經 Telegram Bot API `sendMessage` 送出（只發送、不 polling，
  不會跟 Hermes 搶訊息）。
- **待命行為**：喚醒後 `LISTEN_TIMEOUT_S`（預設 5 秒）內沒講話就靜默
  回待命，不播「沒聽清楚」；回覆播完直接回待命等下次喚醒，不再開
  追問窗口（要追問把 `FOLLOW_UP_LISTEN=true`）。辨識結果為空（只有
  噪音）同樣靜默回待命。橋接只接受喚醒觸發的聆聽窗口（喚醒 ack 後、
  追問、口頭批准回答；手動按鍵 `mode=manual` 一律接受）：官方 App
  在每次 TTS 結束後會自己進 LISTENING 收環境音上傳，待命時這種
  自動 `listen start` 直接抑制（回 `listen stop`、音訊丟棄），不辨識、
  不送 Hermes、不回話。裝置端常駐 patch v3 另讓 `tts_stop` 回 IDLE
  不再自動收音，兩邊配合最完整（見 `docs/resident-notify.md`）。
- **語音提醒**：簡單的相對時間提醒由橋接自己攔截排程，不經 Hermes
  （Hermes 沒有呼叫 /notify 的管道，交給它提醒會消失）。支援
  「幫我設定一個10分鐘的提醒」「10分鐘後提醒我喝水」「提醒我半小時後
  關火」「一個半小時後提醒我開會」「三分鐘後叫我起床」等說法（數字
  可中文可阿拉伯、秒/分鐘/小時、24 小時內）；橋接先回「好，10分鐘後
  提醒你」，到時出聲播報。注意官方小智 App 待命約 20 秒就主動關閉
  WebSocket（`session_idle_timeout_sec`，設定頁可改 10/20/30/60 秒，
  無法關閉、心跳也擋不住），所以幾分鐘後的提醒到時裝置幾乎必然離線：
  橋接會同時送 Telegram 訊息保底（用既有 bot token/chat id），並排隊
  在裝置下次喚醒重連後補播。絕對時間、
  週期性提醒不攔截，仍交 Hermes。提醒只存在記憶體，橋接重啟會遺失
  未到期的提醒。
- **主動播報**：`POST /notify`，header `X-Notify-Token`，
  body `{"text": "...", "urgent": false}`。裝置未連線回 503；
  安靜時段非 urgent 回 202 排隊，早上 8 點後裝置在線時補播。
  Hermes 推送提醒時 body 加 `"urgent": true, "queue_if_offline": true`：
  裝置離線（待命約 20 秒就斷線，提醒到時幾乎必然離線）改回 202，
  同時送 Telegram 保底並排隊，下次喚醒重連後補播，不會遺失。
- **Hermes fallback**：`/v1/runs` 不可用時自動改走
  `/v1/chat/completions`（帶 `X-Hermes-Session-Id`）；fallback 路徑
  沒有 approval 事件，工具批准只在 runs 路徑有效。

## 待真機驗證的協定假設

以下依公開小智協定與 Hermes 文件實作，尚未在真機/真 Hermes 上驗證：

1. 小智 hello 回覆格式：`{"type":"hello","transport":"websocket",
   "session_id":...,"audio_params":{...}}`，裝置是否要求額外欄位。
2. TTS 訊息序列 `tts start → sentence_start(text) → binary → tts stop`
   是否符合裝置端小智 Service 的預期（字幕顯示、播放結束判定）。
3. 裝置在 `listen start mode=auto` 時，是裝置自己 VAD 送 `listen stop`，
   還是等伺服器判斷靜默；橋接兩種都支援（靜默 1.2 秒自動停），
   但閾值（RMS 300）需真機調校。
4. 裝置送的 Opus frame 是否為 60 ms/16 kHz mono，以及 protocol version
   欄位（v1 binary 直接是 Opus；v2/v3 有 header 的版本未實作，
   若裝置預設 v3 需在設定改 v1 或補 header 解析）。
5. ~~TTS 播完後裝置是否自動重開麥克風~~ 已真機確認：會（官方
   `tts_stop` 處理一律進 LISTENING），且裝置忽略伺服器 listen
   start/stop。橋接已改為只接受喚醒武裝的窗口、抑制待命自動收音，
   口頭批准改由橋接主動重開窗口；裝置端常駐 patch v3 讓
   `tts_stop` 回 IDLE 並 honour 伺服器 listen start/stop。
6. Hermes `/v1/runs` 的 approval 回覆 body 格式：目前同時送
   `{"approved": bool, "decision": "approve"|"deny"}`，需對真 Hermes 確認。
7. `approval.request` 事件的描述欄位名稱（目前依序取
   `description`/`preview`/`tool`）。
8. 裝置 token 傳遞方式（Authorization Bearer header）是否與小智 App
   設定頁的 token 欄位一致。

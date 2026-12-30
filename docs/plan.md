# 阿斯拉 × HoloCubic × Hermes 完整計畫 v1（待確認）

日期：2026-12-30
狀態：計畫討論中，尚未開始開發

## 目標

- 對 HoloCubic 說喚醒詞（理想：「Hey 阿斯拉」）即可語音對話。
- 後端 AI 是內網既有的 Hermes Agent，保留之前在 Telegram 溝通累積的記憶與上下文。
- 阿斯拉有自己的人格與短回覆風格，不照 Telegram 的長篇回覆方式說話。
- 新開一個 GitHub repo 管理本專案（裝置端 App + 內網橋接服務 + Hermes 設定範本）。

## 已查證的事實（2026-12-30）

### HoloCubic 裝置端

- ClocTeck 3.2 吋版：ESP32-S3、320×240、Wi-Fi/BLE、傾斜+Home 輸入、USB-C 供電，Lua/LVGL/C++ Host SDK，App 放在 SD 卡 `/sd/apps/<app-id>/`，Launcher 重新掃描後出現。
- 官方 App 庫 `clocteck/holocubic-apps` 已有完整的小智（XiaoZhi）語音助手，有前景 App 版與背景 Service 版（`kind = service`、`autostart_service = true`，可在其他 App 前景時待命喚醒，浮動 UI）。
- 裝置有麥克風與喇叭：小智 App 本機跑 WakeNet9s 喚醒模型，喚醒後以 Opus（16kHz mono、60ms frame）經 WebSocket 串流到伺服器，伺服器回 Opus TTS 音訊播放；半雙工（說話時不能插話打斷，沒有回聲消除），可用按鍵/網頁取消播放。
- 內建喚醒詞只有兩個現成模型：「你好小智」（`wn9s_nihaoxiaozhi`）與「Hi ESP」（`wn9s_hiesp`）。「Hey 阿斯拉」沒有現成模型。
- 小智 App 的伺服器位址可設定（`/sd/data/xiaozhi/config.json` 的 `websocket.url` + token），協定是公開的小智 WebSocket 協定（hello / listen / stt / tts 訊息 + Opus binary frame）。這代表可以把後端換成自架的內網服務，不必用小智雲端。
- 部署方式：裝置連 Wi-Fi 後在 Settings 看 IP，瀏覽器開 `http://<IP>/devtools/` 上傳檔案到 `/sd/apps/<app-id>/`，或用韌體檔案 API `PUT /api/system/fs/upload?path=...`（單檔上限 64MB），或直接把 SD 卡拔下來複製。DevTools/檔案 API 無認證，只能在可信任內網使用。

### Hermes 端

- Hermes Agent（Nous Research）gateway 除了 Telegram 等平台，還有 OpenAI 相容的 HTTP API server（預設 `127.0.0.1:8642`，`POST /v1/chat/completions`，可用 `X-Hermes-Session-Id` 維持 session 連續性），但預設未啟用，需要在 config 開啟並設定 API key；要讓 HoloCubic 連到，需綁內網 IP 並做好認證，不要暴露到網際網路。
- 同一個 profile 內，長期記憶（`memories/MEMORY.md`、`USER.md`）跨平台共用；但 Telegram 對話與 API 對話是不同 session，逐字對話歷史不會自動互通。
- 人格有三種做法：
  1. 同 profile + 每則請求附加「阿斯拉模式」人格覆寫（system 指示：短句、阿斯拉口吻、長答案先給摘要）。記憶完全共用，實作最簡單。← 建議
  2. `/personality` 自訂 preset，只影響該 session。
  3. 克隆一個 asurada profile（自己的 SOUL.md），但記憶與 Telegram 分家，需要額外同步機制，會逐漸不一致。
- Hermes 本身有 voice mode（STT：local faster-whisper / Groq / OpenAI；TTS：Edge 免費 / ElevenLabs / OpenAI 等），但那是給 Telegram 語音訊息與 CLI 用的；HoloCubic 這條路需要橋接服務自己做 STT/TTS，或重用 Hermes 的 provider 設定。

## 建議架構

```
你說「Hi ESP / Hey 阿斯拉」
        │
HoloCubic（阿斯拉 Service，背景常駐）
  本機喚醒 → Opus 串流 (WebSocket, 內網) → 顯示阿斯拉眼睛動畫+字幕
        │
內網橋接服務 asurada-bridge（跑在 Hermes 同一台主機）
  小智協定伺服器 → STT（faster-whisper 本機 或 Groq）
                 → Hermes API :8642（阿斯拉人格覆寫 + 固定 session + 回覆長度上限）
                 → TTS（Edge zh-TW 男聲起步）→ Opus 回傳裝置播放
        │
Hermes Agent（既有，Telegram 照常使用，記憶共用）
```

為什麼加橋接層而不是裝置直連 Hermes API：裝置端講的是小智 Opus 協定，Hermes API 講的是文字 chat completions，中間需要有人做協定轉換、STT、TTS、人格覆寫與長度控制。橋接層也讓裝置端 App 幾乎不用改小智的音訊核心，只改 UI、人格呈現與預設伺服器位址。

## 喚醒詞三條路（需你選）

1. **先用「Hi ESP」上線**（建議第一期）：零額外開發，喚醒後他自稱阿斯拉。缺點是喚醒詞跟角色無關。
2. **自訂喚醒詞研發**（第二期）：ESP-SR 的 MultiNet 可用拼音自訂命令詞（如 `hei a si la`），或訓練 microWakeWord 模型再包成 `.so` 模組。需要編譯 ESP-IDF 動態模組、調閾值、測誤喚醒率，是獨立的研發工作量，成功率要實測才知道。
3. **常時串流到內網做關鍵字偵測**：裝置一直把音訊送到橋接服務做 VAD+STT 比對「阿斯拉」。最靈活但等於房間裡有常開麥克風串流，隱私與耗電/頻寬代價最高，不建議。

## 開發階段

### 階段 0：裝置驗證（你操作，我給步驟）
- HoloCubic 連上家裡 Wi-Fi，記下 IP 與韌體版本。
- 從官方 App 庫裝小智 Service，實測：喚醒「你好小智」、麥克風收音距離、喇叭音量、背景待命是否影響其他 App。
- 目的：先證明音訊鏈路在你的機器上是好的，再投入開發。

### 階段 1：橋接服務 MVP（文字版先通）
- 在 Hermes 主機啟用 API server（綁內網、設 API key），用 curl 驗證 `/v1/chat/completions`。
- 寫 asurada-bridge：小智協定 WebSocket 伺服器 + STT + Hermes 呼叫（人格覆寫、session、長度上限）+ TTS + Opus 編碼。
- 先用電腦模擬裝置端（送一段錄音檔）驗證整條鏈路與延遲，再接真機。

### 階段 2：裝置端阿斯拉 App
- 以小智 Service 為基底改：名稱/圖示、阿斯拉眼睛動畫（待命呼吸、聆聽、思考、說話四種狀態，沿用之前阿斯拉之眼的設計語言）、字幕顯示、預設指向內網橋接位址、設定頁（橋接 IP、token、音量、喚醒詞選擇）。
- 打包成可上傳的 App 目錄，附部署腳本（DevTools API 一鍵上傳+重新掃描）。

### 階段 3：人格與對話體驗調校
- 阿斯拉人格稿：口吻、稱呼你的方式、回覆長度（建議語音 1–3 句、約 15 秒內）、長任務處理（先口頭摘要，完整內容丟 Telegram）、追問免喚醒的聆聽窗口（建議回覆後 8–10 秒內可直接接話）。
- 實測延遲：喚醒→開始說話的目標 < 3 秒（STT/Hermes/TTS 分段計時，太慢就換 provider 或串流 TTS）。

### 階段 4：安全與權限
- 語音等於房間裡任何人都能下令給 Hermes。決定阿斯拉能用的工具範圍：純聊天/查詢 vs 完整 Hermes 工具（檔案、terminal、排程）。危險操作要語音確認或一律轉 Telegram 確認。
- 橋接服務 token 認證、只綁內網、log 保留政策（錄音是否存檔，預設不存）。
- HoloCubic DevTools 無認證：確認只在可信任內網，必要時路由器隔離。

### 階段 5（可選）：自訂喚醒詞「Hey 阿斯拉」
- MultiNet 拼音方案或 microWakeWord 訓練，二選一實測後決定。

## Repo 規劃（你開 repo 後我來建內容）

建議名稱：`asurada-holocubic`，**private**（含內網位址範本與人格稿，token 一律走環境變數不進 repo）。

```
asurada-holocubic/
  README.md                # 架構、安裝、部署步驟
  device-app/              # HoloCubic App（package/ 內容，部署到 /sd/apps/asurada/）
  bridge/                  # 內網橋接服務（Python，systemd/docker 擇一）
  hermes/                  # Hermes 設定範本（api_server 開啟方式、人格覆寫稿）
  docs/                    # 部署手冊、疑難排解、喚醒詞研發筆記
  scripts/deploy-device.*  # 一鍵上傳 App 到裝置
```

注意：你的 GitHub 授權目前只綁 `mini-game-arcade` 一個 repo。新 repo 建好後，需要你在 GitHub App 設定裡把新 repo 加進授權範圍，我才能批次推送（一次 commit 一次允許，照舊規矩）。

## 你自己把 App 上到 HoloCubic 的步驟（之後會附在 repo 手冊）

1. HoloCubic 連 Wi-Fi，Settings 裡看裝置 IP（建議在路由器做 DHCP 保留，IP 不變）。
2. 電腦瀏覽器開 `http://<裝置IP>/devtools/`。
3. 在檔案管理建立 `/sd/apps/asurada/`，把 App 包的檔案全部上傳進去（或跑 repo 裡的部署腳本自動上傳）。
4. 回 Launcher 重新掃描 App，阿斯拉會出現在列表；Service 版會在開機後自動背景待命。
5. 開阿斯拉設定頁填橋接服務位址與 token（或部署時已寫好 config 就跳過）。
6. 說喚醒詞測試。更新 App 時重跑部署腳本覆蓋檔案即可，不用拔 SD 卡；SD 卡直拷是備用方案。

## 待你確認的問題

見聊天訊息的問題清單（喚醒詞路線、Hermes 主機環境、STT/TTS 選擇、人格細節、工具權限、顯示與待命方式、repo 名稱與公開/私有、主動播報需求）。

## 2026-12-30 使用者決策（v1.1）

1. 喚醒詞：第一期先用現成模型，之後再開發「Hey 阿斯拉」（唸中文「阿斯拉」）。
   架構上喚醒是裝置端獨立模組，橋接/Hermes 不受影響，之後換模型屬裝置端更新；
   風險只在自訂模型本身的辨識率/誤喚醒率需實測調校。
2. Hermes 跑在 NAS 的 Docker Compose（image: nousresearch/hermes-agent:latest，
   container hermes_tg_bot，HERMES_HOME=/workspace/.hermes，gateway run），與 HoloCubic 同內網。
   目前 compose 只 publish 5900/5901，未 publish 8642；.env 內容未提供，API server 是否已啟用未知。
   建議：橋接服務作為同一 compose 的第二個 service，經 compose 內部網路連 hermes-agent:8642，
   Hermes API 不必 publish 到內網；只 publish 橋接的 WebSocket port 給 HoloCubic。
   API server 啟用方式：在 .env 加 API_SERVER_ENABLED=true、API_SERVER_KEY=<16字元以上隨機>、
   API_SERVER_HOST=0.0.0.0（容器內），重啟 gateway 後 log 應出現 listening on 8642。
3. STT 先用本機（橋接容器內 faster-whisper，模型大小依 NAS CPU 實測，base/small 起步）。
4. 長答案：口頭摘要 + 全文丟 Telegram（橋接用既有 bot token 只做 sendMessage，不做 polling，不會跟 Hermes 搶訊息）。
5. 完整工具可用，但執行前要使用者口頭允許：橋接走 Hermes /v1/runs + approval 流程，
   阿斯拉口頭念出待批准動作，使用者在聆聽窗口內說「允許/不要」才放行，逾時自動拒絕。
6. 背景常駐喚醒，待命畫面要動畫（阿斯拉眼睛呼吸/旋轉）。
7. 追問聆聽窗口 10 秒。Session 重置策略待使用者選（見聊天說明，建議每日凌晨重置+口頭「忘掉剛才」手動重置）。
8. 要主動出聲（橋接提供內網 /notify 端點供 Hermes 任務完成/提醒呼叫；安靜時段預設 23:00–08:00 只播緊急，待確認）。
9. Repo 名稱 asurada-holocubic，public 可接受；token/IP/個人設定一律不進 repo，只放 example 範本。
10. 錄音不存檔，只留文字 log。

### compose 觀察（提醒，不需立即處理）
- entrypoint heredoc 裡 `default: ""gemini-3.5-flash-lite` 有多餘引號；因 config.yaml 已存在不會重跑，
  但若日後刪掉 config 重建會產生壞設定，建議順手修掉。
- image 用 latest：Hermes 更新可能改 API 行為，建議橋接上線後把版本釘住（compose 註解已有 0.23.1 範例）。

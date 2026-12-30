# 阿斯拉 × HoloCubic × Hermes

把《閃電霹靂車》的阿斯拉（Asurada）搬到桌面上的 HoloCubic 立方體：
喊喚醒詞就能語音對話，後端是內網自架的 Hermes Agent，
保留 Telegram 對話累積的長期記憶，但用阿斯拉自己的人格與短回覆風格說話。

## 架構

```
你說喚醒詞（第一期 Hi ESP，之後 Hey 阿斯拉）
        │
HoloCubic（背景 Service 常駐喚醒，阿斯拉眼睛動畫）
  本機喚醒 → Opus 音訊串流 (WebSocket, 內網)
        │
bridge/ 橋接服務（NAS Docker，與 Hermes 同 compose 網路）
  小智協定伺服器 → 本機 STT (faster-whisper)
                 → Hermes API (人格覆寫 + 每日 session + 工具口頭批准)
                 → TTS (Edge zh-TW) → Opus 回傳裝置播放
  長答案：口頭摘要 + 全文送 Telegram
  主動播報：POST /notify（安靜時段 23:00–08:00 只播緊急）
        │
Hermes Agent（既有，Telegram 照常，長期記憶共用）
```

## 目錄

- `bridge/` — 內網橋接服務（Python，Docker）
- `device-app/` — HoloCubic 裝置端 App（以官方小智 Service 為基底改造）
- `hermes/` — Hermes 設定範本（API server 開啟、compose 片段、人格稿）
- `docs/plan.md` — 完整計畫與決策紀錄
- `docs/deploy.md` — 部署手冊（裝置上傳、橋接上線、驗證步驟）
- `scripts/deploy-device.py` — 一鍵把 App 上傳到 HoloCubic

## 設計原則

- **密鑰不進 repo**：token、內網 IP、Telegram chat id 一律走 `.env`，repo 只放 `.env.example` 佔位符。
- **Hermes API 不暴露內網**：橋接與 Hermes 在同一 compose 網路，8642 不 publish。
- **錄音不存檔**：只留文字 log。
- **工具要口頭批准**：Hermes 執行工具前，阿斯拉先口頭詢問，10 秒內沒允許就自動拒絕。
- **Session 每日重置**：對話上下文每天開新，長期記憶保留。

## 狀態

開發中。第一期目標：Hi ESP 喚醒 → 橋接 → Hermes → 語音回覆全鏈路跑通。
自訂喚醒詞「Hey 阿斯拉」為第二期（裝置端模型替換，不影響橋接與人格）。

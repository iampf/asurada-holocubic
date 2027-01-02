# 部署手冊

## 1. Hermes 開啟 API server

在 Hermes 的 `.env` 加上（key 自己產，16 字元以上）：

```
API_SERVER_ENABLED=true
API_SERVER_KEY=<random-32-chars>
API_SERVER_HOST=0.0.0.0
```

重啟 hermes-agent 容器，log 出現 `API server listening on http://0.0.0.0:8642` 即成功。
8642 不要 publish 到內網，橋接走 compose 內部網路。

## 2. 橋接服務上線

1. 把本 repo 放到 NAS 上 Hermes compose 旁邊（路徑對照 `hermes/compose-snippet.yml`）。
2. 複製 `bridge/.env.example` 為 `bridge/.env`，填入 Hermes API key、
   Telegram bot token 與 chat id、notify token。
3. 把 `hermes/compose-snippet.yml` 的 service 併入 compose，`docker compose up -d asurada-bridge`。
4. 看 log 確認橋接啟動、Whisper 模型載入完成。
5. TTS 預設 `luroufan`（台灣腔低沉男聲+機械感）：image 建置時會下載
   pin 版資產約 9MiB（需建置當下可連外網，之後全程本機合成）；
   舊 `.env` 若有 `TTS_BACKEND=piper-tw` 或 `TTS_PITCH_SEMITONES`
   覆寫要拿掉。luroufan 失敗會自動 fallback Piper 台灣腔。

## 3. HoloCubic 裝置端

1. 裝置連上家裡 Wi-Fi，Settings 裡看 IP（建議路由器做 DHCP 保留）。
2. 先裝官方小智 Service 驗證音訊鏈路（階段 0），喚醒詞選 Hi ESP。
3. 官方小智若卡在雲端配對身份（連大陸 tenclass 伺服器激活），不用理它：
   開 `http://<裝置IP>/xiaozhi-service/` 設定頁把伺服器改成橋接位址；
   設定頁被擋住就用 DevTools 編輯 `/sd/data/xiaozhi/config.json`，
   WebSocket URL 填 `ws://<NAS-IP>:8765`、OTA URL 改 `http://<NAS-IP>:8766/xiaozhi/ota/`
   （橋接會回覆 OTA 檢查且不要求配對），存檔後重開 Service。
4. 阿斯拉 App 就緒後：瀏覽器開 `http://<裝置IP>/devtools/`，
   把 App 檔案上傳到 `/sd/apps/asurada/`，或跑：
   `python3 scripts/deploy-device.py <裝置IP> device-app/package`
5. 回 Launcher 重新掃描，開阿斯拉設定頁填橋接位址 `ws://<NAS-IP>:8765` 與 token。
6. 說「Hi ESP」測試；更新 App 時重跑部署腳本覆蓋即可，不用拔 SD 卡。

## 4. 驗證清單

- [ ] 喚醒後眼睛切聆聽狀態，說話有字幕
- [ ] 回覆延遲（喚醒到開口）量測，目標 < 3 秒
- [ ] 長答案只唸摘要、全文到 Telegram
- [ ] 工具執行前口頭詢問，說「不要」或不回應都不執行
- [ ] 喚醒後 5 秒沒講話靜默回待命（不播「沒聽清楚」）
- [ ] 回覆播完直接回待命等下次喚醒（追問需 `FOLLOW_UP_LISTEN=true`）
- [ ] 說「幫我設定一個10分鐘的提醒」，到時 Telegram 收到提醒、裝置下次喚醒補播（官方 App 待命約 20 秒自動斷線，屬正常行為；設定頁自動休眠可改 60 秒）
- [ ] 主動播報 /notify 可用，安靜時段非緊急不播
- [ ] 斷網/橋接重啟後裝置自動重連

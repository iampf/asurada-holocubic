# 裝置端 App（HoloCubic）

以官方 `clocteck/holocubic-apps` 的小智 Service（`xiaozhi-service`）為基底改造：
保留本機喚醒（第一期 Hi ESP）、麥克風 Opus 串流、喇叭播放與背景常駐，
換上阿斯拉的眼睛動畫 UI 與預設橋接伺服器位址。

## 待辦

- [ ] 階段 0：在真機裝官方小智 Service，驗證喚醒/收音/播放，記錄韌體版本與裝置 IP
- [ ] 確認官方 App 授權條款，決定直接改版打包或以腳本抓取上游再套用 patch
- [ ] 阿斯拉眼睛四狀態動畫：待命（呼吸/旋轉）、聆聽、思考、說話
- [ ] 設定頁：橋接位址、token、音量、喚醒詞選擇
- [ ] 打包 `package/`（app.info、main.lua、圖示、喚醒模型）與部署驗證
- [ ] 第二期：自訂喚醒詞「Hey 阿斯拉」（MultiNet 拼音或 microWakeWord）

## 部署方式（摘要，詳見 docs/deploy.md）

裝置連 Wi-Fi 後在 Settings 看 IP，瀏覽器開 `http://<IP>/devtools/`
上傳到 `/sd/apps/asurada/`，回 Launcher 重新掃描；
或跑 `scripts/deploy-device.py <裝置IP>` 自動上傳。
DevTools 無認證，只能在可信任內網使用。

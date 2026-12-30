# 裝置端 App（HoloCubic）— 阿斯拉眼睛

## 做法（2026-12-30 真機語音迴路打通後實作）

官方小智 Service 的 UI 是**可插拔 style**：設定裡的浮動樣式名稱對應到
`/sd/apps/xiaozhi-service/ui/<name>.lua`，由 `ui/driver.lua` 載入，
style 只要實作 `new(cfg)` 回傳含 `setup/stop/on_state/set_emotion/
set_chat_message/set_status/show_notification/alert/clear_chat_messages`
等方法的物件即可（狀態事件：idle/listening/speaking/connecting/
fatal_error；思考狀態以 emotion="thinking" 傳入）。

因此阿斯拉眼睛是一個**原創的 UI style 檔** `package/ui/asurada.lua`：
全螢幕 320×240 Service Canvas，中央四顆綠燈繞中心旋轉、左右紅燈，
四狀態動畫（待命緩旋呼吸／聆聽快旋＋半徑脈動／思考最快旋／
說話亮度與半徑律動），底部顯示字幕。喚醒（Hi ESP）、收音、播放、
設定頁、橋接連線全部沿用官方 Service，不改任何官方程式碼。

## 授權結論

`clocteck/holocubic-apps` repo 內**沒有 LICENSE 檔**，README 等文件也未
聲明授權條款，預設為保留所有權利。因此不把官方程式碼（改版或原版）
複製進本 public repo；本目錄只有我們原創的 style 檔，部署時放進裝置上
既有的官方 Service 目錄即可，不涉及再散布。

## 部署步驟

1. 上傳 style 檔到裝置（擇一）：
   - 腳本：`python3 scripts/deploy-device.py <裝置IP> device-app/package xiaozhi-service`
     （會把 `ui/asurada.lua` 上傳到 `/sd/apps/xiaozhi-service/ui/`，
     不覆蓋其他官方檔案）
   - 或瀏覽器開 `http://<裝置IP>/devtools/`，手動把 `asurada.lua`
     放到 `/sd/apps/xiaozhi-service/ui/`。
2. 瀏覽器開 `http://<裝置IP>/xiaozhi-service/` 設定頁，
   「界面 → 浮動樣式」選 **asurada**（清單由 ui 目錄自動掃描，
   若沒出現先重新整理頁面），存檔。
3. 裝置畫面應切換為阿斯拉眼睛待命動畫；喊 Hi ESP 測四狀態。
4. 想切回官方畫面：設定頁浮動樣式改回 window/subtitle 即可，
   不用刪檔。

注意：全螢幕浮層會蓋住 Launcher 等前景畫面（待命眼睛即主畫面）；
HOME 鍵在對話中是取消對話。要用其他 App 時先從設定頁切回官方樣式。

## 預覽圖

`preview.png`：四狀態各一格（PIL 模擬渲染）。預覽機無中文字型，
字幕顯示為方框；真機使用 Service 內建字型，字幕正常。

## 待真機驗證

- [ ] style 是否出現在設定頁浮動樣式清單、選取後是否即時套用
- [ ] 全螢幕 Canvas acquire(0,0,320,240) 是否成功（log 看
      `[asurada] canvas acquire failed`）
- [ ] 四狀態切換時機：喚醒→聆聽、辨識中→思考、回話→說話、結束→待命
- [ ] 字幕中文字型與截斷長度（目前 24 字）
- [ ] 動畫幀率與 CPU 負擔（90ms timer 全螢幕重繪）
- [ ] HOME 行為、與其他前景 App 共存時的遮擋情況
- [ ] Lua 語法僅以 luaparser 靜態檢查通過，未在裝置 Lua 直譯器驗證

## 後續

- 第二期：自訂喚醒詞「Hey 阿斯拉」（MultiNet 拼音或 microWakeWord）
- 視真機效果調整燈光大小/速度/顏色與字幕位置

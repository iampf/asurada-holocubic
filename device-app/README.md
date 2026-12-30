# 裝置端 App（HoloCubic）— 阿斯拉金屬頭

## 做法

官方小智的 UI 是**可插拔 style**：前景版樣式在
`/sd/apps/xiaozhi/ui/<name>.lua`、背景 Service 浮動樣式在
`/sd/apps/xiaozhi-service/ui/<name>.lua`，由 `ui/driver.lua` 載入，
style 實作 `new(cfg)` 回傳含 `setup/stop/on_state/set_emotion/
set_chat_message/set_status/show_notification/alert/clear_chat_messages`
等方法的物件即可（狀態：idle/listening/speaking/connecting/
fatal_error；思考以 emotion="thinking" 傳入）。

阿斯拉 style（`package/ui/asurada.lua`）是原創程式：每幀先 blit
一張預先渲染的**金屬阿斯拉頭底圖**（320×240 RGB565，由
`make_base.py` 從屋主照片產生：裁切、去灰邊背景壓黑、鏡頭內圈
塗暗保留銀環），再即時畫鏡頭裡四顆旋轉綠燈（待命緩旋呼吸／
聆聽快旋／思考最快旋／說話律動／錯誤紅翼閃爍）與底部字幕（紅翼已亮在底圖裡，不再疊覆蓋）。前景版用 `lv_canvas_create` 全螢幕 canvas、Service 版
用 `service_ui.acquire`，同一份底圖與動畫邏輯。喚醒（Hi ESP）、
收音、播放、設定頁、橋接連線全部沿用官方小智，不改官方程式碼。

底圖 base64 內嵌在 `asurada.lua` 本身（單檔自足；裝置把 ui/ 下
每個 .lua 都當成一個樣式，底圖若獨立成 `asurada_base.lua` 會在
樣式清單多出一個黑畫面選項）。`asurada_base.rgb565` 為可選的
本地部署檔（裝置優先讀它、免解碼；GitHub 批次推送不支援二進位，
repo 不含此檔，沒有它也能靠內嵌底圖運作）。

重新產生底圖：`python3 device-app/make_base.py [照片路徑]`
（預設讀 `~/workspace/user/media_library/image/image-fc1d467c.png`）。

## 授權結論

`clocteck/holocubic-apps` repo 內**沒有 LICENSE 檔**，文件未聲明
授權條款，預設保留所有權利。因此不把官方程式碼複製進本 public
repo；本目錄只有原創 style 程式與屋主照片衍生的底圖，部署時放進
裝置上既有的官方小智目錄即可，不涉及再散布官方程式。

## 部署步驟（前景版小智，使用者目前的裝法）

1. 上傳 `asurada.lua` 到 `/sd/apps/xiaozhi/ui/`（可選再加
   `asurada_base.rgb565`），擇一：
   - 腳本：`python3 scripts/deploy-device.py <裝置IP> device-app/package xiaozhi`
     （上傳 `ui/asurada.lua` 與 `ui/asurada_base.rgb565`，
     不覆蓋其他官方檔案）
   - 或瀏覽器開 `http://<裝置IP>/devtools/` 手動放進該目錄。
   - **舊版殘留清理**：若裝置 ui/ 目錄裡還有舊的
     `asurada_base.lua`，用 DevTools 檔案管理把它刪除，否則樣式
     清單會多一個選了是黑畫面的 `asurada_base` 選項。
2. 瀏覽器開 `http://<裝置IP>/xiaozhi/` 設定頁，
   「界面 → 前台樣式」選 **asurada**（清單由 ui 目錄自動掃描，
   若沒出現先重新整理頁面），存檔。
3. 裝置上開小智 App，應看到金屬阿斯拉頭待命動畫；喊 Hi ESP
   測四狀態與字幕。
4. 切回官方畫面：設定頁前台樣式改回字幕模式即可，不用刪檔。

背景 Service 版同理：`asurada.lua`（+可選 rgb565）放 `/sd/apps/xiaozhi-service/ui/`，
設定頁選浮動樣式 asurada。注意全螢幕浮層會蓋住 Launcher；
HOME 鍵在對話中是取消對話。

## 預覽圖

`preview4.png`：底圖 + 綠燈的最終效果（640×480 放大）。
`base_head.png`：320×240 底圖本身。真機字幕使用小智內建字型。

## 待真機驗證

- [ ] 前景版 canvas blit 底圖是否成功（log 看
      `[asurada] base image not found` / `no canvas available`）
- [ ] 綠燈位置是否對準鏡頭中心、紅翼是否完整顯示（無覆蓋）
- [ ] 四狀態切換時機與字幕顯示
- [ ] 90ms 全螢幕 blit + 繪製的幀率與 CPU 負擔
- [ ] `lv_canvas_draw_rect` 簽名（已做 table/位置參數雙路 fallback）
- [ ] Lua 僅以 luaparse 靜態檢查通過，未在裝置直譯器驗證

## 後續

- 第二期：自訂喚醒詞「Hey 阿斯拉」（MultiNet 拼音或 microWakeWord）
- 視真機效果調整燈光大小/速度/顏色與字幕位置

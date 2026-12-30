# 「Hey 阿斯拉」喚醒詞 SDK 探路報告

查證日期：2026-12-30。來源：官方 repo `clocteck/holocubic-apps`（README_LUA.md、README_HOST_ABI.md、xiaozhi/src/wake/、xiaozhi/package/）、ClocTeck SDK 頁。

## 結論先講

**A 路線可行，而且比預期容易**：官方 xiaozhi 的喚醒本身就是一個開源的原生動態模組 `wake.so`（原始碼在 repo 裡），用 ESP-IDF + espressif/esp-sr 2.4.6 編譯、模型檔放 SD 卡、Lua 用 `require` 載入、麥克風 PCM 由 Lua `i2s.read()` 或模組內 capture worker 餵給 WakeNet。我們可以照同樣方式編一個 `asurada_wake.so`，把 WakeNet 換成 MultiNet 拼音命令詞 `hei a si la`（或並行），音訊不出裝置。

## 1. Lua SDK 麥克風/音訊擷取 API

有。`i2s` 模組（README_LUA.md）：

- `i2s.start(i2s_num, cfg[, callback])`、`i2s.stop(i2s_num)`、`i2s.read(i2s_num, size[, wait_ms]) -> string`、`i2s.write`、`i2s.mute`
- cfg 欄位：`mode`、`rate`、`bits`、`channel`、`format`、`buffer_count`、`buffer_len`、`data_out_pin`
- 官方範例 `xiaozhi/package/mic_diag.lua`：`i2s.start(0, {mode = i2s.MODE_MASTER | i2s.MODE_RX, format = i2s.FORMAT_I2S, channel = i2s.CHANNEL_ONLY_LEFT/RIGHT, ...})` 後 `i2s.read(0, need, 160)` 讀 PCM。
- wake.so README 明說設計意圖：「為了避免固件暴露專用 wake API，連續監聽可以由 Lua 用現有 `i2s.read()` 讀取 PCM，再呼叫 `wake.feed(pcm)`」，feed 格式 16kHz mono s16le。

## 2. 自訂原生模組 (.so)

完全開放，有正式 Host ABI 文件（README_HOST_ABI.md）：

- 模組放 app 的 `modules/`（xiaozhi 是放 package 根目錄 `wake.so`/`xiaozhi.so`），Lua 以絕對路徑 `require("/sd/apps/my_app/modules/stream.so")` 載入。
- ABI 版本 `MODULE_SDK_VERSION == 0x00030000`，需 export 四個 C 符號：`module_query_v1`、`module_create_v2`、`module_luaopen_v1`、`module_destroy_v1`；生命週期 query→create→luaopen→destroy→dlclose。
- Host API 分組含 `i2s`（begin/write/read/availableForWrite/flush/mute/end，「Audio input and output」）、`task`、`heap`（含 PSRAM）、`file/sd`、`socket/ws/http/mqtt`、`runtime`（worker→Lua callback）等。`audio` 分組是預留、PCM bridge 未接通，但 i2s 分組可用。
- 工具鏈：ESP-IDF（官方 wake 模組用 PlatformIO 帶的 framework-espidf，idf5.5）+ xtensa-esp32s3-elf-gcc，cmake + Ninja，target `so`。只需編模組、不需編主韌體。`module_abi.h` 是獨立標頭檔（repo `xiaozhi/src/module_abi.h`），不需韌體原始碼。
- 重要坑（官方 README 詳載）：ESP-SR 內部 `.text -> .mod_iram` 直接 call8 在 .so 連結時固化，linker script 必須把 `.iram1*` 合併進連續 `.text`、不要生成獨立 `.mod_iram`，否則 IllegalInstruction。官方 `wake_so.ld` 已處理好，照抄即可。

## 3. ESP-SR 模型檔組織

- 模型不進 flash 分區，放 SD 卡：`/sd/apps/xiaozhi/wake/wn9s_hiesp/` 與 `wn9s_nihaoxiaozhi/`，每模型三檔 `_MODEL_INFO_`、`wn9_index`、`wn9_data`（WakeNet9s 格式）。
- `sdkconfig.defaults`：`CONFIG_MODEL_IN_SDCARD=y` + `CONFIG_SR_WN_WN9S_NIHAOXIAOZHI=y`；`build_sd_models.ps1` 從 esp-sr component 複製模型目錄。
- wake.so 把 `libwakenet.a`、`libc_speech_features.a`、`libdl_lib.a`、`libhufzip.a`、esp-dsp/dl_fft 鏈入 .so；模型清單在模組內固定建構（`WakeNet9s_hiesp`/`WakeNet9s_nihaoxiaozhi` 二選一）。
- 換/加模型：WakeNet 模型是訓練好的固定詞，不能改詞；但同樣機制可鏈 MultiNet（esp-sr 的 `libmultinet.a` + mn7_cn 模型檔放 SD），命令詞以拼音字串在執行期加入（`esp_mn_commands_add`），這正是 `hei a si la` 的做法。ESP-SR 授權為 Espressif MIT（package 內附 ESP-SR-LICENSE.txt，限 Espressif 產品使用）。

## 4. 麥克風衝突與仲裁

- 官方 audio.lua 是獨占模型：「Exclusive native RX/Opus or TX/Opus; no simultaneous capture and playback」，wake capture 與 voice capture 由同一個 App 內部切換（capture_start/stop），沒有跨 App 麥克風仲裁文件。
- 意義：自訂喚醒模組**不能**和官方 xiaozhi App 同時搶麥克風。實作方式二選一：
  1. **取代 wake.so**：編自己的模組放進 `/sd/apps/xiaozhi/` 取代官方 wake.so（保持相同 Lua API：start/feed/capture_start/capture_read/stop 等），官方 App 其餘部分（Opus、協定、UI style）完全不動。這是最乾淨的路，衝突問題不存在。
  2. 自己寫整個 App/Service 接管麥克風與串流（工作量大、要重做協定）。
- 風險：官方 App 更新會覆蓋 wake.so，需在部署腳本重放；模組 API 若官方改版要跟著調整（audio.lua 呼叫介面已查證，見上）。

## 5. 可行性分級與下一步

**分級：可行（需實測辨識率）。** SDK、工具鏈、模型組織、麥克風 API 全是官方公開且有現成範例（wake.so 原始碼就是範本），不需逆向或韌體重編。

最小實測步驟：
1. 在本機裝 ESP-IDF 5.5 + xtensa 工具鏈，照 `xiaozhi/src/wake/` 原始碼原樣編出 wake.so，部署到裝置驗證載入與 selftest（證明工具鏈與 ABI 對版）。
2. 改 wake_module.c：鏈 MultiNet mn7_cn、模型檔放 SD `wake/mn7_cn/`、命令詞加 `hei a si la`（拼音，門檻可調），保持 Lua API 不變。
3. 取代裝置 wake.so，實測：喚醒率（不同距離/音量）、誤喚醒（電視、日常對話）、與 Hi ESP 對照；調門檻。
4. 部署腳本化：更新官方 App 後自動重放自訂模組。

預估工作量：步驟 1 約半天（工具鏈安裝是大頭，本機 VM 可裝）；步驟 2–3 約 1–2 天迭代。風險：MultiNet 拼音辨識率低於專用 WakeNet（「阿斯拉」三音節+hei 共四音節，長度足夠，通常可用）、誤喚醒需調門檻、官方 App 更新覆蓋模組、ESP-SR 模型檔授權限 Espressif 產品（本裝置符合）。

## 來源

- https://github.com/clocteck/holocubic-apps （README_LUA.md i2s 節、README_HOST_ABI.md、xiaozhi/src/wake/README.md、xiaozhi/package/audio.lua、mic_diag.lua、config.lua）
- https://clocteck.com/pages/holocubic-developers （SDK 總覽：Lua/LVGL/C ABI、modules/ .so）
- https://docs.espressif.com/projects/esp-sr/en/latest/speech_command_recognition/README.html （MultiNet 自訂命令詞）

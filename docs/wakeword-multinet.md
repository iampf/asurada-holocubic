# 「Hey 阿斯拉」MultiNet 喚醒模組

日期：2026-12-30。背景見 [wakeword-sdk-research.md](wakeword-sdk-research.md)、
[wakeword-build.md](wakeword-build.md)。

## 結果：已編出，待真機實測

| | 官方 wake.so | MultiNet 版 |
|---|---|---|
| 大小 | 154,912 bytes | 246,288 bytes |
| ABI export | module_query_v1 / module_create_v2 / module_luaopen_v1 / module_destroy_v1 | 相同四個 |
| 未定義符號 | 0 | 0 |
| 引擎 | WakeNet9s（你好小智 / Hi ESP） | MultiNet7 mn7_cn，命令詞 `hei a si la` |
| 模型檔 | wake/wn9s_*/（約數百 KB） | wake/mn7_cn/（mn7_data 2.66 MB + mn7_index + vocab + _MODEL_INFO_） |

Lua API 與官方完全相同（start/feed/feed_i2s/capture_start/capture_read/
capture_stop/selftest/info），官方 App 其餘部分不動。官方 Lua 傳入的
`model=wn9s_hiesp/wn9s_nihaoxiaozhi` 會被接受但忽略，一律跑 MultiNet
「Hey 阿斯拉」；`info()` 會回報 `engine=MultiNet7, phrase, threshold`。

## 命令詞寫法

MultiNet7 中文命令是無聲調拼音、空格分隔（見 esp-sr
`model/multinet_model/fst/commands_cn.txt` 範例格式），所以寫
`hei a si la`，不要加聲調數字。F 包起三條同時啟用（id 1/2/3，commands_cn.txt 與執行期 add 同步）：

- `hei a si la`（Hey 阿斯拉）
- `hai a si la`（唸「嗨阿斯拉」）
- `a si la`（只唸阿斯拉，三音節，誤喚醒風險較高）

## 門檻

`set_det_threshold` 預設 10%（F 包起；E 包 20% 要喊幾次才醒。越低越靈敏、
越容易誤喚醒）。調整方式：改 SD 上 `wake/threshold.txt`（整數百分比
1–99）再重開 App，不用換 wake.so；或改 `WAKE_DET_THRESHOLD_PCT` 重編，
或 Lua `wake.start({threshold=15})`（官方 audio.lua 目前不傳此欄位，
且 threshold.txt 存在時以檔案為準）。實測建議：誤喚醒升到 15–20，
喊不醒降到 5–8。偵測逾時 6 秒（WAKE_MN_DURATION_MS），
逾時自動 clean 重新聆聽。

## 部署（使用者執行）

部署包在 `wakeword/deploy-multinet/`：

```
deploy-multinet/
  wake.so                 -> /sd/apps/xiaozhi/wake.so
  wake/mn7_cn/_MODEL_INFO_ -> /sd/apps/xiaozhi/wake/mn7_cn/
  wake/mn7_cn/mn7_index
  wake/mn7_cn/mn7_data
  wake/mn7_cn/vocab
  wake/fst/commands_cn.txt -> /sd/apps/xiaozhi/wake/fst/
```

`wake/fst/commands_cn.txt` 必放（見下方 C 包 log 根因）：MultiNet7
`create()` 讀它建初始 FST，內容三行 `1,hei a si la` / `2,hai a si la` / `3,a si la`
（格式 `<id>,<拼音命令>`，esp-sr `model/multinet_model/fst/` 佈局），
由 `scripts/build-wake.sh` 產生，須與 patch 的 WAKE_PHRASE 同步。

步驟：

1. **先備份官方模組**：用 DevTools（`http://<裝置IP>/devtools/`）把
   `/sd/apps/xiaozhi/wake.so` 下載存好，或改名 `wake.so.official`。
2. 上傳部署包檔案到上表位置（DevTools 檔案管理，或
   `scripts/deploy-device.py` 類的 fs API PUT）。
3. 重開小智 App，喊「Hey 阿斯拉」測試；看橋接 log 是否出現
   wake detected。裝置 log 應有 `[wake.so] create MultiNet7 mn7_cn`。

## 還原

把備份的官方 `wake.so` 蓋回去、重開 App 即可（mn7_cn 目錄留著無害）。
官方 App 更新會覆蓋 wake.so，更新後需重放部署包。

## 重編

```
scripts/build-wake.sh ./wakeword multinet
```

腳本抓官方原始碼、套 `scripts/multinet_patch.py`（我們的修改）、編譯、
組部署包。官方程式碼不進 repo。

## 風險與未驗證

- **尚未真機驗證**：模組載入、模型從 SD 載入（get_static_srmodels 清單
  的 model_info 寫法是推測）、喚醒率/誤喚醒都需實測。
- MultiNet 辨識率通常低於專用 WakeNet；四音節長度足夠，但「hei」
  起頭與日常對話的碰撞要實測調門檻。
- mn7_data 2.66 MB 放 SD，載入時間與 PSRAM 佔用比 WakeNet 大。
- 官方 App 更新覆蓋 wake.so，需重放；官方若改 Lua API 需跟進。

## 2026-12-30 真機崩潰除錯紀錄

### 症狀

第一版 MultiNet 部署包（`wake.so` 246,288 bytes，SHA256
`70f3262129e15bdd5c06c0e5b0b9d186bf7dec7b590fb3aa6287feb964ede889`）
複製到裝置後，重開小智 App 直接重開機（20:32 回報）。還原官方附帶
`wake.so` 後正常（20:34）。尚未取得裝置 serial log，崩潰點（模組
載入 / `start` 初始化 / capture task 首次 `detect`）未知；以下為
靜態分析與防護修復，修復版待真機驗證，不宣稱已修好。

### 靜態驗證（已排除）

- 三個 `wake.so`（官方附帶 154,912 / 本機官方重編 171,936 /
  MultiNet 第一版 246,288 bytes）皆 Xtensa ELF32 DYN、無 `.dynamic`、
  dynsym 只有四個 ABI export 且函式大小相同、無未定義符號；
  relocation 全為 `R_XTENSA_RELATIVE`（526 / 526 / 747 條）。
- `mn7_cn` 四檔與 esp-sr 2.4.6 原檔逐 byte 相同
  （`mn7_data` 2,659,972、`mn7_index` 4,656、`vocab` 6,601、
  `_MODEL_INFO_` 158 bytes，內容 `MN7_v1_chinese_8_0.9_0.90`）；
  index 194 筆 × 24 bytes，size 總和恰為 data 大小。
- 模型路徑正確：MultiNet7 `create` 以 `%s/%s/mn7_%s`
  （base=`/sd/apps/xiaozhi/wake`、model=`mn7_cn`）開
  `mn7_index`/`mn7_data`，`vocab` 另開；自建 `srmodel_list_t`
  與 esp-sr SD 模式等價（`model_data=NULL` 正常），
  `_MODEL_INFO_` 格式無誤。`CONFIG_MODEL_IN_SDCARD=1`、
  `CONFIG_SR_MN_CN_MULTINET7_QUANT=1` 已確認。
- MultiNet API 用法符合 header/範例：
  `esp_mn_handle_from_name("mn7_cn")` → `create("mn7_cn", 6000)` →
  `esp_mn_commands_alloc` → `clear` → `add(1, "hei a si la")` →
  `update`（回 NULL 為成功）→ `set_det_threshold(0.20)`。
- PIC：`libmultinet.a`/`libfst.a` 中帶函式指標的
  `.rodata.esp_sr_multinet{5,6,7}_*`、`.rodata.element_{a,b}` 已改名
  `.data.*`；其餘 `.rodata.*` 為字串/常數表。`fdopen/fgets/fprintf/
  fwrite/rand/time` 未鏈入最終 ELF（map 查無），不存在與自訂
  `FILE*` shim 混用問題。feed 格式（16 kHz int16 chunk）與
  WakeNet 共用同一 capture 路徑，未改。

### 最可能根因（依可能性排序，未證實）

1. **`fread` shim 只做一次 host `file.read`**：host API 回傳
   `out_read`，允許短讀。WakeNet 最大模型 item 約 12.8 KB，
   MultiNet7 最大 item（`embedding`/`conv1d4_w`）約 156 KB，
   且 esp-sr 依序解析 `mn7_data` 194 個 item、不檢查 `fread`
   回傳值；任一短讀讓後續 item 全部錯位，`create` 內未檢查的
   cJSON/矩陣解析隨即崩潰。
2. **PSRAM 不足 / 大塊配置失敗**：權重約 2.66 MB 全載入 PSRAM，
   加執行期緩衝與 FST；`create` 對 cJSON item 不做 NULL 檢查，
   OOM 直接 dereference NULL 崩潰而非回錯誤。
3. **capture task stack 8192 不足**：官方 Lua 固定傳
   `task_stack=8192`（WakeNet 夠用）；MultiNet7 `detect` 呼叫鏈
   深得多，stack overflow 同樣表現為重開機。
4. **`wake_vformat` 不支援 `%f`**：MultiNet 會印
   `set det threshold to %f`、`time out:%.1f s`；舊 formatter 不消耗
   double 參數，後續 varargs 錯位（本例浮點都在最後，較不像主因；
   `%lld/%zu` 同樣只按 32-bit 讀）。
5. **assert/ESP_ERROR_CHECK 無限 delay**：MultiNet 若觸發 assert，
   舊 shim 只印一行就無限迴圈，可能被 watchdog 重開機，且不印
   檔案/行號。
6. 次要：`esp_mn_commands_free` 無條件呼叫（alloc 失敗或重複
   deinit 有 double-free 風險）、`strdup(NULL)`/`puts(NULL)` 崩潰、
   模型檔截斷未預檢。

### 修復版 0.5.1-multinet-debug（`scripts/multinet_patch.py`）

- `fread` 迴圈讀滿請求或 EOF/錯誤；短讀印 log；`fopen` 印路徑。
- 逐步 log（前綴 `[wake.so][mn-debug]`）：module create、init begin
  （模型/路徑/命令詞/四檔大小）、heap 快照（PSRAM free/largest、
  internal/default free）、handle、create begin/done、geometry、
  commands alloc/add/update、phrase ready、capture_start
  requested/effective stack、capture task start、first detect
  begin/done、deinit。
- 預檢不崩潰：模型檔大小（index 須為 24 的倍數、data ≥1 MB、
  vocab ≥1 KB、info ≥8 bytes）與 PSRAM free <3.6 MB 時回錯誤
  而非進入 `create`；iface 函式指標、geometry（16000 Hz、
  chunk 128–4096）、clear/add/update/threshold 回傳值逐項檢查。
- capture stack 下限強制 32768（PSRAM），不理官方 Lua 的 8192。
- `wake_vformat` 正確消耗 `%f/%e/%g`、`%lld/%zu`、`*` 寬度/精度。
- assert/ESP_ERROR_CHECK 印檔案:行號 函式: 運算式後才停駐。
- `commands_ready` 旗標防 double-free；`strdup/strncat/atof/
  esp_log_write/puts` 空指標防護。
- 產物：`wake.so` 252,632 bytes，SHA256
  `48b0fd9bc63f44ebe7956adf17bf753cf7cc894c4513f6861321762c411a00c9`；
  `.data` 0x29e8、`.rodata` 0x4c08、`.bss` 0x650、`.text` 0x33b6a；
  798 條 relocation 全 `R_XTENSA_RELATIVE`；四個 ABI export 大小
  不變；無未定義符號。

### 測試順序（先 A 後 B）

- **A** `wakeword/test-a-official-rebuild.zip`（84,495 bytes）：本機編的
  官方原版 `wake.so`（171,936 bytes，SHA256
  `2d648c29f949b5f3b34b29b8f9d0813b7003a5b3aa197d119fb1592d95e78782`）。
  只換 `wake.so`，重開 App 喊 Hi ESP/你好小智，驗證工具鏈產物
  能在真機載入。A 失敗就還原官方附帶版，不要測 B。
- **B** `wakeword/test-b-multinet-debug.zip`（2,275,409 bytes）：修復版
  MultiNet `wake.so` + `wake/mn7_cn/` 四檔。A 通過後才部署，喊
  「Hey 阿斯拉」，保存裝置 log 中所有 `[mn-debug]` 行；若仍
  重開機，最後一行 log 即崩潰點（判讀表在 B 包 README）。

還原方式不變：官方備份 `wake.so` 蓋回、重開 App
（`mn7_cn/` 留著無害）。重開機就停，不要反覆試同一版。

### A/B 真機結果與 C 包 (2026-12-30 20:54)

A 包（本機官方重編版）成功：工具鏈/loader 無問題。B 包
（0.5.1-multinet-debug）進 App 仍閃退重開機；使用者找不到裝置
serial log，故 C 包改把逐步 log 同步寫到 SD
`/sd/apps/xiaozhi/mn-debug.log`（每行 append+flush+close，
print 保留），重開後 DevTools 開檔即可看崩潰點。
C 包 `wakeword/test-c-multinet-debug2.zip`，wake.so 252,928 bytes，
SHA256 `8a2b047a29ade1d97dc4dde30a0066c30d1eea6a766f7826e1a81fffb77aac9f`，
四 ABI export 不變。AFE 需求評估：MultiNet detect 接受原始
16kHz mono PCM（AFE 是降噪/回音消除前端，非必要條件），
崩潰發生在進 App 階段、尚未到 detect，AFE 不是主因；
待 C 包 log 確認崩潰點後再決定 mn6/mn5 或 AFE 路線。

### C 包真機 log 根因與 D 包修復 (2026-12-30 21:01)

C 包 SD log 定位崩潰點：模型四檔 fopen ok、PSRAM free 5.5 MB 充足
（排除先前根因排序 1/2 的短讀與 OOM），`iface create begin` 後
`fopen FAILED: /sd/apps/xiaozhi/wake/fst/commands_cn.txt` →
`cannot build fst` → `esp_mn_commands_clear: not initialized` → 崩潰。
即 MultiNet7 `create()`（libmultinet 內部 set_speech_commands）會讀
`<model_root>/fst/commands_cn.txt` 建初始 FST——這是 esp-sr 模型佈局
`model/multinet_model/{mn7_cn,fst/commands_cn.txt}` 的一部分，之前
部署包只放了 mn7_cn 四檔、漏了 fst 目錄；缺檔時 create() 不回錯誤
而是直接崩。官方初始化順序對照 esp-sr 原始碼確認：
`esp_mn_handle_from_name` → `create`（內部讀 commands_cn.txt 建 FST
並 alloc 命令清單）→ `esp_mn_commands_alloc`（會先 free 既有清單）→
`add(1, phrase)` → `update`（NULL 為成功）→ `set_det_threshold`；
MN7 中文不走 sdkconfig 命令表（`esp_mn_commands_update_from_sdkconfig`
對 MN7 直接 return NULL），執行期 add 是正確做法，順序本身無誤。

D 包修復（0.5.3-multinet-fst，`scripts/multinet_patch.py` +
`scripts/build-wake.sh`）：

- 部署包補 `wake/fst/commands_cn.txt`，內容 `1,hei a si la`
  （build 腳本自動產生，須與 WAKE_PHRASE 同步）；
  放 `/sd/apps/xiaozhi/wake/fst/`。
- 模組自包含防護：`selected_commands` 路徑隨 model_root 同步；
  必需檔案檢查與 init preflight 都含 commands_cn.txt（<8 bytes
  視為缺檔），缺檔在進 `create()` 前回 `MODULE_ERR_NOT_FOUND`
  並寫 log `init ABORT missing fst/commands_cn.txt`，不再崩潰；
  init log 新增 `commands=<size>`。
- `esp_mn_commands_clear()` 失敗改非致命（alloc 已 free 舊清單，
  clear 只是保險；真未初始化時 add 會乾淨失敗）。
- SD log（mn-debug.log）保留。
- 產物 wake.so 253,472 bytes，SHA256
  `7821d76d221c4f3ee5fc408d404476a6e79a83486696c4eb0d85960a9ca7d2ea`，
  四 ABI export 不變、無未定義符號。
- D 包 `wakeword/test-d-multinet.zip`（2,275,515 bytes，含
  wake.so + wake/fst/commands_cn.txt + wake/mn7_cn 四檔 + README）。
  待真機驗證：預期 log 出現 fopen ok commands_cn.txt →
  iface create done → commands alloc/add/update → phrase ready →
  first detect；之後才是喚醒率/誤喚醒調門檻。

### D 包真機結果與 E 包修復 (2026-12-30 21:18)

D 包進展：模型+FST 載入成功、`iface create done`（PSRAM 剩
2.54 MB）、geometry 16000/512、commands alloc/add/update done、
`set det threshold to 0.200000`，然後立刻 deinit，畫面卡
`audio:wake:set_det_thr...`。該文字是官方 audio.lua `fail()` 顯示的
`audio: ` + 模組錯誤字串，即我們的 `wake: set_det_threshold failed`
（截斷顯示）；`fail()` 後 `last_error` 鎖定、stop_i2s，所以畫面卡住
不再重試。deinit 是模組自己在 init 錯誤路徑呼叫的，不是 Lua stop。

根因（反組譯 libmultinet.a `model_set_det_threshold` 證實）：MN7 的
`set_det_threshold` 回傳 `(int)logf(threshold)`，不是 esp_err_t；
threshold 0.20 → logf = -1.609 → 回傳 -1。我們把 nonzero 當失敗，
把健康的模型 deinit 掉。header 未記載回傳語意，官方範例也不檢查。

E 包修復（0.5.4-multinet-threshold）：忽略 set_det_threshold 回傳值
（log 記錄 `ret=-1 (ignored)`）；新增 l_start init begin/ret/return
true、l_capture_start entry/already running 的 SD log，追 Lua 契約
（官方 audio.lua：start 回 true 才 wake_ready，之後 capture_start
回 true 才進 wake mode 輪詢 capture_read）。
產物 wake.so 253,940 bytes，SHA256
`bdbef9e0a8570031219d843efd15254cb87529ae318a08d2071a24f150b2cd50`，
四 ABI export 不變、無未定義符號。
E 包 `wakeword/test-e-multinet.zip`。待真機驗證：預期 log 走到
phrase ready → l_start return true → capture task start →
first detect，之後喊「Hey 阿斯拉」測喚醒率/誤喚醒。

### E 包真機結果與 F 包靈敏度調整 (2026-12-31)

E 包真機驗證通過：喊「Hey 阿斯拉」成功喚醒（2026-12-31 09:59
使用者確認），但門檻 20% 要喊幾次才醒。同日主動播報 `/notify`
驗證可跑通（裝置連線時 POST 回應並出聲；裝置未連橋接時回
`{"error":"device not connected"}`，先喚醒一次確認連線再測）。

F 包（0.5.5-multinet-sensitivity）調整：

- 門檻預設 20% → **10%**（小智自訂喚醒常見下限附近；越低越靈敏）。
- 命令詞三條同步（`commands_cn.txt` 與執行期 add）：
  `1,hei a si la` / `2,hai a si la` / `3,a si la`。備選詞提高命中
  （唸「嗨」或省略前綴也可醒），代價是誤喚醒風險上升，尤其
  `a si la` 只有三音節，日常對話提到「阿斯拉」就可能觸發；
  命中 log 會印 command_id，可據此判斷是否要拿掉 id 3。
- **SD 設定檔調門檻**：模組 init 時讀 `<root>/threshold.txt`
  （部署位置 `/sd/apps/xiaozhi/wake/threshold.txt`，內容一個整數
  百分比 1–99，F 包附預設 `10`）。之後調靈敏度只改此檔再重開
  App，不用換 wake.so；檔案不存在/內容無效時用編譯預設 10，
  log 印 `no threshold.txt` / `threshold.txt invalid` /
  `threshold.txt -> threshold=N`。
- SD log 保留並新增：phrase ready 印實際門檻與三條命令詞；
  每次命中印 `WAKE HIT command_id=N num= prob= threshold= string=`
  （get_results 取第一候選）。
- 產物 wake.so 255,368 bytes，SHA256
  `507d3ddf3cba7a81b0ad71928b34b760e70106902b30340ab1f640ca2006ba59`，
  四 ABI export 不變、無未定義符號、823 條 relocation 全 relative。
- F 包 `wakeword/test-f-multinet.zip`（2,277,240 bytes，含 wake.so +
  wake/mn7_cn 四檔 + wake/fst/commands_cn.txt（三行，必須重放）+
  wake/threshold.txt + README）。部署：刪舊 mn-debug.log →
  wake.so 蓋 `/sd/apps/xiaozhi/wake.so`、commands_cn.txt 蓋
  `/sd/apps/xiaozhi/wake/fst/`、threshold.txt 放
  `/sd/apps/xiaozhi/wake/`（mn7_cn 已在可不重放）→ 重開 App
  分別喊「Hey 阿斯拉」「嗨阿斯拉」「阿斯拉」測命中率，並留意
  日常對話誤喚醒。誤喚醒多就把 threshold.txt 改 15–20；
  仍喊不醒改 5–8。待真機驗證。

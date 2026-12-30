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
`hei a si la`，不要加聲調數字。備選（辨識不佳時改
`scripts/multinet_patch.py` 的 WAKE_PHRASE 或 start 的 phrase 參數）：

- `hai a si la`（唸「嗨阿斯拉」）
- `a si la`（只唸阿斯拉，三音節，誤喚醒風險較高）

## 門檻

`set_det_threshold` 預設 20%（小智自訂喚醒詞的預設值；越低越靈敏、
越容易誤喚醒）。調整方式：改 `wake_module.c` 的
`WAKE_DET_THRESHOLD_PCT` 重編，或 Lua `wake.start({threshold=15})`
（官方 audio.lua 目前不傳此欄位）。實測建議：先 20，喊不醒降到
10–15，誤喚醒升到 30–40。偵測逾時 6 秒（WAKE_MN_DURATION_MS），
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
```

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

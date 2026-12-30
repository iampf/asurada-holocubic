# wake.so 建置紀錄（工具鏈驗證）

日期：2026-12-30。目的：原樣編出官方 `wake.so`，證明工具鏈與 ABI 對版，
作為自訂「Hey 阿斯拉」MultiNet 模組的基礎。背景見
[wakeword-sdk-research.md](wakeword-sdk-research.md)。

## 結果：成功

| | 官方附帶 | 本機編出 |
|---|---|---|
| 檔案 | `upstream/xiaozhi/package/wake.so` | `wakeword/build/wake.so` |
| 大小 | 154,912 bytes | 171,936 bytes（+11%） |
| export 符號 | module_query_v1 / module_create_v2 / module_luaopen_v1 / module_destroy_v1 | 相同四個，函式大小逐一相同 |
| .data / .rodata | 0x1a44 / 0x24a0 | 相同 |
| .text | 0x2017a | 0x243fa（較大，疑最佳化/函式庫版本差異） |
| .mod_iram | 無（合併進 .text） | 無 |

尚未部署到裝置驗證載入與 selftest（下一步需使用者同意才上裝置）。

## 環境

- ESP-IDF **v5.5.4**（官方 sdkconfig 標示的版本；5.5.0 也能編到連結階段）
- xtensa-esp-elf esp-14.2.0（IDF 5.5.4 帶 20260121 版）
- espressif/esp-sr 2.4.6、elf_loader 1.3.1（Component Manager 依 dependencies.lock 下載）
- cmake + Ninja（IDF Linux 工具包不含 ninja，pip 裝進 IDF venv）
- 一鍵重跑：`scripts/build-wake.sh`（工作目錄預設 `./wakeword`，不含官方程式碼）

## 踩到的坑與解法

1. **constraints 檔下載截斷**：`install.sh` 下載的
   `espidf.constraints.v5.5.txt` 尾端截斷，pip 解析 marker 失敗。
   解法：`IDF_PYTHON_CHECK_CONSTRAINTS=no`（官方文件記載的 workaround）。
2. **GCC 14 -Werror=nonnull-compare**：`wake_module.c` 自帶 libc shim
   （strchr/strstr/puts 對 nonnull 參數判空）編不過。
   解法：main/CMakeLists.txt 加 `-Wno-error=nonnull-compare`。
3. **dangerous relocation: l32r: literal placed after use（2,297 條）**：
   根因不是 linker script，而是 **elf_loader 1.3.1 的 `project_so`
   根本不讀 `ELF_SO_LINK_FLAGS`**，官方 CMakeLists 設的
   `-Wl,-T,wake_so.ld`、exports.map 等旗標從未進連結指令，
   ESP-SR `.iram1` literal 佈局因此錯誤。
   解法：patch managed_components 的 elf_loader.cmake，
   把 `ELF_SO_LINK_FLAGS` append 進 so_link_flags（build-wake.sh 自動做）。
   官方想必用的是已修正的 elf_loader 或本地 patch 版。

## 下一步：MultiNet「Hey 阿斯拉」

1. 改 wake_module.c：鏈 `libmultinet.a`（esp-sr 同包）、mn7_cn 模型檔放
   SD `wake/mn7_cn/`、執行期 `esp_mn_commands_add` 加拼音命令詞
   `hei a si la`，保持 Lua API（start/feed/stop/selftest）不變。
2. 先把本機編的官方版 wake.so 部署到裝置跑 selftest，證明載入鏈 OK，
   再換 MultiNet 版實測喚醒率/誤喚醒、調門檻。
3. 預估：改版編譯半天內可出第一版；實測調門檻 1–2 天迭代。
   主要風險仍是 MultiNet 辨識率低於專用 WakeNet。

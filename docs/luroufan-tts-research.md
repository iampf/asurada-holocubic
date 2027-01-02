# luroufan-tts 研究：是否適合阿斯拉

日期：2027-01-03。結論先行：**適合，值得實測後接入**。它是目前少數同時滿足「台灣腔原生、天生男聲低沉、模型極小、CPU 極快、Apache-2.0」的方案，正好補上現行 Piper 台灣腔女聲降 4 半音的兩個弱點（女聲底降調的自然度、普通話底座的腔調）。本機實測已完成（見「實測結果」）：約 15× RT、24 kHz 輸出，試聽樣本在 voice-samples/。

## 專案概覽

- Jakevin/luroufan-tts，台灣國語・英語雙語端側 TTS，Rust/WASM + Python 訓練工具鏈。
- 授權：程式碼與匯出 GGUF 模型 Apache-2.0；v4.5 雙語底座來自 kevinzhow/mili-tts v0.3.0（Apache-2.0）；台灣語料 Common Voice 25 zh-TW 台灣口音（CC0-1.0）；男聲英文錨點 LibriTTS-R（CC-BY-4.0，需保留出處標示，NOTICE 檔已附）。
- 成熟度：很新。GitHub 約 16 星、0 fork、0 open issue（2027-01-01 第三方觀測），無正式 Release，package 版本 0.2.0；但更新頻繁（v3.1 → v4.5 雙語），有 workshop paper 與完整 benchmark。風險是單人維護、API 可能變動——接入時應 pin 住模型檔與 runtime 版本、保留 Piper fallback。
- 來源：https://huggingface.co/Jakevin/luroufan-tts 、https://github.com/Jakevin/luroufan-tts 、線上 demo https://luroufan-tts.jakevin.uk/

## v4.5 男聲（阿斯拉候選）

架構：凍結 mili-tts v0.3.0 雙語 Q8_0 底座 + 125 KiB 台灣 FiLM adapter（男女各一）。

| 項目 | 男聲 boy adapter |
| --- | --- |
| 底座 trunk | 4.83 MiB |
| 男聲 adapter | 125 KiB |
| 台灣前端 yomi | 1.39 MiB（q4_1）/ 2.28 MiB（q8_0） |
| WASM runtime | 1.23 MiB（雙語版） |
| 首次下載總量 | 7.57 MiB raw / 6.98 MiB gzip（含女聲；男聲再 +125 KiB） |
| 中文 CER（N=30，Whisper） | 5.29%（女聲 3.80%） |
| 英文 WER（N=10） | 2.56% |
| 台灣腔分數 zh_tw_prob | 0.8042（女聲 0.7742） |
| F0 | 中文 103.8 Hz / 英文 99.6 Hz（落差僅 4.2 Hz） |
| WASM 速度 | 67.8× RT（relaxed SIMD，Apple M4 Pro / Node V8） |
| 取樣率 | 24 kHz（橋接需重採樣到 16 kHz，現有 ffmpeg 流程可做） |
| 控制 | synthesize(text, {voice, speed, pitch})，pitch 以半音計（SDK 內轉 pitchRad），speed 0.25–4.0 |

對阿斯拉的意義：

- **天生低沉男聲**：F0 ~104 Hz 已是低沉男聲，不必像現在女聲底降 4 半音；voicefx 只需輕微 pitch（0 到 -1 半音）+ 機械感 robot 0.35 + 駕駛艙 echo 0.25 即可，自然度應優於現行方案。
- **台灣腔原生**：前端 luroufan-yomi 直接吃繁體中文，預測台灣音節/聲調/韻律斷句（難題測試集音節 99.07%、聲調 98.26%），不是普通話模型硬套。
- **中英夾雜**：雙語底座 + 英文前端（CMUdict、同形異音、弱讀），「AI meeting」「Wi-Fi」這類混讀是設計目標；中英 F0 對齊，換語言不會跳音高。
- **數字讀法**：純 Rust TN（tn.rs）處理阿拉伯數字：整數自然讀法（十百千萬億）、小數點、負數、逐位讀法（電話號碼類，台灣讀法一不讀幺）。日期/時間/百分比等複雜格式未見專門處理，接入後需實測「10分鐘」「下午3點」等提醒句。
- 品質注意：男聲中文 CER 5.29% 高於女聲 3.80%，自然度無 MOS 數據；短句指令（阿斯拉主要場景）影響較小，長句需試聽確認。

v3.1 純台灣訓練版（3.32 MiB）只有女聲，不適合阿斯拉，略過。

## 在 NAS Docker 跑的方式

三條路線，依推薦順序：

1. **Rust 原生 CLI（推薦，長期）**：crates 為純 Rust workspace（core/tts/yomi/en_frontend，edition 2024）。寫一個小 Rust binary 以 path dependency 引用 crates，載入 yomi + trunk + boy adapter GGUF，stdin 收文字、stdout 出 24 kHz PCM。橋接 Dockerfile 加 multi-stage build 編譯（build 階段需 Rust toolchain，runtime image 只多一個 ~數 MB binary + ~6.4 MiB 模型）。x86_64 與 arm64 皆可編譯；無 SIMD 的舊 CPU 需確認 relaxed-simd 路徑的 fallback（web 版有 simd/relaxed 兩版，原生版需實測）。
2. **Node + WASM sidecar（最快實測）**：直接用官方 web SDK 的 WASM + luroufan.js，在 Node 裡 synthesize 取 WAV。橋接多一個 Node runtime（image +~50–100 MB）或獨立 sidecar container 以 HTTP 溝通。適合先驗證音質，長期不如原生乾淨。
3. **Python luroufan-speak（不推薦）**：pyproject 依賴 torch + scipy + safetensors + soundfile，image 與 RAM 占用與「弱 NAS 小磁碟」目標相悖；且 Python 路徑偏訓練/匯出，v4.5 FiLM 推理支援需再確認。

資源估計（路線 1/2）：

- 磁碟：模型合計約 6.4 MiB（yomi q4_1 1.39 + trunk 4.83 + boy 0.125），遠小於現 Piper 台灣模型約 63 MB。
- RAM：模型常駐數十 MB 等級，遠低於 GPT-SoVITS 的 2–3 GB。
- 延遲：官方 67.8× RT 是 M4 Pro WASM 數據；NAS 弱 CPU 即使慢 10–20 倍仍約 3–7× RT，一句 5 秒語音約 0.7–1.5 秒合成，與現 Piper 同級或更快。需在 NAS 實測冷啟動（模型載入）與首句延遲。

## 整合評估（TTS_BACKEND=luroufan）

- 橋接 `tts.py` 新增 `LuroufanTTS` 引擎：呼叫原生 CLI（subprocess，文字經 stdin）或 sidecar HTTP，取 24 kHz PCM，ffmpeg 重採樣 16 kHz（沿用 PiperTTS 現有流程）。
- `ChainTTS` 加 `luroufan` 分支：`[("luroufan", engine, auto_pitch 0.0, timeout 15), ("piper-tw", tw, -4.0, 30)]`，失敗自動 fallback 現行 Piper 台灣腔，聲音不中斷。
- voicefx 沿用：pitch 預設 0（天生低沉），robot/echo/speed 維持現設定；`TTS_PITCH_SEMITONES` 仍可覆寫。
- 模型檔放 `/cache` volume 首次自動下載（比照 PiperTTS._load），或 build 時烤進 image（僅 6.4 MiB，建議烤入，離線可用、版本固定）。
- 工程量：原生 CLI 路線約半天（Rust 小程式 + Dockerfile multi-stage + 橋接引擎 + 測試）；Node sidecar 約 2–3 小時但 image 較肥。
- 授權合規：Apache-2.0 可商用/自用，保留 LICENSE/NOTICE（LibriTTS-R CC-BY-4.0 出處）即可。

## 實測結果（2027-01-03，使用者核准執行官方程式碼）

路線：官方 demo 資產（files.json + bin/ 下 yomi/trunk/boy film/WASM，合計約 7.9 MiB）下載到本機，Node 24 跑官方 SDK `synthesize(text, {voice: "luroufan_boy"})`。Node 需兩個 shim：fetch 讀本機檔、且 SDK `fetchBytes` 在無 progress callback 時長度不累加（optional call 短路求值，瀏覽器靠 Cache 路徑避開）——接入 sidecar 時要注意此 bug。

| 項目 | 實測 |
| --- | --- |
| preload（載入 yomi+trunk+女聲 film） | 105 ms（本機檔；不含下載） |
| 台詞句「收到，請指示。提醒你喝水。推進器準備完成，隨時可以出發。」 | 語音 8.79 s，合成 509–627 ms，約 14–17× RT |
| 中英夾雜「Hermes 已連線，CPU 使用率百分之三十。」 | 語音 4.22 s，合成約 280 ms，約 15× RT |
| 輸出 | WAV pcm_s16le、24 kHz、mono（橋接需重採樣 16 kHz） |

本機（Muse VM）約 15× RT，低於官方 M4 Pro 的 67.8×，但弱 NAS 即使再慢 5–10 倍仍約 1.5–3× RT，一句話合成約 1–3 秒內，可接受；冷啟動載入僅約 0.1 秒。

試聽樣本（voice-samples/，voicefx 沿用橋接預設 robot 0.35 / echo 0.25 / speed 0.95 / pitch 0）：

- `luroufan-boy.wav` 男聲原版
- `luroufan-boy-asurada.wav` 機械感/駕駛艙版
- `luroufan-boy-mixed.wav` 中英夾雜原版
- `luroufan-boy-mixed-asurada.wav` 中英夾雜機械感版

## 結論

適合阿斯拉，且是目前最佳候選：台灣腔原生、天生低沉男聲（免女聲降調）、中英夾雜、模型 6.4 MiB、CPU 延遲與 Piper 同級、Apache-2.0。代價是專案很新（16 星、無 Release），需 pin 版本並保留 Piper fallback。下一步：使用者試聽 voice-samples/luroufan-boy-asurada.wav 與現行 tw-accent-male-light.wav 對比，滿意再接入為預設。

# GPT-SoVITS 阿斯拉風格聲音可行性研究

日期：2027-01-02。情境：NAS 效能不高、硬碟空間不多，Hermes + 橋接同一個 Docker Compose。現況 TTS：本機台灣腔 Piper 降 4 半音（合成約 0.9 秒/句）。目標：更像阿斯拉（閃電霹靂車導航系統）的聲音風格——只做風格近似，不複製特定配音員、不散布模型。

## 結論先講

**可以做，但不建議在 NAS 上即時推理當主力 TTS。** 建議路線：

1. **先零樣本試聽**：在有 GPU 的機器（或雲端免費額度）用 v2Pro 零樣本（3–10 秒參考音訊）生成幾句試聽，確認風格方向對不對，不花 NAS 資源。
2. **滿意再微調**：1–5 分鐘乾淨素材在 GPU 上微調（幾分鐘到半小時），只把產出的小模型（約 260MB）放 NAS。
3. **NAS 端只做「預合成快取 + Piper fallback」**：常用句（收到請指示、提醒句型、問候）離線預合成或快取；即時對話回覆先用 Piper，GPT-SoVITS 只在延遲可接受的場合（提醒、主動播報）或背景預合成。純 CPU 即時推理在典型 NAS CPU 上一句可能等 5–15 秒，對話體驗會壞掉。

最低門檻（NAS 即時推理）：4 核現代 x86（N5105 等級以上）、可用 RAM ≥ 4GB（只給 TTS）、可用磁碟 ≥ 8GB。低於這個就走快取路線。

## 1. 版本選擇

| 版本 | 核心權重 | 輸出 | 推理 VRAM（GPU） | 訓練 VRAM | 備註 |
|---|---|---|---|---|---|
| v1 | s2G ~106MB + s1 155MB | 32kHz | ~4GB | ~10GB | 最舊，品質墊底，不選 |
| v2 | s2G2333k ~102MB + s1 149MB | 24kHz | <6GB | 6–8GB | 5k 小時預訓練，容忍素材品質一般 |
| **v2Pro / v2ProPlus** | s2G 155–200MB + s1v3 149MB + SV 108MB | 32kHz | ~4.5–6GB | ~12GB | 官方稱以 v2 的硬體成本超越 v4 品質；素材品質差也最寬容。**本案首選** |
| v3 | s2Gv3 769MB + BigVGAN | 24kHz | ~5GB | 14GB（LoRA 8GB） | 有金屬感瑕疵，已被 v4 取代 |
| v4 | s2Gv4 769MB + vocoder 58MB + s1v3 149MB | 48kHz | ~5GB | 14GB（LoRA 8GB） | 需乾淨 48kHz 素材才贏 v2Pro；動畫擷取音訊達不到，不選 |

共同前端（中文推理必需）：chinese-hubert-base ~189MB + chinese-roberta-wwm-ext-large ~651MB，另 G2PW 多音字模型約 600MB（可選）。官方 HuggingFace 全倉庫約 5.3GB，但只抓需要的子集約 **1.1–1.6GB**。

磁碟總占用估算（推理部署）：
- 模型子集：1.1–1.6GB（v2Pro 含 SV）
- Python + PyTorch CPU 版：約 2–3GB（CUDA 版 image 可達 8–12GB，NAS 無 GPU 不要用）
- 程式碼與相依：約 0.5–1GB
- 微調產物：每角色約 260MB（GPT ckpt + SoVITS pth）
- **合計約 4–6GB**；若把訓練也放 NAS，資料集+中間產物再加數 GB，不建議。

RAM：CPU 推理常駐約 2–3GB（ONNX 版 v2 實測 RSS 增量約 2.15GB，v2ProPlus 約 2.9GB）。

推理速度（RTF，越小越快）：
- RTX 4090：0.014；4060Ti：0.028（官方 v2ProPlus 數據）
- Apple M4 CPU：0.526（官方）——3 秒的句子約 1.6 秒生成
- i9-12900K ONNX 版：RTF 約 0.54，一句端到端約 1.15–1.38 秒
- **典型 NAS CPU（Celeron N5105/J4125、Atom 等級）估計 RTF 2–5**：3 秒句子要等 6–15 秒。加上 Hermes 本身回覆時間，對話會明顯卡住。這是本案最大問題，不是磁碟。

## 2. 零樣本 vs 微調

- **零樣本**：3–10 秒參考音訊（硬性範圍，超出會報錯），免訓練、立刻試。音色相似度「堪用」，情緒/韻律變化弱，長句易飄。適合先驗證風格方向。
- **微調（few-shot）**：約 1 分鐘標註素材起跳，3–5 分鐘更穩。相似度與穩定度明顯提升，官方與社群都建議正式使用走微調。訓練時間：4090 約 5–10 分鐘（1 分鐘素材），3060 約 30 分鐘；**純 CPU 訓練不切實際**（數小時到天級且品質差）。
- **訓練與推理分離**：完全可行。在有 GPU 的 PC / 雲端免費額度（Colab 等）訓練，只把約 260MB 產物 + 前端模型放 NAS 推理。NAS 不需 GPU、不需訓練環境，省最多空間。
- **參考音訊來源與合法性**：阿斯拉台詞擷取自動畫屬版權素材。個人非商業、裝置自用、風格近似的風險相對低，但：不要散布微調模型、不要公開上傳產出冒充原配音、不要用於商業。素材要乾淨：無背景音樂/音效、單人聲、音量穩定；動畫擷取常混 BGM，v2Pro 對素材品質最寬容，這也是選它的理由。可用 UVR5 類工具先分離人聲（在訓練機做，不占 NAS）。

## 3. NAS 低效能情境策略

- **串流/分句**：GPT-SoVITS API 支援分句合成，橋接可逐句送裝置播放，第一句延遲決定體感。CPU 上第一句仍要數秒，幫助有限但比整段等完好。
- **量化/ONNX**：有社群 ONNX 推理引擎（LunaVox，v2 模型 684MB、v2ProPlus 1.26GB，i9 上 RTF 0.54）與 CPU 優化 fork（gpt-sovits-cpufast，宣稱中文端到端快約 45%）。能省 RAM 與部分延遲，但 NAS CPU 基數太低，優化後仍難即時；且社群 fork 維護風險自負。
- **與 Piper 並存（推薦架構）**：
  - 即時對話回覆：Piper（0.9 秒，現況）
  - 提醒/主動播報/固定句型：GPT-SoVITS 預合成快取（文字→音檔快取，命中即播；提醒內容可提前合成）
  - 長答案摘要：可接受多等幾秒時走 GPT-SoVITS，逾時自動 fallback Piper
  - 這樣 NAS 只需在背景慢慢合成，不卡對話；磁碟多約 4–6GB，RAM 合成時尖峰約 3GB（可排程在閒置時跑、合成完釋放，不常駐）

## 4. 替代輕量方案比較

| 方案 | 模型大小 | CPU 可行性 | 台灣腔/中文 | 克隆能力 | 取捨 |
|---|---|---|---|---|---|
| **GPT-SoVITS v2Pro** | 子集 1.1–1.6GB | 慢（NAS RTF 估 2–5） | 中文佳 | 零樣本+微調，相似度高 | 本案首選（快取路線） |
| CosyVoice2-0.5B | 約 3.55GB | CPU 可跑但慢，RAM 約 4.1GB | 中文/方言佳，串流強 | 零樣本 | 比 GPT-SoVITS 更吃資源，NAS 不划算 |
| BreezyVoice GGUF | 最小 470MB、推薦 840MB | llama.cpp CPU 可跑 | **台灣華語專門** | 內建聲音+克隆 | 磁碟最小、台灣腔最道地；但克隆阿斯拉風格未驗證，需 codec.cpp runtime |
| Fish Speech / S2 Pro | 1.46GB 起、新版更大 | 建議大 VRAM GPU | 多語 | 強 | NAS 直接排除 |
| IndexTTS / 2.x | v1 較輕、2.x 約 5.47GB | v1 CPU RAM 約 1.2GB；2.x 重 | 中文佳、情緒控制 | 零樣本 | v1 可當備選，品質/相似度不如 GPT-SoVITS 微調 |

補充：若目標只是「更台灣腔+沉穩男聲」而非「像阿斯拉」，BreezyVoice GGUF（470MB）是磁碟與效能最友善的升級；若目標是阿斯拉風格，GPT-SoVITS 微調+快取是正解。

## 5. 建議路線與需要的資訊

路線：
1. 使用者提供 3–10 秒乾淨阿斯拉台詞片段（零樣本試聽）或 1–5 分鐘素材（微調），註明來源僅自用。
2. 在 GPU 環境（使用者的 PC 若有獨顯，或雲端免費額度）跑 v2Pro 零樣本試聽 → 滿意再微調。
3. 橋接加 TTS 快取層：GPT-SoVITS 預合成常用句與提醒，Piper 即時 fallback。NAS 只放推理子集+產物，約 4–6GB。
4. 實測 NAS 一句合成耗時，決定即時/快取分工門檻。

需要使用者提供：
- NAS CPU 型號、總 RAM、可用磁碟空間（決定即時推理是否完全排除、快取放哪）
- 是否有可訓練的 GPU 機器或接受雲端免費額度訓練
- 參考音訊素材（或同意從公開片段擷取僅供自用試聽）

## 來源

- 官方 repo 與 RTF 數據：https://raw.githubusercontent.com/RVC-Boss/GPT-SoVITS/main/README.md
- 版本/權重/VRAM 整理：https://nexgpu.net/en/models/gpt-sovits/
- 版本演進：https://deepwiki.com/RVC-Boss/GPT-SoVITS/1.2-model-versions-and-evolution
- 權重子集大小實例：https://github.com/pixiiidust/lky-voice/blob/HEAD/docs/setup-gpt-sovits.md
- ONNX CPU 實測（LunaVox）：https://pypi.org/project/lunavox-tts/
- CPU 優化 fork：https://pypi.org/project/gpt-sovits-cpufast/0.1.0/
- BreezyVoice GGUF 大小：https://huggingface.co/BricksDisplay/BreezyVoice-GGUF/blob/main/README.md
- 替代方案比較：https://aiunpacker.com/guides/how-to-run-open-source-ai-voice-models-locally-or-on-runpod

# ComfyUI-BenchCard

**可分享、可重現的 ComfyUI 跑分卡｜Shareable, reproducible benchmark cards for ComfyUI**

> ProArt AI Lab 工具實驗室製作。社群最常問「我的顯卡跑得動嗎？要多少 VRAM？」，但網路上分享的速度數字常常缺少
> 硬體、驅動、版本與設定，既無法比較也無法重現。BenchCard 在工作流中測量你關心的那一段，輸出一張完整的跑分卡。

## 中文說明

### 節點

| 節點 | 用途 |
|---|---|
| **BenchCard Start** | 放在要測量的區段前面。任何型別都能接上，原樣傳出（通常串在送進 KSampler 的 LATENT 上）。 |
| **BenchCard End (write card)** | 放在區段後面（通常串在 VAE Decode 後的 IMAGE 上）。輸出跑分卡文字、JSON，並寫入 CSV。 |
| **BenchCard System Info** | 只輸出硬體與軟體資訊（GPU、VRAM、驅動、PyTorch、CUDA、ComfyUI、Python、作業系統）。 |

Start 與 End 用同一個 `label` 配對，一個工作流可以同時測多段。

### 跑分卡內容

- 硬體：GPU 型號、VRAM 總量、NVIDIA 驅動版本
- 軟體：ComfyUI、PyTorch、CUDA、Python、作業系統版本
- 設定：自動從工作流讀出模型檔名、解析度、批次、影格數、步數、CFG、取樣器與排程器
- 結果：耗時、每張（每影格）秒數、約略 it/s（總步數 ÷ 耗時，含 VAE 等步驟時會偏低）、
  PyTorch 顯存峰值（allocated／reserved）
- 第幾次執行、是否為冷啟動（區段內有載入新模型）

範例輸出：

```
ProArt BenchCard · z-image-turbo
GPU: NVIDIA GeForce RTX 5090 (31.4 GB) · 驅動 591.44
ComfyUI 0.27.0 · PyTorch 2.12.1+cu130 · CUDA 13.0 · Windows 11
模型: z-image\z-image-turbo-fp8-e4m3fn.safetensors, ...
1024×1024 · 8 步 · res_multistep/simple · CFG 1.0 · 批次 1
耗時: 2.10 s · 約3.81 it/s
顯存峰值: 13.2 GB (保留 14.0 GB)
第 2 次 · 暖機後
```

（數值僅為格式示意，實際數字以你的機器為準。）

### 紀錄檔

每次執行會附加到 `ComfyUI/output/benchcard/`：

- `benchcards.csv`：一列一次執行，可用 Excel 開啟比較
- `benchcards.jsonl`：完整紀錄（含每個取樣器的設定），schema 為 `benchcard/1`

可用環境變數 `BENCHCARD_OUTPUT_DIR` 改變位置。

### 公平比較的建議

1. 先跑一次暖機，比較「暖機後」的數字（冷啟動包含模型從硬碟載入的時間）。
2. 固定 seed、解析度、步數；分享時貼整張卡，不要只貼秒數。
3. 顯存峰值是 PyTorch allocator 的數字，不含其他程式與 CUDA context，會比工作管理員看到的少。

### 安裝

- ComfyUI-Manager：搜尋 `ComfyUI-BenchCard`（上架 Comfy Registry 後）
- 手動：`git clone https://github.com/OWNER/ComfyUI-BenchCard` 到 `ComfyUI/custom_nodes/`，重新啟動 ComfyUI

沒有額外相依套件（只用 ComfyUI 內建的 PyTorch 與 Python 標準函式庫）。沒有 NVIDIA GPU 時，硬體與顯存欄位會留空，計時仍可用。

### 範例工作流（API 格式）

- `examples/api_workflow.json`：不需要任何模型，示範測量一段 4 張 1024→2048 的 Lanczos 放大
- `examples/zimage_turbo_api.json`：Z-Image Turbo 1024×1024、8 步（需自備模型）

## English

### Nodes

- **BenchCard Start**: put it before the section you want to measure. Accepts any type and passes it through
  (usually the LATENT going into KSampler).
- **BenchCard End (write card)**: put it after the section (usually the IMAGE after VAE Decode). Outputs the card
  text and JSON, and appends a CSV row.
- **BenchCard System Info**: hardware and software summary only.

Start and End are paired by `label`, so you can measure several sections in one workflow.

### What the card records

GPU, VRAM total, NVIDIA driver; ComfyUI, PyTorch, CUDA, Python and OS versions; models, resolution, batch, frames,
steps, CFG, sampler and scheduler read from the workflow; elapsed time, seconds per item, approximate it/s
(total steps ÷ time, lower than the sampler's own it/s when the section also includes VAE decode), PyTorch peak
VRAM (allocated / reserved); run number and whether the section loaded a model (cold start).

Records are appended to `ComfyUI/output/benchcard/benchcards.csv` and `benchcards.jsonl` (schema `benchcard/1`).
Set `BENCHCARD_OUTPUT_DIR` to change the folder.

### Fair comparisons

Warm up once and compare warm runs; keep seed, resolution and steps fixed; share the whole card, not just the
seconds. Peak VRAM is the PyTorch allocator figure and excludes other processes and the CUDA context.

### Install

Search `ComfyUI-BenchCard` in ComfyUI-Manager (once listed on the Comfy Registry), or `git clone` this repo into
`ComfyUI/custom_nodes/` and restart ComfyUI. No extra dependencies.

## 回應的社群需求 / Community request

ProArt AI Lab 自主提案：社群經常詢問顯卡效能與 VRAM 需求，而既有節點
（例如 comfyui_profilerx、comfyui-profiler、comfyui_ksamplertimer）著重於計時與剖析，
沒有輸出標準化、含完整硬體與設定、可直接分享的紀錄。

## License

MIT（發布前需法務確認）

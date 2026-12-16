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
  整張 GPU 已用顯存峰值（測量期間每 50 ms 取樣）與 PyTorch 顯存峰值（allocated／reserved）
- 第幾次執行、是否為冷啟動（區段內有載入新模型）

實際輸出（RTX 5090、Z-Image Turbo fp8，暖機後第 2 次；`api_workflows/zimage_turbo_api.json`）：

```
ProArt BenchCard · z-image-turbo
GPU: NVIDIA GeForce RTX 5090 (31.8 GB) · 驅動 610.88
ComfyUI 0.27.0 · PyTorch 2.12.1+cu130 · CUDA 13.0 · Windows 11
模型: z-image\z-image-turbo-fp8-e4m3fn.safetensors, z-image\qwen_3_4b.safetensors, z-image\ae.safetensors
1024×1024 · 8 步 · res_multistep/simple · CFG 1.0 · 批次 1
耗時: 2.63 s · 約3.04 it/s
整張 GPU 已用峰值: 17.81 GB (含其他程式; 開始時 15.19 GB)
PyTorch 顯存峰值: 2.21 GB (保留 2.72 GB)
第 2 次 · 暖機後
備註: Z-Image Turbo fp8 example
```

這次的耗時包含取樣與 VAE 解碼，所以「約 3.04 it/s」比取樣器本身的 it/s 低。

### 紀錄檔

每次執行會附加到 `ComfyUI/output/benchcard/`：

- `benchcards.csv`：一列一次執行，可用 Excel 開啟比較
- `benchcards.jsonl`：完整紀錄（含每個取樣器的設定），schema 為 `benchcard/1`

可用環境變數 `BENCHCARD_OUTPUT_DIR` 改變位置。

### 公平比較的建議

1. 先跑一次暖機，比較「暖機後」的數字（冷啟動包含模型從硬碟載入的時間）。
2. 固定 seed、解析度、步數；分享時貼整張卡，不要只貼秒數。
3. 兩個顯存數字的差別：
   - **整張 GPU 已用峰值**：整張顯示卡的使用量，包含其他程式（瀏覽器、另一個 ComfyUI）。卡片同時列出「開始時」
     的用量供參考；要比較請先關閉其他會用 GPU 的程式。
   - **PyTorch 顯存峰值**：只算 PyTorch allocator。新版 ComfyUI 預設的 dynamic VRAM（comfy-aimdo）把模型權重放在
     PyTorch allocator 之外，所以這個數字常常遠低於實際用量（上例 2.21 GB 對 17.81 GB）。
     回答「我的卡跑不跑得動」請看整張 GPU 的數字。

### 安裝

- ComfyUI-Manager：搜尋 `ComfyUI-BenchCard`（上架 Comfy Registry 後）
- 手動：`git clone https://github.com/steven970001/ComfyUI-BenchCard` 到 `ComfyUI/custom_nodes/`，重新啟動 ComfyUI

沒有額外相依套件（只用 ComfyUI 內建的 PyTorch 與 Python 標準函式庫）。沒有 NVIDIA GPU 時，硬體與顯存欄位會留空，計時仍可用。

### 範例工作流

**直接拖進 ComfyUI（UI 格式，`example_workflows/`）**

| 檔案 | 內容 | 需要模型 |
|---|---|---|
| `example_workflows/benchcard_demo_no_model.json` | 測量 4 張 1024→2048 的 Lanczos 放大，先確認節點裝好、會出卡 | 不需要 |
| `example_workflows/benchcard_z_image_turbo.json` | Z-Image Turbo 1024×1024、8 步，測取樣＋VAE 解碼 | Comfy-Org 官方的 `z_image_turbo_bf16`、`qwen_3_4b`、`ae`（缺檔時 ComfyUI 會列出下載連結） |

使用方式：

1. 安裝後重新啟動 ComfyUI。
2. 兩種開法擇一：
   - 把 JSON 檔拖進 ComfyUI 畫布；或
   - 左側「範本」（Templates）→ 自訂節點分類中的 **ComfyUI-BenchCard** → 點選範例。
3. 按「執行」。跑分卡會顯示在右側的 **Preview as Text** 節點，同時寫入 `ComfyUI/output/benchcard/`。
4. 比較數字前先多跑一次：第一次包含從硬碟載入模型（卡片會標示「冷啟動」）。

用自己的工作流：把 **BenchCard Start** 串在要測的區段前（例如送進 KSampler 的 LATENT），**BenchCard End**
串在區段後（例如 VAE Decode 出來的 IMAGE），兩個節點填同一個 `label`，End 的 `card` 輸出接到 Preview as Text。

**API 格式（`api_workflows/`，給腳本或 `/prompt` API 用，不能拖進畫布）**

- `api_workflows/api_workflow.json`：同上，不需模型
- `api_workflows/zimage_turbo_api.json`：Z-Image Turbo fp8，模型路徑是我們測試機的資料夾配置，使用前請改成你的檔名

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
(total steps ÷ time, lower than the sampler's own it/s when the section also includes VAE decode), whole-GPU peak
memory used (sampled every 50 ms) and PyTorch peak VRAM (allocated / reserved); run number and whether the section
loaded a model (cold start).

Records are appended to `ComfyUI/output/benchcard/benchcards.csv` and `benchcards.jsonl` (schema `benchcard/1`).
Set `BENCHCARD_OUTPUT_DIR` to change the folder.

### Fair comparisons

Warm up once and compare warm runs; keep seed, resolution and steps fixed; share the whole card, not just the
seconds. The whole-GPU figure includes other programs (the card also shows usage at start), so close other GPU apps
for clean numbers. The PyTorch figure misses model weights when ComfyUI's dynamic VRAM (comfy-aimdo, the default in
recent versions) is active, so it can be far lower than real usage (2.21 GB vs 17.81 GB in the example above).

### Install

Search `ComfyUI-BenchCard` in ComfyUI-Manager (once listed on the Comfy Registry), or `git clone` this repo into
`ComfyUI/custom_nodes/` and restart ComfyUI. No extra dependencies.

### Example workflows

**Drag-in workflows (UI format, `example_workflows/`)**

| File | What it does | Models |
|---|---|---|
| `example_workflows/benchcard_demo_no_model.json` | Times a 2x Lanczos upscale of four 1024×1024 images. Use it to check the install. | None |
| `example_workflows/benchcard_z_image_turbo.json` | Z-Image Turbo, 1024×1024, 8 steps; times sampling + VAE decode. | Official Comfy-Org `z_image_turbo_bf16`, `qwen_3_4b`, `ae` (ComfyUI lists the download links if they are missing) |

How to use:

1. Restart ComfyUI after installing.
2. Either drag a JSON file onto the ComfyUI canvas, or open **Templates** in the sidebar → **ComfyUI-BenchCard**
   under the custom node section → pick an example.
3. Press **Run**. The card shows in the **Preview as Text** node and is saved under `ComfyUI/output/benchcard/`.
4. Run it again before comparing numbers: the first run includes loading the models from disk (the card marks it as
   a cold start).

In your own workflow: put **BenchCard Start** before the section you want to time (for example the LATENT going into
KSampler) and **BenchCard End** after it (for example the IMAGE from VAE Decode), give both the same `label`, and
connect End's `card` output to a Preview as Text node.

**API format (`api_workflows/`)** is for scripts and the `/prompt` API; these files cannot be dragged onto the
canvas. The Z-Image file uses the fp8 model paths of our test machine; change them to your file names.

## 回應的社群需求 / Community request

ProArt AI Lab 自主提案：社群經常詢問顯卡效能與 VRAM 需求，而既有節點
（例如 comfyui_profilerx、comfyui-profiler、comfyui_ksamplertimer）著重於計時與剖析，
沒有輸出標準化、含完整硬體與設定、可直接分享的紀錄。

## License

MIT

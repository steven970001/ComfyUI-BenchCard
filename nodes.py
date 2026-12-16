"""ComfyUI-BenchCard: shareable, reproducible benchmark cards for ComfyUI workflows.

Place **BenchCard Start** right before the part you want to measure (e.g. pass the LATENT into the sampler
through it) and **BenchCard End** after it (e.g. pass the decoded IMAGE through it). End writes one record with
hardware, driver, software versions, models and settings taken from the workflow, elapsed time, approximate it/s
and the peak VRAM of the PyTorch allocator, as a text card, JSON, and a row in a CSV file.

Pure logic lives in plain functions so tests run without a GPU or a running ComfyUI.
"""
from __future__ import annotations

import csv
import json
import os
import platform
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "benchcard/1"
MODEL_EXTS = (".safetensors", ".ckpt", ".gguf", ".pt", ".pth", ".bin", ".sft", ".onnx")
SAMPLER_HINTS = ("KSampler", "SamplerCustom", "SamplerCustomAdvanced")
CSV_COLUMNS = ["timestamp", "label", "run_index", "cold_start", "gpu", "vram_total_gb", "driver", "torch", "cuda",
               "comfyui", "python", "os", "models", "width", "height", "batch", "frames", "steps", "cfg", "sampler",
               "scheduler", "denoise", "elapsed_s", "sec_per_item", "it_s_approx", "gpu_peak_used_gb",
               "gpu_used_at_start_gb", "peak_alloc_gb", "peak_reserved_gb", "notes", "schema"]
SAMPLE_INTERVAL_S = 0.05
SAMPLER_MAX_S = 4 * 3600


class AnyType(str):
    """Matches every ComfyUI type, so Start/End can pass any value through."""

    def __ne__(self, other):
        return False


ANY = AnyType("*")

# measurements in progress, keyed by label; run counters for cold/warm reporting
_STARTS: dict[str, dict] = {}
_RUNS: dict[str, int] = {}
_ENV_CACHE: dict | None = None


# --------------------------------------------------------------------------- pure helpers
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_workflow(prompt: dict | None) -> dict:
    """Extract models, sampler settings and resolution from an API-format prompt."""
    out = {"models": [], "samplers": [], "width": None, "height": None, "batch": None, "frames": None}
    if not isinstance(prompt, dict):
        return out
    for node_id in sorted(prompt, key=lambda k: (len(str(k)), str(k))):
        node = prompt[node_id]
        if not isinstance(node, dict):
            continue
        ctype = str(node.get("class_type", ""))
        inputs = node.get("inputs") or {}
        for key, val in inputs.items():
            if isinstance(val, str) and val.lower().endswith(MODEL_EXTS) and val not in out["models"]:
                out["models"].append(val)
        if any(h in ctype for h in SAMPLER_HINTS):
            s = {"node": str(node_id), "class_type": ctype}
            for k in ("steps", "cfg", "sampler_name", "scheduler", "denoise"):
                if k in inputs and not isinstance(inputs[k], list):
                    s[k] = inputs[k]
            if "start_at_step" in inputs and "end_at_step" in inputs and _num(inputs.get("steps")):
                a, b = _num(inputs["start_at_step"]), _num(inputs["end_at_step"])
                if a is not None and b is not None:
                    s["steps_run"] = max(0, min(b, inputs["steps"]) - a)
            out["samplers"].append(s)
        if _num(inputs.get("width")) and _num(inputs.get("height")) and out["width"] is None:
            out["width"], out["height"] = inputs["width"], inputs["height"]
            if _num(inputs.get("batch_size")):
                out["batch"] = inputs["batch_size"]
            if _num(inputs.get("length")):
                out["frames"] = inputs["length"]
    return out


def total_steps(samplers: list[dict]) -> int | None:
    total = 0
    for s in samplers:
        n = s.get("steps_run", s.get("steps"))
        if _num(n):
            total += int(n)
    return total or None


def approx_it_s(steps: int | None, elapsed: float | None) -> float | None:
    if not steps or not elapsed or elapsed <= 0:
        return None
    return round(steps / elapsed, 2)


def gb(nbytes) -> float | None:
    return round(nbytes / 1024 ** 3, 2) if _num(nbytes) else None


def build_record(label: str, env: dict, wf: dict, elapsed: float | None, peak_alloc: int | None,
                 peak_reserved: int | None, run_index: int, cold_start: bool | None, notes: str = "",
                 gpu_peak_used: int | None = None, gpu_used_at_start: int | None = None) -> dict:
    steps = total_steps(wf["samplers"])
    first = wf["samplers"][0] if wf["samplers"] else {}
    items = (wf.get("batch") or 1) * (wf.get("frames") or 1)
    return {
        "schema": SCHEMA,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "label": label,
        "run_index": run_index,
        "cold_start": cold_start,
        "hardware": {"gpu": env.get("gpu"), "vram_total_gb": env.get("vram_total_gb"), "driver": env.get("driver")},
        "software": {k: env.get(k) for k in ("torch", "cuda", "comfyui", "python", "os")},
        "workflow": {"models": wf["models"], "width": wf["width"], "height": wf["height"], "batch": wf["batch"],
                     "frames": wf["frames"], "steps": steps, "cfg": first.get("cfg"),
                     "sampler": first.get("sampler_name"), "scheduler": first.get("scheduler"),
                     "denoise": first.get("denoise"), "samplers": wf["samplers"]},
        "result": {"elapsed_s": round(elapsed, 3) if elapsed is not None else None,
                   "sec_per_item": round(elapsed / items, 3) if elapsed is not None else None,
                   "it_s_approx": approx_it_s(steps, elapsed),
                   "gpu_peak_used_gb": gb(gpu_peak_used), "gpu_used_at_start_gb": gb(gpu_used_at_start),
                   "peak_alloc_gb": gb(peak_alloc), "peak_reserved_gb": gb(peak_reserved)},
        "notes": notes or "",
    }


LABELS = {
    "zh-TW": {"title": "ProArt BenchCard", "gpu": "GPU", "driver": "驅動", "model": "模型", "time": "耗時",
              "per": "每張", "peak": "顯存峰值", "reserved": "保留", "gpu_peak": "整張 GPU 已用峰值",
              "at_start": "開始時", "others": "含其他程式", "run": "第 {n} 次", "cold": "冷啟動（含模型載入）",
              "warm": "暖機後", "unknown": "未知", "nostart": "找不到同標籤的 BenchCard Start，無法計時",
              "steps": "步", "batch": "批次", "frames": "影格", "note": "備註", "approx": "約"},
    "en": {"title": "ProArt BenchCard", "gpu": "GPU", "driver": "Driver", "model": "Model", "time": "Time",
           "per": "per item", "peak": "Peak VRAM", "reserved": "reserved", "gpu_peak": "Whole-GPU peak used",
           "at_start": "at start", "others": "includes other programs", "run": "Run #{n}",
           "cold": "cold (includes model load)", "warm": "warm", "unknown": "unknown",
           "nostart": "No BenchCard Start with the same label, so no timing", "steps": "steps", "batch": "batch",
           "frames": "frames", "note": "Note", "approx": "≈"},
}


def format_card(rec: dict, lang: str = "zh-TW") -> str:
    T = LABELS.get(lang, LABELS["en"])
    hw, sw, wf, r = rec["hardware"], rec["software"], rec["workflow"], rec["result"]
    lines = [f"{T['title']} · {rec['label']}"]
    gpu = hw.get("gpu") or T["unknown"]
    if hw.get("vram_total_gb"):
        gpu += f" ({hw['vram_total_gb']} GB)"
    if hw.get("driver"):
        gpu += f" · {T['driver']} {hw['driver']}"
    lines.append(f"{T['gpu']}: {gpu}")
    soft = [f"ComfyUI {sw['comfyui']}" if sw.get("comfyui") else None,
            f"PyTorch {sw['torch']}" if sw.get("torch") else None,
            f"CUDA {sw['cuda']}" if sw.get("cuda") else None, sw.get("os")]
    lines.append(" · ".join(s for s in soft if s))
    if wf["models"]:
        lines.append(f"{T['model']}: " + ", ".join(wf["models"][:4]) + (" …" if len(wf["models"]) > 4 else ""))
    setting = []
    if wf.get("width") and wf.get("height"):
        setting.append(f"{wf['width']}×{wf['height']}")
    if wf.get("frames"):
        setting.append(f"{wf['frames']} {T['frames']}")
    if wf.get("steps"):
        setting.append(f"{wf['steps']} {T['steps']}")
    if wf.get("sampler"):
        setting.append("/".join(str(x) for x in (wf["sampler"], wf.get("scheduler")) if x))
    if wf.get("cfg") is not None:
        setting.append(f"CFG {wf['cfg']}")
    if wf.get("batch"):
        setting.append(f"{T['batch']} {wf['batch']}")
    if setting:
        lines.append(" · ".join(setting))
    if r["elapsed_s"] is None:
        lines.append(T["nostart"])
    else:
        t = f"{T['time']}: {r['elapsed_s']:.2f} s"
        if (wf.get("batch") or 1) * (wf.get("frames") or 1) > 1:
            t += f" ({r['sec_per_item']:.3f} s {T['per']})"
        if r["it_s_approx"]:
            t += f" · {T['approx']}{r['it_s_approx']} it/s"
        lines.append(t)
    if r.get("gpu_peak_used_gb") is not None:
        lines.append(f"{T['gpu_peak']}: {r['gpu_peak_used_gb']} GB ({T['others']}; "
                     f"{T['at_start']} {r['gpu_used_at_start_gb']} GB)")
    if r["peak_alloc_gb"] is not None:
        lines.append(f"PyTorch {T['peak']}: {r['peak_alloc_gb']} GB ({T['reserved']} {r['peak_reserved_gb']} GB)")
    state = T["unknown"] if rec["cold_start"] is None else (T["cold"] if rec["cold_start"] else T["warm"])
    lines.append(f"{T['run'].format(n=rec['run_index'])} · {state}")
    if rec.get("notes"):
        lines.append(f"{T['note']}: {rec['notes']}")
    return "\n".join(lines)


def flat_row(rec: dict) -> dict:
    hw, sw, wf, r = rec["hardware"], rec["software"], rec["workflow"], rec["result"]
    row = {"timestamp": rec["timestamp"], "label": rec["label"], "run_index": rec["run_index"],
           "cold_start": rec["cold_start"], "models": "; ".join(wf["models"]), "notes": rec["notes"],
           "schema": rec["schema"], **hw, **sw,
           **{k: wf.get(k) for k in ("width", "height", "batch", "frames", "steps", "cfg", "sampler", "scheduler",
                                    "denoise")},
           **r}
    return {k: ("" if row.get(k) is None else row[k]) for k in CSV_COLUMNS}


def append_records(folder: Path, rec: dict) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    csv_path, jsonl_path = folder / "benchcards.csv", folder / "benchcards.jsonl"
    new = not csv_path.exists()
    with open(csv_path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        if new:
            w.writeheader()
        w.writerow(flat_row(rec))
    with open(jsonl_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return csv_path, jsonl_path


# --------------------------------------------------------------------------- environment (best effort)
def _torch():
    try:
        import torch  # noqa: PLC0415
        return torch
    except Exception:  # noqa: BLE001
        return None


def driver_version() -> str | None:
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None
    except Exception:  # noqa: BLE001
        return None


def comfyui_version() -> str | None:
    try:
        import comfyui_version  # noqa: PLC0415  (present in ComfyUI's root folder)
        return getattr(comfyui_version, "__version__", None)
    except Exception:  # noqa: BLE001
        return None


def environment(refresh: bool = False) -> dict:
    global _ENV_CACHE
    if _ENV_CACHE is not None and not refresh:
        return _ENV_CACHE
    torch = _torch()
    env = {"gpu": None, "vram_total_gb": None, "driver": None, "torch": None, "cuda": None,
           "comfyui": comfyui_version(), "python": platform.python_version(),
           "os": f"{platform.system()} {platform.release()}"}
    if torch is not None:
        env["torch"] = torch.__version__
        env["cuda"] = torch.version.cuda
        if torch.cuda.is_available():
            idx = torch.cuda.current_device()
            props = torch.cuda.get_device_properties(idx)
            env["gpu"] = props.name
            env["vram_total_gb"] = round(props.total_memory / 1024 ** 3, 1)
            env["driver"] = driver_version()
    _ENV_CACHE = env
    return env


def _loaded_model_ids() -> set | None:
    try:
        import comfy.model_management as mm  # noqa: PLC0415
        return {id(m.model) for m in mm.current_loaded_models}
    except Exception:  # noqa: BLE001
        return None


def output_folder() -> Path:
    if os.environ.get("BENCHCARD_OUTPUT_DIR"):
        return Path(os.environ["BENCHCARD_OUTPUT_DIR"])
    try:
        import folder_paths  # noqa: PLC0415
        return Path(folder_paths.get_output_directory()) / "benchcard"
    except Exception:  # noqa: BLE001
        return Path.cwd() / "output" / "benchcard"


# --------------------------------------------------------------------------- measurement
class GpuMemorySampler:
    """Polls whole-device memory use (cudaMemGetInfo) in a background thread.

    ComfyUI's dynamic VRAM (comfy-aimdo) and other custom allocators keep model weights outside PyTorch's caching
    allocator, so torch.cuda.max_memory_allocated() alone under-reports. The device figure includes every process
    on the GPU, so it also counts other programs; the value at start is recorded for context.
    """

    def __init__(self, torch, device):
        self.torch, self.device = torch, device
        self.start_used = self.peak = self._used()
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, name="BenchCardSampler", daemon=True)
        self._t.start()

    def _used(self):
        try:
            free, total = self.torch.cuda.mem_get_info(self.device)
            return total - free
        except Exception:  # noqa: BLE001
            return None

    def _loop(self):
        t0 = time.monotonic()
        while not self._stop.wait(SAMPLE_INTERVAL_S) and time.monotonic() - t0 < SAMPLER_MAX_S:
            u = self._used()
            if u is not None and (self.peak is None or u > self.peak):
                self.peak = u

    def stop(self):
        u = self._used()
        if u is not None and (self.peak is None or u > self.peak):
            self.peak = u
        self._stop.set()
        self._t.join(timeout=1)
        return self.peak, self.start_used


def start_measure(label: str) -> dict:
    old = _STARTS.pop(label, None)
    if old and old.get("sampler"):
        old["sampler"].stop()
    torch = _torch()
    sampler = None
    if torch is not None and torch.cuda.is_available():
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        sampler = GpuMemorySampler(torch, torch.cuda.current_device())
    st = {"t": time.perf_counter(), "models": _loaded_model_ids(), "sampler": sampler}
    _STARTS[label] = st
    return st


def end_measure(label: str, prompt: dict | None, notes: str = "") -> dict:
    torch = _torch()
    peak_alloc = peak_res = None
    if torch is not None and torch.cuda.is_available():
        torch.cuda.synchronize()
        peak_alloc = torch.cuda.max_memory_allocated()
        peak_res = torch.cuda.max_memory_reserved()
    st = _STARTS.pop(label, None)
    elapsed = time.perf_counter() - st["t"] if st else None
    gpu_peak = gpu_start = None
    if st and st.get("sampler"):
        gpu_peak, gpu_start = st["sampler"].stop()
    cold = None
    now_models = _loaded_model_ids()
    if st and st.get("models") is not None and now_models is not None:
        cold = bool(now_models - st["models"])
    _RUNS[label] = _RUNS.get(label, 0) + 1
    return build_record(label, environment(), parse_workflow(prompt), elapsed, peak_alloc, peak_res,
                        _RUNS[label], cold, notes, gpu_peak, gpu_start)


# --------------------------------------------------------------------------- nodes
class BenchCardStart:
    """Marks where measurement starts. Pass any value through (usually the LATENT going into the sampler)."""

    CATEGORY = "ProArt AI Lab/BenchCard"
    RETURN_TYPES = (ANY,)
    RETURN_NAMES = ("passthrough",)
    FUNCTION = "run"
    DESCRIPTION = "Start a BenchCard measurement. Connect any value; it is passed through unchanged."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"anything": (ANY, {}),
                             "label": ("STRING", {"default": "run", "tooltip": "Must match the End node"})}}

    @classmethod
    def IS_CHANGED(cls, **_kw):
        return float("nan")  # always run, so every queue is measured

    def run(self, anything, label):
        start_measure(label)
        return (anything,)


class BenchCardEnd:
    """Ends the measurement and writes the card (text, JSON, CSV row)."""

    CATEGORY = "ProArt AI Lab/BenchCard"
    RETURN_TYPES = (ANY, "STRING", "STRING")
    RETURN_NAMES = ("passthrough", "card", "json")
    FUNCTION = "run"
    OUTPUT_NODE = True
    DESCRIPTION = "End a BenchCard measurement and write a shareable benchmark card."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"anything": (ANY, {}),
                             "label": ("STRING", {"default": "run"}),
                             "language": (["zh-TW", "en"], {"default": "zh-TW"}),
                             "save_csv": ("BOOLEAN", {"default": True})},
                "optional": {"notes": ("STRING", {"default": "", "multiline": False})},
                "hidden": {"prompt": "PROMPT", "unique_id": "UNIQUE_ID"}}

    @classmethod
    def IS_CHANGED(cls, **_kw):
        return float("nan")

    def run(self, anything, label, language, save_csv, notes="", prompt=None, unique_id=None):
        rec = end_measure(label, prompt, notes)
        card = format_card(rec, language)
        if save_csv:
            try:
                append_records(output_folder(), rec)
            except OSError as e:
                card += f"\n(CSV write failed: {e})"
        return {"ui": {"text": [card]}, "result": (anything, card, json.dumps(rec, ensure_ascii=False))}


class BenchCardSystemInfo:
    """Outputs the hardware / software summary used by the cards."""

    CATEGORY = "ProArt AI Lab/BenchCard"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("info",)
    FUNCTION = "run"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    def run(self):
        env = environment(refresh=True)
        text = "\n".join(f"{k}: {v}" for k, v in env.items() if v is not None)
        return {"ui": {"text": [text]}, "result": (text,)}


NODE_CLASS_MAPPINGS = {
    "BenchCardStart": BenchCardStart,
    "BenchCardEnd": BenchCardEnd,
    "BenchCardSystemInfo": BenchCardSystemInfo,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "BenchCardStart": "BenchCard Start",
    "BenchCardEnd": "BenchCard End (write card)",
    "BenchCardSystemInfo": "BenchCard System Info",
}

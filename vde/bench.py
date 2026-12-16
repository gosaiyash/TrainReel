"""GPU benchmark (report item M5): time, clips/hour, peak VRAM and RAM per run."""
import platform
import time
from pathlib import Path

import psutil

from .pipeline import run


def _peak_ram_mb() -> float:
    m = psutil.Process().memory_info()
    return round(getattr(m, "peak_wset", m.rss) / 2**20, 1)  # peak_wset exists on Windows


def bench(input_dir: Path, out_dir: Path, use_clip: bool = True) -> dict:
    import torch
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    timer: dict = {}
    t0 = time.perf_counter()
    rows = run(input_dir, out_dir, use_clip=use_clip, timer=timer)
    total = time.perf_counter() - t0
    n = len(rows)
    result = {"gpu": gpu, "cpu": platform.processor(), "clips": n,
              "kept": sum(r["status"] == "keep" for r in rows), "total_s": round(total, 2),
              "clips_per_hour": round(n / total * 3600) if total else 0,
              "peak_vram_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1) if torch.cuda.is_available() else 0,
              "peak_ram_mb": _peak_ram_mb(), "stages": {k: round(v, 2) for k, v in timer.items()}}
    _write_md(result, Path(out_dir) / "BENCHMARK.md")
    return result


def _write_md(r: dict, path: Path) -> None:
    rows = "\n".join(f"| {k} | {v} | {round(r['clips'] / v * 3600) if v and k in ('split', 'score', 'clip') else '-'} |"
                     for k, v in r["stages"].items())
    path.write_text(
        f"# Benchmark\n\nGPU: **{r['gpu']}**. {r['clips']} clips ({r['kept']} kept) in {r['total_s']} s, "
        f"**{r['clips_per_hour']} clips/hour** end to end.\n\n"
        f"Peak VRAM: **{r['peak_vram_mb']} MB**. Peak RAM: **{r['peak_ram_mb']} MB**.\n\n"
        f"| Stage | Seconds | Clips/hour (this stage alone) |\n|---|---|---|\n{rows}\n", encoding="utf-8")

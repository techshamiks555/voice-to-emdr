"""Hardware capture for serving and latency rows, which must record the machine exactly."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path


def _cpu_model() -> str:
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def _ram_gib() -> float:
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (ValueError, OSError, AttributeError):
        return 0.0


def _gpus() -> list[dict[str, str]]:
    if shutil.which("nvidia-smi") is None:
        return []
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        name, mem, driver = (x.strip() for x in line.split(","))
        gpus.append({"name": name, "vram": mem, "driver": driver})
    return gpus


def capture() -> dict[str, object]:
    return {
        "cpu": _cpu_model(),
        "cpu_threads": os.cpu_count(),
        "ram_gib": _ram_gib(),
        "gpus": _gpus(),
        "os": platform.platform(),
        "python": platform.python_version(),
    }


def summary(info: dict[str, object] | None = None, *, use_gpu: bool = True) -> str:
    """One-line hardware string for ledger rows."""
    info = info or capture()
    parts = [f"{info['cpu']} ({info['cpu_threads']} threads)", f"{info['ram_gib']} GiB RAM"]
    gpus = info.get("gpus") or []
    if use_gpu and isinstance(gpus, list) and gpus:
        g = gpus[0]
        parts.append(f"{g['name']} {g['vram']} VRAM, driver {g['driver']}")
    else:
        parts.append("CPU only")
    return "; ".join(parts)

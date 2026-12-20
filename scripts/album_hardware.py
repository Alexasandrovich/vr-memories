"""Choose a bounded set of full-precision SHARP workers for this container."""
import math
import os
from pathlib import Path
import platform

GIB = 1024**3
# Leave space for full-resolution float32 activations as well as the weights.
MIN_VRAM = 8 * GIB


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def limits(root=Path("/sys/fs/cgroup")):
    count = os.cpu_count() or 1
    if hasattr(os, "sched_getaffinity"):
        count = min(count, len(os.sched_getaffinity(0)))
    quota = read(root / "cpu.max").split()
    if not quota:
        quota = [read(root / "cpu/cpu.cfs_quota_us"), read(root / "cpu/cpu.cfs_period_us")]
    if len(quota) == 2 and all(x.isdigit() and int(x) > 0 for x in quota):
        count = min(count, math.ceil(int(quota[0]) / int(quota[1])))
    ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    cap = read(root / "memory.max") or read(root / "memory/memory.limit_in_bytes")
    if cap.isdigit():
        ram = min(ram, int(cap))
    return max(1, count), ram


def cuda_devices(cuda):
    usable = []
    try:
        if not cuda.is_available():
            print("CUDA unavailable inside Docker. Using CPU.")
            return []
        count = cuda.device_count()
    except (RuntimeError, AssertionError) as error:
        print(f"CUDA initialization failed ({error}). Using CPU.")
        return []
    for index in range(count):
        try:
            name = cuda.get_device_name(index)
            free, total = cuda.mem_get_info(index)
            suffix = "" if free >= MIN_VRAM else " (skipped, under 8 GiB free)"
            print(f"GPU {index}     {name} · {free/GIB:.1f}/{total/GIB:.1f} GiB free{suffix}")
            if free >= MIN_VRAM:
                usable.append((free, f"cuda:{index}"))
        except (RuntimeError, ValueError, AssertionError) as error:
            print(f"GPU {index} skipped ({error})")
    return [device for _, device in sorted(usable, reverse=True)]


def detect():
    import torch

    cpus, ram = limits()
    cpu = next((line.split(":", 1)[1].strip() for line in read("/proc/cpuinfo").splitlines()
                if line.startswith("model name") and ":" in line), platform.machine())
    print(f"VR Memories · hardware\nCPU       {cpu} · {cpus} logical CPUs\nRAM       {ram/GIB:.1f} GiB in Docker")
    backend = os.getenv("VR_BACKEND", "auto")
    devices = []
    if backend == "mps" and Path("/metal").is_dir():
        devices = ["mps"]
    elif backend in ("auto", "cuda") and torch.version.cuda:
        devices = cuda_devices(torch.cuda)
    # Bound simultaneous CPU-side splat projections and texture work.
    devices = devices[:max(1, ram // (5 * GIB))] or ["cpu"]
    threads = min(6, max(1, cpus // len(devices)))
    torch.set_num_threads(threads)
    print(f"Backend   {', '.join(devices)}\nWorkers   {len(devices)} · {threads} CPU threads each"
          "\nModel     Apple SHARP · full FP32", flush=True)
    if ram < 7 * GIB:
        print("Low Docker memory. Allow about 8 GB or more for new scenes.", flush=True)
    return devices

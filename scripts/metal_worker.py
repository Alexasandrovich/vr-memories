"""Run one native Apple Silicon prediction per request. No listening ports."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def probe():
    import torch
    import sharp_inference  # Check the whole native environment before launching Docker.

    if not torch.backends.mps.is_available():
        sys.exit("Metal is unavailable on this Mac.")
    budget = torch.mps.recommended_max_memory()
    print(f"Metal     {budget / 1024**3:.1f} GiB recommended working set", flush=True)
    if budget < 9 * 1024**3:
        sys.exit("Not enough shared memory for full SHARP on Metal.")
    torch.ones(1, device="mps").cpu()


def predict(folder):
    import numpy as np
    import torch
    from sharp_inference import infer

    with np.load(folder / "input.npz", allow_pickle=False) as data:
        pixels = torch.from_numpy(data["pixels"])
        if pixels.shape != (1, 3, 1536, 1536) or pixels.dtype != torch.float32:
            raise ValueError("Invalid SHARP input")
        started = time.monotonic()
        result = infer("mps", pixels, float(data["ratio"]))
    print(f"Metal inference finished in {time.monotonic() - started:.1f}s", flush=True)
    np.savez(folder / "pending.npz", *(v.numpy() for v in result))
    (folder / "pending.npz").replace(folder / "result.npz")


def serve(args):
    # Isolate requests by launch and photo. Exiting the native child after
    # prediction returns the model and all Metal allocations to the Mac.
    with tempfile.TemporaryDirectory(prefix="bridge-", dir=ROOT) as bridge:
        command = ["docker", "run", "--rm", "--init", "-e", "VR_BACKEND=mps",
                   "-v", f"{bridge}:/metal", "-v", f"{ROOT / 'models'}:/app/models", *args]
        with subprocess.Popen(command, start_new_session=True) as server:
            def stop(*_):
                if server.poll() is None:
                    server.terminate()

            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(sig, stop)
            while server.poll() is None:
                for source in Path(bridge).glob("job-*/input.npz"):
                    folder = source.parent
                    if (folder / "result.npz").exists() or (folder / "failed").exists():
                        continue
                    with subprocess.Popen([sys.executable, __file__, "predict", str(folder)]) as child:
                        deadline = time.monotonic() + 240
                        while child.poll() is None:
                            if server.poll() is not None or not source.exists() or time.monotonic() > deadline:
                                child.kill()
                                break
                            time.sleep(.15)
                    if child.returncode and folder.is_dir():
                        try:
                            (folder / "failed").touch()
                        except FileNotFoundError:
                            pass
                time.sleep(.2)
            return server.returncode


if __name__ == "__main__":
    if sys.argv[1] == "probe":
        probe()
    elif sys.argv[1] == "predict":
        predict(Path(sys.argv[2]))
    elif sys.argv[1] == "serve":
        sys.exit(serve(sys.argv[2:]))

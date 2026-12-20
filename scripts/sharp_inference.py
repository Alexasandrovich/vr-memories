"""Full-precision inference shared by the album and the local Metal helper."""
from pathlib import Path
import threading

import torch

from sharp.models import PredictorParams, create_predictor
from sharp_checkpoint import NAME, fetch

_lock = threading.Lock()
_models = {}


def predictor(device):
    # Serialize the first load (including download and verification). Reuse
    # the read-only file mapping for all cards without copying the CPU model.
    with _lock:
        if device in _models:
            return _models[device]
        if "cpu" not in _models:
            checkpoint = fetch(Path(__file__).resolve().parents[1] / "models" / NAME)
            with torch.device("meta"):
                model = create_predictor(PredictorParams())
            state = torch.load(checkpoint, weights_only=True, map_location="cpu", mmap=True)
            model.load_state_dict(state, assign=True)
            _models["cpu"] = model.eval()
        if device != "cpu":
            # Never move the shared fallback model to a GPU.
            with torch.device("meta"):
                model = create_predictor(PredictorParams())
            model.load_state_dict(_models["cpu"].state_dict(), assign=True)
            _models[device] = model.eval().to(device)
        return _models[device]


def release(device):
    with _lock:
        _models.pop(device, None)


@torch.inference_mode()
def infer(device, pixels, ratio):
    model = predictor(device)
    result = model(pixels.to(device), torch.tensor([ratio], device=device, dtype=torch.float32))
    result = result.to("cpu")
    if not all(torch.isfinite(v).all() for v in result):
        raise ValueError("SHARP returned invalid coordinates")
    return result

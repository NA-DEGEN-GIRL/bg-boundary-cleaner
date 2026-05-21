from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path


AI_MODELS = ("silueta", "u2net", "isnet-general-use", "isnet-anime")


@dataclass(frozen=True)
class ModelSpec:
    url: str
    md5: str
    size: tuple[int, int]
    mean: tuple[float, float, float]
    std: tuple[float, float, float]
    clip: bool = False


MODEL_SPECS = {
    "silueta": ModelSpec(
        url="https://github.com/danielgatis/rembg/releases/download/v0.0.0/silueta.onnx",
        md5="55e59e0d8062d2f5d013f4725ee84782",
        size=(320, 320),
        mean=(0.485, 0.456, 0.406),
        std=(0.229, 0.224, 0.225),
    ),
    "u2net": ModelSpec(
        url="https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx",
        md5="60024c5c889badc19c04ad937298a77b",
        size=(320, 320),
        mean=(0.485, 0.456, 0.406),
        std=(0.229, 0.224, 0.225),
        clip=True,
    ),
    "isnet-general-use": ModelSpec(
        url="https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx",
        md5="fc16ebd8b0c10d971d3513d564d01e29",
        size=(1024, 1024),
        mean=(0.5, 0.5, 0.5),
        std=(1.0, 1.0, 1.0),
    ),
    "isnet-anime": ModelSpec(
        url="https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx",
        md5="6f184e756bb3bd901c8849220a83e38e",
        size=(1024, 1024),
        mean=(0.485, 0.456, 0.406),
        std=(1.0, 1.0, 1.0),
    ),
}


_SESSION_CACHE: dict[str, object] = {}
_SESSION_LOCK = threading.Lock()


def configure_model_home() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        model_dir = Path(base) / "BoundaryCleaner" / "models"
    else:
        model_dir = Path.home() / ".boundary-cleaner" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    os.environ["U2NET_HOME"] = str(model_dir)
    os.environ.setdefault("OMP_NUM_THREADS", str(max(1, min(4, os.cpu_count() or 1))))
    return model_dir


def infer_ai_mask(image, model_name: str):
    if model_name not in MODEL_SPECS:
        raise ValueError(f"Unsupported AI model: {model_name}")

    import numpy as np
    from PIL import Image

    session = _get_session(model_name)
    spec = MODEL_SPECS[model_name]
    input_name = session.get_inputs()[0].name
    outputs = session.run(None, {input_name: _normalize_image(image, spec)})
    pred = outputs[0][:, 0, :, :]

    pred_min = float(np.min(pred))
    pred_max = float(np.max(pred))
    denom = pred_max - pred_min
    if denom <= 1e-8:
        pred = np.zeros_like(pred)
    else:
        pred = (pred - pred_min) / denom
    if spec.clip:
        pred = pred.clip(0.0, 1.0)

    mask = Image.fromarray((np.squeeze(pred) * 255).astype("uint8"), mode="L")
    mask = mask.resize(image.size, Image.Resampling.LANCZOS)
    return np.asarray(mask, dtype=np.uint8)


def _get_session(model_name: str):
    with _SESSION_LOCK:
        cached = _SESSION_CACHE.get(model_name)
        if cached is not None:
            return cached

        import onnxruntime as ort

        options = ort.SessionOptions()
        options.log_severity_level = 3
        options.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
        session = ort.InferenceSession(
            str(_ensure_model_file(model_name)),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        _SESSION_CACHE[model_name] = session
        return session


def _ensure_model_file(model_name: str) -> Path:
    spec = MODEL_SPECS[model_name]
    model_path = configure_model_home() / f"{model_name}.onnx"
    if model_path.exists() and _md5(model_path) == spec.md5:
        return model_path

    model_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f"{model_name}-", suffix=".onnx", dir=model_path.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        urllib.request.urlretrieve(spec.url, temp_path)
        digest = _md5(temp_path)
        if digest != spec.md5:
            raise RuntimeError(f"Downloaded model checksum mismatch for {model_name}.")
        temp_path.replace(model_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()
    return model_path


def _normalize_image(image, spec: ModelSpec):
    import numpy as np
    from PIL import Image

    resized = image.convert("RGB").resize(spec.size, Image.Resampling.LANCZOS)
    array = np.asarray(resized, dtype=np.float32)
    array = array / max(float(np.max(array)), 1e-6)

    mean = np.array(spec.mean, dtype=np.float32).reshape(1, 1, 3)
    std = np.array(spec.std, dtype=np.float32).reshape(1, 1, 3)
    normalized = (array - mean) / std
    normalized = normalized.transpose((2, 0, 1))
    return np.expand_dims(normalized, 0).astype(np.float32)


def _md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

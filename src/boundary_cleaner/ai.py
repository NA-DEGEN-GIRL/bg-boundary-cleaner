from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from PIL import Image


AI_MODELS = ("silueta", "u2net", "isnet-general-use", "isnet-anime")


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


def infer_ai_mask(image: Image.Image, model_name: str) -> np.ndarray:
    if model_name not in AI_MODELS:
        raise ValueError(f"Unsupported AI model: {model_name}")

    configure_model_home()
    from rembg import new_session, remove

    session = new_session(model_name)
    rgb = image.convert("RGB")
    try:
        mask = remove(rgb, session=session, only_mask=True)
    except TypeError:
        rgba = remove(rgb, session=session).convert("RGBA")
        return np.asarray(rgba.getchannel("A"), dtype=np.uint8)

    if isinstance(mask, Image.Image):
        mask_image = mask
    elif isinstance(mask, bytes):
        import io

        mask_image = Image.open(io.BytesIO(mask))
    else:
        mask_array = np.asarray(mask)
        if mask_array.ndim == 3:
            mask_array = mask_array[..., 0]
        return np.clip(mask_array, 0, 255).astype(np.uint8)

    return np.asarray(mask_image.convert("L"), dtype=np.uint8)

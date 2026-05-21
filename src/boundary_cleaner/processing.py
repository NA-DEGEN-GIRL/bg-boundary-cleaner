from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np
from PIL import Image


SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


@dataclass(frozen=True)
class ColorRemovalSettings:
    tolerance: int = 18
    softness: int = 25


@dataclass(frozen=True)
class EdgeSettings:
    threshold: int = 8
    feather: int = 2
    expand_contract: int = 0
    cleanup: int = 1
    spill_reduction: int = 25


def is_supported_image(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def image_hash(image: Image.Image) -> str:
    import hashlib

    rgba = image.convert("RGBA")
    digest = hashlib.sha256()
    digest.update(str(rgba.size).encode("ascii"))
    digest.update(rgba.tobytes())
    return digest.hexdigest()


def compute_color_mask(
    image: Image.Image,
    selected_rgb: tuple[int, int, int],
    settings: ColorRemovalSettings,
) -> np.ndarray:
    """Return foreground alpha, where selected color becomes transparent."""
    distance = compute_color_distance(image, selected_rgb)
    return color_mask_from_distance(distance, settings)


def compute_color_distance(
    image: Image.Image,
    selected_rgb: tuple[int, int, int],
) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)

    sample = np.array([[selected_rgb]], dtype=np.uint8)
    selected_lab = cv2.cvtColor(sample, cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]
    return np.linalg.norm(lab - selected_lab, axis=2)


def color_mask_from_distance(distance: np.ndarray, settings: ColorRemovalSettings) -> np.ndarray:
    tolerance = float(max(0, settings.tolerance))
    softness = float(max(0, settings.softness))
    if softness == 0:
        alpha = np.where(distance <= tolerance, 0, 255)
    else:
        alpha = np.clip((distance - tolerance) / softness, 0.0, 1.0) * 255.0
    return alpha.astype(np.uint8)


def apply_edge_settings(mask: np.ndarray, settings: EdgeSettings) -> np.ndarray:
    alpha = _as_uint8_mask(mask)

    threshold = int(np.clip(settings.threshold, 0, 254))
    if threshold > 0:
        alpha_f = alpha.astype(np.float32)
        alpha_f = np.where(
            alpha_f <= threshold,
            0.0,
            (alpha_f - threshold) * (255.0 / (255.0 - threshold)),
        )
        alpha = np.clip(alpha_f, 0, 255).astype(np.uint8)

    cleanup = int(np.clip(settings.cleanup, 0, 12))
    if cleanup > 0:
        kernel_size = _odd_kernel(cleanup * 2 + 1)
        alpha = cv2.medianBlur(alpha, kernel_size)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
        alpha = cv2.morphologyEx(alpha, cv2.MORPH_CLOSE, kernel)

    amount = int(np.clip(settings.expand_contract, -40, 40))
    if amount != 0:
        radius = abs(amount)
        kernel_size = max(3, _odd_kernel(radius * 2 + 1))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
        if amount > 0:
            alpha = cv2.dilate(alpha, kernel, iterations=1)
        else:
            alpha = cv2.erode(alpha, kernel, iterations=1)

    feather = int(np.clip(settings.feather, 0, 50))
    if feather > 0:
        kernel_size = _odd_kernel(feather * 2 + 1)
        alpha = cv2.GaussianBlur(alpha, (kernel_size, kernel_size), sigmaX=0)

    return alpha.astype(np.uint8)


def apply_mask_to_image(
    image: Image.Image,
    base_mask: np.ndarray,
    settings: EdgeSettings,
    spill_background: tuple[int, int, int] | None = None,
) -> Image.Image:
    adjusted_alpha = apply_edge_settings(base_mask, settings)
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8).copy()

    original_alpha = rgba[..., 3].astype(np.float32) / 255.0
    final_alpha = adjusted_alpha.astype(np.float32) * original_alpha
    rgba[..., 3] = np.clip(final_alpha, 0, 255).astype(np.uint8)

    spill = int(np.clip(settings.spill_reduction, 0, 100))
    if spill > 0:
        background = spill_background or estimate_background_color(rgba[..., :3], rgba[..., 3])
        rgba[..., :3] = reduce_edge_spill(rgba[..., :3], rgba[..., 3], background, spill)

    return Image.fromarray(rgba, mode="RGBA")


def process_color_removal(
    image: Image.Image,
    selected_rgb: tuple[int, int, int],
    color_settings: ColorRemovalSettings,
    edge_settings: EdgeSettings,
) -> tuple[np.ndarray, Image.Image]:
    base_mask = compute_color_mask(image, selected_rgb, color_settings)
    result = apply_mask_to_image(image, base_mask, edge_settings, selected_rgb)
    return base_mask, result


def estimate_background_color(rgb: np.ndarray, alpha: np.ndarray) -> tuple[int, int, int]:
    transparent = alpha < 24
    if np.count_nonzero(transparent) > 16:
        pixels = rgb[transparent]
    else:
        h, w = rgb.shape[:2]
        border: list[np.ndarray] = [
            rgb[: max(1, h // 30), :, :],
            rgb[h - max(1, h // 30) :, :, :],
            rgb[:, : max(1, w // 30), :],
            rgb[:, w - max(1, w // 30) :, :],
        ]
        pixels = np.concatenate([part.reshape(-1, 3) for part in border], axis=0)
    median = np.median(pixels.astype(np.float32), axis=0)
    return tuple(int(np.clip(value, 0, 255)) for value in median)


def reduce_edge_spill(
    rgb: np.ndarray,
    alpha: np.ndarray,
    background: tuple[int, int, int],
    strength: int,
) -> np.ndarray:
    alpha_norm = alpha.astype(np.float32) / 255.0
    edge = (alpha_norm > 0.02) & (alpha_norm < 0.98)
    if not np.any(edge):
        return rgb

    output = rgb.copy()
    bg = np.array(background, dtype=np.float32)
    rgb_edge = rgb[edge].astype(np.float32)
    factor = ((1.0 - alpha_norm[edge]) * (float(strength) / 100.0) * 0.85)[:, None]
    corrected = rgb_edge + (rgb_edge - bg) * factor
    output[edge] = np.clip(corrected, 0, 255).astype(np.uint8)
    return output


def resized_image_for_preview(image: Image.Image, max_dimension: int) -> tuple[Image.Image, float]:
    width, height = image.size
    largest = max(width, height)
    if largest <= max_dimension:
        return image.copy(), 1.0
    scale = max_dimension / float(largest)
    size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    return image.resize(size, Image.Resampling.LANCZOS), scale


def resize_mask(mask: np.ndarray, size: tuple[int, int], interpolation: int = cv2.INTER_AREA) -> np.ndarray:
    width, height = size
    if mask.shape == (height, width):
        return mask.copy()
    return cv2.resize(mask, (width, height), interpolation=interpolation).astype(np.uint8)


def sample_corner_color(image: Image.Image) -> tuple[int, int, int]:
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    h, w = rgb.shape[:2]
    samples = np.array(
        [
            rgb[0, 0],
            rgb[0, w - 1],
            rgb[h - 1, 0],
            rgb[h - 1, w - 1],
        ],
        dtype=np.float32,
    )
    median = np.median(samples, axis=0)
    return tuple(int(value) for value in median)


def suggest_output_path(input_path: str | Path) -> Path:
    path = Path(input_path)
    candidate = path.with_name(f"{path.stem}_transparent.png")
    if not candidate.exists():
        return candidate
    for index in range(2, 10_000):
        numbered = path.with_name(f"{path.stem}_transparent_{index}.png")
        if not numbered.exists():
            return numbered
    raise RuntimeError("Could not find an unused output filename.")


def save_rgba_png(image: Image.Image, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGBA").save(path, format="PNG")
    return path


def _as_uint8_mask(mask: np.ndarray) -> np.ndarray:
    if mask.ndim != 2:
        raise ValueError("Mask must be a 2D alpha array.")
    if mask.dtype == np.uint8:
        return mask.copy()
    return np.clip(mask, 0, 255).astype(np.uint8)


def _odd_kernel(value: int) -> int:
    value = max(1, int(value))
    return value if value % 2 == 1 else value + 1


def coerce_rgb(values: Iterable[int]) -> tuple[int, int, int]:
    rgb = tuple(int(np.clip(v, 0, 255)) for v in values)
    if len(rgb) != 3:
        raise ValueError("RGB value must have exactly three channels.")
    return rgb

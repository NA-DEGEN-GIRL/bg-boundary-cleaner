from pathlib import Path

import numpy as np
from PIL import Image

from boundary_cleaner.processing import (
    ColorRemovalSettings,
    EdgeSettings,
    apply_edge_settings,
    apply_mask_to_image,
    color_mask_from_distance,
    compute_color_mask,
    compute_color_distance,
    resized_image_for_preview,
    resize_mask,
    save_rgba_png,
    suggest_output_path,
)


def test_color_mask_removes_selected_background() -> None:
    image = Image.new("RGB", (16, 16), (255, 255, 255))
    for y in range(5, 11):
        for x in range(5, 11):
            image.putpixel((x, y), (20, 20, 20))

    mask = compute_color_mask(image, (255, 255, 255), ColorRemovalSettings(tolerance=8, softness=0))

    assert mask[0, 0] == 0
    assert mask[8, 8] == 255


def test_softness_creates_partial_alpha_near_tolerance() -> None:
    image = Image.new("RGB", (3, 1))
    image.putpixel((0, 0), (255, 255, 255))
    image.putpixel((1, 0), (245, 245, 245))
    image.putpixel((2, 0), (20, 20, 20))

    mask = compute_color_mask(image, (255, 255, 255), ColorRemovalSettings(tolerance=1, softness=30))

    assert mask[0, 0] == 0
    assert 0 < mask[0, 1] < 255
    assert mask[0, 2] == 255


def test_color_distance_can_be_reused_for_mask_settings() -> None:
    image = Image.new("RGB", (3, 1))
    image.putpixel((0, 0), (255, 255, 255))
    image.putpixel((1, 0), (245, 245, 245))
    image.putpixel((2, 0), (20, 20, 20))

    distance = compute_color_distance(image, (255, 255, 255))
    direct = compute_color_mask(image, (255, 255, 255), ColorRemovalSettings(tolerance=1, softness=30))
    reused = color_mask_from_distance(distance, ColorRemovalSettings(tolerance=1, softness=30))

    assert np.array_equal(direct, reused)


def test_expand_and_contract_change_foreground_area() -> None:
    mask = np.zeros((25, 25), dtype=np.uint8)
    mask[10:15, 10:15] = 255

    expanded = apply_edge_settings(mask, EdgeSettings(threshold=0, expand_contract=2, feather=0, cleanup=0))
    contracted = apply_edge_settings(mask, EdgeSettings(threshold=0, expand_contract=-2, feather=0, cleanup=0))

    assert np.count_nonzero(expanded) > np.count_nonzero(mask)
    assert np.count_nonzero(contracted) < np.count_nonzero(mask)


def test_save_png_preserves_alpha_and_suggests_non_destructive_name(tmp_path: Path) -> None:
    input_path = tmp_path / "sample.jpg"
    input_path.write_bytes(b"placeholder")
    output_path = suggest_output_path(input_path)

    image = Image.new("RGBA", (4, 4), (10, 20, 30, 0))
    saved = save_rgba_png(image, output_path)
    loaded = Image.open(saved)

    assert saved.name == "sample_transparent.png"
    assert input_path.exists()
    assert loaded.mode == "RGBA"
    assert loaded.getpixel((0, 0))[3] == 0


def test_apply_mask_multiplies_existing_alpha() -> None:
    image = Image.new("RGBA", (2, 1), (100, 100, 100, 128))
    mask = np.array([[255, 0]], dtype=np.uint8)

    result = apply_mask_to_image(
        image,
        mask,
        EdgeSettings(threshold=0, feather=0, cleanup=0, spill_reduction=0),
    )

    assert result.getpixel((0, 0))[3] == 128
    assert result.getpixel((1, 0))[3] == 0


def test_preview_image_and_mask_resize_keep_shape() -> None:
    image = Image.new("RGBA", (4000, 2000), (10, 20, 30, 255))
    preview, scale = resized_image_for_preview(image, 1000)
    mask = np.ones((2000, 4000), dtype=np.uint8) * 255
    preview_mask = resize_mask(mask, preview.size)

    assert preview.size == (1000, 500)
    assert scale == 0.25
    assert preview_mask.shape == (500, 1000)

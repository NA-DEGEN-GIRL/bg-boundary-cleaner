from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
PNG_PATH = ASSETS / "app_icon.png"
ICO_PATH = ASSETS / "app_icon.ico"


def rounded_rectangle_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def draw_checker(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], cell: int) -> None:
    x0, y0, x1, y1 = box
    colors = ("#f8fafc", "#cbd5e1")
    for y in range(y0, y1, cell):
        for x in range(x0, x1, cell):
            index = ((x - x0) // cell + (y - y0) // cell) % 2
            draw.rectangle((x, y, min(x + cell, x1), min(y + cell, y1)), fill=colors[index])


def build_icon(size: int = 1024) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle((96, 116, 928, 948), radius=184, fill=(15, 23, 42, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    image.alpha_composite(shadow)

    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    base_mask = rounded_rectangle_mask(800, 176)
    gradient = Image.new("RGBA", (800, 800), (0, 0, 0, 0))
    pixels = gradient.load()
    for y in range(800):
        for x in range(800):
            t = (x + y) / 1600
            r = int(20 + 12 * t)
            g = int(98 + 72 * t)
            b = int(112 + 100 * t)
            pixels[x, y] = (r, g, b, 255)
    base.alpha_composite(gradient, (112, 112))
    base.putalpha(Image.composite(base.getchannel("A"), Image.new("L", (size, size), 0), _paste_mask(size, base_mask, 112, 112)))
    image.alpha_composite(base)

    draw = ImageDraw.Draw(image)
    draw_checker(draw, (222, 222, 802, 802), 72)
    draw.rounded_rectangle((222, 222, 802, 802), radius=92, outline="#0f766e", width=26)

    # Foreground subject and cleaned matte edge.
    draw.ellipse((330, 286, 694, 650), fill="#ffffff", outline="#0f172a", width=18)
    draw.rounded_rectangle((292, 560, 732, 766), radius=86, fill="#ffffff", outline="#0f172a", width=18)
    draw.arc((292, 248, 732, 688), start=214, end=34, fill="#2dd4bf", width=44)

    # Eraser stroke cutting away the background.
    draw.rounded_rectangle((602, 622, 808, 742), radius=42, fill="#f97316", outline="#ffffff", width=16)
    draw.rounded_rectangle((532, 584, 646, 704), radius=34, fill="#fff7ed", outline="#ffffff", width=16)
    draw.line((548, 700, 812, 602), fill="#0f172a", width=18)

    border = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    border_draw = ImageDraw.Draw(border)
    border_draw.rounded_rectangle((112, 112, 912, 912), radius=176, outline=(255, 255, 255, 150), width=18)
    image.alpha_composite(border)

    return image


def _paste_mask(canvas_size: int, mask: Image.Image, x: int, y: int) -> Image.Image:
    canvas = Image.new("L", (canvas_size, canvas_size), 0)
    canvas.paste(mask, (x, y))
    return canvas


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    icon = build_icon()
    icon.save(PNG_PATH)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon.save(ICO_PATH, sizes=sizes)
    print(f"Wrote {PNG_PATH}")
    print(f"Wrote {ICO_PATH}")


if __name__ == "__main__":
    main()

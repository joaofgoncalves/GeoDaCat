"""Draws the Windows icon from the same shape as web/public/icon.svg."""

from pathlib import Path

from PIL import Image, ImageDraw

ACCENT = (10, 102, 112, 255)
HEAD = [(7, 5.5), (12.5, 11), (19.5, 11), (25, 5.5), (27, 18), (21, 26), (11, 26), (5, 18)]
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
TARGET = Path(__file__).resolve().parents[1] / "native" / "winres" / "icon.ico"


def draw(size: int) -> Image.Image:
    scale = size * 8 / 32  # draw eight times larger, then shrink for smooth edges
    image = Image.new("RGBA", (size * 8, size * 8))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((0, 0, size * 8 - 1, size * 8 - 1), radius=7 * scale, fill=ACCENT)
    pen.polygon([(x * scale, y * scale) for x, y in HEAD], fill="white")
    for x in (12, 20):
        box = [(c + d) * scale for d in (-1.7, 1.7) for c in (x, 17.5)]
        pen.ellipse(box, fill=ACCENT)
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    images = [draw(size) for size in SIZES]
    images[-1].save(TARGET, sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(f"{TARGET} ({TARGET.stat().st_size // 1024} KB)")

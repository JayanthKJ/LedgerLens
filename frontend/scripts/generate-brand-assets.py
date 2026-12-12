"""Generate favicon, Apple Touch, PWA, and OpenGraph image derivatives strictly from public/brand/ledgerlens-logo.jpg."""

from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "public" / "brand" / "ledgerlens-logo.jpg"
BRAND_DIR = ROOT / "public" / "brand"
FAVICON_ICO = ROOT / "public" / "favicon.ico"


def make_square_emblem(src_img: Image.Image, pad_ratio: float = 0.06) -> Image.Image:
    w, h = src_img.size
    # Exact emblem bounds measured cleanly inside wave corners: x 26.8%..76.2%, y 6.2%..51.8%
    left = int(round(w * 0.268))
    top = int(round(h * 0.062))
    right = int(round(w * 0.762))
    bottom = int(round(h * 0.518))
    crop = src_img.crop((left, top, right, bottom))

    # Sample true deep-navy center background near top-center so container blends seamlessly
    bg_color = src_img.getpixel((w // 2, int(h * 0.02)))
    cw, ch = crop.size
    side = max(cw, ch)
    canvas_side = int(round(side / (1.0 - 2.0 * pad_ratio)))
    square = Image.new("RGB", (canvas_side, canvas_side), bg_color)
    offset_x = (canvas_side - cw) // 2
    offset_y = (canvas_side - ch) // 2
    square.paste(crop, (offset_x, offset_y))
    return square


def make_og_image(src_img: Image.Image) -> Image.Image:
    target_w, target_h = 1200, 630
    w, h = src_img.size
    # Sample deep-navy background color for outer margins
    bg_color = src_img.getpixel((w // 2, int(h * 0.02)))
    # Fit full 1024x682 cleanly inside 1200x630 preserving 100% of emblem, wordmark, pill & waves
    scale = target_h / h
    resized_w = int(round(w * scale))
    resized = src_img.resize((resized_w, target_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (target_w, target_h), bg_color)
    canvas.paste(resized, ((target_w - resized_w) // 2, 0))
    return canvas


def main() -> None:
    if not SRC.exists():
        raise FileNotFoundError(f"Source logo not found: {SRC}")

    with Image.open(SRC) as im:
        rgb = im.convert("RGB")

        emblem_std = make_square_emblem(rgb, pad_ratio=0.05)
        emblem_maskable = make_square_emblem(rgb, pad_ratio=0.18)

        emblem_std.save(
            FAVICON_ICO,
            format="ICO",
            sizes=[(16, 16), (32, 32), (48, 48)],
        )

        for size, filename in [
            (16, "favicon-16x16.png"),
            (32, "favicon-32x32.png"),
            (180, "apple-touch-icon.png"),
            (192, "icon-192.png"),
            (512, "icon-512.png"),
        ]:
            emblem_std.resize((size, size), Image.Resampling.LANCZOS).save(
                BRAND_DIR / filename, format="PNG", optimize=True
            )

        for size, filename in [
            (192, "icon-maskable-192.png"),
            (512, "icon-maskable-512.png"),
        ]:
            emblem_maskable.resize((size, size), Image.Resampling.LANCZOS).save(
                BRAND_DIR / filename, format="PNG", optimize=True
            )

        og = make_og_image(rgb)
        og.save(BRAND_DIR / "og-image.jpg", format="JPEG", quality=92, optimize=True)

    print("Regenerated brand assets cleanly in", BRAND_DIR)


if __name__ == "__main__":
    main()

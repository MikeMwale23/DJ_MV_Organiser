"""Draw the app icon (a vinyl record with a heat dot) as icon.png and a multi-size icon.ico."""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")


def draw(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = size * 0.04
    d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=size * 0.22, fill=(28, 31, 38, 255))
    c = size / 2
    r = size * 0.36
    d.ellipse([c - r, c - r, c + r, c + r], fill=(20, 22, 27, 255))
    for i in range(1, 7):
        rr = r * (0.42 + i * 0.085)
        d.ellipse([c - rr, c - rr, c + rr, c + rr], outline=(52, 56, 68, 255), width=max(1, size // 220))
    lr = r * 0.36
    d.ellipse([c - lr, c - lr, c + lr, c + lr], fill=(124, 92, 255, 255))
    hr = r * 0.07
    d.ellipse([c - hr, c - hr, c + hr, c + hr], fill=(20, 22, 27, 255))
    # a red "heat" dot with a soft glow
    dr = size * 0.055
    x0, y0 = size * 0.74, size * 0.74
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([x0 - dr * 2.2, y0 - dr * 2.2, x0 + dr * 2.2, y0 + dr * 2.2], fill=(231, 76, 60, 140))
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.03))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)
    d.ellipse([x0 - dr * 1.6, y0 - dr * 1.6, x0 + dr * 1.6, y0 + dr * 1.6], fill=(231, 76, 60, 255))
    return img


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    big = draw(1024)
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(OUT, "icon.png"))
    big.save(os.path.join(OUT, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Icon written to", os.path.normpath(OUT))


if __name__ == "__main__":
    sys.exit(main())

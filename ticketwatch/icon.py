"""The TicketWatch icon (an amber ticket on a dark tile), drawn with Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

AMBER = (245, 184, 61, 255)
DARK = (19, 21, 27, 255)


def make_icon(size: int = 256, alert: bool = False) -> Image.Image:
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=s // 5, fill=DARK)
    # Ticket body with notches on both sides.
    x0, y0, x1, y1 = s * 0.16, s * 0.28, s * 0.84, s * 0.72
    d.rounded_rectangle([x0, y0, x1, y1], radius=s // 14, fill=AMBER)
    r = s * 0.075
    cy = (y0 + y1) / 2
    for cx in (x0, x1):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=DARK)
    # Perforation line.
    px = s * 0.62
    for i in range(5):
        yy = y0 + (y1 - y0) * (0.14 + i * 0.18)
        d.rectangle([px - s * 0.012, yy, px + s * 0.012, yy + s * 0.04], fill=DARK)
    if alert:
        d.ellipse([s * 0.66, s * 0.04, s * 0.96, s * 0.34], fill=(217, 4, 41, 255), outline=DARK, width=max(1, s // 40))
    return img


def write_icons(folder: Path) -> tuple[Path, Path]:
    """PNG (for toasts) and ICO (for the window/exe). Returns their paths."""
    folder.mkdir(parents=True, exist_ok=True)
    png, ico = folder / "icon.png", folder / "icon.ico"
    img = make_icon(256)
    if not png.exists():
        img.save(png)
    if not ico.exists():
        img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
    return png, ico

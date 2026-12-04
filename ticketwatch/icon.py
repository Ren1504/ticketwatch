"""The TicketWatch logo, drawn with Pillow.

A tilted amber-gradient ticket with an eye cut out of it, glowing on a dark
tile. The top bar in ui/index.html has the same drawing as an SVG.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

GOLD = (255, 203, 98)
ORANGE = (245, 154, 60)
TOP = (30, 31, 40)
BOTTOM = (11, 12, 16)
RED = (229, 32, 56, 255)
TILT = 12  # degrees, right side up
SS = 4  # supersampling for smooth edges


def _gradient(size: int, a: tuple, b: tuple, diagonal: bool) -> Image.Image:
    """An RGB gradient from a (top/top-left) to b (bottom/bottom-right)."""
    ramp = Image.linear_gradient("L").resize((size, size))
    if diagonal:
        ramp = ramp.rotate(45, resample=Image.BICUBIC, expand=True)
        ramp = ramp.crop(((ramp.width - size) // 2, (ramp.height - size) // 2,
                          (ramp.width + size) // 2, (ramp.height + size) // 2)).resize((size, size))
    return Image.composite(Image.new("RGB", (size, size), b), Image.new("RGB", (size, size), a), ramp)


def _ticket_mask(n: int) -> Image.Image:
    """White where the ticket is: body minus notches, perforation and eye, plus the pupil."""
    u = n / 100
    m = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(m)
    x0, y0, x1, y1 = 17 * u, 31 * u, 83 * u, 69 * u
    d.rounded_rectangle([x0, y0, x1, y1], radius=7 * u, fill=255)
    for cx in (x0, x1):
        d.ellipse([cx - 7 * u, 50 * u - 7 * u, cx + 7 * u, 50 * u + 7 * u], fill=0)
    for cy in (34.8, 42.4, 50, 57.6, 65.2):
        d.rectangle([64.8 * u, (cy - 2) * u, 67.2 * u, (cy + 2) * u], fill=0)
    # Eye: the overlap of two circles, 30 wide and 17 tall, centred at (42, 50).
    r, off = 17.49 * u, 8.99 * u
    a = Image.new("L", (n, n), 0)
    b = Image.new("L", (n, n), 0)
    ImageDraw.Draw(a).ellipse([42 * u - r, 50 * u - off - r, 42 * u + r, 50 * u - off + r], fill=255)
    ImageDraw.Draw(b).ellipse([42 * u - r, 50 * u + off - r, 42 * u + r, 50 * u + off + r], fill=255)
    m = ImageChops.subtract(m, ImageChops.multiply(a, b))
    ImageDraw.Draw(m).ellipse([37 * u, 45 * u, 47 * u, 55 * u], fill=255)
    return m


def make_icon(size: int = 256, alert: bool = False) -> Image.Image:
    n = size * SS
    u = n / 100
    tile = Image.new("L", (n, n), 0)
    ImageDraw.Draw(tile).rounded_rectangle([0, 0, n - 1, n - 1], radius=22 * u, fill=255)

    img = _gradient(n, TOP, BOTTOM, diagonal=False).convert("RGBA")
    glow = Image.new("L", (n, n), 0)
    ImageDraw.Draw(glow).ellipse([14 * u, 26 * u, 86 * u, 74 * u], fill=150)
    glow = glow.filter(ImageFilter.GaussianBlur(12 * u))
    img = Image.composite(Image.new("RGBA", (n, n), ORANGE + (255,)), img, glow)

    ticket = _ticket_mask(n).rotate(TILT, resample=Image.BICUBIC, center=(n / 2, n / 2))
    img = Image.composite(_gradient(n, GOLD, ORANGE, diagonal=True).convert("RGBA"), img, ticket)

    if alert:
        d = ImageDraw.Draw(img)
        d.ellipse([66 * u, 4 * u, 96 * u, 34 * u], fill=RED, outline=BOTTOM + (255,), width=int(3 * u))

    img.putalpha(tile)
    return img.resize((size, size), Image.LANCZOS)


ICO_SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]


def save_ico(path: Path) -> Path:
    make_icon(256).save(path, sizes=ICO_SIZES)
    return path


def write_icons(folder: Path) -> tuple[Path, Path]:
    """PNG (for toasts) and ICO (for the window). Rewritten each start so a new logo replaces the old one."""
    folder.mkdir(parents=True, exist_ok=True)
    png, ico = folder / "icon.png", folder / "icon.ico"
    make_icon(256).save(png)
    save_ico(ico)
    return png, ico


if __name__ == "__main__":  # python -m ticketwatch.icon out.ico [out.png]
    import sys

    out = [Path(p) for p in sys.argv[1:]] or [Path("icon.ico")]
    for p in out:
        save_ico(p) if p.suffix == ".ico" else make_icon(256).save(p)
        print(p)

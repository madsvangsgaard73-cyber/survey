"""Draws the app icons src/static/icon-192.png and icon-512.png (needs Pillow).

The app's own look: white ground, a black square frame, the signal-red laser dot in the middle.
The motif stays inside the central 80 % so the icon also works as a maskable icon.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
RED = (228, 0, 43)


def icon(n):
    s = n * 4  # draw large, scale down for smooth edges
    im = Image.new("RGB", (s, s), "white")
    d = ImageDraw.Draw(im)
    m, w = int(s * 0.24), int(s * 0.055)
    d.rectangle([m, m, s - m, s - m], outline="black", width=w)
    r = int(s * 0.085)
    c = s // 2
    d.ellipse([c - r, c - r, c + r, c + r], fill=RED)
    return im.resize((n, n), Image.LANCZOS)


for n in (192, 512):
    out = ROOT / "src" / "static" / f"icon-{n}.png"
    icon(n).save(out, optimize=True)
    print(out)

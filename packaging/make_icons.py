"""Make icon.png, icon.ico and icon.icns in the given folder."""
import os, sys

from PIL import Image, ImageDraw

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
S = 2048
k = S / 128
im = Image.new("RGBA", (S, S))
d = ImageDraw.Draw(im)
box = lambda *v: [a * k for a in v]
d.rounded_rectangle(box(8, 8, 120, 120), 24 * k, fill="#2f9e6e")
for x, y, c in ((26, 26, "#fff4d6"), (68, 26, "#f2784b"), (26, 68, "#f7c548"), (68, 68, "#fff4d6")):
    d.rounded_rectangle(box(x, y, x + 34, y + 34), 8 * k, fill=c)
im = im.resize((1024, 1024), Image.LANCZOS)
im.save(os.path.join(out, "icon.png"))
im.save(os.path.join(out, "icon.ico"), sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
im.save(os.path.join(out, "icon.icns"))

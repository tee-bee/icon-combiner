"""Draw made-up rewards-page screenshots, so tests need no real game art."""
import os, random, sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import engine


def page(title, seed, rows=(2, 1)):
    """A tall page: title bar, then sections with the given number of icon rows."""
    rnd = random.Random(seed)
    im = Image.new("RGB", (1920, 260 + sum(r * 366 + 80 for r in rows) + 600), (40, 34, 96))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 1920, 44), fill=(15, 6, 71))
    d.rounded_rectangle((366, 15, 1594, 71), 28, fill=(128, 128, 128))
    d.text((980, 43), title, font=engine.font(32), fill="white", anchor="mm")
    y = 218
    for n in rows:
        d.rectangle((252, y, 291, y + 276 + (n - 1) * 366), fill=(15, 6, 71))
        for r in range(n):
            for c in range(5):
                x, ty = 322 + c * 292, y + 6 + r * 366
                for _ in range(6):
                    a, b = rnd.randrange(150), rnd.randrange(150)
                    d.ellipse((x + a, ty + b, x + a + 70, ty + b + 70), fill=tuple(rnd.randrange(60, 256) for _ in range(3)))
                d.text((x + 112, ty + 254), "10", font=engine.font(30), fill="white", anchor="mm")
        y += n * 366 + 60
    return im


def make(out):
    os.makedirs(out, exist_ok=True)
    for name, title, seed, scrolls in (("a", "Test Game One", 1, (0, 420)), ("b", "Second Sample", 2, (0,)),
                                       ("c", "Hidden Title", 3, (160, 500))):
        im = page(title, seed)
        for i, s in enumerate(scrolls):
            im.crop((0, s, 1920, s + 1080)).save(os.path.join(out, f"{name}{i}.jpg"), quality=92)


if __name__ == "__main__":
    make(sys.argv[1])

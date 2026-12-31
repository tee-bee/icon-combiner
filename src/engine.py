"""Icon Combiner engine: overlapping screenshots (or loose images) -> one image per set.

Nothing is recoloured, re-paired or cut out: every icon stays where it was.
Needs only Pillow and numpy. Titles are read with Tesseract on Linux and the built-in
text recognition on Windows and macOS.
"""
import io, os, re, shutil, subprocess, sys, tempfile
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

# Rewards-page layout, in pixels of a 1080-line screenshot. Other sizes are resized to it.
H, W = 1080, 1920
TILE, COL0, COLSTEP, ROWSTEP = 224, 322, 292, 366
BAR_X = 254
LEFT, RIGHT = 212, 1754      # the part of the screen that holds the icons
PURPLE = (40, 34, 96)


@dataclass
class Shot:
    path: str
    a: np.ndarray            # int16 RGB, 1080 lines
    bg: np.ndarray
    rows: list
    bars: list               # (y0, y1, start_visible, end_visible)


@dataclass
class Set:
    image: Image.Image       # without any added title
    titled: bool             # the screenshots already show the title
    count: int               # source images

    def render(self, name):
        return self.image if self.titled else with_title(self.image, name)


def clean(s):
    """A set's name, punctuation and all. This is what the title bar shows."""
    return " ".join(s.split()) or "Untitled"


def slug(s):
    """The same name made safe as a file name on Linux, Windows and macOS."""
    s = re.sub(r"\s*:", " -", s)
    s = re.sub(r"[/\\|]", "-", s)
    return clean(re.sub(r'[<>"?*\x00-\x1f]', "", s)).strip(" .") or "Untitled"


def dev(a, bg):
    return np.abs(a - bg).sum(-1)


# ------------------------------------------------------------ reading screenshots
def load_rgb(path):
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).convert("RGBA")


def read_shot(path, im):
    """Return a Shot, or None when the image isn't a rewards-page screenshot."""
    if im.width < 960 or abs(im.width / im.height - W / H) > 0.01:
        return None
    im = im.convert("RGB")
    if im.size != (W, H):
        im = im.resize((W, H), Image.LANCZOS)
    a = np.asarray(im).astype(np.int16)
    bg = np.median(a[300:, 180:240].reshape(-1, 3), axis=0).astype(np.int16)
    col = lambda x: a[:, x]
    bar = ((dev(col(BAR_X), bg) > 25) & (dev(col(290), a[:, BAR_X]) < 20)
           & (dev(col(240), bg) < 15) & (dev(col(302), bg) < 15))
    bars = []
    for y0, y1 in runs(bar):
        if y1 - y0 >= 24:
            bars.append((y0, y1, y0 > 2, y1 < H - 2))
    if not bars:
        return None
    rows = set()
    for y0, y1, s, e in bars:
        if s:
            anchor = y0 + 6
        elif e:
            anchor = y1 - 46 - TILE
        else:
            anchor = row_phase(a, bg)
        k = -(anchor // ROWSTEP) - 2
        for y in range(anchor + k * ROWSTEP, H, ROWSTEP):
            if y + TILE > max(y0, 0) and y < y1 and (not s or y >= y0) and (not e or y + TILE <= y1):
                rows.add(y)
    return Shot(path, a, bg, sorted(rows), bars)


def runs(mask):
    d = np.flatnonzero(np.diff(np.r_[0, mask.astype(np.int8), 0]))
    return [(int(p), int(q)) for p, q in d.reshape(-1, 2)]


def row_phase(a, bg):
    """Row position when no section edge is on screen: the gaps must be blank."""
    e = np.minimum(dev(a[:, COL0:COL0 + COLSTEP * 4 + TILE], bg), 60).mean(1)
    y = np.arange(H)
    best = None
    for p in range(ROWSTEP):
        r = (y - p) % ROWSTEP
        gap = ((r >= 227) & (r <= 236)) | ((r >= 276) & (r <= 306)) | ((r >= 353) & (r <= 363))
        score = e[r < TILE].mean() - 6 * e[gap].mean()
        if best is None or score > best[0]:
            best = (score, p)
    return best[1]


# ------------------------------------------------------------ stitching
def offset_between(A, B):
    """dy such that A[y] shows the same thing as B[y - dy], or None."""
    if np.abs(A.bg - B.bg).max() > 6:
        return None
    a, b = A.thumb, B.thumb
    zone = np.zeros(H, bool)
    for r in A.rows:
        zone[max(r, 0):max(r + TILE, 0)] = True
    best = None
    for d0 in {ra - rb for ra in A.rows for rb in B.rows}:
        for dy in range(d0 - 2, d0 + 3):
            lo, hi = max(0, dy), min(H, H + dy)
            if hi - lo < 70:
                continue
            z = zone[lo:hi]
            if z.sum() < 70:
                continue
            pa, pb = a[lo:hi][z], b[lo - dy:hi - dy][z]
            signal = np.abs(pa - A.bg).mean()
            if signal < 1.5:
                continue
            err = np.abs(pa - pb).mean() / signal
            if err < 0.25 and (best is None or err < best[0]):
                best = (err, dy)
    return None if best is None else best[1]


def group_pages(shots):
    for s in shots:
        s.thumb = s.a[:, COL0:COL0 + 4 * COLSTEP + TILE:4]
    pos, pages = {}, []
    for i in range(len(shots)):
        if i in pos:
            continue
        pos[i], todo, page = 0, [i], [i]
        while todo:
            j = todo.pop()
            for k in range(len(shots)):
                if k in pos:
                    continue
                dy = offset_between(shots[j], shots[k])
                if dy is not None:
                    pos[k] = pos[j] + dy
                    todo.append(k)
                    page.append(k)
        pages.append(sorted(((pos[k], shots[k]) for k in page), key=lambda t: t[0]))
    return pages


# ------------------------------------------------------------ text (optional)
def ocr(im):
    """Read one line of light-on-dark text. Uses whatever the system offers; "" if nothing does."""
    im = ImageOps.autocontrast(ImageOps.invert(im.convert("L")))
    im = ImageOps.expand(im.resize((im.width * 2, im.height * 2), Image.LANCZOS), 20, 255)
    read = {"win32": ocr_windows, "darwin": ocr_mac}.get(sys.platform, ocr_tesseract)
    try:
        text = read(im)
    except Exception as e:                    # a missing title must never stop the job
        print(f"Couldn't read a title: {e}", file=sys.stderr)
        return ""
    text = re.sub(r"(™|®|\(TM\)|(?<=[a-z])(?:TM|\"|“|”|'|’)(?!\w))", "", text)
    return " ".join(text.split())


def ocr_tesseract(im):
    if not shutil.which("tesseract"):
        return ""
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        im.save(f.name)
        return subprocess.run(["tesseract", f.name, "-", "--psm", "7"], capture_output=True, text=True,
                              timeout=30, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout


def ocr_windows(im):
    import asyncio
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    reader = OcrEngine.try_create_from_user_profile_languages()
    if reader is None:
        return ""
    w = DataWriter()
    w.write_bytes(im.convert("RGBA").tobytes())
    bitmap = SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), BitmapPixelFormat.RGBA8, im.width, im.height)
    bitmap = SoftwareBitmap.convert(bitmap, BitmapPixelFormat.BGRA8)

    async def go():
        return (await reader.recognize_async(bitmap)).text
    return asyncio.run(go())


def ocr_mac(im):
    import Vision
    from Foundation import NSData
    buf = io.BytesIO()
    im.save(buf, "PNG")
    data = NSData.dataWithBytes_length_(buf.getvalue(), len(buf.getvalue()))
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
    request = Vision.VNRecognizeTextRequest.alloc().init()
    handler.performRequests_error_([request], None)
    return " ".join(str(r.topCandidates_(1)[0].string()) for r in request.results() or [])


def find_title(page):
    """(title text, y of the title bar on the page), or ("", None)."""
    for p, s in page:
        a = s.a
        flat = (np.abs(a[:, 382:388] - a[:, 382:383]).sum(-1).max(1) < 20) & (dev(a[:, 1576], a[:, 384]) < 24) \
            & (dev(a[:, 384], s.bg) > 60) & (dev(a[:, 340], a[:, 384]) > 60) \
            & (dev(a[:, 580], a[:, 384]) < 24) & (dev(a[:, 1460], a[:, 384]) < 24)   # tiles have gaps here
        for y0, y1 in runs(flat):
            if 25 <= y1 - y0 <= 60:
                mid = (y0 + y1) // 2
                crop = a[max(mid - 24, 0):mid + 24, 400:1560]
                return ocr(Image.fromarray(crop.astype(np.uint8))), p + mid - 28
    return "", None


def stitch(page, title_y):
    bg = page[0][1].bg
    top = min(p for p, _ in page)
    height = max(p for p, _ in page) - top + H
    canvas = np.empty((height, W, 3), np.int16)
    canvas[:] = bg
    for p, s in page:
        canvas[p - top:p - top + H] = s.a
    # trim menus above the title and anything after the last section
    first = min(p - top + b[0] for p, s in page for b in s.bars)
    last = max(p - top + b[1] for p, s in page for b in s.bars)
    y0 = title_y - top - 16 if title_y is not None else first - 62
    return Image.fromarray(canvas[max(y0, 0):min(last + 24, height), LEFT:RIGHT].astype(np.uint8))


def font(px):
    for f in ("NotoSans-Regular.ttf", "Ubuntu-R.ttf", "DejaVuSans.ttf", "segoeui.ttf", "Arial.ttf", "Helvetica.ttc"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default(px)


def fitted(draw, text, px, width):
    f = font(px)
    while px > 10 and draw.textlength(text, font=f) > width:
        px -= 2
        f = font(px)
    return f


def with_title(im, name):
    """Add a title bar on top, in the style of the page."""
    out = Image.new("RGB", (im.width, im.height + 96), im.getpixel((2, im.height - 2)))
    out.paste(im, (0, 96))
    d = ImageDraw.Draw(out)
    m = min(154, im.width // 12)
    d.rounded_rectangle((m, 16, im.width - m, 72), 28, fill=(128, 128, 128))
    d.text((im.width // 2, 44), name, font=fitted(d, name, 32, im.width - 2 * m - 40), fill="white", anchor="mm")
    return out


def grid(images):
    """Loose images: one tidy sheet, five across, names underneath."""
    cols = min(5, len(images))
    rows = -(-len(images) // cols)
    sx, sy = COLSTEP, TILE + 76
    out = Image.new("RGB", (max(cols * sx, 584) + 40, rows * sy + 30), PURPLE)
    d = ImageDraw.Draw(out)
    x0 = (out.width - cols * sx) // 2 + (sx - TILE) // 2
    for i, (path, im) in enumerate(images):
        t = ImageOps.contain(im, (TILE, TILE), Image.LANCZOS)
        x, y = x0 + i % cols * sx, 20 + i // cols * sy
        out.paste(t, (x + (TILE - t.width) // 2, y + (TILE - t.height) // 2), t)
        name = os.path.splitext(os.path.basename(path))[0]
        d.text((x + TILE // 2, y + TILE + 24), name, font=fitted(d, name, 22, sx - 16), fill=(230, 226, 240), anchor="mm")
    return out


def merge(a, b, name_a, name_b):
    """Stack two sets that belong together but share no overlapping rows."""
    ia, ib = a.render(name_a), b.image
    out = Image.new("RGB", (max(ia.width, ib.width), ia.height + ib.height), ia.getpixel((2, ia.height - 2)))
    out.paste(ia, ((out.width - ia.width) // 2, 0))
    out.paste(ib, ((out.width - ib.width) // 2, ia.height))
    return Set(out, True, a.count + b.count)


def find_images(inputs):
    out = []
    for p in inputs:
        if os.path.isdir(p):
            for d, dirs, files in os.walk(p):
                dirs.sort()
                out += [os.path.join(d, f) for f in sorted(files) if os.path.splitext(f)[1].lower() in EXTS]
        elif os.path.isfile(p):
            out.append(p)
    return list(dict.fromkeys(os.path.abspath(p) for p in out))


def load_sets(inputs, log=print):
    """Return {name: Set}, one per rewards page and one per folder of loose images."""
    files = find_images(inputs)
    shots, loose, sets = [], defaultdict(list), {}
    for i, f in enumerate(files):
        log(f"Reading {i + 1} of {len(files)}: {os.path.basename(f)}")
        try:
            im = load_rgb(f)
        except Exception as e:
            log(f"Skipped {os.path.basename(f)}: {e}")
            continue
        s = read_shot(f, im)
        if s:
            shots.append(s)
        else:
            loose[os.path.dirname(f)].append((f, im))

    def add(name, value):
        base, n = name, 2
        while name in sets:
            name, n = f"{base} ({n})", n + 1
        sets[name] = value

    if shots:
        log("Matching up screenshots")
        for i, page in enumerate(group_pages(shots)):
            text, y = find_title(page)
            name = clean(text) if text else f"Set {i + 1}"
            add(name, Set(stitch(page, y), y is not None, len(page)))
    for d, ims in loose.items():
        add(clean(os.path.basename(d)), Set(grid(ims), False, len(ims)))
    return sets


def save_one(s, name, path):
    """Save a single set to an exact file. Returns the path written."""
    if not path.lower().endswith(".png"):
        path += ".png"
        if os.path.exists(path):              # the save dialog only checked the name as typed
            raise FileExistsError(f"{os.path.basename(path)} already exists")
    s.render(name).save(path)
    return path


def export(sets, outdir, log=print):
    os.makedirs(outdir, exist_ok=True)
    used = set()
    for name, s in sets.items():
        log(f"Saving {name}")
        base = file = slug(name)
        n = 2
        while file.casefold() in used:        # "A: B" and "A - B" are different sets but the same file name
            file, n = f"{base} ({n})", n + 1
        used.add(file.casefold())
        s.render(name).save(os.path.join(outdir, file + ".png"))

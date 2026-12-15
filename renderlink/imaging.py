"""Frame checks: is the PNG complete, small preview JPG, brightness, test-vs-real comparison, outliers."""
import os
import statistics
import threading

from . import config

from PIL import Image, ImageChops, ImageStat

Image.MAX_IMAGE_PIXELS = None
_valid_cache = {}


def validate_png(p):
    """(ok, reason). Catches empty, half-written and corrupt files."""
    try:
        st = os.stat(p)
    except OSError:
        return False, "file missing"
    key = (p, st.st_size, st.st_mtime)
    if key in _valid_cache:
        return _valid_cache[key]
    res = (True, "")
    if st.st_size < 64:
        res = (False, "empty file")
    else:
        try:
            with open(p, "rb") as f:
                head = f.read(8)
                f.seek(-12, os.SEEK_END)
                tail = f.read()
            if head != b"\x89PNG\r\n\x1a\n":
                res = (False, "not a PNG")
            elif b"IEND" not in tail:
                res = (False, "incomplete file")
            else:
                with Image.open(p) as im:
                    im.verify()
        except Exception as e:
            res = (False, "corrupt file: %s" % e)
    _valid_cache[key] = res
    if len(_valid_cache) > 20000:
        _valid_cache.clear()
    return res


def _flatten(im):
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (24, 24, 28, 255))
        bg.alpha_composite(im)
        im = bg
    return im.convert("RGB")


def luminance(im):
    g = im.convert("L")
    return ImageStat.Stat(g).mean[0] / 255.0


def make_preview(png, jpg, max_side=540):
    """Write a small JPG next to nothing else; returns stats dict."""
    with Image.open(png) as im:
        im.load()
        size = im.size
        im = _flatten(im)
        im.thumbnail((max_side, max_side), Image.LANCZOS)
        lum = luminance(im)
        os.makedirs(os.path.dirname(jpg), exist_ok=True)
        os.makedirs(config.TMP, exist_ok=True)
        tmp = os.path.join(config.TMP, "prev-%d-%s" % (threading.get_ident(), os.path.basename(jpg)))
        im.save(tmp, "JPEG", quality=82)
    from .jobs import _replace
    _replace(tmp, jpg)
    return {"lum": round(lum, 4), "w": size[0], "h": size[1]}


def compare(a, b):
    """Return (difference 0..1, verdict). a/b are image paths."""
    try:
        with Image.open(a) as ia, Image.open(b) as ib:
            ia = _flatten(ia).resize((160, 160), Image.BILINEAR)
            ib = _flatten(ib).resize((160, 160), Image.BILINEAR)
            diff = ImageChops.difference(ia, ib)
            d = sum(ImageStat.Stat(diff).mean) / (3 * 255.0)
    except Exception as e:
        return None, "could not compare: %s" % e
    if d < 0.03:
        return round(d, 4), "OK"
    if d < 0.08:
        return round(d, 4), "Slight difference"
    return round(d, 4), "Large difference"


def outliers(series, window=3):
    """series: list of (key, lum) in frame order. Returns list of (key, lum, neighbour_median, reason)."""
    out = []
    n = len(series)
    for i, (key, lum) in enumerate(series):
        if lum is None:
            continue
        neigh = [series[j][1] for j in range(max(0, i - window), min(n, i + window + 1))
                 if j != i and series[j][1] is not None]
        if len(neigh) < 2:
            continue
        med = statistics.median(neigh)
        if lum < 0.015 and med > 0.05:
            out.append((key, lum, med, "Almost black"))
        elif lum > 0.97 and med < 0.85:
            out.append((key, lum, med, "Almost white"))
        elif abs(lum - med) > max(0.18, 0.6 * med):
            out.append((key, lum, med, "Very different from neighbours"))
    return out

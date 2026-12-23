"""Windows OCR (winocr) batch runner with caching, boxes and color cue."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .clean import CLOCK_RE

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

CLOCK_REGION = (0.0, 0.86, 0.5, 1.0)  # x0, y0, x1, y1 ratios (bottom-left clock area)


def _bbox_of_line(ln):
    ws = ln.get("words") or []
    if not ws:
        return None
    xs0, ys0, xs1, ys1 = [], [], [], []
    for w in ws:
        br = w.get("bounding_rect") or {}
        x = float(br.get("x", 0.0))
        y = float(br.get("y", 0.0))
        xs0.append(x)
        ys0.append(y)
        xs1.append(x + float(br.get("width", 0.0)))
        ys1.append(y + float(br.get("height", 0.0)))
    if not xs0:
        return None
    return min(xs0), min(ys0), max(xs1) - min(xs0), max(ys1) - min(ys0)


def _pink_ratio(arr, x, y, w, h):
    try:
        H, W = arr.shape[:2]
        x0 = max(0, int(x))
        y0 = max(0, int(y))
        x1 = min(W, int(x + w) + 1)
        y1 = min(H, int(y + h) + 1)
        if x1 <= x0 or y1 <= y0:
            return 0.0
        reg = arr[y0:y1, x0:x1].astype("int16")
        r, g, b = reg[..., 0], reg[..., 1], reg[..., 2]
        mask = (r > 200) & (g < 150) & (b > 100) & ((r - g) > 70)
        return float(mask.mean())
    except Exception:
        return 0.0


def ocr_frame(path, clock=True, lang="zh-Hans", fixes=None):
    import winocr
    import numpy as np

    im = Image.open(path).convert("RGB")
    W, H = im.size
    arr = np.asarray(im)
    r = winocr.recognize_pil_sync(im, lang=lang)
    lines = []
    for ln in r.get("lines", []):
        text = (ln.get("text") or "").replace(" ", "")
        bb = _bbox_of_line(ln)
        if not bb or len(text) < 2:
            continue
        x, y, w, h = bb
        lines.append({
            "text": text, "x": round(x, 1), "y": round(y, 1),
            "w": round(w, 1), "h": round(h, 1),
            "pink": round(_pink_ratio(arr, x, y, w, h), 3),
        })
    clock_raw = ""
    if clock:
        try:
            x0, y0, x1, y1 = CLOCK_REGION
            crop = im.crop((int(W * x0), int(H * y0), int(W * x1), int(H * y1)))
            crop = crop.resize((crop.width * 2, crop.height * 2))
            cr = winocr.recognize_pil_sync(crop, lang=lang)
            clock_raw = " ".join((l.get("text") or "") for l in cr.get("lines", []))
            clock_raw = clock_raw.replace(" ", "")
        except Exception:
            clock_raw = ""
    return {
        "file": Path(path).name, "width": W, "height": H,
        "lines": lines, "clock_raw": clock_raw, "error": None,
    }


def run_ocr(frames, out_json, clock=True, force=False, lang="zh-Hans", progress=None):
    """OCR all frames with incremental cache. frames: list of dicts with path & file."""
    out_path = Path(out_json)
    cache = {}
    if out_path.exists() and not force:
        try:
            old = json.loads(out_path.read_text(encoding="utf-8"))
            for e in old.get("frames", []):
                cache[e.get("file")] = e
        except Exception:
            cache = {}
    entries = []
    done = 0
    total = len(frames)
    t0 = time.time()
    for f in frames:
        name = f.get("file")
        cached = cache.get(name)
        try:
            st = os.stat(f["path"])
            sig = "%d:%d" % (st.st_size, int(st.st_mtime))
        except Exception:
            sig = ""
        need = cached is None or (clock and "clock_raw" not in cached) or cached.get("error")
        if not need and cached.get("_sig") and sig and cached.get("_sig") != sig:
            need = True
        if not need:
            entries.append(cached)
            done += 1
            continue
        try:
            entry = ocr_frame(f["path"], clock=clock, lang=lang)
            entry["idx"] = f.get("idx")
            entry["_sig"] = sig
        except Exception as e:  # keep going, record error
            entry = {
                "file": name, "idx": f.get("idx"), "width": 0, "height": 0,
                "lines": [], "clock_raw": "", "error": str(e),
            }
        entries.append(entry)
        done += 1
        if progress and (done % 25 == 0 or done == total):
            progress(done, total, time.time() - t0)
        if done % 20 == 0:
            _save_cache(out_path, entries)
    _save_cache(out_path, entries)
    return entries


def _save_cache(out_path: Path, entries):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(json.dumps({"frames": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out_path)

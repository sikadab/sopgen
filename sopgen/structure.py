"""Structured extraction: label events, slides, meta and profile slot matching."""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from .clean import match_key


def _sim(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _similar(a: str, b: str, threshold: float = 0.7) -> bool:
    if a == b:
        return True
    if not a or not b:
        return False
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) >= 4 and short in long_ and len(short) / len(long_) >= 0.6:
        return True
    return _sim(a, b) >= threshold


def extract_events(frames_clean, timeline_by_idx):
    """Group consecutive frames with similar action labels into label events."""
    events = []
    for fc in frames_clean:
        idx = fc.get("idx")
        tl = timeline_by_idx.get(idx) or {}
        t = tl.get("video_sec")
        if t is None or tl.get("ended"):
            continue
        labels = [l for l in fc["lines"] if l.get("kind") == "label"]
        if not labels:
            continue
        labels_sorted = sorted(labels, key=lambda l: (round(l["y"] / 12.0), l["x"]))
        text = " ".join(l["text"] for l in labels_sorted)
        key = match_key(text)
        if not key:
            continue
        pink = max(l.get("pink", 0.0) for l in labels)
        if events and _similar(key, events[-1]["key"], 0.7):
            ev = events[-1]
            ev["end"] = max(ev["end"], t)
            ev["frames"].append(idx)
            ev["pink"] = max(ev["pink"], pink)
            if len(text) > len(ev["text"]):
                ev["text"] = text
                ev["key"] = key
        else:
            events.append({
                "text": text, "key": key, "start": round(t, 2),
                "end": round(t, 2), "frames": [idx], "pink": round(pink, 3),
            })
    for ev in events:
        ev["frames"] = sorted(set(ev["frames"]))
        ev["start"] = round(ev["start"], 2)
        ev["end"] = round(ev["end"], 2)
        ev["source"] = "label"
    return events


def _slides_match(prev_keys, cur_key):
    if not prev_keys:
        return False
    for pk in prev_keys[-2:]:
        if not pk:
            continue
        if pk in cur_key or cur_key in pk:
            return True
        if _sim(pk, cur_key) >= 0.6:
            return True
    return False


def _aggregate_group(frame_lines, frames_in_group):
    variants = []  # {key,text,count,ys,xs,h}
    for lines in frame_lines:
        for l in lines:
            k = l["key"]
            placed = False
            for v in variants:
                if k == v["key"] or _similar(k, v["key"], 0.82):
                    v["count"] += 1
                    v["ys"].append(l["y"])
                    v["xs"].append(l["x"])
                    if len(l["text"]) > len(v["text"]):
                        v["text"] = l["text"]
                        v["key"] = k
                    placed = True
                    break
            if not placed:
                variants.append({
                    "key": k, "text": l["text"], "count": 1,
                    "ys": [l["y"]], "xs": [l["x"]],
                })
    min_support = max(1, int(round(0.2 * max(1, frames_in_group))))
    kept = [v for v in variants if v["count"] >= min_support]
    # drop fragments contained in a longer variant with at least equal support
    result = []
    for v in sorted(kept, key=lambda x: -len(x["key"])):
        if any((v["key"] in o["key"] and len(v["key"]) < len(o["key"])) for o in kept if o is not v):
            continue
        result.append(v)
    for v in result:
        v["y"] = sum(v["ys"]) / len(v["ys"])
        v["x"] = sum(v["xs"]) / len(v["xs"])
    result.sort(key=lambda v: (round(v["y"] / 16.0), v["x"]))
    out = []
    for v in result:
        out.append({
            "text": v["text"], "key": v["key"], "y": round(v["y"], 1),
            "x": round(v["x"], 1), "support": v["count"],
        })
    return out


def classify_slide(lines):
    text = "".join(l["key"] for l in lines)
    if ("用物准备" in text or ("治疗车上层" in text and "治疗车下层" in text)
            or ("清洁治疗盘" in text and ("利器盒" in text or "医疗废物桶" in text))):
        return "用物准备"
    if (re.search(r"注意事项|注事[顶頂]|掌握正确采集|严格执行查对|严禁在输液", text)
            or "清理用物" in text):
        return "注意事项"
    if "案例" in text or (("患者" in text or "病人" in text) and "岁" in text and "床" in text):
        return "案例"
    if "操作者" in text or "指导老师" in text or "标准化病人" in text:
        return "片头信息"
    return "其它"


def extract_slides(frames_clean, timeline_by_idx):
    groups = []
    for fc in frames_clean:
        idx = fc.get("idx")
        tl = timeline_by_idx.get(idx) or {}
        t = tl.get("video_sec")
        if t is None or tl.get("ended"):
            continue
        lines = [l for l in fc["lines"] if l.get("kind") == "text" and len(l.get("text", "")) >= 2]
        if not lines:
            continue
        lines_sorted = sorted(lines, key=lambda l: (round(l["y"] / 14.0), l["x"]))
        joined = "".join(l["key"] for l in lines_sorted)
        if len(joined) < 4:
            continue
        if groups and _slides_match(groups[-1]["all_keys"], joined):
            g = groups[-1]
            g["end"] = max(g["end"], t)
            g["frames"].append(idx)
            g["frame_lines"].append(lines_sorted)
            g["all_keys"].append(joined)
        else:
            groups.append({
                "start": round(t, 2), "end": round(t, 2), "frames": [idx],
                "frame_lines": [lines_sorted], "all_keys": [joined],
            })
    slides = []
    for gi, g in enumerate(groups):
        lines = _aggregate_group(g["frame_lines"], len(g["frame_lines"]))
        if not lines:
            continue
        cat = classify_slide(lines)
        slides.append({
            "index": gi, "category": cat,
            "start": round(g["start"], 2), "end": round(g["end"], 2),
            "frame_start": min(g["frames"]), "frame_end": max(g["frames"]),
            "frames": sorted(set(g["frames"]))[:40], "lines": lines,
            "text": "".join(l["text"] for l in lines),
        })
    return slides


def extract_meta(frames_clean, fixes=None):
    role_vals = {"operator": Counter(), "patient": Counter(), "teachers": Counter()}
    title_counter = Counter()
    role_re = {
        "operator": re.compile(r"操作者\s*[:：]\s*(.+)"),
        "patient": re.compile(r"标准化?(?:病人|患者)\s*[:：]\s*(.+)"),
        "teachers": re.compile(r"指导老师\s*[:：]\s*(.+)"),
    }
    title_re = re.compile(r"(技术|操作|护理|流程).*(?:考试版|培训版|教学版|版)[）)]?$")
    for fc in frames_clean:
        for l in fc.get("lines", []):
            if l.get("kind") == "noise":
                continue
            t = l.get("text", "")
            for role, rx in role_re.items():
                m = rx.search(t)
                if m:
                    val = m.group(1).strip("：: ")
                    if 1 <= len(val) <= 40:
                        role_vals[role][val] += 1
            if len(t) <= 30 and title_re.search(t) and "注意事项" not in t:
                title_counter[t] += 1
    meta = {}
    for role, cnt in role_vals.items():
        meta[role] = cnt.most_common(1)[0][0] if cnt else None
    meta["video_title"] = title_counter.most_common(1)[0][0] if title_counter else None
    return meta


def _category_lines(slides, category):
    variants = []
    for s in slides:
        if s.get("category") != category:
            continue
        for l in s.get("lines", []):
            k = l["key"]
            placed = False
            for v in variants:
                if k == v["key"] or _similar(k, v["key"], 0.85):
                    v["count"] += 1
                    if len(l["text"]) > len(v["text"]):
                        v["text"] = l["text"]
                        v["key"] = k
                    placed = True
                    break
            if not placed:
                variants.append({"key": k, "text": l["text"], "count": 1, "order": len(variants)})
    return variants


def extract_materials(slides):
    variants = _category_lines(slides, "用物准备")
    if not variants:
        return None
    joined = "".join(v["text"] for v in variants)
    joined = joined.replace("]", "1").replace("．", "、")
    joined = joined.replace("备用1只", "备用1只")
    iu = joined.find("治疗车上层")
    if iu < 0:
        iu = joined.find("上层")
    il = joined.find("治疗车下层")
    if il < 0:
        il = joined.find("下层", iu + 1 if iu >= 0 else 0)
    if iu < 0 or il < 0 or il <= iu:
        return None
    upper = joined[iu:il]
    upper = re.sub(r"^(治疗车上层|上层)[:：]?", "", upper)
    lower = joined[il:]
    lower = re.sub(r"^(治疗车下层|下层)[:：]?", "", lower)
    # cut trailing unrelated title noise
    upper = re.split(r"治疗车上层|用物准备|静脉采血", upper)[0]
    lower = re.split(r"用物准备|静脉采血", lower)[0]

    def split_items(s):
        s = s.strip("、，,；;。 ")
        items = []
        for raw in re.split(r"[、，,；;]", s):
            it = raw.strip("、，,；;。 ")
            if not it:
                continue
            it = it.replace("〈", "（").replace("》", "）").replace("]", "1")
            if not re.search(r"[\u4e00-\u9fff]", it) or len(it) < 2:
                continue
            # drop OCR garbage items containing stray symbols / Latin accents
            if re.search(r"[^\u4e00-\u9fffA-Za-z0-9（）()\-—~～/、.．%+：:]", it):
                continue
            k = match_key(it)
            if any(k == match_key(x) or k in match_key(x) for x in items):
                continue
            items = [x for x in items if match_key(x) not in k]
            items.append(it)
        return items

    up_items = split_items(upper)
    lo_items = split_items(lower)
    if len(up_items) < 3 or len(lo_items) < 2:
        return None
    return {"上层": up_items, "下层": lo_items}


def extract_notes(slides):
    variants = _category_lines(slides, "注意事项")
    if not variants:
        return None
    joined = "".join(v["text"] for v in variants)
    joined = re.sub(r"^(静脉采血技术)?(注意事项|注事[顶頂]|静脉采皿注事[顶頂])[:：]?", "", joined)
    joined = joined.replace("]、", "1、").replace("]、", "1、")
    m = re.search(r"\d+\s*[、.．]", joined)
    if not m:
        return None
    body = joined[m.start():]
    parts = re.split(r"(?=\d+\s*[、.．])", body)
    items = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        p = re.sub(r"^\d+\s*[、.．]\s*", "", p).strip()
        p = p.strip("；;。 ")
        if len(p) >= 8:
            items.append(p + ("。" if not p.endswith("。") else ""))
    if len(items) < 3:
        return None
    return items


def extract_case(slides):
    variants = _category_lines(slides, "案例")
    if not variants:
        return None
    text = "".join(v["text"] for v in variants)
    # UI chrome / title lines precede the patient line; keep from the case text on
    m = re.search(r"(?:患者|病人)\s*[:：]?", text)
    if not m:
        return None
    text = text[m.end():]
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) >= 10 else None


def build_slide_pool(slides):
    pool = []
    for s in slides:
        cat = s.get("category")
        if cat and cat != "其它":
            pool.append({
                "text": cat, "key": match_key(cat), "start": s["start"], "end": s["end"],
                "frames": s.get("frames", [])[:1], "source": "slide",
            })
    return pool


def match_slots(slots, events, slides):
    pool = [{**e, "source": "label"} for e in events] + build_slide_pool(slides)
    pool.sort(key=lambda x: (x.get("start", 0), 0 if x.get("source") == "label" else 1))
    results = {}
    for slot, spec in (slots or {}).items():
        pats = spec.get("patterns") or [slot]
        src = spec.get("source", "any")
        nth = int(spec.get("nth", 1))
        rx = re.compile("|".join("(?:%s)" % p for p in pats), re.I)
        exc = spec.get("exclude") or []
        exrx = re.compile("|".join("(?:%s)" % p for p in exc), re.I) if exc else None
        matches = [e for e in pool if (src == "any" or e.get("source") == src)
                   and rx.search(e.get("text", ""))
                   and not (exrx and exrx.search(e.get("text", "")))]
        matches.sort(key=lambda x: (x.get("start", 0), 0 if x.get("source") == "label" else 1))
        if len(matches) >= nth:
            m = matches[nth - 1]
            results[slot] = {
                "start": m["start"], "end": m["end"], "text": m["text"],
                "source": m["source"], "frames": m.get("frames", [])[:1],
                "nth": nth, "total_matches": len(matches),
            }
        else:
            results[slot] = None
    return results

"""Player-clock parsing and frame timeline calibration."""
from __future__ import annotations

import re
from collections import Counter

TIME_RE = re.compile(r"(\d{1,3})\s*[:：]\s*(\d{2})")


def parse_clock_pairs(text: str):
    """Return list of (minutes, seconds) pairs found in an OCR string."""
    if not text:
        return []
    t = text
    t = t.replace("：", ":").replace("．", ":").replace("。", ":")
    t = re.sub(r"(?<=\d)[Oo](?=\d)", "0", t)
    t = re.sub(r"(?<=\d)[lI|](?=\d)", "1", t)
    pairs = []
    for m in TIME_RE.finditer(t):
        mi, se = int(m.group(1)), int(m.group(2))
        if 0 <= se < 60 and mi <= 600:
            pairs.append((mi, se))
    return pairs


def _normalize_clock(text: str) -> str:
    t = (text or "").replace("：", ":").replace("．", ":").replace("。", ":").replace("／", "/")
    t = t.replace("伊", "0:")
    t = re.sub(r"(?<=\d)[Oo](?=\d)", "0", t)
    t = re.sub(r"(?<=\d)[lI|](?=\d)", "1", t)
    return t


def _parse_clock_part(part: str):
    """Parse one side of a player clock (e.g. '00:02', '03:58', '358', '0400')."""
    if not part:
        return None
    s = re.sub(r"\s+", "", part)
    m = re.search(r"\d", s)
    if not m:
        return None
    s = s[m.start():]
    m2 = re.match(r"(\d{1,3}):(\d{2})", s)
    if m2:
        mi, se = int(m2.group(1)), int(m2.group(2))
        if 0 <= se < 60 and mi <= 600:
            return mi * 60 + se
        return None
    m3 = re.match(r"(\d{3,4})(?!\d)", s)
    if m3:
        tok = m3.group(1)
        mi, se = int(tok[:-2]), int(tok[-2:])
        if 0 <= se < 60 and mi <= 600:
            return mi * 60 + se
    return None


def parse_clock(text: str, total: int | None = None):
    """Parse (position_sec, total_sec) from a clock OCR string.

    Accepts forms like '00:54/13:16', '00：54 / 13：16', '03：58/13：16', '358/13：16',
    '13：1600：02/' (total and current glued together, order insensitive) and lone
    single time values. Returns (pos, total) with either possibly None.
    """
    t = _normalize_clock(text)
    if not t:
        return None, None
    parts = [p for p in re.split(r"/", t) if p.strip()]
    if len(parts) >= 2:
        left = _parse_clock_part(parts[0])
        right = _parse_clock_part(parts[1])
        if left is None or right is None:
            return None, None
        pos, tot = (left, right) if left <= right else (right, left)
        if 5 <= tot <= 4 * 3600:
            return pos, tot
        return None, None
    pairs = parse_clock_pairs(t)
    if not pairs:
        return None, None
    secs = [a * 60 + b for a, b in pairs]
    if len(secs) >= 2:
        cand = [(min(s1, s2), max(s1, s2)) for s1, s2 in zip(secs, secs[1:])]
        cand = [(p, t) for p, t in cand if 5 <= t <= 4 * 3600 and p <= t]
        if cand:
            p, t = max(cand, key=lambda x: x[1])
            return p, t
        return None, None
    return secs[0], None


def calibrate(frames, clock_raw_by_idx, total_hint=None, default_interval_s=None):
    """Map each frame's capture-time ms to source-video time seconds.

    frames: list of dicts with idx, ms (capture/cumulative ms), file.
    clock_raw_by_idx: dict idx -> OCR text of the player clock bar.
    Returns (timeline, info) where timeline is a list parallel to frames.
    """
    ms_list = [float(f.get("ms", 0.0)) for f in frames]
    obs_list = []
    totals = Counter()
    for f, ms in zip(frames, ms_list):
        raw = clock_raw_by_idx.get(f.get("idx"), "")
        p, t = parse_clock(raw)
        obs_list.append((ms, p, t, raw))
        if p is not None and t is not None:
            totals[t] += 1
    total = None
    if totals:
        total = totals.most_common(1)[0][0]
    elif total_hint:
        total = int(total_hint)
    # if we have a total, recover single-time observations
    anchors = []
    for ms, p, t, raw in obs_list:
        if p is None:
            continue
        if t is None:
            if total is None or p > total + 2:
                continue
            # a lone reading equal to the total is the duration display, not the
            # current position (e.g. OCR only captured '13:16' of '00:02/13:16')
            if abs(float(p) - float(total)) <= 1.0:
                continue
        elif total is not None and abs(t - total) > 1:
            continue
        if total is not None and p > total + 2:
            continue
        anchors.append((ms, p))
    # dedupe by ms, sort
    best = {}
    for ms, p in anchors:
        if ms not in best or p < best[ms]:
            best[ms] = p
    anchors = sorted(best.items())
    # drop anchors that go backwards
    cleaned = []
    last_p = -1
    for ms, p in anchors:
        if p < last_p:
            continue
        cleaned.append((ms, p))
        if p > last_p:
            last_p = p
    anchors = cleaned

    info = {
        "mode": "clock_linear",
        "calibrated": False,
        "clock_anchors": len(anchors),
        "total_sec": total,
        "max_anchor_gap_s": 0.0,
        "note": "",
    }
    n = len(frames)
    if len(anchors) < 2:
        # fall back to raw capture / cumulative ms as 1x time
        tl = []
        last = 0.0
        for f, ms in zip(frames, ms_list):
            t = max(last, ms / 1000.0)
            last = t
            tl.append({
                "idx": f.get("idx"), "file": f.get("file"), "ms": ms,
                "video_sec": round(t, 3), "clock_pos": None, "clock_total": total,
                "calibrated": False, "ended": False,
            })
        info["mode"] = "clock_unavailable"
        info["note"] = "no usable player clock anchors; video time approximated by capture time (assumes 1x playback, no speedup/stall correction)"
        return tl, info

    # group consecutive anchors with same displayed second
    groups = []  # [pos, ms_min, ms_max]
    for ms, p in anchors:
        if groups and p == groups[-1][0]:
            groups[-1][2] = ms
        else:
            groups.append([p, ms, ms])

    max_gap = 0.0
    speed_pairs = []
    for g1, g2 in zip(groups, groups[1:]):
        gap = (g2[1] - g1[2]) / 1000.0
        if gap > max_gap:
            max_gap = gap
        dp = g2[0] - g1[0]
        if gap > 0.15 and dp > 0:
            sp = dp / gap
            if 0.2 <= sp <= 6:
                speed_pairs.append((dp, gap))
    if speed_pairs:
        sp_default = sum(dp for dp, _ in speed_pairs) / sum(gap for _, gap in speed_pairs)
        if not (0.2 <= sp_default <= 6):
            sp_default = 1.0
    else:
        sp_default = 1.0
    info["max_anchor_gap_s"] = round(max_gap, 1)

    def map_ms(ms):
        if ms < groups[0][1]:
            sp = sp_default
            return max(0.0, groups[0][0] - (groups[0][1] - ms) / 1000.0 * sp)
        for gi, g in enumerate(groups):
            if g[1] <= ms <= g[2]:
                return float(g[0])
            if gi + 1 < len(groups):
                nxt = groups[gi + 1]
                if g[2] < ms < nxt[1]:
                    dm = nxt[1] - g[2]
                    if dm <= 0:
                        return float(nxt[0])
                    return g[0] + (nxt[0] - g[0]) * (ms - g[2]) / dm
        # after last anchor: extrapolate with the overall robust playback speed
        return groups[-1][0] + (ms - groups[-1][2]) / 1000.0 * sp_default

    tl = []
    last_t = 0.0
    for f, ms in zip(frames, ms_list):
        t = map_ms(ms)
        if total is not None:
            t = min(t, float(total))
        t = max(last_t, t, 0.0)
        last_t = t
        tl.append({
            "idx": f.get("idx"), "file": f.get("file"), "ms": ms,
            "video_sec": round(t, 3), "clock_pos": None, "clock_total": total,
            "calibrated": True, "ended": False,
        })
    info["calibrated"] = True
    return tl, info


def clock_text_from_entry(entry: dict) -> str:
    """Pick the best player-clock OCR text for a frame.

    Full-frame OCR often reads the player clock line ('00:02/13:16') more cleanly
    than the dedicated bottom-left crop (which also catches sidebar UI text), so
    prefer a bottom clock-like line when present.
    """
    raw = entry.get("clock_raw") or ""
    W = float(entry.get("width") or 0)
    H = float(entry.get("height") or 0)
    best = ""
    best_score = -1.0
    for ln in entry.get("lines") or []:
        t = re.sub(r"\s+", "", str(ln.get("text") or ""))
        if not t or not re.search(r"\d", t):
            continue
        x = float(ln.get("x") or 0)
        y = float(ln.get("y") or 0)
        if H and y < H * 0.85:
            continue
        if W and x > W * 0.6:
            continue
        has_slash = ("/" in t or "／" in t)
        has_colon = bool(re.search(r"[:：．。]", t))
        bare = re.fullmatch(r"\d{3,4}", t) is not None
        if not (has_slash or has_colon or bare):
            continue
        score = (20.0 if has_slash else 10.0) + (5.0 if has_colon else 0.0) + len(t) * 0.2
        if score > best_score:
            best_score = score
            best = t
    return best or raw

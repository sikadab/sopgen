"""Text cleaning, OCR fixes, noise filtering and line classification."""
from __future__ import annotations

import re
import unicodedata

CLOCK_RE = re.compile(r"(\d{1,3})\s*[:：]\s*(\d{2})")

GENERIC_FIXES = [
    ("采皿", "采血"),
    ("注事顶", "注意事项"),
    ("事顶", "事项"),
    ("签薯", "签署"),
    ("一冫久性", "一次性"),
    ("冫久性", "次性"),
    ("静泳", "静脉"),
    ("止皿带", "止血带"),
    ("棉鉴", "棉签"),
    ("压追", "压迫"),
    ("患老", "患者"),
    ("核対", "核对"),
    ("氵台", "治"),
    ("济手", "洗手"),
    ("诜手", "洗手"),
    ("冼手", "洗手"),
    ("消击", "消毒"),
    ("注事頂", "注意事项"),
    ("注事顶", "注意事项"),
    ("免洗手消毒液]", "免洗手消毒液1瓶"),
]

# Generic action vocabulary used as a fallback when the label background is not pink
# (e.g. white-box labels or videos without colored labels). Kept specific enough to
# avoid matching long PPT sentences.
DEFAULT_LABEL_PATTERNS = [
    r"规范洗手", r"快速洗手", r"外科洗手法?", r"佩戴口罩?", r"戴口罩", r"戴手套", r"脱手套",
    r"核对", r"查对", r"评估", r"告知", r"解释", r"消毒", r"穿刺", r"进针", r"采血", r"混匀",
    r"拔针", r"按压", r"止血带", r"松拳", r"卧位", r"体位", r"用物准备", r"用物检查", r"药品准备",
    r"整理用物", r"签署", r"测量", r"注射", r"输液", r"换药", r"吸氧", r"导尿", r"插管", r"吸痰",
    r"心电监护", r"心肺复苏", r"除颤", r"雾化", r"留置针", r"标本送", r"操作前", r"操作后",
    r"再次评估", r"身份信息", r"医嘱", r"条码", r"床头卡", r"腕带", r"注意事项", r"记录",
]

META_RE = re.compile(r"^(操作者|标准化病人|指导老师)\s*[:：]|^重播$|^重播[:：]?$")

UI_NOISE_RE = re.compile(
    r"^[\d口囗园阝]{0,2}(消息|文档|AI表格|工作台|通讯录|会议|钉盘|日历|待办|DING|宜搭|项目|邮箱|更多|应用中心|应用搭建)\d*$"
    r"|^\d*e护助手$|^Q?搜索.*$|搜索.*Ctrl.*Shift.*|Ctrl\+Shift\+F"
    r"|^河南省人.*$|^河鬲省.*$|^河南省医$|^HENAN.*$|^[A-Z]{3,}$|^PEOVLF.*$|^IIOSPITA.*$|^IIENAN.*$",
    re.I,
)
WATERMARK_RE = re.compile(r"^[\u4e00-\u9fff]{2,5}\s*\d{4,6}$")


def normalize_display(text: str, fixes=None) -> str:
    """Clean display text: drop whitespace, apply OCR fixes, keep Chinese punctuation."""
    t = re.sub(r"\s+", "", text or "")
    for wrong, right in (fixes or []):
        t = t.replace(wrong, right)
    return t.strip()


def match_key(text: str, fixes=None) -> str:
    """Key used for matching/comparison: NFKC, no whitespace, lower-case."""
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"\s+", "", t)
    for wrong, right in (fixes or []):
        t = t.replace(wrong, right)
    return t.lower().strip("：:，,。.、;；!！?？")


def compile_fixes(profile_fixes, extra=None):
    out = list(GENERIC_FIXES)
    if extra:
        out = list(extra) + out
    if profile_fixes:
        out = list(profile_fixes) + out
    # de-duplicate wrong keys, keep first
    seen = set()
    res = []
    for w, r in out:
        if w and w not in seen:
            seen.add(w)
            res.append((w, r))
    return res


def is_clock_line(norm_text: str) -> bool:
    return bool(CLOCK_RE.search(norm_text)) and len(norm_text) <= 30


def is_noise_line(norm_text: str, raw_text: str, line: dict, frame_w: int, frame_h: int) -> bool:
    t = norm_text
    if len(t) < 2:
        return True
    if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", t):
        return True
    if WATERMARK_RE.match(t) or ("9852" in t and len(t) <= 14):
        return True
    if UI_NOISE_RE.match(t):
        return True
    # hospital logo / watermark line
    if ("人民医院" in t or "HOSPITAL" in t.upper()) and len(t) <= 16:
        return True
    # pure ASCII gibberish (uppercase only, long)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", t))
    if cjk == 0:
        upper = len(re.findall(r"[A-Z]", t))
        lower = len(re.findall(r"[a-z]", t))
        if upper >= 4 and lower == 0 and len(t) >= 5:
            return True
    # lines fully inside the DingTalk left sidebar (x < 14.5% width) are app chrome
    if frame_w >= 900:
        x = line.get("x", 0.0)
        w = line.get("w", 0.0)
        if x + w / 2.0 < frame_w * 0.145 and not re.search(r"\d", t):
            # only drop if it does not look like a real action label
            if len(t) <= 8 and not re.search(r"[:：]", t):
                return True
    # tiny OCR crumbs that are single CJK + digit/symbol
    if len(t) <= 3 and re.search(r"\d", t) and cjk <= 1:
        # keep short real time strings but those are handled as clock earlier
        return True
    return False


class LineClassifier:
    def __init__(self, profile: dict | None = None, extra_fixes=None):
        self.profile = profile or {}
        self.fixes = compile_fixes(self.profile.get("ocr_fixes"), extra_fixes)
        pats = self.profile.get("label_patterns") or DEFAULT_LABEL_PATTERNS
        self.label_re = re.compile("|".join("(?:%s)" % p for p in pats))
        self.pink_threshold = float(self.profile.get("pink_threshold", 0.12))

    def classify_line(self, line: dict, frame_w: int, frame_h: int) -> dict:
        raw = line.get("text", "")
        text = normalize_display(raw, self.fixes)
        key = match_key(raw, self.fixes)
        x, y, w, h = [float(line.get(k, 0.0)) for k in ("x", "y", "w", "h")]
        pink = float(line.get("pink", 0.0))
        y_ratio = (y + h / 2.0) / frame_h if frame_h else 0.0
        out = {
            "text": text, "key": key, "raw": raw, "x": x, "y": y, "w": w, "h": h,
            "pink": pink, "kind": "text",
        }
        if not key:
            out["kind"] = "noise"
            return out
        if is_noise_line(text, raw, line, frame_w, frame_h):
            out["kind"] = "noise"
            return out
        if META_RE.search(text) or ("重播" == key):
            out["kind"] = "meta"
            return out
        if is_clock_line(text) and y_ratio >= 0.72:
            # keep as clock only if the whole line is basically a time expression
            rest = CLOCK_RE.sub("", text)
            rest = re.sub(r"[/／|:：.\s\-]", "", rest)
            if len(rest) <= 3:
                out["kind"] = "clock"
                return out
        is_label = False
        if pink >= self.pink_threshold:
            is_label = True
        elif (len(text) <= 20 and y_ratio >= 0.42 and self.label_re.search(text)
              and not META_RE.search(text)
              and not re.search(r"免洗手消毒液|消毒液\d|治疗盘|棉签|吉尔碘|采血管|利器盒", text)
              and not re.search(r"[，。、；,;]", text)):
            # white-box label: short action phrase only; long PPT sentences with
            # sentence punctuation must stay as slide text
            is_label = True
        if is_label:
            out["kind"] = "label"
        return out

    def classify_frame(self, entry: dict) -> dict:
        w = int(entry.get("width", 0) or 0)
        h = int(entry.get("height", 0) or 0)
        lines = [self.classify_line(ln, w, h) for ln in entry.get("lines", [])]
        return {
            "file": entry.get("file"),
            "width": w,
            "height": h,
            "clock_raw": entry.get("clock_raw", ""),
            "lines": lines,
            "error": entry.get("error"),
        }

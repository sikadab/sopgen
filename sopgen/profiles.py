"""Profile loading (operation-specific templates, slots, fallbacks)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .paths import PROFILES_DIR


def _dir(profiles_dir=None) -> Path:
    return Path(profiles_dir) if profiles_dir else PROFILES_DIR


def list_profiles(profiles_dir=None):
    base = _dir(profiles_dir)
    out = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        pj = d / "profile.json"
        if not pj.is_file():
            continue
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            continue
        data["_dir"] = str(d)
        out.append(data)
    return out


def load_profile_by_dir(d: Path) -> dict:
    d = Path(d)
    pj = d / "profile.json"
    if not pj.is_file():
        raise FileNotFoundError("profile.json 不存在: %s" % d)
    data = json.loads(pj.read_text(encoding="utf-8"))
    data["_dir"] = str(d)
    for key, fname in (("sop_template", "sop.template.md"), ("rubric_template", "rubric.template.md")):
        fp = d / fname
        if fp.is_file():
            data[key] = fp.read_text(encoding="utf-8")
    return data


def find_profile(name, profiles_dir=None):
    """Find a profile matching an operation type (id/title/alias substring)."""
    if not name:
        return None
    key = re.sub(r"\s+", "", str(name)).strip("《》")
    base = _dir(profiles_dir)
    if not base.is_dir():
        return None
    best = None
    for d in sorted(base.iterdir()):
        pj = d / "profile.json"
        if not pj.is_file():
            continue
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            continue
        names = [data.get("id", ""), data.get("display_title", "")] + list(data.get("aliases", []))
        for n in names:
            n = re.sub(r"\s+", "", n or "")
            if not n:
                continue
            if n == key:
                return load_profile_by_dir(d)
            if n in key or key in n:
                best = d
    return load_profile_by_dir(best) if best else None

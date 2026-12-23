"""Project paths and vendored dependency bootstrap."""
from __future__ import annotations

import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
VENDOR_DIR = PROJECT_ROOT / "vendor"
PROFILES_DIR = PACKAGE_DIR / "profiles"
PS_DIR = PACKAGE_DIR / "collect" / "ps"
NAUDIO_DLL = VENDOR_DIR / "naudio" / "NAudio.dll"


def bootstrap_vendor() -> None:
    """Make vendored packages importable (idempotent)."""
    v = str(VENDOR_DIR)
    if VENDOR_DIR.is_dir() and v not in sys.path:
        sys.path.insert(0, v)


def default_output_root() -> Path:
    return PROJECT_ROOT / "output"


def ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p

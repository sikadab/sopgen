"""Mode-1 collection orchestrator: runs bundled PowerShell capture/audio scripts."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent / "collect"


def find_pwsh():
    w = shutil.which("pwsh")
    if w:
        return w
    for cand in (r"C:\Program Files\PowerShell\7\pwsh.exe",
                 r"C:\Program Files\PowerShell\7-preview\pwsh.exe",
                 r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"):
        if Path(cand).is_file():
            return cand
    return None


def _ps_env():
    import os
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    return env


def collect_capture(out_dir, seconds=900, interval_ms=1850, hwnd=0, audio=True, progress=None):
    pwsh = find_pwsh()
    if not pwsh:
        raise RuntimeError("未找到 PowerShell（pwsh 或 powershell.exe），无法执行窗口采集")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old in list(frames_dir.glob("f_*.jpg")) + [frames_dir / "index.csv"]:
        try:
            if old.is_file():
                old.unlink()
        except OSError:
            pass
    cap_ps = SCRIPT_DIR / "capture.ps1"
    rec_ps = SCRIPT_DIR / "record.ps1"
    if not cap_ps.is_file() or not rec_ps.is_file():
        raise FileNotFoundError("缺少采集脚本: %s / %s" % (cap_ps, rec_ps))

    cap_cmd = [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(cap_ps),
               "-dir", str(frames_dir), "-seconds", str(int(seconds)),
               "-intervalMs", str(int(interval_ms)), "-hwnd", str(int(hwnd))]
    cap = subprocess.Popen(cap_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace", env=_ps_env())
    rec = None
    audio_path = out / "audio.wav"
    if audio:
        for old in (audio_path,):
            try:
                if old.is_file():
                    old.unlink()
            except OSError:
                pass
        rec_cmd = [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(rec_ps),
                   "-out", str(audio_path), "-seconds", str(int(seconds))]
        rec = subprocess.Popen(rec_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", env=_ps_env())
    if progress:
        progress("started: 抓帧 %s 秒；请在钉钉客户端中全屏/窗口播放目标视频" % seconds)
    cap_out = cap.communicate()[0] or ""
    rec_out = ""
    if rec is not None:
        rec_out = rec.communicate()[0] or ""
    frame_count = 0
    idx = frames_dir / "index.csv"
    if idx.is_file():
        try:
            with idx.open("r", encoding="utf-8-sig", newline="") as f:
                frame_count = sum(1 for _ in csv.DictReader(f))
        except Exception:
            frame_count = len(list(frames_dir.glob("f_*.jpg")))
    audio_ok = audio_path.is_file() and audio_path.stat().st_size > 44
    meta = {
        "tool": "sopgen-collect",
        "created": datetime.now().isoformat(timespec="seconds"),
        "seconds": int(seconds),
        "interval_ms": int(interval_ms),
        "hwnd": int(hwnd),
        "frames": frame_count,
        "capture_returncode": cap.returncode,
        "capture_log": cap_out.strip()[-2000:],
        "audio": str(audio_path) if audio_ok else None,
        "audio_bytes": audio_path.stat().st_size if audio_ok else 0,
        "audio_returncode": rec.returncode if rec is not None else None,
        "audio_log": rec_out.strip()[-1000:],
        "ok": bool(frame_count > 0),
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if progress:
        progress("finished: frames=%d audio=%s" % (frame_count, audio_ok))
    if frame_count == 0:
        raise RuntimeError("未抓到任何画面帧。请确认钉钉窗口未最小化/未被遮挡且可见；capture 日志：" + cap_out.strip()[-500:])
    return meta

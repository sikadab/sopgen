"""Media probing, frame/audio extraction and existing frame-directory input."""
from __future__ import annotations

import csv
import os
import re
import shutil
import subprocess
from pathlib import Path

from .paths import bootstrap_vendor

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def find_ffmpeg(explicit=None):
    candidates = []
    if explicit:
        candidates.append(explicit)
    env = os.environ.get("FFMPEG_PATH")
    if env:
        candidates.append(env)
    for c in candidates:
        if c and Path(c).is_file():
            return str(Path(c))
    bootstrap_vendor()
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    w = shutil.which("ffmpeg")
    return w


def _run(cmd, timeout=1800):
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
    )


def probe_video(ffmpeg, video):
    r = _run([ffmpeg, "-hide_banner", "-i", str(video)], timeout=90)
    txt = (r.stderr or "") + "\n" + (r.stdout or "")
    info = {"path": str(video), "duration": None, "width": None, "height": None,
            "fps": None, "has_audio": "Audio:" in txt, "has_video": "Video:" in txt}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
    if m:
        info["duration"] = round(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), 3)
    m = re.search(r"Stream #.*?Video:.*?(\d{2,5})x(\d{2,5})", txt)
    if m:
        info["width"] = int(m.group(1))
        info["height"] = int(m.group(2))
    m = re.search(r"(\d+(?:\.\d+)?)\s*fps", txt)
    if m:
        info["fps"] = float(m.group(1))
    if info["duration"] is None and not info["has_video"]:
        raise RuntimeError("无法读取视频信息，文件可能不存在或不是可解码的视频: %s" % video)
    return info


def write_index_csv(frames, csv_path):
    csv_path = Path(csv_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["idx", "ms", "file"])
        for fr in frames:
            w.writerow([fr["idx"], fr["ms"], fr["file"]])


def extract_frames(ffmpeg, video, frames_dir, interval=0.85, start=None, duration=None):
    frames_dir = Path(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old in list(frames_dir.glob("frame_*.jpg")) + list(frames_dir.glob("frame_*.png")):
        try:
            old.unlink()
        except OSError:
            pass
    vf = "fps=%.6f" % (1.0 / float(interval))
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", str(video), "-vf", vf, "-q:v", "2"]
    if duration:
        cmd += ["-t", str(duration)]
    cmd += ["-start_number", "0", str(frames_dir / "frame_%04d.jpg")]
    r = _run(cmd, timeout=3600)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg 抽帧失败: " + (r.stderr or "")[-800:])
    files = sorted(frames_dir.glob("frame_*.jpg"))
    if not files:
        raise RuntimeError("ffmpeg 未产出任何帧: %s" % video)
    base = float(start or 0.0)
    frames = []
    for i, p in enumerate(files):
        t = base + i * float(interval)
        frames.append({"idx": i, "ms": round(t * 1000), "file": p.name, "path": str(p)})
    write_index_csv(frames, frames_dir / "index.csv")
    return frames


def extract_audio(ffmpeg, video, wav_path, start=None, duration=None):
    wav_path = Path(wav_path)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", str(video), "-vn"]
    if duration:
        cmd += ["-t", str(duration)]
    cmd += ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path)]
    r = _run(cmd, timeout=3600)
    return r.returncode == 0 and wav_path.exists() and wav_path.stat().st_size > 44, (r.stderr or "")[-400:]


def convert_audio(ffmpeg, src, dst, ar=16000, ac=1):
    dst = Path(dst)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-ac", str(ac), "-ar", str(ar), "-c:a", "pcm_s16le", str(dst)]
    r = _run(cmd, timeout=1800)
    return r.returncode == 0 and dst.exists() and dst.stat().st_size > 44, (r.stderr or "")[-400:]


def load_frames_dir(frames_dir, index_csv=None, interval=0.85):
    frames_dir = Path(frames_dir)
    if not frames_dir.is_dir():
        raise FileNotFoundError("帧目录不存在: %s" % frames_dir)
    index_csv = Path(index_csv) if index_csv else frames_dir / "index.csv"
    frames = []
    if index_csv.is_file():
        with index_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                name = (row.get("file") or "").strip()
                if not name:
                    continue
                p = frames_dir / name
                if not p.is_file():
                    # tolerate files in subdir
                    p2 = frames_dir / Path(name).name
                    if p2.is_file():
                        p = p2
                    else:
                        continue
                try:
                    idx = int(float(row.get("idx", len(frames))))
                except (TypeError, ValueError):
                    idx = len(frames)
                try:
                    ms = float(row.get("ms", idx * interval * 1000))
                except (TypeError, ValueError):
                    ms = idx * interval * 1000
                frames.append({"idx": idx, "ms": ms, "file": p.name, "path": str(p)})
        frames.sort(key=lambda x: x["idx"])
    if not frames:
        files = sorted([p for p in frames_dir.iterdir() if p.suffix.lower() in IMAGE_EXTS])
        for i, p in enumerate(files):
            frames.append({"idx": i, "ms": round(i * interval * 1000), "file": p.name, "path": str(p)})
    if not frames:
        raise RuntimeError("帧目录中没有可用图片: %s" % frames_dir)
    return frames

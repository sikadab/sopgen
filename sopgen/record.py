"""Screen + system-audio recording for DingTalk courses (Windows).

Records the primary display with ffmpeg ddagrab (H.264 in MKV) and the system
loopback with NAudio (WAV), then muxes them into an MP4 that the normal video
pipeline can parse.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from .collect import SCRIPT_DIR, _ps_env, find_pwsh
from .media import find_ffmpeg

DEFAULT_FPS = 10
DEFAULT_MAX_SECONDS = 7200
DEFAULT_COUNTDOWN = 3


class RecordingError(RuntimeError):
    pass


def fmt_elapsed(seconds):
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return "%02d:%02d:%02d" % (h, m, s) if h else "%02d:%02d" % (m, s)


def build_video_cmd(ffmpeg, out_path, fps=DEFAULT_FPS):
    return [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
        "-init_hw_device", "d3d11va=dd",
        "-filter_complex",
        "ddagrab=output_idx=0:framerate=%d:draw_mouse=0,hwdownload,format=bgra,"
        "scale=trunc(iw/2)*2:trunc(ih/2)*2[v]" % int(fps),
        "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "28", "-pix_fmt", "yuv420p", str(out_path),
    ]


def build_mux_cmd(ffmpeg, video_path, audio_path, out_path):
    cmd = [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_path)]
    if audio_path is not None:
        cmd += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest"]
    else:
        cmd += ["-map", "0:v:0", "-c:v", "copy", "-an"]
    cmd += ["-movflags", "+faststart", str(out_path)]
    return cmd


def _creationflags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _tail(path, limit=1500):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return ""
    return data[-limit:].decode("utf-8", "replace").strip()


def _stop_proc(proc, timeout=15):
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=timeout)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _is_black_screen(ffmpeg, video_path):
    values = []
    for at in (0.5, 3.0):
        try:
            r = subprocess.run(
                [str(ffmpeg), "-v", "error", "-ss", str(at), "-i", str(video_path),
                 "-frames:v", "1", "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                capture_output=True, timeout=30, creationflags=_creationflags())
        except Exception:
            continue
        if r.returncode == 0 and r.stdout:
            values.append(r.stdout[-1])
    return bool(values) and all(v < 8 for v in values)


def record_screen(out_dir, stop_event=None, audio=True, fps=DEFAULT_FPS,
                  max_seconds=DEFAULT_MAX_SECONDS, countdown=DEFAULT_COUNTDOWN,
                  phase=None, tick=None, ffmpeg=None, pwsh=None):
    """Record until stop_event is set or max_seconds elapses; return meta dict.

    phase(text) is called for notable status changes; tick(elapsed_seconds) is
    called roughly once a second while recording.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ff = find_ffmpeg(ffmpeg)
    if not ff:
        raise RecordingError("未找到 ffmpeg，无法录制屏幕。请安装 ffmpeg 或设置 FFMPEG_PATH。")
    if audio:
        ps = pwsh or find_pwsh()
        if not ps:
            raise RecordingError("未找到 PowerShell，无法录制系统声音；可取消勾选“同时录制系统声音”后重试。")
    script = SCRIPT_DIR / "record.ps1"
    if audio and not script.is_file():
        raise RecordingError("缺少录音脚本：%s" % script)

    def emit(text):
        if phase:
            try:
                phase(text)
            except Exception:
                pass

    stop_event = stop_event or threading.Event()
    video_path = out_dir / "video.mkv"
    audio_path = out_dir / "audio.wav"
    mp4_path = out_dir / "course.mp4"
    stop_flag = out_dir / "stop.flag"
    for p in (video_path, audio_path, mp4_path, stop_flag):
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass

    if countdown > 0:
        for left in range(int(countdown), 0, -1):
            emit("倒计时 %d 秒后开始录制；请切回钉钉并准备播放课程" % left)
            for _ in range(5):
                if stop_event.is_set():
                    emit("已取消录制")
                    return {"cancelled": True, "video": None, "seconds": 0, "audio_ok": False}
                time.sleep(0.2)
    if stop_event.is_set():
        emit("已取消录制")
        return {"cancelled": True, "video": None, "seconds": 0, "audio_ok": False}

    video_log_path = out_dir / "ffmpeg.log"
    audio_log_path = out_dir / "audio.log"
    vlog = None
    alog = None
    video = None
    audio_proc = None
    started = 0.0
    early_exit = False
    audio_ok = False
    mux_warning = ""
    try:
        emit("开始录制屏幕（主显示器，%d fps）；请保持钉钉播放窗口可见，不要锁屏" % int(fps))
        vlog = open(video_log_path, "w", encoding="utf-8", errors="replace")
        video = subprocess.Popen(build_video_cmd(ff, video_path, fps),
                                 stdin=subprocess.PIPE, stdout=vlog, stderr=subprocess.STDOUT,
                                 creationflags=_creationflags())
        started = time.monotonic()
        if audio:
            alog = open(audio_log_path, "w", encoding="utf-8", errors="replace")
            acmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                    "-out", str(audio_path), "-seconds", str(int(max_seconds)),
                    "-stopFile", str(stop_flag)]
            audio_proc = subprocess.Popen(acmd, stdout=alog, stderr=subprocess.STDOUT,
                                          env=_ps_env(), creationflags=_creationflags())
            emit("同时录制系统声音（回环）；建议关闭钉钉提示音和其他播放器，避免录进杂音")
        last_tick = -1
        while True:
            elapsed = time.monotonic() - started
            if stop_event.is_set():
                break
            if elapsed >= max_seconds:
                emit("已达到最长录制时长，自动停止录制")
                break
            if video.poll() is not None:
                early_exit = True
                break
            whole = int(elapsed)
            if whole != last_tick:
                last_tick = whole
                if tick:
                    try:
                        tick(elapsed)
                    except Exception:
                        pass
            time.sleep(0.15)

        elapsed_total = time.monotonic() - started
        try:
            stop_flag.write_text("stop", encoding="utf-8")
        except OSError:
            pass
        if video.poll() is None:
            try:
                if video.stdin:
                    video.stdin.write(b"q\n")
                    video.stdin.flush()
                    video.stdin.close()
            except OSError:
                pass
            try:
                video.wait(timeout=20)
            except subprocess.TimeoutExpired:
                _stop_proc(video)
        if audio_proc is not None:
            try:
                audio_proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                _stop_proc(audio_proc)
        if early_exit and (video.returncode not in (0, None)):
            raise RecordingError("录屏进程提前退出（ffmpeg 返回 %s）。请确认桌面会话可正常捕获，并查看日志："
                                 % video.returncode + _tail(video_log_path))
    finally:
        if video is not None and video.poll() is None:
            _stop_proc(video)
        if audio_proc is not None and audio_proc.poll() is None:
            _stop_proc(audio_proc)
        for h in (vlog, alog):
            if h is not None:
                try:
                    h.close()
                except Exception:
                    pass

    if early_exit and not video_path.is_file():
        raise RecordingError("录屏进程提前退出，未生成视频。日志：" + _tail(video_log_path))
    if not video_path.is_file() or video_path.stat().st_size < 1000:
        raise RecordingError("没有生成有效的录制画面（文件为空或过小）。请确认当前桌面未锁屏/休眠，"
                             "且 ffmpeg 支持 ddagrab。日志：" + _tail(video_log_path))

    if audio:
        # 只有 WAV 头（约 78 字节）说明 WASAPI 回环没有采到任何声音；不要拿空音频去封装
        audio_ok = audio_path.is_file() and audio_path.stat().st_size > 4096
        if not audio_ok:
            emit("系统声音没录到（可能没有音频输出设备），将继续生成无声视频")

    emit("正在封装录制文件…")
    mux_log_path = out_dir / "mux.log"
    mp4_ok = False
    if audio_ok:
        r = subprocess.run(build_mux_cmd(ff, video_path, audio_path, mp4_path),
                           capture_output=True, timeout=180, creationflags=_creationflags())
        mux_log_path.write_bytes((r.stdout or b"") + (r.stderr or b""))
        mp4_ok = r.returncode == 0 and mp4_path.is_file() and mp4_path.stat().st_size > 1000
        if not mp4_ok:
            mux_warning = "含音频封装失败，已回退为无声视频。"
    if not mp4_ok:
        if mp4_path.exists():
            try:
                mp4_path.unlink()
            except OSError:
                pass
        r = subprocess.run(build_mux_cmd(ff, video_path, None, mp4_path),
                           capture_output=True, timeout=180, creationflags=_creationflags())
        with open(mux_log_path, "ab") as f:
            f.write((r.stdout or b"") + (r.stderr or b""))
        if r.returncode != 0 or not mp4_path.is_file() or mp4_path.stat().st_size < 1000:
            raise RecordingError("封装 MP4 失败。日志：" + _tail(mux_log_path))
        audio_ok = False

    if _is_black_screen(ff, mp4_path):
        raise RecordingError("录制画面全黑，可能受 DRM 保护、播放器使用硬件叠加，或屏幕处于休眠/锁屏。"
                             "请换用可正常显示的画面播放后重试。")

    seconds = round(elapsed_total, 1) if started else 0
    meta = {
        "tool": "sopgen-record",
        "created": datetime.now().isoformat(timespec="seconds"),
        "video": str(mp4_path),
        "seconds": seconds,
        "fps": int(fps),
        "audio": bool(audio_ok),
        "audio_bytes": audio_path.stat().st_size if audio_ok else 0,
        "bytes": mp4_path.stat().st_size,
        "warning": mux_warning,
        "ffmpeg_log": _tail(video_log_path, 800),
        "audio_log": _tail(audio_log_path, 600),
    }
    try:
        (out_dir / "recording.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    for p in (video_path, audio_path, stop_flag):
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass
    emit("录制完成：%s，%s" % (fmt_elapsed(seconds), "含系统声音" if audio_ok else "无声"))
    return meta

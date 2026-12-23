"""Local web UI for sopgen: upload/local/capture -> docs.

Run: python -m sopgen web [--host 0.0.0.0] [--port 8787] [--open]
"""
from __future__ import annotations

import argparse
import errno
import json
import mimetypes
import re
import socket
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import __version__
from .paths import PROJECT_ROOT, default_output_root

PACKAGE_DIR = Path(__file__).resolve().parent
WEBUI_PATH = PACKAGE_DIR / "webui.html"
OUT_ROOT = PROJECT_ROOT / "out"
WEB_RUN_ROOT = OUT_ROOT / "web"
UPLOAD_ROOT = OUT_ROOT / "web_uploads"
DELIVERY_DIR = PROJECT_ROOT / "交付"
DEMO_DIR = OUT_ROOT / "test_frames"

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME = {
    ".md": "text/markdown; charset=utf-8",
    ".docx": DOCX_MIME,
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}
ALLOWED_SUFFIXES = {".md", ".docx", ".json", ".txt"}

_jobs = {}
_jobs_lock = threading.RLock()
PUBLIC_MODE = False
PUBLIC_UPLOAD_LIMIT = 300 * 1024 * 1024
PUBLIC_MAX_ACTIVE = 2


def _active_jobs_count():
    with _jobs_lock:
        return sum(1 for j in _jobs.values() if j.get("status") in ("queued", "running"))


def _now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _safe_name(s, fallback="run"):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(s or "")).strip(" .")
    s = s[:80].strip(" .")
    return s or fallback


def _new_job(input_type, title):
    job_id = uuid.uuid4().hex[:10]
    job = {
        "id": job_id,
        "input_type": input_type,
        "title": title or "未命名操作",
        "status": "queued",
        "phase": "排队中",
        "message": "",
        "logs": [],
        "progress": {"percent": 0},
        "result": None,
        "files": [],
        "error": None,
        "traceback": None,
        "out_dir": None,
        "record_elapsed": 0,
        "record_seconds": 0,
        "stoppable": False,
        "stop_requested": False,
        "created": _now_text(),
        "started": time.time(),
    }
    with _jobs_lock:
        _jobs[job_id] = job
    return job


def _get_job(job_id):
    with _jobs_lock:
        return _jobs.get(job_id)


def _job_log(job, text):
    line = "%s  %s" % (datetime.now().strftime("%H:%M:%S"), str(text))
    with _jobs_lock:
        job["logs"].append(line)
        if len(job["logs"]) > 200:
            job["logs"] = job["logs"][-200:]


def _public_job(job):
    with _jobs_lock:
        result = job.get("result")
        if PUBLIC_MODE and isinstance(result, dict):
            result = {k: v for k, v in result.items() if k not in ("out_dir", "docs", "traceback")}
        data = {
            "id": job["id"],
            "input_type": job["input_type"],
            "title": job["title"],
            "status": job["status"],
            "phase": job["phase"],
            "logs": job["logs"][-80:],
            "progress": dict(job.get("progress") or {}),
            "result": result,
            "files": list(job.get("files") or []),
            "error": job.get("error"),
            "traceback": None if PUBLIC_MODE else job.get("traceback"),
            "out_dir": None if PUBLIC_MODE else job.get("out_dir"),
            "out_name": Path(job["out_dir"]).name if job.get("out_dir") else "",
            "record_elapsed": job.get("record_elapsed", 0),
            "record_seconds": job.get("record_seconds", 0),
            "stoppable": bool(job.get("stoppable")),
            "stop_requested": bool(job.get("stop_requested")),
            "created": job["created"],
        }
    return data


def _make_out_dir(title):
    root = WEB_RUN_ROOT
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = "%s_%s_%s" % (stamp, _safe_name(title, "run"), uuid.uuid4().hex[:4])
    return root / name


def _file_item(job_id, out_dir, path, label, key, kind, url_base=None, dir_rel=None):
    p = Path(path)
    if not p.is_file():
        return None
    try:
        rel = p.relative_to(Path(out_dir)).as_posix()
    except ValueError:
        rel = p.name
    if dir_rel is not None:
        raw = "/api/history-file?dir=" + quote(dir_rel, safe="") + "&path=" + quote(rel, safe="")
        download = raw + "&download=1"
    elif url_base:
        sep = "&" if "?" in url_base else "?"
        raw = url_base + sep + "path=" + quote(rel, safe="")
        download = raw + "&download=1"
    else:
        prefix = "/api/job/%s/file" % job_id
        raw = prefix + "?path=" + quote(rel, safe="")
        download = raw + "&download=1"
    return {
        "key": key,
        "label": label,
        "kind": kind,
        "name": p.name,
        "path": rel,
        "size": p.stat().st_size,
        "url": raw,
        "download": download,
    }


def _files_for_result(job_id, out_dir, res):
    out_dir = Path(out_dir)
    docs = (res or {}).get("docs") or {}
    specs = [
        ("sop_md", "操作标准 · Markdown", "md"),
        ("sop_docx", "操作标准 · Word", "docx"),
        ("rubric_md", "考生评分标准 · Markdown", "md"),
        ("rubric_docx", "考生评分标准 · Word", "docx"),
    ]
    items = []
    for key, label, kind in specs:
        p = docs.get(key)
        if p:
            it = _file_item(job_id, out_dir, p, label, key, kind)
            if it:
                items.append(it)
    report = out_dir / "review" / "解析质量报告.md"
    if report.is_file():
        it = _file_item(job_id, out_dir, report, "解析质量报告", "report", "md")
        if it:
            items.append(it)
    return items


def _run_pipeline_to_job(job, input_type, input_path, out_dir, kwargs):
    from .pipeline import run_pipeline
    out_dir = Path(out_dir)
    with _jobs_lock:
        job["status"] = "running"
        job["phase"] = "正在读取输入"
        job["out_dir"] = str(out_dir)
    _job_log(job, "开始解析：%s" % (Path(input_path).name if PUBLIC_MODE else input_path))

    def _progress(done, total, elapsed):
        pct = round(done * 100.0 / total, 1) if total else 0
        with _jobs_lock:
            job["progress"] = {"done": done, "total": total, "percent": pct, "elapsed": round(float(elapsed), 1)}
            job["phase"] = "识别画面文字（OCR） %d / %d 帧" % (done, total)
        if done == 0 or done == total or done % 25 == 0:
            _job_log(job, "OCR %d/%d 帧（%.1fs）" % (done, total, elapsed))

    res = run_pipeline(input_type, str(input_path), out_dir=str(out_dir), progress=_progress, **kwargs)
    files = _files_for_result(job["id"], out_dir, res)
    with _jobs_lock:
        job["result"] = res
        job["files"] = files
        job["progress"] = {"percent": 100}
        job["phase"] = "完成"
        job["status"] = "done"
        job["out_dir"] = str(out_dir)
    _job_log(job, "完成：%s，校验%s" % (res.get("duration_text") or "", "通过" if res.get("validation_ok") else "未通过"))
    return res


def _start_pipeline_job(job, input_type, input_path, out_dir, kwargs):
    def work():
        try:
            _run_pipeline_to_job(job, input_type, input_path, out_dir, kwargs)
        except Exception as e:
            _job_log(job, "错误：" + str(e))
            with _jobs_lock:
                job["status"] = "error"
                job["phase"] = "失败"
                job["error"] = str(e)
                job["traceback"] = traceback.format_exc()[-4000:]
    threading.Thread(target=work, daemon=True, name="sopgen-job-" + job["id"]).start()


def _start_capture_job(job, capture_dir, result_dir, seconds, interval_ms, audio, kwargs):
    from .collect import collect_capture

    def work():
        try:
            with _jobs_lock:
                job["status"] = "running"
                job["phase"] = "采集钉钉窗口画面"
                job["out_dir"] = str(capture_dir)
            _job_log(job, "开始采集：%d 秒，每 %d 毫秒一帧。请切到钉钉并播放目标视频。" % (seconds, interval_ms))

            def cap_progress(text):
                _job_log(job, text)

            meta = collect_capture(str(capture_dir), seconds=seconds, interval_ms=interval_ms, hwnd=0,
                                   audio=audio, progress=cap_progress)
            _job_log(job, "采集完成：%s 帧" % meta.get("frames"))
            _run_pipeline_to_job(job, "capture", capture_dir, result_dir, kwargs)
        except Exception as e:
            _job_log(job, "错误：" + str(e))
            with _jobs_lock:
                job["status"] = "error"
                job["phase"] = "失败"
                job["error"] = str(e)
                job["traceback"] = traceback.format_exc()[-4000:]
    threading.Thread(target=work, daemon=True, name="sopgen-cap-" + job["id"]).start()


def _start_record_job(job, out_dir, audio, kwargs):
    from .record import fmt_elapsed, record_screen

    stop_event = threading.Event()
    with _jobs_lock:
        job["stop_event"] = stop_event

    def work():
        try:
            rec_dir = Path(out_dir)
            rec_dir.mkdir(parents=True, exist_ok=True)
            with _jobs_lock:
                job["status"] = "running"
                job["phase"] = "准备录制课程"
                job["out_dir"] = str(rec_dir)
                job["stoppable"] = True
                job["stop_requested"] = False

            def rec_phase(text):
                _job_log(job, text)
                with _jobs_lock:
                    job["phase"] = text

            def rec_tick(elapsed):
                with _jobs_lock:
                    job["record_elapsed"] = round(float(elapsed), 1)
                    job["phase"] = "录制中 " + fmt_elapsed(elapsed)

            meta = record_screen(str(rec_dir), stop_event=stop_event, audio=audio,
                                 phase=rec_phase, tick=rec_tick, max_seconds=7200, countdown=3)
            if meta.get("cancelled"):
                _job_log(job, "录制在倒计时阶段已取消")
                with _jobs_lock:
                    job["record_elapsed"] = 0
                    job["phase"] = "已取消录制"
                    job["status"] = "error"
                    job["error"] = "录制在倒计时阶段已取消。"
                    job["stoppable"] = False
                    job["stop_requested"] = False
                return
            with _jobs_lock:
                job["record_seconds"] = meta.get("seconds", 0)
                job["record_elapsed"] = meta.get("seconds", 0)
                job["stoppable"] = False
                job["stop_requested"] = False
                job["phase"] = "录制完成，准备解析"
            if meta.get("warning"):
                _job_log(job, meta["warning"])
            _job_log(job, "录制完成（%s），开始解析录制文件" % fmt_elapsed(meta.get("seconds", 0)))
            _run_pipeline_to_job(job, "video", meta["video"], rec_dir, kwargs)
        except Exception as e:
            _job_log(job, "错误：" + str(e))
            with _jobs_lock:
                job["status"] = "error"
                job["phase"] = "失败"
                job["error"] = str(e)
                job["traceback"] = traceback.format_exc()[-4000:]
                job["stoppable"] = False
                job["stop_requested"] = False
    threading.Thread(target=work, daemon=True, name="sopgen-rec-" + job["id"]).start()


def _pipeline_kwargs(op_type, profile, interval, date_display, audio):
    kw = {
        "interval": interval,
        "audio": audio,
        "overwrite": False,
    }
    if op_type:
        kw["op_type"] = op_type
    if profile:
        kw["profile_name"] = profile
    if date_display:
        kw["date_display"] = date_display
    return kw


def _parse_float(value, default, low, high):
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = default
    if v < low:
        v = low
    if v > high:
        v = high
    return v


def _sample_roots():
    return {"delivery": DELIVERY_DIR, "demo": DEMO_DIR}


def _sample_doc_files(set_id, root):
    base = root / "docs" if (root / "docs").is_dir() else root
    out = []
    for marker, label in (("操作标准", "操作标准"), ("评分标准", "考生评分标准")):
        for ext, fmt in (("md", "Markdown"), ("docx", "Word")):
            for p in sorted(base.glob("*." + ext)):
                if marker in p.name:
                    kind = ext
                    it = _file_item("", root, p, label + " · " + fmt, marker + "_" + ext, kind, url_base="/api/sample-file?set=" + set_id)
                    if it:
                        out.append(it)
    for cand in (root / "解析质量报告.md", root / "review" / "解析质量报告.md"):
        if cand.is_file():
            it = _file_item("", root, cand, "解析质量报告", "report", "md", url_base="/api/sample-file?set=" + set_id)
            if it:
                out.append(it)
                break
    return out


def _sample_sets():
    sets = []
    meta = {
        "delivery": ("静脉采血技术 · 交付版", "已逐帧核对的人工定稿，可直接打印使用。"),
        "demo": ("静脉采血技术 · 页面解析版", "由 561 帧视频画面自动解析生成，保留 2 处缺失提示。"),
    }
    for set_id in ("delivery", "demo"):
        root = _sample_roots().get(set_id)
        if not root or not root.is_dir():
            continue
        files = _sample_doc_files(set_id, root)
        if not files:
            continue
        title, subtitle = meta[set_id]
        sets.append({"id": set_id, "title": title, "subtitle": subtitle, "files": files})
    return sets


def _history_items(limit=24):
    entries = []
    seen = set()
    roots = [OUT_ROOT, default_output_root()]
    for root in roots:
        try:
            root = root.resolve()
        except OSError:
            continue
        if not root.is_dir():
            continue
        try:
            metas = sorted(root.rglob("meta.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            continue
        for mp in metas:
            try:
                meta = json.loads(mp.read_text(encoding="utf-8"))
            except Exception:
                continue
            docs = meta.get("docs") or {}
            if not docs.get("sop_md") or not docs.get("rubric_md"):
                continue
            out_dir = mp.parent
            try:
                rel_dir = out_dir.relative_to(PROJECT_ROOT).as_posix()
            except ValueError:
                continue
            if rel_dir in seen:
                continue
            files = []
            specs = [
                ("sop_md", "操作标准 · Markdown", "md"),
                ("sop_docx", "操作标准 · Word", "docx"),
                ("rubric_md", "考生评分标准 · Markdown", "md"),
                ("rubric_docx", "考生评分标准 · Word", "docx"),
            ]
            for key, label, kind in specs:
                p = docs.get(key)
                if p and Path(p).is_file():
                    it = _file_item("", out_dir, p, label, key, kind, dir_rel=rel_dir, url_base="")
                    if it:
                        files.append(it)
            report = out_dir / "review" / "解析质量报告.md"
            if report.is_file():
                it = _file_item("", out_dir, report, "解析质量报告", "report", "md", dir_rel=rel_dir, url_base="")
                if it:
                    files.append(it)
            if not files:
                continue
            seen.add(rel_dir)
            try:
                mtime = mp.stat().st_mtime
            except OSError:
                mtime = 0
            entries.append({
                "dir": rel_dir,
                "title": meta.get("display_title") or meta.get("op_type") or out_dir.name,
                "op_type": meta.get("op_type") or "",
                "profile": meta.get("profile"),
                "input_type": meta.get("input_type"),
                "created": meta.get("created") or "",
                "duration_text": meta.get("duration_text") or "",
                "frames": meta.get("frames") or 0,
                "ocr_ok": meta.get("ocr_ok") or 0,
                "ocr_failed": meta.get("ocr_failed") or 0,
                "clock_anchors": (meta.get("timeline") or {}).get("clock_anchors") or 0,
                "calibrated": (meta.get("timeline") or {}).get("calibrated", False),
                "slots_matched": meta.get("slots_matched") or 0,
                "slots_total": meta.get("slots_total") or 0,
                "missing_slots": meta.get("missing_slots") or [],
                "fallbacks_used": meta.get("fallbacks_used") or [],
                "validation_ok": bool(meta.get("validation_ok")),
                "files": files,
                "_mtime": mtime,
            })
    entries.sort(key=lambda x: x.get("_mtime") or 0, reverse=True)
    for e in entries:
        e.pop("_mtime", None)
    return entries[:limit]


def _inside(root, child):
    try:
        root = Path(root).resolve()
        child = Path(child).resolve()
        return child == root or root in child.parents
    except OSError:
        return False


def _lan_urls(port):
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        if ip and not ip.startswith("127."):
            ips.add(ip)
        s.close()
    except OSError:
        pass
    return ["http://%s:%d" % (ip, port) for ip in sorted(ips)]


class SopgenHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    server_version = "sopgen-web/" + __version__
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if args and str(args[0]).startswith(("4", "5")):
            print("[sopgen web] %s" % (fmt % args), flush=True)

    def _send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_error_json(self, code, message):
        self._send_json({"ok": False, "error": message}, code=code)

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0:
            return b""
        return self.rfile.read(length)

    def _read_json(self):
        raw = self._read_body()
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8-sig"))

    def _serve_file(self, target, download=False):
        target = Path(target)
        if not target.is_file():
            self._send_error_json(404, "文件不存在")
            return
        suffix = target.suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            self._send_error_json(403, "不支持的文件类型")
            return
        try:
            data = target.read_bytes()
        except OSError as e:
            self._send_error_json(500, "读取文件失败：%s" % e)
            return
        ctype = MIME.get(suffix, "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if download or suffix == ".docx":
            name = target.name
            ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or ("download" + suffix)
            self.send_header("Content-Disposition", "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (
                ascii_name, quote(name, safe="")))
        else:
            self.send_header("Content-Disposition", "inline; filename*=UTF-8''%s" % quote(target.name, safe=""))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_under(self, root, rel, download=False):
        root = Path(root)
        rel = unquote(str(rel or "")).replace("\\", "/")
        target = (root / rel).resolve()
        if not _inside(root, target):
            self._send_error_json(403, "路径不在允许范围内")
            return
        self._serve_file(target, download)

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        if path in ("/", "/index.html"):
            try:
                data = WEBUI_PATH.read_bytes()
            except OSError as e:
                self._send_error_json(500, "找不到网页文件：%s" % e)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if not head:
                self.wfile.write(data)
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            if path == "/api/info":
                port = self.server.server_address[1]
                host = self.server.server_address[0]
                if PUBLIC_MODE:
                    self._send_json({
                        "ok": True, "name": "sopgen", "version": __version__,
                        "public_mode": True,
                        "upload_limit_mb": PUBLIC_UPLOAD_LIMIT // (1024 * 1024),
                    })
                else:
                    self._send_json({
                        "ok": True, "name": "sopgen", "version": __version__,
                        "public_mode": False,
                        "local_url": "http://127.0.0.1:%d" % port,
                        "lan_urls": _lan_urls(port) if host in ("0.0.0.0", "", "::") else [],
                        "output_root": str(WEB_RUN_ROOT),
                    })
                return
            if path == "/api/profiles":
                from .profiles import list_profiles
                self._send_json([{
                    "id": p.get("id"), "display_title": p.get("display_title"),
                    "aliases": p.get("aliases", []),
                } for p in list_profiles()])
                return
            if path == "/api/samples":
                self._send_json(_sample_sets())
                return
            if path == "/api/history":
                if PUBLIC_MODE:
                    self._send_error_json(403, "公开版不提供运行记录")
                    return
                self._send_json(_history_items())
                return
            if path == "/api/doctor":
                if PUBLIC_MODE:
                    self._send_error_json(403, "公开版不提供环境自检")
                    return
                from .cli import _run_doctor
                self._send_json(_run_doctor())
                return
            if path == "/api/jobs":
                if PUBLIC_MODE:
                    self._send_json([])
                    return
                with _jobs_lock:
                    jobs = [_public_job(j) for j in _jobs.values()]
                jobs.sort(key=lambda x: x.get("created") or "", reverse=True)
                self._send_json(jobs)
                return
            if path.startswith("/api/job/") and path.endswith("/file"):
                parts = path.strip("/").split("/")
                job_id = parts[2] if len(parts) >= 4 else ""
                job = _get_job(job_id)
                if not job or not job.get("out_dir"):
                    self._send_error_json(404, "任务不存在或尚未产生文件")
                    return
                self._serve_under(job["out_dir"], qs.get("path", [""])[0],
                                  download=qs.get("download", ["0"])[0] in ("1", "true"))
                return
            if path.startswith("/api/job/"):
                parts = path.strip("/").split("/")
                job = _get_job(parts[2]) if len(parts) == 3 else None
                if not job:
                    self._send_error_json(404, "任务不存在")
                    return
                self._send_json(_public_job(job))
                return
            if path == "/api/sample-file":
                set_id = qs.get("set", [""])[0]
                root = _sample_roots().get(set_id)
                if not root:
                    self._send_error_json(404, "示例不存在")
                    return
                self._serve_under(root, qs.get("path", [""])[0],
                                  download=qs.get("download", ["0"])[0] in ("1", "true"))
                return
            if path == "/api/history-file":
                rel_dir = qs.get("dir", [""])[0]
                target_dir = (PROJECT_ROOT / rel_dir).resolve()
                allowed_root = [OUT_ROOT.resolve(), default_output_root().resolve()]
                if not any(_inside(r, target_dir) for r in allowed_root):
                    self._send_error_json(403, "目录不在运行记录范围内")
                    return
                self._serve_under(target_dir, qs.get("path", [""])[0],
                                  download=qs.get("download", ["0"])[0] in ("1", "true"))
                return
            self._send_error_json(404, "接口不存在")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            self._send_error_json(500, "服务器错误：%s" % e)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path == "/api/jobs/local":
                if PUBLIC_MODE:
                    self._send_error_json(403, "公开版仅支持上传视频")
                    return
                self._post_local()
                return
            if path == "/api/jobs/upload":
                self._post_upload(qs)
                return
            if path == "/api/jobs/capture":
                if PUBLIC_MODE:
                    self._send_error_json(403, "公开版不提供钉钉采集")
                    return
                self._post_capture()
                return
            if path == "/api/jobs/record":
                if PUBLIC_MODE:
                    self._send_error_json(403, "公开版不提供钉钉课程录制")
                    return
                self._post_record()
                return
            if path.startswith("/api/jobs/") and path.endswith("/stop"):
                if PUBLIC_MODE:
                    self._send_error_json(403, "公开版不提供钉钉课程录制")
                    return
                self._post_stop()
                return
            self._send_error_json(404, "接口不存在")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            self._send_error_json(400, "请求失败：%s" % e)

    def _post_local(self):
        body = self._read_json()
        input_type = str(body.get("input_type") or "").strip()
        if input_type not in ("video", "frames", "capture"):
            self._send_error_json(400, "input_type 必须是 video / frames / capture")
            return
        raw_path = str(body.get("path") or "").strip().strip('"')
        if not raw_path:
            self._send_error_json(400, "请填写输入路径")
            return
        p = Path(raw_path).expanduser()
        if not p.exists():
            self._send_error_json(400, "输入路径不存在：%s" % p)
            return
        if input_type == "video" and not p.is_file():
            self._send_error_json(400, "视频输入需要一个文件：%s" % p)
            return
        if input_type in ("frames", "capture") and not p.is_dir():
            self._send_error_json(400, "帧目录/采集目录输入需要一个文件夹：%s" % p)
            return
        op_type = str(body.get("op_type") or "").strip() or None
        profile = str(body.get("profile") or "").strip() or None
        date_display = str(body.get("date") or "").strip() or None
        interval = _parse_float(body.get("interval"), 0.85, 0.2, 5.0)
        audio = bool(body.get("audio", True))
        title = op_type or profile or (p.stem if input_type == "video" else p.name)
        job = _new_job(input_type, title)
        out_dir = _make_out_dir(title)
        kwargs = _pipeline_kwargs(op_type, profile, interval, date_display, audio)
        _start_pipeline_job(job, input_type, p, out_dir, kwargs)
        self._send_json({"ok": True, "job_id": job["id"]})

    def _post_upload(self, qs):
        if PUBLIC_MODE and _active_jobs_count() >= PUBLIC_MAX_ACTIVE:
            self._send_error_json(429, "当前解析任务较多，请稍后再试")
            return
        filename = Path(qs.get("filename", ["video.mp4"])[0].replace("\\", "/")).name
        filename = _safe_name(filename, "video.mp4")
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0:
            self._send_error_json(400, "上传内容为空")
            return
        max_upload = PUBLIC_UPLOAD_LIMIT if PUBLIC_MODE else 8 * 1024 * 1024 * 1024
        if length > max_upload:
            self._send_error_json(413, "文件超过 %d MB 上限" % (max_upload // (1024 * 1024)))
            return
        UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = UPLOAD_ROOT / ("%s_%s_%s" % (stamp, uuid.uuid4().hex[:4], filename))
        remaining = length
        try:
            with dst.open("wb") as f:
                while remaining > 0:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    f.write(chunk)
                    remaining -= len(chunk)
            if remaining > 0:
                raise IOError("上传中断，仍缺少 %d 字节" % remaining)
        except Exception:
            try:
                dst.unlink()
            except OSError:
                pass
            raise
        op_type = str(qs.get("op", [""])[0] or "").strip()
        if not op_type:
            op_type = Path(filename).stem
        profile = str(qs.get("profile", [""])[0] or "").strip() or None
        date_display = str(qs.get("date", [""])[0] or "").strip() or None
        interval = _parse_float(qs.get("interval", ["0.85"])[0], 0.85, 0.2, 5.0)
        audio = str(qs.get("audio", ["1"])[0]).lower() not in ("0", "false", "no")
        job = _new_job("video", op_type)
        out_dir = _make_out_dir(op_type)
        kwargs = _pipeline_kwargs(op_type, profile, interval, date_display, audio)
        _start_pipeline_job(job, "video", dst, out_dir, kwargs)
        self._send_json({"ok": True, "job_id": job["id"], "filename": filename, "bytes": length})
        return

    def _post_capture(self):
        body = self._read_json()
        try:
            seconds = int(body.get("seconds") or 900)
        except (TypeError, ValueError):
            seconds = 900
        seconds = max(5, min(7200, seconds))
        try:
            interval_ms = int(body.get("interval_ms") or 1850)
        except (TypeError, ValueError):
            interval_ms = 1850
        interval_ms = max(200, min(10000, interval_ms))
        audio = bool(body.get("audio", True))
        op_type = str(body.get("op_type") or "").strip() or None
        profile = str(body.get("profile") or "").strip() or None
        date_display = str(body.get("date") or "").strip() or None
        capture_dir = _make_out_dir("capture")
        title = op_type or profile or "钉钉采集"
        result_dir = _make_out_dir(title)
        job = _new_job("capture", title)
        kwargs = _pipeline_kwargs(op_type, profile, 0.85, date_display, audio)
        _start_capture_job(job, capture_dir, result_dir, seconds, interval_ms, audio, kwargs)
        self._send_json({"ok": True, "job_id": job["id"], "seconds": seconds})

    def _post_record(self):
        body = self._read_json()
        audio = bool(body.get("audio", True))
        op_type = str(body.get("op_type") or "").strip() or None
        profile = str(body.get("profile") or "").strip() or None
        date_display = str(body.get("date") or "").strip() or None
        title = op_type or profile or "钉钉课程录制"
        job = _new_job("record", title)
        out_dir = _make_out_dir(title)
        kwargs = _pipeline_kwargs(op_type, profile, 0.85, date_display, audio)
        kwargs["overwrite"] = True  # 录制文件就在 out_dir 里，解析写回同目录
        _start_record_job(job, out_dir, audio, kwargs)
        self._send_json({"ok": True, "job_id": job["id"], "max_seconds": 7200})

    def _post_stop(self):
        parsed = urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        job = _get_job(parts[2]) if len(parts) == 4 and parts[1] == "jobs" else None
        if not job:
            self._send_error_json(404, "任务不存在")
            return
        not_record = False
        not_active = False
        with _jobs_lock:
            if job.get("input_type") != "record":
                not_record = True
            else:
                ev = job.get("stop_event")
                if job.get("status") != "running" or not job.get("stoppable") or ev is None:
                    not_active = True
                else:
                    job["stop_requested"] = True
        if not_record:
            self._send_error_json(400, "只有钉钉课程录制任务可以停止")
            return
        if not_active:
            self._send_error_json(409, "当前任务不在录制中，无法停止")
            return
        ev.set()
        _job_log(job, "收到停止录制指令，正在收尾并开始解析…")
        self._send_json({"ok": True, "job_id": job["id"], "stopping": True})


def _banner(host, port, public_mode=False):
    local = "http://127.0.0.1:%d" % port
    print("=" * 62, flush=True)
    print(" sopgen 网页版 v%s 已启动" % __version__, flush=True)
    print(" 本机访问：%s" % local, flush=True)
    if public_mode:
        print(" 公开模式：仅开放上传视频（本机路径/钉钉采集/课程录制/运行记录已关闭）", flush=True)
    else:
        for url in _lan_urls(port):
            print(" 局域网访问：%s" % url, flush=True)
    print(" 按 Ctrl+C 停止服务", flush=True)
    print("=" * 62, flush=True)


def run_server(host="0.0.0.0", port=8787, open_browser=False, public_mode=False):
    global PUBLIC_MODE
    PUBLIC_MODE = bool(public_mode)
    try:
        httpd = SopgenHTTPServer((host, int(port)), Handler)
    except OSError as e:
        if e.errno in (errno.EADDRINUSE, 10048):
            print("端口 %s 已被占用。请换一个端口：python -m sopgen web --port 8788" % port, flush=True)
            return 2
        raise
    actual_port = httpd.server_address[1]
    _banner(host, actual_port, PUBLIC_MODE)
    if open_browser:
        def _open():
            time.sleep(0.6)
            try:
                webbrowser.open("http://127.0.0.1:%d" % actual_port)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n已停止 sopgen 网页服务。", flush=True)
    finally:
        httpd.server_close()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sopgen-web", description="启动 sopgen 本地网页版")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址，默认 0.0.0.0（允许局域网访问）")
    parser.add_argument("--port", type=int, default=8787, help="监听端口，默认 8787")
    parser.add_argument("--open", action="store_true", dest="open_browser", help="启动后自动打开浏览器")
    parser.add_argument("--public", action="store_true", dest="public_mode", help="公网模式：仅允许上传视频，隐藏本机路径/钉钉采集/课程录制/运行记录")
    args = parser.parse_args(argv)
    return run_server(args.host, args.port, args.open_browser, public_mode=args.public_mode)


if __name__ == "__main__":
    raise SystemExit(main())

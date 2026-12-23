"""Command line interface for sopgen."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__


def _print_json(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def _has_module(name):
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _run_doctor():
    import platform
    import shutil
    import subprocess
    checks = {}

    def add(name, ok, detail, required=True):
        checks[name] = {"ok": bool(ok), "detail": detail, "required": required}

    py = "Python %s (%s)" % (platform.python_version(), platform.platform())
    add("python", True, py)
    for mod, pkg in (("docx", "python-docx"), ("PIL", "Pillow"), ("numpy", "numpy"), ("winocr", "winocr")):
        ok = _has_module(mod)
        add("dep:" + pkg, ok, "已安装" if ok else "未安装（pip install %s）" % pkg)
    ffmpeg = None
    try:
        from .media import find_ffmpeg
        ffmpeg = find_ffmpeg()
    except Exception as e:
        ffmpeg = None
        add("ffmpeg", False, "查找失败：%s" % e, required=False)
    else:
        add("ffmpeg", bool(ffmpeg), ffmpeg or "未找到（方式二视频文件输入需要 imageio-ffmpeg 或系统 ffmpeg）", required=False)
    add("asr:faster-whisper", _has_module("faster_whisper"),
        "已安装" if _has_module("faster_whisper") else "未安装（可选，未安装时跳过语音转写）", required=False)
    pwsh = None
    try:
        from .collect import find_pwsh
        pwsh = find_pwsh()
    except Exception:
        pwsh = shutil.which("pwsh") or shutil.which("powershell")
    add("pwsh", bool(pwsh), pwsh or "未找到 PowerShell（方式一采集脚本需要）", required=False)
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    naudio = root / "vendor" / "naudio" / "NAudio.dll"
    add("naudio", naudio.exists(), str(naudio) if naudio.exists() else "缺失 %s" % naudio, required=False)
    ding = None
    if pwsh:
        try:
            cmd = ("$p=Get-Process | Where-Object { $_.ProcessName -match 'ding' -and $_.MainWindowHandle -ne 0 } "
                   "| Select-Object -First 1; if($p){Write-Output $p.MainWindowHandle}else{Write-Output 0}")
            r = subprocess.run([pwsh, "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=20)
            out = (r.stdout or "").strip().splitlines()
            h = out[-1].strip() if out else "0"
            if h and h != "0":
                ding = h
            add("dingtalk_window", bool(ding), ("窗口句柄 %s" % ding) if ding else "未检测到可见钉钉主窗口", required=False)
        except Exception as e:
            add("dingtalk_window", False, "检测失败：%s" % e, required=False)
    else:
        add("dingtalk_window", False, "缺少 pwsh，无法检测钉钉窗口", required=False)
    ok = all(c["ok"] for c in checks.values() if c.get("required", True))
    return {"ok": ok, "checks": checks}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="sopgen",
        description="从钉钉/本地操作培训视频画面解析生成操作标准与考生练习版评分标准（md+docx）。")
    parser.add_argument("--version", action="version", version="sopgen " + __version__)
    sub = parser.add_subparsers(dest="cmd")

    p_run = sub.add_parser("run", help="解析视频文件 / 帧目录 / 实时采集目录并生成文档")
    g = p_run.add_mutually_exclusive_group(required=True)
    g.add_argument("--video", help="方式二：本地视频文件路径（需 ffmpeg）")
    g.add_argument("--frames", "--frames-dir", dest="frames", help="方式二：已有抽帧目录（含图片与可选 index.csv）")
    g.add_argument("--capture", help="方式一：sopgen collect 产出的采集目录")
    p_run.add_argument("--op", "--type", dest="op_type", help="操作名称（如 静脉采血技术）；未指定时尝试按文件名/目录名匹配内置模板")
    p_run.add_argument("--profile", help="强制指定内置模板名（如 静脉采血技术）")
    p_run.add_argument("--out", help="输出目录（默认 D:/AI/sopgen/output/<操作>_<时间戳>）")
    p_run.add_argument("--interval", type=float, default=0.85, help="抽帧间隔秒（仅帧目录使用；默认 0.85）")
    p_run.add_argument("--ffmpeg", help="ffmpeg 可执行文件路径")
    p_run.add_argument("--date", dest="date_display", help="文档日期（如 2026年12月22日）")
    p_run.add_argument("--lang", default="zh-Hans", help="OCR 语言（默认 zh-Hans）")
    p_run.add_argument("--overwrite", action="store_true", help="覆盖已存在的输出目录")
    p_run.add_argument("--no-audio", action="store_true", help="不处理音频（不提取/不转写）")
    p_run.add_argument("--json", action="store_true", help="以 JSON 输出结果摘要")

    p_col = sub.add_parser("collect", help="方式一：实时抓取钉钉窗口画面（可选同时录系统回环音频）")
    p_col.add_argument("--out", required=True, help="采集目录（输出到 <out>/frames 与 <out>/audio.wav）")
    p_col.add_argument("--seconds", type=int, default=900, help="采集时长（秒，默认 900）")
    p_col.add_argument("--interval-ms", type=int, default=1850, help="抓帧间隔毫秒（默认 1850）")
    p_col.add_argument("--hwnd", type=int, default=0, help="钉钉窗口句柄（默认自动查找）")
    p_col.add_argument("--no-audio", action="store_true", help="不录系统回环音频")
    p_col.add_argument("--json", action="store_true")

    p_prof = sub.add_parser("profiles", help="列出内置操作模板")
    p_prof.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor", help="自检运行环境（依赖、ffmpeg、pwsh、NAudio、钉钉窗口）")
    p_doc.add_argument("--json", action="store_true")

    p_web = sub.add_parser("web", help="启动本地网页版（上传视频 / 本地路径 / 钉钉采集）")
    p_web.add_argument("--host", default="0.0.0.0", help="监听地址，默认 0.0.0.0（允许局域网访问）")
    p_web.add_argument("--port", type=int, default=8787, help="监听端口，默认 8787")
    p_web.add_argument("--open", action="store_true", dest="open_browser", help="启动后自动打开浏览器")
    p_web.add_argument("--public", action="store_true", dest="public_mode", help="公网模式：仅允许上传视频，隐藏本机路径/钉钉采集/运行记录")

    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return 0
    if args.cmd == "web":
        from .webapp import run_server
        return run_server(args.host, args.port, args.open_browser, public_mode=args.public_mode)
    if args.cmd == "doctor":
        res = _run_doctor()
        if args.json:
            _print_json(res)
        else:
            for name, item in res["checks"].items():
                mark = "OK" if item["ok"] else ("可选缺失" if not item.get("required", True) else "缺失")
                print("[%s] %s：%s" % (mark, name, item["detail"]))
            print("环境自检：%s" % ("通过" if res["ok"] else "核心依赖缺失"))
        return 0 if res["ok"] else 1
    if args.cmd == "profiles":
        from .profiles import list_profiles
        items = [{
            "id": p.get("id"), "display_title": p.get("display_title"),
            "aliases": p.get("aliases", []), "time_slots": len(p.get("time_slots") or {}),
            "dir": p.get("_dir"),
        } for p in list_profiles()]
        if args.json:
            _print_json(items)
        else:
            for it in items:
                print("%s | 别名:%s | 时间槽:%d" % (it["display_title"], "、".join(it["aliases"]), it["time_slots"]))
        return 0
    if args.cmd == "collect":
        from .collect import collect_capture
        res = collect_capture(args.out, seconds=args.seconds, interval_ms=args.interval_ms,
                              hwnd=args.hwnd, audio=not args.no_audio)
        if args.json:
            _print_json(res)
        else:
            print("采集完成：目录 %s，帧数 %s，音频 %s" % (res.get("out_dir"), res.get("frames"), res.get("audio")))
        return 0 if res.get("ok", True) else 2
    if args.cmd == "run":
        from .pipeline import run_pipeline
        input_type = "video" if args.video else ("frames" if args.frames else "capture")
        input_path = args.video or args.frames or args.capture

        def _progress(done, total, elapsed):
            if done == total or done % 50 == 0:
                sys.stderr.write("OCR %d/%d 帧（%.1fs）\n" % (done, total, elapsed))
                sys.stderr.flush()

        try:
            res = run_pipeline(
                input_type, input_path, out_dir=args.out, op_type=args.op_type,
                profile_name=args.profile, interval=args.interval, ffmpeg=args.ffmpeg,
                date_display=args.date_display, lang=args.lang, overwrite=args.overwrite,
                progress=None if args.json else _progress, audio=not args.no_audio)
        except Exception as e:
            if args.json:
                _print_json({"ok": False, "error": str(e)})
            else:
                sys.stderr.write("错误：%s\n" % e)
            return 1
        if args.json:
            _print_json(res)
        else:
            print("解析完成：%s" % res["out_dir"])
            print("模板：%s；操作：%s；帧数：%d；标签事件：%d；文字块：%d" % (
                res["profile"] or "通用草稿", res["op_type"], res["frames"], res["events"], res["slides"]))
            print("时间槽：%d/%d；缺失：%s；兜底：%s" % (
                res["slots_matched"], res["slots_total"],
                "、".join(res["missing_slots"]) or "无", "、".join(res["fallbacks_used"]) or "无"))
            print("时间轴校准：%s（锚点 %d）" % ("是" if res["calibrated"] else "否（按1倍速估算）", res["clock_anchors"]))
            print("机器校验：%s%s" % ("通过" if res["validation_ok"] else "未通过",
                                     "" if res["validation_ok"] else "；" + "；".join(res["errors"])))
            print("文档：")
            for k in ("sop_md", "sop_docx", "rubric_md", "rubric_docx"):
                print("  %s: %s" % (k, res["docs"][k]))
        return 0 if res["ok"] else 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

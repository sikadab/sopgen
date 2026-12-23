"""End-to-end pipeline: frames/capture/video -> OCR -> timeline -> extraction -> docs."""
from __future__ import annotations

import json
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import __version__
from . import media
from .clean import LineClassifier
from .ocr import run_ocr
from .timeline import calibrate, clock_text_from_entry
from .structure import (
    extract_events, extract_slides, extract_meta, extract_materials,
    extract_notes, extract_case, match_slots,
)
from .profiles import find_profile, list_profiles
from .review import Review, write_review_markdown
from .render.profile_render import render_profile, fmt_time, fmt_duration, fmt_duration_clock
from .render.generic import render_generic
from .render.docx_render import md_to_docx
from .validate import validate_outputs
from .paths import default_output_root


def _safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\r\n]+', "_", str(s or "")).strip(" .")
    return s or "output"


def _write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _try_asr(wav_path, out_txt, review):
    if not wav_path or not Path(wav_path).is_file() or Path(wav_path).stat().st_size <= 44:
        return "无可用音频，未进行语音转写"
    try:
        from faster_whisper import WhisperModel
    except Exception:
        return "未安装可选依赖 faster-whisper，跳过语音转写（音频仅作为原始素材保存）"
    try:
        import os
        model_name = os.environ.get("SOPGEN_ASR_MODEL", "small")
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, info = model.transcribe(str(wav_path), language="zh", vad_filter=True)
        lines = []
        for seg in segments:
            lines.append("[%s] %s" % (fmt_time(seg.start), seg.text.strip()))
        Path(out_txt).parent.mkdir(parents=True, exist_ok=True)
        Path(out_txt).write_text("\n".join(lines), encoding="utf-8")
        return "已完成语音转写（faster-whisper %s），共 %d 段，见 fused/transcript.txt" % (model_name, len(lines))
    except Exception as e:
        review.add("warn", "asr_failed", "语音转写失败：%s" % e)
        return "语音转写失败：%s" % e


def run_pipeline(input_type, input_path, out_dir=None, op_type=None, profile_name=None,
                 interval=0.85, ffmpeg=None, date_display=None, lang="zh-Hans",
                 overwrite=False, progress=None, audio=True):
    if input_type not in ("video", "frames", "capture"):
        raise ValueError("input_type 必须是 video / frames / capture")
    p = Path(input_path)
    if not p.exists():
        raise FileNotFoundError("输入不存在: %s" % p)

    profile = None
    if profile_name:
        profile = find_profile(profile_name)
        if not profile:
            avail = "、".join((x.get("display_title") or x.get("id") or "?") for x in list_profiles())
            raise ValueError("未找到内置模板: %s（可用：%s）" % (profile_name, avail or "无"))
    elif op_type:
        profile = find_profile(op_type)
    elif input_type in ("video", "frames"):
        profile = find_profile(p.stem if input_type == "video" else p.name)
    base_title = (profile or {}).get("display_title") or (op_type or "").strip() or (
        p.stem if input_type == "video" else "未命名操作")

    if out_dir is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = Path(default_output_root()) / ("%s_%s" % (_safe_name(base_title), stamp))
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        if not overwrite:
            raise FileExistsError("输出目录已存在且非空: %s（使用 --overwrite 覆盖）" % out_dir)
        for sub in ("raw/frames", "docs"):
            sp = out_dir / sub
            if sp.exists():
                shutil.rmtree(sp)
        # raw/ocr.json is kept as a per-frame cache; changed frames are detected
        # by file size/mtime signatures inside run_ocr.
    for sub in ("raw", "fused", "docs", "review"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    # ---- 1. frames & audio acquisition ----
    audio_src = None
    audio16 = None
    total_hint = None
    if input_type == "video":
        ff = media.find_ffmpeg(ffmpeg)
        if not ff:
            raise RuntimeError("未找到 ffmpeg：请安装 ffmpeg 并加入 PATH、设置 FFMPEG_PATH，或安装 imageio-ffmpeg。")
        vinfo = media.probe_video(ff, p)
        frames = media.extract_frames(ff, p, out_dir / "raw" / "frames", interval=interval)
        if audio and vinfo.get("has_audio"):
            ok, err = media.extract_audio(ff, p, out_dir / "raw" / "audio.wav")
            if ok:
                audio_src = out_dir / "raw" / "audio.wav"
                audio16 = audio_src
            else:
                audio_err = err
        total_hint = vinfo.get("duration")
        source_desc = "视频文件：%s（%sx%s，%s fps，时长 %s）" % (
            p.name, vinfo.get("width") or "?", vinfo.get("height") or "?",
            ("%.2f" % vinfo["fps"]) if vinfo.get("fps") else "?", fmt_duration(total_hint))
    elif input_type == "frames":
        frames = media.load_frames_dir(p, interval=interval)
        media.write_index_csv(frames, out_dir / "raw" / "index.csv")
        source_desc = "帧目录：%s（%d 帧）" % (p, len(frames))
    else:
        fdir = p / "frames" if (p / "frames").is_dir() else p
        idx_csv = fdir / "index.csv"
        frames = media.load_frames_dir(fdir, index_csv=idx_csv if idx_csv.is_file() else None, interval=interval)
        media.write_index_csv(frames, out_dir / "raw" / "index.csv")
        cap_audio = p / "audio.wav"
        if audio and cap_audio.is_file() and cap_audio.stat().st_size > 44:
            audio_src = cap_audio
            ff_c = media.find_ffmpeg(ffmpeg)
            if ff_c:
                ok, err = media.convert_audio(ff_c, cap_audio, out_dir / "raw" / "audio.wav")
                if ok:
                    audio16 = out_dir / "raw" / "audio.wav"
        source_desc = "钉钉客户端实时采集：%s（%d 帧）" % (p, len(frames))

    # ---- 2. OCR ----
    ocr_json = out_dir / "raw" / "ocr.json"
    def _prog(done, total, elapsed):
        if progress:
            progress(done, total, elapsed)
    ocr_entries = run_ocr(frames, ocr_json, clock=True, force=False, lang=lang, progress=_prog)

    # ---- 3. timeline ----
    clock_raw_by_idx = {e.get("idx"): clock_text_from_entry(e) for e in ocr_entries}
    timeline, tlinfo = calibrate(frames, clock_raw_by_idx, total_hint=total_hint, default_interval_s=interval)
    timeline_by_idx = {t["idx"]: t for t in timeline}

    # ---- 4. clean + extract ----
    classifier = LineClassifier(profile or {})
    frames_clean = []
    ocr_ok = 0
    ocr_failed = 0
    for e in ocr_entries:
        if e.get("error"):
            ocr_failed += 1
        else:
            ocr_ok += 1
        fc = classifier.classify_frame(e)
        fc["idx"] = e.get("idx")
        frames_clean.append(fc)

    events = extract_events(frames_clean, timeline_by_idx)
    slides = extract_slides(frames_clean, timeline_by_idx)
    meta = extract_meta(frames_clean, fixes=classifier.fixes)

    # 2b. auto-detect built-in profile from video title when the path gave no hint
    if profile is None:
        title0 = (meta or {}).get("video_title") or ""
        auto = find_profile(title0) if title0 else None
        if auto:
            profile = auto
            base_title = profile.get("display_title") or base_title
            classifier = LineClassifier(profile)
            frames_clean = []
            for e in ocr_entries:
                fc = classifier.classify_frame(e)
                fc["idx"] = e.get("idx")
                frames_clean.append(fc)
            events = extract_events(frames_clean, timeline_by_idx)
            slides = extract_slides(frames_clean, timeline_by_idx)
            meta = extract_meta(frames_clean, fixes=classifier.fixes)

    if profile is None and (meta or {}).get("video_title"):
        t = re.sub(r"[（(]\s*(?:考试版|培训版|教学版|操作版)\s*[)）]", "", meta["video_title"]).strip()
        if t:
            base_title = t

    materials = extract_materials(slides)
    notes = extract_notes(slides)
    case = extract_case(slides)
    slots = match_slots((profile or {}).get("time_slots") or {}, events, slides) if profile else {}

    total_sec = tlinfo.get("total_sec")
    if total_sec is None and total_hint:
        total_sec = float(total_hint)
    estimated_total = False
    if total_sec is None and timeline:
        total_sec = round(float(timeline[-1]["video_sec"]) + float(interval), 2)
        estimated_total = True
    calibrated = bool(tlinfo.get("calibrated"))
    anchors = int(tlinfo.get("clock_anchors") or 0)
    try:
        max_gap = float(tlinfo.get("max_anchor_gap_s") or 0.0)
    except (TypeError, ValueError):
        max_gap = 0.0
    calib_desc = ("播放器时间码分段校准（锚点 %d 个）" % anchors) if calibrated else         "采集/抽帧时间（未获得可用播放器时间码，按 1 倍速估算）"

    date_text = date_display or datetime.now().strftime("%Y年%m月%d日")
    source_info = {
        "date": date_text,
        "date_display": date_text,
        "version": __version__,
        "source_desc": source_desc,
        "source_path": str(p),
        "type": base_title,
        "duration_text": fmt_duration(total_sec),
        "total_sec": total_sec,
        "frames": len(frames),
        "ocr_ok": ocr_ok,
        "ocr_failed": ocr_failed,
        "calibrated": calibrated,
        "clock_anchors": anchors,
        "max_anchor_gap_s": max_gap,
        "calib_desc": calib_desc,
        "slots_matched": sum(1 for v in slots.values() if v),
        "slots_total": len(slots),
        "fmt_time": fmt_time,
        "interval": interval,
        "input_type": input_type,
    }
    extraction = {
        "events": events, "slides": slides, "meta": meta,
        "materials": materials, "notes": notes, "case": case, "slots": slots,
    }

    # ---- 5. review pre-render warnings ----
    review = Review()
    if not events:
        review.add("warn", "no_label_events", "未识别到任何操作提示标签，步骤表可能依赖模板或为空")
    if not slides:
        review.add("warn", "no_slides", "未识别到任何 PPT/画面文字块，用物/注意事项等仅能依赖模板兜底或人工补充")
    if ocr_failed:
        review.add("warn", "ocr_failed_frames", "有 %d 帧 OCR 失败（共 %d 帧）" % (ocr_failed, len(frames)))
    if not calibrated:
        review.add("warn", "clock_uncalibrated",
                   "未能用播放器时间码校准时间轴，时间点按%s估算：%s" % (
                       "抽帧间隔" if input_type == "video" else "采集时间",
                       tlinfo.get("note") or "无可用时钟锚点"))
    if calibrated and max_gap > 30:
        review.add("warn", "clock_gap", "播放器时钟锚点最大间隔 %.1f 秒，期间时间点误差可能较大" % max_gap, gap_s=max_gap)
    if estimated_total:
        review.add("warn", "duration_estimated",
                   "视频总时长未知，按末帧时间 + 抽帧间隔估算为 %s" % fmt_duration(total_sec))

    # ---- 6. render ----
    if profile:
        rendered = render_profile(profile, extraction, source_info, review)
        in_docs = rendered.get("fallbacks_used", [])
        title_name = profile.get("display_title") or base_title
        sop_base = "%s操作标准" % _safe_name(title_name)
        rubric_base = "%s操作评分标准（考生练习版）" % _safe_name(title_name)
        used_meta = rendered.get("meta_used") or {}
        used_materials = rendered.get("materials_used")
        used_notes = rendered.get("notes_used")
        used_case = rendered.get("case_used")
    else:
        rendered = render_generic(base_title, extraction, source_info, review)
        in_docs = []
        title_name = base_title
        sop_base = "%s操作标准（自动解析草稿）" % _safe_name(title_name)
        rubric_base = "%s操作评分标准（考生练习版·自动草稿）" % _safe_name(title_name)
        used_meta = meta
        used_materials = materials
        used_notes = notes
        used_case = case
    source_info["fallbacks_used"] = in_docs

    # ---- 7. docs ----
    sop_md_path = out_dir / "docs" / (sop_base + ".md")
    rubric_md_path = out_dir / "docs" / (rubric_base + ".md")
    sop_docx_path = out_dir / "docs" / (sop_base + ".docx")
    rubric_docx_path = out_dir / "docs" / (rubric_base + ".docx")
    sop_md_path.write_text(rendered["sop_md"], encoding="utf-8")
    rubric_md_path.write_text(rendered["rubric_md"], encoding="utf-8")
    docx_info = {}
    try:
        docx_info["sop"] = md_to_docx(rendered["sop_md"], sop_docx_path)
        docx_info["rubric"] = md_to_docx(rendered["rubric_md"], rubric_docx_path)
    except Exception as e:
        review.add("error", "docx_failed", "DOCX 生成失败：%s" % e)
        raise

    # ---- 8. ASR (optional) ----
    if audio_src is not None:
        asr_status = _try_asr(audio16 or audio_src, out_dir / "fused" / "transcript.txt", review)
    elif input_type == "video":
        asr_status = "视频无音轨或音频提取失败，未进行语音转写"
    else:
        asr_status = "无音频输入，未进行语音转写"

    # ---- 9. validation ----
    validation = validate_outputs(rendered["sop_md"], rendered["rubric_md"],
                                  str(sop_docx_path), str(rubric_docx_path))
    _write_json(out_dir / "review" / "validation.json", validation)

    # ---- 10. fused + meta + report ----
    _write_json(out_dir / "fused" / "steps.json", {
        "events": events, "slots": slots, "missing_slots": rendered.get("missing_slots", []),
        "total_matches": {k: ((v or {}).get("total_matches") if v else 0) for k, v in slots.items()},
    })
    _write_json(out_dir / "fused" / "slides.json", {
        "slides": slides, "meta": meta, "materials": materials, "notes": notes, "case": case,
    })
    meta_final = {
        "tool": "sopgen", "version": __version__,
        "created": datetime.now().isoformat(timespec="seconds"),
        "input_type": input_type, "source_path": str(p), "source_desc": source_desc,
        "profile": (profile or {}).get("id"), "op_type": title_name,
        "display_title": rendered.get("display_title", title_name),
        "date_display": date_text, "duration_text": fmt_duration(total_sec), "total_sec": total_sec,
        "frames": len(frames), "interval": interval, "ocr_ok": ocr_ok, "ocr_failed": ocr_failed,
        "timeline": {
            "mode": tlinfo.get("mode"), "calibrated": calibrated, "clock_anchors": anchors,
            "max_anchor_gap_s": max_gap, "total_sec": tlinfo.get("total_sec"), "note": tlinfo.get("note"),
        },
        "calib_desc": calib_desc,
        "slots_matched": source_info["slots_matched"], "slots_total": source_info["slots_total"],
        "missing_slots": rendered.get("missing_slots", []), "fallbacks_used": in_docs,
        "meta_used": used_meta, "materials_used": used_materials, "notes_used": used_notes, "case_used": used_case,
        "audio": str(audio_src) if audio_src else None, "asr_status": asr_status,
        "docs": {
            "sop_md": str(sop_md_path), "sop_docx": str(sop_docx_path),
            "rubric_md": str(rubric_md_path), "rubric_docx": str(rubric_docx_path),
        },
        "docx_info": docx_info,
        "validation_ok": validation["ok"], "errors": validation["errors"],
        "review_counts": review.counts(),
    }
    report = review.render_markdown(
        title_name, source_info, {"events": events, "slides": slides},
        validation=validation, asr_status=asr_status)
    write_review_markdown(out_dir / "review" / "解析质量报告.md", report)
    _write_json(out_dir / "review" / "review.json", review.to_dict())
    _write_json(out_dir / "meta.json", meta_final)
    return {
        "ok": validation["ok"],
        "out_dir": str(out_dir),
        "profile": (profile or {}).get("id"),
        "op_type": title_name,
        "docs": meta_final["docs"],
        "frames": len(frames), "ocr_ok": ocr_ok, "ocr_failed": ocr_failed,
        "events": len(events), "slides": len(slides),
        "slots_matched": source_info["slots_matched"], "slots_total": source_info["slots_total"],
        "missing_slots": rendered.get("missing_slots", []),
        "fallbacks_used": in_docs,
        "calibrated": calibrated, "clock_anchors": anchors,
        "duration_text": fmt_duration(total_sec),
        "validation_ok": validation["ok"], "errors": validation["errors"],
        "review_counts": review.counts(), "asr_status": asr_status,
    }

"""Profile template renderer: evidence-driven times, fallbacks, gap tracking."""
from __future__ import annotations

import re
from datetime import date

from .. import __version__

PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_]+)(?::([^}]+))?\s*\}\}")


def fmt_time(sec):
    if sec is None:
        return "—"
    try:
        s = int(round(float(sec)))
    except (TypeError, ValueError):
        return "—"
    if s < 0:
        s = 0
    return "%02d:%02d" % (s // 60, s % 60)


def fmt_duration(sec):
    if sec is None:
        return "—"
    s = int(round(float(sec)))
    m, rem = divmod(s, 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return "%d小时%02d分%02d秒" % (h, m, rem)
    return "%d分%02d秒" % (m, rem)


def fmt_duration_clock(sec):
    return fmt_time(sec)


def _materials_coverage(mat, fb):
    """How many curated fallback items are recognisable in extracted materials."""
    ex = "、".join((mat or {}).get("上层") or []) + "、" + "、".join((mat or {}).get("下层") or [])
    fb_items = list((fb or {}).get("上层") or []) + list((fb or {}).get("下层") or [])
    if not fb_items:
        return 1.0
    hit = 0
    for it in fb_items:
        base = re.sub(r"[0-9０-９]+.*$", "", str(it)).strip("（）() ")
        tok = re.sub(r"[^\u4e00-\u9fff]", "", base) or re.sub(r"[^\u4e00-\u9fff]", "", str(it))
        if not tok:
            continue
        if tok in ex or (len(tok) >= 3 and tok[-3:] in ex) or (len(tok) >= 2 and tok[-2:] in ex):
            hit += 1
    return hit / len(fb_items)


def render_materials_table(mat):
    up = (mat or {}).get("上层") or []
    lo = (mat or {}).get("下层") or []
    lines = ["| 位置 | 物品 |", "|---|---|"]
    lines.append("| 治疗车上层 | %s |" % ("、".join(up) if up else "—"))
    lines.append("| 治疗车下层 | %s |" % ("、".join(lo) if lo else "—"))
    return "\n".join(lines)


def _render_template(template, simple, slots, missing_slots):
    def slot(name):
        s = slots.get(name)
        if not s:
            if name not in missing_slots:
                missing_slots.append(name)
            return None
        return s

    def val_t(name):
        s = slot(name)
        return fmt_time(s["start"]) if s else "—"

    def val_tr(name):
        s = slot(name)
        if not s:
            return "—"
        a = fmt_time(s["start"])
        if float(s.get("end", s["start"])) - float(s["start"]) >= 1.0:
            return a + "–" + fmt_time(s["end"])
        return a

    def val_ts(names):
        parts = []
        for nm in names:
            nm = nm.strip()
            if not nm:
                continue
            s = slot(nm)
            parts.append(fmt_time(s["start"]) if s else "—")
        return " / ".join(parts) if parts else "—"

    def val_range(names):
        names = [n.strip() for n in names if n.strip()]
        if len(names) < 2:
            return val_t(names[0]) if names else "—"
        a = slot(names[0])
        b = slot(names[-1])
        if not a or not b:
            return "—"
        return fmt_time(a["start"]) + "–" + fmt_time(b["start"])

    def repl(m):
        kind = m.group(1)
        arg = m.group(2)
        if kind == "t":
            return val_t((arg or "").strip())
        if kind == "tr":
            return val_tr((arg or "").strip())
        if kind == "ts":
            return val_ts((arg or "").split("+"))
        if kind == "range":
            return val_range((arg or "").split("+"))
        if arg is None and kind in simple:
            return str(simple[kind])
        return m.group(0)

    return PLACEHOLDER_RE.sub(repl, template)


def render_profile(profile, extraction, source_info, review):
    info = dict(source_info or {})
    slots = extraction.get("slots") or {}
    fallbacks = profile.get("fallbacks") or {}
    fallbacks_used = []
    meta_ex = extraction.get("meta") or {}
    meta_fb = fallbacks.get("meta") or {}
    meta_use = {}
    for key, label in (("operator", "操作者"), ("patient", "标准化病人"), ("teachers", "指导老师")):
        val = meta_ex.get(key) or meta_fb.get(key)
        if not meta_ex.get(key) and meta_fb.get(key):
            fallbacks_used.append(label)
            review.add("warn", "fallback_meta_" + key, "视频中未识别到%s信息，使用模板兜底值（请核对）" % label)
        meta_use[key] = val or "—"
        if not val:
            review.add("warn", "meta_missing_" + key, "缺少%s信息（已渲染为—）" % label)

    materials = extraction.get("materials")
    fb_materials = fallbacks.get("materials")
    mat_cov = None
    if materials and fb_materials:
        cov = _materials_coverage(materials, fb_materials)
        if cov < 0.85:
            mat_cov = cov
            materials = None
    if not materials:
        materials = fb_materials
        if materials:
            fallbacks_used.append("用物清单")
            if mat_cov is not None:
                review.add(
                    "warn", "fallback_materials",
                    "用物清单从视频 PPT 识别不完整（已识别项覆盖率 %.0f%%），使用模板兜底内容（请核对）" % (mat_cov * 100),
                )
            else:
                review.add("warn", "fallback_materials", "用物清单未从视频 PPT 完整识别，使用模板兜底内容（请核对）")
        else:
            review.add("warn", "materials_missing", "用物清单缺失且无模板兜底（已渲染为—）")
    notes = extraction.get("notes")
    fb_notes = fallbacks.get("notes")
    if notes and fb_notes:
        got = len("".join(str(x) for x in notes))
        exp = len("".join(str(x) for x in fb_notes))
        if len(notes) < len(fb_notes) or (exp and got < 0.7 * exp):
            review.add(
                "warn", "fallback_notes",
                "注意事项从视频 PPT 识别不完整（%d 条，兜底 %d 条），使用模板兜底内容（请核对）" % (len(notes), len(fb_notes)),
            )
            notes = None
    if not notes:
        notes = fb_notes
        if notes:
            fallbacks_used.append("注意事项")
            review.add("warn", "fallback_notes", "注意事项未从视频 PPT 完整识别，使用模板兜底内容（请核对）")
        else:
            review.add("warn", "notes_missing", "注意事项缺失且无模板兜底（已渲染为—）")
    case_text = extraction.get("case")
    if not case_text:
        case_text = fallbacks.get("case")
        if case_text:
            fallbacks_used.append("开篇案例")
            review.add("warn", "fallback_case", "开篇案例未从视频识别，使用模板兜底内容（请核对）")

    display_title = profile.get("display_title") or profile.get("id") or info.get("type") or "操作"
    video_title = meta_ex.get("video_title") or profile.get("video_title") or display_title
    date_txt = info.get("date_display") or info.get("date") or date.today().strftime("%Y年%m月%d日")

    total = info.get("total_sec")
    if total is None:
        total = info.get("duration")
    if total is None:
        review.add("warn", "duration_missing", "未获得视频总时长（已渲染为—）")

    frames = int(info.get("frames") or 0)
    anchors = int(info.get("clock_anchors") or 0)
    calibrated = bool(info.get("calibrated"))
    if calibrated:
        calib_desc = "播放器时间码分段校准（锚点 %d 个）" % anchors
    else:
        calib_desc = "采集/抽帧时间（未获得可用播放器时间码，按 1 倍速估算）"
    try:
        gap_s = float(info.get("max_anchor_gap_s") or 0.0)
    except (TypeError, ValueError):
        gap_s = 0.0
    # anchors bracket the timeline; gaps are interpolated using measured playback
    # speed, so the practical error is much smaller than gap/2 for a few minutes gap
    err = max(3, min(15, int(round(gap_s / 10.0)) + 2))
    fb_txt = ""
    if fallbacks_used:
        fb_txt = "其中" + "、".join(fallbacks_used) + "未能在视频中完整识别，使用了模板兜底内容并在解析质量报告中标注，请核对；"
    evidence_note = (
        "本文操作步骤、用物清单、注意事项由 sopgen 依据本次视频画面（操作提示标签、PPT 幻灯片）逐帧识别整理；"
        "视频时间点以%s为准（个别时间点误差约 ±%d 秒）。%s" % (calib_desc, err, fb_txt)
    )
    parse_summary = (
        "对视频逐帧抓取画面（共 %d 帧），使用 Windows OCR 识别操作提示标签及 PPT 文字并经多帧聚合与形近字修正；"
        "时间轴采用%s；缺失环节已在解析质量报告中列出，本文档由 sopgen %s 于 %s 自动生成。"
        % (frames, calib_desc, __version__, date_txt)
    )
    meta_staff = "**操作者**：%s　**标准化病人**：%s　**指导老师**：%s" % (
        meta_use["operator"], meta_use["patient"], meta_use["teachers"])
    meta_staff_plain = "操作者%s；标准化病人%s；指导老师%s" % (
        meta_use["operator"], meta_use["patient"], meta_use["teachers"])

    if materials:
        materials_table = render_materials_table(materials)
    else:
        materials_table = "| 位置 | 物品 |\n|---|---|\n| 治疗车上层 | — |\n| 治疗车下层 | — |"
    if notes:
        notes_list = "\n".join("%d. %s" % (i, str(n).strip()) for i, n in enumerate(notes, 1))
    else:
        notes_list = "—"

    simple = {
        "title": display_title,
        "video_title": video_title,
        "date": date_txt,
        "duration": fmt_duration(total),
        "duration_clock": fmt_duration_clock(total),
        "meta_staff": meta_staff,
        "meta_staff_plain": meta_staff_plain,
        "source_path": profile.get("source_path") or "—",
        "source_desc": info.get("source_desc") or "—",
        "case_text": case_text or "—",
        "materials_table": materials_table,
        "notes_list": notes_list,
        "evidence_note": evidence_note,
        "parse_summary": parse_summary,
        "video_info_line": "视频信息：%s；%s。操作者%s；标准化病人%s；指导老师%s" % (
            fmt_duration_clock(total), profile.get("source_path") or "—",
            meta_use["operator"], meta_use["patient"], meta_use["teachers"]),
    }
    missing_slots = []
    sop_md = _render_template(profile.get("sop_template", ""), simple, slots, missing_slots)
    rubric_md = _render_template(profile.get("rubric_template", ""), simple, slots, missing_slots)
    if missing_slots:
        review.add(
            "warn", "slot_missing",
            "模板时间槽未在视频中匹配到（已渲染为—）：%s" % "、".join(missing_slots),
            slots=missing_slots,
        )
    leftovers = sorted(set(re.findall(r"\{\{[^}]*\}\}", sop_md + rubric_md)))
    if leftovers:
        review.add("error", "unresolved_placeholders", "存在未替换的占位符：" + "、".join(leftovers))
    return {
        "sop_md": sop_md,
        "rubric_md": rubric_md,
        "missing_slots": missing_slots,
        "fallbacks_used": fallbacks_used,
        "meta_used": meta_use,
        "materials_used": materials,
        "notes_used": notes,
        "case_used": case_text,
        "display_title": display_title,
        "video_title": video_title,
    }

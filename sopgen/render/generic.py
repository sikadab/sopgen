"""Generic draft SOP/rubric renderers for operation types without a profile."""
from __future__ import annotations

import re
from datetime import date

from .. import __version__
from .profile_render import fmt_duration, fmt_time

PHASES = [
    ("（一）操作前准备", "一、操作前准备", 20),
    ("（二）评估与核对", "二、评估与核对", 20),
    ("（三）操作过程", "三、操作过程", 40),
    ("（四）操作后处理", "四、操作后处理", 20),
]


def phase_of(text):
    t = text or ""
    if re.search(r"整理|记录|签署|送检|操作后|注意事项|5分钟后|标本送|标本存放", t):
        return 3
    if re.search(r"核对|评估|解释|告知|查对|身份|医嘱|条码|卧位|体位", t):
        return 1
    if re.search(r"准备|洗手|口罩|手套|用物|治疗车|环境", t):
        return 0
    if re.search(r"消毒|穿刺|进针|采血|混匀|拔针|按压|止血带|松拳|标本|操作", t):
        return 2
    return 2


def _extract_meta_text(extraction):
    meta = extraction.get("meta") or {}
    bits = []
    for key, label in (("operator", "操作者"), ("patient", "标准化病人"), ("teachers", "指导老师")):
        if meta.get(key):
            bits.append("%s%s" % (label, meta[key]))
    return "；".join(bits) if bits else "—"


def _total_text(source_info, extraction):
    total = source_info.get("total_sec")
    if total is None:
        total = source_info.get("duration")
    return fmt_duration(total)


def _date_text(source_info):
    return source_info.get("date_display") or source_info.get("date") or date.today().strftime("%Y年%m月%d日")


def render_generic(op_type, extraction, source_info, review):
    events = extraction.get("events") or []
    slides = extraction.get("slides") or []
    info = dict(source_info or {})
    title = op_type or info.get("type") or "未命名操作"
    date_txt = _date_text(info)
    dur_txt = _total_text(info, extraction)
    source_desc = info.get("source_desc") or "—"
    calib_desc = info.get("calib_desc") or "采帧时间（未校准）"
    frames = int(info.get("frames") or 0)
    ocr_ok = int(info.get("ocr_ok") or 0)
    ocr_failed = int(info.get("ocr_failed") or 0)
    meta_txt = _extract_meta_text(extraction)
    video_title = (extraction.get("meta") or {}).get("video_title") or title

    note = (
        "本稿为 sopgen 对未内置模板的操作类型生成的通用自动解析草稿：仅包含视频画面中可识别的操作步骤标签与 PPT/画面文字；"
        "操作目的、适用范围、操作前评估、注意事项、并发症预防以及评分细则（各单项分值与扣分标准）等需人工补充。"
        "内容与时间点以人工复核为准，正式培训考核请以所在医院制度与官方评分表为准。"
    )

    # ---------- generic SOP ----------
    s = []
    s.append("# %s操作标准（自动解析草稿）" % title)
    s.append("")
    s.append("**依据**：%s 视频《%s》自动解析  " % (source_desc, video_title))
    s.append("**视频时长**：%s  " % dur_txt)
    s.append("**解析日期**：%s  " % date_txt)
    s.append("**视频人员信息**：%s" % meta_txt)
    s.append("")
    s.append("> 说明：" + note)
    s.append("")
    s.append("---")
    s.append("")
    s.append("## 一、解析说明")
    s.append("")
    s.append("- 输入来源：%s" % source_desc)
    s.append("- 视频时长：%s" % dur_txt)
    s.append("- 时间轴方式：%s" % calib_desc)
    s.append("- 抽帧与 OCR：共 %d 帧，OCR 成功 %d 帧 / 失败 %d 帧" % (frames, ocr_ok, ocr_failed))
    s.append("- 识别结果：操作步骤标签 %d 个；PPT/画面文字块 %d 段" % (len(events), len(slides)))
    s.append("")
    s.append("## 二、操作流程与视频时间点")
    s.append("")
    s.append("| 序号 | 时间点 | 画面标签/步骤 |")
    s.append("|---|---|---|")
    if events:
        for i, ev in enumerate(events, 1):
            s.append("| %d | %s | %s |" % (i, fmt_time(ev["start"]), ev["text"].replace("|", "/")))
        s.append("")
        s.append("> 说明：上表步骤由画面中的操作提示标签自动切分，标签文字为 OCR 清洗结果，可能有个别形近字误差；具体操作要领与规范要求需人工补充。")
    else:
        s.append("| — | — | 未识别到操作提示标签，待人工对照视频补充操作流程 |")
        s.append("")
        s.append("> 说明：本视频未能识别到画面中的操作提示标签，上表仅保留占位行；请人工对照视频逐项补充步骤与时间点。")
    s.append("")
    s.append("## 三、视频 PPT / 画面文字摘录")
    s.append("")
    if slides:
        for i, sl in enumerate(slides, 1):
            s.append("### %d. %s–%s（%s）" % (i, fmt_time(sl["start"]), fmt_time(sl["end"]), sl.get("category", "其它")))
            s.append("")
            lines = sl.get("lines") or []
            if lines:
                for ln in lines:
                    s.append("- " + str(ln.get("text", "")).replace("|", "/"))
            else:
                s.append("- （该块无聚合文字）")
            s.append("")
    else:
        s.append("未识别到明显的 PPT/画面文字。")
        s.append("")
    s.append("## 四、质量缺口与待人工补充")
    s.append("")
    warns = [it for it in getattr(review, "items", []) if it.get("level") in ("warn", "error")]
    if warns:
        for it in warns:
            s.append("- [%s][%s] %s" % (it["level"], it["code"], it["message"]))
    else:
        s.append("- 自动解析未记录额外缺口，但通用草稿的规范性内容仍需人工补充。")
    s.append("- 需人工补充章节：操作目的、适用范围、操作前评估、用物准备（若未自动识别）、注意事项、关键要点与易错点、并发症预防与处理、评分细则（单项分值与扣分标准）。")
    s.append("")
    s.append("## 五、来源与限制")
    s.append("")
    s.append("- 来源：%s；视频《%s》（%s）。" % (source_desc, video_title, dur_txt))
    s.append("- 解析方式：Windows OCR 逐帧识别，操作标签多帧聚合，PPT 文字按相似度分块并聚合；时间轴：%s。" % calib_desc)
    s.append("- 本文档由 sopgen %s 于 %s 自动生成，仅为通用解析草稿。" % (__version__, date_txt))
    s.append("")
    sop_md = "\n".join(s)

    # ---------- generic rubric ----------
    by_phase = {0: [], 1: [], 2: [], 3: []}
    for ev in events:
        by_phase[phase_of(ev.get("text", ""))].append(ev)
    r = []
    r.append("# %s操作评分标准（考生练习版·自动草稿）" % title)
    r.append("")
    r.append("**依据**：%s 视频《%s》(%s) 自动解析  " % (source_desc, video_title, fmt_time(info.get("total_sec"))))
    r.append("**适用对象**：参加%s操作考核的护理人员（考生）  " % title)
    r.append("**解析日期**：%s" % date_txt)
    r.append("")
    r.append("> 使用说明：本评分标准为 sopgen 通用自动草稿。分值框架为练习模板建议（操作前准备20分、评估与核对20分、操作过程40分、操作后处理20分，合计100分）；各步骤的单项标准分、操作要求（得分点）与扣分细则需由带教老师依据本院规范人工补充。视频中未展示官方评分表，正式考核以所在医院/科室下发的评分表和考官判定为准。表中“视频时间点”可用于回看视频对应片段。")
    r.append("")
    r.append("---")
    r.append("")
    r.append("## 一、考试流程速览")
    r.append("")
    r.append("| 阶段 | 包含环节（自动归类，需人工核对） | 视频时间点 |")
    r.append("|---|---|---|")
    for pi, (hdr, name, score) in enumerate(PHASES):
        evs = by_phase.get(pi, [])
        if evs:
            names = "→".join(e["text"] for e in evs)
            t0 = min(e["start"] for e in evs)
            t1 = max(e["end"] for e in evs)
            tr = fmt_time(t0) + "–" + fmt_time(t1)
        else:
            names = "—"
            tr = "—"
        r.append("| %s | %s | %s |" % (name, names.replace("|", "/"), tr))
    r.append("")
    r.append("> 说明：阶段归类按标签关键词自动完成，仅作练习框架；请人工核对每个步骤所属阶段是否合理。")
    r.append("")
    r.append("## 二、评分标准总表（满分100分）")
    r.append("")
    for pi, (hdr, name, score) in enumerate(PHASES):
        r.append("### %s（%d分）" % (hdr, score))
        r.append("")
        r.append("| 序号 | 考核内容 | 标准分 | 操作要求（得分点） | 扣分细则 | 视频时间点 |")
        r.append("|---|---|---|---|---|---|")
        evs = by_phase.get(pi, [])
        if evs:
            for j, ev in enumerate(evs, 1):
                r.append("| %d.%d | %s | ____ | （请依据视频与本院规范补充操作要求） | （请补充扣分标准） | %s |" % (
                    pi + 1, j, ev["text"].replace("|", "/"), fmt_time(ev["start"])))
        else:
            r.append("| %d.1 | （未自动识别到本阶段步骤，请人工补充） | ____ | （请补充） | （请补充） | — |" % (pi + 1))
        r.append("")
    r.append("**分值合计**")
    r.append("")
    r.append("| 项目 | 分值 |")
    r.append("|---|---|")
    for pi, (hdr, name, score) in enumerate(PHASES):
        r.append("| %s | %d |" % (name, score))
    r.append("| **合计** | **100** |")
    r.append("")
    r.append("## 三、评分规则与合格标准（练习建议，需人工确认）")
    r.append("")
    r.append("1. 计分方法：满分100分，采用扣分制；各单项扣完为止，不出现负分；未完成的操作不得分。")
    r.append("2. 各阶段内的单项标准分需由带教老师依据本院评分标准分配，并保证各阶段单项分值之和等于该阶段分值（20/20/40/20）。")
    r.append("3. 关键项与一票否决项、时间要求与合格线请按所在医院规定补充。")
    r.append("")
    r.append("## 四、考生练习方法（通用建议）")
    r.append("")
    r.append("1. 对照“视频时间点”回看每个操作环节，把画面标签与本院规范核对后，在“操作要求”列入得分点。")
    r.append("2. 由同伴按补充完整后的评分表逐项打分，记录失分原因，针对薄弱环节重复练习。")
    r.append("3. 完整流程计时模拟，重点检查核对、无菌、查对、职业防护与操作后处理等关键环节。")
    r.append("")
    r.append("## 五、打印用空白评分记录表")
    r.append("")
    r.append("**考生姓名**：____________　**考核日期**：____________　**考官/评分人**：____________")
    r.append("")
    r.append("| 项目 | 标准分 | 扣分 | 得分 | 主要失分原因 |")
    r.append("|---|---|---|---|---|")
    for pi, (hdr, name, score) in enumerate(PHASES):
        r.append("| %s | %d |  |  |  |" % (name, score))
    r.append("| **合计** | **100** |  |  |  |")
    r.append("")
    r.append("**关键项失误记录**：  ")
    r.append("______________________________________________________________________________  ")
    r.append("**评语与改进建议**：  ")
    r.append("______________________________________________________________________________")
    r.append("")
    rubric_md = "\n".join(r)
    return {"sop_md": sop_md, "rubric_md": rubric_md, "title": title}

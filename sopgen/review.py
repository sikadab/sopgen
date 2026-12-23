"""Review / gap collector and quality report writer."""
from __future__ import annotations

from collections import Counter


class Review:
    def __init__(self):
        self.items = []
        self._seen = set()

    def add(self, level, code, message, **extra):
        key = (level, code, message)
        if key in self._seen:
            return
        self._seen.add(key)
        item = {"level": level, "code": code, "message": message}
        item.update(extra)
        self.items.append(item)

    def counts(self):
        return dict(Counter(i["level"] for i in self.items))

    def to_dict(self):
        return {"counts": self.counts(), "items": self.items}

    def render_markdown(self, title, source_info, extraction, validation=None, asr_status=None):
        lines = []
        lines.append("# " + title + " 解析质量报告")
        lines.append("")
        lines.append("**生成日期**：" + str(source_info.get("date", "")) + "  ")
        lines.append("**工具版本**：sopgen " + str(source_info.get("version", "")) + "  ")
        lines.append("**输入来源**：" + str(source_info.get("source_desc", "")) + "  ")
        lines.append("**操作类型**：" + str(source_info.get("type", "")) + "  ")
        lines.append("")
        lines.append("## 一、解析概况")
        lines.append("")
        lines.append("| 项目 | 结果 |")
        lines.append("|---|---|")
        rows = [
            ("视频/采集时长", str(source_info.get("duration_text", "—"))),
            ("帧数", str(source_info.get("frames", 0))),
            ("OCR 成功帧 / 失败帧", "%d / %d" % (source_info.get("ocr_ok", 0), source_info.get("ocr_failed", 0))),
            ("时间轴方式", str(source_info.get("calib_desc", "—"))),
            ("播放器时钟锚点数", str(source_info.get("clock_anchors", 0))),
            ("最大时钟锚点间隔(秒)", str(source_info.get("max_anchor_gap_s", 0))),
            ("识别到的操作标签事件数", str(len(extraction.get("events", [])))),
            ("PPT/画面文字块数", str(len(extraction.get("slides", [])))),
            ("模板时间槽匹配", "%d / %d" % (source_info.get("slots_matched", 0), source_info.get("slots_total", 0))),
            ("语音转写(ASR)", asr_status or "未启用（未安装可选依赖 faster-whisper 或未提供转写）"),
            ("模板兜底项", "、".join(source_info.get("fallbacks_used", [])) or "无"),
        ]
        for k, v in rows:
            lines.append("| %s | %s |" % (k, str(v).replace("|", "/")))
        lines.append("")
        lines.append("## 二、自动识别的操作标签（步骤证据）")
        lines.append("")
        events = extraction.get("events", [])
        if events:
            lines.append("| 序号 | 时间点 | 标签文字（OCR 清洗后） | 帧数 |")
            lines.append("|---|---|---|---|")
            for i, ev in enumerate(events, 1):
                lines.append("| %d | %s–%s | %s | %d |" % (
                    i, source_info.get("fmt_time", lambda s: str(s))(ev["start"]),
                    source_info.get("fmt_time", lambda s: str(s))(ev["end"]),
                    ev["text"].replace("|", "/"), len(ev.get("frames", []))))
        else:
            lines.append("未识别到操作标签。")
        lines.append("")
        lines.append("## 三、画面文字 / PPT 聚合结果")
        lines.append("")
        slides = extraction.get("slides", [])
        if slides:
            lines.append("| 序号 | 时间段 | 类别 | 行数 | 文字预览 |")
            lines.append("|---|---|---|---|---|")
            fmt = source_info.get("fmt_time", lambda s: str(s))
            for i, s in enumerate(slides, 1):
                preview = (s.get("text", "")[:60] + ("…" if len(s.get("text", "")) > 60 else "")).replace("|", "/")
                lines.append("| %d | %s–%s | %s | %d | %s |" % (
                    i, fmt(s["start"]), fmt(s["end"]), s.get("category", "其它"),
                    len(s.get("lines", [])), preview))
        else:
            lines.append("未识别到 PPT/画面文字块。")
        lines.append("")
        lines.append("## 四、缺口与待复核事项")
        lines.append("")
        warns = [i for i in self.items if i["level"] in ("warn", "error")]
        if warns:
            for it in warns:
                lines.append("- [%s][%s] %s" % (it["level"], it["code"], it["message"]))
        else:
            lines.append("无自动识别的缺口。")
        lines.append("")
        if validation is not None:
            lines.append("## 五、机器校验结果")
            lines.append("")
            lines.append("**总体**：" + ("通过" if validation.get("ok") else "未通过"))
            lines.append("")
            lines.append("| 校验项 | 结果 | 说明 |")
            lines.append("|---|---|---|")
            for c in validation.get("checks", []):
                lines.append("| %s | %s | %s |" % (c.get("id", ""), "通过" if c.get("ok") else "未通过", str(c.get("message", "")).replace("|", "/")))
            lines.append("")
        lines.append("## 六、说明与限制")
        lines.append("")
        lines.append("- 操作步骤时间点来自对视频画面中操作提示标签的 OCR 识别与多帧聚合；PPT 文字来自多帧 OCR 聚合与常见形近字修正，仍可能有识别误差，关键文字请人工核对。")
        lines.append("- 方式一采集画面只包含视频播放窗口区域，若窗口被遮挡、最小化或分辨率变化，对应时段会被标记为缺口。")
        lines.append("- 播放器时钟校准基于画面中可读到的时间码做分段线性插值；节拍/缓冲导致的短暂卡顿可能产生数秒误差。")
        lines.append("- 内置模板（profile）中的操作目的、关键要点、评分细则等规范性内容属于模板补全，不代表视频原文；用物/注意事项/元信息缺失时使用兜底内容并已在此报告标注。")
        lines.append("- 未启用或未安装语音转写时，音频仅作为原始素材保存，不参与文本生成。")
        lines.append("")
        lines.append("## 七、人工复核建议")
        lines.append("")
        lines.append("1. 打开 review/review.json 与 fused/steps.json，逐条核对缺口与标签匹配的时间点。")
        lines.append("2. 对文档中标记为「—」的时间点或缺项，回看视频对应片段确认。")
        lines.append("3. 未知操作类型生成的通用草稿需人工补充操作目的、评估、用物、注意事项与评分细则。")
        lines.append("4. 内置模板的操作可按 video 时间点抽查 PPT 文字（用物清单、注意事项）是否与视频一致。")
        lines.append("")
        return "\n".join(lines)


def write_review_markdown(path, text):
    from pathlib import Path
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")

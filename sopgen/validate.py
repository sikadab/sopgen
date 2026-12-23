"""Machine validation for generated SOP and rubric documents."""
from __future__ import annotations

import re
from pathlib import Path

TIME_TOKEN_RE = re.compile(r"(\d{1,3}):(\d{2})")


def parse_time(s):
    m = TIME_TOKEN_RE.fullmatch((s or "").strip())
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def _markdown_tables(md):
    tables = []
    cur = []
    for line in md.splitlines():
        st = line.strip()
        if st.startswith("|") and st.endswith("|"):
            cur.append(st)
        else:
            if cur:
                tables.append(cur)
                cur = []
    if cur:
        tables.append(cur)
    out = []
    for t in tables:
        rows = []
        for r in t:
            if re.match(r"^\|[\s\-:|]+\|$", r):
                continue
            cells = [c.strip() for c in r.strip("|").split("|")]
            rows.append(cells)
        if rows:
            out.append(rows)
    return out


def check_placeholders(md, name):
    left = re.findall(r"\{\{[^}]*\}\}", md)
    return {
        "id": "placeholders_" + name,
        "ok": not left,
        "message": ("未替换占位符: " + ", ".join(left[:5])) if left else "无未替换占位符",
    }


def check_rubric_scores(rubric_md):
    checks = []
    errors = []
    phase_re = re.compile(r"^###\s*（[一二三四五六七八九十]+）.*?（(\d+)\s*分）")
    cur = None
    cur_rows = []
    phases = []

    def close():
        nonlocal cur, cur_rows
        if cur is not None:
            total = 0.0
            count = 0
            blank = 0
            for cells in cur_rows:
                if len(cells) >= 3 and re.match(r"^\d+\.\d+$", cells[0]):
                    num = re.search(r"\d+(?:\.\d+)?", cells[2])
                    if num:
                        total += float(num.group(0))
                        count += 1
                    else:
                        blank += 1
            phases.append((cur, total, count, blank))
        cur = None
        cur_rows = []

    for line in rubric_md.splitlines():
        m = phase_re.match(line.strip())
        if m:
            close()
            cur = int(m.group(1))
            continue
        if cur is not None and line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if re.match(r"^[-: ]+$", "".join(cells)):
                continue
            cur_rows.append(cells)
        elif cur is not None and line.startswith("##"):
            close()
    close()
    if not phases:
        msg = "未识别到评分阶段表（### （一）…（N分））"
        return [msg], [{"id": "rubric_phases", "ok": False, "message": msg}]
    phase_sum = 0
    for declared, total, count, blank in phases:
        phase_sum += declared
        if count > 0:
            ok = abs(total - declared) < 1e-6
            msg = "阶段（%d分）自动分值合计=%g（%d项）" % (declared, total, count)
            if not ok:
                msg += "，与阶段分值不符"
                errors.append(msg)
            checks.append({"id": "phase_%d" % declared, "ok": ok, "message": msg})
        else:
            checks.append({
                "id": "phase_%d" % declared, "ok": True,
                "message": "阶段（%d分）各单项分值为空白（通用草稿需人工补分；%d 项）" % (declared, blank),
            })
    ok_total = abs(phase_sum - 100) < 1e-6
    checks.append({
        "id": "rubric_phase_total", "ok": ok_total,
        "message": "各阶段标称分值合计=%d分%s" % (phase_sum, "" if ok_total else "（应为100）"),
    })
    if not ok_total:
        errors.append("各阶段标称分值合计=%d，应为100" % phase_sum)
    total_row = False
    for line in rubric_md.splitlines():
        if "合计" in line and "100" in line and line.strip().startswith("|"):
            total_row = True
            break
    checks.append({
        "id": "rubric_total_row", "ok": total_row,
        "message": "找到合计100分行" if total_row else "未找到合计100分行",
    })
    if not total_row:
        errors.append("未找到合计100分行")
    return errors, checks


def check_step_times(sop_md):
    errors = []
    checks = []
    gaps = []
    ts = []
    for rows in _markdown_tables(sop_md):
        if not rows:
            continue
        hdr = rows[0]
        if len(hdr) >= 3 and ("时间点" in hdr[1] or "时间" in hdr[1]) and "序号" in hdr[0]:
            for cells in rows[1:]:
                if len(cells) < 3 or not re.match(r"^\d+$", cells[0]):
                    continue
                cell = cells[1].strip()
                if cell in ("—", "-", "全程"):
                    gaps.append(cells[0])
                    continue
                m = TIME_TOKEN_RE.search(cell)
                if m:
                    ts.append((int(cells[0]), int(m.group(1)) * 60 + int(m.group(2)), cell))
    if not ts:
        checks.append({"id": "step_times_monotonic", "ok": True, "message": "未找到带时间点的步骤表（跳过单调检查）"})
        return errors, checks, gaps
    bad = []
    for (i1, t1, _), (i2, t2, _) in zip(ts, ts[1:]):
        if t2 < t1:
            bad.append("步骤%d→%d: %ds→%ds" % (i1, i2, t1, t2))
    ok = not bad
    checks.append({
        "id": "step_times_monotonic", "ok": ok,
        "message": ("步骤时间点单调递增（%d 行）" % len(ts)) if ok else ("步骤时间点倒序: " + "; ".join(bad[:5])),
    })
    if not ok:
        errors.append("步骤时间点非单调: " + "; ".join(bad[:5]))
    if gaps:
        checks.append({
            "id": "step_times_missing", "ok": True,
            "message": "有 %d 个步骤时间点缺失（渲染为—，见缺口清单）" % len(gaps),
        })
    return errors, checks, gaps


def check_docx(path, min_tables=0):
    p = Path(path)
    errs = []
    info = {}
    if not p.is_file():
        return ["DOCX 不存在: %s" % p], info
    if p.stat().st_size < 5000:
        errs.append("DOCX 文件过小: %s" % p)
    try:
        from docx import Document
        d = Document(str(p))
        info = {
            "paragraphs": len(d.paragraphs), "tables": len(d.tables),
            "title": d.paragraphs[0].text if d.paragraphs else "",
        }
        if info["paragraphs"] < 3:
            errs.append("DOCX 段落过少: %s" % p)
        if info["tables"] < min_tables:
            errs.append("DOCX 表格数不足(%d<%d): %s" % (info["tables"], min_tables, p))
    except Exception as e:
        errs.append("DOCX 无法重新打开: %s: %s" % (p, e))
    return errs, info


def validate_outputs(sop_md, rubric_md, sop_docx=None, rubric_docx=None):
    checks = []
    errors = []
    gaps = []
    for name, md in (("sop", sop_md), ("rubric", rubric_md)):
        c = check_placeholders(md, name)
        checks.append(c)
        if not c["ok"]:
            errors.append(name + ": " + c["message"])
    e, cs, g = check_step_times(sop_md)
    errors += e
    checks += cs
    gaps += g
    e, cs = check_rubric_scores(rubric_md)
    errors += e
    checks += cs
    docx_stats = {}
    for key, path, min_t in (("sop", sop_docx, 1), ("rubric", rubric_docx, 4)):
        if path:
            e, info = check_docx(path, min_tables=min_t)
            docx_stats[key] = info
            ok = not e
            checks.append({
                "id": "docx_" + key, "ok": ok,
                "message": ("DOCX 可重新打开：" + str(info)) if ok else "; ".join(e),
            })
            errors += e
    return {"ok": not errors, "checks": checks, "errors": errors, "gaps": gaps, "docx": docx_stats}

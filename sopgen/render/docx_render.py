"""Convert the generated Markdown subset into a styled .docx file."""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


def _set_font(run, name="宋体", size=None, bold=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold


def _shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _add_runs(p, text, base_size=10.5, base_bold=False, font="宋体"):
    for part in re.split(r"(\*\*.+?\*\*)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            r = p.add_run(part[2:-2])
            _set_font(r, font, base_size, True)
        else:
            r = p.add_run(part)
            _set_font(r, font, base_size, base_bold)


def md_to_docx(src_md: str, dst_docx: str) -> dict:
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = Cm(1.8)
    sec.right_margin = Cm(1.8)
    sec.top_margin = Cm(2.0)
    sec.bottom_margin = Cm(1.8)
    st = doc.styles["Normal"]
    st.font.name = "宋体"
    st.font.size = Pt(10.5)
    st.element.get_or_add_rPr()
    rpr = st.element.rPr
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), "宋体")
    st.paragraph_format.line_spacing = 1.35
    st.paragraph_format.space_after = Pt(4)

    lines = src_md.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.startswith("|"):
            tbl_lines = []
            while i < n and lines[i].startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows = [r.strip("|").split("|") for r in tbl_lines if not re.match(r"^\|[\s\-:|]+\|$", r)]
            rows = [[c.strip() for c in r] for r in rows]
            if not rows:
                continue
            ncol = max(len(r) for r in rows)
            fs = 8.5 if ncol >= 5 else 9.5
            table = doc.add_table(rows=len(rows), cols=ncol)
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for ri, r in enumerate(rows):
                for ci in range(ncol):
                    cell = table.cell(ri, ci)
                    cell.text = ""
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_after = Pt(2)
                    p.paragraph_format.line_spacing = 1.15
                    txt = r[ci] if ci < len(r) else ""
                    _add_runs(p, txt, fs, ri == 0, "黑体" if ri == 0 else "宋体")
                    if ri == 0:
                        _shade(cell, "D9E2F3")
                        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            doc.add_paragraph()
            continue
        if line.startswith("# "):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(8)
            r = p.add_run(line[2:].strip())
            _set_font(r, "黑体", 20, True)
            r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
            i += 1
            continue
        if line.startswith("## "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(12)
            p.paragraph_format.space_after = Pt(5)
            r = p.add_run(line[3:].strip())
            _set_font(r, "黑体", 14, True)
            r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
            i += 1
            continue
        if line.startswith("### "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(3)
            r = p.add_run(line[4:].strip())
            _set_font(r, "黑体", 12, True)
            r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
            i += 1
            continue
        if line.startswith("---"):
            i += 1
            continue
        if line.startswith("> "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.5)
            _add_runs(p, line[2:].strip(), 9.5, False, "楷体")
            for r in p.runs:
                r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
            i += 1
            continue
        if line.startswith("- [ ] "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.6)
            p.paragraph_format.first_line_indent = Cm(-0.35)
            r = p.add_run("□ ")
            _set_font(r, "宋体", 11)
            _add_runs(p, line[6:].strip())
            i += 1
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", line)
        if m:
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.6)
            p.paragraph_format.first_line_indent = Cm(-0.4)
            _add_runs(p, m.group(1) + ". " + m.group(2))
            i += 1
            continue
        if line.startswith("- "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.6)
            p.paragraph_format.first_line_indent = Cm(-0.35)
            r = p.add_run("• ")
            _set_font(r, "宋体", 10.5)
            _add_runs(p, line[2:].strip())
            i += 1
            continue
        p = doc.add_paragraph()
        _add_runs(p, line, 10.5, line.startswith("**") and line.endswith("**") and "：" not in line)
        i += 1

    dst = Path(dst_docx)
    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dst))
    d2 = Document(str(dst))
    scores = []
    for t in d2.tables:
        hdr = [c.text for c in t.rows[0].cells]
        if "标准分" in hdr and "考核内容" in hdr:
            ci = hdr.index("标准分")
            s = 0
            for row in t.rows[1:]:
                num = re.sub(r"\D", "", row.cells[ci].text or "0")
                s += int(num) if num else 0
            scores.append(s)
    return {
        "paragraphs": len(d2.paragraphs), "tables": len(d2.tables),
        "scores": scores, "title": d2.paragraphs[0].text if d2.paragraphs else "",
    }

# -*- coding: utf-8 -*-
"""
scwlib.py — 软著材料编写技能包 共享工具库
Software Copyright material writer - shared helpers.

依赖: python-docx (pip install python-docx)
可选: pywin32 (Windows 下用 WPS/Word 做 doc/pdf 转换与域更新)
"""
from __future__ import annotations

import os
import re
import sys
import json
import shutil
import subprocess
import tempfile

from docx import Document
from docx.shared import Pt, Cm, Emu, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# ----------------------------------------------------------------------------
# 基础常量
# ----------------------------------------------------------------------------
EMU_PER_CM = 360000
EMU_PER_PT = 12700
W = qn  # 简写

SENSITIVE_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "target", "build", "dist", "out",
    "bin", "obj", "__pycache__", ".idea", ".vscode", ".settings", "vendor",
    "logs", "log", ".gradle", ".mvn", "coverage", "test-images", "test-results",
    "playwright-report", ".next", ".nuxt", "venv", ".venv", "env", "site-packages",
    ".pytest_cache", ".mypy_cache", "tmp", "temp", ".cache", "releases", "packaging",
}


# ----------------------------------------------------------------------------
# 文件 / 文本
# ----------------------------------------------------------------------------
def read_text(path: str, encodings=("utf-8", "utf-8-sig", "gb18030", "latin-1")) -> str:
    for enc in encodings:
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, LookupError):
            continue
    with open(path, "rb") as f:
        return f.read().decode("utf-8", errors="replace")


def write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def read_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def expand_tabs(text: str, tab: int = 4) -> str:
    return text.replace("\t", " " * tab)


def display_width(s: str) -> int:
    """估算一行文本的显示宽度（半角=1，全角=2）。"""
    w = 0
    for ch in s:
        w += 2 if ord(ch) > 0x2E7F else 1
    return w


# ----------------------------------------------------------------------------
# docx 段落文本操作（保留首个 run 的格式）
# ----------------------------------------------------------------------------
def set_para_text(p, text: str) -> None:
    """替换段落文本，保留第一个 run 的字体格式。"""
    runs = p.runs
    if not runs:
        p.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r.text = ""


def replace_in_para(p, mapping: dict) -> bool:
    full = p.text
    new = full
    for k, v in mapping.items():
        if k and k in new:
            new = new.replace(k, v)
    if new != full:
        set_para_text(p, new)
        return True
    return False


def replace_placeholders(doc, mapping: dict, tables: bool = True) -> int:
    n = 0
    for p in iter_all_paragraphs(doc):
        if replace_in_para(p, mapping):
            n += 1
    return n


def iter_all_paragraphs(doc):
    for p in doc.paragraphs:
        yield p
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    yield p
                for t2 in cell.tables:
                    for row2 in t2.rows:
                        for cell2 in row2.cells:
                            for p in cell2.paragraphs:
                                yield p


# ----------------------------------------------------------------------------
# body 元素操作
# ----------------------------------------------------------------------------
def body_children(doc):
    return list(doc.element.body.iterchildren())


def delete_body_from(doc, start_index: int) -> int:
    """删除 body 中第 start_index 个及之后的块（保留末尾 sectPr）。"""
    body = doc.element.body
    children = body_children(doc)
    removed = 0
    for ch in children[start_index:]:
        if ch.tag == W("w:sectPr"):
            continue
        body.remove(ch)
        removed += 1
    return removed


def delete_body_after_para(doc, para) -> int:
    """删除指定段落之后的所有块（保留末尾 sectPr）。"""
    body = doc.element.body
    el = para._element
    found = False
    removed = 0
    for ch in list(body.iterchildren()):
        if found:
            if ch.tag == W("w:sectPr"):
                continue
            body.remove(ch)
            removed += 1
        elif ch is el:
            found = True
    return removed


def delete_body_from_para(doc, para) -> int:
    """删除指定段落（含自身）及其之后的所有块（保留末尾 sectPr）。"""
    body = doc.element.body
    el = para._element
    found = False
    removed = 0
    for ch in list(body.iterchildren()):
        if ch is el:
            found = True
        if found:
            if ch.tag == W("w:sectPr"):
                continue
            body.remove(ch)
            removed += 1
    return removed


def find_para_index_by_text(doc, text_exact=None, text_contains=None, style=None):
    for i, p in enumerate(doc.paragraphs):
        if text_exact is not None and p.text.strip() == text_exact:
            return i
        if text_contains is not None and text_contains in p.text:
            return i
        if style is not None and p.style is not None and p.style.name == style:
            return i
    return -1


def count_body_paragraphs(doc):
    return len(doc.element.body.findall(W("w:p")))


# ----------------------------------------------------------------------------
# 样式 / 字体
# ----------------------------------------------------------------------------
def has_style(doc, name: str) -> bool:
    try:
        doc.styles[name]
        return True
    except KeyError:
        return False


def style_or_none(doc, name: str):
    return name if has_style(doc, name) else None


def set_run_font(run, cn_font="宋体", en_font=None, size_pt=None, bold=None):
    run.font.name = en_font or cn_font
    r = run._element
    rPr = r.get_or_add_rPr()
    rFonts = rPr.find(W("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(W("w:eastAsia"), cn_font)
    rFonts.set(W("w:ascii"), en_font or cn_font)
    rFonts.set(W("w:hAnsi"), en_font or cn_font)
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold


def add_field(paragraph, instr: str, placeholder: str = "1"):
    """在段落中插入一个域（PAGE / SEQ 图 等）。"""
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(W("w:fldCharType"), "begin")
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = f" {instr} "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(W("w:fldCharType"), "separate")
    t = OxmlElement("w:t")
    t.text = placeholder
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(W("w:fldCharType"), "end")
    for e in (fld_begin, instr_el, fld_sep, t, fld_end):
        run._element.append(e)
    return run


def set_page_number_field(paragraph, instr="PAGE"):
    """在段落中插入页码域。"""
    return add_field(paragraph, instr, "1")


def add_caption(doc, label: str, text: str, style="Caption", use_seq=True):
    """生成规范题注：<label> <SEQ 域> <text>，使“图/表目录(TOF)”可自动收集。"""
    p = doc.add_paragraph(style=style_or_none(doc, style))
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(f"{label} ")
    if use_seq:
        add_field(p, f"SEQ {label}", "1")
    if text:
        p.add_run(f"  {text}")
    return p


def set_header_text(section, left_text: str, add_page: bool = True):
    """设置页眉：左侧文字 + 制表符 + 页码。"""
    header = section.header
    header.is_linked_to_previous = False
    p = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
    # 清空现有 run 与域
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    run = p.add_run(left_text)
    if add_page:
        tab_run = p.add_run()
        tab_run.add_tab()
        set_page_number_field(p)
    return p


# ----------------------------------------------------------------------------
# 表格
# ----------------------------------------------------------------------------
def set_cell_text(cell, text: str, bold=False):
    cell.text = ""
    p = cell.paragraphs[0]
    run = p.add_run(str(text))
    if bold:
        run.font.bold = True
    return p


def add_table(doc, rows, header=None, style="Table Grid", widths_cm=None):
    ncols = len(header) if header else (len(rows[0]) if rows else 1)
    nrows = (1 if header else 0) + len(rows)
    table = doc.add_table(rows=nrows, cols=ncols)
    if style and has_style(doc, style):
        table.style = style
    elif has_style(doc, "Table Grid"):
        table.style = "Table Grid"
    r0 = 0
    if header:
        for j, h in enumerate(header):
            set_cell_text(table.rows[0].cells[j], h, bold=True)
        r0 = 1
    for i, row in enumerate(rows):
        for j, v in enumerate(row[:ncols]):
            set_cell_text(table.rows[r0 + i].cells[j], v)
    return table


# ----------------------------------------------------------------------------
# 渲染：块类型 -> docx
# ----------------------------------------------------------------------------
def _caption_has_number(text: str) -> bool:
    """判断题注文本自带编号（如“图 1 xxx”），自带则不再插入 SEQ 域。"""
    return bool(re.match(r"^\s*(图|表|Figure|Table)\s*\d+", text or ""))


def render_block(doc, block: dict, base_dir: str = "."):
    """渲染单个内容块。block: {type, ...}"""
    t = block.get("type", "para")

    if t == "heading":
        level = int(block.get("level", 1))
        style = block.get("style") or f"Heading {level}"
        p = doc.add_paragraph(style=style_or_none(doc, style))
        p.add_run(block.get("text", ""))
        return p

    if t == "para":
        style = block.get("style")
        p = doc.add_paragraph(style=style_or_none(doc, style))
        run = p.add_run(block.get("text", ""))
        if block.get("bold"):
            run.font.bold = True
        return p

    if t == "list":
        style = block.get("style") or "列出段落"
        out = []
        for item in block.get("items", []):
            p = doc.add_paragraph(style=style_or_none(doc, style))
            p.add_run(str(item))
            out.append(p)
        return out

    if t == "table":
        if block.get("caption"):
            label = block.get("caption_label", "表")
            txt = block["caption"]
            if _caption_has_number(txt):
                cp = doc.add_paragraph(style=style_or_none(doc, block.get("caption_style", "Caption")))
                cp.add_run(txt)
            else:
                add_caption(doc, label, txt, block.get("caption_style", "Caption"),
                            use_seq=block.get("use_seq", True))
        tb = add_table(doc, block.get("rows", []), block.get("header"),
                       block.get("style", "Table Grid"), block.get("widths_cm"))
        if block.get("after_blank", True):
            doc.add_paragraph()
        return tb

    if t == "image":
        from docx.shared import Cm as _Cm
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        path = block["path"]
        if base_dir and not os.path.isabs(path):
            path = os.path.join(base_dir, path)
        width = _Cm(block["width_cm"]) if block.get("width_cm") else None
        if os.path.exists(path):
            run = p.add_run()
            run.add_picture(path, width=width)
        else:
            p.add_run(f"[缺少图片: {path}]")
        if block.get("caption"):
            label = block.get("caption_label", "图")
            txt = block["caption"]
            if _caption_has_number(txt):
                cp = doc.add_paragraph(style=style_or_none(doc, block.get("caption_style", "Caption")))
                cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                cp.add_run(txt)
            else:
                add_caption(doc, label, txt, block.get("caption_style", "Caption"),
                            use_seq=block.get("use_seq", True))
        return p

    if t == "pagebreak":
        doc.add_page_break()
        return None

    if t == "blank":
        return doc.add_paragraph()

    raise ValueError(f"未知块类型: {t}")


def render_sections(doc, sections, base_dir="."):
    """渲染 sections（支持嵌套 sections 与 blocks）。"""
    for sec in sections:
        if "level" in sec and sec.get("title"):
            render_block(doc, {"type": "heading", "level": sec["level"], "text": sec["title"]})
        for blk in sec.get("blocks", []):
            render_block(doc, blk, base_dir=base_dir)
        if sec.get("sections"):
            render_sections(doc, sec["sections"], base_dir=base_dir)


# ----------------------------------------------------------------------------
# 页面几何 / 分页
# ----------------------------------------------------------------------------
def usable_text_width_pt(section) -> float:
    return (section.page_width - section.left_margin - section.right_margin) / EMU_PER_PT


def usable_text_height_pt(section) -> float:
    return (section.page_height - section.top_margin - section.bottom_margin) / EMU_PER_PT


def chars_per_line(section, font_pt: float) -> int:
    """每行可容纳的半角字符数（宋体/等宽近似：半角宽≈0.5*字号）。"""
    w = usable_text_width_pt(section)
    half = font_pt * 0.5
    return max(10, int(w // half))


def lines_per_page(section, font_pt: float, line_pt: float) -> int:
    h = usable_text_height_pt(section)
    return max(10, int(h // line_pt))


# ----------------------------------------------------------------------------
# WPS / Word / LibreOffice 转换（optional）
# ----------------------------------------------------------------------------
def _wps_app():
    import win32com.client as win32
    return win32.DispatchEx("Kwps.Application")


def _word_app():
    import win32com.client as win32
    return win32.DispatchEx("Word.Application")


def convert_via_wps(src, dst, fmt):
    """fmt: 'docx' | 'doc' | 'pdf'"""
    app = _wps_app()
    app.Visible = False
    app.DisplayAlerts = 0
    try:
        doc = app.Documents.Open(os.path.abspath(src), ReadOnly=False)
        if fmt == "pdf":
            doc.ExportAsFixedFormat(os.path.abspath(dst), 17)
        elif fmt == "docx":
            doc.SaveAs2(os.path.abspath(dst), FileFormat=12)
        elif fmt == "doc":
            doc.SaveAs2(os.path.abspath(dst), FileFormat=0)
        doc.Close(False)
    finally:
        try:
            app.Quit()
        except Exception:
            pass


def update_fields_via_wps(path):
    """用 WPS/Word 更新目录(TOC)、图表目录(TOF)与所有域。"""
    app = _wps_app()
    app.Visible = False
    app.DisplayAlerts = 0
    try:
        doc = app.Documents.Open(os.path.abspath(path), ReadOnly=False)
        try:
            doc.Repaginate()
        except Exception:
            pass
        try:
            n = doc.TablesOfContents.Count
            for i in range(1, n + 1):
                doc.TablesOfContents(i).Update()
        except Exception:
            pass
        try:
            n = doc.TablesOfFigures.Count
            for i in range(1, n + 1):
                doc.TablesOfFigures(i).Update()
        except Exception:
            pass
        # 多轮更新，保证 SEQ 编号与目录页码收敛（WPS 需多轮）
        for _ in range(3):
            try:
                doc.Repaginate()
            except Exception:
                pass
            try:
                doc.Fields.Update()
            except Exception:
                pass
        doc.Save()
        doc.Close(True)
    finally:
        try:
            app.Quit()
        except Exception:
            pass


def convert_via_libreoffice(src, dst, fmt):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        for c in (r"C:\Program Files\LibreOffice\program\soffice.exe",
                  "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
            if os.path.exists(c):
                exe = c
                break
    if not exe:
        raise FileNotFoundError("未找到 LibreOffice (soffice)")
    outdir = os.path.dirname(os.path.abspath(dst)) or "."
    fmap = {"pdf": "pdf", "docx": "docx"}
    target = fmap.get(fmt, fmt)
    subprocess.run([exe, "--headless", "--norestore", "--convert-to", target,
                    "--outdir", outdir, os.path.abspath(src)], check=True)


def convert(src, dst, fmt="pdf", prefer="wps"):
    """通用转换，自动在 WPS/Word/LibreOffice 间选择。"""
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    errors = []
    order = ["wps", "libreoffice"] if prefer == "wps" else ["libreoffice", "wps"]
    if sys.platform != "win32":
        order = ["libreoffice"]
    for eng in order:
        try:
            if eng == "wps":
                convert_via_wps(src, dst, fmt)
            else:
                convert_via_libreoffice(src, dst, fmt)
            return dst
        except Exception as e:  # noqa
            errors.append(f"{eng}: {e}")
            continue
    raise RuntimeError("所有转换引擎均失败: " + " | ".join(errors))


def save_as(doc, out_path: str) -> str:
    """
    保存文档；若目标为 .doc，则先保存 .docx 再转换为 .doc（python-docx 不能直接写 .doc）。
    中间 .docx 放在临时目录以避免污染输出目录；返回实际可用的 docx 路径。
    """
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    low = out_path.lower()
    if low.endswith(".doc"):
        tmp_dir = tempfile.mkdtemp(prefix="scw_docx_")
        tmp = os.path.join(tmp_dir, os.path.splitext(os.path.basename(out_path))[0] + ".docx")
        doc.save(tmp)
        try:
            convert(tmp, out_path, "doc")
            return tmp
        except Exception as e:  # noqa
            print(f"[WARN] 转换为 .doc 失败({e})，已保留 .docx：{tmp}")
            return tmp
    doc.save(out_path)
    return out_path


def pdf_page_count(pdf_path):
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            return None
    return len(PdfReader(pdf_path).pages)


def pdf_page_texts(pdf_path, dpi_hint=None):
    from pypdf import PdfReader
    r = PdfReader(pdf_path)
    return [pg.extract_text() or "" for pg in r.pages]

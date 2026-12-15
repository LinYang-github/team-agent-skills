# -*- coding: utf-8 -*-
"""
render_docx.py — 按模板样式渲染 01~07 号文档

两种模式:
  * document 模式（02/03/04/07）：保留封面/目录，替换正文
  * form     模式（01/05/06）：按标签填表 + 可追加正文

内容文件支持 YAML 或 JSON（内容 100% 由 AI 撰写，脚本只负责排版）。

内容文件结构:
    doc: "03"
    template: templates/03-项目研究成果.docx
    output: 输出/03 HRP4414B-001-RR 项目研究成果.docx
    mode: document              # document | form
    base_dir: .                 # 图片相对路径基准
    placeholders:               # 全文占位符替换（封面等）
      "××系统": "Aegis 统一身份认证平台"
    body_start: "项目概述"       # 从此段落起删除旧正文（document 模式必填）
    cells:                      # 精确匹配单元格文本并替换（form 模式）
      "产品名称：": "xxx"
    fields:                     # 标签 -> 值，填入标签右侧单元格（form 模式）
      产品名称: "智能实验方案设计装置"
    tables:                     # 按表头签名整表替换数据行
      - match_header: ["姓名","性别","学历","职务(职称)","本项目中承担工作"]
        rows: [["张三","男","本科","项目经理","项目管理"]]
    sections:                   # 追加/重建正文
      - level: 1
        title: "项目概述"
        blocks:
          - {type: para, style: "正文（首行缩进）", text: "..."}
    update_toc: true            # 用 WPS/Word 更新目录域
    export_pdf: false           # 默认不生成 PDF

用法:
    python render_docx.py --content content/03.yaml
    python render_docx.py --content content/03.yaml --no-update-toc
"""
from __future__ import annotations

import os
import sys
import json
import argparse
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scwlib as L  # noqa
from docx import Document

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)


# ---------------------------------------------------------------------------
def load_content(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    if path.lower().endswith(".json"):
        return json.loads(text)
    try:
        import yaml
    except ImportError:
        sys.exit("[ERR] 需要 PyYAML 读取 YAML，请 `pip install pyyaml`，或改用 JSON 内容文件。")
    return yaml.safe_load(text)


def resolve(path: str, base: str) -> str:
    if not path:
        return path
    if os.path.isabs(path):
        return path
    return os.path.normpath(os.path.join(base, path))


def open_template(template: str):
    if template.lower().endswith(".docx"):
        return Document(template)
    # 模板可能位于只读技能包或用户目录，不在原路径旁生成转换文件。
    with tempfile.TemporaryDirectory(prefix="scw_template_") as tmp_dir:
        out = os.path.join(tmp_dir, os.path.splitext(os.path.basename(template))[0] + ".docx")
        L.convert(template, out, "docx")
        return Document(out)


def norm_label(s: str) -> str:
    return s.replace("\n", "").strip().rstrip("：:").replace(" ", "")


# ---------------------------------------------------------------------------
def apply_cells(doc, cells: dict) -> int:
    """整篇文档中，按精确单元格文本替换。"""
    lut = {norm_label(k): v for k, v in cells.items()}
    n = 0
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                key = norm_label(cell.text)
                if key in lut:
                    L.set_cell_text(cell, lut[key])
                    n += 1
    # 段落精确替换
    para_lut = {k.strip(): v for k, v in cells.items()}
    for p in doc.paragraphs:
        if p.text.strip() in para_lut:
            L.set_para_text(p, para_lut[p.text.strip()])
            n += 1
    return n


def apply_fields(doc, fields: dict) -> int:
    """按标签定位，把值写入同一行中标签右侧的第一个非重复单元格。"""
    lut = {norm_label(k): v for k, v in fields.items()}
    n = 0
    for t in doc.tables:
        for row in t.rows:
            seen = set()
            cells = []
            for c in row.cells:
                if id(c._tc) in seen:
                    continue
                seen.add(id(c._tc))
                cells.append(c)
            for i, cell in enumerate(cells):
                key = norm_label(cell.text)
                if key in lut and i + 1 < len(cells):
                    L.set_cell_text(cells[i + 1], lut[key])
                    n += 1
                    break
    return n


def replace_table_rows(doc, spec: dict) -> int:
    """按表头签名整表替换数据行（保留表头）。"""
    header = [norm_label(h) for h in spec["match_header"]]
    rows = spec.get("rows", [])
    n = 0
    for t in doc.tables:
        if not t.rows:
            continue
        first = [norm_label(c.text) for c in t.rows[0].cells]
        if first[: len(header)] != header:
            continue
        ncols = len(t.columns)
        # 删除旧数据行（保留第 1 行表头）
        for r in list(t.rows[1:]):
            r._element.getparent().remove(r._element)
        # 追加新行
        for row in rows:
            cells = t.add_row().cells
            for j in range(min(ncols, len(row))):
                L.set_cell_text(cells[j], row[j])
        n += 1
        if not spec.get("all", False):
            break
    return n


def is_heading_para(p) -> bool:
    try:
        name = (p.style.name or "") if p.style is not None else ""
    except Exception:
        name = ""
    return name.startswith("Heading") or name.startswith("标题") or name.startswith("TOC Heading")


def find_body_start(doc, text: str):
    """定位正文起点段落：优先“标题样式 + 完全匹配”，避免误命中目录条目。"""
    # 1) 标题样式的段落，且文本完全匹配
    for p in doc.paragraphs:
        if is_heading_para(p) and p.text.strip() == text:
            return p
    # 2) 任意段落完全匹配
    for p in doc.paragraphs:
        if p.text.strip() == text and not is_heading_para(p):
            # 跳过目录域内的缓存条目（样式以 toc 开头）
            st = (p.style.name or "") if p.style is not None else ""
            if st.lower().startswith("toc") or st.startswith("目录"):
                continue
            return p
    # 3) 标题样式的包含匹配
    for p in doc.paragraphs:
        if is_heading_para(p) and text in p.text:
            return p
    return None


# ---------------------------------------------------------------------------
def render(content: dict, do_update_toc=True, base_override=None):
    meta_dir = os.path.dirname(os.path.abspath(content["_path"])) if "_path" in content else "."
    base_dir = base_override or content.get("base_dir") or meta_dir

    template = resolve(content["template"], base_dir)
    if not os.path.exists(template):
        sys.exit(f"[ERR] 模板不存在: {template}")
    doc = open_template(template)

    # 1) 占位符
    ph = content.get("placeholders") or {}
    if ph:
        n = L.replace_placeholders(doc, ph)
        print(f"     占位符替换 {n} 处")

    # 2) form 模式：单元格/标签/整表
    if content.get("cells"):
        print(f"     单元格替换 {apply_cells(doc, content['cells'])} 处")
    if content.get("fields"):
        print(f"     标签填表 {apply_fields(doc, content['fields'])} 处")
    for spec in content.get("tables", []) or []:
        print(f"     整表替换 {replace_table_rows(doc, spec)} 张")

    # 3) 正文重建
    sections = content.get("sections") or []
    if sections:
        bs = content.get("body_start")
        if bs:
            p = find_body_start(doc, bs)
            if p is None:
                print(f"[WARN] 未找到正文起点『{bs}』，改为追加到文末。")
            else:
                removed = L.delete_body_from_para(doc, p)
                print(f"     清除旧正文 {removed} 个块（起点：{bs}）")
        elif content.get("mode", "document") == "document":
            print("[WARN] document 模式未提供 body_start，将保留原正文并追加内容。")
        L.render_sections(doc, sections, base_dir=base_dir)
        print(f"     写入 {len(sections)} 个章节")

    # 4) 保存
    out = resolve(content["output"], base_dir)
    docx_path = L.save_as(doc, out)
    print(f"[OK] 已生成: {out}")
    target = out if out.lower().endswith(".doc") and os.path.exists(out) else docx_path

    # 5) 更新目录域（在最终交付物上）
    if do_update_toc and content.get("update_toc", True):
        try:
            L.update_fields_via_wps(target)
            print("     目录域已更新")
        except Exception as e:
            print(f"[WARN] 目录域更新未完成（需装 WPS/Word），必须按使用手册指南处理并复核: {e}")

    # 6) 导出 PDF（基于最终交付物，避免转 .doc 后 PDF 落进临时目录）
    if content.get("export_pdf"):
        pdf = os.path.splitext(out)[0] + ".pdf"
        try:
            L.convert(target, pdf, "pdf")
            print(f"[OK] 已导出 PDF: {pdf} ({L.pdf_page_count(pdf)} 页)")
        except Exception as e:
            print(f"[WARN] 导出 PDF 失败: {e}")
    return target


def main():
    ap = argparse.ArgumentParser(description="按模板渲染软著文档")
    ap.add_argument("--content", required=True, help="内容 YAML/JSON 文件")
    ap.add_argument("--no-update-toc", action="store_true")
    ap.add_argument("--base-dir", default=None, help="图片等资源的基准目录")
    args = ap.parse_args()

    content = load_content(args.content)
    content["_path"] = os.path.abspath(args.content)
    print(f"== 渲染 {content.get('doc', '?')} 号文档 ==")
    render(content, do_update_toc=not args.no_update_toc, base_override=args.base_dir)


if __name__ == "__main__":
    main()

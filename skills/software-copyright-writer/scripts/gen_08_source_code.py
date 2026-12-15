# -*- coding: utf-8 -*-
"""
gen_08_source_code.py — 生成《08 ... 源代码.doc》

硬性要求:
    * 每页不少于 50 行
    * 不少于 60 页

实现要点（关键）:
    1. 以内置 08 源代码模板（转 docx）为底板，保留封面与页眉样式；
    2. 先把超长代码行按“列宽”预折行，使“视觉行 = 逻辑行”，排版完全可控；
    3. 通过探针文档 + PDF 回读，实测每页真实可容纳行数(lpp)，自动校准；
    4. 用 page_break_before 精确分页：每页放置 page_lines 行，保证 >= 50 行/页；
    5. 生成后可 --verify 导出 PDF 复核页数与每页行数。

用法:
    python gen_08_source_code.py ^
        --repo D:\\projects\\example-app ^
        --out "输出/08 HRP4414B-001-RR 源代码.docx" ^
        --name "Aegis 统一身份认证平台" --version V1.0 ^
        --company "北京华如科技股份有限公司" --date "2025年07月" ^
        --min-lines-per-page 50 --min-pages 60 --verify
"""
from __future__ import annotations

import os
import re
import sys
import math
import tempfile
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scwlib as L  # noqa
from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_LINE_SPACING, WD_ALIGN_PARAGRAPH

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
DEFAULT_TEMPLATE = os.path.join(SKILL_ROOT, "templates", "08 HRPXXXB-XXX-RR 源代码.doc")

DEFAULT_INCLUDE = (
    ".java,.kt,.scala,.groovy,.js,.jsx,.ts,.tsx,.vue,.py,.c,.cc,.cpp,.cxx,"
    ".h,.hh,.hpp,.cs,.go,.rs,.php,.rb,.swift,.m,.mm,.lua,.dart,.sql,.sh,.ps1"
)
DEFAULT_EXCLUDE = (
    "*.min.js,*.min.css,*.map,*.lock,package-lock.json,*.designer.cs,*.g.cs"
)

COMMENT_BY_EXT = {
    ".py": "#", ".sh": "#", ".ps1": "#", ".rb": "#", ".yaml": "#", ".yml": "#",
    ".sql": "--", ".lua": "--", ".r": "#",
}

# 底板中的示例文本（需替换）
TPL_NAME = "智能实验方案设计工具"
TPL_VERSION = "V2.0"
TPL_COMPANY = "华如慧云（北京）科技有限公司"
TPL_DATE = "2025年07月"


# ---------------------------------------------------------------------------
def ensure_template_docx(template_path: str) -> str:
    if template_path.lower().endswith(".docx"):
        return template_path
    # LibreOffice 按源文件名生成目标文件，输出名须与源文件一致。
    out = os.path.join(tempfile.gettempdir(), os.path.splitext(os.path.basename(template_path))[0] + ".docx")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(template_path):
        L.convert(template_path, out, "docx")
    return out


def try_convert_docx(template_path: str) -> str:
    try:
        return ensure_template_docx(template_path)
    except Exception:
        fallback = os.path.join(SKILL_ROOT, "templates", "08-源代码.docx")
        if os.path.exists(fallback):
            return fallback
        raise


def match_any(rel, patterns):
    import fnmatch
    name = os.path.basename(rel)
    return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) for p in patterns)


LANG_BY_EXT = {
    ".java": "Java", ".kt": "Kotlin", ".scala": "Scala", ".groovy": "Groovy",
    ".js": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".vue": "Vue", ".py": "Python", ".c": "C", ".cc": "C++", ".cpp": "C++",
    ".cxx": "C++", ".h": "C", ".hh": "C", ".hpp": "C++", ".cs": "C#", ".go": "Go",
    ".rs": "Rust", ".php": "PHP", ".rb": "Ruby", ".swift": "Swift", ".m": "Objective-C",
    ".mm": "Objective-C", ".lua": "Lua", ".dart": "Dart", ".sql": "SQL",
    ".sh": "Shell", ".ps1": "PowerShell",
}


def collect_files(repo, include_ext, exclude, max_file_kb):
    include_ext = {e if e.startswith(".") else "." + e for e in include_ext}
    files = []
    for root, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in L.SENSITIVE_DIRS and not d.startswith(".git")]
        for fn in names:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in include_ext:
                continue
            fp = os.path.join(root, fn)
            rel = os.path.relpath(fp, repo).replace("\\", "/")
            if match_any(rel, exclude):
                continue
            try:
                if os.path.getsize(fp) > max_file_kb * 1024:
                    continue
            except OSError:
                continue
            files.append(rel)
    return files


def load_and_order(repo, files, expand_tabs, drop_blanks, banner):
    """读取文件、按“主语言优先 + 核心目录优先 + 路径”排序并拼接成行列表。"""
    loaded = []
    for rel in files:
        fp = os.path.join(repo, rel.replace("/", os.sep))
        try:
            text = L.read_text(fp)
        except Exception:
            continue
        text = text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
        lines = []
        for raw in text.split("\n"):
            ln = L.expand_tabs(raw).rstrip() if expand_tabs else raw.rstrip()
            if drop_blanks and not ln.strip():
                continue
            lines.append(ln)
        if not lines:
            continue
        ext = os.path.splitext(rel)[1].lower()
        loaded.append({"rel": rel, "lang": LANG_BY_EXT.get(ext, ext), "lines": lines,
                       "n": sum(1 for x in lines if x.strip())})

    if not loaded:
        return [], ""

    # 主语言 = 非空行最多的语言
    by_lang = {}
    for f in loaded:
        by_lang[f["lang"]] = by_lang.get(f["lang"], 0) + f["n"]
    dom = max(by_lang.items(), key=lambda kv: kv[1])[0]

    core = re.compile(r"(^|/)(src|source|main|app|core|lib|code|server|service)(/|$)", re.I)
    loaded.sort(key=lambda f: (0 if f["lang"] == dom else 1,
                               0 if core.search(f["rel"]) else 1,
                               f["rel"].lower()))

    out = []
    for f in loaded:
        if banner:
            prefix = COMMENT_BY_EXT.get(os.path.splitext(f["rel"])[1].lower(), "//")
            out.append(f"{prefix} ================ {f['rel']} ================")
        out.extend(f["lines"])
    return out, dom


def prewrap(lines, cpl):
    """把每行折成宽度 <= cpl 的若干视觉行。"""
    out = []
    for ln in lines:
        if not ln:
            out.append("")
            continue
        cur, w = "", 0
        for ch in ln:
            cw = 2 if ord(ch) > 0x2E7F else 1
            if w + cw > cpl and cur:
                out.append(cur)
                cur, w = ch, cw
            else:
                cur += ch
                w += cw
        out.append(cur)
    return out


# ---------------------------------------------------------------------------
def _strip_template_body(doc):
    """删除模板中的示例代码，返回保留到的最后一个 body 元素索引。"""
    body = doc.element.body
    children = list(body.iterchildren())
    cut = None
    for i, ch in enumerate(children):
        if ch.tag != L.W("w:p"):
            continue
        ppr = ch.find(L.W("w:pPr"))
        if ppr is not None and ppr.find(L.W("w:sectPr")) is not None:
            cut = i
            break
    if cut is None:
        cut = min(21, len(children) - 2)
    for ch in children[cut + 1:]:
        if ch.tag == L.W("w:sectPr"):
            continue
        body.remove(ch)
    return cut


def style_code_paragraph(p, font_pt, cn_font, en_font, line_pt):
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(line_pt)
    pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
    try:
        pf.widow_control = False
    except Exception:
        pass


def calibrate(tpl_docx, font_pt, cn_font, en_font, line_pt, probe=140, verbose=True):
    """用探针文档实测每页可容纳行数。失败返回 None。"""
    try:
        doc = Document(tpl_docx)
        _strip_template_body(doc)
        for _ in range(probe):
            p = doc.add_paragraph()
            style_code_paragraph(p, font_pt, cn_font, en_font, line_pt)
            L.set_run_font(p.add_run("int i = 0;"), cn_font=cn_font, en_font=en_font, size_pt=font_pt)
        with tempfile.TemporaryDirectory(prefix="scw_cal_") as tmp_dir:
            dx = os.path.join(tmp_dir, "probe.docx")
            px = os.path.join(tmp_dir, "probe.pdf")
            doc.save(dx)
            L.convert(dx, px, "pdf")
            texts = L.pdf_page_texts(px)
        counts = []
        for t in texts[1:]:                       # 跳过封面
            counts.append(len([x for x in t.splitlines() if x.strip()]))
        if not counts:
            return None
        cap = max(counts) - 1                     # 去掉页眉行
        if verbose:
            print(f"[CAL] 探针实测每页可容纳 {cap} 行 (页数样本 {len(counts)})")
        return cap
    except Exception as e:
        if verbose:
            print(f"[WARN] 行数校准失败({e})，使用估算值。")
        return None


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="生成软著《源代码》文档")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default=DEFAULT_TEMPLATE)
    ap.add_argument("--name", required=True, help="软件名称（须与软著名称一致）")
    ap.add_argument("--version", default="V1.0")
    ap.add_argument("--company", default="")
    ap.add_argument("--date", default="")
    ap.add_argument("--min-lines-per-page", type=int, default=50)
    ap.add_argument("--min-pages", type=int, default=60)
    ap.add_argument("--max-pages", type=int, default=75, help="0=不限制")
    ap.add_argument("--font-size", type=float, default=10.5)
    ap.add_argument("--cn-font", default="宋体")
    ap.add_argument("--en-font", default="宋体")
    ap.add_argument("--include-ext", default=DEFAULT_INCLUDE)
    ap.add_argument("--exclude", default=DEFAULT_EXCLUDE)
    ap.add_argument("--max-file-kb", type=int, default=1024)
    ap.add_argument("--file-banner", action="store_true")
    ap.add_argument("--keep-tabs", action="store_true")
    ap.add_argument("--keep-blanks", action="store_true",
                    help="保留空行（默认删除，因空行不计入每页50行）")
    ap.add_argument("--no-calibrate", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    if not os.path.isdir(repo):
        sys.exit(f"[ERR] 源工程目录不存在: {repo}")

    include_ext = [e.strip() for e in args.include_ext.split(",") if e.strip()]
    exclude = [e.strip() for e in args.exclude.split(",") if e.strip()]
    files = collect_files(repo, include_ext, exclude, args.max_file_kb)
    if not files:
        sys.exit("[ERR] 未找到可收录的源代码文件，请检查 --include-ext")

    tpl_docx = try_convert_docx(args.template)

    # --- 版面参数 ---
    base = Document(tpl_docx)
    section = base.sections[-1]
    usable_h = L.usable_text_height_pt(section)
    usable_w = L.usable_text_width_pt(section)
    est_lpp = args.min_lines_per_page + 6
    line_pt = usable_h / est_lpp
    # 保守列宽：宋体半角约 0.5em，取 0.58 留安全余量，避免 Word 再次折行
    cpl = max(40, int(usable_w / (args.font_size * 0.58)))

    # --- 组装源码行 + 预折行 ---
    raw_lines, dominant_lang = load_and_order(
        repo, files,
        expand_tabs=not args.keep_tabs,
        drop_blanks=not args.keep_blanks,
        banner=args.file_banner)
    if not raw_lines:
        sys.exit("[ERR] 未读到有效源代码行。")

    # --- 校准每页行数 ---
    lpp = None
    if not args.no_calibrate:
        lpp = calibrate(tpl_docx, args.font_size, args.cn_font, args.en_font, line_pt)
    if not lpp:
        lpp = est_lpp
    if lpp <= args.min_lines_per_page:
        print(f"[WARN] 校准行数 {lpp} <= 目标 {args.min_lines_per_page}，"
              f"将自动减小行距以提高每页行数。")
        ratio = args.min_lines_per_page + 5
        line_pt = line_pt * lpp / ratio
        lpp = ratio
    # 每页放置行数：在实测容量基础上留 2 行安全余量，且不少于目标行数
    page_lines = min(lpp - 2, args.min_lines_per_page + 4)
    page_lines = max(page_lines, args.min_lines_per_page)
    if lpp - 2 < args.min_lines_per_page:
        print(f"[WARN] 版面无法保证每页 {args.min_lines_per_page} 行，请减小字号。")

    # --- 按页数上限截取源码（保持预折行后按行截断） ---
    visuals = prewrap(raw_lines, cpl)
    if args.max_pages > 0:
        visuals = visuals[: args.max_pages * page_lines]

    total_visual = len(visuals)
    pages = math.ceil(total_visual / page_lines) if total_visual else 0

    # --- 渲染 ---
    doc = Document(tpl_docx)
    L.replace_placeholders(doc, {
        TPL_NAME: args.name,
        TPL_VERSION: args.version,
        TPL_COMPANY: args.company,
        TPL_DATE: args.date,
        "源代码": "源代码",
    }, tables=True)
    _strip_template_body(doc)

    try:
        L.set_header_text(doc.sections[-1], f"{args.name}{args.version}源代码", add_page=True)
    except Exception as e:
        print(f"[WARN] 页眉设置失败: {e}")

    for i, ln in enumerate(visuals):
        p = doc.add_paragraph()
        style_code_paragraph(p, args.font_size, args.cn_font, args.en_font, line_pt)
        if i > 0 and i % page_lines == 0:
            p.paragraph_format.page_break_before = True
        L.set_run_font(p.add_run(ln), cn_font=args.cn_font, en_font=args.en_font, size_pt=args.font_size)

    out = os.path.abspath(args.out)
    docx_path = L.save_as(doc, out)

    print(f"[OK] 源代码文档已生成: {out}")
    print(f"     收录文件 {len(files)} 个, 主语言 {dominant_lang}")
    print(f"     版面: {cpl} 半角字符/行, {page_lines} 行/页, 字号 {args.font_size}pt, 行距 {line_pt:.2f}pt")
    print(f"     可视行 {total_visual}, 预计 {pages} 页")
    if pages < args.min_pages:
        print(f"[WARN] 页数 {pages} < 要求 {args.min_pages}：源码量不足，"
              f"可增大 --max-pages 或扩大 --include-ext。")

    if args.verify:
        try:
            # 校验使用独立目录，避免覆盖同名的用户 PDF。
            with tempfile.TemporaryDirectory(prefix="scw_source_verify_") as tmp_dir:
                pdf = os.path.join(tmp_dir, os.path.splitext(os.path.basename(docx_path))[0] + ".pdf")
                L.convert(docx_path, pdf, "pdf")
                n = L.pdf_page_count(pdf)
                texts = L.pdf_page_texts(pdf)
            counts = []
            for t in texts[1:]:
                ls = [x for x in t.splitlines() if x.strip()]
                counts.append(max(0, len(ls) - 1))
            mn = min(counts) if counts else 0
            avg = round(sum(counts) / len(counts), 1) if counts else 0
            ok = (n >= args.min_pages) and (mn >= args.min_lines_per_page)
            print(f"[VERIFY] PDF 页数 {n} (>= {args.min_pages}); "
                  f"每页行数 最少 {mn} / 平均 {avg} (>= {args.min_lines_per_page})")
            print(f"[VERIFY] 结果: {'通过' if ok else '未通过'}")
            if not ok:
                return 1
        except Exception as e:
            print(f"[WARN] PDF 校验失败: {e}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

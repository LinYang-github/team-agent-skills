# -*- coding: utf-8 -*-
"""
verify_outputs.py — 交付物校验（页数 / 每页行数 / 图片清晰度 / 题注 / 目录）

用法:
    python verify_outputs.py --dir "输出" --min-pages 60 --min-lines-per-page 50
    python verify_outputs.py --file "08 源代码.docx"
    python verify_outputs.py --file "07 使用手册.docx" --kind manual
"""
from __future__ import annotations

import os
import re
import io
import sys
import glob
import tempfile
import argparse
import contextlib
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scwlib as L  # noqa
from docx import Document


def kind_of(path):
    name = os.path.basename(path)
    if "源代码" in name:
        return "source"
    if "使用手册" in name:
        return "manual"
    return "doc"


def open_docx(path):
    """能打开 docx；不能则尝试把 .doc 转 .docx（中间产物放入临时目录）。"""
    if path.lower().endswith(".docx"):
        return Document(path)
    if path.lower().endswith(".doc"):
        with tempfile.TemporaryDirectory(prefix="scw_verify_") as tmp_dir:
            tmp = os.path.join(tmp_dir, os.path.splitext(os.path.basename(path))[0] + ".docx")
            L.convert(path, tmp, "docx")
            return Document(tmp)
    raise ValueError(path)


@contextlib.contextmanager
def pdf_for(path):
    # 每次基于当前文档生成临时 PDF，不能复用或覆盖用户的同名文件。
    with tempfile.TemporaryDirectory(prefix="scw_verify_pdf_") as tmp_dir:
        pdf = os.path.join(tmp_dir, os.path.splitext(os.path.basename(path))[0] + ".pdf")
        L.convert(path, pdf, "pdf")
        yield pdf


def check_placeholders(path):
    markers = ("智能实验方案设计工具", "华如慧云（北京）科技有限公司", "××系统", "×××配置项", "HYP4414B-SUM-01")
    data = io.BytesIO()
    open_docx(path).save(data)
    found = set()
    with zipfile.ZipFile(data) as archive:
        for name in archive.namelist():
            if name != "word/document.xml" and not re.fullmatch(r"word/(header|footer)\d+\.xml", name):
                continue
            root = ET.fromstring(archive.read(name))
            # 同一段落的文字可能分散在多个 run 中，拼接后再查找。
            for para in root.iter(L.W("w:p")):
                content = "".join(node.text or "" for node in para.iter(L.W("w:t")))
                found.update(marker for marker in markers if marker in content)
    if found:
        print(f"    [FAIL] 残留模板示例文本: {', '.join(sorted(found))}")
    return not found


def check_source(path, min_pages, min_lines):
    ok = True
    with pdf_for(path) as pdf:
        n = L.pdf_page_count(pdf)
        texts = L.pdf_page_texts(pdf)
    counts = []
    for t in texts[1:]:
        ls = [x for x in t.splitlines() if x.strip()]
        counts.append(max(0, len(ls) - 1))
    mn = min(counts) if counts else 0
    avg = round(sum(counts) / len(counts), 1) if counts else 0
    print(f"  [源代码] {os.path.basename(path)}")
    print(f"    页数: {n}  (要求 >= {min_pages})  {'OK' if n >= min_pages else 'FAIL'}")
    print(f"    每页行数: 最少 {mn} / 平均 {avg}  (要求 >= {min_lines})  "
          f"{'OK' if mn >= min_lines else 'FAIL'}")
    ok = ok and n >= min_pages and mn >= min_lines
    return ok


def image_report(path):
    """汇总文档中的图片：(label, width_px, height_px, display_cm, dpi)。

    - 优先取 inline_shapes（带显示宽度）
    - 否则取 word/media/ 中的原始图片（按 15cm 显示宽度估算 DPI）
    """
    results = []
    doc = open_docx(path)
    for shape in doc.inline_shapes:
        try:
            rId = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
            part = doc.part.related_parts[rId]
            blob = part.blob
            from PIL import Image
            im = Image.open(io.BytesIO(blob))
            disp_cm = shape.width / 360000.0
            dpi = im.width / (disp_cm / 2.54) if disp_cm else 0
            results.append((f"inline{len(results)+1}", im.width, im.height, round(disp_cm, 2), round(dpi)))
        except Exception:
            results.append((f"inline{len(results)+1}", 0, 0, round(shape.width / 360000.0, 2), 0))

    if not results:
        zip_path = io.BytesIO()
        doc.save(zip_path)
        try:
            from PIL import Image
            with zipfile.ZipFile(zip_path) as z:
                medias = [n for n in z.namelist() if n.startswith("word/media/") and not n.endswith("/")]
                for n in medias:
                    data = z.read(n)
                    im = Image.open(io.BytesIO(data))
                    disp_cm = 15.0
                    dpi = im.width / (disp_cm / 2.54)
                    results.append((os.path.basename(n), im.width, im.height, disp_cm, round(dpi)))
        except Exception:
            pass
    return results


def check_manual(path, min_dpi=150, min_images=1):
    ok = True
    imgs = image_report(path)
    doc = open_docx(path)
    caps = [p.text.strip() for p in doc.paragraphs
            if p.style is not None and "Caption" in (p.style.name or "")
            and p.text.strip()]
    has_fig_field = False
    media_names = []
    # .doc 必须先转 docx 才能用 zipfile 解析
    zip_path = io.BytesIO()
    doc.save(zip_path)
    try:
        with zipfile.ZipFile(zip_path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
            has_fig_field = ("SEQ 图" in xml) or ("SEQ 表" in xml)
            media_names = [n for n in z.namelist() if n.startswith("word/media/")]
    except Exception as e:
        print(f"    [WARN] 解析压缩文件失败: {e}")

    print(f"  [使用手册] {os.path.basename(path)}")
    print(f"    图片数量: {len(imgs)}  (要求 >= {min_images})  {'OK' if len(imgs) >= min_images else 'FAIL'}")
    for i, (label, w, h, cm, dpi) in enumerate(imgs, 1):
        flag = "OK" if dpi >= min_dpi else "偏低"
        print(f"      图{i} ({label}): {w}x{h}px, 显示宽度 {cm}cm, 约 {dpi} DPI [{flag}]")
        ok = ok and dpi >= min_dpi
    print(f"    题注数量: {len(caps)}  {'OK' if caps else 'WARN'}")
    print(f"    含题注域(SEQ): {'是' if has_fig_field else '否'}")
    print(f"    媒体文件: {len(media_names)} 个")

    with pdf_for(path) as pdf:
        print(f"    PDF 页数: {L.pdf_page_count(pdf)}")
    ok = ok and len(imgs) >= min_images and bool(caps)
    return ok


def check_generic(path):
    try:
        open_docx(path)
        with pdf_for(path) as pdf:
            print(f"  [文档] {os.path.basename(path)}  可正常打开, PDF {L.pdf_page_count(pdf)} 页  OK")
        return True
    except Exception as e:
        print(f"  [文档] {os.path.basename(path)}  打开失败: {e}  FAIL")
        return False


def main():
    ap = argparse.ArgumentParser(description="交付物校验")
    ap.add_argument("--dir", default=None)
    ap.add_argument("--file", default=None)
    ap.add_argument("--kind", choices=["source", "manual", "doc", "auto"], default="auto")
    ap.add_argument("--min-pages", type=int, default=60)
    ap.add_argument("--min-lines-per-page", type=int, default=50)
    ap.add_argument("--min-dpi", type=int, default=150)
    args = ap.parse_args()

    files = []
    if args.file:
        files = [os.path.abspath(args.file)]
    elif args.dir:
        d = os.path.abspath(args.dir)
        files = [f for f in glob.glob(os.path.join(d, "**", "*"), recursive=True)
                 if f.lower().endswith((".docx", ".doc"))
                 and not os.path.basename(f).startswith("~$")
                 and not any(t in os.path.basename(f) for t in
                             ("_inspect", "_docx_", "_tmp_"))]
        # 同时存在 .doc 与 .docx 时只检查 .doc（交付物）
        stems = {os.path.splitext(os.path.basename(f))[0]: f for f in files}
        files = [f for f in files
                 if not (f.lower().endswith(".docx")
                         and (stems[os.path.splitext(os.path.basename(f))[0]][:-1] + ".doc") in files
                         and os.path.exists(stems[os.path.splitext(os.path.basename(f))[0]][:-1] + ".doc"))]
        files.sort()
    else:
        sys.exit("[ERR] 请指定 --file 或 --dir")

    if not files:
        sys.exit("[ERR] 未找到待校验文件")

    all_ok = True
    print("=" * 70)
    for f in files:
        k = args.kind if args.kind != "auto" else kind_of(f)
        try:
            all_ok &= check_placeholders(f)
            if k == "source":
                all_ok &= check_source(f, args.min_pages, args.min_lines_per_page)
            elif k == "manual":
                all_ok &= check_manual(f, args.min_dpi)
            else:
                all_ok &= check_generic(f)
        except Exception as e:
            print(f"  [ERROR] {os.path.basename(f)}: {e}")
            all_ok = False
        print("-" * 70)
    print(f"总体结论: {'全部通过' if all_ok else '存在未通过项'}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

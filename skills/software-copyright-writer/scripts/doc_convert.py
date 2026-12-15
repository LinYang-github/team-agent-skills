# -*- coding: utf-8 -*-
"""
doc_convert.py — 文档格式转换与域更新（doc/docx/pdf）

用法:
    # 单个文件互转
    python doc_convert.py -i "08 源代码.docx" --to doc
    python doc_convert.py -i "07 使用手册.doc" --to docx
    python doc_convert.py -i "03 项目研究成果.docx" --to pdf

    # 目录批量转 PDF
    python doc_convert.py -i "输出" --to pdf

    # 只更新目录/图表目录/域（文档结构变化后调用）
    python doc_convert.py -i "03 项目研究成果.docx" --update-fields

优先使用 WPS（Windows），其次 LibreOffice（跨平台）。
"""
from __future__ import annotations

import os
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scwlib as L  # noqa

EXTS = (".doc", ".docx")


def convert_one(src, fmt, out=None):
    base, _ = os.path.splitext(src)
    dst = out or f"{base}.{fmt}"
    L.convert(src, dst, fmt)
    extra = ""
    if fmt == "pdf":
        n = L.pdf_page_count(dst)
        extra = f" ({n} 页)"
    print(f"[OK] {os.path.basename(src)} -> {os.path.basename(dst)}{extra}")
    return dst


def main():
    ap = argparse.ArgumentParser(description="文档转换 / 域更新")
    ap.add_argument("-i", "--input", required=True, help="输入文件或目录")
    ap.add_argument("--to", choices=["pdf", "docx", "doc"], help="目标格式")
    ap.add_argument("-o", "--out", default=None, help="输出文件（单文件时）")
    ap.add_argument("--update-fields", action="store_true", help="更新目录/图表目录/域")
    args = ap.parse_args()

    src = os.path.abspath(args.input)
    if not os.path.exists(src):
        sys.exit(f"[ERR] 不存在: {src}")

    failed = False
    if args.update_fields:
        targets = []
        if os.path.isdir(src):
            targets = [os.path.join(src, f) for f in os.listdir(src)
                       if f.lower().endswith(EXTS)]
        else:
            targets = [src]
        for t in targets:
            try:
                L.update_fields_via_wps(t)
                print(f"[OK] 已更新域: {os.path.basename(t)}")
            except Exception as e:
                print(f"[WARN] {os.path.basename(t)} 更新失败: {e}")
                failed = True
        if not args.to:
            return 1 if failed else 0

    if not args.to:
        sys.exit("[ERR] 请指定 --to pdf|docx|doc，或使用 --update-fields")

    if os.path.isdir(src):
        files = [os.path.join(src, f) for f in sorted(os.listdir(src))
                 if f.lower().endswith(EXTS)]
        if not files:
            sys.exit(f"[ERR] 目录内未找到 doc/docx 文件: {src}")
        for f in files:
            try:
                convert_one(f, args.to)
            except Exception as e:
                print(f"[WARN] {os.path.basename(f)} 转换失败: {e}")
                failed = True
    else:
        convert_one(src, args.to, args.out)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

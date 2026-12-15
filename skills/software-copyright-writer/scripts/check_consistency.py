# -*- coding: utf-8 -*-
"""对照项目配置核对 05 登记表可定位的字段；其他跨文档项目需人工核对。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
import yaml
from docx import Document


FIELDS = {
    "软件全称": ("software", "name"),
    "软件简称": ("software", "short_name"),
    "版本号": ("software", "version"),
    "公司全称": ("company", "full_name"),
    "开发时间": ("dates", "start"),
    "完成时间": ("dates", "finish"),
    "首次发表时间": ("dates", "publish"),
}


def read_yaml(path):
    with open(path, encoding="utf-8") as f:
        value = yaml.safe_load(f)
    if not isinstance(value, dict):
        raise ValueError(f"配置或内容必须是映射：{path}")
    return value


def document_fields(path):
    """只读取能与表格标签明确对应的单元格，不从正文猜测字段。"""
    values = {}
    doc = Document(path)
    for table in doc.tables:
        for row in table.rows:
            cells = row.cells
            for index, cell in enumerate(cells[:-1]):
                label = cell.text.strip().rstrip("：:").strip()
                if label in FIELDS:
                    value = cells[index + 1].text.strip()
                    values.setdefault(label, set()).add(value)
    return values


def compare(config, values, origin, report_missing=True):
    conflicts = 0
    for label, (section, key) in FIELDS.items():
        expected = config.get(section, {}).get(key)
        actual = values.get(label)
        if expected is None or str(expected).strip() in ("待填写", "") or not actual:
            if report_missing:
                print(f"[待人工核对] {origin}：{label} 未提供或未定位")
            continue
        if isinstance(actual, str):
            actual = {actual}
        for value in actual:
            if str(value).strip() != str(expected).strip():
                print(f"[不一致] {origin}：{label} 配置为 {expected!r}，实际为 {value!r}")
                conflicts += 1
    return conflicts


def check_content(config, path):
    content = read_yaml(path)
    fields = content.get("fields") or {}
    placeholders = content.get("placeholders") or {}
    if not isinstance(fields, dict) or not isinstance(placeholders, dict):
        raise ValueError(f"内容文件的 fields 和 placeholders 必须是映射：{path}")
    values = dict(fields)
    for key in ("智能实验方案设计工具", "××系统"):
        if key in placeholders:
            # 多个占位符分别核对，避免一个正确值掩盖另一个错误值。
            conflicts = compare(config, {"软件全称": placeholders[key]}, f"{path.name} 占位符 {key}", False)
            if conflicts:
                values.setdefault("__conflicts__", []).append(conflicts)
    return sum(values.pop("__conflicts__", [])) + compare(config, values, path.name, content.get("doc", "05") == "05")


def check_document_presence(config, path):
    doc = Document(path)
    paragraphs = list(doc.paragraphs)
    for section in doc.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer):
            paragraphs.extend(part.paragraphs)
    text = "\n".join(p.text for p in paragraphs)
    text += "\n" + "\n".join(cell.text for table in doc.tables for row in table.rows for cell in row.cells)
    for label in ("软件全称", "版本号"):
        section, key = FIELDS[label]
        expected = config.get(section, {}).get(key)
        if not expected or expected == "待填写" or str(expected) not in text:
            print(f"[待人工核对] {path.name}：{label} 未找到配置值，无法判断是否一致")


def main():
    parser = argparse.ArgumentParser(description="对照项目配置检查登记表中的明确字段")
    parser.add_argument("--config", required=True, help="本项目的 project.config.yaml")
    parser.add_argument("--content", help="05 登记表内容 YAML")
    parser.add_argument("--document", help="05 登记表成稿 docx")
    parser.add_argument("--content-dir", help="项目内容文件目录")
    parser.add_argument("--output-dir", help="项目成稿目录")
    args = parser.parse_args()
    try:
        config = read_yaml(args.config)
        conflicts = 0
        if args.content:
            conflicts += check_content(config, Path(args.content))
        if args.document:
            conflicts += compare(config, document_fields(args.document), "登记表成稿")
        if args.content_dir:
            folder = Path(args.content_dir)
            if not folder.is_dir():
                raise ValueError(f"内容目录不存在：{folder}")
            files = sorted(folder.glob("*.yaml")) + sorted(folder.glob("*.yml")) + sorted(folder.glob("*.json"))
            if not files:
                print("[待人工核对] 内容目录中没有 YAML 或 JSON 文件")
            for path in files:
                conflicts += check_content(config, path)
        if args.output_dir:
            folder = Path(args.output_dir)
            if not folder.is_dir():
                raise ValueError(f"成稿目录不存在：{folder}")
            files = sorted(folder.glob("*.docx"))
            if not files:
                print("[待人工核对] 成稿目录中没有 DOCX 文件")
            for path in files:
                check_document_presence(config, path)
                if path.name.startswith("05"):
                    conflicts += compare(config, document_fields(path), path.name)
            for number in range(1, 9):
                prefix = f"{number:02d}"
                if not any(path.name.startswith(prefix + " ") for path in files):
                    print(f"[待人工核对] 缺少成稿 {prefix} 或文件名不符合现有命名规则")
        if not (args.content or args.content_dir) or not (args.document or args.output_dir):
            print("[待人工核对] 未同时提供 05 内容文件和成稿，未提供部分未检查。")
        print("[待人工核对] 已找到配置值不代表其位置或全部内容一致；其他文档、编号、时间逻辑、环境、源程序量、功能及截图名称须按交付清单核对。")
        return 1 if conflicts else 0
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"[错误] 一致性检查未完成：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

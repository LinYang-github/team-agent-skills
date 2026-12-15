import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from docx import Document
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import doc_convert
import render_docx


class ArchitectureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "配置.yaml"
        self.config.write_text(yaml.safe_dump({"software": {"name": "测试软件", "version": "V1.0"},
                                               "company": {"full_name": "测试公司"}}, allow_unicode=True), encoding="utf-8")

    def check(self, *extra):
        return subprocess.run([sys.executable, str(ROOT / "scripts/check_consistency.py"),
                               "--config", str(self.config), *map(str, extra)], capture_output=True, text=True)

    def test_all_examples_reference_existing_templates(self):
        for path in (ROOT / "examples/content").glob("*.yaml"):
            content = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.assertTrue((path.parent / content["template"]).is_file(), str(path))

    def test_03_technical_indicators_use_list_not_table(self):
        data = yaml.safe_load((ROOT / "examples/content/03-项目研究成果.example.yaml").read_text(encoding="utf-8"))
        blocks = [b for s in data["sections"] for b in s.get("blocks", [])]
        start = next(i for i, b in enumerate(blocks) if b.get("text") == "达成的技术指标与参数")
        following = blocks[start + 1:]
        self.assertEqual(following[1]["type"], "list")

    def test_07_function_headings_have_three_levels(self):
        data = yaml.safe_load((ROOT / "examples/content/07-使用手册.example.yaml").read_text(encoding="utf-8"))
        for section in data["sections"]:
            if section["title"] == "概述":
                continue
            levels = [block["level"] for block in section["blocks"] if block["type"] == "heading"]
            self.assertEqual(levels[0], 2)
            self.assertIn(3, levels)

    def test_consistency_detects_conflict_and_marks_missing_for_review(self):
        content = self.root / "登记表.yaml"
        content.write_text(yaml.safe_dump({"fields": {"软件全称": "错误软件", "版本号": "V1.0"}}, allow_unicode=True), encoding="utf-8")
        result = self.check("--content", content)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("软件全称", result.stdout)
        self.assertIn("人工", result.stdout)

    def test_consistency_detects_conflict_in_actual_document(self):
        document = self.root / "登记表.docx"
        doc = Document()
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "软件全称"
        table.cell(0, 1).text = "错误软件"
        doc.save(document)
        result = self.check("--document", document)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("软件全称", result.stdout)

    def test_consistency_checks_content_directory(self):
        folder = self.root / "内容"
        folder.mkdir()
        (folder / "使用手册.yaml").write_text(yaml.safe_dump({"doc": "07", "placeholders": {
            "智能实验方案设计工具": "错误软件"}}, allow_unicode=True), encoding="utf-8")
        result = self.check("--content-dir", folder)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("软件全称", result.stdout)

    def test_missing_identifiers_are_not_reported_as_verified(self):
        folder = self.root / "成稿"
        folder.mkdir()
        document = Document()
        document.add_paragraph("其他软件 V2.0")
        document.save(folder / "07 使用手册.docx")
        result = self.check("--output-dir", folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("待人工核对", result.stdout)
        self.assertIn("软件全称", result.stdout)
        self.assertIn("缺少成稿 05", result.stdout)

    def test_json_content_is_checked(self):
        folder = self.root / "内容"
        folder.mkdir()
        (folder / "登记表.json").write_text('{"doc":"05","fields":{"软件全称":"错误软件"}}', encoding="utf-8")
        result = self.check("--content-dir", folder)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("软件全称", result.stdout)

    def test_field_update_failure_has_nonzero_exit(self):
        path = self.root / "文档.docx"
        Document().save(path)
        with patch.object(sys, "argv", ["转换", "-i", str(path), "--update-fields"]), \
             patch.object(doc_convert.L, "update_fields_via_wps", side_effect=RuntimeError("不可用")), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(doc_convert.main(), 1)

    def test_doc_template_conversion_does_not_write_next_to_template(self):
        template = self.root / "模板.doc"
        template.write_bytes(b"template")
        output = self.root / "输出" / "成稿.docx"
        def convert(src, dst, fmt):
            Document().save(dst)
        with patch.object(render_docx.L, "convert", side_effect=convert), contextlib.redirect_stdout(io.StringIO()):
            render_docx.render({"template": str(template), "output": str(output), "update_toc": False})
        self.assertTrue(output.is_file())
        self.assertFalse(template.with_suffix(".docx").exists())


if __name__ == "__main__":
    unittest.main()

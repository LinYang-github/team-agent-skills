import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import gen_08_source_code as source
import verify_outputs as verify


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_default_template_exists(self):
        self.assertTrue(Path(source.DEFAULT_TEMPLATE).is_file())

    def run_source(self, extra, conversion=None, pages=1):
        repo = self.root / "工程"
        repo.mkdir(exist_ok=True)
        (repo / "代码.py").write_text("print(1)\n", encoding="utf-8")
        template = self.root / "模板.docx"
        doc = Document()
        doc.add_paragraph(f"{source.TPL_COMPANY} {source.TPL_DATE}")
        doc.save(template)
        output = self.root / "源代码.docx"
        args = ["生成", "--repo", str(repo), "--out", str(output), "--template", str(template),
                "--name", "测试软件", "--no-calibrate"] + extra
        with patch.object(sys, "argv", args), patch.object(source.L, "convert", side_effect=conversion), \
             patch.object(source.L, "pdf_page_count", return_value=pages), \
             patch.object(source.L, "pdf_page_texts", return_value=["封面", "页眉\n代码"]), \
             contextlib.redirect_stdout(io.StringIO()):
            result = source.main()
        return result, output

    def test_missing_company_and_date_do_not_use_example_values(self):
        _, output = self.run_source([])
        text = "\n".join(p.text for p in Document(output).paragraphs)
        self.assertNotIn(source.TPL_COMPANY, text)
        self.assertNotIn(source.TPL_DATE, text)

    def test_failed_verification_returns_failure(self):
        result, _ = self.run_source(["--verify"], conversion=lambda *a: None)
        self.assertEqual(result, 1)

    def test_conversion_failure_returns_failure(self):
        result, _ = self.run_source(["--verify"], conversion=RuntimeError("转换失败"))
        self.assertEqual(result, 1)

    def test_successful_verification_returns_success(self):
        result, _ = self.run_source(["--verify", "--min-pages", "1", "--min-lines-per-page", "1"],
                                    conversion=lambda *a: None, pages=2)
        self.assertEqual(result, 0)

    def test_verification_does_not_touch_existing_pdf(self):
        doc = self.root / "文档.docx"
        Document().save(doc)
        pdf = self.root / "文档.pdf"
        pdf.write_bytes("用户文件".encode())
        with patch.object(verify.L, "convert", side_effect=lambda src, dst, fmt: Path(dst).write_bytes(b"temporary")), \
             patch.object(verify.L, "pdf_page_count", return_value=1), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(verify.check_generic(str(doc)))
        self.assertEqual(pdf.read_bytes(), "用户文件".encode())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["文档.docx", "文档.pdf"])

    def test_verification_cleans_up_generated_pdf(self):
        doc = self.root / "文档.docx"
        Document().save(doc)
        with patch.object(verify.L, "convert", side_effect=lambda src, dst, fmt: Path(dst).write_bytes(b"temporary")), \
             patch.object(verify.L, "pdf_page_count", return_value=1), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(verify.check_generic(str(doc)))
        self.assertFalse((self.root / "文档.pdf").exists())

    def test_placeholder_detected_in_table_header_and_footer(self):
        path = self.root / "文档.docx"
        doc = Document()
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "智能实验方案设计工具"
        header = doc.sections[0].header.paragraphs[0]
        header.add_run("××")
        header.add_run("系统")
        doc.sections[0].footer.paragraphs[0].text = "华如慧云（北京）科技有限公司"
        doc.save(path)
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            self.assertFalse(verify.check_placeholders(str(path)))
        for marker in ("智能实验方案设计工具", "××系统", "华如慧云（北京）科技有限公司"):
            self.assertIn(marker, report.getvalue())


if __name__ == "__main__":
    unittest.main()

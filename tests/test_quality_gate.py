from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "quality_gate",
    ROOT / "scripts" / "quality_gate.py",
)
assert SPEC and SPEC.loader
QUALITY_GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QUALITY_GATE)
CONFIG = json.loads((ROOT / "quality-gates.json").read_text(encoding="utf-8"))


class QualityGateTests(unittest.TestCase):
    def test_accepts_valid_commit_message(self) -> None:
        self.assertEqual(
            QUALITY_GATE.validate_commit_message(
                "feat(hooks): 增加本地质量门禁\n",
                CONFIG,
            ),
            [],
        )

    def test_rejects_unstructured_commit_message(self) -> None:
        violations = QUALITY_GATE.validate_commit_message("update files\n", CONFIG)
        self.assertTrue(any("提交信息" in item for item in violations))

    def test_requires_english_type_scope_and_han_in_summary(self) -> None:
        for title in ("修复(api): 修复登录", "Fix(api): 修复登录", "fix: 修复登录",
                      "fix(): 修复登录", "fix(auth api): 修复登录", "fix(登录): update API",
                      "fix(api): update API\n\n补充说明"):
            with self.subTest(title=title):
                self.assertTrue(QUALITY_GATE.validate_commit_message(title, CONFIG))
        for title in ("fix(api)!: 修复 API", "feat(api): 中", "feat(api): \U00020000"):
            with self.subTest(title=title):
                self.assertEqual(QUALITY_GATE.validate_commit_message(title, CONFIG), [])

    def test_accepts_generated_merge_message(self) -> None:
        self.assertEqual(
            QUALITY_GATE.validate_commit_message(
                "Merge branch 'feature/example' into develop\n",
                CONFIG,
            ),
            [],
        )

    def test_validates_branch_names(self) -> None:
        self.assertEqual(
            QUALITY_GATE.validate_branch_name("feature/PROJ-123-local-hooks", CONFIG),
            [],
        )
        self.assertTrue(
            QUALITY_GATE.validate_branch_name("someone/random-work", CONFIG),
        )

    def test_uses_remote_branch_from_pre_push_input(self) -> None:
        line = f"refs/heads/feature/example {'1' * 40} refs/heads/develop {'2' * 40}\n"
        self.assertEqual(QUALITY_GATE.pushed_updates(line)[0].remote_ref, "refs/heads/develop")

    def test_blocks_direct_push_to_protected_branch(self) -> None:
        with mock.patch.dict(os.environ, {"QUALITY_GATE_ALLOW_PROTECTED_PUSH": "0"}):
            violations = QUALITY_GATE.validate_push_branches(["develop"], CONFIG)
        self.assertTrue(any("受保护分支" in item for item in violations))

    def test_protects_deletions_without_blocking_feature_cleanup(self) -> None:
        with mock.patch.dict(os.environ, {"QUALITY_GATE_ALLOW_PROTECTED_PUSH": "1"}):
            deletions = QUALITY_GATE.pushed_updates(
                f"(delete) {'0' * 64} refs/heads/develop {'1' * 64}\n"
                f"(delete) {'0' * 64} refs/heads/feature/old {'2' * 64}\n"
            )
            self.assertEqual(QUALITY_GATE.validate_push_updates(deletions, CONFIG),
                             ["禁止删除受保护分支：develop"])

    def test_detects_forbidden_secret_file(self) -> None:
        self.assertTrue(
            QUALITY_GATE.matches_path("config/.env.production", CONFIG["forbidden_file_patterns"]),
        )
        self.assertTrue(
            QUALITY_GATE.matches_path("config/.env.example", CONFIG["allowed_file_patterns"]),
        )

    def test_detects_conflict_marker_and_private_key(self) -> None:
        content = (
            b"<<<<<<< HEAD\n-----BEGIN "
            + b"PRIVATE KEY-----\n=======\n>>>>>>> branch\n"
        )
        violations = QUALITY_GATE.content_violations("src/config.txt", content, CONFIG)
        self.assertTrue(any("冲突标记" in item for item in violations))
        self.assertTrue(any("private key" in item for item in violations))

    def test_detects_remote_frontend_asset(self) -> None:
        content = b'<script src="https://cdn.example.com/app.js"></script>'
        violations = QUALITY_GATE.content_violations("index.html", content, CONFIG)
        self.assertTrue(any("远程资源" in item for item in violations))

    def test_allows_backend_api_url_outside_resource_context(self) -> None:
        content = b'const api = "https://api.example.com/v1"'
        self.assertEqual(
            QUALITY_GATE.content_violations("src/api.ts", content, CONFIG),
            [],
        )

    def test_blocks_destructive_agent_command(self) -> None:
        violations = QUALITY_GATE.validate_agent_command("git reset --hard HEAD~1", CONFIG)
        self.assertTrue(any("高风险操作" in item for item in violations))

    def test_blocks_implicit_push_from_protected_branch(self) -> None:
        violations = QUALITY_GATE.validate_agent_command("git push", CONFIG, "develop")
        self.assertTrue(any("受保护分支" in item for item in violations))

    def test_reads_forbidden_file_from_git_index(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".env").write_text("PASSWORD=example\n", encoding="utf-8")
            subprocess.run(["git", "add", "-f", ".env"], cwd=root, check=True)
            violations = QUALITY_GATE.validate_staged_files(root, CONFIG)
        self.assertTrue(any("文件类型禁止提交" in item for item in violations))

    def test_agent_command_cli_strips_argument_separator(self) -> None:
        script = str(ROOT / "scripts" / "run-quality-gate.sh")
        sh = shutil.which("sh") if os.name == "nt" else None
        if os.name == "nt" and not sh:
            self.skipTest("Windows 上需要 Git Bash 提供的 sh")
        command = [*( [sh, script] if sh else [script] ),
                   "agent-command", "--", "git", "reset", "--hard", "HEAD~1"]
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("高风险操作", result.stderr)


class GitHookIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name) / "local"
        self.remote = Path(scratch.name) / "remote.git"
        self.repo.mkdir()
        self.env = {key: value for key, value in os.environ.items()
                    if key not in QUALITY_GATE.GIT_HOOK_ENV_VARS}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONIOENCODING="utf-8")
        self.git("init", "-q", "-b", "develop")
        self.git("init", "-q", "--bare", str(self.remote))
        self.git("config", "user.name", "Hook Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("remote", "add", "origin", str(self.remote))
        self.write("README.md", "Baseline\n")
        self.commit("Legacy baseline")
        self.git("push", "-q", "origin", "develop")
        for folder, files in ((".githooks", ["pre-commit", "pre-merge-commit", "pre-push"]),
                              ("scripts", ["run-python.sh", "run-quality-gate.sh", "quality_gate.py"])):
            (self.repo / folder).mkdir()
            for filename in files:
                shutil.copy2(ROOT / folder / filename, self.repo / folder / filename)
        self.write("quality-gates.json", json.dumps({
            **CONFIG, "commands": {}, "max_file_size_bytes": 256
        }))
        self.git("config", "core.hooksPath", ".githooks")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=check,
                              capture_output=True, encoding="utf-8", errors="replace")

    def write(self, path: str, text: str) -> None:
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self, title: str, *paths: str) -> str:
        self.git("add", "-A", "--", *(paths or ("README.md",)))
        self.git("-c", "core.hooksPath=", "commit", "-qm", title)
        return self.git("rev-parse", "HEAD").stdout.strip()

    def test_push_inspects_each_commit_from_the_selected_ref(self) -> None:
        self.git("switch", "-qc", "feature/range")
        self.write("README.md", "Accepted change\n")
        accepted = self.commit("docs(hooks): 更新说明")
        # A new remote branch shares the legacy baseline already on the server.
        self.git("push", "-q", "origin", "feature/range")

        self.write("nested/.env", "EXAMPLE=placeholder\n")
        self.write("nested/settings.txt", "token=gh" + "p_" + "a" * 32)
        self.write("nested/payload.txt", "x" * 257)
        first = self.commit("legacy title", "nested")
        (self.repo / "nested/.env").unlink()
        (self.repo / "nested/settings.txt").unlink()
        (self.repo / "nested/payload.txt").unlink()
        self.write("nested/example.txt", "Safe final tree\n")
        self.commit("fix(hooks): 移除测试文件", "nested")
        self.git("switch", "-q", "develop")

        rejected = self.git("push", "origin", "feature/range", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn(f"{first[:12]} nested/.env", rejected.stderr)
        self.assertIn("nested/settings.txt: 疑似包含敏感信息（GitHub token）", rejected.stderr)
        self.assertIn("nested/payload.txt: 文件大小 257 字节", rejected.stderr)
        self.assertIn(f"{first[:12]} 提交信息", rejected.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/feature/range").stdout.split()[0], accepted)
        tag = self.git("tag", "-a", "v-test", "feature/range", "-m", "release candidate")
        self.assertEqual(tag.returncode, 0)
        rejected_tag = self.git("push", "origin", "refs/tags/v-test", check=False)
        self.assertIn(f"{first[:12]} nested/.env", rejected_tag.stderr)

    def test_merge_commit_runs_staged_file_gate(self) -> None:
        self.git("switch", "-qc", "feature/merge")
        self.write(".env", "EXAMPLE=placeholder\n")
        self.commit("feat(hooks): 添加测试文件", ".env")
        self.git("switch", "-q", "develop")
        old = self.git("rev-parse", "HEAD").stdout
        rejected = self.git("merge", "--no-ff", "feature/merge", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn(".env: 文件类型禁止提交", rejected.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, old)

    def test_pr_range_checks_changes_introduced_by_the_merge_itself(self) -> None:
        base = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("switch", "-qc", "feature/pr")
        self.write("README.md", "A valid feature\n")
        self.commit("docs(hooks): 更新合并样例")
        self.git("switch", "-q", "develop")
        self.git("merge", "--no-ff", "--no-commit", "feature/pr")
        self.write(".env", "EXAMPLE=placeholder\n")
        merged = self.commit("Merge feature/pr", ".env")

        result = subprocess.run(
            [sys.executable, "scripts/quality_gate.py", "check-range", base],
            cwd=self.repo, env=self.env, capture_output=True, encoding="utf-8", check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"{merged[:12]} .env: 文件类型禁止提交", result.stderr)
        self.assertNotIn("提交信息应使用", result.stderr)


if __name__ == "__main__":
    unittest.main()

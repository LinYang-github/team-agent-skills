from __future__ import annotations

import importlib.util
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which("sh") or "sh"
RULES = ROOT / "hooks/lib/git-rules.sh"
INSTALL = ROOT / "hooks/lib/install-git-hooks.sh"
SPEC = importlib.util.spec_from_file_location("git_rules_quality_gate", ROOT / "scripts/quality_gate.py")
assert SPEC and SPEC.loader
QUALITY_GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QUALITY_GATE)
GEN_SPEC = importlib.util.spec_from_file_location("generate_git_rules", ROOT / "scripts/generate-git-rules.py")
assert GEN_SPEC and GEN_SPEC.loader
GENERATOR = importlib.util.module_from_spec(GEN_SPEC)
GEN_SPEC.loader.exec_module(GENERATOR)
CONFIG = json.loads((ROOT / "quality-gates.json").read_text(encoding="utf-8"))
PLUGIN_VERSION = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]


class ShellRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        # Keep every test artifact in this worktree; never install into a real home.
        self.temp = tempfile.TemporaryDirectory(prefix="git-rules-test-", dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_NOSYSTEM": "1", "TMPDIR": str(self.work),
                    "QUALITY_GATE_ALLOW_PROTECTED_PUSH": "0"}
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            self.env.pop(name, None)

    def run_sh(self, *args: str, stdin: str = "", cwd: Path | None = None,
               env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([SH, *map(str, args)], input=stdin, cwd=cwd or self.work,
                              env=env or self.env, capture_output=True, text=True,
                              encoding="utf-8", timeout=30)

    def git(self, repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(repo), *args], env=self.env,
                              capture_output=True, text=True, encoding="utf-8",
                              check=check, timeout=30)

    def repository(self, name: str = "repo with spaces") -> Path:
        repo = self.work / name
        repo.mkdir()
        self.git(repo, "init", "-q")
        self.git(repo, "config", "user.name", "Team Test")
        self.git(repo, "config", "user.email", "test@example.invalid")
        self.git(repo, "config", "commit.gpgsign", "false")
        self.git(repo, "checkout", "-q", "-b", "feature/test-hooks")
        return repo

    def test_branch_parity(self) -> None:
        branches = ["main", "develop", "master", "", "feature/a", "feature/abc-def",
                    "feature/PROJ-123-add-login", "fix/p9-0-a", "refactor/ab-123-a0",
                    "docs/api", "test/a1", "chore/9", "release/v1.0.0", "hotfix/1.0-rc_1",
                    "release/A", "hotfix/x..", "feature/中文", "feature/Upper", "Feature/a",
                    "feature/a_b", "feature/a.b", "feature/-a", "feature/a-", "feature/a--b",
                    "feature/a/b", "feature/123-a", "feature/PROJ-123", "feature/PROJ-123-A",
                    "fix/ABC_DEF-1-test", "fix/A-1-test", "fix/1A-1-test", "fix/A1-12-test",
                    "fix/a-01-test", "feature/", "/feature/a", "release/", "hotfix/_x",
                    "hotfix/.x", "release/a/b", "feature/a\n", "feature/a\nbad", "main\nbad",
                    "develop ", " feature/a", "feature/é", "release/É", "-bad", "feature/" + "a" * 100]
        self.assertGreaterEqual(len(branches), 40)
        for branch in branches:
            with self.subTest(branch=branch):
                expected = 2 if QUALITY_GATE.validate_branch_name(branch, CONFIG) else 0
                result = self.run_sh(RULES, "branch", branch)
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_release_branch_requires_three_numeric_parts(self) -> None:
        allowed = ("release/v1.0.2", "release/v0.10.123", "hotfix/token-refresh", "hotfix/1.0-rc_1")
        rejected = ("release/test", "release/1.0.2", "release/V1.0.2", "release/v1.0",
                    "release/v1.0.2.3", "release/v1x0x2", "release/v1.0.2-rc1", "release/v1.0.二")
        for branch in allowed + rejected:
            with self.subTest(branch=branch):
                valid = branch in allowed
                self.assertEqual(not QUALITY_GATE.validate_branch_name(branch, CONFIG), valid)
                result = self.run_sh(RULES, "branch", branch)
                self.assertEqual(result.returncode, 0 if valid else 2, result.stderr)

    def test_commit_parity(self) -> None:
        title = "feat(api): 支持登录"
        messages = ["", "\n", "# comment", "# comment\n\n", "new files", "新增(api): 你好",
                    title, "fix(api)!: 修复登录", "Feat(api): 支持登录", "unknown(api): 支持登录",
                    "feat: 支持登录", "feat(): 支持登录", "feat( 范围 ): 支持登录",
                    "feat(api): 好", "feat(api): add login", "feat(登录): add login",
                    "feat(api): 支持 API", "feat(api): !!!", "feat(api):  支持登录",
                    "feat(api):支持登录", "feat(api)： 支持登录", "feat(a)b): 支持登录",
                    "feat(a(b): 支持登录", "feat(api)!!: 支持登录", f" {title} ",
                    f"\n#comment\n{title}\n\nbody", f" #comment\n{title}",
                    f"#comment\ninvalid\n{title}", f"{title}\r\nbody",
                    "feat(api):\t支持登录", "feat(api):\u00a0支持登录", f"\u3000{title}\u3000",
                    "feat(api): \u200b好", "feat(api): a\u001fb", "feat(api):\u001f支持登录",
                    "feat(api):\u2003支持登录", "feat(api): 😀😀", "feat(api): e\u0301",
                    "feat(api): かな", "feat(api): \u3400", "feat(api): \U00020000",
                    "feat(api): \ufa11", "feat(api): \U0001ffff", "feat(api): \U0002a6e0",
                    "feat(api): " + "中" * 61, "feat(api): " + "中" * 62,
                    "fix(范围): " + "中" * 63, "fix(范围): " + "中" * 64,
                    f"feat(api): body only\n{title}", "MERGE branch", "Merge", "Revert", "fixup!", "合并: 更新"]
        messages += ["feat(api): a\0中", "feat(\0): 支持登录", "feat(api): " + "中" * 61 + "\0"]
        messages += [prefix + "长" * 100 for prefix in ("Merge ", "Revert ", "fixup! ", "squash! ")]
        messages += [sep + title for sep in ("\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")]
        messages += [f"{t}(api): 支持登录" for t in CONFIG["commit_types"]]
        message_file = self.work / "message.txt"
        self.assertGreaterEqual(len(messages), 40)
        for message in messages:
            with self.subTest(message=message):
                message_file.write_bytes(message.encode("utf-8"))
                expected = 2 if QUALITY_GATE.validate_commit_message(message, CONFIG) else 0
                result = self.run_sh(RULES, "commit-msg", message_file)
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_push_parity_and_remote_destination(self) -> None:
        lines = [f"refs/heads/feature/valid {'1' * 40} refs/heads/{b} {'2' * 40}\n"
                 for b in ("main", "develop", "feature/valid", "bad", "fix/PROJ-1-abc",
                           "release/1.0", "release/v1.0.2", "release/test")]
        lines += [f"(delete) {'0' * 40} refs/heads/main {'2' * 40}\n",
                  f"(delete) {'0' * 40} refs/heads/release/test {'2' * 40}\n",
                  f"refs/tags/v1 {'1' * 40} refs/tags/v1 {'0' * 40}\n",
                  "malformed\n", lines[2].rstrip(), "".join(lines), lines[2] + lines[0],
                  lines[0].replace(" ", "\u2003"), lines[0].replace("\n", "\r\n"),
                  lines[0].replace("refs/heads/feature/valid", "bad\u00a0ref"),
                  lines[0].replace("refs/heads/main", "refs/hea\0ds/main")]
        for allow in ("0", "1"):
            for data in lines:
                with self.subTest(data=data, allow=allow):
                    with mock.patch.dict(os.environ, {"QUALITY_GATE_ALLOW_PROTECTED_PUSH": allow}):
                        expected = bool(QUALITY_GATE.validate_push_updates(QUALITY_GATE.pushed_updates(data), CONFIG))
                    result = self.run_sh(RULES, "pre-push", stdin=data,
                                         env={**self.env, "QUALITY_GATE_ALLOW_PROTECTED_PUSH": allow})
                    self.assertEqual(result.returncode, 2 if expected else 0, result.stderr)

    def agent(self, command: str, repo: Path | None = None, *, camel: bool = False,
              env: dict | None = None) -> subprocess.CompletedProcess:
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                   "cwd": str(repo or self.work),
                   "toolInput" if camel else "tool_input": {"command": command}}
        return self.run_sh(RULES, "agent-command", stdin=json.dumps(payload), env=env)

    def test_agent_commands_both_protocols(self) -> None:
        cases = [
            ("git checkout -b bad", 2), ("git checkout -B Bad", 2),
            ("git checkout -b feature/good", 0), ("git checkout -bfix/good", 0),
            ("git switch -c BAD", 2), ("git switch -C BAD", 2),
            ("git switch --create wrong", 2), ("git switch --create=feature/good", 0),
            ("git switch --force-create=wrong", 2), ("git branch wrong", 2),
            ("git branch feature/good HEAD", 0), ("git branch --list wrong", 0),
            ("git branch -d wrong", 0), ("git checkout main", 0),
            ("git switch -c release/v1.0.2", 0), ("git checkout -b release/test", 2),
            ("git worktree add -b release/v1.0 ../release", 2),
            ("git push origin HEAD:release/v1.0.2", 0), ("git push origin HEAD:release/test", 2),
            ("git push --delete origin release/test", 0),
            ('git commit -m "feat(认证): 支持中文登录"', 0),
            ('git commit --message="fix(auth): 修复登录"', 0),
            ('git commit -am "fix(auth): 修复登录"', 0), ('git commit -am bad', 2),
            ('git commit -m "feat(auth): 支持 \\\"引号\\\" 和中文"', 0),
            ("git commit -m 'feat(auth): 支持 && 引号'", 0),
            ('git commit -m "fix: 修复登录"', 2),
            ('git commit -m "fix(auth): update login"', 2),
            ('git commit -m "修复(auth): 修复登录"', 2),
            ("git commit -m 'Merge branch foo'", 0),
            ("git commit -m bad", 2), ("git commit --message bad", 2),
            ("git status && git commit -m 'bad'", 2),
            ("git commit -m 'feat(auth): 支持登录' && git switch -c Bad", 2),
            ("git commit -m 'feat(auth): 支持登录' -m 'body'", 0),
            ("git push origin main", 2), ("git push origin develop", 2),
            ("git push origin HEAD:main", 2), ("git push origin HEAD:refs/heads/develop", 2),
            ("git push origin +HEAD:main", 2), ("git push origin feature/good", 0),
            ("git push origin :main", 2), ("git push --delete origin main", 2),
            ("git push origin :feature/good", 0), ("git push --delete origin feature/good", 0),
            ('echo "git push origin main"', 0), ('echo "git checkout -b bad"', 0),
            ("git status; git checkout -b bad", 2),
            ("git status\ngit switch -c bad", 2),
            ("sh -c 'git switch -c bad'", 2), ("command git branch bad", 2),
            ('zsh -lc "git switch -c codex/work-20261030"', 2),
            ("bash -lc 'git checkout -b codex/x'", 2), ("/bin/zsh -l -c 'git branch bad'", 2),
            ("bash -lc 'git switch -c feature/good'", 0), ("bash -l script.sh", 0),
            ("pwsh -NoProfile -Command git switch -c bad", 2),
            ("git worktree add -b codex/x ../x", 2), ("git worktree add -bbad ../x", 2),
            ("git worktree add -b feature/good ../x", 0), ("git worktree add ../x main", 0),
            ("echo ok # git branch bad", 0), ("git status", 0), ("ls -la", 0),
        ]
        for camel in (False, True):
            for command, expected in cases:
                with self.subTest(command=command, camel=camel):
                    result = self.agent(command, camel=camel)
                    self.assertEqual(result.returncode, expected, result.stderr)

    def test_agent_argv_command(self) -> None:
        cases = [
            (["zsh", "-lc", "git switch -c codex/work-20261030"], 2),
            (["git", "checkout", "-b", "bad"], 2),
            (["bash", "-lc", "git switch -c feature/good"], 0),
            (["ls", "-la"], 0), ([], 0),
        ]
        for command, expected in cases:
            with self.subTest(command=command):
                payload = {"cwd": str(self.work), "tool_input": {"command": command}}
                result = self.run_sh(RULES, "agent-command", stdin=json.dumps(payload))
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_agent_implicit_push_workdir_and_configured_destination(self) -> None:
        repo = self.repository()
        self.git(repo, "commit", "--allow-empty", "-m", "test(hooks): 创建初始提交")
        self.git(repo, "checkout", "-q", "-B", "main")
        self.assertEqual(self.agent("git push", repo).returncode, 2)
        self.assertEqual(self.agent("git push origin HEAD", repo).returncode, 2)
        self.assertEqual(self.agent("git push --all origin", repo).returncode, 2)
        self.assertEqual(self.agent("git push --tags origin", repo).returncode, 0)
        self.assertEqual(self.agent("git push", repo, env={**self.env, "QUALITY_GATE_ALLOW_PROTECTED_PUSH": "1"}).returncode, 0)
        self.git(repo, "checkout", "-q", "-B", "feature/good")
        self.git(repo, "config", "remote.origin.push", "HEAD:refs/heads/develop")
        self.assertEqual(self.agent("git push origin", repo).returncode, 2)
        self.assertEqual(self.agent("git push", repo).returncode, 2)
        payload = {"tool_input": {"cmd": "git push origin main", "workdir": str(repo)}}
        self.assertEqual(self.run_sh(RULES, "agent-command", stdin=json.dumps(payload)).returncode, 2)
        self.assertEqual(self.agent(f'git -C "{repo}" push origin main').returncode, 2)

    def test_agent_invalid_json_is_configuration_error(self) -> None:
        result = self.run_sh(RULES, "agent-command", stdin="not JSON")
        self.assertEqual(result.returncode, 1)
        self.assertIn("JSON", result.stderr)
        self.assertIn("无效", result.stderr)
        result = self.run_sh(RULES, "agent-command", stdin='{"tool_input": "invalid"}')
        self.assertEqual(result.returncode, 1)

    def test_no_perl_fails_open_but_git_rules_still_enforce(self) -> None:
        tools = self.work / "path without perl"
        tools.mkdir()
        for name in ("dirname", "wc", "tr", "grep", "sed"):
            (tools / name).symlink_to(shutil.which(name))
        env = {**self.env, "PATH": str(tools)}
        result = self.agent("git commit -m bad", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("未找到 Perl", result.stderr)
        message = self.work / "bad-message"
        message.write_text("bad", encoding="utf-8")
        self.assertEqual(self.run_sh(RULES, "commit-msg", message, env=env).returncode, 2)

    def test_install_commit_push_uninstall(self) -> None:
        repo = self.repository()
        cache = self.work / "plugin cache"
        shutil.copytree(ROOT / "hooks", cache / "hooks")
        shutil.copyfile(ROOT / "package.json", cache / "package.json")
        result = self.run_sh(cache / "hooks/lib/install-git-hooks.sh", repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        shutil.rmtree(cache)
        hooks = repo / ".git/hooks"
        self.assertEqual((hooks / ".team-standards-version").read_text().strip(), PLUGIN_VERSION)
        # Removing the plugin source after installation must not break installed hooks.
        installed = (hooks / "commit-msg").read_text()
        self.assertNotIn(str(ROOT), installed)
        for title, diagnostic in (
            ("bad", "提交信息"), ("fix: 修复登录", "范围必填"),
            ("修复(auth): 修复登录", "提交信息"), ("fix(登录): update login", "至少一个汉字"),
        ):
            with self.subTest(title=title):
                bad = self.git(repo, "commit", "--allow-empty", "-m", title, check=False)
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn(diagnostic, bad.stderr)
        good = self.git(repo, "commit", "--allow-empty", "-m", "test(hooks): 验证独立钩子", check=False)
        self.assertEqual(good.returncode, 0, good.stderr)
        remote = self.work / "remote.git"
        subprocess.run(["git", "init", "--bare", "-q", str(remote)], env=self.env, check=True)
        self.git(repo, "remote", "add", "origin", str(remote))
        blocked = self.git(repo, "push", "origin", "HEAD:main", check=False)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("受保护分支", blocked.stderr)
        self.assertEqual(self.git(repo, "push", "origin", "HEAD:feature/good", check=False).returncode, 0)
        rejected = self.git(repo, "push", "origin", "HEAD:release/test", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("release/v1.2.0", rejected.stderr)
        self.git(repo, "push", "origin", "HEAD:release/v1.0.2")
        self.assertEqual(self.git(repo, "ls-remote", "--heads", "origin", "release/*").stdout.strip(),
                         self.git(repo, "rev-parse", "HEAD").stdout.strip() + "\trefs/heads/release/v1.0.2")
        self.assertEqual(self.run_sh(INSTALL, repo).returncode, 0)
        unrelated = hooks / "pre-commit"
        unrelated.write_text("# unrelated\n")
        result = self.run_sh(INSTALL, "--uninstall", repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("commit-msg", "pre-push", ".team-standards-version", "team-standards"):
            self.assertFalse((hooks / name).exists())
        self.assertTrue(unrelated.exists())
        self.assertEqual(self.git(repo, "commit", "--allow-empty", "-m", "bad", check=False).returncode, 0)

    def test_install_refuses_foreign_library_and_symlink(self) -> None:
        repo = self.repository()
        hooks = repo / ".git/hooks"
        library = hooks / "team-standards"
        library.mkdir()
        (library / "user-file").write_text("keep")
        result = self.run_sh(INSTALL, repo)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((library / "user-file").read_text(), "keep")
        shutil.rmtree(library)
        target = self.work / "user-hook"
        target.write_text("keep")
        (hooks / "commit-msg").symlink_to(target)
        result = self.run_sh(INSTALL, repo)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_text(), "keep")

    def test_shell_syntax_and_configuration_errors(self) -> None:
        for path in (RULES, INSTALL, ROOT / "hooks/agent-command", ROOT / "hooks/session-start", ROOT / "hooks/run-hook.cmd"):
            with self.subTest(path=path):
                result = self.run_sh("-n", path)
                self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.run_sh(RULES, "unknown").returncode, 1)
        self.assertEqual(self.run_sh(RULES, "commit-msg", self.work / "missing").returncode, 1)

    def test_husky_and_existing_hooks_are_never_overwritten(self) -> None:
        repo = self.repository()
        self.git(repo, "config", "core.hooksPath", ".husky/_")
        result = self.run_sh(INSTALL, repo)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("core.hooksPath", result.stderr)
        self.assertFalse((repo / ".git/hooks/commit-msg").exists())
        self.git(repo, "config", "--unset", "core.hooksPath")
        original = repo / ".git/hooks/pre-push"
        original.write_text("#!/bin/sh\necho custom\n")
        for args in ((repo,), ("--uninstall", repo)):
            result = self.run_sh(INSTALL, *args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(original.read_text(), "#!/bin/sh\necho custom\n")
            self.assertFalse((repo / ".git/hooks/commit-msg").exists())

    def test_session_start_silent_outside_repo_and_syncs_only_older(self) -> None:
        outside = self.work / "outside"
        outside.mkdir()
        # A directory inside the worktree is still a Git directory; set ceiling.
        env = {**self.env, "GIT_CEILING_DIRECTORIES": str(self.work)}
        result = self.run_sh(ROOT / "hooks/session-start", cwd=outside, env=env)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        repo = self.repository()
        result = self.run_sh(ROOT / "hooks/session-start", cwd=repo)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertIn("install-git-hooks.sh", result.stdout)
        # 提示只能请模型转告用户，不能让模型自行安装。
        self.assertIn("未经用户明确同意，不要自行执行", result.stdout)
        self.assertEqual(self.run_sh(INSTALL, repo).returncode, 0)
        marker = repo / ".git/hooks/.team-standards-version"
        for version, expected in (("0.0.0", PLUGIN_VERSION), (PLUGIN_VERSION, PLUGIN_VERSION), ("999.0.0", "999.0.0")):
            marker.write_text(version + "\n")
            result = self.run_sh(ROOT / "hooks/session-start", cwd=repo)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
            self.assertEqual(marker.read_text().strip(), expected)

    def test_generated_rules_are_current(self) -> None:
        output = self.work / "generated.sh"
        result = subprocess.run([sys.executable, str(ROOT / "scripts/generate-git-rules.py"), "--output", str(output)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_bytes(), (ROOT / "hooks/lib/rules.generated.sh").read_bytes())

    def test_generator_rejects_non_ere_patterns(self) -> None:
        for pattern in (r"^feature/\w+$", r"^(?=feature/).*$", r"^a+?$", r"^(a)\1$", r"^a++$", r"^\Afoo$", r"[[:alpha:]]", r"^a{,3}$", r"^a{256}$"):
            with self.subTest(pattern=pattern), self.assertRaises((ValueError, re.error)):
                GENERATOR.posix_ere(pattern)

    def test_manifest_versions_and_paths(self) -> None:
        versions = []
        for filename in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", "package.json"):
            manifest = json.loads((ROOT / filename).read_text())
            self.assertEqual(manifest["name"], "team-standards")
            versions.append(manifest["version"])
            if filename != "package.json":
                self.assertEqual(manifest["skills"], "./skills/")
                if filename == ".claude-plugin/plugin.json":
                    # Claude Code / ZCode 自动加载 hooks/hooks.json，再声明会被当作重复文件。
                    self.assertNotIn("hooks", manifest)
                else:
                    self.assertEqual(manifest["hooks"], "./hooks/hooks.json")
        # 市场清单在团队总市场仓库，本仓库只是插件；同时保留市场文件会让用户从两个市场各装一份。
        for filename in (".agents/plugins/marketplace.json", ".claude-plugin/marketplace.json"):
            self.assertFalse((ROOT / filename).exists(), filename)
        self.assertRegex(PLUGIN_VERSION, r"^[0-9]+\.[0-9]+\.[0-9]+$")
        self.assertEqual(set(versions), {PLUGIN_VERSION})
        package = json.loads((ROOT / "package.json").read_text())
        self.assertTrue(package["private"])
        self.assertNotIn("scripts", package)

    def test_polyglot_entry_preserves_blocking_exit(self) -> None:
        payload = json.dumps({"tool_input": {"command": "git switch -c bad"}})
        result = self.run_sh(ROOT / "hooks/run-hook.cmd", "agent-command", stdin=payload)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("分支名", result.stderr)

    def test_hooks_json_selects_shell_tools_and_blocks_without_exec_bit(self) -> None:
        # ZCode 从 Git 市场安装时丢掉可执行位；按 hooks.json 原文经 shell 执行，
        # 必须仍以退出码 2 拦截（其他非零退出码会被客户端放行）。
        plugin = self.work / "plugin root"
        shutil.copytree(ROOT / "hooks", plugin / "hooks")
        shutil.copy(ROOT / "package.json", plugin / "package.json")
        for path in (plugin / "hooks").rglob("*"):
            if path.is_file():
                path.chmod(0o644)
        config = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
        commands = {event: entries[0]["hooks"][0]["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(plugin))
                    for event, entries in config["hooks"].items()}
        for tool_name in ("Bash", "bash", "pwsh"):
            with self.subTest(tool_name=tool_name):
                # HuiMate 保留原始工具名；Claude 的字面量 matcher 按 | 分隔精确匹配。
                groups = [group for group in config["hooks"]["PreToolUse"]
                          if tool_name in group["matcher"].split("|")]
                self.assertEqual(len(groups), 1, f"{tool_name} 未选中唯一的 PreToolUse 钩子")
                command = groups[0]["hooks"][0]["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(plugin))
                payload = json.dumps({"tool_name": tool_name,
                                      "tool_input": {"command": "git switch -c codex/test_20261030_1; git branch --show-current"}})
                result = self.run_sh("-c", command, stdin=payload)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("分支名", result.stderr)
                ok = json.dumps({"tool_name": tool_name,
                                 "tool_input": {"command": "git switch -c feature/add-login"}})
                result = self.run_sh("-c", command, stdin=ok)
                self.assertEqual(result.returncode, 0, result.stderr)
        repo = self.repository()
        result = self.run_sh("-c", commands["SessionStart"], stdin="{}", cwd=repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("team-standards", result.stdout)

    @unittest.skipUnless(os.name == "nt", "requires Windows shell hosts")
    def test_windows_shell_hosts_preserve_hook_decisions(self) -> None:
        plugin = self.work / "plugin root 中文"
        shutil.copytree(ROOT / "hooks", plugin / "hooks")
        shutil.copy(ROOT / "package.json", plugin / "package.json")
        config = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
        commands = {event: entries[0]["hooks"][0]["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(plugin))
                    for event, entries in config["hooks"].items()}
        hosts = ["cmd"]
        if shutil.which("pwsh"):
            hosts.append("pwsh")
        repo = self.repository()
        for host in hosts:
            for command, denied in (("git switch -c codex/test_20261030_123", True),
                                    ("git switch -c feature/add-login", False),
                                    ('git commit -m "feat(auth): 支持中文登录"', False)):
                with self.subTest(host=host, command=command):
                    payload = json.dumps({"tool_name": "pwsh", "cwd": str(repo),
                                          "tool_input": {"command": command}})
                    result = self.run_windows_hook(host, commands["PreToolUse"], payload, repo)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    if denied:
                        output = json.loads(result.stdout)["hookSpecificOutput"]
                        self.assertEqual(output["hookEventName"], "PreToolUse")
                        self.assertEqual(output["permissionDecision"], "deny")
                        self.assertIn("分支名", output["permissionDecisionReason"])
                    else:
                        self.assertEqual(result.stdout.strip(), "")
            with self.subTest(host=host, event="SessionStart"):
                result = self.run_windows_hook(host, commands["SessionStart"], "{}", repo)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("team-standards", result.stdout)

    def run_windows_hook(self, host: str, command: str, payload: str,
                         cwd: Path) -> subprocess.CompletedProcess:
        if host == "cmd":
            # cmd parses /c text itself; Python's argv quoting would escape its quotes.
            invocation = f'"{os.environ["COMSPEC"]}" /d /s /c "{command}"'
        else:
            invocation = [shutil.which("pwsh"), "-NoLogo", "-NoProfile", "-NonInteractive",
                          "-Command", command]
        return subprocess.run(invocation, input=payload, cwd=cwd, env=self.env,
                              capture_output=True, encoding="utf-8", timeout=20)



class PluginVersionBumpTests(unittest.TestCase):
    """scripts/check-plugin-version-bump.sh：改了钩子复制文件就必须升版本号。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        # 在 pre-push 等 Git 钩子里运行时会继承 GIT_DIR 等变量，必须清掉，
        # 否则测试提交会写进真实仓库。
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        script_dir = self.repo / "scripts"
        script_dir.mkdir()
        shutil.copy(ROOT / "scripts" / "check-plugin-version-bump.sh", script_dir)
        (self.repo / "hooks" / "lib").mkdir(parents=True)
        self.write_version("0.1.0")
        (self.repo / "hooks" / "lib" / "git-rules.sh").write_text("v1\n")
        self.git("init", "-q", "-b", "develop")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def git(self, *args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null", *args],
            cwd=self.repo, env=self.env, check=True, capture_output=True,
        )

    def write_version(self, version: str) -> None:
        (self.repo / "package.json").write_text('{\n  "name": "team-standards",\n  "version": "%s"\n}\n' % version)

    def check(self, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", "scripts/check-plugin-version-bump.sh"], cwd=self.repo,
                              env={**self.env, **env}, capture_output=True, encoding="utf-8", errors="replace")

    def commit_change(self, path: str) -> None:
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("changed\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def test_rejects_hook_change_without_version_bump(self) -> None:
        self.commit_change("hooks/lib/git-rules.sh")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("hooks/lib/git-rules.sh", result.stderr)

    def test_accepts_hook_change_with_version_bump(self) -> None:
        self.write_version("0.1.1")
        self.commit_change("hooks/lib/git-rules.sh")
        self.assertEqual(self.check().returncode, 0)

    def test_reads_version_from_the_pushed_commit(self) -> None:
        self.git("branch", "feature/other")
        self.commit_change("hooks/lib/git-rules.sh")
        self.git("branch", "feature/pushed")
        self.git("switch", "feature/other")
        self.write_version("0.9.0")
        result = self.check(PLUGIN_VERSION_HEAD="feature/pushed")
        self.assertEqual(result.returncode, 1)
        self.assertIn("0.1.0", result.stderr)
        self.assertEqual(self.check(PLUGIN_VERSION_HEAD="feature/other").returncode, 0)

    def test_rejects_rules_config_change_without_bump(self) -> None:
        self.commit_change("quality-gates.json")
        self.assertEqual(self.check().returncode, 1)

    def test_ignores_unrelated_change(self) -> None:
        self.commit_change("skills/demo/SKILL.md")
        self.assertEqual(self.check().returncode, 0)

    def test_skips_without_base_ref(self) -> None:
        self.git("update-ref", "-d", "refs/remotes/origin/develop")
        result = self.check()
        self.assertEqual(result.returncode, 0)
        self.assertIn("跳过", result.stderr)


if __name__ == "__main__":
    unittest.main()

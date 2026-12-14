#!/usr/bin/env python3
"""Run deterministic local quality gates shared by Agent and Git hooks."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple

CONFIG_NAME = "quality-gates.json"
OBJECT_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
REMOTE_ASSET_CONTEXT = re.compile(
    r"(?:\b(?:src|href)\s*=|\burl\s*\(|@import\b)[^\n]*?(https?://[^\s\"')>]+)",
    re.IGNORECASE,
)
CONFLICT_MARKER = re.compile(r"^(?:<<<<<<< .+|=======|>>>>>>> .+)$", re.MULTILINE)


class PushUpdate(NamedTuple):
    local_oid: str
    remote_ref: str
    remote_oid: str

    @property
    def deletion(self) -> bool:
        return not self.local_oid.strip("0")


def error(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)


def info(message: str) -> None:
    print(f"[PASS] {message}")


def git(root: Path, *args: str, text: bool = True, stdin: str | None = None) -> str | bytes:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=text,
        input=stdin,
        check=False,
    )
    if result.returncode:
        stderr = result.stderr.strip() if text else result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {stderr}")
    return result.stdout


def repository_root() -> Path:
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("当前目录不在 Git 仓库中")
    return Path(result.stdout.strip()).resolve()


def load_config(root: Path) -> dict[str, Any]:
    configured = os.environ.get("QUALITY_GATES_CONFIG")
    path = Path(configured).expanduser() if configured else root / CONFIG_NAME
    if not path.is_absolute():
        path = root / path
    if not path.is_file():
        raise RuntimeError(f"缺少质量门禁配置：{path}")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"无法读取质量门禁配置 {path}: {exc}") from exc
    if config.get("schema_version") != 1:
        raise RuntimeError(f"不支持的质量门禁配置版本：{config.get('schema_version')!r}")
    validate_patterns(config)
    return config


def validate_patterns(config: dict[str, Any]) -> None:
    pattern_groups = [
        config.get("branch_patterns", []),
        [item.get("pattern", "") for item in config.get("secret_patterns", [])],
        [item.get("pattern", "") for item in config.get("forbidden_content_patterns", [])],
        [item.get("pattern", "") for item in config.get("blocked_command_patterns", [])],
        config.get("remote_asset_allowlist", []),
    ]
    for pattern in (item for group in pattern_groups for item in group):
        try:
            re.compile(pattern)
        except re.error as exc:
            raise RuntimeError(f"无效正则表达式 {pattern!r}: {exc}") from exc


def matches_path(path: str, patterns: list[str]) -> bool:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    basename = PurePosixPath(normalized).name
    return any(
        fnmatch.fnmatchcase(normalized, pattern) or fnmatch.fnmatchcase(basename, pattern)
        for pattern in patterns
    )


def validate_branch_name(branch: str, config: dict[str, Any]) -> list[str]:
    if branch in config.get("protected_branches", []):
        return []
    if any(re.fullmatch(pattern, branch) for pattern in config.get("branch_patterns", [])):
        return []
    if branch.startswith("release/"):
        return [f"分支名不符合约定：{branch}。发布分支使用小写 v 和三段数字，例如 release/v1.2.0。"]
    return [f"分支名不符合约定：{branch}"]


def validate_commit_message(message: str, config: dict[str, Any]) -> list[str]:
    subject = next(
        (line.strip() for line in message.splitlines() if line.strip() and not line.startswith("#")),
        "",
    )
    if not subject:
        return ["提交信息不能为空"]
    generated_prefixes = ("Merge ", "Revert ", "fixup! ", "squash! ")
    if subject.startswith(generated_prefixes):
        return []

    types = "|".join(re.escape(item) for item in config.get("commit_types", []))
    pattern = re.compile(rf"(?:{types})\([^\s()]+\)!?: (\S.*)")
    violations: list[str] = []
    match = pattern.fullmatch(subject)
    if not types or not match:
        violations.append("提交信息应使用 type(scope): 中文摘要 格式；类型使用小写英文，范围必填且不含空白")
    else:
        ranges = [(int(start, 16), int(end, 16)) for start, end in config["commit_han_ranges"]]
        if not any(start <= ord(char) <= end for char in match[1] for start, end in ranges):
            violations.append("提交摘要必须包含至少一个汉字")
    max_length = int(config.get("commit_subject_max_length", 72))
    if len(subject) > max_length:
        violations.append(f"提交摘要超过 {max_length} 个字符：{len(subject)}")
    return violations


def staged_paths(root: Path) -> list[str]:
    output = git(
        root,
        "diff",
        "--cached",
        "--name-only",
        "--diff-filter=ACMR",
        "-z",
        text=False,
    )
    assert isinstance(output, bytes)
    return decode_paths(output)


def decode_paths(output: bytes) -> list[str]:
    return [item.decode("utf-8", errors="surrogateescape") for item in output.split(b"\0") if item]


def staged_bytes(root: Path, path: str) -> bytes:
    output = git(root, "show", f":{path}", text=False)
    assert isinstance(output, bytes)
    return output


def content_violations(path: str, content: bytes, config: dict[str, Any]) -> list[str]:
    violations: list[str] = []
    if b"\0" in content:
        return violations
    text = content.decode("utf-8", errors="replace")

    if CONFLICT_MARKER.search(text):
        violations.append(f"{path}: 包含未解决的冲突标记")

    for item in config.get("secret_patterns", []):
        if re.search(item["pattern"], text):
            violations.append(f"{path}: 疑似包含敏感信息（{item['name']}）")

    for item in config.get("forbidden_content_patterns", []):
        if re.search(item["pattern"], text, re.MULTILINE):
            violations.append(f"{path}: 包含禁止内容（{item['name']}）")

    extension = PurePosixPath(path).suffix.lower()
    if extension in config.get("remote_asset_extensions", []):
        allowlist = config.get("remote_asset_allowlist", [])
        for match in REMOTE_ASSET_CONTEXT.finditer(text):
            url = match.group(1)
            if not any(re.search(pattern, url) for pattern in allowlist):
                violations.append(f"{path}: 引用了未列入白名单的远程资源 {url}")

    return violations


def forbidden_path(path: str, config: dict[str, Any]) -> bool:
    return matches_path(path, config.get("forbidden_file_patterns", [])) and not matches_path(
        path, config.get("allowed_file_patterns", [])
    )


def file_size_violation(path: str, size: int, config: dict[str, Any]) -> str | None:
    limit = int(config.get("max_file_size_bytes", 5 * 1024 * 1024))
    if size > limit:
        return f"{path}: 文件大小 {size} 字节，超过限制 {limit} 字节"
    return None


def validate_staged_files(root: Path, config: dict[str, Any]) -> list[str]:
    violations: list[str] = []

    diff_check = subprocess.run(
        ["git", "diff", "--cached", "--check"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if diff_check.returncode:
        violations.append(diff_check.stdout.strip() or "暂存区存在空白或冲突标记问题")

    for path in staged_paths(root):
        if forbidden_path(path, config):
            violations.append(f"{path}: 文件类型禁止提交")
            continue
        content = staged_bytes(root, path)
        if size_issue := file_size_violation(path, len(content), config):
            violations.append(size_issue)
        violations.extend(content_violations(path, content, config))
    return violations


def current_branch(root: Path) -> str:
    output = git(root, "branch", "--show-current")
    assert isinstance(output, str)
    return output.strip()


def pushed_updates(stdin: str) -> list[PushUpdate]:
    updates: list[PushUpdate] = []
    for line in stdin.splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        _local_ref, local_sha, remote_ref, remote_sha = parts
        if OBJECT_ID.fullmatch(local_sha) and OBJECT_ID.fullmatch(remote_sha):
            updates.append(PushUpdate(local_sha, remote_ref, remote_sha))
    return updates


def validate_push_updates(updates: list[PushUpdate], config: dict[str, Any]) -> list[str]:
    violations: list[str] = []
    branches: list[str] = []
    for update in updates:
        if not update.remote_ref.startswith("refs/heads/"):
            continue
        branch = update.remote_ref.removeprefix("refs/heads/")
        if update.deletion:
            if branch in config.get("protected_branches", []):
                violations.append(f"禁止删除受保护分支：{branch}")
        else:
            branches.append(branch)
    return violations + validate_push_branches(branches, config)


def validate_push_branches(branches: list[str], config: dict[str, Any]) -> list[str]:
    violations: list[str] = []
    protected = set(config.get("protected_branches", []))
    allow_protected = os.environ.get("QUALITY_GATE_ALLOW_PROTECTED_PUSH") == "1"
    for branch in branches:
        if branch in protected and not allow_protected:
            violations.append(f"禁止直接推送受保护分支：{branch}，请通过合并请求进入")
            continue
        violations.extend(validate_branch_name(branch, config))
    return violations


def commit_oid(root: Path, ref: str) -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}"],
        cwd=root, capture_output=True, text=True, check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def advertised_commits(root: Path, remote: str) -> set[str]:
    # Use the push destination for new refs. Local remote-tracking refs may refer
    # to stale history or to a different repository when pushurl is configured.
    try:
        result = subprocess.run(
            ["git", "ls-remote", "--refs", "--", remote],
            cwd=root, capture_output=True, text=True, check=False, timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("读取推送目标上的引用超时，请检查远端连接后重试") from None
    if result.returncode:
        raise RuntimeError("无法读取推送目标上的引用，请检查远端连接后重试")
    commits: set[str] = set()
    for line in result.stdout.splitlines():
        oid = line.split("\t", 1)[0]
        if OBJECT_ID.fullmatch(oid) and (commit := commit_oid(root, oid)):
            commits.add(commit)
    return commits


def push_ranges(root: Path, updates: list[PushUpdate], remote: str) -> list[tuple[str, set[str]]]:
    ranges: list[tuple[str, set[str]]] = []
    known_commits: set[str] | None = None
    for update in updates:
        if update.deletion:
            continue
        head = commit_oid(root, update.local_oid)
        if head is None:
            if update.remote_ref.startswith("refs/heads/"):
                raise RuntimeError(f"无法读取待推送分支的提交：{update.remote_ref}")
            continue  # Git also permits tags that refer to trees or blobs.
        if not update.remote_oid.strip("0"):
            if known_commits is None:
                known_commits = advertised_commits(root, remote) if remote else set()
            ranges.append((head, known_commits))
        else:
            old = commit_oid(root, update.remote_oid)
            if old is None:
                raise RuntimeError(f"本地缺少 {update.remote_ref} 的远端提交，请先 fetch 后重试")
            ranges.append((head, {old}))
    return ranges


def validate_commit_ranges(
    root: Path, ranges: list[tuple[str, set[str]]], config: dict[str, Any]
) -> list[str]:
    commits: set[str] = set()
    for head, exclusions in ranges:
        revisions = "\n".join([head, *(f"^{oid}" for oid in sorted(exclusions))])
        output = git(root, "rev-list", "--stdin", stdin=revisions + "\n")
        assert isinstance(output, str)
        commits.update(output.splitlines())

    violations: list[str] = []
    for commit in sorted(commits):
        message = git(root, "show", "-s", "--format=%B", "--encoding=UTF-8", commit, text=False)
        assert isinstance(message, bytes)
        issues = validate_commit_message(message.decode("utf-8", errors="replace"), config)
        # Combined diffs include changes introduced by a merge itself. Content
        # taken from one parent is checked in the commits that introduced it.
        changed = git(root, "diff-tree", "--root", "--cc", "-r", "--no-commit-id",
                      "--no-renames", "--name-only", "--diff-filter=AMT", "-z", commit, text=False)
        assert isinstance(changed, bytes)
        for path in decode_paths(changed):
            issues.extend(validate_commit_file(root, commit, path, config))
        violations.extend(f"{commit[:12]} {issue}" for issue in issues)
    return violations


def validate_commit_file(root: Path, commit: str, path: str, config: dict[str, Any]) -> list[str]:
    if forbidden_path(path, config):
        return [f"{path}: 文件类型禁止提交"]
    entry = git(root, "ls-tree", "-z", commit, "--", f":(literal){path}", text=False)
    assert isinstance(entry, bytes)
    if not entry:
        raise RuntimeError(f"无法在提交 {commit[:12]} 中读取文件：{path}")
    _mode, object_type, oid = entry.split(b"\t", 1)[0].split()
    if object_type != b"blob":
        return []  # A submodule entry is a commit pointer, with no file content.
    blob = oid.decode("ascii")
    size = int(git(root, "cat-file", "-s", blob))
    if size_issue := file_size_violation(path, size, config):
        return [size_issue]
    content = git(root, "cat-file", "blob", blob, text=False)
    assert isinstance(content, bytes)
    return content_violations(path, content, config)


def validate_agent_command(
    command: str,
    config: dict[str, Any],
    branch: str = "",
) -> list[str]:
    violations: list[str] = []
    for item in config.get("blocked_command_patterns", []):
        if re.search(item["pattern"], command):
            violations.append(f"命令包含高风险操作：{item['name']}")

    protected = "|".join(re.escape(item) for item in config.get("protected_branches", []))
    is_push = bool(re.search(r"\bgit\s+push\b", command))
    if protected and re.search(
        rf"\bgit\s+push\b[^\n]*(?:\s|:|/)(?:{protected})(?:\s|$)",
        command,
    ):
        violations.append("命令尝试直接推送受保护分支")
    elif is_push and branch in config.get("protected_branches", []):
        violations.append(f"命令尝试从受保护分支 {branch} 直接推送")
    return violations


GIT_HOOK_ENV_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                     "GIT_OBJECT_DIRECTORY", "GIT_PREFIX")


def run_shell(command: str, cwd: Path, overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    # Windows 下 shell=True 走 cmd.exe，无法执行 "./scripts/*.sh" 这类 POSIX 命令，
    # 需改用 Git 自带的 sh 执行；找不到 sh 时退回系统默认 shell。
    # 在 Git 钩子里运行时会继承 GIT_DIR 等变量，检查命令（尤其是会建临时仓库的测试）
    # 若带着它们执行，git 操作会落到真实仓库，所以先清掉；cwd 已是仓库根目录。
    env = {key: value for key, value in os.environ.items() if key not in GIT_HOOK_ENV_VARS}
    env.update(overrides or {})
    sh = shutil.which("sh") if os.name == "nt" else None
    if sh:
        return subprocess.run([sh, "-c", command], cwd=cwd, env=env, check=False)
    return subprocess.run(command, cwd=cwd, shell=True, env=env, check=False)


def run_commands(root: Path, commands: list[str], stage: str,
                 overrides: dict[str, str] | None = None) -> list[str]:
    violations: list[str] = []
    for command in commands:
        print(f"[RUN] {command}")
        result = run_shell(command, root, overrides)
        if result.returncode:
            violations.append(f"{stage} 命令失败（退出码 {result.returncode}）：{command}")
    return violations


def report(violations: list[str]) -> int:
    if not violations:
        info("本地质量门禁通过")
        return 0
    for violation in violations:
        error(violation)
    print(f"[BLOCKED] 共发现 {len(violations)} 个问题。", file=sys.stderr)
    return 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="stage", required=True)
    subparsers.add_parser("pre-commit", help="检查暂存文件")
    commit_parser = subparsers.add_parser("commit-msg", help="检查提交信息")
    commit_parser.add_argument("message_file", type=Path)
    push_parser = subparsers.add_parser("pre-push", help="检查远端引用和实际推送的提交")
    push_parser.add_argument("remote", nargs="?", default="")
    push_parser.add_argument("remote_url", nargs="?", default="")
    range_parser = subparsers.add_parser("check-range", help="检查 PR 合并结果和提交范围")
    range_parser.add_argument("base")
    command_parser = subparsers.add_parser("agent-command", help="检查 Agent 即将执行的命令")
    command_parser.add_argument("command", nargs=argparse.REMAINDER)
    subparsers.add_parser("check", help="运行当前仓库的完整本地检查")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        root = repository_root()
        config = load_config(root)
        commands = config.get("commands", {})
        violations: list[str] = []

        if args.stage == "pre-commit":
            violations.extend(validate_staged_files(root, config))
            violations.extend(run_commands(root, commands.get("pre_commit", []), "pre-commit"))
        elif args.stage == "commit-msg":
            violations.extend(validate_commit_message(args.message_file.read_text(encoding="utf-8"), config))
        elif args.stage == "pre-push":
            updates = pushed_updates(sys.stdin.read())
            violations.extend(validate_push_updates(updates, config))
            if not violations and any(not update.deletion for update in updates):
                ranges = push_ranges(root, updates, args.remote_url or args.remote)
                violations.extend(validate_commit_ranges(root, ranges, config))
                if not violations:
                    for head in sorted({head for head, _ in ranges}):
                        violations.extend(run_commands(root, commands.get("push_ref", []), "pre-push",
                                                       {"PLUGIN_VERSION_HEAD": head}))
                    violations.extend(run_commands(root, commands.get("pre_push", []), "pre-push"))
        elif args.stage == "check-range":
            base = commit_oid(root, args.base)
            head = commit_oid(root, "HEAD")
            if base is None or head is None:
                raise RuntimeError("无法读取 PR 的基准或合并提交，请检出完整提交历史后重试")
            violations.extend(validate_commit_ranges(root, [(head, {base})], config))
            violations.extend(run_commands(root, commands.get("push_ref", []), "check-range",
                                           {"PLUGIN_VERSION_BASE": base, "PLUGIN_VERSION_HEAD": head}))
            violations.extend(run_commands(root, commands.get("pre_push", []), "check-range"))
        elif args.stage == "agent-command":
            command_parts = args.command[1:] if args.command[:1] == ["--"] else args.command
            violations.extend(
                validate_agent_command(
                    " ".join(command_parts).strip(),
                    config,
                    current_branch(root),
                )
            )
        elif args.stage == "check":
            branch = current_branch(root)
            if branch:
                violations.extend(validate_branch_name(branch, config))
            violations.extend(validate_staged_files(root, config))
            violations.extend(run_commands(root, commands.get("push_ref", []), "check",
                                           {"PLUGIN_VERSION_HEAD": "HEAD"}))
            violations.extend(run_commands(root, commands.get("pre_push", []), "check"))
        return report(violations)
    except (OSError, RuntimeError, ValueError) as exc:
        error(str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

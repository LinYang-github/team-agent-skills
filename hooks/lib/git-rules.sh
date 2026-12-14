#!/bin/sh
# team-standards: portable Git policy. The installed copy is self-contained.
set -u
RULES_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ ! -r "$RULES_DIR/rules.generated.sh" ]; then
    echo '团队规则配置缺失，请重新安装 team-standards Git 钩子。' >&2
    exit 1
fi
# C.UTF-8 is provided by Git for Windows, current macOS and Linux. Test actual
# character counting, rather than accepting a locale name libc silently ignores.
utf8_found=0
for rule_locale in C.UTF-8 en_US.UTF-8 UTF-8; do
    if [ "$(printf '中' | LC_ALL="$rule_locale" wc -m 2>/dev/null | tr -d ' ')" = 1 ]; then
        LC_ALL=$rule_locale
        export LC_ALL
        utf8_found=1
        break
    fi
done
if [ "$utf8_found" = 0 ]; then
    echo '团队规则需要 UTF-8 locale 以按字符校验中文，请使用 Git Bash 或启用 UTF-8 locale。' >&2
    exit 1
fi
. "$RULES_DIR/rules.generated.sh"

protected() {
    [ -n "$1" ] || return 1
    case "$1" in *'
'*) return 1 ;; esac
    printf '%s\n' "$RULE_PROTECTED_BRANCHES" | grep -F -x -q -e "$1"
}

branch() {
    protected "$1" && return 0
    case "$1" in *'
'*) ;; # grep is line-oriented; a branch is one complete string.
        *) if [ -n "$RULE_BRANCH_PATTERNS" ] && printf '%s\n' "$1" | grep -E -x -q -e "$RULE_BRANCH_PATTERNS"; then return 0; fi ;;
    esac
    case "$1" in
        release/*) echo "分支名不符合约定：$1。发布分支使用小写 v 和三段数字，例如 release/v1.2.0。" >&2 ;;
        *) echo "分支名不符合团队约定：$1。使用 feature|fix|refactor|docs|test|chore/<小写短横线描述>，例如 feature/PROJ-123-add-login。发布和紧急修复示例为 release/v1.2.0、hotfix/token-refresh。" >&2 ;;
    esac
    return 2
}

has_han() {
    # Decode UTF-8 bytes so matching uses code points, not locale collation.
    LC_ALL=C od -An -v -tu1 | LC_ALL=C awk -v ranges="$RULE_COMMIT_HAN_RANGES" '
        BEGIN { count = split(ranges, limits, " ") }
        {
            for (i = 1; i <= NF; i++) {
                byte = $i
                if (left && byte >= 128 && byte < 192) {
                    point = point * 64 + byte - 128
                    if (--left == 0 && point >= minimum && point <= 1114111) {
                        for (j = 1; j < count; j += 2)
                            if (point >= limits[j] && point <= limits[j+1]) { found = 1; exit }
                    }
                } else if (byte >= 224 && byte < 240) {
                    point = byte - 224; left = 2; minimum = 2048
                } else if (byte >= 240 && byte < 245) {
                    point = byte - 240; left = 3; minimum = 65536
                } else {
                    left = 0
                }
            }
        }
        END { exit !found }
    '
}

commit_msg() {
    if [ ! -r "$1" ]; then echo "无法读取提交信息文件：$1" >&2; return 1; fi
    # Match Python splitlines(), then skip blank lines and original '#'-comments.
    # A literal newline in sed's replacement is specified by POSIX.
    # Shell variables cannot retain NUL. SOH has identical whitespace/regex/length
    # behavior for the commit grammar, so translate it before reading lines.
    subject=$(tr '\000' '\001' < "$1" | sed "s/[$RULE_LINE_BREAKS]/\\
/g" | while IFS= read -r line || [ -n "$line" ]; do
        if [ "${line#\#}" != "$line" ]; then continue; fi
        line=$(printf '%s\n' "$line" | sed "s/^[$RULE_WHITESPACE]*//;s/[$RULE_WHITESPACE]*$//")
        if [ -n "$line" ]; then printf '%s' "$line"; break; fi
    done)
    if [ -z "$subject" ]; then
        echo '提交信息不能为空；示例：feat(auth): 支持用户登录。' >&2
        return 2
    fi
    case "$subject" in 'Merge '*|'Revert '*|'fixup! '*|'squash! '*) return 0 ;; esac
    failed=0
    if [ -z "$RULE_COMMIT_TYPES" ] || ! printf '%s\n' "$subject" | grep -E -x -q \
        -e "($RULE_COMMIT_TYPES)\([^$RULE_WHITESPACE()]+\)!?: [^$RULE_WHITESPACE].*"; then
        echo "提交信息应使用 type(scope): 中文摘要 格式；范围必填且不含空白；类型：${RULE_COMMIT_TYPES}。示例：feat(auth): 支持用户登录。" >&2
        failed=2
    elif ! printf '%s' "${subject#*: }" | has_han; then
        echo '提交摘要必须包含至少一个汉字。示例：feat(auth): 支持用户登录。' >&2
        failed=2
    fi
    length=$(printf '%s' "$subject" | wc -m | tr -d ' ')
    if [ "$length" -gt "$RULE_COMMIT_MAX_LENGTH" ]; then
        echo "提交摘要超过 $RULE_COMMIT_MAX_LENGTH 个字符：${length}；请缩短摘要，例如：fix(auth): 修复令牌刷新。" >&2
        failed=2
    fi
    return "$failed"
}

push_branch() {
    if protected "$1" && [ "${QUALITY_GATE_ALLOW_PROTECTED_PUSH:-}" != 1 ]; then
        echo "禁止直接推送受保护分支：$1，请通过合并请求进入；示例：git push origin feature/add-login。经授权的例外可设置 QUALITY_GATE_ALLOW_PROTECTED_PUSH=1。" >&2
        return 2
    fi
    branch "$1"
}

pre_push() {
    # Same splitlines()/split() behavior as Python, including CRLF and Unicode
    # separators. The function runs in the final pipeline process and returns its
    # status; no state is needed by the parent shell.
    tr '\000' '\001' | sed "s/[$RULE_LINE_BREAKS]/\\
/g;s/[$RULE_WHITESPACE]/ /g" | check_push_lines
}

check_push_lines() {
    failed=0
    while read -r local_ref local_sha remote_ref remote_sha extra || [ -n "$local_ref$local_sha$remote_ref$remote_sha$extra" ]; do
        [ -n "$remote_sha" ] && [ -z "$extra" ] || continue
        case "$remote_ref" in
            refs/heads/*)
                destination=${remote_ref#refs/heads/}
                case "$local_sha" in
                    *[!0]*) push_branch "$destination" || failed=$? ;;
                    *)
                        if protected "$destination"; then
                            echo "禁止删除受保护分支：$destination" >&2
                            failed=2
                        fi
                        ;;
                esac
                ;;
        esac
    done
    return "$failed"
}

case "${1:-}" in
    branch) [ "$#" = 2 ] || exit 1; branch "$2" ;;
    commit-msg) [ "$#" = 2 ] || exit 1; commit_msg "$2" ;;
    pre-push) pre_push ;;
    agent-command)
        if ! command -v perl >/dev/null 2>&1; then
            echo '警告：未找到 Perl，跳过 Agent 命令预检；请启用项目 Git 钩子兜底。' >&2
            exit 0
        fi
        exec perl "$RULES_DIR/agent-command.pl" "$RULES_DIR/git-rules.sh"
        ;;
    *) echo '用法：git-rules.sh branch <分支名> | commit-msg <消息文件> | pre-push | agent-command' >&2; exit 1 ;;
esac

# Skill 维护规范

每个 Skill 是独立维护单元。Skill 必须包含有效的 `SKILL.md`，使用小写字母、数字和连字符命名，条件性内容放入 `references/`，并在 `manifest.yaml` 登记版本、状态、责任和依赖。不得包含密钥、Token、个人数据、本机路径或未锁定的在线资源。

## Skill 建设原则

新增规则和复核已有规则时，按以下顺序判断。

1. **价值优先。** 先说明这条规则能降低什么风险、改善哪项决策或减少哪些协作成本。没有实际工程收益的约束不新增，已有的应移除。不要因为一项检查容易实现就增加限制。
2. **私域优先。** Skill 只收录团队特有的知识、明确采纳的标准和已确认的默认决策，写清适用范围和例外。公域知识按需引用，单个项目的约束留在该项目。
3. **自动化优先。** 能用命令行、脚本、钩子、测试或 CI 可靠判定的，就不用 Agent 重复做语义检查。Skill 指明检查入口和适用边界。仅对需要上下文的部分做语义判断。工具缺失或未运行时标明未验证。

例如，提交标题末尾是否有句号不影响变更识别，无需限制。`commit-msg` 校验普通提交标题是否填写范围、摘要是否含汉字、标题是否超长。审查者结合实际变更判断摘要是否准确、提交是否只表达一个意图。

新增自动检查时，用应放行和应拦截的样例验证规则。

## Skill 命名

- Skill ID 使用小写 ASCII 和 `kebab-case`，并与目录名及 `SKILL.md` 的 `name` 保持一致。
- 单一语言或框架的编码规范使用 `<technology>-coding-standard`，例如 `cpp-coding-standard`。
- 跨语言或包含多个主题的规范集合使用 `<scope>-standards`，例如 `common-coding-standards`。
- 面向具体动作或工具的 Skill 使用清晰的能力名称，例如 `code-review`。
- 已发布的 Skill ID 不因命名风格调整而重命名，避免破坏安装路径和外部引用；`go-coding-standards` 作为兼容性名称保留。

## 分支模型

| 分支 | 用途 | 约束 |
| --- | --- | --- |
| `main` | 正式发布基线 | 仅接收发布和紧急修复，不直接推送 |
| `develop` | 日常集成基线 | 工作分支从此创建并通过 Pull Request 合入 |
| `release/v<主版本>.<次版本>.<修订号>` | 发布准备 | 从 `develop` 创建，完成验证后合入 `main` |
| `hotfix/*` | 正式版本紧急修复 | 从 `main` 创建，修复后同步到 `main` 和 `develop` |

## 分支命名

日常工作分支使用以下格式：

```text
<类型>/[<任务号>-]<简短描述>
```

允许的类型：

| 类型 | 用途 |
| --- | --- |
| `feature` | 新增能力 |
| `fix` | 普通缺陷修复 |
| `refactor` | 不改变外部行为的结构调整 |
| `docs` | 文档修改 |
| `test` | 测试补充或调整 |
| `chore` | 构建、脚本和仓库维护 |
| `release` | 发布准备 |
| `hotfix` | 正式版本紧急修复 |

有任务系统时使用任务号；没有任务号时直接使用准确的简短描述，例如：

```text
feature/PROJ-123-add-java-skill
fix/PROJ-456-install-script
docs/branch-naming-rules
chore/update-skill-manifest
```

- 发布分支使用小写 `v` 加三段数字，例如 `release/v1.2.0`。此格式不适用于 `hotfix/*`。
- 类型使用小写 ASCII，描述使用小写 `kebab-case`。
- 不使用空格、中文、个人姓名、Agent 名称、随机字符串或 `tmp`、`new` 等无信息词语。
- 分支只承载一个主题，名称建议不超过 60 个字符，合并后及时删除。

开源或外部来源的 Skill 不纳入本仓库的内部版本治理。

## 维护者环境

除了 README 中列出的使用者依赖，维护本仓库还需要：

| 依赖 | 用途 | 检查命令 |
| --- | --- | --- |
| Python 3 | 全量质量门禁、`validate-skills`、Git 规则生成和测试 | `python3 --version` |
| [skill-up](docs/团队Skill测评报告.md) | 技能行为评测（仅修改技能行为时需要） | `skill-up --help` |

脚本通过 `scripts/run-python.sh` 依次查找 `python3`、`python`、`py -3`，都找不到时报错退出。

## 开发和提交

首次参与仓库维护时先启用本地质量门禁：

```bash
./scripts/manage-git-hooks.sh
```

Windows PowerShell 使用 `./scripts/manage-git-hooks.ps1`。Hook 会校验暂存内容、提交信息、分支名称并在推送前执行 `quality-gates.json` 登记的完整检查。不得使用 `--no-verify` 绕过失败；规则误报应修正规则或增加有边界的白名单。

```bash
git switch develop
git pull --rebase
git switch -c <类型>/[<任务号>-]<简短描述>
```

提交信息使用：

```text
type(scope): 中文摘要
```

例如：`feat(code-review): 增加全项目工程审查模板`。类型使用小写英文，范围必填且不含空白或括号，摘要至少含一个汉字，标题最多 72 个字符。具体类型见 [Git 提交规范](skills/common-coding-standards/references/git-and-commits.md)。一次提交只表达一个可验证意图。

## Pull Request

日常 Pull Request 以 `develop` 为目标分支；正式发布由 `release/*` 或 `develop` 向 `main` 发起。Pull Request 至少说明修改的 Skill、行为或边界影响、依赖同步、实际校验结果和已知限制。合并前必须通过 `./scripts/validate-skills.sh`。

不得绕过 Pull Request 直接推送 `main` 和 `develop`，不得对任何共享分支强制推送。`pre-push` 检查实际推送的提交，拦截受保护分支的直推与删除。在远端分支保护中将 `Quality gate` 设为必需检查。详见[本地质量门禁](docs/本地质量门禁.md)。`release/*` 只承载发布准备修改，不得混入下一版本功能；紧急修复完成后必须将 `main` 中的修复同步回 `develop`。

## 技能测评

各 Skill 的 `evals/` 目录保存基于 `skill-up` 的行为评测。修改技能行为后单项复测：

```bash
skill-up run skills/<skill-name>/evals/eval.yaml --baseline --iteration 3
```

项目差异性回归与原用例共用入口，每个场景独立判分。对照独立服务与平台注入、桌面应用与离线交付、新建与存量前端、单宿主与产品 SDK、单主题固定终端、遗留工具链与独立脚本、正常与负向导航。先用 `skill-up validate` 和 `--dry-run` 核对计划，实际运行后再统计成绩。复核首行选择和后续证据是否一致，区分输出格式偏差与错误决策。新增场景单列，不回填历史分数。

当前结果、评分口径和后续整改顺序见 [团队 Skill 测评报告](docs/团队Skill测评报告.md)。

## 插件发版

- 每次发版同时递增 `.claude-plugin/plugin.json`、`.codex-plugin/plugin.json` 和 `package.json` 中的版本号；版本号不变时，已安装的项目 Git 钩子不会重新同步。
- 本仓库只是插件，不放 `marketplace.json`。插件登记在团队总市场 [team-agent-marketplace](https://github.com/WuFuxiu/team-agent-marketplace) 中，条目不写版本号，发版时不用改总市场。
- 相对 `origin/develop` 修改了 `hooks/lib/` 或 `quality-gates.json` 却没升版本号时，pre-push 会通过 `scripts/check-plugin-version-bump.sh` 拒绝推送。
- 修改 `quality-gates.json` 后重新生成 Agent 和项目 Git 钩子使用的规则，并把 `hooks/lib/rules.generated.sh` 一起提交：

```bash
./scripts/run-python.sh scripts/generate-git-rules.py
```

- 新增或前置依赖变化时，同步更新 README 的“前置依赖”表。

钩子协议和各客户端兼容细节见 [插件安装与更新](docs/插件安装与更新.md)。

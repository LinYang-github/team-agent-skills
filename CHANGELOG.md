# 变更记录

## 未发布

- `ui-ux-standards` 1.4.0 增加原生控件静态与浏览器检查，显式配置的选择器会留存展开态截图。现有业务页含可用组合框时需补充 `pages[].pickers`。前端规范 1.3.2 和 Playwright 捕获规范 3.1.1 同步明确组件复用与验收证据要求。

- `common-coding-standards` 1.5.0 支持分目录源码编码、带理由的内容排除、数组方向与请求头校验、隐藏结果断言及子路径部署。`playwright-tester` 3.1.0 核对点击后的主文档状态，可显式验证预期错误页。
- `frontend-coding-standard` 1.3.0 按既有框架和宿主复用范围选择验收方式。Go 1.1.2、C++ 0.3.2、Python 与 C# 0.1.2 沿用合适的部署与测试入口。含 `ui-ux-standards` 1.3.2 在内的八项技能补充项目差异性回归用例。

- 交付检查按步骤核对模拟请求，区分子工具未完成与业务失败，缩小占位提示。补齐 Java、C#、Python 审查路由。
- `playwright-tester` 3.0.0 改用已有登录态，取消命令行账号密码和旧的源码生成脚本。额外点击需明确页面和名称，默认只读捕获与回放。
- 未确认授权的内部技能从 npm 包和 Git 归档排除。
- 精简 Java 参考，修正 Python 与 C# 的资源管理，统一通用测试要求和前端质量入口，补充受限平台、单主题及固定终端的验收范围。

- `team-standards` 0.1.8、`common-coding-standards` 1.4.0 新增可选的研发交付检查。按项目选择构建与类型检查、变更复核、接口契约、交互与异常恢复、离线交付。默认仅提示可疑实现。未执行和执行异常单独报告，现有业务 Git 钩子不变。`frontend-coding-standard` 1.2.1 和 `code-review` 1.2.2 补充使用入口。

- 补登记已合入的 `software-copyright-writer` 0.1.0，使用范围按技能声明限内部使用。

- `team-standards` 0.1.7 和 `ui-ux-standards` 1.3.0 新增可选 UI/UX 门禁。支持源码扫描、真实浏览器检查、截图对比与复核清单。项目可调整主题、窗口、设计令牌及规则等级，例外记录范围和理由。现有项目 Git 钩子行为不变。

- `team-standards` 0.1.6 和 `common-coding-standards` 1.3.2 统一发布分支格式。创建或更新 `release/*` 时须使用 `release/v1.2.0` 这样的三段式版本号。旧名称仍可删除，`hotfix/*` 规则不变。

- `code-review` 1.2.1 修正审查分级测评，检查问题标题的 `[P0]` 至 `[P3]` 前缀。仅在正文提及等级或用“严重”“高风险”代替前缀无法通过该项检查。

- `common-coding-standards` 1.3.1 取消提交标题末尾的句号限制，保留 72 个字符的上限。

- 质量门禁检查每个待推送的提交及插件版本，自动合并提交复用暂存区检查。GitHub Actions 增加 PR 质量检查，项目钩子拦截删除受保护分支。

- team-standards 0.1.5：普通提交改用 `type(scope): 中文摘要`，类型使用小写英文，范围必填，摘要须含汉字。Agent 钩子和项目 Git 钩子同步执行；Git 自动生成的合并、回滚和整理提交仍可用。

- 市场清单移到团队总市场 team-agent-marketplace：删除本仓库的两个 `marketplace.json`，版本号同步从五处改为三处，安装、更新和卸载说明改用总市场地址，并补充从旧市场迁移的步骤。

- team-standards 0.1.4：增加 Windows PowerShell 钩子入口，将违规结果转为结构化 `deny`，修复 HuiMate 中钩子启动语法错误及非零退出码被 PowerShell 转为 `1` 后放行的问题；补充真实 cmd / PowerShell 启动与 UTF-8 回归。

- team-standards 0.1.3：为 Agent 预检补充 `bash` 和 `pwsh` 工具匹配，修复 HuiMate / DeepSeek Harness 中团队 Git 规则未被调用的问题，并增加工具选择与阻断回归验证。

- 移除 domain-package-transformation 和 plugin-packager 技能，并清理清单、使用入口、专属维护文档及回归测试。

- plugin-packager 0.2.2: reject Skill-root `evals/` in both validation and packaging; preserve nested runtime material and source files.

- 明确 plugin-packager 组包时不携带产品 Skill 根目录的 `evals/` 评估用例与预期答案，避免安装后的模型读取。
- 从 HuiMate 迁入 plugin-packager，统一维护完整 Skill、Python 标准库组包脚本及交付参考，增加独立脚本回归。
- 明确领域包按意图选择对话、卡片/侧边栏或完整页面，普通首轮与少量增量澄清不因 MCP App 可用而自动渲染，明确打开页面时绕过过渡卡片，并增加触发阈值评测。
- 完善领域能力包的文件级资产所有权、单向制品依赖、强类型流程端口、无 UI 领域闭环、安装态语义投影、发行索引与安装替换验收规则。
- 新增领域能力包改造 Skill，统一领域所有权、能力契约、Skill/CLI/MCP/API/SDK/Web 分工、CLI 命令设计、运行发行与迁移验收方法。
- 完善领域能力包的注册视图与宿主交接，增加显式写入、canonical 兼容、MCP App 竞态降级、稳定后台生命周期和静态资产指纹规则。
- 修复 C# 与 Python Skill 的清单登记和 Python 目录命名，使仓库质量门禁可正常校验全部 Skill。
- 更新团队 Skill 全量测评报告，补充 10 个 Skill 的隔离基线对照、语义复核、执行成本和仓库治理问题。
- 为 C++ Skill 增加基于存量或专有 SDK 的二次开发规范，明确编码三层契约、兼容性档案、target 隔离、ABI/资源边界及兼容测试要求。
- 增加可编辑文档制品验收规则，要求对最终 Word 等制品执行段落属性检查和逐页渲染复核，并显式校验基本信息、图注、表格及公式版式。
- 增加跨平台本地质量门禁、Git Hook、统一规则配置和测试，强制检查暂存内容、提交信息、分支及推送前质量命令。
- 统一非 Playwright Skill 的中文展示名称与隐式调用元数据，清理 UI/UX 与前端工程边界的过期表述。
- 明确新增 Skill 的命名约定，修正文档与分支格式歧义，并增强版本、依赖、元数据和链接校验。
- 统一仓库分支模型、命名规则以及 `develop` 日常集成、`main` 正式发布流程。
- 明确前后端一体化生产交付、用户配置与内部配置分离、非敏感配置命令行覆盖、单服务部署及对应审查规则。
- 补充登记 `playwright-tester` 2.0.0，使团队 Skill 清单与仓库目录保持一致。
- 明确企业桌面业务页面统一关闭全部标题层级的自动锚点链接，并补充公共实现与验收规则。
- 明确前端机器路由、URL 路径与本地化标题分离，并补充文件路由和存量中文路径迁移规则。
- 为前端和 UI/UX 规范增加原生控件治理：保留语义，统一业务控件的视觉与交互表面。
- 建立团队 Skill 仓库结构。
- 纳入 6 个内部维护的 Skill。
- 增加 Skill 清单、贡献规范、使用/维护/发布文档。
- 增加 Codex、Claude、Grok 的 macOS/Windows 批量安装器。
- 增加 Skill 结构和安装脚本校验。
- 将开源专利交底 Skill 排除在内部版本治理之外。

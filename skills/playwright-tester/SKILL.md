---
name: playwright-tester
description: 按 Vue Router 路由顺序访问真实业务页面，记录安全点击和运行时结果并生成版本化 Playwright spec 与 test_case Markdown。
license: MIT
metadata:
  author: lackeyjb
  version: "3.1.1"
allowed-tools: Bash(node:*) Bash(npx:*) Bash(npm:*) Read Write
---

# Playwright 浏览器捕获技能

本技能只负责 `capture`：根据前端源码发现静态路由，使用 Playwright 真实访问页面，
记录页面实际可见的安全点击、导航和 Dialog 状态，生成 `.spec.js/.spec.ts`，再转换
为 `test_case` Markdown。

本技能不再执行源码静态 spec 生成，也不把已有 spec 作为功能来源。详细规则见
[references/capture-workflow.md](references/capture-workflow.md)。

## 必须遵循的工作流

1. 扫描用户指定目录，识别前端子项目；存在多个候选时先让用户选择。
2. 读取项目 `playwright.config.*`、`package.json` 和 Vue Router 源码，按路由声明顺序
   访问静态路由；含 `:param` 或 `*` 的路由默认跳过，除非用户明确提供具体路由值。
3. 检查 `baseURL`、浏览器 channel、`executablePath`、登录状态和服务可用性。配置中
   的跨平台绝对浏览器路径无效时不得猜测，提示用户覆盖或修正。
4. 仅对授权的隔离测试环境捕获。登录使用项目准备的 `--storage-state`，无凭据时跳过受保护页面。仅在用户指定 `--start-command` 时启动服务，用完只停止本次启动的进程。
5. 默认仅点击明确的只读控件。项目扩展需同时指定单一 `--route` 和精确 `--allow-action`。高风险点击还需单独授权并加 `--allow-destructive`，仍拦截业务写入。
6. 每个路由独立重置页面后捕获点击，避免前一个操作改变后续操作的页面状态。记录
   locator、点击名称、实际 URL 变化、Dialog 可见状态、失败原因和可选截图。
7. 每次输出到新的时间戳目录，保留历史版本；生成 `capture-report.json`，再使用
   技能内置 `spec2md` 转换当前版本的 `test_case` Markdown。
8. 只有浏览器真实观察到的 URL、Dialog 或点击结果才能写入 spec；未观察到的成功提示、
   API 结果、权限和业务结论不得补充。

## 命令

```bash
node "$SKILL_DIR/scripts/capture-playwright.js" \
  --project-dir <frontend-project> \
  --storage-state <storage-state-file> \
  --screenshots
```

指定服务地址或启动命令：

```bash
node "$SKILL_DIR/scripts/capture-playwright.js" \
  --project-dir <frontend-project> \
  --base-url http://localhost:5173 \
  --start-command "npm run dev -- --host 0.0.0.0"
```

扩展单页的只读控件可加 `--route /reports --allow-action 查看报表`。点击后主文档出现未预期的 4xx 或 5xx 记为失败。明确验证拒绝访问时可用 `--route /reports --expect-navigation /denied=403`。涉及真实写入、多源或长连接的业务，请用项目专用测试。

转换当前版本的 `test_case` Markdown。
8. 只有浏览器真实观察到的 URL、Dialog 或点击结果才能写入 spec；未观察到的成功提示、
   API 结果、权限和业务结论不得补充。

## 命令

```bash
node "$SKILL_DIR/scripts/capture-playwright.js" \
  --project-dir <frontend-project> \
  --storage-state <storage-state-file> \
  --screenshots
```

指定服务地址或启动命令：

```bash
node "$SKILL_DIR/scripts/capture-playwright.js" \
  --project-dir <frontend-project> \
  --base-url http://localhost:5173 \
  --start-command "npm run dev -- --host 0.0.0.0"
```

允许捕获高风险点击前必须明确授权：

```bash
node "$SKILL_DIR/scripts/capture-playwright.js" \
  --project-dir <frontend-project> \
  --allow-destructive
```

转换当前捕获版本：

```bash
"$SKILL_DIR/tools/spec2md/spec2md" \
  <capture-version-directory> \
  --renderer test_case \
  --merge-output \
  --out-dir <capture-version-directory>/test_case
```

## 选择器验收

涉及下拉控件时，按 `ui-ux-standards` 的展开态门禁验证。只读捕获没有打开面板的权限或证据时，记录未验证，交由获授权的项目交互测试补齐。仅有收起截图、试点击或 `selectOption()` 不能证明面板合格。

## 输出

```text
<frontend>/tests/playwright-tester-create/YYYYMMDD-HHmmss/
├── 001-dashboard.spec.js
├── capture-report.json
├── route-002-initial.png       # 使用 --screenshots 时生成
└── test_case/merged.md
```

## 绝对边界

- 不凭源码或既有 spec 宣称浏览器执行成功。
- 不伪造凭据、测试数据、接口响应、成功提示或权限结果。
- 不自动安装依赖，不覆盖历史捕获目录。
- 不在未授权时点击破坏性控件。
- 不把捕获失败改写为测试通过。
